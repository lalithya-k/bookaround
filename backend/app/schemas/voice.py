from pydantic import BaseModel


class VoiceTranscriptionResponse(BaseModel):
    transcript: str
    language_code: str | None = None
