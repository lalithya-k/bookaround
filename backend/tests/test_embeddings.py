import hashlib
import json

import httpx

from app.database import get_connection
from app.discovery.embeddings import DIMENSIONS, EmbeddingAPIError, EmbeddingBatch, SarvamEmbeddingService
from app.discovery.pipeline import build_book_input, generate_embeddings, hash_input
from app.discovery.search import semantic_search


def unit_vector(index=0):
    vector=[0.0]*DIMENSIONS; vector[index]=1.0; return vector


class FakeEmbeddingService:
    def __init__(self): self.calls=[]
    def embed(self,texts):
        self.calls.append(texts)
        return EmbeddingBatch([unit_vector(0 if "Dune" in text else 1) for text in texts],len(texts)*10)
    def embed_query(self,query): return unit_vector(0)


def test_embedding_input_is_deterministic_and_grounded():
    text=build_book_input("Dune",["Frank Herbert"],["Science fiction","Ecology"],"A desert planet.")
    assert text == "title: Dune | text: Authors: Frank Herbert\nSubjects: Science fiction, Ecology\nDescription: A desert planet."
    assert hash_input(text) == hashlib.sha256(("book-discovery-v1\n"+text).encode()).hexdigest()


def test_sarvam_embedding_contract_and_validation():
    def handler(request):
        assert request.url == "https://api.sarvam.ai/v2/embeddings"
        assert request.headers["api-subscription-key"] == "test-key"
        payload=json.loads(request.content)
        assert payload == {"model":"embeddinggemma-2","input":["one","two"],"encoding_format":"float"}
        return httpx.Response(200,json={"data":[{"index":1,"embedding":unit_vector(1)},{"index":0,"embedding":unit_vector(0)}],"usage":{"prompt_tokens":7}})
    result=SarvamEmbeddingService("test-key",transport=httpx.MockTransport(handler)).embed(["one","two"])
    assert result.prompt_tokens == 7
    assert result.vectors == [unit_vector(0),unit_vector(1)]

    bad=SarvamEmbeddingService("test-key",transport=httpx.MockTransport(lambda request:httpx.Response(200,json={"data":[{"index":0,"embedding":[1.0]}]})))
    try: bad.embed(["one"])
    except EmbeddingAPIError as exc: assert "768" in str(exc)
    else: raise AssertionError("Malformed vector was accepted")


def test_pipeline_is_persistent_resumable_and_idempotent(isolated_test_database):
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("""INSERT INTO books(title,author,authors,subjects,description)
                VALUES('Dune','Frank Herbert',ARRAY['Frank Herbert'],ARRAY['Science fiction'],'A desert planet.'),
                      ('Sapiens','Yuval Noah Harari',ARRAY['Yuval Noah Harari'],ARRAY['History'],'Human history.')""")
    service=FakeEmbeddingService()
    first=generate_embeddings(batch_size=1,service=service)
    assert first["embedded"] == 2 and first["failed"] == 0
    second=generate_embeddings(batch_size=2,service=service)
    assert second["embedded"] == 0 and second["already_current"] == 2
    assert len(service.calls) == 2
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("UPDATE books SET description='A changed desert story.',metadata_updated_at=CURRENT_TIMESTAMP WHERE title='Dune'")
    stale=generate_embeddings(batch_size=2,service=service)
    assert stale["embedded"] == 1 and stale["already_current"] == 1
    assert len(service.calls) == 3
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT COUNT(*),MIN(dimensions),MAX(dimensions) FROM book_embedding")
            assert cursor.fetchone() == (2,768,768)

    results=semantic_search("desert adventure",limit=1,service=service)
    assert results["searched"] == 2
    assert results["results"][0]["title"] == "Dune"
