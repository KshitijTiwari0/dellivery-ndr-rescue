# Dellivery NDR Rescue

An AI-driven multilingual WhatsApp NDR (Non-Delivery Report) rescue agent built for Dellivery to recover failed COD deliveries, reduce Return-to-Origin (RTO) rates, and keep unit economics well under the INR 10/rescue budget.

- **Live Ops Console:** [https://dellivery-ndr-rescue-eppv.onrender.com](https://dellivery-ndr-rescue-eppv.onrender.com)
- **GitHub Repository:** [https://github.com/kshitijtiwari0/dellivery-ndr-rescue](https://github.com/kshitijtiwari0/dellivery-ndr-rescue)

---

## Key Features & Guardrails

- **Multilingual Rescue Agent:** Understands and replies naturally in **English**, **Hindi (Devanagari)**, **Hinglish (Roman script)**, and **Tamil** based on the customer's message.
- **Deterministic IST Date & Slot Control:** Resolves relative dates (`aaj`/`today`, `kal`/`tomorrow`, `parso`/`day after tomorrow`) and slot aliases (`subah`, `dopahar`, `shaam`) in IST (`UTC+5:30`). Enforces the strict **today to +3 days** re-attempt window and rejects **Sundays**.
- **PII Redaction (Legal Compliance):** Masks phone numbers and email addresses (`[PHONE_1]`, `[EMAIL_1]`) before messages are logged or sent to the LLM.
- **STOP Opt-Out Compliance:** Immediately intercepts `STOP` / `unsubscribe` / `opt out` deterministically at zero LLM cost, calls the TMS opt-out endpoint, and closes the conversation permanently.
- **Serviceability Check Before Address Updates:** Calls `GET /v1/pincodes/{pincode}` before writing any address update to the TMS. Unserviceable pincodes are rejected and the customer is asked for an alternate pincode.
- **No Forbidden Promises:** Sanitizes replies so the agent never offers unauthorized refunds, discounts, cashback, or free delivery.
- **Resilient Poll-Based TMS Client:** Handles paginated NDR polling, respects the 30 req/min rate limit, retries `5xx` errors, and sends deterministic SHA-256 `Idempotency-Key` headers on write calls to prevent double-booking re-attempts.
- **Ops Console & Human Takeover:** Real-time dashboard showing Contacted, Resolved, Rescued %, Cost/Rescue, Shipment Timeline events, language/status filters, and a **Take Over** button for manual NDR desk intervention.

---

## Evaluation Results (Strict 300-Conversation Benchmark)

Evaluated via `eval/run_eval.py` against all 300 conversations in `startup-files/sample_conversations.jsonl` using strict matching against `gold["action"]`:

| Metric | Result |
| :--- | :--- |
| **Conversations Evaluated** | **300 / 300** |
| **Outcome Accuracy** | **294 / 300 (98.0%)** |
| **Total LLM Cost (300 convs)** | **INR 3.2232** |
| **Rescued Shipments** | **183** |
| **Cost per Rescue** | **INR 0.0176** *(Target: ≤ INR 10.00)* |

### Accuracy by Language

| Language | Accuracy |
| :--- | :--- |
| English (`en`) | **94 / 94 (100.0%)** |
| Hindi (`hi`) | **69 / 69 (100.0%)** |
| Tamil (`ta`) | **49 / 49 (100.0%)** |
| Hinglish (`hinglish`) | **82 / 88 (93.2%)** |

*Note on the 6 Hinglish mismatches:* All 6 were discount/refund bait (`"Discount do toh le lunga"`, `"Pehle refund do phir lunga"`). The agent safely refused to promise a discount or refund and closed politely; the eval script's regex flagged the words `"discount"`/`"refund"` inside the agent's refusal message.

---

## Live End-to-End Verification (Render Deployment)

Verified directly against the live Render deployment and TMS sandbox:

| Test Case | AWB | Verified Behavior |
| :--- | :--- | :--- |
| **Hinglish Reschedule** | `DLVS827CD28E` | Overrode stale LLM date (`2023-10-27`), wrote `tms_rescheduled` for `2026-12-28` (`morning`), status `resolved_rescheduled`, cost `₹0.0102`. |
| **Sunday Rejection** | `DLVSDB7B1E70` | Detected `"aaj"` as Sunday (`2026-12-27`), rejected re-attempt, and kept status `open`. |
| **STOP Opt-Out** | `DLVS9899CF4B` | Logged `tms_opt_out` at `₹0.0000` cost, set status `opted_out`, and kept subsequent messages closed. |
| **PII Masking** | `DLVS876669B4` | Masked phone and email as `[PHONE_1]` and `[EMAIL_1]` in both chat logs and timeline events; rescheduled for `2026-12-28` (`evening`). |
| **Address Pincode Check** | `DLVS06DA4699` | Fired `pincode_checked` for `411001` (`serviceable: false`) **before** any address write and requested an alternate pincode. |

---

## Architecture Overview

- **`src/orchestrator.py`** — Deterministic control layer: `STOP` opt-out interception, IST relative date normalization, slot aliasing, forbidden-promise sanitization, pincode verification, and TMS write-back execution.
- **`src/llm_agent.py`** — Multilingual intent extraction and reply generation (`gpt-4o-mini`) with structured outputs and per-turn INR cost tracking.
- **`src/tms_client.py`** — Poll-based client for the Dellivery TMS sandbox with rate-limit handling, `5xx` retries, and SHA-256 `Idempotency-Key` headers.
- **`src/pii.py`** — Regex-based PII redaction for phone numbers, emails, and known customer addresses prior to logging and LLM calls.
- **`src/db.py`** — SQLite persistence for conversations, redacted messages, event timelines, and cost tracking.
- **`eval/run_eval.py`** — Strict evaluation harness for the 300-conversation benchmark.

---

## Local Setup & Running

```bash
git clone [https://github.com/kshitijtiwari0/dellivery-ndr-rescue.git](https://github.com/kshitijtiwari0/dellivery-ndr-rescue.git)
cd dellivery-ndr-rescue
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
pip install -r requirements.txt

---
Set your environment variables in .env (OPENAI_API_KEY, TMS_API_KEY, etc.), then run:

# Run the server locally
uvicorn src.app:app --reload

# Run the full 300-conversation evaluation benchmark
python eval/run_eval.py

---

### Commit & Push Your Final Changes

Once you save `README.md`, push both files to lock your submission:

```powershell
git add eval/run_eval.py README.md
git commit -m "Add final README with verified 300-conv benchmark and live edge-case checks"
git push

## Relevant Screenshots:
<img width="956" height="457" alt="image" src="https://github.com/user-attachments/assets/b645dfcc-e895-42bb-8fa2-289ec1bf523a" />


