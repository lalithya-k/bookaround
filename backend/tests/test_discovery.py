from app.database import get_connection
from app.discovery.embeddings import DIMENSIONS, MODEL_ID, MODEL_VERSION
from app.discovery.pipeline import build_book_input, hash_input
from app.discovery.retrieval import DiscoveryFilters, HybridRetrievalService
from tests.test_phase2 import register_and_login


def vector(index):
    result = [0.0] * DIMENSIONS
    result[index] = 1.0
    return result


class FakeQueryEmbeddings:
    def __init__(self): self.calls = 0
    def embed_query(self, query):
        self.calls += 1
        return vector(0)


def seed_books():
    books = [
        ("Dune", ["Frank Herbert"], "A desert planet and political struggle.", ["Science fiction"], "0441172717", "9780441172719"),
        ("Dune Messiah", ["Frank Herbert"], "The empire after a desert revolution.", ["Science fiction"], None, "9780593098233"),
        ("Atomic Habits", ["James Clear"], "A practical guide to building habits.", ["Self-help"], None, "9780735211292"),
    ]
    ids = []
    with get_connection() as conn:
        with conn.cursor() as cursor:
            for index, (title, authors, description, subjects, isbn10, isbn13) in enumerate(books):
                cursor.execute("""INSERT INTO books(title,author,authors,description,subjects,isbn_10,isbn_13,languages,metadata_source)
                    VALUES(%s,%s,%s,%s,%s,%s,%s,ARRAY['eng'],'OPEN_LIBRARY') RETURNING book_id""",
                    (title, authors[0], authors, description, subjects, isbn10, isbn13))
                book_id = cursor.fetchone()[0]
                ids.append(book_id)
                text = build_book_input(title, authors, subjects, description)
                digest = hash_input(text) if title != "Atomic Habits" else "0" * 64
                cursor.execute("""INSERT INTO book_embedding(book_id,model_id,model_version,input_version,input_hash,
                    dimensions,embedding,source_metadata_updated_at) SELECT %s,%s,%s,'book-discovery-v1',%s,%s,%s,metadata_updated_at
                    FROM books WHERE book_id=%s""", (book_id, MODEL_ID, MODEL_VERSION, digest, DIMENSIONS, vector(index), book_id))
    return ids


def test_hybrid_exact_priority_single_embedding_call_and_stale_fallback(isolated_test_database):
    dune_id, _, habits_id = seed_books()
    embeddings = FakeQueryEmbeddings()
    service = HybridRetrievalService(embeddings)
    result = service.search("978-0-441-17271-9", mode="hybrid", limit=3)
    assert result["results"][0]["book_id"] == dune_id
    assert result["results"][0]["ranking"]["exact_isbn"] is True
    assert result["query_embedding_calls"] == 0 and embeddings.calls == 0
    assert result["current_embedding_count"] == 0

    keyword = service.search("Atomic Habits", mode="keyword")
    assert keyword["results"][0]["book_id"] == habits_id
    assert keyword["results"][0]["ranking"]["exact_title"] is True
    assert embeddings.calls == 0

    semantic_hybrid = service.search("books set on a desert planet", mode="hybrid")
    assert semantic_hybrid["current_embedding_count"] == 2
    assert semantic_hybrid["missing_or_stale_embedding_count"] == 1
    assert semantic_hybrid["query_embedding_calls"] == 1 and embeddings.calls == 1


def test_author_ranking_availability_filter_and_endpoint(client):
    dune_id, messiah_id, _ = seed_books()
    owner_id, owner_headers = register_and_login(client, "discovery_owner", "discover-owner@example.com", 12.9716, 77.5946)
    _, reader_headers = register_and_login(client, "discovery_reader", "discover-reader@example.com", 12.9720, 77.5950)
    copy = client.post("/copies", headers=owner_headers, json={"book_id": messiah_id, "fee": 25,
        "condition": "GOOD", "pickup_locality": "Central Library",
        "pickup_details": "Meet beside the main public entrance"})
    assert copy.status_code == 201

    service = HybridRetrievalService(FakeQueryEmbeddings())
    author = service.search("Frank Herbert", mode="hybrid", limit=3)
    assert {item["book_id"] for item in author["results"][:2]} == {dune_id, messiah_id}
    assert all(item["ranking"]["exact_author"] for item in author["results"][:2])
    available = service.search("Dune", mode="keyword", filters=DiscoveryFilters(available_only=True, max_fee=30),
                               user_location=(12.9720, 77.5950))
    assert [item["book_id"] for item in available["results"]] == [messiah_id]
    assert available["results"][0]["availability"]["available_copy_count"] == 1

    endpoint = client.get("/discovery/search?q=Dune&mode=keyword", headers=reader_headers)
    assert endpoint.status_code == 200
    assert endpoint.json()["results"][0]["book_id"] == dune_id
    assert endpoint.json()["results"][0]["availability"]["available_copy_count"] == 0

