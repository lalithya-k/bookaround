import time
from dataclasses import dataclass
from typing import Literal

from app.database import get_connection
from app.discovery.embeddings import DIMENSIONS, MODEL_ID, MODEL_VERSION, SarvamEmbeddingService
from app.discovery.pipeline import build_book_input, hash_input
from app.schemas.book import compact_isbn
from app.utils.distance import calculate_distance_km
from app.utils.search import normalize_search, rank_catalogue


SearchMode = Literal["keyword", "semantic", "hybrid"]
RRF_K = 60


@dataclass
class DiscoveryFilters:
    subject: str | None = None
    language: str | None = None
    publication_year_from: int | None = None
    publication_year_to: int | None = None
    available_only: bool = False
    max_fee: float | None = None
    max_distance_km: float | None = None


def _keyword_score(query, row):
    return rank_catalogue(query, row[1], row[2], row[4], (row[5],row[6]))


class HybridRetrievalService:
    def __init__(self, embedding_service=None):
        self.embedding_service = embedding_service

    def search(self, query, *, mode: SearchMode = "hybrid", limit=20, filters=None,
               user_location=None, query_vector=None):
        query = normalize_search(query)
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
