"""Distribution simulator: a seeded, balanced random lottery of cases over chambers.

For every case, the lottery draws at random among the chambers that currently hold the
fewest cases. The draw is random, but the counts can never drift apart: after any number of
cases the busiest and the emptiest chamber differ by at most one.

The lottery is deterministic: it uses a private ``random.Random(seed)`` generator, so the same
cases, chambers (in the same order) and seed always give the same result.
"""

from __future__ import annotations

import random
from collections.abc import Sequence
from dataclasses import dataclass


class DistributionError(ValueError):
    """The lottery input is invalid (for example, no chambers or duplicate ids)."""


@dataclass(frozen=True)
class Case:
    """A fictional case, identified by a unique id."""

    case_id: str


@dataclass(frozen=True)
class Assignment:
    """The outcome of the lottery for one case."""

    case_id: str
    chamber: str


@dataclass(frozen=True)
class DistributionResult:
    """All assignments (in input order), the per-chamber counts and the seed used."""

    seed: int
    assignments: tuple[Assignment, ...]
    counts: dict[str, int]


def distribute(cases: Sequence[Case], chambers: Sequence[str], seed: int) -> DistributionResult:
    """Assign each case to a chamber with a seeded, balanced random lottery.

    Raises ``DistributionError`` if there are no chambers, a chamber id is blank, or chamber
    or case ids are duplicated. The inputs are never modified.
    """
    _validate(cases, chambers)

    rng = random.Random(seed)
    counts = dict.fromkeys(chambers, 0)
    assignments: list[Assignment] = []

    for case in cases:
        fewest = min(counts.values())
        candidates = [name for name in chambers if counts[name] == fewest]
        chosen = rng.choice(candidates)
        counts[chosen] += 1
        assignments.append(Assignment(case.case_id, chosen))

    return DistributionResult(seed=seed, assignments=tuple(assignments), counts=counts)


def _validate(cases: Sequence[Case], chambers: Sequence[str]) -> None:
    if not chambers:
        raise DistributionError("the lottery needs at least one chamber, got none")
    if any(not name.strip() for name in chambers):
        raise DistributionError("chamber ids must not be blank")
    if len(set(chambers)) != len(chambers):
        raise DistributionError("duplicate chamber ids are not allowed")
    if len({case.case_id for case in cases}) != len(cases):
        raise DistributionError("duplicate case ids are not allowed")
