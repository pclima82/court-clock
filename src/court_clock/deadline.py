"""Deadline engine: compute a procedural deadline from a start date and a term."""

from __future__ import annotations

from collections.abc import Collection, Iterable, Iterator
from dataclasses import dataclass
from datetime import date, timedelta
from enum import Enum


class TermUnit(Enum):
    """How the term is counted."""

    BUSINESS_DAYS = "business_days"
    CALENDAR_DAYS = "calendar_days"


@dataclass(frozen=True)
class CountingRules:
    """Counting rules that can differ per jurisdiction.

    exclude_start_day: the day of the triggering event is not counted (day 1 is the next day).
    roll_forward: if the final day is not a business day, move it to the next business day.
    weekend_days: weekday numbers that are never business days (Monday=0 ... Sunday=6).
    """

    exclude_start_day: bool = True
    roll_forward: bool = True
    weekend_days: frozenset[int] = frozenset({5, 6})


@dataclass(frozen=True)
class DateRange:
    """An inclusive range of dates: both `start` and `end` belong to the range."""

    start: date
    end: date

    def __post_init__(self) -> None:
        if self.end < self.start:
            raise ValueError(f"range end {self.end} is before its start {self.start}")

    def __contains__(self, day: object) -> bool:
        return isinstance(day, date) and self.start <= day <= self.end

    def days(self) -> Iterator[date]:
        """Yield every date in the range, in order."""
        day = self.start
        while day <= self.end:
            yield day
            day += timedelta(days=1)


def is_suspended(day: date, suspensions: Iterable[DateRange]) -> bool:
    """Return True if `day` falls inside any suspension period."""
    return any(day in period for period in suspensions)


def is_business_day(day: date, holidays: Collection[date], rules: CountingRules) -> bool:
    """Return True if `day` is not a weekend day and not a holiday."""
    return day.weekday() not in rules.weekend_days and day not in holidays


def next_business_day(day: date, holidays: Collection[date], rules: CountingRules) -> date:
    """Return `day` itself if it is a business day, otherwise the next one."""
    while not is_business_day(day, holidays, rules):
        day += timedelta(days=1)
    return day


def compute_deadline(
    start: date,
    term: int,
    unit: TermUnit,
    holidays: Collection[date] = frozenset(),
    rules: CountingRules | None = None,
    suspensions: Collection[DateRange] = (),
) -> date:
    """Compute the deadline for `term` days counted from `start`.

    Days inside a suspension period are paused: they are never counted (not even in calendar
    days) and the deadline never lands on one. A term that is running when a suspension begins
    resumes counting on the day after the suspension ends.

    Raises ValueError if `term` is smaller than 1, and TypeError if `term` is not an int.
    """
    if rules is None:
        rules = CountingRules()
    if isinstance(term, bool) or not isinstance(term, int):
        raise TypeError(f"term must be an int, got {type(term).__name__}")
    if term < 1:
        raise ValueError(f"term must be at least 1 day, got {term}")
    if not rules.weekend_days.issubset(range(7)):
        raise ValueError(f"weekend_days must contain only 0-6, got {sorted(rules.weekend_days)}")
    if len(rules.weekend_days) == 7:
        raise ValueError("weekend_days cannot cover every day of the week")

    first_counted = start + timedelta(days=1) if rules.exclude_start_day else start

    if unit is TermUnit.CALENDAR_DAYS and not suspensions:
        # Fast path: no pauses, so the last counted day is plain date arithmetic.
        deadline = first_counted + timedelta(days=term - 1)
        if rules.roll_forward:
            deadline = next_business_day(deadline, holidays, rules)
        return deadline

    # A day is counted if it is not suspended and, for business days, is a business day.
    business_only = unit is TermUnit.BUSINESS_DAYS
    day = first_counted
    counted = 0
    while True:
        if not is_suspended(day, suspensions) and (
            not business_only or is_business_day(day, holidays, rules)
        ):
            counted += 1
            if counted == term:
                break
        day += timedelta(days=1)

    if not business_only and rules.roll_forward:
        while not is_business_day(day, holidays, rules) or is_suspended(day, suspensions):
            day += timedelta(days=1)
    return day
