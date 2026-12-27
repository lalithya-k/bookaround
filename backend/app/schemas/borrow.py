from datetime import date, datetime
from decimal import Decimal

from enum import Enum

from pydantic import BaseModel, ConfigDict, model_validator


class BorrowStatus(str, Enum):
    REQUESTED = "REQUESTED"
    ACCEPTED = "ACCEPTED"
    READY_FOR_HANDOVER = "READY_FOR_HANDOVER"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"
    ACTIVE = "ACTIVE"
    RETURN_REQUESTED = "RETURN_REQUESTED"
    RETURNED = "RETURNED"


class PaymentStatus(str, Enum):
    NOT_REQUIRED = "NOT_REQUIRED"
    PENDING = "PENDING"
    ORDER_CREATED = "ORDER_CREATED"
    VERIFIED = "VERIFIED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    REFUND_PENDING = "REFUND_PENDING"
    REFUNDED = "REFUNDED"
    REFUND_FAILED = "REFUND_FAILED"


class BorrowRequestCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    copy_id: int
    start_date: date
    end_date: date

    @model_validator(mode="after")
    def validate_period(self):
        if self.start_date < date.today():
            raise ValueError("start_date cannot be in the past")
        if self.end_date <= self.start_date:
            raise ValueError("end_date must be after start_date")
        return self


class BorrowResponse(BaseModel):
    loan_id: int
    copy_id: int
    borrower_user_id: int
    status: BorrowStatus
    fee_charged: Decimal
    requested_at: datetime
    requested_start_date: date | None
    requested_end_date: date | None
    payment_status: PaymentStatus
    start_date: date | None
    due_date: date | None
    returned_date: date | None


class PublicUserSummary(BaseModel):
    user_id: int
    username: str
    name: str


class BorrowDetailResponse(BorrowResponse):
    cover_url: str | None = None
    copy_status: str
    condition: str
    lending_days: int
    book_id: int
    isbn: str | None
    title: str
    author: str | None
    pickup_locality: str | None
    has_conversation: bool
    owner: PublicUserSummary
    borrower: PublicUserSummary


class BorrowDashboardResponse(BaseModel):
    borrowing: list[BorrowDetailResponse]
    lending: list[BorrowDetailResponse]


class HandoverPinVerification(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pin: str

    @model_validator(mode="after")
    def validate_pin(self):
        if len(self.pin) != 6 or not self.pin.isdigit():
            raise ValueError("pin must contain exactly 6 digits")
        return self
