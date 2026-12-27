from fastapi import APIRouter, status, HTTPException, Request
from psycopg.errors import UniqueViolation
from app.database import get_connection
from app.schemas.location import LocationUpdate
from app.schemas.user import UserCreate, UserResponse
from app.security import CurrentUser, hash_password
from app.services.auth_limits import check_auth_limit

router = APIRouter(
    prefix="/users",
    tags=["users"]
)

@router.post(
        "", 
        status_code=status.HTTP_201_CREATED,
        response_model=UserResponse
)
def create_user(user: UserCreate, request: Request):
    check_auth_limit(request, "register", limit=10)
    email = str(user.email).lower()
    hashed_password = hash_password(user.password)

    try:
        with get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO users (
                        username,
                        name,
                        email,
                        password_hash,
                        latitude,
                        longitude
                        , location_name
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    RETURNING
                        user_id,
                        username,
                        name,
                        email,
                        latitude,
                        longitude
                        , location_name
                    """,
                    (
                        user.username,
                        user.name,
                        email,
                        hashed_password,
                        user.latitude,
                        user.longitude,
                        user.location_name.strip() if user.location_name else None,
                    ),
                )

                created_user = cursor.fetchone()

                response = UserResponse(
                    user_id=created_user[0],
                    username=created_user[1],
                    name=created_user[2],
                    email=created_user[3],
                    latitude=created_user[4],
                    longitude=created_user[5],
                    location_name=created_user[6],
                )

        return response
    except UniqueViolation:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Username or email already exists"
        )


@router.put("/me/location", response_model=UserResponse)
def update_location(location: LocationUpdate, current_user: CurrentUser):
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                UPDATE users
                SET latitude = %s, longitude = %s, location_name = %s
                WHERE user_id = %s
                RETURNING user_id, username, name, email, latitude, longitude, location_name
                """,
                (
                    location.latitude,
                    location.longitude,
                    location.name.strip(),
                    current_user.user_id,
                ),
            )
            row = cursor.fetchone()
    return UserResponse(
        user_id=row[0], username=row[1], name=row[2], email=row[3],
        latitude=row[4], longitude=row[5], location_name=row[6],
    )
