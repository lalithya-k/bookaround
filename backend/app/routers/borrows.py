from fastapi import APIRouter, HTTPException, status
from datetime import date, timedelta

from app.database import get_connection
from app.schemas.borrow import BorrowRequestCreate, BorrowResponse


router = APIRouter(
    prefix="/borrows",
    tags=["borrows"]
)


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=BorrowResponse
)
def request_borrow(borrow: BorrowRequestCreate):

    with get_connection() as conn:
        with conn.cursor() as cursor:

            # Get the copy and its server-controlled information
            cursor.execute(
                """
                SELECT owner_user_id, fee, available
                FROM physical_copy
                WHERE copy_id = %s
                """,
                (borrow.copy_id,)
            )

            copy = cursor.fetchone()

            # Rule 1: Copy must exist
            if copy is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Copy not found"
                )

            owner_user_id = copy[0]
            fee = copy[1]
            available = copy[2]

            # Rule 2: Copy must be available
            if not available:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Copy is not available"
                )

            # Rule 3: You cannot borrow your own copy
            if borrow.borrower_user_id == owner_user_id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="You cannot borrow your own copy"
                )

            # Rule 4: Same borrower cannot have multiple
            # pending requests for the same copy
            cursor.execute(
                """
                SELECT loan_id
                FROM borrow_transaction
                WHERE copy_id = %s
                  AND borrower_user_id = %s
                  AND status = 'REQUESTED'
                """,
                (
                    borrow.copy_id,
                    borrow.borrower_user_id
                )
            )

            existing_request = cursor.fetchone()

            if existing_request is not None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="You have already requested this copy"
                )

            # Create the borrowing request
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
                (
                    borrow.copy_id,
                    borrow.borrower_user_id,
                    fee
                )
            )

            transaction = cursor.fetchone()

    return {
        "loan_id": transaction[0],
        "copy_id": transaction[1],
        "borrower_user_id": transaction[2],
        "status": transaction[3],
        "fee_charged": transaction[4],
        "requested_at": transaction[5],
        "start_date": transaction[6],
        "due_date": transaction[7],
        "returned_date": transaction[8],
    }

@router.post("/{loan_id}/accept", response_model=BorrowResponse)
def accept_borrow(loan_id: int):

    with get_connection() as conn:
        with conn.cursor() as cursor:

            # Find the request first
            cursor.execute(
                """
                SELECT copy_id, status
                FROM borrow_transaction
                WHERE loan_id = %s
                """,
                (loan_id,)
            )

            borrow = cursor.fetchone()

            if borrow is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Borrow request not found"
                )

            copy_id = borrow[0]

            if borrow[1] != "REQUESTED":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Borrow request is no longer pending"
                )

            # Lock this physical copy until our transaction finishes
            cursor.execute(
                """
                SELECT available
                FROM physical_copy
                WHERE copy_id = %s
                FOR UPDATE
                """,
                (copy_id,)
            )

            copy = cursor.fetchone()

            if not copy[0]:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Copy is no longer available"
                )

            # Accept this request
            cursor.execute(
                """
                UPDATE borrow_transaction
                SET status = 'ACCEPTED'
                WHERE loan_id = %s
                """,
                (loan_id,)
            )

            # Cancel other pending requests for this copy
            cursor.execute(
                """
                UPDATE borrow_transaction
                SET status = 'CANCELLED'
                WHERE copy_id = %s
                  AND loan_id <> %s
                  AND status = 'REQUESTED'
                """,
                (copy_id, loan_id)
            )

            # The copy can no longer be accepted by somebody else
            cursor.execute(
                """
                UPDATE physical_copy
                SET available = FALSE
                WHERE copy_id = %s
                """,
                (copy_id,)
            )

            cursor.execute(
                """
                SELECT
                    loan_id,
                    copy_id,
                    borrower_user_id,
                    status,
                    fee_charged,
                    requested_at,
                    start_date,
                    due_date
                FROM borrow_transaction
                WHERE loan_id = %s
                """,
                (loan_id,)
            )

            accepted_borrow = cursor.fetchone()

    return {
        "loan_id": accepted_borrow[0],
        "copy_id": accepted_borrow[1],
        "borrower_user_id": accepted_borrow[2],
        "status": accepted_borrow[3],
        "fee_charged": accepted_borrow[4],
        "requested_at": accepted_borrow[5],
        "start_date": accepted_borrow[6],
        "due_date": accepted_borrow[7],
    }

@router.post("/{loan_id}/reject", response_model=BorrowResponse)
def reject_borrow(loan_id: int):

    with get_connection() as conn:
        with conn.cursor() as cursor:

            cursor.execute(
                """
                UPDATE borrow_transaction
                SET status = 'REJECTED'
                WHERE loan_id = %s
                  AND status = 'REQUESTED'
                RETURNING
                    loan_id,
                    copy_id,
                    borrower_user_id,
                    status,
                    fee_charged,
                    requested_at,
                    start_date,
                    due_date
                """,
                (loan_id,)
            )

            rejected_borrow = cursor.fetchone()

            if rejected_borrow is None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Borrow request does not exist or is no longer pending"
                )

    return {
        "loan_id": rejected_borrow[0],
        "copy_id": rejected_borrow[1],
        "borrower_user_id": rejected_borrow[2],
        "status": rejected_borrow[3],
        "fee_charged": rejected_borrow[4],
        "requested_at": rejected_borrow[5],
        "start_date": rejected_borrow[6],
        "due_date": rejected_borrow[7],
    }

@router.post("/{loan_id}/activate", response_model=BorrowResponse)
def activate_borrow(loan_id: int):

    with get_connection() as conn:
        with conn.cursor() as cursor:

            cursor.execute(
                """
                SELECT bt.copy_id, pc.lending_days
                FROM borrow_transaction bt
                JOIN physical_copy pc
                    ON bt.copy_id = pc.copy_id
                WHERE bt.loan_id = %s
                  AND bt.status = 'ACCEPTED'
                """,
                (loan_id,)
            )

            result = cursor.fetchone()

            if result is None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Borrow request is not in accepted state"
                )

            copy_id, lending_days = result

            start_date = date.today()
            due_date = start_date + timedelta(days=lending_days)

            cursor.execute(
                """
                UPDATE borrow_transaction
                SET status = 'ACTIVE',
                    start_date = %s,
                    due_date = %s
                WHERE loan_id = %s
                RETURNING
                    loan_id,
                    copy_id,
                    borrower_user_id,
                    status,
                    fee_charged,
                    requested_at,
                    start_date,
                    due_date
                """,
                (start_date, due_date, loan_id)
            )

            active_borrow = cursor.fetchone()

    return {
        "loan_id": active_borrow[0],
        "copy_id": active_borrow[1],
        "borrower_user_id": active_borrow[2],
        "status": active_borrow[3],
        "fee_charged": active_borrow[4],
        "requested_at": active_borrow[5],
        "start_date": active_borrow[6],
        "due_date": active_borrow[7],
    }

@router.post("/{loan_id}/return", response_model=BorrowResponse)
def return_borrow(loan_id: int):

    with get_connection() as conn:
        with conn.cursor() as cursor:

            cursor.execute(
                """
                UPDATE borrow_transaction
                SET status = 'RETURNED'
                    returned_date = CURRENT_DATE
                WHERE loan_id = %s
                  AND status = 'ACTIVE'
                RETURNING
                    loan_id,
                    copy_id,
                    borrower_user_id,
                    status,
                    fee_charged,
                    requested_at,
                    start_date,
                    due_date
                """,
                (loan_id,)
            )

            returned_borrow = cursor.fetchone()

            if returned_borrow is None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Loan does not exist or is not active"
                )

            copy_id = returned_borrow[1]

            cursor.execute(
                """
                UPDATE physical_copy
                SET available = TRUE
                WHERE copy_id = %s
                """,
                (copy_id,)
            )

    return {
        "loan_id": returned_borrow[0],
        "copy_id": returned_borrow[1],
        "borrower_user_id": returned_borrow[2],
        "status": returned_borrow[3],
        "fee_charged": returned_borrow[4],
        "requested_at": returned_borrow[5],
        "start_date": returned_borrow[6],
        "due_date": returned_borrow[7],
    }