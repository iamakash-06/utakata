"""Kaplan-Meier survival curves, and a bootstrap that resamples whole commits.

A line still alive at the end of the history is right-censored: we know it lived at least that
long, not how long it will live. Kaplan-Meier uses every line, censored or not, which a raw
"share deleted" cannot do. Times are in days, binned to the hour.
"""

from __future__ import annotations

import bisect
import math
import random
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

DAY = 86_400
HOUR = 1 / 24

# (age in hours, died) -> number of lines
Counts = Mapping[tuple[int, bool], int]


def hours(born: int, ended: int) -> tuple[int, bool]:
    """Age in whole hours, and whether the clock ran backwards (clamped to zero)."""
    age = ended - born
    if age < 0:
        return 0, True
    return age // 3600, False


@dataclass(frozen=True)
class Curve:
    """A step function: `survival[i]` holds from `times[i]` (in days) until the next time."""

    times: tuple[float, ...]
    survival: tuple[float, ...]
    lines: int
    deaths: int
    follow_up: float  # the longest any line was observed, in days
    ages: tuple[float, ...] = ()  # distinct observed ages in days, ascending
    observed_from: tuple[int, ...] = ()  # lines observed at least ages[i] days

    def at_risk(self, day: float) -> int:
        """How many lines were followed for at least `day` days: how much the curve rests on."""
        i = bisect.bisect_left(self.ages, day - 1e-9)
        return self.observed_from[i] if i < len(self.ages) else 0

    def at(self, day: float) -> float | None:
        """Share still alive after `day` days, or None when no line was followed that long."""
        if day > self.follow_up or self.lines == 0:
            return None
        value = 1.0
        for t, s in zip(self.times, self.survival, strict=True):
            if t > day:
                break
            value = s
        return value

    def median(self) -> float | None:
        """The half-life: the first time half the lines have died, or None if never reached."""
        for t, s in zip(self.times, self.survival, strict=True):
            if s <= 0.5:
                return t
        return None


def kaplan_meier(counts: Counts) -> Curve:
    """Kaplan-Meier from counts of lines by (age in hours, died)."""
    by_time: dict[int, list[int]] = {}
    total = 0
    deaths = 0
    longest = 0
    for (age, died), n in counts.items():
        if n <= 0:
            continue
        slot = by_time.setdefault(age, [0, 0])
        slot[0 if died else 1] += n
        total += n
        deaths += n if died else 0
        longest = max(longest, age)
    at_risk = total
    s = 1.0
    times: list[float] = []
    values: list[float] = []
    ages: list[float] = []
    observed: list[int] = []
    for age in sorted(by_time):
        died, censored = by_time[age]
        ages.append(age * HOUR)
        observed.append(at_risk)
        if died:
            s *= 1 - died / at_risk
            times.append(age * HOUR)
            values.append(s)
        at_risk -= died + censored
    return Curve(
        tuple(times), tuple(values), total, deaths, longest * HOUR, tuple(ages), tuple(observed)
    )


def count(observations: Iterable[tuple[int, bool]]) -> Counter[tuple[int, bool]]:
    return Counter(observations)


@dataclass(frozen=True)
class Interval:
    low: float | None  # None: the curve never reached it in at least 2.5% of resamples
    high: float | None


@dataclass(frozen=True)
class Bootstrap:
    resamples: int
    seed: int
    median: Interval
    at: dict[int, Interval]  # day -> interval for survival at that day


def _percentile(values: Sequence[float], q: float) -> float:
    """Nearest-rank percentile, which stays defined when some values are infinite."""
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, math.ceil(q * len(ordered)) - 1))]


def _interval(values: Sequence[float]) -> Interval:
    low, high = _percentile(values, 0.025), _percentile(values, 0.975)
    return Interval(
        None if math.isinf(low) else low,
        None if math.isinf(high) else high,
    )


def bootstrap(
    clusters: Sequence[Counts], days: Sequence[int], resamples: int = 200, seed: int = 0
) -> Bootstrap | None:
    """95% intervals for the median and survival at `days`, resampling whole commits.

    Each cluster holds one commit's lines. A median never reached counts as infinite, so an
    interval whose upper end is None means "not reached in the upper 2.5% of resamples".
    Survival at a day past a resample's follow-up is skipped for that resample.
    """
    if resamples <= 0 or not clusters:
        return None
    rng = random.Random(seed)  # noqa: S311  a seeded resample, not a secret
    medians: list[float] = []
    at: dict[int, list[float]] = {d: [] for d in days}
    for _ in range(resamples):
        merged: Counter[tuple[int, bool]] = Counter()
        for cluster in rng.choices(clusters, k=len(clusters)):
            merged.update(cluster)
        curve = kaplan_meier(merged)
        median = curve.median()
        medians.append(math.inf if median is None else median)
        for d in days:
            value = curve.at(d)
            if value is not None:
                at[d].append(value)
    return Bootstrap(
        resamples,
        seed,
        _interval(medians),
        {d: _interval(v) for d, v in at.items() if len(v) >= resamples // 2},
    )


@dataclass(frozen=True)
class Difference:
    """Bootstrap intervals for one class minus another, each resampled on its own commits."""

    resamples: int
    at: dict[int, Interval]  # day -> interval for survival(a) - survival(b)
    median: Interval | None  # None unless both medians were reached in every resample


def difference(
    a: Sequence[Counts],
    b: Sequence[Counts],
    days: Sequence[int],
    resamples: int = 200,
    seed: int = 0,
) -> Difference | None:
    """95% intervals for the difference between two classes, resampling whole commits.

    Comparing two separate intervals for overlap is far too strict a test; the interval of the
    difference itself is the honest one. A day past either resample's follow-up is skipped.
    """
    if resamples <= 0 or not a or not b:
        return None
    rng = random.Random(seed)  # noqa: S311  a seeded resample, not a secret
    at: dict[int, list[float]] = {d: [] for d in days}
    medians: list[float] = []
    finite = True
    for _ in range(resamples):
        curves = []
        for clusters in (a, b):
            merged: Counter[tuple[int, bool]] = Counter()
            for cluster in rng.choices(clusters, k=len(clusters)):
                merged.update(cluster)
            curves.append(kaplan_meier(merged))
        for d in days:
            first, second = curves[0].at(d), curves[1].at(d)
            if first is not None and second is not None:
                at[d].append(first - second)
        m1, m2 = curves[0].median(), curves[1].median()
        if m1 is None or m2 is None:
            finite = False
        else:
            medians.append(m1 - m2)
    return Difference(
        resamples,
        {d: _interval(v) for d, v in at.items() if len(v) >= resamples // 2},
        _interval(medians) if finite and medians else None,
    )
