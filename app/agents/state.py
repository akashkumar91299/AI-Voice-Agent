from __future__ import annotations

from typing import Any, Dict, List, Optional, TypedDict


class AgentState(TypedDict, total=False):
    # Booking context
    visit_id: str
    customer_id: str
    customer_name: str
    customer_phone: str
    visit_date: str
    original_slot: str
    appliance_type: str
    issue_summary: str
    address_landmark: str
    do_not_call: bool

    # Call inputs
    channel: str
    attempt_number: int
    dtmf_key: Optional[str]
    no_answer: bool
    customer_reply: Optional[str]
    simulate_failure: bool

    # Runtime progress & outputs
    call_outcome: str
    transcript: List[Dict[str, str]]
    extracted: Optional[Dict[str, Any]]
    rag_result: Optional[Dict[str, Any]]

    # Scheduling / Handoff results
    final_status: str
    assigned_technician_id: Optional[str]
    assigned_technician_name: Optional[str]
    assigned_slot: Optional[str]
    waitlist_promoted_visit_id: Optional[str]
    sent_to_human: bool
    human_handoff_reason: Optional[str]
    one_line_reason: str
    agent_reply: str
    next_step: str
    langsmith_run_id: Optional[str]
