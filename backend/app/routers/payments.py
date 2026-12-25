import json
from decimal import Decimal

from fastapi import APIRouter, Header, HTTPException, Request, status
from psycopg.errors import UniqueViolation

from app.database import get_connection
from app.routers.borrowing import BORROW_COLUMNS, borrow_response, lock_copy_then_loan
from app.schemas.payment import (
    LenderEarningResponse,
    PaymentCompletionResponse,
    PaymentHistoryResponse,
    PaymentOrderResponse,
    PaymentVerificationRequest,
    WebhookResponse,
)
from app.security import CurrentUser
from app.services.razorpay import (
    RazorpayAPIError,
    RazorpayConfigurationError,
    RazorpayService,
)
from app.services.coordination import new_handover_pin_nonce


router = APIRouter(prefix="/payments", tags=["payments"])

PAYMENT_COLUMNS = """
    payment_transaction_id, loan_id, provider_order_id, provider_payment_id,
    provider_refund_id, amount_subunits, currency, status, failure_code,
    failure_description, created_at, paid_at, refunded_at
"""


def _provider_error(exc: Exception) -> HTTPException:
    if isinstance(exc, RazorpayConfigurationError):
        return HTTPException(status_code=503, detail=str(exc))
    return HTTPException(status_code=502, detail=str(exc))


def _amount_subunits(fee: Decimal) -> int:
    subunits = fee * 100
    if subunits != subunits.to_integral_value() or subunits <= 0:
        raise HTTPException(
            status_code=409,
            detail="Rental fee must be a positive amount with at most two decimal places",
        )
    return int(subunits)


def _order_response(loan_id: int, payment, key_id: str) -> PaymentOrderResponse:
    return PaymentOrderResponse(
        loan_id=loan_id,
        key_id=key_id,
        order_id=payment[2],
        amount=payment[5],
        currency=payment[6],
        status=payment[7],
    )


def _validate_provider_payment(payment: dict, stored_payment) -> None:
    if (
        payment.get("order_id") != stored_payment[2]
        or payment.get("amount") != stored_payment[5]
        or payment.get("currency") != stored_payment[6]
        or payment.get("status") != "captured"
    ):
        raise HTTPException(
            status_code=409,
            detail="Razorpay payment does not match the accepted loan",
        )


def _record_captured_payment(cursor, copy, borrow, payment, provider_payment_id: str):
    cursor.execute(
        """
        UPDATE payment_transaction
        SET provider_payment_id = %s, status = 'CAPTURED', failure_code = NULL,
            failure_description = NULL, paid_at = COALESCE(paid_at, CURRENT_TIMESTAMP),
            updated_at = CURRENT_TIMESTAMP
        WHERE payment_transaction_id = %s
        """,
        (provider_payment_id, payment[0]),
    )

    if borrow[3] == "ACCEPTED":
        cursor.execute(
            """
            UPDATE borrow_transaction
            SET status = 'READY_FOR_HANDOVER', payment_status = 'VERIFIED',
                handover_pin_nonce = %s, handover_pin_attempts = 0,
                handover_pin_used_at = NULL
            WHERE loan_id = %s
            """,
            (new_handover_pin_nonce(), borrow[0]),
        )
    elif borrow[3] in {"READY_FOR_HANDOVER", "ACTIVE", "RETURN_REQUESTED", "RETURNED"}:
        cursor.execute(
            "UPDATE borrow_transaction SET payment_status = 'VERIFIED' WHERE loan_id = %s",
            (borrow[0],),
        )
    else:
        return False

    cursor.execute(
        """
        INSERT INTO lender_earning (
            loan_id, lender_user_id, amount_subunits, currency, status
        ) VALUES (%s, %s, %s, %s, 'PENDING')
        ON CONFLICT (loan_id) DO NOTHING
        """,
        (borrow[0], copy[1], payment[5], payment[6]),
    )
    return True


def _refund_captured_payment(cursor, loan_id: int, payment, service: RazorpayService):
    if payment[7] == "REFUNDED":
        return "REFUNDED"
    if not payment[3]:
        raise HTTPException(status_code=409, detail="Captured payment identifier is missing")
    try:
        refund = service.refund_payment(
            payment[3], amount=payment[5], loan_id=loan_id
        )
    except (RazorpayAPIError, RazorpayConfigurationError) as exc:
        raise _provider_error(exc) from exc

    refund_id = refund.get("id")
    refund_status = refund.get("status")
    if not isinstance(refund_id, str) or refund_status not in {"pending", "processed"}:
        raise HTTPException(status_code=502, detail="Razorpay returned an invalid refund")
    transaction_status = "REFUNDED" if refund_status == "processed" else "REFUND_PENDING"
    payment_status = transaction_status
    cursor.execute(
        """
        UPDATE payment_transaction
        SET provider_refund_id = %s, status = %s, updated_at = CURRENT_TIMESTAMP,
            refunded_at = CASE WHEN %s = 'REFUNDED' THEN CURRENT_TIMESTAMP ELSE refunded_at END
        WHERE payment_transaction_id = %s
        """,
        (refund_id, transaction_status, transaction_status, payment[0]),
    )
    cursor.execute(
        "UPDATE borrow_transaction SET payment_status = %s WHERE loan_id = %s",
        (payment_status, loan_id),
    )
    cursor.execute(
        """
        UPDATE lender_earning
        SET status = 'REVERSED', reversed_at = COALESCE(reversed_at, CURRENT_TIMESTAMP)
        WHERE loan_id = %s AND status <> 'REVERSED'
        """,
        (loan_id,),
    )
    return transaction_status


@router.post("/loans/{loan_id}/order", response_model=PaymentOrderResponse)
def create_payment_order(loan_id: int, current_user: CurrentUser):
    service = RazorpayService()
    try:
        service._require_api_credentials()
    except RazorpayConfigurationError as exc:
        raise _provider_error(exc) from exc

    with get_connection() as conn:
        with conn.cursor() as cursor:
            _copy, borrow = lock_copy_then_loan(cursor, loan_id)
            if borrow is None:
                raise HTTPException(status_code=404, detail="Loan not found")
            if borrow[2] != current_user.user_id:
                raise HTTPException(status_code=403, detail="Only the borrower can pay for this loan")
            if borrow[3] != "ACCEPTED" or borrow[4] <= 0:
                raise HTTPException(status_code=409, detail="Loan is not awaiting payment")

            cursor.execute(
                f"SELECT {PAYMENT_COLUMNS} FROM payment_transaction WHERE loan_id = %s FOR UPDATE",
                (loan_id,),
            )
            existing = cursor.fetchone()
            if existing:
                if existing[7] in {"CAPTURED", "REFUND_PENDING", "REFUNDED"}:
                    raise HTTPException(status_code=409, detail="Loan payment is already complete")
                cursor.execute(
                    """
                    UPDATE payment_transaction
                    SET status = 'ORDER_CREATED', updated_at = CURRENT_TIMESTAMP
                    WHERE payment_transaction_id = %s
                    RETURNING """ + PAYMENT_COLUMNS,
                    (existing[0],),
                )
                payment = cursor.fetchone()
                cursor.execute(
                    "UPDATE borrow_transaction SET payment_status = 'ORDER_CREATED' WHERE loan_id = %s",
                    (loan_id,),
                )
                return _order_response(loan_id, payment, service.key_id)

            amount = _amount_subunits(borrow[4])
            try:
                order = service.create_order(
                    amount=amount,
                    receipt=f"bookaround-loan-{loan_id}",
                    loan_id=loan_id,
                )
            except (RazorpayAPIError, RazorpayConfigurationError) as exc:
                raise _provider_error(exc) from exc
            if (
                not isinstance(order.get("id"), str)
                or order.get("amount") != amount
                or order.get("currency") != "INR"
                or order.get("status") != "created"
            ):
                raise HTTPException(status_code=502, detail="Razorpay returned an invalid order")

            cursor.execute(
                f"""
                INSERT INTO payment_transaction (
                    loan_id, provider_order_id, amount_subunits, currency, status
                ) VALUES (%s, %s, %s, 'INR', 'ORDER_CREATED')
                RETURNING {PAYMENT_COLUMNS}
                """,
                (loan_id, order["id"], amount),
            )
            payment = cursor.fetchone()
            cursor.execute(
                "UPDATE borrow_transaction SET payment_status = 'ORDER_CREATED' WHERE loan_id = %s",
                (loan_id,),
            )
    return _order_response(loan_id, payment, service.key_id)


@router.post("/loans/{loan_id}/verify", response_model=PaymentCompletionResponse)
def verify_payment(
    loan_id: int,
    verification: PaymentVerificationRequest,
    current_user: CurrentUser,
):
    service = RazorpayService()
    with get_connection() as conn:
        with conn.cursor() as cursor:
            copy, borrow = lock_copy_then_loan(cursor, loan_id)
            if borrow is None:
                raise HTTPException(status_code=404, detail="Loan not found")
            if borrow[2] != current_user.user_id:
                raise HTTPException(status_code=403, detail="Only the borrower can verify payment")
            cursor.execute(
                f"SELECT {PAYMENT_COLUMNS} FROM payment_transaction WHERE loan_id = %s FOR UPDATE",
                (loan_id,),
            )
            payment = cursor.fetchone()
            if payment is None:
                raise HTTPException(status_code=409, detail="Create a payment order first")
            if verification.razorpay_order_id != payment[2]:
                raise HTTPException(status_code=400, detail="Payment order does not match")
            try:
                valid_signature = service.verify_checkout_signature(
                    order_id=payment[2],
                    payment_id=verification.razorpay_payment_id,
                    signature=verification.razorpay_signature,
                )
            except RazorpayConfigurationError as exc:
                raise _provider_error(exc) from exc
            if not valid_signature:
                raise HTTPException(status_code=400, detail="Invalid Razorpay payment signature")

            if payment[7] == "CAPTURED" and payment[3] == verification.razorpay_payment_id:
                cursor.execute(
                    f"SELECT {BORROW_COLUMNS} FROM borrow_transaction WHERE loan_id = %s",
                    (loan_id,),
                )
                return PaymentCompletionResponse(
                    loan=borrow_response(cursor.fetchone()),
                    payment_status="CAPTURED",
                    message="Payment was already verified",
                )

            try:
                provider_payment = service.fetch_payment(verification.razorpay_payment_id)
                if provider_payment.get("status") == "authorized":
                    provider_payment = service.capture_payment(
                        verification.razorpay_payment_id, amount=payment[5]
                    )
            except (RazorpayAPIError, RazorpayConfigurationError) as exc:
                raise _provider_error(exc) from exc
            _validate_provider_payment(provider_payment, payment)

            if borrow[3] == "CANCELLED":
                cursor.execute(
                    """
                    UPDATE payment_transaction
                    SET provider_payment_id = %s, status = 'CAPTURED',
                        paid_at = COALESCE(paid_at, CURRENT_TIMESTAMP),
                        updated_at = CURRENT_TIMESTAMP
                    WHERE payment_transaction_id = %s
                    """,
                    (verification.razorpay_payment_id, payment[0]),
                )
                payment = (*payment[:3], verification.razorpay_payment_id, *payment[4:])
                refund_status = _refund_captured_payment(cursor, loan_id, payment, service)
                cursor.execute(
                    f"SELECT {BORROW_COLUMNS} FROM borrow_transaction WHERE loan_id = %s",
                    (loan_id,),
                )
                return PaymentCompletionResponse(
                    loan=borrow_response(cursor.fetchone()),
                    payment_status=refund_status,
                    message="Loan was cancelled; the payment refund was initiated",
                )
            if borrow[3] not in {"ACCEPTED", "READY_FOR_HANDOVER"}:
                raise HTTPException(status_code=409, detail="Loan cannot accept payment now")

            _record_captured_payment(
                cursor, copy, borrow, payment, verification.razorpay_payment_id
            )
            cursor.execute(
                f"SELECT {BORROW_COLUMNS} FROM borrow_transaction WHERE loan_id = %s",
                (loan_id,),
            )
            completed_loan = borrow_response(cursor.fetchone())
    return PaymentCompletionResponse(
        loan=completed_loan,
        payment_status="CAPTURED",
        message="Payment verified. The loan is ready for handover.",
    )


@router.post("/loans/{loan_id}/refund", response_model=PaymentCompletionResponse)
def retry_failed_refund(loan_id: int, current_user: CurrentUser):
    """Retry a provider refund that failed after a pre-handover cancellation."""
    service = RazorpayService()
    with get_connection() as conn:
        with conn.cursor() as cursor:
            copy, borrow = lock_copy_then_loan(cursor, loan_id)
            if borrow is None:
                raise HTTPException(status_code=404, detail="Loan not found")
            if current_user.user_id not in {copy[1], borrow[2]}:
                raise HTTPException(status_code=403, detail="Only a loan participant can retry its refund")
            if borrow[3] != "CANCELLED":
                raise HTTPException(status_code=409, detail="Only a cancelled loan can be refunded")
            cursor.execute(
                f"SELECT {PAYMENT_COLUMNS} FROM payment_transaction WHERE loan_id = %s FOR UPDATE",
                (loan_id,),
            )
            payment = cursor.fetchone()
            if payment is None or payment[7] not in {
                "CAPTURED", "REFUND_FAILED", "REFUND_PENDING", "REFUNDED",
            }:
                raise HTTPException(status_code=409, detail="Loan has no refundable captured payment")
            if payment[7] in {"REFUND_PENDING", "REFUNDED"}:
                refund_status = payment[7]
                message = "Refund is already being processed" if payment[7] == "REFUND_PENDING" else "Payment was already refunded"
            else:
                refund_status = _refund_captured_payment(cursor, loan_id, payment, service)
                message = "Refund retry was accepted by Razorpay"
            cursor.execute(
                f"SELECT {BORROW_COLUMNS} FROM borrow_transaction WHERE loan_id = %s",
                (loan_id,),
            )
            completed_loan = borrow_response(cursor.fetchone())
    return PaymentCompletionResponse(
        loan=completed_loan,
        payment_status=refund_status,
        message=message,
    )


def _payment_entity(payload: dict) -> dict:
    entity = payload.get("payload", {}).get("payment", {}).get("entity", {})
    return entity if isinstance(entity, dict) else {}


def _refund_entity(payload: dict) -> dict:
    entity = payload.get("payload", {}).get("refund", {}).get("entity", {})
    return entity if isinstance(entity, dict) else {}


@router.post("/webhooks/razorpay", response_model=WebhookResponse)
async def razorpay_webhook(
    request: Request,
    x_razorpay_signature: str | None = Header(default=None),
    x_razorpay_event_id: str | None = Header(default=None),
):
    body = await request.body()
    if not x_razorpay_signature or not x_razorpay_event_id:
        raise HTTPException(status_code=400, detail="Missing Razorpay webhook headers")
    service = RazorpayService()
    try:
        valid = service.verify_webhook_signature(body, x_razorpay_signature)
    except RazorpayConfigurationError as exc:
        raise _provider_error(exc) from exc
    if not valid:
        raise HTTPException(status_code=400, detail="Invalid Razorpay webhook signature")
    try:
        payload = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail="Invalid webhook payload") from exc
    event_type = payload.get("event")
    if not isinstance(event_type, str):
        raise HTTPException(status_code=400, detail="Webhook event type is missing")

    payment_entity = _payment_entity(payload)
    refund_entity = _refund_entity(payload)
    order_id = payment_entity.get("order_id")
    payment_id = payment_entity.get("id") or refund_entity.get("payment_id")

    try:
        with get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO razorpay_webhook_event (
                        event_id, event_type, provider_order_id, provider_payment_id
                    ) VALUES (%s, %s, %s, %s)
                    ON CONFLICT (event_id) DO NOTHING
                    RETURNING event_id
                    """,
                    (x_razorpay_event_id, event_type, order_id, payment_id),
                )
                if cursor.fetchone() is None:
                    return WebhookResponse(status="duplicate")

                if order_id:
                    cursor.execute(
                        "SELECT loan_id FROM payment_transaction WHERE provider_order_id = %s",
                        (order_id,),
                    )
                elif payment_id:
                    cursor.execute(
                        "SELECT loan_id FROM payment_transaction WHERE provider_payment_id = %s",
                        (payment_id,),
                    )
                else:
                    return WebhookResponse(status="ignored")
                found = cursor.fetchone()
                if found is None:
                    return WebhookResponse(status="ignored")
                loan_id = found[0]
                copy, borrow = lock_copy_then_loan(cursor, loan_id)
                cursor.execute(
                    f"SELECT {PAYMENT_COLUMNS} FROM payment_transaction WHERE loan_id = %s FOR UPDATE",
                    (loan_id,),
                )
                payment = cursor.fetchone()

                if event_type == "payment.captured":
                    _validate_provider_payment(payment_entity, payment)
                    if borrow[3] == "CANCELLED":
                        cursor.execute(
                            """
                            UPDATE payment_transaction
                            SET provider_payment_id = %s, status = 'CAPTURED',
                                paid_at = COALESCE(paid_at, CURRENT_TIMESTAMP),
                                updated_at = CURRENT_TIMESTAMP
                            WHERE payment_transaction_id = %s
                            """,
                            (payment_entity["id"], payment[0]),
                        )
                        payment = (*payment[:3], payment_entity["id"], *payment[4:])
                        _refund_captured_payment(cursor, loan_id, payment, service)
                    else:
                        _record_captured_payment(
                            cursor, copy, borrow, payment, payment_entity["id"]
                        )
                elif event_type == "payment.failed" and payment[7] not in {
                    "CAPTURED", "REFUND_PENDING", "REFUNDED"
                }:
                    error = payment_entity.get("error_code")
                    description = payment_entity.get("error_description")
                    cursor.execute(
                        """
                        UPDATE payment_transaction
                        SET provider_payment_id = %s, status = 'FAILED', failure_code = %s,
                            failure_description = %s, updated_at = CURRENT_TIMESTAMP
                        WHERE payment_transaction_id = %s
                        """,
                        (payment_entity.get("id"), error, description, payment[0]),
                    )
                    if borrow[3] == "ACCEPTED":
                        cursor.execute(
                            "UPDATE borrow_transaction SET payment_status = 'FAILED' WHERE loan_id = %s",
                            (loan_id,),
                        )
                elif event_type in {"refund.processed", "refund.failed"}:
                    refund_id = refund_entity.get("id")
                    if event_type == "refund.processed":
                        transaction_status, loan_payment_status = "REFUNDED", "REFUNDED"
                    else:
                        transaction_status, loan_payment_status = "REFUND_FAILED", "REFUND_FAILED"
                    cursor.execute(
                        """
                        UPDATE payment_transaction
                        SET provider_refund_id = COALESCE(%s, provider_refund_id), status = %s,
                            updated_at = CURRENT_TIMESTAMP,
                            refunded_at = CASE WHEN %s = 'REFUNDED' THEN CURRENT_TIMESTAMP ELSE refunded_at END
                        WHERE payment_transaction_id = %s
                        """,
                        (refund_id, transaction_status, transaction_status, payment[0]),
                    )
                    cursor.execute(
                        "UPDATE borrow_transaction SET payment_status = %s WHERE loan_id = %s",
                        (loan_payment_status, loan_id),
                    )
                    cursor.execute(
                        """
                        UPDATE lender_earning
                        SET status = 'REVERSED', reversed_at = COALESCE(reversed_at, CURRENT_TIMESTAMP)
                        WHERE loan_id = %s AND status <> 'REVERSED'
                        """,
                        (loan_id,),
                    )
    except UniqueViolation:
        return WebhookResponse(status="duplicate")
    return WebhookResponse(status="processed")


@router.get("/history", response_model=list[PaymentHistoryResponse])
def payment_history(current_user: CurrentUser):
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT pt.payment_transaction_id, pt.loan_id,
                    CASE WHEN bt.borrower_user_id = %s THEN 'BORROWER' ELSE 'LENDER' END,
                    b.title, pt.amount_subunits, pt.currency, pt.status,
                    pt.provider_order_id, pt.provider_payment_id, pt.provider_refund_id,
                    pt.created_at, pt.paid_at, pt.refunded_at
                FROM payment_transaction pt
                JOIN borrow_transaction bt ON bt.loan_id = pt.loan_id
                JOIN physical_copy pc ON pc.copy_id = bt.copy_id
                JOIN books b ON b.book_id = pc.book_id
                WHERE bt.borrower_user_id = %s OR pc.owner_user_id = %s
                ORDER BY pt.created_at DESC, pt.payment_transaction_id DESC
                """,
                (current_user.user_id, current_user.user_id, current_user.user_id),
            )
            rows = cursor.fetchall()
    return [
        PaymentHistoryResponse(
            payment_transaction_id=row[0], loan_id=row[1], role=row[2], title=row[3],
            amount_subunits=row[4], currency=row[5], status=row[6],
            provider_order_id=row[7], provider_payment_id=row[8],
            provider_refund_id=row[9], created_at=row[10], paid_at=row[11],
            refunded_at=row[12],
        )
        for row in rows
    ]


@router.get("/earnings", response_model=list[LenderEarningResponse])
def lender_earnings(current_user: CurrentUser):
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT le.earning_id, le.loan_id, b.title, le.amount_subunits,
                    le.currency, le.status, le.created_at, le.available_at, le.reversed_at
                FROM lender_earning le
                JOIN borrow_transaction bt ON bt.loan_id = le.loan_id
                JOIN physical_copy pc ON pc.copy_id = bt.copy_id
                JOIN books b ON b.book_id = pc.book_id
                WHERE le.lender_user_id = %s
                ORDER BY le.created_at DESC, le.earning_id DESC
                """,
                (current_user.user_id,),
            )
            rows = cursor.fetchall()
    return [
        LenderEarningResponse(
            earning_id=row[0], loan_id=row[1], title=row[2], amount_subunits=row[3],
            currency=row[4], status=row[5], created_at=row[6], available_at=row[7],
            reversed_at=row[8],
        )
        for row in rows
    ]
