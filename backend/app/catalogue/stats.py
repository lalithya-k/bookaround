import json

from app.database import get_connection


def catalogue_stats():
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT metadata_source, COUNT(*) FROM books GROUP BY metadata_source ORDER BY metadata_source")
            sources = dict(cursor.fetchall())
            cursor.execute("""SELECT COUNT(*), COUNT(title),
                COUNT(*) FILTER (WHERE cardinality(authors) > 0), COUNT(description),
                COUNT(*) FILTER (WHERE cardinality(subjects) > 0), COUNT(isbn_10), COUNT(isbn_13),
                COUNT(cover_url), COUNT(publication_year),
                COUNT(*) FILTER (WHERE cardinality(languages) > 0), COUNT(external_source_id)
                FROM books WHERE metadata_source = 'OPEN_LIBRARY'""")
            row = cursor.fetchone()
            fields = ("total", "title", "authors", "description", "subjects", "isbn_10", "isbn_13",
                      "cover_url", "publication_year", "languages", "external_source_id")
            completeness = dict(zip(fields, row))
            total = completeness["total"] or 1
            completeness_percent = {key: round(value * 100 / total, 1) for key, value in completeness.items() if key != "total"}
            cursor.execute("""SELECT query_name, next_page, completed FROM catalogue_ingestion_checkpoint
                WHERE metadata_source = 'OPEN_LIBRARY' ORDER BY query_name""")
            checkpoints = [dict(query=row[0], next_page=row[1], completed=row[2]) for row in cursor.fetchall()]
            cursor.execute("SELECT COUNT(*) FROM physical_copy")
            copies = cursor.fetchone()[0]
            cursor.execute("SELECT COUNT(*) FROM borrow_transaction")
            loans = cursor.fetchone()[0]
    return {"sources": sources, "completeness": completeness,
            "completeness_percent": completeness_percent, "checkpoints": checkpoints,
            "physical_copies": copies, "loans": loans}


if __name__ == "__main__":
    print(json.dumps(catalogue_stats(), indent=2))
