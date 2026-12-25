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

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS borrow_transaction_integrity_trigger
    ON borrow_transaction;

CREATE TRIGGER borrow_transaction_integrity_trigger
    BEFORE INSERT OR UPDATE ON borrow_transaction
    FOR EACH ROW EXECUTE FUNCTION enforce_borrow_transaction_integrity();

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

DROP TRIGGER IF EXISTS physical_copy_integrity_trigger
    ON physical_copy;

CREATE TRIGGER physical_copy_integrity_trigger
    BEFORE UPDATE ON physical_copy
    FOR EACH ROW EXECUTE FUNCTION enforce_physical_copy_integrity();
