import hashlib
import hmac
import os
import secrets


MAX_HANDOVER_PIN_ATTEMPTS = 5


def new_handover_pin_nonce() -> str:
    return secrets.token_hex(16)


def _pin_secret() -> bytes:
    secret = os.getenv("HANDOVER_PIN_SECRET") or os.getenv("JWT_SECRET_KEY", "")
    if len(secret) < 32 or secret.startswith("replace_"):
        raise RuntimeError(
            "HANDOVER_PIN_SECRET or JWT_SECRET_KEY must contain at least 32 characters"
        )
    return secret.encode()


def derive_handover_pin(loan_id: int, nonce: str) -> str:
    digest = hmac.new(
        _pin_secret(), f"bookaround-handover:{loan_id}:{nonce}".encode(), hashlib.sha256
    ).digest()
    return f"{int.from_bytes(digest[:8], 'big') % 1_000_000:06d}"


def handover_pin_matches(loan_id: int, nonce: str, supplied_pin: str) -> bool:
    return hmac.compare_digest(derive_handover_pin(loan_id, nonce), supplied_pin)
