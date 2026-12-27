CREATE TABLE IF NOT EXISTS reading_conversation (
    conversation_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(user_id),
    book_id BIGINT NOT NULL REFERENCES books(book_id),
    revision INTEGER NOT NULL DEFAULT 0 CHECK (revision >= 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (user_id, book_id)
);

CREATE TABLE IF NOT EXISTS reading_exchange (
    exchange_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    conversation_id BIGINT NOT NULL REFERENCES reading_conversation(conversation_id) ON DELETE CASCADE,
    request_id UUID NOT NULL,
    user_message TEXT NOT NULL CHECK (length(user_message) BETWEEN 1 AND 2000),
    assistant_message TEXT NOT NULL CHECK (length(assistant_message) BETWEEN 1 AND 4000),
    familiarity TEXT NOT NULL CHECK (familiarity IN ('familiar', 'uncertain', 'unfamiliar')),
    prompt_version TEXT NOT NULL,
    total_tokens INTEGER NOT NULL CHECK (total_tokens >= 0),
    elapsed_ms DOUBLE PRECISION NOT NULL CHECK (elapsed_ms >= 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (conversation_id, request_id)
);
CREATE INDEX IF NOT EXISTS idx_reading_exchange_history
    ON reading_exchange (conversation_id, exchange_id DESC);
