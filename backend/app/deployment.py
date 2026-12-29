"""Fail closed on unsafe production configuration; never print secret values."""
import os
from urllib.parse import urlsplit


def validate_production():
    if os.getenv("APP_ENV") != "production":
        return
    for name in ("JWT_SECRET_KEY", "HANDOVER_PIN_SECRET", "SARVAM_API_KEY",
                 "GEOAPIFY_API_KEY", "RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET"):
        value = os.getenv(name, "").strip()
        if not value or "replace_" in value:
            raise RuntimeError(f"{name} must be configured for production")
        if name in ("JWT_SECRET_KEY", "HANDOVER_PIN_SECRET", "RAZORPAY_WEBHOOK_SECRET") and len(value) < 32:
            raise RuntimeError(f"{name} must contain at least 32 characters")
    if os.environ["JWT_SECRET_KEY"] == os.environ["HANDOVER_PIN_SECRET"]:
        raise RuntimeError("HANDOVER_PIN_SECRET must differ from JWT_SECRET_KEY")
    key_id = os.getenv("RAZORPAY_KEY_ID", "")
    if not key_id.startswith("rzp_test_") or "replace_" in key_id:
        raise RuntimeError("Only configured Razorpay test-mode keys are supported")
    origins = os.getenv("CORS_ALLOWED_ORIGINS", "").split(",")
    for origin in origins:
        url = urlsplit(origin.strip())
        if (url.scheme != "https" or not url.hostname or url.hostname in ("localhost", "127.0.0.1", "::1")
                or url.username or url.password or url.path or url.query or url.fragment or "*" in origin):
            raise RuntimeError("CORS_ALLOWED_ORIGINS must contain exact HTTPS origins without trailing slashes")
    if not os.getenv("DATABASE_URL"):
        raise RuntimeError("DATABASE_URL is required in production")
    if os.getenv("DB_SSLMODE") not in ("require", "verify-ca", "verify-full"):
        raise RuntimeError("DB_SSLMODE must explicitly require TLS in production")


if __name__ == "__main__":
    # Load local dotenv consistently with the application, without overriding the host.
    from app import database  # noqa: F401
    validate_production()
    print("Deployment configuration validated")
