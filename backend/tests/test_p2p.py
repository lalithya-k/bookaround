from datetime import date, timedelta

from app.database import get_connection


def request_period(days=7):
    return {
        "start_date": date.today().isoformat(),
        "end_date": (date.today() + timedelta(days=days)).isoformat(),
    }


def register_and_login(client, username, email, latitude, longitude):
    password = "phase-one-secure-password"
    registration = client.post(
        "/users",
        json={
            "username": username,
            "name": username.replace("_", " ").title(),
            "email": email,
            "password": password,
            "latitude": latitude,
            "longitude": longitude,
        },
    )
    assert registration.status_code == 201

    login = client.post(
        "/auth/login",
        json={"email": email, "password": password},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]
    return registration.json(), {"Authorization": f"Bearer {token}"}


def test_authenticated_copy_and_borrow_lifecycle(client):
    owner, owner_headers = register_and_login(
        client, "copy_owner", "owner@example.com", 12.9716, 77.5946
    )
    borrower, borrower_headers = register_and_login(
        client, "book_borrower", "borrower@example.com", 12.9816, 77.6046
    )

    book_response = client.post(
        "/books",
        headers=owner_headers,
        json={
            "isbn": "9780000000002",
            "title": "Phase One Book",
            "author": "BookAround",
        },
    )
    assert book_response.status_code == 201
    book = book_response.json()

    forged_copy = client.post(
        "/copies",
        headers=owner_headers,
        json={
            "owner_user_id": borrower["user_id"],
            "book_id": book["book_id"],
            "fee": "0.00",
            "condition": "VERY_GOOD",
            "pickup_locality": "City Library",
            "pickup_details": "Meet at the public information desk",
        },
    )
    assert forged_copy.status_code == 422

    copy_response = client.post(
        "/copies",
        headers=owner_headers,
        json={
            "book_id": book["book_id"],
            "fee": "0.00",
            "condition": "VERY_GOOD",
            "lending_days": 7,
            "pickup_locality": "City Library",
            "pickup_details": "Meet at the public information desk",
        },
    )
    assert copy_response.status_code == 201
    copy = copy_response.json()
    assert copy["owner_user_id"] == owner["user_id"]

    public_catalog = client.get("/books")
    assert public_catalog.status_code == 200
    assert public_catalog.json()[0]["book_id"] == book["book_id"]

    nearby = client.get(
        f"/books/{book['book_id']}/copies", headers=borrower_headers
    )
    assert nearby.status_code == 200
    assert nearby.json()[0]["copy_id"] == copy["copy_id"]

    filtered = client.get(
        f"/books/{book['book_id']}/copies?max_distance_km=0.01",
        headers=borrower_headers,
    )
    assert filtered.status_code == 200
    assert filtered.json() == []

    own_request = client.post(
        "/borrows",
        headers=owner_headers,
        json={"copy_id": copy["copy_id"], **request_period()},
    )
    assert own_request.status_code == 400

    forged_request = client.post(
        "/borrows",
        headers=borrower_headers,
        json={
            "copy_id": copy["copy_id"],
            "borrower_user_id": owner["user_id"],
            **request_period(),
        },
    )
    assert forged_request.status_code == 422

    request = client.post(
        "/borrows",
        headers=borrower_headers,
        json={"copy_id": copy["copy_id"], **request_period()},
    )
    assert request.status_code == 201
    loan = request.json()
    assert loan["borrower_user_id"] == borrower["user_id"]
    assert loan["returned_date"] is None

    unauthorized_accept = client.post(
        f"/borrows/{loan['loan_id']}/accept", headers=borrower_headers
    )
    assert unauthorized_accept.status_code == 403

    accepted = client.post(
        f"/borrows/{loan['loan_id']}/accept", headers=owner_headers
    )
    assert accepted.status_code == 200
    assert accepted.json()["status"] == "READY_FOR_HANDOVER"
    assert accepted.json()["returned_date"] is None

    incoming = client.get("/dashboard/requests/incoming", headers=owner_headers)
    outgoing = client.get("/dashboard/requests/outgoing", headers=borrower_headers)
    assert incoming.status_code == 200
    assert outgoing.status_code == 200
    assert incoming.json()[0]["title"] == "Phase One Book"
    assert incoming.json()[0]["borrower"]["user_id"] == borrower["user_id"]
    assert "email" not in incoming.json()[0]["borrower"]

    handover_pin = client.get(
        f"/borrows/{loan['loan_id']}/coordination", headers=borrower_headers
    ).json()["handover_pin"]
    active = client.post(
        f"/borrows/{loan['loan_id']}/handover",
        headers=owner_headers,
        json={"pin": handover_pin},
    )
    assert active.status_code == 200
    assert active.json()["status"] == "ACTIVE"
    assert active.json()["due_date"] is not None
    assert active.json()["returned_date"] is None

    active_dashboard = client.get("/dashboard/loans/active", headers=owner_headers)
    assert active_dashboard.status_code == 200
    assert active_dashboard.json()["lending"][0]["status"] == "ACTIVE"

    premature_return = client.post(
        f"/borrows/{loan['loan_id']}/return", headers=borrower_headers
    )
    assert premature_return.status_code == 403

    return_request = client.post(
        f"/borrows/{loan['loan_id']}/return-request", headers=borrower_headers
    )
    assert return_request.status_code == 200
    assert return_request.json()["status"] == "RETURN_REQUESTED"

    returned = client.post(
        f"/borrows/{loan['loan_id']}/return", headers=owner_headers
    )
    assert returned.status_code == 200
    assert returned.json()["status"] == "RETURNED"
    assert returned.json()["returned_date"] is not None

    history = client.get("/dashboard/loans/history", headers=borrower_headers)
    assert history.status_code == 200
    assert history.json()["borrowing"][0]["status"] == "RETURNED"

    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT available FROM physical_copy WHERE copy_id = %s",
                (copy["copy_id"],),
            )
            assert cursor.fetchone()[0] is True


def test_owner_can_reject_without_response_validation_failure(client):
    _, owner_headers = register_and_login(
        client, "reject_owner", "reject-owner@example.com", 12.9716, 77.5946
    )
    _, borrower_headers = register_and_login(
        client, "reject_borrower", "reject-borrower@example.com", 12.9816, 77.6046
    )
    book = client.post(
        "/books",
        headers=owner_headers,
        json={"isbn": "9780000000003", "title": "Rejected Book"},
    ).json()
    copy = client.post(
        "/copies",
        headers=owner_headers,
        json={
            "book_id": book["book_id"], "fee": 0, "condition": "GOOD",
            "pickup_locality": "Town Hall",
            "pickup_details": "Meet beside the public reception counter",
        },
    ).json()
    loan = client.post(
        "/borrows",
        headers=borrower_headers,
        json={"copy_id": copy["copy_id"], **request_period()},
    ).json()

    rejected = client.post(
        f"/borrows/{loan['loan_id']}/reject", headers=owner_headers
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "REJECTED"
    assert rejected.json()["returned_date"] is None
