ALTER TABLE users ADD COLUMN IF NOT EXISTS bio TEXT NOT NULL DEFAULT '' CHECK(length(bio)<=500);
ALTER TABLE users ADD COLUMN IF NOT EXISTS share_activity BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE user_book ADD COLUMN IF NOT EXISTS is_public BOOLEAN NOT NULL DEFAULT FALSE;
-- Ratings now have an independent review lifecycle, not a shelf-status rule.
ALTER TABLE user_book DROP CONSTRAINT IF EXISTS user_book_check;

CREATE TABLE IF NOT EXISTS reader_follow (
    follower_id BIGINT NOT NULL REFERENCES users(user_id),
    followed_id BIGINT NOT NULL REFERENCES users(user_id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY(follower_id,followed_id), CHECK(follower_id<>followed_id)
);
CREATE INDEX IF NOT EXISTS idx_reader_follow_reverse ON reader_follow(followed_id,follower_id);

-- Reviews are independent of shelf membership. Keep the old rating column as a
-- read-only legacy archive; new ratings and their discovery consumer use this table.
CREATE TABLE IF NOT EXISTS book_review (
    review_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(user_id),
    book_id BIGINT NOT NULL REFERENCES books(book_id),
    rating INTEGER NOT NULL CHECK(rating BETWEEN 1 AND 5),
    text TEXT NOT NULL DEFAULT '' CHECK(length(text)<=2000),
    is_public BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(user_id,book_id)
);
INSERT INTO book_review(user_id,book_id,rating)
    SELECT user_id,book_id,rating FROM user_book WHERE rating IS NOT NULL
    ON CONFLICT(user_id,book_id) DO NOTHING;
CREATE INDEX IF NOT EXISTS idx_book_review_public ON book_review(book_id,review_id DESC) WHERE is_public;

CREATE TABLE IF NOT EXISTS review_like (
    review_id BIGINT NOT NULL REFERENCES book_review(review_id) ON DELETE CASCADE,
    user_id BIGINT NOT NULL REFERENCES users(user_id),
    PRIMARY KEY(review_id,user_id)
);
CREATE TABLE IF NOT EXISTS review_comment (
    comment_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    review_id BIGINT NOT NULL REFERENCES book_review(review_id) ON DELETE CASCADE,
    user_id BIGINT NOT NULL REFERENCES users(user_id),
    text TEXT NOT NULL CHECK(length(text) BETWEEN 1 AND 1000 AND btrim(text)<>''),
    request_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(review_id,user_id,request_id), UNIQUE(review_id,user_id,text)
);
CREATE INDEX IF NOT EXISTS idx_review_comment_page ON review_comment(review_id,comment_id DESC);

CREATE TABLE IF NOT EXISTS community_activity (
    activity_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(user_id),
    book_id BIGINT NOT NULL REFERENCES books(book_id),
    kind TEXT NOT NULL CHECK(kind IN ('SHELF_ADDED','READING_STARTED','BOOK_COMPLETED','REVIEW_PUBLISHED')),
    review_id BIGINT REFERENCES book_review(review_id) ON DELETE CASCADE,
    visible BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK((kind='REVIEW_PUBLISHED')=(review_id IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS idx_community_activity_reader ON community_activity(user_id,activity_id DESC) WHERE visible;

-- All shelf writers (including returned loans) share the same atomic publication
-- rules. Progress/date-only edits and repeated PUTs never produce duplicate posts.
CREATE OR REPLACE FUNCTION record_public_shelf_activity() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE sharing BOOLEAN;
BEGIN
    IF TG_OP='DELETE' THEN
        UPDATE community_activity SET visible=FALSE WHERE user_id=OLD.user_id AND book_id=OLD.book_id AND review_id IS NULL;
        RETURN OLD;
    END IF;
    IF NOT NEW.is_public THEN
        UPDATE community_activity SET visible=FALSE WHERE user_id=NEW.user_id AND book_id=NEW.book_id AND review_id IS NULL;
        RETURN NEW;
    END IF;
    IF TG_OP='INSERT' OR OLD.reading_status IS DISTINCT FROM NEW.reading_status THEN
        SELECT share_activity INTO sharing FROM users WHERE user_id=NEW.user_id FOR SHARE;
        IF sharing THEN
            INSERT INTO community_activity(user_id,book_id,kind) VALUES(NEW.user_id,NEW.book_id,
                CASE NEW.reading_status WHEN 'READ' THEN 'BOOK_COMPLETED' WHEN 'CURRENTLY_READING' THEN 'READING_STARTED' ELSE 'SHELF_ADDED' END);
        END IF;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER trg_public_shelf_activity AFTER INSERT OR UPDATE OR DELETE ON user_book
    FOR EACH ROW EXECUTE FUNCTION record_public_shelf_activity();

CREATE OR REPLACE FUNCTION record_public_review_activity() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE sharing BOOLEAN;
BEGIN
    IF NOT NEW.is_public THEN
        UPDATE community_activity SET visible=FALSE WHERE review_id=NEW.review_id;
    ELSIF TG_OP='INSERT' OR NOT OLD.is_public THEN
        SELECT share_activity INTO sharing FROM users WHERE user_id=NEW.user_id FOR SHARE;
        IF sharing THEN
            INSERT INTO community_activity(user_id,book_id,kind,review_id)
                VALUES(NEW.user_id,NEW.book_id,'REVIEW_PUBLISHED',NEW.review_id);
        END IF;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER trg_public_review_activity AFTER INSERT OR UPDATE ON book_review
    FOR EACH ROW EXECUTE FUNCTION record_public_review_activity();

CREATE OR REPLACE FUNCTION withdraw_public_activity() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT NEW.share_activity THEN
        UPDATE community_activity SET visible=FALSE WHERE user_id=NEW.user_id;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER trg_withdraw_public_activity AFTER UPDATE OF share_activity ON users
    FOR EACH ROW EXECUTE FUNCTION withdraw_public_activity();
