from exceptiondesk.data import LATE, STOCK, expected_action, generate, read_csvs, write_csvs
from exceptiondesk.metrics import Store, alert_metrics


def test_same_seed_same_data_and_different_seed_different_data():
    assert generate(seed=7) == generate(seed=7)
    assert generate(seed=7) != generate(seed=8)


def test_dataset_has_both_alert_types_and_every_archetype():
    d = generate(seed=7)
    assert len(d["shipments"]) == 36 and len(d["stock_alerts"]) == 24
    for rows in (d["shipments"], d["stock_alerts"]):
        assert {r["archetype"] for r in rows} == {"fix_pays", "fix_too_costly", "small", "stale_signal"}


def test_csv_round_trip_keeps_every_value_and_type(tmp_path):
    d = generate(seed=7)
    write_csvs(d, str(tmp_path))
    assert read_csvs(str(tmp_path)) == d


def test_the_planted_label_never_reaches_the_agent():
    store = Store(generate(seed=7))
    for alert_id in store.alert_ids:
        assert "archetype" not in alert_metrics(store, alert_id)


def test_expected_actions():
    assert expected_action(LATE, "fix_pays") == "EXPEDITE" and expected_action(STOCK, "fix_pays") == "TRANSFER"
    assert expected_action(LATE, "fix_too_costly") == expected_action(STOCK, "fix_too_costly") == "ACCEPT"
    assert expected_action(LATE, "small") == "MONITOR" and expected_action(STOCK, "stale_signal") == "CHECK_DATA"
