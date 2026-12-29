from decimal import Decimal
from typing import Literal
from fastapi import APIRouter, HTTPException, Query, Response, status
from psycopg.errors import UniqueViolation
from app.database import get_connection
from app.schemas.book import BookCreate, BookResponse, compact_isbn
from app.schemas.copy import NearbyPhysicalCopyResponse, AvailableCopyPage, AvailableCatalogueCopy
from app.security import CurrentUser
from app.utils.distance import calculate_distance_km
from app.utils.search import match_priority, normalize_search, rank_catalogue

router = APIRouter(prefix="/books", tags=["books"])
BOOK_COLUMNS = """b.book_id,b.isbn,b.title,b.edition,b.author,b.page_length,b.publication_year,
b.description,b.authors,b.subjects,b.isbn_10,b.isbn_13,b.cover_url,b.languages,b.external_source_id,
b.metadata_source,b.is_manual,COUNT(pc.copy_id) FILTER (WHERE pc.status='AVAILABLE')"""

def book_response(row):
    return BookResponse(book_id=row[0],isbn=row[1],title=row[2],edition=row[3],author=row[4],page_length=row[5],
        publication_year=row[6],description=row[7],authors=row[8] or [],subjects=row[9] or [],isbn_10=row[10],
        isbn_13=row[11],cover_url=row[12],languages=row[13] or [],external_source_id=row[14],
        metadata_source=row[15],is_manual=row[16],available_copy_count=row[17])

def select_book(cursor, book_id):
    cursor.execute(f"SELECT {BOOK_COLUMNS} FROM books b LEFT JOIN physical_copy pc ON pc.book_id=b.book_id WHERE b.book_id=%s GROUP BY b.book_id",(book_id,))
    return cursor.fetchone()

@router.post("",status_code=status.HTTP_201_CREATED,response_model=BookResponse)
def create_book(book: BookCreate,_current_user: CurrentUser):
    isbn=compact_isbn(book.isbn); isbn10=isbn if isbn and len(isbn)==10 else None; isbn13=isbn if isbn and len(isbn)==13 else None
    authors=[book.author.strip()] if book.author and book.author.strip() else []
    subjects=list(dict.fromkeys(s.strip() for s in book.subjects if s.strip()))
    languages=[book.language.strip().lower()] if book.language and book.language.strip() else []
    try:
        with get_connection() as conn:
            with conn.cursor() as cursor:
                if isbn:
                    cursor.execute("SELECT book_id FROM books WHERE isbn=%s OR isbn_10=%s OR isbn_13=%s",(isbn,isbn10,isbn13))
                    existing=cursor.fetchone()
                    if existing: return book_response(select_book(cursor,existing[0]))
                cursor.execute("""INSERT INTO books(isbn,title,edition,author,authors,page_length,publication_year,description,subjects,isbn_10,isbn_13,languages,metadata_source,is_manual)
                    VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'MANUAL',TRUE) RETURNING book_id""",
                    (isbn,book.title.strip(),book.edition,book.author.strip() if book.author else None,authors,book.page_length,book.publication_year,book.description,subjects,isbn10,isbn13,languages))
                return book_response(select_book(cursor,cursor.fetchone()[0]))
    except UniqueViolation:
        raise HTTPException(status_code=409,detail="A book with that identifier already exists")

@router.get("",response_model=list[BookResponse])
def get_books(response: Response,search: str|None=Query(None,max_length=500),limit:int=Query(20,ge=1,le=100),offset:int=Query(0,ge=0),selection_seed:str|None=Query(None,max_length=100)):
    term=normalize_search(search)
    with get_connection() as conn:
        with conn.cursor() as cursor:
            if term:
                # Reuse the same bounded, Unicode-aware keyword matcher as Discovery.
                # This exact scan is appropriate for the existing ~2.6k catalogue.
                cursor.execute('SELECT book_id,title,authors,author,subjects,isbn_10,isbn_13,isbn FROM books')
                matches=[]
                for bid,title,authors,author,subjects,isbn10,isbn13,isbn in cursor.fetchall():
                    score,flags=rank_catalogue(term,title,authors or ([author] if author else []),subjects,(isbn10,isbn13,isbn),require_all=True)
                    if score is not None: matches.append((bid,match_priority(flags),score,title.lower()))
                matches.sort(key=lambda r:(-r[1],-r[2],r[3],r[0]))
                response.headers['X-Total-Count']=str(len(matches))
                ids=[r[0] for r in matches[offset:offset+limit]]
                if not ids: return []
                cursor.execute(f'SELECT {BOOK_COLUMNS} FROM books b LEFT JOIN physical_copy pc ON pc.book_id=b.book_id WHERE b.book_id=ANY(%s) GROUP BY b.book_id',(ids,))
                by_id={r[0]:r for r in cursor.fetchall()}
                rows=[by_id[bid] for bid in ids]
            else:
                where="""WHERE COALESCE(NULLIF(trim(b.author),''),NULLIF(array_to_string(b.authors,' '),'')) IS NOT NULL
                    AND (cardinality(b.subjects)>0 OR NULLIF(trim(b.description),'') IS NOT NULL)""" if selection_seed else ''
                order='md5(%s || b.book_id::text),b.book_id' if selection_seed else 'b.title,b.book_id'
                cursor.execute(f'SELECT COUNT(*) FROM books b {where}')
                response.headers['X-Total-Count']=str(cursor.fetchone()[0])
                cursor.execute(f'SELECT {BOOK_COLUMNS} FROM books b LEFT JOIN physical_copy pc ON pc.book_id=b.book_id {where} GROUP BY b.book_id ORDER BY {order} LIMIT %s OFFSET %s',
                    ((selection_seed,limit,offset) if selection_seed else (limit,offset)))
                rows=cursor.fetchall()
    return [book_response(row) for row in rows]


@router.get('/available',response_model=AvailableCopyPage)
def browse_available(current_user:CurrentUser,sort:Literal['nearest','fee']='nearest',free_only:bool=False,
                     max_distance_km:float|None=Query(None,gt=0),max_fee:Decimal|None=Query(None,ge=0),
                     limit:int=Query(20,ge=1,le=50),offset:int=Query(0,ge=0)):
    with get_connection() as conn,conn.cursor() as cursor:
        cursor.execute('SELECT latitude,longitude FROM users WHERE user_id=%s',(current_user.user_id,))
        location=cursor.fetchone()
        has_location=bool(location and None not in location)
        cursor.execute('''SELECT pc.copy_id,pc.owner_user_id,pc.book_id,pc.fee,pc.condition,pc.available,
            pc.lending_days,pc.status,pc.pickup_locality,u.latitude,u.longitude,b.title,b.author,b.authors,b.cover_url
            FROM physical_copy pc JOIN users u ON u.user_id=pc.owner_user_id JOIN books b USING(book_id)
            WHERE pc.status='AVAILABLE' AND pc.available=TRUE AND pc.owner_user_id<>%s
            AND (%s=FALSE OR pc.fee=0) AND (%s::numeric IS NULL OR pc.fee<=%s)''',
            (current_user.user_id,free_only,max_fee,max_fee))
        rows=cursor.fetchall()
    items=[]
    for row in rows:
        distance=calculate_distance_km(*location,row[9],row[10]) if has_location and row[9] is not None and row[10] is not None else None
        if max_distance_km is not None and (distance is None or distance>max_distance_km): continue
        item=AvailableCatalogueCopy(copy_id=row[0],owner_user_id=row[1],book_id=row[2],fee=row[3],condition=row[4],
            available=row[5],lending_days=row[6],status=row[7],pickup_locality=row[8],distance_km=round(distance,2) if distance is not None else None,
            title=row[11],author=row[12],authors=row[13] or [],cover_url=row[14])
        items.append((item,distance))
    items.sort(key=lambda pair: ((pair[1] is None,pair[1] if pair[1] is not None else 0,pair[0].fee,pair[0].copy_id)
        if sort=='nearest' and has_location else (pair[0].fee,pair[1] is None,pair[1] or 0,pair[0].copy_id)))
    return AvailableCopyPage(items=[pair[0] for pair in items[offset:offset+limit]],has_more=len(items)>offset+limit,
        next_offset=offset+limit if len(items)>offset+limit else None,has_location=has_location)

@router.get("/{book_id}/copies",response_model=list[NearbyPhysicalCopyResponse])
def get_available_copies(book_id:int,current_user:CurrentUser,max_distance_km:float|None=Query(None,gt=0),max_fee:Decimal|None=Query(None,ge=0)):
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT latitude,longitude FROM users WHERE user_id=%s",(current_user.user_id,)); borrower=cursor.fetchone()
            if borrower is None: raise HTTPException(status_code=404,detail="Borrower not found")
            if borrower[0] is None or borrower[1] is None: raise HTTPException(status_code=400,detail="Borrower location is not available")
            cursor.execute("""SELECT pc.copy_id,pc.owner_user_id,pc.book_id,pc.fee,pc.condition,pc.available,pc.lending_days,pc.status,pc.pickup_locality,u.latitude,u.longitude
                FROM physical_copy pc JOIN users u ON u.user_id=pc.owner_user_id WHERE pc.book_id=%s AND pc.status='AVAILABLE' AND pc.available=TRUE AND pc.owner_user_id<>%s AND u.latitude IS NOT NULL AND u.longitude IS NOT NULL""",(book_id,current_user.user_id)); rows=cursor.fetchall()
    copies=[]
    for row in rows:
        distance=round(calculate_distance_km(borrower[0],borrower[1],row[9],row[10]),2)
        if (max_distance_km is None or distance<=max_distance_km) and (max_fee is None or row[3]<=max_fee):
            copies.append(dict(copy_id=row[0],owner_user_id=row[1],book_id=row[2],fee=row[3],condition=row[4],available=row[5],lending_days=row[6],status=row[7],pickup_locality=row[8],distance_km=distance))
    return sorted(copies,key=lambda item:item["distance_km"])

@router.get("/{book_id}",response_model=BookResponse)
def get_book(book_id:int):
    with get_connection() as conn:
        with conn.cursor() as cursor: row=select_book(cursor,book_id)
    if row is None: raise HTTPException(status_code=404,detail="Book not found")
    return book_response(row)
