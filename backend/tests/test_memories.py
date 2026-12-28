from uuid import uuid4

from app.database import get_connection
from app.discovery.llm import LLMAPIError, StructuredCompletion
from app.schemas.memory import ExtractedMemory, MemoryExtraction
from app.services.reading_memories import ReadingMemoryService, near_duplicate
from app.services.reading_companion import reset_conversation
from tests.test_companion import FakeChat as CompanionChat, request, setup_shelf
from tests.test_p2p import register_and_login


REFLECTION = "I connect Paul's uncertainty with my own career decisions, because choosing a path without knowing the outcome makes me anxious."
TAKEAWAY = "My takeaway is to keep my book next to the kettle so that making tea becomes a cue to read a few pages every morning."


def seed_exchange(uid, book_id, text=REFLECTION, assistant='An unverified claim about a fictional event.'):
    with get_connection() as conn, conn.cursor() as cursor:
        cursor.execute('INSERT INTO reading_conversation(user_id,book_id) VALUES(%s,%s) ON CONFLICT DO NOTHING', (uid,book_id))
        cursor.execute('SELECT conversation_id FROM reading_conversation WHERE user_id=%s AND book_id=%s', (uid,book_id))
        conv_id=cursor.fetchone()[0]
        cursor.execute('''INSERT INTO reading_exchange(conversation_id,request_id,user_message,assistant_message,
            familiarity,prompt_version,total_tokens,elapsed_ms) VALUES(%s,%s,%s,%s,'uncertain','test',1,1) RETURNING exchange_id''',
            (conv_id,uuid4(),text,assistant))
        return conv_id,cursor.fetchone()[0]


class MemoryChat:
    def __init__(self, candidates=None, callback=None, fail=False):
        self.candidates=candidates or []
        self.calls=[]
        self.callback=callback
        self.fail=fail

    def complete_structured(self, **kwargs):
        self.calls.append(kwargs)
        if self.callback:
            self.callback()
        if self.fail:
            raise LLMAPIError('provider failed',503,True)
        return StructuredCompletion(MemoryExtraction(memories=self.candidates),120,60,180)


def candidate(eid,text=REFLECTION,category='PERSONAL_REFLECTION'):
    return ExtractedMemory(source_exchange_id=eid,excerpt=text,category=category)


def approve_suggestions(client,headers):
    for item in client.get('/reading-memories/suggestions',headers=headers).json():
        result=client.post(f"/reading-memories/{item['memory_id']}/decision",headers=headers,
            json={'decision':'save','expected_updated_at':item['updated_at']})
        assert result.status_code==200


def test_memory_persistence_source_edit_delete_and_privacy(client):
    uid,headers,bid=setup_shelf(client)
    conv,eid=seed_exchange(uid,bid)
    chat=MemoryChat([candidate(eid)])
    result=ReadingMemoryService(chat).extract(uid,bid)
    assert result.saved_count==1 and result.provider_calls==1
    assert ReadingMemoryService(chat).extract(uid,bid).status=='up_to_date'
    assert len(chat.calls)==1
    assert result.suggested_count==0
    approve_suggestions(client,headers)
    page=client.get('/reading-memories',headers=headers).json()
    item=page['items'][0]
    assert item['state']=='SAVED' and item['next_review_at']
    assert client.get('/reading-memories/remember',headers=headers).json()==[]
    assert item['text']==REFLECTION and item['source_excerpt']==REFLECTION
    assert item['source_conversation_id']==conv and item['source_exchange_id']==eid
    assert client.get('/reading-memories').status_code==401
    _,other=register_and_login(client,'memory_other','memory-other@example.com',12.9,77.5)
    assert client.get('/reading-memories',headers=other).json()['items']==[]
    mid=item['memory_id']
    assert client.patch(f'/reading-memories/{mid}',headers=other,json={'text':TAKEAWAY,'category':'KEY_TAKEAWAY','expected_updated_at':item['updated_at']}).status_code==404
    assert client.delete(f'/reading-memories/{mid}',headers=other).status_code==404
    assert client.post(f'/reading-memories/{mid}/revisit',headers=other,json={}).status_code==404
    assert client.post('/reading-memories/extract',headers=other,json={'book_id':bid}).status_code==404
    changed=client.patch(f'/reading-memories/{mid}',headers=headers,json={'text':TAKEAWAY,'category':'KEY_TAKEAWAY','expected_updated_at':item['updated_at']})
    assert changed.status_code==200
    assert changed.json()['is_edited'] and changed.json()['source_excerpt']==REFLECTION
    assert client.patch(f'/reading-memories/{mid}',headers=headers,json={'text':REFLECTION,'category':'PERSONAL_REFLECTION','expected_updated_at':item['updated_at']}).status_code==409
    # Edited and original text both suppress regeneration from a later repeat.
    _,eid2=seed_exchange(uid,bid)
    assert ReadingMemoryService(MemoryChat([candidate(eid2)])).extract(uid,bid).saved_count==0
    assert client.delete(f'/reading-memories/{mid}',headers=headers).status_code==204
    assert ReadingMemoryService(chat).extract(uid,bid).status=='up_to_date'
    assert client.get('/reading-memories',headers=headers).json()['items']==[]


def test_exact_grounding_and_trivial_skip(client):
    uid,headers,bid=setup_shelf(client)
    seed_exchange(uid,bid,'Hello, thanks!')
    chat=MemoryChat()
    assert ReadingMemoryService(chat).extract(uid,bid).status=='skipped' and not chat.calls
    _,eid=seed_exchange(uid,bid)
    chat=MemoryChat([candidate(eid,'The assistant claims Jessica obeyed every order from the Sisterhood.'),
                     candidate(eid+999),candidate(eid,'choosing a path without knowing the outcome makes me anxious.')])
    result=ReadingMemoryService(chat).extract(uid,bid)
    assert result.saved_count==0 and result.rejected_count==3
    assert ReadingMemoryService(chat).extract(uid,bid).status=='up_to_date'
    # Long unrelated text is passed once for semantic rejection; never repeatedly reprocessed.
    seed_exchange(uid,bid,'Please help me debug a spreadsheet formula and calculate my grocery budget for the next several weeks of shopping.')
    empty=MemoryChat()
    assert ReadingMemoryService(empty).extract(uid,bid).saved_count==0
    assert ReadingMemoryService(empty).extract(uid,bid).status=='up_to_date' and len(empty.calls)==1


def test_near_duplicates_and_edit_conflict(client):
    uid,headers,bid=setup_shelf(client)
    _,eid=seed_exchange(uid,bid,TAKEAWAY)
    ReadingMemoryService(MemoryChat([candidate(eid,TAKEAWAY,'KEY_TAKEAWAY')])).extract(uid,bid)
    similar=TAKEAWAY.replace('every morning','each morning')
    assert near_duplicate(similar,[TAKEAWAY])
    assert not near_duplicate('I do not find the character brave because those choices endanger others.',
                              ['I do find the character brave because those choices endanger others.'])
    _,eid2=seed_exchange(uid,bid,similar)
    assert ReadingMemoryService(MemoryChat([candidate(eid2,similar,'KEY_TAKEAWAY')])).extract(uid,bid).saved_count==0
    _,eid3=seed_exchange(uid,bid)
    ReadingMemoryService(MemoryChat([candidate(eid3)])).extract(uid,bid)
    approve_suggestions(client,headers)
    items=client.get('/reading-memories',headers=headers).json()['items']
    assert len(items)==2
    assert client.patch(f"/reading-memories/{items[0]['memory_id']}",headers=headers,json={'text':similar,'category':'KEY_TAKEAWAY','expected_updated_at':items[0]['updated_at']}).status_code==409


def test_failure_cooldown_retry_and_conversation_is_not_interrupted(client,monkeypatch):
    uid,headers,bid=setup_shelf(client)
    monkeypatch.setattr('app.services.reading_companion.SarvamChatService',lambda **kw:CompanionChat())
    failing=MemoryChat(fail=True)
    monkeypatch.setattr('app.services.reading_memories.SarvamChatService',lambda **kw:failing)
    response=client.post(f'/bookshelf/{bid}/companion/messages',headers=headers,json=request(REFLECTION).model_dump(mode='json'))
    assert response.status_code==200
    assert len(client.get(f'/bookshelf/{bid}/companion',headers=headers).json()['exchanges'])==1
    assert len(failing.calls)==1
    assert ReadingMemoryService(failing).extract(uid,bid).status=='retry_later'
    assert len(failing.calls)==1
    with get_connection() as conn,conn.cursor() as cursor:
        cursor.execute('UPDATE reading_memory_checkpoint SET retry_after=NULL')
        cursor.execute('SELECT exchange_id FROM reading_exchange')
        eid=cursor.fetchone()[0]
    recovered=ReadingMemoryService(MemoryChat([candidate(eid)])).extract(uid,bid)
    assert recovered.saved_count==1


def test_reset_during_extraction_and_saved_source_survives_reset(client):
    uid,headers,bid=setup_shelf(client)
    conv,eid=seed_exchange(uid,bid)
    reset_chat=MemoryChat([candidate(eid)],callback=lambda:reset_conversation(uid,bid,0))
    assert ReadingMemoryService(reset_chat).extract(uid,bid).status=='busy'
    assert client.get('/reading-memories',headers=headers).json()['items']==[]
    _,eid2=seed_exchange(uid,bid)
    ReadingMemoryService(MemoryChat([candidate(eid2)])).extract(uid,bid)
    approve_suggestions(client,headers)
    reset_conversation(uid,bid,1)
    item=client.get('/reading-memories',headers=headers).json()['items'][0]
    assert item['source_exchange_id'] is None and item['source_excerpt']==REFLECTION
    assert item['source_conversation_id']==conv


def test_resurfacing_filter_and_lease_prevents_duplicate_calls(client):
    uid,headers,bid=setup_shelf(client)
    conv,eid=seed_exchange(uid,bid)
    inner=[]
    chat=MemoryChat([candidate(eid)],callback=lambda:inner.append(ReadingMemoryService(MemoryChat()).extract(uid,bid).status))
    ReadingMemoryService(chat).extract(uid,bid)
    assert inner==['busy']
    approve_suggestions(client,headers)
    assert client.get('/reading-memories/remember',headers=headers).json()==[]
    with get_connection() as conn,conn.cursor() as cursor:
        cursor.execute("UPDATE reading_memory SET next_review_at=CURRENT_TIMESTAMP-INTERVAL '1 day'")
    older=client.get(f'/reading-memories/remember?book_id={bid}',headers=headers).json()
    assert len(older)==1
    assert client.get('/reading-memories?book_id=999999',headers=headers).json()['items']==[]
    mid=older[0]['memory_id']
    session=client.post(f'/reading-memories/{mid}/revisit',headers=headers,json={'scheduled':True}).json()['revisit_id']
    assert client.post(f'/reading-memories/{mid}/revisits/{session}/reveal',headers=headers).status_code==200
    assert client.post(f'/reading-memories/{mid}/revisits/{session}/complete',headers=headers).json()['schedule_advanced']
    assert client.get('/reading-memories/remember',headers=headers).json()==[]
    assert client.get('/reading-memories/books',headers=headers).json()[0]['memory_count']==1
