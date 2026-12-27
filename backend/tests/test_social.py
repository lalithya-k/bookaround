from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest

from app.database import get_connection
from tests.test_bookshelf import seed_book
from tests.test_p2p import register_and_login


def people(client):
    a,ah=register_and_login(client,'social_alice','alice-social@example.com',12.9716,77.5946)
    b,bh=register_and_login(client,'social_bob','bob-social@example.com',12.9816,77.6046)
    return a,ah,b,bh


def shelf(client,headers,bid,status='WANT_TO_READ',public=False):
    response=client.put(f'/bookshelf/{bid}',headers=headers,json={'reading_status':status,'is_public':public})
    assert response.status_code==200,response.text
    return response.json()


def review(client,headers,bid,**body):
    return client.put(f'/community/books/{bid}/review',headers=headers,json={'rating':4,**body})


def sharing(client,headers,enabled=True):
    response=client.put('/community/me',headers=headers,json={'bio':'I enjoy thoughtful books.','share_activity':enabled})
    assert response.status_code==200,response.text


def feed(client,headers,scope='everyone',**params):
    response=client.get('/community/feed',headers=headers,params={'scope':scope,**params})
    assert response.status_code==200,response.text
    return response.json()


def test_profiles_follow_counts_public_projection_and_auth(client):
    a,ah,b,bh=people(client);bid=seed_book();private=seed_book('Private title')
    shelf(client,ah,bid,'CURRENTLY_READING');shelf(client,ah,private,'READ')
    assert client.get('/community/readers/social_alice').status_code==401
    assert client.get('/community/readers/social_alice',headers=bh).json()['stats']['total_books']==0
    assert client.patch(f'/bookshelf/{bid}/visibility',headers=bh,json={'is_public':True}).status_code==404
    assert client.patch(f'/bookshelf/{bid}/visibility',headers=ah,json={'is_public':True}).status_code==200
    # Existing clients omitting the new field cannot accidentally unpublish it.
    assert client.put(f'/bookshelf/{bid}',headers=ah,json={'reading_status':'CURRENTLY_READING','progress_pages':73}).json()['is_public']
    result=client.get('/community/readers/social_alice',headers=bh).json()
    assert set(result)=={'username','bio','stats','follower_count','following_count','is_following','is_self'}
    assert result['stats']=={'total_books':1,'want_to_read':0,'currently_reading':1,'read':0}
    books=client.get('/community/readers/social_alice/books',headers=bh).json()['items']
    assert len(books)==1 and set(books[0])=={'book_id','title','authors','cover_url','reading_status'}
    assert client.get('/bookshelf/stats',headers=ah).json()['total_books']==2
    assert client.put('/community/readers/social_alice/follow',headers=ah).status_code==422
    for _ in range(2):assert client.put('/community/readers/social_alice/follow',headers=bh).status_code==204
    assert client.get('/community/readers/social_alice',headers=bh).json()['follower_count']==1
    assert client.get('/community/readers/social_bob',headers=ah).json()['following_count']==1
    connections=client.get('/community/readers/social_alice/connections',headers=ah).json()
    assert connections['items'][0]['username']=='social_bob'
    assert client.get('/community/readers/social_alice/connections?kind=invalid',headers=ah).status_code==422
    assert client.get('/community/readers/missing_reader',headers=ah).status_code==404
    for _ in range(2):assert client.delete('/community/readers/social_alice/follow',headers=bh).status_code==204
    assert client.get('/community/readers/social_alice',headers=bh).json()['follower_count']==0
    assert client.put('/community/me',headers=ah,json={'bio':'x'*501}).status_code==422
    assert client.put('/community/me',headers=ah,json={'bio':'bio','user_id':b['user_id']}).status_code==422
    assert client.get('/community/me',headers=ah).json()=={'bio':'','share_activity':False}


def test_review_rating_validation_ownership_edit_delete_and_aggregate(client):
    a,ah,b,bh=people(client);bid=seed_book()
    for rating in [0,6,True,3.5,'5']:
        assert review(client,ah,bid,rating=rating).status_code==422
    assert review(client,{},bid).status_code==401
    assert review(client,ah,bid,text='x'*2001).status_code==422
    assert review(client,ah,bid,user_id=b['user_id']).status_code==422
    assert review(client,ah,999999).status_code==404
    first=review(client,ah,bid,text='My own interpretation.',is_public=True).json()
    assert review(client,ah,bid).status_code==409 # no duplicate second review
    private=review(client,bh,bid,rating=1).json()
    listing=client.get(f'/community/books/{bid}/reviews',headers=bh).json()
    assert listing['rating_count']==1 and listing['average_rating']==4
    assert client.get(f'/community/books/{bid}/my-review',headers=bh).json()['review_id']==private['review_id']
    edited=review(client,ah,bid,rating=5,text='Changed my view.',is_public=True,expected_updated_at=first['updated_at'])
    assert edited.status_code==200
    assert review(client,ah,bid,expected_updated_at=first['updated_at']).status_code==409
    shelf(client,ah,bid);assert client.delete(f'/bookshelf/{bid}',headers=ah).status_code==204
    assert client.get(f'/community/books/{bid}/my-review',headers=ah).json()['rating']==5
    assert client.delete(f'/community/books/{bid}/review',headers=bh).status_code==204
    assert client.get(f'/community/books/{bid}/my-review',headers=ah).json()['review_id']==first['review_id']
    assert client.delete(f'/community/books/{bid}/review',headers=ah).status_code==204
    assert review(client,ah,bid,expected_updated_at=edited.json()['updated_at']).status_code==409 # no stale resurrection
    assert client.get(f'/community/books/{bid}/reviews',headers=ah).json()['rating_count']==0
    assert client.get('/books',params={'limit':1}).status_code==200 # catalogue contract remains intact


def test_review_likes_comments_idempotency_and_private_access(client):
    a,ah,b,bh=people(client);bid=seed_book();saved=review(client,ah,bid,is_public=True).json();rid=saved['review_id'];base=f'/community/reviews/{rid}'
    for _ in range(2):assert client.put(base+'/like',headers=bh).status_code==204
    listing=client.get(f'/community/books/{bid}/reviews',headers=bh).json()['items'][0]
    assert listing['liked'] and listing['like_count']==1
    body={'text':'A thoughtful interpretation.','request_id':str(uuid4())}
    one=client.post(base+'/comments',headers=bh,json=body)
    assert one.status_code==200
    assert client.post(base+'/comments',headers=bh,json=body).json()==one.json()
    assert client.post(base+'/comments',headers=bh,json={**body,'text':'Different text'}).status_code==409
    assert client.post(base+'/comments',headers=bh,json={'text':' A thoughtful   interpretation. '}).status_code==409
    for invalid in ['', '   ', 'x'*1001]:assert client.post(base+'/comments',headers=bh,json={'text':invalid}).status_code==422
    comment=client.get(base+'/comments',headers=ah).json()['items'][0]
    # 4,000 UTF-8 bytes must not be indexed as an oversized literal B-tree key.
    multilingual=''.join(chr(0x10000+(index*7919)%0xefffd) for index in range(1000))
    assert client.post(base+'/comments',headers=bh,json={'text':multilingual}).status_code==200
    assert client.post(base+'/comments',headers=bh,json={'text':multilingual}).status_code==409
    assert comment['is_owner'] is False
    assert client.delete(base+f"/comments/{comment['comment_id']}",headers=ah).status_code==404
    assert review(client,ah,bid,is_public=False,expected_updated_at=saved['updated_at']).status_code==200
    assert client.put(base+'/like',headers=bh).status_code==404
    assert client.get(base+'/comments',headers=bh).status_code==404
    assert client.post(base+'/comments',headers=bh,json={'text':'private parent'}).status_code==404
    assert client.delete(base+f"/comments/{comment['comment_id']}",headers=bh).status_code==204
    shelf(client,ah,bid,'READ')
    with get_connection() as conn,conn.cursor() as cursor:
        cursor.execute('UPDATE user_book SET rating=4 WHERE user_id=%s AND book_id=%s',(a['user_id'],bid))
    assert client.delete(f'/community/books/{bid}/review',headers=ah).status_code==204
    with get_connection() as conn,conn.cursor() as cursor:
        cursor.execute('SELECT count(*) FROM review_like WHERE review_id=%s',(rid,));assert cursor.fetchone()[0]==0
        cursor.execute('SELECT rating FROM user_book WHERE user_id=%s AND book_id=%s',(a['user_id'],bid));assert cursor.fetchone()[0] is None


def test_feed_opt_in_withdrawal_no_backfill_and_current_visibility(client):
    a,ah,b,bh=people(client);bid=seed_book();other=seed_book('Other book')
    shelf(client,ah,bid,'WANT_TO_READ',True)
    assert feed(client,bh)['items']==[] # sharing off even for public entry
    sharing(client,ah)
    assert feed(client,bh)['items']==[] # no retroactive publication
    shelf(client,ah,bid,'CURRENTLY_READING',True)
    assert len(feed(client,bh)['items'])==1
    assert feed(client,bh,'following')['items']==[]
    client.put('/community/readers/social_alice/follow',headers=bh)
    assert len(feed(client,bh,'following')['items'])==1
    shelf(client,ah,bid,'CURRENTLY_READING',True)
    client.put(f'/bookshelf/{bid}',headers=ah,json={'reading_status':'CURRENTLY_READING','progress_pages':20})
    assert len(feed(client,bh)['items'])==1 # no repeated/progress-only activities
    shelf(client,ah,bid,'READ',True)
    assert feed(client,bh)['items'][0]['kind']=='BOOK_COMPLETED'
    client.patch(f'/bookshelf/{bid}/visibility',headers=ah,json={'is_public':False})
    assert feed(client,bh)['items']==[]
    client.patch(f'/bookshelf/{bid}/visibility',headers=ah,json={'is_public':True})
    assert feed(client,bh)['items']==[] # old private history stays withdrawn
    shelf(client,ah,other,'READ',True)
    assert len(feed(client,bh)['items'])==1
    sharing(client,ah,False);assert feed(client,bh)['items']==[]
    sharing(client,ah,True);assert feed(client,bh)['items']==[]
    mine=review(client,ah,bid,is_public=False).json()
    assert feed(client,bh)['items']==[]
    public=review(client,ah,bid,is_public=True,expected_updated_at=mine['updated_at']).json()
    assert len(feed(client,bh)['items'])==1
    assert feed(client,bh)['items'][0]['review']['rating']==4
    assert review(client,ah,bid,is_public=True,text='Edited review.',expected_updated_at=public['updated_at']).status_code==200
    assert len(feed(client,bh)['items'])==1
    client.delete(f'/bookshelf/{bid}',headers=ah)
    assert len(feed(client,bh)['items'])==1 # independent review is still public
    client.delete(f'/community/books/{bid}/review',headers=ah)
    assert feed(client,bh)['items']==[]
    assert client.get('/community/feed?scope=private',headers=bh).status_code==422


def test_recommendations_use_only_candidates_public_books_and_pagination(client):
    a,ah,b,bh=people(client);c,ch=register_and_login(client,'social_carol','carol-social@example.com',13,78)
    bid=seed_book('A shared book');other=seed_book('Same subject');hidden=seed_book('Never expose this')
    with get_connection() as conn,conn.cursor() as cursor:
        cursor.execute("UPDATE books SET subjects=ARRAY['Ecology'] WHERE book_id=ANY(%s)",([bid,other],))
    shelf(client,ah,bid);shelf(client,bh,bid,public=True);shelf(client,bh,other,public=True);shelf(client,ch,bid);shelf(client,ch,hidden)
    matches=client.get('/community/recommendations',headers=ah).json()
    assert [item['username'] for item in matches]==['social_bob']
    assert matches[0]['shared_books']==1 and matches[0]['shared_interests']==1
    client.put('/community/readers/social_bob/follow',headers=ah)
    assert client.get('/community/recommendations',headers=ah).json()==[]
    first=client.get('/community/readers/social_bob/books?limit=1',headers=ah).json()
    assert first['has_more']
    second=client.get(f"/community/readers/social_bob/books?limit=1&before_id={first['next_cursor']}",headers=ah).json()
    assert not second['has_more'] and first['items'][0]['book_id']!=second['items'][0]['book_id']
    sharing(client,bh)
    for status in ['CURRENTLY_READING','READ','WANT_TO_READ','CURRENTLY_READING']:
        shelf(client,bh,bid,status,True)
    first=feed(client,ah,limit=2);second=feed(client,ah,limit=2,before_id=first['next_cursor'])
    assert first['has_more'] and not second['has_more']
    assert len({item['activity_id'] for item in first['items']+second['items']})==4
    assert client.get('/community/readers?q=bob',headers=ah).json()['items'][0]['username']=='social_bob'
    assert client.get('/community/feed?limit=1000',headers=ah).status_code==422


@pytest.mark.parametrize('is_public',[False,True])
def test_return_completion_respects_shelf_and_activity_privacy(client,is_public):
    a,ah,b,bh=people(client);bid=seed_book();sharing(client,bh)
    shelf(client,bh,bid,'CURRENTLY_READING',is_public)
    with get_connection() as conn,conn.cursor() as cursor:
        cursor.execute("INSERT INTO physical_copy(owner_user_id,book_id,fee,condition,status,available) VALUES(%s,%s,0,'GOOD','BORROWED',FALSE) RETURNING copy_id",(a['user_id'],bid));copy=cursor.fetchone()[0]
        cursor.execute('''INSERT INTO borrow_transaction(copy_id,borrower_user_id,status,fee_charged,payment_status,requested_start_date,requested_end_date,start_date,due_date)
            VALUES(%s,%s,'RETURN_REQUESTED',0,'NOT_REQUIRED',CURRENT_DATE,CURRENT_DATE+1,CURRENT_DATE,CURRENT_DATE+1) RETURNING loan_id''',(copy,b['user_id']))
        loan=cursor.fetchone()[0]
    assert client.post(f'/borrows/{loan}/return',headers=ah).status_code==200
    assert client.get('/bookshelf',headers=bh).json()[0]['reading_status']=='READ'
    activities=feed(client,ah)['items']
    assert any(item['kind']=='BOOK_COMPLETED' for item in activities)==is_public


def test_concurrent_duplicate_follow_like_and_review(client):
    a,ah,b,bh=people(client);bid=seed_book()
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses=list(pool.map(lambda _:review(client,ah,bid,is_public=True),range(2)))
    assert sorted(response.status_code for response in responses)==[200,409]
    rid=next(response.json()['review_id'] for response in responses if response.status_code==200)
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert all(response.status_code==204 for response in pool.map(lambda _:client.put('/community/readers/social_alice/follow',headers=bh),range(2)))
        assert all(response.status_code==204 for response in pool.map(lambda _:client.put(f'/community/reviews/{rid}/like',headers=bh),range(2)))
        responses=list(pool.map(lambda _:client.post(f'/community/reviews/{rid}/comments',headers=bh,json={'text':'A shared reflection.'}),range(2)))
        assert sorted(response.status_code for response in responses)==[200,409]
    assert client.get(f'/community/books/{bid}/reviews',headers=bh).json()['items'][0]['like_count']==1
    assert client.get('/community/readers/social_alice',headers=bh).json()['follower_count']==1
