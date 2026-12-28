from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

import pytest

from app.database import get_connection
from app.services.reading_companion import MODE_PROMPTS, ReadingCompanionService, concise_turn
from app.services.reading_memories import ReadingMemoryService
from tests.test_companion import FakeChat, request, setup_shelf
from tests.test_memories import MemoryChat, REFLECTION, TAKEAWAY, approve_suggestions, candidate, seed_exchange
from tests.test_p2p import register_and_login


def suggested(client):
    uid,headers,bid=setup_shelf(client)
    _,eid=seed_exchange(uid,bid)
    ReadingMemoryService(MemoryChat([candidate(eid)])).extract(uid,bid)
    # Preserve coverage for pre-fix suggestions without changing existing reader data.
    with get_connection() as conn,conn.cursor() as cursor:
        cursor.execute("UPDATE reading_memory SET state='SUGGESTED',next_review_at=NULL")
    memory=client.get('/reading-memories/suggestions',headers=headers).json()[0]
    return uid,headers,bid,memory


def test_suggestion_approval_dismissal_edit_and_immediate_visibility(client):
    uid,headers,bid,memory=suggested(client)
    assert memory['state']=='SUGGESTED' and memory['next_review_at'] is None
    assert client.get('/reading-memories',headers=headers).json()['items']==[]
    _,other=register_and_login(client,'retention_other','retention-other@example.com',12.9,77.5)
    mid=memory['memory_id'];base=f'/reading-memories/{mid}'
    assert client.get('/reading-memories/suggestions',headers=other).json()==[]
    assert client.post(base+'/decision',headers=other,json={'decision':'save','expected_updated_at':memory['updated_at']}).status_code==404
    assert client.post('/reading-voice/synthesize',headers=headers,json={'source_kind':'memory','source_id':mid,'language_code':'en-IN'}).status_code==404
    changed=client.patch(base,headers=headers,json={'text':REFLECTION+' I want to return to this feeling.',
        'category':memory['category'],'expected_updated_at':memory['updated_at']}).json()
    saved=client.post(base+'/decision',headers=headers,json={'decision':'save','expected_updated_at':changed['updated_at']})
    assert saved.status_code==200
    value=saved.json()
    assert value['is_edited'] and value['source_excerpt']==REFLECTION
    assert datetime.fromisoformat(value['next_review_at'])>datetime.now(timezone.utc)+timedelta(hours=23)
    assert client.get('/reading-memories',headers=headers).json()['items'][0]['memory_id']==mid
    assert client.get('/reading-memories/review-summary',headers=headers).json()['due_count']==0
    assert client.post(base+'/decision',headers=headers,json={'decision':'save','expected_updated_at':changed['updated_at']}).status_code==409
    _,eid=seed_exchange(uid,bid,TAKEAWAY)
    ReadingMemoryService(MemoryChat([candidate(eid,TAKEAWAY,'KEY_TAKEAWAY')])).extract(uid,bid)
    with get_connection() as conn,conn.cursor() as cursor:
        cursor.execute("UPDATE reading_memory SET state='SUGGESTED',next_review_at=NULL WHERE source_exchange_id=%s",(eid,))
    second=client.get('/reading-memories/suggestions',headers=headers).json()[0]
    assert client.post(f"/reading-memories/{second['memory_id']}/decision",headers=headers,json={'decision':'dismiss','expected_updated_at':second['updated_at']}).status_code==200
    _,repeat=seed_exchange(uid,bid,TAKEAWAY)
    chat=MemoryChat([candidate(repeat,TAKEAWAY)])
    assert ReadingMemoryService(chat).extract(uid,bid).status=='skipped' and not chat.calls
    assert client.get('/reading-memories/suggestions',headers=headers).json()==[]


def test_manual_revisit_reveal_privacy_and_progressive_due_schedule(client,monkeypatch):
    _,headers,_,memory=suggested(client)
    approve_suggestions(client,headers)
    memory=client.get('/reading-memories',headers=headers).json()['items'][0]
    base=f"/reading-memories/{memory['memory_id']}"
    _,other=register_and_login(client,'review_other','review-other@example.com',12.9,77.5)
    def start(scheduled=False):
        result=client.post(base+'/revisit',headers=headers,json={'scheduled':scheduled})
        assert result.status_code==200
        value=result.json()
        assert not {'text','source_excerpt','category'} & value.keys()
        assert REFLECTION not in result.text
        return base+f"/revisits/{value['revisit_id']}"
    assert client.post(base+'/revisit',headers=headers,json={'scheduled':True}).status_code==409
    manual=start()
    assert client.post(manual+'/complete',headers=headers).status_code==409
    assert client.post(manual+'/reveal',headers=other).status_code==404
    assert client.post(manual+'/complete',headers=other).status_code==404
    assert client.post(manual+'/reveal',headers=headers).json()['text']==REFLECTION
    complete=client.post(manual+'/complete',headers=headers).json()
    assert not complete['schedule_advanced'] and complete['memory']['next_review_at']==memory['next_review_at']
    assert complete['memory']['review_count']==0
    assert client.post(manual+'/complete',headers=headers).json()['already_completed']
    # Advance an injected clock, never database/user/demo timestamps.
    for index,days in enumerate([3,7,14,30,30],1):
        now=datetime.fromisoformat(memory['next_review_at'])+timedelta(seconds=1)
        monkeypatch.setattr('app.routers.memories.review_clock',lambda:now)
        first=start(True);concurrent=start(True);unscheduled=start()
        for path in [first,concurrent,unscheduled]:
            assert client.post(path+'/reveal',headers=headers).status_code==200
        value=client.post(first+'/complete',headers=headers).json()
        assert value['schedule_advanced']
        memory=value['memory']
        assert memory['review_count']==index and memory['review_stage']==min(index,4)
        assert datetime.fromisoformat(memory['next_review_at'])==now+timedelta(days=days)
        assert not client.post(concurrent+'/complete',headers=headers).json()['schedule_advanced']
        assert not client.post(unscheduled+'/complete',headers=headers).json()['schedule_advanced']


@pytest.mark.parametrize('mode',list(MODE_PROMPTS))
def test_modes_share_pipeline_and_idempotency(client,mode):
    uid,_,bid=setup_shelf(client)
    fake=FakeChat();body=request('A scene left me feeling unexpectedly hopeful.');body.mode=mode
    service=ReadingCompanionService(fake)
    service.send(uid,bid,body)
    assert MODE_PROMPTS[mode] in fake.calls[0]['messages'][0]['content']
    assert 'Never quiz, score, grade' in fake.calls[0]['messages'][0]['content']
    service.send(uid,bid,body)
    assert len(fake.calls)==1
    body.mode='reflect' if mode!='reflect' else 'discuss'
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as error:
        service.send(uid,bid,body)
    assert error.value.status_code==409


def test_existing_memory_additive_migration_preserves_text_and_initializes_schedule(client):
    _,headers,_,_=suggested(client);approve_suggestions(client,headers)
    with get_connection() as conn, conn.transaction(force_rollback=True), conn.cursor() as cursor:
        # Recreate only the pre-016 shape inside the disposable test transaction.
        cursor.execute('DROP TABLE reading_memory_revisit')
        cursor.execute('ALTER TABLE reading_memory DROP COLUMN state,DROP COLUMN next_review_at,DROP COLUMN review_count,DROP COLUMN review_stage')
        cursor.execute('ALTER TABLE reading_exchange DROP COLUMN mode')
        script=Path(__file__).resolve().parents[1]/'migrations'/'016_reading_retention.sql'
        cursor.execute(script.read_text(encoding='utf-8'))
        cursor.execute("SELECT text,state,next_review_at=COALESCE(last_revisited_at,created_at)+INTERVAL '1 day',review_count,review_stage FROM reading_memory")
        assert cursor.fetchone()==(REFLECTION,'SAVED',True,0,0)


def test_revisit_mode_uses_only_approved_owned_book_memories(client):
    uid,headers,bid,_=suggested(client)
    fake=FakeChat();service=ReadingCompanionService(fake)
    body=request();body.mode='revisit'
    service.send(uid,bid,body)
    context=json.loads(fake.calls[-1]['messages'][1]['content'].split('(data): ',1)[1])
    assert context['reader_owned_saved_reflections_unverified']==[]
    approve_suggestions(client,headers)
    body=request(revision=1);body.mode='revisit'
    service.send(uid,bid,body)
    context=json.loads(fake.calls[-1]['messages'][1]['content'].split('(data): ',1)[1])
    assert context['reader_owned_saved_reflections_unverified']==[REFLECTION]
    assert 'do not add another closing follow-up question' in fake.calls[-1]['messages'][0]['content']


def test_conservative_followup_spacing_without_another_model_call():
    observation='It sounds like the uncertainty connected with something important in your own experience.'
    assert concise_turn(observation+' What feeling stayed with you?',True)==observation
    assert concise_turn(observation+' What feeling stayed with you?',False).endswith('?')
    assert concise_turn('What feeling stayed with you?',True)=='What feeling stayed with you?'
    assert concise_turn('Is control always helpful? '+observation,True).startswith('Is control')
