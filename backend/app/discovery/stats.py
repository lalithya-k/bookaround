import json

from app.database import get_connection
from app.discovery.embeddings import MODEL_ID, MODEL_VERSION
from app.discovery.pipeline import pending_books


def embedding_stats():
    pending,current=pending_books()
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) FROM books"); total=cursor.fetchone()[0]
            cursor.execute("""SELECT COUNT(*),COUNT(DISTINCT book_id),MIN(dimensions),MAX(dimensions),
                COALESCE(SUM(prompt_tokens),0),MIN(embedded_at),MAX(embedded_at)
                FROM book_embedding WHERE model_id=%s AND model_version=%s""",(MODEL_ID,MODEL_VERSION))
            row=cursor.fetchone()
            cursor.execute("SELECT pg_total_relation_size(%s::regclass)",( "book_embedding",)); storage=cursor.fetchone()[0]
    return {"catalogue_books":total,"embedded_rows":row[0],"unique_books":row[1],"current_hashes":current,
            "pending_or_stale":len(pending),"coverage_percent":round(row[1]*100/total,2) if total else 0,
            "dimensions":{"min":row[2],"max":row[3]},"stored_prompt_tokens":row[4],
            "first_embedded_at":row[5].isoformat() if row[5] else None,"last_embedded_at":row[6].isoformat() if row[6] else None,
            "table_bytes":storage,"model_id":MODEL_ID,"model_version":MODEL_VERSION}


if __name__ == "__main__": print(json.dumps(embedding_stats(),indent=2))
