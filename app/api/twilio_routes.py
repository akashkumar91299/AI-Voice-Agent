from __future__ import annotations

import os
from typing import Any, Dict, Optional

from fastapi import APIRouter, Form, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from twilio.rest import Client as TwilioClient
from twilio.twiml.voice_response import Gather, VoiceResponse

from app.agents.graph import run_voice_agent_simulation
from app.config import get_settings
from app.db.postgres import get_visit_context
from app.schemas import SimulationRequest

router = APIRouter(tags=["twilio"])


class TwilioOutboundCallRequest(BaseModel):
    visit_id: str = Field(default="VIS-001")
    to_number: str = Field(
        ...,
        description="Your own Twilio-verified phone number in E.164 format, e.g. +919876543210",
    )
    webhook_base_url: Optional[str] = Field(
        default=None,
        description="Optional public HTTPS base URL (e.g. ngrok URL). Falls back to PUBLIC_WEBHOOK_BASE_URL.",
    )


def has_live_twilio_config() -> bool:
    s = get_settings()
    sid = (os.environ.get("TWILIO_ACCOUNT_SID") or s.twilio_account_sid or "").strip()
    token = (os.environ.get("TWILIO_AUTH_TOKEN") or s.twilio_auth_token or "").strip()
    frm = (os.environ.get("TWILIO_FROM_NUMBER") or s.twilio_from_number or "").strip()
    return bool(sid and token and frm and not sid.startswith("your_") and not token.startswith("your_"))


def _xml_response(vr: VoiceResponse) -> Response:
    return Response(content=str(vr), media_type="application/xml")


@router.post("/api/twilio/call")
def trigger_twilio_outbound_call(req: TwilioOutboundCallRequest) -> Dict[str, Any]:
    """Place a real outbound call via Twilio Trial to your own verified phone number."""
    settings = get_settings()
    sid = (os.environ.get("TWILIO_ACCOUNT_SID") or settings.twilio_account_sid or "").strip()
    token = (os.environ.get("TWILIO_AUTH_TOKEN") or settings.twilio_auth_token or "").strip()
    from_num = (os.environ.get("TWILIO_FROM_NUMBER") or settings.twilio_from_number or "").strip()
    base_url = (req.webhook_base_url or os.environ.get("PUBLIC_WEBHOOK_BASE_URL") or settings.public_webhook_base_url or "").strip().rstrip("/")

    if not sid or not token or not from_num or sid.startswith("your_") or token.startswith("your_"):
        raise HTTPException(
            status_code=400,
            detail="Twilio credentials are not configured. Set TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, and TWILIO_FROM_NUMBER in .env.",
        )
    if not base_url or "your-ngrok-url" in base_url:
        raise HTTPException(
            status_code=400,
            detail="PUBLIC_WEBHOOK_BASE_URL is required (e.g. your https://xxxx.ngrok-free.app URL) so Twilio can reach /twilio/voice.",
        )

    ctx = get_visit_context(req.visit_id)
    if not ctx:
        raise HTTPException(status_code=404, detail=f"Visit '{req.visit_id}' not found. Seed mock data first.")

    client = TwilioClient(sid, token)
    call = client.calls.create(
        to=req.to_number.strip(),
        from_=from_num,
        url=f"{base_url}/twilio/voice?visit_id={req.visit_id}",
        status_callback=f"{base_url}/twilio/status?visit_id={req.visit_id}",
        status_callback_event=["no-answer", "busy", "failed"],
        timeout=25,
    )
    return {
        "status": "initiated",
        "call_sid": call.sid,
        "visit_id": req.visit_id,
        "to": req.to_number,
        "from": from_num,
    }


@router.post("/twilio/voice")
def twilio_voice_entry(visit_id: str = Query(default="VIS-001")) -> Response:
    """Initial TwiML webhook when the customer answers the phone."""
    ctx = get_visit_context(visit_id)
    customer_name = ctx["customer_name"] if ctx else "Customer"
    appliance = ctx["appliance_type"] if ctx else "appliance"
    slot = ctx["original_slot"] if ctx else "tomorrow"

    vr = VoiceResponse()
    gather = Gather(
        input="dtmf",
        num_digits=1,
        timeout=10,
        action=f"/twilio/gather?visit_id={visit_id}",
        method="POST",
    )
    gather.say(
        f"Hello {customer_name}, this is Shramii HomeCare calling regarding your {appliance} repair visit tomorrow at {slot}. "
        "Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.",
        voice="Polly.Aditi",
        language="en-IN",
    )
    vr.append(gather)
    vr.redirect(f"/twilio/no-answer?visit_id={visit_id}", method="POST")
    return _xml_response(vr)


@router.post("/twilio/gather")
def twilio_gather_dtmf(
    visit_id: str = Query(default="VIS-001"),
    Digits: str = Form(default=""),
) -> Response:
    """Handle keypad press (1, 2, 3, or wrong key such as 7)."""
    digit = (Digits or "").strip()
    vr = VoiceResponse()

    if digit in ("1", "3"):
        action_verb = "confirm" if digit == "1" else "reschedule"
        gather = Gather(
            input="speech",
            language="en-IN",
            speech_timeout="auto",
            timeout=8,
            action=f"/twilio/detail?visit_id={visit_id}&dtmf={digit}",
            method="POST",
        )
        gather.say(
            f"Thank you for choosing to {action_verb}. Please say your appliance problem, nearby landmark, "
            "and preferred time slot in Hindi or English after the beep.",
            voice="Polly.Aditi",
            language="en-IN",
        )
        vr.append(gather)
        # If customer stays silent after pressing 1 or 3, still finalize cleanly
        vr.redirect(f"/twilio/detail?visit_id={visit_id}&dtmf={digit}", method="POST")
        return _xml_response(vr)

    # Key 2 (Cancel) or wrong key (e.g. 7)
    res = run_voice_agent_simulation(
        SimulationRequest(
            visit_id=visit_id,
            dtmf_key=digit or None,
            channel="voice",
            run_name=f"twilio-dtmf-{digit}-{visit_id}",
        )
    )
    vr.say(res.agent_reply, voice="Polly.Aditi", language="en-IN")
    if digit not in ("1", "2", "3"):
        vr.redirect(f"/twilio/voice?visit_id={visit_id}", method="POST")
    else:
        vr.hangup()
    return _xml_response(vr)


@router.post("/twilio/detail")
def twilio_detail_speech(
    visit_id: str = Query(default="VIS-001"),
    dtmf: str = Query(default="1"),
    SpeechResult: str = Form(default=""),
) -> Response:
    """Receive customer's Hindi/English speech transcript from Twilio and run LangGraph Detail + RAG + Decision."""
    reply_text = (SpeechResult or "").strip() or None
    res = run_voice_agent_simulation(
        SimulationRequest(
            visit_id=visit_id,
            dtmf_key=dtmf,
            customer_reply=reply_text,
            channel="voice",
            run_name=f"twilio-speech-{visit_id}",
        )
    )
    vr = VoiceResponse()
    vr.say(res.agent_reply, voice="Polly.Aditi", language="en-IN")
    vr.hangup()
    return _xml_response(vr)


@router.post("/twilio/no-answer")
def twilio_no_answer(visit_id: str = Query(default="VIS-001")) -> Response:
    """Handle no keypad response / ring timeout."""
    run_voice_agent_simulation(
        SimulationRequest(
            visit_id=visit_id,
            no_answer=True,
            channel="voice",
            run_name=f"twilio-no-answer-{visit_id}",
        )
    )
    vr = VoiceResponse()
    vr.say(
        "We did not receive a response. We will send an SMS reminder and try again later. Goodbye.",
        voice="Polly.Aditi",
        language="en-IN",
    )
    vr.hangup()
    return _xml_response(vr)


@router.post("/twilio/status")
def twilio_status_callback(
    visit_id: str = Query(default="VIS-001"),
    CallStatus: str = Form(default=""),
) -> Dict[str, Any]:
    """Handle Twilio call status webhooks (no-answer, busy, failed)."""
    status_lower = (CallStatus or "").strip().lower()
    if status_lower in ("no-answer", "busy", "failed"):
        run_voice_agent_simulation(
            SimulationRequest(
                visit_id=visit_id,
                no_answer=True,
                channel="voice",
                run_name=f"twilio-status-{status_lower}-{visit_id}",
            )
        )
    return {"visit_id": visit_id, "call_status": status_lower}
