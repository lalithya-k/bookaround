from fastapi import APIRouter, HTTPException, Query, Response
from psycopg.errors import UniqueViolation

from app.database import get_connection
from app.schemas.memory import ExtractRequest, ExtractionResult, MemoryBook, MemoryPage, MemoryUpdate, ReadingMemory
from app.security import CurrentUser
from app.services.reading_memories import MEMORY_COLUMNS, ReadingMemoryService, memory_response, near_duplicate, normalize, text_hash


router = APIRouter(prefix='/reading-memories', tags=['reading memories'])


@router.get('/books', response_model=list[MemoryBook])
def memory_books(current_user: CurrentUser):
    uid = current_user.user_id
    with get_connection() as conn, conn.cursor() as cursor:
        cursor.execute('''SELECT b.book_id,b.title,
            (SELECT COUNT(*) FROM reading_memory m WHERE m.user_id=%s AND m.book_id=b.book_id),
            (SELECT COUNT(*) FROM reading_exchange e JOIN reading_conversation c USING(conversation_id)
             LEFT JOIN reading_memory_checkpoint cp USING(conversation_id)
             WHERE c.user_id=%s AND c.book_id=b.book_id AND e.exchange_id>COALESCE(cp.last_exchange_id,0))
            FROM books b WHERE b.book_id IN (
                SELECT book_id FROM user_book WHERE user_id=%s UNION
                SELECT book_id FROM reading_conversation WHERE user_id=%s)
            ORDER BY b.title,b.book_id''', (uid,uid,uid,uid))
        return [MemoryBook(book_id=r[0],title=r[1],memory_count=r[2],pending_exchanges=r[3]) for r in cursor.fetchall()]


@router.get('', response_model=MemoryPage)
def list_memories(current_user: CurrentUser, book_id: int | None = Query(None,gt=0),
                  before_id: int | None = Query(None,gt=0), limit: int = Query(20,ge=1,le=50)):
    with get_connection() as conn, conn.cursor() as cursor:
        cursor.execute(f'''SELECT {MEMORY_COLUMNS} FROM reading_memory m JOIN books b USING(book_id)
            WHERE m.user_id=%s AND (%s::bigint IS NULL OR m.book_id=%s)
            AND (%s::bigint IS NULL OR m.memory_id<%s) ORDER BY m.memory_id DESC LIMIT %s''',
            (current_user.user_id,book_id,book_id,before_id,before_id,limit+1))
        rows = cursor.fetchall()
    return MemoryPage(items=[memory_response(r) for r in rows[:limit]],has_more=len(rows)>limit)


@router.get('/remember', response_model=list[ReadingMemory])
def remember_this(current_user: CurrentUser, book_id: int | None = Query(None,gt=0)):
    with get_connection() as conn, conn.cursor() as cursor:
        cursor.execute(f'''SELECT {MEMORY_COLUMNS} FROM reading_memory m JOIN books b USING(book_id)
            WHERE m.user_id=%s AND (%s::bigint IS NULL OR m.book_id=%s)
            AND m.created_at<=CURRENT_TIMESTAMP-INTERVAL '7 days'
            AND (m.last_revisited_at IS NULL OR m.last_revisited_at<=CURRENT_TIMESTAMP-INTERVAL '7 days')
            ORDER BY COALESCE(m.last_revisited_at,m.created_at),m.memory_id LIMIT 3''',
            (current_user.user_id,book_id,book_id))
        return [memory_response(r) for r in cursor.fetchall()]


@router.post('/extract', response_model=ExtractionResult)
def extract_memories(request: ExtractRequest, current_user: CurrentUser):
    return ReadingMemoryService().extract(current_user.user_id, request.book_id)


def owned_memory(cursor, memory_id, user_id, *, serialize=False):
    cursor.execute('SELECT source_conversation_id FROM reading_memory WHERE memory_id=%s AND user_id=%s', (memory_id,user_id))
    row = cursor.fetchone()
    if not row:
        raise HTTPException(404, 'Reading memory not found')
    if serialize:
        # Serialize edits/deletes with extraction before deduplication checks.
        cursor.execute('SELECT conversation_id FROM reading_conversation WHERE conversation_id=%s FOR UPDATE', (row[0],))
    cursor.execute(f'''SELECT {MEMORY_COLUMNS} FROM reading_memory m JOIN books b USING(book_id)
        WHERE m.memory_id=%s AND m.user_id=%s''' + (' FOR UPDATE OF m' if serialize else ''), (memory_id,user_id))
    row = cursor.fetchone()
    if not row:
        raise HTTPException(404, 'Reading memory not found')
    return memory_response(row)


@router.patch('/{memory_id}', response_model=ReadingMemory)
def edit_memory(memory_id: int, request: MemoryUpdate, current_user: CurrentUser):
    try:
        with get_connection() as conn, conn.cursor() as cursor:
            current = owned_memory(cursor,memory_id,current_user.user_id,serialize=True)
            if current.updated_at != request.expected_updated_at:
                raise HTTPException(409, 'This memory changed. Reload before editing it.')
            cursor.execute('SELECT text,source_excerpt FROM reading_memory WHERE user_id=%s AND book_id=%s AND memory_id<>%s',
                           (current_user.user_id,current.book_id,memory_id))
            if near_duplicate(request.text,[text for r in cursor.fetchall() for text in r]):
                raise HTTPException(409, 'A similar memory already exists for this book')
            cursor.execute('''UPDATE reading_memory SET text=%s,category=%s,normalized_text=%s,text_hash=%s,
                is_edited=TRUE,updated_at=CURRENT_TIMESTAMP WHERE memory_id=%s AND user_id=%s''',
                (request.text,request.category,normalize(request.text),text_hash(request.text),memory_id,current_user.user_id))
            return owned_memory(cursor,memory_id,current_user.user_id)
    except UniqueViolation:
        raise HTTPException(409, 'A similar memory already exists for this book')


@router.delete('/{memory_id}', status_code=204)
def delete_memory(memory_id: int, current_user: CurrentUser):
    with get_connection() as conn, conn.cursor() as cursor:
        owned_memory(cursor,memory_id,current_user.user_id,serialize=True)
        cursor.execute('DELETE FROM reading_memory WHERE memory_id=%s AND user_id=%s', (memory_id,current_user.user_id))
    return Response(status_code=204)


@router.post('/{memory_id}/revisit', response_model=ReadingMemory)
def revisit_memory(memory_id: int, current_user: CurrentUser):
    with get_connection() as conn, conn.cursor() as cursor:
        owned_memory(cursor,memory_id,current_user.user_id)
        cursor.execute('UPDATE reading_memory SET last_revisited_at=CURRENT_TIMESTAMP WHERE memory_id=%s AND user_id=%s', (memory_id,current_user.user_id))
        return owned_memory(cursor,memory_id,current_user.user_id)
