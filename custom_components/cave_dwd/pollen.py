"""The DWD's pollen index (concept section 22.7): an answer becomes values by date, what is
shown of them, and when the morning message is due (rules U14, U15, U17 and U20).

Pure: no Home Assistant. The answer comes from outside and is untrusted: only numbers, dates and
the seven texts of the scale are taken from it, and no text of it is kept.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any, Final

# Our names of the kinds, each with the name the DWD's file has for it.
DWD_NAMES: Final = {
    "hazel": "Hasel",
    "alder": "Erle",
    "ash": "Esche",
    "birch": "Birke",
    "grasses": "Graeser",
    "rye": "Roggen",
    "mugwort": "Beifuss",
    "ragweed": "Ambrosia",
}
KINDS: Final = tuple(DWD_NAMES)

# The DWD's numbers (its description of s31fg.json): the regions with their parts, and the two
# without. A region with parts is entered by the number of a part.
PARTS: Final = {
    10: (11, 12),
    30: (31, 32),
    40: (41, 42, 43),
    60: (61, 62),
    70: (71, 72),
    80: (81, 82),
    90: (91, 92),
    100: (101, 102, 103),
    110: (111, 112, 113),
    120: (121, 122, 123, 124),
}
WHOLE: Final = (20, 50)
WITH_PARTS: Final = frozenset(PARTS)
REGIONS: Final = tuple(sorted((*WHOLE, *(part for parts in PARTS.values() for part in parts))))

# The seven texts of the scale, from no load to a high one (U15).
SCALE: Final = {"0": 0.0, "0-1": 0.5, "1": 1.0, "1-2": 1.5, "2": 2.0, "2-3": 2.5, "3": 3.0}
# The keys of one kind in the file: the day of the file, the next and the one after (U14).
_DAYS: Final = ("today", "tomorrow", "dayafter_to")

_STAMP: Final = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2}) [0-9]{2}:[0-9]{2} Uhr")
_YEARS: Final = range(2000, 2100)

# From when the file of the day is expected (U13).
NEWEST_FROM: Final = time(11, 10)
# The morning message (U20): from this minute of the day until, and with, that one.
MESSAGE_FROM: Final = time(7, 0)
MESSAGE_UNTIL: Final = time(10, 0)

type Days = tuple[float | None, float | None, float | None]


class Unreadable(Exception):
    """The answer is not the file as it is known. It never quotes anything."""


@dataclass(frozen=True, slots=True)
class Forecast:
    """The values of one file, by region and kind, for its date and the two days after."""

    date: date
    regions: Mapping[int, Mapping[str, Days]]


@dataclass(frozen=True, slots=True)
class Level:
    """One kind's load on one day; ``None`` when it is not known."""

    kind: str
    level: float | None


def _number(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _values(pollen: Mapping[str, Any], kind: str) -> Days:
    found = pollen.get(DWD_NAMES[kind])
    if not isinstance(found, Mapping):
        return None, None, None
    texts = (found.get(day) for day in _DAYS)
    first, second, third = (SCALE.get(t) if isinstance(t, str) else None for t in texts)
    return first, second, third


def _date(stamp: object) -> date:
    match = _STAMP.fullmatch(stamp) if isinstance(stamp, str) else None
    if match is None or int(match[1]) not in _YEARS:
        raise Unreadable
    try:
        return date(int(match[1]), int(match[2]), int(match[3]))
    except ValueError:
        raise Unreadable from None


def read_answer(body: bytes) -> Forecast:
    """The values of an answer. Raises :class:`Unreadable` when it is not the file: no JSON, no
    readable date, or not one region of the table in it. Blocking."""
    try:
        data = json.loads(body.decode("utf-8"))
    except ValueError, RecursionError:
        raise Unreadable from None
    if not isinstance(data, dict) or not isinstance(data.get("content"), list):
        raise Unreadable
    day = _date(data.get("last_update"))
    found: dict[int, Mapping[str, Any]] = {}
    for item in data["content"]:
        if not isinstance(item, dict) or not isinstance(item.get("Pollen"), dict):
            continue
        number = _number(item.get("partregion_id"))
        if number == -1:
            number = _number(item.get("region_id"))
            if number not in WHOLE:
                continue
        if number in REGIONS:
            found.setdefault(number, item["Pollen"])
    if not found:
        raise Unreadable
    return Forecast(
        day,
        {
            region: {kind: _values(found[region], kind) for kind in KINDS}
            for region in REGIONS
            if region in found
        },
    )


def newer(held: Forecast | None, taken: Forecast, today: date) -> bool:
    """Whether ``taken`` replaces ``held`` (U14): not an older one, unless the held one lies
    ahead of the clock."""
    return held is None or taken.date >= held.date or held.date > today


def wanted(now: datetime) -> date:
    """The date of the newest file at ``now``, a local time (U13)."""
    return now.date() if now.time() >= NEWEST_FROM else now.date() - timedelta(days=1)


def is_newest(held: Forecast | None, now: datetime) -> bool:
    """Whether nothing needs to be asked for at ``now``, a local time."""
    return held is not None and wanted(now) <= held.date <= now.date()


def levels(forecast: Forecast | None, region: int, kinds: Sequence[str], day: date) -> list[Level]:
    """Each chosen kind's load on ``day`` (U14): the highest first, those not known last, ties in
    the order of ``kinds``."""
    values: Mapping[str, Days] = {}
    offset = -1
    if forecast is not None:
        values = forecast.regions.get(region, {})
        offset = (day - forecast.date).days
    found = [
        Level(kind, values[kind][offset] if 0 <= offset < 3 and kind in values else None)
        for kind in kinds
    ]
    return sorted(found, key=lambda item: (item.level is None, -(item.level or 0.0)))


def state(found: Sequence[Level]) -> float | None:
    """The highest known level; ``None`` when no kind is known, or when those known are 0 and
    another is not (U15: not known is not none)."""
    known = [item.level for item in found if item.level is not None]
    if not known or (not max(known) and len(known) < len(found)):
        return None
    return max(known)


def is_high(found: Sequence[Level], from_level: float) -> bool:
    """U17: a chosen kind is known to reach ``from_level``."""
    return any(item.level is not None and item.level >= from_level for item in found)


def message_hours(now: datetime) -> bool:
    """Whether ``now``, a local time, lies in the morning message's hours (U20)."""
    return MESSAGE_FROM <= now.time().replace(second=0, microsecond=0) <= MESSAGE_UNTIL


# --- The store ----------------------------------------------------------------------------------


def to_data(forecast: Forecast) -> dict[str, Any]:
    """Every region's and kind's numbers, so that the store says nothing of the choice (U13)."""
    return {
        "date": forecast.date.isoformat(),
        "regions": {
            str(region): {kind: list(days) for kind, days in kinds.items()}
            for region, kinds in forecast.regions.items()
        },
    }


def _stored(value: object) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float) or value not in SCALE.values():
        raise ValueError("not a level")
    return float(value)


def from_data(data: Any) -> Forecast:
    """What :func:`to_data` wrote. Raises on anything else."""
    regions: dict[int, Mapping[str, Days]] = {}
    for region, kinds in data["regions"].items():
        read: dict[str, Days] = {}
        for kind, days in kinds.items():
            first, second, third = (_stored(value) for value in days)
            read[KINDS[KINDS.index(kind)]] = (first, second, third)
        regions[int(region)] = read
    day = date.fromisoformat(data["date"])
    if day.year not in _YEARS:
        raise ValueError("not a date of the file")
    return Forecast(day, regions)
