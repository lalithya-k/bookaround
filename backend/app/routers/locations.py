from fastapi import APIRouter, HTTPException, Query, status

from app.schemas.location import LocationResult
from app.services.geoapify import (
    GeoapifyAPIError,
    GeoapifyConfigurationError,
    GeoapifyService,
)


router = APIRouter(prefix="/locations", tags=["locations"])


def _provider_error(exc: Exception) -> HTTPException:
    if isinstance(exc, GeoapifyConfigurationError):
        return HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))
    return HTTPException(status_code=exc.status_code, detail=str(exc))


@router.get("/search", response_model=list[LocationResult])
async def search_locations(q: str = Query(min_length=3, max_length=120)):
    try:
        return await GeoapifyService().autocomplete(q.strip())
    except (GeoapifyConfigurationError, GeoapifyAPIError) as exc:
        raise _provider_error(exc) from exc


@router.get("/reverse", response_model=LocationResult)
async def reverse_location(
    latitude: float = Query(ge=-90, le=90),
    longitude: float = Query(ge=-180, le=180),
):
    try:
        return await GeoapifyService().reverse(latitude, longitude)
    except (GeoapifyConfigurationError, GeoapifyAPIError) as exc:
        raise _provider_error(exc) from exc
