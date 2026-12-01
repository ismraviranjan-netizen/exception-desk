import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@pytest.fixture
def tiny():
    """A hand-made dataset small enough to check every number on paper. Today is day 100."""
    def ship(alert_id, n, eta, cost, saves, age=0):
        return {"alert_id": alert_id, "shipment_id": f"SHP-{n:04d}", "customer": "CUST-01", "sku": "SKU-0001",
                "units": 1000, "origin_dc": "DC-01", "carrier": "Carrier A", "promised_day": 100, "eta_day": eta,
                "expedite_cost": cost, "expedite_saves_days": saves, "signal_age_days": age, "archetype": "x"}

    def stock(alert_id, on_hand, inbound, donor_units, days, cost):
        return {"alert_id": alert_id, "dc": "DC-02", "sku": "SKU-0001", "on_hand": on_hand, "daily_demand": 100,
                "inbound_day": inbound, "donor_dc": "DC-03", "donor_units": donor_units, "transfer_days": days,
                "transfer_cost": cost, "signal_age_days": 0, "archetype": "x"}

    return {
        "products": [{"sku": "SKU-0001", "category": "Snacks", "unit_price": 100, "unit_margin": 25.0}],
        "customers": [{"customer": "CUST-01", "late_penalty_pct": 0.02, "cancel_after_days": 5}],
        "shipments": [ship("A-0001", 1, 103, 1000, 3), ship("A-0002", 2, 107, 5000, 3), ship("A-0005", 3, 99, 500, 1)],
        "stock_alerts": [stock("A-0003", 200, 107, 300, 3, 2500), stock("A-0004", 1000, 105, 300, 1, 2500)],
    }
