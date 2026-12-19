"""Tests for deadlock detection and idempotent recovery."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta

import pytest

from court_clock import (
    Assignment,
    DeadlineCase,
    DistributionError,
    LotteryState,
    RecoveryError,
    RecoveryPlan,
    TermUnit,
    apply_plan,
    check_recovery,
    compute_deadline,
    detect_stall,
    plan_recovery,
    run_lottery,
)

CHAMBERS = ["chamber-a", "chamber-b", "chamber-c"]
BROKEN = frozenset({"chamber-b"})


def make_cases(n: int) -> list[DeadlineCase]:
    """Synthetic cases whose deadlines come from the real deadline engine."""
    first = date(2026, 3, 2)
    return [
        DeadlineCase(
            f"case-{i:03d}",
            compute_deadline(first + timedelta(days=i), 15, TermUnit.BUSINESS_DAYS),
        )
        for i in range(1, n + 1)
    ]


def stalled_state(n: int = 20, seed: int = 1) -> LotteryState:
    return run_lottery(make_cases(n), CHAMBERS, BROKEN, seed)


# --- detection --------------------------------------------------------------------------------


def test_broken_chamber_stalls_the_lottery() -> None:
    state = stalled_state()
    report = detect_stall(state)
    assert report.stalled
    assert report.blocking_chambers == ("chamber-b",)
    assert len(report.stuck_case_ids) == len(state.pending) > 0
    assert state.assigned  # healthy chambers got some cases before the stall


def test_no_broken_chamber_means_no_stall() -> None:
    state = run_lottery(make_cases(20), CHAMBERS, frozenset(), seed=1)
    report = detect_stall(state)
    assert not report.stalled
    assert report.stuck_case_ids == ()
    assert state.pending == ()


def test_broken_chamber_with_few_cases_may_not_stall() -> None:
    # A single case: the draw may land on a healthy chamber, in which case nothing is stuck.
    state = run_lottery(make_cases(1), CHAMBERS, BROKEN, seed=0)
    assert detect_stall(state).stalled == bool(state.pending)


def test_no_cases_means_no_stall() -> None:
    state = run_lottery([], CHAMBERS, BROKEN, seed=1)
    assert not detect_stall(state).stalled


# --- recovery ---------------------------------------------------------------------------------


def test_recovery_has_no_duplicates_no_lost_cases_and_same_deadlines() -> None:
    before = stalled_state()
    after = apply_plan(before, plan_recovery(before, seed=7))
    report = check_recovery(before, after)
    assert report.duplicates == ()
    assert report.lost == ()
    assert report.changed_deadlines == ()
    assert report.reassigned == ()
    assert report.ok
    assert after.pending == ()
    assert len(after.assigned) == 20
    assert not detect_stall(after).stalled


def test_recovered_cases_never_go_to_the_broken_chamber() -> None:
    before = stalled_state()
    plan = plan_recovery(before, seed=7)
    assert plan.moves
    assert all(move.chamber != "chamber-b" for move in plan.moves)


def test_plan_covers_exactly_the_stuck_cases_once() -> None:
    before = stalled_state()
    plan = plan_recovery(before, seed=7)
    assert sorted(m.case_id for m in plan.moves) == sorted(c.case_id for c in before.pending)


def test_recovery_keeps_healthy_chambers_balanced() -> None:
    before = stalled_state(n=21)
    after = apply_plan(before, plan_recovery(before, seed=3))
    healthy = [after.counts[name] for name in CHAMBERS if name not in BROKEN]
    assert max(healthy) - min(healthy) <= 1


def test_applying_the_plan_twice_changes_nothing() -> None:
    before = stalled_state()
    plan = plan_recovery(before, seed=7)
    once = apply_plan(before, plan)
    twice = apply_plan(once, plan)
    assert twice == once


def test_planning_again_after_recovery_is_empty() -> None:
    before = stalled_state()
    once = apply_plan(before, plan_recovery(before, seed=7))
    assert plan_recovery(once, seed=7).moves == ()


def test_apply_does_not_modify_the_original_state() -> None:
    before = stalled_state()
    snapshot = replace(before)
    apply_plan(before, plan_recovery(before, seed=7))
    assert before == snapshot
    assert before.pending  # still stuck: the snapshot is immutable


def test_nothing_stuck_gives_an_empty_plan() -> None:
    state = run_lottery(make_cases(12), CHAMBERS, frozenset(), seed=1)
    plan = plan_recovery(state, seed=1)
    assert plan.moves == ()
    assert apply_plan(state, plan) == state


def test_all_chambers_broken_is_a_clear_error() -> None:
    state = run_lottery(make_cases(5), CHAMBERS, frozenset(CHAMBERS), seed=1)
    assert detect_stall(state).stalled
    with pytest.raises(RecoveryError, match="every chamber is broken"):
        plan_recovery(state, seed=1)


def test_same_seed_gives_the_same_plan() -> None:
    before = stalled_state()
    assert plan_recovery(before, seed=5) == plan_recovery(before, seed=5)


def test_different_seeds_can_give_different_plans() -> None:
    before = stalled_state(n=40)
    plans = {plan_recovery(before, seed=s) for s in range(10)}
    assert len(plans) > 1


# --- validation and invariant checks ----------------------------------------------------------


def test_broken_chamber_must_exist() -> None:
    with pytest.raises(RecoveryError, match="unknown"):
        run_lottery(make_cases(3), CHAMBERS, frozenset({"chamber-z"}), seed=1)


def test_invalid_lottery_input_reuses_distribution_errors() -> None:
    with pytest.raises(DistributionError):
        run_lottery(make_cases(3), [], frozenset(), seed=1)


def test_plan_with_unknown_case_is_rejected() -> None:
    state = stalled_state()
    with pytest.raises(RecoveryError, match="unknown case"):
        apply_plan(state, RecoveryPlan(seed=1, moves=(Assignment("ghost", "chamber-a"),)))


def test_plan_targeting_a_broken_chamber_is_rejected() -> None:
    state = stalled_state()
    stuck = state.pending[0].case_id
    with pytest.raises(RecoveryError, match="not available"):
        apply_plan(state, RecoveryPlan(seed=1, moves=(Assignment(stuck, "chamber-b"),)))


def test_check_detects_duplicates_lost_cases_and_changed_deadlines() -> None:
    before = stalled_state()
    after = apply_plan(before, plan_recovery(before, seed=7))
    first = after.assigned[0]

    duplicated = replace(after, assigned=(*after.assigned, first))
    assert check_recovery(before, duplicated).duplicates == (first.case_id,)

    lost = replace(after, cases=after.cases[1:], assigned=after.assigned[1:])
    assert check_recovery(before, lost).lost == (after.cases[0].case_id,)

    moved_to = "chamber-c" if before.assigned[0].chamber != "chamber-c" else "chamber-a"
    moved = replace(
        before,
        assigned=(replace(before.assigned[0], chamber=moved_to), *before.assigned[1:]),
    )
    assert check_recovery(before, moved).reassigned == (before.assigned[0].case_id,)

    shifted = replace(
        after,
        cases=(
            replace(after.cases[0], deadline=after.cases[0].deadline + timedelta(days=1)),
            *after.cases[1:],
        ),
    )
    report = check_recovery(before, shifted)
    assert report.changed_deadlines == (after.cases[0].case_id,)
    assert not report.ok
