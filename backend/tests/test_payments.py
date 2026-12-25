import base64
import hashlib
import hmac
import json
from datetime import date, timedelta

import httpx
import pytest

from app.database import get_connection
from app.services.razorpay import RazorpayService


def register(client, username):
    email = f"{username}@example.com"
    password = "payment-test-password"
    response = client.post(
        "/users",
        json={
            "username": username,
            "name": username.replace("_", " ").title(),
            "email": email,
            "password": password,
            "latitude": 12.9716,
            "longitude": 77.5946,
        },
    )
    assert response.status_code == 201
    login = client.post("/auth/login", json={"email": email, "password": password})
    assert login.status_code == 200
    return response.json(), {"Authorization": f"Bearer {login.json()['access_token']}"}


def accepted_paid_loan(client, suffix="paid", fee="125.50"):
    owner, owner_headers = register(client, f"owner_{suffix}")
    borrower, borrower_headers = register(client, f"borrower_{suffix}")
    book = client.post(
        "/books",
        headers=owner_headers,
        json={"isbn": f"isbn-{suffix}", "title": f"Payment Book {suffix}"},
    ).json()
    copy = client.post(
        "/copies",
        headers=owner_headers,
        json={
            "book_id": book["book_id"], "fee": fee, "condition": "GOOD",
            "pickup_locality": "Community Library",
            "pickup_details": "Meet at the staffed front desk",
        },
    ).json()
    period = {
        "start_date": date.today().isoformat(),
        "end_date": (date.today() + timedelta(days=2)).isoformat(),
    }
    loan = client.post(
        "/borrows",
        headers=borrower_headers,
        json={"copy_id": copy["copy_id"], **period},
    ).json()
    accepted = client.post(
        f"/borrows/{loan['loan_id']}/accept", headers=owner_headers
    )
    assert accepted.status_code == 200
    assert accepted.json()["status"] == "ACCEPTED"
    return owner, owner_headers, borrower, borrower_headers, copy, accepted.json()


class FakeRazorpay:
    def __init__(self):
        self.key_id = "rzp_test_bookaround"
        self.orders = {}
        self.payments = {}
        self.refunds = []
        self.refund_status = "processed"

    def _require_api_credentials(self):
        return None

    def create_order(self, *, amount, receipt, loan_id):
        order_id = f"order_{loan_id}"
        order = {"id": order_id, "amount": amount, "currency": "INR", "status": "created"}
        self.orders[order_id] = order
        return order

    def verify_checkout_signature(self, *, order_id, payment_id, signature):
        return signature == "valid-checkout-signature"

    def fetch_payment(self, payment_id):
        return self.payments.get(payment_id, {
            "id": payment_id,
            "order_id": next(iter(self.orders)),
            "amount": next(iter(self.orders.values()))["amount"],
            "currency": "INR",
            "status": "captured",
        })

    def capture_payment(self, payment_id, *, amount):
        payment = self.fetch_payment(payment_id).copy()
        payment["status"] = "captured"
        return payment

    def refund_payment(self, payment_id, *, amount, loan_id):
        self.refunds.append((payment_id, amount, loan_id))
        return {"id": f"rfnd_{loan_id}", "status": self.refund_status}

    def verify_webhook_signature(self, body, signature):
        return signature == "valid-webhook-signature"


@pytest.fixture
def fake_razorpay(monkeypatch):
    from app.routers import borrowing, payments

    fake = FakeRazorpay()
    monkeypatch.setattr(payments, "RazorpayService", lambda: fake)
    monkeypatch.setattr(borrowing, "RazorpayService", lambda: fake)
    return fake


def verify_payload(order_id, payment_id="pay_test"):
    return {
        "razorpay_order_id": order_id,
        "razorpay_payment_id": payment_id,
        "razorpay_signature": "valid-checkout-signature",
    }


def test_complete_paid_journey_is_server_priced_and_idempotent(client, fake_razorpay):
    _, owner_headers, _, borrower_headers, copy, loan = accepted_paid_loan(client)

    unauthorized = client.post(
        f"/payments/loans/{loan['loan_id']}/order", headers=owner_headers
    )
    assert unauthorized.status_code == 403

    order = client.post(
        f"/payments/loans/{loan['loan_id']}/order", headers=borrower_headers
    )
    assert order.status_code == 200
    assert order.json()["amount"] == 12550
    assert order.json()["key_id"].startswith("rzp_test_")
    duplicate_order = client.post(
        f"/payments/loans/{loan['loan_id']}/order", headers=borrower_headers
    )
    assert duplicate_order.json()["order_id"] == order.json()["order_id"]

    bad_signature = verify_payload(order.json()["order_id"])
    bad_signature["razorpay_signature"] = "invalid"
    rejected = client.post(
        f"/payments/loans/{loan['loan_id']}/verify",
        headers=borrower_headers,
        json=bad_signature,
    )
    assert rejected.status_code == 400

    verified = client.post(
        f"/payments/loans/{loan['loan_id']}/verify",
        headers=borrower_headers,
        json=verify_payload(order.json()["order_id"]),
    )
    assert verified.status_code == 200
    assert verified.json()["loan"]["status"] == "READY_FOR_HANDOVER"
    assert verified.json()["loan"]["payment_status"] == "VERIFIED"
    duplicate_verify = client.post(
        f"/payments/loans/{loan['loan_id']}/verify",
        headers=borrower_headers,
        json=verify_payload(order.json()["order_id"]),
    )
    assert duplicate_verify.status_code == 200
    assert duplicate_verify.json()["message"] == "Payment was already verified"

    handover_pin = client.get(
        f"/borrows/{loan['loan_id']}/coordination", headers=borrower_headers
    ).json()["handover_pin"]
    assert client.post(
        f"/borrows/{loan['loan_id']}/handover",
        headers=owner_headers,
        json={"pin": handover_pin},
    ).json()["status"] == "ACTIVE"
    assert client.post(
        f"/borrows/{loan['loan_id']}/return-request", headers=borrower_headers
    ).json()["status"] == "RETURN_REQUESTED"
    assert client.post(
        f"/borrows/{loan['loan_id']}/return", headers=owner_headers
    ).json()["status"] == "RETURNED"

    payment_history = client.get("/payments/history", headers=borrower_headers).json()
    earnings = client.get("/payments/earnings", headers=owner_headers).json()
    assert payment_history[0]["status"] == "CAPTURED"
    assert payment_history[0]["amount_subunits"] == 12550
    assert earnings[0]["status"] == "AVAILABLE"
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT status FROM physical_copy WHERE copy_id = %s", (copy["copy_id"],))
            assert cursor.fetchone()[0] == "AVAILABLE"


def test_failed_payment_webhook_is_authenticated_deduplicated_and_retryable(
    client, fake_razorpay
):
    _, _, _, borrower_headers, _, loan = accepted_paid_loan(client, "failed")
    order = client.post(
        f"/payments/loans/{loan['loan_id']}/order", headers=borrower_headers
    ).json()
    event = {
        "event": "payment.failed",
        "payload": {"payment": {"entity": {
            "id": "pay_failed", "order_id": order["order_id"],
            "error_code": "BAD_REQUEST_ERROR", "error_description": "Test failure",
        }}},
    }
    headers = {
        "x-razorpay-signature": "valid-webhook-signature",
        "x-razorpay-event-id": "event-failed-1",
    }
    invalid = client.post(
        "/payments/webhooks/razorpay",
        content=json.dumps(event),
        headers={**headers, "x-razorpay-signature": "invalid"},
    )
    assert invalid.status_code == 400
    first = client.post("/payments/webhooks/razorpay", json=event, headers=headers)
    assert first.status_code == 200
    assert first.json()["status"] == "processed"
    duplicate = client.post("/payments/webhooks/razorpay", json=event, headers=headers)
    assert duplicate.json()["status"] == "duplicate"

    retry = client.post(
        f"/payments/loans/{loan['loan_id']}/order", headers=borrower_headers
    )
    assert retry.status_code == 200
    assert retry.json()["order_id"] == order["order_id"]
    assert retry.json()["status"] == "ORDER_CREATED"


def test_paid_cancellation_refunds_and_restores_availability(client, fake_razorpay):
    _, _, _, borrower_headers, copy, loan = accepted_paid_loan(client, "refund")
    order = client.post(
        f"/payments/loans/{loan['loan_id']}/order", headers=borrower_headers
    ).json()
    verified = client.post(
        f"/payments/loans/{loan['loan_id']}/verify",
        headers=borrower_headers,
        json=verify_payload(order["order_id"], "pay_refund"),
    )
    assert verified.status_code == 200
    cancelled = client.post(
        f"/borrows/{loan['loan_id']}/cancel", headers=borrower_headers
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "CANCELLED"
    assert cancelled.json()["payment_status"] == "REFUNDED"
    assert fake_razorpay.refunds == [("pay_refund", 12550, loan["loan_id"])]
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT status FROM physical_copy WHERE copy_id = %s", (copy["copy_id"],))
            assert cursor.fetchone()[0] == "AVAILABLE"
            cursor.execute("SELECT status FROM lender_earning WHERE loan_id = %s", (loan["loan_id"],))
            assert cursor.fetchone()[0] == "REVERSED"


def test_late_capture_after_cancellation_is_refunded(client, fake_razorpay):
    _, _, _, borrower_headers, _, loan = accepted_paid_loan(client, "late")
    order = client.post(
        f"/payments/loans/{loan['loan_id']}/order", headers=borrower_headers
    ).json()
    assert client.post(
        f"/borrows/{loan['loan_id']}/cancel", headers=borrower_headers
    ).status_code == 200
    event = {
        "event": "payment.captured",
        "payload": {"payment": {"entity": {
            "id": "pay_late", "order_id": order["order_id"], "amount": 12550,
            "currency": "INR", "status": "captured",
        }}},
    }
    response = client.post(
        "/payments/webhooks/razorpay",
        json=event,
        headers={
            "x-razorpay-signature": "valid-webhook-signature",
            "x-razorpay-event-id": "event-late-1",
        },
    )
    assert response.status_code == 200
    assert fake_razorpay.refunds == [("pay_late", 12550, loan["loan_id"])]
    history = client.get("/payments/history", headers=borrower_headers).json()
    assert history[0]["status"] == "REFUNDED"


def test_failed_refund_webhook_can_be_retried(client, fake_razorpay):
    _, _, _, borrower_headers, _, loan = accepted_paid_loan(client, "refund_retry")
    order = client.post(
        f"/payments/loans/{loan['loan_id']}/order", headers=borrower_headers
    ).json()
    assert client.post(
        f"/payments/loans/{loan['loan_id']}/verify",
        headers=borrower_headers,
        json=verify_payload(order["order_id"], "pay_refund_retry"),
    ).status_code == 200
    fake_razorpay.refund_status = "pending"
    cancelled = client.post(
        f"/borrows/{loan['loan_id']}/cancel", headers=borrower_headers
    )
    assert cancelled.json()["payment_status"] == "REFUND_PENDING"

    event = {
        "event": "refund.failed",
        "payload": {"refund": {"entity": {
            "id": "rfnd_failed", "payment_id": "pay_refund_retry",
        }}},
    }
    webhook = client.post(
        "/payments/webhooks/razorpay",
        json=event,
        headers={
            "x-razorpay-signature": "valid-webhook-signature",
            "x-razorpay-event-id": "event-refund-failed-1",
        },
    )
    assert webhook.status_code == 200
    fake_razorpay.refund_status = "processed"
    retry = client.post(
        f"/payments/loans/{loan['loan_id']}/refund", headers=borrower_headers
    )
    assert retry.status_code == 200
    assert retry.json()["payment_status"] == "REFUNDED"
    assert len(fake_razorpay.refunds) == 2


def test_provider_amount_mismatch_does_not_unlock_handover(client, fake_razorpay):
    _, _, _, borrower_headers, _, loan = accepted_paid_loan(client, "mismatch")
    order = client.post(
        f"/payments/loans/{loan['loan_id']}/order", headers=borrower_headers
    ).json()
    fake_razorpay.payments["pay_wrong"] = {
        "id": "pay_wrong", "order_id": order["order_id"], "amount": 1,
        "currency": "INR", "status": "captured",
    }
    response = client.post(
        f"/payments/loans/{loan['loan_id']}/verify",
        headers=borrower_headers,
        json=verify_payload(order["order_id"], "pay_wrong"),
    )
    assert response.status_code == 409
    outgoing = client.get("/dashboard/requests/outgoing", headers=borrower_headers).json()
    assert outgoing[0]["status"] == "ACCEPTED"


def test_razorpay_service_uses_official_rest_contracts_and_hmac():
    requests = []

    def handler(request):
        requests.append(request)
        if request.url.path == "/v1/orders":
            return httpx.Response(200, json={"id": "order_1"})
        if request.url.path.endswith("/capture"):
            return httpx.Response(200, json={"id": "pay_1", "status": "captured"})
        return httpx.Response(200, json={"id": "rfnd_1", "status": "pending"})

    service = RazorpayService(
        "rzp_test_key", "test-secret", "webhook-secret",
        transport=httpx.MockTransport(handler),
    )
    service.create_order(amount=12550, receipt="bookaround-loan-1", loan_id=1)
    service.capture_payment("pay_1", amount=12550)
    service.refund_payment("pay_1", amount=12550, loan_id=1)

    auth = "Basic " + base64.b64encode(b"rzp_test_key:test-secret").decode()
    assert requests[0].headers["authorization"] == auth
    assert json.loads(requests[0].content)["amount"] == 12550
    assert requests[1].url.path == "/v1/payments/pay_1/capture"
    assert requests[2].headers["x-refund-idempotency"] == "bookaround-refund-1"
    checkout_signature = hmac.new(
        b"test-secret", b"order_1|pay_1", hashlib.sha256
    ).hexdigest()
    assert service.verify_checkout_signature(
        order_id="order_1", payment_id="pay_1", signature=checkout_signature
    )
    body = b'{"event":"payment.captured"}'
    webhook_signature = hmac.new(b"webhook-secret", body, hashlib.sha256).hexdigest()
    assert service.verify_webhook_signature(body, webhook_signature)
