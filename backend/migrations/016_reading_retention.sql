-- Preserve existing saved memories; new extracted candidates require reader approval.
ALTER TABLE reading_memory ADD COLUMN state TEXT NOT NULL DEFAULT 'SAVED'
    CHECK (state IN ('SUGGESTED','SAVED','DISMISSED'));
ALTER TABLE reading_memory ADD COLUMN next_review_at TIMESTAMPTZ;
ALTER TABLE reading_memory ADD COLUMN review_count INTEGER NOT NULL DEFAULT 0 CHECK (review_count >= 0);
ALTER TABLE reading_memory ADD COLUMN review_stage INTEGER NOT NULL DEFAULT 0 CHECK (review_stage BETWEEN 0 AND 4);
UPDATE reading_memory SET next_review_at=COALESCE(last_revisited_at,created_at)+INTERVAL '1 day';
ALTER TABLE reading_memory ALTER COLUMN next_review_at SET DEFAULT CURRENT_TIMESTAMP+INTERVAL '1 day';
CREATE INDEX idx_reading_memory_due ON reading_memory(user_id,next_review_at) WHERE state='SAVED';

-- A review starts with a prompt, not the saved reflection. The due snapshot prevents
-- replay/concurrent/manual completions from moving a later schedule.
CREATE TABLE reading_memory_revisit (
    revisit_id UUID PRIMARY KEY,
    memory_id BIGINT NOT NULL REFERENCES reading_memory(memory_id) ON DELETE CASCADE,
    due_snapshot TIMESTAMPTZ,
    revealed_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    started_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX idx_reading_revisit_memory ON reading_memory_revisit(memory_id);
ALTER TABLE reading_exchange ADD COLUMN mode TEXT NOT NULL DEFAULT 'discuss'
    CHECK (mode IN ('discuss','recall','reflect','revisit'));
ALTER TABLE reading_voice_usage DROP CONSTRAINT reading_voice_usage_operation_check;
ALTER TABLE reading_voice_usage ADD CHECK (operation IN ('transcribe','synthesize','translate','identify'));
