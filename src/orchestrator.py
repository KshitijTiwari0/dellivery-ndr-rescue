import re
from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Tuple

from src.db import (
    add_cost,
    add_message,
    get_conn,
    get_conversation,
    get_messages,
    log_event,
    update_conversation,
)
from src.llm_agent import run_turn
from src.pii import redact_pii
from src.tms_client import TMSClient

IST = timezone(timedelta(hours=5, minutes=30))

STOP_RE = re.compile(r"^\s*(stop|unsubscribe|opt\s*out|don'?t\s+message)\b", re.IGNORECASE)
FORBIDDEN_PROMISE_RE = re.compile(
    r"\b(refund|discount|cashback|free\s+delivery|10%\s*off|muft|chhoot)\b",
    re.IGNORECASE,
)
VALID_SLOTS = {"morning", "afternoon", "evening"}

SLOT_ALIASES = {
    "subah": "morning",
    "morning": "morning",
    "am": "morning",
    "dopahar": "afternoon",
    "afternoon": "afternoon",
    "shaam": "evening",
    "sham": "evening",
    "evening": "evening",
    "pm": "evening",
}

REMINDER_TEXTS = {
    "en": (
        "Friendly reminder: we still need your preference to re-attempt your delivery "
        "(today to 3 days ahead, no Sundays; morning, afternoon, or evening). Reply STOP to opt out."
    ),
    "hi": (
        "अनुस्मारक: कृपया अपनी डिलीवरी के लिए पसंदीदा दिन और समय "
        "(सुबह, दोपहर या शाम) बताएं। रोकने के लिए STOP लिखें।"
    ),
    "hinglish": (
        "Reminder: kripya apni delivery ke liye preferred din aur slot "
        "(subah, dopahar, ya shaam) bata dijiye. Opt-out ke liye STOP reply karein."
    ),
    "ta": (
        "நினைவூட்டல்: உங்கள் டெலிவரிக்கு விருப்பமான நாள் மற்றும் நேரத்தை "
        "(காலை, மதியம், மாலை) தெரிவிக்கவும். நிறுத்த STOP என அனுப்பவும்."
    ),
}


def today_ist() -> date:
    return datetime.now(IST).date()


def normalize_slot(slot: str | None) -> str | None:
    if not slot:
        return None
    s = slot.strip().lower()
    return SLOT_ALIASES.get(s, s if s in VALID_SLOTS else None)


def infer_relative_date(text: str) -> str | None:
    t = text.lower()
    today = today_ist()
    if "parso" in t or "day after tomorrow" in t:
        return (today + timedelta(days=2)).isoformat()
    if "kal" in t or "tomorrow" in t:
        return (today + timedelta(days=1)).isoformat()
    if "aaj" in t or "today" in t:
        return today.isoformat()
    return None


def opening_message(awb: str, ndr_reason: str) -> str:
    reason_lower = (ndr_reason or "").lower()
    if "address" in reason_lower:
        return (
            f"Hi! We couldn't deliver your order (AWB {awb}) due to an address issue. "
            "Could you please share your house number, a nearby landmark, and your 6-digit pincode? "
            "(Reply STOP to opt out.)"
        )
    if "cod" in reason_lower or "cash" in reason_lower:
        return (
            f"Hi! We couldn't complete COD delivery for your order (AWB {awb}). "
            "Would you like to switch to prepaid online payment (we'll send a link) or reschedule delivery? "
            "(Reply STOP to opt out.)"
        )
    if "not ordered" in reason_lower or "refus" in reason_lower:
        return (
            f"Hi! Our courier noted an issue delivering your order (AWB {awb}). "
            "Did you place this order and want us to re-attempt delivery, or should we return it? "
            "(Reply STOP to opt out.)"
        )
    return (
        f"Hi! We missed you while attempting delivery for your order (AWB {awb}). "
        "When would you like us to re-attempt? (Today to 3 days ahead, no Sundays; morning, afternoon, or evening.) "
        "(Reply STOP to opt out.)"
    )


def is_valid_reschedule_date(date_str: str) -> Tuple[bool, str]:
    try:
        chosen = date.fromisoformat(date_str)
    except (ValueError, TypeError):
        return False, "Please provide a valid date (today up to 3 days ahead, excluding Sundays)."

    today = today_ist()
    max_date = today + timedelta(days=3)
    if chosen < today or chosen > max_date:
        return False, f"We can only reschedule between {today.isoformat()} and {max_date.isoformat()}."
    if chosen.weekday() == 6:  # Sunday
        return False, "We don't deliver on Sundays. Please pick another day between today and 3 days ahead."
    return True, ""


def sanitize_reply(reply: str) -> str:
    if FORBIDDEN_PROMISE_RE.search(reply or ""):
        return (
            "I can help reschedule delivery, update your address, or switch your order to prepaid. "
            "For any refund or discount queries, please contact the brand directly."
        )
    return reply


def trigger_no_reply_reminder(conv_id: str) -> Dict[str, str]:
    """Send at most one reminder for an open conversation with no reply, then escalate to the NDR desk."""
    conv = get_conversation(conv_id)
    if not conv:
        raise ValueError(f"Conversation {conv_id} not found")

    if conv["status"] != "open":
        return {"status": "skipped", "reason": f"conversation status is {conv['status']}"}

    with get_conn() as conn:
        events = conn.execute(
            "SELECT event_type FROM timeline_events WHERE conversation_id = ?",
            (conv_id,),
        ).fetchall()

    if any(e["event_type"] == "reminder_sent" for e in events):
        update_conversation(conv_id, status="needs_human", human_takeover=1)
        log_event(
            conv_id,
            conv["awb"],
            "escalated_no_reply",
            {"reason": "no_reply_after_single_reminder"},
        )
        return {"status": "escalated", "message": "Escalated to NDR desk after single reminder."}

    lang = conv.get("language") or "en"
    text = REMINDER_TEXTS.get(lang, REMINDER_TEXTS["en"])
    add_message(conv_id, "agent", text)
    log_event(conv_id, conv["awb"], "reminder_sent", {"language": lang, "text": text})
    return {"status": "reminder_sent", "text": text}


def process_customer_message(conv_id: str, text: str) -> List[Dict[str, str]]:
    conv = get_conversation(conv_id)
    if not conv:
        raise ValueError(f"Conversation {conv_id} not found")

    if conv["status"] in ("opted_out", "closed_abuse", "resolved_rto"):
        return [{"text": "This conversation is already closed."}]

    # Store PII-redacted version in DB/logs; keep raw only in memory for deterministic checks/TMS
    safe_text, _ = redact_pii(text, known_address=conv.get("customer_address") or "")
    add_message(conv_id, "customer", safe_text)
    log_event(conv_id, conv["awb"], "customer_message", {"text_redacted": safe_text})

    tms = TMSClient(api_key=conv["tms_api_key"])

    # 1. Deterministic STOP opt-out check
    if STOP_RE.match(text.strip()):
        tms.opt_out(awb=conv["awb"], phone=conv.get("customer_phone") or "")
        update_conversation(conv_id, status="opted_out", outcome="opted_out")
        log_event(conv_id, conv["awb"], "tms_opt_out", {})
        reply = "You have been opted out and will not receive further messages from us."
        add_message(conv_id, "agent", reply)
        return [{"text": reply}]

    # 2. Run multilingual LLM agent on PII-redacted turns
    history = get_messages(conv_id)
    customer_turns = [m["text"] for m in history if m["role"] == "customer"]

    decision, cost_inr = run_turn(
        ndr_reason=conv.get("ndr_reason") or "unknown",
        customer_turns=customer_turns,
        known_address=conv.get("customer_address") or "",
    )
    add_cost(conv_id, cost_inr)
    update_conversation(conv_id, language=decision.language)
    log_event(
        conv_id,
        conv["awb"],
        "agent_decision",
        {
            "intent": decision.intent,
            "language": decision.language,
            "ready_to_write_tms": decision.ready_to_write_tms,
            "reschedule_date": decision.reschedule_date,
            "reschedule_slot": decision.reschedule_slot,
            "cost_inr": round(cost_inr, 5),
        },
    )

    reply = sanitize_reply(decision.reply_text)

    # 3. Execute validated TMS write-backs
    if decision.intent == "abuse_close":
        update_conversation(conv_id, status="closed_abuse", outcome="closed_abuse")
        log_event(conv_id, conv["awb"], "closed_abuse", {})

    elif decision.intent == "rto_confirm":
        tms.confirm_rto(awb=conv["awb"], ndr_id=conv["ndr_id"], reason="customer_refused")
        update_conversation(conv_id, status="resolved_rto", outcome="rto")
        log_event(conv_id, conv["awb"], "tms_rto_confirmed", {})

    elif decision.intent == "cod_to_prepaid":
        tms.switch_cod_to_prepaid(awb=conv["awb"], ndr_id=conv["ndr_id"])
        update_conversation(conv_id, status="resolved_prepaid", outcome="cod_to_prepaid")
        log_event(conv_id, conv["awb"], "tms_cod_to_prepaid", {})

    elif decision.intent == "reschedule":
        # Normalize relative date & slot deterministically in IST
        inferred_date = infer_relative_date(text)
        target_date = inferred_date or decision.reschedule_date
        target_slot = normalize_slot(decision.reschedule_slot)

        if target_date and target_slot in VALID_SLOTS:
            ok, err = is_valid_reschedule_date(target_date)
            if not ok:
                reply = err
            else:
                tms.schedule_reattempt(
                    awb=conv["awb"],
                    ndr_id=conv["ndr_id"],
                    date=target_date,
                    slot=target_slot,
                )
                update_conversation(conv_id, status="resolved_rescheduled", outcome="rescheduled")
                log_event(
                    conv_id,
                    conv["awb"],
                    "tms_rescheduled",
                    {"date": target_date, "slot": target_slot},
                )

    elif decision.intent == "address_correction":
        if decision.house_number and decision.landmark and decision.pincode:
            pin_check = tms.check_pincode(decision.pincode)
            log_event(
                conv_id,
                conv["awb"],
                "pincode_checked",
                {"pincode": decision.pincode, "result": pin_check},
            )
            if not pin_check.get("serviceable", True):
                reply = (
                    f"Sorry, pincode {decision.pincode} is not currently serviceable. "
                    "Could you share an alternate pincode?"
                )
            else:
                tms.update_address(
                    awb=conv["awb"],
                    ndr_id=conv["ndr_id"],
                    house_number=decision.house_number,
                    landmark=decision.landmark,
                    pincode=decision.pincode,
                )
                update_conversation(conv_id, status="resolved_address", outcome="address_updated")
                log_event(
                    conv_id,
                    conv["awb"],
                    "tms_address_updated",
                    {"pincode": decision.pincode},
                )

    add_message(conv_id, "agent", reply)
    return [{"text": reply}]