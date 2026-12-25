CREATE TABLE IF NOT EXISTS users (
    user_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    username TEXT NOT NULL UNIQUE CHECK (username ~ '^[a-z0-9_]+$'),
    name TEXT NOT NULL,
    latitude DOUBLE PRECISION CHECK (latitude BETWEEN -90 AND 90),
    longitude DOUBLE PRECISION CHECK (longitude BETWEEN -180 AND 180)
);

CREATE TABLE IF NOT EXISTS books (
    book_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    isbn TEXT UNIQUE,
    title TEXT NOT NULL,
    edition TEXT,
    author TEXT,
    page_length INTEGER CHECK (page_length > 0),
    publication_year INTEGER CHECK (publication_year > 0)
);

CREATE TABLE IF NOT EXISTS physical_copy (
    copy_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    owner_user_id BIGINT NOT NULL REFERENCES users(user_id),
    book_id BIGINT NOT NULL REFERENCES books(book_id),
    fee NUMERIC NOT NULL CHECK (fee >= 0),
    condition TEXT NOT NULL CHECK (
        condition IN ('POOR', 'FAIR', 'GOOD', 'VERY_GOOD', 'LIKE_NEW')
    ),
    available BOOLEAN NOT NULL DEFAULT TRUE,
    lending_days INTEGER NOT NULL DEFAULT 14 CHECK (lending_days > 0)
);

CREATE TABLE IF NOT EXISTS copy_image (
    image_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    copy_id BIGINT NOT NULL REFERENCES physical_copy(copy_id),
    image_key TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS user_book (
    user_id BIGINT NOT NULL REFERENCES users(user_id),
    book_id BIGINT NOT NULL REFERENCES books(book_id),
    reading_status TEXT NOT NULL CHECK (
        reading_status IN ('READ', 'CURRENTLY_READING', 'WANT_TO_READ')
    ),
    rating INTEGER CHECK (rating BETWEEN 1 AND 5),
    PRIMARY KEY (user_id, book_id),
    CHECK (rating IS NULL OR reading_status <> 'WANT_TO_READ')
);

CREATE TABLE IF NOT EXISTS borrow_transaction (
    loan_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    copy_id BIGINT NOT NULL REFERENCES physical_copy(copy_id),
    borrower_user_id BIGINT NOT NULL REFERENCES users(user_id),
    status TEXT NOT NULL CHECK (
        status IN (
            'REQUESTED', 'ACCEPTED', 'REJECTED',
            'CANCELLED', 'ACTIVE', 'RETURNED'
        )
    ),
    fee_charged NUMERIC NOT NULL CHECK (fee_charged >= 0),
    requested_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    start_date DATE,
    due_date DATE,
    returned_date DATE,
    CHECK (due_date IS NULL OR start_date IS NULL OR due_date >= start_date)
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_one_requested_copy_per_borrower
    ON borrow_transaction (copy_id, borrower_user_id)
    WHERE status = 'REQUESTED';
