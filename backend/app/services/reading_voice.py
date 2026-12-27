"""Bounded speech operations. Stored text remains the source of truth; audio is ephemeral."""
import asyncio
import base64
import binascii
from collections import OrderedDict
from contextlib import contextmanager
from io import BytesIO
import logging
import math
import os
from threading import RLock
from time import monotonic, perf_counter
import wave
from weakref import WeakValueDictionary
from hashlib import sha256

import httpx
from fastapi import HTTPException

from app.database import get_connection
from app.services.sarvam import SarvamAPIError, SarvamConfigurationError, SarvamService

logger = logging.getLogger(__name__)
STT_MODEL = 'saaras:v4'
TTS_MODEL = 'bulbul:v4-flash'
TTS_URL = 'https://api.sarvam.ai/text-to-speech'
LANGUAGES = dict(zip(
    ['en','hi','bn','kn','ml','mr','od','pa','ta','te','gu','as','ur','ne','kok','ks','sd','sa','sat','mni','brx','mai','doi'],
    ['English','Hindi','Bengali','Kannada','Malayalam','Marathi','Odia','Punjabi','Tamil','Telugu','Gujarati','Assamese','Urdu','Nepali','Konkani','Kashmiri','Sindhi','Sanskrit','Santali','Manipuri','Bodo','Maithili','Dogri']))
STT_LANGUAGES = {f'{code}-IN': name for code, name in LANGUAGES.items()}
TTS_LANGUAGES = {f'{code}-IN': LANGUAGES[code] for code in ['en','hi','bn','gu','kn','mr','pa','ta','te','ml','od']}
MAX_AUDIO_BYTES = 5 * 1024 * 1024
MAX_SECONDS = 30
CHUNK_LIMIT = 2400  # Below the documented 2,500-character REST limit.
CACHE_TTL = 900
CACHE_MAX_BYTES = 32 * 1024 * 1024
_cache = OrderedDict()
_cache_guard = RLock()
_locks = WeakValueDictionary()


@contextmanager
def connection_cursor():
    with get_connection() as conn, conn.cursor() as cursor:
        yield cursor


def validate_wav(audio, *, recording=True):
    try:
        with wave.open(BytesIO(audio), 'rb') as reader:
            params = reader.getparams()
            if (params.comptype != 'NONE' or params.sampwidth != 2 or params.nchannels != 1
                    or params.framerate != 16000 or params.nframes <= 0):
                raise ValueError
            if recording and params.nframes > MAX_SECONDS * params.framerate:
                raise HTTPException(422, 'Recordings must be 30 seconds or shorter')
            # Check the actual payload, not only the claimed header length.
            frames = reader.readframes(params.nframes)
            if len(frames) != params.nframes * 2:
                raise ValueError
            return params.nframes / params.framerate, frames
    except (wave.Error, EOFError, ValueError, OverflowError) as exc:
        raise HTTPException(415, 'Use a valid mono 16-bit 16 kHz PCM WAV recording') from exc


def split_text(text):
    chunks = []
    while text:
        if len(text) <= CHUNK_LIMIT:
            chunks.append(text)
            break
        cut = max(text.rfind(mark, 0, CHUNK_LIMIT) for mark in ['. ', '। ', '\n', ' '])
        minimum = max(CHUNK_LIMIT // 2, len(text) - CHUNK_LIMIT)
        cut = cut + 1 if cut >= minimum else CHUNK_LIMIT
        chunks.append(text[:cut])
        text = text[cut:]
    return chunks


def reserve_usage(user_id, operation, model, language, units):
    try:
        rate = float(os.getenv('SARVAM_STT_INR_PER_MINUTE', '0.49')) / 60 if operation == 'transcribe' else float(os.getenv('SARVAM_TTS_INR_PER_1000_CHARS', '2')) / 1000
        if not math.isfinite(rate) or rate < 0:
            raise ValueError
    except ValueError as exc:
        raise SarvamConfigurationError('Voice cost estimates are not configured correctly. Please use text for now.') from exc
    with connection_cursor() as cursor:
        # Serialize only reservations, never hold a DB lock during a provider call.
        cursor.execute('SELECT pg_advisory_xact_lock(%s)', (7_400_000_000 + user_id,))
        cursor.execute("SELECT count(*) FROM reading_voice_usage WHERE user_id=%s AND created_at>now()-interval '1 minute'", (user_id,))
        if cursor.fetchone()[0] >= 12:
            raise HTTPException(429, 'Voice request limit reached. Wait a minute, or continue using text.')
        cursor.execute('''INSERT INTO reading_voice_usage(user_id,operation,model,language_code,units,estimated_cost_inr,status)
            VALUES(%s,%s,%s,%s,%s,%s,'pending') RETURNING usage_id''', (user_id,operation,model,language,units,units*rate))
        return cursor.fetchone()[0]


def finish_usage(usage_id, started, success):
    try:
        with connection_cursor() as cursor:
            cursor.execute('UPDATE reading_voice_usage SET elapsed_ms=%s,status=%s WHERE usage_id=%s',
                           ((perf_counter()-started)*1000, 'success' if success else 'failed', usage_id))
    except Exception:
        # A telemetry write failure must not discard a successful transcription/playback.
        logger.exception('Unable to finalize reading voice usage %s', usage_id)


async def transcribe(user_id, audio, language):
    seconds, frames = validate_wav(audio)
    # Never forward trailing/hidden audio chunks beyond the validated PCM frames.
    canonical = BytesIO()
    with wave.open(canonical,'wb') as writer:
        writer.setnchannels(1); writer.setsampwidth(2); writer.setframerate(16000)
        writer.writeframes(frames)
    usage_id = reserve_usage(user_id, 'transcribe', STT_MODEL, language, seconds)
    started = perf_counter()
    success = False
    try:
        result = await SarvamService().transcribe(canonical.getvalue(),filename='recording.wav',content_type='audio/wav',language_code=language)
        if not result['transcript']:
            raise HTTPException(422, 'No speech detected. Record again, or type your message.')
        success = True
        return {**result, 'duration_seconds': seconds}
    finally:
        finish_usage(usage_id, started, success)


class BulbulService:
    def __init__(self, *, api_key=None, transport=None):
        self.api_key = (api_key or os.getenv('SARVAM_API_KEY', '')).strip()
        self.transport = transport

    async def synthesize(self, text, language):
        if not self.api_key or self.api_key.startswith('replace_'):
            raise SarvamConfigurationError('Sarvam text-to-speech is not configured')
        payload = {'text': text, 'language_code': language, 'model': TTS_MODEL,
                   'speech_sample_rate': 16000, 'output_audio_codec': 'wav'}
        # Omission uses the provider's documented default persona, not a v3 speaker ID.
        if os.getenv('SARVAM_TTS_SPEAKER'):
            payload['speaker'] = os.environ['SARVAM_TTS_SPEAKER']
        try:
            async with httpx.AsyncClient(timeout=45, transport=self.transport) as client:
                response = await client.post(TTS_URL,headers={'api-subscription-key': self.api_key},json=payload)
            if response.status_code == 429:
                raise SarvamAPIError('Speech provider is busy. Please retry shortly.',429)
            if response.status_code >= 400:
                raise SarvamAPIError('Speech is unavailable for this text or language. You can still read it.')
            data = response.json()
            if not isinstance(data, dict):
                raise ValueError
            audios = data.get('audios')
            if not isinstance(audios, list) or len(audios) != 1 or not isinstance(audios[0], str):
                raise ValueError
            audio = base64.b64decode(audios[0], validate=True)
            if len(audio) > 12 * 1024 * 1024:
                raise ValueError
            validate_wav(audio, recording=False)
            return audio
        except httpx.TimeoutException as exc:
            raise SarvamAPIError('Speech synthesis timed out. Please retry.',504) from exc
        except httpx.HTTPError as exc:
            raise SarvamAPIError('Unable to reach speech synthesis. Text is still available.') from exc
        except (ValueError, binascii.Error, HTTPException) as exc:
            raise SarvamAPIError('Speech provider returned invalid audio. Please retry.') from exc


def cached(key):
    with _cache_guard:
        now = monotonic()
        for old in list(_cache):
            if _cache[old][0] < now:
                del _cache[old]
        value = _cache.get(key)
        if value:
            _cache.move_to_end(key)
            return value[1]
    return None


def cache_audio(key, audio):
    with _cache_guard:
        _cache[key] = (monotonic() + CACHE_TTL, audio)
        while sum(len(value[1]) for value in _cache.values()) > CACHE_MAX_BYTES or len(_cache) > 128:
            _cache.popitem(last=False)


async def synthesize(user_id, source_kind, source_id, text, language):
    # Collapse concurrent playback requests for this reader in this process.
    lock = _locks.setdefault(user_id, asyncio.Lock())
    async with lock:
        output = []
        calls = 0
        for chunk in split_text(text):
            digest = sha256((TTS_MODEL + os.getenv('SARVAM_TTS_SPEAKER','') + language + chunk).encode()).hexdigest()
            key = (user_id, source_kind, source_id, digest)
            audio = cached(key)
            if audio is None:
                usage_id = reserve_usage(user_id,'synthesize',TTS_MODEL,language,len(chunk))
                started = perf_counter()
                success = False
                try:
                    audio = await BulbulService().synthesize(chunk,language)
                    cache_audio(key,audio)
                    calls += 1
                    success = True
                finally:
                    finish_usage(usage_id,started,success)
            output.append(audio)
        # Same fixed PCM format across chunks; one seekable browser track.
        result = BytesIO()
        with wave.open(result,'wb') as writer:
            writer.setnchannels(1); writer.setsampwidth(2); writer.setframerate(16000)
            for audio in output:
                _, frames = validate_wav(audio,recording=False)
                writer.writeframes(frames)
        return {'audio': base64.b64encode(result.getvalue()).decode(), 'content_type': 'audio/wav',
                'provider_calls': calls, 'cached': calls == 0}
