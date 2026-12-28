from __future__ import annotations

from typing import Any, Dict, List, Optional

import psycopg
from langchain_core.prompts import ChatPromptTemplate

from app.agents.state import AgentState
from app.db.mongodb import save_agent_decision_log, save_call_transcript
from app.db.postgres import (
    book_technician_slot_atomic,
    find_alternative_open_slots,
    find_available_technician_for_slot,
    promote_from_waiting_list,
    release_visit_slot_if_booked,
    tomorrow_date,
    update_visit_details_and_status,
)
from app.llm import get_chat_model
from app.rag.faq_rag import answer_customer_question_rag
from app.schemas import DecisionReasonOutput

DECISION_REASON_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "You are the Decision Agent for Shramii HomeCare appliance repair.\n"
            "Write a crisp, factual ONE-LINE reason explaining this scheduling outcome and a polite customer response.\n"
            "Facts:\n"
            "- Outcome: {outcome}\n"
            "- Customer: {customer_name} ({visit_id})\n"
            "- Requested Slot: {target_slot}\n"
            "- Assigned Technician: {tech_info}\n"
            "- Waitlist Promotion: {waitlist_info}\n"
            "- Alternatives: {alternatives}\n",
        ),
        ("human", "Generate the one-line decision reason and polite customer message."),
    ]
)


def rag_faq_node(state: AgentState) -> Dict[str, Any]:
    """RAG FAQ node: answers from FAQ & price list, or escalates to human if unknown."""
    extracted = state.get("extracted") or {}
    question = extracted.get("customer_question") or state.get("customer_reply") or ""
    transcript: List[Dict[str, str]] = list(state.get("transcript") or [])

    rag_result = answer_customer_question_rag(question)
    transcript.append({"speaker": "rag_faq_agent", "text": rag_result["answer"]})

    if rag_result["needs_human_handoff"] or not rag_result["found_in_kb"]:
        return {
            "rag_result": rag_result,
            "transcript": transcript,
            "sent_to_human": True,
            "human_handoff_reason": rag_result["reason"],
            "agent_reply": rag_result["answer"],
            "next_step": "human_handoff",
        }

    # Question answered from KB! Only proceed to scheduling if they also explicitly confirmed/rescheduled with a slot.
    if extracted.get("intent") in ("confirm", "reschedule") and extracted.get("preferred_time_slot"):
        return {
            "rag_result": rag_result,
            "transcript": transcript,
            "agent_reply": rag_result["answer"],
            "next_step": "decision_agent",
        }

    # Pure FAQ question answered without needing human
    update_visit_details_and_status(state["visit_id"], "FAQ_ANSWERED", notes=rag_result["reason"])
    save_call_transcript(
        visit_id=state["visit_id"],
        customer_id=state["customer_id"],
        customer_name=state["customer_name"],
        channel=state.get("channel", "text"),
        turns=transcript,
        outcome="FAQ_ANSWERED",
    )
    save_agent_decision_log(
        visit_id=state["visit_id"],
        customer_id=state["customer_id"],
        decision="FAQ_ANSWERED",
        one_line_reason=rag_result["reason"],
        sent_to_human=False,
        human_handoff_reason=None,
        assigned_technician_id=None,
        assigned_slot=None,
        rag_used=True,
        rag_found_in_kb=True,
        langsmith_run_id=state.get("langsmith_run_id"),
    )
    return {
        "rag_result": rag_result,
        "transcript": transcript,
        "final_status": "FAQ_ANSWERED",
        "sent_to_human": False,
        "one_line_reason": rag_result["reason"],
        "agent_reply": rag_result["answer"],
        "next_step": "end",
    }


def _polish_reason_with_llm(
    outcome: str,
    customer_name: str,
    visit_id: str,
    target_slot: str,
    tech_info: str,
    waitlist_info: str,
    alternatives: str,
    default_reason: str,
    default_msg: str,
) -> tuple[str, str]:
    llm = get_chat_model(temperature=0.0)
    if llm is None:
        return default_reason, default_msg
    try:
        structured = llm.with_structured_output(DecisionReasonOutput)
        res: DecisionReasonOutput = (DECISION_REASON_PROMPT | structured).invoke(
            {
                "outcome": outcome,
                "customer_name": customer_name,
                "visit_id": visit_id,
                "target_slot": target_slot,
                "tech_info": tech_info,
                "waitlist_info": waitlist_info,
                "alternatives": alternatives,
            }
        )
        return res.one_line_reason, res.customer_message
    except Exception:
        return default_reason, default_msg


def decision_agent_node(state: AgentState) -> Dict[str, Any]:
    """Node 3: Decision Agent.
    Builds tomorrow's technician schedule in PostgreSQL (never double-booking),
    fills freed slots from the waiting list, gives a one-line reason for every choice,
    and saves transcripts + decision logs to MongoDB.
    """
    visit_id = state["visit_id"]
    customer_id = state["customer_id"]
    customer_name = state["customer_name"]
    visit_date = tomorrow_date()
    original_slot = state["original_slot"]
    call_outcome = state.get("call_outcome", "")
    extracted = state.get("extracted") or {}
    transcript: List[Dict[str, str]] = list(state.get("transcript") or [])

    # Optional deliberate error demo for capturing a failed LangSmith trace
    if state.get("simulate_failure"):
        raise RuntimeError(
            f"Simulated scheduling transaction error on {visit_id}: forced technician double-booking validation failure for LangSmith failed-trace capture."
        )

    assigned_tech_id: Optional[str] = None
    assigned_tech_name: Optional[str] = None
    assigned_slot: Optional[str] = None
    waitlist_promoted_id: Optional[str] = None
    sent_to_human = False
    handoff_reason: Optional[str] = None
    final_status = "PENDING"
    one_line_reason = ""
    agent_reply = ""

    # 1. DNC / Opt-out (Case 8)
    if call_outcome in ("DO_NOT_CALL", "SKIPPED_DNC"):
        release_visit_slot_if_booked(visit_id)
        update_visit_details_and_status(visit_id, "DO_NOT_CALL", notes="Customer opted out of calls.")
        final_status = "DO_NOT_CALL"
        one_line_reason = (
            "Customer opted out ('Do not call me again'); set do_not_call=TRUE and stopped all future outreach."
        )
        agent_reply = state.get("agent_reply") or "Marked Do-Not-Call and stopped outreach."

    # 2. No Answer (Case 2)
    elif call_outcome == "NO_ANSWER":
        update_visit_details_and_status(visit_id, "NO_ANSWER_PENDING", notes="Attempt logged as NO_ANSWER; retry queued.")
        final_status = "NO_ANSWER_PENDING"
        one_line_reason = (
            f"Customer {customer_name} did not answer; logged NO_ANSWER, held no technician slot, and queued SMS + retry."
        )
        agent_reply = state.get("agent_reply") or "No answer logged; retry queued."

    # 3. Wrong Key (Case 1)
    elif call_outcome == "WRONG_KEY":
        update_visit_details_and_status(
            visit_id, "WRONG_KEY_RETRY", notes=f"Invalid DTMF key '{state.get('dtmf_key')}' logged."
        )
        final_status = "WRONG_KEY_RETRY"
        one_line_reason = (
            f"Invalid keypad input '{state.get('dtmf_key')}'; saved WRONG_KEY response and prompted customer to choose 1, 2, or 3."
        )
        agent_reply = state.get("agent_reply") or "Invalid key logged; retry prompt sent."

    # 4. Cancellation (Option 2 OR Case 3 contradiction after pressing 1)
    elif call_outcome in ("CANCELLED", "CANCELLED_AFTER_CONFIRM"):
        freed = release_visit_slot_if_booked(visit_id)
        freed_tech_id = freed[0] if freed else None
        freed_slot = freed[2] if freed else original_slot

        update_visit_details_and_status(
            visit_id,
            "CANCELLED",
            notes=f"Cancelled ({call_outcome}); freed slot {freed_slot}.",
        )
        promo = promote_from_waiting_list(visit_date, freed_slot, preferred_technician_id=freed_tech_id)
        if promo:
            waitlist_promoted_id = promo["promoted_visit_id"]
            final_status = "CANCELLED_AND_WAITLIST_FILLED"
            default_reason = (
                f"Cancelled {visit_id} ({call_outcome}) and promoted {promo['wait_id']} ({promo['customer_name']}) "
                f"into freed {freed_slot} slot with {promo['technician_id']}."
            )
            default_msg = (
                f"Your visit {visit_id} is cancelled. We immediately allocated the freed {freed_slot} slot to "
                f"waiting-list customer {promo['customer_name']} ({promo['wait_id']})."
            )
            one_line_reason, agent_reply = _polish_reason_with_llm(
                call_outcome,
                customer_name,
                visit_id,
                freed_slot,
                f"{promo['technician_id']} ({promo['technician_name']})",
                f"Promoted {promo['wait_id']} -> {promo['promoted_visit_id']}",
                "None",
                default_reason,
                default_msg,
            )
        else:
            final_status = "CANCELLED"
            one_line_reason = (
                f"Cancelled {visit_id} ({call_outcome}) and freed slot {freed_slot}; no matching waiting-list customer remaining."
            )
            agent_reply = f"Your visit {visit_id} has been cancelled and the {freed_slot} slot was released."

    # 5. Confirmed / Rescheduled -> Attempt atomic technician assignment
    else:
        target_slot = extracted.get("preferred_time_slot") or original_slot
        appliance_type = extracted.get("appliance_type") or state.get("appliance_type", "")
        problem = extracted.get("appliance_problem") or state.get("issue_summary")
        landmark = extracted.get("address_landmark") or state.get("address_landmark")

        # Release previous slot held by this visit before re-assigning (e.g. reschedule)
        previous_hold = release_visit_slot_if_booked(visit_id)
        tech = find_available_technician_for_slot(visit_date, target_slot, appliance_type)

        if tech is None:
            # Case 5: Requested slot is already full (3/3 technicians booked)
            open_slots = find_alternative_open_slots(visit_date)
            # Restore previous hold if they were rescheduling from another slot? Keep unconfirmed/reschedule pending
            alt_text = ", ".join(open_slots) if open_slots else "None available tomorrow"
            update_visit_details_and_status(
                visit_id,
                "SLOT_FULL_HUMAN_REVIEW",
                appliance_problem=problem,
                address_landmark=landmark,
                notes=f"Requested {target_slot} full (3/3 technicians busy). Alternatives: {alt_text}.",
            )
            final_status = "SLOT_FULL_ALTERNATIVE_OFFERED"
            sent_to_human = True
            handoff_reason = (
                f"Requested slot {target_slot} is full (all 3 technicians already booked); "
                f"offered alternatives [{alt_text}] and queued human coordinator follow-up."
            )
            default_reason = handoff_reason
            default_msg = (
                f"Sorry {customer_name}, all 3 technicians are already booked for {target_slot} tomorrow. "
                f"Available slots are: {alt_text}. I am also flagging a human coordinator to confirm your preferred alternative."
            )
            one_line_reason, agent_reply = _polish_reason_with_llm(
                "SLOT_FULL",
                customer_name,
                visit_id,
                target_slot,
                "None (3/3 booked)",
                "None",
                alt_text,
                default_reason,
                default_msg,
            )
        else:
            source = "RESCHEDULED_BOOKING" if call_outcome == "RESCHEDULE_REQUESTED" else "CONFIRMED_BOOKING"
            default_reason = (
                f"Booked {tech['technician_id']} ({tech['name']}) for {visit_id} in {target_slot} "
                f"({appliance_type} at {landmark})."
            )
            try:
                book_technician_slot_atomic(
                    technician_id=tech["technician_id"],
                    visit_date=visit_date,
                    time_slot=target_slot,
                    visit_id=visit_id,
                    customer_id=customer_id,
                    source=source,
                    decision_reason=default_reason,
                )
            except psycopg.errors.UniqueViolation:
                # Defensive DB-level double-booking guard
                final_status = "SLOT_CONFLICT_BLOCKED"
                sent_to_human = True
                handoff_reason = f"Prevented duplicate booking for {tech['technician_id']} at {target_slot}."
                one_line_reason = handoff_reason
                agent_reply = "That slot was just taken; transferring to a coordinator to pick the next open slot."
            else:
                assigned_tech_id = tech["technician_id"]
                assigned_tech_name = tech["name"]
                assigned_slot = target_slot
                final_status = "RESCHEDULED_CONFIRMED" if call_outcome == "RESCHEDULE_REQUESTED" else "CONFIRMED"
                update_visit_details_and_status(
                    visit_id,
                    final_status,
                    appliance_problem=problem,
                    address_landmark=landmark,
                    notes=default_reason,
                )

                # If customer rescheduled OUT of an earlier booked slot, backfill freed slot from waiting list
                promo_text = "None"
                if previous_hold and previous_hold[2] != target_slot:
                    promo = promote_from_waiting_list(visit_date, previous_hold[2], preferred_technician_id=previous_hold[0])
                    if promo:
                        waitlist_promoted_id = promo["promoted_visit_id"]
                        promo_text = f"Promoted {promo['wait_id']} into freed {previous_hold[2]} slot."

                default_msg = (
                    f"Confirmed! Technician {assigned_tech_name} ({assigned_tech_id}) is scheduled for tomorrow "
                    f"({visit_date}) between {assigned_slot} near {landmark}."
                )
                one_line_reason, agent_reply = _polish_reason_with_llm(
                    final_status,
                    customer_name,
                    visit_id,
                    target_slot,
                    f"{assigned_tech_id} ({assigned_tech_name})",
                    promo_text,
                    "None",
                    default_reason,
                    default_msg,
                )

    transcript.append({"speaker": "decision_agent", "text": agent_reply})

    save_call_transcript(
        visit_id=visit_id,
        customer_id=customer_id,
        customer_name=customer_name,
        channel=state.get("channel", "text"),
        turns=transcript,
        outcome=final_status,
    )
    save_agent_decision_log(
        visit_id=visit_id,
        customer_id=customer_id,
        decision=final_status,
        one_line_reason=one_line_reason,
        sent_to_human=sent_to_human,
        human_handoff_reason=handoff_reason,
        assigned_technician_id=assigned_tech_id,
        assigned_slot=assigned_slot,
        waitlist_promoted_visit_id=waitlist_promoted_id,
        rag_used=bool(state.get("rag_result")),
        rag_found_in_kb=(state.get("rag_result") or {}).get("found_in_kb"),
        langsmith_run_id=state.get("langsmith_run_id"),
        metadata={
            "call_outcome": call_outcome,
            "extracted": extracted,
        },
    )

    return {
        "transcript": transcript,
        "final_status": final_status,
        "assigned_technician_id": assigned_tech_id,
        "assigned_technician_name": assigned_tech_name,
        "assigned_slot": assigned_slot,
        "waitlist_promoted_visit_id": waitlist_promoted_id,
        "sent_to_human": sent_to_human,
        "human_handoff_reason": handoff_reason,
        "one_line_reason": one_line_reason,
        "agent_reply": agent_reply,
        "next_step": "end",
    }
