-- A valid 1,000-character Unicode comment can exceed a B-tree text key's byte
-- limit. Use a compact fingerprint only for same-reader/review duplicate checks.
-- This is not a cryptographic protection or an authorization mechanism.
CREATE UNIQUE INDEX IF NOT EXISTS idx_review_comment_duplicate_key
    ON review_comment(review_id,user_id,md5(text));
ALTER TABLE review_comment DROP CONSTRAINT IF EXISTS review_comment_review_id_user_id_text_key;
