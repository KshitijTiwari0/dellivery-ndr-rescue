import os
from typing import List, Literal, Optional
from openai import OpenAI
from pydantic import BaseModel, Field
from src.pii import redact_pii
from datetime import datetime, timedelta, timezone

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

INPUT_COST_PER_M = 0.15
OUTPUT_COST_PER_M = 0.60
USD_TO_INR = 85.0

SYSTEM_PROMPT = """You are Dellivery's WhatsApp NDR rescue assistant.
Rules:
1. Reply in the EXACT language and script the customer uses (English, Hinglish in Roman script, Hindi in Devanagari, or Tamil script).
2. Never promise refunds, discounts, cashback, or free delivery.
3. Valid reschedule dates: today up to 3 days ahead, NO Sundays. Valid slots: morning, afternoon, evening.
4. For wrong address, you MUST collect: house number, landmark, and 6-digit pincode.
5. For COD not ready, offer switching to prepaid (mention TMS will send a payment link).
6. If customer insists they never ordered / refuses, confirm RTO politely without arguing.
7. If customer is angry or abusive, de-escalate and close politely with intent='abuse_close'.
8. If customer says STOP / unsubscribe / don't message, set intent='opt_out' immediately.

Respond ONLY with a valid JSON object matching this exact structure:
{
  "language": "en" | "hinglish" | "hi" | "ta",
  "intent": "reschedule" | "address_correction" | "cod_to_prepaid" | "rto_confirm" | "opt_out" | "abuse_close" | "clarify" | "other",
  "reschedule_date": "YYYY-MM-DD" or null,
  "reschedule_slot": "morning" | "afternoon" | "evening" or null,
  "house_number": string or null,
  "landmark": string or null,
  "pincode": string or null,
  "ready_to_write_tms": true or false,
  "reply_text": "Short, polite WhatsApp reply in customer's language"
}
"""


class AgentDecision(BaseModel):
    language: str = "en"
    intent: str = "clarify"
    reschedule_date: Optional[str] = Field(None, description="YYYY-MM-DD if provided")
    reschedule_slot: Optional[str] = None
    house_number: Optional[str] = None
    landmark: Optional[str] = None
    pincode: Optional[str] = None
    ready_to_write_tms: bool = False
    reply_text: str = Field(..., description="Short, polite WhatsApp reply in customer's language")


def run_turn(
    ndr_reason: str,
    customer_turns: List[str],
    known_address: str = "",
    model: str = "gpt-4o-mini",
) -> tuple:
    # <-- NEW: compute today & tomorrow in IST
    ist_now = datetime.now(timezone(timedelta(hours=5, minutes=30)))
    today_str = ist_now.strftime("%Y-%m-%d (%A)")
    tomorrow_str = (ist_now + timedelta(days=1)).strftime("%Y-%m-%d (%A)")

    # <-- REPLACED: messages block with IST date context & write-back rule
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "system",
            "content": (
                f"Today's date (IST) is {today_str}. Tomorrow ('kal') is {tomorrow_str}. "
                f"NDR failure reason is '{ndr_reason}'. "
                "Whenever the customer gives a valid date (like today/tomorrow/kal) and slot (morning/afternoon/evening), "
                "set intent='reschedule', populate reschedule_date as YYYY-MM-DD, reschedule_slot, AND set ready_to_write_tms=true. "
                "If the chosen date is a Sunday, do NOT set ready_to_write_tms=true; politely ask them to pick another day."
            ),
        },
    ]

    for turn in customer_turns:
        safe_text, _ = redact_pii(turn, known_address=known_address)
        messages.append({"role": "user", "content": safe_text})

    resp = client.chat.completions.create(
        model=model,
        messages=messages,
        response_format={"type": "json_object"},
        temperature=0.2,
    )

    content = resp.choices[0].message.content or "{}"
    decision = AgentDecision.model_validate_json(content)

    usage = resp.usage
    cost_usd = (
        (usage.prompt_tokens / 1_000_000) * INPUT_COST_PER_M
        + (usage.completion_tokens / 1_000_000) * OUTPUT_COST_PER_M
    )
    return decision, cost_usd * USD_TO_INR