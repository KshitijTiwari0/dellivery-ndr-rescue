# dellivery-ndr-rescue
It is an AI agent that reaches customers on a WhatsApp-style chat in their language, fixes the problem, and writes the result back to the transport system.


- client_brief.md: what Dellivery wants and the constraints.
- kickoff_transcript.md: the kick-off call. Messy, like real ones.
- ndr_events.jsonl: 2,000 NDR events as the TMS sandbox seeds them.
- sample_conversations.jsonl: 300 customer conversations (English, Hindi, Hinglish, Tamil) with the gold outcome for each, for your eval harness. customer_turns are what the customer writes, in order; an empty list means the customer never replies.

TMS sandbox: https://d2fx6o52qv8n2b.cloudfront.net (docs at /). Create a key with POST /v1/sandbox/tenants. Each key gets its own copy of these 2,000 NDR events, with its own AWB and NDR id prefix and fresh attempt times.
