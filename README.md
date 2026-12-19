# court-clock

A small Python 3.11+ library and CLI for **synthetic** procedural deadline calculation
and balanced case-assignment simulation. All data is fictional or public.

> See [PLAN.md](PLAN.md) for the roadmap and status.

## Quick example

```python
from datetime import date
from court_clock import TermUnit, compute_deadline

holidays = frozenset({date(2026, 12, 25)})
compute_deadline(date(2026, 12, 21), 5, TermUnit.BUSINESS_DAYS, holidays)
# -> date(2026, 12, 29)
```

## Jurisdiction calendars

Rules live in YAML files (see [`calendars/`](calendars/)): holidays, closures (court closed,
days still count but deadlines roll past them) and suspensions (counting is paused, the days
are not counted at all).

```python
from datetime import date
from court_clock import TermUnit, load_jurisdiction

br = load_jurisdiction("calendars/br-labor.yaml")
us = load_jurisdiction("calendars/us-federal.yaml")

start = date(2026, 12, 14)
us.compute_deadline(start, 10, TermUnit.BUSINESS_DAYS)  # -> date(2026, 12, 29)
br.compute_deadline(start, 10, TermUnit.BUSINESS_DAYS)  # -> date(2027, 1, 28), year-end recess
```

Each calendar declares the dates it is complete for (`coverage`). Asking for a deadline outside
that range raises `CalendarError` instead of silently ignoring unknown holidays. Invalid files
fail with the exact key, for example `holidays[2].date: invalid date '2026-02-30'`.

The bundled calendars are simplified teaching examples built from public data. The
`us-federal` suspension is synthetic. They are not legal advice.

## Distribution simulator

A seeded random lottery assigns cases to chambers (*gabinetes*) and keeps the counts balanced:
each case is drawn among the chambers that currently hold the fewest cases, so the busiest and
the emptiest chamber never differ by more than one. The same cases, chambers and seed always
give the same result.

```python
from court_clock import Case, distribute

cases = [Case(f"case-{i:03d}") for i in range(1, 26)]
result = distribute(cases, ["chamber-a", "chamber-b", "chamber-c"], seed=42)
result.counts  # 9, 8 and 8 cases, in some order
```

## Deadlock detection and recovery

A misconfigured chamber refuses every case it is drawn for. Its load never grows, so the
balanced lottery keeps choosing it and stalls, leaving cases stuck. `detect_stall` flags this.
`plan_recovery` resubmits each stuck case exactly once to healthy chambers, and `apply_plan`
is idempotent: applying it twice gives the same state. Deadlines are never rewritten.

```python
from datetime import date

from court_clock import (
    DeadlineCase,
    TermUnit,
    apply_plan,
    check_recovery,
    compute_deadline,
    detect_stall,
    plan_recovery,
    run_lottery,
)

cases = [
    DeadlineCase(f"case-{i:03d}", compute_deadline(date(2026, 3, 2), 15, TermUnit.BUSINESS_DAYS))
    for i in range(1, 21)
]
chambers = ["chamber-a", "chamber-b", "chamber-c"]
stuck = run_lottery(cases, chambers, broken={"chamber-b"}, seed=1)
detect_stall(stuck).stalled  # True

fixed = apply_plan(stuck, plan_recovery(stuck, seed=7))
check_recovery(stuck, fixed).ok  # True: no duplicates, no lost cases, same deadlines
apply_plan(fixed, plan_recovery(stuck, seed=7)) == fixed  # True: idempotent
```

## Command line and audit log

Install with `pip install -e .`, then:

```
court-clock deadline --calendar calendars/br-labor.yaml --start 2026-12-14 --term 10
# br-labor: 10 business days from 2026-12-14 -> 2027-01-28

court-clock simulate --cases 20 --seed 1 --broken chamber-b
# stalled: yes (blocked by chamber-b, 19 cases stuck)
# recovery ok: yes
# pending after recovery: 0

court-clock audit
# 2 records in court-clock-audit.jsonl
# chain ok
```

`deadline` accepts `--unit calendar` and `simulate` accepts `--chambers N`. Each successful
`deadline` or `simulate` run appends one JSON line to the audit log (`--log FILE`, default
`court-clock-audit.jsonl`). The file is only opened in append mode, and every record stores the
SHA-256 hash of the previous one, so `court-clock audit` fails with exit code `1` if any old line
was edited, deleted or reordered. Invalid input also exits with `1` and a one-line message.

## License

MIT
