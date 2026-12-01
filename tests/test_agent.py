import json

import pytest

from exceptiondesk import approval
from exceptiondesk.agent import MAX_STEPS, ScriptedBrain, review_alert
from exceptiondesk.data import generate
from exceptiondesk.grounding import numbers_in, ungrounded_numbers
from exceptiondesk.metrics import Store
from exceptiondesk.tools import ToolBox


@pytest.fixture
def box(tmp_path):
    return ToolBox(Store(generate(seed=7)), str(tmp_path / "proposals.jsonl"))


def test_scripted_review_records_one_grounded_proposal(box):
    out = review_alert("A-0001", box)
    assert out["stopped"] == "done" and out["proposal"] == "PRP-0001"
    rows = approval.list_all(box.proposals_path)
    assert len(rows) == 1 and rows[0]["status"] == "pending"
    assert rows[0]["action"] == box.seen["A-0001"]["rule_action"]


def test_both_alert_types_go_through_the_same_loop(box):
    assert box.call("get_alert_metrics", {"alert_id": "A-0001"})["type"] == "LATE_DELIVERY"
    assert box.call("get_alert_metrics", {"alert_id": "A-0004"})["type"] == "STOCKOUT_RISK"
    assert review_alert("A-0004", box)["stopped"] == "done"


def test_cannot_propose_before_looking(box):
    res = box.call("propose_action", {"alert_id": "A-0001", "action": "EXPEDITE", "rationale": "Looks fine."})
    assert "error" in res and approval.list_all(box.proposals_path) == []


def test_cannot_override_the_rule(box):
    m = box.call("get_alert_metrics", {"alert_id": "A-0001"})
    wrong = "MONITOR" if m["rule_action"] != "MONITOR" else "EXPEDITE"
    res = box.call("propose_action", {"alert_id": "A-0001", "action": wrong, "rationale": "I disagree."})
    assert "not yours to override" in res["error"]


def test_invented_numbers_are_rejected(box):
    m = box.call("get_alert_metrics", {"alert_id": "A-0001"})
    res = box.call("propose_action", {"alert_id": "A-0001", "action": m["rule_action"],
                                      "rationale": "This is 987.6 days late and puts 123456789 at risk."})
    assert "not in the tool results" in res["error"]
    assert approval.list_all(box.proposals_path) == []


def test_numbers_from_another_alert_do_not_count_as_grounded(box):
    other = box.call("get_alert_metrics", {"alert_id": "A-0033"})
    m = box.call("get_alert_metrics", {"alert_id": "A-0002"})
    res = box.call("propose_action", {"alert_id": "A-0002", "action": m["rule_action"],
                                      "rationale": f"Money at risk is {other['money_at_risk']}."})
    assert "not in the tool results" in res["error"]


def test_unknown_alert_returns_an_error_not_a_crash(box):
    assert "error" in box.call("get_alert_metrics", {"alert_id": "A-9999"})
    assert "error" in box.call("get_queue_position", {"alert_id": "A-9999"})
    assert "error" in box.call("no_such_tool", {})
    out = review_alert("A-9999", box)
    assert out["stopped"] == "done" and out["proposal"] is None and "could not be reviewed" in out["summary"]


def test_kill_switch_stops_before_any_step(box, monkeypatch):
    monkeypatch.setenv("EXCEPTION_DESK_KILL", "1")
    out = review_alert("A-0001", box)
    assert out["stopped"] == "kill_switch" and out["steps"] == 0
    assert approval.list_all(box.proposals_path) == []


def test_step_cap_stops_a_brain_that_never_finishes(box):
    class Looper:
        def reply(self, messages):
            return {"stop_reason": "tool_use", "output_tokens": 10, "content": [
                {"type": "tool_use", "id": "x", "name": "get_alert_metrics", "input": {"alert_id": "A-0001"}}]}
    out = review_alert("A-0001", box, Looper())
    assert out["stopped"] == "step_cap" and out["steps"] == MAX_STEPS and out["proposal"] is None


def test_token_budget_stops_a_wasteful_brain(box):
    class Chatty:
        def reply(self, messages):
            return {"stop_reason": "tool_use", "output_tokens": 5000, "content": [
                {"type": "tool_use", "id": "x", "name": "get_alert_metrics", "input": {"alert_id": "A-0001"}}]}
    assert review_alert("A-0001", box, Chatty())["stopped"] == "budget"


def test_approval_needs_a_name_and_is_final(box):
    review_alert("A-0001", box)
    with pytest.raises(ValueError):
        approval.decide(box.proposals_path, "PRP-0001", " ", approve=True)
    row = approval.decide(box.proposals_path, "PRP-0001", "Asha Rao", approve=True)
    assert row["status"] == "approved" and row["decided_by"] == "Asha Rao"
    with pytest.raises(ValueError):
        approval.decide(box.proposals_path, "PRP-0001", "Asha Rao", approve=False)


def test_number_extraction_ignores_ids():
    text = "A-0007: SHP-0012 for CUST-03 from DC-02 is 4 days late on SKU-0009, 1,200 units, return 2.5x."
    assert numbers_in(text) == [4.0, 1200.0, 2.5]
    assert ungrounded_numbers("a return of 2.5x", {"return_on_fix": 2.5}) == []
    assert ungrounded_numbers("a return of 2.9x", {"return_on_fix": 2.5}) == [2.9]


def test_tool_results_are_json_serialisable(box):
    json.dumps(box.call("get_alert_metrics", {"alert_id": "A-0002"}))
    json.dumps(box.call("get_alert_metrics", {"alert_id": "A-0004"}))
    json.dumps(box.call("get_queue_position", {"alert_id": "A-0002"}))


def test_reviewing_an_alert_twice_does_not_duplicate_the_proposal(box):
    first = review_alert("A-0001", box)
    second = review_alert("A-0001", box)
    assert first["proposal"] == second["proposal"] == "PRP-0001"
    assert "already waiting" in second["summary"]
    assert len(approval.list_all(box.proposals_path)) == 1
    # once a person has decided, a fresh review may propose again
    approval.decide(box.proposals_path, "PRP-0001", "Asha Rao", approve=False)
    assert review_alert("A-0001", box)["proposal"] == "PRP-0002"
