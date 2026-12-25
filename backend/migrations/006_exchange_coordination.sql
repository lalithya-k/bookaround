ALTER TABLE physical_copy
    ADD COLUMN IF NOT EXISTS pickup_locality TEXT,
    ADD COLUMN IF NOT EXISTS pickup_details TEXT;

ALTER TABLE physical_copy
    DROP CONSTRAINT IF EXISTS physical_copy_pickup_location_check;

ALTER TABLE physical_copy
    ADD CONSTRAINT physical_copy_pickup_location_check
    CHECK (
        (pickup_locality IS NULL AND pickup_details IS NULL)
        OR (
            LENGTH(BTRIM(pickup_locality)) BETWEEN 2 AND 120
            AND LENGTH(BTRIM(pickup_details)) BETWEEN 5 AND 500
        )
    );

ALTER TABLE borrow_transaction
    ADD COLUMN IF NOT EXISTS handover_pin_nonce TEXT,
    ADD COLUMN IF NOT EXISTS handover_pin_attempts SMALLINT NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS handover_pin_used_at TIMESTAMPTZ;

ALTER TABLE borrow_transaction
    DROP CONSTRAINT IF EXISTS borrow_transaction_handover_pin_attempts_check;

ALTER TABLE borrow_transaction
    ADD CONSTRAINT borrow_transaction_handover_pin_attempts_check
    CHECK (handover_pin_attempts BETWEEN 0 AND 5);

CREATE TABLE IF NOT EXISTS borrow_conversation (
    conversation_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    loan_id BIGINT NOT NULL UNIQUE REFERENCES borrow_transaction(loan_id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS borrow_message (
    message_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    conversation_id BIGINT NOT NULL REFERENCES borrow_conversation(conversation_id),
    sender_user_id BIGINT NOT NULL REFERENCES users(user_id),
    content TEXT NOT NULL CHECK (LENGTH(BTRIM(content)) BETWEEN 1 AND 1000),
    sent_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS ix_borrow_message_conversation
    ON borrow_message (conversation_id, message_id);

INSERT INTO borrow_conversation (loan_id)
SELECT loan_id
FROM borrow_transaction
WHERE status IN (
    'ACCEPTED', 'READY_FOR_HANDOVER', 'ACTIVE', 'RETURN_REQUESTED', 'RETURNED'
)
ON CONFLICT (loan_id) DO NOTHING;

CREATE OR REPLACE FUNCTION create_borrow_conversation_after_acceptance()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    IF OLD.status = 'REQUESTED'
       AND NEW.status IN ('ACCEPTED', 'READY_FOR_HANDOVER') THEN
        INSERT INTO borrow_conversation (loan_id)
        VALUES (NEW.loan_id)
        ON CONFLICT (loan_id) DO NOTHING;
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS borrow_conversation_after_acceptance_trigger
    ON borrow_transaction;

CREATE TRIGGER borrow_conversation_after_acceptance_trigger
    AFTER UPDATE ON borrow_transaction
    FOR EACH ROW EXECUTE FUNCTION create_borrow_conversation_after_acceptance();

CREATE OR REPLACE FUNCTION enforce_borrow_transaction_integrity()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    maximum_days INTEGER;
BEGIN
    IF TG_OP = 'UPDATE' AND OLD.status IS DISTINCT FROM NEW.status THEN
        IF NOT (CASE OLD.status
            WHEN 'REQUESTED' THEN NEW.status IN (
                'ACCEPTED', 'READY_FOR_HANDOVER', 'REJECTED', 'CANCELLED'
            )
            WHEN 'ACCEPTED' THEN NEW.status IN ('READY_FOR_HANDOVER', 'CANCELLED')
            WHEN 'READY_FOR_HANDOVER' THEN NEW.status IN ('ACTIVE', 'CANCELLED')
            WHEN 'ACTIVE' THEN NEW.status = 'RETURN_REQUESTED'
            WHEN 'RETURN_REQUESTED' THEN NEW.status = 'RETURNED'
            ELSE FALSE
        END) THEN
            RAISE EXCEPTION 'invalid borrow transition: % -> %', OLD.status, NEW.status
                USING ERRCODE = '23514';
        END IF;
    END IF;

    IF TG_OP = 'INSERT' THEN
        IF NEW.requested_start_date IS NULL OR NEW.requested_end_date IS NULL THEN
            RAISE EXCEPTION 'new borrow requests require start and end dates'
                USING ERRCODE = '23514';
        END IF;
        IF NEW.requested_start_date < CURRENT_DATE THEN
            RAISE EXCEPTION 'borrow start date cannot be in the past'
                USING ERRCODE = '23514';
        END IF;
    END IF;

    IF NEW.requested_start_date IS NOT NULL THEN
        SELECT lending_days INTO maximum_days
        FROM physical_copy
        WHERE copy_id = NEW.copy_id;

        IF NEW.requested_end_date - NEW.requested_start_date > maximum_days THEN
            RAISE EXCEPTION 'requested period exceeds copy lending limit'
                USING ERRCODE = '23514';
        END IF;
    END IF;

    IF NEW.fee_charged > 0
       AND NEW.status IN ('READY_FOR_HANDOVER', 'ACTIVE', 'RETURN_REQUESTED', 'RETURNED')
       AND NEW.payment_status <> 'VERIFIED' THEN
        RAISE EXCEPTION 'paid loan requires verified payment before handover'
            USING ERRCODE = '23514';
    END IF;

    IF TG_OP = 'UPDATE'
       AND OLD.status = 'READY_FOR_HANDOVER'
       AND NEW.status = 'ACTIVE'
       AND NEW.handover_pin_used_at IS NULL THEN
        RAISE EXCEPTION 'handover PIN must be verified before activation'
            USING ERRCODE = '23514';
    END IF;

    RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION enforce_physical_copy_integrity()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    IF OLD.status IN ('RESERVED', 'BORROWED')
       AND (
           OLD.fee IS DISTINCT FROM NEW.fee
           OR OLD.condition IS DISTINCT FROM NEW.condition
           OR OLD.lending_days IS DISTINCT FROM NEW.lending_days
           OR OLD.pickup_locality IS DISTINCT FROM NEW.pickup_locality
           OR OLD.pickup_details IS DISTINCT FROM NEW.pickup_details
       ) THEN
        RAISE EXCEPTION 'reserved or borrowed copies cannot be modified'
            USING ERRCODE = '23514';
    END IF;

    IF OLD.status IS DISTINCT FROM NEW.status
       AND NOT (CASE OLD.status
           WHEN 'AVAILABLE' THEN NEW.status IN ('RESERVED', 'UNLISTED')
           WHEN 'RESERVED' THEN NEW.status IN ('BORROWED', 'AVAILABLE')
           WHEN 'BORROWED' THEN NEW.status = 'AVAILABLE'
           WHEN 'UNLISTED' THEN NEW.status = 'AVAILABLE'
           ELSE FALSE
       END) THEN
        RAISE EXCEPTION 'invalid copy transition: % -> %', OLD.status, NEW.status
            USING ERRCODE = '23514';
    END IF;

    RETURN NEW;
END;
$$;
