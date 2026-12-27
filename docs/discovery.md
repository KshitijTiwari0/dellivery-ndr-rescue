# Discovery Note — Dellivery NDR Rescue Pilot

## 1. Users & Stakeholders
- **Ritu Malhotra (Head of Last-Mile Ops):** Needs RTO reduction, re-attempt success above 70%, and cost per rescued shipment under INR 10.
- **Fatima (NDR Desk Lead, 40-person Gurugram team):** Needs a single console to monitor conversations, jump in on edge cases, and avoid spamming customers.
- **Karan (TMS Engineer):** Needs safe polling (50/page, <=30 req/min), retries on 5xx errors, and idempotent write-backs via `Idempotency-Key`.
- **End Customers:** COD shoppers replying in English, Hindi (Devanagari), Hinglish (Roman), or Tamil.

## 2. Today's Process & Problem
About 18% of COD shipments fail on the first attempt. A 40-person NDR desk manually calls customers from spreadsheets, reaching only ~35%—often after the courier has already marked the parcel for return. Each RTO costs brands INR 150–200 in two-way freight, driving brand churn.

## 3. Success Metrics (4-Week Pilot)
- **RTO rate (pilot brands):** Down from **31% to below 24%**.
- **Re-attempt success:** Above **70%**.
- **Median time to resolve:** Under **2 hours** (reach customer within 30 minutes of NDR).
- **Unit economics:** Cost per rescued shipment **<= INR 10.00** (achieved **INR 0.0176** on the 300-conversation benchmark).

## 4. Scope & Non-Scope
- **In Scope:** Multilingual WhatsApp NDR outreach (EN, HI, Hinglish, TA), rescheduling (today to +3 days IST, no Sundays, morning/afternoon/evening slots), address correction with pincode serviceability check, COD-to-prepaid link request, RTO confirmation on insistence, `STOP` opt-out, polite closure on abuse, live Ops Console with human takeover, and TMS write-backs.
- **Out of Scope:** Offering discounts, refunds, or free delivery; automated voice calling; warehouse/linehaul routing changes; multi-reminder spam loops.

## 5. Key Risks & Mitigations
- **TMS instability & duplicate bookings:** Polling with backoff/retries plus deterministic SHA-256 `Idempotency-Key` headers.
- **Legal & PII exposure:** Phone numbers, emails, and addresses are redacted (`[PHONE_1]`, `[EMAIL_1]`) before logging or sending to the LLM.
- **Compliance (opt-out & promises):** `STOP` triggers immediate TMS opt-out and closes the thread; forbidden-promise sanitization blocks unauthorized discounts/refunds.
- **LLM date hallucinations:** Relative dates (`aaj`, `kal`, `parso`) and Sunday exclusion are enforced deterministically in Python (`src/orchestrator.py`).
