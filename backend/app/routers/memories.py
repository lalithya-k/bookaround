from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4
from fastapi import APIRouter, HTTPException, Query, Response
from psycopg.errors import UniqueViolation

from app.database import get_connection
from app.schemas.memory import ExtractRequest, ExtractionResult, MemoryBook, MemoryPage, MemoryUpdate, ReadingMemory, MemoryDecision, RevisitStart, RevisitSession
from app.security import CurrentUser
from app.services.reading_memories import MEMORY_COLUMNS, ReadingMemoryService, memory_response, near_duplicate, normalize, text_hash


router = APIRouter(prefix='/reading-memories', tags=['reading memories'])


@router.get('/review-summary')
def review_summary(current_user: CurrentUser):
    with get_connection() as conn, conn.cursor() as cursor:
        cursor.execute('''SELECT count(*) FILTER(WHERE next_review_at<=CURRENT_TIMESTAMP),min(next_review_at)
            FROM reading_memory WHERE user_id=%s AND state='SAVED' ''',(current_user.user_id,))
        count,next_at = cursor.fetchone()
        cursor.execute(f'''SELECT {MEMORY_COLUMNS} FROM reading_memory m JOIN books b USING(book_id)
            WHERE m.user_id=%s AND m.state='SAVED' ORDER BY m.next_review_at,m.memory_id LIMIT 1''',(current_user.user_id,))
        row = cursor.fetchone()
        return {'due_count':count,'next_review_at':next_at,'memory':memory_response(row) if row else None}


@router.get('/books', response_model=list[MemoryBook])
def memory_books(current_user: CurrentUser):
    uid = current_user.user_id
    with get_connection() as conn, conn.cursor() as cursor:
        cursor.execute('''SELECT b.book_id,b.title,
            (SELECT COUNT(*) FROM reading_memory m WHERE m.user_id=%s AND m.book_id=b.book_id AND m.state='SAVED'),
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
            WHERE m.user_id=%s AND m.state='SAVED' AND (%s::bigint IS NULL OR m.book_id=%s)
            AND (%s::bigint IS NULL OR m.memory_id<%s) ORDER BY m.memory_id DESC LIMIT %s''',
            (current_user.user_id,book_id,book_id,before_id,before_id,limit+1))
        rows = cursor.fetchall()
    return MemoryPage(items=[memory_response(r) for r in rows[:limit]],has_more=len(rows)>limit)


@router.get('/remember', response_model=list[ReadingMemory])
def remember_this(current_user: CurrentUser, book_id: int | None = Query(None,gt=0)):
    with get_connection() as conn, conn.cursor() as cursor:
        cursor.execute(f'''SELECT {MEMORY_COLUMNS} FROM reading_memory m JOIN books b USING(book_id)
            WHERE m.user_id=%s AND m.state='SAVED' AND (%s::bigint IS NULL OR m.book_id=%s)
            AND m.next_review_at<=CURRENT_TIMESTAMP
            ORDER BY m.next_review_at,m.memory_id LIMIT 3''',
            (current_user.user_id,book_id,book_id))
        return [memory_response(r) for r in cursor.fetchall()]


@router.get('/suggestions', response_model=list[ReadingMemory])
def suggestions(current_user: CurrentUser, book_id: int | None = Query(None,gt=0)):
    with get_connection() as conn, conn.cursor() as cursor:
        cursor.execute(f'''SELECT {MEMORY_COLUMNS} FROM reading_memory m JOIN books b USING(book_id)
            WHERE m.user_id=%s AND m.state='SUGGESTED' AND (%s::bigint IS NULL OR m.book_id=%s)
            ORDER BY m.memory_id DESC LIMIT 8''', (current_user.user_id,book_id,book_id))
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


@router.post('/{memory_id}/decision', response_model=ReadingMemory)
def decide_memory(memory_id: int, request: MemoryDecision, current_user: CurrentUser):
    with get_connection() as conn, conn.cursor() as cursor:
        memory = owned_memory(cursor,memory_id,current_user.user_id,serialize=True)
        if memory.state != 'SUGGESTED' or memory.updated_at != request.expected_updated_at:
            raise HTTPException(409, 'This suggestion changed. Reload before choosing.')
        cursor.execute('''UPDATE reading_memory SET state=%s,updated_at=CURRENT_TIMESTAMP,
            next_review_at=CASE WHEN %s THEN CURRENT_TIMESTAMP+INTERVAL '1 day' ELSE NULL END
            WHERE memory_id=%s''', ('SAVED' if request.decision=='save' else 'DISMISSED',request.decision=='save',memory_id))
        return owned_memory(cursor,memory_id,current_user.user_id)


REVIEW_DAYS = (1,3,7,14,30)


def review_clock():
    return datetime.now(timezone.utc)


def advance_review(stage, now):
    stage = min(stage+1,len(REVIEW_DAYS)-1)
    return stage, now+timedelta(days=REVIEW_DAYS[stage])


@router.post('/{memory_id}/revisit', response_model=RevisitSession)
def revisit_memory(memory_id: int, current_user: CurrentUser, request: RevisitStart = RevisitStart()):
    with get_connection() as conn, conn.cursor() as cursor:
        memory = owned_memory(cursor,memory_id,current_user.user_id,serialize=True)
        if memory.state != 'SAVED':
            raise HTTPException(404, 'Save this memory before revisiting it')
        due = bool(memory.next_review_at and memory.next_review_at <= review_clock())
        if request.scheduled and not due:
            raise HTTPException(409, 'This memory is not due. You can still use Revisit now.')
        session_id = uuid4()
        cursor.execute('''INSERT INTO reading_memory_revisit(revisit_id,memory_id,due_snapshot)
            VALUES(%s,%s,%s)''',(session_id,memory_id,memory.next_review_at if request.scheduled else None))
        return RevisitSession(revisit_id=str(session_id),memory_id=memory_id,book_id=memory.book_id,
            book_title=memory.book_title,scheduled=request.scheduled,
            prompt={
                'PERSONAL_REFLECTION':'What feeling or personal connection stays with you from this book today?',
                'KEY_TAKEAWAY':'What idea from this book has found its way into your own life, or might still do so?',
                'STORY_MEMORY':'What moment or character choice from this book comes back to you, and how did it feel?',
                'INTERESTING_IDEA':'Which idea from this book are you still turning over? Has the way you see it changed?',
            }[memory.category]+' No need to remember the exact words.')


def revisit_session(cursor, memory_id, session_id):
    cursor.execute('''SELECT due_snapshot,revealed_at,completed_at FROM reading_memory_revisit
        WHERE revisit_id=%s AND memory_id=%s FOR UPDATE''',(session_id,memory_id))
    row = cursor.fetchone()
    if not row:
        raise HTTPException(404, 'Revisit not found')
    return row


@router.post('/{memory_id}/revisits/{session_id}/reveal', response_model=ReadingMemory)
def reveal_memory(memory_id: int, session_id: UUID, current_user: CurrentUser):
    with get_connection() as conn, conn.cursor() as cursor:
        memory = owned_memory(cursor,memory_id,current_user.user_id,serialize=True)
        revisit_session(cursor,memory_id,session_id)
        cursor.execute('UPDATE reading_memory_revisit SET revealed_at=COALESCE(revealed_at,CURRENT_TIMESTAMP) WHERE revisit_id=%s',(session_id,))
        return memory


@router.post('/{memory_id}/revisits/{session_id}/complete')
def complete_revisit(memory_id: int, session_id: UUID, current_user: CurrentUser):
    with get_connection() as conn, conn.cursor() as cursor:
        memory = owned_memory(cursor,memory_id,current_user.user_id,serialize=True)
        snapshot,revealed,completed = revisit_session(cursor,memory_id,session_id)
        if not revealed:
            raise HTTPException(409, 'Reveal your original reflection before completing the revisit')
        now = review_clock()
        advanced = False
        if not completed:
            advanced = bool(snapshot and snapshot==memory.next_review_at and snapshot<=now)
            stage,next_at = advance_review(memory.review_stage,now) if advanced else (memory.review_stage,memory.next_review_at)
            cursor.execute('''UPDATE reading_memory SET last_revisited_at=%s,next_review_at=%s,
                review_stage=%s,review_count=review_count+%s WHERE memory_id=%s''',
                (now,next_at,stage,int(advanced),memory_id))
            cursor.execute('UPDATE reading_memory_revisit SET completed_at=%s WHERE revisit_id=%s',(now,session_id))
        return {'memory':owned_memory(cursor,memory_id,current_user.user_id),'schedule_advanced':advanced,
            'already_completed':bool(completed)}
