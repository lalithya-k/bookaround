ALTER TABLE users
    ADD COLUMN IF NOT EXISTS location_name TEXT;

ALTER TABLE users
    DROP CONSTRAINT IF EXISTS users_location_name_check;

ALTER TABLE users
    ADD CONSTRAINT users_location_name_check
    CHECK (location_name IS NULL OR LENGTH(BTRIM(location_name)) BETWEEN 2 AND 160);
