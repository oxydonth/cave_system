"""The summer hints: rules E1 to E16 of concept section 5.15.

Pure logic without Home Assistant, as ``airing.py``: every function takes the time as an argument,
so the tests drive simulated time, clock changes included. The feature in ``builtin_features.py``
gives it, at each evaluation, the readings of the moment (:class:`Inputs`), and sends and removes
the messages it gets back.

* :class:`SummerHints` follows the two hints (E1 to E7, E11 to E15) and each marked room's damp
  state and messages (E8 to E10), and what a restart and a reload keep (E14).
* :func:`judge_damp` is whether airing a room would bring damp in (E8, E9).

It only tells: all it returns is messages (E15).
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta, tzinfo
from datetime import time as clock
from typing import Any, Final

from .airing import outdoor_dew_point
from .language import Joined, Said
from .mould import TEMPERATURE_RANGE, celsius_text, dew_point, open_room
from .open_windows import CONTACT
from .pollen_line import with_line
from .texts import say
from .window_reminder import Message

# E15: one id for both hints, and one for each marked room.
HINT_KEY: Final = "summer_windows"
DAMP_PREFIX: Final = "damp_"
TITLE: Final = say("summer_title")
DAMP_TITLE: Final = say("damp_title")

HELD: Final = timedelta(minutes=15)  # E5: how long the comparison must hold
FRESH: Final = timedelta(minutes=90)  # E12
COOLED_FOR: Final = timedelta(minutes=30)  # E6
NIGHT_END: Final = clock(7)  # E6
AFTER_AIRING: Final = timedelta(hours=1)  # E7
DAMP_EVERY: Final = timedelta(days=7)  # E10
CLOSE_FROM: Final = 22.0  # E4: below this the warmth is welcome
NAMED_MOST: Final = 5  # E3
DAMPER_BY: Final = 1.0  # E8
# E8: how far above the room's dew point the air outside has to be before the assumed wall
# alone turns the room damp, so that sensor noise at that point does not switch it to and fro.
WALL_FROM: Final = 0.5
DAMP_HOURS: Final = (clock(7, 0), clock(21, 0))  # E10
_TOLERANCE: Final = 1e-9

# What ``last`` shows, the attribute of the switch.
SENT: Final = "sent"
SENT_WINDOW: Final = "sent_window"
NO_ROOM: Final = "no_room"
NOT_WARM: Final = "no_warm_day"
HOLIDAY: Final = "holiday"
NOBODY_HOME: Final = "nobody_home"
NO_OUTDOOR: Final = "no_outdoor_reading"
COOLING: Final = "cooling"
WARNING: Final = "weather_warning"
COLD: Final = "cold_outside"
AFTER: Final = "after_airing"
COMPARING: Final = "comparing"

# Why airing brings damp in (E10): the outdoor air is damper, or only the assumed wall decides.
DAMPER: Final = "damper"
WALL: Final = "wall"


@dataclass(frozen=True, slots=True)
class SummerHintsConfig:
    """The ``summer_hints:`` block of ``heating.yaml``, with its defaults."""

    room_from: float = 25.0  # °C
    cooler_by: float = 2.0  # K
    day_from: float = 18.0  # °C
    evening: tuple[clock, clock] = (clock(18, 0), clock(22, 30))
    morning: tuple[clock, clock] = (clock(6, 30), clock(12, 0))
    weather: str | None = None
    wall_below: float = 2.0  # K
    recipients: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Room:
    """One room of the hints (E1). ``temperature`` is None without a fresh reading; ``open`` is
    the source that says its window is open, ``closed`` whether a contact says it is closed."""

    id: str
    name: str
    temperature: float | None
    open: str | None = None
    closed: bool = False
    cooling: bool = False


@dataclass(frozen=True, slots=True)
class DampRoom:
    """A room marked ``damp_in_summer``, with its readings and its window's source."""

    id: str
    name: str
    temperature: float | None
    humidity: float | None
    open: str | None = None
    #: Whether any source says something of the room's window now.
    watched: bool = False
    heated: bool = True


@dataclass(frozen=True, slots=True)
class Inputs:
    """The readings of one moment."""

    #: ``outdoor_temperature`` and ``weather``, in °C; None without a fresh value.
    sensor: float | None
    weather: float | None = None
    #: Whether ``outdoor_temperature`` is a sensor, which may stand in the sun (E5).
    probe: bool = True
    humidity: float | None = None
    rooms: Sequence[Room] = ()
    damp: Sequence[DampRoom] = ()
    warm_day: bool = False  # E2
    home: bool = True
    holiday: bool = False
    cooling: bool = False  # a unit cools now
    warning: bool = False  # E6: a weather warning holds or begins before 07:00
    warning_in_force: bool = False
    cold: bool = False  # the window reminder would soon ask to close (W5)
    airing_sent: datetime | None = None
    #: The finished line about a high day of pollen (U18 of concept section 22.7), or "".
    pollen: object = ""


@dataclass(frozen=True, slots=True)
class Damp:
    """Whether airing brings damp into a room, why, and the two dew points."""

    damp: bool
    why: str | None  # None: between the limits, so the last state holds
    outdoor: float
    inside: float


@dataclass(slots=True)
class Outcome:
    """What an evaluation asks for."""

    messages: list[Message] = field(default_factory=list)
    clear: list[str] = field(default_factory=list)
    #: The morning hint went out today: the airing reminder does not judge the day (E7).
    warm_outside: bool = False


def _usable(value: float | None) -> float | None:
    low, high = TEMPERATURE_RANGE
    if value is None or not math.isfinite(value) or not low <= value <= high:
        return None
    return value


def judge_damp(
    previous: bool | None,
    temperature: float | None,
    humidity: float | None,
    outdoor: float | None,
    outdoor_humidity: float | None,
    wall_below: float,
) -> Damp | None:
    """E8, E9: None while a reading is missing or out of range."""
    temperature = _usable(temperature)
    outside = outdoor_dew_point(outdoor, outdoor_humidity)
    if temperature is None or outside is None or humidity is None:
        return None
    if not math.isfinite(humidity) or not 0 < humidity <= 100:
        return None
    inside = dew_point(temperature, humidity)
    if outside >= inside + DAMPER_BY - _TOLERANCE:
        return Damp(True, DAMPER, outside, inside)
    # At or below the room's own dew point the air outside takes damp with it, however cold
    # the walls are assumed to be.
    if outside <= inside + _TOLERANCE:
        return Damp(False, None, outside, inside)
    wall = temperature - wall_below
    if outside >= max(wall, inside + WALL_FROM) - _TOLERANCE:
        return Damp(True, WALL, outside, inside)
    return Damp(True if previous is None else previous, None, outside, inside)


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
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def _room_name(room: Room) -> Said:
    return say("summer_room", name=room.name, temperature=celsius_text(room.temperature or 0.0))


def _listed(items: Sequence[object]) -> Joined:
    return Joined(items, ", ", say("summer_and"))


@dataclass(slots=True)
class SummerHints:
    """The hints' state; one per controller while the block is configured."""

    config: SummerHintsConfig
    zone: tzinfo
    switch_on: bool = True
    #: The local date of each kind's last message (E11); damp messages by room.
    evening_sent: date | None = None
    morning_sent: date | None = None
    damp_sent: dict[str, date] = field(default_factory=dict)
    window_sent: dict[str, date] = field(default_factory=dict)
    #: The rooms the last evening hint named (E4), and whether it still stands (E15).
    evening_rooms: tuple[str, ...] = ()
    evening_open: bool = False
    #: The room the morning hint names, while the hint stands (E15); "" otherwise.
    morning_room: str = ""
    #: Which message stands for a marked room: ``change`` or ``window`` (E10).
    damp_stands: dict[str, str] = field(default_factory=dict)
    #: Messages of rooms no longer marked, to be removed at the next evaluation.
    removals: set[str] = field(default_factory=set)
    #: Whether airing brings damp in, by room (E8), and the changes to damp not yet told.
    damp: dict[str, bool] = field(default_factory=dict)
    pending: set[str] = field(default_factory=set)
    cooled_at: datetime | None = None
    last: dict[str, Any] = field(default_factory=dict)
    #: Each marked room's judgement of this moment; missing while a reading is (the sensor's).
    now_damp: dict[str, bool] = field(default_factory=dict)
    #: Since when each comparison has held without a break (E5): kept in memory only, so that
    #: a restart begins anew (E14).
    _since: dict[str, datetime] = field(default_factory=dict)
    _cooling: bool = False
    _airing_sent: datetime | None = None
    #: Whether the last evaluation lacked a reading, so that a report is a reason to evaluate.
    missing: bool = False

    # --- Time ----------------------------------------------------------------------------------

    def _day(self, moment: datetime) -> date:
        return moment.astimezone(self.zone).date()

    def _at(self, day: date, of: clock) -> datetime:
        return datetime.combine(day, of, tzinfo=self.zone).astimezone(UTC)

    def _within(self, now: datetime, hours: tuple[clock, clock]) -> bool:
        return hours[0] <= now.astimezone(self.zone).time() <= hours[1]

    def next_deadline(self, now: datetime) -> datetime | None:
        """When a window begins, a comparison has held long enough, a unit's time or the hour
        after "Airing" ends, or the evening hint is removed at the latest."""
        today = self._day(now)
        moments: list[datetime] = []
        for day in (today, today + timedelta(days=1)):
            moments += [
                self._at(day, self.config.evening[0]),
                self._at(day, self.config.morning[0]),
                self._at(day, DAMP_HOURS[0]),
            ]
        moments += [since + HELD for since in self._since.values()]
        if self.cooled_at is not None:
            moments.append(self.cooled_at + COOLED_FOR)
        if self._airing_sent is not None:
            moments.append(self._airing_sent + AFTER_AIRING)
        if self.evening_open:
            moments.append(self._removal_end(now))
        if self.morning_room:
            moments.append(self._morning_end(now))
        moments += [self._damp_end(room_id, now) for room_id in self.damp_stands]
        future = [moment for moment in moments if moment > now]
        return min(future) if future else None

    def _removal_end(self, now: datetime) -> datetime:
        """E15: the end of the morning after the evening hint."""
        sent = self.evening_sent or self._day(now) - timedelta(days=1)
        return self._at(sent + timedelta(days=1), self.config.morning[1])

    def _morning_end(self, now: datetime) -> datetime:
        """E15: the end of the day of the morning hint."""
        sent = self.morning_sent or self._day(now)
        return self._at(sent + timedelta(days=1), clock(0, 0))

    def _damp_end(self, room_id: str, now: datetime) -> datetime:
        """E15: a window's message ends at the latest with its day, the change's when the next
        one may be told."""
        window = self.damp_stands[room_id] == "window"
        sent = (self.window_sent if window else self.damp_sent).get(room_id)
        if sent is None:
            return now
        return self._at(sent + (timedelta(days=1) if window else DAMP_EVERY), clock(0, 0))

    def _clamp(self, now: datetime) -> None:
        """A date or moment ahead of now was noted by a clock that was ahead and counts as now:
        it neither lets a second message through today nor holds the next days' back."""
        today = self._day(now)
        if self.evening_sent is not None:
            self.evening_sent = min(self.evening_sent, today)
        if self.morning_sent is not None:
            self.morning_sent = min(self.morning_sent, today)
        self.damp_sent = {key: min(day, today) for key, day in self.damp_sent.items()}
        self.window_sent = {key: min(day, today) for key, day in self.window_sent.items()}
        if self.cooled_at is not None:
            self.cooled_at = min(self.cooled_at, now)

    # --- Cooling (E6) ---------------------------------------------------------------------------

    def note_cooling(self, cooling: bool, now: datetime) -> None:
        """A unit cools, or has just stopped: the 30 minutes count from the last such moment."""
        if cooling or self._cooling:
            self.cooled_at = now
        self._cooling = cooling

    # --- An evaluation --------------------------------------------------------------------------

    def step(self, now: datetime, inputs: Inputs) -> Outcome:
        outcome = Outcome()
        self._clamp(now)
        outcome.clear += sorted(self.removals)
        self.removals.clear()
        self.note_cooling(inputs.cooling, now)
        self._airing_sent = (
            inputs.airing_sent
            if inputs.airing_sent is not None and self._day(inputs.airing_sent) == self._day(now)
            else None
        )
        self.missing = (
            inputs.sensor is None
            or any(room.temperature is None for room in inputs.rooms)
            or (bool(inputs.damp) and inputs.humidity is None)
            or any(room.temperature is None or room.humidity is None for room in inputs.damp)
        )
        known = {f"evening:{room.id}" for room in inputs.rooms} | {
            "morning",
            "removal",
            "morning_removal",
        }
        known |= {f"damp:{room.id}" for room in inputs.damp}
        for key in set(self._since) - known:  # a room gone from the file
            del self._since[key]
        sources = [
            value
            for value in (_usable(inputs.sensor), _usable(inputs.weather))
            if value is not None
        ]
        self._evening(now, inputs, sources, outcome)
        self._morning(now, inputs, sources, outcome)
        self._remove(now, inputs, sources, outcome)
        self._remove_morning(now, inputs, sources, outcome)
        self._damp(now, inputs, outcome)
        outcome.warm_outside = self.morning_sent == self._day(now)
        return outcome

    def _held(self, key: str, holds: bool, now: datetime) -> bool:
        """E5: whether ``holds`` has been true for ``HELD`` without a break."""
        if not holds:
            self._since.pop(key, None)
            return False
        since = self._since.get(key)
        if since is None or since > now:  # a clock set back begins anew
            since = self._since[key] = now
        return now >= since + HELD

    def _note(self, kind: str, now: datetime, result: str, rooms: Sequence[str] = ()) -> None:
        self.last[kind] = {
            "date": self._day(now).isoformat(),
            "result": result,
            "rooms": list(rooms),
        }

    def _blocked(self, inputs: Inputs) -> str | None:
        """E2, E13: what holds both hints back."""
        if inputs.holiday:
            return HOLIDAY
        if not inputs.home:
            return NOBODY_HOME
        if not inputs.warm_day:
            return NOT_WARM
        return None

    def _evening(
        self, now: datetime, inputs: Inputs, sources: list[float], outcome: Outcome
    ) -> None:
        config = self.config
        qualified: list[Room] = []
        for room in inputs.rooms:
            temperature = _usable(room.temperature)
            holds = (
                temperature is not None
                and bool(sources)
                and temperature >= config.room_from - _TOLERANCE
                and all(temperature - value >= config.cooler_by - _TOLERANCE for value in sources)
            )
            if self._held(f"evening:{room.id}", holds, now):
                qualified.append(room)
        today = self._day(now)
        if (
            not self.switch_on
            or (self.evening_sent is not None and self.evening_sent >= today)
            or not self._within(now, config.evening)
        ):
            return
        named = sorted(
            (room for room in qualified if room.open != CONTACT),
            key=lambda room: -(room.temperature or 0.0),  # stable: ties as given
        )
        cooled = self.cooled_at is not None and now < self.cooled_at + COOLED_FOR
        blocked = (
            self._blocked(inputs)
            or (NO_OUTDOOR if not sources else None)
            or (NO_ROOM if not named else None)
            or (COOLING if cooled else None)  # true while a unit cools (note_cooling)
            or (WARNING if inputs.warning else None)
            or (COLD if inputs.cold else None)
        )
        if blocked is not None:
            waiting = blocked == NO_ROOM and any(k.startswith("evening:") for k in self._since)
            self._note("evening", now, COMPARING if waiting else blocked)
            return
        items: list[object] = [_room_name(room) for room in named[:NAMED_MOST]]
        more = len(named) - NAMED_MOST
        if more > 0:
            items.append(say(f"summer_more_{'one' if more == 1 else 'many'}", more=more))
        # The warmer of the two: cooler than each named room by both.
        text = say(
            "summer_evening_sensor" if self._alone(inputs) else "summer_evening",
            outside=celsius_text(max(sources)),
            rooms=_listed(items),
        )
        self.evening_sent = today
        self.evening_rooms = tuple(room.id for room in named)
        self.evening_open = True
        self.morning_room = ""  # replaced: the same id
        self._note("evening", now, SENT, self.evening_rooms)
        outcome.messages.append(Message(HINT_KEY, TITLE, with_line(text, inputs.pollen)))

    @staticmethod
    def _alone(inputs: Inputs) -> bool:
        """E5: only the outdoor sensor decides."""
        return inputs.probe and _usable(inputs.weather) is None

    def _concerned(self, now: datetime, inputs: Inputs) -> list[Room]:
        """E4: rooms with an open window, and those named the evening before whose window no
        contact says is closed; only at 22 °C or above, and not while their unit cools (E6)."""
        yesterday = self._day(now) - timedelta(days=1)
        named = set(self.evening_rooms) if self.evening_sent == yesterday else set()
        found = []
        for room in inputs.rooms:
            temperature = _usable(room.temperature)
            if temperature is None or temperature < CLOSE_FROM - _TOLERANCE or room.cooling:
                continue
            if room.open is not None or (room.id in named and not room.closed):
                found.append(room)
        return found

    def _morning(
        self, now: datetime, inputs: Inputs, sources: list[float], outcome: Outcome
    ) -> None:
        concerned = self._concerned(now, inputs)
        coolest = min(concerned, key=lambda room: room.temperature or 0.0, default=None)
        holds = (
            coolest is not None
            and coolest.temperature is not None
            and bool(sources)
            and all(value > coolest.temperature + _TOLERANCE for value in sources)
        )
        held = self._held("morning", holds, now)
        today = self._day(now)
        if (
            not self.switch_on
            or (self.morning_sent is not None and self.morning_sent >= today)
            or not self._within_morning(now)
        ):
            return
        after = self._airing_sent is not None and now < self._airing_sent + AFTER_AIRING
        blocked = (
            self._blocked(inputs)
            or (NO_OUTDOOR if not sources else None)
            or (NO_ROOM if coolest is None or not holds else None)
            or (COMPARING if not held else None)
            or (AFTER if after else None)
        )
        if blocked is not None or coolest is None:
            self._note("morning", now, blocked or NO_ROOM)
            return
        # Only a room no warmer than it is outside is to be closed; a warmer one still cools.
        outside = min(sources)
        close = [r for r in concerned if (r.temperature or 0.0) <= outside + _TOLERANCE]
        stated = [room.name for room in close if room.open == CONTACT]
        perhaps = [room.name for room in close if room.open != CONTACT]
        stay = [room.name for room in concerned if room not in close]
        text = say(
            "summer_morning_sensor" if self._alone(inputs) else "summer_morning",
            # The cooler of the two: warmer than the room by both.
            outside=celsius_text(outside),
            room=_room_name(coolest),
            close=say("summer_close", rooms=_listed(stated)) if stated else "",
            perhaps=say("summer_perhaps", rooms=_listed(perhaps)) if perhaps else "",
            stay=say("summer_stay", rooms=_listed(stay)) if stay else "",
        )
        self.morning_sent = today
        self.evening_open = False  # replaced: the same id
        self.morning_room = coolest.id
        self._note("morning", now, SENT, [room.id for room in concerned])
        outcome.messages.append(Message(HINT_KEY, TITLE, text))

    def _remove(
        self, now: datetime, inputs: Inputs, sources: list[float], outcome: Outcome
    ) -> None:
        """E15: the evening hint goes once it is warmer outside than in a room it named, and at
        once when a unit cools or a warning would have held it back (E6). It is not sent again
        that day."""
        temperatures = [
            temperature
            for room in inputs.rooms
            if room.id in self.evening_rooms
            and (temperature := _usable(room.temperature)) is not None
        ]
        holds = (
            self.evening_open
            and bool(temperatures)
            and bool(sources)
            and all(value > min(temperatures) + _TOLERANCE for value in sources)
        )
        held = self._held("removal", holds, now)
        # E6 looks ahead to the next 07:00: for this hint that is the one after its evening, and
        # later only a warning in force speaks against the open windows.
        sent = self.evening_sent or self._day(now)
        night = now < self._at(sent + timedelta(days=1), NIGHT_END)
        warned = inputs.warning if night else inputs.warning_in_force
        if self.evening_open and (
            held or warned or inputs.cooling or now >= self._removal_end(now)
        ):
            self.evening_open = False
            self._since.pop("removal", None)
            outcome.clear.append(HINT_KEY)

    def _remove_morning(
        self, now: datetime, inputs: Inputs, sources: list[float], outcome: Outcome
    ) -> None:
        """E15: the morning hint goes once it is no longer warmer outside than in the room it
        named, at the latest at the end of the day."""
        temperature = next(
            (_usable(room.temperature) for room in inputs.rooms if room.id == self.morning_room),
            None,
        )
        holds = (
            temperature is not None and bool(sources) and min(sources) <= temperature + _TOLERANCE
        )
        held = self._held("morning_removal", holds, now)
        if self.morning_room and (held or now >= self._morning_end(now)):
            self.morning_room = ""
            self._since.pop("morning_removal", None)
            outcome.clear.append(HINT_KEY)

    def _within_morning(self, now: datetime) -> bool:
        """E7: within ``morning``, or, where "Airing" holds the hint back until after its end,
        a quarter of an hour beyond that hour."""
        today = self._day(now)
        start, end = (self._at(today, of) for of in self.config.morning)
        sent = self._airing_sent
        if sent is not None and sent <= end:
            end = max(end, sent + AFTER_AIRING + HELD)
        return start <= now <= end

    # --- The marked rooms (E8 to E11) -----------------------------------------------------------

    def _damp(self, now: datetime, inputs: Inputs, outcome: Outcome) -> None:
        today = self._day(now)
        self.now_damp = {}
        for room_id in list(self.damp_stands):
            if now >= self._damp_end(room_id, now):
                self._unstand(room_id, outcome)
        for room in inputs.damp:
            # E15: the message of a window goes once no source says it is open.
            if self.damp_stands.get(room.id) == "window" and room.open is None and room.watched:
                self._unstand(room.id, outcome)
            previous = self.damp.get(room.id)
            judged = judge_damp(
                previous,
                room.temperature,
                room.humidity,
                inputs.sensor,
                inputs.humidity,
                self.config.wall_below,
            )
            # E15: after 15 minutes without a break, as the hints' removals.
            harmless = judged is not None and not judged.damp and room.id in self.damp_stands
            if self._held(f"damp:{room.id}", harmless, now):
                self._unstand(room.id, outcome)
            if judged is None:
                continue
            self.now_damp[room.id] = judged.damp
            self.damp[room.id] = judged.damp
            if not judged.damp:
                self.pending.discard(room.id)
            elif previous is False:
                self.pending.add(room.id)
            if not self.switch_on:
                self.pending.discard(room.id)
                continue
            # E12, E13: nothing is told that is not known, at night, or to an empty home.
            if (
                not judged.damp
                or judged.why is None
                or inputs.holiday
                or not inputs.home
                or not self._within(now, DAMP_HOURS)
            ):
                continue
            self._tell(today, room, judged, outcome)

    def _unstand(self, room_id: str, outcome: Outcome) -> None:
        del self.damp_stands[room_id]
        outcome.clear.append(f"{DAMP_PREFIX}{room_id}")

    def _tell(self, today: date, room: DampRoom, judged: Damp, outcome: Outcome) -> None:
        told = self.damp_sent.get(room.id)
        change = room.id in self.pending and (told is None or today - told >= DAMP_EVERY)
        opened = self.window_sent.get(room.id)
        window = room.open is not None and (opened is None or opened < today)
        self.pending.discard(room.id)
        if window:
            stated = "open" if room.open == CONTACT else "maybe"
            key = f"damp_{stated}_{judged.why}"
            self.window_sent[room.id] = today
        elif change:
            key = f"damp_change_{judged.why}"
        else:
            return
        if change:  # E11: one message counts as both
            self.damp_sent[room.id] = today
        text = say(
            key,
            name=room.name,
            outdoor=celsius_text(judged.outdoor),
            inside=celsius_text(judged.inside),
        )
        self.last.setdefault("damp", {})[room.id] = {
            "date": today.isoformat(),
            "result": SENT_WINDOW if window else SENT,
        }
        self.damp_stands[room.id] = "window" if window else "change"
        outcome.messages.append(
            Message(
                f"{DAMP_PREFIX}{room.id}",
                DAMP_TITLE,
                text,
                buttons=(open_room(room.id, heated=room.heated),),
            )
        )

    # --- Configuration, restart and reload (E14) ------------------------------------------------

    def configure(self, config: SummerHintsConfig, marked: set[str]) -> None:
        """Take the configuration in effect; what was told stays."""
        self.config = config
        for room_id in set(self.damp) - marked:
            del self.damp[room_id]
        for room_id in set(self.damp_stands) - marked:
            del self.damp_stands[room_id]
            self.removals.add(f"{DAMP_PREFIX}{room_id}")
        self.pending &= marked
        self.now_damp = {key: value for key, value in self.now_damp.items() if key in marked}

    def close(self) -> list[str]:
        """The block is gone: the keys of the messages that may still stand."""
        keys = [HINT_KEY] if self.evening_sent or self.morning_sent else []
        rooms = {*self.damp_sent, *self.window_sent, *self.damp_stands}
        return sorted({*keys, *self.removals, *(f"{DAMP_PREFIX}{room}" for room in rooms)})

    def to_dict(self) -> dict[str, Any]:
        return {
            "switch": self.switch_on,
            "evening_sent": self.evening_sent.isoformat() if self.evening_sent else None,
            "morning_sent": self.morning_sent.isoformat() if self.morning_sent else None,
            "damp_sent": {key: day.isoformat() for key, day in self.damp_sent.items()},
            "window_sent": {key: day.isoformat() for key, day in self.window_sent.items()},
            "evening_rooms": list(self.evening_rooms),
            "evening_open": self.evening_open,
            "morning_room": self.morning_room,
            "damp_stands": dict(self.damp_stands),
            "damp": dict(self.damp),
            "pending": sorted(self.pending),
            "cooled_at": self.cooled_at.isoformat() if self.cooled_at else None,
            "last": {key: dict(value) for key, value in self.last.items()},
        }

    def restore(self, data: object, now: datetime) -> None:
        """Take what the state file kept, a value at a time; a date ahead of now as ``_clamp``
        has it."""
        if not isinstance(data, Mapping):
            return

        def days(value: object) -> dict[str, date]:
            entries = value if isinstance(value, Mapping) else {}
            return {
                key: found
                for key, raw in entries.items()
                if isinstance(key, str) and (found := _date(raw)) is not None
            }

        def names(value: object) -> list[str]:
            return (
                [item for item in value if isinstance(item, str)] if isinstance(value, list) else []
            )

        if isinstance(data.get("switch"), bool):
            self.switch_on = data["switch"]
        self.evening_sent = _date(data.get("evening_sent"))
        self.morning_sent = _date(data.get("morning_sent"))
        self.damp_sent = days(data.get("damp_sent"))
        self.window_sent = days(data.get("window_sent"))
        self.evening_rooms = tuple(names(data.get("evening_rooms")))
        self.evening_open = data.get("evening_open") is True and self.evening_sent is not None
        room = data.get("morning_room")
        self.morning_room = room if isinstance(room, str) and self.morning_sent else ""
        stands = data.get("damp_stands")
        self.damp_stands = {
            key: value
            for key, value in (stands if isinstance(stands, Mapping) else {}).items()
            if isinstance(key, str) and value in ("change", "window")
        }
        damp = data.get("damp")
        self.damp = {
            key: value
            for key, value in (damp if isinstance(damp, Mapping) else {}).items()
            if isinstance(key, str) and isinstance(value, bool)
        }
        self.pending = set(names(data.get("pending")))
        self.cooled_at = _moment(data.get("cooled_at"))
        last = data.get("last")
        if isinstance(last, Mapping):
            self.last = {
                key: dict(value)
                for key, value in last.items()
                if key in ("evening", "morning", "damp") and isinstance(value, Mapping)
            }
        self._clamp(now)

    def turn(self, on: bool) -> None:
        """``switch.cave_summer_hints``: it governs messages only."""
        self.switch_on = on
        if not on:
            self.pending.clear()

    def shown(self) -> dict[str, Any] | None:
        """The switch's attribute ``last``."""
        return {key: dict(value) for key, value in self.last.items()} or None
