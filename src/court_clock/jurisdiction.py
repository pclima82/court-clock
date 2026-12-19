"""Jurisdiction calendars: load holidays, closures and suspensions from YAML.

A calendar file looks like this (all dates are ISO ``YYYY-MM-DD``)::

    id: example
    name: Example jurisdiction
    coverage: {start: 2026-01-01, end: 2027-12-31}   # dates the data is complete for
    counting:                                        # optional, defaults shown
      exclude_start_day: true
      roll_forward: true
      weekend_days: [saturday, sunday]
    holidays:                                        # single non-business days
      - {date: 2026-01-01, name: New Year's Day}
    closures:                                        # court closed: non-business days
      - {start: 2026-04-01, end: 2026-04-02, name: Closure}
    suspensions:                                     # counting paused entirely
      - {start: 2026-12-20, end: 2027-01-20, name: Recess}

Closures behave like holidays (the days are counted as calendar days, but the deadline rolls
forward past them). Suspensions pause the count: those days are not counted at all.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from court_clock.deadline import CountingRules, DateRange, TermUnit, compute_deadline

_WEEKDAYS = {
    "monday": 0,
    "tuesday": 1,
    "wednesday": 2,
    "thursday": 3,
    "friday": 4,
    "saturday": 5,
    "sunday": 6,
}
_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_TIMESTAMP_TAG = "tag:yaml.org,2002:timestamp"


class CalendarError(ValueError):
    """A jurisdiction calendar is missing, malformed, or cannot answer a request."""


class _StrictLoader(yaml.SafeLoader):
    """SafeLoader that keeps dates as plain strings.

    Without this, PyYAML converts ``2026-01-01`` to a date and raises an error without any
    location for impossible dates like ``2026-02-30``. We parse dates ourselves so every
    error can name the exact key that is wrong.
    """


_StrictLoader.yaml_implicit_resolvers = {
    first_char: [(tag, regexp) for tag, regexp in resolvers if tag != _TIMESTAMP_TAG]
    for first_char, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
}


@dataclass(frozen=True)
class NamedPeriod:
    """A named, inclusive range of dates (a closure or a suspension)."""

    name: str
    span: DateRange


@dataclass(frozen=True)
class Jurisdiction:
    """Everything needed to compute deadlines under one jurisdiction's rules."""

    id: str
    name: str
    coverage: DateRange
    rules: CountingRules = field(default_factory=CountingRules)
    holidays: Mapping[date, str] = field(default_factory=dict)
    closures: tuple[NamedPeriod, ...] = ()
    suspensions: tuple[NamedPeriod, ...] = ()

    def non_business_days(self) -> frozenset[date]:
        """Holidays plus every day of every closure (weekends are handled by the rules)."""
        days = set(self.holidays)
        for closure in self.closures:
            days.update(closure.span.days())
        return frozenset(days)

    def suspension_ranges(self) -> tuple[DateRange, ...]:
        return tuple(period.span for period in self.suspensions)

    def compute_deadline(self, start: date, term: int, unit: TermUnit) -> date:
        """Compute a deadline under this jurisdiction.

        Raises CalendarError if the start date or the resulting deadline is outside the dates
        this calendar covers, because holidays beyond that point are unknown and the answer
        could silently be wrong.
        """
        if start not in self.coverage:
            raise CalendarError(
                f"{self.id}: start date {start} is outside the calendar coverage "
                f"({self.coverage.start} to {self.coverage.end})"
            )
        deadline = compute_deadline(
            start,
            term,
            unit,
            self.non_business_days(),
            self.rules,
            self.suspension_ranges(),
        )
        if deadline not in self.coverage:
            raise CalendarError(
                f"{self.id}: the deadline {deadline} is outside the calendar coverage "
                f"({self.coverage.start} to {self.coverage.end}); "
                "holidays after that point are unknown"
            )
        return deadline


def load_jurisdiction(path: str | Path) -> Jurisdiction:
    """Load and validate a jurisdiction calendar from a YAML file."""
    file = Path(path)
    try:
        text = file.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise CalendarError(f"calendar file not found: {file}") from None
    except OSError as error:
        raise CalendarError(f"cannot read calendar file {file}: {error}") from None
    return parse_jurisdiction(text, source=str(file))


def parse_jurisdiction(text: str, source: str = "<string>") -> Jurisdiction:
    """Parse and validate a jurisdiction calendar from YAML text."""
    try:
        data = yaml.load(text, Loader=_StrictLoader)
    except yaml.YAMLError as error:
        raise CalendarError(f"{source}: invalid YAML: {error}") from None
    try:
        return _build(data)
    except CalendarError as error:
        raise CalendarError(f"{source}: {error}") from None


# --- Validation helpers ---------------------------------------------------------------------


def _mapping(value: object, where: str) -> dict[str, Any]:
    if not isinstance(value, dict) or not all(isinstance(key, str) for key in value):
        raise CalendarError(f"{where}: expected a mapping, got {_describe(value)}")
    return value


def _sequence(value: object, where: str) -> list[Any]:
    if not isinstance(value, list):
        raise CalendarError(f"{where}: expected a list, got {_describe(value)}")
    return value


def _text(value: object, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise CalendarError(f"{where}: expected a non-empty string, got {_describe(value)}")
    return value.strip()


def _flag(value: object, where: str) -> bool:
    if not isinstance(value, bool):
        raise CalendarError(f"{where}: expected true or false, got {_describe(value)}")
    return value


def _describe(value: object) -> str:
    if value is None:
        return "nothing (null)"
    return f"{type(value).__name__} {value!r}"


def _check_keys(
    mapping: Mapping[str, Any], where: str, required: set[str], optional: set[str]
) -> None:
    missing = sorted(required - mapping.keys())
    if missing:
        raise CalendarError(f"{where}: missing required key(s): {', '.join(missing)}")
    unknown = sorted(mapping.keys() - required - optional)
    if unknown:
        allowed = ", ".join(sorted(required | optional))
        raise CalendarError(f"{where}: unknown key(s): {', '.join(unknown)} (allowed: {allowed})")


def _parse_date(value: object, where: str) -> date:
    if not isinstance(value, str) or not _ISO_DATE.fullmatch(value):
        raise CalendarError(f"{where}: expected a date as YYYY-MM-DD, got {_describe(value)}")
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise CalendarError(f"{where}: invalid date {value!r} ({error})") from None


def _parse_range(entry: Mapping[str, Any], where: str) -> DateRange:
    start = _parse_date(entry["start"], f"{where}.start")
    end = _parse_date(entry["end"], f"{where}.end")
    if end < start:
        raise CalendarError(f"{where}: end {end} is before start {start}")
    return DateRange(start, end)


def _in_coverage(span: DateRange, coverage: DateRange, where: str) -> None:
    if span.start not in coverage or span.end not in coverage:
        raise CalendarError(
            f"{where}: {span.start} to {span.end} is outside the calendar coverage "
            f"({coverage.start} to {coverage.end})"
        )


# --- Section builders -----------------------------------------------------------------------


def _build(data: object) -> Jurisdiction:
    root = _mapping(data, "calendar")
    _check_keys(
        root,
        "calendar",
        required={"id", "name", "coverage"},
        optional={"counting", "holidays", "closures", "suspensions"},
    )
    coverage_data = _mapping(root["coverage"], "coverage")
    _check_keys(coverage_data, "coverage", required={"start", "end"}, optional=set())
    coverage = _parse_range(coverage_data, "coverage")

    return Jurisdiction(
        id=_text(root["id"], "id"),
        name=_text(root["name"], "name"),
        coverage=coverage,
        rules=_build_rules(root.get("counting")),
        holidays=_build_holidays(root.get("holidays"), coverage),
        closures=_build_periods(root.get("closures"), "closures", coverage),
        suspensions=_build_periods(root.get("suspensions"), "suspensions", coverage),
    )


def _build_rules(data: object) -> CountingRules:
    if data is None:
        return CountingRules()
    counting = _mapping(data, "counting")
    _check_keys(
        counting,
        "counting",
        required=set(),
        optional={"exclude_start_day", "roll_forward", "weekend_days"},
    )
    defaults = CountingRules()
    weekend_days = defaults.weekend_days
    if "weekend_days" in counting:
        names = _sequence(counting["weekend_days"], "counting.weekend_days")
        parsed: set[int] = set()
        for index, name in enumerate(names):
            where = f"counting.weekend_days[{index}]"
            key = _text(name, where).lower()
            if key not in _WEEKDAYS:
                raise CalendarError(
                    f"{where}: unknown weekday {name!r}; use one of {', '.join(_WEEKDAYS)}"
                )
            parsed.add(_WEEKDAYS[key])
        if len(parsed) == 7:
            raise CalendarError("counting.weekend_days: cannot cover every day of the week")
        weekend_days = frozenset(parsed)
    return CountingRules(
        exclude_start_day=_flag(
            counting.get("exclude_start_day", defaults.exclude_start_day),
            "counting.exclude_start_day",
        ),
        roll_forward=_flag(
            counting.get("roll_forward", defaults.roll_forward), "counting.roll_forward"
        ),
        weekend_days=weekend_days,
    )


def _build_holidays(data: object, coverage: DateRange) -> dict[date, str]:
    holidays: dict[date, str] = {}
    if data is None:
        return holidays
    for index, item in enumerate(_sequence(data, "holidays")):
        where = f"holidays[{index}]"
        entry = _mapping(item, where)
        _check_keys(entry, where, required={"date", "name"}, optional=set())
        day = _parse_date(entry["date"], f"{where}.date")
        name = _text(entry["name"], f"{where}.name")
        _in_coverage(DateRange(day, day), coverage, where)
        if day in holidays:
            raise CalendarError(
                f"{where}: duplicate holiday on {day} ({holidays[day]!r} and {name!r})"
            )
        holidays[day] = name
    return holidays


def _build_periods(data: object, section: str, coverage: DateRange) -> tuple[NamedPeriod, ...]:
    periods: list[NamedPeriod] = []
    if data is None:
        return ()
    for index, item in enumerate(_sequence(data, section)):
        where = f"{section}[{index}]"
        entry = _mapping(item, where)
        _check_keys(entry, where, required={"start", "end", "name"}, optional=set())
        span = _parse_range(entry, where)
        _in_coverage(span, coverage, where)
        periods.append(NamedPeriod(_text(entry["name"], f"{where}.name"), span))
    return tuple(periods)
