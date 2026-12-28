#!/usr/bin/env python3
"""CLI Simulator & Verification Runner for Shramii HomeCare Voice AI Agent."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.agents.graph import get_graph_mermaid, run_voice_agent_simulation
from app.db.mongodb import find_cases_sent_to_human, get_sample_saved_document, reset_mongo_collections
from app.db.postgres import get_tomorrows_schedule_by_technician, reset_and_seed_mock_data
from app.llm import has_live_gemini_key, has_live_langsmith_key
from app.schemas import SimulationRequest
from app.services.runner import run_all_8_test_cases, run_tomorrow_10_visit_batch


def cmd_interactive() -> None:
    print("\n=== Shramii HomeCare Voice AI Agent — Interactive Text Simulator ===")
    print(f"Gemini Live: {has_live_gemini_key()} | LangSmith Live: {has_live_langsmith_key()}")
    visit_id = input("Enter Visit ID (default VIS-001): ").strip() or "VIS-001"
    no_ans = input("Simulate No Answer? (y/N): ").strip().lower() == "y"
    dtmf = None
    reply = None
    if not no_ans:
        print("\nCalling Agent says: 'Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.'")
        dtmf = input("Enter DTMF key (1, 2, 3, 7, or leave blank for voice text): ").strip() or None
        if dtmf != "2":
            reply = input("Customer speech/text reply (Hindi/Hinglish/English, optional): ").strip() or None

    res = run_voice_agent_simulation(
        SimulationRequest(
            visit_id=visit_id,
            dtmf_key=dtmf,
            no_answer=no_ans,
            customer_reply=reply,
            channel="cli",
        )
    )
    print("\n--- Transcript ---")
    for turn in res.transcript:
        print(f"[{turn['speaker']}] {turn['text']}")
    print("\n--- Decision ---")
    print(json.dumps(res.model_dump(exclude={"transcript"}), indent=2, default=str))


def main() -> None:
    parser = argparse.ArgumentParser(description="Voice AI Agent CLI Runner")
    parser.add_argument(
        "mode",
        choices=["seed", "batch", "tests", "interactive", "mermaid", "db-demo"],
        help="Execution mode",
    )
    args = parser.parse_args()

    if args.mode == "seed":
        info = reset_and_seed_mock_data()
        reset_mongo_collections()
        print("Seeded mock scenario:", json.dumps(info, indent=2))
    elif args.mode == "batch":
        out = run_tomorrow_10_visit_batch()
        print(json.dumps(out, indent=2, default=str))
    elif args.mode == "tests":
        out = run_all_8_test_cases(save_files=True)
        print(f"Ran {len(out['test_cases'])} test cases. Double-booking blocked: {out['double_booking_constraint_check']}")
        for tc in out["test_cases"]:
            r = tc["result"]
            print(f"  Case {tc['case_number']}: {tc['title']} -> {r['final_status']} | human={r['sent_to_human']} | {r['one_line_reason']}")
    elif args.mode == "interactive":
        cmd_interactive()
    elif args.mode == "mermaid":
        print(get_graph_mermaid())
    elif args.mode == "db-demo":
        print("=== PostgreSQL: Tomorrow's Schedule by Technician ===")
        print(json.dumps(get_tomorrows_schedule_by_technician(), indent=2, default=str))
        print("\n=== MongoDB: Sample Saved Document ===")
        print(json.dumps(get_sample_saved_document(), indent=2, default=str))
        print("\n=== MongoDB: Query Finding Cases Sent to Human ({'sent_to_human': true}) ===")
        print(json.dumps(find_cases_sent_to_human(), indent=2, default=str))


if __name__ == "__main__":
    main()
