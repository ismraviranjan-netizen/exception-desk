"""The decision rule. Maths decides the action; the model only explains it."""
from __future__ import annotations

MAX_SIGNAL_AGE_DAYS = 3      # older than this, the ETA or stock count is not trusted
MIN_MONEY_AT_RISK = 5000     # below this the alert is not worth a planner's time
MIN_RETURN_ON_FIX = 1.5      # a fix must save at least this much per rupee it costs

ACTIONS = ("EXPEDITE", "TRANSFER", "ACCEPT", "MONITOR", "CHECK_DATA")


def verdict(m: dict) -> dict:
    """Return {'action', 'reason'} for one alert's metrics."""
    if m["signal_age_days"] > MAX_SIGNAL_AGE_DAYS:
        action = "CHECK_DATA"
        reason = "The last update is too old to act on, so confirm the facts first."
    elif m["money_at_risk"] < MIN_MONEY_AT_RISK:
        action = "MONITOR"
        reason = "Too little money is at risk to justify paying for a fix."
    elif m["money_saved"] > 0 and m["return_on_fix"] >= MIN_RETURN_ON_FIX:
        action = m["fix"]            # EXPEDITE for a late delivery, TRANSFER for a stock-out risk
        reason = "The fix saves clearly more than it costs."
    else:
        action = "ACCEPT"
        reason = "No available fix pays for itself, so accept the hit and warn the people affected."
    return {"action": action, "reason": reason}
