from pydantic import BaseModel, Field


class BookCreate(BaseModel):
    isbn: str | None = None
    title: str
    edition: str | None = None
    author: str | None = None
    page_length: int | None = Field(default=None, gt=0)
    publication_year: int | None = Field(default=None, gt=0)


class BookResponse(BaseModel):
    book_id: int
    isbn: str | None
    title: str
    edition: str | None
    author: str | None
    page_length: int | None
    publication_year: int | None