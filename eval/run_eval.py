import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# Ensure project root is on path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.llm_agent import run_turn  # noqa: E402

SAMPLE_PATH = Path("startup-files/sample_conversations.jsonl")
OUTCOME_MAP = {
    "reschedule": "rescheduled",
    "address_correction": "address_updated",
    "cod_to_prepaid": "cod_to_prepaid",
    "rto_confirm": "rto",
    "opt_out": "opted_out",
    "abuse_close": "closed_abuse",
}


def main(limit: int = 30) -> None:
    if not SAMPLE_PATH.exists():
        print(f"File not found: {SAMPLE_PATH}")
        return

    rows = [json.loads(line) for line in SAMPLE_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
    subset = rows[:limit]

    total = 0
    correct = 0
    total_cost_inr = 0.0
    rescued = 0
    by_lang = defaultdict(lambda: Counter())

    for row in subset:
        turns = row.get("customer_turns", [])
        gold = str(row.get("gold_outcome") or row.get("outcome") or "").lower().strip()
        reason = str(row.get("ndr_reason") or row.get("reason") or "delivery_failed")
        lang = str(row.get("language") or "unknown")

        total += 1
        if not turns:
            # Empty customer_turns means no reply -> reminder + desk handoff
            pred = "no_reply"
            cost_inr = 0.0
        else:
            decision, cost_inr = run_turn(ndr_reason=reason, customer_turns=turns)
            pred = OUTCOME_MAP.get(decision.intent, decision.intent)

        total_cost_inr += cost_inr
        if pred in ("rescheduled", "address_updated", "cod_to_prepaid"):
            rescued += 1

        is_match = (pred == gold) or (gold in pred) or (pred in gold)
        if is_match:
            correct += 1
            by_lang[lang]["correct"] += 1
        by_lang[lang]["total"] += 1

    acc = (correct / total * 100) if total else 0.0
    cost_per_rescue = (total_cost_inr / rescued) if rescued else 0.0

    print("\n=== Dellivery NDR Rescue Eval Report ===")
    print(f"Sample evaluated : {total} / {len(rows)} conversations")
    print(f"Outcome accuracy : {correct}/{total} ({acc:.1f}%)")
    print(f"Total LLM cost   : INR {total_cost_inr:.4f}")
    print(f"Rescued shipments: {rescued}")
    print(f"Cost per rescue  : INR {cost_per_rescue:.4f} (Target: <= INR 10.00)")
    print("\nBy language:")
    for lang, c in sorted(by_lang.items()):
        l_acc = (c["correct"] / c["total"] * 100) if c["total"] else 0.0
        print(f"  - {lang:10s}: {c['correct']}/{c['total']} ({l_acc:.1f}%)")


if __name__ == "__main__":
    main(limit=30)  # Change to 300 for the full benchmark run