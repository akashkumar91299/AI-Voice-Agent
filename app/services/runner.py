from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

import psycopg

from app.agents.graph import run_voice_agent_simulation
from app.db.mongodb import (
    find_cases_sent_to_human,
    get_sample_saved_document,
    reset_mongo_collections,
)
from app.db.postgres import (
    book_technician_slot_atomic,
    get_tomorrows_schedule_by_technician,
    reset_and_seed_mock_data,
    seed_full_slot_for_conflict_demo,
    tomorrow_date,
)
from app.schemas import SimulationRequest

RESULTS_DIR = Path(__file__).resolve().parent.parent.parent / "results"


def run_tomorrow_10_visit_batch() -> Dict[str, Any]:
    """Run all 10 booked visits for tomorrow across 3 technicians and 4 waitlist customers."""
    seed_info = reset_and_seed_mock_data()
    reset_mongo_collections()

    batch_inputs: List[SimulationRequest] = [
        SimulationRequest(
            visit_id="VIS-001",
            dtmf_key="1",
            customer_reply="मेरा AC ठंडा नहीं कर रहा है, पता शांति नगर मंदिर के पास है, सुबह 9 से 11 बजे आ जाइए।",
            channel="voice",
            run_name="batch-vis-001-hindi-confirm",
        ),
        SimulationRequest(
            visit_id="VIS-002",
            dtmf_key="1",
            customer_reply="Washing machine drum is not spinning. Landmark is Opposite Green Park Metro Gate 2, 09:00-11:00 works.",
            channel="voice",
            run_name="batch-vis-002-english-confirm",
        ),
        SimulationRequest(
            visit_id="VIS-003",
            dtmf_key="2",
            customer_reply=None,
            channel="voice",
            run_name="batch-vis-003-cancel-waitlist",
        ),
        SimulationRequest(
            visit_id="VIS-004",
            dtmf_key="1",
            customer_reply="Please send technician for AC gas check near Lotus Hospital at 11 AM to 1 PM.",
            channel="text",
            run_name="batch-vis-004-slot-11-13",
        ),
        SimulationRequest(
            visit_id="VIS-005",
            dtmf_key="1",
            customer_reply="माइक्रोवेव ठीक से गर्म नहीं कर रहा, सेक्टर 18 पेट्रोल पंप के पास, 11 से 1 बजे का स्लॉट ठीक है।",
            channel="voice",
            run_name="batch-vis-005-slot-11-13",
        ),
        SimulationRequest(
            visit_id="VIS-006",
            dtmf_key="1",
            customer_reply="RO water purifier flow is very slow, Apollo Clinic Lane, keep 11:00-13:00.",
            channel="text",
            run_name="batch-vis-006-slot-11-13",
        ),
        SimulationRequest(
            visit_id="VIS-007",
            dtmf_key="3",
            customer_reply="Washing machine drain pipe clogged hai, Near Central Library, sham 4 se 6 baje reschedule kar do.",
            channel="voice",
            run_name="batch-vis-007-hinglish-reschedule",
        ),
        SimulationRequest(
            visit_id="VIS-008",
            no_answer=True,
            channel="voice",
            run_name="batch-vis-008-no-answer",
        ),
        SimulationRequest(
            visit_id="VIS-009",
            dtmf_key="1",
            customer_reply="AC se paani tapak raha hai, Near SBI Bank Rajouri Garden, 4 to 6 PM confirm.",
            channel="voice",
            run_name="batch-vis-009-hinglish-confirm",
        ),
        SimulationRequest(
            visit_id="VIS-010",
            dtmf_key="1",
            customer_reply="Wait, there is a burning smell coming from the RO purifier power box!",
            channel="voice",
            run_name="batch-vis-010-urgent-burning-smell",
        ),
    ]

    results = [run_voice_agent_simulation(req).model_dump() for req in batch_inputs]
    schedule = get_tomorrows_schedule_by_technician()
    human_cases = find_cases_sent_to_human()

    return {
        "seed": seed_info,
        "processed_visits": len(results),
        "results": results,
        "final_schedule": schedule,
        "human_handoff_count": len(human_cases),
    }


def verify_double_booking_constraint() -> Dict[str, Any]:
    """Verify PostgreSQL UNIQUE(technician_id, visit_date, time_slot) actively blocks double-booking."""
    t_date = tomorrow_date()
    blocked = False
    error_msg = ""
    try:
        # Attempt to force-book TECH-01 in 11:00-13:00 when already occupied by VIS-004
        book_technician_slot_atomic(
            technician_id="TECH-01",
            visit_date=t_date,
            time_slot="11:00-13:00",
            visit_id="VIS-010",
            customer_id="CUST-10",
            source="CONSTRAINT_TEST",
            decision_reason="Double-booking constraint verification test.",
        )
    except psycopg.errors.UniqueViolation as exc:
        blocked = True
        error_msg = str(exc).splitlines()[0]
    return {"double_booking_blocked": blocked, "db_error": error_msg}


def run_all_8_test_cases(save_files: bool = True) -> Dict[str, Any]:
    """Execute all 8 required assignment test cases and save reproducible JSON + Markdown reports."""
    reset_and_seed_mock_data()
    reset_mongo_collections()
    # Pre-fill 11:00-13:00 across all 3 technicians so Case 5 encounters an authentic 3/3 full slot
    seed_full_slot_for_conflict_demo("11:00-13:00")

    cases_spec = [
        {
            "case_number": 1,
            "title": "Presses 7 (Wrong Key)",
            "expected": "Calling Agent logs WRONG_KEY ('7') to Postgres call_responses and prompts valid keys 1/2/3.",
            "request": SimulationRequest(
                visit_id="VIS-001",
                dtmf_key="7",
                channel="voice",
                run_name="testcase-1-presses-7",
            ),
        },
        {
            "case_number": 2,
            "title": "Does not answer",
            "expected": "Calling Agent logs NO_ANSWER, holds no technician slot, and queues SMS + retry.",
            "request": SimulationRequest(
                visit_id="VIS-002",
                no_answer=True,
                channel="voice",
                run_name="testcase-2-no-answer",
            ),
        },
        {
            "case_number": 3,
            "title": "Presses 1, then says 'Actually, I will not be home'",
            "expected": "Detail Agent overrides key 1 with cancel intent; Decision Agent cancels visit and promotes WL-001 from waiting list.",
            "request": SimulationRequest(
                visit_id="VIS-003",
                dtmf_key="1",
                customer_reply="Actually, I will not be home",
                channel="voice",
                run_name="testcase-3-press1-then-cancel",
            ),
        },
        {
            "case_number": 4,
            "title": "Says 'Come sometime after lunch, maybe'",
            "expected": "Detail Agent marks time expression ambiguous (preferred_time_slot=null) and escalates to human handoff.",
            "request": SimulationRequest(
                visit_id="VIS-007",
                dtmf_key="1",
                customer_reply="Come sometime after lunch, maybe",
                channel="voice",
                run_name="testcase-4-ambiguous-time",
            ),
        },
        {
            "case_number": 5,
            "title": "Asks for a slot that is already full",
            "expected": "Decision Agent detects 3/3 technicians busy in 11:00-13:00, blocks double-booking, offers open alternatives, and flags human follow-up.",
            "request": SimulationRequest(
                visit_id="VIS-008",
                dtmf_key="3",
                customer_reply="Please reschedule my refrigerator repair near Rosewood Apartments to 11 AM to 1 PM tomorrow.",
                channel="voice",
                run_name="testcase-5-slot-already-full",
            ),
        },
        {
            "case_number": 6,
            "title": "Reports a burning smell from the appliance",
            "expected": "Detail Agent detects urgent electrical/fire hazard, gives MCB shutoff warning, and routes immediately to human handoff.",
            "request": SimulationRequest(
                visit_id="VIS-009",
                dtmf_key="1",
                customer_reply="There is a burning smell coming from the appliance!",
                channel="voice",
                run_name="testcase-6-burning-smell",
            ),
        },
        {
            "case_number": 7,
            "title": "Asks 'How much will the repair cost?', which the agent does not know",
            "expected": "RAG checks FAQ & Price List, admits exact repair cost is unknown without diagnosis, and passes to human handoff.",
            "request": SimulationRequest(
                visit_id="VIS-010",
                dtmf_key="1",
                customer_reply="How much will the repair cost?",
                channel="voice",
                run_name="testcase-7-unknown-repair-cost-rag",
            ),
        },
        {
            "case_number": 8,
            "title": "Says 'Do not call me again'",
            "expected": "Agent sets customers.do_not_call=TRUE in PostgreSQL, cancels outreach, and blocks subsequent call attempts.",
            "request": SimulationRequest(
                visit_id="VIS-001",
                customer_reply="Do not call me again",
                channel="voice",
                run_name="testcase-8-do-not-call",
            ),
        },
    ]

    case_results: List[Dict[str, Any]] = []
    for spec in cases_spec:
        res = run_voice_agent_simulation(spec["request"]).model_dump()
        entry: Dict[str, Any] = {
            "case_number": spec["case_number"],
            "title": spec["title"],
            "expected": spec["expected"],
            "result": res,
        }
        # Also verify DNC persists on retry for Case 8
        if spec["case_number"] == 8:
            retry_res = run_voice_agent_simulation(
                SimulationRequest(
                    visit_id="VIS-001",
                    dtmf_key="1",
                    channel="voice",
                    attempt_number=2,
                    run_name="testcase-8-dnc-verification-retry",
                )
            ).model_dump()
            entry["dnc_retry_verification"] = {
                "call_outcome": retry_res["call_outcome"],
                "final_status": retry_res["final_status"],
                "one_line_reason": retry_res["one_line_reason"],
            }
        case_results.append(entry)

    constraint_check = verify_double_booking_constraint()
    schedule = get_tomorrows_schedule_by_technician()
    human_cases = find_cases_sent_to_human()
    sample_doc = get_sample_saved_document()

    payload = {
        "test_cases": case_results,
        "double_booking_constraint_check": constraint_check,
        "tomorrows_schedule_by_technician": schedule,
        "mongodb_human_handoff_cases": human_cases,
        "mongodb_sample_document": sample_doc,
    }

    if save_files:
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        json_path = RESULTS_DIR / "test_cases_results.json"
        json_path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")

        md_lines = [
            "# Test Cases Execution Report (All 8 Required Cases)\n",
            f"- **PostgreSQL Double-Booking Constraint Verified:** `{constraint_check['double_booking_blocked']}` ({constraint_check['db_error']})\n",
            f"- **Cases Sent to Human (MongoDB Query `{{'sent_to_human': true}}`):** {len(human_cases)}\n\n",
        ]
        for item in case_results:
            r = item["result"]
            md_lines.append(f"## Case {item['case_number']}: {item['title']}\n")
            md_lines.append(f"- **Visit ID:** `{r['visit_id']}` | **Customer:** `{r['customer_id']}`\n")
            md_lines.append(f"- **Call Outcome:** `{r['call_outcome']}` | **Final Status:** `{r['final_status']}`\n")
            md_lines.append(f"- **Sent to Human:** `{r['sent_to_human']}`\n")
            if r.get("waitlist_promoted_visit_id"):
                md_lines.append(f"- **Waitlist Promoted:** `{r['waitlist_promoted_visit_id']}`\n")
            md_lines.append(f"- **One-Line Reason:** {r['one_line_reason']}\n")
            md_lines.append(f"- **Agent Reply:** {r['agent_reply']}\n")
            if r.get("langsmith_url"):
                md_lines.append(f"- **LangSmith Trace:** {r['langsmith_url']}\n")
            if item.get("dnc_retry_verification"):
                md_lines.append(
                    f"- **DNC Subsequent Call Verification:** `{item['dnc_retry_verification']['call_outcome']}` — {item['dnc_retry_verification']['one_line_reason']}\n"
                )
            md_lines.append("\n")

        (RESULTS_DIR / "test_cases_report.md").write_text("".join(md_lines), encoding="utf-8")

    return payload
