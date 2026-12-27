from fastapi import APIRouter, HTTPException, Request, status

from app.database import get_connection
from app.schemas.auth import LoginRequest, TokenResponse
from app.schemas.user import UserResponse
from app.services.auth_limits import check_auth_limit
from app.security import (
    CurrentUser,
    create_access_token,
    dummy_password_hash,
    verify_password,
)


router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenResponse)
def login(credentials: LoginRequest, request: Request):
    check_auth_limit(request, "login", limit=20)
    email = str(credentials.email).lower()

    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT user_id, password_hash
                FROM users
                WHERE email = %s
                """,
                (email,),
            )
            user = cursor.fetchone()

    stored_hash = user[1] if user is not None else dummy_password_hash
    password_valid = verify_password(credentials.password, stored_hash)

    if user is None or not password_valid:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return TokenResponse(access_token=create_access_token(user[0]))


@router.get("/me", response_model=UserResponse)
def read_current_user(current_user: CurrentUser):
    return current_user
