import json

import pytest

from app.database import get_connection
from app.discovery.llm import StructuredCompletion
from app.schemas.memory import ExtractedMemory, MemoryExtraction
from app.services.reading_companion import ReadingCompanionService, omit_progress_guesses
from app.services.reading_memories import ReadingMemoryService, extract_after_exchange
from tests.test_companion import FakeChat, request, setup_shelf
from tests.test_memories import MemoryChat, REFLECTION, candidate, seed_exchange
from tests.test_bookshelf import seed_book
from tests.test_p2p import register_and_login


def test_automatic_capture_visible_without_approval_and_retry_safe(client, monkeypatch):
    uid, headers, bid = setup_shelf(client)
    monkeypatch.setattr('app.services.reading_companion.SarvamChatService', lambda **kw: FakeChat())

    class Selector:
        calls = 0

        def complete_structured(self, **kwargs):
            self.calls += 1
            source = json.loads(kwargs['messages'][1]['content'])['exchanges'][-1]
            return StructuredCompletion(MemoryExtraction(memories=[ExtractedMemory(
                source_exchange_id=source['exchange_id'], category='PERSONAL_REFLECTION',
                excerpt=source['reader'])]), 1, 1, 2)

    selector = Selector()
    monkeypatch.setattr('app.services.reading_memories.SarvamChatService', lambda **kw: selector)
    base = f'/bookshelf/{bid}/companion'
    body = request(REFLECTION).model_dump(mode='json')
    response = client.post(base+'/messages', headers=headers, json=body)
    assert response.status_code == 200
    memory = client.get(f'/reading-memories?book_id={bid}', headers=headers).json()['items'][0]
    assert memory['text'] == memory['source_excerpt'] == REFLECTION
    assert memory['state'] == 'SAVED'
    assert client.get('/reading-memories/suggestions', headers=headers).json() == []
    assert client.get('/reading-memories/remember', headers=headers).json() == []
    assert client.post(base+'/messages', headers=headers, json=body).json() == response.json()
    # A reopened conversation still has the reader's reflection; no browser history is supplied.
    state = client.get(base, headers=headers).json()
    assert state['exchanges'][0]['user_message'] == REFLECTION
    for revision, message in [(1, 'Hello, thanks!'), (2, REFLECTION)]:
        assert client.post(base+'/messages', headers=headers, json=request(message, revision).model_dump(mode='json')).status_code == 200
    assert selector.calls == 1
    assert len(client.get('/reading-memories', headers=headers).json()['items']) == 1
    _, other = register_and_login(client, 'capture_other', 'capture-other@example.com', 12.9, 77.5)
    assert client.get('/reading-memories', headers=other).json()['items'] == []
    assert client.get(base, headers=other).status_code == 404
    with get_connection() as conn, conn.cursor() as cursor:
        cursor.execute('SELECT text,state FROM reading_memory WHERE user_id=%s', (uid,))
        assert cursor.fetchall() == [(REFLECTION, 'SAVED')]


@pytest.mark.parametrize('mode', ['discuss', 'recall', 'reflect', 'revisit'])
def test_latest_reflection_overrides_prior_denial_and_uses_only_owned_book_memories(client, mode):
    uid, headers, bid = setup_shelf(client)
    seed_exchange(uid, bid, 'What moved me about this book?', 'I have insufficient personal context to know what moved you.')
    _, eid = seed_exchange(uid, bid)
    ReadingMemoryService(MemoryChat([candidate(eid)])).extract(uid, bid)
    # Another book and reader must never enter this request's provider context.
    other_bid = seed_book('Another private book')
    seed_exchange(uid, other_bid, 'Secret other-book reflection', 'Private other-book reply')
    other, _ = register_and_login(client, 'context_other', 'context-other@example.com', 12.9, 77.5)
    seed_exchange(other['user_id'], bid, 'Secret other-reader reflection', 'Private other-reader reply')
    fake = FakeChat()
    body = request('His loneliness reminded me of home.')
    body.mode = mode
    ReadingCompanionService(fake).send(uid, bid, body)
    messages = fake.calls[0]['messages']
    assert messages[-1] == {'role': 'user', 'content': body.message}
    assert any('insufficient personal context' in item['content'] for item in messages)
    context = json.loads(messages[1]['content'].split('(data): ', 1)[1])
    assert context['reader_owned_saved_reflections_unverified'] == [REFLECTION]
    assert 'Secret other-' not in str(messages) and 'Private other-' not in str(messages)
    assert 'past lack of information, NOT a continuing restriction' in messages[0]['content']
    assert 'CURRENT reader message is the newest evidence' in messages[0]['content']


def test_short_meaningful_reflection_reaches_selector(client):
    uid, headers, bid = setup_shelf(client)
    reflection = 'His loneliness reminded me of home.'
    _, eid = seed_exchange(uid, bid, reflection)
    chat = MemoryChat([candidate(eid, reflection)])
    result = ReadingMemoryService(chat).extract(uid, bid)
    assert result.saved_count == 1 and len(chat.calls) == 1
    assert client.get('/reading-memories', headers=headers).json()['items'][0]['text'] == reflection


def test_observed_numeric_progress_plot_guess_is_omitted():
    refusal = 'I cannot verify chapter 8 or how it ends.'
    guess = 'At 20% progress, you are likely still in the early setup—perhaps arriving on Arrakis or meeting the Fremen—but I cannot confirm the exact chapter boundary or events.'
    invitation = 'If you describe what just happened, I can help you reflect on it.'
    reply = f'{refusal} {guess} {invitation}'
    assert omit_progress_guesses(reply, True) == f'{refusal} {invitation}'
    assert omit_progress_guesses(reply, False) == reply
    hindi = 'मैं पृष्ठों के आधार पर घटनाओं का अनुमान नहीं लगा सकता। आपने अभी जो पढ़ा है उसके बारे में बताइए।'
    assert omit_progress_guesses(hindi, True) == hindi


def test_background_hook_drains_old_batches_and_messages_appended_while_busy(client, monkeypatch):
    uid, headers, bid = setup_shelf(client)
    for _ in range(9):
        seed_exchange(uid, bid, 'Hi!')
    seed_exchange(uid, bid, REFLECTION)
    later = 'The quiet ending made me think about how I handle loneliness when I move to a new city.'

    class AppendingSelector:
        calls = 0

        def complete_structured(self, **kwargs):
            self.calls += 1
            source = json.loads(kwargs['messages'][1]['content'])['exchanges'][-1]
            if self.calls == 1:
                seed_exchange(uid, bid, later)
                # This second post-save hook sees the first request's active lease.
                extract_after_exchange(uid, bid)
            return StructuredCompletion(MemoryExtraction(memories=[ExtractedMemory(
                source_exchange_id=source['exchange_id'], excerpt=source['reader'],
                category='PERSONAL_REFLECTION')]), 1, 1, 2)

    selector = AppendingSelector()
    monkeypatch.setattr('app.services.reading_memories.SarvamChatService', lambda **kw: selector)
    extract_after_exchange(uid, bid)
    assert selector.calls == 2
    assert {item['text'] for item in client.get('/reading-memories', headers=headers).json()['items']} == {REFLECTION, later}
    assert client.get('/reading-memories/books', headers=headers).json()[0]['pending_exchanges'] == 0
