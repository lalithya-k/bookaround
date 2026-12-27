from datetime import date

from fastapi import APIRouter, HTTPException, status
from psycopg.errors import UniqueViolation

from app.database import get_connection
from app.schemas.borrow import BorrowRequestCreate, BorrowResponse, HandoverPinVerification
from app.security import CurrentUser
from app.services.razorpay import (
    RazorpayAPIError,
    RazorpayConfigurationError,
    RazorpayService,
)
from app.services.coordination import (
    MAX_HANDOVER_PIN_ATTEMPTS,
    handover_pin_matches,
    new_handover_pin_nonce,
)


router = APIRouter(prefix="/borrows", tags=["borrows"])

BORROW_COLUMNS = """
    loan_id, copy_id, borrower_user_id, status, fee_charged, requested_at,
    requested_start_date, requested_end_date, payment_status,
    start_date, due_date, returned_date
"""


def borrow_response(row) -> BorrowResponse:
    return BorrowResponse(
        loan_id=row[0], copy_id=row[1], borrower_user_id=row[2], status=row[3],
        fee_charged=row[4], requested_at=row[5], requested_start_date=row[6],
        requested_end_date=row[7], payment_status=row[8], start_date=row[9],
        due_date=row[10], returned_date=row[11],
    )


def lock_copy_then_loan(cursor, loan_id: int):
    cursor.execute(
        "SELECT copy_id FROM borrow_transaction WHERE loan_id = %s", (loan_id,)
    )
    loan = cursor.fetchone()
    if loan is None:
        return None, None
    cursor.execute(
        """
        SELECT copy_id, owner_user_id, status, lending_days
        FROM physical_copy WHERE copy_id = %s FOR UPDATE
        """,
        (loan[0],),
    )
    copy = cursor.fetchone()
    cursor.execute(
        f"SELECT {BORROW_COLUMNS} FROM borrow_transaction WHERE loan_id = %s FOR UPDATE",
        (loan_id,),
    )
    return copy, cursor.fetchone()


def _cancel_paid_loan(cursor, loan_id: int, borrow) -> str:
    """Cancel or refund the provider transaction while the loan row is locked."""
    cursor.execute(
        """
        SELECT payment_transaction_id, provider_payment_id, amount_subunits, status
        FROM payment_transaction WHERE loan_id = %s FOR UPDATE
        """,
        (loan_id,),
    )
    payment = cursor.fetchone()
    if payment is None:
        return "CANCELLED"

    payment_id, provider_payment_id, amount_subunits, payment_status = payment
    if payment_status in {"CAPTURED", "REFUND_FAILED"}:
        if not provider_payment_id:
            raise HTTPException(status_code=409, detail="Captured payment identifier is missing")
        service = RazorpayService()
        try:
            refund = service.refund_payment(
                provider_payment_id, amount=amount_subunits, loan_id=loan_id
            )
        except RazorpayConfigurationError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except RazorpayAPIError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        if not isinstance(refund.get("id"), str) or refund.get("status") not in {
            "pending", "processed",
        }:
            raise HTTPException(status_code=502, detail="Razorpay returned an invalid refund")
        loan_payment_status = (
            "REFUNDED" if refund["status"] == "processed" else "REFUND_PENDING"
        )
        cursor.execute(
            """
            UPDATE payment_transaction
            SET provider_refund_id = %s, status = %s, updated_at = CURRENT_TIMESTAMP,
                refunded_at = CASE WHEN %s = 'REFUNDED' THEN CURRENT_TIMESTAMP ELSE refunded_at END
            WHERE payment_transaction_id = %s
            """,
            (refund["id"], loan_payment_status, loan_payment_status, payment_id),
        )
        cursor.execute(
            """
            UPDATE lender_earning
            SET status = 'REVERSED', reversed_at = COALESCE(reversed_at, CURRENT_TIMESTAMP)
            WHERE loan_id = %s AND status <> 'REVERSED'
            """,
            (loan_id,),
        )
        return loan_payment_status
    if payment_status in {"REFUND_PENDING", "REFUNDED"}:
        return payment_status

    cursor.execute(
        """
        UPDATE payment_transaction
        SET status = 'CANCELLED', updated_at = CURRENT_TIMESTAMP
        WHERE payment_transaction_id = %s
        """,
        (payment_id,),
    )
    return "CANCELLED"


@router.post("", status_code=status.HTTP_201_CREATED, response_model=BorrowResponse)
def request_borrow(borrow: BorrowRequestCreate, current_user: CurrentUser):
    try:
        with get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT owner_user_id, fee, status, lending_days
                    FROM physical_copy WHERE copy_id = %s FOR SHARE
                    """,
                    (borrow.copy_id,),
                )
                copy = cursor.fetchone()
                if copy is None:
                    raise HTTPException(status_code=404, detail="Copy not found")
                owner_user_id, fee, copy_status, lending_days = copy
                if copy_status != "AVAILABLE":
                    raise HTTPException(status_code=409, detail="Copy is not available")
                if current_user.user_id == owner_user_id:
                    raise HTTPException(status_code=400, detail="You cannot borrow your own copy")
                if (borrow.end_date - borrow.start_date).days > lending_days:
                    raise HTTPException(
                        status_code=422,
                        detail=f"Requested period exceeds the {lending_days}-day maximum",
                    )
                payment_status = "NOT_REQUIRED" if fee == 0 else "PENDING"
                cursor.execute(
                    f"""
                    INSERT INTO borrow_transaction (
                        copy_id, borrower_user_id, status, fee_charged,
                        requested_start_date, requested_end_date, payment_status
                    ) VALUES (%s, %s, 'REQUESTED', %s, %s, %s, %s)
                    RETURNING {BORROW_COLUMNS}
                    """,
                    (borrow.copy_id, current_user.user_id, fee,
                     borrow.start_date, borrow.end_date, payment_status),
                )
                response = borrow_response(cursor.fetchone())
        return response
    except UniqueViolation:
        raise HTTPException(status_code=409, detail="You have already requested this copy")


@router.post("/{loan_id}/accept", response_model=BorrowResponse)
def accept_borrow(loan_id: int, current_user: CurrentUser):
    try:
        with get_connection() as conn:
            with conn.cursor() as cursor:
                copy, borrow = lock_copy_then_loan(cursor, loan_id)
                if borrow is None:
                    raise HTTPException(status_code=404, detail="Borrow request not found")
                if current_user.user_id != copy[1]:
                    raise HTTPException(status_code=403, detail="Only the copy owner can accept this request")
                if borrow[3] != "REQUESTED":
                    raise HTTPException(status_code=409, detail="Borrow request is no longer pending")
                if copy[2] != "AVAILABLE":
                    raise HTTPException(status_code=409, detail="Copy is no longer available")
                if borrow[6] is None or borrow[7] is None:
                    raise HTTPException(
                        status_code=409,
                        detail="Legacy request has no agreed period; cancel and request again",
                    )

                accepted_status = "READY_FOR_HANDOVER" if borrow[4] == 0 else "ACCEPTED"
                pin_nonce = (
                    new_handover_pin_nonce()
                    if accepted_status == "READY_FOR_HANDOVER"
                    else None
                )
                cursor.execute(
                    "UPDATE physical_copy SET status = 'RESERVED', available = FALSE WHERE copy_id = %s",
                    (copy[0],),
                )
                cursor.execute(
                    f"""
                    UPDATE borrow_transaction
                    SET status = %s, handover_pin_nonce = %s,
                        handover_pin_attempts = 0, handover_pin_used_at = NULL
                    WHERE loan_id = %s RETURNING {BORROW_COLUMNS}
                    """,
                    (accepted_status, pin_nonce, loan_id),
                )
                response = borrow_response(cursor.fetchone())
                cursor.execute(
                    """
                    UPDATE borrow_transaction SET status = 'CANCELLED'
                    WHERE copy_id = %s AND loan_id <> %s AND status = 'REQUESTED'
                    """,
                    (copy[0], loan_id),
                )
        return response
    except UniqueViolation:
        raise HTTPException(status_code=409, detail="Another request already reserved this copy")


@router.post("/{loan_id}/reject", response_model=BorrowResponse)
def reject_borrow(loan_id: int, current_user: CurrentUser):
    with get_connection() as conn:
        with conn.cursor() as cursor:
            copy, borrow = lock_copy_then_loan(cursor, loan_id)
            if borrow is None:
                raise HTTPException(status_code=404, detail="Borrow request not found")
            if current_user.user_id != copy[1]:
                raise HTTPException(status_code=403, detail="Only the copy owner can reject this request")
            if borrow[3] != "REQUESTED":
                raise HTTPException(status_code=409, detail="Borrow request is no longer pending")
            cursor.execute(
                f"UPDATE borrow_transaction SET status = 'REJECTED' WHERE loan_id = %s RETURNING {BORROW_COLUMNS}",
                (loan_id,),
            )
            response = borrow_response(cursor.fetchone())
    return response


@router.post("/{loan_id}/cancel", response_model=BorrowResponse)
def cancel_borrow(loan_id: int, current_user: CurrentUser):
    with get_connection() as conn:
        with conn.cursor() as cursor:
            copy, borrow = lock_copy_then_loan(cursor, loan_id)
            if borrow is None:
                raise HTTPException(status_code=404, detail="Borrow request not found")
            if current_user.user_id not in {copy[1], borrow[2]}:
                raise HTTPException(status_code=403, detail="Only the borrower or copy owner can cancel this request")
            if borrow[3] not in {"REQUESTED", "ACCEPTED", "READY_FOR_HANDOVER"}:
                raise HTTPException(status_code=409, detail="This loan can no longer be cancelled")
            payment_status = borrow[8]
            if borrow[4] > 0:
                payment_status = _cancel_paid_loan(cursor, loan_id, borrow)
            cursor.execute(
                f"""
                UPDATE borrow_transaction SET status = 'CANCELLED', payment_status = %s
                WHERE loan_id = %s RETURNING {BORROW_COLUMNS}
                """,
                (payment_status, loan_id),
            )
            response = borrow_response(cursor.fetchone())
            if copy[2] == "RESERVED":
                cursor.execute(
                    "UPDATE physical_copy SET status = 'AVAILABLE', available = TRUE WHERE copy_id = %s",
                    (copy[0],),
                )
    return response


@router.post("/{loan_id}/handover", response_model=BorrowResponse)
@router.post("/{loan_id}/activate", response_model=BorrowResponse, include_in_schema=False)
def confirm_handover(
    loan_id: int,
    verification: HandoverPinVerification,
    current_user: CurrentUser,
):
    failure = None
    response = None
    with get_connection() as conn:
        with conn.cursor() as cursor:
            copy, borrow = lock_copy_then_loan(cursor, loan_id)
            if borrow is None:
                raise HTTPException(status_code=404, detail="Borrow request not found")
            if current_user.user_id != copy[1]:
                raise HTTPException(status_code=403, detail="Only the copy owner can confirm handover")
            if borrow[3] != "READY_FOR_HANDOVER":
                raise HTTPException(status_code=409, detail="Loan is not ready for handover")
            if borrow[8] not in {"NOT_REQUIRED", "VERIFIED"}:
                raise HTTPException(status_code=409, detail="Payment must be verified before handover")
            if not (borrow[6] <= date.today() <= borrow[7]):
                raise HTTPException(status_code=409, detail="Handover must occur during the agreed borrowing period")
            cursor.execute(
                """
                SELECT handover_pin_nonce, handover_pin_attempts, handover_pin_used_at
                FROM borrow_transaction WHERE loan_id = %s
                """,
                (loan_id,),
            )
            nonce, attempts, used_at = cursor.fetchone()
            if not nonce:
                raise HTTPException(status_code=409, detail="Handover PIN is not available")
            if used_at is not None:
                raise HTTPException(status_code=409, detail="Handover PIN was already used")
            if attempts >= MAX_HANDOVER_PIN_ATTEMPTS:
                raise HTTPException(
                    status_code=429,
                    detail="Handover PIN is locked after too many failed attempts",
                )
            if not handover_pin_matches(loan_id, nonce, verification.pin):
                attempts += 1
                cursor.execute(
                    """
                    UPDATE borrow_transaction SET handover_pin_attempts = %s
                    WHERE loan_id = %s
                    """,
                    (attempts, loan_id),
                )
                failure = HTTPException(
                    status_code=429 if attempts >= MAX_HANDOVER_PIN_ATTEMPTS else 400,
                    detail=(
                        "Handover PIN is locked after too many failed attempts"
                        if attempts >= MAX_HANDOVER_PIN_ATTEMPTS
                        else f"Incorrect handover PIN; {MAX_HANDOVER_PIN_ATTEMPTS - attempts} attempts remain"
                    ),
                )
            else:
                cursor.execute(
                    "UPDATE physical_copy SET status = 'BORROWED', available = FALSE WHERE copy_id = %s",
                    (copy[0],),
                )
                cursor.execute(
                    f"""
                    UPDATE borrow_transaction SET status = 'ACTIVE', start_date = CURRENT_DATE,
                        due_date = requested_end_date, handover_pin_used_at = CURRENT_TIMESTAMP
                    WHERE loan_id = %s RETURNING {BORROW_COLUMNS}
                    """,
                    (loan_id,),
                )
                response = borrow_response(cursor.fetchone())
    if failure:
        raise failure
    return response


@router.post("/{loan_id}/return-request", response_model=BorrowResponse)
def request_return(loan_id: int, current_user: CurrentUser):
    with get_connection() as conn:
        with conn.cursor() as cursor:
            _copy, borrow = lock_copy_then_loan(cursor, loan_id)
            if borrow is None:
                raise HTTPException(status_code=404, detail="Loan not found")
            if current_user.user_id != borrow[2]:
                raise HTTPException(status_code=403, detail="Only the borrower can initiate a return")
            if borrow[3] != "ACTIVE":
                raise HTTPException(status_code=409, detail="Loan is not active")
            cursor.execute(
                f"UPDATE borrow_transaction SET status = 'RETURN_REQUESTED' WHERE loan_id = %s RETURNING {BORROW_COLUMNS}",
                (loan_id,),
            )
            response = borrow_response(cursor.fetchone())
    return response


@router.post("/{loan_id}/return", response_model=BorrowResponse)
def confirm_return(loan_id: int, current_user: CurrentUser):
    with get_connection() as conn:
        with conn.cursor() as cursor:
            copy, borrow = lock_copy_then_loan(cursor, loan_id)
            if borrow is None:
                raise HTTPException(status_code=404, detail="Loan not found")
            if current_user.user_id != copy[1]:
                raise HTTPException(status_code=403, detail="Only the copy owner can confirm receipt")
            if borrow[3] != "RETURN_REQUESTED":
                raise HTTPException(status_code=409, detail="Return has not been requested")
            cursor.execute(
                f"""
                UPDATE borrow_transaction SET status = 'RETURNED', returned_date = CURRENT_DATE
                WHERE loan_id = %s RETURNING {BORROW_COLUMNS}
                """,
                (loan_id,),
            )
            response = borrow_response(cursor.fetchone())
            cursor.execute(
                "UPDATE physical_copy SET status = 'AVAILABLE', available = TRUE WHERE copy_id = %s",
                (copy[0],),
            )
            cursor.execute(
                """INSERT INTO user_book(user_id, book_id, reading_status, progress_pages,
                    progress_percent, started_on, completed_on)
                SELECT %s, book_id, 'READ', NULL, 100, %s, CURRENT_DATE
                FROM physical_copy WHERE copy_id = %s
                ON CONFLICT(user_id, book_id) DO UPDATE SET
                    reading_status='READ', progress_pages=NULL, progress_percent=100,
                    started_on=COALESCE(user_book.started_on, EXCLUDED.started_on),
                    completed_on=COALESCE(user_book.completed_on, EXCLUDED.completed_on),
                    updated_at=CURRENT_TIMESTAMP""",
                (borrow[2], borrow[9], copy[0]),
            )
            cursor.execute(
                """
                UPDATE lender_earning
                SET status = 'AVAILABLE', available_at = COALESCE(available_at, CURRENT_TIMESTAMP)
                WHERE loan_id = %s AND status = 'PENDING'
                """,
                (loan_id,),
            )
    return response
