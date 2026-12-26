import json
import sys
import time

from app.database import get_connection
from app.discovery.conversation import ConversationalDiscoveryService
from app.schemas.conversation import ConversationRequest, DiscoveryIntent
from app.schemas.user import UserResponse


def evaluation_user():
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("""SELECT u.user_id,u.username,u.name,u.email,u.latitude,u.longitude,u.location_name,
                (SELECT COUNT(*) FROM user_book ub WHERE ub.user_id=u.user_id) +
                (SELECT COUNT(*) FROM borrow_transaction bt WHERE bt.borrower_user_id=u.user_id) AS history_count
                FROM users u ORDER BY history_count DESC,u.user_id LIMIT 1""")
            row=cursor.fetchone()
    if row is None: raise RuntimeError("Conversational evaluation requires an existing user")
    return UserResponse(user_id=row[0],username=row[1],name=row[2],email=row[3],latitude=row[4],
                        longitude=row[5],location_name=row[6]),row[7]


def evaluate():
    if hasattr(sys.stdout,"reconfigure"): sys.stdout.reconfigure(encoding="utf-8")
    current_user,history_count=evaluation_user()
    cases=[
        ("exact",ConversationRequest(message="Atomic Habits",limit=3)),
        ("thematic",ConversationRequest(message="I want practical books about building better habits",limit=3)),
        ("similarity",ConversationRequest(message="Recommend thoughtful science fiction similar to Dune",limit=3)),
        ("multilingual",ConversationRequest(message="मुझे भारतीय इतिहास पर पढ़ने के लिए किताबें सुझाइए",limit=3)),
        ("personalized",ConversationRequest(message="Based on what I have read, what should I try next?",limit=3)),
        ("follow_up",ConversationRequest(message="Make those available nearby and under 100 rupees",limit=3,
            previous_intent=DiscoveryIntent(intent_type="discovery",semantic_query="Indian history",
                interests=["Indian history"],language="eng",available_only=False))),
        ("no_result",ConversationRequest(message="Keep the topic but only in this unavailable language",limit=3,
            previous_intent=DiscoveryIntent(intent_type="discovery",semantic_query="history",language="zzz"))),
    ]
    service=ConversationalDiscoveryService(); reports=[]
    totals={"llm_calls":0,"prompt_tokens":0,"completion_tokens":0,"total_tokens":0}
    for name,request in cases:
        started=time.perf_counter(); result=service.discover(request,current_user)
        metrics=result["metrics"]
        for key in totals: totals[key]+=metrics[key]
        grounded=all(item["grounding_evidence"] and item["book"]["book_id"] > 0
                     for item in result["recommendations"])
        constraints_ok=all(
            (not result["intent"].available_only or item["book"]["availability"]["available_copy_count"] > 0)
            and (result["intent"].max_fee is None or
                 (item["book"]["availability"]["min_fee"] is not None and
                  item["book"]["availability"]["min_fee"] <= result["intent"].max_fee))
            for item in result["recommendations"])
        reports.append({"case":name,"message":request.message,"retrieval_mode":result["retrieval_mode"],
            "recommendations":[{"book_id":item["book"]["book_id"],"title":item["book"]["title"],
                "explanation":item["explanation"]} for item in result["recommendations"]],
            "grounded":grounded,"constraints_ok":constraints_ok,"used_personalization":result["used_personalization"],
            "unsupported_constraints":result["unsupported_constraints"],"metrics":metrics,
            "wall_ms":round((time.perf_counter()-started)*1000,2)})
        print(json.dumps(reports[-1],ensure_ascii=False))
    payload={"user_history_rows":history_count,"totals":totals,
        "mean_end_to_end_ms":round(sum(item["metrics"]["end_to_end_ms"] for item in reports)/len(reports),2),
        "grounded_cases":sum(item["grounded"] for item in reports),
        "constraint_adherent_cases":sum(item["constraints_ok"] for item in reports),"cases":reports}
    print(json.dumps({"summary":payload},ensure_ascii=False,indent=2)); return payload


if __name__ == "__main__": evaluate()
