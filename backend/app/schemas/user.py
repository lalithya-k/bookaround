from pydantic import BaseModel, EmailStr, Field, model_validator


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

    email: EmailStr

    password: str = Field(
        min_length=8,
        max_length=128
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

    location_name: str | None = Field(default=None, min_length=2, max_length=160)

    @model_validator(mode="after")
    def validate_location(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("latitude and longitude must be provided together")
        if self.location_name is not None and self.latitude is None:
            raise ValueError("coordinates are required with location_name")
        return self


class UserResponse(BaseModel):
    user_id: int
    username: str
    name: str
    email: EmailStr | None = None
    latitude: float | None = None
    longitude: float | None = None
    location_name: str | None = None
