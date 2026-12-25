from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

from fastapi.testclient import TestClient
import pytest
from psycopg.errors import CheckViolation

from app.database import get_connection
from app.main import app
from tests.test_p2p import register_and_login, request_period


def create_book_and_copy(client, headers, *, fee=0, lending_days=7, isbn="9781000000001"):
    book = client.post(
        "/books",
        headers=headers,
        json={"isbn": isbn, "title": f"Book {isbn}", "author": "BookAround"},
    ).json()
    response = client.post(
        "/copies",
        headers=headers,
        json={
            "book_id": book["book_id"],
            "fee": fee,
            "condition": "GOOD",
            "lending_days": lending_days,
            "pickup_locality": "Central Library",
            "pickup_details": "Meet beside the main public entrance",
        },
    )
    assert response.status_code == 201
    return book, response.json()


def test_copy_management_dates_cancellation_and_payment_gate(client):
    owner, owner_headers = register_and_login(
        client, "manage_owner", "manage-owner@example.com", 12.9716, 77.5946
    )
    _, borrower_headers = register_and_login(
        client, "manage_borrower", "manage-borrower@example.com", 12.9720, 77.5950
    )
    book, copy = create_book_and_copy(client, owner_headers, fee=25, lending_days=5)

    mine = client.get("/copies/mine", headers=owner_headers)
    assert mine.status_code == 200
    assert mine.json()[0]["title"] == book["title"]
    assert mine.json()[0]["status"] == "AVAILABLE"

    edited = client.patch(
        f"/copies/{copy['copy_id']}",
        headers=owner_headers,
        json={"fee": 30, "condition": "VERY_GOOD", "lending_days": 6},
    )
    assert edited.status_code == 200
    assert edited.json()["fee"] == "30"

    forbidden_edit = client.patch(
        f"/copies/{copy['copy_id']}",
        headers=borrower_headers,
        json={"fee": 1},
    )
    assert forbidden_edit.status_code == 403

    past = client.post(
        "/borrows",
        headers=borrower_headers,
        json={
            "copy_id": copy["copy_id"],
            "start_date": (date.today() - timedelta(days=1)).isoformat(),
            "end_date": date.today().isoformat(),
        },
    )
    assert past.status_code == 422

    too_long = client.post(
        "/borrows",
        headers=borrower_headers,
        json={"copy_id": copy["copy_id"], **request_period(7)},
    )
    assert too_long.status_code == 422

    request = client.post(
        "/borrows",
        headers=borrower_headers,
        json={"copy_id": copy["copy_id"], **request_period(5)},
    )
    assert request.status_code == 201
    loan = request.json()
    assert loan["payment_status"] == "PENDING"

    duplicate = client.post(
        "/borrows",
        headers=borrower_headers,
        json={"copy_id": copy["copy_id"], **request_period(4)},
    )
    assert duplicate.status_code == 409

    accepted = client.post(f"/borrows/{loan['loan_id']}/accept", headers=owner_headers)
    assert accepted.status_code == 200
    assert accepted.json()["status"] == "ACCEPTED"

    assert client.post(
        f"/borrows/{loan['loan_id']}/handover",
        headers=owner_headers,
        json={"pin": "000000"},
    ).status_code == 409
    assert client.patch(
        f"/copies/{copy['copy_id']}", headers=owner_headers, json={"fee": 20}
    ).status_code == 409
    assert client.post(
        f"/copies/{copy['copy_id']}/unlist", headers=owner_headers
    ).status_code == 409

    cancelled = client.post(
        f"/borrows/{loan['loan_id']}/cancel", headers=borrower_headers
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "CANCELLED"

    unlisted = client.post(
        f"/copies/{copy['copy_id']}/unlist", headers=owner_headers
    )
    assert unlisted.status_code == 200
    assert unlisted.json()["status"] == "UNLISTED"
    assert unlisted.json()["available"] is False

    nearby = client.get(f"/books/{book['book_id']}/copies", headers=borrower_headers)
    assert nearby.status_code == 200
    assert nearby.json() == []


def test_concurrent_acceptance_reserves_only_one_request(client):
    _, owner_headers = register_and_login(
        client, "race_owner", "race-owner@example.com", 12.9716, 77.5946
    )
    _, first_headers = register_and_login(
        client, "race_first", "race-first@example.com", 12.9720, 77.5950
    )
    _, second_headers = register_and_login(
        client, "race_second", "race-second@example.com", 12.9730, 77.5960
    )
    _, copy = create_book_and_copy(
        client, owner_headers, fee=0, isbn="9781000000002"
    )
    first = client.post(
        "/borrows", headers=first_headers,
        json={"copy_id": copy["copy_id"], **request_period()},
    ).json()
    second = client.post(
        "/borrows", headers=second_headers,
        json={"copy_id": copy["copy_id"], **request_period()},
    ).json()

    def accept(loan_id):
        with TestClient(app) as concurrent_client:
            return concurrent_client.post(
                f"/borrows/{loan_id}/accept", headers=owner_headers
            ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(accept, [first["loan_id"], second["loan_id"]]))

    assert sorted(results) == [200, 409]
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT status, COUNT(*) FROM borrow_transaction
                WHERE copy_id = %s GROUP BY status
                """,
                (copy["copy_id"],),
            )
            states = dict(cursor.fetchall())
            cursor.execute(
                "SELECT status FROM physical_copy WHERE copy_id = %s",
                (copy["copy_id"],),
            )
            copy_status = cursor.fetchone()[0]
    assert states == {"READY_FOR_HANDOVER": 1, "CANCELLED": 1}
    assert copy_status == "RESERVED"


def test_database_rejects_invalid_lifecycle_transition(client):
    _, owner_headers = register_and_login(
        client, "guard_owner", "guard-owner@example.com", 12.9716, 77.5946
    )
    borrower, borrower_headers = register_and_login(
        client, "guard_borrower", "guard-borrower@example.com", 12.9720, 77.5950
    )
    _, copy = create_book_and_copy(
        client, owner_headers, fee=0, isbn="9781000000003"
    )
    request = client.post(
        "/borrows", headers=borrower_headers,
        json={"copy_id": copy["copy_id"], **request_period()},
    ).json()

    with pytest.raises(CheckViolation):
        with get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    "UPDATE borrow_transaction SET status = 'ACTIVE' WHERE loan_id = %s",
                    (request["loan_id"],),
                )

    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT borrower_user_id, status FROM borrow_transaction WHERE loan_id = %s",
                (request["loan_id"],),
            )
            assert cursor.fetchone() == (borrower["user_id"], "REQUESTED")
