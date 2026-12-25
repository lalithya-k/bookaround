import re

import pytest
from psycopg.errors import CheckViolation

from app.database import get_connection
from tests.test_p2p import register_and_login, request_period
from tests.test_phase2 import create_book_and_copy


def accepted_free_loan(client, owner_headers, borrower_headers, *, isbn):
    book, copy = create_book_and_copy(
        client, owner_headers, fee=0, lending_days=7, isbn=isbn
    )
    loan = client.post(
        "/borrows",
        headers=borrower_headers,
        json={"copy_id": copy["copy_id"], **request_period()},
    ).json()
    accepted = client.post(
        f"/borrows/{loan['loan_id']}/accept", headers=owner_headers
    )
    assert accepted.status_code == 200
    assert accepted.json()["status"] == "READY_FOR_HANDOVER"
    return book, copy, loan


def test_private_coordination_messages_pin_and_return_journey(client):
    owner, owner_headers = register_and_login(
        client, "coord_owner", "coord-owner@example.com", 12.9716, 77.5946
    )
    borrower, borrower_headers = register_and_login(
        client, "coord_borrower", "coord-borrower@example.com", 12.9720, 77.5950
    )
    _, outsider_headers = register_and_login(
        client, "coord_outsider", "coord-outsider@example.com", 12.9730, 77.5960
    )
    book, copy = create_book_and_copy(
        client, owner_headers, fee=0, isbn="9781000000101"
    )

    nearby = client.get(
        f"/books/{book['book_id']}/copies", headers=borrower_headers
    )
    assert nearby.status_code == 200
    assert nearby.json()[0]["pickup_locality"] == "Central Library"
    assert "pickup_details" not in nearby.json()[0]

    mine = client.get("/copies/mine", headers=owner_headers).json()[0]
    assert mine["pickup_details"] == "Meet beside the main public entrance"

    loan = client.post(
        "/borrows",
        headers=borrower_headers,
        json={"copy_id": copy["copy_id"], **request_period()},
    ).json()
    assert client.get(
        f"/borrows/{loan['loan_id']}/coordination", headers=borrower_headers
    ).status_code == 409

    assert client.post(
        f"/borrows/{loan['loan_id']}/accept", headers=owner_headers
    ).status_code == 200

    borrower_view = client.get(
        f"/borrows/{loan['loan_id']}/coordination", headers=borrower_headers
    )
    owner_view = client.get(
        f"/borrows/{loan['loan_id']}/coordination", headers=owner_headers
    )
    assert borrower_view.status_code == owner_view.status_code == 200
    assert borrower_view.json()["pickup_details"] == mine["pickup_details"]
    assert re.fullmatch(r"\d{6}", borrower_view.json()["handover_pin"])
    assert owner_view.json()["handover_pin"] is None
    assert owner_view.json()["pin_attempts_remaining"] == 5

    assert client.get(
        f"/borrows/{loan['loan_id']}/coordination", headers=outsider_headers
    ).status_code == 403
    assert client.post(
        f"/borrows/{loan['loan_id']}/messages",
        headers=outsider_headers,
        json={"content": "I should not be here"},
    ).status_code == 403
    assert client.post(
        f"/borrows/{loan['loan_id']}/messages",
        headers=borrower_headers,
        json={"content": "   "},
    ).status_code == 422

    first = client.post(
        f"/borrows/{loan['loan_id']}/messages",
        headers=borrower_headers,
        json={"content": "Can we meet at 4 PM?"},
    )
    second = client.post(
        f"/borrows/{loan['loan_id']}/messages",
        headers=owner_headers,
        json={"content": "Yes, by the information desk."},
    )
    assert first.status_code == second.status_code == 201
    messages = client.get(
        f"/borrows/{loan['loan_id']}/coordination", headers=borrower_headers
    ).json()["messages"]
    assert [message["sender"]["user_id"] for message in messages] == [
        borrower["user_id"], owner["user_id"]
    ]
    assert all(message["sent_at"] for message in messages)

    pin = borrower_view.json()["handover_pin"]
    wrong_pin = "000000" if pin != "000000" else "111111"
    wrong = client.post(
        f"/borrows/{loan['loan_id']}/handover",
        headers=owner_headers,
        json={"pin": wrong_pin},
    )
    assert wrong.status_code == 400
    assert "4 attempts remain" in wrong.json()["detail"]
    assert client.get(
        f"/borrows/{loan['loan_id']}/coordination", headers=owner_headers
    ).json()["pin_attempts_remaining"] == 4

    activated = client.post(
        f"/borrows/{loan['loan_id']}/handover",
        headers=owner_headers,
        json={"pin": pin},
    )
    assert activated.status_code == 200
    assert activated.json()["status"] == "ACTIVE"
    assert client.post(
        f"/borrows/{loan['loan_id']}/handover",
        headers=owner_headers,
        json={"pin": pin},
    ).status_code == 409

    assert client.post(
        f"/borrows/{loan['loan_id']}/messages",
        headers=borrower_headers,
        json={"content": "I can return it tomorrow morning."},
    ).status_code == 201
    assert client.post(
        f"/borrows/{loan['loan_id']}/return-request", headers=borrower_headers
    ).status_code == 200
    assert client.post(
        f"/borrows/{loan['loan_id']}/messages",
        headers=owner_headers,
        json={"content": "The same desk works for the return."},
    ).status_code == 201
    assert client.post(
        f"/borrows/{loan['loan_id']}/return", headers=owner_headers
    ).status_code == 200

    closed = client.get(
        f"/borrows/{loan['loan_id']}/coordination", headers=borrower_headers
    )
    assert closed.status_code == 200
    assert len(closed.json()["messages"]) == 4
    assert client.post(
        f"/borrows/{loan['loan_id']}/messages",
        headers=borrower_headers,
        json={"content": "Closed conversation"},
    ).status_code == 409


def test_handover_pin_attempt_limit_and_database_activation_guard(client):
    _, owner_headers = register_and_login(
        client, "pin_owner", "pin-owner@example.com", 12.9716, 77.5946
    )
    _, borrower_headers = register_and_login(
        client, "pin_borrower", "pin-borrower@example.com", 12.9720, 77.5950
    )
    _book, _copy, loan = accepted_free_loan(
        client, owner_headers, borrower_headers, isbn="9781000000102"
    )
    pin = client.get(
        f"/borrows/{loan['loan_id']}/coordination", headers=borrower_headers
    ).json()["handover_pin"]
    wrong_pin = "000000" if pin != "000000" else "111111"

    for attempt in range(5):
        response = client.post(
            f"/borrows/{loan['loan_id']}/handover",
            headers=owner_headers,
            json={"pin": wrong_pin},
        )
        assert response.status_code == (429 if attempt == 4 else 400)

    assert client.post(
        f"/borrows/{loan['loan_id']}/handover",
        headers=owner_headers,
        json={"pin": pin},
    ).status_code == 429

    with pytest.raises(CheckViolation):
        with get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    "UPDATE borrow_transaction SET status = 'ACTIVE' WHERE loan_id = %s",
                    (loan["loan_id"],),
                )
