CREATE TABLE IF NOT EXISTS book_embedding (
    book_id BIGINT NOT NULL REFERENCES books(book_id) ON DELETE CASCADE,
    model_id TEXT NOT NULL,
    model_version TEXT NOT NULL,
    input_version TEXT NOT NULL,
    input_hash TEXT NOT NULL CHECK (input_hash ~ '^[0-9a-f]{64}$'),
    dimensions INTEGER NOT NULL CHECK (dimensions > 0),
    embedding REAL[] NOT NULL,
    source_metadata_updated_at TIMESTAMPTZ NOT NULL,
    prompt_tokens INTEGER CHECK (prompt_tokens IS NULL OR prompt_tokens >= 0),
    embedded_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (book_id, model_id, model_version),
    CHECK (array_ndims(embedding) = 1),
    CHECK (array_length(embedding, 1) = dimensions)
);

CREATE INDEX IF NOT EXISTS ix_book_embedding_model
    ON book_embedding (model_id, model_version, book_id);

