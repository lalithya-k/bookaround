from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, computed_field, model_validator


ReadingStatus = Literal["WANT_TO_READ", "CURRENTLY_READING", "READ"]


class BookshelfVisibility(BaseModel):
    is_public: bool


class BookshelfUpsert(BaseModel):
    is_public: bool | None = None
    reading_status: ReadingStatus
    progress_pages: int | None = Field(default=None, ge=0)
    progress_percent: float | None = Field(default=None, ge=0, le=100)
    started_on: date | None = None
    completed_on: date | None = None

    @model_validator(mode="after")
    def validate_progress_and_dates(self):
        if self.progress_pages is not None and self.progress_percent is not None:
            raise ValueError("Choose progress by pages or percentage, not both")
        if self.completed_on and self.started_on and self.completed_on < self.started_on:
            raise ValueError("Completion date cannot be before start date")
        if self.reading_status == "WANT_TO_READ" and (
            self.progress_pages is not None or self.progress_percent is not None
            or self.started_on is not None or self.completed_on is not None
        ):
            raise ValueError("Want to Read books cannot have progress or reading dates")
        if self.reading_status != "READ" and self.completed_on is not None:
            raise ValueError("Only Read books can have a completion date")
        return self


class BookshelfBook(BaseModel):
    is_public: bool = False
    book_id: int
    title: str
    author: str | None
    authors: list[str]
    cover_url: str | None
    page_length: int | None
    reading_status: ReadingStatus
    progress_pages: int | None
    progress_percent: float | None
    started_on: date | None
    completed_on: date | None
    created_at: datetime
    updated_at: datetime

    @computed_field
    @property
    def completion_percent(self) -> float | None:
        if self.progress_pages is not None:
            return round(self.progress_pages/self.page_length*100,2) if self.page_length and self.progress_pages<=self.page_length else None
        return self.progress_percent


class BookshelfStats(BaseModel):
    total_books: int
    want_to_read: int
    currently_reading: int
    read: int
    pages_read: int
    completed_this_year: int
