from __future__ import annotations

import re
from typing import Any, Dict, List

from app.agents.state import AgentState
from app.db.postgres import log_call_response, set_customer_do_not_call

DNC_PATTERNS = [
    r"\bdo not call\b",
    r"\bdon'?t call\b",
    r"\bstop calling\b",
    r"\bnever call\b",
    r"\bcall mat karna\b",
    r"\bdobara call mat\b",
    r"\bकॉल मत करना\b",
    r"\bफ़ोन मत करना\b",
]


def _is_dnc_phrase(text: str | None) -> bool:
    if not text:
        return False
    lower = text.lower()
    return any(re.search(pat, lower) for pat in DNC_PATTERNS)


def calling_agent_node(state: AgentState) -> Dict[str, Any]:
    """Node 1: Calling Agent.
    Prompts customer: 'Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.'
    Logs EVERY response (1, 2, 3, wrong key, no answer, DNC) into PostgreSQL call_responses.
    """
    visit_id = state["visit_id"]
    customer_id = state["customer_id"]
    customer_name = state["customer_name"]
    visit_date = state["visit_date"]
    original_slot = state["original_slot"]
    appliance_type = state["appliance_type"]
    attempt_number = state.get("attempt_number", 1)
    dtmf_key = (state.get("dtmf_key") or "").strip() or None
    no_answer = bool(state.get("no_answer", False))
    customer_reply = (state.get("customer_reply") or "").strip() or None

    transcript: List[Dict[str, str]] = list(state.get("transcript") or [])

    # Respect existing Do-Not-Call flag immediately
    if state.get("do_not_call"):
        msg = f"Call skipped: {customer_name} has Do-Not-Call enabled."
        transcript.append({"speaker": "system", "text": msg})
        log_call_response(visit_id, customer_id, attempt_number, None, "SKIPPED_DNC", None, msg)
        return {
            "call_outcome": "SKIPPED_DNC",
            "final_status": "DO_NOT_CALL",
            "transcript": transcript,
            "agent_reply": msg,
            "one_line_reason": "Skipped call because customer previously opted out (do_not_call=TRUE).",
            "next_step": "decision_agent",
        }

    ivr_prompt = (
        f"Hello {customer_name}, this is Shramii HomeCare calling regarding your {appliance_type} repair visit "
        f"tomorrow ({visit_date}, {original_slot}). "
        "Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule."
    )
    transcript.append({"speaker": "calling_agent", "text": ivr_prompt})

    # Immediate DNC utterance before or instead of keypad
    if _is_dnc_phrase(customer_reply) and dtmf_key is None:
        transcript.append({"speaker": "customer", "text": customer_reply})
        reply_msg = (
            "Understood. We have added your number to our Do-Not-Call list immediately and will not call you again."
        )
        transcript.append({"speaker": "calling_agent", "text": reply_msg})
        set_customer_do_not_call(customer_id, visit_id)
        log_call_response(visit_id, customer_id, attempt_number, None, "DO_NOT_CALL", customer_reply, reply_msg)
        return {
            "call_outcome": "DO_NOT_CALL",
            "transcript": transcript,
            "agent_reply": reply_msg,
            "next_step": "decision_agent",
        }

    # Case 2: No answer
    if no_answer or (dtmf_key is None and customer_reply is None):
        transcript.append({"speaker": "customer", "text": "[NO ANSWER / RING TIMEOUT]"})
        reply_msg = (
            f"Customer {customer_name} did not answer attempt #{attempt_number}. "
            "Saved NO_ANSWER and queued SMS reminder + callback retry."
        )
        transcript.append({"speaker": "calling_agent", "text": reply_msg})
        log_call_response(visit_id, customer_id, attempt_number, None, "NO_ANSWER", None, reply_msg)
        return {
            "call_outcome": "NO_ANSWER",
            "transcript": transcript,
            "agent_reply": reply_msg,
            "next_step": "decision_agent",
        }

    # Record customer DTMF if present
    if dtmf_key is not None:
        transcript.append({"speaker": "customer", "text": f"[Pressed DTMF key: {dtmf_key}]"})

    if dtmf_key == "1":
        reply_msg = (
            "Thank you for pressing 1 to confirm tomorrow's visit. "
            "Please share or confirm your appliance problem, address landmark, and preferred time slot (in Hindi or English)."
        )
        transcript.append({"speaker": "calling_agent", "text": reply_msg})
        log_call_response(visit_id, customer_id, attempt_number, "1", "CONFIRMED_KEY", customer_reply, reply_msg)
        return {
            "call_outcome": "CONFIRMED",
            "transcript": transcript,
            "agent_reply": reply_msg,
            "next_step": "detail_agent",
        }

    if dtmf_key == "2":
        reply_msg = (
            "You pressed 2 to cancel tomorrow's visit. We have cancelled your booking and will offer the freed slot to our waiting list."
        )
        transcript.append({"speaker": "calling_agent", "text": reply_msg})
        log_call_response(visit_id, customer_id, attempt_number, "2", "CANCELLED", customer_reply, reply_msg)
        return {
            "call_outcome": "CANCELLED",
            "transcript": transcript,
            "agent_reply": reply_msg,
            "next_step": "decision_agent",
        }

    if dtmf_key == "3":
        reply_msg = (
            "You pressed 3 to reschedule tomorrow's visit. "
            "Please state your appliance problem, address landmark, and preferred slot "
            "(09:00-11:00, 11:00-13:00, 14:00-16:00, or 16:00-18:00) in Hindi or English."
        )
        transcript.append({"speaker": "calling_agent", "text": reply_msg})
        log_call_response(visit_id, customer_id, attempt_number, "3", "RESCHEDULE_REQUESTED", customer_reply, reply_msg)
        return {
            "call_outcome": "RESCHEDULE_REQUESTED",
            "transcript": transcript,
            "agent_reply": reply_msg,
            "next_step": "detail_agent",
        }

    # Case 1: Wrong key (e.g., pressed 7)
    if dtmf_key is not None:
        reply_msg = (
            f"You pressed '{dtmf_key}', which is not a valid option. "
            "Please press 1 to confirm tomorrow's visit, 2 to cancel, or 3 to reschedule."
        )
        transcript.append({"speaker": "calling_agent", "text": reply_msg})
        log_call_response(visit_id, customer_id, attempt_number, dtmf_key, "WRONG_KEY", customer_reply, reply_msg)
        # If customer also spoke a follow-up (e.g. a question or DNC), route to detail_agent; else decision_agent
        next_node = "detail_agent" if customer_reply else "decision_agent"
        return {
            "call_outcome": "WRONG_KEY",
            "transcript": transcript,
            "agent_reply": reply_msg,
            "next_step": next_node,
        }

    # Free-text / voice reply directly without DTMF key (e.g. voice simulation)
    reply_msg = "Thanks, I am listening. Let me note down your appliance details and request."
    transcript.append({"speaker": "calling_agent", "text": reply_msg})
    log_call_response(visit_id, customer_id, attempt_number, None, "VOICE_FREE_TEXT", customer_reply, reply_msg)
    return {
        "call_outcome": "RESCHEDULE_REQUESTED",
        "transcript": transcript,
        "agent_reply": reply_msg,
        "next_step": "detail_agent",
    }
