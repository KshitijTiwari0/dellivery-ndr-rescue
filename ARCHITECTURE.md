# Architecture — Dellivery NDR Rescue

## System Overview

Dellivery NDR Rescue is a FastAPI + SQLite application with a single-page Ops Console (`src/static/index.html`) that automates multilingual WhatsApp NDR recovery while keeping every business rule, legal guardrail, and TMS write-back deterministic in Python.

```text
+------------------+       poll (50/page, <=30 rpm)       +-----------------------+
|  Dellivery TMS   | <----------------------------------- |   src/tms_client.py   |
|     Sandbox      | -----------------------------------> |  (retries + SHA-256   |
|  (REST + docs)   |   Idempotency-Key on write calls     |   Idempotency-Key)    |
+------------------+                                      +-----------+-----------+
                                                                      |
                                                                      v
+------------------+    POST /api/eval/conversations      +-----------------------+
|   Ops Console    | <----------------------------------> |      src/main.py      |
| (index.html, JS) |    human takeover & live timeline    |    (FastAPI routes)   |
+------------------+                                      +-----------+-----------+
                                                                      |
                                                                      v
                                                          +-----------------------+
                                                          |  src/orchestrator.py  |
                                                          |  - STOP opt-out check |
                                                          |  - IST date & slot    |
                                                          |    normalization      |
                                                          |  - Pincode check      |
                                                          |  - Promise sanitizer  |
                                                          +---+---------------+---+
                                                              |               |
                                         PII-redacted turns   |               | events, costs,
                                         ([PHONE_1],          v               v redacted msgs
                                          [EMAIL_1])  +---------------+  +---------------+
                                                      | src/llm_agent |  |   src/db.py   |
                                                      |  gpt-4o-mini  |  |   (SQLite)    |
                                                      +---------------+  +---------------+