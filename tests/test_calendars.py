"""Tests for the bundled example calendars (br-labor and us-federal)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from court_clock import CalendarError, Jurisdiction, TermUnit, load_jurisdiction

BD = TermUnit.BUSINESS_DAYS
CD = TermUnit.CALENDAR_DAYS
CALENDARS_DIR = Path(__file__).resolve().parents[1] / "calendars"


@pytest.fixture(scope="module")
def br() -> Jurisdiction:
    return load_jurisdiction(CALENDARS_DIR / "br-labor.yaml")


@pytest.fixture(scope="module")
def us() -> Jurisdiction:
    return load_jurisdiction(CALENDARS_DIR / "us-federal.yaml")


# --- The files themselves -------------------------------------------------------------------


@pytest.mark.parametrize("calendar_id", ["br-labor", "us-federal"])
def test_bundled_calendar_loads_and_id_matches_file_name(calendar_id: str) -> None:
    calendar = load_jurisdiction(CALENDARS_DIR / f"{calendar_id}.yaml")
    assert calendar.id == calendar_id
    assert calendar.holidays
    assert calendar.suspensions


def test_us_federal_holidays_always_fall_on_business_days(us: Jurisdiction) -> None:
    # "Observed" dates move weekend holidays to a weekday, so none may sit on Sat/Sun.
    for day, name in us.holidays.items():
        assert day.weekday() < 5, f"{name} on {day} is on a weekend"


def test_us_federal_has_eleven_holidays_per_year(us: Jurisdiction) -> None:
    # 2026: 11 holidays. 2027: 11 holidays, plus New Year's Day 2028 observed on 2027-12-31.
    assert sum(day.year == 2026 for day in us.holidays) == 11
    assert sum(day.year == 2027 for day in us.holidays) == 12


# --- Same start date, different deadlines ---------------------------------------------------


def test_same_start_date_gives_different_deadlines(br: Jurisdiction, us: Jurisdiction) -> None:
    start = date(2026, 4, 1)  # Wednesday of Holy Week in Brazil
    # US: Thu 02 (1), Fri 03 (2), Mon 06 (3), Tue 07 (4), Wed 08 (5)
    assert us.compute_deadline(start, 5, BD) == date(2026, 4, 8)
    # BR: Thu 02 is a closure, Fri 03 is Good Friday, then Mon 06 (1) ... Fri 10 (5)
    assert br.compute_deadline(start, 5, BD) == date(2026, 4, 10)


def test_calendar_days_roll_past_a_closure_in_br_and_a_holiday_in_us(
    br: Jurisdiction, us: Jurisdiction
) -> None:
    start = date(2026, 2, 13)  # Friday; 3 calendar days ends on Monday 02-16
    # BR: Mon 16 and Tue 17 are the Carnival closure -> Wed 18
    assert br.compute_deadline(start, 3, CD) == date(2026, 2, 18)
    # US: Mon 16 is Washington's Birthday -> Tue 17
    assert us.compute_deadline(start, 3, CD) == date(2026, 2, 17)


def test_closed_days_still_count_in_calendar_days_but_suspended_days_do_not(
    br: Jurisdiction,
) -> None:
    # Closure days (Carnival) are counted: Fri 2026-02-13 + 5 calendar days = Wed 02-18,
    # which is open, so no roll is needed.
    assert br.compute_deadline(date(2026, 2, 13), 5, CD) == date(2026, 2, 18)
    # Suspended days are not counted: Sun 2026-12-13 + 10 calendar days would be Wed 12-23,
    # but only Mon 14 - Sat 19 (6 days) count before the recess; counting resumes on Thu
    # 2027-01-21 (7), Fri 22 (8), Sat 23 (9), Sun 24 (10) -> Sunday rolls to Mon 01-25.
    assert br.compute_deadline(date(2026, 12, 13), 10, CD) == date(2027, 1, 25)


def test_holy_week_2027_in_brazil(br: Jurisdiction) -> None:
    # Mon 2027-03-22: Tue 23 (1), Wed 24 and Thu 25 closed, Fri 26 Good Friday,
    # Mon 29 (2), Tue 30 (3)
    assert br.compute_deadline(date(2027, 3, 22), 3, BD) == date(2027, 3, 30)


def test_us_observed_holidays(us: Jurisdiction) -> None:
    # 2026-07-04 is a Saturday, observed on Fri 07-03: Thu 07-02 + 1 business day -> Mon 07-06
    assert us.compute_deadline(date(2026, 7, 2), 1, BD) == date(2026, 7, 6)
    # 2027-07-04 is a Sunday, observed on Mon 07-05: Fri 07-02 + 1 business day -> Tue 07-06
    assert us.compute_deadline(date(2027, 7, 2), 1, BD) == date(2027, 7, 6)


# --- Suspension spanning the term -----------------------------------------------------------


def test_year_end_recess_spans_the_term_in_brazil_but_not_in_the_us(
    br: Jurisdiction, us: Jurisdiction
) -> None:
    start = date(2026, 12, 14)  # Monday
    # US: Tue 15-Fri 18 (4), Mon 21-Thu 24 (8), Fri 25 holiday, Mon 28 (9), Tue 29 (10)
    assert us.compute_deadline(start, 10, BD) == date(2026, 12, 29)
    # BR: Tue 15-Fri 18 (4), recess until Wed 2027-01-20, then Thu 21 (5) ... Thu 28 (10)
    assert br.compute_deadline(start, 10, BD) == date(2027, 1, 28)


def test_synthetic_us_suspension_pauses_business_and_calendar_days(us: Jurisdiction) -> None:
    start = date(2026, 8, 7)  # Friday before the suspension (08-10 to 08-14)
    # Business days: Mon 17 (1), Tue 18 (2), Wed 19 (3)
    assert us.compute_deadline(start, 3, BD) == date(2026, 8, 19)
    # Calendar days: Sat 15 (1), Sun 16 (2), Mon 17 (3)
    assert us.compute_deadline(start, 3, CD) == date(2026, 8, 17)


def test_term_that_ends_just_before_a_suspension_is_unaffected(us: Jurisdiction) -> None:
    # Wed 2026-08-05 + 2 business days: Thu 06 (1), Fri 07 (2) - before the suspension.
    assert us.compute_deadline(date(2026, 8, 5), 2, BD) == date(2026, 8, 7)


# --- Coverage guard on the real files -------------------------------------------------------


def test_deadline_reaching_an_unknown_recess_fails_loudly(br: Jurisdiction) -> None:
    # Counting hits the 2027 year-end recess, whose second half (2028) is not in the data.
    with pytest.raises(CalendarError, match="outside the calendar coverage"):
        br.compute_deadline(date(2027, 12, 15), 10, BD)


def test_start_date_before_coverage_fails_loudly(us: Jurisdiction) -> None:
    with pytest.raises(CalendarError, match=r"start date 2025-06-01 is outside"):
        us.compute_deadline(date(2025, 6, 1), 5, BD)
