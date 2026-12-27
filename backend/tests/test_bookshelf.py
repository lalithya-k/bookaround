from datetime import date

from app.database import get_connection
from tests.test_p2p import register_and_login


def seed_book(title="Shelf Book", pages=320):
    with get_connection() as conn, conn.cursor() as cursor:
        cursor.execute(
            "INSERT INTO books(title, author, authors, page_length, metadata_source) VALUES(%s,'Reader Author',ARRAY['Reader Author'],%s,'MANUAL') RETURNING book_id",
            (title, pages),
        )
        return cursor.fetchone()[0]


def test_bookshelf_crud_stats_and_ownership(client):
    _, headers = register_and_login(client, "shelf_reader", "shelf@example.com", 12.9, 77.5)
    _, other_headers = register_and_login(client, "other_reader", "other-shelf@example.com", 12.9, 77.5)
    book_id = seed_book()

    added = client.put(f"/bookshelf/{book_id}", headers=headers, json={"reading_status": "WANT_TO_READ"})
    assert added.status_code == 200
    assert added.json()["reading_status"] == "WANT_TO_READ"

    moved = client.put(f"/bookshelf/{book_id}", headers=headers, json={
        "reading_status": "CURRENTLY_READING", "progress_pages": 80, "started_on": "2026-12-01",
    })
    assert moved.status_code == 200
    assert moved.json()["progress_pages"] == 80
    assert len(client.get("/bookshelf", headers=headers).json()) == 1
    assert client.get("/bookshelf", headers=other_headers).json() == []

    completed = client.put(f"/bookshelf/{book_id}", headers=headers, json={
        "reading_status": "READ", "progress_percent": 100,
        "started_on": "2026-12-01", "completed_on": "2026-12-20",
    })
    assert completed.status_code == 200
    stats = client.get("/bookshelf/stats", headers=headers).json()
    assert stats == {"total_books": 1, "want_to_read": 0, "currently_reading": 0,
                     "read": 1, "pages_read": 320, "completed_this_year": 1}

    assert client.delete(f"/bookshelf/{book_id}", headers=other_headers).status_code == 404
    assert client.delete(f"/bookshelf/{book_id}", headers=headers).status_code == 204
    assert client.delete(f"/bookshelf/{book_id}", headers=headers).status_code == 404


def test_bookshelf_validation_and_duplicate_prevention(client):
    _, headers = register_and_login(client, "validate_reader", "validate@example.com", 12.9, 77.5)
    book_id = seed_book("Short Book", 100)
    assert client.put(f"/bookshelf/{book_id}", headers=headers, json={
        "reading_status": "CURRENTLY_READING", "progress_pages": 101,
    }).status_code == 422
    assert client.put(f"/bookshelf/{book_id}", headers=headers, json={
        "reading_status": "CURRENTLY_READING", "progress_pages": 20, "progress_percent": 20,
    }).status_code == 422
    assert client.put(f"/bookshelf/{book_id}", headers=headers, json={
        "reading_status": "WANT_TO_READ", "progress_percent": 10,
    }).status_code == 422
    for status in ("WANT_TO_READ", "CURRENTLY_READING", "READ"):
        payload = {"reading_status": status}
        if status == "READ":
            payload["completed_on"] = str(date.today())
        assert client.put(f"/bookshelf/{book_id}", headers=headers, json=payload).status_code == 200
    shelf = client.get("/bookshelf", headers=headers).json()
    assert len(shelf) == 1
    assert shelf[0]["reading_status"] == "READ"


def test_return_preserves_reading_history(client):
    owner, owner_headers = register_and_login(client, "return_owner", "return-owner@example.com", 12.9, 77.5)
    borrower, borrower_headers = register_and_login(client, "return_reader", "return-reader@example.com", 12.91, 77.51)
    book_id = seed_book("Borrowed Read", 210)
    with get_connection() as conn, conn.cursor() as cursor:
        cursor.execute("""INSERT INTO physical_copy(owner_user_id,book_id,fee,condition,available,lending_days,status,pickup_locality,pickup_details)
            VALUES(%s,%s,0,'GOOD',FALSE,14,'BORROWED','Community Library','Meet at the front desk') RETURNING copy_id""", (owner["user_id"], book_id))
        copy_id = cursor.fetchone()[0]
        cursor.execute("""INSERT INTO borrow_transaction(copy_id,borrower_user_id,status,fee_charged,payment_status,
            requested_start_date,requested_end_date,start_date,due_date)
            VALUES(%s,%s,'RETURN_REQUESTED',0,'NOT_REQUIRED',CURRENT_DATE,CURRENT_DATE+1,CURRENT_DATE,CURRENT_DATE+1) RETURNING loan_id""",
            (copy_id, borrower["user_id"]))
        loan_id = cursor.fetchone()[0]
    response = client.post(f"/borrows/{loan_id}/return", headers=owner_headers)
    assert response.status_code == 200
    shelf = client.get("/bookshelf", headers=borrower_headers).json()
    assert len(shelf) == 1
    assert shelf[0]["book_id"] == book_id
    assert shelf[0]["reading_status"] == "READ"
    assert shelf[0]["progress_percent"] == 100
