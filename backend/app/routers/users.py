from fastapi import APIRouter, status, HTTPException
from psycopg.errors import UniqueViolation
from app.database import get_connection
from app.schemas.user import UserCreate, UserResponse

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
    try:
        with get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO users (username, name, latitude, longitude)
                    VALUES (%s, %s, %s, %s)
                    RETURNING user_id, username, name, latitude, longitude
                    """,
                    (
                        user.username,
                        user.name,
                        user.latitude,
                        user.longitude,
                    ),
                )

                created_user = cursor.fetchone()

        return {
            "user_id": created_user[0],
            "username": created_user[1],
            "name": created_user[2],
            "latitude": created_user[3],
            "longitude": created_user[4],
        }
    except UniqueViolation:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Username already exists"
        )
