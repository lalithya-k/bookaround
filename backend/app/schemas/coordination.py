from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.borrow import PublicUserSummary


class MessageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1, max_length=1000)

    @field_validator("content")
    @classmethod
    def content_must_not_be_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("message cannot be blank")
        return stripped


class MessageResponse(BaseModel):
    message_id: int
    sender: PublicUserSummary
    content: str
    sent_at: datetime


class CoordinationResponse(BaseModel):
    conversation_id: int
    loan_id: int
    loan_status: str
    pickup_locality: str | None
    pickup_details: str | None
    handover_pin: str | None
    pin_attempts_remaining: int | None
    pin_used: bool
    next_action: str
    messages: list[MessageResponse]
