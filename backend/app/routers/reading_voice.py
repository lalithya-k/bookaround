from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, ConfigDict, Field

from app.database import get_connection
from app.security import CurrentUser
from app.services import reading_voice as speech
from app.services.reading_companion import load_book
from app.services.sarvam import SarvamAPIError, SarvamConfigurationError

router = APIRouter(prefix='/reading-voice', tags=['reading voice'])


class PlaybackRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    source_kind: Literal['exchange', 'memory']
    source_id: int = Field(gt=0)
    language_code: str = Field(max_length=12)


def playback_text(user_id, source_kind, source_id):
    with get_connection() as conn, conn.cursor() as cursor:
        if source_kind == 'exchange':
            cursor.execute('''SELECT e.assistant_message FROM reading_exchange e
                JOIN reading_conversation c ON c.conversation_id=e.conversation_id
                JOIN user_book ub ON ub.user_id=c.user_id AND ub.book_id=c.book_id
                WHERE e.exchange_id=%s AND c.user_id=%s''', (source_id,user_id))
        else:
            cursor.execute("SELECT text FROM reading_memory WHERE memory_id=%s AND user_id=%s AND state='SAVED'", (source_id,user_id))
        row = cursor.fetchone()
        if not row:
            raise HTTPException(404, 'Saved reading text not found')
        return row[0]


@router.post('/transcribe')
async def transcribe(current_user: CurrentUser, file: Annotated[UploadFile, File()],
                     book_id: Annotated[int, Form(gt=0)], language_code: Annotated[str, Form()] = 'en-IN',
                     memory_id: Annotated[int | None, Form(gt=0)] = None):
    try:
        if language_code not in speech.STT_LANGUAGES and language_code != 'unknown':
            raise HTTPException(422, 'Choose a supported transcription language')
        with get_connection() as conn, conn.cursor() as cursor:
            if memory_id is None:
                load_book(cursor,current_user.user_id,book_id)
            else:
                cursor.execute("SELECT 1 FROM reading_memory WHERE memory_id=%s AND user_id=%s AND book_id=%s AND state='SAVED'",
                    (memory_id,current_user.user_id,book_id))
                if not cursor.fetchone():
                    raise HTTPException(404,'Saved reading memory not found')
        if (file.content_type or '').split(';')[0] not in {'audio/wav','audio/x-wav'} or not (file.filename or '').lower().endswith('.wav'):
            raise HTTPException(415, 'Companion recordings must be PCM WAV')
        audio = await file.read(speech.MAX_AUDIO_BYTES + 1)
        if not audio:
            raise HTTPException(400, 'The recording is empty')
        if len(audio) > speech.MAX_AUDIO_BYTES:
            raise HTTPException(413, 'Recordings must be 5 MB or smaller')
        return await speech.transcribe(current_user.user_id,audio,language_code)
    except SarvamConfigurationError as exc:
        raise HTTPException(503,str(exc)) from exc
    except SarvamAPIError as exc:
        raise HTTPException(exc.status_code,str(exc)) from exc
    finally:
        await file.close()


@router.post('/synthesize')
async def synthesize(current_user: CurrentUser, body: PlaybackRequest):
    if body.language_code not in speech.TTS_LANGUAGES:
        raise HTTPException(422, 'Playback is available in English and ten supported Indian languages')
    text = playback_text(current_user.user_id,body.source_kind,body.source_id)
    try:
        return await speech.synthesize(current_user.user_id,body.source_kind,body.source_id,text,body.language_code)
    except SarvamConfigurationError as exc:
        raise HTTPException(503,str(exc)) from exc
    except SarvamAPIError as exc:
        raise HTTPException(exc.status_code,str(exc)) from exc


@router.get('/usage')
def usage(current_user: CurrentUser):
    with get_connection() as conn, conn.cursor() as cursor:
        cursor.execute('''SELECT operation, model, count(*), sum(units), sum(estimated_cost_inr),
            avg(elapsed_ms), count(*) FILTER(WHERE status='failed'), count(*) FILTER(WHERE status='pending')
            FROM reading_voice_usage WHERE user_id=%s GROUP BY operation,model ORDER BY operation''', (current_user.user_id,))
        return {'items': [dict(zip(['operation','model','provider_attempts','units','estimated_cost_inr','mean_latency_ms','failed_attempts','pending_attempts'],row)) for row in cursor.fetchall()],
                'notice': 'Estimated INR at configured pay-as-you-go rates, excluding tax. Failed/pending attempts are conservatively included; actual provider billing can differ. Cache hits and browser replay make no provider call.'}
