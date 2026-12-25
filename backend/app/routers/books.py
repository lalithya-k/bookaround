from fastapi import APIRouter, status, Query, HTTPException
from decimal import Decimal

from app.database import get_connection
from app.schemas.book import BookCreate, BookResponse
from app.schemas.copy import NearbyPhysicalCopyResponse
from app.security import CurrentUser
from app.utils.distance import calculate_distance_km


router = APIRouter(
    prefix="/books",
    tags=["books"]
)


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=BookResponse
)
def create_book(book: BookCreate, _current_user: CurrentUser):
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO books (
                    isbn,
                    title,
                    edition,
                    author,
                    page_length,
                    publication_year
                )
                VALUES (%s, %s, %s, %s, %s, %s)

                ON CONFLICT (isbn)
                DO UPDATE SET
                    edition = COALESCE(books.edition, EXCLUDED.edition),
                    author = COALESCE(books.author, EXCLUDED.author),
                    page_length = COALESCE(
                        books.page_length,
                        EXCLUDED.page_length
                    ),
                    publication_year = COALESCE(
                        books.publication_year,
                        EXCLUDED.publication_year
                    )

                RETURNING
                    book_id,
                    isbn,
                    title,
                    edition,
                    author,
                    page_length,
                    publication_year
                """,
                (
                    book.isbn,
                    book.title,
                    book.edition,
                    book.author,
                    book.page_length,
                    book.publication_year,
                ),
            )

            created_book = cursor.fetchone()

            response = BookResponse(
                book_id=created_book[0],
                isbn=created_book[1],
                title=created_book[2],
                edition=created_book[3],
                author=created_book[4],
                page_length=created_book[5],
                publication_year=created_book[6],
            )

    return response

@router.get("", response_model=list[BookResponse])
def get_books(
    search: str | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0)
):
    with get_connection() as conn:
        with conn.cursor() as cursor:

            if search:
                cursor.execute(
                    """
                    SELECT
                        book_id,
                        isbn,
                        title,
                        edition,
                        author,
                        page_length,
                        publication_year
                    FROM books
                    WHERE title ILIKE %s
                       OR author ILIKE %s
                    ORDER BY title, book_id
                    LIMIT %s
                    OFFSET %s
                    """,
                    (
                        f"%{search}%",
                        f"%{search}%",
                        limit,
                        offset
                    )
                )

            else:
                cursor.execute(
                    """
                    SELECT
                        book_id,
                        isbn,
                        title,
                        edition,
                        author,
                        page_length,
                        publication_year
                    FROM books
                    ORDER BY title, book_id
                    LIMIT %s
                    OFFSET %s
                    """,
                    (limit, offset)
                )

            books = cursor.fetchall()

    return [
        {
            "book_id": book[0],
            "isbn": book[1],
            "title": book[2],
            "edition": book[3],
            "author": book[4],
            "page_length": book[5],
            "publication_year": book[6],
        }
        for book in books
    ]

@router.get(
    "/{book_id}/copies",
    response_model=list[NearbyPhysicalCopyResponse]
)
def get_available_copies(
    book_id: int,
    current_user: CurrentUser,
    max_distance_km: float | None = Query(default=None, gt=0),
    max_fee: Decimal | None = Query(default=None, ge=0),
    ):
    with get_connection() as conn:
        with conn.cursor() as cursor:

            # Get borrower's location
            cursor.execute(
                """
                SELECT latitude, longitude
                FROM users
                WHERE user_id = %s
                """,
                (current_user.user_id,)
            )

            borrower = cursor.fetchone()

            if borrower is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Borrower not found"
                )

            borrower_lat, borrower_lon = borrower

            if borrower_lat is None or borrower_lon is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Borrower location is not available"
                )

            # Get copies + their owners' locations
            cursor.execute(
                """
                SELECT
                    pc.copy_id,
                    pc.owner_user_id,
                    pc.book_id,
                    pc.fee,
                    pc.condition,
                    pc.available,
                    pc.lending_days,
                    pc.status,
                    pc.pickup_locality,
                    u.latitude,
                    u.longitude
                FROM physical_copy pc
                JOIN users u
                    ON pc.owner_user_id = u.user_id
                WHERE pc.book_id = %s
                  AND pc.status = 'AVAILABLE'
                  AND u.latitude IS NOT NULL
                  AND u.longitude IS NOT NULL
                """,
                (book_id,)
            )

            rows = cursor.fetchall()

    copies = []

    for row in rows:
        distance = calculate_distance_km(
            borrower_lat,
            borrower_lon,
            row[9],
            row[10]
        )

        copies.append({
            "copy_id": row[0],
            "owner_user_id": row[1],
            "book_id": row[2],
            "fee": row[3],
            "condition": row[4],
            "available": row[5],
            "lending_days": row[6],
            "status": row[7],
            "pickup_locality": row[8],
            "distance_km": round(distance, 2),
        })

    if max_distance_km is not None:
        copies = [
            copy for copy in copies
            if copy["distance_km"] <= max_distance_km
        ]

    if max_fee is not None:
        copies = [copy for copy in copies if copy["fee"] <= max_fee]

    copies.sort(key=lambda copy: copy["distance_km"])

    return copies

@router.get("/{book_id}", response_model=BookResponse)
def get_book(book_id: int):

    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    book_id,
                    isbn,
                    title,
                    edition,
                    author,
                    page_length,
                    publication_year
                FROM books
                WHERE book_id = %s
                """,
                (book_id,)
            )

            book = cursor.fetchone()

    if book is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Book not found"
        )

    return {
        "book_id": book[0],
        "isbn": book[1],
        "title": book[2],
        "edition": book[3],
        "author": book[4],
        "page_length": book[5],
        "publication_year": book[6],
    }
