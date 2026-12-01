"""Synthetic control tower data. Nothing here comes from a real company.

Each alert is generated from one of four archetypes, and the archetype is kept as a
planted label so the evals can check the pipeline against a known truth.
"""
from __future__ import annotations

import csv
import os
import random

TODAY = 100                      # the day the desk is looking at; all other days are relative to it
LATE, STOCK = "LATE_DELIVERY", "STOCKOUT_RISK"

CATEGORIES = ["Beverages", "Snacks", "Personal Care", "Home Care"]
DCS = [f"DC-{i:02d}" for i in range(1, 7)]
CARRIERS = ["Carrier A", "Carrier B", "Carrier C", "Carrier D"]

ARCHETYPE_CYCLE = ["fix_pays", "fix_too_costly", "small", "fix_pays",
                   "fix_too_costly", "small", "stale_signal", "fix_pays"]


def expected_action(alert_type: str, archetype: str) -> str:
    """archetype -> the action a sound planner should reach."""
    if archetype == "fix_pays":
        return "EXPEDITE" if alert_type == LATE else "TRANSFER"
    return {"fix_too_costly": "ACCEPT", "small": "MONITOR", "stale_signal": "CHECK_DATA"}[archetype]


def _late(rng: random.Random, alert_id: str, n: int, arch: str, products: list, customers: list) -> dict:
    prod, cust = rng.choice(products), rng.choice(customers)
    pct, limit = cust["late_penalty_pct"], cust["cancel_after_days"]
    shape = rng.choice(["fix_pays", "fix_too_costly", "small"]) if arch == "stale_signal" else arch
    if shape == "fix_pays":          # so late the customer would cancel; expediting rescues the order
        units = max(1, round(rng.uniform(300_000, 1_500_000) / prod["unit_price"]))
        delay = limit + rng.randint(1, 3)
        delay_after = rng.randint(0, limit)
        saved = units * prod["unit_margin"] + (units * prod["unit_price"] * pct if delay_after == 0 else 0)
        cost = saved * rng.uniform(0.1, 0.5)
    else:                            # late but not cancelled: only the penalty is at stake
        target = rng.uniform(6_500, 40_000) if shape == "fix_too_costly" else rng.uniform(500, 4_000)
        units = max(1, round(target / pct / prod["unit_price"]))
        delay = rng.randint(1, limit)
        delay_after = 0
        penalty = units * prod["unit_price"] * pct
        cost = penalty * (rng.uniform(0.8, 2.5) if shape == "fix_too_costly" else rng.uniform(0.2, 3.0))
    promised = TODAY + rng.randint(0, 4)
    return {
        "alert_id": alert_id, "shipment_id": f"SHP-{n:04d}", "customer": cust["customer"], "sku": prod["sku"],
        "units": units, "origin_dc": rng.choice(DCS), "carrier": rng.choice(CARRIERS),
        "promised_day": promised, "eta_day": promised + delay,
        "expedite_cost": round(cost), "expedite_saves_days": delay - delay_after,
        "signal_age_days": rng.randint(4, 9) if arch == "stale_signal" else rng.randint(0, 2),
        "archetype": arch,
    }


def _stock(rng: random.Random, alert_id: str, arch: str, products: list) -> dict:
    prod = rng.choice(products)
    dc = rng.choice(DCS)
    donor = rng.choice([d for d in DCS if d != dc])
    shape = rng.choice(["fix_pays", "fix_too_costly", "small"]) if arch == "stale_signal" else arch
    gap, cover = rng.randint(3, 8), rng.randint(1, 4)   # days out of stock, days of stock left
    target = {"fix_pays": rng.uniform(20_000, 400_000), "fix_too_costly": rng.uniform(6_500, 40_000),
              "small": rng.uniform(500, 4_000)}[shape]
    demand = max(1, round(target / (gap * prod["unit_margin"])))
    transfer_days = rng.randint(1, cover + 1)
    no_donor = shape == "fix_too_costly" and rng.random() < 0.5
    donor_units = 0 if no_donor else round(gap * demand * rng.uniform(0.6, 1.5))
    unavoidable = max(0, transfer_days - cover)
    saved = min(donor_units, (gap - unavoidable) * demand) * prod["unit_margin"]
    if no_donor:
        cost = rng.uniform(3_000, 15_000)
    elif shape == "fix_pays":
        cost = saved * rng.uniform(0.1, 0.5)
    else:
        cost = saved * (rng.uniform(0.8, 2.5) if shape == "fix_too_costly" else rng.uniform(0.2, 3.0))
    return {
        "alert_id": alert_id, "dc": dc, "sku": prod["sku"], "on_hand": cover * demand, "daily_demand": demand,
        "inbound_day": TODAY + cover + gap, "donor_dc": donor, "donor_units": donor_units,
        "transfer_days": transfer_days, "transfer_cost": round(cost),
        "signal_age_days": rng.randint(4, 9) if arch == "stale_signal" else rng.randint(0, 2),
        "archetype": arch,
    }


def generate(seed: int = 7, n_alerts: int = 60, n_skus: int = 20) -> dict:
    """Return {'products', 'customers', 'shipments', 'stock_alerts'} as lists of dicts."""
    rng = random.Random(seed)
    products = []
    for i in range(n_skus):
        price = rng.choice([40, 60, 90, 120, 180, 250, 400, 600])
        products.append({"sku": f"SKU-{i + 1:04d}", "category": CATEGORIES[i % len(CATEGORIES)],
                         "unit_price": price, "unit_margin": round(price * rng.uniform(0.18, 0.35), 2)})
    customers = [{"customer": f"CUST-{i + 1:02d}", "late_penalty_pct": rng.choice([0.02, 0.03, 0.05]),
                  "cancel_after_days": rng.choice([3, 5, 7])} for i in range(8)]
    shipments, stock_alerts = [], []
    for i in range(n_alerts):
        alert_id, arch = f"A-{i + 1:04d}", ARCHETYPE_CYCLE[i % len(ARCHETYPE_CYCLE)]
        if i % 5 in (3, 4):          # two alerts in five are stock-out risks, the rest late deliveries
            stock_alerts.append(_stock(rng, alert_id, arch, products))
        else:
            shipments.append(_late(rng, alert_id, len(shipments) + 1, arch, products, customers))
    return {"products": products, "customers": customers, "shipments": shipments, "stock_alerts": stock_alerts}


_TABLES = {
    "products": {"unit_price": int, "unit_margin": float},
    "customers": {"late_penalty_pct": float, "cancel_after_days": int},
    "shipments": {k: int for k in ("units", "promised_day", "eta_day", "expedite_cost",
                                   "expedite_saves_days", "signal_age_days")},
    "stock_alerts": {k: int for k in ("on_hand", "daily_demand", "inbound_day", "donor_units",
                                      "transfer_days", "transfer_cost", "signal_age_days")},
}


def write_csvs(dataset: dict, folder: str) -> None:
    os.makedirs(folder, exist_ok=True)
    for name in _TABLES:
        rows = dataset[name]
        with open(os.path.join(folder, f"{name}.csv"), "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)


def read_csvs(folder: str) -> dict:
    dataset = {}
    for name, types in _TABLES.items():
        with open(os.path.join(folder, f"{name}.csv"), newline="", encoding="utf-8") as f:
            dataset[name] = [{k: types.get(k, str)(v) for k, v in row.items()} for row in csv.DictReader(f)]
    return dataset
