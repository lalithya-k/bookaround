from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.borrow import BorrowResponse


class PaymentTransactionStatus(str, Enum):
    ORDER_CREATED = "ORDER_CREATED"
    FAILED = "FAILED"
    CAPTURED = "CAPTURED"
    CANCELLED = "CANCELLED"
    REFUND_PENDING = "REFUND_PENDING"
    REFUNDED = "REFUNDED"
    REFUND_FAILED = "REFUND_FAILED"


class PaymentOrderResponse(BaseModel):
    loan_id: int
    key_id: str
    order_id: str
    amount: int
    currency: str
    status: PaymentTransactionStatus


class PaymentVerificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    razorpay_order_id: str = Field(min_length=1, max_length=100)
    razorpay_payment_id: str = Field(min_length=1, max_length=100)
    razorpay_signature: str = Field(min_length=1, max_length=256)


class PaymentCompletionResponse(BaseModel):
    loan: BorrowResponse
    payment_status: PaymentTransactionStatus
    message: str


class PaymentHistoryResponse(BaseModel):
    payment_transaction_id: int
    loan_id: int
    role: str
    title: str
    amount_subunits: int
    currency: str
    status: PaymentTransactionStatus
    provider_order_id: str
    provider_payment_id: str | None
    provider_refund_id: str | None
    created_at: datetime
    paid_at: datetime | None
    refunded_at: datetime | None


class LenderEarningStatus(str, Enum):
    PENDING = "PENDING"
    AVAILABLE = "AVAILABLE"
    REVERSED = "REVERSED"


class LenderEarningResponse(BaseModel):
    earning_id: int
    loan_id: int
    title: str
    amount_subunits: int
    currency: str
    status: LenderEarningStatus
    created_at: datetime
    available_at: datetime | None
    reversed_at: datetime | None


class WebhookResponse(BaseModel):
    status: str
