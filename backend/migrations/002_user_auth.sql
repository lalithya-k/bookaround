ALTER TABLE users
    ADD COLUMN IF NOT EXISTS email TEXT,
    ADD COLUMN IF NOT EXISTS password_hash TEXT;

CREATE UNIQUE INDEX IF NOT EXISTS users_email_lower_unique
    ON users (LOWER(email))
    WHERE email IS NOT NULL;

DO $$
BEGIN
    ALTER TABLE users
        ADD CONSTRAINT users_email_normalized_check
        CHECK (email IS NULL OR email = LOWER(email));
EXCEPTION
    WHEN duplicate_object THEN NULL;
END
$$;

DO $$
BEGIN
    ALTER TABLE users
        ADD CONSTRAINT users_credentials_pair_check
        CHECK ((email IS NULL) = (password_hash IS NULL));
EXCEPTION
    WHEN duplicate_object THEN NULL;
END
$$;
