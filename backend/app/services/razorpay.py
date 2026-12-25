import hashlib
import hmac
import os

import httpx


RAZORPAY_API_URL = "https://api.razorpay.com/v1"


class RazorpayConfigurationError(RuntimeError):
    """Raised when test-mode Razorpay credentials are unavailable or unsafe."""


class RazorpayAPIError(RuntimeError):
    """Raised when Razorpay rejects a request or cannot be reached."""


class RazorpayService:
    """Backend-only Razorpay REST client for orders, verification and refunds."""

    def __init__(
        self,
        key_id: str | None = None,
        key_secret: str | None = None,
        webhook_secret: str | None = None,
        *,
        transport: httpx.BaseTransport | None = None,
        timeout_seconds: float = 20.0,
    ) -> None:
        self.key_id = (key_id or os.getenv("RAZORPAY_KEY_ID", "")).strip()
        self.key_secret = (key_secret or os.getenv("RAZORPAY_KEY_SECRET", "")).strip()
        self.webhook_secret = (
            webhook_secret or os.getenv("RAZORPAY_WEBHOOK_SECRET", "")
        ).strip()
        self.transport = transport
        self.timeout_seconds = timeout_seconds

    def _require_api_credentials(self) -> None:
        if not self.key_id.startswith("rzp_test_"):
            raise RazorpayConfigurationError("Razorpay test-mode key ID is not configured")
        if not self.key_secret or self.key_secret.startswith("replace_"):
            raise RazorpayConfigurationError("Razorpay test-mode key secret is not configured")

    def _request(
        self,
        method: str,
        path: str,
        *,
        json: dict | None = None,
        headers: dict[str, str] | None = None,
    ) -> dict:
        self._require_api_credentials()
        try:
            with httpx.Client(
                base_url=RAZORPAY_API_URL,
                auth=(self.key_id, self.key_secret),
                timeout=self.timeout_seconds,
                transport=self.transport,
            ) as client:
                response = client.request(method, path, json=json, headers=headers)
        except httpx.TimeoutException as exc:
            raise RazorpayAPIError("Razorpay request timed out") from exc
        except httpx.HTTPError as exc:
            raise RazorpayAPIError("Unable to reach Razorpay") from exc

        if response.status_code >= 400:
            raise RazorpayAPIError(f"Razorpay request failed with status {response.status_code}")
        try:
            payload = response.json()
        except ValueError as exc:
            raise RazorpayAPIError("Razorpay returned an invalid response") from exc
        if not isinstance(payload, dict):
            raise RazorpayAPIError("Razorpay returned an invalid response")
        return payload

    def create_order(self, *, amount: int, receipt: str, loan_id: int) -> dict:
        return self._request(
            "POST",
            "/orders",
            json={
                "amount": amount,
                "currency": "INR",
                "receipt": receipt,
                "notes": {"bookaround_loan_id": str(loan_id)},
            },
        )

    def fetch_payment(self, payment_id: str) -> dict:
        return self._request("GET", f"/payments/{payment_id}")

    def capture_payment(self, payment_id: str, *, amount: int) -> dict:
        return self._request(
            "POST",
            f"/payments/{payment_id}/capture",
            json={"amount": amount, "currency": "INR"},
        )

    def refund_payment(self, payment_id: str, *, amount: int, loan_id: int) -> dict:
        return self._request(
            "POST",
            f"/payments/{payment_id}/refund",
            json={
                "amount": amount,
                "notes": {"bookaround_loan_id": str(loan_id)},
                "receipt": f"bookaround-refund-{loan_id}",
            },
            headers={"X-Refund-Idempotency": f"bookaround-refund-{loan_id}"},
        )

    def verify_checkout_signature(
        self,
        *,
        order_id: str,
        payment_id: str,
        signature: str,
    ) -> bool:
        self._require_api_credentials()
        expected = hmac.new(
            self.key_secret.encode(),
            f"{order_id}|{payment_id}".encode(),
            hashlib.sha256,
        ).hexdigest()
        return hmac.compare_digest(expected, signature)

    def verify_webhook_signature(self, body: bytes, signature: str) -> bool:
        if not self.webhook_secret or self.webhook_secret.startswith("replace_"):
            raise RazorpayConfigurationError("Razorpay webhook secret is not configured")
        expected = hmac.new(
            self.webhook_secret.encode(), body, hashlib.sha256
        ).hexdigest()
        return hmac.compare_digest(expected, signature)
