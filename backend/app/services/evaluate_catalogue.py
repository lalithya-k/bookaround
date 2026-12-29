"""Read-only real catalogue audit; optional browser journey in a disposable DB.

No embeddings, AI calls or application records are changed. Geocoding is synthetic
only in the explicitly isolated browser fixture.
"""
import json
import os
import sys
from pathlib import Path
import socket
import subprocess
import threading
from time import monotonic, perf_counter, sleep
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi.testclient import TestClient
from fastapi.middleware.cors import CORSMiddleware
from psycopg import sql
import uvicorn

from app.database import get_connection
from app.discovery.retrieval import HybridRetrievalService
from app.migrations import run_migrations
from app.security import create_access_token
from app.utils.search import escape_like, normalize_search

QUERIES=['Homo sapiens','Homo sapiens.','Homo:sapiens','1000 splendid suns','A Thousand Splendid Suns','alchemis','alchmeist','978-0-306-40615-7.','मानव इतिहास']


def audit():
    from app.main import app
    report=[]
    with get_connection() as conn,conn.cursor() as cursor:
        cursor.execute('SELECT count(*) FROM books'); count=cursor.fetchone()[0]
        cursor.execute("SELECT book_id,title,author FROM books WHERE title ILIKE ANY(%s) ORDER BY book_id",(['%homo%','%sapiens%','%splendid%','%alchem%'],))
        coverage=cursor.fetchall()
    with TestClient(app) as client:
        for query in QUERIES:
            with get_connection() as conn,conn.cursor() as cursor:
                cursor.execute("SELECT count(*) FROM books WHERE lower(title) LIKE %s",('%'+escape_like(normalize_search(query))+'%',))
                legacy=cursor.fetchone()[0]
            started=perf_counter();response=client.get('/books',params={'search':query,'limit':5})
            assert response.status_code==200,response.text
            elapsed=round((perf_counter()-started)*1000,2)
            ranked=HybridRetrievalService().search(query,mode='keyword',limit=5)
            report.append({'query':query,'legacy_title_substring_count':legacy,'total_matches':int(response.headers['x-total-count']),
                'catalogue_ms':elapsed,'catalogue':[{'book_id':b['book_id'],'title':b['title']} for b in response.json()],
                'discovery_keyword':[{'book_id':b['book_id'],'title':b['title']} for b in ranked['results']]})
    assert report[0]['catalogue']==report[1]['catalogue']
    output=Path(__file__).resolve().parents[3]/'logs'/'catalogue-search-evaluation.json'
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps({'catalogue_count':count,'coverage':coverage,'queries':report},ensure_ascii=False,indent=2),encoding='utf-8')
    for case in report:print(json.dumps(case,ensure_ascii=False),flush=True)
    print('Read-only catalogue audit:',output)


def browser():
    original=os.environ['DB_NAME'];temporary='bookaround_test_catalogue_'+uuid4().hex[:12]
    app_url=os.getenv('BOOKAROUND_APP_URL','http://127.0.0.1:4173');parsed=urlsplit(app_url)
    if parsed.hostname not in {'127.0.0.1','localhost'}:raise RuntimeError('Local-only browser evaluator')
    with get_connection(autocommit=True) as conn,conn.cursor() as cursor:
        cursor.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(temporary)))
    server=thread=None
    try:
        os.environ['DB_NAME']=temporary;run_migrations()
        with get_connection() as conn,conn.cursor() as cursor:
            ids=[]
            for username,lat,lon in [('catalogue_reader',12.97,77.59),('catalogue_near',12.98,77.59),('catalogue_far',19.07,72.87)]:
                cursor.execute('INSERT INTO users(username,name,latitude,longitude,location_name) VALUES(%s,%s,%s,%s,%s) RETURNING user_id',
                    (username,username,lat,lon,'Saved area'))
                ids.append(cursor.fetchone()[0])
            books={}
            for title in ['Homo sapiens','A Thousand Splendid Suns','The Alchemist',*[f'Catalogue Variety {n}' for n in range(28)]]:
                cursor.execute("INSERT INTO books(title,author,authors,subjects,description) VALUES(%s,'Synthetic Author',ARRAY['Synthetic Author'],ARRAY['Fiction'],'Synthetic catalogue description') RETURNING book_id",(title,))
                books[title]=cursor.fetchone()[0]
            copies={}
            if '--usability-browser' in sys.argv:
                cursor.execute('UPDATE books SET page_length=240 WHERE book_id=%s',(books['Homo sapiens'],))
            for name,owner,title,fee in [('own',ids[0],'Homo sapiens',0),('near_paid',ids[1],'Homo sapiens',50),
                ('near_free',ids[1],'A Thousand Splendid Suns',0),('far_cheap',ids[2],'The Alchemist',10),
                ('unlisted',ids[1],'The Alchemist',0)]:
                cursor.execute("INSERT INTO physical_copy(owner_user_id,book_id,fee,condition,lending_days,pickup_locality,pickup_details) VALUES(%s,%s,%s,'GOOD',14,'Public Library','Private exact fixture instructions') RETURNING copy_id",(owner,books[title],fee))
                copies[name]=cursor.fetchone()[0]
            cursor.execute("UPDATE physical_copy SET status='UNLISTED',available=FALSE WHERE copy_id=%s",(copies['unlisted'],))
        from app.services.geoapify import GeoapifyService
        async def reverse(self,lat,lon):return {'name':'Automatic area','latitude':lat,'longitude':lon}
        async def autocomplete(self,query):return [{'name':'Mumbai, Maharashtra, India','latitude':19.07,'longitude':72.87}]
        GeoapifyService.reverse=reverse;GeoapifyService.autocomplete=autocomplete
        from app.main import app
        app.add_middleware(CORSMiddleware,allow_origins=[app_url],allow_methods=['*'],allow_headers=['*'])
        with socket.socket() as reserved:reserved.bind(('127.0.0.1',0));port=reserved.getsockname()[1]
        server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=port,log_level='error',access_log=False))
        thread=threading.Thread(target=server.run,daemon=True);thread.start();deadline=monotonic()+15
        while not server.started and thread.is_alive() and monotonic()<deadline:sleep(.1)
        if not server.started:raise RuntimeError('Disposable API did not start')
        fixture={'api_url':f'http://127.0.0.1:{port}','reader':ids[0],'token':create_access_token(ids[0]),'other_token':create_access_token(ids[1]),'copies':copies,'books':books}
        script='final-usability-ui-smoke.mjs' if '--usability-browser' in sys.argv else 'catalogue-ui-smoke.mjs'
        result=subprocess.run(['node','scripts/'+script],cwd=Path(__file__).resolve().parents[3]/'frontend',
            env={**os.environ,'BOOKAROUND_CATALOGUE_FIXTURE':json.dumps(fixture)},check=False)
        if result.returncode:raise RuntimeError('Catalogue browser journey failed')
        print('Catalogue browser/API/PostgreSQL: PASS; fixture database removed on exit.')
    finally:
        if server:server.should_exit=True
        if thread:thread.join(timeout=10)
        os.environ['DB_NAME']=original
        with get_connection(autocommit=True) as conn,conn.cursor() as cursor:
            cursor.execute('SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname=%s AND pid<>pg_backend_pid()',(temporary,))
            cursor.execute(sql.SQL('DROP DATABASE {}').format(sql.Identifier(temporary)))


if __name__=='__main__':
    import sys
    sys.stdout.reconfigure(encoding='utf-8')
    browser() if '--browser' in sys.argv or '--usability-browser' in sys.argv else audit()
