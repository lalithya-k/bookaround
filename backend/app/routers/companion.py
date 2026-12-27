from fastapi import APIRouter, BackgroundTasks, Query
from fastapi.responses import JSONResponse

from app.discovery.llm import LLMAPIError, LLMConfigurationError
from app.schemas.companion import (
    CompanionRequest, CompanionReset, CompanionResetResponse, CompanionSendResponse, CompanionState,
)
from app.security import CurrentUser
from app.services.reading_companion import ReadingCompanionService, read_state, reset_conversation
from app.services.reading_memories import extract_after_exchange


router = APIRouter(prefix="/bookshelf/{book_id}/companion", tags=["reading companion"])


@router.get("", response_model=CompanionState)
def get_companion(book_id: int, current_user: CurrentUser, before_id: int | None = Query(None, gt=0)):
    return read_state(current_user.user_id, book_id, before_id)


@router.post("/messages", response_model=CompanionSendResponse)
def send_message(book_id: int, request: CompanionRequest, current_user: CurrentUser, background_tasks: BackgroundTasks):
    try:
        result = ReadingCompanionService().send(current_user.user_id, book_id, request)
        background_tasks.add_task(extract_after_exchange, current_user.user_id, book_id)
        return result
    except LLMConfigurationError:
        return JSONResponse(status_code=503, content={"detail": "The reading companion is not configured. Please try later.", "code": "provider_configuration"})
    except LLMAPIError as exc:
        return JSONResponse(status_code=exc.status_code, content={
            "detail": "The reading companion could not reply. Your conversation is unchanged; please try again.",
            "code": exc.code,
        })


@router.post("/reset", response_model=CompanionResetResponse)
def reset_companion(book_id: int, request: CompanionReset, current_user: CurrentUser):
    return reset_conversation(current_user.user_id, book_id, request.expected_revision)
