from app.database import get_connection


REGISTRATION = {
    "username": "reader_one",
    "name": "Reader One",
    "email": "Reader.One@example.com",
    "password": "correct-horse-battery-staple",
    "latitude": 12.9716,
    "longitude": 77.5946,
}


def test_registration_login_and_current_user(client):
    registration = client.post("/users", json=REGISTRATION)

    assert registration.status_code == 201
    user = registration.json()
    assert user["email"] == "reader.one@example.com"
    assert "password" not in user
    assert "password_hash" not in user

    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT password_hash FROM users WHERE user_id = %s",
                (user["user_id"],),
            )
            stored_hash = cursor.fetchone()[0]

    assert stored_hash != REGISTRATION["password"]
    assert stored_hash.startswith("$argon2id$")

    duplicate = client.post(
        "/users",
        json={**REGISTRATION, "username": "reader_two"},
    )
    assert duplicate.status_code == 409

    invalid_login = client.post(
        "/auth/login",
        json={"email": REGISTRATION["email"], "password": "wrong-password"},
    )
    assert invalid_login.status_code == 401

    login = client.post(
        "/auth/login",
        json={
            "email": REGISTRATION["email"],
            "password": REGISTRATION["password"],
        },
    )
    assert login.status_code == 200
    token = login.json()["access_token"]

    me = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["user_id"] == user["user_id"]


def test_protected_mutations_require_authentication(client):
    response = client.post(
        "/books",
        json={"isbn": "9780000000001", "title": "Protected Book"},
    )
    assert response.status_code == 401

    response = client.post(
        "/copies",
        json={"book_id": 1, "fee": 0, "condition": "GOOD"},
    )
    assert response.status_code == 401
