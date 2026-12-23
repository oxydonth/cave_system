"""Which days a month answer covers and when two of them may be compared: rules Y8 to Y11 of work
package 84 (concept section 5.8).

Kept identical in cave_heating, cave_costs and cave_laundry, held so by a test
(``tests/cave_heating/test_month_days.py``), as ``language.py`` is: no integration imports
another.

Pure: no Home Assistant import.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from typing import Any, Final

MONTH_PATTERN: Final = r"^\d{4}-(0[1-9]|1[0-2])\Z"
#: The shown month, the month before it and the same month a year earlier.
NOW: Final = "now"
BEFORE: Final = "before"
YEAR: Final = "year"
RANGES: Final = (NOW, BEFORE, YEAR)
COMPARED: Final = (BEFORE, YEAR)
#: Y9: the share of a day that has to be known, and Y11: of each side's range.
SHARE: Final = 0.75
#: Y11: the fewest counted days on each side of a difference.
MIN_DAYS: Final = 7

# Why there is no difference (Y16: words of a fixed list; the card has a text for each).
UNKNOWN: Final = "unknown"  # a side has no figure
FEW_DAYS: Final = "few_days"  # a side has fewer than MIN_DAYS counted days
GAPS: Final = "gaps"  # a side has less than SHARE of its range counted
ZERO: Final = "zero"  # an amount is not compared against zero


@dataclass(frozen=True, slots=True)
class Range:
    """The days of one of the three ranges, ``last`` before ``first`` when it has none."""

    first: date
    last: date

    def days(self) -> list[date]:
        """Every day, in order."""
        return [self.first + timedelta(days=n) for n in range(len(self))]

    def __len__(self) -> int:
        return max((self.last - self.first).days + 1, 0)

    def as_dict(self) -> dict[str, Any]:
        """For an answer."""
        if not len(self):
            return {"first": None, "last": None, "days": 0}
        return {"first": self.first.isoformat(), "last": self.last.isoformat(), "days": len(self)}


def month_of(day: date) -> str:
    """``2026-11``."""
    return f"{day.year:04d}-{day.month:02d}"


def default_month(today: date) -> str:
    """The month the card opens on: the one of yesterday, so on the 1st the month before (Y8)."""
    return month_of(today - timedelta(days=1))


def start_of(month: str) -> date:
    """The first day of ``2026-11``."""
    return date(int(month[:4]), int(month[5:7]), 1)


def _last_of(first: date) -> date:
    return (first + timedelta(days=32)).replace(day=1) - timedelta(days=1)


def ranges(month: str, today: date) -> dict[str, Range]:
    """Y8: the month, the one before and the same one a year earlier. A month that is over counts
    whole. The running month counts up to yesterday, and the others stop at the same day of the
    month, or at their last."""
    first = start_of(month)
    last = min(_last_of(first), today - timedelta(days=1))
    firsts = {
        NOW: first,
        BEFORE: (first - timedelta(days=1)).replace(day=1),
        YEAR: first.replace(year=first.year - 1),
    }
    running = month >= month_of(today)
    counted = Range(first, last)
    found = {NOW: counted}
    for key in COMPARED:
        start = firsts[key]
        end = _last_of(start)
        if running:
            end = min(end, start + timedelta(days=len(counted) - 1))
        found[key] = Range(start, end)
    return found


def day_seconds(day: date, tz: tzinfo) -> float:
    """The length of a local day: 24 hours, or 23 and 25 when the clocks change."""
    start = datetime.combine(day, time(0), tzinfo=tz).astimezone(UTC)
    end = datetime.combine(day + timedelta(days=1), time(0), tzinfo=tz).astimezone(UTC)
    return (end - start).total_seconds()


def midnight(day: date, tz: tzinfo) -> datetime:
    """The moment the local day begins, in UTC."""
    return datetime.combine(day, time(0), tzinfo=tz).astimezone(UTC)


@dataclass(frozen=True, slots=True)
class Measure:
    """A figure of one range: its value, ``None`` when not known, and the days counted for it."""

    value: float | None
    days: int


def _enough(measure: Measure, span: Range) -> str | None:
    if measure.value is None:
        return UNKNOWN
    if measure.days < MIN_DAYS:
        return FEW_DAYS
    if measure.days < SHARE * len(span):
        return GAPS
    return None


def difference(
    now: Measure,
    then: Measure,
    spans: Mapping[str, Range],
    key: str,
    *,
    amount: bool,
    digits: int = 1,
) -> tuple[float | None, str | None]:
    """Y11: the change from ``then`` to ``now`` of the range ``key``, or why there is none. An
    ``amount`` is a sum, compared per counted day and in percent; otherwise the values are means
    already, and the change is the difference of the two as they are shown, to ``digits``."""
    why = _enough(now, spans[NOW]) or _enough(then, spans[key])
    if why is not None:
        return None, why
    assert now.value is not None  # noqa: S101  (checked above)
    assert then.value is not None  # noqa: S101  (checked above)
    if not amount:
        return round(round(now.value, digits) - round(then.value, digits), digits) + 0.0, None
    mine, theirs = now.value / now.days, then.value / then.days
    if theirs == 0:
        return None, ZERO
    # ``+ 0.0`` so that no change is never written as a negative zero.
    return round((mine - theirs) / abs(theirs) * 100) + 0.0, None


def figure(
    measures: Mapping[str, Measure],
    spans: Mapping[str, Range],
    *,
    amount: bool,
    compare: bool = True,
    blocked: Mapping[str, str | None] | None = None,
    digits: int = 1,
) -> dict[str, Any]:
    """One figure of an answer: per range the value and the days counted, and for the two
    compared ones the change or why there is none. ``blocked`` gives, per compared range, a reason
    that is stronger than the days'; without ``compare`` there is no change at all."""
    found: dict[str, Any] = {}
    for key in RANGES:
        measure = measures[key]
        value = None if measure.value is None else round(measure.value, digits)
        entry: dict[str, Any] = {"value": value, "days": measure.days}
        if key != NOW and compare:
            change, why = difference(
                measures[NOW], measure, spans, key, amount=amount, digits=digits
            )
            reason = (blocked or {}).get(key)
            if reason is not None and why != UNKNOWN:
                change, why = None, reason
            entry["change"] = change
            entry["why"] = why
        found[key] = entry
    return found
