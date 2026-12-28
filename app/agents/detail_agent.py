from __future__ import annotations

import re
from typing import Any, Dict, List

from langchain_core.prompts import ChatPromptTemplate

from app.agents.state import AgentState
from app.config import get_settings
from app.db.mongodb import save_extracted_json
from app.db.postgres import set_customer_do_not_call
from app.llm import get_chat_model
from app.schemas import DetailExtraction

DETAIL_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "You are the Detail Agent for Shramii HomeCare appliance repair.\n"
            "Your job is to inspect the customer's follow-up reply (in Hindi, Hinglish, or English) and extract a strict JSON object.\n\n"
            "Existing Booking Context:\n"
            "- Customer: {customer_name}\n"
            "- Initial IVR Choice: {call_outcome}\n"
            "- Booked Appliance: {appliance_type}\n"
            "- Booked Problem: {issue_summary}\n"
            "- Booked Landmark: {address_landmark}\n"
            "- Original Slot: {original_slot}\n\n"
            "Available 2-hour Slots ONLY: 09:00-11:00, 11:00-13:00, 14:00-16:00, 16:00-18:00.\n\n"
            "CRITICAL EXTRACTION RULES:\n"
            "1. URGENT SAFETY (`is_urgent_safety=true`, `intent='urgent_safety'`): If the customer mentions burning smell, "
            "smoke, sparks, fire, shock, or gas leak (e.g. 'burning smell', 'jalne ki badboo', 'dhuan'), flag immediately!\n"
            "2. DO NOT CALL (`do_not_call=true`, `intent='opt_out'`): If the customer asks not to be called again.\n"
            "3. CONTRADICTION / CANCEL (`intent='cancel'`): Even if they pressed 1 to confirm, if their reply says they will not "
            "be home or wants to cancel (e.g. 'Actually, I will not be home'), set `intent='cancel'`!\n"
            "4. QUESTIONS (`intent='question'`, `customer_question=...`): If they ask a question like 'How much will the repair cost?' "
            "or ask about warranty/visiting fee/prices, extract `customer_question` and set `intent='question'`.\n"
            "5. VAGUE / AMBIGUOUS TIME (`is_ambiguous=true`, `intent='unclear'`, `preferred_time_slot=null`): If the customer uses "
            "uncertain/vague phrases without committing to a standard slot (e.g. 'Come sometime after lunch, maybe', 'dopahar ko dekhte hain'), "
            "do NOT force-map it! Keep `preferred_time_slot=null`, copy phrase to `raw_time_expression`, and set `is_ambiguous=true`.\n"
            "6. CLEAR CONFIRM / RESCHEDULE: Map clear Hindi/English times ('subah 9 se 11' -> '09:00-11:00', '11 to 1' -> '11:00-13:00', "
            "'2 to 4' / '2 se 4' -> '14:00-16:00', '4 to 6' / 'sham 4 se 6' -> '16:00-18:00'). If they confirm without giving a new slot, "
            "inherit `{original_slot}` ONLY when they clearly confirmed without vagueness or cancellation.",
        ),
        ("human", "Customer reply: {customer_reply}"),
    ]
)


def _deterministic_detail_fallback(state: AgentState, reply: str) -> DetailExtraction:
    text = reply.strip()
    lower = text.lower()
    has_devanagari = any("\u0900" <= c <= "\u097f" for c in text)
    hinglish_markers = ["nahi", "baje", "sham", "subah", "paani", "kar", "raha", "rahi", "ke paas", "ke samne", "mat", "kharcha"]
    lang = "hi" if has_devanagari else ("hinglish" if any(m in lower for m in hinglish_markers) else "en")

    # Detect appliance
    appliance = state.get("appliance_type", "Unknown")
    if "ac" in lower or "air condition" in lower:
        appliance = "AC"
    elif "washing" in lower or "washer" in lower:
        appliance = "Washing Machine"
    elif "fridge" in lower or "refrigerator" in lower or "फ्रीज" in text:
        appliance = "Refrigerator"
    elif "microwave" in lower or "माइक्रोवेव" in text:
        appliance = "Microwave"
    elif "ro" in re.findall(r"\b\w+\b", lower) or "purifier" in lower:
        appliance = "RO Purifier"

    # Case 8: Opt-out
    if any(p in lower for p in ["do not call", "don't call", "stop calling", "call mat karna", "कॉल मत करना"]):
        return DetailExtraction(
            language=lang,
            intent="opt_out",
            appliance_type=appliance if appliance in {"AC", "Washing Machine", "Refrigerator", "Microwave", "RO Purifier"} else "Unknown",
            do_not_call=True,
            confidence=0.99,
        )

    # Case 6: Urgent safety
    if any(p in lower for p in ["burning smell", "burning", "smoke", "spark", "shock", "gas leak", "बदबू", "धुआं", "badboo", "dhuan", "jalne"]):
        return DetailExtraction(
            language=lang,
            intent="urgent_safety",
            appliance_type=appliance if appliance in {"AC", "Washing Machine", "Refrigerator", "Microwave", "RO Purifier"} else "Unknown",
            appliance_problem=text,
            address_landmark=state.get("address_landmark"),
            is_urgent_safety=True,
            urgency_reason="Customer reported burning smell / electrical smoke hazard; requires immediate human escalation.",
            confidence=0.98,
        )

    # Case 3: Contradiction / Cancellation
    if any(p in lower for p in ["will not be home", "won't be home", "not at home", "not be available", "cancel", "ghar pe nahi", "ghar par nahi"]):
        return DetailExtraction(
            language=lang,
            intent="cancel",
            appliance_type=appliance if appliance in {"AC", "Washing Machine", "Refrigerator", "Microwave", "RO Purifier"} else "Unknown",
            appliance_problem=state.get("issue_summary"),
            address_landmark=state.get("address_landmark"),
            preferred_time_slot=None,
            confidence=0.97,
        )

    # Case 7: Question for RAG
    if "?" in text or any(p in lower for p in ["how much", "cost", "price", "charge", "fee", "warranty", "kitna", "kharcha"]):
        return DetailExtraction(
            language=lang,
            intent="question",
            appliance_type=appliance if appliance in {"AC", "Washing Machine", "Refrigerator", "Microwave", "RO Purifier"} else "Unknown",
            appliance_problem=state.get("issue_summary"),
            address_landmark=state.get("address_landmark"),
            customer_question=text,
            confidence=0.96,
        )

    # Case 4: Vague / ambiguous time
    if any(p in lower for p in ["maybe", "sometime", "after lunch", "anytime", "not sure", "dekhte", "shayad", "around"]):
        return DetailExtraction(
            language=lang,
            intent="unclear",
            appliance_type=appliance if appliance in {"AC", "Washing Machine", "Refrigerator", "Microwave", "RO Purifier"} else "Unknown",
            appliance_problem=state.get("issue_summary"),
            address_landmark=state.get("address_landmark"),
            preferred_time_slot=None,
            raw_time_expression=text,
            is_ambiguous=True,
            ambiguity_reason=f"Ambiguous time expression ('{text}') without confirmed 2-hour slot.",
            confidence=0.89,
        )

    # Parse explicit slot
    slot = None
    raw_time = None
    if any(p in lower for p in ["09:00", "9 to 11", "9-11", "9 se 11", "9 से 11", "morning early"]):
        slot = "09:00-11:00"
        raw_time = "09:00-11:00"
    elif any(p in lower for p in ["11:00", "11 to 1", "11-13", "11 to 13", "11 se 1", "11 से 1", "11 am"]):
        slot = "11:00-13:00"
        raw_time = "11:00-13:00"
    elif any(p in lower for p in ["14:00", "2 to 4", "2-4", "2 se 4", "14 to 16", "2 pm", "2 से 4"]):
        slot = "14:00-16:00"
        raw_time = "14:00-16:00"
    elif any(p in lower for p in ["16:00", "4 to 6", "4-6", "4 se 6", "16 to 18", "4 pm", "4 से 6"]):
        slot = "16:00-18:00"
        raw_time = "16:00-18:00"
    elif state.get("call_outcome") == "CONFIRMED":
        slot = state.get("original_slot")
        raw_time = slot

    intent = "reschedule" if state.get("call_outcome") == "RESCHEDULE_REQUESTED" else "confirm"
    return DetailExtraction(
        language=lang,
        intent=intent,
        appliance_type=appliance if appliance in {"AC", "Washing Machine", "Refrigerator", "Microwave", "RO Purifier"} else "Unknown",
        appliance_problem=text if len(text) > 10 else state.get("issue_summary"),
        address_landmark=state.get("address_landmark"),
        preferred_time_slot=slot,
        raw_time_expression=raw_time,
        confidence=0.92,
    )


def detail_agent_node(state: AgentState) -> Dict[str, Any]:
    """Node 2: Detail Agent.
    Accepts Hindi/Hinglish/English free text or speech transcript and converts to structured JSON
    via LangChain structured output. Routes safety, questions, ambiguity, cancellations, or scheduling.
    """
    settings = get_settings()
    visit_id = state["visit_id"]
    customer_id = state["customer_id"]
    customer_reply = (state.get("customer_reply") or "").strip()
    transcript: List[Dict[str, str]] = list(state.get("transcript") or [])

    if customer_reply:
        transcript.append({"speaker": "customer", "text": customer_reply})

    if not customer_reply:
        # Customer pressed 1 and gave no extra overrides -> confirm existing visit details
        extracted = DetailExtraction(
            language="en",
            intent="confirm" if state.get("call_outcome") == "CONFIRMED" else "unclear",
            appliance_type=state.get("appliance_type", "Unknown")
            if state.get("appliance_type") in {"AC", "Washing Machine", "Refrigerator", "Microwave", "RO Purifier"}
            else "Unknown",
            appliance_problem=state.get("issue_summary"),
            address_landmark=state.get("address_landmark"),
            preferred_time_slot=state.get("original_slot")
            if state.get("original_slot") in {"09:00-11:00", "11:00-13:00", "14:00-16:00", "16:00-18:00"}
            else None,
            raw_time_expression=state.get("original_slot"),
            is_ambiguous=(state.get("call_outcome") == "RESCHEDULE_REQUESTED"),
            ambiguity_reason="Customer pressed 3 to reschedule but provided no preferred slot."
            if state.get("call_outcome") == "RESCHEDULE_REQUESTED"
            else None,
            confidence=0.95,
        )
        model_used = "existing-booking-confirmation"
    else:
        llm = get_chat_model(temperature=0.0)
        if llm is not None:
            try:
                structured_llm = llm.with_structured_output(DetailExtraction)
                chain = DETAIL_PROMPT | structured_llm
                extracted = chain.invoke(
                    {
                        "customer_name": state["customer_name"],
                        "call_outcome": state.get("call_outcome", "CONFIRMED"),
                        "appliance_type": state.get("appliance_type", "Unknown"),
                        "issue_summary": state.get("issue_summary", ""),
                        "address_landmark": state.get("address_landmark", ""),
                        "original_slot": state.get("original_slot", ""),
                        "customer_reply": customer_reply,
                    }
                )
                model_used = settings.gemini_model
            except Exception:
                extracted = _deterministic_detail_fallback(state, customer_reply)
                model_used = "deterministic-fallback"
        else:
            extracted = _deterministic_detail_fallback(state, customer_reply)
            model_used = "deterministic-fallback"

    extracted_dict = extracted.model_dump()
    save_extracted_json(
        visit_id=visit_id,
        customer_id=customer_id,
        raw_reply=customer_reply or None,
        extracted=extracted_dict,
        model_name=model_used,
    )

    # Conditional Routing Evaluation
    # 1. Opt-out / Do Not Call (Case 8)
    if extracted.do_not_call or extracted.intent == "opt_out":
        set_customer_do_not_call(customer_id, visit_id)
        reply_msg = "Understood. We have marked your profile as Do-Not-Call and cancelled further automated calls."
        transcript.append({"speaker": "detail_agent", "text": reply_msg})
        return {
            "call_outcome": "DO_NOT_CALL",
            "extracted": extracted_dict,
            "transcript": transcript,
            "agent_reply": reply_msg,
            "next_step": "decision_agent",
        }

    # 2. Urgent Safety Hazard (Case 6: burning smell)
    if extracted.is_urgent_safety or extracted.intent == "urgent_safety":
        reason = extracted.urgency_reason or "Customer reported urgent safety hazard (burning smell/smoke)."
        reply_msg = (
            "URGENT SAFETY NOTICE: Please switch off your appliance and main MCB power breaker immediately! "
            "I am escalating your case right now to a human senior engineer."
        )
        transcript.append({"speaker": "detail_agent", "text": reply_msg})
        return {
            "extracted": extracted_dict,
            "transcript": transcript,
            "sent_to_human": True,
            "human_handoff_reason": reason,
            "agent_reply": reply_msg,
            "next_step": "human_handoff",
        }

    # 3. Customer Question -> RAG FAQ Node (Case 7)
    if extracted.intent == "question" or extracted.customer_question:
        question = extracted.customer_question or customer_reply
        extracted_dict["customer_question"] = question
        note = f"Routing customer question to FAQ & Price List RAG: '{question}'"
        transcript.append({"speaker": "detail_agent", "text": note})
        return {
            "extracted": extracted_dict,
            "transcript": transcript,
            "next_step": "rag_faq",
        }

    # 4. Contradiction / Cancellation (Case 3: pressed 1, then "Actually, I will not be home")
    if extracted.intent == "cancel":
        reply_msg = (
            "Got it — even though option 1 was pressed earlier, we noted you will not be home. "
            "Cancelling tomorrow's booking and releasing the slot to our waiting list."
        )
        transcript.append({"speaker": "detail_agent", "text": reply_msg})
        return {
            "call_outcome": "CANCELLED_AFTER_CONFIRM",
            "extracted": extracted_dict,
            "transcript": transcript,
            "agent_reply": reply_msg,
            "next_step": "decision_agent",
        }

    # 5. Ambiguous / Vague Reply (Case 4: "Come sometime after lunch, maybe")
    if extracted.is_ambiguous or extracted.intent == "unclear" or extracted.preferred_time_slot is None:
        reason = (
            extracted.ambiguity_reason
            or f"Unclear time slot preference ('{extracted.raw_time_expression or customer_reply}'); cannot confirm technician slot."
        )
        reply_msg = (
            "Your preferred timing is a bit unclear, and we want to make sure a technician does not arrive when you are unavailable. "
            "Let me pass this to a human coordinator to confirm an exact slot with you."
        )
        transcript.append({"speaker": "detail_agent", "text": reply_msg})
        return {
            "extracted": extracted_dict,
            "transcript": transcript,
            "sent_to_human": True,
            "human_handoff_reason": reason,
            "agent_reply": reply_msg,
            "next_step": "human_handoff",
        }

    # 6. Clear Confirm or Reschedule -> Decision Agent
    reply_msg = (
        f"Collected details ({extracted.language}): {extracted.appliance_type} — "
        f"{extracted.appliance_problem or state.get('issue_summary')}, landmark '{extracted.address_landmark or state.get('address_landmark')}', "
        f"slot {extracted.preferred_time_slot}. Passing to Decision Agent for scheduling."
    )
    transcript.append({"speaker": "detail_agent", "text": reply_msg})
    return {
        "extracted": extracted_dict,
        "transcript": transcript,
        "agent_reply": reply_msg,
        "next_step": "decision_agent",
    }
