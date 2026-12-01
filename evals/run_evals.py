"""Eval gate: does the full pipeline reach the planted answer, with grounded reasons?

Each synthetic alert is generated from a known archetype (the fix pays, the fix costs too much,
too small to matter, or the signal is stale). The agent must reach the matching action, record
exactly one proposal, and quote only numbers that exist in its tool results. The queue must also
be in true money order. Run over several seeds so one lucky dataset cannot pass the gate.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from exceptiondesk import approval                          # noqa: E402
from exceptiondesk.agent import ScriptedBrain, review_alert  # noqa: E402
from exceptiondesk.data import LATE, STOCK, expected_action, generate  # noqa: E402
from exceptiondesk.grounding import ungrounded_numbers       # noqa: E402
from exceptiondesk.metrics import Store, queue               # noqa: E402
from exceptiondesk.tools import ToolBox                      # noqa: E402

SEEDS = [7, 11, 23, 42, 101]


def run(seeds=SEEDS) -> dict:
    total = correct = grounded = ranked = 0
    misses = []
    for seed in seeds:
        dataset = generate(seed=seed)
        store = Store(dataset)
        risks = [m["money_at_risk"] for m in queue(store)]
        ranked += risks == sorted(risks, reverse=True)
        planted = [(LATE, s) for s in dataset["shipments"]] + [(STOCK, s) for s in dataset["stock_alerts"]]
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "proposals.jsonl")
            box = ToolBox(store, path)
            for alert_type, alert in planted:
                alert_id = alert["alert_id"]
                out = review_alert(alert_id, box, ScriptedBrain())
                proposals = [p for p in approval.list_all(path) if p["alert_id"] == alert_id]
                want = expected_action(alert_type, alert["archetype"])
                got = proposals[0]["action"] if len(proposals) == 1 and out["stopped"] == "done" else None
                total += 1
                if got == want:
                    correct += 1
                else:
                    misses.append({"seed": seed, "alert": alert_id, "want": want, "got": got})
                if proposals and not ungrounded_numbers(
                        proposals[0]["rationale"], box.seen[alert_id], box.positions[alert_id]):
                    grounded += 1
    return {"cases": total, "action_accuracy": round(correct / total, 3),
            "grounded_rate": round(grounded / total, 3),
            "queues_in_money_order": f"{ranked}/{len(seeds)}", "misses": misses}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--threshold", type=float, default=0.95)
    args = ap.parse_args()
    result = run()
    result["gate"] = "PASS" if (result["action_accuracy"] >= args.threshold
                                and result["grounded_rate"] == 1.0
                                and result["queues_in_money_order"] == f"{len(SEEDS)}/{len(SEEDS)}") else "FAIL"
    print(json.dumps(result, indent=2))
    sys.exit(0 if result["gate"] == "PASS" else 1)
