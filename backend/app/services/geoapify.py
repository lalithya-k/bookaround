import os

import httpx


GEOAPIFY_AUTOCOMPLETE_URL = "https://api.geoapify.com/v1/geocode/autocomplete"
GEOAPIFY_REVERSE_URL = "https://api.geoapify.com/v1/geocode/reverse"


class GeoapifyConfigurationError(RuntimeError):
    pass


class GeoapifyAPIError(RuntimeError):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


def _read_properties(feature: dict) -> dict:
    return feature.get("properties", feature)


def _privacy_safe_label(properties: dict) -> str:
    parts: list[str] = []
    for key in ("suburb", "district", "city", "county", "state", "postcode", "country"):
        value = properties.get(key)
        if isinstance(value, str) and value.strip() and value.strip() not in parts:
            parts.append(value.strip())
    # Never fall back to Geoapify's formatted address because it can contain a
    # house number or street. Area-level fields are sufficient for discovery.
    return ", ".join(parts[:5])


class GeoapifyService:
    def __init__(self, api_key: str | None = None, transport=None):
        self.api_key = (api_key or os.getenv("GEOAPIFY_API_KEY", "")).strip()
        self.transport = transport

    def _require_key(self) -> None:
        if not self.api_key or self.api_key.startswith("replace_"):
            raise GeoapifyConfigurationError("Location search is not configured")

    async def _get(self, url: str, params: dict) -> dict:
        self._require_key()
        params = {**params, "apiKey": self.api_key, "format": "geojson"}
        try:
            async with httpx.AsyncClient(timeout=8, transport=self.transport) as client:
                response = await client.get(url, params=params)
        except httpx.TimeoutException as exc:
            raise GeoapifyAPIError("Location provider timed out", 504) from exc
        except httpx.HTTPError as exc:
            raise GeoapifyAPIError("Unable to reach the location provider") from exc
        if response.status_code == 429:
            raise GeoapifyAPIError("Location search limit reached. Try again later.", 429)
        if not response.is_success:
            raise GeoapifyAPIError("Location provider could not complete the request")
        try:
            return response.json()
        except ValueError as exc:
            raise GeoapifyAPIError("Location provider returned an invalid response") from exc

    @staticmethod
    def _result(feature: dict) -> dict | None:
        properties = _read_properties(feature)
        geometry = feature.get("geometry", {})
        coordinates = geometry.get("coordinates", [])
        longitude = properties.get("lon", coordinates[0] if len(coordinates) > 1 else None)
        latitude = properties.get("lat", coordinates[1] if len(coordinates) > 1 else None)
        label = _privacy_safe_label(properties)
        if not label or latitude is None or longitude is None:
            return None
        return {
            "name": label,
            "latitude": float(latitude),
            "longitude": float(longitude),
        }

    async def autocomplete(self, query: str) -> list[dict]:
        payload = await self._get(
            GEOAPIFY_AUTOCOMPLETE_URL,
            {"text": query, "limit": 5, "lang": "en", "filter": "countrycode:in"},
        )
        results = [self._result(feature) for feature in payload.get("features", [])]
        return [result for result in results if result is not None]

    async def reverse(self, latitude: float, longitude: float) -> dict:
        payload = await self._get(
            GEOAPIFY_REVERSE_URL,
            {"lat": latitude, "lon": longitude, "limit": 1, "lang": "en"},
        )
        features = payload.get("features", [])
        result = self._result(features[0]) if features else None
        if result is None:
            raise GeoapifyAPIError("No readable location was found", 404)
        # Preserve the device coordinates instead of replacing them with a provider centroid.
        return {**result, "latitude": latitude, "longitude": longitude}
