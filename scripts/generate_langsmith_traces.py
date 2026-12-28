#!/usr/bin/env python3
"""Generate 1 live Successful LangSmith trace + 1 live Failed LangSmith trace, then run all 8 test cases with Gemini."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from langsmith import Client as LangSmithClient

from app.agents.graph import run_voice_agent_simulation
from app.db.mongodb import reset_mongo_collections
from app.db.postgres import reset_and_seed_mock_data
from app.llm import configure_langsmith_env, has_live_gemini_key, has_live_langsmith_key
from app.schemas import SimulationRequest
from app.services.runner import RESULTS_DIR, run_all_8_test_cases


def main() -> None:
    configure_langsmith_env()
    print(f"Live Gemini key detected: {has_live_gemini_key()}")
    print(f"Live LangSmith key detected: {has_live_langsmith_key()}")

    reset_and_seed_mock_data()
    reset_mongo_collections()

    # 1. Successful Trace (Hindi confirmation via Gemini 2.5 Flash -> Postgres + MongoDB)
    success_res = run_voice_agent_simulation(
        SimulationRequest(
            visit_id="VIS-001",
            dtmf_key="1",
            customer_reply="मेरा AC ठंडा नहीं कर रहा है, पता शांति नगर मंदिर के पास है, सुबह 9 से 11 बजे आ जाइए।",
            channel="voice",
            run_name="shramii-successful-trace-hindi-confirm",
        )
    )

    # 2. Failed Trace (Intentional scheduling conflict exception captured in LangSmith)
    failed_run_id = None
    failed_url = None
    failed_error = None
    try:
        run_voice_agent_simulation(
            SimulationRequest(
                visit_id="VIS-002",
                dtmf_key="1",
                customer_reply="Washing machine drum is stuck, Green Park Metro Gate 2, 9 to 11 AM.",
                channel="voice",
                run_name="shramii-failed-trace-slot-conflict-error",
                simulate_failure=True,
            )
        )
    except Exception as exc:
        failed_error = str(exc)

    if has_live_langsmith_key():
        client = LangSmithClient()
        client.flush()
        try:
            runs = list(
                client.list_runs(
                    project_name=None,
                    filter='eq(name, "shramii-failed-trace-slot-conflict-error")',
                    limit=1,
                )
            )
            if runs:
                failed_run_id = str(runs[0].id)
                failed_url = getattr(runs[0], "url", None)
        except Exception as exc:
            print("Note reading failed run URL from LangSmith:", exc)

    traces_summary = {
        "successful_trace": {
            "run_name": "shramii-successful-trace-hindi-confirm",
            "run_id": success_res.langsmith_run_id,
            "url": success_res.langsmith_url,
            "status": success_res.final_status,
            "one_line_reason": success_res.one_line_reason,
        },
        "failed_trace": {
            "run_name": "shramii-failed-trace-slot-conflict-error",
            "run_id": failed_run_id,
            "url": failed_url,
            "error": failed_error,
        },
    }

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    (RESULTS_DIR / "langsmith_traces.json").write_text(
        json.dumps(traces_summary, indent=2), encoding="utf-8"
    )
    print("\n=== LangSmith Trace Summary ===")
    print(json.dumps(traces_summary, indent=2))

    # Now execute all 8 test cases with live Gemini + LangSmith
    print("\n=== Running all 8 Test Cases with Live LLM ===")
    out = run_all_8_test_cases(save_files=True)
    print(f"Saved results for {len(out['test_cases'])} test cases!")


if __name__ == "__main__":
    main()
