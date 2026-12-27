"""The airing reminder: rules A1 to A10 of concept section 5.14.

Pure logic without Home Assistant, as ``mould.py`` and ``window_reminder.py``: every function takes
the time as an argument, so the tests drive simulated time, clock changes included. The feature in
``builtin_features.py`` gives it, at each evaluation, whether someone is home, whether a holiday is
in effect and, only when it is asked, the readings of the moment (:class:`Inputs`); it sends the
message it gets back through ``script.cave_notify`` once for each recipient.

* :func:`outdoor_dew_point` is the outdoor air's dew point by the mould guard's Magnus formula (A2).
* :func:`judge` says which rooms qualify and in which order (A4, A5) and :func:`message` words the
  notification (A7).
* :class:`Airing` follows the day: one judgement at ``time``, the day that waits for someone to
  come home, for a weather warning to end or for a reading until ``catch_up_until``, and what a
  restart and a reload keep (A3, A6, A8, A10).

It sends no command and changes no room, mode or schedule (A9): all it returns is a message.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta, tzinfo
from datetime import time as clock
from typing import Any, Final

from .clock_step import ClockStep
from .language import Joined
from .mould import TEMPERATURE_RANGE, celsius_text, dew_point, open_room, percent_text
from .pollen_line import with_line
from .texts import say
from .window_reminder import Message

TITLE: Final = say("airing_title")
# A7: one notification, ``cave_heating_airing``, which the next day's replaces.
KEY: Final = "airing"
# A2: the dew points are compared with this much tolerance, so that a gap met exactly counts as
# met whatever the last bit of a float says.
_TOLERANCE: Final = 1e-9
# A3: a judgement due at ``time`` that an evaluation reaches this late is still made at ``time``'s
# readings of the moment, also with ``catch_up_until`` equal to ``time``. Later it is not made up.
LATE: Final = timedelta(minutes=5)
# The results ``last`` shows, and the ones that leave the day waiting.
SENT: Final = "sent"
NO_ROOM: Final = "no_room"
HOLIDAY: Final = "holiday"
NOBODY_HOME: Final = "nobody_home"
NO_OUTDOOR_READING: Final = "no_outdoor_reading"
NO_ROOM_READING: Final = "no_room_reading"
FAILED: Final = "failed"
WARM_OUTSIDE: Final = "warm_outside"
WARNING: Final = "warning"
WAITING: Final = "waiting_"
ADVICE: Final = say("airing_advice")


DEFAULT_TIME: Final = clock(8, 0)
DEFAULT_CATCH_UP: Final = clock(11, 0)


@dataclass(frozen=True, slots=True)
class AiringConfig:
    """The ``airing_reminder:`` block of ``heating.yaml``, with its defaults."""

    time: clock = DEFAULT_TIME
    dew_point_gap: float = 3.0  # K
    catch_up_until: clock = DEFAULT_CATCH_UP
    surface_from: float = 70.0  # %
    max_rooms: int = 3
    recipients: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Candidate:
    """What the mould guard knows of one room whose readings are known (A4): its estimated
    surface humidity and dew point, and whether its "Mould risk" notification is in force."""

    id: str
    name: str
    heated: bool
    surface_humidity: float
    dew_point: float
    notified: bool


@dataclass(frozen=True, slots=True)
class Inputs:
    """The readings of one moment: the outdoor dew point (None without it, A2) and every room
    of the guard whose readings are known, in the order of the file with the watched rooms after
    the others."""

    outdoor_dew_point: float | None
    rooms: Sequence[Candidate] = ()
    #: How many rooms that take part have no known reading (M2) now.
    unknown_rooms: int = 0
    #: The finished line about a high day of pollen (U18 of concept section 22.7), or "".
    pollen: object = ""


@dataclass(frozen=True, slots=True)
class Judgement:
    """A clean judgement that airing helps: the rooms named, how many more qualified, the outdoor
    dew point and the highest dew point among the rooms named."""

    named: tuple[Candidate, ...]
    more: int
    outdoor_dew_point: float
    inside_dew_point: float


def outdoor_dew_point(temperature: float | None, humidity: float | None) -> float | None:
    """A2: the outdoor air's dew point, by the guard's formula (M4); None unless both readings are
    there and in range (a temperature outside the formula's, a humidity not above 0 % or above
    100 % is no reading)."""
    if temperature is None or humidity is None:
        return None
    low, high = TEMPERATURE_RANGE
    if not math.isfinite(temperature) or not low <= temperature <= high:
        return None
    if not math.isfinite(humidity) or not 0 < humidity <= 100:
        return None
    return dew_point(temperature, humidity)


def judge(config: AiringConfig, inputs: Inputs) -> Judgement | None:
    """A4 to A6: the rooms that qualify, highest surface humidity first. None when the outdoor
    dew point is not known or no room qualifies.

    A room qualifies when its surface humidity is at least ``surface_from``, its dew point is at
    least ``dew_point_gap`` above the outdoor one, and its "Mould risk" notification is not in
    force (that message tells of it already, M11). Ties keep the order of the rooms given.
    """
    outdoor = inputs.outdoor_dew_point
    if outdoor is None:
        return None
    qualifying = [
        room
        for room in inputs.rooms
        if not room.notified
        and room.surface_humidity >= config.surface_from
        and room.dew_point - outdoor >= config.dew_point_gap - _TOLERANCE
    ]
    if not qualifying:
        return None
    ranked = sorted(qualifying, key=lambda room: -room.surface_humidity)  # stable: ties as given
    named = tuple(ranked[: config.max_rooms])
    return Judgement(
        named=named,
        more=len(ranked) - len(named),
        outdoor_dew_point=outdoor,
        inside_dew_point=max(room.dew_point for room in named),
    )


def message(judgement: Judgement, pollen: object = "") -> Message:
    """A7: the notification, its numbers rounded as the guard rounds them, with the guard's
    button to the first room's page; on a high day of pollen it ends with the line given."""
    rooms = Joined(
        [
            say("airing_room", name=room.name, surface=percent_text(room.surface_humidity))
            for room in judgement.named
        ]
    )
    more = (
        ""
        if not judgement.more
        else say(f"airing_more_{'one' if judgement.more == 1 else 'many'}", more=judgement.more)
    )
    text = say(
        "airing",
        rooms=rooms,
        more=more,
        outdoor=celsius_text(judgement.outdoor_dew_point),
        inside=celsius_text(judgement.inside_dew_point),
        advice=ADVICE,
    )
    first = judgement.named[0]
    return Message(
        KEY, TITLE, with_line(text, pollen), buttons=(open_room(first.id, heated=first.heated),)
    )


def _date(value: object) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


@dataclass(slots=True)
class Last:
    """What the reminder found last, for the switch's attribute ``last`` (concept section 5.14)."""

    day: date
    result: str
    rooms: tuple[str, ...] = ()
    outdoor_dew_point: float | None = None
    inside_dew_point: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "date": self.day.isoformat(),
            "result": self.result,
            "rooms": list(self.rooms),
            "outdoor_dew_point": self.outdoor_dew_point,
            "inside_dew_point": self.inside_dew_point,
        }

    @staticmethod
    def from_dict(data: object) -> Last | None:
        """None when ``data`` cannot be read."""
        if not isinstance(data, dict):
            return None
        day = _date(data.get("date"))
        result = data.get("result")
        rooms = data.get("rooms")
        if day is None or not isinstance(result, str):
            return None

        def number(value: object) -> float | None:
            return (
                float(value)
                if isinstance(value, int | float)
                and not isinstance(value, bool)
                and math.isfinite(value)
                else None
            )

        return Last(
            day,
            result,
            tuple(item for item in rooms if isinstance(item, str))
            if isinstance(rooms, list)
            else (),
            number(data.get("outdoor_dew_point")),
            number(data.get("inside_dew_point")),
        )


@dataclass(slots=True)
class Airing:
    """The day's judgement (A1 to A3, A6, A8); one per controller while the block is configured."""

    config: AiringConfig
    zone: tzinfo
    switch_on: bool = True
    #: The local date of the last judgement, and of a day that waits (A3, A8).
    judged: date | None = None
    waiting: date | None = None
    last: Last | None = None
    #: When the last message was sent: the summer hints wait an hour after it (E7).
    sent_at: datetime | None = None
    #: The time of the previous evaluation of this run; None until the first one after a start.
    _seen: datetime | None = field(default=None, repr=False)
    #: The rooms that take part, for the switch's attribute.
    covered: tuple[str, ...] = ()

    # --- Time ----------------------------------------------------------------------------------

    def _day(self, moment: datetime) -> date:
        return moment.astimezone(self.zone).date()

    def _at(self, day: date, of: clock) -> datetime:
        """``of`` on the local ``day`` as an instant: in a gap of the clock the moment after the
        gap's start, in an ambiguous hour the first (``fold`` 0), so once on any day (A8)."""
        return datetime.combine(day, of, tzinfo=self.zone).astimezone(UTC)

    def time_at(self, day: date) -> datetime:
        return self._at(day, self.config.time)

    def until_at(self, day: date) -> datetime:
        return self._at(day, self.config.catch_up_until)

    # --- Configuration, restart and reload (A8) -------------------------------------------------

    def configure(self, config: AiringConfig, covered: tuple[str, ...], now: datetime) -> None:
        """Take the configuration in effect; the day's state stays. A reload counts as an
        evaluation seen at ``now``, so that a ``time`` moved to a moment just past is not made
        up (A8)."""
        self.config = config
        self.covered = covered
        self._seen = now

    def to_dict(self) -> dict[str, Any]:
        """What the state file keeps (A8)."""
        return {
            "switch": self.switch_on,
            "judged": self.judged.isoformat() if self.judged else None,
            "waiting": self.waiting.isoformat() if self.waiting else None,
            "last": self.last.to_dict() if self.last else None,
            "sent_at": self.sent_at.isoformat() if self.sent_at else None,
        }

    def restore(self, data: object, now: datetime) -> None:
        """Take what the state file kept. Anything that cannot be read is left out, a value at a
        time. A date after today was stored by a clock that was ahead and is dropped, so that it
        cannot hold a day's judgement back."""
        if not isinstance(data, dict):
            return
        if isinstance(data.get("switch"), bool):
            self.switch_on = data["switch"]
        today = self._day(now)
        judged, waiting = _date(data.get("judged")), _date(data.get("waiting"))
        self.judged = judged if judged is not None and judged <= today else None
        self.waiting = waiting if waiting is not None and waiting == today else None
        self.last = Last.from_dict(data.get("last"))
        try:
            sent_at = datetime.fromisoformat(data["sent_at"])
        except KeyError, TypeError, ValueError:
            sent_at = None
        self.sent_at = (
            sent_at if sent_at is not None and sent_at.tzinfo and sent_at <= now else None
        )

    # --- The day (A3, A6) -----------------------------------------------------------------------

    def next_deadline(self, now: datetime) -> datetime | None:
        """When the next judgement is due, and the end of a wait."""
        if not self.switch_on:
            return None
        today = self._day(now)
        moments = [self.time_at(today), self.time_at(today + timedelta(days=1))]
        if self.waiting == today:
            moments.append(self.until_at(today))
        future = [moment for moment in moments if moment > now]
        return min(future) if future else None

    def clock_stepped(self, step: ClockStep) -> None:
        """The clock was set back: the summer hints wait no longer after the last message."""
        step.starts(self, "sent_at")

    def step(
        self,
        now: datetime,
        *,
        home: bool,
        holiday: bool,
        warning: bool = False,
        read: Callable[[], Inputs],
    ) -> Message | None:
        """An evaluation at ``now``: the message to send, or None.

        ``home`` is whether someone is home by row 5's test of section 5.3 (A1); ``holiday``
        whether a holiday is in effect, ``warning`` whether a weather warning is in force, which
        the day waits for (A10). ``read`` gives the readings of the moment and is called
        only when a judgement is made; an exception from it leaves the day waiting (A2): the
        wait is set before it is called.
        """
        previous, self._seen = self._seen, now
        if not self.switch_on:
            return None
        today = self._day(now)
        if self.judged == today:
            self.waiting = None
            return None
        if self.waiting is not None and self.waiting != today:
            self.waiting = None
        time_at, until_at = self.time_at(today), self.until_at(today)
        due = (
            previous is not None
            and previous < time_at <= now
            and now <= max(until_at, time_at + LATE)
            and self.waiting != today
        )
        if not due and self.waiting != today:
            return None
        if not due and now >= until_at:
            # A3: nobody came, or the readings did not return, before ``catch_up_until``.
            self.waiting = None
            if (
                self.last is not None
                and self.last.day == today
                and self.last.result.startswith(WAITING)
            ):
                self.last = Last(today, self.last.result.removeprefix(WAITING))
            return None
        can_wait = now < until_at
        self.waiting = today
        if holiday:
            self._end(today, HOLIDAY)
            return None
        if not home:
            self._wait(today, NOBODY_HOME, can_wait)
            return None
        if warning:
            self._wait(today, WARNING, can_wait)
            return None
        self.last = Last(today, f"{WAITING}{FAILED}")
        inputs = read()
        if inputs.outdoor_dew_point is None:
            self._wait(today, NO_OUTDOOR_READING, can_wait)
            return None
        judgement = judge(self.config, inputs)
        if judgement is None and inputs.unknown_rooms:
            # A3: no room qualifies, but a room that takes part cannot be judged: not a clean
            # read, so the day waits as for a missing outdoor reading.
            self._wait(today, NO_ROOM_READING, can_wait)
            return None
        if judgement is None:
            self._end(today, NO_ROOM, outdoor=inputs.outdoor_dew_point)
            return None
        self._end(
            today,
            SENT,
            rooms=tuple(room.id for room in judgement.named),
            outdoor=judgement.outdoor_dew_point,
            inside=judgement.inside_dew_point,
        )
        self.sent_at = now
        return message(judgement, inputs.pollen)

    def _wait(self, day: date, why: str, can_wait: bool) -> None:
        """The day is not judged: it waits while ``catch_up_until`` is ahead, else it is lost."""
        if can_wait:
            self.last = Last(day, f"{WAITING}{why}")
        else:
            self.waiting = None
            self.last = Last(day, why)

    def _end(
        self,
        day: date,
        result: str,
        *,
        rooms: tuple[str, ...] = (),
        outdoor: float | None = None,
        inside: float | None = None,
    ) -> None:
        """The day is judged: no other judgement counts today (A6)."""
        self.judged = day
        self.waiting = None
        self.last = Last(day, result, rooms, outdoor, inside)

    def turn(self, on: bool, now: datetime) -> None:
        """The switch (A6). Turned off, a day that waits stops waiting; turned on, the evaluations
        missed while off count as seen. So a morning that passed while it was off is not made up,
        also when it is switched on again the same morning."""
        self.switch_on = on
        self._seen = now
        if not on and self.waiting is not None:
            # A day that waited ends: switched on again the same morning it waits no more, and
            # nothing is made up (A6).
            self.waiting = None
            if self.last is not None and self.last.result.startswith(WAITING):
                self.last = Last(self.last.day, self.last.result.removeprefix(WAITING))

    def warm_outside(self, now: datetime) -> None:
        """E7 of concept section 5.15: the morning hint to close the windows went out, so the
        day is not judged any more."""
        today = self._day(now)
        if self.switch_on and self.judged != today:
            self._end(today, WARM_OUTSIDE)

    def shown(self) -> dict[str, Any] | None:
        """The switch's attribute ``last``."""
        return self.last.to_dict() if self.last else None
