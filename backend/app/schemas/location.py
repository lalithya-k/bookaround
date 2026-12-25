from pydantic import BaseModel, Field


class LocationResult(BaseModel):
    name: str
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


class LocationUpdate(LocationResult):
    pass
