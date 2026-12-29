import json

from app.database import get_connection
from app.services.reading_memories import ReadingMemoryService
from tests.test_bookshelf import seed_book
from tests.test_memories import MemoryChat,candidate,seed_exchange,REFLECTION
from tests.test_p2p import register_and_login
from tests.test_social import people,sharing,shelf


def test_status_only_preserves_progress_dates_and_derived_percent(client):
    _,headers=register_and_login(client,'final_reader','final-reader@example.com',12.9,77.5)
    bid=seed_book('Known total',240);base=f'/bookshelf/{bid}'
    body={'reading_status':'CURRENTLY_READING','progress_pages':80,'started_on':'2026-12-01'}
    first=client.put(base,headers=headers,json=body).json()
    assert first['completion_percent']==33.33 and first['progress_percent'] is None
    saved=client.put(base,headers=headers,json={'reading_status':'CURRENTLY_READING'}).json()
    assert (saved['progress_pages'],saved['started_on'])==(80,'2026-12-01')
    assert client.put(base,headers=headers,json={'reading_status':'READ','progress_pages':80}).status_code==422
    completed=client.put(base,headers=headers,json={'reading_status':'READ','completed_on':'2026-12-20'}).json()
    assert completed['progress_pages']==240 and completed['completion_percent']==100
    assert completed['started_on']=='2026-12-01'
    assert client.put(base,headers=headers,json={'reading_status':'READ','completed_on':'2026-11-20'}).status_code==422
    assert client.put(base,headers=headers,json={'reading_status':'CURRENTLY_READING','progress_pages':241}).status_code==422
    cleared=client.put(base,headers=headers,json={'reading_status':'WANT_TO_READ'}).json()
    assert all(cleared[key] is None for key in ['progress_pages','progress_percent','started_on','completed_on'])
    precise=client.put(base,headers=headers,json={'reading_status':'CURRENTLY_READING','progress_percent':33.33}).json()
    preserved=client.put(base,headers=headers,json={'reading_status':'CURRENTLY_READING'}).json()
    assert precise['progress_percent']==preserved['progress_percent']==33.33
    assert client.get('/bookshelf/stats',headers=headers).json()['pages_read']==80


def test_missing_or_changed_page_total_keeps_existing_source(client):
    _,headers=register_and_login(client,'edition_reader','edition-reader@example.com',12.9,77.5)
    bid=seed_book('Unknown edition',None);base=f'/bookshelf/{bid}'
    saved=client.put(base,headers=headers,json={'reading_status':'CURRENTLY_READING','progress_pages':180}).json()
    assert saved['completion_percent'] is None and saved['progress_pages']==180
    again=client.put(base,headers=headers,json={'reading_status':'CURRENTLY_READING'}).json()
    assert again['progress_pages']==180
    with get_connection() as conn,conn.cursor() as cursor:
        cursor.execute('UPDATE books SET page_length=150 WHERE book_id=%s',(bid,))
    assert client.get('/bookshelf',headers=headers).json()[0]['completion_percent'] is None
    again=client.put(base,headers=headers,json={'reading_status':'CURRENTLY_READING'}).json()
    assert again['progress_pages']==180
    changed=client.put(base,headers=headers,json={'reading_status':'CURRENTLY_READING','progress_percent':60}).json()
    assert changed['progress_pages'] is None and changed['completion_percent']==60
    assert client.put(base,headers=headers,json={'reading_status':'CURRENTLY_READING','progress_pages':10,'progress_percent':10}).status_code==422


def test_everyone_excludes_self_profile_retains_public_activity_and_private_sources_stay_private(client):
    alice,ah,bob,bh=people(client);bid=seed_book('Public reading book');private=seed_book('Private reading book')
    sharing(client,ah);sharing(client,bh)
    shelf(client,ah,bid,'CURRENTLY_READING',True);shelf(client,bh,bid,'READ',True);shelf(client,ah,private,'READ',False)
    _,eid=seed_exchange(alice['user_id'],bid,REFLECTION)
    ReadingMemoryService(MemoryChat([candidate(eid)])).extract(alice['user_id'],bid)
    everyone=client.get('/community/feed?scope=everyone',headers=ah).json()
    assert {item['username'] for item in everyone['items']}=={'social_bob'}
    own=client.get('/community/readers/social_alice/activities',headers=ah).json()
    assert len(own['items'])==1 and own['items'][0]['username']=='social_alice'
    other=client.get('/community/readers/social_alice/activities',headers=bh).json()
    assert other['items']==own['items']
    assert client.get('/community/readers/social_alice/activities').status_code==401
    assert client.get('/community/readers/missing_reader/activities',headers=bh).status_code==404
    projection=json.dumps([everyone,own,other])
    assert REFLECTION not in projection and 'Private reading book' not in projection
    assert all(word not in projection for word in ['source_excerpt','assistant_message','progress_pages','progress_percent','started_on','email','latitude'])
    assert client.patch(f'/bookshelf/{bid}/visibility',headers=ah,json={'is_public':False}).status_code==200
    assert client.get('/community/readers/social_alice/activities',headers=bh).json()['items']==[]
