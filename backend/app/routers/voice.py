from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, UploadFile, status

from app.schemas.voice import VoiceTranscriptionResponse
from app.security import CurrentUser
from app.services.sarvam import (
    SarvamAPIError,
    SarvamConfigurationError,
    SarvamService,
)


router = APIRouter(prefix="/voice", tags=["voice"])

MAX_AUDIO_BYTES = 5 * 1024 * 1024
SUPPORTED_LANGUAGES = {"en-IN", "hi-IN", "te-IN"}
SUPPORTED_CONTENT_TYPES = {
    "audio/aac",
    "audio/flac",
    "audio/mp4",
    "audio/mpeg",
    "audio/ogg",
    "audio/wav",
    "audio/webm",
    "audio/x-m4a",
    "audio/x-wav",
}
SUPPORTED_EXTENSIONS = {
    ".aac", ".flac", ".m4a", ".mp3", ".mp4", ".ogg", ".opus", ".wav", ".webm",
}


def _validate_audio(file: UploadFile, language_code: str) -> tuple[str, str]:
    if language_code not in SUPPORTED_LANGUAGES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Language must be English, Hindi, or Telugu",
        )

    filename = Path(file.filename or "recording.webm").name
    content_type = (file.content_type or "").split(";", 1)[0].strip().lower()
    extension = Path(filename).suffix.lower()
    if content_type not in SUPPORTED_CONTENT_TYPES or extension not in SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Unsupported audio format",
        )
    return filename, content_type


@router.post("/transcribe", response_model=VoiceTranscriptionResponse)
async def transcribe_voice_search(
    current_user: CurrentUser,
    file: Annotated[UploadFile, File(description="A voice-search recording up to 30 seconds")],
    language_code: Annotated[str, Form()] = "en-IN",
) -> VoiceTranscriptionResponse:
    del current_user
    filename, content_type = _validate_audio(file, language_code)
    audio = await file.read(MAX_AUDIO_BYTES + 1)
    await file.close()

    if not audio:
        raise HTTPException(status_code=400, detail="The audio recording is empty")
    if len(audio) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail="Audio must be 5 MB or smaller")

    try:
        result = await SarvamService().transcribe(
            audio,
            filename=filename,
            content_type=content_type,
            language_code=language_code,
        )
    except SarvamConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except SarvamAPIError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    if not result["transcript"]:
        raise HTTPException(status_code=422, detail="No speech was detected in the recording")
    return VoiceTranscriptionResponse(**result)
