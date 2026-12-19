# court-clock

A small Python 3.11+ library and CLI for **synthetic** procedural deadline calculation
and balanced case-assignment simulation. All data is fictional or public.

> Work in progress. See [PLAN.md](PLAN.md) for the roadmap and status.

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

## License

MIT
