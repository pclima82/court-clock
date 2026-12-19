"""Deadlock detection and idempotent recovery for the distribution lottery.

The lottery always draws among the chambers holding the fewest cases. A misconfigured
("broken") chamber refuses every case it is given, so its load never grows, it stays the
emptiest chamber, and the lottery keeps choosing it: the lottery is stuck and the remaining
cases stay pending.

Everything here works on immutable snapshots (``LotteryState``). Planning and applying never
modify a snapshot; they return new values. Applying a plan is idempotent: cases that already
have a chamber are skipped, so applying the same plan twice gives the same state. Deadlines
live on ``DeadlineCase`` and are never rewritten, so recovery cannot change them.
"""

from __future__ import annotations

import random
from collections.abc import Collection, Sequence
from dataclasses import dataclass, replace
from datetime import date

from court_clock.distribution import Assignment, _validate


class RecoveryError(ValueError):
    """The state or the recovery plan is invalid (for example, every chamber is broken)."""


@dataclass(frozen=True)
class DeadlineCase:
    """A fictional case with its original deadline (see ``compute_deadline``)."""

    case_id: str
    deadline: date


@dataclass(frozen=True)
class LotteryState:
    """A snapshot: all cases, the chambers, which are broken and who got what so far."""

    cases: tuple[DeadlineCase, ...]
    chambers: tuple[str, ...]
    broken: frozenset[str]
    assigned: tuple[Assignment, ...]

    @property
    def pending(self) -> tuple[DeadlineCase, ...]:
        """Cases without a chamber, in their original order."""
        done = {a.case_id for a in self.assigned}
        return tuple(c for c in self.cases if c.case_id not in done)

    @property
    def counts(self) -> dict[str, int]:
        """Cases per chamber (broken chambers included)."""
        counts = dict.fromkeys(self.chambers, 0)
        for assignment in self.assigned:
            counts[assignment.chamber] += 1
        return counts


@dataclass(frozen=True)
class StallReport:
    """Whether the lottery is stuck, which chambers block it and which cases are stuck."""

    stalled: bool
    blocking_chambers: tuple[str, ...]
    stuck_case_ids: tuple[str, ...]


@dataclass(frozen=True)
class RecoveryPlan:
    """Where each stuck case will be resubmitted. Each stuck case appears exactly once."""

    seed: int
    moves: tuple[Assignment, ...]


@dataclass(frozen=True)
class RecoveryReport:
    """Invariant check between two snapshots. ``ok`` means every list is empty."""

    duplicates: tuple[str, ...]
    lost: tuple[str, ...]
    changed_deadlines: tuple[str, ...]
    reassigned: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return not (self.duplicates or self.lost or self.changed_deadlines or self.reassigned)


def run_lottery(
    cases: Sequence[DeadlineCase],
    chambers: Sequence[str],
    broken: Collection[str],
    seed: int,
) -> LotteryState:
    """Run the balanced lottery; it halts when the draw lands on a broken chamber.

    The case that was refused and every case after it stay pending.
    Raises ``DistributionError`` for invalid ids and ``RecoveryError`` for unknown broken ids.
    """
    _validate(cases, chambers)  # type: ignore[arg-type]  # only needs .case_id
    broken_set = frozenset(broken)
    unknown = sorted(broken_set - set(chambers))
    if unknown:
        raise RecoveryError(f"unknown broken chamber ids: {', '.join(unknown)}")

    rng = random.Random(seed)
    counts = dict.fromkeys(chambers, 0)
    assigned: list[Assignment] = []
    for case in cases:
        fewest = min(counts.values())
        chosen = rng.choice([name for name in chambers if counts[name] == fewest])
        if chosen in broken_set:
            break  # the chamber refuses the case and keeps the lowest load: deadlock
        counts[chosen] += 1
        assigned.append(Assignment(case.case_id, chosen))

    return LotteryState(tuple(cases), tuple(chambers), broken_set, tuple(assigned))


def detect_stall(state: LotteryState) -> StallReport:
    """Flag a stall: cases are pending and a broken chamber holds the lowest load."""
    pending = state.pending
    counts = state.counts
    fewest = min(counts.values())
    blockers = tuple(n for n in state.chambers if n in state.broken and counts[n] == fewest)
    stalled = bool(pending) and bool(blockers)
    return StallReport(
        stalled=stalled,
        blocking_chambers=blockers if stalled else (),
        stuck_case_ids=tuple(c.case_id for c in pending) if stalled else (),
    )


def plan_recovery(state: LotteryState, seed: int) -> RecoveryPlan:
    """Plan to resubmit every pending case once, to healthy chambers only.

    The draw is the same balanced lottery, starting from the current healthy counts. An empty
    plan means nothing is stuck. Raises ``RecoveryError`` if cases are pending but every
    chamber is broken.
    """
    pending = state.pending
    if not pending:
        return RecoveryPlan(seed=seed, moves=())
    healthy = [name for name in state.chambers if name not in state.broken]
    if not healthy:
        raise RecoveryError("cannot recover: every chamber is broken")

    rng = random.Random(seed)
    counts = {name: state.counts[name] for name in healthy}
    moves: list[Assignment] = []
    for case in pending:
        fewest = min(counts.values())
        chosen = rng.choice([name for name in healthy if counts[name] == fewest])
        counts[chosen] += 1
        moves.append(Assignment(case.case_id, chosen))
    return RecoveryPlan(seed=seed, moves=tuple(moves))


def apply_plan(state: LotteryState, plan: RecoveryPlan) -> LotteryState:
    """Return a new state with the plan applied. Idempotent: assigned cases are skipped."""
    known = {c.case_id for c in state.cases}
    done = {a.case_id for a in state.assigned}
    new: list[Assignment] = []
    for move in plan.moves:
        if move.case_id not in known:
            raise RecoveryError(f"plan names unknown case {move.case_id!r}")
        if move.chamber not in state.chambers or move.chamber in state.broken:
            raise RecoveryError(f"chamber {move.chamber!r} is not available for recovery")
        if move.case_id in done:
            continue
        done.add(move.case_id)
        new.append(move)
    return replace(state, assigned=(*state.assigned, *new))


def check_recovery(before: LotteryState, after: LotteryState) -> RecoveryReport:
    """Check the recovery invariants: no duplicates, no lost cases, nothing else changed."""
    seen: set[str] = set()
    duplicates: list[str] = []
    for a in after.assigned:
        if a.case_id in seen and a.case_id not in duplicates:
            duplicates.append(a.case_id)
        seen.add(a.case_id)

    after_ids = {c.case_id for c in after.cases}
    lost = tuple(
        c.case_id for c in before.cases if c.case_id not in after_ids and c.case_id not in seen
    )

    after_deadlines = {c.case_id: c.deadline for c in after.cases}
    changed = tuple(
        c.case_id
        for c in before.cases
        if c.case_id in after_deadlines and after_deadlines[c.case_id] != c.deadline
    )

    chamber_after = {a.case_id: a.chamber for a in after.assigned}
    reassigned = tuple(
        a.case_id for a in before.assigned if chamber_after.get(a.case_id, a.chamber) != a.chamber
    )
    return RecoveryReport(tuple(duplicates), lost, changed, reassigned)
