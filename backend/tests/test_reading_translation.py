import asyncio
import json

import httpx
import pytest

from app.services import reading_voice as speech
from app.services.sarvam import SarvamAPIError
from tests.test_companion import setup_shelf
from tests.test_memories import seed_exchange
from tests.test_reading_voice import wav

identify_original=speech.ReadingTextService.identify
translate_original=speech.ReadingTextService.translate


def test_documented_text_contracts():
    requests=[]
    def handler(request):
        assert request.headers['api-subscription-key']=='synthetic-key'
        body=json.loads(request.content);requests.append(body)
        if request.url.path=='/text-lid':
            assert len(body['input'])==1000
            return httpx.Response(200,json={'language_code':'en-IN','script_code':'Latn'})
        assert request.url.path=='/translate'
        assert body=={'input':'Reading makes me curious.','source_language_code':'en-IN','target_language_code':'te-IN',
            'model':'mayura:v1','mode':'formal','output_script':'fully-native'}
        return httpx.Response(200,json={'translated_text':'చదవడం నాకు ఆసక్తిని కలిగిస్తుంది.','source_language_code':'en-IN'})
    service=speech.ReadingTextService(api_key='synthetic-key',transport=httpx.MockTransport(handler))
    assert asyncio.run(identify_original(service,'a'*1500))=='en-IN'
    assert 'చదవడం' in asyncio.run(translate_original(service,'Reading makes me curious.','en-IN','te-IN'))
    assert len(requests)==2


@pytest.mark.parametrize('payload',[{},[],{'translated_text':''},{'translated_text':'Same text'},
    {'translated_text':'This is still English despite a Hindi request.'},{'translated_text':123}])
def test_malformed_translation_never_becomes_audio(payload):
    service=speech.ReadingTextService(api_key='synthetic-key',transport=httpx.MockTransport(lambda req:httpx.Response(200,json=payload)))
    with pytest.raises(SarvamAPIError):
        asyncio.run(translate_original(service,'Same text','en-IN','hi-IN'))


@pytest.mark.parametrize('status',[403,429,503])
def test_translation_provider_failures(status):
    service=speech.ReadingTextService(api_key='synthetic-key',transport=httpx.MockTransport(lambda req:httpx.Response(status,json={})))
    with pytest.raises(SarvamAPIError):
        asyncio.run(translate_original(service,'Reading matters.','en-IN','te-IN'))


def test_translate_before_speech_bypass_chunking_language_cache_and_failures(client,monkeypatch):
    speech._cache.clear();uid,headers,bid=setup_shelf(client)
    original='A reflection about making space for reading. '*64
    _,eid=seed_exchange(uid,bid,assistant=original)
    identified=[];translations=[];spoken=[]
    async def identify(self,text):identified.append(text);return 'en-IN'
    async def translate(self,text,source,target):
        assert source=='en-IN' and len(text)<=1000
        translations.append((text,target))
        return ('తెలుగు ఆలోచన ' if target=='te-IN' else 'हिन्दी विचार ')+text
    async def speak(self,text,target):spoken.append((text,target));return wav(.1)
    monkeypatch.setattr(speech.ReadingTextService,'identify',identify)
    monkeypatch.setattr(speech.ReadingTextService,'translate',translate)
    monkeypatch.setattr(speech.BulbulService,'synthesize',speak)
    def post(language):return client.post('/reading-voice/synthesize',headers=headers,json={'source_kind':'exchange','source_id':eid,'language_code':language})
    same=post('en-IN');assert same.status_code==200
    assert same.json()['translation_calls']==0 and not translations
    te=post('te-IN');assert te.status_code==200
    assert te.json()['translated'] and te.json()['source_language_code']=='en-IN'
    assert ''.join(value[0] for value in translations)==original
    assert all(target=='te-IN' for _,target in translations)
    assert post('te-IN').json()['cached']
    assert len(identified)==1
    from app.database import get_connection
    with get_connection() as conn,conn.cursor() as cursor:
        cursor.execute("UPDATE reading_voice_usage SET created_at=now()-interval '2 minutes' WHERE user_id=%s",(uid,))
    hindi=post('hi-IN');assert hindi.status_code==200 and not hindi.json()['cached']
    assert any(target=='hi-IN' and 'हिन्दी' in text for text,target in spoken)
    assert any(target=='te-IN' and 'తెలుగు' in text for text,target in spoken)
    # Content and TTS configuration changes invalidate cached synthesized audio.
    before=len(spoken)
    monkeypatch.setenv('SARVAM_TTS_SPEAKER','shubh_enhi_companion')
    # Avoid the deliberate per-minute limit for this independent cache assertion.
    from app.database import get_connection
    with get_connection() as conn,conn.cursor() as cursor:
        cursor.execute("UPDATE reading_voice_usage SET created_at=now()-interval '2 minutes' WHERE user_id=%s",(uid,))
    assert not post('en-IN').json()['cached'] and len(spoken)>before
    async def fail(*args):raise SarvamAPIError('Translation unavailable',503)
    speech._cache.clear();monkeypatch.setattr(speech.ReadingTextService,'translate',fail)
    before=len(spoken)
    assert post('te-IN').status_code==503 and len(spoken)==before
    ledger=client.get('/reading-voice/usage',headers=headers).json()['items']
    assert any(row['operation']=='translate' and row['failed_attempts']==1 for row in ledger)


def test_unknown_source_language_fails_without_english_fallback():
    service=speech.ReadingTextService(api_key='synthetic-key',transport=httpx.MockTransport(lambda req:httpx.Response(200,json={'language_code':'unknown'})))
    with pytest.raises(SarvamAPIError):asyncio.run(identify_original(service,'Unidentified text'))
