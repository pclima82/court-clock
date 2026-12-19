"""Command-line interface: ``court-clock deadline | simulate | audit``.

Every successful ``deadline`` and ``simulate`` run appends one record to the audit log.
Commands exit ``0`` on success and ``1`` with a one-line message on stderr when the input is
invalid or the audit log is corrupt. Argument syntax errors exit ``2`` (argparse).
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Sequence
from datetime import date, timedelta

from court_clock.audit import AuditLog
from court_clock.deadline import TermUnit, compute_deadline
from court_clock.jurisdiction import load_jurisdiction
from court_clock.recovery import (
    DeadlineCase,
    apply_plan,
    check_recovery,
    detect_stall,
    plan_recovery,
    run_lottery,
)

DEFAULT_LOG = "court-clock-audit.jsonl"
# Synthetic cases for ``simulate``: one is opened per day from this date, 15 business days each.
SIM_FIRST_DAY = date(2026, 3, 2)
SIM_TERM = 15
MAX_CHAMBERS = 26


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return the process exit code."""
    args = _build_parser().parse_args(argv)
    try:
        return int(args.handler(args))
    except (ValueError, OSError) as error:  # CalendarError, DistributionError, AuditError, ...
        print(f"error: {error}", file=sys.stderr)
        return 1


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="court-clock", description="Synthetic procedural deadlines and case assignment."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--log", default=DEFAULT_LOG, help=f"audit log file (default {DEFAULT_LOG})"
    )

    deadline = sub.add_parser("deadline", parents=[common], help="compute a deadline")
    deadline.add_argument("--calendar", required=True, help="jurisdiction YAML file")
    deadline.add_argument("--start", required=True, help="start date, YYYY-MM-DD")
    deadline.add_argument("--term", required=True, type=int, help="term in days")
    deadline.add_argument("--unit", choices=["business", "calendar"], default="business")
    deadline.set_defaults(handler=_deadline)

    simulate = sub.add_parser("simulate", parents=[common], help="simulate the case lottery")
    simulate.add_argument("--cases", required=True, type=int, help="number of synthetic cases")
    simulate.add_argument("--chambers", type=int, default=3, help="number of chambers (default 3)")
    simulate.add_argument("--seed", type=int, default=0, help="lottery seed (default 0)")
    simulate.add_argument(
        "--broken", action="append", default=[], help="a misconfigured chamber (repeatable)"
    )
    simulate.set_defaults(handler=_simulate)

    audit = sub.add_parser("audit", parents=[common], help="verify and summarize the audit log")
    audit.set_defaults(handler=_audit)
    return parser


def _parse_date(text: str) -> date:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        raise ValueError(f"invalid date {text!r}, expected YYYY-MM-DD")
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise ValueError(f"invalid date {text!r}, no such day") from None


def _deadline(args: argparse.Namespace) -> int:
    start = _parse_date(args.start)
    unit = TermUnit.BUSINESS_DAYS if args.unit == "business" else TermUnit.CALENDAR_DAYS
    jurisdiction = load_jurisdiction(args.calendar)
    result = jurisdiction.compute_deadline(start, args.term, unit)

    AuditLog(args.log).append(
        "deadline",
        {
            "jurisdiction": jurisdiction.id,
            "start": start.isoformat(),
            "term": args.term,
            "unit": unit.value,
            "deadline": result.isoformat(),
        },
    )
    print(f"{jurisdiction.id}: {args.term} {unit.value.replace('_', ' ')} from {start} -> {result}")
    return 0


def _chamber_names(count: int) -> list[str]:
    if not 1 <= count <= MAX_CHAMBERS:
        raise ValueError(f"--chambers must be between 1 and {MAX_CHAMBERS}, got {count}")
    return [f"chamber-{chr(ord('a') + i)}" for i in range(count)]


def _simulate(args: argparse.Namespace) -> int:
    if args.cases < 0:
        raise ValueError(f"--cases must not be negative, got {args.cases}")
    chambers = _chamber_names(args.chambers)
    cases = [
        DeadlineCase(
            f"case-{i:03d}",
            compute_deadline(SIM_FIRST_DAY + timedelta(days=i), SIM_TERM, TermUnit.BUSINESS_DAYS),
        )
        for i in range(1, args.cases + 1)
    ]

    state = run_lottery(cases, chambers, args.broken, args.seed)
    report = detect_stall(state)
    final = state
    recovery_ok = True
    moves = 0
    if report.stalled:
        plan = plan_recovery(state, args.seed)  # RecoveryError if every chamber is broken
        final = apply_plan(state, plan)
        recovery_ok = check_recovery(state, final).ok
        moves = len(plan.moves)

    print(f"cases: {args.cases}, chambers: {args.chambers}, seed: {args.seed}")
    print(f"broken: {', '.join(args.broken) or 'none'}")
    print(f"assigned before recovery: {len(state.assigned)} / {args.cases}")
    if report.stalled:
        blockers = ", ".join(report.blocking_chambers)
        print(f"stalled: yes (blocked by {blockers}, {len(report.stuck_case_ids)} cases stuck)")
        print(f"recovery moves: {moves}")
        print(f"recovery ok: {'yes' if recovery_ok else 'no'}")
    else:
        print("stalled: no")
    print(f"pending after recovery: {len(final.pending)}")
    print("final counts: " + ", ".join(f"{n}={c}" for n, c in final.counts.items()))

    AuditLog(args.log).append(
        "simulate",
        {
            "cases": args.cases,
            "chambers": args.chambers,
            "seed": args.seed,
            "broken": list(args.broken),
            "stalled": report.stalled,
            "recovery_ok": recovery_ok,
            "pending_after": len(final.pending),
            "counts": final.counts,
        },
    )
    return 0 if recovery_ok else 1


def _audit(args: argparse.Namespace) -> int:
    log = AuditLog(args.log)
    total = log.verify()  # AuditError (a ValueError) names the first bad record
    print(f"{total} record{'' if total == 1 else 's'} in {log.path}")
    for record in log.read():
        print(f"  #{record.seq} {record.time} {record.event}")
    print("chain ok")
    return 0
