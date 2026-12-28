# Shramii HomeCare — Voice AI Agent Assignment

A stateful multi-agent Voice AI scheduling system built with **LangGraph**, **LangChain (`gemini-2.5-flash`)**, **FAISS RAG**, **LangSmith**, **PostgreSQL**, **MongoDB**, and a **FastAPI interactive voice/text simulator UI**.

---

## Scenario Covered
- **10 visits booked for tomorrow** across **4 time slots** (`09:00-11:00`, `11:00-13:00`, `14:00-16:00`, `16:00-18:00`)
- **3 technicians** (`TECH-01` Ramesh Verma, `TECH-02` Suresh Yadav, `TECH-03` Vikram Singh)
- **4 waiting-list customers** (`WL-001` to `WL-004`)
- **100% mock data** (`reset_and_seed_mock_data`)

---

## Architecture & Agent Flow

```
START
  └─▶ Calling Agent (IVR prompt: "Press 1 to confirm, 2 to cancel, 3 to reschedule")
        ├─[No Answer / Wrong Key (7) / Cancel (2) / Immediate DNC]──▶ Decision Agent
        └─[Press 1 or 3 or Voice Reply]──▶ Detail Agent (Hindi / Hinglish / English -> JSON)
              ├─[Urgent Safety ("burning smell") / Ambiguous ("after lunch, maybe")]──▶ Human Handoff
              ├─[Customer Question]──▶ RAG FAQ + Price List (FAISS + Gemini)
              │                          ├─[Not in KB ("How much will repair cost?")]──▶ Human Handoff
              │                          └─[Answered from KB]──▶ Decision Agent / END
              └─[Confirm / Reschedule / Cancel Override / DNC]──▶ Decision Agent
                                                                       └─▶ PostgreSQL + MongoDB
```

Full visual diagrams:
- **LangGraph Flow Diagram:** [`docs/flow_diagram.md`](docs/flow_diagram.md)
- **1-Page Integration Design (No Code):** [`docs/integration_design.html`](docs/integration_design.html) & [`docs/integration_design.md`](docs/integration_design.md)
- **3-Minute Demo Video Script:** [`docs/demo_script.md`](docs/demo_script.md)

---

## Why Each Kind of Data Belongs in PostgreSQL vs. MongoDB

### PostgreSQL (`customers`, `technicians`, `visits`, `waiting_list`, `call_responses`, `final_schedule`)
Structured, transactional scheduling data belongs in **PostgreSQL** because:
1. **Strict ACID Transactions & Referential Integrity:** Every visit links to a real `customer_id`, and every schedule entry links to a real `technician_id` and `visit_id` via foreign keys.
2. **Hard Prevention of Technician Double-Booking:** `final_schedule` enforces:
   ```sql
   CONSTRAINT uq_technician_date_slot UNIQUE (technician_id, visit_date, time_slot)
   ```
   Even under concurrent reschedules or waiting-list promotions, the database physically rejects booking the same technician twice in the same date + time slot.
3. **Atomic Waiting-List Promotion:** `SELECT ... FOR UPDATE SKIP LOCKED` guarantees two freed slots can never promote the same waiting-list customer simultaneously.
4. **Relational Schedule Reporting:** Joining `final_schedule`, `technicians`, `visits`, and `customers` cleanly produces tomorrow's schedule grouped by technician (`db/queries.sql`).

### MongoDB (`call_transcripts`, `extracted_json`, `agent_decision_logs`)
Unstructured and semi-structured conversational AI telemetry belongs in **MongoDB** because:
1. **Variable-Length Multi-Turn Transcripts:** Call transcripts in Hindi, Hinglish, and English vary dynamically in turn count and metadata (`dtmf_key`, speech turns, agent replies) without rigid table alterations.
2. **Evolving Structured Extraction Payloads:** Detail Agent JSON extractions (`extracted_json`) include optional fields, language tags, confidence scores, and safety/ambiguity flags that evolve as prompts improve.
3. **Rich Audit & Escalation Queries:** `agent_decision_logs` stores nested RAG snippets, LangSmith run IDs, one-line decision reasons, and `sent_to_human: true` flags for fast operational queries (`db.agent_decision_logs.find({"sent_to_human": true})`).

---

## Demo Queries (PostgreSQL & MongoDB)

### PostgreSQL: Tomorrow's Schedule by Technician ([`db/queries.sql`](db/queries.sql))
```sql
SELECT
    t.technician_id,
    t.name AS technician_name,
    t.specialty,
    fs.visit_date,
    fs.time_slot,
    fs.status AS schedule_status,
    fs.source AS booking_source,
    c.customer_id,
    c.name AS customer_name,
    c.phone AS customer_phone,
    v.appliance_type,
    v.issue_summary,
    v.address_landmark,
    fs.decision_reason
FROM final_schedule fs
JOIN technicians t ON t.technician_id = fs.technician_id
JOIN customers c ON c.customer_id = fs.customer_id
LEFT JOIN visits v ON v.visit_id = fs.visit_id
WHERE fs.visit_date = CURRENT_DATE + INTERVAL '1 day'
ORDER BY t.technician_id ASC, fs.time_slot ASC;
```

### MongoDB: Query Finding Cases Sent to a Human
```javascript
db.agent_decision_logs.find({ "sent_to_human": true })
```

---

## Setup & Running Locally

### 1. Prerequisites
- Python 3.12+
- Docker & Docker Compose (for PostgreSQL 16 and MongoDB 7)
- `GOOGLE_API_KEY` (Gemini `gemini-2.5-flash`) and `LANGSMITH_API_KEY`

### 2. Start Databases
```bash
docker compose up -d
```

### 3. Install Python Dependencies
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Edit .env and add your GOOGLE_API_KEY and LANGSMITH_API_KEY (or export them in shell)
```

### 4. Seed Mock Data & Run CLI / Test Cases
```bash
# Seed 10 tomorrow visits, 3 technicians, 4 waiting list customers
python scripts/run_cli_demo.py seed

# Run all 8 required test cases & save results/test_cases_results.json
python scripts/run_cli_demo.py tests

# Run the full 10-visit tomorrow batch simulation
python scripts/run_cli_demo.py batch

# Print PostgreSQL & MongoDB demo query outputs
python scripts/run_cli_demo.py db-demo

# Interactive text call simulator
python scripts/run_cli_demo.py interactive
```

### 5. Launch Interactive Web Simulator UI
```bash
uvicorn app.api.main:app --host 0.0.0.0 --port 8000 --reload
```
Open `http://localhost:8000` (and `/integration-design` for the 1-page integration blueprint).

### 6. Running in VS Code (One-Click Debug)
1. Open the `voice-ai-agent` folder in VS Code (`code voice-ai-agent`).
2. Ensure Docker Desktop (or PostgreSQL + MongoDB) is running: `docker compose up -d`.
3. Select the `.venv` Python interpreter (`Ctrl+Shift+P` → `Python: Select Interpreter` → `.venv`).
4. Copy `.env.example` to `.env` and fill in `GOOGLE_API_KEY` and `LANGSMITH_API_KEY`.
5. Open the **Run and Debug** sidebar (`Ctrl+Shift+D`) and pick **FastAPI Web Simulator (uvicorn)** (pre-configured in `.vscode/launch.json`), then press **F5**.

### 7. Optional: Real Phone Call via Twilio Trial (Your Own Verified Number Only)
1. Expose your local FastAPI server (`port 8000`) to the internet using `ngrok`:
   ```bash
   ngrok http 8000
   ```
2. In `.env`, set `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER`, and `PUBLIC_WEBHOOK_BASE_URL=https://<your-ngrok-id>.ngrok-free.app`.
3. Ensure the destination phone number is verified in your **Twilio Console → Verified Caller IDs** (call only your own phone or consented numbers).
4. In the Web UI (`http://localhost:8000`), enter your verified phone number under **Real Phone Call via Twilio Trial** and click **Call My Phone via Twilio**.

---

## Project Structure
```
voice-ai-agent/
├── app/
│   ├── agents/
│   │   ├── calling_agent.py      # IVR 1/2/3, wrong key, no answer, DNC
│   │   ├── detail_agent.py       # Hindi/Hinglish/English -> DetailExtraction JSON
│   │   ├── decision_agent.py     # Atomic scheduling, waitlist backfill, RAG node
│   │   ├── human_handoff.py      # Escalation queue + MongoDB logging
│   │   ├── graph.py              # Compiled LangGraph StateGraph + LangSmith tracing
│   │   └── state.py              # AgentState definition
│   ├── api/main.py               # FastAPI backend + Web UI endpoints
│   ├── db/
│   │   ├── postgres.py           # Schema, seed, UNIQUE slot lock, waitlist promotion
│   │   └── mongodb.py            # Call transcripts, extracted JSON, decision logs
│   ├── rag/faq_rag.py            # LangChain FAISS RAG over FAQ & price list
│   ├── services/runner.py        # 10-visit batch & 8 test-case runners
│   ├── web/index.html            # Interactive voice/text simulator dashboard
│   ├── config.py                 # Env configuration
│   ├── llm.py                    # ChatGoogleGenerativeAI + LangSmith config
│   └── schemas.py                # Pydantic schemas
├── data/
│   ├── faq_and_pricelist.md      # Short FAQ & servicing price list for RAG
│   └── finetuning_samples.jsonl  # 10 Hindi/Hinglish/English -> JSON training samples
├── db/
│   ├── schema.sql                # PostgreSQL DDL with uq_technician_date_slot
│   └── queries.sql               # Tomorrow's schedule by technician SQL query
├── docs/
│   ├── flow_diagram.md           # LangGraph Mermaid flow diagram
│   ├── integration_design.html   # Printable 1-page integration architecture sheet
│   ├── integration_design.md     # Markdown companion for integration design
│   └── demo_script.md            # 3-minute demo video script
├── results/
│   ├── test_cases_results.json   # Full JSON results from the 8 test cases
│   └── test_cases_report.md      # Readable summary of all 8 test cases
├── scripts/
│   └── run_cli_demo.py           # CLI simulator & DB demo runner
├── tests/
│   └── test_voice_agent.py       # Pytest verification suite
├── docker-compose.yml
├── requirements.txt
└── .env.example
```

---

## LangSmith Traces
- **Successful Trace:** _Generated upon running with `LANGSMITH_API_KEY` configured (see `results/langsmith_traces.json`)._
- **Failed Trace:** _Generated via intentional scheduling conflict simulation (`simulate_failure=True`) showing real LangSmith error capture._
