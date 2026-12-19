"""Tests for the distribution simulator (seeded, balanced random lottery)."""

from __future__ import annotations

import pytest

from court_clock import Case, DistributionError, distribute

CHAMBERS = ["chamber-a", "chamber-b", "chamber-c"]


def make_cases(n: int) -> list[Case]:
    return [Case(f"case-{i:03d}") for i in range(1, n + 1)]


# --- balancing ------------------------------------------------------------------------------


def test_25_cases_over_3_chambers_are_balanced() -> None:
    result = distribute(make_cases(25), CHAMBERS, seed=1)
    assert sum(result.counts.values()) == 25
    assert max(result.counts.values()) - min(result.counts.values()) <= 1


@pytest.mark.parametrize("seed", range(20))
def test_spread_is_never_more_than_one_for_any_seed(seed: int) -> None:
    result = distribute(make_cases(23), CHAMBERS, seed=seed)
    assert max(result.counts.values()) - min(result.counts.values()) <= 1


def test_exact_multiple_gives_equal_counts() -> None:
    result = distribute(make_cases(24), CHAMBERS, seed=7)
    assert result.counts == {"chamber-a": 8, "chamber-b": 8, "chamber-c": 8}


def test_every_case_is_assigned_exactly_once_in_input_order() -> None:
    cases = make_cases(30)
    result = distribute(cases, CHAMBERS, seed=3)
    assert [a.case_id for a in result.assignments] == [c.case_id for c in cases]
    assert all(a.chamber in CHAMBERS for a in result.assignments)


def test_counts_match_the_assignments() -> None:
    result = distribute(make_cases(22), CHAMBERS, seed=5)
    for chamber in CHAMBERS:
        expected = sum(1 for a in result.assignments if a.chamber == chamber)
        assert result.counts[chamber] == expected


def test_chamber_with_no_cases_still_appears_with_zero() -> None:
    result = distribute(make_cases(2), CHAMBERS, seed=1)
    assert set(result.counts) == set(CHAMBERS)
    assert sorted(result.counts.values()) == [0, 1, 1]


# --- determinism ----------------------------------------------------------------------------


def test_same_seed_gives_identical_result() -> None:
    first = distribute(make_cases(25), CHAMBERS, seed=42)
    second = distribute(make_cases(25), CHAMBERS, seed=42)
    assert first == second


def test_same_seed_is_repeatable_many_times() -> None:
    runs = {distribute(make_cases(40), CHAMBERS, seed=99).assignments for _ in range(10)}
    assert len(runs) == 1


def test_different_seeds_give_different_assignments() -> None:
    results = {distribute(make_cases(25), CHAMBERS, seed=s).assignments for s in range(10)}
    assert len(results) > 1


def test_result_records_the_seed() -> None:
    assert distribute(make_cases(3), CHAMBERS, seed=123).seed == 123


# --- edge cases -----------------------------------------------------------------------------


def test_zero_chambers_raises_a_clear_error() -> None:
    with pytest.raises(DistributionError, match="at least one chamber"):
        distribute(make_cases(3), [], seed=1)


def test_zero_chambers_and_zero_cases_still_raises() -> None:
    with pytest.raises(DistributionError, match="at least one chamber"):
        distribute([], [], seed=1)


def test_single_chamber_gets_every_case() -> None:
    result = distribute(make_cases(10), ["only"], seed=1)
    assert result.counts == {"only": 10}
    assert {a.chamber for a in result.assignments} == {"only"}


def test_no_cases_gives_empty_assignments_and_zero_counts() -> None:
    result = distribute([], CHAMBERS, seed=1)
    assert result.assignments == ()
    assert result.counts == {"chamber-a": 0, "chamber-b": 0, "chamber-c": 0}


def test_fewer_cases_than_chambers_never_stacks_two_in_one() -> None:
    result = distribute(make_cases(2), CHAMBERS, seed=11)
    assert max(result.counts.values()) == 1


def test_duplicate_chamber_ids_are_rejected() -> None:
    with pytest.raises(DistributionError, match="duplicate chamber"):
        distribute(make_cases(3), ["a", "a"], seed=1)


def test_duplicate_case_ids_are_rejected() -> None:
    with pytest.raises(DistributionError, match="duplicate case"):
        distribute([Case("x"), Case("x")], CHAMBERS, seed=1)


def test_blank_chamber_id_is_rejected() -> None:
    with pytest.raises(DistributionError, match="blank"):
        distribute(make_cases(1), ["a", "  "], seed=1)


def test_inputs_are_not_modified() -> None:
    cases = make_cases(5)
    chambers = list(CHAMBERS)
    distribute(cases, chambers, seed=1)
    assert cases == make_cases(5)
    assert chambers == CHAMBERS
