"""Opt-in real multi-reader browser/API journey against an isolated PostgreSQL DB.

Requires a production preview and local Chromium debugging endpoint. No AI calls,
application data mutations, public deployment, or token/audio artifact files.
"""
import json
import os
from pathlib import Path
import socket
import subprocess
import threading
from time import monotonic, sleep
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi.middleware.cors import CORSMiddleware
from psycopg import sql
import uvicorn

from app.database import get_connection
from app import migrations
from app.security import create_access_token, hash_password


def main():
    original=os.environ['DB_NAME'];temporary='bookaround_test_social_'+uuid4().hex[:12]
    app_url=os.getenv('BOOKAROUND_APP_URL','http://127.0.0.1:4173')
    parsed=urlsplit(app_url)
    if parsed.hostname not in {'localhost','127.0.0.1'}:
        raise RuntimeError('The isolated social browser evaluator is local-only')
    with get_connection(autocommit=True) as conn,conn.cursor() as cursor:
        cursor.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(temporary)))
    server=None;thread=None
    try:
        os.environ['DB_NAME']=temporary
        os.environ['JWT_SECRET_KEY']='bookaround-social-browser-temporary-secret'
        files=migrations.migration_files()
        get_files=migrations.migration_files
        try:
            migrations.migration_files=lambda:[path for path in files if path.name<'014_']
            migrations.run_migrations()
        finally:
            migrations.migration_files=get_files
        password=hash_password('synthetic-browser-password')
        with get_connection() as conn,conn.cursor() as cursor:
            ids={}
            for name in ['alice','bob','publisher']:
                username=f'social_{name}_eval'
                cursor.execute('''INSERT INTO users(username,name,email,password_hash,latitude,longitude)
                    VALUES(%s,%s,%s,%s,12.9,77.5) RETURNING user_id''',(username,'Synthetic '+name,username+'@example.com',password))
                ids[name]=cursor.fetchone()[0]
            cursor.execute("INSERT INTO books(title,author,authors,subjects,page_length) VALUES('Shared Reading Journey','Synthetic Author',ARRAY['Synthetic Author'],ARRAY['Nature'],240) RETURNING book_id")
            bid=cursor.fetchone()[0]
            cursor.execute("INSERT INTO books(title,author) VALUES('Secret Private Reading History','Synthetic Author') RETURNING book_id")
            hidden=cursor.fetchone()[0]
            for uid in [ids['alice'],ids['bob']]:
                cursor.execute("INSERT INTO user_book(user_id,book_id,reading_status) VALUES(%s,%s,'WANT_TO_READ')",(uid,bid))
            cursor.execute("INSERT INTO user_book(user_id,book_id,reading_status,rating) VALUES(%s,%s,'READ',3)",(ids['alice'],hidden))
        assert migrations.run_migrations()==['014_community_social.sql','015_comment_duplicate_key.sql','016_reading_retention.sql']
        assert migrations.run_migrations()==[]
        with get_connection() as conn,conn.cursor() as cursor:
            cursor.execute('SELECT rating,is_public FROM book_review WHERE user_id=%s AND book_id=%s',(ids['alice'],hidden))
            assert cursor.fetchone()==(3,False) # Old rating preserved, not silently published.
            cursor.execute('SELECT count(*) FROM user_book WHERE is_public');assert cursor.fetchone()[0]==0
            cursor.execute('UPDATE user_book SET is_public=TRUE WHERE user_id=%s',(ids['bob'],))
            cursor.execute('UPDATE users SET latitude=NULL,longitude=NULL WHERE user_id=%s',(ids['bob'],))
            cursor.execute('UPDATE users SET share_activity=TRUE WHERE user_id=%s',(ids['publisher'],))
            for index in range(22):
                cursor.execute("INSERT INTO books(title,author) VALUES(%s,'Synthetic feed fixture') RETURNING book_id",(f'Public Demo Activity {index+1}',))
                demo=cursor.fetchone()[0]
                cursor.execute("INSERT INTO user_book(user_id,book_id,reading_status,is_public) VALUES(%s,%s,'READ',TRUE)",(ids['publisher'],demo))
        with socket.socket() as reserved:
            reserved.bind(('127.0.0.1',0));port=reserved.getsockname()[1]
        from app.main import app
        # This development-only origin applies to the disposable server, not application config.
        app.add_middleware(CORSMiddleware,allow_origins=[f'{parsed.scheme}://{parsed.netloc}'],allow_methods=['*'],allow_headers=['*'])
        server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=port,log_level='error',access_log=False))
        thread=threading.Thread(target=server.run,daemon=True);thread.start()
        deadline=monotonic()+15
        while not server.started and thread.is_alive() and monotonic()<deadline:sleep(.1)
        if not server.started:raise RuntimeError('Disposable social API did not start')
        fixture={'book_id':bid,'api_url':f'http://127.0.0.1:{port}',
                 'alice':create_access_token(ids['alice']),'bob':create_access_token(ids['bob'])}
        env={**os.environ,'BOOKAROUND_SOCIAL_FIXTURE':json.dumps(fixture)}
        frontend=Path(__file__).resolve().parents[3]/'frontend'
        result=subprocess.run(['node','scripts/social-ui-smoke.mjs'],cwd=frontend,env=env,check=False)
        if result.returncode:raise RuntimeError('Social browser journey failed')
        if os.getenv('BOOKAROUND_SOCIAL_LEGACY_UI')=='1':
            for script in ['ui-smoke.mjs','location-ui-smoke.mjs']:
                result=subprocess.run(['node','scripts/'+script],cwd=frontend,env={**env,'BOOKAROUND_TEST_API_URL':fixture['api_url']},check=False)
                if result.returncode:raise RuntimeError('Legacy browser journey failed: '+script)
        print('Social live evaluation: PASS; legacy rating migrated privately; real multi-user API/DB; no AI/provider calls; disposable data removed on exit.')
    finally:
        if server:server.should_exit=True
        if thread:thread.join(timeout=10)
        os.environ['DB_NAME']=original
        with get_connection(autocommit=True) as conn,conn.cursor() as cursor:
            cursor.execute('SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname=%s AND pid<>pg_backend_pid()',(temporary,))
            cursor.execute(sql.SQL('DROP DATABASE {}').format(sql.Identifier(temporary)))


if __name__=='__main__':
    main()
