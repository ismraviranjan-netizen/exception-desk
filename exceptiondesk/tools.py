"""The agent's tools. Each one is a narrow door onto the data or the proposal file."""
from __future__ import annotations

from . import approval
from .grounding import ungrounded_numbers
from .metrics import Store, alert_metrics, queue_position
from .rules import ACTIONS, verdict

_ALERT = {"type": "object", "properties": {"alert_id": {"type": "string"}}, "required": ["alert_id"]}
TOOLS = [
    {
        "name": "get_alert_metrics",
        "description": ("Money at risk for one alert, what the available fix costs and saves, "
                        "plus the action the decision rule reaches."),
        "input_schema": _ALERT,
    },
    {
        "name": "get_queue_position",
        "description": "Rank of one alert among all open alerts, and its share of the total money at risk.",
        "input_schema": _ALERT,
    },
    {
        "name": "propose_action",
        "description": ("Record one recommended action for an alert, for a planner to approve. "
                        "The action must equal the rule_action from get_alert_metrics, and every "
                        "number in the rationale must come from the tool results."),
        "input_schema": {
            "type": "object",
            "properties": {
                "alert_id": {"type": "string"},
                "action": {"type": "string", "enum": list(ACTIONS)},
                "rationale": {"type": "string"},
            },
            "required": ["alert_id", "action", "rationale"],
        },
    },
]


class ToolBox:
    def __init__(self, store: Store, proposals_path: str):
        self.store = store
        self.proposals_path = proposals_path
        self.seen: dict[str, dict] = {}        # results the agent has actually looked at
        self.positions: dict[str, dict] = {}

    def call(self, name: str, args: dict) -> dict:
        try:
            return getattr(self, f"_{name}")(**args)
        except (KeyError, TypeError, AttributeError) as e:
            return {"error": f"{type(e).__name__}: {e}"}

    def _get_alert_metrics(self, alert_id: str) -> dict:
        m = alert_metrics(self.store, alert_id)
        v = verdict(m)
        out = dict(m, rule_action=v["action"], rule_reason=v["reason"])
        self.seen[alert_id] = out
        return out

    def _get_queue_position(self, alert_id: str) -> dict:
        q = queue_position(self.store, alert_id)
        self.positions[alert_id] = q
        return q

    def _propose_action(self, alert_id: str, action: str, rationale: str) -> dict:
        m = self.seen.get(alert_id)
        if m is None:
            return {"error": "Call get_alert_metrics for this alert before proposing."}
        if action != m["rule_action"]:
            return {"error": f"Action must be {m['rule_action']}; the decision rule is not yours to override."}
        bad = ungrounded_numbers(rationale, m, self.positions.get(alert_id, {}))
        if bad:
            return {"error": f"These numbers are not in the tool results: {bad}. Rewrite the rationale."}
        for existing in approval.list_all(self.proposals_path):
            if existing["alert_id"] == alert_id and existing["status"] == "pending":
                return {"already_pending": existing["proposal_id"], "status": "pending",
                        "note": "This alert already has a proposal waiting for a decision. Nothing new was recorded."}
        p = approval.add(self.proposals_path, {
            "alert_id": alert_id, "type": m["type"], "action": action, "rationale": rationale,
            "money_at_risk": m["money_at_risk"], "fix_cost": m["fix_cost"],
        })
        return {"recorded": p["proposal_id"], "status": p["status"]}
