import json

import httpx

from app.database import get_connection
from app.discovery.conversation import ConversationalDiscoveryService
from app.discovery.embeddings import DIMENSIONS
from app.discovery.llm import LLMAPIError, SARVAM_CHAT_MODEL, SARVAM_CHAT_URL, SarvamChatService, StructuredCompletion
from app.discovery.retrieval import HybridRetrievalService
from app.schemas.conversation import ConversationRequest, DiscoveryIntent, SelectionOutput
from app.schemas.user import UserResponse
from tests.test_discovery import FakeQueryEmbeddings, seed_books


class FakeChat:
    def __init__(self, values): self.values=list(values); self.calls=[]
    def complete_structured(self, **kwargs):
        self.calls.append(kwargs)
        value=self.values.pop(0)
        return StructuredCompletion(value,100,20,120)


class EmptyRetrieval:
    def __init__(self): self.calls=[]
    def search(self, query, **kwargs):
        self.calls.append((query,kwargs))
        return {"results":[],"elapsed_ms":3.5}


def user(user_id=1):
    return UserResponse(user_id=user_id,username="reader",name="Reader",email="reader@example.com",
                        latitude=12.97,longitude=77.59)


def test_exact_lookup_uses_keyword_fast_path_without_llm(isolated_test_database):
    dune_id,_,_=seed_books(); chat=FakeChat([])
    service=ConversationalDiscoveryService(chat,HybridRetrievalService(FakeQueryEmbeddings()))
    result=service.discover(ConversationRequest(message="Dune",limit=2),user())
    assert result["retrieval_mode"] == "keyword"
    assert result["recommendations"][0]["book"]["book_id"] == dune_id
    assert result["metrics"]["llm_calls"] == 0 and chat.calls == []


def test_similarity_selection_is_grounded_and_uses_history(isolated_test_database):
    dune_id,_,_=seed_books()
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("INSERT INTO users(username,name) VALUES('reader','Reader') RETURNING user_id")
            user_id=cursor.fetchone()[0]
            cursor.execute("INSERT INTO user_book(user_id,book_id,reading_status) VALUES(%s,%s,'READ')",(user_id,dune_id))
            cursor.execute('INSERT INTO book_review(user_id,book_id,rating) VALUES(%s,%s,5)',(user_id,dune_id))
    intent=DiscoveryIntent(intent_type="similar",semantic_query="desert science fiction",
                           reference_books=["Dune"],interests=["political science fiction"])
    selection=SelectionOutput(response_message="Try these grounded matches.",recommendations=[
        {"book_id":dune_id,"explanation":"Its science-fiction subject fits your request.",
         "evidence":["unsupported evidence formatting"]},
        {"book_id":999999,"explanation":"Fabricated","evidence":["Fabricated"]},
    ])
    chat=FakeChat([intent,selection])
    service=ConversationalDiscoveryService(chat,HybridRetrievalService(FakeQueryEmbeddings()))
    result=service.discover(ConversationRequest(message="Something like Dune",limit=3),user(user_id))
    assert result["retrieval_mode"] == "semantic"
    assert result["used_personalization"] is True
    assert [item["book"]["book_id"] for item in result["recommendations"]] == [dune_id]
    assert result["recommendations"][0]["grounding_evidence"] == ["Previously read: Dune","Science fiction"]
    assert "Because your history includes Dune" in result["recommendations"][0]["explanation"]
    assert result["metrics"]["llm_calls"] == 2 and result["metrics"]["total_tokens"] == 240
    assert "user_history" in chat.calls[1]["messages"][1]["content"]


def test_follow_up_preserves_explicit_constraints_and_handles_empty_results(isolated_test_database):
    previous=DiscoveryIntent(intent_type="discovery",semantic_query="history",language="eng",
                             available_only=True,max_fee=50)
    current=DiscoveryIntent(intent_type="follow_up",semantic_query="something more modern")
    chat=FakeChat([current]); retrieval=EmptyRetrieval()
    result=ConversationalDiscoveryService(chat,retrieval).discover(
        ConversationRequest(message="Something newer",previous_intent=previous),user())
    assert result["intent"].language == "eng"
    assert result["intent"].available_only is True and result["intent"].max_fee == 50
    filters=retrieval.calls[0][1]["filters"]
    assert filters.language == "eng" and filters.available_only is True and filters.max_fee == 50
    assert result["recommendations"] == [] and result["metrics"]["llm_calls"] == 1


def test_ambiguous_and_unsupported_request_returns_clarification(isolated_test_database):
    intent=DiscoveryIntent(intent_type="ambiguous",semantic_query="something",needs_clarification=True,
        clarification_reason="missing_reference",
        clarification_question="What kind of book are you in the mood for?",
        unsupported_constraints=["match my aura"])
    chat=FakeChat([intent]); retrieval=EmptyRetrieval()
    result=ConversationalDiscoveryService(chat,retrieval).discover(
        ConversationRequest(message="Find me the right one for my aura"),user())
    assert result["retrieval_mode"] == "none" and result["recommendations"] == []
    assert result["response_message"] == "What kind of book are you in the mood for?"
    assert result["unsupported_constraints"] == ["match my aura"] and retrieval.calls == []


def test_explicit_history_request_uses_real_history_instead_of_false_clarification(isolated_test_database):
    dune_id,_,_=seed_books()
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("INSERT INTO users(username,name) VALUES('history_reader','History Reader') RETURNING user_id")
            user_id=cursor.fetchone()[0]
            cursor.execute("INSERT INTO user_book(user_id,book_id,reading_status) VALUES(%s,%s,'READ')",(user_id,dune_id))
            cursor.execute('INSERT INTO book_review(user_id,book_id,rating) VALUES(%s,%s,5)',(user_id,dune_id))
    ambiguous=DiscoveryIntent(intent_type="ambiguous",semantic_query="recommend a book",needs_clarification=True,
                              clarification_question="What genres do you like?")
    selection=SelectionOutput(response_message="Based on your reading history.",recommendations=[
        {"book_id":dune_id,"explanation":"This shares your science-fiction interest.","evidence":["Science fiction"]}
    ])
    service=ConversationalDiscoveryService(FakeChat([ambiguous,selection]),
                                            HybridRetrievalService(FakeQueryEmbeddings()))
    result=service.discover(ConversationRequest(message="Based on what I have read, what should I try next?"),user(user_id))
    assert result["retrieval_mode"] == "semantic" and result["intent"].needs_clarification is False
    assert result["intent"].reference_books == ["Dune"] and result["used_personalization"] is True


def test_sarvam_chat_contract_validation_and_malformed_retry():
    calls=[]
    valid={"intent_type":"discovery","semantic_query":"Indian history","reference_books":[],
        "interests":[],"genres":["history"],"language":"eng","subject":None,"available_only":None,
        "max_distance_km":None,"max_fee":None,"publication_year_from":None,"publication_year_to":None,
        "clear_constraints":[],"unsupported_constraints":[],"needs_clarification":False,
        "clarification_question":None}
    def handler(request):
        calls.append(json.loads(request.content))
        if len(calls)==1: return httpx.Response(200,json={"choices":[{"message":{"content":"not-json"}}]})
        return httpx.Response(200,json={"choices":[{"message":{"content":json.dumps(valid)}}],
            "usage":{"prompt_tokens":11,"completion_tokens":7,"total_tokens":18}})
    result=SarvamChatService("test-key",transport=httpx.MockTransport(handler)).complete_structured(
        messages=[{"role":"user","content":"history"}],response_model=DiscoveryIntent,schema_name="intent")
    assert result.value.semantic_query == "Indian history" and result.total_tokens == 18
    assert len(calls)==2 and calls[0]["model"] == SARVAM_CHAT_MODEL
    assert calls[0]["response_format"]["type"] == "json_schema"
    assert calls[0]["reasoning_effort"] == "none"

    bad=SarvamChatService("test-key",transport=httpx.MockTransport(lambda request:
        httpx.Response(200,json={"choices":[{"message":{"content":"bad"}}]})))
    try: bad.complete_structured(messages=[{"role":"user","content":"x"}],response_model=DiscoveryIntent,schema_name="intent")
    except LLMAPIError as exc: assert "malformed" in str(exc)
    else: raise AssertionError("Malformed structured output was accepted")


def test_conversation_endpoint_requires_auth_and_validates_context(client):
    assert client.post("/discovery/conversation",json={"message":"Dune"}).status_code == 401
    # Context is intentionally bounded to prevent an untrusted client from expanding provider context indefinitely.
    payload={"message":"Dune","context":[{"role":"user","content":str(i)} for i in range(7)]}
    from tests.test_phase2 import register_and_login
    _,headers=register_and_login(client,"bounded_reader","bounded@example.com",12.9,77.5)
    assert client.post("/discovery/conversation",headers=headers,json=payload).status_code == 422

    dune_id,_,_=seed_books()
    exact=client.post("/discovery/conversation",headers=headers,json={"message":"Dune","limit":2})
    assert exact.status_code == 200
    assert exact.json()["recommendations"][0]["book"]["book_id"] == dune_id
    assert exact.json()["metrics"]["llm_calls"] == 0
