"""The estimate between readings and after the last one (concept section 15.7, rule K7).

Pure: no Home Assistant import.

**Between two readings** of an allocator, the units read are spread over the days in proportion
to its room's heating weight, the degree-hours of ``counters``: an hour that lies partly in the
interval counts with the part that does. The units are distributed in hundredths by the
largest-remainder method of rule K5, so the days' sum equals what was read, exactly. An interval
whose weight is zero (the radiators were off by ``summer``, ``room_off`` or ``window`` throughout,
and the allocator still counted) is spread evenly over its time, labelled so, and left out of the
fit. An interval across an exchange is distributed as one, its units summed by rule K5 (the
chain of ``model``).

**Where the heating's hours are not known** for every hour of an interval (it began before the
counters did, or its room has no thermostat), the weight is the table's degree-days of rule K5
instead, labelled so and left out of the fit, because it knows neither the targets nor when the
radiators were wanted on.

**The factor** of an allocator is the sum of its units over the fitted intervals of the current
heating season divided by the sum of their degree-hours (a ratio of sums), over every fitted
interval so far while the season has fewer than three. A heating season runs from 1 July to
30 June. Its spread is the spread of the intervals' own ratios around it, weighted by their
degree-hours. **After the last reading** each day is the factor times the day's degree-hours,
labelled ``factor``, until the next reading replaces it by distribution.

A radiator without readings shows no estimate.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, tzinfo
from fractions import Fraction
from itertools import pairwise
from typing import Final

from . import outdoor
from .counters import Hour, hour_key, hour_start
from .model import Chain
from .money import cents, distribute
from .schema import Outdoor

DISTRIBUTED: Final = "distributed"
EVENLY: Final = "evenly"
DEGREE_DAYS: Final = "degree_days"
FACTOR: Final = "factor"
HOW_TEXT: Final = {
    DISTRIBUTED: "spread over the days by the room's degree-hours",
    EVENLY: "spread evenly: the radiators were off throughout and the allocator still counted",
    DEGREE_DAYS: "spread by the table's degree-days: the heating's hours are not known for it",
    FACTOR: "after the last reading: the allocator's factor times the degree-hours",
}
SEASON_START: Final = (7, 1)
MIN_SEASON_INTERVALS: Final = 3


def season_start(day: date) -> date:
    """The first day of the heating season ``day`` lies in (1 July)."""
    start = date(day.year, *SEASON_START)
    return start if day >= start else date(day.year - 1, *SEASON_START)


@dataclass(frozen=True, slots=True)
class Weights:
    """An interval's weight per local day, and the share of each day's time it covers."""

    by_day: dict[date, float]
    time_by_day: dict[date, float]
    covered: bool
    """Every hour of the interval has a record of the heating's counters."""
    uncovered: frozenset[date] = frozenset()
    """The days with an hour that has no record."""
    counted_by_day: dict[date, float] = field(default_factory=dict)
    """The degree-hours of the hours that have a record, per day."""

    @property
    def total(self) -> float:
        return sum(self.by_day.values())


def weights(
    start: datetime,
    end: datetime,
    hours: Mapping[int, Hour] | None,
    table: Outdoor,
    tz: tzinfo,
    *,
    use_counters: bool = True,
) -> Weights:
    """The degree-hours of each day between ``start`` and ``end``, from the counters' hours; or,
    when not every hour has a record, the table's degree-days."""
    first, last = hour_key(start), hour_key(end - timedelta(microseconds=1))
    pieces: list[tuple[int, float, date]] = []
    covered = use_counters and hours is not None
    uncovered: set[date] = set()
    for key in range(first, last + 1):
        begins = max(hour_start(key), start)
        ends = min(hour_start(key) + timedelta(hours=1), end)
        share = (ends - begins) / timedelta(hours=1)
        if share <= 0:
            continue
        pieces.append((key, share, begins.astimezone(tz).date()))
        if hours is None or key not in hours:
            covered = False
            uncovered.add(begins.astimezone(tz).date())
    by_day: dict[date, float] = {}
    time_by_day: dict[date, float] = {}
    counted_by_day: dict[date, float] = {}
    for key, share, day in pieces:
        time_by_day[day] = time_by_day.get(day, 0.0) + share
        if hours is not None and key in hours:
            counted_by_day[day] = counted_by_day.get(day, 0.0) + hours[key].degree_hours * share
        if covered:
            assert hours is not None  # noqa: S101  (covered implies records)
            weight = hours[key].degree_hours * share
        else:
            local = hour_start(key).astimezone(tz)
            days_in_month = _days_in_month(local.year, local.month)
            degree_days = outdoor.month_degree_days(table, local.year, local.month)
            weight = float(degree_days) / days_in_month / 24 * share
        by_day[day] = by_day.get(day, 0.0) + weight
    return Weights(by_day, time_by_day, covered, frozenset(uncovered), counted_by_day)


def _days_in_month(year: int, month: int) -> int:
    following = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    return (following - date(year, month, 1)).days


def spread(total: Fraction, parts: Mapping[date, float]) -> dict[date, int]:
    """``total`` units in hundredths over the days, in proportion to ``parts``, by the
    largest-remainder method: the days add up to ``total`` rounded once (rule K5)."""
    days = sorted(parts)
    split = distribute(cents(total), [Fraction(parts[day]) for day in days])
    return dict(zip(days, split, strict=True))


@dataclass(frozen=True, slots=True)
class Interval:
    """The units between two readings of an allocator and how they were spread."""

    start: datetime
    end: datetime
    raw: Fraction | None
    rated: Fraction | None
    degree_hours: float
    how: str
    days_raw: dict[date, int]
    days_rated: dict[date, int] | None
    problem: str | None = None
    local_days: float = 0.0
    """The interval's length in calendar days of the home's time zone (wall-clock time), so that
    readings at 10:00 on 1 January and 1 April are 90 days apart across the clock change."""

    @property
    def fitted(self) -> bool:
        """Counted in the fit: distributed by positive degree-hours, its units known."""
        return self.how == DISTRIBUTED and self.degree_hours > 0 and self.raw is not None

    @property
    def length_days(self) -> float:
        return self.local_days


type IntervalCache = dict[tuple[object, ...], "Interval"]


def intervals(
    radiator_chain: Chain,
    hours: Mapping[int, Hour] | None,
    table: Outdoor,
    tz: tzinfo,
    *,
    cache: IntervalCache | None = None,
    settled: datetime | None = None,
) -> list[Interval]:
    """Every interval between two neighbouring readings of a radiator, distributed (K7).

    With ``cache``, an interval that ends at or before ``settled`` (the start of the counters'
    running hour: no earlier hour changes again) is computed once and reused while its readings
    and units stay the same; the cache belongs to one applied configuration."""
    found: list[Interval] = []
    for before, after in pairwise(radiator_chain.readings):
        raw, rated = radiator_chain.units(before.at, after.at)
        key: tuple[object, ...] = (
            radiator_chain.radiator.id,
            before.at,
            after.at,
            before.value,
            after.value,
            raw,
            rated,
            id(hours),
        )
        stable = cache is not None and settled is not None and after.at <= settled
        if stable and cache is not None and key in cache:
            found.append(cache[key])
            continue
        measured = weights(before.at, after.at, hours, table, tz)
        local_days = (
            after.at.astimezone(tz).replace(tzinfo=None)
            - before.at.astimezone(tz).replace(tzinfo=None)
        ) / timedelta(days=1)
        if raw is None:
            problems = [
                step.problem for step in radiator_chain.between(before.at, after.at) if step.problem
            ]
            computed = Interval(
                before.at,
                after.at,
                None,
                None,
                measured.total if measured.covered else 0.0,
                DISTRIBUTED if measured.covered else DEGREE_DAYS,
                {},
                None,
                problems[0] if problems else "the units of this interval are not known",
                local_days,
            )
            found.append(computed)
            if stable and cache is not None:
                cache[key] = computed
            continue
        if measured.total > 0:
            parts = measured.by_day
            how = DISTRIBUTED if measured.covered else DEGREE_DAYS
        else:
            parts = measured.time_by_day
            how = EVENLY
        computed = Interval(
            before.at,
            after.at,
            raw,
            rated,
            measured.total if measured.covered else 0.0,
            how,
            spread(raw, parts),
            spread(rated, parts) if rated is not None else None,
            local_days=local_days,
        )
        found.append(computed)
        if stable and cache is not None:
            cache[key] = computed
    return found


@dataclass(frozen=True, slots=True)
class Fit:
    """An allocator's factor (units per degree-hour) and its spread, over some intervals."""

    raw: float
    raw_spread: float
    rated: float | None
    rated_spread: float | None
    intervals: tuple[Interval, ...]

    def factor(self, rated: bool) -> tuple[float, float] | None:
        if rated:
            if self.rated is None or self.rated_spread is None:
                return None
            return self.rated, self.rated_spread
        return self.raw, self.raw_spread


def _ratio_of_sums(pairs: Sequence[tuple[Fraction, float]]) -> tuple[float, float]:
    units = sum(float(u) for u, _ in pairs)
    weight = sum(w for _, w in pairs)
    factor = units / weight
    variance = sum(w * (float(u) / w - factor) ** 2 for u, w in pairs) / weight
    return factor, math.sqrt(variance)


def fit(chosen: Sequence[Interval]) -> Fit | None:
    """The ratio of sums over the fitted ones of ``chosen``, and its weighted spread."""
    fitted = [interval for interval in chosen if interval.fitted]
    if not fitted:
        return None
    raw, raw_spread = _ratio_of_sums(
        [(interval.raw, interval.degree_hours) for interval in fitted if interval.raw is not None]
    )
    rated: float | None = None
    rated_spread: float | None = None
    if all(interval.rated is not None for interval in fitted):
        rated, rated_spread = _ratio_of_sums(
            [
                (interval.rated, interval.degree_hours)
                for interval in fitted
                if interval.rated is not None
            ]
        )
    return Fit(raw, raw_spread, rated, rated_spread, tuple(fitted))


def season_fit(found: Sequence[Interval], now: datetime, tz: tzinfo) -> Fit | None:
    """The factor of 15.7: the current heating season's fitted intervals, or every fitted
    interval so far while the season has fewer than three."""
    begins = season_start(now.astimezone(tz).date())
    this_season = [
        interval
        for interval in found
        if interval.fitted and interval.start.astimezone(tz).date() >= begins
    ]
    if len(this_season) >= MIN_SEASON_INTERVALS:
        return fit(this_season)
    return fit(found)


@dataclass
class Days:
    """A radiator's estimated units per local day, in hundredths."""

    raw: dict[date, int] = field(default_factory=dict)
    rated: dict[date, int] | None = field(default_factory=dict)
    how: dict[date, set[str]] = field(default_factory=dict)
    unknown: set[date] = field(default_factory=set)
    """Days with a part that is not estimated: in an interval whose units are not known (a
    reference-date value is missing), or after the last reading without a factor or without the
    heating's hours. Such a day has no figure, even where another part of it is estimated."""
    first: date | None = None
    """The day of the first reading: before it, there is no estimate."""
    fit: Fit | None = None
    problems: list[str] = field(default_factory=list)

    def add(self, day: date, raw: int, rated: int | None, how: str) -> None:
        self.raw[day] = self.raw.get(day, 0) + raw
        if self.rated is not None:
            if rated is None:
                self.rated = None
            else:
                self.rated[day] = self.rated.get(day, 0) + rated
        self.how.setdefault(day, set()).add(how)


def radiator_days(
    radiator_chain: Chain,
    hours: Mapping[int, Hour] | None,
    table: Outdoor,
    now: datetime,
    tz: tzinfo,
    *,
    cache: IntervalCache | None = None,
    settled: datetime | None = None,
) -> Days:
    """Every day of a radiator from its first reading up to ``now`` (rule K7)."""
    result = Days()
    readings = radiator_chain.readings
    if not readings:
        result.rated = None
        return result
    result.first = readings[0].at.astimezone(tz).date()
    found = intervals(radiator_chain, hours, table, tz, cache=cache, settled=settled)
    for interval in found:
        if interval.raw is None:
            day = interval.start.astimezone(tz).date()
            while day <= (interval.end - timedelta(microseconds=1)).astimezone(tz).date():
                result.unknown.add(day)
                day += timedelta(days=1)
            if interval.problem and interval.problem not in result.problems:
                result.problems.append(interval.problem)
            continue
        for day, raw in interval.days_raw.items():
            rated = interval.days_rated.get(day) if interval.days_rated is not None else None
            result.add(day, raw, rated, interval.how)
    result.fit = season_fit(found, now, tz)
    last = readings[-1].at
    if now > last:
        if result.fit is None:
            result.problems.append(
                "no estimate after the last reading yet: it needs an interval between two "
                "readings with known degree-hours"
            )
            # The days after the last reading are not estimated, so neither is the whole of the
            # day of that reading: only its part before the reading is.
            result.unknown.update(weights(last, now, hours, table, tz).time_by_day)
        else:
            measured = weights(last, now, hours, table, tz)
            for day in measured.time_by_day:
                weight = measured.counted_by_day.get(day, 0.0)
                if day in measured.uncovered:
                    # Without the heating's hours after the last reading there is nothing to
                    # multiply the factor with.
                    result.unknown.add(day)
                    continue
                raw = cents(Fraction(result.fit.raw * weight))
                rated = (
                    cents(Fraction(result.fit.rated * weight))
                    if result.fit.rated is not None
                    else None
                )
                result.add(day, raw, rated, FACTOR)
    return result
