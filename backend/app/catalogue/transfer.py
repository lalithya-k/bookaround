"""Catalogue-only, versioned JSON transfer. No SQL dumps or private tables."""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path

from psycopg import sql
from psycopg.rows import dict_row
from pydantic import BaseModel, ConfigDict, Field

from app.database import get_connection
from app.discovery.embeddings import DIMENSIONS, INPUT_VERSION, MODEL_ID, MODEL_VERSION, validate_vector
from app.discovery.pipeline import build_book_input, hash_input
from app.migrations import migration_files


class Book(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    book_id: int = Field(gt=0)
    isbn: str | None
    title: str = Field(min_length=1)
    edition: str | None
    author: str | None
    page_length: int | None
    publication_year: int | None
    description: str | None
    authors: list[str]
    subjects: list[str]
    isbn_10: str | None
    isbn_13: str | None
    cover_url: str | None
    languages: list[str]
    external_source_id: str | None
    metadata_source: str
    is_manual: bool
    metadata_updated_at: datetime
    created_at: datetime


class Embedding(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    book_id: int = Field(gt=0)
    model_id: str
    model_version: str
    input_version: str
    input_hash: str
    dimensions: int
    embedding: list[float]
    source_metadata_updated_at: datetime
    prompt_tokens: int | None
    embedded_at: datetime


BOOK_COLUMNS = list(Book.model_fields)
EMBEDDING_COLUMNS = list(Embedding.model_fields)


def content_digest(payload):
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False, allow_nan=False).encode("utf-8")).hexdigest()


def validate_bundle(bundle):
    if set(bundle) != {"format", "payload", "sha256"} or bundle["format"] != "bookaround-catalogue-v1":
        raise ValueError("Unsupported catalogue bundle")
    payload = bundle["payload"]
    if set(payload) != {"books", "embeddings"} or content_digest(payload) != bundle["sha256"]:
        raise ValueError("Invalid bundle fields or checksum")
    # JSON validation permits ISO datetimes while retaining strict scalar types.
    books = [Book.model_validate_json(json.dumps(row)).model_dump() for row in payload["books"]]
    embeddings = [Embedding.model_validate_json(json.dumps(row)).model_dump() for row in payload["embeddings"]]
    indexed = {row["book_id"]: row for row in books}
    if not books or len(indexed) != len(books):
        raise ValueError("Empty catalogue or duplicate book IDs")
    seen = set()
    for row in embeddings:
        book = indexed.get(row["book_id"])
        if book is None or row["book_id"] in seen:
            raise ValueError("Orphan or duplicate embedding")
        if (row["model_id"], row["model_version"], row["input_version"], row["dimensions"]) != (
                MODEL_ID, MODEL_VERSION, INPUT_VERSION, DIMENSIONS):
            raise ValueError("Embedding model/input version mismatch")
        expected = hash_input(build_book_input(book["title"], book["authors"], book["subjects"], book["description"]))
        # Non-embedded metadata (for example page totals) can change later.
        # Use the same content-hash freshness rule as runtime retrieval.
        if row["input_hash"] != expected:
            raise ValueError("Stale embedding")
        validate_vector(row["embedding"])  # Validate without renormalizing stored floats.
        seen.add(row["book_id"])
    if seen != set(indexed):
        raise ValueError("Every exported book must have one current embedding")
    return books, embeddings


def export_bundle(conn, include_book_ids=()):
    with conn.cursor(row_factory=dict_row) as cursor:
        cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        cursor.execute(sql.SQL("SELECT {} FROM books WHERE metadata_source = 'OPEN_LIBRARY' OR book_id = ANY(%s) ORDER BY book_id").format(
            sql.SQL(",").join(map(sql.Identifier, BOOK_COLUMNS))), (list(include_book_ids),))
        books = cursor.fetchall()
        if not set(include_book_ids).issubset({row["book_id"] for row in books}):
            raise ValueError("An explicitly included book ID does not exist")
        cursor.execute(sql.SQL("SELECT {} FROM book_embedding WHERE book_id = ANY(%s) AND model_id=%s AND model_version=%s ORDER BY book_id").format(
            sql.SQL(",").join(map(sql.Identifier, EMBEDDING_COLUMNS))),
            ([row["book_id"] for row in books], MODEL_ID, MODEL_VERSION))
        embeddings = cursor.fetchall()
    payload = {"books": [Book(**row).model_dump(mode="json") for row in books],
               "embeddings": [Embedding(**row).model_dump(mode="json") for row in embeddings]}
    bundle = {"format": "bookaround-catalogue-v1", "payload": payload, "sha256": content_digest(payload)}
    validate_bundle(bundle)
    return bundle


def import_bundle(conn, bundle, *, dry_run=True):
    books, embeddings = validate_bundle(bundle)
    with conn.cursor() as cursor:
        cursor.execute("SELECT version FROM schema_migrations")
        if {row[0] for row in cursor.fetchall()} != {path.name for path in migration_files()}:
            raise ValueError("Target must have exactly the current migrations applied")
        cursor.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename <> 'schema_migrations' ORDER BY tablename")
        tables = [row[0] for row in cursor.fetchall()]
        # Block concurrent application writes until this transaction commits.
        cursor.execute(sql.SQL("LOCK TABLE {} IN EXCLUSIVE MODE").format(
            sql.SQL(",").join(sql.Identifier("public", name) for name in tables)))
        for name in tables:
            cursor.execute(sql.SQL("SELECT EXISTS(SELECT 1 FROM {})").format(sql.Identifier("public", name)))
            if cursor.fetchone()[0]:
                raise ValueError("Target must be a freshly migrated empty database; no merge or overwrite is supported")
        if not dry_run:
            for table, columns, rows in (("books", BOOK_COLUMNS, books), ("book_embedding", EMBEDDING_COLUMNS, embeddings)):
                statement = sql.SQL("INSERT INTO {} ({}) {} VALUES ({})").format(
                    sql.Identifier(table), sql.SQL(",").join(map(sql.Identifier, columns)),
                    sql.SQL("OVERRIDING SYSTEM VALUE") if table == "books" else sql.SQL(""),
                    sql.SQL(",").join(sql.Placeholder() for _ in columns))
                cursor.executemany(statement, [[row[column] for column in columns] for row in rows])
            cursor.execute(sql.SQL("ALTER TABLE books ALTER COLUMN book_id RESTART WITH {}").format(
                sql.Literal(max(row["book_id"] for row in books) + 1)))
    return {"books": len(books), "embeddings": len(embeddings), "dry_run": dry_run}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    export = commands.add_parser("export")
    export.add_argument("path", type=Path)
    export.add_argument("--include-book-id", type=int, action="append", default=[],
                        help="Explicitly include a reviewed non-Open-Library catalogue record; repeatable")
    load = commands.add_parser("import")
    load.add_argument("path", type=Path)
    load.add_argument("--apply", action="store_true", help="Write to a freshly migrated, empty target; default is dry-run")
    args = parser.parse_args()
    with get_connection() as conn:
        if args.command == "export":
            bundle = export_bundle(conn, args.include_book_id)
            args.path.parent.mkdir(parents=True, exist_ok=True)
            with args.path.open("x", encoding="utf-8") as output:
                json.dump(bundle, output, ensure_ascii=False, allow_nan=False)
            print(json.dumps({"books": len(bundle["payload"]["books"]), "embeddings": len(bundle["payload"]["embeddings"])}))
        else:
            bundle = json.loads(args.path.read_text(encoding="utf-8"))
            print(json.dumps(import_bundle(conn, bundle, dry_run=not args.apply)))


if __name__ == "__main__":
    main()
