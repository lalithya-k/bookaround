"""Community-visible allowlists only. Private reading/loan/location tables are never serialized."""
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, Query, Response
from psycopg.errors import UniqueViolation

from app.database import get_connection
from app.schemas.social import CommentInput, ReaderSettings, ReviewInput
from app.security import CurrentUser

router = APIRouter(prefix='/community', tags=['community'])
Username = Annotated[str, Path(pattern=r'^[a-z0-9_]+$', max_length=30)]


def page(items, limit, key):
    return {'items': items[:limit], 'has_more': len(items)>limit,
            'next_cursor': items[limit-1][key] if len(items)>limit else None}


def reader(cursor, username):
    cursor.execute('SELECT user_id,username,bio FROM users WHERE username=%s',(username,))
    row=cursor.fetchone()
    if not row: raise HTTPException(404,'Reader not found')
    return dict(zip(['user_id','username','bio'],row))


def require_book(cursor, book_id):
    cursor.execute('SELECT 1 FROM books WHERE book_id=%s',(book_id,))
    if not cursor.fetchone(): raise HTTPException(404,'Book not found')


def public_review(cursor, review_id, *, lock=False):
    cursor.execute('SELECT review_id FROM book_review WHERE review_id=%s AND is_public'+(' FOR SHARE' if lock else ''),(review_id,))
    if not cursor.fetchone(): raise HTTPException(404,'Public review not found')


REVIEW_COLUMNS='''r.review_id,r.book_id,u.username,r.rating,r.text,r.is_public,r.created_at,r.updated_at,
    (SELECT count(*) FROM review_like l WHERE l.review_id=r.review_id),
    (SELECT count(*) FROM review_comment c WHERE c.review_id=r.review_id),
    EXISTS(SELECT 1 FROM review_like l WHERE l.review_id=r.review_id AND l.user_id=%s),r.user_id=%s'''


def review_row(row):
    return dict(zip(['review_id','book_id','username','rating','text','is_public','created_at','updated_at','like_count','comment_count','liked','is_owner'],row))


@router.get('/me')
def settings(current_user: CurrentUser):
    with get_connection() as conn,conn.cursor() as cursor:
        cursor.execute('SELECT bio,share_activity FROM users WHERE user_id=%s',(current_user.user_id,))
        row=cursor.fetchone()
        return {'bio':row[0],'share_activity':row[1]}


@router.put('/me')
def save_settings(body: ReaderSettings,current_user: CurrentUser):
    with get_connection() as conn,conn.cursor() as cursor:
        cursor.execute('UPDATE users SET bio=%s,share_activity=%s WHERE user_id=%s',(body.bio,body.share_activity,current_user.user_id))
    return body


@router.get('/readers')
def readers(current_user: CurrentUser,q: str=Query('',max_length=80),before_id: int|None=Query(None,gt=0),limit: int=Query(20,ge=1,le=50)):
    with get_connection() as conn,conn.cursor() as cursor:
        cursor.execute('''SELECT user_id,username,bio FROM users WHERE (%s::bigint IS NULL OR user_id<%s)
            AND username ILIKE '%%'||%s||'%%' ORDER BY user_id DESC LIMIT %s''',(before_id,before_id,q.strip(),limit+1))
        return page([dict(zip(['user_id','username','bio'],row)) for row in cursor.fetchall()],limit,'user_id')


@router.get('/recommendations')
def recommendations(current_user: CurrentUser):
    with get_connection() as conn,conn.cursor() as cursor:
        cursor.execute('''WITH mine AS (SELECT book_id FROM user_book WHERE user_id=%s),
            interests AS (SELECT DISTINCT lower(s) subject FROM mine m JOIN books b USING(book_id), unnest(b.subjects) s),
            candidates AS (SELECT ub.user_id, count(DISTINCT ub.book_id) FILTER(WHERE ub.book_id IN(SELECT book_id FROM mine)) shared_books,
                count(DISTINCT lower(s)) FILTER(WHERE lower(s) IN(SELECT subject FROM interests)) shared_interests
                FROM user_book ub JOIN books b USING(book_id) LEFT JOIN LATERAL unnest(b.subjects) s ON TRUE
                WHERE ub.is_public AND ub.user_id<>%s AND NOT EXISTS(SELECT 1 FROM reader_follow f WHERE f.follower_id=%s AND f.followed_id=ub.user_id)
                GROUP BY ub.user_id)
            SELECT u.username,u.bio,c.shared_books,c.shared_interests FROM candidates c JOIN users u USING(user_id)
                WHERE c.shared_books>0 OR c.shared_interests>0
                ORDER BY c.shared_books DESC,c.shared_interests DESC,u.username LIMIT 12''',(current_user.user_id,current_user.user_id,current_user.user_id))
        return [dict(zip(['username','bio','shared_books','shared_interests'],row)) for row in cursor.fetchall()]


@router.get('/readers/{username}')
def profile(username: Username,current_user: CurrentUser):
    with get_connection() as conn,conn.cursor() as cursor:
        result=reader(cursor,username);uid=result.pop('user_id')
        cursor.execute('''SELECT count(*),count(*) FILTER(WHERE reading_status='WANT_TO_READ'),
            count(*) FILTER(WHERE reading_status='CURRENTLY_READING'),count(*) FILTER(WHERE reading_status='READ')
            FROM user_book WHERE user_id=%s AND is_public''',(uid,))
        result['stats']=dict(zip(['total_books','want_to_read','currently_reading','read'],cursor.fetchone()))
        cursor.execute('''SELECT (SELECT count(*) FROM reader_follow WHERE followed_id=%s),
            (SELECT count(*) FROM reader_follow WHERE follower_id=%s),
            EXISTS(SELECT 1 FROM reader_follow WHERE follower_id=%s AND followed_id=%s)''',(uid,uid,current_user.user_id,uid))
        result.update(dict(zip(['follower_count','following_count','is_following'],cursor.fetchone())))
        result['is_self']=uid==current_user.user_id
        return result


@router.get('/readers/{username}/books')
def public_books(username: Username,current_user: CurrentUser,before_id: int|None=Query(None,gt=0),limit:int=Query(20,ge=1,le=50)):
    with get_connection() as conn,conn.cursor() as cursor:
        uid=reader(cursor,username)['user_id']
        cursor.execute('''SELECT b.book_id,b.title,b.authors,b.cover_url,ub.reading_status FROM user_book ub JOIN books b USING(book_id)
            WHERE ub.user_id=%s AND ub.is_public AND (%s::bigint IS NULL OR b.book_id<%s) ORDER BY b.book_id DESC LIMIT %s''',(uid,before_id,before_id,limit+1))
        return page([dict(zip(['book_id','title','authors','cover_url','reading_status'],row)) for row in cursor.fetchall()],limit,'book_id')


@router.get('/readers/{username}/connections')
def connections(username: Username,current_user: CurrentUser,kind:Literal['followers','following']='followers',
                before_id:int|None=Query(None,gt=0),limit:int=Query(20,ge=1,le=50)):
    with get_connection() as conn,conn.cursor() as cursor:
        uid=reader(cursor,username)['user_id']
        source,target=('followed_id','follower_id') if kind=='followers' else ('follower_id','followed_id')
        cursor.execute(f'''SELECT u.user_id,u.username,u.bio FROM reader_follow f JOIN users u ON u.user_id=f.{target}
            WHERE f.{source}=%s AND (%s::bigint IS NULL OR u.user_id<%s) ORDER BY u.user_id DESC LIMIT %s''',(uid,before_id,before_id,limit+1))
        return page([dict(zip(['user_id','username','bio'],row)) for row in cursor.fetchall()],limit,'user_id')


@router.put('/readers/{username}/follow',status_code=204)
def follow(username: Username,current_user: CurrentUser):
    with get_connection() as conn,conn.cursor() as cursor:
        uid=reader(cursor,username)['user_id']
        if uid==current_user.user_id: raise HTTPException(422,'You cannot follow yourself')
        cursor.execute('INSERT INTO reader_follow(follower_id,followed_id) VALUES(%s,%s) ON CONFLICT DO NOTHING',(current_user.user_id,uid))
    return Response(status_code=204)


@router.delete('/readers/{username}/follow',status_code=204)
def unfollow(username: Username,current_user: CurrentUser):
    with get_connection() as conn,conn.cursor() as cursor:
        uid=reader(cursor,username)['user_id']
        cursor.execute('DELETE FROM reader_follow WHERE follower_id=%s AND followed_id=%s',(current_user.user_id,uid))
    return Response(status_code=204)


@router.get('/books/{book_id}/my-review')
def my_review(book_id:int,current_user:CurrentUser):
    uid=current_user.user_id
    with get_connection() as conn,conn.cursor() as cursor:
        require_book(cursor,book_id)
        cursor.execute(f'SELECT {REVIEW_COLUMNS} FROM book_review r JOIN users u USING(user_id) WHERE r.user_id=%s AND r.book_id=%s',(uid,uid,uid,book_id))
        row=cursor.fetchone()
        return review_row(row) if row else None


@router.get('/books/{book_id}/reviews')
def reviews(book_id:int,current_user:CurrentUser,before_id:int|None=Query(None,gt=0),limit:int=Query(20,ge=1,le=50)):
    uid=current_user.user_id
    with get_connection() as conn,conn.cursor() as cursor:
        require_book(cursor,book_id)
        cursor.execute('SELECT count(*),avg(rating) FROM book_review WHERE book_id=%s AND is_public',(book_id,))
        count,average=cursor.fetchone()
        cursor.execute(f'''SELECT {REVIEW_COLUMNS} FROM book_review r JOIN users u USING(user_id)
            WHERE r.book_id=%s AND r.is_public AND (%s::bigint IS NULL OR r.review_id<%s) ORDER BY r.review_id DESC LIMIT %s''',(uid,uid,book_id,before_id,before_id,limit+1))
        return {**page([review_row(row) for row in cursor.fetchall()],limit,'review_id'),'rating_count':count,'average_rating':float(average) if average is not None else None}


@router.put('/books/{book_id}/review')
def save_review(book_id:int,body:ReviewInput,current_user:CurrentUser):
    uid=current_user.user_id
    with get_connection() as conn,conn.cursor() as cursor:
        require_book(cursor,book_id)
        if body.expected_updated_at is not None:
            cursor.execute('SELECT updated_at FROM book_review WHERE user_id=%s AND book_id=%s FOR UPDATE',(uid,book_id))
            previous=cursor.fetchone()
            if previous is None or previous[0]!=body.expected_updated_at:
                raise HTTPException(409,'Your review changed. Reload before editing it.')
        cursor.execute('''INSERT INTO book_review(user_id,book_id,rating,text,is_public) VALUES(%s,%s,%s,%s,%s)
            ON CONFLICT(user_id,book_id) DO UPDATE SET rating=EXCLUDED.rating,text=EXCLUDED.text,is_public=EXCLUDED.is_public,updated_at=clock_timestamp()
            WHERE book_review.updated_at=%s RETURNING review_id''',(uid,book_id,body.rating,body.text,body.is_public,body.expected_updated_at))
        row=cursor.fetchone()
        if not row: raise HTTPException(409,'Your review changed. Reload before editing it.')
        cursor.execute(f'SELECT {REVIEW_COLUMNS} FROM book_review r JOIN users u USING(user_id) WHERE review_id=%s',(uid,uid,row[0]))
        return review_row(cursor.fetchone())


@router.delete('/books/{book_id}/review',status_code=204)
def delete_review(book_id:int,current_user:CurrentUser):
    with get_connection() as conn,conn.cursor() as cursor:
        cursor.execute('DELETE FROM book_review WHERE user_id=%s AND book_id=%s RETURNING review_id',(current_user.user_id,book_id))
        if not cursor.fetchone(): raise HTTPException(404,'Your review was not found')
        cursor.execute('UPDATE user_book SET rating=NULL WHERE user_id=%s AND book_id=%s AND rating IS NOT NULL',(current_user.user_id,book_id))
    return Response(status_code=204)


@router.put('/reviews/{review_id}/like',status_code=204)
def like(review_id:int,current_user:CurrentUser):
    with get_connection() as conn,conn.cursor() as cursor:
        public_review(cursor,review_id,lock=True)
        cursor.execute('INSERT INTO review_like(review_id,user_id) VALUES(%s,%s) ON CONFLICT DO NOTHING',(review_id,current_user.user_id))
    return Response(status_code=204)


@router.delete('/reviews/{review_id}/like',status_code=204)
def unlike(review_id:int,current_user:CurrentUser):
    with get_connection() as conn,conn.cursor() as cursor:
        public_review(cursor,review_id,lock=True)
        cursor.execute('DELETE FROM review_like WHERE review_id=%s AND user_id=%s',(review_id,current_user.user_id))
    return Response(status_code=204)


@router.get('/reviews/{review_id}/comments')
def comments(review_id:int,current_user:CurrentUser,before_id:int|None=Query(None,gt=0),limit:int=Query(20,ge=1,le=50)):
    with get_connection() as conn,conn.cursor() as cursor:
        public_review(cursor,review_id)
        cursor.execute('''SELECT c.comment_id,u.username,c.text,c.created_at,c.user_id=%s FROM review_comment c JOIN users u USING(user_id)
            WHERE c.review_id=%s AND (%s::bigint IS NULL OR c.comment_id<%s) ORDER BY c.comment_id DESC LIMIT %s''',(current_user.user_id,review_id,before_id,before_id,limit+1))
        return page([dict(zip(['comment_id','username','text','created_at','is_owner'],row)) for row in cursor.fetchall()],limit,'comment_id')


@router.post('/reviews/{review_id}/comments')
def add_comment(review_id:int,body:CommentInput,current_user:CurrentUser):
    try:
        with get_connection() as conn,conn.cursor() as cursor:
            public_review(cursor,review_id,lock=True)
            cursor.execute('''INSERT INTO review_comment(review_id,user_id,text,request_id) VALUES(%s,%s,%s,%s)
                ON CONFLICT(review_id,user_id,request_id) DO UPDATE SET request_id=EXCLUDED.request_id
                WHERE review_comment.text=EXCLUDED.text RETURNING comment_id''',(review_id,current_user.user_id,body.text,body.request_id))
            row=cursor.fetchone()
            if not row: raise HTTPException(409,'This comment request already has different text')
            return {'comment_id':row[0]}
    except UniqueViolation as exc:
        raise HTTPException(409,'You already posted this comment on this review') from exc


@router.delete('/reviews/{review_id}/comments/{comment_id}',status_code=204)
def delete_comment(review_id:int,comment_id:int,current_user:CurrentUser):
    with get_connection() as conn,conn.cursor() as cursor:
        # Owners may remove their comments even after a review becomes private.
        cursor.execute('DELETE FROM review_comment WHERE comment_id=%s AND review_id=%s AND user_id=%s RETURNING comment_id',(comment_id,review_id,current_user.user_id))
        if not cursor.fetchone(): raise HTTPException(404,'Your comment was not found')
    return Response(status_code=204)


@router.get('/feed')
def feed(current_user:CurrentUser,scope:Literal['following','everyone']='following',before_id:int|None=Query(None,gt=0),limit:int=Query(20,ge=1,le=50)):
    uid=current_user.user_id
    with get_connection() as conn,conn.cursor() as cursor:
        return activity_page(cursor,uid,scope,before_id,limit)


@router.get('/readers/{username}/activities')
def profile_activities(username:Username,current_user:CurrentUser,before_id:int|None=Query(None,gt=0),limit:int=Query(20,ge=1,le=50)):
    with get_connection() as conn,conn.cursor() as cursor:
        actor=reader(cursor,username)['user_id']
        return activity_page(cursor,current_user.user_id,'everyone',before_id,limit,actor)


def activity_page(cursor,uid,scope,before_id,limit,actor=None):
        cursor.execute(f'''SELECT a.activity_id,a.kind,a.created_at,u.username,b.book_id,b.title,b.authors,b.cover_url,
            {REVIEW_COLUMNS}
            FROM community_activity a JOIN users u ON u.user_id=a.user_id JOIN books b ON b.book_id=a.book_id
            LEFT JOIN user_book ub ON ub.user_id=a.user_id AND ub.book_id=a.book_id
            LEFT JOIN book_review r ON r.review_id=a.review_id
            WHERE a.visible AND u.share_activity AND (%s='everyone' OR EXISTS(SELECT 1 FROM reader_follow f WHERE f.follower_id=%s AND f.followed_id=a.user_id))
                AND ((%s::bigint IS NULL AND a.user_id<>%s) OR a.user_id=%s)
                AND (%s::bigint IS NULL OR a.activity_id<%s)
                AND ((a.review_id IS NULL AND ub.is_public) OR (a.review_id IS NOT NULL AND r.is_public))
            ORDER BY a.activity_id DESC LIMIT %s''',(uid,uid,scope,uid,actor,uid,actor,before_id,before_id,limit+1))
        items=[]
        for row in cursor.fetchall():
            items.append({'activity_id':row[0],'kind':row[1],'created_at':row[2],'username':row[3],
                          'book':dict(zip(['book_id','title','authors','cover_url'],row[4:8])),
                          'review':review_row(row[8:]) if row[8] else None})
        return page(items,limit,'activity_id')
