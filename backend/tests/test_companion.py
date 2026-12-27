from uuid import uuid4

import pytest

from app.database import get_connection
from app.discovery.llm import LLMAPIError, StructuredCompletion
from app.schemas.companion import CompanionReply, CompanionRequest
from app.services.reading_companion import ReadingCompanionService, read_state, reset_conversation
from tests.test_bookshelf import seed_book
from tests.test_p2p import register_and_login


class FakeChat:
    def __init__(self, callback=None):
        self.calls = []
        self.callback = callback

    def complete_structured(self, **kwargs):
        self.calls.append(kwargs)
        if self.callback:
            self.callback()
        return StructuredCompletion(CompanionReply(reply="What stayed with you about that choice?", familiarity="uncertain"), 100, 30, 130)


def setup_shelf(client):
    reader, headers = register_and_login(client, "companion_reader", "companion@example.com", 12.9, 77.5)
    book_id = seed_book("A Quiet Novel", 240)
    assert client.put(f"/bookshelf/{book_id}", headers=headers, json={"reading_status": "CURRENTLY_READING", "progress_percent": 25}).status_code == 200
    return reader["user_id"], headers, book_id


def request(message="Let's discuss the themes.", revision=0):
    return CompanionRequest(message=message, request_id=uuid4(), expected_revision=revision)


def test_api_persistence_privacy_reset_and_failure(client, monkeypatch):
    user_id, headers, book_id = setup_shelf(client)
    _, other_headers = register_and_login(client, "companion_other", "companion-other@example.com", 12.9, 77.5)
    base = f"/bookshelf/{book_id}/companion"
    assert client.get(base).status_code == 401
    assert client.get(base, headers=other_headers).status_code == 404
    assert client.post(base+"/reset", headers=other_headers, json={"expected_revision": 0}).status_code == 404
    assert client.get(base, headers=headers).json()["exchanges"] == []
    fake = FakeChat()
    monkeypatch.setattr("app.services.reading_companion.SarvamChatService", lambda **kw: fake)
    body = request().model_dump(mode="json")
    response = client.post(base+"/messages", headers=headers, json=body)
    assert response.status_code == 200
    assert response.json()["revision"] == 1
    assert client.post(base+"/messages", headers=headers, json=body).json() == response.json()
    assert len(fake.calls) == 1  # idempotent response retry does not call Sarvam
    state = client.get(base, headers=headers).json()
    assert state["book"]["progress_percent"] == 25
    assert state["exchanges"][0]["user_message"] == body["message"]
    assert state["exchanges"][0]["familiarity"] == "uncertain"
    assert client.post(base+"/messages", headers=other_headers, json=body).status_code == 404
    assert client.post(base+"/messages", headers=headers, json={**body, "message": "different"}).status_code == 409
    assert client.post(base+"/reset", headers=headers, json={"expected_revision": 0}).status_code == 409
    assert client.put(f"/bookshelf/{book_id}", headers=other_headers, json={"reading_status": "READ"}).status_code == 200
    assert client.get(base, headers=other_headers).json()["exchanges"] == []
    assert client.post(base+"/reset", headers=other_headers, json={"expected_revision": 0}).status_code == 200
    assert len(client.get(base, headers=headers).json()["exchanges"]) == 1

    class FailingChat:
        def complete_structured(self, **kw):
            raise LLMAPIError("Unavailable", 503, True)
    monkeypatch.setattr("app.services.reading_companion.SarvamChatService", lambda **kw: FailingChat())
    failed = client.post(base+"/messages", headers=headers, json=request("Explain this idea", 1).model_dump(mode="json"))
    assert failed.status_code == 503
    assert len(client.get(base, headers=headers).json()["exchanges"]) == 1
    assert client.post(base+"/reset", headers=headers, json={"expected_revision": 1}).status_code == 200
    assert client.get(base, headers=headers).json()["exchanges"] == []


def test_bounded_context_current_progress_and_starters(client):
    user_id, headers, book_id = setup_shelf(client)
    with get_connection() as conn, conn.cursor() as cursor:
        cursor.execute("UPDATE books SET subjects=ARRAY['Fiction','Novels'],description='A major ending spoiler' WHERE book_id=%s", (book_id,))
    chat = FakeChat()
    service = ReadingCompanionService(chat)
    for revision in range(9):
        service.send(user_id, book_id, request(f"Reflection {revision}", revision))
    messages = chat.calls[-1]["messages"]
    assert len(messages) == 15  # system, metadata, six pairs, current message
    assert "Reflection 0" not in str(messages)
    assert "25.0" in messages[1]["content"] and "CURRENTLY_READING" in messages[1]["content"]
    assert "A major ending spoiler" not in str(messages)
    assert "companion@example.com" not in str(messages)
    state = read_state(user_id, book_id)
    assert state["book_kind"] == "fiction" and "character" in state["starters"][0]
    with get_connection() as conn, conn.cursor() as cursor:
        cursor.execute("UPDATE books SET subjects=ARRAY['Nonfiction','Self-help'] WHERE book_id=%s", (book_id,))
    state = read_state(user_id, book_id)
    assert state["book_kind"] == "nonfiction" and "idea" in state["starters"][0]


@pytest.mark.parametrize("change", ["reset", "progress", "remove", "parallel"])
def test_inflight_reply_cannot_overwrite_changed_state(client, change):
    from fastapi import HTTPException
    user_id, headers, book_id = setup_shelf(client)
    original = request()
    def callback():
        if change == "reset":
            reset_conversation(user_id, book_id, 0)
        elif change == "progress":
            client.put(f"/bookshelf/{book_id}", headers=headers, json={"reading_status": "READ"})
        elif change == "remove":
            client.delete(f"/bookshelf/{book_id}", headers=headers)
        else:
            ReadingCompanionService(FakeChat()).send(user_id, book_id, request("Other tab"))
    with pytest.raises(HTTPException) as exc:
        ReadingCompanionService(FakeChat(callback)).send(user_id, book_id, original)
    assert exc.value.status_code == (404 if change == "remove" else 409)
    with get_connection() as conn, conn.cursor() as cursor:
        cursor.execute("SELECT COUNT(*) FROM reading_exchange")
        assert cursor.fetchone()[0] == (1 if change == "parallel" else 0)


def test_validation_pagination_and_book_isolation(client):
    user_id, headers, book_id = setup_shelf(client)
    base = f"/bookshelf/{book_id}/companion"
    for text in (" ", "x"*2001):
        assert client.post(base+"/messages", headers=headers, json={"message": text, "request_id": str(uuid4()), "expected_revision": 0}).status_code == 422
    other_id = seed_book("Another Book")
    client.put(f"/bookshelf/{other_id}", headers=headers, json={"reading_status": "WANT_TO_READ"})
    assert client.get(f"/bookshelf/{other_id}/companion", headers=headers).json()["exchanges"] == []
    service = ReadingCompanionService(FakeChat())
    # Fill history without provider calls to verify pagination while retaining all stored exchanges.
    service.send(user_id, book_id, request())
    with get_connection() as conn, conn.cursor() as cursor:
        cursor.execute("SELECT conversation_id FROM reading_conversation WHERE user_id=%s AND book_id=%s", (user_id, book_id))
        conv_id = cursor.fetchone()[0]
        for i in range(35):
            cursor.execute("""INSERT INTO reading_exchange(conversation_id,request_id,user_message,assistant_message,
                familiarity,prompt_version,total_tokens,elapsed_ms) VALUES(%s,%s,%s,'Reply','uncertain','test',1,1)""", (conv_id, uuid4(), f"Turn {i}"))
    state = client.get(base, headers=headers).json()
    assert len(state["exchanges"]) == 30 and state["has_more"]
    older = client.get(base+f"?before_id={state['exchanges'][0]['exchange_id']}", headers=headers).json()
    assert len(older["exchanges"]) == 6 and not older["has_more"]
