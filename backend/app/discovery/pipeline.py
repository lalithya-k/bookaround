import argparse
import hashlib
import json
import time
from dataclasses import dataclass

from app.database import get_connection
from app.discovery.embeddings import (
    DOCUMENT_PREFIX, INPUT_VERSION, MODEL_ID, MODEL_VERSION,
    EmbeddingAPIError, SarvamEmbeddingService,
)


MAX_INPUT_CHARACTERS = 12000


@dataclass
class BookInput:
    book_id: int
    text: str
    input_hash: str
    metadata_updated_at: object


def build_book_input(title, authors, subjects, description):
    clean_title = (title or "Untitled").strip()
    parts = []
    if authors: parts.append("Authors: " + ", ".join(authors))
    if subjects: parts.append("Subjects: " + ", ".join(subjects))
    if description and description.strip(): parts.append("Description: " + description.strip())
    body = "\n".join(parts) or "No additional metadata available."
    return (DOCUMENT_PREFIX.format(title=clean_title) + body)[:MAX_INPUT_CHARACTERS]


def hash_input(text):
    return hashlib.sha256(f"{INPUT_VERSION}\n{text}".encode("utf-8")).hexdigest()


def pending_books(limit=None):
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("""SELECT b.book_id,b.title,b.authors,b.subjects,b.description,b.metadata_updated_at,e.input_hash
                FROM books b LEFT JOIN book_embedding e ON e.book_id=b.book_id AND e.model_id=%s AND e.model_version=%s
                ORDER BY b.book_id""", (MODEL_ID, MODEL_VERSION))
            rows = cursor.fetchall()
    pending=[]; current=0
    for row in rows:
        text=build_book_input(row[1],row[2],row[3],row[4]); digest=hash_input(text)
        if row[6] == digest: current += 1; continue
        pending.append(BookInput(row[0],text,digest,row[5]))
        if limit and len(pending) >= limit: break
    return pending,current


def persist_batch(books, batch, elapsed_tokens=None):
    token_share = round(elapsed_tokens / len(books)) if elapsed_tokens is not None else None
    with get_connection() as conn:
        with conn.cursor() as cursor:
            for book,vector in zip(books,batch):
                cursor.execute("""INSERT INTO book_embedding
                    (book_id,model_id,model_version,input_version,input_hash,dimensions,embedding,source_metadata_updated_at,prompt_tokens)
                    VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT(book_id,model_id,model_version) DO UPDATE SET
                    input_version=EXCLUDED.input_version,input_hash=EXCLUDED.input_hash,dimensions=EXCLUDED.dimensions,
                    embedding=EXCLUDED.embedding,source_metadata_updated_at=EXCLUDED.source_metadata_updated_at,
                    prompt_tokens=EXCLUDED.prompt_tokens,embedded_at=CURRENT_TIMESTAMP""",
                    (book.book_id,MODEL_ID,MODEL_VERSION,INPUT_VERSION,book.input_hash,len(vector),vector,
                     book.metadata_updated_at,token_share))


def generate_embeddings(batch_size=64,max_retries=4,limit=None,service=None):
    service=service or SarvamEmbeddingService(); books,current=pending_books(limit)
    stats={"pending":len(books),"already_current":current,"embedded":0,"failed":0,"prompt_tokens":0}
    started=time.perf_counter()
    for offset in range(0,len(books),batch_size):
        batch_books=books[offset:offset+batch_size]
        for attempt in range(max_retries+1):
            try:
                result=service.embed([book.text for book in batch_books]); break
            except EmbeddingAPIError as exc:
                if not exc.retryable or attempt == max_retries:
                    stats["failed"] += len(batch_books); result=None; break
                time.sleep(min(2 ** attempt,8))
        if result is None: continue
        persist_batch(batch_books,result.vectors,result.prompt_tokens)
        stats["embedded"] += len(batch_books)
        stats["prompt_tokens"] += result.prompt_tokens or 0
        print(json.dumps({**stats,"elapsed_seconds":round(time.perf_counter()-started,2)}))
    stats["elapsed_seconds"]=round(time.perf_counter()-started,2)
    print(json.dumps({"summary":stats}))
    return stats


def main():
    parser=argparse.ArgumentParser(description="Generate resumable BookAround catalogue embeddings")
    parser.add_argument("--batch-size",type=int,default=64,choices=range(1,129))
    parser.add_argument("--max-retries",type=int,default=4)
    parser.add_argument("--limit",type=int)
    args=parser.parse_args(); generate_embeddings(args.batch_size,args.max_retries,args.limit)

if __name__ == "__main__": main()
