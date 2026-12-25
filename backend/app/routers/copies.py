from fastapi import APIRouter, status, HTTPException
from psycopg.errors import ForeignKeyViolation

from app.database import get_connection
from app.schemas.copy import PhysicalCopyCreate, PhysicalCopyResponse
from app.security import CurrentUser


router = APIRouter(
    prefix="/copies",
    tags=["copies"]
)


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=PhysicalCopyResponse
)
def create_copy(copy: PhysicalCopyCreate, current_user: CurrentUser):
    try:
        with get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO physical_copy (
                        owner_user_id,
                        book_id,
                        fee,
                        condition,
                        lending_days
                    )
                    VALUES (%s, %s, %s, %s, %s)
                    RETURNING
                        copy_id,
                        owner_user_id,
                        book_id,
                        fee,
                        condition,
                        available,
                        lending_days
                    """,
                    (
                        current_user.user_id,
                        copy.book_id,
                        copy.fee,
                        copy.condition.value,
                        copy.lending_days,
                    ),
                )

                created_copy = cursor.fetchone()

                response = PhysicalCopyResponse(
                    copy_id=created_copy[0],
                    owner_user_id=created_copy[1],
                    book_id=created_copy[2],
                    fee=created_copy[3],
                    condition=created_copy[4],
                    available=created_copy[5],
                    lending_days=created_copy[6],
                )

    except ForeignKeyViolation:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Book does not exist"
        )

    return response
