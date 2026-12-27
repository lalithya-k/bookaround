import os
from dataclasses import dataclass

import httpx


SARVAM_SPEECH_TO_TEXT_URL = "https://api.sarvam.ai/speech-to-text"
SARVAM_MODEL = "saaras:v4"


class SarvamConfigurationError(RuntimeError):
    """Raised when the Sarvam integration is not configured."""


@dataclass
class SarvamAPIError(RuntimeError):
    message: str
    status_code: int = 502

    def __str__(self) -> str:
        return self.message


class SarvamService:
    """Small backend-only client for reusable Sarvam API integrations."""

    def __init__(
        self,
        api_key: str | None = None,
        *,
        timeout_seconds: float = 35.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.api_key = (api_key or os.getenv("SARVAM_API_KEY", "")).strip()
        self.timeout_seconds = timeout_seconds
        self.transport = transport

    async def transcribe(
        self,
        audio: bytes,
        *,
        filename: str,
        content_type: str,
        language_code: str,
    ) -> dict[str, str | None]:
        if not self.api_key or self.api_key.startswith("replace_"):
            raise SarvamConfigurationError("Sarvam speech-to-text is not configured")

        try:
            async with httpx.AsyncClient(
                timeout=self.timeout_seconds,
                transport=self.transport,
            ) as client:
                response = await client.post(
                    SARVAM_SPEECH_TO_TEXT_URL,
                    headers={"api-subscription-key": self.api_key},
                    files={"file": (filename, audio, content_type)},
                    data={
                        "model": SARVAM_MODEL,
                        "mode": "transcribe",
                        "language_code": language_code,
                    },
                )
        except httpx.TimeoutException as exc:
            raise SarvamAPIError("Sarvam transcription timed out", 504) from exc
        except httpx.HTTPError as exc:
            raise SarvamAPIError("Unable to reach Sarvam speech-to-text") from exc

        if response.status_code == 429:
            raise SarvamAPIError("Sarvam rate limit reached. Please try again shortly.", 429)
        if response.status_code >= 400:
            raise SarvamAPIError("Sarvam could not transcribe this recording")

        try:
            payload = response.json()
            if not isinstance(payload, dict):
                raise ValueError
        except ValueError as exc:
            raise SarvamAPIError("Sarvam returned an invalid response") from exc

        transcript = payload.get("transcript")
        if not isinstance(transcript, str):
            raise SarvamAPIError("Sarvam response did not include a transcript")

        detected_language = payload.get("language_code")
        return {
            "transcript": transcript.strip(),
            "language_code": detected_language if isinstance(detected_language, str) else None,
        }
