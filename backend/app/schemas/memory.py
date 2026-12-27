from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


MemoryCategory = Literal['PERSONAL_REFLECTION', 'KEY_TAKEAWAY', 'STORY_MEMORY', 'INTERESTING_IDEA']


class ExtractedMemory(BaseModel):
    source_exchange_id: int
    category: MemoryCategory
    excerpt: str = Field(min_length=20, max_length=800)


class MemoryExtraction(BaseModel):
    memories: list[ExtractedMemory] = Field(max_length=4)


class MemoryUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    text: str = Field(min_length=20, max_length=800)
    category: MemoryCategory
    expected_updated_at: datetime

    @field_validator('text')
    @classmethod
    def trim_text(cls, value):
        value = value.strip()
        if len(value) < 20:
            raise ValueError('Write at least 20 characters')
        return value


class ExtractRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    book_id: int = Field(gt=0)


class ExtractionResult(BaseModel):
    status: Literal['processed','skipped','up_to_date','busy','retry_later','failed']
    saved_count: int = 0
    rejected_count: int = 0
    provider_calls: int = 0
    total_tokens: int = 0
    has_more: bool = False


class ReadingMemory(BaseModel):
    memory_id: int
    book_id: int
    book_title: str
    category: MemoryCategory
    text: str
    source_conversation_id: int
    source_exchange_id: int | None
    source_excerpt: str
    is_edited: bool
    created_at: datetime
    updated_at: datetime
    last_revisited_at: datetime | None


class MemoryPage(BaseModel):
    items: list[ReadingMemory]
    has_more: bool


class MemoryBook(BaseModel):
    book_id: int
    title: str
    memory_count: int
    pending_exchanges: int
