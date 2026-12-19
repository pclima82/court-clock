"""Tests for the deadline engine, focused on real edge cases."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from court_clock import (
    CountingRules,
    TermUnit,
    compute_deadline,
    is_business_day,
    next_business_day,
)

BD = TermUnit.BUSINESS_DAYS
CD = TermUnit.CALENDAR_DAYS
DEFAULT = CountingRules()


# --- Weekends -------------------------------------------------------------------------------


def test_business_days_skip_weekend() -> None:
    # Friday 2026-01-30 + 1 business day -> Monday 2026-02-02
    assert compute_deadline(date(2026, 1, 30), 1, BD) == date(2026, 2, 2)


def test_twenty_business_days_is_four_weeks() -> None:
    assert compute_deadline(date(2026, 2, 2), 20, BD) == date(2026, 3, 2)


def test_calendar_days_ending_on_weekend_roll_to_monday() -> None:
    # Monday 2026-02-02 + 5 calendar days = Saturday 02-07 -> rolls to Monday 02-09
    assert compute_deadline(date(2026, 2, 2), 5, CD) == date(2026, 2, 9)


def test_calendar_days_without_roll_forward_stay_on_weekend() -> None:
    rules = CountingRules(roll_forward=False)
    assert compute_deadline(date(2026, 2, 2), 5, CD, rules=rules) == date(2026, 2, 7)


# --- Holidays -------------------------------------------------------------------------------


def test_business_days_skip_holiday() -> None:
    holidays = {date(2026, 12, 25)}  # Friday
    # Mon 12-21: counted Tue 22, Wed 23, Thu 24, (Fri 25 holiday), Mon 28, Tue 29
    assert compute_deadline(date(2026, 12, 21), 5, BD, holidays) == date(2026, 12, 29)
    assert compute_deadline(date(2026, 12, 21), 5, BD) == date(2026, 12, 28)


def test_holiday_on_deadline_day_rolls_forward() -> None:
    # Mon 12-21 + 4 calendar days = Fri 12-25 (holiday) -> Sat, Sun -> Mon 12-28
    assert compute_deadline(date(2026, 12, 21), 4, CD, {date(2026, 12, 25)}) == date(2026, 12, 28)


def test_consecutive_holidays_on_deadline_day() -> None:
    holidays = {date(2026, 12, 25), date(2026, 12, 28)}
    assert compute_deadline(date(2026, 12, 21), 4, CD, holidays) == date(2026, 12, 29)


def test_holiday_on_weekend_does_not_count_twice() -> None:
    holidays = {date(2026, 2, 7)}  # a Saturday
    assert compute_deadline(date(2026, 2, 6), 1, BD, holidays) == date(2026, 2, 9)


@pytest.mark.parametrize("holidays", [[date(2026, 12, 25)], (date(2026, 12, 25),)])
def test_holidays_accept_any_collection(holidays: list[date] | tuple[date, ...]) -> None:
    assert compute_deadline(date(2026, 12, 21), 5, BD, holidays) == date(2026, 12, 29)


# --- Month, year and leap-year boundaries ---------------------------------------------------


def test_month_boundary() -> None:
    # Thu 2026-01-29: Fri 30 (1), Mon 02-02 (2), Tue 02-03 (3)
    assert compute_deadline(date(2026, 1, 29), 3, BD) == date(2026, 2, 3)


def test_year_boundary_with_new_year_holiday() -> None:
    holidays = {date(2027, 1, 1)}  # Friday
    # Wed 2026-12-30: Thu 31 (1), Fri 01-01 holiday, Mon 01-04 (2), Tue 01-05 (3)
    assert compute_deadline(date(2026, 12, 30), 3, BD, holidays) == date(2027, 1, 5)


def test_leap_year_includes_feb_29() -> None:
    # 2024 is a leap year: Wed 02-28 + 2 calendar days -> Fri 03-01
    assert compute_deadline(date(2024, 2, 28), 2, CD) == date(2024, 3, 1)


def test_non_leap_year_has_no_feb_29() -> None:
    # 2023 is not a leap year: Mon 02-27 + 2 calendar days -> Wed 03-01
    assert compute_deadline(date(2023, 2, 27), 2, CD) == date(2023, 3, 1)


def test_deadline_counted_from_leap_day() -> None:
    assert compute_deadline(date(2024, 2, 29), 1, CD) == date(2024, 3, 1)


def test_business_days_across_leap_day() -> None:
    # Wed 2024-02-28: Thu 29 (1), Fri 03-01 (2), Mon 03-04 (3)
    assert compute_deadline(date(2024, 2, 28), 3, BD) == date(2024, 3, 4)


def test_one_year_after_leap_day_rolls_from_saturday() -> None:
    # Fri 2025-02-28 + 1 calendar day = Sat 03-01 -> Mon 03-03
    assert compute_deadline(date(2025, 2, 28), 1, CD) == date(2025, 3, 3)


# --- Counting rules -------------------------------------------------------------------------


def test_exclude_vs_include_start_day_business_days() -> None:
    start = date(2026, 2, 2)  # Monday
    assert compute_deadline(start, 5, BD) == date(2026, 2, 9)
    include = CountingRules(exclude_start_day=False)
    assert compute_deadline(start, 5, BD, rules=include) == date(2026, 2, 6)


def test_include_start_day_on_weekend_starts_counting_next_business_day() -> None:
    include = CountingRules(exclude_start_day=False)
    # Saturday 2026-01-31 is not counted; first business day is Monday 02-02
    assert compute_deadline(date(2026, 1, 31), 1, BD, rules=include) == date(2026, 2, 2)


def test_include_start_day_calendar_days() -> None:
    include = CountingRules(exclude_start_day=False)
    # Mon 02-02 is day 1, so day 7 is Sun 02-08 -> rolls to Mon 02-09
    assert compute_deadline(date(2026, 2, 2), 7, CD, rules=include) == date(2026, 2, 9)
    no_roll = CountingRules(exclude_start_day=False, roll_forward=False)
    assert compute_deadline(date(2026, 2, 2), 7, CD, rules=no_roll) == date(2026, 2, 8)


def test_custom_weekend() -> None:
    # Weekend = Friday and Saturday. Thu 2026-02-05 + 1 business day -> Sun 02-08
    rules = CountingRules(weekend_days=frozenset({4, 5}))
    assert compute_deadline(date(2026, 2, 5), 1, BD, rules=rules) == date(2026, 2, 8)


def test_business_day_deadline_is_never_a_non_business_day() -> None:
    holidays = {date(2026, 1, 1), date(2026, 4, 3), date(2026, 12, 25)}
    start = date(2026, 1, 1)
    for offset in range(0, 365, 3):
        for term in (1, 5, 15, 30):
            result = compute_deadline(start + timedelta(days=offset), term, BD, holidays)
            assert is_business_day(result, holidays, DEFAULT)


# --- Helpers --------------------------------------------------------------------------------


def test_is_business_day_and_next_business_day() -> None:
    holidays = {date(2026, 12, 25)}
    assert is_business_day(date(2026, 12, 24), holidays, DEFAULT)
    assert not is_business_day(date(2026, 12, 25), holidays, DEFAULT)  # holiday
    assert not is_business_day(date(2026, 12, 26), holidays, DEFAULT)  # Saturday
    assert next_business_day(date(2026, 12, 25), holidays, DEFAULT) == date(2026, 12, 28)
    assert next_business_day(date(2026, 12, 24), holidays, DEFAULT) == date(2026, 12, 24)


# --- Clear errors ---------------------------------------------------------------------------


@pytest.mark.parametrize("term", [0, -1, -30])
def test_term_must_be_at_least_one(term: int) -> None:
    with pytest.raises(ValueError, match="at least 1"):
        compute_deadline(date(2026, 2, 2), term, BD)


@pytest.mark.parametrize("term", [2.5, "5", True])
def test_term_must_be_an_int(term: object) -> None:
    with pytest.raises(TypeError, match="term must be an int"):
        compute_deadline(date(2026, 2, 2), term, BD)  # type: ignore[arg-type]


def test_invalid_weekend_days_are_rejected() -> None:
    with pytest.raises(ValueError, match="0-6"):
        compute_deadline(date(2026, 2, 2), 1, BD, rules=CountingRules(weekend_days=frozenset({7})))


def test_all_days_as_weekend_is_rejected() -> None:
    rules = CountingRules(weekend_days=frozenset(range(7)))
    with pytest.raises(ValueError, match="every day"):
        compute_deadline(date(2026, 2, 2), 1, BD, rules=rules)
