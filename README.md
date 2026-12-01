# Exception Desk: which control tower alerts deserve a planner's time today?

[![tests-and-evals](https://github.com/ismraviranjan-netizen/exception-desk/actions/workflows/ci.yml/badge.svg)](https://github.com/ismraviranjan-netizen/exception-desk/actions/workflows/ci.yml)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

An AI agent for a supply chain control tower. It takes the day's open alerts (late deliveries and
stock-out risks), works out the **money at risk** for each one, ranks them, and recommends one of
five actions: **expedite**, **transfer**, **accept**, **monitor** or **check the data**.
A planner approves or rejects every recommendation. Nothing is applied automatically.

The idea comes from a real problem on control towers: the screen shows dozens of red alerts, all
looking equally urgent, and a planner has time for only a few. Most of the money usually sits in a
handful of them, and some fixes cost more than the problem they solve.

**All data in this repository is synthetic.** It is shaped like control tower data, but no figure,
product, customer or carrier comes from a real company.

This is the second agent built on the same three locks as
[deal-agent](https://github.com/ismraviranjan-netizen/deal-agent): a rule in code decides, every
number is traced to the data, and a named person approves.

## What it measures

| Metric | Meaning |
|---|---|
| Money at risk | What the alert costs if nobody acts |
| Late penalty | The customer's late-delivery penalty, as a share of the order value |
| Lost margin if cancelled | The whole order margin, lost when the delay passes the customer's cancel limit |
| Stock-out days | Days the DC is empty before the next inbound arrives |
| Fix cost | The quoted cost to expedite the shipment, or to transfer stock from another DC |
| Fix saves | How much of the money at risk the fix removes (a transfer cannot save days lost before it lands) |
| Return on fix | Fix saves divided by fix cost |
| Share of the queue | This alert's money at risk as a share of all open alerts |

## Sample output

`python -m exceptiondesk queue --top 10` on the bundled dataset:

60 open alerts, 6,314,807 at risk in total.

| Rank | Alert | Type | Where | Money at risk | Share | Running share | Fix cost | Fix saves | Action |
|---|---|---|---|---|---|---|---|---|---|
| 1 | A-0033 | Late delivery | SHP-0021 to CUST-08 | 416,005 | 6.6% | 6.6% | 46,964 | 381,789 | EXPEDITE |
| 2 | A-0001 | Late delivery | SHP-0001 to CUST-06 | 382,266 | 6.1% | 12.6% | 56,280 | 382,266 | EXPEDITE |
| 3 | A-0040 | Stock-out risk | SKU-0014 at DC-02 | 350,793 | 5.6% | 18.2% | 41,427 | 350,793 | TRANSFER |
| 4 | A-0008 | Late delivery | SHP-0006 to CUST-03 | 313,972 | 5.0% | 23.2% | 89,417 | 273,834 | EXPEDITE |
| 5 | A-0025 | Stock-out risk | SKU-0002 at DC-02 | 313,321 | 5.0% | 28.1% | 107,979 | 312,972 | TRANSFER |
| 6 | A-0049 | Stock-out risk | SKU-0016 at DC-03 | 297,240 | 4.7% | 32.8% | 75,209 | 297,240 | TRANSFER |
| 7 | A-0047 | Late delivery | SHP-0029 to CUST-06 | 289,317 | 4.6% | 37.4% | 101,581 | 289,317 | CHECK_DATA |
| 8 | A-0016 | Late delivery | SHP-0010 to CUST-08 | 277,487 | 4.4% | 41.8% | 115,379 | 239,375 | EXPEDITE |
| 9 | A-0044 | Stock-out risk | SKU-0002 at DC-04 | 259,260 | 4.1% | 45.9% | 100,177 | 259,260 | TRANSFER |
| 10 | A-0036 | Late delivery | SHP-0022 to CUST-04 | 240,386 | 3.8% | 49.7% | 37,817 | 220,948 | EXPEDITE |

Across the whole bundled queue, 23 of the 60 alerts have a fix that pays for itself, and those 23
hold 81% of the money at risk. Their fixes cost 1.40 million and save 4.79 million. Another 30
alerts are either too small to act on or have no fix worth its price, and 7 need their data
confirmed first. Alert A-0047 shows why that last check matters: it ranks seventh by money, but the
carrier's last update is too old to spend 101,581 on.

Two recommendations the agent recorded for approval:

> **A-0001 · EXPEDITE** · Shipment SHP-0001 for CUST-06 is running 5 days late on an order worth
> 1175400. Money at risk is 382266, rank 2 of 60 open alerts and 6.1% of the queue. Expediting costs
> 56280 and saves 382266, a return of 6.79x.

> **A-0005 · ACCEPT** · DC-04 holds 765 units of SKU-0004, about 3.0 days of cover, and the next
> inbound is 7 days away, so it would be out of stock for 4.0 days. Money at risk is 14821, rank 40
> of 60 open alerts and 0.2% of the queue. DC-01 can spare 0 units in time, so accept the gap and
> warn the sales team.

## How it works

```mermaid
flowchart LR
    D[Shipments, stock,<br/>customers, products] --> M[Money at risk<br/>plain Python]
    M --> Q[Queue<br/>ranked by money]
    M --> R[Decision rule<br/>expedite / transfer /<br/>accept / monitor / check data]
    Q --> A[Agent<br/>reads the numbers,<br/>writes the reason]
    R --> A
    A --> G{Guardrails<br/>action matches rule?<br/>every number grounded?}
    G -- no --> A
    G -- yes --> P[Proposal]
    P --> H{Planner}
    H --> OK[Approved]
    H --> NO[Rejected]
```

**Maths decides, the model explains.** All arithmetic and the decision rule are ordinary Python
(`exceptiondesk/metrics.py`, `exceptiondesk/rules.py`). The model's job is to read the result, see
where the alert stands in the queue, and write a short reason a planner can check.

## The decision rule

Checked in this order, so the first one that applies wins:

| If | Then | Why |
|---|---|---|
| The last update is more than 3 days old | CHECK_DATA | Do not spend money on a stale ETA or stock count |
| Money at risk is under 5,000 | MONITOR | Too small to justify a fix |
| The fix saves at least 1.5 times its cost | EXPEDITE or TRANSFER | The fix clearly pays |
| Otherwise | ACCEPT | Take the hit and warn the people affected |

## Guardrails

- **The model cannot override the rule.** `propose_action` rejects any action that differs from the decision rule's.
- **No invented numbers.** Every number in the rationale must match a value in that alert's own tool results, or the proposal is rejected and the model has to rewrite it (`exceptiondesk/grounding.py`).
- **Look before you propose.** A proposal for an alert the agent has not pulled metrics for is refused.
- **One open proposal per alert.** Reviewing an alert again while its proposal is still pending records nothing new.
- **Human approval.** Proposals stay pending until a named person approves or rejects them, and a decision cannot be changed afterwards.
- **Hard stops.** A step cap, an output-token budget and a kill switch (`EXCEPTION_DESK_KILL=1`).

## Run it

No API key and no dependencies are needed for the default mode, which uses a scripted stand-in
for the model so that tests and evals are free and repeatable.

```bash
git clone https://github.com/ismraviranjan-netizen/exception-desk && cd exception-desk
python -m exceptiondesk queue                  # rank every open alert by money at risk
python -m exceptiondesk queue --top 10         # or only the first ten
python -m exceptiondesk review A-0001          # the agent reviews one alert
python -m exceptiondesk review all             # or all 60, biggest first
python -m exceptiondesk proposals              # see what is waiting
python -m exceptiondesk approve PRP-0001 --by "Your Name"
```

To use Claude instead of the scripted brain:

```bash
pip install anthropic
export ANTHROPIC_API_KEY=...                   # your own key
python -m exceptiondesk review A-0001 --live   # set EXCEPTION_DESK_MODEL to choose the model
```

The live path uses the same loop and the same guardrails as the scripted one. No live run is
recorded in this README yet.

## Tests and evals

```bash
pip install pytest
python -m pytest -q                            # 36 tests, including hand-worked money maths
python evals/run_evals.py --threshold 0.95     # the eval gate
```

Every synthetic alert is generated from a known archetype: the fix pays, the fix costs too much,
the alert is too small to matter, or the signal is stale. The eval runs the whole pipeline on 300
alerts across five random seeds and checks that the agent reaches the planted answer, records
exactly one proposal, and quotes only grounded numbers. It also checks that every queue is in true
money order. The gate needs 95% action accuracy and 100% grounding, and CI runs it on every push.

The archetype label is stored in the data files for the evals only. The agent's tools never expose it.

## Layout

```
exceptiondesk/data.py        synthetic data generator with planted archetypes
exceptiondesk/metrics.py     money at risk, fix cost and savings, the ranked queue
exceptiondesk/rules.py       the decision rule
exceptiondesk/tools.py       the three tools the agent may call
exceptiondesk/grounding.py   the "no invented numbers" check
exceptiondesk/agent.py       the agent loop, a scripted brain and a Claude brain
exceptiondesk/approval.py    pending / approved / rejected proposals
exceptiondesk/cli.py         the command line
evals/run_evals.py           the eval gate
tests/                       unit tests
data/                        the bundled synthetic dataset (seed 7)
```

## Limits

- Only two alert types so far: late deliveries and stock-out risks. Demand spikes are next.
- Money at risk is simple on purpose. A late delivery costs a flat penalty, plus the order margin once the customer's cancel limit is passed. A stock-out costs the margin on lost sales. Lost goodwill, substitution between products and partial deliveries are not modelled.
- Each alert has one quoted fix. A real desk would compare several carriers, routes or donor DCs.
- Alerts are judged one at a time. Two alerts that compete for the same donor stock are not netted against each other.
- The synthetic data is cleaner than real control tower data, so the eval score says the pipeline is consistent, not that it would be this accurate in production.

## Author

Built by [Ravi Ranjan](https://github.com/ismraviranjan-netizen). MIT licensed.
