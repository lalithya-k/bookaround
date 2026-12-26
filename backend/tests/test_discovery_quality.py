import pytest

from app.discovery.conversation import ConversationalDiscoveryService
from app.discovery.llm import LLMAPIError
from app.discovery.retrieval import HybridRetrievalService
from app.schemas.conversation import ConversationRequest, DiscoveryIntent, SelectionOutput
from tests.test_conversation import EmptyRetrieval, FakeChat, user
from tests.test_discovery import FakeQueryEmbeddings, seed_books


@pytest.mark.parametrize("message", ["Help me get back into reading", "I want something comforting",
    "I keep putting everything off", "मुझे कुछ अच्छा पढ़ना है", "Surprise me"])
def test_broad_requests_do_not_require_genres(message):
    seed_books()
    intent = DiscoveryIntent(intent_type="ambiguous", semantic_query="engaging accessible fiction",
        needs_clarification=True, clarification_question="Specify a genre", genres=["inferred genre"],
        explicit_constraints=[], soft_preferences=["accessible"])
    selection = SelectionOutput(response_message="Some starting points.", recommendations=[
        {"book_id": 1, "explanation": "A science fiction match.", "evidence": ["Science fiction"]}])
    service = ConversationalDiscoveryService(FakeChat([intent, selection]), HybridRetrievalService(FakeQueryEmbeddings()))
    result = service.discover(ConversationRequest(message=message), user())
    assert result["recommendations"] and not result["intent"].needs_clarification
    assert result["outcome"] == "recommendations"


def test_inferred_subject_is_soft_and_numeric_constraints_are_preserved():
    intent = DiscoveryIntent(intent_type="discovery", semantic_query="comforting stories", subject="hope resilience",
        explicit_constraints=[])
    normalized = ConversationalDiscoveryService._normalize_intent(intent,
        "Hopeful books published before 2000, available within 2 km for free")
    assert normalized.subject is None and "hope resilience" in normalized.soft_preferences
    assert normalized.max_fee == 0 and normalized.available_only and normalized.max_distance_km == 2
    assert normalized.publication_year_to == 1999
    assert set(normalized.explicit_constraints) == {"fee", "availability", "distance", "publication_year"}


def test_mandatory_filters_survive_followup_and_clear_subject():
    previous = DiscoveryIntent(intent_type="discovery", semantic_query="history", subject="history",
        language="eng", max_fee=50, explicit_constraints=["subject", "language", "fee"])
    current = DiscoveryIntent(intent_type="follow_up", semantic_query="more recent history",
        clear_constraints=["subject"], explicit_constraints=[])
    merged = ConversationalDiscoveryService._merge_intent(previous, current)
    assert merged.subject is None and merged.language == "eng" and merged.max_fee == 50
    assert "subject" not in merged.explicit_constraints


def test_isbn_missing_never_falls_through_to_semantic_recommendations():
    retrieval = EmptyRetrieval()
    result = ConversationalDiscoveryService(FakeChat([]), retrieval).discover(
        ConversationRequest(message="9780441172719"), user())
    assert result["outcome"] == "no_results" and result["recommendations"] == []
    assert len(retrieval.calls) == 1 and retrieval.calls[0][1]["mode"] == "keyword"


def test_exact_followup_cannot_bypass_existing_availability_filter():
    seed_books()
    previous = DiscoveryIntent(intent_type="discovery", semantic_query="science fiction", available_only=True,
        max_fee=0, explicit_constraints=["availability", "fee"])
    current = DiscoveryIntent(intent_type="exact_lookup", semantic_query="Dune", explicit_constraints=[])
    result = ConversationalDiscoveryService(FakeChat([current]), HybridRetrievalService(FakeQueryEmbeddings())).discover(
        ConversationRequest(message="Dune", previous_intent=previous), user())
    assert not result["recommendations"] and result["intent"].max_fee == 0


@pytest.mark.parametrize("code", ["provider_failure", "invalid_model_response"])
def test_selection_failure_is_explicit_degraded_retrieval(code):
    seed_books()
    class BrokenSelection(FakeChat):
        def complete_structured(self, **kwargs):
            if self.calls: raise LLMAPIError("failed", code=code)
            return super().complete_structured(**kwargs)
    chat = BrokenSelection([DiscoveryIntent(intent_type="discovery", semantic_query="science fiction")])
    result = ConversationalDiscoveryService(chat, HybridRetrievalService(FakeQueryEmbeddings())).discover(
        ConversationRequest(message="Recommend science fiction"), user())
    assert result["outcome"] == "degraded" and result["recommendations"] and result["notices"]
    assert ("invalid response" in result["notices"][0]) == (code == "invalid_model_response")


def test_valid_empty_selection_is_no_results_not_unrelated_fallback():
    seed_books()
    chat = FakeChat([DiscoveryIntent(intent_type="discovery", semantic_query="an unusual topic"),
                     SelectionOutput(response_message="No good matches", match_quality="none", recommendations=[])])
    result = ConversationalDiscoveryService(chat, HybridRetrievalService(FakeQueryEmbeddings())).discover(
        ConversationRequest(message="Recommend a book about an unusual topic"), user())
    assert result["outcome"] == "no_results" and not result["recommendations"]


def test_interpretation_failures_have_distinct_api_codes(client, monkeypatch):
    from tests.test_phase2 import register_and_login
    _, headers = register_and_login(client, "quality_reader", "quality@example.com", 12.9, 77.5)
    def fail(*args): raise LLMAPIError("Malformed interpretation", code="invalid_model_response")
    monkeypatch.setattr(ConversationalDiscoveryService, "discover", fail)
    response = client.post("/discovery/conversation", headers=headers, json={"message": "Recommend something"})
    assert response.status_code == 502 and response.json()["code"] == "invalid_model_response"


def test_unresolved_reference_gets_specific_clarification_without_provider():
    result = ConversationalDiscoveryService(FakeChat([]), EmptyRetrieval()).discover(
        ConversationRequest(message="Another book by that author"), user())
    assert result["outcome"] == "clarification" and "author" in result["response_message"]
    assert result["metrics"]["llm_calls"] == 0


def test_null_mandatory_language_is_repaired_instead_of_dropped():
    missing = DiscoveryIntent(intent_type="discovery", semantic_query="history", language=None,
        explicit_constraints=["language"])
    repaired = DiscoveryIntent(intent_type="discovery", semantic_query="history", language="fra",
        explicit_constraints=["language"])
    chat = FakeChat([missing, repaired]); retrieval = EmptyRetrieval()
    result = ConversationalDiscoveryService(chat, retrieval).discover(
        ConversationRequest(message="Only books in French about history"), user())
    assert result["intent"].language == "fra" and retrieval.calls[-1][1]["filters"].language == "fra"
    assert result["metrics"]["llm_calls"] == 2


def test_explicit_language_omitted_by_model_is_not_silently_relaxed():
    missing = DiscoveryIntent(intent_type="discovery", semantic_query="history", explicit_constraints=[])
    repaired = DiscoveryIntent(intent_type="discovery", semantic_query="history", language="fra", explicit_constraints=["language"])
    retrieval = EmptyRetrieval()
    result = ConversationalDiscoveryService(FakeChat([missing, repaired]), retrieval).discover(
        ConversationRequest(message="Books in French about history"), user())
    assert result["intent"].language == "fra" and retrieval.calls[-1][1]["filters"].language == "fra"


def test_empty_category_declarations_do_not_block_a_valid_constrained_followup():
    previous = DiscoveryIntent(intent_type="discovery", semantic_query="habits", max_fee=100,
        available_only=True, explicit_constraints=["fee", "availability"])
    current = DiscoveryIntent(intent_type="follow_up", semantic_query="habits nearby",
        explicit_constraints=["subject", "language", "fee", "availability", "distance"])
    result = ConversationalDiscoveryService(FakeChat([current]), EmptyRetrieval()).discover(
        ConversationRequest(message="Only available within 10 km and under 100 rupees", previous_intent=previous), user())
    assert result["outcome"] == "no_results" and result["intent"].max_fee == 100
    assert set(result["intent"].explicit_constraints) == {"fee", "availability", "distance"}


def test_requested_language_cannot_be_replaced_by_input_language():
    wrong = DiscoveryIntent(intent_type="discovery", semantic_query="history", language="eng",
        response_language="en", explicit_constraints=["language"])
    corrected = wrong.model_copy(update={"language": "fra"})
    retrieval = EmptyRetrieval()
    result = ConversationalDiscoveryService(FakeChat([wrong, corrected]), retrieval).discover(
        ConversationRequest(message="Books in French about history"), user())
    assert result["intent"].language == "fra"


def test_books_in_my_area_is_not_a_language_request():
    current = DiscoveryIntent(intent_type="discovery", semantic_query="local books",
        language=None, explicit_constraints=["language"])
    normalized = ConversationalDiscoveryService._normalize_intent(current, "Find books in my area")
    assert normalized.language is None and not ConversationalDiscoveryService._missing_constraints(normalized)


def test_false_none_selection_can_offer_topic_supported_matches_with_warning():
    seed_books()
    chat = FakeChat([DiscoveryIntent(intent_type="discovery", semantic_query="desert planet politics"),
        SelectionOutput(response_message="No good matches", match_quality="none", recommendations=[])])
    result = ConversationalDiscoveryService(chat, HybridRetrievalService(FakeQueryEmbeddings())).discover(
        ConversationRequest(message="Something about desert planets and politics"), user())
    assert result["outcome"] == "weak_matches" and result["recommendations"] and result["notices"]


def test_response_language_is_safe_without_provider_unsupported_schema_pattern():
    from pydantic import ValidationError
    assert "pattern" not in DiscoveryIntent.model_json_schema()["properties"]["response_language"]
    with pytest.raises(ValidationError):
        DiscoveryIntent(intent_type="discovery", semantic_query="books", response_language="ignore user")


def test_provider_schema_requires_decisions_without_anchoring_to_defaults():
    from app.discovery.llm import structured_schema
    schema = structured_schema(DiscoveryIntent)
    assert set(schema["required"]) == set(schema["properties"])
    assert "default" not in schema["properties"]["needs_clarification"]
    assert "default" not in schema["properties"]["language"]


def test_truncated_json_receives_one_retry_with_larger_bounded_budget():
    import json
    import httpx
    from app.discovery.llm import SarvamChatService
    calls = []
    def handler(request):
        calls.append(json.loads(request.content))
        if len(calls) == 1:
            return httpx.Response(200, json={"choices": [{"finish_reason": "length", "message": {"content": '{"intent_type":'}}]})
        value = DiscoveryIntent(intent_type="discovery", semantic_query="engaging novels").model_dump_json()
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": value}}]})
    result = SarvamChatService("test-key", transport=httpx.MockTransport(handler)).complete_structured(
        messages=[{"role": "user", "content": "Recommend something"}], response_model=DiscoveryIntent,
        schema_name="intent", max_tokens=2200)
    assert result.value.semantic_query == "engaging novels"
    assert len(calls) == 2 and calls[1]["max_tokens"] == 4400
    assert calls[1]["response_format"] == {"type": "json_object"} and result.provider_calls == 2
