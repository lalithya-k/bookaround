from datetime import date

from fastapi import APIRouter, HTTPException, status
from psycopg.errors import UniqueViolation

from app.database import get_connection
from app.schemas.borrow import BorrowRequestCreate, BorrowResponse
from app.security import CurrentUser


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
                cursor.execute(
                    "UPDATE physical_copy SET status = 'RESERVED', available = FALSE WHERE copy_id = %s",
                    (copy[0],),
                )
                cursor.execute(
                    f"UPDATE borrow_transaction SET status = %s WHERE loan_id = %s RETURNING {BORROW_COLUMNS}",
                    (accepted_status, loan_id),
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
            cursor.execute(
                f"UPDATE borrow_transaction SET status = 'CANCELLED' WHERE loan_id = %s RETURNING {BORROW_COLUMNS}",
                (loan_id,),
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
def confirm_handover(loan_id: int, current_user: CurrentUser):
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
                "UPDATE physical_copy SET status = 'BORROWED', available = FALSE WHERE copy_id = %s",
                (copy[0],),
            )
            cursor.execute(
                f"""
                UPDATE borrow_transaction SET status = 'ACTIVE', start_date = CURRENT_DATE,
                    due_date = requested_end_date
                WHERE loan_id = %s RETURNING {BORROW_COLUMNS}
                """,
                (loan_id,),
            )
            response = borrow_response(cursor.fetchone())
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
    return response
