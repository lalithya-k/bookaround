from pydantic import BaseModel, Field


class UserCreate(BaseModel):
    username: str = Field(
        min_length=3,
        max_length=30,
        pattern=r"^[a-z0-9_]+$"
    )

    name: str = Field(
        min_length=1,
        max_length=100
    )

    latitude: float | None = Field(
        default=None,
        ge=-90,
        le=90
    )

    longitude: float | None = Field(
        default=None,
        ge=-180,
        le=180
    )


class UserResponse(BaseModel):
    user_id: int
    username: str
    name: str
    latitude: float | None = None
    longitude: float | None = None