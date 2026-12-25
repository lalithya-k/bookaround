import asyncio

import httpx

from app.routers import voice
from app.services.sarvam import SARVAM_SPEECH_TO_TEXT_URL, SarvamAPIError, SarvamService


USER = {
    "username": "voice_reader",
    "name": "Voice Reader",
    "email": "voice@example.com",
    "password": "voice-search-password",
    "latitude": 17.385,
    "longitude": 78.4867,
}


def auth_headers(client):
    assert client.post("/users", json=USER).status_code == 201
    login = client.post(
        "/auth/login",
        json={"email": USER["email"], "password": USER["password"]},
    )
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_sarvam_service_uses_documented_rest_contract():
    async def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == SARVAM_SPEECH_TO_TEXT_URL
        assert request.headers["api-subscription-key"] == "test-sarvam-key"
        assert request.headers["content-type"].startswith("multipart/form-data; boundary=")
        body = (await request.aread()).decode("latin-1")
        assert 'name="file"; filename="voice-search.webm"' in body
        assert 'name="model"\r\n\r\nsaaras:v4' in body
        assert 'name="mode"\r\n\r\ntranscribe' in body
        assert 'name="language_code"\r\n\r\nte-IN' in body
        return httpx.Response(
            200,
            json={"transcript": "  మహాప్రస్థానం  ", "language_code": "te-IN"},
        )

    result = asyncio.run(
        SarvamService(
            "test-sarvam-key",
            transport=httpx.MockTransport(handler),
        ).transcribe(
            b"webm-audio",
            filename="voice-search.webm",
            content_type="audio/webm",
            language_code="te-IN",
        )
    )

    assert result == {"transcript": "మహాప్రస్థానం", "language_code": "te-IN"}


def test_voice_transcription_requires_authentication(client):
    response = client.post(
        "/voice/transcribe",
        data={"language_code": "en-IN"},
        files={"file": ("voice.webm", b"audio", "audio/webm")},
    )
    assert response.status_code == 401


def test_voice_transcription_validates_and_returns_transcript(client, monkeypatch):
    headers = auth_headers(client)
    captured = {}

    async def transcribe(_service, audio, **options):
        captured.update(audio=audio, **options)
        return {"transcript": "God of Small Things", "language_code": "en-IN"}

    monkeypatch.setattr(SarvamService, "transcribe", transcribe)
    response = client.post(
        "/voice/transcribe",
        headers=headers,
        data={"language_code": "en-IN"},
        files={"file": ("voice-search.webm", b"valid-audio", "audio/webm;codecs=opus")},
    )

    assert response.status_code == 200
    assert response.json() == {
        "transcript": "God of Small Things",
        "language_code": "en-IN",
    }
    assert captured == {
        "audio": b"valid-audio",
        "filename": "voice-search.webm",
        "content_type": "audio/webm",
        "language_code": "en-IN",
    }


def test_voice_transcription_rejects_invalid_inputs(client):
    headers = auth_headers(client)

    invalid_language = client.post(
        "/voice/transcribe",
        headers=headers,
        data={"language_code": "fr-FR"},
        files={"file": ("voice.webm", b"audio", "audio/webm")},
    )
    assert invalid_language.status_code == 422

    invalid_format = client.post(
        "/voice/transcribe",
        headers=headers,
        data={"language_code": "hi-IN"},
        files={"file": ("voice.txt", b"not-audio", "text/plain")},
    )
    assert invalid_format.status_code == 415

    empty = client.post(
        "/voice/transcribe",
        headers=headers,
        data={"language_code": "te-IN"},
        files={"file": ("voice.webm", b"", "audio/webm")},
    )
    assert empty.status_code == 400

    oversized = client.post(
        "/voice/transcribe",
        headers=headers,
        data={"language_code": "en-IN"},
        files={"file": ("voice.webm", b"x" * (voice.MAX_AUDIO_BYTES + 1), "audio/webm")},
    )
    assert oversized.status_code == 413


def test_voice_transcription_handles_empty_and_provider_failures(client, monkeypatch):
    headers = auth_headers(client)

    async def empty_transcript(*_args, **_kwargs):
        return {"transcript": "", "language_code": "hi-IN"}

    monkeypatch.setattr(SarvamService, "transcribe", empty_transcript)
    empty = client.post(
        "/voice/transcribe",
        headers=headers,
        data={"language_code": "hi-IN"},
        files={"file": ("voice.webm", b"audio", "audio/webm")},
    )
    assert empty.status_code == 422
    assert empty.json()["detail"] == "No speech was detected in the recording"

    async def provider_failure(*_args, **_kwargs):
        raise SarvamAPIError("Sarvam rate limit reached. Please try again shortly.", 429)

    monkeypatch.setattr(SarvamService, "transcribe", provider_failure)
    failed = client.post(
        "/voice/transcribe",
        headers=headers,
        data={"language_code": "en-IN"},
        files={"file": ("voice.webm", b"audio", "audio/webm")},
    )
    assert failed.status_code == 429
