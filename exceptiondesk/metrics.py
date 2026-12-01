"""Money at risk and the value of a fix, in plain Python. The model never does this arithmetic."""
from __future__ import annotations

from .data import LATE, STOCK, TODAY


class Store:
    """In-memory view of the four tables with the lookups the metrics need."""

    def __init__(self, dataset: dict, today: int = TODAY):
        self.today = today
        self.products = {p["sku"]: p for p in dataset["products"]}
        self.customers = {c["customer"]: c for c in dataset["customers"]}
        self.shipments = {s["alert_id"]: s for s in dataset["shipments"]}
        self.stock = {s["alert_id"]: s for s in dataset["stock_alerts"]}
        self.alert_ids = sorted(list(self.shipments) + list(self.stock))


def late_cost(order_value: float, order_margin: float, delay: int, penalty_pct: float, cancel_after: int):
    """(penalty, lost margin) for a shipment that arrives `delay` days after the promise."""
    penalty = order_value * penalty_pct if delay > 0 else 0.0
    lost_margin = order_margin if delay > cancel_after else 0.0     # the customer cancels the order
    return penalty, lost_margin


def _ratio(saved: float, cost: float) -> float:
    return round(saved / cost, 2) if cost else 0.0


def late_metrics(store: Store, alert_id: str) -> dict:
    s = store.shipments[alert_id]
    prod, cust = store.products[s["sku"]], store.customers[s["customer"]]
    pct, limit = cust["late_penalty_pct"], cust["cancel_after_days"]
    order_value = s["units"] * prod["unit_price"]
    order_margin = s["units"] * prod["unit_margin"]
    delay = max(0, s["eta_day"] - s["promised_day"])
    penalty, lost_margin = late_cost(order_value, order_margin, delay, pct, limit)
    risk = penalty + lost_margin

    delay_after = max(0, delay - s["expedite_saves_days"])          # what expediting would leave
    risk_after = sum(late_cost(order_value, order_margin, delay_after, pct, limit))
    saved = risk - risk_after
    return {
        "alert_id": alert_id, "type": LATE, "shipment_id": s["shipment_id"], "customer": s["customer"],
        "sku": s["sku"], "dc": s["origin_dc"], "carrier": s["carrier"], "units": s["units"],
        "order_value": round(order_value), "delay_days": delay,
        "late_penalty_pct": round(pct * 100, 1), "cancel_after_days": limit,
        "penalty": round(penalty), "lost_margin_if_cancelled": round(lost_margin),
        "money_at_risk": round(risk), "signal_age_days": s["signal_age_days"],
        "fix": "EXPEDITE", "fix_cost": s["expedite_cost"], "delay_after_fix": delay_after,
        "money_saved": round(saved), "net_benefit": round(saved - s["expedite_cost"]),
        "return_on_fix": _ratio(saved, s["expedite_cost"]),
    }


def stock_metrics(store: Store, alert_id: str) -> dict:
    s = store.stock[alert_id]
    margin, demand = store.products[s["sku"]]["unit_margin"], s["daily_demand"]
    cover = s["on_hand"] / demand                                   # days until the shelf is empty
    days_to_inbound = s["inbound_day"] - store.today
    stockout_days = max(0.0, days_to_inbound - cover)
    lost_units = stockout_days * demand
    risk = lost_units * margin

    unavoidable = min(stockout_days, max(0.0, s["transfer_days"] - cover))   # empty before the transfer lands
    recovered = min(s["donor_units"], (stockout_days - unavoidable) * demand)
    saved = recovered * margin
    return {
        "alert_id": alert_id, "type": STOCK, "sku": s["sku"], "dc": s["dc"],
        "on_hand": s["on_hand"], "daily_demand": demand, "days_of_cover": round(cover, 1),
        "days_to_inbound": days_to_inbound, "stockout_days": round(stockout_days, 1),
        "lost_units": round(lost_units), "unit_margin": margin,
        "money_at_risk": round(risk), "signal_age_days": s["signal_age_days"],
        "fix": "TRANSFER", "donor_dc": s["donor_dc"], "transfer_units": round(recovered),
        "transfer_days": s["transfer_days"], "fix_cost": s["transfer_cost"],
        "money_saved": round(saved), "net_benefit": round(saved - s["transfer_cost"]),
        "return_on_fix": _ratio(saved, s["transfer_cost"]),
    }


def alert_metrics(store: Store, alert_id: str) -> dict:
    """Everything known about one alert, as a flat dict of rounded numbers."""
    if alert_id in store.shipments:
        return late_metrics(store, alert_id)
    return stock_metrics(store, alert_id)        # raises KeyError for an unknown alert


def queue(store: Store) -> list[dict]:
    """Every open alert, biggest money at risk first, with its share of the total."""
    rows = sorted((alert_metrics(store, a) for a in store.alert_ids),
                  key=lambda m: (-m["money_at_risk"], m["alert_id"]))
    total = sum(m["money_at_risk"] for m in rows)
    running = 0
    for rank, m in enumerate(rows, 1):
        running += m["money_at_risk"]
        m["rank"] = rank
        m["share_of_risk_pct"] = round(100 * m["money_at_risk"] / total, 1) if total else 0.0
        m["cumulative_share_pct"] = round(100 * running / total, 1) if total else 0.0
    return rows


def queue_position(store: Store, alert_id: str) -> dict:
    """Where one alert stands among all open alerts."""
    rows = queue(store)
    m = next(r for r in rows if r["alert_id"] == alert_id) if alert_id in store.alert_ids else None
    if m is None:
        raise KeyError(alert_id)
    return {
        "alert_id": alert_id, "rank": m["rank"], "open_alerts": len(rows),
        "total_money_at_risk": sum(r["money_at_risk"] for r in rows),
        "share_of_risk_pct": m["share_of_risk_pct"], "cumulative_share_pct": m["cumulative_share_pct"],
    }
