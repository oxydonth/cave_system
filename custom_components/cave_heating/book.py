"""The book of days: rules Y1 to Y5 of work package 84 (concept section 5.8).

Pure logic without Home Assistant, as ``insights.py``, which counts the figures: the heat call,
the home's time running, the mould risk and the openings. This module says what counts as one
opening (:class:`Openings`, Y2) and how a completed day is kept for good (:class:`Book`, Y1, Y3
and Y4). ``BookFeature`` in ``builtin_features.py`` reads the home and writes the store.

A day of the book is one line of numbers per room, in the order of :class:`RoomDay`'s fields. A
figure of which nothing is known is an empty field, never a zero.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, fields
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any, Final

from .open_windows import CONTACT, DETECTION, GUESS

if TYPE_CHECKING:
    from .insights import DayFigure

# The figures the insights count for the book only, beside I1's heat call.
OPENINGS: Final = "openings"  # whether the room is open; its tally counts the openings by source
CONTACT_OPEN: Final = "contact_open"  # open, as told by a contact
MOULD_HIGH: Final = "mould_high"  # the mould risk is high; its tally marks M7's condition
# The sources in the order of W13: a closed reading of one overrides those after it.
SOURCES: Final = (CONTACT, GUESS, DETECTION)
ALARM: Final = "alarm"
# Y2: an opening that begins this soon after the last closing continues it.
CONTINUES: Final = timedelta(minutes=5)
# The measures whose values the book's feature sets.
MEASURES: Final = (OPENINGS, CONTACT_OPEN, MOULD_HIGH)


# --- Y2: what an opening is ---------------------------------------------------------------------


@dataclass(slots=True)
class _Room:
    """What is remembered of one room's openings, across a restart."""

    # What each source that decided for the room said last; True: an opening goes on.
    open: dict[str, bool] = field(default_factory=dict)
    closed_at: datetime | None = None  # when the last opening closed
    guessed_at: datetime | None = None  # the last moment a guessed opening of the room went on


class Openings:
    """Every room's openings. A source that is silent keeps what it said last, so a window still
    open after its source was silent, or after Home Assistant stopped, is the same opening. Only a
    lower source's own change from closed to open counts meanwhile."""

    def __init__(self) -> None:
        """Nothing remembered: a window already open when first seen is no change to open."""
        self.rooms: dict[str, _Room] = {}

    def keep(self, rooms: Mapping[str, Collection[str]]) -> None:
        """Forget the rooms that have no source any more, and of each room the sources that it
        no longer has."""
        for room_id in list(self.rooms):
            if room_id not in rooms:
                del self.rooms[room_id]
                continue
            seen = self.rooms[room_id].open
            for source in [source for source in seen if source not in rooms[room_id]]:
                del seen[source]

    def observe(
        self,
        now: datetime,
        readings: Mapping[str, tuple[str, bool] | None],
        shared: Sequence[Sequence[str]],
        hold: timedelta,
    ) -> list[tuple[str, str]]:
        """What each room's deciding source says now (``None``: none can tell); the openings that
        begin with it, as (room, source). ``shared`` are the groups of ``guess_shared`` and
        ``hold`` is ``guess_shared_hold`` (W16a)."""
        # First the guesses that go on, so that a group's order does not matter.
        for room_id, reading in readings.items():
            room = self.rooms.get(room_id)
            if reading is not None and reading[0] == GUESS and room and room.open.get(GUESS):
                room.guessed_at = now
        begun: list[tuple[str, str]] = []
        for room_id, reading in readings.items():
            if reading is None:
                continue
            source, is_open = reading
            room = self.rooms.setdefault(room_id, _Room())
            # This source and those it overrides; a higher one is silent, or it would decide.
            below = SOURCES[SOURCES.index(source) :]
            going_on = any(room.open.get(other) for other in below)
            previous = room.open.get(source)
            if not is_open:
                # What a lower source saw is over, and what it says now has not been heard.
                for lower in below[1:]:
                    room.open.pop(lower, None)
                room.open[source] = False
                if going_on:
                    room.closed_at = now
                continue
            room.open[source] = True
            same_air = False
            if source == GUESS:
                same_air = self._guessed_nearby(room_id, now, shared, hold)
                room.guessed_at = now
            if (
                previous is False
                and not going_on
                and not same_air
                and not _within(room.closed_at, now, CONTINUES)
            ):
                begun.append((room_id, source))
        return begun

    def _guessed_nearby(
        self, room_id: str, now: datetime, shared: Sequence[Sequence[str]], hold: timedelta
    ) -> bool:
        """Whether another room of the room's group has a guessed opening, or had one within the
        hold."""
        for group in shared:
            if room_id not in group:
                continue
            for other_id in group:
                other = self.rooms.get(other_id)
                if other_id != room_id and other and _within(other.guessed_at, now, hold):
                    return True
        return False

    def to_dict(self) -> dict[str, Any]:
        """For the state file."""
        return {
            room_id: {
                "open": dict(room.open),
                "closed_at": room.closed_at.isoformat() if room.closed_at else None,
                "guessed_at": room.guessed_at.isoformat() if room.guessed_at else None,
            }
            for room_id, room in self.rooms.items()
        }

    def restore(self, data: object) -> None:
        """What was stored; what cannot be read of a room is left out."""
        for room_id, raw in data.items() if isinstance(data, Mapping) else ():
            if not isinstance(raw, Mapping) or not isinstance(raw.get("open"), Mapping):
                continue
            self.rooms[str(room_id)] = _Room(
                {
                    source: value
                    for source, value in raw["open"].items()
                    if source in SOURCES and isinstance(value, bool)
                },
                _moment(raw.get("closed_at")),
                _moment(raw.get("guessed_at")),
            )


def _within(moment: datetime | None, now: datetime, span: timedelta) -> bool:
    return moment is not None and timedelta(0) <= now - moment <= span


def _moment(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return None
    return moment if moment.tzinfo is not None else None


# --- Y1 and Y4: a day as it is kept --------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RoomDay:
    """One room's day, times in seconds. ``None``: nothing of the figure is known."""

    heat: int | None = None  # the time it called for heat
    heat_known: int | None = None
    openings_known: int | None = None  # the time the room could tell of its windows
    contact: int | None = None  # the openings by source
    guess: int | None = None
    detection: int | None = None
    contact_open: int | None = None  # the time open, as told by contacts
    contact_known: int | None = None
    mould_high: int | None = None  # the time the mould risk was high
    mould_known: int | None = None
    mould_alarm: int | None = None  # 1: M7's condition held at some moment

    def line(self) -> str:
        """The day's line: the fields in their order, an unknown one empty."""
        values = (getattr(self, item.name) for item in fields(self))
        return ",".join("" if value is None else str(value) for value in values)

    @classmethod
    def read(cls, line: object) -> RoomDay:
        """A line as written. Raises ``ValueError`` for what cannot be read; fields a later
        release may add after these are passed over."""
        if not isinstance(line, str):
            raise ValueError("a room's day is not a line")
        parts = line.split(",")
        count = len(fields(cls))
        if len(parts) < count:
            raise ValueError("a room's day has too few figures")
        values = [None if part == "" else int(part) for part in parts[:count]]
        if any(value is not None and value < 0 for value in values):
            raise ValueError("a room's day has a figure below zero")
        return cls(*values)

    @classmethod
    def of(cls, figures: Mapping[str, DayFigure], *, heat: str) -> RoomDay:
        """A room's day from what the insights counted of it, by measure; ``heat`` is the
        measure of the heat call."""
        values: dict[str, int] = {}
        if (day := figures.get(heat)) is not None and day.known > 0:
            values.update(heat=round(day.on), heat_known=round(day.known))
        if (day := figures.get(OPENINGS)) is not None and (day.known > 0 or day.tally):
            values["openings_known"] = round(day.known)
            values.update({source: day.tally.get(source, 0) for source in SOURCES})
        if (day := figures.get(CONTACT_OPEN)) is not None and day.known > 0:
            values.update(contact_open=round(day.on), contact_known=round(day.known))
        if (day := figures.get(MOULD_HIGH)) is not None and day.known > 0:
            values.update(
                mould_high=round(day.on),
                mould_known=round(day.known),
                mould_alarm=day.tally.get(ALARM, 0),
            )
        return cls(**values)


class Book:
    """Every completed day, once and for good (Y3): ``days`` by the day's local date, each the
    time the system was running (``run``) and a line per room; ``rooms`` their last names."""

    def __init__(self) -> None:
        """An empty book."""
        self.names: dict[str, str] = {}
        self.days: dict[str, dict[str, Any]] = {}

    def lacks(self, running: Iterable[DayFigure]) -> bool:
        """Whether one of these completed days is not in the book, or knows more of its day."""
        return any(
            day.label not in self.days or round(day.known) > self.days[day.label]["run"]
            for day in running
        )

    def add(
        self,
        running: Iterable[DayFigure],
        rooms: Mapping[str, Mapping[str, Sequence[DayFigure]]],
        names: Mapping[str, str],
        *,
        heat: str,
    ) -> list[str]:
        """Add the completed days the book lacks (``lacks``). ``running`` are the home's days,
        whose known time is the time the system was running; ``rooms`` each room's days by
        measure. No day is ever removed, and one changes only where it was lived again with more
        time running, after a clock that was wrong: the labels of those."""
        changed: list[str] = []
        for home in running:
            old = self.days.get(home.label)
            if old is not None and round(home.known) <= old["run"]:
                continue
            if old is not None:
                changed.append(home.label)
            lines: dict[str, str] = dict(old["rooms"]) if old is not None else {}
            for room_id, measures in rooms.items():
                figures = {
                    measure: day
                    for measure, days in measures.items()
                    for day in days
                    if day.label == home.label
                }
                if (line := RoomDay.of(figures, heat=heat)) != RoomDay():
                    lines[room_id] = line.line()
                    self.names[room_id] = names.get(room_id, self.names.get(room_id, room_id))
            self.days[home.label] = {"run": round(home.known), "rooms": lines}
        return changed

    def to_dict(self) -> dict[str, Any]:
        """As stored. Home Assistant writes each line of a room as one line of the file."""
        return {"rooms": dict(self.names), "days": dict(self.days)}

    @staticmethod
    def read_names(data: object) -> dict[str, str]:
        """The rooms' names as stored. Raises ``ValueError`` for what cannot be read."""
        if not isinstance(data, Mapping):
            raise ValueError("the names are not a mapping")
        return {str(key): str(value) for key, value in data.items()}

    @staticmethod
    def read_day(label: str, data: object) -> dict[str, Any]:
        """A day as stored, unchanged. Raises ``ValueError`` for what cannot be read."""
        date.fromisoformat(label)
        if not isinstance(data, Mapping):
            raise ValueError("a day is not a mapping")
        running, lines = data.get("run"), data.get("rooms")
        if type(running) is not int or running < 0 or not isinstance(lines, Mapping):
            raise ValueError("a day without its time running and its rooms")
        for line in lines.values():
            RoomDay.read(line)
        return dict(data)
