import asyncio

import httpx

from app.services.geoapify import (
    GEOAPIFY_AUTOCOMPLETE_URL,
    GEOAPIFY_REVERSE_URL,
    GeoapifyService,
)
from test_auth import REGISTRATION


def _feature(lat=12.9716, lon=77.5946):
    return {
        "type": "Feature",
        "properties": {
            "formatted": "12 Private Street, Shanthala Nagar, Bengaluru, Karnataka 560001, India",
            "housenumber": "12",
            "street": "Private Street",
            "suburb": "Shanthala Nagar",
            "city": "Bengaluru",
            "state": "Karnataka",
            "postcode": "560001",
            "country": "India",
            "lat": lat,
            "lon": lon,
        },
        "geometry": {"type": "Point", "coordinates": [lon, lat]},
    }


def test_geoapify_service_contract_and_privacy_safe_label():
    async def handler(request):
        assert str(request.url).startswith(GEOAPIFY_AUTOCOMPLETE_URL)
        assert request.url.params["text"] == "560001"
        assert request.url.params["filter"] == "countrycode:in"
        assert request.url.params["limit"] == "5"
        assert request.url.params["apiKey"] == "test-geoapify-key"
        return httpx.Response(200, json={"features": [_feature()]})

    result = asyncio.run(
        GeoapifyService("test-geoapify-key", httpx.MockTransport(handler)).autocomplete("560001")
    )
    assert result == [{
        "name": "Shanthala Nagar, Bengaluru, Karnataka, 560001, India",
        "latitude": 12.9716,
        "longitude": 77.5946,
    }]
    assert "Private Street" not in result[0]["name"]


def test_reverse_geocoding_preserves_device_coordinates():
    async def handler(request):
        assert str(request.url).startswith(GEOAPIFY_REVERSE_URL)
        return httpx.Response(200, json={"features": [_feature(13.0, 78.0)]})

    result = asyncio.run(
        GeoapifyService("test-geoapify-key", httpx.MockTransport(handler)).reverse(12.5, 77.5)
    )
    assert result["latitude"] == 12.5
    assert result["longitude"] == 77.5


def test_location_update_is_authenticated_and_persists(client):
    registration = client.post(
        "/users",
        json={**REGISTRATION, "location_name": "Bengaluru, Karnataka, India"},
    )
    assert registration.status_code == 201
    login = client.post("/auth/login", json={
        "email": REGISTRATION["email"], "password": REGISTRATION["password"],
    })
    token = login.json()["access_token"]
    payload = {"name": "Hyderabad, Telangana, India", "latitude": 17.385, "longitude": 78.4867}

    assert client.put("/users/me/location", json=payload).status_code == 401
    updated = client.put(
        "/users/me/location", json=payload,
        headers={"Authorization": f"Bearer {token}"},
    )
    assert updated.status_code == 200
    assert updated.json()["location_name"] == payload["name"]
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.json()["location_name"] == payload["name"]


def test_registration_rejects_partial_location(client):
    response = client.post("/users", json={**REGISTRATION, "longitude": None})
    assert response.status_code == 422
