"""The learning pre-heat: rules P1 to P12 of concept section 5.9.

Pure logic without Home Assistant, as ``logic.py``, ``summer.py`` and ``insights.py``: every
function takes the time as an argument, so the tests drive simulated days, clock changes included.
The controller in ``runtime.py`` asks it, before each room's decision, whether pre-heat runs
(:meth:`Preheat.plan`, rules P2 and P3), passes the answer to the decision table (P1), tells it
afterwards what the room did (:meth:`Preheat.observe`, P4 and P5), shows what it returns in the
room's ``sensor.cave_<room>_preheat`` (P9), sends the notifications it collects, and stores it in
the state file (P11).

* A room records its warm-ups (:class:`Warmup`, P4): from the moment its reason changes from
  ``eco`` or ``away`` to ``comfort`` or ``preheat`` until its temperature reaches the room's reach
  threshold, or for four hours. What spoils one is discarded with its cause (P5).
* The boiler's night is learnt from warm-ups whose first rise came late (:class:`NoHeat`, P6): a
  room's own no-heat time, and the home's once two rooms show one.
* The model is one median rate per room, in minutes per kelvin, with outliers left out (P7); a
  room is doubtful while its warm-ups do not let it predict (P8).

Times of day (the no-heat times, ``heat_hours``) are minutes after local midnight; a duration of a
warm-up is measured in real time, so a clock change does not stretch or shorten it.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from enum import StrEnum
from typing import Any, Final

from .clock_step import ClockStep
from .language import Joined, Num
from .summer import Notification
from .texts import say

# --- Constants of concept section 5.9 ------------------------------------------------------------

STEP: Final = 0.1  # K: a warm-up records the minute it first reached each step above its start
FIRST_RISE: Final = 0.5  # K above its start: a warm-up's first rise
THERMOSTATS_EXTRA: Final = 0.5  # K more rise on the basis ``thermostats`` (readings in 0.5 K)
REACH_BELOW: Final = 0.2  # K: the reach threshold below the reach level
SHORTFALL_CAP: Final = 1.0  # K: the reach level at most this far below comfort
SHORTFALL_DAYS: Final = 7  # the room's shortfall is the median of its last 7 settled days
SHORTFALL_MIN_DAYS: Final = 3  # until then it is 0
SETTLE_AFTER: Final = timedelta(hours=2)  # a comfort period counts from 2 hours after its start
SETTLED_MIN: Final = timedelta(hours=1)  # a day counts with at least an hour of such time
WARMUP_MAX: Final = timedelta(hours=4)  # not reached after this long
WINDOW_BEFORE: Final = timedelta(minutes=30)  # a window open this long before spoils it
UNKNOWN_MAX: Final = timedelta(minutes=10)  # the temperature unknown for longer spoils it
# The longest time between two readings of a room that counts (P4, P5, P11). The controller
# evaluates every room at least once an hour while the pre-heat is configured (its checkpoint,
# ``PREHEAT_CHECKPOINT`` in ``runtime.py``), and a quiet comfort period may bring no other
# reading, so a running Home Assistant never leaves more than about an hour between two; a
# longer gap is a clock that jumped forward or a host that slept, and counts nothing.
GAP_MAX: Final = timedelta(hours=2)
# A clock behind the day being counted (a start before the time is synced, a step back over
# midnight) counts nothing and completes no day, so that day completes once, when the clock is
# right again. A clock behind for this long, by itself, is taken as right: the day being counted
# completes and the clock's day counts from then on (P4, P11).
BEHIND_MAX: Final = timedelta(days=1)
OUTDOOR_COVERAGE: Final = 0.75  # the outdoor mean counts with values for 3/4 of the warm-up
RATE_MIN: Final = 1.0  # minutes per kelvin; outside these a warm-up is discarded as ``rate``
RATE_MAX: Final = 240.0
NO_HEAT_LATE: Final = 20.0  # minutes later than the usual first rise: ``no_heat``
ROUNDING: Final = 5  # minutes: no-heat times are rounded to 5 minutes
PROBE_EVERY: Final = timedelta(days=14)
PROBE_DEPTH: Final = 30  # minutes before the end of a no-heat time a probe may start
# A room's no-heat time that no ``no_heat`` warm-up has shown for this long gives way to another
# time that two warm-ups showed: its probe found heat, or none came near it (P6).
GIVE_WAY: Final = timedelta(days=28)
# A second warm-up shows the room's other time only within this long of the first (P6).
OTHER_KEPT: Final = timedelta(days=14)
SAMPLES_KEPT: Final = 60
SAMPLE_AGE: Final = timedelta(days=365)
USUAL_MIN: Final = 3  # samples before the usual first rise is their median
MAD_SCALE: Final = 1.4826
OUTLIER_LIMIT: Final = 3.0
DEVIATION_SHARE: Final = 0.1  # the scaled deviation is at least a tenth of the median rate
DEVIATION_MIN: Final = 1.0  # and at least 1 minute per kelvin
SCATTER_LIMIT: Final = 0.5
NOT_REACHED_WINDOW: Final = 12
LATE_AFTER: Final = timedelta(minutes=30)
LATE_COUNT: Final = 3
LATE_CLEAR: Final = 3
NOTIFY_MOVE: Final = 15  # minutes the time from which the radiators heat must move to be told
WARMUPS_SHOWN: Final = 14
PROOFS_KEPT: Final = 1000
DAY_MINUTES: Final = 24 * 60
HALF_DAY: Final = DAY_MINUTES // 2
EPSILON: Final = 1e-6

NOTIFICATION_KEY: Final = "preheat"
TITLE: Final = say("preheat_title")
# What the state file holds is read only within these bounds (P11): nothing real lies outside
# them, and arithmetic on what does could leave the range of a float or of ``date`` and fail at
# every evaluation.
STORED_YEARS: Final = range(2000, 3000)  # of a date
STORED_TEMPERATURE: Final = (-50.0, 100.0)  # °C, and K for a shortfall
STORED_SECONDS: Final = 2 * 24 * 3600.0  # the longest time a value counts
STORED_NEAR: Final = timedelta(days=1)  # a warm-up's moments lie this close to its start


class Basis(StrEnum):
    """What a room's temperature is measured on (P4)."""

    ROOM_SENSOR = "room_sensor"
    THERMOSTATS = "thermostats"


class Result(StrEnum):
    """What became of a warm-up: a sample, ``not_reached``, or the cause of P5 it was discarded
    for, in the order in which P5 checks them. ``outlier`` is a sample that P7 leaves out."""

    SAMPLE = "sample"
    OUTLIER = "outlier"
    NOT_REACHED = "not_reached"
    WINDOW = "window"
    REASON = "reason"
    COMFORT_CHANGED = "comfort_changed"
    THERMOSTAT = "thermostat"
    TEMPERATURE = "temperature"
    STOPPED = "stopped"
    HOME_MODE = "home_mode"
    HEAT_HOURS = "heat_hours"
    NO_HEAT_TIME = "no_heat_time"
    NO_HEAT = "no_heat"
    RATE = "rate"


# P5's causes that a warm-up collects while it runs, in P5's order.
_FLAG_ORDER: Final = (
    Result.WINDOW,
    Result.REASON,
    Result.COMFORT_CHANGED,
    Result.THERMOSTAT,
    Result.TEMPERATURE,
    Result.STOPPED,
    Result.HOME_MODE,
    Result.HEAT_HOURS,
    Result.NO_HEAT_TIME,
)


class State(StrEnum):
    """The state of ``sensor.cave_<room>_preheat`` (P9)."""

    LEARNING = "learning"
    DOUBTFUL = "doubtful"
    WAITING = "waiting"
    PLANNED = "planned"
    PREHEATING = "preheating"
    OFF = "off"


class Doubt(StrEnum):
    """Why a model is doubtful (P8)."""

    SCATTER = "scatter"
    NOT_REACHED = "not_reached"
    LATE = "late"
    LOW_LEVEL = "low_level"


# The doubts that the weak radiator check tells of itself (work package 88, Q9).
_RADIATOR_DOUBTS: Final = frozenset({Doubt.NOT_REACHED, Doubt.LATE, Doubt.LOW_LEVEL})


class Because(StrEnum):
    """Why a ready room waits although a comfort start lies within ``max_lead`` (P9)."""

    WARM = "warm"
    AWAY = "away"
    SUMMER = "summer"
    ROOM_OFF = "room_off"
    HAND = "hand"
    HEAT_HOURS = "heat_hours"
    NO_HEAT = "no_heat"
    NO_TEMPERATURE = "no_temperature"
    BASIS = "basis"
    NO_ROOM_SENSOR = "no_room_sensor"


# The reasons of concept section 5.3 a warm-up begins from and runs in.
_FROM: Final = frozenset({"eco", "away"})
_RUNS_IN: Final = frozenset({"comfort", "preheat"})
COMFORT: Final = "comfort"
PREHEAT: Final = "preheat"
AWAY: Final = "away"
AUTO: Final = "auto"


@dataclass(frozen=True, slots=True)
class PreheatConfig:
    """The ``preheat:`` block of ``heating.yaml``, with its defaults (concept section 5.9)."""

    max_lead: timedelta = timedelta(hours=2)
    dead_time: timedelta = timedelta(minutes=15)
    margin: timedelta = timedelta(minutes=10)
    min_rise: float = 1.0
    min_samples: int = 8
    # When the building's boiler heats, as minutes after local midnight; the start before the end.
    heat_hours: tuple[int, int] | None = None


@dataclass(frozen=True, slots=True)
class RoomSetup:
    """What the configuration says of a room that takes part (P10)."""

    name: str
    # The basis of its model: ``room_sensor`` with a ``temperature_sensor``, else ``thermostats``.
    basis: Basis
    # Pre-heated when ready: with a room sensor, or with ``preheat: true`` set explicitly.
    acts: bool
    # The temperature sensor and the thermostats: a change forgets what the room learnt (P11).
    identity: tuple[str, ...]
    # The room has ``full_warmup: true`` (section 5.13): its warm-ups are faster than without (P7).
    full_warmup: bool = False


@dataclass(frozen=True, slots=True)
class Situation:
    """What a room's plan is made from, read before its decision (P2, P3)."""

    # The room's schedule entity: its state, and while ``off`` its ``next_event``.
    schedule: str | None
    next_comfort: datetime | None
    temperature: float | None
    basis: Basis | None
    comfort: float
    summer: bool = False  # the home mode is ``off``
    away: bool = False  # row 5: the home mode ``away`` or nobody home past the away delay
    room_off: bool = False
    override: bool = False  # an override is in effect (temperature, preset or dial)


@dataclass(frozen=True, slots=True)
class Observation:
    """What a room did, after its decision: what a warm-up is recorded from (P4, P5)."""

    reason: str
    temperature: float | None
    basis: Basis | None
    comfort: float
    window_open: bool  # an entity of ``windows`` or ``window_detection`` on, or the pause
    thermostats_ok: bool  # none unresponsive, blocked, held, unavailable or missing
    confirmed: bool  # every thermostat confirmed what is wanted of it (section 5.5)
    home_mode: str
    outdoor: float | None
    schedule_on: bool  # and the room not away, also where ``heat_while_away`` warms it (P4)
    full: bool = False  # the thermostats are sent the full target (section 5.13)


@dataclass(frozen=True, slots=True)
class Plan:
    """Where the pre-heat stands for a room: what ``sensor.cave_<room>_preheat`` shows (P9)."""

    state: State
    because: str | None = None
    next_comfort: datetime | None = None
    start: datetime | None = None
    lead: float | None = None  # minutes
    earliest_start: datetime | None = None
    runs: bool = False


# --- Times of day --------------------------------------------------------------------------------


def minute_of_day(moment: datetime, zone: tzinfo) -> float:
    """Minutes after local midnight, with the seconds as a fraction."""
    local = moment.astimezone(zone)
    return local.hour * 60 + local.minute + local.second / 60 + local.microsecond / 60e6


def rel(minute: float, other: float) -> float:
    """Signed minutes from ``other`` to ``minute`` as times of day, within half a day."""
    return (minute - other + HALF_DAY) % DAY_MINUTES - HALF_DAY


def inside(minute: float, start: float, end: float) -> bool:
    """Whether a time of day lies in ``[start, end)``, which may span midnight."""
    length = (end - start) % DAY_MINUTES
    return length > 0 and (minute - start) % DAY_MINUTES < length


def overlaps(start: float, end: float, other_start: float, other_end: float) -> bool:
    """Whether two times of day ``[start, end)`` share a moment or touch."""
    return (
        inside(other_start, start, end)
        or inside(start, other_start, other_end)
        or (other_start - end) % DAY_MINUTES == 0
        or (start - other_end) % DAY_MINUTES == 0
    )


def down5(minute: float) -> int:
    """A time of day rounded down to 5 minutes."""
    return int(math.floor(minute / ROUNDING + EPSILON) * ROUNDING) % DAY_MINUTES


def up5(minute: float) -> int:
    """A time of day rounded up to 5 minutes."""
    return int(math.ceil(minute / ROUNDING - EPSILON) * ROUNDING) % DAY_MINUTES


def clock(minute: float) -> str:
    """``HH:MM``."""
    whole = round(minute) % DAY_MINUTES
    return f"{whole // 60:02d}:{whole % 60:02d}"


def at_minute(day: date, minute: float, zone: tzinfo) -> datetime:
    """The moment of a local time of day on a local date, in UTC."""
    whole = round(minute) % DAY_MINUTES
    local = datetime.combine(day, time(whole // 60, whole % 60), tzinfo=zone)
    return local.astimezone(UTC)


def next_at_minute(moment: datetime, minute: float, zone: tzinfo) -> datetime:
    """The first moment at or after ``moment`` whose local time of day is ``minute``."""
    day = moment.astimezone(zone).date()
    found = at_minute(day, minute, zone)
    while found < moment - timedelta(seconds=1):
        day += timedelta(days=1)
        found = at_minute(day, minute, zone)
    return found


def parse_heat_hours(text: str) -> tuple[int, int] | None:
    """``"HH:MM-HH:MM"`` as minutes after midnight, the start before the end; or ``None``."""
    parts = text.strip().split("-")
    if len(parts) != 2:
        return None
    minutes: list[int] = []
    for part in parts:
        pieces = part.strip().split(":")
        if len(pieces) != 2 or not all(piece.isdigit() and len(piece) == 2 for piece in pieces):
            return None
        hours, mins = int(pieces[0]), int(pieces[1])
        if hours > 24 or mins > 59 or (hours == 24 and mins):
            return None
        minutes.append(hours * 60 + mins)
    if minutes[0] >= minutes[1]:
        return None
    return minutes[0], minutes[1]


# --- A warm-up (P4, P5) --------------------------------------------------------------------------


@dataclass(slots=True)
class Warmup:
    """One warm-up of a room, from its start to reached or not reached (P4)."""

    start: datetime
    comfort_start: datetime | None  # the comfort start it served; none when someone came home
    t0: float
    comfort: float
    basis: Basis
    preheat: bool  # a pre-heat began it, before its comfort start
    came_home: bool  # it began because someone came home
    probe: bool = False
    on_time: bool = False
    after_no_heat: bool = False  # a pre-heat begun at or after the end of a no-heat time
    steps: dict[int, float] = field(default_factory=dict)  # 0.1 K steps -> seconds after start
    confirmed: datetime | None = None
    first_rise: datetime | None = None
    outdoor_sum: float = 0.0
    outdoor_seconds: float = 0.0
    unknown_seconds: float = 0.0
    flags: set[str] = field(default_factory=set)
    ended: datetime | None = None
    reached: datetime | None = None
    result: str | None = None
    tracking: bool = True  # still recording steps, so that a changed reach level judges it again
    full: bool = False  # the full target was sent in it (section 5.13)

    def minutes_to(self, threshold: float) -> float | None:
        """Minutes from its start until it first reached ``threshold``, or ``None``."""
        rise = threshold - self.t0
        if rise <= EPSILON:
            return 0.0
        step = max(1, math.ceil(rise / STEP - EPSILON))
        seconds = self.steps.get(step)
        return None if seconds is None else seconds / 60

    def rate(self, threshold: float, dead_time: float) -> float | None:
        """Minutes per kelvin: minutes to ``threshold`` less ``dead_time``, per kelvin of rise."""
        rise = threshold - self.t0
        if rise < STEP - EPSILON:
            return None
        minutes = self.minutes_to(threshold)
        if minutes is None:
            return None
        return (minutes - dead_time) / rise

    def first_rise_minutes(self) -> float | None:
        """Minutes from the thermostats' confirmation to its first rise (P4)."""
        if self.first_rise is None:
            return None
        confirmed = self.confirmed if self.confirmed is not None else self.start
        return max((self.first_rise - confirmed).total_seconds() / 60, 0.0)

    def outdoor(self) -> float | None:
        """The time-weighted outdoor mean over it, where values covered 3/4 of it."""
        if self.ended is None:
            return None
        length = (self.ended - self.start).total_seconds()
        if length <= 0 or self.outdoor_seconds < OUTDOOR_COVERAGE * length:
            return None
        return self.outdoor_sum / self.outdoor_seconds

    def to_dict(self) -> dict[str, Any]:
        """For the state file."""
        stored: dict[str, Any] = {
            "start": self.start.isoformat(),
            "comfort_start": _iso(self.comfort_start),
            "t0": self.t0,
            "comfort": self.comfort,
            "basis": self.basis.value,
            "preheat": self.preheat,
            "came_home": self.came_home,
            "probe": self.probe,
            "on_time": self.on_time,
            "after_no_heat": self.after_no_heat,
            "steps": {str(key): round(value, 1) for key, value in sorted(self.steps.items())},
            "confirmed": _iso(self.confirmed),
            "first_rise": _iso(self.first_rise),
            "outdoor": [round(self.outdoor_sum, 2), round(self.outdoor_seconds, 1)],
            "unknown": round(self.unknown_seconds, 1),
            "flags": sorted(self.flags),
            "ended": _iso(self.ended),
            "reached": _iso(self.reached),
            "result": self.result,
            "tracking": self.tracking,
        }
        if self.full:
            stored["full"] = True
        return stored

    @classmethod
    def from_dict(cls, data: object) -> Warmup | None:
        """A stored warm-up; ``None`` when it cannot be read."""
        if not isinstance(data, Mapping):
            return None
        start = _parse(data.get("start"))
        t0 = _within(data.get("t0"), *STORED_TEMPERATURE)
        comfort = _within(data.get("comfort"), *STORED_TEMPERATURE)
        basis = _basis(data.get("basis"))
        if start is None or t0 is None or comfort is None or basis is None:
            return None
        if start.year not in STORED_YEARS:
            return None
        steps: dict[int, float] = {}
        stored = data.get("steps")
        if isinstance(stored, Mapping):
            for key, value in stored.items():
                step = _whole(key)
                seconds = _number(value)
                if (
                    step is not None
                    and 0 < step * STEP <= STORED_TEMPERATURE[1] - STORED_TEMPERATURE[0]
                    and seconds is not None
                    and 0 <= seconds <= WARMUP_MAX.total_seconds()
                ):
                    steps[step] = seconds
        outdoor = [_number(value) for value in _items(data.get("outdoor"))]
        outdoor_sum, outdoor_seconds = 0.0, 0.0
        if len(outdoor) == 2 and outdoor[0] is not None and outdoor[1] is not None:
            low, high = STORED_TEMPERATURE
            if 0 < outdoor[1] <= STORED_SECONDS and low <= outdoor[0] / outdoor[1] <= high:
                outdoor_sum, outdoor_seconds = outdoor[0], outdoor[1]
        result = data.get("result")

        def near(key: str) -> datetime | None:
            moment = _parse(data.get(key))
            return moment if moment is not None and abs(moment - start) <= STORED_NEAR else None

        return cls(
            start=start,
            comfort_start=near("comfort_start"),
            t0=t0,
            comfort=comfort,
            basis=basis,
            preheat=data.get("preheat") is True,
            came_home=data.get("came_home") is True,
            probe=data.get("probe") is True,
            on_time=data.get("on_time") is True,
            after_no_heat=data.get("after_no_heat") is True,
            steps=steps,
            confirmed=near("confirmed"),
            first_rise=near("first_rise"),
            outdoor_sum=outdoor_sum,
            outdoor_seconds=outdoor_seconds,
            unknown_seconds=_within(data.get("unknown"), 0.0, STORED_SECONDS) or 0.0,
            flags={flag for flag in _items(data.get("flags")) if flag in _FLAG_ORDER},
            ended=near("ended"),
            reached=near("reached"),
            result=result if isinstance(result, str) else None,
            tracking=data.get("tracking") is True,
            full=data.get("full") is True,
        )


# --- The boiler's night (P6) ---------------------------------------------------------------------


@dataclass(slots=True)
class NoHeat:
    """A room's own no-heat time: times of day, minutes after local midnight (P6)."""

    start: int
    end: int | None  # None: shown only with an end at or after the comfort start, once
    last_shown: date
    probe_due: date
    long_end: int | None = None  # an end at or after the comfort start, shown on one morning
    probed_on: date | None = None
    # The last day a ``no_heat`` warm-up showed it; a heat arrival that shortened it since does
    # not count (``last_shown`` does). None in a state file from before it was kept: then
    # ``last_shown`` stands for it.
    late_shown: date | None = None

    def to_dict(self) -> dict[str, Any]:
        """For the state file."""
        return {
            "start": self.start,
            "end": self.end,
            "last_shown": self.last_shown.isoformat(),
            "probe_due": self.probe_due.isoformat(),
            "long_end": self.long_end,
            "probed_on": self.probed_on.isoformat() if self.probed_on else None,
            "late_shown": self.late_shown.isoformat() if self.late_shown else None,
        }

    def shown_late(self) -> date:
        """The last day a ``no_heat`` warm-up showed it, as near as the state file knows."""
        return self.late_shown if self.late_shown is not None else self.last_shown

    @classmethod
    def from_dict(cls, data: object) -> NoHeat | None:
        """A stored no-heat time; ``None`` when it cannot be read."""
        if not isinstance(data, Mapping):
            return None
        start = _minute(data.get("start"))
        last_shown = _date(data.get("last_shown"))
        probe_due = _date(data.get("probe_due"))
        if start is None or last_shown is None or probe_due is None:
            return None
        end = _minute(data.get("end"))
        long_end = _minute(data.get("long_end"))
        if end is None and long_end is None:
            return None
        return cls(
            start=start,
            end=end,
            last_shown=last_shown,
            probe_due=probe_due,
            long_end=long_end,
            probed_on=_date(data.get("probed_on")),
            late_shown=_date(data.get("late_shown")),
        )


@dataclass(frozen=True, slots=True)
class Proof:
    """Heat shown by a warm-up: its day, the time of day it began and its heat arrival (P6)."""

    day: date
    begun: float
    arrival: int


@dataclass(frozen=True, slots=True)
class Interval:
    """A no-heat time that applies, as times of day, with whether it is due for a probe."""

    start: int
    end: int
    due: bool
    home: bool  # the home's, not the room's own


# --- The pre-heat that runs ----------------------------------------------------------------------


@dataclass(slots=True)
class Run:
    """A pre-heat that runs (P2), kept across a restart (P11)."""

    comfort_start: datetime
    started: datetime
    probe: bool
    on_time: bool
    probed: tuple[bool, ...] = ()  # which no-heat times it probes: own, home

    def to_dict(self) -> dict[str, Any]:
        """For the state file."""
        return {
            "comfort_start": self.comfort_start.isoformat(),
            "started": self.started.isoformat(),
            "probe": self.probe,
            "on_time": self.on_time,
            "probed": list(self.probed),
        }

    @classmethod
    def from_dict(cls, data: object) -> Run | None:
        """A stored pre-heat; ``None`` when it cannot be read."""
        if not isinstance(data, Mapping):
            return None
        comfort_start = _parse(data.get("comfort_start"))
        started = _parse(data.get("started"))
        if comfort_start is None or started is None:
            return None
        return cls(
            comfort_start,
            started,
            data.get("probe") is True,
            data.get("on_time") is True,
            tuple(item is True for item in _items(data.get("probed"))[:2]),
        )


@dataclass(frozen=True, slots=True)
class Model:
    """A room's model (P7): its rate, the scaled deviation of what remains, and how many."""

    rate: float | None
    deviation: float | None
    median: float | None
    samples: int
    outliers: frozenset[int]  # ids of the samples left out

    @property
    def scatter(self) -> float | None:
        """The scaled deviation as a share of the median rate."""
        if self.deviation is None or not self.median:
            return None
        return self.deviation / self.median


# --- One room ------------------------------------------------------------------------------------


@dataclass(slots=True)
class RoomPreheat:
    """What a room keeps: its warm-ups, shortfalls, no-heat time and notifications."""

    setup: RoomSetup
    warmups: list[Warmup] = field(default_factory=list)  # completed, the last WARMUPS_SHOWN
    samples: list[Warmup] = field(default_factory=list)  # the last SAMPLES_KEPT samples
    history: list[str] = field(default_factory=list)  # sample or not_reached, the last 12
    running: Warmup | None = None
    shortfalls: list[float] = field(default_factory=list)  # the last 7 settled days
    day: date | None = None
    day_hist: dict[int, float] = field(default_factory=dict)  # 0.1 K of shortfall -> seconds
    comfort_since: datetime | None = None
    last: Observation | None = None
    last_at: datetime | None = None
    window_at: datetime | None = None  # the last moment a window was open
    # The first reading on a day before ``day`` since the clock was last on it (BEHIND_MAX);
    # not stored: a restart starts it again.
    behind_since: datetime | None = None
    own: NoHeat | None = None
    # The time the last ``no_heat`` warm-up showed that did not overlap ``own``; it applies to
    # nothing, and a second one there within 14 days may take the place of ``own`` (P6).
    other: NoHeat | None = None
    late_list: list[bool] = field(default_factory=list)
    late: bool = False
    since_late: int = 0
    run: Run | None = None
    held_for: datetime | None = None  # an override holds pre-heat off for this comfort start
    held_back: datetime | None = None  # P3 held back a due pre-heat for this comfort start
    plan: Plan = field(default_factory=lambda: Plan(State.LEARNING))
    next_comfort: datetime | None = None
    doubt: Doubt | None = None
    ready_told: bool = False
    doubt_told: Doubt | None = None
    told_end: int | None = None  # the time from which the radiators heat, as last told
    # The usual first rise as last taken from at least 3 samples that count for it (P6).
    usual: float | None = None
    revision: int = 0  # counts every change of what the sensor's attributes show
    cache: tuple[tuple[Any, ...], Model] | None = None


def _iso(moment: datetime | None) -> str | None:
    return moment.isoformat() if moment is not None else None


def _parse(value: object) -> datetime | None:
    """A stored moment with its time zone; ``None`` otherwise. Where it is read, it is bounded:
    a warm-up's start by ``STORED_YEARS``, its other moments by its start, and what matters only
    near a start (a window, a comfort period, a pre-heat that runs, a hold) by the start of Home
    Assistant."""
    if isinstance(value, datetime):
        moment = value
    elif isinstance(value, str):
        try:
            moment = datetime.fromisoformat(value)
        except ValueError:
            return None
    else:
        return None
    if moment.tzinfo is None:
        return None
    try:
        return moment.astimezone(UTC)
    except OverflowError, ValueError:  # beyond the first or last day of datetime's range
        return None


def _median(values: Sequence[float]) -> float:
    return float(statistics.median(values))


def _scaled_deviation(values: Sequence[float], median: float) -> float:
    """P7: 1.4826 times the median absolute difference from the median, at least a tenth of the
    median and at least 1 minute per kelvin."""
    mad = _median([abs(value - median) for value in values]) * MAD_SCALE
    return max(mad, DEVIATION_SHARE * median, DEVIATION_MIN)


class Preheat:
    """The pre-heat of every room that takes part (concept section 5.9)."""

    def __init__(
        self,
        config: PreheatConfig,
        zone: tzinfo,
        check: timedelta = timedelta(minutes=5),
    ) -> None:
        """``check`` is ``preheat_check`` of the ``timing:`` block (P2)."""
        self.config = config
        self.zone = zone
        self.check = check
        self.rooms: dict[str, RoomPreheat] = {}
        self.switch_on = False
        self.proofs: list[Proof] = []
        self.home_next: date | None = None  # the home's next probe after one rose in time
        self.home_next_basis: date | None = None  # the newest last_shown it was set against
        self.home_probed_on: date | None = None
        self.started = True  # False while Home Assistant is still starting
        # Whether a room's "doubtful" for its radiator waits (work package 88, Q9).
        self.quiet: Callable[[str], bool] = lambda _room_id: False
        self._notes: list[Notification] = []
        self._no_heat_due = False

    # --- Configuration (P10, P11) ---------------------------------------------------------------

    def configure(
        self,
        config: PreheatConfig,
        rooms: Mapping[str, RoomSetup],
        check: timedelta | None = None,
    ) -> None:
        """The configuration in effect: rooms that stay keep what they learnt, unless their
        temperature sensor or thermostats changed; rooms that left forget it (P10, P11)."""
        self.config = config
        if check is not None:
            self.check = check
        kept: dict[str, RoomPreheat] = {}
        for room_id, setup in rooms.items():
            old = self.rooms.get(room_id)
            if old is not None and old.setup.identity == setup.identity:
                old.setup = setup
                kept[room_id] = old
            else:
                kept[room_id] = RoomPreheat(setup)
        self.rooms = kept
        self._no_heat_due = True

    def set_switch(self, on: bool) -> None:
        """``switch.cave_preheat``; off ends every pre-heat that runs (P10)."""
        self.switch_on = on
        if not on:
            for room in self.rooms.values():
                room.run = None

    # --- Reach level and model (P4, P7, P8) -----------------------------------------------------

    def shortfall(self, room: RoomPreheat) -> float:
        """The room's shortfall, before the cap (P4): 0 until 3 settled days exist."""
        if len(room.shortfalls) < SHORTFALL_MIN_DAYS:
            return 0.0
        return max(0.0, _median(room.shortfalls[-SHORTFALL_DAYS:]))

    def reach_level(self, room: RoomPreheat, comfort: float) -> float:
        """The comfort temperature now less the room's shortfall, capped at 1.0 K (P4)."""
        return comfort - min(self.shortfall(room), SHORTFALL_CAP)

    def threshold(self, room: RoomPreheat, comfort: float) -> float:
        """The reach threshold: the reach level less 0.2 K."""
        return self.reach_level(room, comfort) - REACH_BELOW

    def _comfort(self, room: RoomPreheat) -> float | None:
        if room.last is not None:
            return room.last.comfort
        if room.running is not None:
            return room.running.comfort
        return None

    def _dead(self) -> float:
        return self.config.dead_time.total_seconds() / 60

    def model(self, room: RoomPreheat, now: datetime, comfort: float | None = None) -> Model:
        """The room's rate from its samples on its basis, outliers left out (P7)."""
        comfort = comfort if comfort is not None else self._comfort(room)
        if comfort is None:
            return Model(None, None, None, 0, frozenset())
        threshold = self.threshold(room, comfort)
        dead = self._dead()
        key = (
            room.revision,
            round(threshold, 6),
            dead,
            self.config.min_samples,
            now.date(),
            room.setup.full_warmup,
        )
        if room.cache is not None and room.cache[0] == key:
            return room.cache[1]
        model = self._model(room.samples, room.setup.basis, now, threshold, dead)
        if not room.setup.full_warmup and any(sample.full for sample in room.samples):
            # The full target was switched off again: what it made faster would start the room
            # too late, once enough warm-ups without it are known.
            slower = [sample for sample in room.samples if not sample.full]
            without = self._model(slower, room.setup.basis, now, threshold, dead)
            if without.rate is not None:
                model = without
        room.cache = (key, model)
        return model

    def _model(
        self,
        samples: Sequence[Warmup],
        basis: Basis,
        now: datetime,
        threshold: float,
        dead: float,
    ) -> Model:
        rated: list[tuple[int, float]] = []
        for sample in samples:
            if sample.basis is not basis or now - sample.start > SAMPLE_AGE:
                continue
            rate = sample.rate(threshold, dead)
            if rate is not None and RATE_MIN <= rate <= RATE_MAX:
                rated.append((id(sample), rate))
        if not rated:
            return Model(None, None, None, 0, frozenset())
        rates = [rate for _id, rate in rated]
        median = _median(rates)
        scale = _scaled_deviation(rates, median)
        kept = [(key, rate) for key, rate in rated if abs(rate - median) <= OUTLIER_LIMIT * scale]
        outliers = frozenset(
            key for key, rate in rated if abs(rate - median) > OUTLIER_LIMIT * scale
        )
        kept_rates = [rate for _key, rate in kept]
        kept_median = _median(kept_rates)
        deviation = _scaled_deviation(kept_rates, kept_median)
        ready = len(kept_rates) >= self.config.min_samples
        return Model(
            kept_median if ready else None, deviation, kept_median, len(kept_rates), outliers
        )

    def _doubt(self, room: RoomPreheat, now: datetime) -> Doubt | None:
        """The first cause of P8 that holds."""
        model = self.model(room, now)
        if (
            model.samples >= self.config.min_samples
            and model.scatter is not None
            and model.scatter > SCATTER_LIMIT
        ):
            return Doubt.SCATTER
        recent = room.history[-NOT_REACHED_WINDOW:]
        if recent and 3 * recent.count(Result.NOT_REACHED) > len(recent):
            return Doubt.NOT_REACHED
        if room.late:
            return Doubt.LATE
        if self.shortfall(room) > SHORTFALL_CAP + EPSILON:
            return Doubt.LOW_LEVEL
        return None

    def ready(self, room_id: str, now: datetime) -> bool:
        """Whether the room's model is ready and not doubtful."""
        room = self.rooms[room_id]
        return self.model(room, now).rate is not None and room.doubt is None

    def usual_first_rise(self, room: RoomPreheat) -> float:
        """The median first rise of samples begun at a comfort start or after a no-heat time,
        never below ``dead_time`` (P6). While fewer than 3 such samples are kept, the value last
        taken from at least 3 holds: once pre-heat acts every new sample is a pre-heat, and a
        room that fell back to ``dead_time`` would take its own slow radiator for the boiler's
        night. ``dead_time`` while it never had 3."""
        rises = [
            minutes
            for sample in room.samples
            if sample.basis is room.setup.basis
            and (not sample.preheat or sample.after_no_heat)
            and (minutes := sample.first_rise_minutes()) is not None
        ]
        if len(rises) >= USUAL_MIN:
            room.usual = _median(rises)
        dead = self._dead()
        return dead if room.usual is None else max(dead, room.usual)

    # --- No-heat times (P6) ---------------------------------------------------------------------

    def _capped(self, start: int, end: int, since: date) -> int | None:
        """A no-heat time's end after the heat arrivals shown inside it since ``since``; ``None``
        once one is at or before its start (forgotten)."""
        for proof in self.proofs:
            if proof.day < since:
                continue
            if not (inside(proof.begun, start, end) or inside(proof.arrival, start, end)):
                continue
            if rel(proof.arrival, start) <= 0:
                return None
            if rel(proof.arrival, end) < 0:
                end = proof.arrival
        return end

    def own_time(self, room: RoomPreheat) -> tuple[int, int] | None:
        """The room's own no-heat time as it applies, or ``None``."""
        own = room.own
        if own is None or own.end is None:
            return None
        end = self._capped(own.start, own.end, own.last_shown)
        if end is None or rel(end, own.start) <= 0:
            return None
        return own.start, end

    def home_time(self) -> tuple[int, int, date] | None:
        """The home's no-heat time, once two rooms have one at the same time of day: of the
        rooms' own times that overlap, the earliest start to the earliest end, and the newest
        day one of them was shown (P6). Where several groups overlap, the one of the most rooms,
        then the earliest; so the order of the rooms changes nothing."""
        owns = [
            (room.own, times)
            for room in self.rooms.values()
            if room.own is not None and (times := self.own_time(room)) is not None
        ]
        best: tuple[tuple[int, int, int, int], int, int, date] | None = None
        for _own, (anchor, anchor_end) in owns:
            group = [
                (own, times)
                for own, times in owns
                if overlaps(anchor, anchor_end, times[0], times[1])
            ]
            if len(group) < 2:
                continue
            start = min((times[0] for _own, times in group), key=lambda s: rel(s, anchor))
            end = min((times[1] for _own, times in group), key=lambda e: rel(e, anchor))
            newest = max(own.last_shown for own, _times in group)
            key = (-len(group), start, end, -newest.toordinal())
            if best is None or key < best[0]:
                best = (key, start, end, newest)
        if best is None:
            return None
        _key, start, end, newest = best
        capped = self._capped(start, end, newest)
        if capped is None or rel(capped, start) <= 0:
            return None
        return start, capped, newest

    def home_probe_due(self, newest: date) -> date:
        """When the home's no-heat time is probed next."""
        if self.home_next is not None and self.home_next_basis == newest:
            return self.home_next
        return newest + PROBE_EVERY

    def times_for(self, room: RoomPreheat, today: date) -> list[Interval]:
        """The no-heat times that apply to a room: its own and the home's."""
        found: list[Interval] = []
        own = self.own_time(room)
        if own is not None and room.own is not None:
            due = today >= room.own.probe_due and room.own.probed_on != today
            found.append(Interval(own[0], own[1], due, home=False))
        home = self.home_time()
        if home is not None:
            due = today >= self.home_probe_due(home[2]) and self.home_probed_on != today
            found.append(Interval(home[0], home[1], due, home=True))
        return found

    def no_heat_shown(self, room_id: str, today: date) -> list[str]:
        """The attribute ``no_heat``: the no-heat times that apply, ``HH:MM-HH:MM``."""
        room = self.rooms[room_id]
        shown = [f"{clock(i.start)}-{clock(i.end)}" for i in self.times_for(room, today)]
        return list(dict.fromkeys(shown))  # the room's own and the home's may be the same

    # --- Planning (P2, P3) ----------------------------------------------------------------------

    def _move(
        self, start: datetime, room: RoomPreheat
    ) -> tuple[datetime, bool, str | None, list[Interval], bool]:
        """Move a start out of the time before ``heat_hours`` and out of the no-heat times that
        apply; a probe may start up to 30 minutes before their end. Returns the start, whether
        it moved, what moved it last, the times, and whether it probes."""
        today = start.astimezone(self.zone).date()
        times = self.times_for(room, today)
        probing = any(interval.due for interval in times)
        moved = False
        cause: str | None = None
        hours = self.config.heat_hours
        if hours is not None:
            minute = minute_of_day(start, self.zone)
            if minute < hours[0] - EPSILON:
                start = next_at_minute(start, hours[0], self.zone)
                moved, cause = True, Because.HEAT_HOURS
            elif minute >= hours[1] - EPSILON:
                start = next_at_minute(start + timedelta(minutes=1), hours[0], self.zone)
                moved, cause = True, Because.HEAT_HOURS
        again = True
        while again:
            again = False
            for interval in times:
                limit = interval.end - PROBE_DEPTH if probing else interval.end
                if rel(limit, interval.start) < 0:
                    # Shorter than 30 minutes: a probe may start anywhere in it, and nothing
                    # outside it moves (the time from its start back to the limit is no part of it).
                    limit = interval.start
                minute = minute_of_day(start, self.zone)
                if inside(minute, interval.start, limit) and rel(limit, minute) > EPSILON:
                    start = next_at_minute(start, limit, self.zone)
                    moved, cause, again = True, Because.NO_HEAT, True
        probe = probing and any(
            inside(minute_of_day(start, self.zone), i.start, i.end) for i in times
        )
        return start, moved, cause, times, probe

    def _earliest(self, room: RoomPreheat, comfort_start: datetime) -> datetime | None:
        """The learned earliest useful start before a comfort start: where the no-heat times that
        apply, and the time before ``heat_hours``, end (P6)."""
        today = comfort_start.astimezone(self.zone).date()
        ends: list[datetime] = []
        lead = self.config.max_lead
        for interval in self.times_for(room, today):
            ends.append(next_at_minute(comfort_start - lead, interval.end, self.zone))
        if self.config.heat_hours is not None:
            ends.append(next_at_minute(comfort_start - lead, self.config.heat_hours[0], self.zone))
        before = [end for end in ends if end <= comfort_start]
        return max(before) if before else None

    def plan(self, room_id: str, now: datetime, situation: Situation) -> bool:
        """Whether pre-heat runs for the room now (P2, P3); keeps what the sensor shows."""
        room = self.rooms.get(room_id)
        if room is None:
            return False
        # Every moment in UTC: arithmetic on a local time is wall-clock arithmetic, which a
        # clock change would get wrong.
        now = now.astimezone(UTC)
        comfort_start = (
            situation.next_comfort.astimezone(UTC)
            if situation.schedule == "off" and situation.next_comfort is not None
            else None
        )
        if comfort_start is not None and comfort_start <= now:
            comfort_start = None
        room.next_comfort = comfort_start
        lead_limit = self.config.max_lead
        within = comfort_start is not None and comfort_start - now <= lead_limit
        if situation.override and within:
            # P3: an override in effect within max_lead of a comfort start holds pre-heat off
            # until that start; one that ended before then holds nothing.
            room.held_for = comfort_start
        if room.held_for is not None and now >= room.held_for:
            room.held_for = None
        if room.held_back is not None and now >= room.held_back:
            room.held_back = None
        blocked = self._blocked(room, situation)
        run = room.run
        if run is not None:
            ends = (
                situation.schedule == "on"
                or now >= run.comfort_start + self.check
                or blocked is not None
                or not self.switch_on
            )
            if not ends and now < run.comfort_start:
                if comfort_start is None or comfort_start - now > lead_limit:
                    ends = True  # next_event disappeared or moved beyond max_lead
                elif comfort_start != run.comfort_start:
                    run.comfort_start = comfort_start
            if ends:
                room.run = None
                run = None
        model = self.model(room, now, situation.comfort)
        doubt = room.doubt if model.rate is not None else None
        if run is not None:
            room.plan = Plan(
                State.PREHEATING,
                None,
                run.comfort_start,
                run.started,
                (run.comfort_start - run.started).total_seconds() / 60,
                self._earliest(room, run.comfort_start),
                runs=True,
            )
            return True
        if model.rate is None:
            room.plan = Plan(State.LEARNING, None, comfort_start)
            return False
        if doubt is not None:
            room.plan = Plan(State.DOUBTFUL, doubt.value, comfort_start)
            return False
        if comfort_start is None or not within:
            state = State.OFF if not self.switch_on else State.WAITING
            room.plan = Plan(
                state,
                None,
                comfort_start,
                earliest_start=self._earliest(room, comfort_start) if comfort_start else None,
            )
            return False
        earliest = self._earliest(room, comfort_start)
        start, lead, cause, on_time, probe, probed = self._start(
            room, now, comfort_start, situation
        )
        because: str | None = None
        if blocked is not None:
            because = blocked
        elif start is None:
            because = cause or Because.WARM
        elif not room.setup.acts:
            because = Because.NO_ROOM_SENSOR
        if not self.switch_on:
            room.plan = Plan(State.OFF, None, comfort_start, start, lead, earliest)
            return False
        if because is not None or start is None:
            if start is not None and now >= start and because != Because.NO_ROOM_SENSOR:
                room.held_back = comfort_start  # P3 held a due pre-heat back: not on time
            room.plan = Plan(State.WAITING, because, comfort_start, start, lead, earliest)
            return False
        if now < start:
            room.plan = Plan(State.PLANNED, None, comfort_start, start, lead, earliest)
            return False
        late_start = now - start > self.check
        room.run = Run(
            comfort_start,
            now,
            probe,
            on_time and not late_start and room.held_back != comfort_start,
            probed,
        )
        today = now.astimezone(self.zone).date()
        if probe and room.own is not None and probed and probed[0]:
            room.own.probed_on = today
        if probe and len(probed) > 1 and probed[1]:
            self.home_probed_on = today
        room.plan = Plan(
            State.PREHEATING,
            None,
            comfort_start,
            now,
            (comfort_start - now).total_seconds() / 60,
            earliest,
            runs=True,
        )
        return True

    def _blocked(self, room: RoomPreheat, situation: Situation) -> str | None:
        """What of P3 keeps a pre-heat from starting, or ends one."""
        if situation.summer:
            return Because.SUMMER
        if situation.away:
            return Because.AWAY
        if situation.room_off:
            return Because.ROOM_OFF
        if situation.override or room.held_for is not None:
            return Because.HAND
        return None

    def _lead(
        self, room: RoomPreheat, rate: float, temperature: float, comfort: float
    ) -> float | None:
        """P2's lead in minutes, before any bound: the dead time, the rate times the kelvin to
        the room's reach threshold, and the margin. None for a room that is warm."""
        need = self.threshold(room, comfort) - temperature
        if need <= EPSILON:
            return None
        return self._dead() + rate * need + self.config.margin.total_seconds() / 60

    def _start(
        self,
        room: RoomPreheat,
        now: datetime,
        comfort_start: datetime,
        situation: Situation,
    ) -> tuple[datetime | None, float | None, str | None, bool, bool, tuple[bool, ...]]:
        """The start P2 computes now: the start, the lead in minutes, why it is none, whether it
        is on time, whether it probes, and which times it probes (own, home)."""
        if situation.temperature is None:
            return None, None, Because.NO_TEMPERATURE, False, False, ()
        if situation.basis is not room.setup.basis:
            return None, None, Because.BASIS, False, False, ()
        model = self.model(room, now, situation.comfort)
        if model.rate is None:
            return None, None, None, False, False, ()
        minutes = self._lead(room, model.rate, situation.temperature, situation.comfort)
        if minutes is None:
            return None, None, Because.WARM, False, False, ()
        raw = timedelta(minutes=minutes)
        lead = min(raw, self.config.max_lead)
        on_time = raw <= self.config.max_lead
        start = comfort_start - lead
        start, moved, cause, times, probe = self._move(start, room)
        if moved:
            on_time = False
        if start >= comfort_start:
            return None, None, cause, False, False, ()
        probed: tuple[bool, ...] = ()
        if probe:
            minute = minute_of_day(start, self.zone)
            own = next((i for i in times if not i.home), None)
            home = next((i for i in times if i.home), None)
            probed = (
                own is not None and inside(minute, own.start, own.end),
                home is not None and inside(minute, home.start, home.end),
            )
        return (
            start,
            (comfort_start - start).total_seconds() / 60,
            None,
            on_time,
            probe,
            probed,
        )

    def begins_for(
        self,
        room_id: str,
        now: datetime,
        until: datetime,
        temperature: float | None,
        basis: Basis | None,
        comfort: float,
        most: timedelta,
    ) -> datetime | None:
        """When the room must begin to warm up from ``temperature`` to be at its comfort
        temperature at ``until`` (H3 of concept section 5.11), at most ``most`` before it: the
        lead of P2, with the time in which the radiators give no heat (its no-heat times and the
        time outside ``heat_hours``) on top. None when the room asks for nothing: it learnt
        nothing usable (P7, P8), its temperature is not known on its basis, or it is warm. The
        model counts whether or not the pre-heat may act. Reckoned back in steps of 5 minutes, as
        the no-heat times are kept."""
        room = self.rooms.get(room_id)
        if room is None or temperature is None or basis is not room.setup.basis:
            return None
        rate = self.model(room, now, comfort).rate
        if rate is None or room.doubt is not None:
            return None
        lead = self._lead(room, rate, temperature, comfort)
        if lead is None:
            return None
        times = self.times_for(room, until.astimezone(self.zone).date())
        hours = self.config.heat_hours
        moment, earliest = until, until - most
        while lead > EPSILON and moment > earliest:
            moment -= timedelta(minutes=ROUNDING)
            minute = minute_of_day(moment, self.zone)
            no_heat = any(inside(minute, interval.start, interval.end) for interval in times)
            if not no_heat and (hours is None or hours[0] <= minute < hours[1]):
                lead -= ROUNDING
        return moment

    def clock_stepped(self, step: ClockStep) -> None:
        """The clock was set back. A comfort start is a time of the schedule and does not move:
        one further off than a pre-heat can begin holds nothing any more (P3). A warm-up that runs
        is ended by the next reading (``_jumped``)."""
        for room in self.rooms.values():
            step.starts(room, "window_at")
            for name in ("held_for", "held_back"):
                moment = getattr(room, name)
                if moment is not None and moment - step.now > self.config.max_lead:
                    setattr(room, name, None)

    # --- Recording (P4, P5) ---------------------------------------------------------------------

    def observe(self, room_id: str, now: datetime, observation: Observation) -> None:
        """What the room did up to now and does now: counts its day, records its warm-up."""
        room = self.rooms.get(room_id)
        if room is None:
            return
        now = now.astimezone(UTC)
        previous = room.last
        jumped = False
        if previous is not None and room.last_at is not None:
            if now < room.last_at or now - room.last_at > GAP_MAX:
                # The clock stepped back, or jumped forward, or nothing observed the room for
                # longer than a running Home Assistant leaves: the time between counts nothing,
                # and what the room did before it is not what it did up to now (P5, P11).
                jumped = True
                self._jumped(room, room.last_at)
                previous = None
            elif now > room.last_at:
                self._advance(room, room.last_at, now, previous)
        self._roll_day(room, now)
        if observation.window_open:
            room.window_at = now
        if not observation.schedule_on:
            room.comfort_since = None
        elif (
            jumped
            or (previous is None and room.comfort_since is None)
            or (previous is not None and not previous.schedule_on)
        ):
            room.comfort_since = now
        room.last = observation
        room.last_at = now
        warmup = room.running
        if warmup is not None:
            self._step(room, warmup, now, observation)
        elif (
            previous is not None
            and self.started
            and previous.reason in _FROM
            and observation.reason in _RUNS_IN
        ):
            self._begin(room, now, previous, observation)
        for completed in room.warmups[-1:]:
            if completed.tracking and completed is not room.running:
                self._track(completed, now, observation)

    def _jumped(self, room: RoomPreheat, last_at: datetime) -> None:
        """The time since the room's last reading at ``last_at`` cannot be counted: a warm-up
        that runs would time its steps against a clock that jumped, so it is discarded as
        ``stopped``, and the last one that ended records no more steps (P5, P11)."""
        for completed in room.warmups[-1:]:
            completed.tracking = False
        warmup = room.running
        if warmup is not None:
            warmup.flags.add(Result.STOPPED)
            self._end(room, warmup, max(last_at, warmup.start), reached=False)

    def _advance(
        self, room: RoomPreheat, start: datetime, end: datetime, held: Observation
    ) -> None:
        """Count the time from ``start`` to ``end`` with what the room did then held."""
        seconds = (end - start).total_seconds()
        warmup = room.running
        if warmup is not None and warmup.ended is None:
            if held.temperature is None:
                warmup.unknown_seconds += seconds
            if held.outdoor is not None:
                warmup.outdoor_sum += held.outdoor * seconds
                warmup.outdoor_seconds += seconds
        # The day's shortfall: comfort periods from 2 hours after their start, the reason
        # comfort, no window open, the temperature known (P4).
        if (
            held.reason == COMFORT
            and not held.window_open
            and held.temperature is not None
            and room.comfort_since is not None
            and held.basis is room.setup.basis
        ):
            settled_from = max(start, room.comfort_since + SETTLE_AFTER)
            cursor = settled_from
            while cursor < end:
                day = cursor.astimezone(self.zone).date()
                midnight = at_minute(day + timedelta(days=1), 0, self.zone)
                piece_end = min(end, midnight)
                if room.day is not None and day < room.day:
                    cursor = piece_end  # a clock behind the day being counted (BEHIND_MAX)
                    continue
                if room.day is not None and day != room.day:
                    self._complete_day(room)
                    room.day = day
                if room.day is None:
                    room.day = day
                key = round((held.comfort - held.temperature) / STEP)
                room.day_hist[key] = (
                    room.day_hist.get(key, 0.0) + (piece_end - cursor).total_seconds()
                )
                cursor = piece_end

    def _roll_day(self, room: RoomPreheat, now: datetime) -> None:
        """A reading or the daily check on a later day completes the day being counted. One
        on an earlier day, a clock behind, completes nothing, until the clock has been behind
        for ``BEHIND_MAX`` (P4, P11)."""
        today = now.astimezone(self.zone).date()
        if room.day is not None and today < room.day:
            since = room.behind_since
            if since is None or now < since:
                room.behind_since = now
                return
            if now - since < BEHIND_MAX:
                return
        room.behind_since = None
        if room.day is None:
            room.day = today
        elif room.day != today:
            self._complete_day(room)
            room.day = today

    def _complete_day(self, room: RoomPreheat) -> None:
        """A day ends: its shortfall counts with at least an hour of settled comfort (P4)."""
        total = sum(room.day_hist.values())
        if total >= SETTLED_MIN.total_seconds():
            # The time-weighted median: the first value at which half of the time is reached.
            running = 0.0
            value = 0
            for key, seconds in sorted(room.day_hist.items()):
                running += seconds
                value = key
                if running >= total / 2 - EPSILON:
                    break
            room.shortfalls.append(round(value * STEP, 1))
            room.shortfalls = room.shortfalls[-SHORTFALL_DAYS:]
            room.revision += 1
        room.day_hist = {}

    def _begin(
        self, room: RoomPreheat, now: datetime, previous: Observation, observation: Observation
    ) -> None:
        """P4: a warm-up begins, if the room is far enough below its reach threshold."""
        if observation.temperature is None or observation.basis is None:
            return
        threshold = self.threshold(room, observation.comfort)
        need = self.config.min_rise + (
            THERMOSTATS_EXTRA if observation.basis is Basis.THERMOSTATS else 0.0
        )
        if threshold - observation.temperature < need - EPSILON:
            return
        is_preheat = observation.reason == PREHEAT
        run = room.run
        comfort_start: datetime | None
        if is_preheat and run is not None:
            comfort_start = run.comfort_start
        elif previous.reason == AWAY and not is_preheat:
            comfort_start = None
        else:
            comfort_start = now
        today = now.astimezone(self.zone).date()
        minute = minute_of_day(now, self.zone)
        times = self.times_for(room, today)
        warmup = Warmup(
            start=now,
            comfort_start=comfort_start,
            t0=observation.temperature,
            comfort=observation.comfort,
            basis=observation.basis,
            preheat=is_preheat and comfort_start is not None and now < comfort_start,
            came_home=previous.reason == AWAY,
            probe=bool(is_preheat and run is not None and run.probe),
            on_time=bool(is_preheat and run is not None and run.on_time),
            after_no_heat=is_preheat and any(0 <= rel(minute, i.end) < HALF_DAY for i in times),
        )
        if room.window_at is not None and now - room.window_at <= WINDOW_BEFORE:
            warmup.flags.add(Result.WINDOW)
        if observation.home_mode != AUTO:
            warmup.flags.add(Result.HOME_MODE)
        hours = self.config.heat_hours
        if hours is not None and not hours[0] <= minute < hours[1]:
            warmup.flags.add(Result.HEAT_HOURS)
        if warmup.came_home and any(inside(minute, i.start, i.end) for i in times):
            warmup.flags.add(Result.NO_HEAT_TIME)
        if not observation.thermostats_ok:
            warmup.flags.add(Result.THERMOSTAT)
        if observation.confirmed:
            warmup.confirmed = now
        warmup.full = observation.full
        room.running = warmup

    def _step(
        self, room: RoomPreheat, warmup: Warmup, now: datetime, observation: Observation
    ) -> None:
        """A warm-up goes on: its flags, its steps, and whether it has ended."""
        if observation.window_open:
            warmup.flags.add(Result.WINDOW)
        if observation.comfort != warmup.comfort:
            warmup.flags.add(Result.COMFORT_CHANGED)
        if not observation.thermostats_ok:
            warmup.flags.add(Result.THERMOSTAT)
        if observation.basis is not None and observation.basis is not warmup.basis:
            warmup.flags.add(Result.TEMPERATURE)
        if warmup.unknown_seconds > UNKNOWN_MAX.total_seconds():
            warmup.flags.add(Result.TEMPERATURE)
        if observation.home_mode != AUTO:
            warmup.flags.add(Result.HOME_MODE)
        if observation.full:
            warmup.full = True
        if observation.reason not in _RUNS_IN:
            warmup.flags.add(Result.REASON)
            self._end(room, warmup, now, reached=False)
            return
        if warmup.confirmed is None and observation.confirmed:
            warmup.confirmed = now
        self._record(warmup, now, observation)
        comfort = observation.comfort
        threshold = self.threshold(room, comfort)
        minutes = warmup.minutes_to(threshold)
        if minutes is not None:
            self._end(room, warmup, warmup.start + timedelta(minutes=minutes), reached=True)
        elif now - warmup.start >= WARMUP_MAX:
            self._end(room, warmup, warmup.start + WARMUP_MAX, reached=False)

    def _record(self, warmup: Warmup, now: datetime, observation: Observation) -> None:
        """The steps of 0.1 K above the start, and the first rise (P4)."""
        temperature = observation.temperature
        if temperature is None or observation.basis is not warmup.basis:
            return
        if not _during(warmup, now):
            return
        seconds = (now - warmup.start).total_seconds()
        top = math.floor((temperature - warmup.t0) / STEP + EPSILON)
        for step in range(1, top + 1):
            warmup.steps.setdefault(step, seconds)
        if warmup.first_rise is None and temperature - warmup.t0 >= FIRST_RISE - EPSILON:
            warmup.first_rise = now

    def _track(self, warmup: Warmup, now: datetime, observation: Observation) -> None:
        """After its end, a warm-up records its steps up to the comfort temperature less 0.2 K,
        so that a higher reach level later judges it again (P4)."""
        if (
            observation.reason not in _RUNS_IN
            or observation.window_open
            or observation.temperature is None
            or observation.basis is not warmup.basis
            or not _during(warmup, now)
        ):
            warmup.tracking = False
            return
        self._record(warmup, now, observation)
        if observation.temperature >= warmup.comfort - REACH_BELOW - EPSILON:
            warmup.tracking = False

    def _end(self, room: RoomPreheat, warmup: Warmup, at: datetime, *, reached: bool) -> None:
        warmup.ended = at
        warmup.reached = at if reached else None
        room.running = None
        if not reached:
            warmup.tracking = False
        self._classify(room, warmup, at)

    def stop(self, now: datetime) -> None:
        """Home Assistant stops: a warm-up that runs is discarded (P5, P11)."""
        now = now.astimezone(UTC)
        for room in self.rooms.values():
            warmup = room.running
            if warmup is not None:
                warmup.flags.add(Result.STOPPED)
                self._end(room, warmup, now, reached=False)

    # --- Classifying (P5, P6, P8) ---------------------------------------------------------------

    def _classify(self, room: RoomPreheat, warmup: Warmup, now: datetime) -> None:
        """P5's first cause, in its order; then P6 and the model."""
        today = warmup.start.astimezone(self.zone).date()
        result: str | None = next((cause for cause in _FLAG_ORDER if cause in warmup.flags), None)
        usual = self.usual_first_rise(room)
        rise = warmup.first_rise_minutes()
        late_rise = rise is not None and rise > usual + NO_HEAT_LATE
        if result is None and warmup.preheat and late_rise:
            result = Result.NO_HEAT
            self._found_no_heat(room, warmup, usual, today)
        elif result is None:
            if rise is not None and not late_rise:
                self._proof(room, warmup, usual, today)
            if warmup.reached is None:
                result = Result.NOT_REACHED
            else:
                threshold = self.threshold(room, warmup.comfort)
                rate = warmup.rate(threshold, self._dead())
                result = (
                    Result.RATE
                    if rate is None or not RATE_MIN <= rate <= RATE_MAX
                    else Result.SAMPLE
                )
        elif warmup.probe:
            self._probe_spoilt(room)
        warmup.result = result
        room.warmups.append(warmup)
        room.warmups = room.warmups[-WARMUPS_SHOWN:]
        if result == Result.SAMPLE:
            room.samples.append(warmup)
            room.samples = [sample for sample in room.samples if now - sample.start <= SAMPLE_AGE][
                -SAMPLES_KEPT:
            ]
            if room.late:
                room.since_late += 1
                if room.since_late >= LATE_CLEAR:
                    room.late = False
            if warmup.preheat and warmup.on_time and warmup.comfort_start is not None:
                minutes = warmup.minutes_to(self.threshold(room, self._comfort(room) or 0.0))
                reached = warmup.start + timedelta(minutes=minutes) if minutes is not None else None
                room.late_list.append(
                    reached is None or reached > warmup.comfort_start + LATE_AFTER
                )
                room.late_list = room.late_list[-LATE_COUNT:]
                if len(room.late_list) >= LATE_COUNT and all(room.late_list):
                    room.late = True
                    room.since_late = 0
                    room.late_list = []
        if result in (Result.SAMPLE, Result.NOT_REACHED):
            room.history.append(result)
            room.history = room.history[-NOT_REACHED_WINDOW:]
        room.revision += 1
        self.judge(now)

    def _heat_arrival(self, warmup: Warmup, usual: float) -> int | None:
        """When the radiators began to give heat, as near as the room can tell: the
        confirmation plus the minutes to its first rise, less the usual first rise, rounded up
        to 5 minutes (P6)."""
        rise = warmup.first_rise_minutes()
        if rise is None:
            return None
        confirmed = warmup.confirmed if warmup.confirmed is not None else warmup.start
        arrival = confirmed + timedelta(minutes=rise - usual)
        return up5(minute_of_day(arrival, self.zone))

    def _found_no_heat(self, room: RoomPreheat, warmup: Warmup, usual: float, today: date) -> None:
        """A pre-heat begun before its comfort start rose late: the radiators gave no heat."""
        arrival = self._heat_arrival(warmup, usual)
        comfort_start = warmup.comfort_start
        if arrival is None or comfort_start is None:
            return
        start = down5(minute_of_day(comfort_start - self.config.max_lead, self.zone))
        reaches = rel(arrival, minute_of_day(comfort_start, self.zone)) >= 0
        own = room.own
        if own is None or not _shows(own, start, arrival):
            other = room.other
            second = (
                other is not None
                and _shows(other, start, arrival)
                and today - other.last_shown <= OTHER_KEPT
            )
            if own is not None and not (second and self._gives_way(room, today)):
                # Another time of day (air in the radiator one evening): it changes none, and is
                # kept as the room's other time, the last that did not overlap its own.
                room.other = (
                    NoHeat(start, None, today, today + PROBE_EVERY, long_end=arrival)
                    if reaches
                    else NoHeat(start, arrival, today, today + PROBE_EVERY)
                )
                room.other.late_shown = today
                return
            if second and other is not None:
                # The second warm-up to show the other time, and the room has none, or its time
                # applies to nothing or no late warm-up showed it for 28 days: the other takes
                # its place, and this warm-up sets it.
                own = room.own = other
                self._reclassify(room, own)
                self._no_heat_due = True
        room.other = None
        if own is not None:
            earliest = own.start if rel(own.start, start) < 0 else start
            if (arrival - earliest) % DAY_MINUTES > self._no_heat_longest():
                return  # it would grow longer than one warm-up can show
        if reaches and (own is None or own.long_end is None):
            # One morning with an end at or after the comfort start: the room's no-heat time
            # stays as it was, or none applies, until a second morning shows one.
            if own is None:
                room.own = own = NoHeat(start, None, today, today + PROBE_EVERY, long_end=arrival)
            else:
                own.long_end = arrival
            own.late_shown = today
            return
        if own is None:
            own = room.own = NoHeat(start, None, today, today + PROBE_EVERY)
        own.end, own.long_end = arrival, None
        if rel(start, own.start) < 0:
            own.start = start
        own.last_shown = own.late_shown = today
        own.probe_due = today + PROBE_EVERY
        self._reclassify(room, own)
        self._no_heat_due = True

    def _gives_way(self, room: RoomPreheat, today: date) -> bool:
        """Whether the room's no-heat time gives way to another time that two warm-ups showed
        (P6): one that applies to nothing (an end at or after the comfort start shown on one
        morning only, or forgotten), or one that no ``no_heat`` warm-up showed for 28 days. A
        probe that rose in time shows heat, not the time, and holds it no longer."""
        own = room.own
        if own is None or self.own_time(room) is None:
            return True
        return today >= own.shown_late() + GIVE_WAY

    def _reclassify(self, room: RoomPreheat, own: NoHeat) -> None:
        """The room's samples that a pre-heat began inside its no-heat time become ``no_heat``
        and leave the model (P6)."""
        if own.end is None:
            return
        for sample in list(room.samples):
            minute = minute_of_day(sample.start, self.zone)
            if sample.preheat and inside(minute, own.start, own.end):
                sample.result = Result.NO_HEAT
                room.samples.remove(sample)

    def _no_heat_longest(self) -> float:
        """The longest a no-heat time may be, in minutes: from ``max_lead`` before a comfort
        start to the end of a warm-up begun then, the most one warm-up can show (P6)."""
        return (self.config.max_lead + WARMUP_MAX).total_seconds() / 60

    def _proof(self, room: RoomPreheat, warmup: Warmup, usual: float, today: date) -> None:
        """A warm-up whose first rise was not late proves heat at its heat arrival (P6)."""
        arrival = self._heat_arrival(warmup, usual)
        if arrival is None:
            return
        begun = minute_of_day(warmup.start, self.zone)
        home = self.home_time()
        home_inside = home is not None and inside(arrival, home[0], home[1])
        self.proofs.append(Proof(today, begun, arrival))
        oldest = min(
            (
                kept.last_shown
                for r in self.rooms.values()
                for kept in (r.own, r.other)
                if kept is not None
            ),
            default=today,
        )
        self.proofs = [proof for proof in self.proofs if proof.day >= oldest][-PROOFS_KEPT:]
        own = room.own
        if own is not None and own.end is not None:
            began_inside = inside(begun, own.start, own.end)
            if began_inside or inside(arrival, own.start, own.end):
                if rel(arrival, own.start) <= 0:
                    room.own = None
                elif rel(arrival, own.end) < 0:
                    own.end = arrival
                    own.last_shown = today
                    if warmup.probe and began_inside:
                        own.probe_due = today + timedelta(days=1)
                elif warmup.probe and began_inside:
                    own.probe_due = today + PROBE_EVERY
        if warmup.probe and home is not None and inside(begun, home[0], home[1]):
            # A probe of the home's no-heat time: again tomorrow if it ended it earlier.
            self.home_next = today + (timedelta(days=1) if home_inside else PROBE_EVERY)
            self.home_next_basis = home[2]
        self._no_heat_due = True

    def _probe_spoilt(self, room: RoomPreheat) -> None:
        """A probe that P5 discarded shows nothing; the next pre-heat may probe again."""
        if room.own is not None:
            room.own.probed_on = None
        self.home_probed_on = None

    # --- Judging every day (P8) and telling (P9) ------------------------------------------------

    def judge(self, now: datetime) -> None:
        """P8's causes, checked after every warm-up and every day; the notifications of P9."""
        now = now.astimezone(UTC)
        for room_id, room in self.rooms.items():
            doubt = self._doubt(room, now)
            model = self.model(room, now)
            if doubt != room.doubt:
                room.revision += 1
            room.doubt = doubt
            if model.rate is None:
                continue
            if doubt is not None:
                # Also when it holds as the model first becomes ready: low_level, of a FRITZ!
                # thermostat with a room sensor and no offset, arises so.
                if room.doubt_told != doubt and not (
                    doubt in _RADIATOR_DOUBTS and self.quiet(room_id)
                ):
                    room.doubt_told = doubt
                    self._notes.append(self._doubt_note(room, doubt))
            elif not room.ready_told:
                room.ready_told = True
                room.doubt_told = None
                self._notes.append(self._ready_note(room, model))
            elif room.doubt_told is not None:
                room.doubt_told = None
                self._notes.append(
                    Notification(
                        NOTIFICATION_KEY,
                        TITLE,
                        say("preheat_again", name=room.setup.name),
                    )
                )
        self._tell_no_heat(now)

    def _ready_note(self, room: RoomPreheat, model: Model) -> Notification:
        rises = [
            self.threshold(room, sample.comfort) - sample.t0
            for sample in room.samples
            if sample.basis is room.setup.basis
        ]
        rise = _median(rises) if rises else 0.0
        rate = model.rate or 0.0
        lead = min(
            self._dead() + rate * rise + self.config.margin.total_seconds() / 60,
            self.config.max_lead.total_seconds() / 60,
        )
        switch = "" if self.switch_on else say("preheat_off")
        return Notification(
            NOTIFICATION_KEY,
            TITLE,
            say(
                "preheat_ready",
                name=room.setup.name,
                samples=model.samples,
                rate=Num(rate, ".0f"),
                rise=Num(rise, ".1f"),
                lead=Num(lead, ".0f"),
                switch=switch,
            ),
        )

    def _doubt_note(self, room: RoomPreheat, doubt: Doubt) -> Notification:
        shortfall = Num(self.shortfall(room), ".1f") if doubt is Doubt.LOW_LEVEL else None
        return Notification(
            NOTIFICATION_KEY,
            TITLE,
            say(
                "preheat_doubtful",
                name=room.setup.name,
                doubt=say(f"doubt_{doubt.value}"),
                why=say(f"why_{doubt.value}", shortfall=shortfall),
            ),
        )

    def heats_from(self, room: RoomPreheat, today: date) -> int | None:
        """The time from which the radiators heat, as the no-heat times that apply say."""
        times = self.times_for(room, today)
        if not times:
            return None
        reference = times[0].start
        return max((i.end for i in times), key=lambda end: rel(end, reference))

    def _tell_no_heat(self, now: datetime) -> None:
        """P6, P9: one message for every room whose no-heat time first applies or whose time
        from which the radiators heat moved by 15 minutes or more since it was last told."""
        if not self._no_heat_due:
            return
        self._no_heat_due = False
        today = now.astimezone(self.zone).date()
        lines: list[str] = []
        for room in self.rooms.values():
            end = self.heats_from(room, today)
            if end is None:
                room.told_end = None
                continue
            if room.told_end is None:
                lines.append(say("from_time", name=room.setup.name, time=clock(end)))
                room.told_end = end
            elif abs(rel(end, room.told_end)) >= NOTIFY_MOVE:
                lines.append(
                    say(
                        "from_time_moved",
                        name=room.setup.name,
                        time=clock(end),
                        before=clock(room.told_end),
                    )
                )
                room.told_end = end
        if lines:
            self._notes.append(
                Notification(
                    NOTIFICATION_KEY,
                    TITLE,
                    say("no_heat", rooms=Joined(lines, "; ")),
                )
            )

    def day_check(self, now: datetime) -> None:
        """Every day: complete each room's day, and check P8's causes."""
        now = now.astimezone(UTC)
        for room in self.rooms.values():
            self._roll_day(room, now)
        self.judge(now)

    def take_notifications(self) -> list[Notification]:
        """What to tell the owner since the last call."""
        notes, self._notes = self._notes, []
        return notes

    # --- Deadlines -------------------------------------------------------------------------------

    def next_deadline(self, now: datetime) -> datetime | None:
        """When the pre-heat has something to do next without new input (P2)."""
        now = now.astimezone(UTC)
        moments: list[datetime] = [
            at_minute(now.astimezone(self.zone).date() + timedelta(days=1), 0, self.zone)
        ]
        for room in self.rooms.values():
            run = room.run
            if run is not None:
                moments.append(run.comfort_start + self.check)
                moments.append(now + self.check)
            comfort_start = room.next_comfort
            if comfort_start is not None and comfort_start > now:
                if comfort_start - now <= self.config.max_lead:
                    moments.append(now + self.check)
                    if room.plan.start is not None and room.plan.start > now:
                        moments.append(room.plan.start)
                else:
                    moments.append(comfort_start - self.config.max_lead)
            if room.held_for is not None:
                moments.append(room.held_for)
            if room.running is not None:
                moments.append(room.running.start + WARMUP_MAX)
        future = [moment for moment in moments if moment > now]
        return min(future) if future else None

    # --- What the sensor shows (P9) -------------------------------------------------------------

    def attributes(self, room_id: str, now: datetime) -> dict[str, Any]:
        """The attributes of ``sensor.cave_<room>_preheat`` (concept section 5.9)."""
        now = now.astimezone(UTC)
        room = self.rooms[room_id]
        plan = room.plan
        comfort = self._comfort(room)
        model = self.model(room, now)
        today = now.astimezone(self.zone).date()
        threshold = self.threshold(room, comfort) if comfort is not None else None
        return {
            "basis": room.setup.basis.value,
            "samples": model.samples,
            "minutes_per_kelvin": round(model.median, 1) if model.median is not None else None,
            "reach_level": round(self.reach_level(room, comfort), 2)
            if comfort is not None
            else None,
            "no_heat": self.no_heat_shown(room_id, today),
            "earliest_start": _iso(plan.earliest_start),
            "next_comfort": _iso(plan.next_comfort),
            "start": _iso(_round5(plan.start)),
            "lead": round(plan.lead) if plan.lead is not None else None,
            "because": plan.because,
            "warmups": [
                self._shown(warmup, model, threshold) for warmup in room.warmups[-WARMUPS_SHOWN:]
            ],
        }

    def _shown(self, warmup: Warmup, model: Model, threshold: float | None) -> dict[str, Any]:
        reached: datetime | None = warmup.reached
        if threshold is not None and warmup.result in (Result.SAMPLE, Result.NO_HEAT):
            minutes = warmup.minutes_to(threshold)
            reached = warmup.start + timedelta(minutes=minutes) if minutes is not None else None
        result = warmup.result
        if result == Result.SAMPLE and id(warmup) in model.outliers:
            result = Result.OUTLIER
        late: float | None = None
        if reached is not None and warmup.comfort_start is not None:
            late = round((reached - warmup.comfort_start).total_seconds() / 60)
        minutes_taken = (
            round((reached - warmup.start).total_seconds() / 60) if reached is not None else None
        )
        outdoor = warmup.outdoor()
        return {
            "start": warmup.start.isoformat(),
            "comfort_start": _iso(warmup.comfort_start),
            "reached": _iso(reached),
            "minutes": minutes_taken,
            "late": late,
            "outdoor": round(outdoor, 1) if outdoor is not None else None,
            "basis": warmup.basis.value,
            "result": result,
        }

    # --- Persistence (P11) ----------------------------------------------------------------------

    def mark(self) -> tuple[Any, ...]:
        """Changes whenever something the state file has to keep at once changes: the switch, a
        warm-up that begins or ends, a completed day, a pre-heat that starts or ends, a hold, a
        probe, a notification. The running day's counting changes it not: the runtime keeps that
        at its hourly checkpoints, as the insights' figures (P11)."""
        return (
            self.switch_on,
            len(self.proofs),
            self.home_next,
            self.home_probed_on,
            tuple(
                (
                    room_id,
                    room.revision,
                    room.running.start if room.running else None,
                    (room.run.comfort_start, room.run.started) if room.run else None,
                    room.held_for,
                    room.own.probed_on if room.own else None,
                    room.told_end,
                    room.ready_told,
                    room.doubt_told,
                )
                for room_id, room in self.rooms.items()
            ),
        )

    def to_dict(self) -> dict[str, Any]:
        """For the state file."""
        rooms: dict[str, Any] = {}
        for room_id, room in self.rooms.items():
            warmups = list(room.warmups)
            samples = [sample for sample in room.samples if sample not in warmups]
            rooms[room_id] = {
                "identity": list(room.setup.identity),
                "warmups": [warmup.to_dict() for warmup in warmups],
                "samples": [sample.to_dict() for sample in samples],
                "sample_starts": [sample.start.isoformat() for sample in room.samples],
                "history": list(room.history),
                "running": room.running.to_dict() if room.running else None,
                "shortfalls": list(room.shortfalls),
                "day": room.day.isoformat() if room.day else None,
                "day_hist": {str(key): round(value, 1) for key, value in room.day_hist.items()},
                "comfort_since": _iso(room.comfort_since),
                "window_at": _iso(room.window_at),
                "own": room.own.to_dict() if room.own else None,
                "other": room.other.to_dict() if room.other else None,
                "late_list": list(room.late_list),
                "late": room.late,
                "since_late": room.since_late,
                "run": room.run.to_dict() if room.run else None,
                "held_for": _iso(room.held_for),
                "doubt": room.doubt.value if room.doubt else None,
                "ready_told": room.ready_told,
                "doubt_told": room.doubt_told.value if room.doubt_told else None,
                "told_end": room.told_end,
                "usual": room.usual,
            }
        return {
            "switch": self.switch_on,
            "rooms": rooms,
            "proofs": [[p.day.isoformat(), round(p.begun, 2), p.arrival] for p in self.proofs],
            "home_next": self.home_next.isoformat() if self.home_next else None,
            "home_next_basis": self.home_next_basis.isoformat() if self.home_next_basis else None,
            "home_probed_on": self.home_probed_on.isoformat() if self.home_probed_on else None,
        }

    def restore(self, data: object, now: datetime) -> None:
        """What a restart keeps (P11). A warm-up that ran at the stop is discarded as
        ``stopped``; a pre-heat that ran runs on if its comfort start still lies ahead.

        It never raises: what it cannot read is left out, a warm-up or a value at a time, and a
        room whose state it cannot read at all starts learning again; the heating starts
        either way."""
        if not isinstance(data, Mapping):
            return
        now = now.astimezone(UTC)
        self.switch_on = data.get("switch") is True
        proofs: list[Proof] = []
        for item in _items(data.get("proofs")):
            values = _items(item)
            if len(values) != 3:
                continue
            day, begun, arrival = _date(values[0]), _number(values[1]), _minute(values[2])
            if day is not None and begun is not None and arrival is not None:
                proofs.append(Proof(day, begun % DAY_MINUTES, arrival))
        self.proofs = proofs[-PROOFS_KEPT:]
        self.home_next = _date(data.get("home_next"))
        self.home_next_basis = _date(data.get("home_next_basis"))
        self.home_probed_on = _date(data.get("home_probed_on"))
        stored = data.get("rooms")
        if not isinstance(stored, Mapping):
            return
        stopped: list[tuple[str, RoomPreheat, Warmup]] = []
        for room_id, room in list(self.rooms.items()):
            item = stored.get(room_id)
            if not isinstance(item, Mapping):
                continue
            if tuple(_items(item.get("identity"))) != room.setup.identity:
                continue  # another sensor or radiator: it learns again (P11)
            try:
                running = self._restore_room(room, item, now)
            except Exception:  # what it cannot read at all, it learns again
                self.rooms[room_id] = RoomPreheat(room.setup)
                continue
            if running is not None:
                stopped.append((room_id, room, running))
        for room_id, room, running in stopped:
            running.flags.add(Result.STOPPED)
            room.running = running
            try:
                self._end(room, running, now, reached=False)
            except Exception:  # what it cannot read at all, it learns again
                self.rooms[room_id] = RoomPreheat(room.setup)

    def _restore_room(
        self, room: RoomPreheat, item: Mapping[str, Any], now: datetime
    ) -> Warmup | None:
        """One room's stored state; returns the warm-up that ran at the stop, if any.

        A warm-up that began after ``now`` is kept: the clock can be behind at a start (a server
        without a clock battery, before its time is synced), and the room's warm-ups must not go
        with it. What matters only near the start, a window, a comfort period or a pre-heat
        that began after it, is left out."""
        read = Warmup.from_dict
        warmups = [w for w in map(read, _items(item.get("warmups"))) if w]
        extra = [w for w in map(read, _items(item.get("samples"))) if w]
        by_start = {w.start: w for w in [*extra, *warmups]}
        starts = [_parse(value) for value in _items(item.get("sample_starts"))]
        room.warmups = warmups[-WARMUPS_SHOWN:]
        unique = list(dict.fromkeys(start for start in starts if start in by_start))
        room.samples = [by_start[start] for start in unique if start is not None][-SAMPLES_KEPT:]
        room.history = [
            value
            for value in _items(item.get("history"))
            if value in (Result.SAMPLE, Result.NOT_REACHED)
        ][-NOT_REACHED_WINDOW:]
        room.shortfalls = [
            number
            for value in _items(item.get("shortfalls"))
            if (number := _within(value, *STORED_TEMPERATURE)) is not None
        ][-SHORTFALL_DAYS:]
        room.day = _date(item.get("day"))
        hist = item.get("day_hist")
        room.day_hist = {}
        if isinstance(hist, Mapping):
            low, high = STORED_TEMPERATURE
            for key, value in hist.items():
                step, seconds = _whole(key), _within(value, 0.0, STORED_SECONDS)
                if step is not None and low <= step * STEP <= high and seconds is not None:
                    room.day_hist[step] = seconds

        def past(key: str) -> datetime | None:
            moment = _parse(item.get(key))
            return moment if moment is not None and moment <= now else None

        room.comfort_since = past("comfort_since")
        room.window_at = past("window_at")
        room.own = NoHeat.from_dict(item.get("own"))
        # A state file from before the other time was kept has none: the room starts without.
        room.other = NoHeat.from_dict(item.get("other"))
        room.late_list = [
            value for value in _items(item.get("late_list")) if isinstance(value, bool)
        ][-LATE_COUNT:]
        room.late = item.get("late") is True
        room.since_late = max(_whole(item.get("since_late")) or 0, 0)
        run = Run.from_dict(item.get("run"))
        room.run = (
            run
            if run is not None and run.started <= now < run.comfort_start <= now + STORED_NEAR
            else None
        )
        held_for = _parse(item.get("held_for"))
        room.held_for = held_for if held_for is not None and held_for <= now + STORED_NEAR else None
        room.doubt = _doubt(item.get("doubt"))
        room.ready_told = item.get("ready_told") is True
        room.doubt_told = _doubt(item.get("doubt_told"))
        room.told_end = _minute(item.get("told_end"))
        room.usual = _within(item.get("usual"), 0.0, DAY_MINUTES)
        room.last = None
        room.last_at = None
        room.revision += 1
        return read(item.get("running"))


def _items(value: object) -> list[Any]:
    """A stored list; none when it is something else."""
    return list(value) if isinstance(value, list) else []


def _number(value: object) -> float | None:
    """A stored finite number (not a boolean); ``None`` otherwise."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    try:
        number = float(value)
    except OverflowError:  # an integer beyond any float
        return None
    return number if math.isfinite(number) else None


def _within(value: object, low: float, high: float) -> float | None:
    """A stored number from ``low`` to ``high``; ``None`` otherwise."""
    number = _number(value)
    return number if number is not None and low <= number <= high else None


def _whole(value: object) -> int | None:
    """A stored whole number, also written as text (a key of a mapping); ``None`` otherwise."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return None
    return None


def _minute(value: object) -> int | None:
    """A stored time of day in minutes after midnight; ``None`` otherwise."""
    whole = _whole(value) if not isinstance(value, str) else None
    return whole % DAY_MINUTES if whole is not None else None


def _basis(value: object) -> Basis | None:
    try:
        return Basis(value) if isinstance(value, str) else None
    except ValueError:
        return None


def _doubt(value: object) -> Doubt | None:
    try:
        return Doubt(value) if isinstance(value, str) else None
    except ValueError:
        return None


def _date(value: object) -> date | None:
    """A stored date in ``STORED_YEARS``; ``None`` otherwise."""
    if not isinstance(value, str):
        return None
    try:
        day = date.fromisoformat(value)
    except ValueError:
        return None
    return day if day.year in STORED_YEARS else None


def _shows(time_: NoHeat, start: int, arrival: int) -> bool:
    """Whether a ``no_heat`` warm-up's time, from ``start`` to its heat arrival, overlaps a
    no-heat time: its end, or while that is pending its end shown once (P6)."""
    known = time_.end if time_.end is not None else time_.long_end
    return known is None or overlaps(time_.start, known, start, arrival)


def _during(warmup: Warmup, now: datetime) -> bool:
    """Whether ``now`` lies within the 4 hours from a warm-up's start: a reading before its start,
    as a clock that is behind at a start gives one of a stored warm-up, records nothing (P11)."""
    return timedelta(0) <= now - warmup.start <= WARMUP_MAX


def _round5(moment: datetime | None) -> datetime | None:
    """A start, rounded to 5 minutes (P9)."""
    if moment is None:
        return None
    seconds = ROUNDING * 60
    stamp = round(moment.timestamp() / seconds) * seconds
    return datetime.fromtimestamp(stamp, UTC)
