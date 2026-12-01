"""Hand-worked money maths. Product: price 100, margin 25. Customer: 2% late penalty, cancels after 5 days."""
from exceptiondesk.metrics import Store, alert_metrics, late_cost, queue, queue_position


def test_late_but_not_cancelled_risks_only_the_penalty(tiny):
    m = alert_metrics(Store(tiny), "A-0001")           # 1000 units, 3 days late
    assert m["order_value"] == 100_000 and m["delay_days"] == 3
    assert m["penalty"] == 2_000 and m["lost_margin_if_cancelled"] == 0
    assert m["money_at_risk"] == 2_000


def test_expediting_a_small_delay_saves_the_penalty(tiny):
    m = alert_metrics(Store(tiny), "A-0001")           # expedite: cost 1000, saves 3 days
    assert m["delay_after_fix"] == 0 and m["money_saved"] == 2_000
    assert m["net_benefit"] == 1_000 and m["return_on_fix"] == 2.0


def test_past_the_cancel_limit_the_whole_margin_is_at_risk(tiny):
    m = alert_metrics(Store(tiny), "A-0002")           # 7 days late, limit is 5
    assert m["penalty"] == 2_000 and m["lost_margin_if_cancelled"] == 25_000
    assert m["money_at_risk"] == 27_000


def test_expediting_back_inside_the_limit_saves_the_margin_not_the_penalty(tiny):
    m = alert_metrics(Store(tiny), "A-0002")           # 7 days late -> 4 days late
    assert m["delay_after_fix"] == 4 and m["money_saved"] == 25_000
    assert m["return_on_fix"] == 5.0


def test_an_on_time_shipment_has_nothing_at_risk(tiny):
    m = alert_metrics(Store(tiny), "A-0005")
    assert m["delay_days"] == 0 and m["money_at_risk"] == 0 and m["money_saved"] == 0
    assert late_cost(100_000, 25_000, 0, 0.02, 5) == (0.0, 0.0)


def test_stockout_days_and_lost_margin(tiny):
    m = alert_metrics(Store(tiny), "A-0003")           # 200 on hand, sells 100 a day, inbound in 7 days
    assert m["days_of_cover"] == 2.0 and m["days_to_inbound"] == 7
    assert m["stockout_days"] == 5.0 and m["lost_units"] == 500
    assert m["money_at_risk"] == 12_500


def test_transfer_cannot_save_days_lost_before_it_lands(tiny):
    m = alert_metrics(Store(tiny), "A-0003")           # transfer takes 3 days, cover is 2: one day is lost anyway
    assert m["transfer_units"] == 300                  # donor has 300; 400 would be needed for the other 4 days
    assert m["money_saved"] == 7_500 and m["return_on_fix"] == 3.0


def test_enough_cover_means_no_stockout(tiny):
    m = alert_metrics(Store(tiny), "A-0004")           # 10 days of cover, inbound in 5
    assert m["stockout_days"] == 0 and m["money_at_risk"] == 0 and m["money_saved"] == 0


def test_queue_is_in_money_order_with_shares(tiny):
    rows = queue(Store(tiny))
    assert [r["alert_id"] for r in rows[:3]] == ["A-0002", "A-0003", "A-0001"]
    assert [r["share_of_risk_pct"] for r in rows[:3]] == [65.1, 30.1, 4.8]      # of 41,500 in total
    assert rows[1]["cumulative_share_pct"] == 95.2 and rows[-1]["cumulative_share_pct"] == 100.0


def test_queue_position_of_one_alert(tiny):
    q = queue_position(Store(tiny), "A-0003")
    assert q == {"alert_id": "A-0003", "rank": 2, "open_alerts": 5, "total_money_at_risk": 41_500,
                 "share_of_risk_pct": 30.1, "cumulative_share_pct": 95.2}
