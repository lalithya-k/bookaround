from pydantic import BaseModel, ConfigDict, Field
from enum import Enum 
from decimal import Decimal

class BookCondition(str, Enum):
    POOR = "POOR"
    FAIR = "FAIR"
    GOOD = "GOOD"
    VERY_GOOD = "VERY_GOOD"
    LIKE_NEW = "LIKE_NEW"

class PhysicalCopyCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    book_id: int 
    fee: Decimal = Field(ge=0)
    condition: BookCondition
    lending_days: int = Field(default=14, gt=0)

class PhysicalCopyResponse(BaseModel):
    copy_id: int
    owner_user_id: int
    book_id: int
    fee: Decimal
    condition: BookCondition
    available: bool
    lending_days: int

class NearbyPhysicalCopyResponse(PhysicalCopyResponse):
    distance_km: float
