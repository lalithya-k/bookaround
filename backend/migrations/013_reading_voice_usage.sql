-- Metadata only: no recordings, synthesized audio, transcripts or API secrets.
CREATE TABLE IF NOT EXISTS reading_voice_usage (
    usage_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(user_id),
    operation TEXT NOT NULL CHECK (operation IN ('transcribe','synthesize')),
    model TEXT NOT NULL,
    language_code TEXT NOT NULL,
    units DOUBLE PRECISION NOT NULL CHECK (units >= 0),
    estimated_cost_inr DOUBLE PRECISION NOT NULL CHECK (estimated_cost_inr >= 0),
    elapsed_ms DOUBLE PRECISION NOT NULL DEFAULT 0 CHECK (elapsed_ms >= 0),
    status TEXT NOT NULL CHECK (status IN ('pending','success','failed')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_reading_voice_usage_owner_time
    ON reading_voice_usage(user_id,created_at DESC);
