import argparse
import json
import os
import time
from collections import Counter
from datetime import datetime
from math import ceil

import httpx

from app.database import get_connection
from app.schemas.book import compact_isbn, valid_isbn10, valid_isbn13

SEARCH_URL = "https://openlibrary.org/search.json"
QUERIES = {
    "popular_fiction": "subject:fiction",
    "nonfiction": "subject:nonfiction",
    "classics": "subject:classics",
    "self_help": 'subject:"self-help"',
    "science": "subject:science",
    "technology": "subject:technology",
    "history": "subject:history",
    "indian_literature": '(subject:"Indian literature" OR place:India)',
}
FIELDS = "key,title,author_name,first_publish_year,isbn,language,subject,cover_i,first_sentence,edition_count"


def clean_list(values, limit):
    return list(dict.fromkeys(str(value).strip() for value in (values or []) if str(value).strip()))[:limit]


def choose_isbns(values):
    isbn10 = isbn13 = None
    for raw in values or []:
        value = compact_isbn(raw)
        if value and len(value) == 13 and valid_isbn13(value) and isbn13 is None: isbn13 = value
        if value and len(value) == 10 and valid_isbn10(value) and isbn10 is None: isbn10 = value
    return isbn10, isbn13


def normalize(doc):
    title = str(doc.get("title") or "").strip()
    source_id = str(doc.get("key") or "").removeprefix("/works/").strip()
    if not title or not source_id: return None
    authors = clean_list(doc.get("author_name"), 12)
    subjects = clean_list(doc.get("subject"), 30)
    languages = clean_list(doc.get("language"), 12)
    isbn10, isbn13 = choose_isbns(doc.get("isbn"))
    sentence = doc.get("first_sentence")
    description = str(sentence[0] if isinstance(sentence, list) and sentence else sentence or "").strip() or None
    year = doc.get("first_publish_year")
    if not isinstance(year, int) or year < 1 or year > datetime.now().year + 1: year = None
    cover_id = doc.get("cover_i")
    return {"title": title, "author": authors[0] if authors else None, "authors": authors,
        "description": description, "subjects": subjects, "isbn_10": isbn10, "isbn_13": isbn13,
        "cover_url": f"https://covers.openlibrary.org/b/id/{cover_id}-L.jpg" if isinstance(cover_id, int) else None,
        "publication_year": year, "languages": languages, "external_source_id": source_id}


def upsert(cursor, book):
    cursor.execute("""SELECT book_id,metadata_source,external_source_id FROM books
        WHERE (metadata_source='OPEN_LIBRARY' AND external_source_id=%s)
           OR (%s::TEXT IS NOT NULL AND isbn_13=%s) OR (%s::TEXT IS NOT NULL AND isbn_10=%s)
        ORDER BY (metadata_source='OPEN_LIBRARY' AND external_source_id=%s) DESC LIMIT 1""",
        (book["external_source_id"], book["isbn_13"], book["isbn_13"], book["isbn_10"], book["isbn_10"], book["external_source_id"]))
    existing = cursor.fetchone()
    if existing:
        cursor.execute("""UPDATE books SET description=COALESCE(description,%s),authors=CASE WHEN cardinality(authors)=0 THEN %s ELSE authors END,
            author=COALESCE(author,%s),subjects=CASE WHEN cardinality(subjects)=0 THEN %s ELSE subjects END,
            isbn_10=COALESCE(isbn_10,%s),isbn_13=COALESCE(isbn_13,%s),isbn=COALESCE(isbn,%s),cover_url=COALESCE(cover_url,%s),
            publication_year=COALESCE(publication_year,%s),languages=CASE WHEN cardinality(languages)=0 THEN %s ELSE languages END,
            external_source_id=COALESCE(external_source_id,%s),metadata_source=CASE WHEN metadata_source='MANUAL' THEN 'OPEN_LIBRARY' ELSE metadata_source END,
            is_manual=FALSE,metadata_updated_at=CURRENT_TIMESTAMP WHERE book_id=%s""",
            (book["description"],book["authors"],book["author"],book["subjects"],book["isbn_10"],book["isbn_13"],book["isbn_13"] or book["isbn_10"],book["cover_url"],book["publication_year"],book["languages"],book["external_source_id"],existing[0]))
        return "duplicate"
    cursor.execute("""INSERT INTO books(isbn,title,author,authors,description,subjects,isbn_10,isbn_13,cover_url,publication_year,languages,external_source_id,metadata_source,is_manual)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'OPEN_LIBRARY',FALSE)""",
        (book["isbn_13"] or book["isbn_10"],book["title"],book["author"],book["authors"],book["description"],book["subjects"],book["isbn_10"],book["isbn_13"],book["cover_url"],book["publication_year"],book["languages"],book["external_source_id"]))
    return "imported"


def run(target, batch_size, delay, max_retries, dry_run=False):
    contact = os.getenv("OPEN_LIBRARY_CONTACT_EMAIL", "").strip()
    headers = {"User-Agent": f"BookAround/1.0 ({contact})" if contact else "BookAround/1.0"}
    if not contact:
        delay = max(delay, 1.05)
        print("OPEN_LIBRARY_CONTACT_EMAIL is not set; using the documented anonymous 1 request/second limit.")
    counts = Counter(); per_query_target = ceil(target / len(QUERIES))
    with httpx.Client(headers=headers, timeout=30, follow_redirects=True) as client, get_connection() as conn:
        for name, query in QUERIES.items():
            with conn.cursor() as cursor:
                cursor.execute("SELECT next_page,completed FROM catalogue_ingestion_checkpoint WHERE metadata_source='OPEN_LIBRARY' AND query_name=%s",(name,)); checkpoint=cursor.fetchone()
            page = checkpoint[0] if checkpoint else 1
            if checkpoint and checkpoint[1]: continue
            imported_before_query = counts["imported"]
            query_failed = False
            while counts["imported"] - imported_before_query < per_query_target:
                request_failed = False
                for attempt in range(max_retries + 1):
                    try:
                        response=client.get(SEARCH_URL,params={"q":query,"fields":FIELDS,"page":page,"limit":batch_size,"sort":"readinglog"})
                        if response.status_code in {429,500,502,503,504}: raise httpx.HTTPStatusError("retryable",request=response.request,response=response)
                        response.raise_for_status(); payload=response.json(); break
                    except (httpx.HTTPError,json.JSONDecodeError):
                        if attempt == max_retries: counts["failed"] += batch_size; request_failed = True; break
                        time.sleep(min(2 ** attempt, 8))
                if request_failed:
                    query_failed = True
                    print(json.dumps({"query":name,"retry_page":page,**counts}))
                    break
                docs=payload.get("docs",[])
                if not docs:
                    with conn.cursor() as cursor: cursor.execute("""INSERT INTO catalogue_ingestion_checkpoint VALUES('OPEN_LIBRARY',%s,%s,TRUE,CURRENT_TIMESTAMP)
                        ON CONFLICT(metadata_source,query_name) DO UPDATE SET completed=TRUE,updated_at=CURRENT_TIMESTAMP""",(name,page))
                    conn.commit(); break
                with conn.cursor() as cursor:
                    for doc in docs:
                        book=normalize(doc)
                        if not book: counts["skipped"] += 1; continue
                        if dry_run: counts["imported"] += 1; continue
                        try:
                            with conn.transaction(): counts[upsert(cursor,book)] += 1
                        except Exception: counts["failed"] += 1
                    page += 1
                    cursor.execute("""INSERT INTO catalogue_ingestion_checkpoint VALUES('OPEN_LIBRARY',%s,%s,FALSE,CURRENT_TIMESTAMP)
                        ON CONFLICT(metadata_source,query_name) DO UPDATE SET next_page=EXCLUDED.next_page,updated_at=CURRENT_TIMESTAMP""",(name,page))
                conn.commit()
                print(json.dumps({"query":name,"next_page":page,**counts}))
                time.sleep(delay)
            if not query_failed:
                with conn.cursor() as cursor:
                    cursor.execute("""UPDATE catalogue_ingestion_checkpoint SET completed=TRUE,updated_at=CURRENT_TIMESTAMP
                        WHERE metadata_source='OPEN_LIBRARY' AND query_name=%s""", (name,))
                conn.commit()
    print(json.dumps({"summary":dict(counts),"target":target,"dry_run":dry_run}))
    return counts


def verify_idempotency(sample_size=25):
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) FROM books")
            before = cursor.fetchone()[0]
            cursor.execute("""SELECT title,author,authors,description,subjects,isbn_10,isbn_13,cover_url,
                publication_year,languages,external_source_id FROM books
                WHERE metadata_source='OPEN_LIBRARY' ORDER BY book_id LIMIT %s""", (sample_size,))
            books = [dict(zip(("title","author","authors","description","subjects","isbn_10","isbn_13",
                              "cover_url","publication_year","languages","external_source_id"), row)) for row in cursor.fetchall()]
            outcomes = Counter(upsert(cursor, book) for book in books)
            cursor.execute("SELECT COUNT(*) FROM books")
            after = cursor.fetchone()[0]
    result = {"sample_size": len(books), "before": before, "after": after, "outcomes": dict(outcomes), "idempotent": before == after}
    print(json.dumps({"idempotency": result}))
    return result


def main():
    parser=argparse.ArgumentParser(description="Idempotently ingest a diverse Open Library catalogue")
    parser.add_argument("--target",type=int,default=2000); parser.add_argument("--batch-size",type=int,default=100,choices=range(10,101))
    parser.add_argument("--delay",type=float,default=1.0); parser.add_argument("--max-retries",type=int,default=3); parser.add_argument("--dry-run",action="store_true")
    parser.add_argument("--verify-idempotency",type=int,metavar="SAMPLE_SIZE")
    args=parser.parse_args()
    if args.verify_idempotency: verify_idempotency(args.verify_idempotency)
    else: run(args.target,args.batch_size,args.delay,args.max_retries,args.dry_run)

if __name__ == "__main__": main()
