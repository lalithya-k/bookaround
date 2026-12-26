from typing import Literal
import re

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.discovery import DiscoveryBook


class ConversationMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=500)


class DiscoveryIntent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    intent_type: Literal["exact_lookup", "discovery", "similar", "follow_up", "ambiguous"]
    semantic_query: str = Field(min_length=1, max_length=500)
    reference_books: list[str] = Field(default_factory=list, max_length=5)
    interests: list[str] = Field(default_factory=list, max_length=10)
    genres: list[str] = Field(default_factory=list, max_length=10)
    soft_preferences: list[str] = Field(default_factory=list, max_length=10)
    exploratory: bool = False
    response_language: str = Field(default="en", min_length=2, max_length=12)
    explicit_constraints: list[Literal["language", "subject", "availability", "distance", "fee",
                                      "publication_year"]] = Field(default_factory=list, max_length=6)
    clarification_reason: Literal["none", "missing_reference", "conflicting_constraints"] = "none"
    language: str | None = Field(default=None, max_length=12)
    subject: str | None = Field(default=None, max_length=120)
    available_only: bool | None = None
    max_distance_km: float | None = Field(default=None, gt=0, le=500)
    max_fee: float | None = Field(default=None, ge=0, le=100000)
    publication_year_from: int | None = Field(default=None, ge=1, le=3000)
    publication_year_to: int | None = Field(default=None, ge=1, le=3000)
    clear_constraints: list[Literal["language", "subject", "availability", "distance", "fee",
                                    "publication_year"]] = Field(default_factory=list)
    unsupported_constraints: list[str] = Field(default_factory=list, max_length=5)
    needs_clarification: bool = False
    clarification_question: str | None = Field(default=None, max_length=300)

    @field_validator("response_language")
    @classmethod
    def validate_response_language(cls, value):
        # Validate locally: the provider rejects regex patterns in structured-output schemas.
        if not re.fullmatch(r"[a-z]{2,3}(?:-[A-Za-z]{2,4})?", value):
            raise ValueError("response_language must be a language code")
        return value

    @model_validator(mode="after")
    def validate_years(self):
        if (self.publication_year_from and self.publication_year_to
                and self.publication_year_from > self.publication_year_to):
            raise ValueError("publication_year_from cannot exceed publication_year_to")
        if self.needs_clarification and not self.clarification_question:
            raise ValueError("clarification_question is required when clarification is needed")
        return self


class ConversationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(min_length=1, max_length=500)
    context: list[ConversationMessage] = Field(default_factory=list, max_length=6)
    previous_intent: DiscoveryIntent | None = None
    limit: int = Field(default=5, ge=1, le=10)


class CandidateSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    book_id: int
    explanation: str = Field(min_length=1, max_length=300)
    evidence: list[str] = Field(min_length=1, max_length=4)


class SelectionOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    response_message: str = Field(min_length=1, max_length=500)
    match_quality: Literal["good", "weak", "none"] = "good"
    recommendations: list[CandidateSelection] = Field(default_factory=list, max_length=5)


class Recommendation(BaseModel):
    book: DiscoveryBook
    explanation: str
    grounding_evidence: list[str] = Field(default_factory=list)


class ConversationMetrics(BaseModel):
    llm_calls: int
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    retrieval_ms: float
    end_to_end_ms: float


class ConversationResponse(BaseModel):
    response_message: str
    outcome: Literal["recommendations", "no_results", "clarification", "weak_matches", "degraded"] = "recommendations"
    notices: list[str] = Field(default_factory=list)
    intent: DiscoveryIntent
    retrieval_mode: Literal["none", "keyword", "semantic", "hybrid"]
    recommendations: list[Recommendation]
    unsupported_constraints: list[str] = Field(default_factory=list)
    used_personalization: bool
    metrics: ConversationMetrics
