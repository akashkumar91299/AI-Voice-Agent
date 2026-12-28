from __future__ import annotations

from functools import lru_cache
from typing import Any, Dict, Optional

from langgraph.graph import END, START, StateGraph
from langsmith import Client as LangSmithClient
from langsmith import traceable

from app.agents.calling_agent import calling_agent_node
from app.agents.decision_agent import decision_agent_node, rag_faq_node
from app.agents.detail_agent import detail_agent_node
from app.agents.human_handoff import human_handoff_node
from app.agents.state import AgentState
from app.db.postgres import get_visit_context
from app.llm import configure_langsmith_env, has_live_langsmith_key
from app.schemas import SimulationRequest, SimulationResponse


def _route_after_calling(state: AgentState) -> str:
    return state.get("next_step", "decision_agent")


def _route_after_detail(state: AgentState) -> str:
    return state.get("next_step", "decision_agent")


def _route_after_rag(state: AgentState) -> str:
    return state.get("next_step", "human_handoff")


@lru_cache(maxsize=1)
def build_voice_agent_graph():
    builder = StateGraph(AgentState)

    builder.add_node("calling_agent", calling_agent_node)
    builder.add_node("detail_agent", detail_agent_node)
    builder.add_node("rag_faq", rag_faq_node)
    builder.add_node("decision_agent", decision_agent_node)
    builder.add_node("human_handoff", human_handoff_node)

    builder.add_edge(START, "calling_agent")

    builder.add_conditional_edges(
        "calling_agent",
        _route_after_calling,
        {
            "detail_agent": "detail_agent",
            "decision_agent": "decision_agent",
        },
    )

    builder.add_conditional_edges(
        "detail_agent",
        _route_after_detail,
        {
            "rag_faq": "rag_faq",
            "human_handoff": "human_handoff",
            "decision_agent": "decision_agent",
        },
    )

    builder.add_conditional_edges(
        "rag_faq",
        _route_after_rag,
        {
            "human_handoff": "human_handoff",
            "decision_agent": "decision_agent",
            "end": END,
        },
    )

    builder.add_edge("decision_agent", END)
    builder.add_edge("human_handoff", END)

    return builder.compile()


def get_graph_mermaid() -> str:
    graph = build_voice_agent_graph()
    return graph.get_graph().draw_mermaid()


def run_voice_agent_simulation(req: SimulationRequest) -> SimulationResponse:
    configure_langsmith_env()
    ctx = get_visit_context(req.visit_id)
    if not ctx:
        raise ValueError(f"Visit '{req.visit_id}' not found in PostgreSQL. Seed mock data first.")

    graph = build_voice_agent_graph()

    initial_state: AgentState = {
        "visit_id": ctx["visit_id"],
        "customer_id": ctx["customer_id"],
        "customer_name": ctx["customer_name"],
        "customer_phone": ctx["customer_phone"],
        "visit_date": str(ctx["visit_date"]),
        "original_slot": ctx["original_slot"],
        "appliance_type": ctx["appliance_type"],
        "issue_summary": ctx["issue_summary"],
        "address_landmark": ctx["address_landmark"],
        "do_not_call": bool(ctx["do_not_call"]),
        "channel": req.channel,
        "attempt_number": req.attempt_number,
        "dtmf_key": req.dtmf_key,
        "no_answer": req.no_answer,
        "customer_reply": req.customer_reply,
        "simulate_failure": req.simulate_failure,
        "transcript": [],
        "sent_to_human": False,
    }

    run_id_holder: Dict[str, Optional[str]] = {"id": None}
    run_name = req.run_name or f"voice-agent-{req.visit_id}"

    @traceable(name=run_name, run_type="chain")
    def _invoke_traced(payload: AgentState) -> AgentState:
        from langsmith.run_helpers import get_current_run_tree

        tree = get_current_run_tree()
        if tree is not None:
            run_id_holder["id"] = str(tree.id)
            payload = {**payload, "langsmith_run_id": str(tree.id)}
        return graph.invoke(payload, config={"run_name": run_name})

    final_state = _invoke_traced(initial_state)

    langsmith_url: Optional[str] = None
    if run_id_holder["id"] and has_live_langsmith_key():
        try:
            ls_client = LangSmithClient()
            ls_client.flush()
            run_obj = ls_client.read_run(run_id_holder["id"])
            langsmith_url = getattr(run_obj, "url", None)
        except Exception:
            langsmith_url = None

    return SimulationResponse(
        visit_id=final_state["visit_id"],
        customer_id=final_state["customer_id"],
        call_outcome=final_state.get("call_outcome", "UNKNOWN"),
        final_status=final_state.get("final_status", "UNKNOWN"),
        assigned_technician_id=final_state.get("assigned_technician_id"),
        assigned_technician_name=final_state.get("assigned_technician_name"),
        assigned_slot=final_state.get("assigned_slot"),
        waitlist_promoted_visit_id=final_state.get("waitlist_promoted_visit_id"),
        sent_to_human=bool(final_state.get("sent_to_human", False)),
        human_handoff_reason=final_state.get("human_handoff_reason"),
        one_line_reason=final_state.get("one_line_reason", ""),
        agent_reply=final_state.get("agent_reply", ""),
        extracted_json=final_state.get("extracted"),
        rag_result=final_state.get("rag_result"),
        transcript=final_state.get("transcript", []),
        langsmith_run_id=run_id_holder["id"],
        langsmith_url=langsmith_url,
    )
