from __future__ import annotations

from typing import Literal, Optional, List, Dict, Any
from pydantic import BaseModel, Field

VALID_TIME_SLOTS: List[str] = [
    "09:00-11:00",
    "11:00-13:00",
    "14:00-16:00",
    "16:00-18:00",
]


class DetailExtraction(BaseModel):
    """Structured output schema produced by the Detail Agent (matches finetuning_samples.jsonl)."""

    language: Literal["hi", "en", "hinglish"] = Field(
        description="Primary language of customer utterance: hi, en, or hinglish."
    )
    intent: Literal[
        "confirm",
        "cancel",
        "reschedule",
        "question",
        "opt_out",
        "urgent_safety",
        "unclear",
    ] = Field(description="Resolved intent from the customer's follow-up reply.")
    appliance_type: Literal[
        "AC",
        "Washing Machine",
        "Refrigerator",
        "Microwave",
        "RO Purifier",
        "Unknown",
    ] = Field(default="Unknown", description="Home appliance type mentioned.")
    appliance_problem: Optional[str] = Field(
        default=None, description="Concise summary of the appliance issue in English."
    )
    address_landmark: Optional[str] = Field(
        default=None, description="Nearby address landmark provided by the customer."
    )
    preferred_time_slot: Optional[
        Literal["09:00-11:00", "11:00-13:00", "14:00-16:00", "16:00-18:00"]
    ] = Field(
        default=None,
        description="Mapped standard 2-hour slot, or null if vague/unclear/cancelled.",
    )
    raw_time_expression: Optional[str] = Field(
        default=None,
        description="Original time phrase spoken by customer (e.g. 'sometime after lunch, maybe').",
    )
    is_urgent_safety: bool = Field(
        default=False,
        description="True if customer reports burning smell, smoke, sparks, shock, or gas leak.",
    )
    urgency_reason: Optional[str] = Field(
        default=None, description="Short explanation if is_urgent_safety is true."
    )
    is_ambiguous: bool = Field(
        default=False,
        description="True if customer gives a vague/uncertain slot or incomplete conflicting instructions.",
    )
    ambiguity_reason: Optional[str] = Field(
        default=None, description="Short explanation if is_ambiguous is true."
    )
    do_not_call: bool = Field(
        default=False,
        description="True if customer asks not to be called again / opts out.",
    )
    customer_question: Optional[str] = Field(
        default=None,
        description="Any customer question requiring FAQ/price-list RAG lookup.",
    )
    confidence: float = Field(
        default=0.9, ge=0.0, le=1.0, description="Model extraction confidence between 0 and 1."
    )


class RAGAnswer(BaseModel):
    """Structured RAG evaluation output enforcing strict KB grounding."""

    found_in_kb: bool = Field(
        description="True ONLY if the FAQ & Price List explicitly contains the exact answer requested."
    )
    answer: str = Field(
        description="Grounded reply to the customer, or honest statement that the exact info is unknown."
    )
    needs_human_handoff: bool = Field(
        description="True if the answer is missing from the KB or requires a human quote/escalation."
    )
    cited_section: Optional[str] = Field(
        default=None, description="Section title from the FAQ & Price List supporting the answer."
    )
    reason: str = Field(
        description="One-line reason explaining whether the KB covered the question."
    )


class DecisionReasonOutput(BaseModel):
    """Structured one-line reasoning from Decision Agent."""

    one_line_reason: str = Field(
        description="Single concise sentence explaining why this scheduling or handoff decision was made."
    )
    customer_message: str = Field(
        description="Polite spoken response to play/send to the customer."
    )


class SimulationRequest(BaseModel):
    visit_id: str = Field(default="VIS-001")
    dtmf_key: Optional[str] = Field(
        default=None,
        description="Simulated keypad input: '1', '2', '3', '7' (wrong key), or None/empty for no answer.",
    )
    no_answer: bool = Field(default=False, description="True if customer does not pick up.")
    customer_reply: Optional[str] = Field(
        default=None,
        description="Free text or speech transcript in Hindi, Hinglish, or English.",
    )
    channel: Literal["text", "voice", "cli"] = Field(default="text")
    attempt_number: int = Field(default=1, ge=1)
    run_name: Optional[str] = Field(default=None)
    simulate_failure: bool = Field(
        default=False,
        description="Optional flag for generating an intentional failure trace in LangSmith.",
    )


class SimulationResponse(BaseModel):
    visit_id: str
    customer_id: str
    call_outcome: str
    final_status: str
    assigned_technician_id: Optional[str] = None
    assigned_technician_name: Optional[str] = None
    assigned_slot: Optional[str] = None
    waitlist_promoted_visit_id: Optional[str] = None
    sent_to_human: bool = False
    human_handoff_reason: Optional[str] = None
    one_line_reason: str
    agent_reply: str
    extracted_json: Optional[Dict[str, Any]] = None
    rag_result: Optional[Dict[str, Any]] = None
    transcript: List[Dict[str, str]] = Field(default_factory=list)
    langsmith_run_id: Optional[str] = None
    langsmith_url: Optional[str] = None
