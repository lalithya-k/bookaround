"""Repeatable live API evaluation. Reports go to ignored logs/, never include tokens."""
import argparse
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import time

import httpx

from app.database import get_connection
from app.discovery.conversation import ConversationalDiscoveryService
from app.discovery.evaluate_conversation import evaluation_user
from app.security import create_access_token


CASES = [
    {"id": "broad_next", "message": "What should I read next?", "terms": []},
    {"id": "broad_surprise", "message": "Surprise me with something interesting", "terms": []},
    {"id": "broad_beginner", "message": "I haven't read in years. Help me get back into reading", "terms": []},
    {"id": "broad_explore", "message": "I don't know what I like yet. Give me a few different options", "terms": []},
    {"id": "mood_hope", "message": "I've had a rough week and want something hopeful", "terms": ["hope", "life", "friend", "love", "happiness", "inspir", "resilien"]},
    {"id": "mood_escape", "message": "I need to escape into another world for a while", "terms": ["fantasy", "fiction", "adventure", "magic", "space"]},
    {"id": "mood_thoughtful", "message": "Something that will make me think about life differently", "terms": ["philosoph", "life", "psycholog", "meaning", "fiction"]},
    {"id": "mood_cozy", "message": "A comforting read for a quiet rainy evening", "terms": ["fiction", "friend", "family", "love", "poetry", "humor"]},
    {"id": "goal_focus", "message": "I keep procrastinating and want to focus better", "terms": ["habit", "focus", "productiv", "time", "self-help", "attention"]},
    {"id": "goal_money", "message": "I want to get better at managing my money", "terms": ["money", "financ", "invest", "wealth", "econom"]},
    {"id": "goal_confidence", "message": "Help me become more confident talking to people", "terms": ["communicat", "confiden", "friend", "influence", "social", "self-help"]},
    {"id": "theme_ai", "message": "Help me understand artificial intelligence without too much maths", "terms": ["artificial intelligence", "machine learning", " ai", "computer"]},
    {"id": "theme_history", "message": "How did India become the country it is today?", "terms": ["india", "indian", "bharat", "nehru", "gandhi"]},
    {"id": "theme_climate", "message": "Books about climate change and what we can do about it", "terms": ["climate", "environment", "ecolog", "warming", "earth"]},
    {"id": "similar_dune", "message": "I loved Dune. What else could I try?", "terms": ["science fiction", "space", "planet", "politic", "fantasy"]},
    {"id": "similar_habits", "message": "Something like Atomic Habits but with a different perspective", "terms": ["habit", "self-help", "psycholog", "productiv", "behavior"]},
    {"id": "hindi_goal", "message": "मुझे अपनी आदतें बेहतर बनानी हैं, क्या पढ़ूँ?", "terms": ["habit", "self-help", "productiv", "psycholog"]},
    {"id": "hindi_broad", "message": "कुछ अच्छी किताबें सुझाओ, मुझे नहीं पता क्या पढ़ना है", "terms": []},
    {"id": "telugu_goal", "message": "సమయాన్ని బాగా ఉపయోగించుకోవడానికి ఏ పుస్తకాలు చదవాలి?", "terms": ["habit", "time", "productiv", "self-help", "focus"]},
    {"id": "exact_title", "message": "Atomic Habits", "terms": ["atomic habits"], "exact_title": "atomic habits"},
    {"id": "exact_author", "message": "Jane Austen", "terms": ["jane austen"], "exact_author": "jane austen"},
    {"id": "exact_isbn", "message": "9780441172719", "terms": ["dune"], "isbn": "9780441172719", "empty_ok": True},
    {"id": "personal_history", "message": "Based on what I have read, what should I try next?", "terms": [], "history": True},
    {"id": "personal_cold", "message": "Recommend something for me based on my reading history", "terms": []},
    {"id": "follow_mood", "message": "Something more uplifting, please", "terms": ["fiction", "hope", "life", "friend", "humor"], "previous": {"intent_type": "discovery", "semantic_query": "thoughtful novels about friendship", "interests": ["friendship"]}},
    {"id": "follow_fee", "message": "Keep those but only available within 10 km and under 100 rupees", "terms": [], "previous": {"intent_type": "discovery", "semantic_query": "practical habits", "max_fee": 100, "available_only": True, "max_distance_km": 10}, "constraints": {"max_fee": 100, "available_only": True, "max_distance_km": 10}, "empty_ok": True},
    {"id": "restrict_year", "message": "Only history books published from 2000 through 2020 in English", "terms": ["histor"], "constraints": {"publication_year_from": 2000, "publication_year_to": 2020, "language": "eng"}},
    {"id": "restrict_empty", "message": "Books in Klingon published before 1000, available within 0.01 km for free", "terms": [], "constraints": {"publication_year_to": 999, "available_only": True, "max_distance_km": .01, "max_fee": 0, "language": "tlh"}, "empty_ok": True},
    {"id": "unsupported", "message": "Recommend a book that matches my aura and has a signed first edition", "terms": []},
    {"id": "ambiguous_reference", "message": "Find the other one by that author", "terms": [], "clarification_ok": True},
]


def constraints_match(book, constraints):
    a = book["availability"]
    return all((
        not constraints.get("available_only") or a["available_copy_count"] > 0,
        constraints.get("max_fee") is None or a["min_fee"] is not None and a["min_fee"] <= constraints["max_fee"],
        constraints.get("max_distance_km") is None or a["nearest_distance_km"] is not None and a["nearest_distance_km"] <= constraints["max_distance_km"],
        constraints.get("language") is None or constraints["language"] in book["languages"],
        constraints.get("publication_year_from") is None or book["publication_year"] is not None and book["publication_year"] >= constraints["publication_year_from"],
        constraints.get("publication_year_to") is None or book["publication_year"] is not None and book["publication_year"] <= constraints["publication_year_to"],
    ))


def score_reports(reports, history_user_id, cold_user_id):
    """Audit both saved runs identically; missing answers score zero for topic relevance."""
    with get_connection() as conn, conn.cursor() as cursor:
        cursor.execute("SELECT book_id,title,authors,subjects,description,isbn_10,isbn_13,languages,publication_year FROM books")
        canonical = {row[0]: dict(zip(("title", "authors", "subjects", "description", "isbn_10", "isbn_13", "languages", "publication_year"), row[1:])) for row in cursor.fetchall()}
    history = {True: ConversationalDiscoveryService._user_history(history_user_id), False: ConversationalDiscoveryService._user_history(cold_user_id)}
    for report, case in zip(reports, CASES):
        recs = report["result"].get("recommendations", [])
        grounded = []
        for rec in recs:
            book = rec["book"]
            source = canonical.get(book["book_id"])
            _, allowed = ConversationalDiscoveryService._candidate_payload([book], history[bool(case.get("history"))])
            grounded.append(source is not None and all(book.get(key) == value for key, value in source.items())
                            and bool(rec["grounding_evidence"]) and all(e in allowed[book["book_id"]] for e in rec["grounding_evidence"]))
        report["grounding"] = all(grounded)
        report["grounded_recommendations"] = sum(grounded)
        report["constraint_adherence"] = all(constraints_match(r["book"], case.get("constraints", {})) for r in recs)
        if case.get("isbn"):
            report["constraint_adherence"] &= all(case["isbn"] in (r["book"]["isbn_10"], r["book"]["isbn_13"]) for r in recs)
        if case.get("exact_title"):
            report["constraint_adherence"] &= all(r["book"]["title"].casefold() == case["exact_title"] for r in recs)
        if case.get("exact_author"):
            report["constraint_adherence"] &= all(case["exact_author"] in [a.casefold() for a in r["book"]["authors"]] for r in recs)
        report["explicit_intent_retained"] = all(report["result"].get("intent", {}).get(key) == value for key, value in case.get("constraints", {}).items())
        report["expected_outcome_correct"] = (not recs and report["http_status"] == 200 if case.get("empty_ok") else
            bool(report["result"].get("intent", {}).get("needs_clarification")) if case.get("clarification_ok") else bool(recs))
    expected_recs = [r for r,c in zip(reports,CASES) if not c.get("empty_ok") and not c.get("clarification_ok")]
    relevant_cases = [r for r,c in zip(reports,CASES) if c["terms"] and not c.get("empty_ok")]
    return {"cases": len(reports), "expected_recommendation_cases": len(expected_recs),
        "recommendation_success_rate": sum(r["recommendation_success"] for r in expected_recs)/len(expected_recs),
        "unnecessary_clarification_rate": sum(r["unnecessary_clarification"] for r in reports)/len(reports),
        "mean_metadata_relevance_proxy": statistics.mean(r["relevance_proxy"] or 0 for r in relevant_cases),
        "grounded_recommendations": sum(r["grounded_recommendations"] for r in reports),
        "total_recommendations": sum(len(r["result"].get("recommendations", [])) for r in reports),
        "constraint_adherent_cases": sum(r["constraint_adherence"] for r in reports),
        "explicit_intent_retained_cases": sum(r["explicit_intent_retained"] for r in reports),
        "correct_outcome_cases": sum(r["expected_outcome_correct"] for r in reports),
        "errors": sum(r["http_status"] != 200 for r in reports), "mean_wall_ms": statistics.mean(r["wall_ms"] for r in reports),
        "p95_wall_ms": sorted(r["wall_ms"] for r in reports)[int(.95*(len(reports)-1))]}


def evaluate(api_url, phase, browser=False, rescore_only=False):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    history_user, _ = evaluation_user()
    with get_connection() as conn, conn.cursor() as cursor:
        cursor.execute("""SELECT u.user_id FROM users u WHERE NOT EXISTS (SELECT 1 FROM user_book ub WHERE ub.user_id=u.user_id)
            AND NOT EXISTS (SELECT 1 FROM borrow_transaction bt WHERE bt.borrower_user_id=u.user_id) ORDER BY u.user_id LIMIT 1""")
        row = cursor.fetchone()
    cold_id = row[0] if row else history_user.user_id
    tokens = {False: create_access_token(cold_id), True: create_access_token(history_user.user_id)}
    browser_result = None
    if browser:
        browser_result = subprocess.run(["node", "scripts/discovery-live-smoke.mjs"], cwd=Path(__file__).resolve().parents[3] / "frontend",
                       env={**os.environ, "BOOKAROUND_TEST_TOKEN": tokens[False], "BOOKAROUND_EVAL_PHASE": phase}, check=False)
    directory = Path(__file__).resolve().parents[3] / "logs"
    directory.mkdir(exist_ok=True)
    report_path = directory / f"discovery-quality-{phase}.json"
    reports = json.loads(report_path.read_text(encoding="utf-8"))["cases"] if report_path.exists() else []
    if rescore_only and len(reports) != len(CASES):
        raise RuntimeError("A complete saved report is required for offline rescoring")
    with httpx.Client(base_url=api_url, timeout=150) as client:
        for case in CASES:
            if any(report["id"] == case["id"] for report in reports):
                continue
            payload = {"message": case["message"], "limit": 4}
            if case.get("previous"):
                payload.update(previous_intent=case["previous"], context=[{"role": "user", "content": case["previous"]["semantic_query"]}])
            started = time.perf_counter()
            response = client.post("/discovery/conversation", headers={"Authorization": "Bearer " + tokens[bool(case.get("history"))]}, json=payload)
            result = response.json()
            recs = result.get("recommendations", [])
            relevant = []
            for rec in recs:
                b = rec["book"]
                text = " ".join([b["title"], *b["authors"], *b["subjects"], b.get("description") or ""]).casefold()
                relevant.append(not case["terms"] or any(term in text for term in case["terms"]))
            clarification = result.get("intent", {}).get("needs_clarification", False) or result.get("retrieval_mode") == "none"
            report = {"id": case["id"], "message": case["message"], "http_status": response.status_code,
                "wall_ms": round((time.perf_counter()-started)*1000, 2), "result": result,
                "recommendation_success": bool(recs), "unnecessary_clarification": bool(clarification and not case.get("clarification_ok")),
                "relevance_proxy": sum(relevant)/len(relevant) if relevant else None,
                "constraint_adherence": all(constraints_match(r["book"], case.get("constraints", {})) for r in recs),
                "grounding": all(r["grounding_evidence"] for r in recs)}
            reports.append(report)
            report_path.write_text(json.dumps({"cases": reports}, ensure_ascii=False, indent=2), encoding="utf-8")
            print(json.dumps({k: v for k, v in report.items() if k != "result"}, ensure_ascii=False), flush=True)
    summary = {"phase": phase, **score_reports(reports, history_user.user_id, cold_id)}
    report_path.write_text(json.dumps({"summary": summary, "cases": reports}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2), flush=True)
    if browser_result is not None and browser_result.returncode:
        raise RuntimeError("The live browser check failed; API evaluation results have still been saved")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", required=True)
    parser.add_argument("--api-url", default="http://127.0.0.1:8000")
    parser.add_argument("--browser", action="store_true")
    parser.add_argument("--rescore-only", action="store_true", help="Audit a complete cached run without provider calls")
    args = parser.parse_args()
    evaluate(args.api_url, args.phase, args.browser, args.rescore_only)
