from __future__ import annotations

from typing import Any, Dict, List

from app.agents.state import AgentState
from app.db.mongodb import save_agent_decision_log, save_call_transcript
from app.db.postgres import release_visit_slot_if_booked, update_visit_details_and_status


def human_handoff_node(state: AgentState) -> Dict[str, Any]:
    """Human Handoff node: escalates urgent safety, unclear slots, or unknown RAG questions."""
    visit_id = state["visit_id"]
    customer_id = state["customer_id"]
    customer_name = state["customer_name"]
    extracted = state.get("extracted") or {}
    rag_result = state.get("rag_result")
    transcript: List[Dict[str, str]] = list(state.get("transcript") or [])

    reason = (
        state.get("human_handoff_reason")
        or (rag_result or {}).get("reason")
        or "Escalated to human coordinator for manual review."
    )
    is_urgent = bool(extracted.get("is_urgent_safety"))

    release_visit_slot_if_booked(visit_id)
    new_status = "URGENT_HUMAN_HANDOFF" if is_urgent else "HUMAN_HANDOFF"
    urgency_flag = "URGENT" if is_urgent else "NORMAL"

    update_visit_details_and_status(
        visit_id=visit_id,
        status=new_status,
        appliance_problem=extracted.get("appliance_problem"),
        address_landmark=extracted.get("address_landmark"),
        urgency=urgency_flag,
        notes=reason,
    )

    handoff_msg = state.get("agent_reply") or (
        f"I have escalated {visit_id} ({customer_name}) to a human specialist. Reason: {reason}"
    )
    transcript.append(
        {
            "speaker": "human_handoff",
            "text": f"[ESCALATED TO HUMAN QUEUE | priority={urgency_flag}] {handoff_msg}",
        }
    )

    save_call_transcript(
        visit_id=visit_id,
        customer_id=customer_id,
        customer_name=customer_name,
        channel=state.get("channel", "text"),
        turns=transcript,
        outcome=new_status,
    )
    save_agent_decision_log(
        visit_id=visit_id,
        customer_id=customer_id,
        decision=new_status,
        one_line_reason=reason,
        sent_to_human=True,
        human_handoff_reason=reason,
        assigned_technician_id=None,
        assigned_slot=None,
        rag_used=bool(rag_result),
        rag_found_in_kb=(rag_result or {}).get("found_in_kb") if rag_result else None,
        langsmith_run_id=state.get("langsmith_run_id"),
        metadata={
            "urgency": urgency_flag,
            "extracted": extracted,
            "rag_result": rag_result,
        },
    )

    return {
        "transcript": transcript,
        "final_status": new_status,
        "sent_to_human": True,
        "human_handoff_reason": reason,
        "one_line_reason": reason,
        "agent_reply": handoff_msg,
        "next_step": "end",
    }
