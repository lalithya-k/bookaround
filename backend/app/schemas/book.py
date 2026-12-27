from pydantic import BaseModel, Field, field_validator


def compact_isbn(value: str | None) -> str | None:
    if value is None:
        return None
    compact = "".join(c for c in value.upper() if c.isdigit() or c == "X")
    return compact or None


def valid_isbn10(value: str) -> bool:
    return len(value) == 10 and sum((10 - i) * (10 if c == "X" else int(c)) for i, c in enumerate(value)) % 11 == 0


def valid_isbn13(value: str) -> bool:
    return len(value) == 13 and value.isdigit() and sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(value)) % 10 == 0


class BookCreate(BaseModel):
    isbn: str | None = None
    title: str = Field(min_length=1)
    edition: str | None = None
    author: str | None = None
    page_length: int | None = Field(default=None, gt=0)
    publication_year: int | None = Field(default=None, gt=0)
    description: str | None = Field(default=None, max_length=10000)
    subjects: list[str] = Field(default_factory=list, max_length=30)
    language: str | None = Field(default=None, max_length=12)

    @field_validator("title", mode="before")
    @classmethod
    def meaningful_title(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("isbn")
    @classmethod
    def validate_isbn(cls, value: str | None) -> str | None:
        compact = compact_isbn(value)
        if value is not None and value.strip() and compact is None:
            raise ValueError("ISBN must contain 10 or 13 valid ISBN characters")
        if compact and not (
            (len(compact) == 10 and compact[:9].isdigit() and (compact[-1].isdigit() or compact[-1] == "X"))
            or (len(compact) == 13 and compact.isdigit())
        ):
            raise ValueError("ISBN must contain 10 or 13 valid ISBN characters")
        return compact


class BookResponse(BaseModel):
    book_id: int
    isbn: str | None
    title: str
    edition: str | None
    author: str | None
    page_length: int | None
    publication_year: int | None
    description: str | None = None
    authors: list[str] = Field(default_factory=list)
    subjects: list[str] = Field(default_factory=list)
    isbn_10: str | None = None
    isbn_13: str | None = None
    cover_url: str | None = None
    languages: list[str] = Field(default_factory=list)
    external_source_id: str | None = None
    metadata_source: str = "MANUAL"
    is_manual: bool = True
    available_copy_count: int = 0
