CREATE TABLE IF NOT EXISTS reading_memory_checkpoint (
    conversation_id BIGINT PRIMARY KEY REFERENCES reading_conversation(conversation_id) ON DELETE CASCADE,
    last_exchange_id BIGINT NOT NULL DEFAULT 0,
    lease_token UUID,
    lease_until TIMESTAMPTZ,
    retry_after TIMESTAMPTZ,
    failure_count INTEGER NOT NULL DEFAULT 0,
    provider_calls INTEGER NOT NULL DEFAULT 0,
    total_tokens BIGINT NOT NULL DEFAULT 0,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_reading_conversation_identity
    ON reading_conversation(conversation_id,user_id,book_id);

CREATE TABLE IF NOT EXISTS reading_memory (
    memory_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(user_id),
    book_id BIGINT NOT NULL REFERENCES books(book_id),
    source_conversation_id BIGINT NOT NULL REFERENCES reading_conversation(conversation_id),
    source_exchange_id BIGINT REFERENCES reading_exchange(exchange_id) ON DELETE SET NULL,
    source_excerpt TEXT NOT NULL CHECK (length(source_excerpt) BETWEEN 20 AND 800),
    category TEXT NOT NULL CHECK (category IN ('PERSONAL_REFLECTION','KEY_TAKEAWAY','STORY_MEMORY','INTERESTING_IDEA')),
    text TEXT NOT NULL CHECK (length(text) BETWEEN 20 AND 800),
    normalized_text TEXT NOT NULL,
    text_hash TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    is_edited BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    last_revisited_at TIMESTAMPTZ,
    UNIQUE (user_id, book_id, text_hash),
    FOREIGN KEY (source_conversation_id,user_id,book_id)
        REFERENCES reading_conversation(conversation_id,user_id,book_id)
);
CREATE INDEX IF NOT EXISTS idx_reading_memory_owner_book ON reading_memory(user_id,book_id,memory_id DESC);
CREATE INDEX IF NOT EXISTS idx_reading_memory_resurface ON reading_memory(user_id,created_at,last_revisited_at);
