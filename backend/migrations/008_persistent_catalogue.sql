CREATE EXTENSION IF NOT EXISTS pg_trgm;

ALTER TABLE books
    ADD COLUMN IF NOT EXISTS description TEXT,
    ADD COLUMN IF NOT EXISTS authors TEXT[] NOT NULL DEFAULT '{}',
    ADD COLUMN IF NOT EXISTS subjects TEXT[] NOT NULL DEFAULT '{}',
    ADD COLUMN IF NOT EXISTS isbn_10 TEXT,
    ADD COLUMN IF NOT EXISTS isbn_13 TEXT,
    ADD COLUMN IF NOT EXISTS cover_url TEXT,
    ADD COLUMN IF NOT EXISTS languages TEXT[] NOT NULL DEFAULT '{}',
    ADD COLUMN IF NOT EXISTS external_source_id TEXT,
    ADD COLUMN IF NOT EXISTS metadata_source TEXT NOT NULL DEFAULT 'MANUAL',
    ADD COLUMN IF NOT EXISTS is_manual BOOLEAN NOT NULL DEFAULT TRUE,
    ADD COLUMN IF NOT EXISTS metadata_updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP;

UPDATE books SET
    authors = CASE WHEN author IS NULL OR BTRIM(author) = '' THEN '{}' ELSE ARRAY[BTRIM(author)] END,
    isbn_10 = CASE WHEN REGEXP_REPLACE(COALESCE(isbn, ''), '[^0-9Xx]', '', 'g') ~ '^[0-9]{9}[0-9Xx]$' THEN UPPER(REGEXP_REPLACE(isbn, '[^0-9Xx]', '', 'g')) END,
    isbn_13 = CASE WHEN REGEXP_REPLACE(COALESCE(isbn, ''), '[^0-9]', '', 'g') ~ '^[0-9]{13}$' THEN REGEXP_REPLACE(isbn, '[^0-9]', '', 'g') END
WHERE authors = '{}' OR (isbn_10 IS NULL AND isbn_13 IS NULL);

CREATE UNIQUE INDEX IF NOT EXISTS uq_books_isbn_10 ON books (isbn_10) WHERE isbn_10 IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_books_isbn_13 ON books (isbn_13) WHERE isbn_13 IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_books_source_identity ON books (metadata_source, external_source_id) WHERE external_source_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_books_title_trgm ON books USING GIN (title gin_trgm_ops);
CREATE INDEX IF NOT EXISTS ix_books_author_trgm ON books USING GIN (author gin_trgm_ops);
CREATE INDEX IF NOT EXISTS ix_books_subjects ON books USING GIN (subjects);
CREATE INDEX IF NOT EXISTS ix_books_catalogue_order ON books (title, book_id);
CREATE INDEX IF NOT EXISTS ix_physical_copy_book_status ON physical_copy (book_id, status);

CREATE TABLE IF NOT EXISTS catalogue_ingestion_checkpoint (
    metadata_source TEXT NOT NULL,
    query_name TEXT NOT NULL,
    next_page INTEGER NOT NULL DEFAULT 1 CHECK (next_page > 0),
    completed BOOLEAN NOT NULL DEFAULT FALSE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (metadata_source, query_name)
);
