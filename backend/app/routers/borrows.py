from datetime import date, timedelta

from fastapi import APIRouter, HTTPException, status
from psycopg.errors import UniqueViolation

from app.database import get_connection
from app.schemas.borrow import BorrowRequestCreate, BorrowResponse
from app.security import CurrentUser


router = APIRouter(prefix="/borrows", tags=["borrows"])


def borrow_response(row) -> BorrowResponse:
    return BorrowResponse(
        loan_id=row[0],
        copy_id=row[1],
        borrower_user_id=row[2],
        status=row[3],
        fee_charged=row[4],
        requested_at=row[5],
        start_date=row[6],
        due_date=row[7],
        returned_date=row[8],
    )


@router.post("", status_code=status.HTTP_201_CREATED, response_model=BorrowResponse)
def request_borrow(borrow: BorrowRequestCreate, current_user: CurrentUser):
    try:
        with get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT owner_user_id, fee, available
                    FROM physical_copy
                    WHERE copy_id = %s
                    FOR SHARE
                    """,
                    (borrow.copy_id,),
                )
                copy = cursor.fetchone()

                if copy is None:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail="Copy not found",
                    )

                owner_user_id, fee, available = copy

                if not available:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="Copy is not available",
                    )

                if current_user.user_id == owner_user_id:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="You cannot borrow your own copy",
                    )

                cursor.execute(
                    """
                    INSERT INTO borrow_transaction (
                        copy_id,
                        borrower_user_id,
                        status,
                        fee_charged
                    )
                    VALUES (%s, %s, 'REQUESTED', %s)
                    RETURNING
                        loan_id,
                        copy_id,
                        borrower_user_id,
                        status,
                        fee_charged,
                        requested_at,
                        start_date,
                        due_date,
                        returned_date
                    """,
                    (borrow.copy_id, current_user.user_id, fee),
                )
                response = borrow_response(cursor.fetchone())

        return response
    except UniqueViolation:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You have already requested this copy",
        )


@router.post("/{loan_id}/accept", response_model=BorrowResponse)
def accept_borrow(loan_id: int, current_user: CurrentUser):
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    bt.copy_id,
                    bt.status,
                    pc.owner_user_id,
                    pc.available
                FROM borrow_transaction bt
                JOIN physical_copy pc ON pc.copy_id = bt.copy_id
                WHERE bt.loan_id = %s
                FOR UPDATE OF bt, pc
                """,
                (loan_id,),
            )
            borrow = cursor.fetchone()

            if borrow is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Borrow request not found",
                )

            copy_id, borrow_status, owner_user_id, available = borrow

            if current_user.user_id != owner_user_id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Only the copy owner can accept this request",
                )

            if borrow_status != "REQUESTED":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Borrow request is no longer pending",
                )

            if not available:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Copy is no longer available",
                )

            cursor.execute(
                "UPDATE borrow_transaction SET status = 'ACCEPTED' WHERE loan_id = %s",
                (loan_id,),
            )
            cursor.execute(
                """
                UPDATE borrow_transaction
                SET status = 'CANCELLED'
                WHERE copy_id = %s
                  AND loan_id <> %s
                  AND status = 'REQUESTED'
                """,
                (copy_id, loan_id),
            )
            cursor.execute(
                "UPDATE physical_copy SET available = FALSE WHERE copy_id = %s",
                (copy_id,),
            )
            cursor.execute(
                """
                SELECT
                    loan_id, copy_id, borrower_user_id, status, fee_charged,
                    requested_at, start_date, due_date, returned_date
                FROM borrow_transaction
                WHERE loan_id = %s
                """,
                (loan_id,),
            )
            response = borrow_response(cursor.fetchone())

    return response


@router.post("/{loan_id}/reject", response_model=BorrowResponse)
def reject_borrow(loan_id: int, current_user: CurrentUser):
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT bt.status, pc.owner_user_id
                FROM borrow_transaction bt
                JOIN physical_copy pc ON pc.copy_id = bt.copy_id
                WHERE bt.loan_id = %s
                FOR UPDATE OF bt
                """,
                (loan_id,),
            )
            borrow = cursor.fetchone()

            if borrow is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Borrow request not found",
                )

            if current_user.user_id != borrow[1]:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Only the copy owner can reject this request",
                )

            if borrow[0] != "REQUESTED":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Borrow request is no longer pending",
                )

            cursor.execute(
                """
                UPDATE borrow_transaction
                SET status = 'REJECTED'
                WHERE loan_id = %s
                RETURNING
                    loan_id, copy_id, borrower_user_id, status, fee_charged,
                    requested_at, start_date, due_date, returned_date
                """,
                (loan_id,),
            )
            response = borrow_response(cursor.fetchone())

    return response


@router.post("/{loan_id}/activate", response_model=BorrowResponse)
def activate_borrow(loan_id: int, current_user: CurrentUser):
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT bt.status, pc.owner_user_id, pc.lending_days
                FROM borrow_transaction bt
                JOIN physical_copy pc ON pc.copy_id = bt.copy_id
                WHERE bt.loan_id = %s
                FOR UPDATE OF bt
                """,
                (loan_id,),
            )
            borrow = cursor.fetchone()

            if borrow is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Borrow request not found",
                )

            if current_user.user_id != borrow[1]:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Only the copy owner can confirm handover",
                )

            if borrow[0] != "ACCEPTED":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Borrow request is not in accepted state",
                )

            start_date = date.today()
            due_date = start_date + timedelta(days=borrow[2])

            cursor.execute(
                """
                UPDATE borrow_transaction
                SET status = 'ACTIVE', start_date = %s, due_date = %s
                WHERE loan_id = %s
                RETURNING
                    loan_id, copy_id, borrower_user_id, status, fee_charged,
                    requested_at, start_date, due_date, returned_date
                """,
                (start_date, due_date, loan_id),
            )
            response = borrow_response(cursor.fetchone())

    return response


@router.post("/{loan_id}/return", response_model=BorrowResponse)
def return_borrow(loan_id: int, current_user: CurrentUser):
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT bt.copy_id, bt.status, pc.owner_user_id
                FROM borrow_transaction bt
                JOIN physical_copy pc ON pc.copy_id = bt.copy_id
                WHERE bt.loan_id = %s
                FOR UPDATE OF bt, pc
                """,
                (loan_id,),
            )
            borrow = cursor.fetchone()

            if borrow is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Loan not found",
                )

            copy_id, borrow_status, owner_user_id = borrow

            if current_user.user_id != owner_user_id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Only the copy owner can confirm receipt",
                )

            if borrow_status != "ACTIVE":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Loan is not active",
                )

            cursor.execute(
                """
                UPDATE borrow_transaction
                SET status = 'RETURNED', returned_date = CURRENT_DATE
                WHERE loan_id = %s
                RETURNING
                    loan_id, copy_id, borrower_user_id, status, fee_charged,
                    requested_at, start_date, due_date, returned_date
                """,
                (loan_id,),
            )
            response = borrow_response(cursor.fetchone())
            cursor.execute(
                "UPDATE physical_copy SET available = TRUE WHERE copy_id = %s",
                (copy_id,),
            )

    return response
