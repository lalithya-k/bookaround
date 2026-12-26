import argparse
import json
import sys
import time

from app.database import get_connection
from app.discovery.embeddings import MODEL_ID, MODEL_VERSION, SarvamEmbeddingService


def semantic_search(query,limit=10,service=None):
    if not query or not query.strip(): raise ValueError("Query cannot be empty")
    service=service or SarvamEmbeddingService(); started=time.perf_counter(); query_vector=service.embed_query(query)
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("""SELECT b.book_id,b.title,b.authors,e.embedding FROM book_embedding e
                JOIN books b ON b.book_id=e.book_id WHERE e.model_id=%s AND e.model_version=%s""",(MODEL_ID,MODEL_VERSION))
            rows=cursor.fetchall()
    scored=[(sum(a*b for a,b in zip(query_vector,row[3])),row[0],row[1],row[2] or []) for row in rows]
    results=[{"score":round(score,6),"book_id":book_id,"title":title,"authors":authors}
             for score,book_id,title,authors in sorted(scored,reverse=True)[:limit]]
    return {"query":query,"searched":len(rows),"elapsed_ms":round((time.perf_counter()-started)*1000,2),"results":results}


def main():
    if hasattr(sys.stdout, "reconfigure"): sys.stdout.reconfigure(encoding="utf-8")
    parser=argparse.ArgumentParser(description="Audit exact semantic retrieval")
    parser.add_argument("query"); parser.add_argument("--limit",type=int,default=10)
    args=parser.parse_args(); print(json.dumps(semantic_search(args.query,args.limit),indent=2,ensure_ascii=False))

if __name__ == "__main__": main()
