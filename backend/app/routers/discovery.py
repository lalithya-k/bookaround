from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse

from app.discovery.embeddings import EmbeddingAPIError, EmbeddingConfigurationError
from app.discovery.conversation import ConversationalDiscoveryService
from app.discovery.llm import LLMAPIError, LLMConfigurationError
from app.discovery.retrieval import DiscoveryFilters, HybridRetrievalService
from app.schemas.conversation import ConversationRequest, ConversationResponse
from app.schemas.discovery import DiscoverySearchResponse
from app.security import CurrentUser


router = APIRouter(prefix="/discovery", tags=["discovery"])


@router.post("/conversation", response_model=ConversationResponse)
def conversational_discovery(request: ConversationRequest, current_user: CurrentUser):
    try:
        return ConversationalDiscoveryService().discover(request, current_user)
    except (EmbeddingConfigurationError, LLMConfigurationError) as exc:
        return JSONResponse(status_code=503, content={"detail": str(exc), "code": "provider_configuration"})
    except (EmbeddingAPIError, LLMAPIError) as exc:
        return JSONResponse(status_code=exc.status_code, content={"detail": str(exc), "code": getattr(exc, "code", "provider_failure")})
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/search", response_model=DiscoverySearchResponse)
def discovery_search(
    current_user: CurrentUser,
    q: str = Query(min_length=1, max_length=500),
    mode: str = Query("hybrid", pattern="^(keyword|semantic|hybrid)$"),
    limit: int = Query(20, ge=1, le=50),
    subject: str | None = Query(None, max_length=120),
    language: str | None = Query(None, max_length=12),
    publication_year_from: int | None = Query(None, ge=1),
    publication_year_to: int | None = Query(None, ge=1),
    available_only: bool = False,
    max_fee: float | None = Query(None, ge=0),
    max_distance_km: float | None = Query(None, gt=0),
):
    if publication_year_from and publication_year_to and publication_year_from > publication_year_to:
        raise HTTPException(status_code=422, detail="publication_year_from cannot exceed publication_year_to")
    location = None
    if current_user.latitude is not None and current_user.longitude is not None:
        location = (current_user.latitude, current_user.longitude)
    try:
        return HybridRetrievalService().search(q, mode=mode, limit=limit,
            filters=DiscoveryFilters(subject, language, publication_year_from, publication_year_to,
                                     available_only, max_fee, max_distance_km),
            user_location=location)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except EmbeddingConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except EmbeddingAPIError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
