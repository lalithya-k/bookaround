"""Live Sarvam regression with synthetic readers in a disposable PostgreSQL DB."""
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


REFLECTION = "What moved me was Paul's uncertainty. It reminded me of leaving my secure job to care for my father, and made me feel less alone in that difficult choice."


def main():
    import sys
    sys.stdout.reconfigure(encoding='utf-8')
    baseline = '--baseline' in sys.argv
    original = os.environ['DB_NAME']
    temporary = 'bookaround_test_predeploy_' + uuid4().hex[:12]
    report = {'baseline': baseline, 'turns': []}
    with get_connection(autocommit=True) as conn, conn.cursor() as cursor:
        cursor.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(temporary)))
    try:
        os.environ['DB_NAME'] = temporary
        run_migrations()
        with get_connection() as conn, conn.cursor() as cursor:
            cursor.execute("INSERT INTO users(username,name) VALUES('predeploy_reader','Synthetic Reader') RETURNING user_id")
            uid = cursor.fetchone()[0]
            cursor.execute("INSERT INTO users(username,name) VALUES('predeploy_other','Other Reader') RETURNING user_id")
            other = cursor.fetchone()[0]
            cursor.execute("INSERT INTO books(title,author,subjects) VALUES('Dune','Frank Herbert',ARRAY['Fiction']) RETURNING book_id")
            bid = cursor.fetchone()[0]
        headers = {'Authorization': 'Bearer ' + create_access_token(uid)}
        other_headers = {'Authorization': 'Bearer ' + create_access_token(other)}
        from app.main import app
        with TestClient(app) as client:
            assert client.put(f'/bookshelf/{bid}', headers=headers, json={'reading_status': 'CURRENTLY_READING', 'progress_percent': 20}).status_code == 200
            base = f'/bookshelf/{bid}/companion'
            for message in ['What moved me about this book?', REFLECTION,
                            'Based on what I just told you, what moved me about this book?',
                            'Hello, thanks!', REFLECTION]:
                # GET on every turn reproduces a reopened conversation rather than client history.
                state = client.get(base, headers=headers).json()
                started = perf_counter()
                body = {'message': message, 'request_id': str(uuid4()), 'expected_revision': state['revision']}
                response = client.post(base + '/messages', headers=headers, json=body)
                assert response.status_code == 200, response.text
                value = response.json()
                memories = client.get(f'/reading-memories?book_id={bid}', headers=headers).json()['items']
                item = {'message': message, 'reply': value['exchange']['assistant_message'],
                        'elapsed_ms': round((perf_counter() - started) * 1000, 2), 'visible_memories': memories}
                report['turns'].append(item)
                print(json.dumps(item, ensure_ascii=False), flush=True)
                # Retrying the identical UUID must reuse the exchange and extraction checkpoint.
                assert client.post(base + '/messages', headers=headers, json=body).json() == value
            report['other_reader_memories'] = client.get('/reading-memories', headers=other_headers).json()['items']
            assert report['other_reader_memories'] == []
            report['persisted_exchanges'] = len(client.get(base, headers=headers).json()['exchanges'])
            assert report['persisted_exchanges'] == 5
            with get_connection() as conn, conn.cursor() as cursor:
                cursor.execute('SELECT text,state,source_excerpt FROM reading_memory WHERE user_id=%s AND book_id=%s', (uid,bid))
                report['database_memories'] = cursor.fetchall()
                cursor.execute('SELECT provider_calls,total_tokens FROM reading_memory_checkpoint')
                report['extraction_usage'] = cursor.fetchall()
            if not baseline:
                assert len(report['database_memories']) == 1, report['database_memories']
                assert report['database_memories'][0] == (REFLECTION, 'SAVED', REFLECTION)
                assert len(report['turns'][1]['visible_memories']) == 1
                assert all(len(turn['visible_memories']) == 1 for turn in report['turns'][1:])
                assert client.get('/reading-memories/remember', headers=headers).json() == []
                assert client.get('/reading-memories/suggestions', headers=headers).json() == []
                # Explicitly seed the reported prior-denial condition in this synthetic DB.
                # The baseline did not naturally reproduce the repeated denial.
                with get_connection() as conn, conn.cursor() as cursor:
                    cursor.execute("UPDATE reading_exchange SET assistant_message='I have insufficient personal context to know what moved you.' WHERE exchange_id=%s", (value['exchange']['exchange_id'],))
                for scenario, message in [
                    ('explicit_reflection_after_seeded_denial', REFLECTION),
                    ('saved_memory_outside_recent_history', 'What difficult life choice did I connect to this book earlier?')]:
                    if scenario == 'saved_memory_outside_recent_history':
                        with get_connection() as conn, conn.cursor() as cursor:
                            cursor.execute('SELECT conversation_id FROM reading_conversation WHERE user_id=%s AND book_id=%s', (uid,bid))
                            cid = cursor.fetchone()[0]
                            for _ in range(6):
                                cursor.execute('''INSERT INTO reading_exchange(conversation_id,request_id,user_message,assistant_message,
                                    familiarity,prompt_version,total_tokens,elapsed_ms) VALUES(%s,%s,'Okay.','We can continue.','uncertain','synthetic-history-padding',0,0)''', (cid,uuid4()))
                            cursor.execute('UPDATE reading_conversation SET revision=revision+6 WHERE conversation_id=%s', (cid,))
                    state = client.get(base, headers=headers).json()
                    response = client.post(base+'/messages', headers=headers, json={'message':message,
                        'request_id':str(uuid4()), 'expected_revision':state['revision']})
                    assert response.status_code == 200, response.text
                    reply = response.json()['exchange']['assistant_message']
                    assert 'father' in reply.lower(), reply
                    assert any(term in reply.lower() for term in ['job','career','work']), reply
                    check = {'scenario':scenario,'message':message,'reply':reply}
                    report.setdefault('context_regressions',[]).append(check)
                    print(json.dumps(check, ensure_ascii=False), flush=True)
                assert len(client.get('/reading-memories', headers=headers).json()['items']) == 1
                report['persisted_exchanges_with_synthetic_history_padding'] = len(client.get(base, headers=headers).json()['exchanges'])
                assert report['persisted_exchanges_with_synthetic_history_padding'] == 13
    finally:
        output = Path(__file__).resolve().parents[3] / 'logs' / ('predeployment-baseline.json' if baseline else 'predeployment-live.json')
        output.parent.mkdir(exist_ok=True)
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
        os.environ['DB_NAME'] = original
        with get_connection(autocommit=True) as conn, conn.cursor() as cursor:
            cursor.execute('SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname=%s AND pid<>pg_backend_pid()', (temporary,))
            cursor.execute(sql.SQL('DROP DATABASE {}').format(sql.Identifier(temporary)))
    print('Live predeployment checks completed; report:', output)


if __name__ == '__main__':
    main()
