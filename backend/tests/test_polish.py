import pytest

from app.database import get_connection
from app.discovery.conversation import ConversationalDiscoveryService
from app.discovery.retrieval import HybridRetrievalService
from app.schemas.conversation import ConversationRequest
from app.utils.search import normalize_search
from tests.test_conversation import FakeChat, user
from tests.test_phase2 import register_and_login


@pytest.mark.parametrize("query,expected", [
    ("  Homo   sapiens.  ", "homo sapiens"),
    ("HOMO\nsapiens!?", "homo sapiens"),
    ("मानव इतिहास।", "मानव इतिहास"),
    ("తెలుగు పుస్తకం。", "తెలుగు పుస్తకం"),
    ("C++", "c++"), ("C#", "c#"), ("O'Reilly", "o'reilly"),
    ("Science: A History", "science: a history"),
    ("978-0-306-40615-7.", "978-0-306-40615-7"),
    ("Cafe\u0301", "café"), (" ... ", ""),
])
def test_search_normalization_preserves_meaningful_text(query, expected):
    assert normalize_search(query) == expected
    assert normalize_search(expected) == expected


def test_catalogue_and_discovery_use_same_search_normalization(client):
    with get_connection() as conn, conn.cursor() as cursor:
        ids = {}
        for title, isbn in [("Homo sapiens", "9780306406157"), ("C++", None),
                            ("C", None), ("मानव इतिहास", None), ("Café", None),
                            ("100% Focus", None), ("1000 Focus", None)]:
            cursor.execute("""INSERT INTO books(title,author,authors,isbn_13)
                VALUES(%s,'Author',ARRAY['Author'],%s) RETURNING book_id""", (title, isbn))
            ids[title] = cursor.fetchone()[0]
    for query in ["Homo sapiens", " Homo   SAPIENS. ", "HOMO\nsapiens!?", "978-0-306-40615-7."]:
        response = client.get('/books', params={'search': query})
        assert response.status_code == 200
        assert [book['book_id'] for book in response.json()] == [ids['Homo sapiens']]
        result = HybridRetrievalService().search(query, mode='keyword')
        assert result['results'][0]['book_id'] == ids['Homo sapiens']
        assert any([result['results'][0]['ranking']['exact_title'], result['results'][0]['ranking']['exact_isbn']])
    for query, title in [("C++", "C++"), ("मानव इतिहास।", "मानव इतिहास"), ("Cafe\u0301.", "Café"), ("100% Focus", "100% Focus")]:
        assert [book['book_id'] for book in client.get('/books', params={'search': query}).json()] == [ids[title]]
    assert client.get('/books', params={'search': '%'}).headers['x-total-count'] == '1'
    assert client.get('/books', params={'search': '_'}).json() == []
    # Exact voice-like searches never invoke the LLM, and keep the original utterance in intent.
    original = 'Homo sapiens.'
    chat = FakeChat([])
    result = ConversationalDiscoveryService(chat, HybridRetrievalService()).discover(ConversationRequest(message=original), user())
    assert not chat.calls and result['recommendations'][0]['book']['book_id'] == ids['Homo sapiens']
    assert result['intent'].semantic_query == original


def test_validation_never_echoes_credentials_or_private_input(client):
    secret = 'short!'
    response = client.post('/users', json={'username': 'a', 'name': 'Reader', 'email': 'reader@example.com', 'password': secret})
    assert response.status_code == 422
    assert secret not in response.text and 'input' not in response.text
    assert response.headers['cache-control'] == 'no-store'
    assert all(set(error) == {'loc', 'msg', 'type'} for error in response.json()['detail'])
    blank = client.post('/users', json={'username': 'valid_reader', 'name': '   ', 'email': 'reader@example.com', 'password': 'valid-password'})
    assert blank.status_code == 422


def test_production_preview_cors_and_private_cache_headers(client):
    response = client.get('/health', headers={'Origin': 'http://127.0.0.1:4173'})
    assert response.headers['access-control-allow-origin'] == 'http://127.0.0.1:4173'
    assert response.headers['x-content-type-options'] == 'nosniff'
    assert response.headers['cache-control'] == 'no-store'
    assert 'access-control-allow-origin' not in client.get('/health', headers={'Origin': 'https://untrusted.example'}).headers


def test_blank_catalogue_and_meeting_details_are_rejected(client):
    _, headers = register_and_login(client, 'input_reader', 'input@example.com', 12.9, 77.5)
    assert client.post('/books', headers=headers, json={'title': '   '}).status_code == 422
    book = client.post('/books', headers=headers, json={'title': '  Meaningful title  '}).json()
    assert book['title'] == 'Meaningful title'
    terms = {'book_id': book['book_id'], 'fee': 0, 'condition': 'GOOD', 'pickup_locality': 'Library', 'pickup_details': 'Public main entrance'}
    for field in ['pickup_locality', 'pickup_details']:
        assert client.post('/copies', headers=headers, json={**terms, field: '     '}).status_code == 422
    copy = client.post('/copies', headers=headers, json=terms).json()
    assert client.patch(f"/copies/{copy['copy_id']}", headers=headers, json={'pickup_details': '     '}).status_code == 422


def test_auth_throttle_precedes_password_work_and_recovers(client, monkeypatch):
    from app.services import auth_limits
    clock = [100.0]
    monkeypatch.setattr(auth_limits, 'monotonic', lambda: clock[0])
    calls = []
    monkeypatch.setattr('app.routers.auth.verify_password', lambda *args: calls.append(1) or False)
    credentials = {'email': 'unknown@example.com', 'password': 'wrong-password'}
    for _ in range(20):
        assert client.post('/auth/login', json=credentials).status_code == 401
    blocked = client.post('/auth/login', json=credentials)
    assert blocked.status_code == 429 and int(blocked.headers['retry-after']) > 0
    assert len(calls) == 20
    clock[0] += 61
    assert client.post('/auth/login', json=credentials).status_code == 401
    assert len(calls) == 21
