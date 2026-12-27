import asyncio
import base64
from io import BytesIO
import json
import wave

import httpx
import pytest

from app.database import get_connection
from app.services import reading_voice as speech
from app.services.sarvam import SarvamAPIError
from app.services.reading_memories import ReadingMemoryService
from tests.test_companion import FakeChat, request, setup_shelf
from tests.test_memories import MemoryChat, REFLECTION, candidate, seed_exchange, approve_suggestions
from tests.test_p2p import register_and_login


def wav(seconds=1, rate=16000, width=2, channels=1):
    output=BytesIO()
    with wave.open(output,'wb') as writer:
        writer.setnchannels(channels);writer.setsampwidth(width);writer.setframerate(rate)
        writer.writeframes(b'\0' * int(seconds * rate * width * channels))
    return output.getvalue()


def test_provider_documented_bulbul_contract():
    def handler(req):
        assert str(req.url)==speech.TTS_URL
        assert req.headers['api-subscription-key']=='test-key'
        body=json.loads(req.content)
        assert body=={'text':'A reading reflection.', 'language_code':'en-IN', 'model':'bulbul:v4-flash', 'speech_sample_rate':16000,'output_audio_codec':'wav'}
        return httpx.Response(200,json={'audios':[base64.b64encode(wav()).decode()]})
    result=asyncio.run(speech.BulbulService(api_key='test-key',transport=httpx.MockTransport(handler)).synthesize('A reading reflection.','en-IN'))
    assert speech.validate_wav(result)[0]==1


@pytest.mark.parametrize('response', [httpx.Response(200,json={'audios':['invalid']}),httpx.Response(200,json=[]),httpx.Response(503,json={}),httpx.Response(429,json={})])
def test_provider_invalid_response_and_failure(response):
    service=speech.BulbulService(api_key='test-key',transport=httpx.MockTransport(lambda req:response))
    with pytest.raises(SarvamAPIError):
        asyncio.run(service.synthesize('Reflection','hi-IN'))


def test_recording_validation_auth_and_no_chat_side_effects(client,monkeypatch):
    uid,headers,bid=setup_shelf(client)
    captured=[]
    captured_sizes=[]
    async def fake(self,audio,**kwargs):
        captured.append(kwargs)
        captured_sizes.append(len(audio))
        return {'transcript':REFLECTION,'language_code':'en-IN'}
    monkeypatch.setattr(speech.SarvamService,'transcribe',fake)
    def post(audio=wav(), lang='en-IN', auth=headers, filename='recording.wav',mime='audio/wav'):
        return client.post('/reading-voice/transcribe',headers=auth,files={'file':(filename,audio,mime)},data={'book_id':bid,'language_code':lang})
    assert post(auth={}).status_code==401
    _,other=register_and_login(client,'voice_other','voice-other@example.com',12.9,77.5)
    assert post(auth=other).status_code==404
    assert post(lang='fr-FR').status_code==422
    assert post(filename='x.webm',mime='audio/webm').status_code==415
    assert post(audio=b'').status_code==400
    assert post(audio=b'x'*(speech.MAX_AUDIO_BYTES+1)).status_code==413
    for invalid in [b'not wav', wav(31), wav(rate=8000),wav(width=1),wav(channels=2),wav()[:-5],wav(0)]:
        assert post(audio=invalid).status_code in [415,422]
    assert not captured
    result=post(audio=wav()+b'hidden trailing data',lang='unknown')
    assert result.status_code==200 and result.json()['duration_seconds']==1
    assert result.json()['transcript']==REFLECTION and captured[0]['language_code']=='unknown'
    assert captured_sizes==[len(wav())]
    with get_connection() as conn,conn.cursor() as cursor:
        cursor.execute('SELECT count(*) FROM reading_exchange');assert cursor.fetchone()[0]==0
    # Confirmed transcription uses the very same companion save + memory hook.
    monkeypatch.setattr('app.services.reading_companion.SarvamChatService',lambda **kw:FakeChat())
    memory_hooks=[]
    monkeypatch.setattr('app.routers.companion.extract_after_exchange',lambda user,book:memory_hooks.append((user,book)))
    result=client.post(f'/bookshelf/{bid}/companion/messages',headers=headers,json=request(REFLECTION).model_dump(mode='json'))
    assert result.status_code==200 and result.json()['exchange']['user_message']==REFLECTION
    assert memory_hooks==[(uid,bid)]
    usage=client.get('/reading-voice/usage',headers=headers).json()['items'][0]
    assert usage['provider_attempts']==1 and usage['units']==1 and usage['estimated_cost_inr']==pytest.approx(.49/60)


def test_owned_playback_cache_long_text_edits_and_deleted_sources(client,monkeypatch):
    speech._cache.clear()
    uid,headers,bid=setup_shelf(client)
    _,eid=seed_exchange(uid,bid,assistant=('A thought about reading. '*170)[:4000])
    ReadingMemoryService(MemoryChat([candidate(eid)])).extract(uid,bid)
    approve_suggestions(client,headers)
    memory=client.get('/reading-memories',headers=headers).json()['items'][0]
    calls=[]
    async def fake(self,text,lang):
        calls.append((text,lang));assert len(text)<=2500
        return wav()
    monkeypatch.setattr(speech.BulbulService,'synthesize',fake)
    def post(kind='exchange',source=eid,auth=headers,lang='en-IN',**extra):
        return client.post('/reading-voice/synthesize',headers=auth,json={'source_kind':kind,'source_id':source,'language_code':lang,**extra})
    assert post(auth={}).status_code==401
    _,other=register_and_login(client,'speaker_other','speaker-other@example.com',12.9,77.5)
    assert post(auth=other).status_code==404
    assert post(lang='ur-IN').status_code==422
    assert post(text='client spoofed text').status_code==422
    result=post();assert result.status_code==200 and result.json()['provider_calls']==2
    assert speech.validate_wav(base64.b64decode(result.json()['audio']))[0]==2
    assert post().json()['cached'] and len(calls)==2
    mid=memory['memory_id']
    assert post('memory',mid,auth=other).status_code==404
    assert post('memory',mid).status_code==200
    assert post('memory',mid).json()['cached']
    assert client.patch(f'/reading-memories/{mid}',headers=headers,json={'text':REFLECTION+' I want to revisit this idea.', 'category':'PERSONAL_REFLECTION','expected_updated_at':memory['updated_at']}).status_code==200
    assert not post('memory',mid).json()['cached']
    assert len(calls)==4
    # Ownership/source lookup ALWAYS runs before consulting the audio cache.
    assert client.delete(f'/bookshelf/{bid}',headers=headers).status_code==204
    assert post().status_code==404
    assert post('memory',mid).status_code==200 # Independent saved memory remains private and usable.
    async def transcript(*args,**kwargs):return {'transcript':'A new reflection.','language_code':'en-IN'}
    monkeypatch.setattr(speech.SarvamService,'transcribe',transcript)
    def record(auth=headers,book=bid):
        return client.post('/reading-voice/transcribe',headers=auth,files={'file':('revisit.wav',wav(),'audio/wav')},
            data={'book_id':book,'memory_id':mid})
    assert record().status_code==200 # Revisit voice does not require an existing shelf entry.
    assert record(auth=other).status_code==404 and record(book=999999).status_code==404
    assert client.delete(f'/reading-memories/{mid}',headers=headers).status_code==204
    assert post('memory',mid).status_code==404
    assert client.get('/reading-voice/usage',headers=other).json()['items']==[]


def test_failures_ledger_and_rate_limit(client,monkeypatch):
    uid,headers,bid=setup_shelf(client)
    async def fail(*args,**kw): raise SarvamAPIError('Provider unavailable',503)
    monkeypatch.setattr(speech.SarvamService,'transcribe',fail)
    def post(): return client.post('/reading-voice/transcribe',headers=headers,files={'file':('r.wav',wav(),'audio/wav')},data={'book_id':bid})
    assert post().status_code==503
    row=client.get('/reading-voice/usage',headers=headers).json()['items'][0]
    assert row['failed_attempts']==1 and row['mean_latency_ms']>0
    for _ in range(11):
        speech.reserve_usage(uid,'transcribe',speech.STT_MODEL,'en-IN',1)
    assert post().status_code==429
    assert client.get('/reading-voice/usage').status_code==401


def test_chunking_and_cache_bounds(monkeypatch):
    text=('A meaningful thought. '*200)[:4000]
    assert ''.join(speech.split_text(text))==text
    assert max(map(len,speech.split_text('a'*4000)))==2400
    assert len(speech.split_text('a '*601+'b'*2798))==2
    assert max(map(len,speech.split_text('a'*2400+' '+'b'*1599)))<=2400
    speech._cache.clear()
    monkeypatch.setattr(speech,'CACHE_MAX_BYTES',8)
    speech.cache_audio('one',b'12345');speech.cache_audio('two',b'67890')
    assert speech.cached('one') is None and speech.cached('two')==b'67890'
    monkeypatch.setattr(speech,'monotonic',lambda:float('inf'))
    assert speech.cached('two') is None


def test_partial_failure_retry_and_concurrent_cache(client,monkeypatch):
    speech._cache.clear()
    uid,headers,bid=setup_shelf(client)
    calls=[]
    async def partial(self,text,lang):
        calls.append(text)
        if len(calls)==2:
            raise SarvamAPIError('second chunk failed')
        await asyncio.sleep(.01)
        return wav()
    monkeypatch.setattr(speech.BulbulService,'synthesize',partial)
    text='x'*4000
    with pytest.raises(SarvamAPIError):
        asyncio.run(speech.synthesize(uid,'exchange',1,text,'en-IN'))
    retry=asyncio.run(speech.synthesize(uid,'exchange',1,text,'en-IN'))
    assert retry['provider_calls']==1 and len(calls)==3 and len(calls[2])==1600
    async def parallel():
        return await asyncio.gather(*[speech.synthesize(uid,'exchange',2,'Another short reflection.','hi-IN') for _ in range(2)])
    results=asyncio.run(parallel())
    assert sum(item['provider_calls'] for item in results)==1 and len(calls)==4
    usage=next(item for item in client.get('/reading-voice/usage',headers=headers).json()['items'] if item['operation']=='synthesize')
    assert usage['provider_attempts']==4 and usage['failed_attempts']==1


def test_missing_configuration_and_empty_transcript(client,monkeypatch):
    from app.services.sarvam import SarvamConfigurationError
    uid,headers,bid=setup_shelf(client)
    async def missing(*args,**kwargs):raise SarvamConfigurationError('Speech is not configured')
    monkeypatch.setattr(speech.SarvamService,'transcribe',missing)
    def post():return client.post('/reading-voice/transcribe',headers=headers,files={'file':('r.wav',wav(),'audio/wav')},data={'book_id':bid})
    assert post().status_code==503
    async def empty(*args,**kwargs):return {'transcript':'','language_code':None}
    monkeypatch.setattr(speech.SarvamService,'transcribe',empty)
    assert post().status_code==422
    _,eid=seed_exchange(uid,bid)
    monkeypatch.setattr(speech.BulbulService,'synthesize',missing)
    assert client.post('/reading-voice/synthesize',headers=headers,json={'source_kind':'exchange','source_id':eid,'language_code':'en-IN'}).status_code==503
    monkeypatch.setenv('SARVAM_STT_INR_PER_MINUTE','invalid')
    assert post().status_code==503
