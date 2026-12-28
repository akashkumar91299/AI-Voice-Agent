# Integration Design (1-Page Architecture Blueprint)

> **Interactive / Printable 1-Page Diagram:** Open [`docs/integration_design.html`](integration_design.html) (or visit `/integration-design` when the server is running).

```mermaid
flowchart LR
    CRM["Existing Booking Platform\n(CRM, Billing, Dispatch UI)"] -->|"1. POST /v1/campaigns/tomorrow\n(10 visits, 3 techs, 4 waitlist)"| API["Integration Adapter\n(FastAPI + Retry Queue + DLQ)"]
    API -->|"2. GET /v1/schedule/tomorrow\nOutbound Webhooks (HMAC)"| CRM

    TEL["Telephony Gateway\n(Twilio / Exotel Voice + SMS)"] -->|"Inbound Webhooks\ncall.dtmf / call.speech / no-answer"| API
    API -->|"TwiML / Exotel Flow\nHindi & English Prompts + SMS Fallback"| TEL

    API -->|"Invoke Graph"| LG["LangGraph Multi-Agent Core\n(Calling -> Detail -> RAG -> Decision)"]
    LG -->|"Strict Slot Writes"| PG[("PostgreSQL (ACID)\ncustomers, visits, technicians,\nwaiting_list, call_responses,\nfinal_schedule, outbox_events")]
    LG -->|"Flexible Docs & Audit"| MG[("MongoDB\ncall_transcripts, extracted_json,\nagent_decision_logs")]
    LG -->|"Urgent / Ambiguous / Unknown Cost"| HQ["Human Escalation Desk\n(CRM Ticket + Ops Alert)"]
    LG -.->|"Traces"| LS["LangSmith Observability"]
```

## 1. APIs (Platform ↔ Voice AI Service)
- `POST /v1/campaigns/tomorrow`: Booking platform sends tomorrow's confirmed visit list, technician roster, and ranked waitlist snapshot.
- `GET /v1/schedule/tomorrow`: Booking platform polls or reads the finalized technician schedule ordered by technician and time slot.
- `POST /v1/handoff/{visit_id}/resolve`: Human coordinator submits resolution for escalated cases and syncs status back to both systems.
- `GET /v1/customers/{id}/dnc`: Propagates `do_not_call = TRUE` opt-outs back to the platform marketing and reminder systems.

## 2. Webhooks (Telephony & CRM Events)
- **Inbound Telephony Webhooks:** `call.initiated`, `call.dtmf` (keys `1`, `2`, `3`, wrong keys), `call.speech` (Hindi/Hinglish/English ASR transcript), `call.status` (`no-answer`, `busy`, `failed`).
- **Outbound Platform Webhooks:** `visit.confirmed`, `visit.cancelled_waitlist_filled`, `visit.rescheduled`, `visit.human_handoff`, `customer.do_not_call`.
- **Verification & Idempotency:** HMAC-SHA256 request signatures and `X-Idempotency-Key: <call_sid>:<attempt>` prevent duplicate processing on telephony webhook retries.

## 3. Database Tables & Sync Strategy
- **PostgreSQL (Transactional State):** `customers`, `technicians`, `visits`, `waiting_list`, `call_responses`, `final_schedule`, and `outbox_events`. Enforces `UNIQUE (technician_id, visit_date, time_slot)` plus row-level `FOR UPDATE SKIP LOCKED` during waiting-list promotion.
- **MongoDB (Conversation & AI Logs):** `call_transcripts`, `extracted_json`, and `agent_decision_logs` (indexed on `sent_to_human`).
- **Transactional Outbox:** Every PostgreSQL status change writes an `outbox_events` row in the same DB transaction so outbound CRM webhooks never drop or drift out of sync.

## 4. Failure Handling
- **No Answer / Busy / Wrong Key:** Saved to `call_responses`; schedules up to 2 automated retries (+2h backoff) and triggers an SMS confirmation fallback link.
- **Technician Slot Race Condition / Full Slot:** Rejected deterministically by PostgreSQL unique constraint; Decision Agent proposes remaining open windows and queues human callback.
- **LLM Timeout or Rate Limit:** Retry with exponential backoff + circuit breaker fallback to deterministic DTMF-only confirmation or human coordinator queue.
- **RAG Unknown Answer / Safety Hazard:** Strict grounding check refuses to guess repair costs and immediately sets `sent_to_human = true` (with `URGENT` priority for burning smell/smoke).
- **CRM Webhook Downtime:** Outbound Dead-Letter Queue (DLQ) retries with backoff and alerts ops without losing local schedule state.
