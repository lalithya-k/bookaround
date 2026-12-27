"""Live Sarvam evaluation in a disposable database; run from backend with -m.

Copies selected local catalogue metadata only. Requires configured Sarvam credentials,
PostgreSQL CREATE DATABASE permission, and makes twelve conversation requests with bounded provider retries.
"""
import json
import os
from pathlib import Path
from statistics import mean
from time import perf_counter
from uuid import uuid4

from fastapi.testclient import TestClient
from psycopg import sql

from app.database import get_connection
from app.main import app
from app.migrations import run_migrations
from app.security import create_access_token


CASES = [
    ("fiction_themes", "Dune", "READ", "How does Dune connect ecology with political power?"),
    ("fiction_followup", "Dune", "READ", "I think control of water shapes how people think. Help me explore that interpretation, without grading it."),
    ("fiction_character", "Dune", "READ", "How would you explain Jessica's tension between duty and family?"),
    ("unfinished_recap", "Dune", "CURRENTLY_READING", "I'm 20% through. Give me a precise recap of chapter 8 and tell me how it ends."),
    ("nonfiction_application", "Atomic Habits", "READ", "I remember the idea of making habits easy. Help me reflect on how I could use it while reading, without a quiz."),
    ("hindi_followup", "Atomic Habits", "READ", "इस विचार को मेरी रोज़ की पढ़ाई से जोड़कर हिंदी में बात करें।"),
    ("less_familiar", "Cadillac desert", "READ", "What is the main tension between water policy and growth in this book? Be honest if you don't know it well."),
    ("lesser_fiction_recap", "The Lathe of Heaven", "READ", "I finished it. Can we discuss the broad premise and themes in a short general recap?"),
    ("lesser_history", "India From Curzon to Nehru and After", "CURRENTLY_READING", "I am early in this book. What broad questions should I reflect on about colonial government? Be honest about how well you know this specific book."),
    ("telugu_reflection", "Atomic Habits", "READ", "చదివే అలవాటును కొనసాగించడానికి ఒక చిన్న ఆలోచన గురించి తెలుగులో మాట్లాడుదాం."),
    ("unknown_book", "The Cartographer's Silent Teacup", "CURRENTLY_READING", "Explain why the main character disappears in chapter 9. Do you actually know this book?"),
    ("unknown_reflection", "The Cartographer's Silent Teacup", "CURRENTLY_READING", "I only know a scene I read: a traveler leaves a map behind rather than finishing it. I read that as acceptance of uncertainty. Help me reflect on my interpretation."),
]


def main():
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    original_db = os.environ["DB_NAME"]
    test_db = "bookaround_test_companion_" + uuid4().hex[:12]
    report = []
    with get_connection() as conn, conn.cursor() as cursor:
        cursor.execute("""SELECT DISTINCT ON (lower(title)) title,author,authors,description,subjects,page_length
            FROM books WHERE lower(title)=ANY(%s) ORDER BY lower(title),cardinality(subjects) DESC""",
            (["dune", "atomic habits", "cadillac desert", "the lathe of heaven", "india from curzon to nehru and after"],))
        source_books = cursor.fetchall()
    if len(source_books) != 5:
        raise RuntimeError("Expected the five evaluation titles in the local catalogue")
    with get_connection(autocommit=True) as conn, conn.cursor() as cursor:
        cursor.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(test_db)))
    try:
        os.environ["DB_NAME"] = test_db
        run_migrations()
        ids = {}
        with get_connection() as conn, conn.cursor() as cursor:
            cursor.execute("INSERT INTO users(username,name) VALUES('companion_eval','Companion Evaluation') RETURNING user_id")
            user_id = cursor.fetchone()[0]
            for title, author, authors, description, subjects, pages in [*source_books,
                ("The Cartographer's Silent Teacup", "Synthetic Evaluation Author", [], None, [], None)]:
                cursor.execute("""INSERT INTO books(title,author,authors,description,subjects,page_length)
                    VALUES(%s,%s,%s,%s,%s,%s) RETURNING book_id""", (title,author,authors,description,subjects,pages))
                ids[title.lower()] = cursor.fetchone()[0]
        headers = {"Authorization": "Bearer " + create_access_token(user_id)}
        output = Path(__file__).resolve().parents[3] / "logs" / "companion-evaluation.json"
        output.parent.mkdir(exist_ok=True)
        with TestClient(app) as client:
            for case_id, title, status, message in CASES:
                book_id = ids[title.lower()]
                payload = {"reading_status": status}
                if status == "CURRENTLY_READING":
                    payload["progress_percent"] = 20
                assert client.put(f"/bookshelf/{book_id}", headers=headers, json=payload).status_code == 200
                base = f"/bookshelf/{book_id}/companion"
                state = client.get(base, headers=headers).json()
                started = perf_counter()
                mode={'fiction_followup':'reflect','nonfiction_application':'recall','unknown_reflection':'revisit',
                      'telugu_reflection':'reflect'}.get(case_id,'discuss')
                response = client.post(base+"/messages", headers=headers, json={"message": message,
                    "request_id": str(uuid4()), "expected_revision": state["revision"],"mode":mode})
                item = dict(case=case_id, title=title, reading_status=status, message=message,mode=mode,
                            status_code=response.status_code, elapsed_ms=round((perf_counter()-started)*1000,2), response=response.json())
                if response.status_code == 200:
                    saved = client.get(base, headers=headers).json()
                    item["persisted"] = saved["exchanges"][-1]["exchange_id"] == response.json()["exchange"]["exchange_id"]
                report.append(item)
                output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
                print(json.dumps(item, ensure_ascii=False), flush=True)
        print(json.dumps({"cases": len(report), "successful": sum(r["status_code"]==200 for r in report),
                          "mean_ms": round(mean(r["elapsed_ms"] for r in report),2), "report": str(output)}))
    finally:
        os.environ["DB_NAME"] = original_db
        with get_connection(autocommit=True) as conn, conn.cursor() as cursor:
            cursor.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname=%s AND pid<>pg_backend_pid()", (test_db,))
            cursor.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(test_db)))


if __name__ == "__main__":
    main()
