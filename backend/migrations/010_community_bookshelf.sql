ALTER TABLE user_book
    ADD COLUMN IF NOT EXISTS progress_pages INTEGER,
    ADD COLUMN IF NOT EXISTS progress_percent NUMERIC(5, 2),
    ADD COLUMN IF NOT EXISTS started_on DATE,
    ADD COLUMN IF NOT EXISTS completed_on DATE,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP;

ALTER TABLE user_book DROP CONSTRAINT IF EXISTS user_book_progress_pages_check;
ALTER TABLE user_book ADD CONSTRAINT user_book_progress_pages_check
    CHECK (progress_pages IS NULL OR progress_pages >= 0);

ALTER TABLE user_book DROP CONSTRAINT IF EXISTS user_book_progress_percent_check;
ALTER TABLE user_book ADD CONSTRAINT user_book_progress_percent_check
    CHECK (progress_percent IS NULL OR progress_percent BETWEEN 0 AND 100);

ALTER TABLE user_book DROP CONSTRAINT IF EXISTS user_book_progress_mode_check;
ALTER TABLE user_book ADD CONSTRAINT user_book_progress_mode_check
    CHECK (progress_pages IS NULL OR progress_percent IS NULL);

ALTER TABLE user_book DROP CONSTRAINT IF EXISTS user_book_reading_dates_check;
ALTER TABLE user_book ADD CONSTRAINT user_book_reading_dates_check
    CHECK (completed_on IS NULL OR started_on IS NULL OR completed_on >= started_on);

CREATE INDEX IF NOT EXISTS idx_user_book_user_status_updated
    ON user_book (user_id, reading_status, updated_at DESC);

