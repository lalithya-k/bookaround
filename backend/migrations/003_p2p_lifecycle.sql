ALTER TABLE physical_copy
    ADD COLUMN IF NOT EXISTS status TEXT;

UPDATE physical_copy pc
SET status = CASE
    WHEN EXISTS (
        SELECT 1 FROM borrow_transaction bt
        WHERE bt.copy_id = pc.copy_id AND bt.status = 'ACTIVE'
    ) THEN 'BORROWED'
    WHEN EXISTS (
        SELECT 1 FROM borrow_transaction bt
        WHERE bt.copy_id = pc.copy_id AND bt.status = 'ACCEPTED'
    ) THEN 'RESERVED'
    WHEN pc.available THEN 'AVAILABLE'
    ELSE 'UNLISTED'
END
WHERE status IS NULL;

ALTER TABLE physical_copy
    ALTER COLUMN status SET DEFAULT 'AVAILABLE',
    ALTER COLUMN status SET NOT NULL;

DO $$
BEGIN
    ALTER TABLE physical_copy
        ADD CONSTRAINT physical_copy_status_check
        CHECK (status IN ('AVAILABLE', 'RESERVED', 'BORROWED', 'UNLISTED'));
EXCEPTION
    WHEN duplicate_object THEN NULL;
END
$$;

DO $$
BEGIN
    ALTER TABLE physical_copy
        ADD CONSTRAINT physical_copy_availability_matches_status_check
        CHECK (available = (status = 'AVAILABLE'));
EXCEPTION
    WHEN duplicate_object THEN NULL;
END
$$;

ALTER TABLE borrow_transaction
    ADD COLUMN IF NOT EXISTS requested_start_date DATE,
    ADD COLUMN IF NOT EXISTS requested_end_date DATE,
    ADD COLUMN IF NOT EXISTS payment_status TEXT NOT NULL DEFAULT 'NOT_REQUIRED';

UPDATE borrow_transaction
SET payment_status = CASE
    WHEN fee_charged = 0 THEN 'NOT_REQUIRED'
    WHEN status IN ('ACTIVE', 'RETURNED') THEN 'VERIFIED'
    ELSE 'PENDING'
END;

ALTER TABLE borrow_transaction
    DROP CONSTRAINT IF EXISTS borrow_transaction_status_check;

ALTER TABLE borrow_transaction
    ADD CONSTRAINT borrow_transaction_status_check
    CHECK (
        status IN (
            'REQUESTED', 'ACCEPTED', 'READY_FOR_HANDOVER', 'REJECTED',
            'CANCELLED', 'ACTIVE', 'RETURN_REQUESTED', 'RETURNED'
        )
    );

DO $$
BEGIN
    ALTER TABLE borrow_transaction
        ADD CONSTRAINT borrow_transaction_requested_dates_check
        CHECK (
            (requested_start_date IS NULL AND requested_end_date IS NULL)
            OR (
                requested_start_date IS NOT NULL
                AND requested_end_date IS NOT NULL
                AND requested_end_date > requested_start_date
            )
        );
EXCEPTION
    WHEN duplicate_object THEN NULL;
END
$$;

DO $$
BEGIN
    ALTER TABLE borrow_transaction
        ADD CONSTRAINT borrow_transaction_payment_status_check
        CHECK (payment_status IN ('NOT_REQUIRED', 'PENDING', 'VERIFIED', 'FAILED'));
EXCEPTION
    WHEN duplicate_object THEN NULL;
END
$$;

CREATE UNIQUE INDEX IF NOT EXISTS uq_one_reserved_or_active_loan_per_copy
    ON borrow_transaction (copy_id)
    WHERE status IN (
        'ACCEPTED', 'READY_FOR_HANDOVER', 'ACTIVE', 'RETURN_REQUESTED'
    );
