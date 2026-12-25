ALTER TABLE borrow_transaction
    DROP CONSTRAINT IF EXISTS borrow_transaction_payment_status_check;

ALTER TABLE borrow_transaction
    ADD CONSTRAINT borrow_transaction_payment_status_check
    CHECK (payment_status IN (
        'NOT_REQUIRED', 'PENDING', 'ORDER_CREATED', 'VERIFIED', 'FAILED',
        'CANCELLED', 'REFUND_PENDING', 'REFUNDED', 'REFUND_FAILED'
    ));

CREATE TABLE IF NOT EXISTS payment_transaction (
    payment_transaction_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    loan_id BIGINT NOT NULL UNIQUE REFERENCES borrow_transaction(loan_id),
    provider TEXT NOT NULL DEFAULT 'RAZORPAY' CHECK (provider = 'RAZORPAY'),
    provider_order_id TEXT NOT NULL UNIQUE,
    provider_payment_id TEXT UNIQUE,
    provider_refund_id TEXT UNIQUE,
    amount_subunits BIGINT NOT NULL CHECK (amount_subunits > 0),
    currency TEXT NOT NULL DEFAULT 'INR' CHECK (currency = 'INR'),
    status TEXT NOT NULL CHECK (status IN (
        'ORDER_CREATED', 'FAILED', 'CAPTURED', 'CANCELLED',
        'REFUND_PENDING', 'REFUNDED', 'REFUND_FAILED'
    )),
    failure_code TEXT,
    failure_description TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    paid_at TIMESTAMPTZ,
    refunded_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS razorpay_webhook_event (
    event_id TEXT PRIMARY KEY,
    event_type TEXT NOT NULL,
    provider_order_id TEXT,
    provider_payment_id TEXT,
    received_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    processed_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS lender_earning (
    earning_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    loan_id BIGINT NOT NULL UNIQUE REFERENCES borrow_transaction(loan_id),
    lender_user_id BIGINT NOT NULL REFERENCES users(user_id),
    amount_subunits BIGINT NOT NULL CHECK (amount_subunits > 0),
    currency TEXT NOT NULL DEFAULT 'INR' CHECK (currency = 'INR'),
    status TEXT NOT NULL CHECK (status IN ('PENDING', 'AVAILABLE', 'REVERSED')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    available_at TIMESTAMPTZ,
    reversed_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS ix_payment_transaction_payment_id
    ON payment_transaction (provider_payment_id)
    WHERE provider_payment_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS ix_lender_earning_lender
    ON lender_earning (lender_user_id, created_at DESC);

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

    RETURN NEW;
END;
$$;
