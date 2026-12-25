import os
from datetime import datetime, timedelta, timezone
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jwt.exceptions import InvalidTokenError
from pwdlib import PasswordHash

from app.database import get_connection
from app.schemas.user import UserResponse


JWT_ALGORITHM = "HS256"
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")
password_hash = PasswordHash.recommended()
dummy_password_hash = password_hash.hash("bookaround-dummy-password")


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        return password_hash.verify(password, stored_hash)
    except Exception:
        return False


def _jwt_secret() -> str:
    secret = os.getenv("JWT_SECRET_KEY", "")
    if len(secret) < 32 or secret.startswith("replace_"):
        raise RuntimeError(
            "JWT_SECRET_KEY must be a non-placeholder value of at least 32 characters"
        )
    return secret


def _token_lifetime() -> timedelta:
    raw_minutes = os.getenv("JWT_ACCESS_TOKEN_MINUTES", "60")
    try:
        minutes = int(raw_minutes)
    except ValueError as exc:
        raise RuntimeError("JWT_ACCESS_TOKEN_MINUTES must be an integer") from exc
    if minutes <= 0:
        raise RuntimeError("JWT_ACCESS_TOKEN_MINUTES must be positive")
    return timedelta(minutes=minutes)


def create_access_token(user_id: int) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "iat": now,
        "exp": now + _token_lifetime(),
    }
    return jwt.encode(payload, _jwt_secret(), algorithm=JWT_ALGORITHM)


def credentials_exception() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_user(
    token: Annotated[str, Depends(oauth2_scheme)],
) -> UserResponse:
    try:
        payload = jwt.decode(
            token,
            _jwt_secret(),
            algorithms=[JWT_ALGORITHM],
            options={"require": ["sub", "iat", "exp"]},
        )
        user_id = int(payload["sub"])
        if user_id <= 0:
            raise ValueError
    except (InvalidTokenError, KeyError, TypeError, ValueError):
        raise credentials_exception()

    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT user_id, username, name, email, latitude, longitude, location_name
                FROM users
                WHERE user_id = %s
                """,
                (user_id,),
            )
            user = cursor.fetchone()

    if user is None:
        raise credentials_exception()

    return UserResponse(
        user_id=user[0],
        username=user[1],
        name=user[2],
        email=user[3],
        latitude=user[4],
        longitude=user[5],
        location_name=user[6],
    )


CurrentUser = Annotated[UserResponse, Depends(get_current_user)]
