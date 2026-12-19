# PLAN.md — court-clock

A small Python 3.11+ library and CLI for synthetic procedural deadline calculation and
balanced case-assignment simulation. All data is fictional or public.

Status: `todo` | `doing` | `done`

| # | Milestone | Status |
|---|-----------|--------|
| M1 | Project setup + deadline engine | done |
| M2 | Jurisdiction calendars (YAML) | done |
| M3 | Distribution simulator | done |
| M4 | Deadlock detection and recovery | done |
| M5 | CLI, audit log, CI and docs | done |

## M1 — Project setup + deadline engine
- **Do:** `src/` layout, `pyproject.toml`, MIT license, pytest, ruff, mypy. Core function:
  start date + term (business or calendar days) + holiday list + counting rules
  (exclude start day, roll to next business day).
- **Done when:** tests pass for weekends, holiday on deadline day, leap year, and
  month/year boundaries; ruff and mypy are clean.

## M2 — Jurisdiction calendars (YAML)
- **Do:** load per-jurisdiction rules from YAML: holidays, closures, suspension periods
  (temporary pauses in counting). Two examples: `br-labor` and `us-federal` (public data only).
- **Done when:** the two jurisdictions give different deadlines for the same start date,
  a suspension spanning the term is handled, and invalid input fails with clear errors.
- **Result:** `DateRange` and `suspensions` in the engine; `Jurisdiction` +
  `load_jurisdiction` (`jurisdiction.py`); `calendars/br-labor.yaml` and
  `calendars/us-federal.yaml`. Each calendar has a mandatory `coverage` range, and deadlines
  outside it raise `CalendarError`. Closures count as calendar days but are non-business days;
  suspensions are not counted at all. The `us-federal` suspension is synthetic.

## M3 — Distribution simulator
- **Do:** random lottery that assigns cases to chambers (gabinetes) with balancing.
- **Done when:** 20+ fictional cases end with balanced counts, and the same seed
  always gives the same result.
- **Result:** `distribute(cases, chambers, seed)` in `distribution.py`, with `Case`,
  `Assignment`, `DistributionResult` and `DistributionError`. For each case the lottery draws
  at random among the chambers holding the fewest cases, using a private
  `random.Random(seed)`. So counts never differ by more than 1, and the same input and seed
  always give the same result. Invalid input (no chambers, blank or duplicate ids) raises
  `DistributionError`. Tests cover 25 cases over 3 chambers, 20 seeds, zero chambers, a single
  chamber, no cases, and repeated and different seeds.

## M4 — Deadlock detection and recovery
- **Do:** simulate a misconfigured chamber that blocks the lottery, detect the lock, and
  build a recovery plan that resubmits stuck cases exactly once (idempotent) and keeps
  their original deadlines.
- **Done when:** a test with a broken chamber flags the stall; recovery shows zero
  duplicates, zero lost cases, unchanged deadlines, and running it twice changes nothing.
- **Result:** `recovery.py` works on immutable snapshots (`LotteryState`). `run_lottery` halts
  when the draw lands on a broken chamber (it keeps the lowest load, so it is drawn again);
  `detect_stall` flags it; `plan_recovery` resubmits each stuck case once to healthy chambers
  only; `apply_plan` is idempotent; `check_recovery` verifies no duplicates, no lost cases,
  no moved cases and unchanged deadlines. `DeadlineCase` links a case to its deadline from
  `compute_deadline`. If every chamber is broken, `RecoveryError` is raised.

## M5 — CLI, audit log, CI and docs
- **Do:** `court-clock deadline`, `court-clock simulate`, `court-clock audit`; an
  append-only audit log for every computation; GitHub Actions CI; English README with
  usage examples.
- **Done when:** all three commands exit `0` on the sample fixtures and print readable
  summaries; CI is green; the audit log is never rewritten, only appended.
- **Result:** `court-clock deadline | simulate | audit` (`cli.py`, also `python -m court_clock`).
  `AuditLog` (`audit.py`) appends one JSON line per run and chains each record to the SHA-256
  hash of the previous one, so `audit` detects any edited, deleted or reordered line. Failed
  commands exit `1` with a one-line message and write nothing. `.github/workflows/ci.yml` runs
  ruff, mypy, pytest and a CLI smoke test on Python 3.11 to 3.13. The default log file
  `court-clock-audit.jsonl` is git-ignored.
