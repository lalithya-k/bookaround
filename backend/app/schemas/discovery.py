from typing import Literal

from pydantic import BaseModel, Field


class AvailabilitySummary(BaseModel):
    available_copy_count: int = 0
    min_fee: float | None = None
    nearest_distance_km: float | None = None


class RankingDiagnostics(BaseModel):
    keyword_rank: int | None = None
    semantic_rank: int | None = None
    keyword_score: float | None = None
    semantic_score: float | None = None
    rrf_score: float
    exact_isbn: bool = False
    exact_title: bool = False
    exact_author: bool = False
    strong_title: bool = False


class DiscoveryBook(BaseModel):
    book_id: int
    title: str
    authors: list[str] = Field(default_factory=list)
    description: str | None = None
    subjects: list[str] = Field(default_factory=list)
    isbn_10: str | None = None
    isbn_13: str | None = None
    cover_url: str | None = None
    publication_year: int | None = None
    languages: list[str] = Field(default_factory=list)
    external_source_id: str | None = None
    metadata_source: str
    availability: AvailabilitySummary
    ranking: RankingDiagnostics


class DiscoverySearchResponse(BaseModel):
    query: str
    mode: Literal["keyword", "semantic", "hybrid"]
    results: list[DiscoveryBook]
    candidate_count: int
    keyword_match_count: int
    current_embedding_count: int
    missing_or_stale_embedding_count: int
    query_embedding_calls: int
    elapsed_ms: float

