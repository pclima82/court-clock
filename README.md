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

## License

MIT
