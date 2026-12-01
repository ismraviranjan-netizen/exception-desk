from exceptiondesk.rules import (ACTIONS, MAX_SIGNAL_AGE_DAYS, MIN_MONEY_AT_RISK,
                                 MIN_RETURN_ON_FIX, verdict)


def m(**over):
    base = {"signal_age_days": 0, "money_at_risk": 50_000, "money_saved": 40_000,
            "return_on_fix": 4.0, "fix": "EXPEDITE"}
    return dict(base, **over)


def test_a_fix_that_pays_is_proposed_by_its_own_name():
    assert verdict(m())["action"] == "EXPEDITE"
    assert verdict(m(fix="TRANSFER"))["action"] == "TRANSFER"


def test_a_stale_signal_wins_over_everything_else():
    assert verdict(m(signal_age_days=MAX_SIGNAL_AGE_DAYS))["action"] == "EXPEDITE"      # exactly at the limit is fine
    assert verdict(m(signal_age_days=MAX_SIGNAL_AGE_DAYS + 1))["action"] == "CHECK_DATA"


def test_small_alerts_are_only_monitored():
    assert verdict(m(money_at_risk=MIN_MONEY_AT_RISK - 1))["action"] == "MONITOR"
    assert verdict(m(money_at_risk=MIN_MONEY_AT_RISK))["action"] == "EXPEDITE"


def test_a_fix_must_clear_the_return_bar():
    assert verdict(m(return_on_fix=MIN_RETURN_ON_FIX))["action"] == "EXPEDITE"
    assert verdict(m(return_on_fix=MIN_RETURN_ON_FIX - 0.01))["action"] == "ACCEPT"


def test_a_fix_that_saves_nothing_is_never_proposed():
    assert verdict(m(money_saved=0, return_on_fix=0.0))["action"] == "ACCEPT"


def test_every_verdict_is_a_known_action_with_a_reason():
    for case in (m(), m(fix="TRANSFER"), m(signal_age_days=9), m(money_at_risk=10), m(return_on_fix=0.2)):
        v = verdict(case)
        assert v["action"] in ACTIONS and v["reason"].endswith(".")
