from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.bookshelf import BookshelfBook


class CompanionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(min_length=1, max_length=2000)
    request_id: UUID
    expected_revision: int = Field(ge=0)
    mode: Literal['discuss','recall','reflect','revisit'] = 'discuss'

    @field_validator("message")
    @classmethod
    def trim_message(cls, value):
        if not value.strip():
            raise ValueError("Enter a message")
        return value.strip()


class CompanionReset(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: int = Field(ge=0)


class CompanionReply(BaseModel):
    reply: str = Field(min_length=1, max_length=4000)
    familiarity: Literal["familiar", "uncertain", "unfamiliar"]

    @field_validator("reply")
    @classmethod
    def nonempty_reply(cls, value):
        if not value.strip():
            raise ValueError("Empty companion response")
        return value.strip()


class CompanionExchange(BaseModel):
    exchange_id: int
    request_id: UUID
    user_message: str
    assistant_message: str
    familiarity: Literal["familiar", "uncertain", "unfamiliar"]
    created_at: datetime
    elapsed_ms: float


class CompanionState(BaseModel):
    book: BookshelfBook
    revision: int
    book_kind: Literal["fiction", "nonfiction", "unspecified"]
    starters: list[str]
    source_notice: str
    exchanges: list[CompanionExchange]
    has_more: bool


class CompanionSendResponse(BaseModel):
    exchange: CompanionExchange
    revision: int


class CompanionResetResponse(BaseModel):
    revision: int
