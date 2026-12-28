from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from pymongo import ASCENDING, DESCENDING, MongoClient

from app.config import get_settings

_client: Optional[MongoClient] = None


def get_mongo_db():
    global _client
    settings = get_settings()
    if _client is None:
        _client = MongoClient(settings.mongo_uri, serverSelectionTimeoutMS=5000)
    return _client[settings.mongo_db]


def ensure_mongo_indexes() -> None:
    db = get_mongo_db()
    db.call_transcripts.create_index([("visit_id", ASCENDING), ("created_at", DESCENDING)])
    db.extracted_json.create_index([("visit_id", ASCENDING), ("created_at", DESCENDING)])
    db.agent_decision_logs.create_index([("sent_to_human", ASCENDING), ("created_at", DESCENDING)])
    db.agent_decision_logs.create_index([("visit_id", ASCENDING)])


def reset_mongo_collections() -> None:
    db = get_mongo_db()
    db.call_transcripts.delete_many({})
    db.extracted_json.delete_many({})
    db.agent_decision_logs.delete_many({})
    ensure_mongo_indexes()


def save_call_transcript(
    visit_id: str,
    customer_id: str,
    customer_name: str,
    channel: str,
    turns: List[Dict[str, str]],
    outcome: str,
) -> str:
    db = get_mongo_db()
    doc = {
        "visit_id": visit_id,
        "customer_id": customer_id,
        "customer_name": customer_name,
        "channel": channel,
        "turns": turns,
        "outcome": outcome,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    res = db.call_transcripts.insert_one(doc)
    return str(res.inserted_id)


def save_extracted_json(
    visit_id: str,
    customer_id: str,
    raw_reply: Optional[str],
    extracted: Dict[str, Any],
    model_name: str,
) -> str:
    db = get_mongo_db()
    doc = {
        "visit_id": visit_id,
        "customer_id": customer_id,
        "raw_reply": raw_reply,
        "extracted_json": extracted,
        "model_name": model_name,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    res = db.extracted_json.insert_one(doc)
    return str(res.inserted_id)


def save_agent_decision_log(
    visit_id: str,
    customer_id: str,
    decision: str,
    one_line_reason: str,
    sent_to_human: bool,
    human_handoff_reason: Optional[str],
    assigned_technician_id: Optional[str],
    assigned_slot: Optional[str],
    waitlist_promoted_visit_id: Optional[str] = None,
    rag_used: bool = False,
    rag_found_in_kb: Optional[bool] = None,
    langsmith_run_id: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> str:
    db = get_mongo_db()
    doc = {
        "visit_id": visit_id,
        "customer_id": customer_id,
        "decision": decision,
        "one_line_reason": one_line_reason,
        "sent_to_human": sent_to_human,
        "human_handoff_reason": human_handoff_reason,
        "assigned_technician_id": assigned_technician_id,
        "assigned_slot": assigned_slot,
        "waitlist_promoted_visit_id": waitlist_promoted_visit_id,
        "rag_used": rag_used,
        "rag_found_in_kb": rag_found_in_kb,
        "langsmith_run_id": langsmith_run_id,
        "metadata": metadata or {},
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    res = db.agent_decision_logs.insert_one(doc)
    return str(res.inserted_id)


def find_cases_sent_to_human() -> List[Dict[str, Any]]:
    """Required MongoDB Demo Query: db.agent_decision_logs.find({"sent_to_human": true})"""
    db = get_mongo_db()
    cursor = db.agent_decision_logs.find({"sent_to_human": True}).sort("created_at", DESCENDING)
    results = []
    for doc in cursor:
        doc["_id"] = str(doc["_id"])
        results.append(doc)
    return results


def get_sample_saved_document() -> Optional[Dict[str, Any]]:
    """Fetch one full saved document from MongoDB for demo display."""
    db = get_mongo_db()
    doc = db.agent_decision_logs.find_one(sort=[("created_at", DESCENDING)])
    if doc:
        doc["_id"] = str(doc["_id"])
    return doc


def get_recent_mongo_snapshot(limit: int = 20) -> Dict[str, Any]:
    db = get_mongo_db()
    transcripts = []
    for d in db.call_transcripts.find().sort("created_at", DESCENDING).limit(limit):
        d["_id"] = str(d["_id"])
        transcripts.append(d)

    extractions = []
    for d in db.extracted_json.find().sort("created_at", DESCENDING).limit(limit):
        d["_id"] = str(d["_id"])
        extractions.append(d)

    decisions = []
    for d in db.agent_decision_logs.find().sort("created_at", DESCENDING).limit(limit):
        d["_id"] = str(d["_id"])
        decisions.append(d)

    return {
        "call_transcripts": transcripts,
        "extracted_json": extractions,
        "agent_decision_logs": decisions,
        "human_handoff_cases": find_cases_sent_to_human(),
    }
