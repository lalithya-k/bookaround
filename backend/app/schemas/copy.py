from pydantic import BaseModel, ConfigDict, Field
from enum import Enum
from decimal import Decimal

class BookCondition(str, Enum):
    POOR = "POOR"
    FAIR = "FAIR"
    GOOD = "GOOD"
    VERY_GOOD = "VERY_GOOD"
    LIKE_NEW = "LIKE_NEW"


class CopyStatus(str, Enum):
    AVAILABLE = "AVAILABLE"
    RESERVED = "RESERVED"
    BORROWED = "BORROWED"
    UNLISTED = "UNLISTED"

class PhysicalCopyCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    book_id: int 
    fee: Decimal = Field(ge=0, decimal_places=2)
    condition: BookCondition
    lending_days: int = Field(default=14, gt=0)
    pickup_locality: str = Field(min_length=2, max_length=120)
    pickup_details: str = Field(min_length=5, max_length=500)


class PhysicalCopyUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    fee: Decimal | None = Field(default=None, ge=0, decimal_places=2)
    condition: BookCondition | None = None
    lending_days: int | None = Field(default=None, gt=0)
    pickup_locality: str | None = Field(default=None, min_length=2, max_length=120)
    pickup_details: str | None = Field(default=None, min_length=5, max_length=500)

class PhysicalCopyResponse(BaseModel):
    copy_id: int
    owner_user_id: int
    book_id: int
    fee: Decimal
    condition: BookCondition
    available: bool
    lending_days: int
    status: CopyStatus
    pickup_locality: str | None


class OwnedPhysicalCopyResponse(PhysicalCopyResponse):
    isbn: str | None
    title: str
    author: str | None
    pickup_details: str | None
    cover_url: str | None = None

class NearbyPhysicalCopyResponse(PhysicalCopyResponse):
    distance_km: float


class AvailableCatalogueCopy(PhysicalCopyResponse):
    title: str
    author: str | None
    authors: list[str] = Field(default_factory=list)
    cover_url: str | None = None
    distance_km: float | None = None


class AvailableCopyPage(BaseModel):
    items: list[AvailableCatalogueCopy]
    has_more: bool
    next_offset: int | None
    has_location: bool
