from fastapi import APIRouter, status, HTTPException
from psycopg.errors import ForeignKeyViolation

from app.database import get_connection
from app.schemas.copy import (
    OwnedPhysicalCopyResponse,
    PhysicalCopyCreate,
    PhysicalCopyResponse,
    PhysicalCopyUpdate,
)
from app.security import CurrentUser


router = APIRouter(
    prefix="/copies",
    tags=["copies"]
)


COPY_RETURNING = """
    copy_id, owner_user_id, book_id, fee, condition,
    available, lending_days, status, pickup_locality
"""


def copy_response(row) -> PhysicalCopyResponse:
    return PhysicalCopyResponse(
        copy_id=row[0],
        owner_user_id=row[1],
        book_id=row[2],
        fee=row[3],
        condition=row[4],
        available=row[5],
        lending_days=row[6],
        status=row[7],
        pickup_locality=row[8],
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
                        lending_days,
                        pickup_locality,
                        pickup_details
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    RETURNING
                        copy_id,
                        owner_user_id,
                        book_id,
                        fee,
                        condition,
                        available,
                        lending_days,
                        status,
                        pickup_locality
                    """,
                    (
                        current_user.user_id,
                        copy.book_id,
                        copy.fee,
                        copy.condition.value,
                        copy.lending_days,
                        copy.pickup_locality.strip(),
                        copy.pickup_details.strip(),
                    ),
                )

                created_copy = cursor.fetchone()

                response = copy_response(created_copy)

    except ForeignKeyViolation:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Book does not exist"
        )

    return response


@router.get("/mine", response_model=list[OwnedPhysicalCopyResponse])
def list_owned_copies(current_user: CurrentUser):
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    pc.copy_id, pc.owner_user_id, pc.book_id, pc.fee,
                    pc.condition, pc.available, pc.lending_days, pc.status,
                    pc.pickup_locality, b.isbn, b.title, b.author,
                    pc.pickup_details, b.cover_url
                FROM physical_copy pc
                JOIN books b ON b.book_id = pc.book_id
                WHERE pc.owner_user_id = %s
                ORDER BY pc.copy_id DESC
                """,
                (current_user.user_id,),
            )
            rows = cursor.fetchall()

    return [
        OwnedPhysicalCopyResponse(
            **copy_response(row).model_dump(),
            isbn=row[9],
            title=row[10],
            author=row[11],
            pickup_details=row[12],
            cover_url=row[13],
        )
        for row in rows
    ]


@router.patch("/{copy_id}", response_model=PhysicalCopyResponse)
def update_copy(
    copy_id: int,
    update: PhysicalCopyUpdate,
    current_user: CurrentUser,
):
    changes = update.model_dump(exclude_unset=True, exclude_none=True)
    if not changes:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="At least one copy field must be provided",
        )

    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT owner_user_id, status
                FROM physical_copy
                WHERE copy_id = %s
                FOR UPDATE
                """,
                (copy_id,),
            )
            existing = cursor.fetchone()

            if existing is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Copy not found",
                )
            if existing[0] != current_user.user_id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Only the copy owner can edit this copy",
                )
            if existing[1] in {"RESERVED", "BORROWED"}:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Reserved or borrowed copies cannot be modified",
                )

            assignments = []
            values = []
            for field in (
                "fee", "condition", "lending_days", "pickup_locality", "pickup_details"
            ):
                if field in changes:
                    assignments.append(f"{field} = %s")
                    value = changes[field]
                    if isinstance(value, str):
                        value = value.strip()
                    values.append(value.value if hasattr(value, "value") else value)
            values.append(copy_id)
            cursor.execute(
                f"""
                UPDATE physical_copy
                SET {', '.join(assignments)}
                WHERE copy_id = %s
                RETURNING {COPY_RETURNING}
                """,
                values,
            )
            response = copy_response(cursor.fetchone())

    return response


@router.post("/{copy_id}/unlist", response_model=PhysicalCopyResponse)
def unlist_copy(copy_id: int, current_user: CurrentUser):
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT owner_user_id, status
                FROM physical_copy
                WHERE copy_id = %s
                FOR UPDATE
                """,
                (copy_id,),
            )
            existing = cursor.fetchone()

            if existing is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Copy not found",
                )
            if existing[0] != current_user.user_id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Only the copy owner can unlist this copy",
                )
            if existing[1] in {"RESERVED", "BORROWED"}:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Reserved or borrowed copies cannot be unlisted",
                )

            cursor.execute(
                f"""
                UPDATE physical_copy
                SET status = 'UNLISTED', available = FALSE
                WHERE copy_id = %s
                RETURNING {COPY_RETURNING}
                """,
                (copy_id,),
            )
            response = copy_response(cursor.fetchone())

    return response
