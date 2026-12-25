from fastapi import APIRouter, HTTPException, Query, status

from app.database import get_connection
from app.schemas.borrow import PublicUserSummary
from app.schemas.coordination import (
    CoordinationResponse,
    MessageCreate,
    MessageResponse,
)
from app.security import CurrentUser
from app.services.coordination import (
    MAX_HANDOVER_PIN_ATTEMPTS,
    derive_handover_pin,
    new_handover_pin_nonce,
)


router = APIRouter(prefix="/borrows", tags=["coordination"])

COORDINATION_SELECT = """
    SELECT bc.conversation_id, bt.loan_id, bt.status, bt.borrower_user_id,
           pc.owner_user_id, pc.pickup_locality, pc.pickup_details,
           bt.handover_pin_nonce, bt.handover_pin_attempts,
           bt.handover_pin_used_at, bt.payment_status
    FROM borrow_transaction bt
    JOIN physical_copy pc ON pc.copy_id = bt.copy_id
    LEFT JOIN borrow_conversation bc ON bc.loan_id = bt.loan_id
    WHERE bt.loan_id = %s
"""


def _authorized_coordination(cursor, loan_id: int, user_id: int, *, lock=False):
    cursor.execute(
        COORDINATION_SELECT + (" FOR UPDATE OF bt" if lock else ""),
        (loan_id,),
    )
    coordination = cursor.fetchone()
    if coordination is None:
        raise HTTPException(status_code=404, detail="Loan not found")
    if user_id not in {coordination[3], coordination[4]}:
        raise HTTPException(
            status_code=403,
            detail="Only the borrower and lender can access this conversation",
        )
    if coordination[0] is None:
        raise HTTPException(
            status_code=409,
            detail="Coordination becomes available after the request is accepted",
        )
    return coordination


def _next_action(coordination, user_id: int) -> str:
    loan_status = coordination[2]
    borrower_id, owner_id, payment_status = coordination[3], coordination[4], coordination[10]
    is_borrower = user_id == borrower_id
    if loan_status == "ACCEPTED":
        if is_borrower and payment_status in {"PENDING", "ORDER_CREATED", "FAILED"}:
            return "Complete payment, then coordinate the handover here."
        return "Wait for verified payment before arranging handover."
    if loan_status == "READY_FOR_HANDOVER":
        return (
            "Share the one-time PIN with the lender only when you receive the book."
            if is_borrower
            else "Meet the borrower and enter their one-time PIN to activate the loan."
        )
    if loan_status == "ACTIVE":
        return (
            "Use this conversation to arrange the return, then start the return request."
            if is_borrower
            else "Use this conversation to agree when and where the book will be returned."
        )
    if loan_status == "RETURN_REQUESTED":
        return (
            "Return the book at the agreed location and wait for receipt confirmation."
            if is_borrower
            else "Confirm receipt only after the physical book has been returned."
        )
    return "This transaction is closed. The conversation remains available for reference."


def _messages(cursor, conversation_id: int, after_message_id: int):
    cursor.execute(
        """
        SELECT bm.message_id, bm.content, bm.sent_at,
               u.user_id, u.username, u.name
        FROM borrow_message bm
        JOIN users u ON u.user_id = bm.sender_user_id
        WHERE bm.conversation_id = %s AND bm.message_id > %s
        ORDER BY bm.message_id
        """,
        (conversation_id, after_message_id),
    )
    return [
        MessageResponse(
            message_id=row[0],
            content=row[1],
            sent_at=row[2],
            sender=PublicUserSummary(user_id=row[3], username=row[4], name=row[5]),
        )
        for row in cursor.fetchall()
    ]


@router.get("/{loan_id}/coordination", response_model=CoordinationResponse)
def get_coordination(
    loan_id: int,
    current_user: CurrentUser,
    after_message_id: int = Query(default=0, ge=0),
):
    with get_connection() as conn:
        with conn.cursor() as cursor:
            coordination = _authorized_coordination(
                cursor, loan_id, current_user.user_id, lock=True
            )
            if coordination[2] == "READY_FOR_HANDOVER" and not coordination[7]:
                nonce = new_handover_pin_nonce()
                cursor.execute(
                    """
                    UPDATE borrow_transaction
                    SET handover_pin_nonce = %s, handover_pin_attempts = 0,
                        handover_pin_used_at = NULL
                    WHERE loan_id = %s
                    """,
                    (nonce, loan_id),
                )
                coordination = (*coordination[:7], nonce, 0, None, coordination[10])

            handover_pin = None
            if (
                current_user.user_id == coordination[3]
                and coordination[2] == "READY_FOR_HANDOVER"
                and coordination[7]
                and coordination[9] is None
            ):
                handover_pin = derive_handover_pin(loan_id, coordination[7])

            messages = _messages(cursor, coordination[0], after_message_id)
            response = CoordinationResponse(
                conversation_id=coordination[0],
                loan_id=coordination[1],
                loan_status=coordination[2],
                pickup_locality=coordination[5],
                pickup_details=coordination[6],
                handover_pin=handover_pin,
                pin_attempts_remaining=(
                    max(0, MAX_HANDOVER_PIN_ATTEMPTS - coordination[8])
                    if coordination[2] == "READY_FOR_HANDOVER"
                    else None
                ),
                pin_used=coordination[9] is not None,
                next_action=_next_action(coordination, current_user.user_id),
                messages=messages,
            )
    return response


@router.post(
    "/{loan_id}/messages",
    response_model=MessageResponse,
    status_code=status.HTTP_201_CREATED,
)
def send_message(loan_id: int, message: MessageCreate, current_user: CurrentUser):
    with get_connection() as conn:
        with conn.cursor() as cursor:
            coordination = _authorized_coordination(
                cursor, loan_id, current_user.user_id, lock=True
            )
            if coordination[2] not in {
                "ACCEPTED", "READY_FOR_HANDOVER", "ACTIVE", "RETURN_REQUESTED"
            }:
                raise HTTPException(
                    status_code=409, detail="This conversation is read-only"
                )
            cursor.execute(
                """
                INSERT INTO borrow_message (conversation_id, sender_user_id, content)
                VALUES (%s, %s, %s)
                RETURNING message_id, content, sent_at
                """,
                (coordination[0], current_user.user_id, message.content),
            )
            created = cursor.fetchone()
            response = MessageResponse(
                message_id=created[0],
                content=created[1],
                sent_at=created[2],
                sender=PublicUserSummary(
                    user_id=current_user.user_id,
                    username=current_user.username,
                    name=current_user.name,
                ),
            )
    return response
