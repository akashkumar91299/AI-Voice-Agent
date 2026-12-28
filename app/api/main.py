from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path
from typing import Any, Dict

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel

from app.agents.graph import get_graph_mermaid, run_voice_agent_simulation
from app.api.twilio_routes import has_live_twilio_config, router as twilio_router
from app.config import get_settings
from app.db.mongodb import (
    ensure_mongo_indexes,
    get_recent_mongo_snapshot,
    reset_mongo_collections,
)
from app.db.postgres import (
    get_dashboard_snapshot,
    init_schema,
    reset_and_seed_mock_data,
)
from app.llm import configure_langsmith_env, has_live_gemini_key, has_live_langsmith_key
from app.rag.faq_rag import FAQ_PATH, answer_customer_question_rag
from app.schemas import SimulationRequest
from app.services.runner import (
    RESULTS_DIR,
    run_all_8_test_cases,
    run_tomorrow_10_visit_batch,
)

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
WEB_DIR = Path(__file__).resolve().parent.parent / "web"
JSONL_PATH = ROOT_DIR / "data" / "finetuning_samples.jsonl"
INTEGRATION_HTML_PATH = ROOT_DIR / "docs" / "integration_design.html"

app = FastAPI(
    title="Shramii HomeCare — Voice AI Agent",
    description="LangGraph + LangChain + RAG + LangSmith + PostgreSQL + MongoDB Voice AI Scheduling System",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(twilio_router)


class RagAskRequest(BaseModel):
    question: str


@app.on_event("startup")
def on_startup() -> None:
    configure_langsmith_env()
    try:
        init_schema()
        ensure_mongo_indexes()
    except Exception:
        # DB may start slightly after app during manual local launch
        pass


@app.get("/", response_class=HTMLResponse)
def serve_home() -> HTMLResponse:
    index_path = WEB_DIR / "index.html"
    return HTMLResponse(index_path.read_text(encoding="utf-8"))


@app.get("/integration-design", response_class=HTMLResponse)
def serve_integration_design() -> HTMLResponse:
    if INTEGRATION_HTML_PATH.exists():
        return HTMLResponse(INTEGRATION_HTML_PATH.read_text(encoding="utf-8"))
    raise HTTPException(status_code=404, detail="Integration design page not generated yet.")


@app.get("/api/health")
def health() -> Dict[str, Any]:
    settings = get_settings()
    pg_ok = True
    mongo_ok = True
    try:
        get_dashboard_snapshot()
    except Exception as exc:
        pg_ok = False
        pg_err = str(exc)
    else:
        pg_err = None

    try:
        get_recent_mongo_snapshot(limit=1)
    except Exception as exc:
        mongo_ok = False
        mongo_err = str(exc)
    else:
        mongo_err = None

    return {
        "status": "ok" if (pg_ok and mongo_ok) else "degraded",
        "gemini_live": has_live_gemini_key(),
        "gemini_model": settings.gemini_model,
        "langsmith_live": has_live_langsmith_key(),
        "langsmith_project": settings.langsmith_project,
        "twilio_live": has_live_twilio_config(),
        "postgres_ok": pg_ok,
        "postgres_error": pg_err,
        "mongodb_ok": mongo_ok,
        "mongodb_error": mongo_err,
    }


@app.post("/api/seed")
def seed_data() -> Dict[str, Any]:
    pg_info = reset_and_seed_mock_data()
    reset_mongo_collections()
    return {"seeded": True, "postgres": pg_info}


@app.post("/api/simulate/call")
def simulate_call(req: SimulationRequest) -> Dict[str, Any]:
    try:
        res = run_voice_agent_simulation(req)
        return res.model_dump()
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/simulate/batch")
def simulate_batch() -> Dict[str, Any]:
    return run_tomorrow_10_visit_batch()


@app.post("/api/simulate/test-cases")
def simulate_test_cases() -> Dict[str, Any]:
    return run_all_8_test_cases(save_files=True)


@app.post("/api/rag/ask")
def rag_ask(req: RagAskRequest) -> Dict[str, Any]:
    return answer_customer_question_rag(req.question)


@app.get("/api/dashboard")
def dashboard() -> Dict[str, Any]:
    pg = get_dashboard_snapshot()
    mongo = get_recent_mongo_snapshot(limit=25)
    jsonl_lines = []
    if JSONL_PATH.exists():
        for line in JSONL_PATH.read_text(encoding="utf-8").splitlines():
            if line.strip():
                jsonl_lines.append(json.loads(line))
    faq_text = FAQ_PATH.read_text(encoding="utf-8") if FAQ_PATH.exists() else ""

    saved_tests = None
    results_file = RESULTS_DIR / "test_cases_results.json"
    if results_file.exists():
        saved_tests = json.loads(results_file.read_text(encoding="utf-8"))

    return {
        "postgres": pg,
        "mongodb": mongo,
        "graph_mermaid": get_graph_mermaid(),
        "faq_markdown": faq_text,
        "finetuning_samples": jsonl_lines,
        "saved_test_cases": saved_tests,
        "sql_demo_query": (ROOT_DIR / "db" / "queries.sql").read_text(encoding="utf-8"),
        "mongo_human_query": 'db.agent_decision_logs.find({"sent_to_human": true})',
    }


@app.get("/api/export/test-cases")
def export_test_cases() -> JSONResponse:
    results_file = RESULTS_DIR / "test_cases_results.json"
    if not results_file.exists():
        data = run_all_8_test_cases(save_files=True)
    else:
        data = json.loads(results_file.read_text(encoding="utf-8"))
    return JSONResponse(content=data)


@app.get("/api/download-zip")
def download_project_zip() -> StreamingResponse:
    buf = io.BytesIO()
    skip_dirs = {".venv", ".git", "__pycache__", ".pytest_cache"}
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for file_path in sorted(ROOT_DIR.rglob("*")):
            if not file_path.is_file():
                continue
            rel = file_path.relative_to(ROOT_DIR)
            if any(part in skip_dirs for part in rel.parts) or rel.name == ".env":
                continue
            zf.write(file_path, arcname=str(Path("voice-ai-agent") / rel))
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="voice-ai-agent.zip"'},
    )

