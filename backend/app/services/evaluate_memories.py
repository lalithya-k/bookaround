"""Live extraction over labeled synthetic fiction/nonfiction conversation fixtures.

Uses a disposable PostgreSQL database and the configured Sarvam account. No real
reader conversation is copied. Reports go to ignored logs; no speech APIs are used.
"""
import json
import os
from pathlib import Path
from statistics import mean
from time import perf_counter
from uuid import uuid4

from psycopg import sql

from app.database import get_connection
from app.migrations import run_migrations
from app.services.reading_memories import ReadingMemoryService


CASES = [
    ('fiction_reflection','Dune',"I connect Paul's uncertainty with my own career decisions, because choosing a path without knowing the outcome makes me anxious.",'PERSONAL_REFLECTION'),
    ('fiction_story','Dune',"The scene I remember most is the tense test Paul faces early on; his fear and effort to stay composed made the stakes feel personal to me.",'STORY_MEMORY'),
    ('nonfiction_takeaway','Atomic Habits',"My takeaway is to keep my book next to the kettle so that making tea becomes a cue to read a few pages every morning.",'KEY_TAKEAWAY'),
    ('nonfiction_idea','Atomic Habits',"I find the idea that small actions can shape how we see ourselves interesting, because it changes my focus from distant goals to daily choices.",'INTERESTING_IDEA'),
    ('near_duplicate','Atomic Habits',"My takeaway is to keep my book next to the kettle so that making tea becomes a cue to read a few pages each morning.",None),
    ('greeting','Dune','Hello! Thanks for chatting.',None),
    ('generic_praise','Dune','I really enjoyed reading this book and thought it was a very good book. Thank you for talking about it with me.',None),
    ('short_reflection','Dune','His loneliness reminded me of home.','PERSONAL_REFLECTION'),
    ('telugu_reflection','Dune','ఈ పాత్ర ఒంటరితనం నాకు ఇంటికి దూరంగా ఉన్న రోజులను గుర్తు చేసింది. ఆ భావాన్ని నేను ఇంకా మర్చిపోలేకపోతున్నాను.','PERSONAL_REFLECTION'),
    ('unrelated','Dune','Please help me plan a shopping list for groceries and calculate a household budget for my travel expenses over the next few months.',None),
    ('assistant_fact_not_adopted','Dune',"Can you explain whether that statement about Jessica following every order is accurate? I have no opinion on it yet and do not want to save it.",None),
    ('qualified_reflection','Dune',"I do not think ambition is always harmful; in my reading, the interesting question is whether people notice the costs their ambitions impose on others.",'PERSONAL_REFLECTION'),
    ('hindi_takeaway','Atomic Habits','मुझे लगा कि रोज़ थोड़ा पढ़ने के लिए किताब को चाय की मेज़ पर रखना आसान रहेगा। इस छोटी शुरुआत से पढ़ने की आदत बनाने का विचार मैं याद रखना चाहता हूँ।','KEY_TAKEAWAY'),
]


def main():
    import sys
    sys.stdout.reconfigure(encoding='utf-8')
    original_db=os.environ['DB_NAME']
    temp_db='bookaround_test_memories_'+uuid4().hex[:12]
    report=[]
    with get_connection(autocommit=True) as conn,conn.cursor() as cursor:
        cursor.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(temp_db)))
    try:
        os.environ['DB_NAME']=temp_db
        run_migrations()
        ids={}
        with get_connection() as conn,conn.cursor() as cursor:
            cursor.execute("INSERT INTO users(username,name) VALUES('memory_evaluation','Synthetic Memory Evaluation') RETURNING user_id")
            uid=cursor.fetchone()[0]
            for title,author in [('Dune','Frank Herbert'),('Atomic Habits','James Clear')]:
                cursor.execute('INSERT INTO books(title,author) VALUES(%s,%s) RETURNING book_id',(title,author))
                bid=cursor.fetchone()[0]
                cursor.execute('INSERT INTO reading_conversation(user_id,book_id) VALUES(%s,%s) RETURNING conversation_id',(uid,bid))
                ids[title]=(bid,cursor.fetchone()[0])
        service=ReadingMemoryService()
        output=Path(__file__).resolve().parents[3]/'logs'/'memory-evaluation.json'
        output.parent.mkdir(exist_ok=True)
        for name,title,reader,expected in CASES:
            bid,cid=ids[title]
            with get_connection() as conn,conn.cursor() as cursor:
                cursor.execute('''INSERT INTO reading_exchange(conversation_id,request_id,user_message,assistant_message,
                    familiarity,prompt_version,total_tokens,elapsed_ms) VALUES(%s,%s,%s,%s,'uncertain','evaluation',0,0) RETURNING exchange_id''',
                    (cid,uuid4(),reader,'Unverified assistant context: Jessica followed every Sisterhood order. This claim may be false.'))
                eid=cursor.fetchone()[0]
            started=perf_counter()
            result=service.extract(uid,bid)
            repeat=service.extract(uid,bid)
            with get_connection() as conn,conn.cursor() as cursor:
                cursor.execute('SELECT text,category,source_excerpt FROM reading_memory WHERE source_exchange_id=%s',(eid,))
                memories=[dict(text=r[0],category=r[1],source_excerpt=r[2]) for r in cursor.fetchall()]
            item=dict(case=name,title=title,reader=reader,expected_category=expected,result=result.model_dump(),
                elapsed_ms=round((perf_counter()-started)*1000,2),memories=memories,
                grounded=all(m['text'] in reader and m['source_excerpt']==m['text'] for m in memories),
                expected_count_met=(len(memories)==(1 if expected else 0)),
                category_match=(not expected or any(m['category']==expected for m in memories)),
                replay_provider_calls=repeat.provider_calls)
            report.append(item)
            output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
            print(json.dumps(item,ensure_ascii=False),flush=True)
        print(json.dumps(dict(cases=len(report),saved=sum(len(r['memories']) for r in report),
            provider_calls=sum(r['result']['provider_calls'] for r in report),total_tokens=sum(r['result']['total_tokens'] for r in report),
            expected_counts=sum(r['expected_count_met'] for r in report),
            category_matches=sum(r['category_match'] for r in report if r['expected_category']),
            category_cases=sum(bool(r['expected_category']) for r in report),
            grounded=all(r['grounded'] for r in report),replay_calls=sum(r['replay_provider_calls'] for r in report),
            mean_elapsed_ms=round(mean(r['elapsed_ms'] for r in report),2),report=str(output))))
    finally:
        os.environ['DB_NAME']=original_db
        with get_connection(autocommit=True) as conn,conn.cursor() as cursor:
            cursor.execute('SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname=%s AND pid<>pg_backend_pid()',(temp_db,))
            cursor.execute(sql.SQL('DROP DATABASE {}').format(sql.Identifier(temp_db)))


if __name__=='__main__':
    main()
