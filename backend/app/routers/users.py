from fastapi import APIRouter, status, HTTPException
from psycopg.errors import UniqueViolation
from app.database import get_connection
from app.schemas.user import UserCreate, UserResponse
from app.security import hash_password

router = APIRouter(
    prefix="/users",
    tags=["users"]
)

@router.post(
        "", 
        status_code=status.HTTP_201_CREATED,
        response_model=UserResponse
)
def create_user(user: UserCreate):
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
                    )
                    VALUES (%s, %s, %s, %s, %s, %s)
                    RETURNING
                        user_id,
                        username,
                        name,
                        email,
                        latitude,
                        longitude
                    """,
                    (
                        user.username,
                        user.name,
                        email,
                        hashed_password,
                        user.latitude,
                        user.longitude,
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
                )

        return response
    except UniqueViolation:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Username or email already exists"
        )
