# LangGraph Agent Flow Diagram

```mermaid
flowchart TD
    START([Start Call for Visit]) --> CALL["1. Calling Agent\n'Press 1 to confirm, 2 to cancel, 3 to reschedule'\nLogs DTMF / Wrong Key / No Answer / DNC -> Postgres call_responses"]

    CALL -->|"Previously opted out\n(do_not_call = TRUE)"| DEC
    CALL -->|"No Answer / Wrong Key (7) /\nPressed 2 (Cancel) / Immediate DNC"| DEC["3. Decision Agent\n- Atomic slot booking (UNIQUE constraint)\n- Waitlist backfill on cancellation\n- Slot-full check & alternatives\n- 1-line reason -> Postgres + MongoDB"]
    CALL -->|"Pressed 1 (Confirm) or 3 (Reschedule)\nor Voice Free-Text"| DET["2. Detail Agent (LangChain + Gemini)\nExtracts appliance problem, landmark, slot\nfrom Hindi / Hinglish / English -> JSON\nSaves to MongoDB extracted_json"]

    DET -->|"Opt-out ('Do not call me again')\nor Cancel override ('Actually, not home')"| DEC
    DET -->|"Urgent safety ('burning smell')\nor Ambiguous ('after lunch, maybe')"| HUM["Human Handoff Node\n- Escalates visit in Postgres\n- Logs sent_to_human=true in MongoDB"]
    DET -->|"Customer Question\n(e.g. 'How much will repair cost?')"| RAG["RAG FAQ & Price List (FAISS + Gemini)\nSearches faq_and_pricelist.md"]
    DET -->|"Clear Confirm / Reschedule Slot"| DEC

    RAG -->|"Not in KB / Unknown Cost"| HUM
    RAG -->|"Answered from KB + Slot Confirmed"| DEC
    RAG -->|"Answered from KB (Pure Q&A)"| END_NODE([End])

    DEC --> END_NODE
    HUM --> END_NODE
```
