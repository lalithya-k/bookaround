"""Real local browser/API/DB retention journey; optional live Sarvam chat/extraction.

No application data or altered review timestamps. Run with an existing
production preview and media-enabled Chromium debugger; data is disposable.
Set BOOKAROUND_RETENTION_LIVE=1 for actual Sarvam chat/extraction. STT stays synthetic
here; evaluate_reading_voice independently checks real Bulbul/Saaras round trips.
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
from app.migrations import run_migrations
from app.security import create_access_token
from app.discovery.llm import StructuredCompletion
from app.schemas.companion import CompanionReply
from app.schemas.memory import ExtractedMemory, MemoryExtraction


class SyntheticCompanion:
    def __init__(self,**kwargs):pass

    def complete_structured(self,**kwargs):
        return StructuredCompletion(CompanionReply(reply='**A personal connection.**\n\n- That uncertainty seems to matter to you.\n- We can stay with your interpretation.\n\nWhat feeling stayed with you?\n\n<img src=x onerror=alert(1)>\n[unsafe](javascript:alert(1))',familiarity='uncertain'),1,1,2)


class SyntheticSelector:
    def __init__(self,**kwargs):pass

    def complete_structured(self,**kwargs):
        sleep(2)  # Keep extraction pending long enough to exercise navigation-time polling.
        data=json.loads(kwargs['messages'][1]['content'])
        source=data['exchanges'][-1]
        return StructuredCompletion(MemoryExtraction(memories=[ExtractedMemory(source_exchange_id=source['exchange_id'],
            category='PERSONAL_REFLECTION',excerpt=source['reader'])]),1,1,2)


def main():
    original=os.environ['DB_NAME'];temporary='bookaround_test_retention_'+uuid4().hex[:12]
    app_url=os.getenv('BOOKAROUND_APP_URL','http://127.0.0.1:4173');parsed=urlsplit(app_url)
    if parsed.hostname not in {'127.0.0.1','localhost'}:raise RuntimeError('Local-only evaluator')
    with get_connection(autocommit=True) as conn,conn.cursor() as cursor:
        cursor.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(temporary)))
    server=thread=None
    try:
        os.environ['DB_NAME']=temporary
        run_migrations()
        with get_connection() as conn,conn.cursor() as cursor:
            cursor.execute("INSERT INTO users(username,name) VALUES('retention_browser','Synthetic Reader') RETURNING user_id")
            uid=cursor.fetchone()[0]
            cursor.execute("INSERT INTO users(username,name) VALUES('retention_other','Other Reader') RETURNING user_id")
            other=cursor.fetchone()[0]
            cursor.execute("INSERT INTO books(title,author,subjects,page_length) VALUES('A Quiet Reading Journey','Synthetic Author',ARRAY['Fiction'],240) RETURNING book_id")
            bid=cursor.fetchone()[0]
            cursor.execute("INSERT INTO user_book(user_id,book_id,reading_status,progress_percent) VALUES(%s,%s,'CURRENTLY_READING',25)",(uid,bid))
        from app.services import reading_companion,reading_memories
        live=os.getenv('BOOKAROUND_RETENTION_LIVE')=='1'
        if not live:
            reading_companion.SarvamChatService=SyntheticCompanion
            reading_memories.SarvamChatService=SyntheticSelector
        from app.services.reading_voice import SarvamService
        async def synthetic_transcript(self,audio,**kwargs):
            return {'transcript':'Today the uncertainty feels a little less frightening.','language_code':'en-IN'}
        SarvamService.transcribe=synthetic_transcript
        from app.main import app
        app.add_middleware(CORSMiddleware,allow_origins=[f'{parsed.scheme}://{parsed.netloc}'],allow_methods=['*'],allow_headers=['*'])
        with socket.socket() as reserved:reserved.bind(('127.0.0.1',0));port=reserved.getsockname()[1]
        server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=port,log_level='error',access_log=False))
        thread=threading.Thread(target=server.run,daemon=True);thread.start();deadline=monotonic()+15
        while not server.started and thread.is_alive() and monotonic()<deadline:sleep(.1)
        if not server.started:raise RuntimeError('Isolated API failed to start')
        fixture={'api_url':f'http://127.0.0.1:{port}','book_id':bid,'token':create_access_token(uid),'other':create_access_token(other),'live':live}
        result=subprocess.run(['node','scripts/retention-ui-smoke.mjs'],cwd=Path(__file__).resolve().parents[3]/'frontend',
            env={**os.environ,'BOOKAROUND_RETENTION_FIXTURE':json.dumps(fixture)},check=False)
        if result.returncode:raise RuntimeError('Retention browser journey failed')
        print('Retention live browser/API/DB: PASS; no timestamps altered; temporary data removed on exit.')
    finally:
        if server:server.should_exit=True
        if thread:thread.join(timeout=10)
        os.environ['DB_NAME']=original
        with get_connection(autocommit=True) as conn,conn.cursor() as cursor:
            cursor.execute('SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname=%s AND pid<>pg_backend_pid()',(temporary,))
            cursor.execute(sql.SQL('DROP DATABASE {}').format(sql.Identifier(temporary)))


if __name__=='__main__':main()
