"""Command line: python -m exceptiondesk <command>."""
from __future__ import annotations

import argparse
import os
import sys

from . import approval
from .agent import ClaudeBrain, ScriptedBrain, review_alert
from .data import LATE, generate, read_csvs, write_csvs
from .metrics import Store, queue
from .rules import verdict
from .tools import ToolBox

DATA = os.environ.get("EXCEPTION_DESK_DATA", "data")
PROPOSALS = os.environ.get("EXCEPTION_DESK_PROPOSALS", os.path.join("runs", "proposals.jsonl"))


def _store() -> Store:
    if not os.path.exists(os.path.join(DATA, "shipments.csv")):
        sys.exit(f"No data in '{DATA}'. Run: python -m exceptiondesk generate")
    return Store(read_csvs(DATA))


def scoreboard(store: Store, top: int | None = None) -> str:
    rows = queue(store)
    total = sum(m["money_at_risk"] for m in rows)
    head = ("| Rank | Alert | Type | Where | Money at risk | Share | Running share | Fix cost | Fix saves | Action |\n"
            "|---|---|---|---|---|---|---|---|---|---|")
    lines = [f"{len(rows)} open alerts, {total:,} at risk in total.", "", head]
    for m in rows[:top]:
        where = f"{m['shipment_id']} to {m['customer']}" if m["type"] == LATE else f"{m['sku']} at {m['dc']}"
        kind = "Late delivery" if m["type"] == LATE else "Stock-out risk"
        lines.append(f"| {m['rank']} | {m['alert_id']} | {kind} | {where} | {m['money_at_risk']:,} | "
                     f"{m['share_of_risk_pct']}% | {m['cumulative_share_pct']}% | {m['fix_cost']:,} | "
                     f"{m['money_saved']:,} | {verdict(m)['action']} |")
    return "\n".join(lines)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="exceptiondesk", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate", help="write a synthetic dataset to ./data")
    g.add_argument("--seed", type=int, default=7)
    q = sub.add_parser("queue", help="rank every open alert by money at risk (no model involved)")
    q.add_argument("--top", type=int, default=None, help="show only the first N alerts")
    r = sub.add_parser("review", help="have the agent review one alert, or all of them")
    r.add_argument("alert_id", help="an alert id such as A-0003, or 'all'")
    r.add_argument("--live", action="store_true", help="use Claude instead of the scripted brain")
    sub.add_parser("proposals", help="list proposals and their status")
    for name in ("approve", "reject"):
        a = sub.add_parser(name, help=f"{name} a proposal")
        a.add_argument("proposal_id")
        a.add_argument("--by", required=True, help="name of the person deciding")
    args = p.parse_args(argv)

    if args.cmd == "generate":
        write_csvs(generate(seed=args.seed), DATA)
        print(f"Synthetic dataset written to {DATA}/")
    elif args.cmd == "queue":
        print(scoreboard(_store(), args.top))
    elif args.cmd == "review":
        store = _store()
        box = ToolBox(store, PROPOSALS)
        brain = ClaudeBrain() if args.live else ScriptedBrain()
        ids = [m["alert_id"] for m in queue(store)] if args.alert_id == "all" else [args.alert_id]
        for alert_id in ids:
            out = review_alert(alert_id, box, brain)
            print(f"{out['summary'] or alert_id + ': stopped (' + out['stopped'] + ')'}  [{out['steps']} steps, proposal {out['proposal']}]")
    elif args.cmd == "proposals":
        for r_ in approval.list_all(PROPOSALS):
            print(f"{r_['proposal_id']}  {r_['alert_id']}  {r_['action']:<10} {r_['status']:<9} {r_['decided_by'] or ''}")
            print(f"    {r_['rationale']}")
    else:
        row = approval.decide(PROPOSALS, args.proposal_id, args.by, approve=(args.cmd == "approve"))
        print(f"{row['proposal_id']} {row['status']} by {row['decided_by']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
