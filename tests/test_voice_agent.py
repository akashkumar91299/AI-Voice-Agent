from __future__ import annotations

import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.agents.graph import run_voice_agent_simulation
from app.db.mongodb import find_cases_sent_to_human, reset_mongo_collections
from app.db.postgres import (
    get_dashboard_snapshot,
    reset_and_seed_mock_data,
    seed_full_slot_for_conflict_demo,
)
from app.rag.faq_rag import answer_customer_question_rag
from app.schemas import SimulationRequest
from app.services.runner import run_all_8_test_cases, verify_double_booking_constraint


def test_seed_scenario_counts() -> None:
    info = reset_and_seed_mock_data()
    reset_mongo_collections()
    assert info["visits"] == 10
    assert info["technicians"] == 3
    assert info["waiting_list"] == 4


def test_rag_known_vs_unknown() -> None:
    known = answer_customer_question_rag("What is the visiting fee?")
    assert known["found_in_kb"] is True
    assert known["needs_human_handoff"] is False

    unknown = answer_customer_question_rag("How much will the repair cost?")
    assert unknown["found_in_kb"] is False
    assert unknown["needs_human_handoff"] is True


def test_all_8_required_cases_and_constraints() -> None:
    out = run_all_8_test_cases(save_files=True)
    cases = {c["case_number"]: c for c in out["test_cases"]}

    assert cases[1]["result"]["call_outcome"] == "WRONG_KEY"
    assert cases[2]["result"]["call_outcome"] == "NO_ANSWER"
    assert cases[3]["result"]["call_outcome"] == "CANCELLED_AFTER_CONFIRM"
    assert cases[3]["result"]["waitlist_promoted_visit_id"] is not None
    assert cases[4]["result"]["sent_to_human"] is True
    assert cases[5]["result"]["final_status"] == "SLOT_FULL_ALTERNATIVE_OFFERED"
    assert cases[6]["result"]["final_status"] == "URGENT_HUMAN_HANDOFF"
    assert cases[6]["result"]["sent_to_human"] is True
    assert cases[7]["result"]["sent_to_human"] is True
    assert cases[7]["result"]["rag_result"]["found_in_kb"] is False
    assert cases[8]["result"]["call_outcome"] == "DO_NOT_CALL"
    assert cases[8]["dnc_retry_verification"]["call_outcome"] == "SKIPPED_DNC"

    assert out["double_booking_constraint_check"]["double_booking_blocked"] is True
    assert len(find_cases_sent_to_human()) >= 4


def test_jsonl_finetuning_samples() -> None:
    jsonl_path = ROOT / "data" / "finetuning_samples.jsonl"
    lines = [l for l in jsonl_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(lines) == 10
    for line in lines:
        obj = json.loads(line)
        assert len(obj["messages"]) == 3
        parsed = json.loads(obj["messages"][2]["content"])
        assert "intent" in parsed and "language" in parsed


def test_twilio_twiml_webhooks() -> None:
    from fastapi.testclient import TestClient
    from app.api.main import app

    reset_and_seed_mock_data()
    reset_mongo_collections()
    client = TestClient(app)

    r_voice = client.post("/twilio/voice?visit_id=VIS-001")
    assert r_voice.status_code == 200
    assert "<Gather" in r_voice.text
    assert "/twilio/gather?visit_id=VIS-001" in r_voice.text

    r_gather_1 = client.post("/twilio/gather?visit_id=VIS-001", data={"Digits": "1"})
    assert r_gather_1.status_code == 200
    assert "/twilio/detail?visit_id=VIS-001&amp;dtmf=1" in r_gather_1.text or "/twilio/detail?visit_id=VIS-001&dtmf=1" in r_gather_1.text

    r_detail = client.post(
        "/twilio/detail?visit_id=VIS-001&dtmf=1",
        data={"SpeechResult": "AC is not cooling, near Shanti Nagar Mandir, 9 to 11 AM"},
    )
    assert r_detail.status_code == 200
    assert "<Hangup" in r_detail.text

    r_no_ans = client.post("/twilio/no-answer?visit_id=VIS-002")
    assert r_no_ans.status_code == 200
    assert "<Hangup" in r_no_ans.text
