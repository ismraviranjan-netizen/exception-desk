"""One agent loop with two brains: Claude for real runs, a scripted one for tests and evals."""
from __future__ import annotations

import json
import os

from .data import LATE
from .tools import TOOLS, ToolBox

SYSTEM = (
    "You work on a supply chain control tower's exception desk, supporting a planner. "
    "For the alert you are given: call get_alert_metrics, call get_queue_position for the same alert, "
    "then call propose_action exactly once. The action must be the rule_action you were given. "
    "Write the rationale in two or three plain sentences a planner can check. "
    "Quote only numbers that appear in the tool results, and do no arithmetic of your own. "
    "After the proposal is recorded, reply with a one-line summary. "
    "If the tool says a proposal is already pending for the alert, say so and stop."
)
MAX_STEPS = 6
MAX_OUTPUT_TOKENS = 4000   # per review; the loop stops when this budget is spent


def _days(n) -> str:
    return f"{n} day" if n == 1 else f"{n} days"


class ScriptedBrain:
    """Deterministic stand-in for the model. Follows the same tool protocol."""

    def reply(self, messages: list[dict]) -> dict:
        results = {}
        for msg in messages:
            if msg["role"] == "user" and isinstance(msg["content"], list):
                for block in msg["content"]:
                    if block.get("type") == "tool_result":
                        results[block["tool_use_id"]] = json.loads(block["content"])
        alert_id = messages[0]["content"].split()[-1].rstrip(".")
        if "m" not in results:
            return self._use("m", "get_alert_metrics", {"alert_id": alert_id})
        m = results["m"]
        if "error" in m:
            return self._say(f"{alert_id}: could not be reviewed ({m['error']}).")
        if "q" not in results:
            return self._use("q", "get_queue_position", {"alert_id": alert_id})
        if "p" not in results:
            return self._use("p", "propose_action", {
                "alert_id": alert_id, "action": m["rule_action"],
                "rationale": self._rationale(m, results["q"]),
            })
        p = results["p"]
        if "recorded" in p:
            return self._say(f"{alert_id}: {m['rule_action']} recorded for approval.")
        if "already_pending" in p:
            return self._say(f"{alert_id}: {p['already_pending']} is already waiting for a decision; nothing new recorded.")
        return self._say(f"{alert_id}: proposal was refused ({p.get('error', 'unknown reason')}).")

    @staticmethod
    def _use(tool_id: str, name: str, args: dict) -> dict:
        return {"stop_reason": "tool_use", "output_tokens": 60,
                "content": [{"type": "tool_use", "id": tool_id, "name": name, "input": args}]}

    @staticmethod
    def _say(text: str) -> dict:
        return {"stop_reason": "end_turn", "output_tokens": 30, "content": [{"type": "text", "text": text}]}

    @staticmethod
    def _rationale(m: dict, q: dict) -> str:
        late = m["type"] == LATE
        if late:
            head = (f"Shipment {m['shipment_id']} for {m['customer']} is running {_days(m['delay_days'])} late "
                    f"on an order worth {m['order_value']}. ")
        else:
            head = (f"{m['dc']} holds {m['on_hand']} units of {m['sku']}, about {_days(m['days_of_cover'])} of cover, "
                    f"and the next inbound is {_days(m['days_to_inbound'])} away, "
                    f"so it would be out of stock for {_days(m['stockout_days'])}. ")
        money = (f"Money at risk is {m['money_at_risk']}, rank {q['rank']} of {q['open_alerts']} open alerts "
                 f"and {q['share_of_risk_pct']}% of the queue. ")
        fix = "Expediting" if late else f"A transfer from {m['donor_dc']}"
        if m["rule_action"] in ("EXPEDITE", "TRANSFER"):
            tail = (f"{fix} costs {m['fix_cost']} and saves {m['money_saved']}, "
                    f"a return of {m['return_on_fix']}x.")
        elif m["rule_action"] == "ACCEPT" and not late and m["transfer_units"] == 0:
            tail = (f"{m['donor_dc']} can spare {m['transfer_units']} units in time, "
                    f"so accept the gap and warn the sales team.")
        elif m["rule_action"] == "ACCEPT":
            tail = (f"{fix} costs {m['fix_cost']} but saves only {m['money_saved']}, "
                    f"so accept the hit and warn the {'customer' if late else 'sales team'}.")
        elif m["rule_action"] == "CHECK_DATA":
            what = "carrier update" if late else "stock count"
            tail = f"The {what} is {_days(m['signal_age_days'])} old, so confirm it before spending anything."
        else:
            tail = m["rule_reason"]
        return head + money + tail


class ClaudeBrain:
    """Claude through the Anthropic SDK. Needs `pip install anthropic` and ANTHROPIC_API_KEY."""

    def __init__(self, model: str | None = None):
        import anthropic  # imported here so the offline path has no dependencies
        self.client = anthropic.Anthropic()
        self.model = model or os.environ.get("EXCEPTION_DESK_MODEL", "claude-sonnet-5-5")

    def reply(self, messages: list[dict]) -> dict:
        r = self.client.messages.create(
            model=self.model, max_tokens=800, system=SYSTEM, tools=TOOLS, messages=messages)
        content = []
        for block in r.content:
            if block.type == "text":
                content.append({"type": "text", "text": block.text})
            elif block.type == "tool_use":
                content.append({"type": "tool_use", "id": block.id, "name": block.name, "input": block.input})
        return {"stop_reason": r.stop_reason, "output_tokens": r.usage.output_tokens, "content": content}


def review_alert(alert_id: str, toolbox: ToolBox, brain=None) -> dict:
    """Run one review. Returns the transcript summary, including why the loop stopped."""
    if os.environ.get("EXCEPTION_DESK_KILL") == "1":
        return {"alert_id": alert_id, "stopped": "kill_switch", "steps": 0, "proposal": None, "summary": ""}
    brain = brain or ScriptedBrain()
    messages = [{"role": "user", "content": f"Review alert {alert_id}"}]
    proposal, summary, spent, stopped = None, "", 0, "step_cap"
    for step in range(1, MAX_STEPS + 1):
        out = brain.reply(messages)
        spent += out["output_tokens"]
        messages.append({"role": "assistant", "content": out["content"]})
        calls = [b for b in out["content"] if b["type"] == "tool_use"]
        if not calls:
            summary = " ".join(b["text"] for b in out["content"] if b["type"] == "text")
            stopped = "done"
            break
        results = []
        for c in calls:
            res = toolbox.call(c["name"], c["input"])
            if c["name"] == "propose_action":
                proposal = res.get("recorded") or res.get("already_pending") or proposal
            results.append({"type": "tool_result", "tool_use_id": c["id"], "content": json.dumps(res)})
        messages.append({"role": "user", "content": results})
        if spent >= MAX_OUTPUT_TOKENS:
            stopped = "budget"
            break
    return {"alert_id": alert_id, "stopped": stopped, "steps": step, "proposal": proposal,
            "summary": summary, "output_tokens": spent}
