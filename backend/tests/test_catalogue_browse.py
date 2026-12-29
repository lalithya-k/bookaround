from datetime import date, timedelta

import pytest

from app.database import get_connection
from app.discovery.retrieval import HybridRetrievalService
from app.utils.search import search_key
from tests.test_p2p import register_and_login


def seed_titles():
    titles=['Homo sapiens','Homo: sapiens','A Thousand Splendid Suns','The Alchemist',
            'C++','C','C#','100% Focus','1000 Focus','मानव इतिहास','Café','One Two Three']
    ids={}
    with get_connection() as conn,conn.cursor() as cursor:
        for i,title in enumerate(titles):
            cursor.execute('''INSERT INTO books(title,author,authors,subjects,isbn_13)
                VALUES(%s,'Test Author',ARRAY['Test Author'],ARRAY['Fiction'],%s) RETURNING book_id''',
                (title,'9780306406157' if i==0 else None))
            ids[title]=cursor.fetchone()[0]
    return ids


@pytest.mark.parametrize('left,right',[
    ('1000 splendid suns','a thousand splendid suns'),('1,000','one thousand'),
    ('twenty-one','21'),('one hundred and one','101'),('two thousand','2000'),
    ('Homo: sapiens','Homo—sapiens'),('मानव।इतिहास','मानव इतिहास'),
])
def test_generic_matching_keys(left,right):
    assert search_key(left)==search_key(right)
    assert search_key('One Two Three')!='6'
    assert search_key('C++')!=search_key('C#')!=search_key('C')


def test_shared_search_relevance_punctuation_numbers_typos_and_pagination(client):
    ids=seed_titles()
    pairs=[('Homo sapiens.', 'Homo sapiens'),('  HOMO   sapiens  ','Homo sapiens'),
           ('Homo—sapiens','Homo sapiens'),('1000 splendid suns','A Thousand Splendid Suns'),
           ('1,000 splendid suns','A Thousand Splendid Suns'),('alchemis','The Alchemist'),
           ('alchmeist','The Alchemist'),('Homo sapines','Homo sapiens'),
           ('978-0-306-40615-7.','Homo sapiens'),('मानव इतिहास।','मानव इतिहास'),
           ('Cafe\u0301','Café'),('C++','C++'),('C#','C#'),('100% Focus','100% Focus')]
    for query,title in pairs:
        response=client.get('/books',params={'search':query})
        assert response.status_code==200
        assert response.json()[0]['book_id']==ids[title],(query,response.json())
        ranked=HybridRetrievalService().search(query,mode='keyword')['results']
        assert ranked[0]['book_id']==ids[title],(query,ranked)
    a=client.get('/books',params={'search':'Homo sapiens'}).json()
    b=client.get('/books',params={'search':'Homo sapiens.'}).json()
    assert a==b
    for query in ['C++','C#','100% Focus']:
        assert [b['title'] for b in client.get('/books',params={'search':query}).json()]==[query]
    assert client.get('/books',params={'search':'_'}).json()==[]
    assert client.get('/books',params={'search':'%'}).headers['x-total-count']=='1'
    assert client.get('/books',params={'search':'zzzzzzzz no-such-title'}).json()==[]
    full=client.get('/books',params={'search':'Test Author'}).json()
    pages=[client.get('/books',params={'search':'Test Author','limit':3,'offset':i}).json() for i in range(0,len(full),3)]
    assert [b['book_id'] for page in pages for b in page]==[b['book_id'] for b in full]


def test_partial_numeric_discovery_lookups_do_not_need_ai(client):
    from app.discovery.conversation import ConversationalDiscoveryService
    from app.schemas.conversation import ConversationRequest
    from tests.test_conversation import FakeChat,user
    ids=seed_titles();chat=FakeChat([])
    for query,title in [('alchemis','The Alchemist'),('1000 splendid suns','A Thousand Splendid Suns')]:
        result=ConversationalDiscoveryService(chat,HybridRetrievalService()).discover(ConversationRequest(message=query),user())
        assert result['recommendations'][0]['book']['book_id']==ids[title]
    assert not chat.calls


def test_stable_seeded_catalogue_selection_and_metadata(client):
    seed_titles()
    with get_connection() as conn,conn.cursor() as cursor:
        cursor.execute("INSERT INTO books(title) VALUES('Missing metadata')")
    first=client.get('/books',params={'selection_seed':'day-reader-session','limit':5}).json()
    assert first==client.get('/books',params={'selection_seed':'day-reader-session','limit':5}).json()
    other=client.get('/books',params={'selection_seed':'another-session','limit':5}).json()
    assert [b['book_id'] for b in first]!=[b['book_id'] for b in other]
    assert all(b['author'] and b['subjects'] for b in first)
    assert client.get('/books',params={'selection_seed':'x','search':'Missing metadata'}).json()[0]['title']=='Missing metadata'


def test_browse_copies_ownership_states_fees_distance_location_and_borrow(client):
    reader,headers=register_and_login(client,'browse_reader','browse-reader@example.com',12.97,77.59)
    near,near_headers=register_and_login(client,'browse_near','browse-near@example.com',12.98,77.59)
    far,far_headers=register_and_login(client,'browse_far','browse-far@example.com',19.07,72.87)
    _,unknown_headers=register_and_login(client,'browse_unknown','browse-unknown@example.com',None,None)
    book=client.post('/books',headers=headers,json={'title':'Browse fixture','author':'A Reader'}).json()
    def copy(owner,fee):
        response=client.post('/copies',headers=owner,json={'book_id':book['book_id'],'fee':fee,'condition':'GOOD',
            'pickup_locality':'Public Library','pickup_details':'Private exact meeting instructions','lending_days':14})
        assert response.status_code==201
        return response.json()['copy_id']
    own=copy(headers,0);near_paid=copy(near_headers,50);near_free=copy(near_headers,0)
    far_cheap=copy(far_headers,10);unknown_free=copy(unknown_headers,0)
    hidden=[]
    for state in ['RESERVED','BORROWED','UNLISTED']:
        cid=copy(near_headers,0);hidden.append(cid)
        with get_connection() as conn,conn.cursor() as cursor:
            if state=='BORROWED':cursor.execute("UPDATE physical_copy SET status='RESERVED',available=FALSE WHERE copy_id=%s",(cid,))
            cursor.execute('UPDATE physical_copy SET status=%s,available=FALSE WHERE copy_id=%s',(state,cid))
    assert client.get('/books/available').status_code==401
    page=client.get('/books/available',headers=headers).json()
    assert page['has_location'] and len(page['items'])==4
    assert [c['copy_id'] for c in page['items']][:2]==[near_free,near_paid]
    assert {c['copy_id'] for c in page['items']}.isdisjoint([own,*hidden])
    assert all(c['status']=='AVAILABLE' and c['available'] for c in page['items'])
    assert not any(key in c for c in page['items'] for key in ['latitude','longitude','pickup_details','email'])
    assert page['items'][-1]['distance_km'] is None
    fees=client.get('/books/available?sort=fee',headers=headers).json()['items']
    assert [float(c['fee']) for c in fees]==[0,0,10,50]
    free=client.get('/books/available?free_only=true',headers=headers).json()['items']
    assert {c['copy_id'] for c in free}=={near_free,unknown_free}
    nearby=client.get('/books/available?max_distance_km=5',headers=headers).json()['items']
    assert {c['copy_id'] for c in nearby}=={near_free,near_paid}
    assert {c['copy_id'] for c in client.get('/books/available?max_fee=10',headers=headers).json()['items']}=={near_free,far_cheap,unknown_free}
    assert len(client.get('/books/available?limit=2&offset=2',headers=headers).json()['items'])==2
    no_location=client.get('/books/available',headers=unknown_headers).json()
    assert not no_location['has_location'] and all(c['distance_km'] is None for c in no_location['items'])
    assert client.get('/books/available?max_distance_km=5',headers=unknown_headers).json()['items']==[]
    assert own not in {c['copy_id'] for c in client.get(f"/books/{book['book_id']}/copies",headers=headers).json()}
    response=client.post('/borrows',headers=headers,json={'copy_id':near_free,'start_date':date.today().isoformat(),
        'end_date':(date.today()+timedelta(days=3)).isoformat()})
    assert response.status_code==201
    # Moving the reader changes nearest sorting without changing any copy metadata.
    assert client.put('/users/me/location',headers=headers,json={'name':'Mumbai','latitude':19.07,'longitude':72.87}).status_code==200
    assert client.get('/books/available',headers=headers).json()['items'][0]['copy_id']==far_cheap
