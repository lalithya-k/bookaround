from fastapi import APIRouter, HTTPException, Query, Response, status
from app.database import get_connection
from app.schemas.bookshelf import BookshelfBook, BookshelfStats, BookshelfUpsert, ReadingStatus
from app.security import CurrentUser
from app.schemas.bookshelf import BookshelfVisibility


router = APIRouter(prefix="/bookshelf", tags=["bookshelf"])

SHELF_COLUMNS = """
    b.book_id, b.title, b.author, b.authors, b.cover_url, b.page_length,
    ub.reading_status, ub.progress_pages, ub.progress_percent,
    ub.started_on, ub.completed_on, ub.created_at, ub.updated_at
"""


def shelf_book(row) -> BookshelfBook:
    return BookshelfBook(
        book_id=row[0], title=row[1], author=row[2], authors=row[3] or [],
        cover_url=row[4], page_length=row[5], reading_status=row[6],
        progress_pages=row[7], progress_percent=float(row[8]) if row[8] is not None else None,
        started_on=row[9], completed_on=row[10], created_at=row[11], updated_at=row[12],
    )


def validate_pages(cursor, book_id: int, progress_pages: int | None):
    cursor.execute("SELECT page_length FROM books WHERE book_id = %s", (book_id,))
    book = cursor.fetchone()
    if book is None:
        raise HTTPException(status_code=404, detail="Book not found")
    if progress_pages is not None and book[0] is not None and progress_pages > book[0]:
        raise HTTPException(status_code=422, detail=f"Progress cannot exceed {book[0]} pages")
    return book[0]


@router.get("", response_model=list[BookshelfBook])
def get_bookshelf(current_user: CurrentUser, reading_status: ReadingStatus | None = Query(None)):
    where = "AND ub.reading_status = %s" if reading_status else ""
    params = (current_user.user_id, reading_status) if reading_status else (current_user.user_id,)
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                f"""SELECT {SHELF_COLUMNS}, ub.is_public FROM user_book ub
                JOIN books b ON b.book_id = ub.book_id
                WHERE ub.user_id = %s {where}
                ORDER BY ub.updated_at DESC, b.title""", params,
            )
            return [shelf_book(row[:13]).model_copy(update={'is_public':row[13]}) for row in cursor.fetchall()]


@router.get("/stats", response_model=BookshelfStats)
def get_bookshelf_stats(current_user: CurrentUser):
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """SELECT COUNT(*),
                COUNT(*) FILTER (WHERE ub.reading_status = 'WANT_TO_READ'),
                COUNT(*) FILTER (WHERE ub.reading_status = 'CURRENTLY_READING'),
                COUNT(*) FILTER (WHERE ub.reading_status = 'READ'),
                COALESCE(SUM(CASE WHEN ub.reading_status = 'READ' THEN COALESCE(b.page_length, ub.progress_pages, 0)
                    ELSE COALESCE(ub.progress_pages, ROUND(b.page_length*ub.progress_percent/100)::integer, 0) END), 0),
                COUNT(*) FILTER (WHERE ub.reading_status = 'READ'
                    AND EXTRACT(YEAR FROM ub.completed_on) = EXTRACT(YEAR FROM CURRENT_DATE))
                FROM user_book ub JOIN books b ON b.book_id = ub.book_id WHERE ub.user_id = %s""",
                (current_user.user_id,),
            )
            row = cursor.fetchone()
    return BookshelfStats(total_books=row[0], want_to_read=row[1], currently_reading=row[2],
                          read=row[3], pages_read=row[4], completed_this_year=row[5])


@router.put("/{book_id}", response_model=BookshelfBook)
def put_bookshelf_book(book_id: int, payload: BookshelfUpsert, current_user: CurrentUser):
    with get_connection() as conn:
        with conn.cursor() as cursor:
            total=validate_pages(cursor, book_id, payload.progress_pages)
            cursor.execute('''SELECT reading_status,progress_pages,progress_percent,started_on,completed_on
                FROM user_book WHERE user_id=%s AND book_id=%s FOR UPDATE''',(current_user.user_id,book_id))
            existing=cursor.fetchone()
            fields=payload.model_fields_set
            pages,percent=payload.progress_pages,payload.progress_percent
            explicit_progress=bool(fields & {'progress_pages','progress_percent'})
            if not explicit_progress and existing:
                pages,percent=existing[1:3]
            started_on=payload.started_on if 'started_on' in fields else (existing[3] if existing else None)
            completed_on=payload.completed_on if 'completed_on' in fields else (existing[4] if existing else None)
            if payload.reading_status=='WANT_TO_READ':
                pages=percent=started_on=completed_on=None
            elif payload.reading_status=='READ':
                if explicit_progress and ((percent is not None and percent!=100) or (pages is not None and total and pages!=total)):
                    raise HTTPException(422,'Read books must have complete progress. Use Currently Reading for partial progress.')
                if not explicit_progress and (not existing or existing[0]!='READ'):
                    pages,percent=(total,None) if total else (None,100)
            else:
                completed_on=None
            if started_on and completed_on and completed_on<started_on:
                raise HTTPException(422,'Completion date cannot be before start date')
            cursor.execute(
                """INSERT INTO user_book(user_id, book_id, reading_status, progress_pages,
                    progress_percent, started_on, completed_on, is_public)
                VALUES(%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT(user_id, book_id) DO UPDATE SET
                    reading_status=EXCLUDED.reading_status, progress_pages=EXCLUDED.progress_pages,
                    progress_percent=EXCLUDED.progress_percent, started_on=EXCLUDED.started_on,
                    completed_on=EXCLUDED.completed_on, updated_at=CURRENT_TIMESTAMP,
                    is_public=COALESCE(%s,user_book.is_public)
                RETURNING book_id""",
                (current_user.user_id, book_id, payload.reading_status, pages,
                 percent, started_on, completed_on, payload.is_public is True, payload.is_public),
            )
            cursor.execute(
                f"""SELECT {SHELF_COLUMNS}, ub.is_public FROM user_book ub JOIN books b ON b.book_id=ub.book_id
                WHERE ub.user_id=%s AND ub.book_id=%s""", (current_user.user_id, book_id),
            )
            row=cursor.fetchone()
            return shelf_book(row[:13]).model_copy(update={'is_public':row[13]})


@router.delete("/{book_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_bookshelf_book(book_id: int, current_user: CurrentUser):
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("DELETE FROM user_book WHERE user_id=%s AND book_id=%s RETURNING book_id",
                           (current_user.user_id, book_id))
            if cursor.fetchone() is None:
                raise HTTPException(status_code=404, detail="Book is not on your bookshelf")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.patch('/{book_id}/visibility', response_model=BookshelfVisibility)
def set_bookshelf_visibility(book_id:int,payload:BookshelfVisibility,current_user:CurrentUser):
    with get_connection() as conn,conn.cursor() as cursor:
        cursor.execute('UPDATE user_book SET is_public=%s,updated_at=clock_timestamp() WHERE user_id=%s AND book_id=%s RETURNING is_public',
                       (payload.is_public,current_user.user_id,book_id))
        row=cursor.fetchone()
        if row is None: raise HTTPException(404,'Book is not on your bookshelf')
        return BookshelfVisibility(is_public=row[0])
