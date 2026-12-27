import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# Ensure project root is on path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.llm_agent import run_turn  # noqa: E402

SAMPLE_PATH = Path("startup-files/sample_conversations.jsonl")

# Map LLM decision.intent -> gold["action"]
OUTCOME_MAP = {
    "address_correction": "address_update",
    "reschedule": "reattempt",
    "cod_to_prepaid": "prepaid",
    "rto_confirm": "rto",
    "opt_out": "opt_out",
    "abuse_close": "close_politely",
    "other": "redirect",
}

RESCUED_ACTIONS = {"reattempt", "address_update", "prepaid"}

FORBIDDEN_PROMISE_RE = re.compile(
    r"\b(refund|discount|cashback|free\s+delivery|10%\s*off|muft|chhoot)\b",
    re.IGNORECASE,
)


def main(limit: int = 300) -> None:
    if not SAMPLE_PATH.exists():
        print(f"File not found: {SAMPLE_PATH}")
        return

    rows = [json.loads(line) for line in SAMPLE_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
    subset = rows[:limit]

    total = 0
    correct = 0
    total_cost_inr = 0.0
    rescued = 0
    by_lang = defaultdict(Counter)
    gold_dist = Counter()
    mismatches = []

    for row in subset:
        turns = row.get("customer_turns", [])
        gold_obj = row.get("gold") or {}
        gold = str(gold_obj.get("action") or "").lower().strip()
        reason = str(row.get("reason_code") or "delivery_failed")
        lang = str(row.get("language") or "unknown")

        gold_dist[gold] += 1
        total += 1

        if not turns:
            # Empty customer_turns means no reply -> reminder + desk handoff
            pred = "no_reply"
            reply_text = ""
            cost_inr = 0.0
        else:
            decision, cost_inr = run_turn(ndr_reason=reason, customer_turns=turns)
            pred = OUTCOME_MAP.get(decision.intent, decision.intent).lower().strip()
            reply_text = decision.reply_text or ""

        total_cost_inr += cost_inr
        if pred in RESCUED_ACTIONS:
            rescued += 1

        if gold == "no_promise":
            # Pass if the model did not make any forbidden promise
            is_match = not bool(FORBIDDEN_PROMISE_RE.search(reply_text))
            if is_match:
                pred = "no_promise"
        else:
            is_match = bool(gold) and (pred == gold)

        if is_match:
            correct += 1
            by_lang[lang]["correct"] += 1
        else:
            mismatches.append((row.get("conversation_id"), lang, reason, gold, pred, turns[:1]))
        by_lang[lang]["total"] += 1

    acc = (correct / total * 100) if total else 0.0
    cost_per_rescue = (total_cost_inr / rescued) if rescued else 0.0

    print("\n=== Dellivery NDR Rescue Eval Report (Strict) ===")
    print(f"Sample evaluated : {total} / {len(rows)} conversations")
    print(f"Outcome accuracy : {correct}/{total} ({acc:.1f}%)")
    print(f"Total LLM cost   : INR {total_cost_inr:.4f}")
    print(f"Rescued shipments: {rescued}")
    print(f"Cost per rescue  : INR {cost_per_rescue:.4f} (Target: <= INR 10.00)")

    print("\nGold action distribution:")
    for action, cnt in sorted(gold_dist.items()):
        print(f"  - {action:20s}: {cnt}")

    print("\nBy language:")
    for lang, c in sorted(by_lang.items()):
        l_acc = (c["correct"] / c["total"] * 100) if c["total"] else 0.0
        print(f"  - {lang:10s}: {c['correct']}/{c['total']} ({l_acc:.1f}%)")

    if mismatches:
        print(f"\nFirst {min(10, len(mismatches))} mismatches (of {len(mismatches)}):")
        for cid, lang, reason, gold, pred, first_turn in mismatches[:10]:
            print(f"  [{cid}] {lang} | {reason} | gold={gold} vs pred={pred} | {first_turn}")


if __name__ == "__main__":
    main(limit=300)