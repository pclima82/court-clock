"""Tests for the YAML jurisdiction loader: valid calendars and clear errors."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from court_clock import (
    CalendarError,
    DateRange,
    TermUnit,
    load_jurisdiction,
    parse_jurisdiction,
)

BD = TermUnit.BUSINESS_DAYS
CD = TermUnit.CALENDAR_DAYS

VALID = """
id: test-land
name: Test Land
coverage: {start: 2026-01-01, end: 2026-12-31}
counting:
  exclude_start_day: true
  roll_forward: true
  weekend_days: [Friday, saturday]
holidays:
  - {date: 2026-03-02, name: Founders Day}
closures:
  - {start: 2026-03-10, end: 2026-03-11, name: Maintenance closure}
suspensions:
  - {start: 2026-06-01, end: 2026-06-30, name: Summer pause}
"""


def _replace(old: str, new: str) -> str:
    assert old in VALID
    return VALID.replace(old, new)


# --- Valid input ----------------------------------------------------------------------------


def test_valid_calendar_is_parsed_completely() -> None:
    calendar = parse_jurisdiction(VALID)
    assert calendar.id == "test-land"
    assert calendar.name == "Test Land"
    assert calendar.coverage == DateRange(date(2026, 1, 1), date(2026, 12, 31))
    assert calendar.rules.weekend_days == frozenset({4, 5})
    assert calendar.holidays == {date(2026, 3, 2): "Founders Day"}
    assert calendar.closures[0].name == "Maintenance closure"
    assert calendar.suspension_ranges() == (DateRange(date(2026, 6, 1), date(2026, 6, 30)),)


def test_closures_expand_into_non_business_days() -> None:
    calendar = parse_jurisdiction(VALID)
    assert calendar.non_business_days() == {
        date(2026, 3, 2),
        date(2026, 3, 10),
        date(2026, 3, 11),
    }


def test_optional_sections_can_be_omitted() -> None:
    calendar = parse_jurisdiction(
        "id: bare\nname: Bare\ncoverage: {start: 2026-01-01, end: 2026-12-31}\n"
    )
    assert calendar.holidays == {}
    assert calendar.closures == ()
    assert calendar.suspensions == ()
    assert calendar.rules.weekend_days == frozenset({5, 6})
    # Same result as the plain engine: Fri 2026-01-30 + 1 business day -> Mon 02-02.
    assert calendar.compute_deadline(date(2026, 1, 30), 1, BD) == date(2026, 2, 2)


def test_load_jurisdiction_reads_a_file(tmp_path: Path) -> None:
    file = tmp_path / "test-land.yaml"
    file.write_text(VALID, encoding="utf-8")
    assert load_jurisdiction(file).id == "test-land"
    assert load_jurisdiction(str(file)).id == "test-land"


# --- Deadlines through a calendar -----------------------------------------------------------


def test_deadline_uses_holidays_closures_and_custom_weekend() -> None:
    calendar = parse_jurisdiction(VALID)
    # Weekend is Fri+Sat. Mon 2026-03-09 + 2 business days: Tue 10 and Wed 11 are closed,
    # Thu 12 (1), Fri 13 and Sat 14 weekend, Sun 15 (2).
    assert calendar.compute_deadline(date(2026, 3, 9), 2, BD) == date(2026, 3, 15)


def test_suspension_spanning_the_term_through_a_calendar() -> None:
    calendar = parse_jurisdiction(VALID)
    # Sun 2026-05-31 + 3 business days. Counting starts Mon 06-01, which is suspended, so the
    # first counted day is Wed 07-01: Wed 01 (1), Thu 02 (2), Sun 05 (3) - Fri/Sat are weekend.
    assert calendar.compute_deadline(date(2026, 5, 31), 3, BD) == date(2026, 7, 5)
    # Calendar days: the 30 suspended days are not counted either.
    assert calendar.compute_deadline(date(2026, 5, 31), 1, CD) == date(2026, 7, 1)


def test_start_date_outside_coverage_is_rejected() -> None:
    calendar = parse_jurisdiction(VALID)
    with pytest.raises(CalendarError, match=r"start date 2025-12-31 is outside .*coverage"):
        calendar.compute_deadline(date(2025, 12, 31), 1, BD)


def test_deadline_beyond_coverage_is_rejected_instead_of_guessed() -> None:
    calendar = parse_jurisdiction(VALID)
    with pytest.raises(CalendarError, match=r"deadline 2027-\d\d-\d\d is outside .*coverage"):
        calendar.compute_deadline(date(2026, 12, 28), 5, BD)


# --- Clear errors ---------------------------------------------------------------------------


def test_missing_file_names_the_path(tmp_path: Path) -> None:
    with pytest.raises(CalendarError, match=r"calendar file not found: .*nope\.yaml"):
        load_jurisdiction(tmp_path / "nope.yaml")


def test_errors_name_the_source_file(tmp_path: Path) -> None:
    file = tmp_path / "broken.yaml"
    file.write_text("id: x\n", encoding="utf-8")
    with pytest.raises(CalendarError, match=r"broken\.yaml: calendar: missing required key"):
        load_jurisdiction(file)


def test_yaml_syntax_error_is_reported() -> None:
    with pytest.raises(CalendarError, match="invalid YAML"):
        parse_jurisdiction("id: [unclosed\n")


@pytest.mark.parametrize("text", ["", "just a string", "- a\n- b\n"])
def test_top_level_must_be_a_mapping(text: str) -> None:
    with pytest.raises(CalendarError, match="calendar: expected a mapping"):
        parse_jurisdiction(text)


def test_missing_required_keys_are_listed() -> None:
    with pytest.raises(CalendarError, match="missing required key.*coverage.*id.*name"):
        parse_jurisdiction("holidays: []\n")


def test_unknown_keys_are_rejected_with_the_allowed_ones() -> None:
    with pytest.raises(CalendarError, match=r"unknown key\(s\): holidayz \(allowed: .*holidays"):
        parse_jurisdiction(VALID + "holidayz: []\n")


@pytest.mark.parametrize(
    ("bad_date", "message"),
    [
        ("2026-02-30", r"holidays\[0\]\.date: invalid date '2026-02-30'"),  # no Feb 30
        ("2026-13-01", r"holidays\[0\]\.date: invalid date '2026-13-01'"),  # no month 13
        ("2025-02-29", r"holidays\[0\]\.date: invalid date '2025-02-29'"),  # not a leap year
        ("03/02/2026", r"holidays\[0\]\.date: expected a date as YYYY-MM-DD"),
        ("20260302", r"holidays\[0\]\.date: expected a date as YYYY-MM-DD"),
        ("tomorrow", r"holidays\[0\]\.date: expected a date as YYYY-MM-DD"),
    ],
)
def test_invalid_holiday_dates_name_the_exact_key(bad_date: str, message: str) -> None:
    with pytest.raises(CalendarError, match=message):
        parse_jurisdiction(_replace("2026-03-02", bad_date))


def test_leap_day_is_accepted_in_a_leap_year() -> None:
    text = (
        "id: leap\nname: Leap\ncoverage: {start: 2024-01-01, end: 2024-12-31}\n"
        "holidays:\n  - {date: 2024-02-29, name: Leap Day}\n"
    )
    assert date(2024, 2, 29) in parse_jurisdiction(text).holidays


def test_non_string_date_is_rejected() -> None:
    with pytest.raises(CalendarError, match=r"holidays\[0\]\.date: expected a date.*int 20260302"):
        parse_jurisdiction(_replace("2026-03-02", "20260302"))


def test_range_end_before_start_is_rejected() -> None:
    text = _replace("{start: 2026-06-01, end: 2026-06-30", "{start: 2026-06-30, end: 2026-06-01")
    with pytest.raises(CalendarError, match=r"suspensions\[0\]: end 2026-06-01 is before start"):
        parse_jurisdiction(text)


def test_coverage_end_before_start_is_rejected() -> None:
    text = _replace("{start: 2026-01-01, end: 2026-12-31}", "{start: 2026-12-31, end: 2026-01-01}")
    with pytest.raises(CalendarError, match=r"coverage: end 2026-01-01 is before start"):
        parse_jurisdiction(text)


def test_entries_outside_coverage_are_rejected() -> None:
    with pytest.raises(CalendarError, match=r"holidays\[0\]: 2027-01-01 to .* outside"):
        parse_jurisdiction(_replace("2026-03-02", "2027-01-01"))
    with pytest.raises(CalendarError, match=r"suspensions\[0\]: .* outside the calendar coverage"):
        parse_jurisdiction(_replace("end: 2026-06-30", "end: 2027-01-31"))


def test_duplicate_holiday_is_rejected() -> None:
    text = _replace(
        "  - {date: 2026-03-02, name: Founders Day}",
        "  - {date: 2026-03-02, name: Founders Day}\n  - {date: 2026-03-02, name: Again}",
    )
    with pytest.raises(CalendarError, match=r"holidays\[1\]: duplicate holiday on 2026-03-02"):
        parse_jurisdiction(text)


def test_holiday_without_a_name_is_rejected() -> None:
    with pytest.raises(CalendarError, match=r"holidays\[0\]: missing required key.*name"):
        parse_jurisdiction(_replace("{date: 2026-03-02, name: Founders Day}", "{date: 2026-03-02}"))


def test_unknown_weekday_is_rejected() -> None:
    with pytest.raises(CalendarError, match=r"weekend_days\[1\]: unknown weekday 'Satday'"):
        parse_jurisdiction(_replace("[Friday, saturday]", "[Friday, Satday]"))


def test_every_day_as_weekend_is_rejected() -> None:
    days = "[monday, tuesday, wednesday, thursday, friday, saturday, sunday]"
    with pytest.raises(CalendarError, match="cannot cover every day"):
        parse_jurisdiction(_replace("[Friday, saturday]", days))


def test_counting_flags_must_be_booleans() -> None:
    with pytest.raises(CalendarError, match=r"counting\.roll_forward: expected true or false"):
        parse_jurisdiction(_replace("roll_forward: true", "roll_forward: maybe"))


def test_holidays_must_be_a_list() -> None:
    text = (
        "id: x\nname: X\ncoverage: {start: 2026-01-01, end: 2026-12-31}\n"
        "holidays: {date: 2026-03-02, name: Oops}\n"
    )
    with pytest.raises(CalendarError, match="holidays: expected a list"):
        parse_jurisdiction(text)
