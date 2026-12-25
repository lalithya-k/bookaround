from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict


class BorrowRequestCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    copy_id: int


class BorrowResponse(BaseModel):
    loan_id: int
    copy_id: int
    borrower_user_id: int
    status: str
    fee_charged: Decimal
    requested_at: datetime
    start_date: date | None
    due_date: date | None
    returned_date: date | None
