"""Opt-in live English/Hindi Bulbul -> Saaras round trip, using a disposable DB.

Original synthetic reading reflections only; no microphone/user data or audio files
are retained. Runs real paid provider calls and writes metadata to ignored logs.
"""
import base64
import json
import os
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from fastapi.testclient import TestClient
from psycopg import sql

from app.database import get_connection
from app.migrations import run_migrations
from app.security import create_access_token

CASES = [
    ('en-IN','I want to read a few pages every morning. Keeping my book next to my tea will help me remember this small habit.'),
    ('hi-IN','मैं हर सुबह किताब के कुछ पन्ने पढ़ना चाहता हूँ। चाय की मेज़ पर किताब रखने से मुझे पढ़ने की आदत याद रहेगी।'),
]


def main():
    import sys
    sys.stdout.reconfigure(encoding='utf-8')
    from app.main import app
    original = os.environ['DB_NAME']
    temporary = 'bookaround_test_voice_' + uuid4().hex[:12]
    with get_connection(autocommit=True) as conn,conn.cursor() as cursor:
        cursor.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(temporary)))
    try:
        os.environ['DB_NAME'] = temporary
        run_migrations()
        with get_connection() as conn,conn.cursor() as cursor:
            cursor.execute("INSERT INTO users(username,name) VALUES('voice_evaluation','Synthetic Voice Evaluation') RETURNING user_id")
            uid = cursor.fetchone()[0]
            cursor.execute("INSERT INTO books(title,author) VALUES('Reading Habit Reflection','Synthetic evaluation') RETURNING book_id")
            bid = cursor.fetchone()[0]
            cursor.execute("INSERT INTO user_book(user_id,book_id,reading_status) VALUES(%s,%s,'CURRENTLY_READING')",(uid,bid))
            cursor.execute('INSERT INTO reading_conversation(user_id,book_id) VALUES(%s,%s) RETURNING conversation_id',(uid,bid))
            cid = cursor.fetchone()[0]
        headers = {'Authorization':'Bearer '+create_access_token(uid)}
        report = []
        with TestClient(app) as client:
            for language,text in CASES:
                with get_connection() as conn,conn.cursor() as cursor:
                    cursor.execute('''INSERT INTO reading_exchange(conversation_id,request_id,user_message,assistant_message,
                        familiarity,prompt_version,total_tokens,elapsed_ms) VALUES(%s,%s,%s,%s,'uncertain','voice-evaluation',0,0) RETURNING exchange_id''',(cid,uuid4(),text,text))
                    eid = cursor.fetchone()[0]
                body = {'source_kind':'exchange','source_id':eid,'language_code':language}
                started = perf_counter()
                synthesis = client.post('/reading-voice/synthesize',headers=headers,json=body)
                tts_ms = round((perf_counter()-started)*1000,2)
                if synthesis.status_code != 200:
                    raise RuntimeError(f'{language} synthesis failed: {synthesis.status_code} {synthesis.text}')
                audio = base64.b64decode(synthesis.json()['audio'])
                replay = client.post('/reading-voice/synthesize',headers=headers,json=body)
                assert replay.status_code==200 and replay.json()['provider_calls']==0
                started = perf_counter()
                transcription = client.post('/reading-voice/transcribe',headers=headers,
                    files={'file':('synthetic.wav',audio,'audio/wav')},data={'book_id':bid,'language_code':language})
                stt_ms = round((perf_counter()-started)*1000,2)
                if transcription.status_code != 200:
                    raise RuntimeError(f'{language} transcription failed: {transcription.status_code} {transcription.text}')
                item = {'language':language,'original':text,'characters':len(text),'tts_ms':tts_ms,'stt_ms':stt_ms,
                        'transcription':transcription.json(),'tts_provider_calls':synthesis.json()['provider_calls'],'replay_provider_calls':replay.json()['provider_calls']}
                report.append(item)
                print(json.dumps(item,ensure_ascii=False),flush=True)
            usage=client.get('/reading-voice/usage',headers=headers).json()
        output=Path(__file__).resolve().parents[3]/'logs'/'reading-voice-evaluation.json'
        output.parent.mkdir(exist_ok=True)
        output.write_text(json.dumps({'cases':report,'usage':usage},ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps({'usage':usage,'report':str(output)},ensure_ascii=False))
    finally:
        os.environ['DB_NAME']=original
        with get_connection(autocommit=True) as conn,conn.cursor() as cursor:
            cursor.execute('SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname=%s AND pid<>pg_backend_pid()',(temporary,))
            cursor.execute(sql.SQL('DROP DATABASE {}').format(sql.Identifier(temporary)))


if __name__=='__main__':
    main()
