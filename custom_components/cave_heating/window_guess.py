"""The open window guessed from the room sensor: rules W13 to W20 of concept section 5.10.

Pure logic without Home Assistant, as ``window_reminder.py``: every function takes the time and
the states as arguments, so the tests drive simulated time and the home's recorded airings. The
controller in ``runtime.py`` tells it every state of the guessed rooms' temperature and humidity
sensors (:meth:`WindowGuess.observe`), and at every evaluation, at least once a minute, what holds
a notification back and when each sensor's device was last heard from (:meth:`WindowGuess.step`);
it sends the messages it gets back through ``script.cave_notify`` and removes the ones whose text
is ``None``, as the reminder's.

* :func:`guessed` says which rooms are guessed for (W13).
* :func:`reading` and :func:`weighted_median` are W14's readings and median; the dew point is the
  mould guard's (:func:`.mould.dew_point`, M4).
* :class:`WindowGuess` follows each room's dew points and medians, the level they fall from and
  the four ways they begin anew (W14, W14a), the closing (W15), the notification (W16), the gap,
  the break and the stale sensor (W17), and what a reload keeps (W20). A restart keeps nothing:
  the controller makes a new one.
* The rooms of a group of ``guess_shared`` share their air (W16a): an opening that begins while
  another room of its group holds it is tracked as always, but its notification waits.

It sends no command, starts no window pause and counts nothing elsewhere (W19): all it returns is
messages, under the room's notification id of W8.
"""

from __future__ import annotations

import math
from collections import deque
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Final, Protocol

from .clock_step import ClockStep
from .language import Joined, Num
from .mould import TEMPERATURE_RANGE, dew_point
from .texts import celsius, say
from .window_reminder import (
    Conditions,
    Message,
    RoomLike,
    WindowReminderConfig,
    _minutes,
    guessable,
    held_back,
    room_key,
)

TITLE: Final = say("guess_title")
ASK: Final = say("guess_ask")
# W14: the span of the median, and the longest gap that is held through; W16: the shortest time
# between two notifications of a room. Part of the rule, not keys (concept section 5.10).
MEDIAN_SPAN: Final = timedelta(minutes=5)
SHORT_GAP: Final = timedelta(minutes=10)
NOTIFY_SPACING: Final = timedelta(minutes=30)
# W14: how often the median is evaluated at least, beside every change of either sensor.
EVALUATE_EVERY: Final = timedelta(minutes=1)
# Below this a fall or a rise has not reached its key: readings are tenths, sums of floats not.
_EPSILON: Final = 1e-9
_MICROSECOND: Final = timedelta(microseconds=1)

TEMPERATURE: Final = "temperature"
HUMIDITY: Final = "humidity"


def ask(others: Sequence[str] = ()) -> str:
    """W16's last sentence, naming the rooms that share the room's air (W16a) when it has any."""
    if not others:
        return ASK
    return say("guess_ask_shared", others=Joined(others))


class WatchedLike(Protocol):
    """What :func:`guessed` reads of a room of ``watched_rooms`` (``schema.WatchedRoomConfig``)."""

    @property
    def id(self) -> str: ...
    @property
    def name(self) -> str: ...
    @property
    def temperature_sensor(self) -> str: ...
    @property
    def humidity_sensor(self) -> str | None: ...
    @property
    def window_reminder(self) -> bool: ...


@dataclass(frozen=True, slots=True)
class GuessRoom:
    """A room guessed for (W13): its two sensors, and whether it is a room of ``heating.yaml``
    (which can be switched off, W5) or of ``watched_rooms``."""

    id: str
    name: str
    temperature_sensor: str
    humidity_sensor: str
    heating: bool = True


def guessed(
    config: WindowReminderConfig, rooms: Iterable[RoomLike], watched: Iterable[WatchedLike]
) -> tuple[GuessRoom, ...]:
    """W13: the rooms guessed for, in the order of the file. With ``guess: true``, a room of
    ``heating.yaml`` with both sensors and no contact, and a room of ``watched_rooms`` with both
    sensors and no entry of ``other_rooms`` of its id, unless its entry says ``window_reminder:
    false``. Without ``guess: true`` none."""
    if not config.guess:
        return ()
    result = [
        GuessRoom(room.id, room.name, room.temperature_sensor, room.humidity_sensor)
        for room in rooms
        if guessable(config, room)
        and room.temperature_sensor is not None
        and room.humidity_sensor is not None
    ]
    contacts = {other.id for other in config.other_rooms}
    result.extend(
        GuessRoom(room.id, room.name, room.temperature_sensor, room.humidity_sensor, heating=False)
        for room in watched
        if room.window_reminder and room.id not in contacts and room.humidity_sensor is not None
    )
    return tuple(result)


def reading(kind: str, state: str | None) -> float | None:
    """W14 with M2: a sensor's state as a reading, or None when it is not known: missing,
    unavailable, unknown, not a number, a temperature outside the Magnus formula's range, or a
    humidity not above 0 % or above 100 %."""
    if state is None:
        return None
    try:
        value = float(state)
    except ValueError:
        return None
    if not math.isfinite(value):
        return None
    if kind == TEMPERATURE:
        low, high = TEMPERATURE_RANGE
        return value if low <= value <= high else None
    return value if 0 < value <= 100 else None


def weighted_median(
    held: Sequence[tuple[datetime, float]], begin: datetime, end: datetime
) -> float:
    """W14: the median of the dew points held within [``begin``, ``end``].

    ``held`` is the dew points in the order of their times, each held from its time until the
    next one's, the last until ``end``. Each is weighted by the part of its holding that lies in
    the span; the median is the lowest whose weight, with that of all lower ones, reaches half of
    the total (so at exactly half the lower one). Without any weight (the span is a moment) it is
    the one held at ``end``.
    """
    weights: dict[float, int] = {}
    for index, (moment, value) in enumerate(held):
        until = held[index + 1][0] if index + 1 < len(held) else end
        lasted = (min(until, end) - max(moment, begin)) // _MICROSECOND
        if lasted > 0:
            weights[value] = weights.get(value, 0) + lasted
    if not weights:
        current = [value for moment, value in held if moment <= end]
        return current[-1] if current else held[0][1]
    total = sum(weights.values())
    reached = 0
    for value in sorted(weights):
        reached += weights[value]
        if 2 * reached >= total:
            return value
    return max(weights)  # not reached: the sum above covers every weight


@dataclass(slots=True)
class _Sensor:
    """One of a room's two sensors."""

    entity_id: str
    value: float | None = None  # the last known reading
    unknown_since: datetime | None = None  # since when it is not known; None while it is
    heard: datetime | None = None  # when its device was last heard from (section 5.4)


@dataclass(slots=True)
class Opening:
    """A guessed opening (W14a to W16)."""

    start: datetime
    level: float  # the highest median within ``guess_within`` it fell from
    level_at: datetime  # the last moment the median had it
    lowest: float  # the lowest median since it began (W15)
    notified: bool  # whether its notification was sent (W16)
    # W16a: it would be notified but another room of its group holds it; judged anew each step.
    waiting: bool = False


@dataclass(slots=True)
class Track:
    """What the guess knows of one room (W14 to W17); nothing of it is kept across a restart."""

    room: GuessRoom
    temperature: _Sensor
    humidity: _Sensor
    last: datetime | None = None  # the latest time taken, so that no time held is negative
    begun: datetime | None = None  # the history's beginning; None: no readings yet, or a break
    # The dew points held since the history began, each until the next; the oldest kept is the
    # one held at the start of the median's span.
    held: deque[tuple[datetime, float]] = field(default_factory=deque)
    # The medians since the reference began and within ``guess_within``, kept as a falling
    # sequence: each is higher than every later one, so the first is the highest (the level) at
    # the last moment it was held.
    medians: deque[tuple[datetime, float]] = field(default_factory=deque)
    # W14b: the lowest median of each minute since the reference began, for the level before a
    # rise; only as far back as ``guess_within`` plus ``guess_baseline``, so at most 8 hours' worth
    # of minutes. Begins anew with ``medians``; a restart keeps nothing.
    lows: deque[tuple[datetime, float]] = field(default_factory=deque)
    broken: bool = False  # a break or a stale sensor: history and reference begin anew (W17)
    opening: Opening | None = None
    notified_at: datetime | None = None  # the last notification's time (W16)
    warm: bool = False  # the median holds 5 minutes of readings (W14a, W17), as of the last step
    ended: datetime | None = None  # when its last notified opening ended (W16a)

    def sensors(self) -> tuple[_Sensor, _Sensor]:
        return self.temperature, self.humidity

    def dew_point(self) -> float | None:
        """The room's dew point from the latest readings, while both are known (W14)."""
        temperature, humidity = self.temperature.value, self.humidity.value
        if temperature is None or humidity is None:
            return None
        if self.temperature.unknown_since is not None or self.humidity.unknown_since is not None:
            return None
        return dew_point(temperature, humidity)


def _track(room: GuessRoom) -> Track:
    return Track(room, _Sensor(room.temperature_sensor), _Sensor(room.humidity_sensor))


class WindowGuess:
    """The guess of every room (W13 to W20); one per controller while ``guess`` is on."""

    def __init__(
        self,
        config: WindowReminderConfig,
        rooms: Sequence[GuessRoom],
        stale: timedelta,
        names: Mapping[str, str] | None = None,
    ) -> None:
        """No readings, no opening: a start keeps nothing (W20). ``names`` is the name of every
        room of the file by its id, for the rooms a notification names (W16a)."""
        self.config = config
        self.stale = stale
        self.names: Mapping[str, str] = names or {}
        self.tracks: dict[str, Track] = {}
        self.evaluated: datetime | None = None
        self._outbox: list[Message] = []
        self.configure(config, rooms, stale, names)

    # --- Configuration and reload (W20) ----------------------------------------------------------

    def configure(
        self,
        config: WindowReminderConfig,
        rooms: Sequence[GuessRoom],
        stale: timedelta,
        names: Mapping[str, str] | None = None,
    ) -> None:
        """Take the configuration in effect: at a start and on a reload.

        A room still guessed for with the same two sensors keeps its readings, its reference and
        its opening; a room that is guessed for anew, or with other sensors, begins with nothing
        (W14a); one no longer guessed for loses its opening, and its notification is removed.
        The groups and the hold are the new configuration's at once (W16a); a room's openings, and
        the end of its last notified one, stay.
        """
        self.config = config
        self.stale = stale
        self.names = names or {}
        tracks: dict[str, Track] = {}
        for room in rooms:
            kept = self.tracks.pop(room.id, None)
            same = kept is not None and (
                kept.room.temperature_sensor,
                kept.room.humidity_sensor,
            ) == (room.temperature_sensor, room.humidity_sensor)
            if kept is not None and same:
                kept.room = room
                tracks[room.id] = kept
                continue
            if kept is not None:
                self._end(kept)
            tracks[room.id] = _track(room)
        for gone in self.tracks.values():
            self._end(gone)
        self.tracks = tracks

    def close(self) -> list[Message]:
        """The guess is off, or the block gone: every guessed opening ends and its notification is
        removed (W20)."""
        for track in self.tracks.values():
            self._end(track)
        self.tracks = {}
        return self.drain()

    def entities(self) -> set[str]:
        """The sensors the guess reads."""
        return {sensor.entity_id for track in self.tracks.values() for sensor in track.sensors()}

    def opened(self, room_id: str) -> bool:
        """Whether the room has a guessed opening now, notified or not (section 5.2)."""
        track = self.tracks.get(room_id)
        return track is not None and track.opening is not None

    def shares(self, room_id: str) -> bool:
        """Whether the room shares its air with another (W16a)."""
        return bool(self._group(room_id))

    def notified(self, room_id: str) -> bool:
        """Whether the room's guessed opening was notified (W16)."""
        track = self.tracks.get(room_id)
        return track is not None and track.opening is not None and track.opening.notified

    def judges(self, room_id: str) -> bool:
        """Whether the room's guess has readings to go on: begun, not broken or stale (W17), and
        both sensors known (section 5.2, ``watched``)."""
        track = self.tracks.get(room_id)
        return (
            track is not None
            and track.begun is not None
            and not track.broken
            and track.dew_point() is not None
        )

    def warmed(self, room_id: str) -> bool:
        """Whether the room's median holds enough readings to see a window (W14a, W17), as of
        the last step."""
        track = self.tracks.get(room_id)
        return track is not None and track.warm

    # --- The readings (W14, W17) -----------------------------------------------------------------

    def observe(
        self, entity_id: str, state: str | None, stamp: datetime, *, heard: bool = True
    ) -> None:
        """A state of a sensor, with the time Home Assistant stamped it.

        ``heard`` false is a state read at a start or a reload, which says nothing of when the
        device was last heard from. A state stamped earlier than the one before it is taken as
        held from that one's time (W14).
        """
        for track in self.tracks.values():
            for sensor in track.sensors():
                if sensor.entity_id == entity_id:
                    kind = TEMPERATURE if sensor is track.temperature else HUMIDITY
                    self._observe(track, sensor, reading(kind, state), stamp, heard=heard)

    def _observe(
        self, track: Track, sensor: _Sensor, value: float | None, stamp: datetime, *, heard: bool
    ) -> None:
        moment = stamp if track.last is None else max(stamp, track.last)
        track.last = moment
        if value is None:
            if sensor.unknown_since is None:
                sensor.unknown_since = moment
            return
        gap = sensor.unknown_since
        sensor.value, sensor.unknown_since = value, None
        if heard:
            sensor.heard = moment if sensor.heard is None else max(sensor.heard, moment)
        if gap is not None and moment - gap >= SHORT_GAP:
            track.broken = True  # W17: not known for 10 minutes or more
        if track.dew_point() is None:
            return  # the other is not known: the dew point held before goes on (W14)
        if track.broken or track.begun is None:
            self._begin_anew(track, moment)
            return
        self._hold(track, moment)

    @staticmethod
    def _hold(track: Track, moment: datetime) -> None:
        """W14: the dew point of the latest readings, held from ``moment``."""
        value = track.dew_point()
        assert value is not None  # noqa: S101
        if track.held and track.held[-1][0] == moment:
            track.held.pop()
        track.held.append((moment, value))

    @staticmethod
    def _begin_anew(track: Track, moment: datetime) -> None:
        """W14a: history and reference begin anew: at a start, at a reload that gives the room the
        guess or other sensors, and when a break ends."""
        track.broken = False
        track.begun = moment
        track.held.clear()
        track.medians.clear()
        track.lows.clear()
        WindowGuess._hold(track, moment)

    def _stale(self, sensor: _Sensor, now: datetime) -> bool:
        """W17: the sensor's last reading is older than ``sensor_stale`` (section 5.4)."""
        return sensor.heard is not None and now - sensor.heard >= self.stale

    def clock_stepped(self, step: ClockStep) -> None:
        """The clock was set back: the readings and the opening go on as they were. Until it is
        noticed every reading is taken as held from the last one's time (W14), so all that a
        track holds is of the old clock and moves by the same."""
        if not step.back:
            return
        self.evaluated = None
        for track in self.tracks.values():
            moved = [
                (track, ("last", "begun", "notified_at", "ended")),
                *((sensor, ("unknown_since",)) for sensor in track.sensors()),
                *([(track.opening, ("start", "level_at"))] if track.opening else []),
            ]
            for owner, names in moved:
                for name in names:
                    if (moment := getattr(owner, name)) is not None:
                        setattr(owner, name, moment - step.back)
            for held in (track.held, track.medians, track.lows):
                values = [(moment - step.back, value) for moment, value in held]
                held.clear()
                held.extend(values)
            for sensor in track.sensors():
                step.starts(sensor, "heard")

    # --- Each evaluation (W14a to W17) -----------------------------------------------------------

    def step(
        self,
        now: datetime,
        conditions: Conditions,
        *,
        switch_on: bool,
        heard: Mapping[str, datetime] | None = None,
    ) -> list[Message]:
        """Evaluate every room at ``now``; return the messages, in the order they arose.

        ``heard`` is, for each sensor whose device the controller knows, when it was last heard
        from (section 5.4: Zigbee2MQTT's ``last_seen``, or the newest report of an entity of the
        device); ``switch_on`` is ``switch.cave_window_reminder``.
        """
        self.evaluated = now
        for track in self.tracks.values():
            for sensor in track.sensors():
                moment = (heard or {}).get(sensor.entity_id)
                if moment is not None and (sensor.heard is None or moment > sensor.heard):
                    sensor.heard = moment
            self._evaluate(track, now, conditions, switch_on=switch_on)
        self._release(now, conditions, switch_on=switch_on)
        return self.drain()

    def _evaluate(
        self, track: Track, now: datetime, conditions: Conditions, *, switch_on: bool
    ) -> None:
        moment = now if track.last is None else max(now, track.last)
        if any(self._stale(sensor, moment) for sensor in track.sensors()):
            # W17: nothing left to go on. The opening is dropped without a message, and the
            # readings begin anew once the sensor is heard from again.
            self._end(track, moment)
            track.broken = True
            return
        if any(
            sensor.unknown_since is not None and moment - sensor.unknown_since >= SHORT_GAP
            for sensor in track.sensors()
        ):
            track.broken = True  # W17: from its tenth minute, a break
        if track.broken:
            if track.dew_point() is None:
                return  # no new dew point is held and no opening begins
            self._begin_anew(track, moment)
        if track.begun is None:
            return  # no readings yet
        median = self._median(track, moment)
        level_at, level = track.medians[0]
        warm = moment - track.begun >= MEDIAN_SPAN
        track.warm = warm
        opening = track.opening
        if opening is not None:
            if not warm:
                return  # W17: after a break, judged once the median holds 5 minutes again
            opening.lowest = min(opening.lowest, median)
            if median - opening.lowest >= self.config.guess_recover - _EPSILON:
                self._end(track, moment)  # W15: closed
                track.medians.clear()  # only the reference begins anew, at the closing
                track.lows.clear()
                track.medians.append((moment, median))
            return
        if (
            warm
            and level - median >= self.config.guess_fall - _EPSILON
            and self._from_the_room(track, median, level, level_at)
        ):
            self._begin(track, moment, median, level, level_at, conditions, switch_on=switch_on)

    def _median(self, track: Track, moment: datetime) -> float:
        """W14: the median at ``moment``, recorded among the medians the level is taken from."""
        span = max(moment - MEDIAN_SPAN, track.begun or moment)
        while len(track.held) > 1 and track.held[1][0] <= span:
            track.held.popleft()
        median = weighted_median(tuple(track.held), span, moment)
        medians = track.medians
        while medians and medians[-1][1] <= median:
            medians.pop()  # never the level again while this one is newer and as high
        medians.append((moment, median))
        while medians[0][0] < moment - self.config.guess_within:
            medians.popleft()
        self._remember_low(track, moment, median)
        return median

    def _from_the_room(self, track: Track, median: float, level: float, level_at: datetime) -> bool:
        """W14b: the fall is a window's and not a door's: the median is at least ``guess_below``
        under the lowest median within ``guess_baseline`` before the level, which is the level
        itself when nothing lower came before it, or it has fallen at least ``guess_deep`` from
        the level. The minutes before the level's own are the ones looked at."""
        config = self.config
        if level - median >= config.guess_deep - _EPSILON:
            return True
        level_minute = level_at.replace(second=0, microsecond=0)
        baseline = level
        for minute, low in track.lows:
            if level_at - config.guess_baseline <= minute < level_minute:
                baseline = min(baseline, low)
        return baseline - median >= config.guess_below - _EPSILON

    def _remember_low(self, track: Track, moment: datetime, median: float) -> None:
        """W14b: the lowest median of the minute of ``moment``; older minutes than the level can
        be and the baseline reaches are dropped."""
        lows = track.lows
        minute = moment.replace(second=0, microsecond=0)
        if lows and lows[-1][0] == minute:
            lows[-1] = (minute, min(lows[-1][1], median))
        else:
            lows.append((minute, median))
        oldest = moment - self.config.guess_within - self.config.guess_baseline
        while lows and lows[0][0] < oldest:
            lows.popleft()

    def _begin(
        self,
        track: Track,
        moment: datetime,
        median: float,
        level: float,
        level_at: datetime,
        conditions: Conditions,
        *,
        switch_on: bool,
    ) -> None:
        """W14a and W16: an opening begins; its one notification goes out at once, unless W5
        holds it back or the room's last was less than 30 minutes ago, and never later."""
        room = track.room
        held = held_back(
            self.config, conditions, switch_on=switch_on, room_id=room.id, heating=room.heating
        )
        spaced = track.notified_at is None or moment - track.notified_at >= NOTIFY_SPACING
        wanted = not held and spaced
        waiting = wanted and self._holds_back(track, moment)  # W16a
        notify = wanted and not waiting
        track.opening = Opening(moment, level, level_at, median, notify, waiting)
        if notify:
            self._notify(track, moment, level - median, moment - level_at, conditions)

    def _notify(
        self, track: Track, moment: datetime, fall: float, ago: timedelta, conditions: Conditions
    ) -> None:
        """W16: the notification of the room's opening, named for the room's group (W16a)."""
        track.notified_at = moment
        room = track.room
        self._outbox.append(
            Message(
                room_key(room.id),
                TITLE,
                self.text(room, fall, ago, conditions, self._others(room.id)),
                tv=True,
            )
        )

    # --- Rooms that share their air (W16a) -------------------------------------------------------

    def _group(self, room_id: str) -> tuple[str, ...]:
        """The ids of the other rooms of the room's group, in the order of the group; none when
        the room is in no group."""
        for group in self.config.guess_shared:
            if room_id in group:
                return tuple(other for other in group if other != room_id)
        return ()

    def _others(self, room_id: str) -> tuple[str, ...]:
        """The names of the room's group's other rooms, as the file names them."""
        names = []
        for other in self._group(room_id):
            tracked = self.tracks.get(other)
            names.append(self.names.get(other) or (tracked.room.name if tracked else other))
        return tuple(names)

    def _holds_back(self, track: Track, now: datetime) -> bool:
        """W16a: another room of the room's group has an opening that was notified, or ended one
        less than ``guess_shared_hold`` ago. A held opening holds nobody."""
        hold = self.config.guess_shared_hold
        for other_id in self._group(track.room.id):
            other = self.tracks.get(other_id)
            if other is None:
                continue
            if other.opening is not None and other.opening.notified:
                return True
            if other.ended is not None and now - other.ended < hold:
                return True  # whatever the room's opening is now: only a notified one holds
        return False

    def _release(self, now: datetime, conditions: Conditions, *, switch_on: bool) -> None:
        """W16a: an opening that waits is notified once no other room of its group holds it, in
        the order of the file, so that the first of two released together holds the second. W5 is
        judged only at that moment: if it does not let the notification through then, none is ever
        sent for the opening (as W16 says of one that begins while W5 holds); a short time in which
        it did not, while the opening waited, loses nothing. The spacing of W16 was judged when the
        opening began and still holds. After a break (W17) the opening is judged again only once
        the median holds 5 minutes of readings. The text tells the level before the fall, the
        lowest median since the opening began and the time from the level to now: never a fall
        smaller than the opening's own, whatever the median has done since."""
        for track in self.tracks.values():
            opening = track.opening
            if opening is None or not opening.waiting or track.broken or not track.warm:
                continue
            if self._holds_back(track, now):
                continue
            opening.waiting = False
            room = track.room
            if held_back(
                self.config, conditions, switch_on=switch_on, room_id=room.id, heating=room.heating
            ):
                continue
            opening.notified = True
            self._notify(
                track, now, opening.level - opening.lowest, now - opening.level_at, conditions
            )

    def _end(self, track: Track, at: datetime | None = None) -> None:
        """The opening ends: closed (W15), dropped (W17) or the room no longer guessed for (W20).
        Its notification, if it had one, is removed from the UI; nothing is pushed. ``at`` is the
        time of a closing or a drop: a notified opening goes on holding the group's other rooms
        for ``guess_shared_hold`` from it (W16a); one that was never notified holds nobody, and
        one that waited sends nothing, ever."""
        opening, track.opening = track.opening, None
        if opening is not None and opening.notified:
            self._outbox.append(Message(room_key(track.room.id), TITLE, None))
            if at is not None:
                track.ended = at

    def next_deadline(self, now: datetime) -> datetime | None:
        """The next evaluation: once a minute while a room is guessed for (W14)."""
        if not self.tracks:
            return None
        if self.evaluated is None:
            return now
        return self.evaluated + EVALUATE_EVERY

    # --- The text (W16) ------------------------------------------------------------------------

    @staticmethod
    def text(
        room: GuessRoom,
        fall: float,
        ago: timedelta,
        conditions: Conditions,
        others: Sequence[str] = (),
    ) -> str:
        """W16: the notification of a guessed opening; ``others`` are the names of the other
        rooms of the room's group, which the readings cannot tell from the room itself (W16a)."""
        minutes = int(ago.total_seconds() // 60)
        outside = (
            ""
            if conditions.outdoor is None
            else say("outside", temperature=celsius(conditions.outdoor))
        )
        return say(
            "guess",
            name=room.name,
            fall=Num(fall, ".1f"),
            ago=_minutes(minutes),
            outside=outside,
            ask=ask(others),
        )

    def drain(self) -> list[Message]:
        """The messages not yet handed out: after a reload, the removals of W20."""
        messages, self._outbox = self._outbox, []
        return messages
