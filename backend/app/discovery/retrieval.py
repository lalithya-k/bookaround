import re
import time
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Literal

from app.database import get_connection
from app.discovery.embeddings import DIMENSIONS, MODEL_ID, MODEL_VERSION, SarvamEmbeddingService
from app.discovery.pipeline import build_book_input, hash_input
from app.schemas.book import compact_isbn
from app.utils.distance import calculate_distance_km


SearchMode = Literal["keyword", "semantic", "hybrid"]
RRF_K = 60
WORD_PATTERN = re.compile(r"\w+", re.UNICODE)
STOPWORDS = {"a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "in", "is", "it",
             "of", "on", "or", "that", "the", "this", "to", "with", "में", "और", "की", "का", "के"}


@dataclass
class DiscoveryFilters:
    subject: str | None = None
    language: str | None = None
    publication_year_from: int | None = None
    publication_year_to: int | None = None
    available_only: bool = False
    max_fee: float | None = None
    max_distance_km: float | None = None


def _normalize(value):
    return " ".join(WORD_PATTERN.findall((value or "").casefold()))


def _keyword_score(query, row):
    normalized_query = _normalize(query)
    query_tokens = {token for token in normalized_query.split() if token not in STOPWORDS}
    title = _normalize(row[1])
    authors = [_normalize(value) for value in row[2] or []]
    subjects = [_normalize(value) for value in row[4] or []]
    isbn_query = compact_isbn(query)
    exact_isbn = bool(isbn_query and isbn_query in (row[5], row[6]))
    exact_title = normalized_query == title
    exact_author = normalized_query in authors
    ratio = SequenceMatcher(None, normalized_query, title).ratio() if normalized_query else 0
    strong_title = not exact_title and bool(normalized_query) and (
        normalized_query in title or (len(title) >= 4 and title in normalized_query) or ratio >= 0.84
    )
    title_tokens = {token for token in title.split() if token not in STOPWORDS}
    title_overlap = len(query_tokens & title_tokens) / max(len(query_tokens), 1)
    author_overlap = max(
        (len(query_tokens & set(author.split())) / max(len(query_tokens), 1) for author in authors),
        default=0,
    )
    subject_overlap = max(
        (len(query_tokens & set(subject.split())) / max(len(query_tokens), 1) for subject in subjects),
        default=0,
    )
    score = title_overlap * 6 + author_overlap * 4 + subject_overlap * 2
    if normalized_query and any(normalized_query in value for value in authors): score += 3
    if normalized_query and any(normalized_query in value for value in subjects): score += 1.5
    if exact_isbn: score += 100
    if exact_title: score += 50
    if exact_author: score += 20
    if strong_title: score += 10
    matched = exact_isbn or exact_title or exact_author or strong_title or score > 0
    return score if matched else None, (exact_isbn, exact_title, exact_author, strong_title)


class HybridRetrievalService:
    def __init__(self, embedding_service=None):
        self.embedding_service = embedding_service

    def search(self, query, *, mode: SearchMode = "hybrid", limit=20, filters=None,
               user_location=None, query_vector=None):
        query = (query or "").strip()
        if not query: raise ValueError("Query cannot be empty")
        if mode not in ("keyword", "semantic", "hybrid"): raise ValueError("Invalid search mode")
        filters = filters or DiscoveryFilters()
        if filters.max_distance_km is not None and user_location is None:
            raise ValueError("A saved user location is required for distance filtering")
        started = time.perf_counter()
        normalized_isbn = compact_isbn(query)
        isbn_shaped = bool(normalized_isbn and len(normalized_isbn) in (10, 13))
        rows, copies = self._load_candidates(
            filters, include_embeddings=mode != "keyword" and not (mode == "hybrid" and isbn_shaped)
        )
        availability = self._availability(copies, user_location, filters)
        rows = [row for row in rows if self._availability_matches(availability.get(row[0]), filters)]

        keyword_scores = {}
        flags = {}
        if mode != "semantic":
            for row in rows:
                score, row_flags = _keyword_score(query, row)
                flags[row[0]] = row_flags
                if score is not None: keyword_scores[row[0]] = score
        keyword_order = sorted(keyword_scores, key=lambda book_id: (-keyword_scores[book_id], book_id))
        keyword_rank = {book_id: index + 1 for index, book_id in enumerate(keyword_order)}

        current_vectors = {}
        for row in rows:
            if row[14] is None: continue
            expected_hash = hash_input(build_book_input(row[1], row[2], row[4], row[3]))
            if row[13] == expected_hash and row[15] == DIMENSIONS:
                current_vectors[row[0]] = row[14]
        embedding_calls = 0
        semantic_scores = {}
        exact_isbn_match = any(row_flags[0] for row_flags in flags.values())
        if mode != "keyword" and current_vectors and not (mode == "hybrid" and exact_isbn_match):
            if query_vector is None:
                service = self.embedding_service or SarvamEmbeddingService()
                query_vector = service.embed_query(query)
                embedding_calls = 1
            semantic_scores = {
                book_id: sum(a * b for a, b in zip(query_vector, vector))
                for book_id, vector in current_vectors.items()
            }
        semantic_order = sorted(semantic_scores, key=lambda book_id: (-semantic_scores[book_id], book_id))
        semantic_rank = {book_id: index + 1 for index, book_id in enumerate(semantic_order)}

        if mode == "keyword": candidate_ids = set(keyword_scores)
        elif mode == "semantic": candidate_ids = set(semantic_scores)
        else: candidate_ids = set(keyword_scores) | set(semantic_scores)
        scores = {}
        for book_id in candidate_ids:
            fused = 0.0
            if book_id in keyword_rank: fused += 1 / (RRF_K + keyword_rank[book_id])
            if book_id in semantic_rank: fused += 1 / (RRF_K + semantic_rank[book_id])
            scores[book_id] = fused

        def priority(book_id):
            exact_isbn, exact_title, exact_author, strong_title = flags.get(book_id, (False,) * 4)
            return (4 if exact_isbn else 3 if exact_title else 2 if exact_author else 1 if strong_title else 0)

        ordered = sorted(candidate_ids, key=lambda book_id: (-priority(book_id), -scores[book_id], book_id))[:limit]
        by_id = {row[0]: row for row in rows}
        results = []
        for book_id in ordered:
            row = by_id[book_id]
            exact_isbn, exact_title, exact_author, strong_title = flags.get(book_id, (False,) * 4)
            results.append({
                "book_id": book_id, "title": row[1], "authors": row[2] or [],
                "description": row[3], "subjects": row[4] or [], "isbn_10": row[5],
                "isbn_13": row[6], "cover_url": row[7], "publication_year": row[8],
                "languages": row[9] or [], "external_source_id": row[10], "metadata_source": row[11],
                "availability": availability.get(book_id, self._empty_availability()),
                "ranking": {"keyword_rank": keyword_rank.get(book_id), "semantic_rank": semantic_rank.get(book_id),
                    "keyword_score": round(keyword_scores[book_id], 6) if book_id in keyword_scores else None,
                    "semantic_score": round(semantic_scores[book_id], 6) if book_id in semantic_scores else None,
                    "rrf_score": round(scores[book_id], 8), "exact_isbn": exact_isbn,
                    "exact_title": exact_title, "exact_author": exact_author, "strong_title": strong_title},
            })
        return {"query": query, "mode": mode, "results": results, "candidate_count": len(rows),
            "keyword_match_count": len(keyword_scores), "current_embedding_count": len(current_vectors),
            "missing_or_stale_embedding_count": len(rows) - len(current_vectors),
            "query_embedding_calls": embedding_calls,
            "elapsed_ms": round((time.perf_counter() - started) * 1000, 2)}

    @staticmethod
    def _load_candidates(filters, include_embeddings=True):
        clauses, params = [], []
        if filters.subject:
            clauses.append("EXISTS (SELECT 1 FROM unnest(b.subjects) s WHERE s ILIKE '%%'||%s||'%%')")
            params.append(filters.subject.strip())
        if filters.language:
            clauses.append("%s = ANY(b.languages)"); params.append(filters.language.strip().lower())
        if filters.publication_year_from is not None:
            clauses.append("b.publication_year >= %s"); params.append(filters.publication_year_from)
        if filters.publication_year_to is not None:
            clauses.append("b.publication_year <= %s"); params.append(filters.publication_year_to)
        where = "WHERE " + " AND ".join(clauses) if clauses else ""
        embedding_columns = "e.input_hash,e.embedding,e.dimensions" if include_embeddings else "NULL::TEXT,NULL::REAL[],NULL::INTEGER"
        embedding_join = ("LEFT JOIN book_embedding e ON e.book_id=b.book_id "
                          "AND e.model_id=%s AND e.model_version=%s") if include_embeddings else ""
        embedding_params = (MODEL_ID, MODEL_VERSION) if include_embeddings else ()
        with get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(f"""SELECT b.book_id,b.title,b.authors,b.description,b.subjects,b.isbn_10,b.isbn_13,
                    b.cover_url,b.publication_year,b.languages,b.external_source_id,b.metadata_source,b.metadata_updated_at,
                    {embedding_columns} FROM books b {embedding_join} {where} ORDER BY b.book_id""",
                    (*embedding_params, *params))
                rows = cursor.fetchall()
                cursor.execute("""SELECT pc.book_id,pc.fee,u.latitude,u.longitude FROM physical_copy pc
                    JOIN users u ON u.user_id=pc.owner_user_id WHERE pc.status='AVAILABLE'""")
                copies = cursor.fetchall()
        return rows, copies

    @staticmethod
    def _empty_availability():
        return {"available_copy_count": 0, "min_fee": None, "nearest_distance_km": None}

    @classmethod
    def _availability(cls, copies, user_location, filters):
        grouped = {}
        for book_id, fee, latitude, longitude in copies:
            fee = float(fee)
            distance = None
            if user_location and latitude is not None and longitude is not None:
                distance = calculate_distance_km(*user_location, latitude, longitude)
            if filters.max_fee is not None and fee > filters.max_fee: continue
            if filters.max_distance_km is not None and (distance is None or distance > filters.max_distance_km): continue
            item = grouped.setdefault(book_id, {"available_copy_count": 0, "min_fee": None,
                                                "nearest_distance_km": None})
            item["available_copy_count"] += 1
            item["min_fee"] = fee if item["min_fee"] is None else min(item["min_fee"], fee)
            if distance is not None:
                item["nearest_distance_km"] = distance if item["nearest_distance_km"] is None else min(item["nearest_distance_km"], distance)
        for item in grouped.values():
            if item["nearest_distance_km"] is not None: item["nearest_distance_km"] = round(item["nearest_distance_km"], 2)
        return grouped

    @classmethod
    def _availability_matches(cls, item, filters):
        item = item or cls._empty_availability()
        explicit = filters.available_only or filters.max_fee is not None or filters.max_distance_km is not None
        if explicit and item["available_copy_count"] == 0: return False
        if filters.max_fee is not None and (item["min_fee"] is None or item["min_fee"] > filters.max_fee): return False
        if filters.max_distance_km is not None and (item["nearest_distance_km"] is None or item["nearest_distance_km"] > filters.max_distance_km): return False
        return True

