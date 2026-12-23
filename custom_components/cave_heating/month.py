"""The month in numbers for the heating: rules Y8 to Y15 of work package 84 (concept section 5.8).

Pure: no Home Assistant import. The book of days (``book.py``) says what the rooms did and when
the system ran, the hourly statistics of Home Assistant say how warm and damp it was; this module
puts the three ranges of a month (``month_days``) side by side. Nothing is filled in: a sum holds
what was measured, a day of which too little is known is left out of the figure and counted as
missing from the calendar (Y10), and nothing says that the system was off.

The answer holds the month's totals, and per day only the heat demand and the outdoor
temperature, which the card draws: no window, mould risk or time is given per day.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, tzinfo
from typing import Any, Final

from .book import Book, RoomDay
from .month_days import (
    COMPARED,
    NOW,
    RANGES,
    SHARE,
    Measure,
    Range,
    day_seconds,
    figure,
    month_of,
)

# VDI 3807 (concept section 15.4): the degree-days of a day.
DEGREE_DAY_ROOM: Final = 20.0
DEGREE_DAY_LIMIT: Final = 15.0
# What a room's windows are told by (Y14). The words of a fixed list the card has texts for.
CONTACT: Final = "contact"
SENSOR: Final = "sensor"  # the room sensor's guess or the thermostat's detection
MIXED: Final = "mixed"
THERMOSTAT: Final = "thermostat"
DIFFERENT_SOURCES: Final = "source"
OTHER_ROOMS: Final = "rooms"  # a total made of other rooms is not compared
HOUR: Final = 3600.0


@dataclass(frozen=True, slots=True)
class Room:
    """A room of the applied configuration."""

    id: str
    name: str
    heated: bool
    temperature: str | None = None  # the statistic of its temperature
    thermostat: bool = False  # ``temperature`` is the thermostat's reading, not a room sensor's
    humidity: str | None = None
    mould: bool = False  # the mould guard watches it
    windows: bool = False  # some source can tell its windows


@dataclass(frozen=True, slots=True)
class Hours:
    """A day's hourly statistics of one sensor."""

    count: int
    total: float  # the sum of the hours' means
    low: float
    high: float

    @property
    def mean(self) -> float:
        return self.total / self.count


def daily(rows: Iterable[Mapping[str, Any]], tz: tzinfo) -> dict[date, Hours]:
    """A sensor's hourly rows (``start`` in seconds, ``mean``, ``min``, ``max``) by local day."""
    found: dict[date, list[tuple[float, float, float]]] = {}
    for row in rows:
        mean = row.get("mean")
        if mean is None:
            continue
        day = datetime.fromtimestamp(float(row["start"]), UTC).astimezone(tz).date()
        low = mean if row.get("min") is None else row["min"]
        high = mean if row.get("max") is None else row["max"]
        found.setdefault(day, []).append((float(mean), float(low), float(high)))
    return {
        day: Hours(
            len(values),
            sum(mean for mean, _low, _high in values),
            min(low for _mean, low, _high in values),
            max(high for _mean, _low, high in values),
        )
        for day, values in found.items()
    }


class _Book:
    """The book read for one answer."""

    def __init__(self, book: Book, tz: tzinfo) -> None:
        self.tz = tz
        self.days = book.days
        #: The first day the book knows; before it, an outage cannot be seen.
        self.began = min(book.days, default=None)
        #: Per room its first day with a line, before which it was not expected.
        self.first: dict[str, str] = {}
        for label in sorted(book.days):
            for room_id in book.days[label]["rooms"]:
                self.first.setdefault(room_id, label)

    def room(self, day: date, room_id: str) -> RoomDay | None:
        line = self.days.get(day.isoformat(), {}).get("rooms", {}).get(room_id)
        return None if line is None else RoomDay.read(line)

    def ran(self, day: date) -> bool:
        """Y9: whether the system ran long enough that day for its statistics to count: by the
        book, where it goes back that far."""
        label = day.isoformat()
        if self.began is None or label < self.began:
            return True
        entry = self.days.get(label)
        return entry is not None and entry["run"] >= SHARE * day_seconds(day, self.tz)

    def known(self, day: date, seconds: int | None) -> bool:
        """Whether ``seconds`` of the day are enough to count it."""
        return seconds is not None and seconds >= SHARE * day_seconds(day, self.tz)


def _counted(
    days: Sequence[date], hours: Mapping[date, Hours], book: _Book
) -> list[tuple[date, Hours]]:
    """The days of a range for a temperature or humidity (Y9)."""
    found = []
    for day in days:
        values = hours.get(day)
        if values is None or not book.ran(day):
            continue
        if values.count >= SHARE * day_seconds(day, book.tz) / HOUR:
            found.append((day, values))
    return found


def _levels(
    spans: Mapping[str, Range],
    hours: Mapping[str, Mapping[date, Hours]],
    book: _Book,
    digits: int = 1,
) -> dict[str, dict[str, Any]] | None:
    """Mean, lowest and highest of one sensor; ``None`` when no range has a day."""
    counted = {key: _counted(spans[key].days(), hours.get(key, {}), book) for key in RANGES}
    if not any(counted.values()):
        return None
    means = {
        key: Measure(sum(h.mean for _d, h in found) / len(found) if found else None, len(found))
        for key, found in counted.items()
    }
    lows = {
        key: Measure(min((h.low for _d, h in found), default=None), len(found))
        for key, found in counted.items()
    }
    highs = {
        key: Measure(max((h.high for _d, h in found), default=None), len(found))
        for key, found in counted.items()
    }
    return {
        "mean": figure(means, spans, amount=False, digits=digits),
        "low": figure(lows, spans, amount=False, compare=False, digits=digits),
        "high": figure(highs, spans, amount=False, compare=False, digits=digits),
    }


def _degree_days(
    spans: Mapping[str, Range], hours: Mapping[str, Mapping[date, Hours]], book: _Book
) -> dict[str, Any]:
    measures = {}
    for key in RANGES:
        found = _counted(spans[key].days(), hours.get(key, {}), book)
        value = sum(DEGREE_DAY_ROOM - h.mean for _d, h in found if h.mean < DEGREE_DAY_LIMIT)
        measures[key] = Measure(value if found else None, len(found))
    return figure(measures, spans, amount=True)


def _heat_days(book: _Book, room_id: str, days: Sequence[date]) -> dict[date, int]:
    """The room's days with enough of its heat call known: seconds calling for heat."""
    found = {}
    for day in days:
        line = book.room(day, room_id)
        if line is not None and line.heat is not None and book.known(day, line.heat_known):
            found[day] = line.heat
    return found


def _total_days(
    book: _Book, rooms: Collection[Room], removed: Collection[str], days: Sequence[date]
) -> tuple[dict[date, int], set[frozenset[str]]]:
    """The days on which every heated room there was is known, their heat demand together, and
    which rooms those days were made of."""
    found = {}
    made_of = set()
    for day in days:
        if day.isoformat() not in book.days:
            continue
        expected = [
            room.id
            for room in rooms
            if room.heated and book.first.get(room.id, "9999") <= day.isoformat()
        ]
        for room_id in removed:
            line = book.room(day, room_id)
            if line is not None and line.heat_known is not None:
                expected.append(room_id)
        known = [_heat_days(book, room_id, [day]).get(day) for room_id in expected]
        if expected and None not in known:
            found[day] = sum(seconds for seconds in known if seconds is not None)
            made_of.add(frozenset(expected))
    return found, made_of


def _hours_figure(
    spans: Mapping[str, Range],
    found: Mapping[str, Mapping[date, int]],
    blocked: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    measures = {
        key: Measure(sum(found[key].values()) / HOUR if found[key] else None, len(found[key]))
        for key in RANGES
    }
    return figure(measures, spans, amount=True, blocked=blocked)


def _heat(
    book: _Book,
    spans: Mapping[str, Range],
    rooms: Sequence[Room],
    names: Mapping[str, str],
    outdoor: Mapping[date, Hours],
) -> dict[str, Any] | None:
    """Hours of heat demand, all rooms and each, and a bar per day of the shown month."""
    configured = {room.id for room in rooms}
    removed = sorted(
        {
            room_id
            for room_id in set(book.first) - configured
            for key in RANGES
            if _heat_days(book, room_id, spans[key].days())
        }
    )
    heated = [*(room.id for room in rooms if room.heated), *removed]
    if not heated:
        return None
    listed = []
    for room_id in heated:
        found = {key: _heat_days(book, room_id, spans[key].days()) for key in RANGES}
        listed.append(
            {"id": room_id, "name": names.get(room_id, room_id), **_hours_figure(spans, found)}
        )
    summed = {key: _total_days(book, rooms, removed, spans[key].days()) for key in RANGES}
    total = {key: days for key, (days, _made_of) in summed.items()}
    # A room added or taken out, within a range or between two, makes the totals not comparable.
    blocked = {key: OTHER_ROOMS for key in COMPARED if len(summed[NOW][1] | summed[key][1]) > 1}
    bars = []
    for day in spans[NOW].days():
        seconds = total[NOW].get(day)
        values = outdoor.get(day)
        shown = values is not None and _counted([day], outdoor, book)
        bars.append(
            {
                "day": day.day,
                "hours": None if seconds is None else round(seconds / HOUR, 1),
                "outdoor": round(values.mean, 1) if values is not None and shown else None,
            }
        )
    return {"total": _hours_figure(spans, total, blocked), "rooms": listed, "days": bars}


def _mould(book: _Book, spans: Mapping[str, Range], room: str) -> dict[str, Any] | None:
    measures = {}
    for key in RANGES:
        lines = [(day, book.room(day, room)) for day in spans[key].days()]
        counted = [
            line for day, line in lines if line is not None and book.known(day, line.mould_known)
        ]
        value = sum(1 for line in counted if line.mould_alarm) if counted else None
        measures[key] = Measure(value, len(counted))
    if all(measure.value is None for measure in measures.values()):
        return None
    return figure(measures, spans, amount=True, compare=False, digits=0)


def _climate(
    book: _Book,
    spans: Mapping[str, Range],
    rooms: Sequence[Room],
    names: Mapping[str, str],
    statistics: Mapping[str, Mapping[str, Mapping[date, Hours]]],
) -> list[dict[str, Any]]:
    """Per room temperature, humidity and the days with a mould risk."""
    configured = {room.id: room for room in rooms}
    found = []
    for room_id in [*configured, *sorted(set(book.first) - set(configured))]:
        room = configured.get(room_id)
        entry: dict[str, Any] = {"id": room_id, "name": names.get(room_id, room_id)}
        for part, statistic in (
            ("temperature", room.temperature if room else None),
            ("humidity", room.humidity if room else None),
        ):
            hours = {key: statistics.get(key, {}).get(statistic or "", {}) for key in RANGES}
            # Humidity is shown in whole percent, so its difference is of those.
            digits = 0 if part == "humidity" else 1
            entry[part] = _levels(spans, hours, book, digits) if statistic else None
        entry["thermostat"] = bool(room and room.thermostat)
        entry["mould"] = _mould(book, spans, room_id)
        # A room's source says nothing until it has a figure; a room with a source and no figure
        # yet is listed, so that the card says "not known" and not nothing.
        if (
            entry["temperature"]
            or entry["humidity"]
            or entry["mould"]
            or (room is not None and (room.temperature or room.humidity or room.mould))
        ):
            found.append(entry)
    return found


@dataclass
class _Windows:
    """One line of the windows: a room, or a group of ``guess_shared``."""

    ids: list[str]
    openings: dict[str, dict[date, int]]
    open: dict[str, dict[date, int]]  # seconds, as told by contacts
    known: dict[str, int]  # seconds the openings were known, per range
    contact: dict[str, int]  # seconds a contact told, per range
    guessed: dict[str, int]  # openings of the sensors, per range

    def source(self, key: str) -> str | None:
        """What the range's figure was told by; ``None`` for a range with nothing known."""
        if not self.openings[key]:
            return None
        if not self.contact[key]:
            return SENSOR
        if self.contact[key] >= SHARE * self.known[key] and not self.guessed[key]:
            return CONTACT
        return MIXED


def _room_windows(book: _Book, spans: Mapping[str, Range], room_id: str) -> _Windows:
    found = _Windows([room_id], {}, {}, {}, {}, {})
    for key in RANGES:
        openings: dict[date, int] = {}
        opened: dict[date, int] = {}
        known = contact = guessed = 0
        for day in spans[key].days():
            line = book.room(day, room_id)
            if line is None:
                continue
            if book.known(day, line.openings_known):
                sensed = (line.guess or 0) + (line.detection or 0)
                openings[day] = (line.contact or 0) + sensed
                known += line.openings_known or 0
                contact += line.contact_known or 0
                guessed += sensed
            if book.known(day, line.contact_known):
                opened[day] = line.contact_open or 0
        found.openings[key], found.open[key] = openings, opened
        found.known[key], found.contact[key], found.guessed[key] = known, contact, guessed
    return found


def _merge(book: _Book, spans: Mapping[str, Range], group: list[_Windows]) -> _Windows:
    """Y14: one line for a group whose windows the guess cannot tell apart. A day counts when
    every room the group had by then is known."""
    merged = _Windows([room for one in group for room in one.ids], {}, {}, {}, {}, {})
    for key in RANGES:
        counted: dict[date, int] = {}
        for day in spans[key].days():
            expected = [
                one for one in group if book.first.get(one.ids[0], "9999") <= day.isoformat()
            ]
            if expected and all(day in one.openings[key] for one in expected):
                counted[day] = sum(one.openings[key][day] for one in expected)
        merged.openings[key], merged.open[key] = counted, {}
        merged.known[key] = sum(one.known[key] for one in group)
        merged.contact[key] = 0
        merged.guessed[key] = sum(one.guessed[key] for one in group)
    return merged


def _windows_figures(line: _Windows, spans: Mapping[str, Range], names: Mapping[str, str]) -> Any:
    source = next((found for key in RANGES if (found := line.source(key)) is not None), None)
    blocked = {
        key: DIFFERENT_SOURCES
        for key in COMPARED
        if line.source(key) is not None
        and line.source(NOW) is not None
        and (line.source(key) != line.source(NOW) or MIXED in (line.source(key), line.source(NOW)))
    }
    openings = {
        key: Measure(
            sum(line.openings[key].values()) if line.openings[key] else None,
            len(line.openings[key]),
        )
        for key in RANGES
    }
    entry: dict[str, Any] = {
        "names": [names.get(room, room) for room in line.ids],
        "source": source,
        "openings": figure(openings, spans, amount=True, blocked=blocked, digits=0),
        "open_hours": None,
    }
    if any(line.contact[key] for key in RANGES):
        opened = {
            key: Measure(
                sum(line.open[key].values()) / HOUR if line.open[key] else None, len(line.open[key])
            )
            for key in RANGES
        }
        entry["open_hours"] = figure(opened, spans, amount=True, blocked=blocked)
    return entry


def _windows(
    book: _Book,
    spans: Mapping[str, Range],
    rooms: Sequence[Room],
    names: Mapping[str, str],
    groups: Sequence[Sequence[str]],
) -> list[Any]:
    """Y14: per room how often, and how long where a contact tells; rooms are never added up."""
    configured = {room.id: room for room in rooms}
    lines: dict[str, _Windows] = {}
    for room_id in [*configured, *sorted(set(book.first) - set(configured))]:
        line = _room_windows(book, spans, room_id)
        room = configured.get(room_id)
        if (room is not None and room.windows) or any(line.openings[key] for key in RANGES):
            lines[room_id] = line
    for group in groups:
        members = [
            lines[room_id]
            for room_id in group
            if room_id in lines
            and all(lines[room_id].source(key) in (None, SENSOR) for key in RANGES)
        ]
        if len(members) > 1:
            merged = _merge(book, spans, members)
            for member in members[1:]:
                del lines[member.ids[0]]
            lines[members[0].ids[0]] = merged
    return [_windows_figures(line, spans, names) for line in lines.values()]


def answer(
    book: Book,
    spans: Mapping[str, Range],
    tz: tzinfo,
    *,
    today: date,
    rooms: Sequence[Room],
    groups: Sequence[Sequence[str]],
    outdoor: str | None,
    statistics: Mapping[str, Mapping[str, Sequence[Mapping[str, Any]]]] | None,
) -> dict[str, Any]:
    """The heating's figures of a month. ``outdoor`` is the outdoor temperature's statistic;
    ``statistics`` the hourly rows of each range by statistic, ``None`` when they could not be
    read, which leaves weather and climate without figures and says so."""
    read = _Book(book, tz)
    hours = {
        key: {statistic: daily(rows, tz) for statistic, rows in found.items()}
        for key, found in (statistics or {}).items()
    }
    names = {**book.names, **{room.id: room.name for room in rooms}}
    outside = {key: hours.get(key, {}).get(outdoor or "", {}) for key in RANGES}
    weather = None
    if outdoor is not None and (levels := _levels(spans, outside, read)) is not None:
        weather = {**levels, "degree_days": _degree_days(spans, outside, read)}
    began = read.began
    return {
        "month": month_of(spans[NOW].first),
        "first": month_of(date.fromisoformat(began) if began else today),
        "ranges": {key: span.as_dict() for key, span in spans.items()},
        "unreadable": statistics is None,
        # Whether a figure may hold days before the book began, where an outage cannot be seen.
        "before_book": any(
            began is None or day.isoformat() < began
            for found in hours.values()
            for days in found.values()
            for day in days
        ),
        "weather": weather,
        "heat": _heat(read, spans, rooms, names, outside[NOW]),
        "climate": _climate(read, spans, rooms, names, hours),
        "windows": _windows(read, spans, rooms, names, groups),
    }
