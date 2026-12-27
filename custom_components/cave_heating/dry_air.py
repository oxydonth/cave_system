"""The "Dry air" hint: rules DA1 to DA10 of concept section 5.17.

Pure logic without Home Assistant, as ``airing.py``: every function takes the time as an argument,
so the tests drive simulated days, clock changes included. The feature in ``builtin_features.py``
gives it, at each evaluation, each covered room's humidity and what the home says
(:class:`Conditions`); it sends the message it gets back and removes the one it is told to.

* :class:`DryAir` follows each room's days (DA2, DA3, with the summer mode's ``DayClock`` and
  ``DayMeans``), the home's dry spell and the one message (DA6 to DA9).

It only tells: all it returns is one message and its removal (DA10).
"""

from __future__ import annotations

import math
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta, tzinfo
from datetime import time as clock
from typing import Any, Final

from .clock_step import ClockStep
from .language import Joined
from .mould import open_room, percent_text
from .summer import ONE_DAY, Day, DayClock, DayMeans
from .texts import say
from .window_reminder import Message

# DA7: one notification, ``cave_heating_dry_air``.
KEY: Final = "dry_air"
TITLE: Final = say("dry_title")
# DA2: a day is valid when the humidity was fresh for this much of it.
COVERAGE: Final = 0.75
# DA4: outdoor air this warm and warmer rarely makes a room this dry.
COLD_BELOW: Final = 10.0
# DA3: a room stays dry until a day's mean is this far above ``below``.
HYSTERESIS: Final = 3.0
# DA6: the hours a message may go, the rooms it names and the days between two.
EARLIEST: Final = clock(8)
LATEST: Final = clock(21)
NAMED_MOST: Final = 5
BETWEEN: Final = timedelta(days=14)
# DA8: a message stands for at most this long.
STANDS_FOR: Final = timedelta(days=7)
# DA3, DA4: the limits are compared with the tolerance of ``airing.py``.
_TOLERANCE: Final = 1e-9


@dataclass(frozen=True, slots=True)
class DryAirConfig:
    """The ``dry_air:`` block of ``heating.yaml``, with its defaults."""

    below: float = 35.0  # %
    days: int = 3
    recipients: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class RoomSpec:
    """A room that takes part (DA1)."""

    name: str
    heated: bool
    sensor: str


@dataclass(frozen=True, slots=True)
class Reading:
    """A room's humidity now, None while not known, and until when it counts (DA2)."""

    humidity: float | None = None
    until: datetime | None = None


@dataclass(frozen=True, slots=True)
class Conditions:
    """What the home says at an evaluation."""

    home: bool  # somebody is home (A1)
    holiday: bool
    off: bool  # the home mode is ``off``
    outdoor_mean: float | None  # yesterday's, None while not known
    day_from: float | None = None  # the summer hints', where configured
    damp: Collection[str] = ()  # rooms whose level is not ``low``, or not known now (DA5)
    told: Collection[str] = ()  # rooms "Mould risk" or today's "Airing" tells of (DA5, DA8)


@dataclass(frozen=True, slots=True)
class Outcome:
    """The message to send, if any, and the recipients whose copy to remove (None: nothing to
    remove, empty: the helper's phone)."""

    message: Message | None = None
    clear: tuple[str, ...] | None = None


def humidity_of(value: float | None) -> float | None:
    """A reading as it counts: a humidity above 0 and not above 100 %."""
    if value is None or not math.isfinite(value) or not 0 < value <= 100:
        return None
    return value


@dataclass(slots=True)
class _Room:
    spec: RoomSpec
    means: DayMeans
    #: The last ``days`` + 2 dates and their means, None for a day that is not valid.
    days: dict[date, float | None] = field(default_factory=dict)
    dry: bool = False


def _date(value: object) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _moment(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return None
    return moment if moment.tzinfo is not None else None


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        return None
    return float(value)


class DryAir:
    """The hint of every room that takes part; one per controller while the block is
    configured."""

    def __init__(
        self,
        config: DryAirConfig,
        zone: tzinfo,
        rooms: Mapping[str, RoomSpec],
        now: datetime,
    ) -> None:
        self.zone = zone
        self.switch_on = True
        #: Whether this dry spell was told (DA6).
        self.told = False
        #: The day and rooms of the last message sent.
        self.last: tuple[date, tuple[str, ...]] | None = None
        #: Whether that message still stands, since when and to whom it went.
        self.stands = False
        self._sent_at: datetime | None = None
        self._sent_to: tuple[str, ...] = ()
        self.rooms: dict[str, _Room] = {}
        self.configure(config, rooms, now)

    # --- Configuration, restart and reload (DA9) -----------------------------------------------

    def _means(self, now: datetime) -> DayMeans:
        return DayMeans(DayClock(ONE_DAY, self.zone), COVERAGE, now)

    def configure(self, config: DryAirConfig, rooms: Mapping[str, RoomSpec], now: datetime) -> None:
        """Take the configuration in effect. A room that stays with its sensor keeps its days;
        one with another sensor begins anew."""
        self.config = config
        found: dict[str, _Room] = {}
        for room_id, spec in rooms.items():
            room = self.rooms.get(room_id)
            if room is None or room.spec.sensor != spec.sensor:
                room = _Room(spec, self._means(now))
            room.spec = spec
            found[room_id] = room
        self.rooms = found

    def to_dict(self) -> dict[str, Any]:
        """What the state file keeps (DA9)."""
        return {
            "switch": self.switch_on,
            "rooms": {
                room_id: {
                    "sensor": room.spec.sensor,
                    "day": room.means.to_dict(),
                    "days": {day.isoformat(): mean for day, mean in sorted(room.days.items())},
                    "dry": room.dry,
                }
                for room_id, room in self.rooms.items()
            },
            "told": self.told,
            "last": self.shown(),
            "stands": self.stands,
            "sent_at": self._sent_at.isoformat() if self._sent_at else None,
            "sent_to": list(self._sent_to),
        }

    def restore(self, data: object, now: datetime) -> None:
        """Take what the state file kept, for the rooms that still take part with the same
        sensor. Anything that cannot be read is left out, a value at a time. A date ahead of the
        clock counts as today."""
        if not isinstance(data, Mapping):
            return
        if isinstance(data.get("switch"), bool):
            self.switch_on = data["switch"]
        today = self._day(now)
        rooms = data.get("rooms")
        for room_id, raw in (rooms if isinstance(rooms, Mapping) else {}).items():
            room = self.rooms.get(room_id)
            if (
                room is None
                or not isinstance(raw, Mapping)
                or raw.get("sensor") != room.spec.sensor
            ):
                continue
            room.means.restore(raw.get("day"))
            days = raw.get("days")
            for key, value in (days if isinstance(days, Mapping) else {}).items():
                day = _date(key)
                if day is not None and day < today:
                    room.days[day] = _number(value)
            room.dry = raw.get("dry") is True
        self.told = data.get("told") is True
        last = data.get("last")
        if isinstance(last, Mapping) and (day := _date(last.get("date"))) is not None:
            named = last.get("rooms")
            self.last = (
                min(day, today),
                tuple(item for item in named if isinstance(item, str))
                if isinstance(named, list)
                else (),
            )
        self.stands = data.get("stands") is True and self.last is not None
        if self.stands:
            sent_at = _moment(data.get("sent_at"))
            self._sent_at = now if sent_at is None else min(sent_at, now)
            sent_to = data.get("sent_to")
            if isinstance(sent_to, list):
                self._sent_to = tuple(item for item in sent_to if isinstance(item, str))

    def stop(self, now: datetime) -> None:
        """Home Assistant or the controller stops: the running days count up to now, and the
        time until the next start as without a reading (DA2)."""
        for room in self.rooms.values():
            room.means.stop(now)

    # --- The days (DA2, DA3) ---------------------------------------------------------------------

    def _day(self, moment: datetime) -> date:
        return moment.astimezone(self.zone).date()

    def _window(self, today: date) -> list[date]:
        """The last ``days`` + 2 calendar days, newest first."""
        return [today - timedelta(days=back) for back in range(1, self.config.days + 3)]

    def _judge(self, room: _Room, today: date) -> None:
        """DA3, as of ``today``."""
        below = self.config.below
        valid = [
            (day, mean) for day in self._window(today) if (mean := room.days.get(day)) is not None
        ]
        if room.dry:
            room.dry = bool(valid) and valid[0][1] < below + HYSTERESIS - _TOLERANCE
            return
        latest = valid[: self.config.days]
        room.dry = (
            len(latest) == self.config.days
            and latest[0][0] == today - ONE_DAY
            and all(mean < below - _TOLERANCE for _, mean in latest)
        )

    def observe(self, room_id: str, reading: Reading, now: datetime) -> None:
        """A room's humidity at an evaluation, also while it is not known."""
        room = self.rooms[room_id]
        for done in room.means.observe(now, humidity_of(reading.humidity), reading.until):
            if isinstance(done, Day):
                day = date.fromisoformat(done.label)
                room.days[day] = done.mean
                self._judge(room, day + ONE_DAY)
        today = self._day(now)
        self._judge(room, today)
        first = self._window(today)[-1]
        room.days = {day: mean for day, mean in room.days.items() if day >= first}

    def dry(self) -> list[str]:
        """The ids of the rooms that are dry now."""
        return [room_id for room_id, room in self.rooms.items() if room.dry]

    # --- The message (DA4 to DA8) ----------------------------------------------------------------

    def _cold(self, conditions: Conditions) -> bool | None:
        """DA4's outdoor test; None while yesterday's mean is not known."""
        if conditions.outdoor_mean is None:
            return None
        limit = COLD_BELOW
        if conditions.day_from is not None:
            limit = min(limit, conditions.day_from)
        return conditions.outdoor_mean < limit - _TOLERANCE

    def _ended(self, now: datetime, conditions: Conditions) -> bool:
        """DA8: whether the message that stands is to be removed."""
        named = self.last[1] if self.last is not None else ()
        return (
            not self.switch_on
            or self._sent_to != self.config.recipients
            or conditions.off
            or self._cold(conditions) is False
            or (self._sent_at is not None and now >= self._sent_at + STANDS_FOR)
            or any(
                room_id not in self.rooms
                or not self.rooms[room_id].dry
                or room_id in conditions.told
                for room_id in named
            )
        )

    def clock_stepped(self, step: ClockStep) -> None:
        """The clock was set back: a message that stands goes no later, the next one is not held
        back until the day of the last has come again, and every room's day goes on."""
        step.starts(self, "_sent_at")
        if self.last is not None:
            day, rooms = self.last
            self.last = (min(day, self._day(step.now)), rooms)
        for room in self.rooms.values():
            room.means.clock_stepped(step)

    def withdraw(self) -> tuple[str, ...] | None:
        """Let a message that stands go: whose copy to remove, None when none stands."""
        if not self.stands:
            return None
        self.stands = False
        return self._sent_to

    def turn(self, on: bool) -> tuple[str, ...] | None:
        """``switch.cave_dry_air``; turned off, a message that stands goes."""
        self.switch_on = on
        return None if on else self.withdraw()

    def _send(self, now: datetime, conditions: Conditions) -> Message | None:
        """DA6 and DA7: the message of a spell not told yet, when it may go now."""
        today = self._day(now)
        local = now.astimezone(self.zone).time()
        if (
            not self.switch_on
            or self.told
            or not EARLIEST <= local <= LATEST
            or not conditions.home
            or conditions.holiday
            or conditions.off
            or not self._cold(conditions)
            or (self.last is not None and today - self.last[0] < BETWEEN)
        ):
            return None
        held = {*conditions.damp, *conditions.told}
        found: list[tuple[float, str]] = []
        for room_id, room in self.rooms.items():
            mean = room.days.get(today - ONE_DAY)
            if (
                room.dry
                and room_id not in held
                and mean is not None
                and mean < self.config.below - _TOLERANCE
            ):
                found.append((mean, room_id))
        if not found:
            return None
        found.sort(key=lambda item: item[0])  # stable: ties in the order of the file
        named = found[:NAMED_MOST]
        more = len(found) - len(named)
        rooms = Joined(
            [
                say("dry_room", name=self.rooms[room_id].spec.name, humidity=percent_text(mean))
                for mean, room_id in named
            ]
        )
        text = say(
            "dry",
            rooms=rooms,
            more="" if not more else say(f"dry_more_{'one' if more == 1 else 'many'}", more=more),
        )
        first = named[0][1]
        message = Message(
            KEY,
            TITLE,
            text,
            buttons=(open_room(first, heated=self.rooms[first].spec.heated),),
        )
        self.told = True
        self.stands = True
        self.last = (today, tuple(room_id for _, room_id in named))
        self._sent_at = now
        self._sent_to = self.config.recipients
        return message

    def step(
        self, now: datetime, readings: Mapping[str, Reading], conditions: Conditions
    ) -> Outcome:
        """An evaluation: the rooms' days, the spell, the removal and the message."""
        for room_id in self.rooms:
            self.observe(room_id, readings.get(room_id, Reading()), now)
        if not self.dry():
            self.told = False
        clear = self.withdraw() if self.stands and self._ended(now, conditions) else None
        return Outcome(self._send(now, conditions), clear)

    def next_deadline(self, now: datetime) -> datetime | None:
        """When a day ends, when a message may go (08:00) and when one that stands ends."""
        today = self._day(now)
        moments = [room.means.next_boundary() for room in self.rooms.values()]
        if self.switch_on and not self.told and self.dry():
            moments += [
                datetime.combine(day, EARLIEST, tzinfo=self.zone).astimezone(UTC)
                for day in (today, today + ONE_DAY)
            ]
        if self.stands and self._sent_at is not None:
            moments.append(self._sent_at + STANDS_FOR)
        future = [moment for moment in moments if moment > now]
        return min(future) if future else None

    def shown(self) -> dict[str, Any] | None:
        """The switch's attribute ``last``."""
        if self.last is None:
            return None
        return {"date": self.last[0].isoformat(), "rooms": list(self.last[1])}
