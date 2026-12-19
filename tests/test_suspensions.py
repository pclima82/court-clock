"""Tests for suspension periods (temporary pauses in counting) in the deadline engine."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from court_clock import (
    CountingRules,
    DateRange,
    TermUnit,
    compute_deadline,
    is_suspended,
)

BD = TermUnit.BUSINESS_DAYS
CD = TermUnit.CALENDAR_DAYS


# --- DateRange ------------------------------------------------------------------------------


def test_date_range_is_inclusive_on_both_ends() -> None:
    period = DateRange(date(2026, 2, 4), date(2026, 2, 6))
    assert date(2026, 2, 3) not in period
    assert date(2026, 2, 4) in period
    assert date(2026, 2, 6) in period
    assert date(2026, 2, 7) not in period


def test_single_day_range_is_valid() -> None:
    period = DateRange(date(2026, 2, 4), date(2026, 2, 4))
    assert list(period.days()) == [date(2026, 2, 4)]


def test_date_range_days_cross_a_leap_day() -> None:
    period = DateRange(date(2024, 2, 28), date(2024, 3, 1))
    assert list(period.days()) == [
        date(2024, 2, 28),
        date(2024, 2, 29),
        date(2024, 3, 1),
    ]


def test_date_range_end_before_start_is_rejected() -> None:
    with pytest.raises(ValueError, match="before its start"):
        DateRange(date(2026, 2, 6), date(2026, 2, 4))


def test_is_suspended_checks_every_period() -> None:
    periods = [
        DateRange(date(2026, 2, 4), date(2026, 2, 5)),
        DateRange(date(2026, 3, 1), date(2026, 3, 1)),
    ]
    assert is_suspended(date(2026, 3, 1), periods)
    assert not is_suspended(date(2026, 2, 6), periods)
    assert not is_suspended(date(2026, 2, 6), [])


# --- Suspension spanning the term -----------------------------------------------------------


def test_business_days_suspension_spans_the_term() -> None:
    # Mon 2026-02-02: Tue 03 (1), then Wed 04 - Tue 10 suspended,
    # Wed 11 (2), Thu 12 (3), Fri 13 (4), Mon 16 (5)
    pause = [DateRange(date(2026, 2, 4), date(2026, 2, 10))]
    assert compute_deadline(date(2026, 2, 2), 5, BD, suspensions=pause) == date(2026, 2, 16)
    assert compute_deadline(date(2026, 2, 2), 5, BD) == date(2026, 2, 9)


def test_calendar_days_suspension_spans_the_term() -> None:
    # Tue 03 (1), Wed 04 (2), Thu 05 - Wed 11 suspended (7 days), then Thu 12 is day 3 ... Thu 19
    pause = [DateRange(date(2026, 2, 5), date(2026, 2, 11))]
    plain = compute_deadline(date(2026, 2, 2), 10, CD)
    paused = compute_deadline(date(2026, 2, 2), 10, CD, suspensions=pause)
    assert plain == date(2026, 2, 12)
    assert paused == date(2026, 2, 19)
    assert paused - plain == timedelta(days=7)


def test_suspension_covering_the_whole_term_pushes_it_past_the_end() -> None:
    # Suspension is much longer than the 3-day term: counting only resumes on the day after it.
    pause = [DateRange(date(2026, 2, 3), date(2026, 3, 31))]
    # Wed 2026-04-01 (1), Thu 02 (2), Fri 03 (3)
    assert compute_deadline(date(2026, 2, 2), 3, BD, suspensions=pause) == date(2026, 4, 3)


def test_suspension_across_year_boundary() -> None:
    # Recess-like pause from 2026-12-20 to 2027-01-20; Mon 2026-12-14 + 10 business days
    pause = [DateRange(date(2026, 12, 20), date(2027, 1, 20))]
    holidays = {date(2026, 12, 25), date(2027, 1, 1)}
    # Tue 15 (1), Wed 16 (2), Thu 17 (3), Fri 18 (4), then paused until Wed 2027-01-20.
    # Thu 21 (5), Fri 22 (6), Mon 25 (7), Tue 26 (8), Wed 27 (9), Thu 28 (10)
    result = compute_deadline(date(2026, 12, 14), 10, BD, holidays, suspensions=pause)
    assert result == date(2027, 1, 28)


def test_suspension_over_leap_day() -> None:
    pause = [DateRange(date(2024, 2, 29), date(2024, 2, 29))]
    # Wed 2024-02-28 + 2 calendar days: Thu 29 is paused, so Fri 03-01 (1), Sat 03-02 (2)
    # -> Saturday rolls to Monday 03-04
    assert compute_deadline(date(2024, 2, 28), 2, CD, suspensions=pause) == date(2024, 3, 4)


# --- Edge cases -----------------------------------------------------------------------------


def test_deadline_never_lands_on_a_suspended_day_after_rolling() -> None:
    # Mon 02-02 + 5 calendar days = Sat 02-07. The roll goes Sun 08 (suspended) -> Mon 09 (open).
    pause = [DateRange(date(2026, 2, 8), date(2026, 2, 8))]
    assert compute_deadline(date(2026, 2, 2), 5, CD, suspensions=pause) == date(2026, 2, 9)
    # If Monday is also suspended, the roll continues to the next open business day.
    longer = [DateRange(date(2026, 2, 8), date(2026, 2, 10))]
    assert compute_deadline(date(2026, 2, 2), 5, CD, suspensions=longer) == date(2026, 2, 11)


def test_calendar_days_without_roll_forward_still_skip_suspended_days() -> None:
    rules = CountingRules(roll_forward=False)
    pause = [DateRange(date(2026, 2, 4), date(2026, 2, 4))]
    # Tue 03 (1), Wed 04 paused, Thu 05 (2), Fri 06 (3), Sat 07 (4)
    result = compute_deadline(date(2026, 2, 2), 4, CD, rules=rules, suspensions=pause)
    assert result == date(2026, 2, 7)


def test_start_day_inside_a_suspension_is_not_counted() -> None:
    pause = [DateRange(date(2026, 2, 3), date(2026, 2, 6))]
    include = CountingRules(exclude_start_day=False)
    # Start Wed 02-04 is itself suspended; Thu 05 and Fri 06 too; Mon 09 is the first day.
    assert compute_deadline(date(2026, 2, 4), 1, BD, rules=include, suspensions=pause) == date(
        2026, 2, 9
    )
    assert compute_deadline(date(2026, 2, 4), 1, BD, suspensions=pause) == date(2026, 2, 9)


def test_suspension_before_start_or_after_deadline_changes_nothing() -> None:
    before = [DateRange(date(2026, 1, 1), date(2026, 1, 31))]
    after = [DateRange(date(2026, 3, 1), date(2026, 3, 31))]
    expected = compute_deadline(date(2026, 2, 2), 5, BD)
    assert compute_deadline(date(2026, 2, 2), 5, BD, suspensions=before) == expected
    assert compute_deadline(date(2026, 2, 2), 5, BD, suspensions=after) == expected


def test_overlapping_suspensions_behave_like_their_union() -> None:
    overlapping = [
        DateRange(date(2026, 2, 4), date(2026, 2, 6)),
        DateRange(date(2026, 2, 5), date(2026, 2, 10)),
    ]
    union = [DateRange(date(2026, 2, 4), date(2026, 2, 10))]
    for unit in (BD, CD):
        assert compute_deadline(
            date(2026, 2, 2), 5, unit, suspensions=overlapping
        ) == compute_deadline(date(2026, 2, 2), 5, unit, suspensions=union)


def test_suspension_and_holidays_combine() -> None:
    pause = [DateRange(date(2026, 2, 4), date(2026, 2, 5))]
    holidays = {date(2026, 2, 6)}  # Friday right after the pause
    # Tue 03 (1), Wed-Thu paused, Fri holiday, Mon 09 (2)
    assert compute_deadline(date(2026, 2, 2), 2, BD, holidays, suspensions=pause) == date(
        2026, 2, 9
    )


def test_deadline_never_lands_in_a_suspension_and_never_moves_earlier() -> None:
    pause = [DateRange(date(2026, 3, 9), date(2026, 3, 20))]
    start = date(2026, 2, 20)
    for offset in range(60):
        for term in (1, 5, 10, 20):
            for unit in (BD, CD):
                day = start + timedelta(days=offset)
                paused = compute_deadline(day, term, unit, suspensions=pause)
                assert not is_suspended(paused, pause)
                assert paused >= compute_deadline(day, term, unit)
