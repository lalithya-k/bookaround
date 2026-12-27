from fastapi import APIRouter

from app.database import get_connection
from app.schemas.borrow import (
    BorrowDashboardResponse,
    BorrowDetailResponse,
    PublicUserSummary,
)
from app.security import CurrentUser


router = APIRouter(prefix="/dashboard", tags=["dashboard"])

DETAIL_SELECT = """
    SELECT
        bt.loan_id, bt.copy_id, bt.borrower_user_id, bt.status,
        bt.fee_charged, bt.requested_at, bt.requested_start_date,
        bt.requested_end_date, bt.payment_status, bt.start_date,
        bt.due_date, bt.returned_date,
        pc.status, pc.condition, pc.lending_days,
        b.book_id, b.isbn, b.title, b.author, pc.pickup_locality,
        EXISTS (
            SELECT 1 FROM borrow_conversation bc WHERE bc.loan_id = bt.loan_id
        ),
        owner.user_id, owner.username, owner.name,
        borrower.user_id, borrower.username, borrower.name, b.cover_url
    FROM borrow_transaction bt
    JOIN physical_copy pc ON pc.copy_id = bt.copy_id
    JOIN books b ON b.book_id = pc.book_id
    JOIN users owner ON owner.user_id = pc.owner_user_id
    JOIN users borrower ON borrower.user_id = bt.borrower_user_id
"""


def detail_response(row) -> BorrowDetailResponse:
    return BorrowDetailResponse(
        loan_id=row[0], copy_id=row[1], borrower_user_id=row[2], status=row[3],
        fee_charged=row[4], requested_at=row[5], requested_start_date=row[6],
        requested_end_date=row[7], payment_status=row[8], start_date=row[9],
        due_date=row[10], returned_date=row[11], copy_status=row[12],
        condition=row[13], lending_days=row[14], book_id=row[15], isbn=row[16],
        title=row[17], author=row[18], pickup_locality=row[19],
        has_conversation=row[20],
        cover_url=row[27],
        owner=PublicUserSummary(user_id=row[21], username=row[22], name=row[23]),
        borrower=PublicUserSummary(user_id=row[24], username=row[25], name=row[26]),
    )


def query_loans(user_id: int, role: str, statuses: list[str]):
    actor_column = {
        "borrowing": "bt.borrower_user_id",
        "lending": "pc.owner_user_id",
    }[role]
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                f"""
                {DETAIL_SELECT}
                WHERE {actor_column} = %s AND bt.status = ANY(%s)
                ORDER BY bt.requested_at DESC, bt.loan_id DESC
                """,
                (user_id, statuses),
            )
            return [detail_response(row) for row in cursor.fetchall()]


@router.get("/requests/incoming", response_model=list[BorrowDetailResponse])
def incoming_requests(current_user: CurrentUser):
    return query_loans(
        current_user.user_id,
        "lending",
        ["REQUESTED", "ACCEPTED", "READY_FOR_HANDOVER"],
    )


@router.get("/requests/outgoing", response_model=list[BorrowDetailResponse])
def outgoing_requests(current_user: CurrentUser):
    return query_loans(
        current_user.user_id,
        "borrowing",
        ["REQUESTED", "ACCEPTED", "READY_FOR_HANDOVER"],
    )


@router.get("/loans/active", response_model=BorrowDashboardResponse)
def active_loans(current_user: CurrentUser):
    statuses = ["ACTIVE", "RETURN_REQUESTED"]
    return BorrowDashboardResponse(
        borrowing=query_loans(current_user.user_id, "borrowing", statuses),
        lending=query_loans(current_user.user_id, "lending", statuses),
    )


@router.get("/loans/history", response_model=BorrowDashboardResponse)
def loan_history(current_user: CurrentUser):
    statuses = ["RETURNED", "REJECTED", "CANCELLED"]
    return BorrowDashboardResponse(
        borrowing=query_loans(current_user.user_id, "borrowing", statuses),
        lending=query_loans(current_user.user_id, "lending", statuses),
    )
