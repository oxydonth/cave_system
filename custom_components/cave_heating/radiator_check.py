"""The weak radiator check: rules Q1 to Q13 of work package 88 (concept section 5.16).

Pure logic without Home Assistant, as ``preheat.py``: every function takes the time and what was
read as arguments. ``RadiatorFeature`` in ``builtin_features.py`` reads the home, sends what
:meth:`RadiatorCheck.step` returns, and stores the lines in the store of the book of days and the
rest in the state file. It only tells: nothing here sends anything to a thermostat (Q12).

It reads the warm-ups the pre-heat records (:class:`.preheat.Warmup`) and keeps one short line of
each that counts (Q2). A warm-up is judged, once, against the room's earlier like ones (Q3, Q4);
a room is ``slow`` when 4 of its last 5 judged warm-ups were (Q5), unless that day was the
building's (Q6). Everything a room shows is worked out again from the lines, so that a restart
loses and repeats nothing.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, tzinfo
from enum import StrEnum
from typing import Any, Final

from .language import Joined, Num
from .mould import ROOM_PAGE
from .preheat import (
    FIRST_RISE,
    NO_HEAT_LATE,
    STEP,
    WARMUP_MAX,
    Preheat,
    Result,
    RoomPreheat,
    Warmup,
    _scaled_deviation,
    minute_of_day,
    overlaps,
    rel,
)
from .texts import say
from .window_reminder import Button, Message

SLOWER_DEFAULT: Final = 1.6
SLOWER_RANGE: Final = (1.3, 3.0)
FIGURE_RISE: Final = 1.0  # Q1: the rise in K the figure is the time to
FIGURE_STEP: Final = round(FIGURE_RISE / STEP)
MIN_BELOW: Final = 1.5  # Q2: a warm-up starts at least this far below comfort
BEFORE: Final = timedelta(minutes=30)  # an open window this long before spoils it
NOTED_WITHIN: Final = timedelta(minutes=5)  # a note begins within this of the warm-up's start
LIKE_OUTDOOR: Final = 5.0  # Q3
LIKE_COLDER: Final = 1.0
# Q3: an earlier one that began up to 90 minutes earlier in the day, or at most 10 minutes later.
# One that began later had hot water sooner after the boiler's day began, so it is no fair measure;
# 15 minutes, the usual step of a schedule, told healthy homes.
LIKE_EARLIER: Final = 90
LIKE_LATER: Final = 10
LIKE_MIN: Final = 8
SLOW_MARGIN: Final = 15  # Q4: and at least this many minutes more
STUCK_RISE: Final = 0.5
JUDGED_FIVE: Final = 5
SLOW_OF_FIVE: Final = 4
FIVE_DAYS: Final = 21
OK_AGAIN: Final = 3
SCATTER_LIMIT: Final = 0.5
TELL_AGAIN: Final = timedelta(days=28)
AGAIN_RECENT: Final = timedelta(days=7)
BUILDING_WINDOW: Final = 7
BUILDING_DAYS: Final = 3
NOHEAT_AFTER: Final = timedelta(hours=2)
NOHEAT_HEARD: Final = timedelta(hours=1)
NOHEAT_RECENT: Final = timedelta(hours=4)
NOHEAT_EARLIER: Final = 5
NOHEAT_NEAR: Final = 60  # minutes of the time of day
KEEP: Final = timedelta(days=730)
# Beside the two years: two years of 15 rooms add at most 600 KB to the store.
MAX_LINES: Final = 700
HINT_EARLIER: Final = 8
HINT_APART: Final = 0.5  # K: the thermostat's rise above the room's, where they show the two
HINT_SLOW: Final = 3
TELL_FROM: Final = 8
NOHEAT_FROM: Final = 7
TELL_UNTIL: Final = 21
EPSILON: Final = 1e-6

BUILDING_KEY: Final = "radiator_building"
NOHEAT_KEY: Final = "radiator_no_heat"


def room_key(room_id: str) -> str:
    """The id of the room's notification below ``cave_heating_``. A room named like one of the
    two messages of the home gets a second underscore, which no room id can hold."""
    key = f"radiator_{room_id}"
    return f"radiator__{room_id}" if key in (BUILDING_KEY, NOHEAT_KEY) else key


class State(StrEnum):
    """The state of ``sensor.cave_<room>_radiator``."""

    LEARNING = "learning"
    OK = "ok"
    SLOW = "slow"
    UNCLEAR = "unclear"


class Hint(StrEnum):
    """What the thermostat's own reading tells of a slow room (Q11)."""

    COVERED = "covered"
    COLD = "cold"


@dataclass(frozen=True, slots=True)
class RadiatorConfig:
    """The ``radiator_check:`` block of ``heating.yaml``."""

    slower: float = SLOWER_DEFAULT
    recipients: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Reading:
    """What a room shows now."""

    window_open: bool = False
    temperature: float | None = None
    thermostat: float | None = None  # the mean of the thermostats' own readings
    heard: datetime | None = None  # when the room sensor was last heard from


@dataclass(frozen=True, slots=True)
class Line:
    """One warm-up as it is kept: ``start`` (epoch seconds, its key), the basis, the temperature
    it started at, the mean outdoor temperature, the figure in minutes (Q1), whether it is an "at
    least", the room's rise in the first hour, the thermostats' own, the verdict (``s`` slow,
    ``n`` not; capital: the like ones scattered), how many times the median it took and the
    number of the comparison, and whether the full target was sent."""

    start: int
    basis: str
    t0: float
    outdoor: float | None
    minutes: int
    censored: bool
    rise: float
    thermostat: float | None = None
    verdict: str = ""
    factor: float | None = None
    number: int = 0
    full: bool = False  # the full target was sent in it (section 5.13)

    def pack(self) -> str:
        """As stored: tenths as whole numbers, an unknown value empty."""

        def tenths(value: float | None) -> str:
            return "" if value is None else str(round(value * 10))

        values = (
            str(self.start),
            self.basis,
            tenths(self.t0),
            tenths(self.outdoor),
            str(self.minutes),
            "1" if self.censored else "0",
            tenths(self.rise),
            tenths(self.thermostat),
            self.verdict,
            tenths(self.factor),
            str(self.number),
        )
        return ",".join((*values, "1") if self.full else values)

    @classmethod
    def unpack(cls, text: object) -> Line:
        """A line as written. Raises ``ValueError`` for what cannot be read."""
        if not isinstance(text, str):
            raise ValueError("a warm-up is not a line")
        parts = text.split(",")
        if len(parts) < 11:
            raise ValueError("a warm-up has too few values")

        def tenths(value: str) -> float | None:
            if value == "":
                return None
            number = int(value)
            if abs(number) > 100_000:
                raise ValueError("a warm-up has a value out of range")
            return number / 10

        start, minutes, number = int(parts[0]), int(parts[4]), int(parts[10])
        t0, rise = tenths(parts[2]), tenths(parts[6])
        if (
            not 0 < start < 32_000_000_000
            or not 0 <= minutes <= 100_000
            or number < 0
            or parts[1] not in ("r", "t")
            or parts[8] not in ("", "s", "n", "S", "N")
            or t0 is None
            or rise is None
        ):
            raise ValueError("a warm-up cannot be read")
        return cls(
            start,
            parts[1],
            t0,
            tenths(parts[3]),
            minutes,
            parts[5] == "1",
            rise,
            tenths(parts[7]),
            parts[8],
            tenths(parts[9]),
            number,
            len(parts) > 11 and parts[11] == "1",
        )

    @property
    def slow(self) -> bool:
        return self.verdict in ("s", "S")


@dataclass(slots=True)
class Note:
    """What the check saw of a warm-up, until its line is written."""

    window: bool = False
    night: bool = False
    thermostat_at: float | None = None  # its reading at the start
    thermostat: float | None = None  # the most it rose by in the first hour
    seen: datetime | None = None  # the last moment the warm-up was still recorded
    broken: bool = False  # a restart or a pause: what was recorded after ``seen`` is late


@dataclass(slots=True)
class RoomCheck:
    """What a room keeps in the book's store."""

    identity: tuple[str, ...] = ()
    number: int = 0
    since: datetime | None = None  # warm-ups that began before it are of no comparison
    lines: dict[int, Line] = field(default_factory=dict)

    def current(self) -> list[Line]:
        """The lines of the current comparison, oldest first."""
        return sorted(
            (line for line in self.lines.values() if line.number == self.number),
            key=lambda line: line.start,
        )


@dataclass(frozen=True, slots=True)
class View:
    """What a room's sensor shows."""

    state: State = State.LEARNING
    factor: float | None = None
    judged: int = 0
    compared_with: int = 0
    since: str | None = None
    hint: Hint | None = None
    slow_of: int = 0  # of the last judged
    five: tuple[Line, ...] = ()
    at_least: bool = False  # a slow one is "at least": so is the factor


@dataclass(slots=True)
class _Replay:
    """A room's judged warm-ups worked through in order (Q5)."""

    judged: list[Line] = field(default_factory=list)
    slow_since: str | None = None
    excluded: set[int] = field(default_factory=set)


@dataclass(slots=True)
class NoHeatNotice:
    """Q7's message: the day it was sent, the rooms it names with the temperature their warm-up
    started at, and whether it is still up."""

    day: str
    rooms: dict[str, float] = field(default_factory=dict)
    starts: dict[str, int] = field(default_factory=dict)
    active: bool = True


def _key(moment: datetime) -> int:
    return int(moment.timestamp())


class RadiatorCheck:
    """The check of every room the pre-heat records."""

    def __init__(self, config: RadiatorConfig, zone: tzinfo) -> None:
        self.config = config
        self.zone = zone
        self.rooms: dict[str, RoomCheck] = {}
        self.notes: dict[str, dict[int, Note]] = {}
        self.skipped: dict[str, set[int]] = {}
        self.open_at: dict[str, datetime] = {}
        self.was_open: dict[str, bool] = {}
        self.told: dict[str, tuple[datetime, bool]] = {}
        self.told_at: dict[str, datetime] = {}  # the last message about a room, also once ok
        self.building_on = False
        self.building_at: datetime | None = None
        self.no_heat: NoHeatNotice | None = None
        self.changed = False  # the lines changed: the book's store is to be written
        self._cache: tuple[tuple[int, str], dict[str, View]] | None = None
        self._revision = 0
        self._building: tuple[int, dict[str, set[str]]] = (-1, {})
        self._dates: dict[int, str] = {}

    # --- Days --------------------------------------------------------------------------------

    def _local(self, start: int) -> datetime:
        return datetime.fromtimestamp(start, self.zone)

    def _day(self, start: int) -> str:
        if (day := self._dates.get(start)) is None:
            day = self._dates[start] = self._local(start).date().isoformat()
        return day

    def _today(self, now: datetime) -> str:
        return now.astimezone(self.zone).date().isoformat()

    def _days_before(self, day: str, days: int) -> str:
        return (datetime.fromisoformat(day) - timedelta(days=days)).date().isoformat()

    # --- Storage -----------------------------------------------------------------------------

    def load(self, room_id: str, data: object) -> None:
        """A room of the book's store. Raises ``ValueError`` for what cannot be read."""
        if not isinstance(data, Mapping):
            raise ValueError("a room's warm-ups are not a mapping")
        identity, lines = data.get("identity"), data.get("lines")
        number, since = data.get("number"), data.get("since")
        if not isinstance(identity, list) or not isinstance(lines, list):
            raise ValueError("a room without its identity and lines")
        if type(number) is not int or number < 0:
            raise ValueError("a comparison without its number")
        kept = [Line.unpack(item) for item in lines[-MAX_LINES:]]
        self.rooms[room_id] = RoomCheck(
            tuple(str(item) for item in identity),
            number,
            _moment(since),
            {line.start: line for line in kept},
        )
        self._revision += 1

    def book_data(self) -> dict[str, Any]:
        """For the book's store."""
        return {
            room_id: {
                "identity": list(room.identity),
                "number": room.number,
                "since": room.since.isoformat() if room.since else None,
                "lines": [room.lines[start].pack() for start in sorted(room.lines)],
            }
            for room_id, room in self.rooms.items()
        }

    def to_dict(self) -> dict[str, Any]:
        """For the state file."""
        return {
            "notes": {
                room_id: {
                    str(start): {
                        "window": note.window,
                        "night": note.night,
                        "thermostat_at": note.thermostat_at,
                        "thermostat": note.thermostat,
                        "seen": note.seen.isoformat() if note.seen else None,
                        "broken": note.broken,
                    }
                    for start, note in notes.items()
                }
                for room_id, notes in self.notes.items()
                if notes
            },
            "skipped": {room_id: sorted(starts) for room_id, starts in self.skipped.items()},
            "windows": {
                room_id: [moment.isoformat(), self.was_open.get(room_id, False)]
                for room_id, moment in self.open_at.items()
            },
            "told": {
                room_id: [moment.isoformat(), again]
                for room_id, (moment, again) in self.told.items()
            },
            "told_at": {room_id: moment.isoformat() for room_id, moment in self.told_at.items()},
            "building": [
                self.building_on,
                self.building_at.isoformat() if self.building_at else None,
            ],
            "no_heat": None
            if self.no_heat is None
            else {
                "day": self.no_heat.day,
                "rooms": self.no_heat.rooms,
                "starts": self.no_heat.starts,
                "active": self.no_heat.active,
            },
        }

    def restore(self, data: Mapping[str, Any]) -> None:
        """The state file's part, after a restart: a warm-up's note is broken from then on."""
        for room_id, notes in (data.get("notes") or {}).items():
            for start, raw in notes.items():
                self.notes.setdefault(room_id, {})[int(start)] = Note(
                    raw["window"] is True,
                    raw["night"] is True,
                    _number(raw["thermostat_at"]),
                    _number(raw["thermostat"]),
                    _moment(raw["seen"]),
                    True,
                )
        for room_id, starts in (data.get("skipped") or {}).items():
            self.skipped[room_id] = {int(start) for start in starts}
        for room_id, (moment, was_open) in (data.get("windows") or {}).items():
            if (parsed := _moment(moment)) is not None:
                self.open_at[room_id] = parsed
                self.was_open[room_id] = was_open is True
        for room_id, (moment, again) in (data.get("told") or {}).items():
            if (parsed := _moment(moment)) is not None:
                self.told[room_id] = (parsed, again is True)
        for room_id, moment in (data.get("told_at") or {}).items():
            if (parsed := _moment(moment)) is not None:
                self.told_at[room_id] = parsed
        on, at = data.get("building") or (False, None)
        self.building_on, self.building_at = on is True, _moment(at)
        notice = data.get("no_heat")
        if notice:
            self.no_heat = NoHeatNotice(
                str(notice["day"]),
                {str(key): float(value) for key, value in notice["rooms"].items()},
                {str(key): int(value) for key, value in notice["starts"].items()},
                notice["active"] is True,
            )

    # --- A new start (Q13) -------------------------------------------------------------------

    def reset(self, room_id: str, now: datetime) -> list[Message]:
        """The comparison begins anew; the old lines stay and are not used."""
        room = self.rooms.get(room_id)
        if room is None:
            return []
        room.number += 1
        room.since = now
        self.notes.pop(room_id, None)
        self.skipped.pop(room_id, None)
        self.told_at.pop(room_id, None)
        self.changed = True
        self._revision += 1
        return self._forget(room_id)

    def prune(self, keep: Collection[str]) -> list[Message]:
        """Forget the rooms that are no longer in the file."""
        messages: list[Message] = []
        for room_id in [room_id for room_id in self.rooms if room_id not in keep]:
            messages += self._forget(room_id)
            del self.rooms[room_id]
            for part in (self.notes, self.skipped, self.open_at, self.was_open, self.told_at):
                part.pop(room_id, None)
            self.changed = True
            self._revision += 1
        return messages

    def _forget(self, room_id: str) -> list[Message]:
        if self.told.pop(room_id, None) is None:
            return []
        return [_removal(room_key(room_id))]

    def close(self) -> list[Message]:
        """The check is no longer configured: what it showed is removed."""
        messages = [_removal(room_key(room_id)) for room_id in self.told]
        if self.building_on:
            messages.append(_removal(BUILDING_KEY))
        if self.no_heat is not None and self.no_heat.active:
            messages.append(_removal(NOHEAT_KEY))
        self.told = {}
        return messages

    def pause(self) -> None:
        """The clock was changed (concept 5.8, I8): what is recorded from now may be late."""
        for notes in self.notes.values():
            for note in notes.values():
                note.broken = True

    # --- One evaluation ----------------------------------------------------------------------

    def step(
        self, now: datetime, preheat: Preheat, readings: Mapping[str, Reading]
    ) -> list[Message]:
        """Note what the rooms show, write the lines of the warm-ups that are done, judge them,
        and return what there is to tell."""
        messages: list[Message] = []
        for room_id, recorded in preheat.rooms.items():
            messages += self._sync(room_id, recorded, now)
            self._note(room_id, recorded, preheat, now, readings.get(room_id, Reading()))
        self._take(now, preheat)
        messages += self._tell(now, preheat)
        messages += self._tell_building(now, preheat)
        messages += self._no_heat(now, preheat, readings)
        return messages

    def _sync(self, room_id: str, recorded: RoomPreheat, now: datetime) -> list[Message]:
        identity = recorded.setup.identity
        room = self.rooms.get(room_id)
        if room is None:
            self.rooms[room_id] = RoomCheck(identity)
            return []
        if room.identity == identity:
            return []
        messages = self.reset(room_id, now)
        room.identity = identity
        return messages

    def _in_night(self, preheat: Preheat, warmup: Warmup, end: datetime) -> bool:
        home = preheat.home_time()
        if home is None:
            return False
        begun = minute_of_day(warmup.start, self.zone)
        length = max((end - warmup.start).total_seconds() / 60, 0.0)
        return overlaps(begun, (begun + length) % (24 * 60), home[0], home[1])

    def _note(
        self,
        room_id: str,
        recorded: RoomPreheat,
        preheat: Preheat,
        now: datetime,
        reading: Reading,
    ) -> None:
        was = self.was_open.get(room_id, False)
        if reading.window_open or was:
            self.open_at[room_id] = now
        self.was_open[room_id] = reading.window_open
        notes = self.notes.setdefault(room_id, {})
        live = [recorded.running] if recorded.running is not None else []
        live += [w for w in recorded.warmups[-1:] if w.tracking and w is not recorded.running]
        for warmup in live:
            key = _key(warmup.start)
            note = notes.get(key)
            if note is None:
                if warmup is not recorded.running or now - warmup.start > NOTED_WITHIN:
                    continue  # it began before the check saw it: it is never judged
                opened = self.open_at.get(room_id)
                note = notes[key] = Note(
                    window=opened is not None and opened >= warmup.start - BEFORE,
                    thermostat_at=reading.thermostat,
                )
            if reading.window_open:
                note.window = True
            if self._in_night(preheat, warmup, now):
                note.night = True
            if (
                now - warmup.start <= timedelta(hours=1)
                and reading.thermostat is not None
                and note.thermostat_at is not None
            ):
                rise = reading.thermostat - note.thermostat_at
                if note.thermostat is None or rise > note.thermostat:
                    note.thermostat = rise
            if not note.broken:
                note.seen = now

    # --- The lines (Q1, Q2) ------------------------------------------------------------------

    def _take(self, now: datetime, preheat: Preheat) -> None:
        done: list[tuple[int, str, Warmup]] = []
        for room_id, recorded in preheat.rooms.items():
            room = self.rooms[room_id]
            held = {_key(w.start): w for w in (*recorded.samples, *recorded.warmups)}
            self.skipped[room_id] = self.skipped.get(room_id, set()) & set(held)
            running = None if recorded.running is None else _key(recorded.running.start)
            notes = self.notes.get(room_id, {})
            for key in [key for key in notes if key != running and key not in held]:
                del notes[key]
            for key, warmup in held.items():
                if (
                    key == running
                    or key in room.lines
                    or key in self.skipped[room_id]
                    or warmup.ended is None
                    or warmup.start > now
                    or (room.since is not None and warmup.start < room.since)
                    or (
                        warmup.tracking
                        and recorded.warmups
                        and warmup is recorded.warmups[-1]
                        and now - warmup.start < WARMUP_MAX
                    )
                ):
                    continue
                done.append((key, room_id, warmup))
        for key, room_id, warmup in sorted(done, key=lambda item: (item[0], item[1])):
            note = self.notes.get(room_id, {}).get(key)
            found = self._line(room_id, warmup, note, preheat, now)
            if found == "wait":
                continue
            self.notes.get(room_id, {}).pop(key, None)
            if isinstance(found, Line) and self._add(room_id, found, warmup, note, now):
                continue
            self.skipped[room_id].add(key)

    def _line(
        self,
        room_id: str,
        warmup: Warmup,
        note: Note | None,
        preheat: Preheat,
        now: datetime,
    ) -> Line | str | None:
        """The warm-up's line without a verdict, ``None`` when it does not count (Q2), or
        ``wait`` while another room's warm-up may still show that it counts."""
        ended = warmup.ended
        if ended is None or warmup.confirmed is None:
            return None
        if warmup.comfort - warmup.t0 < MIN_BELOW - EPSILON:
            return None
        if warmup.flags - {Result.REASON}:
            return None
        if note is not None and (note.window or note.night):
            return None
        if note is None and (
            Result.REASON in warmup.flags or self._in_night(preheat, warmup, ended)
        ):
            return None
        if warmup.result == Result.NO_HEAT:
            shown = self._others_in_time(room_id, warmup, preheat)
            if shown is None:
                return "wait"
            if not shown:
                return None
        confirmed = (warmup.confirmed - warmup.start).total_seconds()
        ran = (ended - warmup.start).total_seconds()
        seen = ran
        if note is not None and note.seen is not None:
            seen = max((note.seen - warmup.start).total_seconds(), 0.0)
            if not note.broken:
                seen = max(seen, ran)
        risen = warmup.steps.get(FIGURE_STEP)
        if risen is not None and note is not None and note.broken and risen > max(seen, ran):
            risen = None  # it was recorded after a gap: when it rose is not known
        if risen is None:
            late = note is not None and note.broken
            times = [value for value in warmup.steps.values() if not late or value <= seen]
            length = max([ran, seen, *times])
        else:
            length = risen
        minutes = round((length - confirmed) / 60)
        if minutes <= 0:
            return None
        outdoor = warmup.outdoor()
        room = self.rooms[room_id]
        return Line(
            start=_key(warmup.start),
            basis="r" if warmup.basis.value == "room_sensor" else "t",
            t0=round(warmup.t0, 1),
            outdoor=None if outdoor is None else round(outdoor, 1),
            minutes=minutes,
            censored=risen is None,
            rise=round(
                max((s * STEP for s, at in warmup.steps.items() if at <= 3600), default=0.0), 1
            ),
            thermostat=None
            if note is None or note.thermostat is None or warmup.basis.value != "room_sensor"
            else round(note.thermostat, 1),
            number=room.number,
            full=warmup.full,
        )

    def _others_in_time(self, room_id: str, warmup: Warmup, preheat: Preheat) -> bool | None:
        """Whether another room's warm-up that overlapped this one had its first rise in its
        usual time; ``None`` while one that may still do so runs."""
        ended = warmup.ended or warmup.start
        running = False
        for other_id, other in preheat.rooms.items():
            if other_id == room_id:
                continue
            usual = max(preheat.config.dead_time.total_seconds() / 60, other.usual or 0.0)
            candidates = [*other.warmups, *([other.running] if other.running else [])]
            for candidate in candidates:
                end = candidate.ended or candidate.start + WARMUP_MAX
                if candidate.start >= ended or end <= warmup.start:
                    continue
                rise = candidate.first_rise_minutes()
                if rise is not None and rise <= usual + NO_HEAT_LATE:
                    return True
                if rise is None and candidate is other.running:
                    running = True
        return None if running else False

    def _add(
        self,
        room_id: str,
        line: Line,
        warmup: Warmup,
        note: Note | None,
        now: datetime,
    ) -> bool:
        """Judge the line and keep it. ``False``: a warm-up that counts only as slow and is not."""
        room = self.rooms[room_id]
        if note is not None:
            line = self._judged(room, line, warmup)
        if Result.REASON in warmup.flags and not line.slow:
            return False
        room.lines[line.start] = line
        oldest = _key(now - KEEP)
        for start in [start for start in room.lines if start < oldest]:
            del room.lines[start]
        for start in sorted(room.lines)[:-MAX_LINES]:
            del room.lines[start]
        self.changed = True
        self._revision += 1
        return True

    # --- Judging (Q3 to Q6) ------------------------------------------------------------------

    def building_days(self, before: str) -> set[str]:
        """Q6: the days before ``before`` on which more than half of the rooms judged, and at
        least two, were slow. The lines of every comparison count: a room that begins anew does
        not hand the building's days of the past to the others."""
        if self._building[0] != self._revision:
            self._building = (self._revision, {})
        if (found := self._building[1].get(before)) is None:
            found = self._building[1][before] = self._building_days(before)
        return found

    def _building_days(self, before: str) -> set[str]:
        judged: dict[str, set[str]] = {}
        slow: dict[str, set[str]] = {}
        for room_id, room in self.rooms.items():
            for line in room.lines.values():
                day = self._day(line.start)
                if line.verdict and day < before:
                    judged.setdefault(day, set()).add(room_id)
                    if line.slow:
                        slow.setdefault(day, set()).add(room_id)
        return {
            day
            for day, rooms in slow.items()
            if len(rooms) >= 2 and 2 * len(rooms) > len(judged[day])
        }

    def _replay(self, lines: Sequence[Line], building: set[str], before: str) -> _Replay:
        replay = _Replay()
        first = 0  # where the slow period began
        streak = 0
        periods: list[tuple[int, int]] = []
        for line in lines:
            day = self._day(line.start)
            if not line.verdict or day >= before or day in building:
                continue
            replay.judged.append(line)
            clear = line.verdict in ("s", "n")
            if replay.slow_since is None:
                five = replay.judged[-JUDGED_FIVE:]
                if (
                    clear
                    and len(five) == JUDGED_FIVE
                    and sum(item.slow for item in five) >= SLOW_OF_FIVE
                    and self._day(five[0].start) >= self._days_before(day, FIVE_DAYS)
                ):
                    replay.slow_since, first, streak = day, five[0].start, 0
            elif clear:
                streak = 0 if line.slow else streak + 1
                if streak >= OK_AGAIN:
                    periods.append((first, line.start))
                    replay.slow_since = None
        if replay.slow_since is not None:
            periods.append((first, 2**62))
        replay.excluded = {
            line.start for line in lines if any(a <= line.start <= b for a, b in periods)
        }
        return replay

    def _like(self, lines: Sequence[Line], line: Line, building: set[str]) -> list[Line]:
        """Q3: of ``lines``, those like ``line``."""
        if line.outdoor is None:
            return []
        minute = minute_of_day(self._local(line.start), self.zone)
        return [
            other
            for other in lines
            if other.basis == line.basis
            and other.full == line.full
            and other.outdoor is not None
            and abs(other.outdoor - line.outdoor) <= LIKE_OUTDOOR + EPSILON
            and other.t0 >= line.t0 - LIKE_COLDER - EPSILON
            and -LIKE_EARLIER
            <= rel(minute_of_day(self._local(other.start), self.zone), minute)
            <= LIKE_LATER
            and self._day(other.start) not in building
        ]

    def _comparison(self, room: RoomCheck, line: Line) -> tuple[list[Line], list[int]]:
        """The earlier lines of the room and the figures of those like ``line``."""
        day = self._day(line.start)
        building = self.building_days(day)
        earlier = [item for item in room.current() if item.start < line.start]
        replay = self._replay(earlier, building, _next(day))
        left = replay.excluded | {item.start for item in replay.judged[-JUDGED_FIVE:]}
        like = self._like([item for item in earlier if item.start not in left], line, building)
        exact = [item.minutes for item in like if not item.censored]
        values = list(exact)
        if exact:
            # An "at least" says something only where it is already above the middle: below it,
            # it would make the others look slow.
            middle = statistics.median(exact)
            values += [item.minutes for item in like if item.censored and item.minutes >= middle]
        return earlier, values

    def _judged(self, room: RoomCheck, line: Line, warmup: Warmup) -> Line:
        if line.outdoor is None:
            return line
        earlier, values = self._comparison(room, line)
        ran = (warmup.ended or warmup.start) - warmup.start
        rose = max(warmup.steps, default=0) * STEP
        stuck = line.censored and ran >= WARMUP_MAX and rose < STUCK_RISE - EPSILON
        enough = len(values) >= LIKE_MIN
        scattered = enough and _scatter(values) > SCATTER_LIMIT
        median = statistics.median(values) if enough else None
        factor = None if median is None or median <= 0 else line.minutes / median
        verdict = ""
        if median is not None and factor is not None:
            slow = (
                line.minutes >= self.config.slower * median - EPSILON
                and line.minutes - median >= SLOW_MARGIN
            )
            verdict = "s" if slow else "" if line.censored else "n"
        if stuck and len(earlier) >= LIKE_MIN:
            verdict = "s"
        if scattered:
            verdict = verdict.upper()
        return replace(line, verdict=verdict, factor=factor if verdict else None)

    def view(self, room_id: str, now: datetime) -> View:
        """What the room's sensor shows."""
        key = (self._revision, self._today(now))
        if self._cache is None or self._cache[0] != key:
            building = self.building_days(key[1])
            self._cache = (
                key,
                {
                    room_id: self._view(room, building, key[1])
                    for room_id, room in self.rooms.items()
                },
            )
        return self._cache[1].get(room_id, View())

    def _view(self, room: RoomCheck, building: set[str], today: str) -> View:
        lines = room.current()
        replay = self._replay(lines, building, today)
        five = tuple(replay.judged[-JUDGED_FIVE:])
        compared, unclear = 0, False
        newest = next((item for item in reversed(lines) if item.outdoor is not None), None)
        if newest is not None:
            _earlier, values = self._comparison(room, newest)
            compared = len(values)
            unclear = compared >= LIKE_MIN and _scatter(values) > SCATTER_LIMIT
        if replay.slow_since is not None:
            state = State.SLOW
        elif unclear:
            state = State.UNCLEAR
        elif len(replay.judged) < JUDGED_FIVE:
            state = State.LEARNING
        else:
            state = State.OK
        factors = [
            item.factor
            for item in five
            if item.factor is not None and (state is not State.SLOW or item.slow)
        ]
        return View(
            state=state,
            factor=round(statistics.median(factors), 1) if factors else None,
            judged=len(replay.judged),
            compared_with=compared,
            since=replay.slow_since,
            hint=self._hint(lines, replay, five, building) if state is State.SLOW else None,
            slow_of=sum(item.slow for item in five),
            at_least=any(item.censored for item in five if item.slow and item.factor is not None),
            five=five,
        )

    def _hint(
        self, lines: Sequence[Line], replay: _Replay, five: Sequence[Line], building: set[str]
    ) -> Hint | None:
        """Q11: whether the radiator got warm while the room did not."""
        left = replay.excluded | {item.start for item in five}
        earlier = [
            (item.thermostat, item.rise)
            for item in lines
            if item.start not in left
            and item.thermostat is not None
            and self._day(item.start) not in building
        ]
        slow = [item.thermostat for item in five if item.slow and item.thermostat is not None]
        if len(earlier) < HINT_EARLIER or len(slow) < HINT_SLOW:
            return None
        if statistics.median(own - room for own, room in earlier) < HINT_APART - EPSILON:
            return None  # the two readings do not differ here (a corrected thermostat)
        before, now = statistics.median(own for own, _room in earlier), statistics.median(slow)
        if now >= 0.8 * before - EPSILON:
            return Hint.COVERED
        if now <= 0.5 * before + EPSILON:
            return Hint.COLD
        return None

    def quiet(self, room_id: str, now: datetime) -> bool:
        """Q9: whether the pre-heat's "doubtful" waits: the room is ``slow``, and its own message
        was sent or is about to be. While that message is held back, the pre-heat says its own."""
        view = self.view(room_id, now)
        return view.state is State.SLOW and (
            room_id in self.told or not self._held(room_id, view, now)
        )

    def _held(self, room_id: str, view: View, now: datetime) -> bool:
        """Whether the message about a ``slow`` room has to wait: for 28 days after the building's
        (Q6), unless the room hardly ever warms, and for four weeks after its own last one when it
        was ``ok`` in between (Q9)."""
        dead = sum(item.slow and item.censored for item in view.five) >= SLOW_OF_FIVE
        if self._building_told(now) and not dead:
            return True
        last = None if room_id in self.told else self.told_at.get(room_id)
        return last is not None and now - last < TELL_AGAIN

    # --- Telling (Q7 to Q10) -----------------------------------------------------------------

    def _hours(self, now: datetime, first: int = TELL_FROM) -> bool:
        return first <= now.astimezone(self.zone).hour < TELL_UNTIL

    def _alone(self, room_id: str, five: Sequence[Line], preheat: Preheat) -> bool:
        """Q8: whether nothing tells the room apart from the building."""
        if len(preheat.rooms) < 2:
            return True
        days = {self._day(item.start) for item in five if item.slow}
        return not any(
            line.verdict and self._day(line.start) in days
            for other_id, other in self.rooms.items()
            if other_id != room_id and other_id in preheat.rooms
            for line in other.current()
        )

    def _tell(self, now: datetime, preheat: Preheat) -> list[Message]:
        messages: list[Message] = []
        for room_id in [room_id for room_id in self.told if room_id not in preheat.rooms]:
            messages += self._forget(room_id)
        for room_id, recorded in preheat.rooms.items():
            view = self.view(room_id, now)
            if view.state is not State.SLOW:
                messages += self._forget(room_id)
                continue
            if not self._hours(now) or self._held(room_id, view, now):
                continue
            told = self.told.get(room_id)
            if told is not None:
                at, again = told
                recent = self._today(now - AGAIN_RECENT)
                if (
                    again
                    or now - at < TELL_AGAIN
                    or not any(
                        line.slow and recent <= self._day(line.start) < self._today(now)
                        for line in self.rooms[room_id].current()
                    )
                ):
                    continue
            self.told[room_id] = (now, told is not None)
            self.told_at[room_id] = now
            messages.append(self._slow_message(room_id, recorded.setup.name, view, preheat))
        return messages

    def _building_told(self, now: datetime) -> bool:
        """Whether the building's message was sent in the last 28 days (Q6)."""
        return self.building_at is not None and now - self.building_at < TELL_AGAIN

    def _slow_message(self, room_id: str, name: str, view: View, preheat: Preheat) -> Message:
        if view.factor is None:
            figure = say("radiator_stuck", name=name, count=view.slow_of, of=len(view.five))
        else:
            figure = say(
                "radiator_slow_least" if view.at_least else "radiator_slow",
                name=name,
                factor=Num(view.factor, ".1f"),
                count=view.slow_of,
                of=len(view.five),
            )
        alone = self._alone(room_id, view.five, preheat)
        parts: list[object] = [figure, say("radiator_feel")]
        if view.hint is not None:
            parts.append(say(f"radiator_{view.hint.value}"))
        if alone:
            parts.append(say("radiator_or_building"))
        return Message(
            room_key(room_id),
            say("radiator_title"),
            say("radiator_message", text=Joined(parts, " ")),
            buttons=(Button("URI", say("open_room"), uri=ROOM_PAGE.format(room_id=room_id)),),
        )

    def _tell_building(self, now: datetime, preheat: Preheat) -> list[Message]:
        today = self._today(now)
        first = self._days_before(today, BUILDING_WINDOW)
        count = sum(day >= first for day in self.building_days(today))
        if self.building_on:
            judged = {
                day
                for room in self.rooms.values()
                for line in room.lines.values()
                if line.verdict and first <= (day := self._day(line.start)) < today
            }
            # Recovered: days enough were judged, and none of them was the building's.
            if count or len(judged) < BUILDING_DAYS:
                return []
            self.building_on = False
            return [_removal(BUILDING_KEY)]
        if count < BUILDING_DAYS or not self._hours(now) or self._building_told(now):
            return []
        self.building_on, self.building_at = True, now
        return [Message(BUILDING_KEY, say("radiator_title"), say("radiator_building"))]

    def _not_risen(self, warmup: Warmup, reading: Reading) -> bool:
        if max(warmup.steps, default=0) * STEP >= FIRST_RISE - EPSILON:
            return False
        return reading.temperature is None or reading.temperature - warmup.t0 < FIRST_RISE - EPSILON

    def _rose_before(self, room_id: str, warmup: Warmup) -> bool:
        """Q7: at least 5 earlier warm-ups at this time of day had risen within an hour."""
        minute = minute_of_day(warmup.start, self.zone)
        return (
            sum(
                line.rise >= FIRST_RISE - EPSILON
                for line in self.rooms[room_id].current()
                if line.start < _key(warmup.start)
                and abs(rel(minute_of_day(self._local(line.start), self.zone), minute))
                <= NOHEAT_NEAR
            )
            >= NOHEAT_EARLIER
        )

    def _no_heat(
        self, now: datetime, preheat: Preheat, readings: Mapping[str, Reading]
    ) -> list[Message]:
        today = self._today(now)
        notice = self.no_heat
        if notice is not None and notice.active:
            return self._no_heat_ends(now, preheat, readings, notice)
        if (notice is not None and notice.day == today) or not self._hours(now, NOHEAT_FROM):
            return []
        named: dict[str, Warmup] = {}
        for room_id, recorded in preheat.rooms.items():
            recent = [*recorded.warmups, *([recorded.running] if recorded.running else [])]
            if any(
                now - w.start <= NOHEAT_RECENT
                and max(w.steps, default=0) * STEP >= FIRST_RISE - EPSILON
                for w in recent
            ):
                return []
            warmup = recorded.running
            if warmup is None or now - warmup.start < NOHEAT_AFTER:
                continue
            reading = readings.get(room_id, Reading())
            note = self.notes.get(room_id, {}).get(_key(warmup.start))
            heard = recorded.setup.basis.value != "room_sensor" or (
                reading.heard is not None and reading.heard >= warmup.start + NOHEAT_HEARD
            )
            if (
                not warmup.flags
                and warmup.confirmed is not None
                and heard
                and note is not None
                and not (note.window or note.night)
                and self._not_risen(warmup, reading)
                and self._rose_before(room_id, warmup)
            ):
                named[room_id] = warmup
        if len(named) < 2:
            return []
        since = min(w.start for w in named.values()).astimezone(self.zone)
        self.no_heat = NoHeatNotice(
            today,
            {room_id: w.t0 for room_id, w in named.items()},
            {room_id: _key(w.start) for room_id, w in named.items()},
        )
        names = Joined([preheat.rooms[room_id].setup.name for room_id in named])
        return [
            Message(
                NOHEAT_KEY,
                say("radiator_title"),
                say("radiator_no_heat", time=f"{since:%H:%M}", rooms=names),
            )
        ]

    def _no_heat_ends(
        self,
        now: datetime,
        preheat: Preheat,
        readings: Mapping[str, Reading],
        notice: NoHeatNotice,
    ) -> list[Message]:
        """A room that rises while the warm-ups run replaces the message; after them it is
        removed once a named room is 0.5 K above its start, or at midnight."""
        running = [
            recorded.running
            for room_id, recorded in preheat.rooms.items()
            if room_id in notice.rooms
            and recorded.running is not None
            and _key(recorded.running.start) == notice.starts[room_id]
        ]
        risen = [
            room_id
            for room_id, t0 in notice.rooms.items()
            if room_id in preheat.rooms
            and (reading := readings.get(room_id)) is not None
            and reading.temperature is not None
            and reading.temperature - t0 >= FIRST_RISE - EPSILON
        ]
        if running and risen:
            notice.active = False
            names = Joined([preheat.rooms[room_id].setup.name for room_id in risen])
            return [
                Message(NOHEAT_KEY, say("radiator_title"), say("radiator_heat_back", rooms=names))
            ]
        if risen or notice.day != self._today(now):
            notice.active = False
            return [_removal(NOHEAT_KEY)]
        return []

    # --- Deadlines ---------------------------------------------------------------------------

    def moments(self, now: datetime, preheat: Preheat) -> Iterable[datetime | None]:
        """When there may be something to do without new input."""
        local = now.astimezone(self.zone)
        for day in (local.date(), local.date() + timedelta(days=1)):
            for hour in (0, NOHEAT_FROM, TELL_FROM):
                yield datetime(day.year, day.month, day.day, hour, 0, 1, tzinfo=self.zone)
        for recorded in preheat.rooms.values():
            if recorded.running is not None:
                yield recorded.running.start + NOHEAT_AFTER


def _next(day: str) -> str:
    return (datetime.fromisoformat(day) + timedelta(days=1)).date().isoformat()


def _scatter(values: Sequence[int]) -> float:
    """P8's measure: the scaled deviation over the median."""
    median = float(statistics.median(values))
    return math.inf if median <= 0 else _scaled_deviation(values, median) / median


def _removal(key: str) -> Message:
    return Message(key, say("radiator_title"), None)


def _moment(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    moment = datetime.fromisoformat(value)
    return moment if moment.tzinfo is not None else None


def _number(value: object) -> float | None:
    return float(value) if isinstance(value, int | float) else None
