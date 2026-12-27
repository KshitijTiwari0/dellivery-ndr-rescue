import os
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

load_dotenv()

from src.db import (
    add_message,
    create_conversation,
    get_conn,
    get_conversation,
    get_messages,
    init_db,
    log_event,
    update_conversation,
)
from src.orchestrator import (
    opening_message,
    process_customer_message,
    trigger_no_reply_reminder,
)
from src.tms_client import TMSClient

app = FastAPI(title="Dellivery NDR Rescue")
ENABLE_EVAL_HOOKS = os.getenv("ENABLE_EVAL_HOOKS", "true").lower() == "true"
STATIC_DIR = Path(__file__).parent / "static"


@app.on_event("startup")
def startup() -> None:
    init_db()


class StartEvalRequest(BaseModel):
    awb: str
    tms_api_key: str


class CustomerMessageRequest(BaseModel):
    text: str


class TakeoverRequest(BaseModel):
    enabled: bool


@app.get("/")
def ops_console():
    index_file = STATIC_DIR / "index.html"
    if not index_file.exists():
        return {"message": "Ops console not built yet. Check /health."}
    return FileResponse(index_file)


@app.get("/health")
def health():
    return {"status": "ok", "eval_hooks": ENABLE_EVAL_HOOKS}


# --- Ops Console APIs ---
@app.get("/api/ops/summary")
def ops_summary():
    with get_conn() as conn:
        rows = [dict(r) for r in conn.execute("SELECT status, outcome, cost_inr FROM conversations").fetchall()]
    total = len(rows)
    resolved = sum(1 for r in rows if (r["status"] or "").startswith("resolved"))
    rescued = sum(1 for r in rows if r["outcome"] in ("rescheduled", "address_updated", "cod_to_prepaid"))
    total_cost = sum(r["cost_inr"] or 0.0 for r in rows)
    cost_per_rescue = (total_cost / rescued) if rescued else 0.0
    return {
        "contacted": total,
        "resolved": resolved,
        "rescued": rescued,
        "rescued_pct": round((rescued / total * 100), 1) if total else 0.0,
        "total_cost_inr": round(total_cost, 4),
        "cost_per_rescue_inr": round(cost_per_rescue, 4),
    }


@app.get("/api/ops/conversations")
def ops_list_conversations(status: Optional[str] = None, language: Optional[str] = None):
    query = (
        "SELECT id, awb, brand, ndr_reason, language, status, outcome, human_takeover, cost_inr, updated_at "
        "FROM conversations WHERE 1=1"
    )
    params = []
    if status:
        query += " AND status = ?"
        params.append(status)
    if language:
        query += " AND language = ?"
        params.append(language)
    query += " ORDER BY updated_at DESC LIMIT 200"
    with get_conn() as conn:
        rows = [dict(r) for r in conn.execute(query, params).fetchall()]
    return {"conversations": rows}


@app.get("/api/ops/conversations/{conversation_id}")
def ops_get_conversation(conversation_id: str):
    conv = get_conversation(conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    with get_conn() as conn:
        events = [
            dict(r)
            for r in conn.execute(
                "SELECT event_type, payload_json, created_at FROM timeline_events WHERE conversation_id = ? ORDER BY id ASC",
                (conversation_id,),
            ).fetchall()
        ]
    return {
        "conversation": conv,
        "messages": get_messages(conversation_id),
        "timeline": events,
    }


@app.post("/api/ops/conversations/{conversation_id}/takeover")
def ops_toggle_takeover(conversation_id: str, req: TakeoverRequest):
    conv = get_conversation(conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    update_conversation(conversation_id, human_takeover=1 if req.enabled else 0)
    log_event(conversation_id, conv["awb"], "human_takeover", {"enabled": req.enabled})
    return {"ok": True, "human_takeover": req.enabled}


@app.post("/api/ops/conversations/{conversation_id}/reply")
def ops_human_reply(conversation_id: str, req: CustomerMessageRequest):
    conv = get_conversation(conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    add_message(conversation_id, "human_agent", req.text)
    log_event(conversation_id, conv["awb"], "human_reply", {"text": req.text})
    return {"ok": True}


@app.post("/api/ops/conversations/{conversation_id}/reminder")
def ops_send_reminder(conversation_id: str):
    try:
        return trigger_no_reply_reminder(conversation_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Conversation not found")


# --- Required Automated Eval Hooks ---
if ENABLE_EVAL_HOOKS:

    @app.post("/api/eval/conversations")
    def eval_start_conversation(req: StartEvalRequest):
        tms = TMSClient(api_key=req.tms_api_key)
        ndr = tms.get_ndr_by_awb(req.awb)

        ndr_id = str(ndr.get("ndr_id") or ndr.get("id") or req.awb)
        reason = str(ndr.get("reason") or ndr.get("failure_reason") or "delivery_failed")
        phone = str(ndr.get("customer_phone") or ndr.get("phone") or "")
        address = str(ndr.get("customer_address") or ndr.get("address") or "")
        brand = str(ndr.get("brand") or "default")

        conv_id = create_conversation(
            awb=req.awb,
            ndr_id=ndr_id,
            tms_api_key=req.tms_api_key,
            ndr_reason=reason,
            customer_phone=phone,
            customer_address=address,
            brand=brand,
        )

        greeting = opening_message(awb=req.awb, ndr_reason=reason)
        add_message(conv_id, "agent", greeting)
        return {"conversation_id": conv_id, "messages": [{"text": greeting}]}

    @app.post("/api/eval/conversations/{conversation_id}/messages")
    def eval_send_message(conversation_id: str, req: CustomerMessageRequest):
        conv = get_conversation(conversation_id)
        if not conv:
            raise HTTPException(status_code=404, detail="Conversation not found")

        replies = process_customer_message(conversation_id, req.text)
        return {"messages": replies}