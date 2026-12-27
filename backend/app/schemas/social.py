from datetime import datetime
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator


class SocialInput(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class ReaderSettings(SocialInput):
    bio: str = Field(default='', max_length=500)
    share_activity: bool = False


class ReviewInput(SocialInput):
    rating: StrictInt = Field(ge=1, le=5)
    text: str = Field(default='', max_length=2000)
    is_public: bool = False
    expected_updated_at: datetime | None = None


class CommentInput(SocialInput):
    text: str = Field(min_length=1, max_length=1000)
    request_id: UUID = Field(default_factory=uuid4)

    @field_validator('text')
    @classmethod
    def normalize_text(cls, value):
        return ' '.join(value.split())
