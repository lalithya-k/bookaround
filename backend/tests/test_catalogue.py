from app.catalogue.openlibrary import normalize, upsert
from app.database import get_connection
from tests.test_phase2 import register_and_login


def test_open_library_metadata_normalization():
    book = normalize({
        "key": "/works/OL123W", "title": "  The Example Book  ",
        "author_name": ["A. Author", "A. Author", "B. Writer"],
        "subject": ["Science", "Technology"], "language": ["eng", "hin"],
        "isbn": ["9780306406157", "0306406152"], "cover_i": 42,
        "first_publish_year": 1988, "first_sentence": ["A grounded description."],
    })
    assert book == {
        "title": "The Example Book", "author": "A. Author",
        "authors": ["A. Author", "B. Writer"], "description": "A grounded description.",
        "subjects": ["Science", "Technology"], "isbn_10": "0306406152",
        "isbn_13": "9780306406157", "cover_url": "https://covers.openlibrary.org/b/id/42-L.jpg",
        "publication_year": 1988, "languages": ["eng", "hin"], "external_source_id": "OL123W",
    }
    assert normalize({"key": "/works/OL1W"}) is None


def test_catalogue_search_pagination_and_idempotent_source_upsert(client):
    _, headers = register_and_login(client, "catalog_owner", "catalog@example.com", 12.9, 77.5)
    manual = client.post("/books", headers=headers, json={
        "isbn": "9780306406157", "title": "Manual Physics", "author": "A. Author",
        "subjects": ["Physics"], "description": "Community metadata",
    })
    assert manual.status_code == 201
    book_id = manual.json()["book_id"]

    imported = normalize({
        "key": "/works/OLPHYSICSW", "title": "Open Library Physics",
        "author_name": ["A. Author"], "subject": ["Physics"], "language": ["eng"],
        "isbn": ["9780306406157"], "cover_i": 99, "first_publish_year": 1980,
    })
    with get_connection() as conn:
        with conn.cursor() as cursor:
            assert upsert(cursor, imported) == "duplicate"
            assert upsert(cursor, imported) == "duplicate"
            cursor.execute("SELECT COUNT(*),MIN(book_id),MAX(metadata_source) FROM books WHERE isbn_13=%s", ("9780306406157",))
            count, preserved_id, source = cursor.fetchone()
    assert (count, preserved_id, source) == (1, book_id, "OPEN_LIBRARY")

    search = client.get("/books?search=Physics&limit=1&offset=0")
    assert search.status_code == 200
    assert search.headers["x-total-count"] == "1"
    assert search.json()[0]["book_id"] == book_id
    assert search.json()[0]["available_copy_count"] == 0
    assert search.json()[0]["cover_url"].endswith("/99-L.jpg")


def test_manual_isbn_validation(client):
    _, headers = register_and_login(client, "isbn_owner", "isbn@example.com", 12.9, 77.5)
    invalid = client.post("/books", headers=headers, json={"isbn": "not-an-isbn", "title": "Invalid"})
    assert invalid.status_code == 422
