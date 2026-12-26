import json
import sys
import time

from app.database import get_connection
from app.discovery.embeddings import SarvamEmbeddingService
from app.discovery.retrieval import DiscoveryFilters, HybridRetrievalService


def curated_cases():
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT book_id,title,isbn_10,isbn_13 FROM books WHERE LOWER(title)='atomic habits' ORDER BY book_id LIMIT 1")
            atomic = cursor.fetchone()
            cursor.execute("""SELECT b.book_id,b.title FROM physical_copy pc JOIN books b ON b.book_id=pc.book_id
                WHERE pc.status='AVAILABLE' ORDER BY pc.copy_id LIMIT 1""")
            available = cursor.fetchone()
    if atomic is None:
        raise RuntimeError("The curated evaluation requires Atomic Habits in the catalogue")
    isbn = atomic[2] or atomic[3]
    cases = [
        {"name": "exact_title", "query": atomic[1], "expected_title": atomic[1].casefold()},
        {"name": "author", "query": "Jane Austen", "expected_author": "jane austen"},
        {"name": "isbn", "query": isbn, "expected_ids": [atomic[0]]},
        {"name": "thematic", "query": "a practical guide to build better habits and break bad ones", "expected_ids": [atomic[0]]},
        {"name": "multilingual", "query": "रेगिस्तान में राजनीति और सत्ता की कहानी", "expected_title": "dune"},
    ]
    if available:
        cases.append({"name": "availability", "query": available[1], "expected_ids": [available[0]],
                      "filters": DiscoveryFilters(available_only=True)})
    return cases


def relevant(result, case):
    if result["book_id"] in case.get("expected_ids", []): return True
    if case.get("expected_author") in [author.casefold() for author in result["authors"]]: return True
    if case.get("expected_title") and case["expected_title"] in result["title"].casefold(): return True
    return False


def evaluate():
    if hasattr(sys.stdout, "reconfigure"): sys.stdout.reconfigure(encoding="utf-8")
    embedding_service = SarvamEmbeddingService()
    retriever = HybridRetrievalService(embedding_service)
    reports = []
    for case in curated_cases():
        vector_started = time.perf_counter()
        query_vector = embedding_service.embed_query(case["query"])
        embedding_ms = round((time.perf_counter() - vector_started) * 1000, 2)
        modes = {}
        for mode in ("keyword", "semantic", "hybrid"):
            result = retriever.search(case["query"], mode=mode, limit=5,
                filters=case.get("filters"), query_vector=query_vector)
            first_relevant = next((index + 1 for index, item in enumerate(result["results"]) if relevant(item, case)), None)
            modes[mode] = {"first_relevant_rank": first_relevant, "hit_at_5": first_relevant is not None,
                "retrieval_ms": result["elapsed_ms"],
                "top_results": [{"book_id": item["book_id"], "title": item["title"]} for item in result["results"][:3]]}
        reports.append({"case": case["name"], "query": case["query"], "query_embedding_ms": embedding_ms, "modes": modes})
    summary = {}
    for mode in ("keyword", "semantic", "hybrid"):
        ranks = [report["modes"][mode]["first_relevant_rank"] for report in reports]
        latencies = [report["modes"][mode]["retrieval_ms"] for report in reports]
        summary[mode] = {"hits_at_5": sum(rank is not None for rank in ranks), "cases": len(ranks),
            "mrr_at_5": round(sum(1 / rank for rank in ranks if rank) / len(ranks), 4),
            "mean_retrieval_ms": round(sum(latencies) / len(latencies), 2), "max_retrieval_ms": max(latencies)}
    payload = {"query_embedding_calls": len(reports), "summary": summary, "cases": reports}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return payload


if __name__ == "__main__": evaluate()

