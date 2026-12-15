"""The rules of concept section 14.3 for one cooled room, without Home Assistant.

``RoomLogic`` holds one room's whole state explicitly: the room's switch and cooling target, the
override, the start delay, the compressor's times, the command in flight with its confirmation,
the command budget and what has been notified. ``runtime.py`` feeds it the unit's reports and a
snapshot of everything else it reads (``Environment``, ``Heating``), and carries out what it
answers: a ``Command`` to the unit or its silent switch, a ``Notify`` or a ``Dismiss``. Time is a
number of seconds, so every rule can be exercised directly with simulated time.

The heating's driver (``cave_heating/driver.py``) solves related problems for thermostats:
confirmation, telling a hand change from a late report, the command budget. Its rules are not
these: a thermostat's targets form a queue and a dial's change is adopted as an override of the
room, while the unit takes one command at a time (C10), a change at it holds the system off
altogether (C9), and a target within 1 K of the one sent is the unit's own rounding. The rules
are therefore written here for the unit, and the heating's code is not touched.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from typing import Any, Final

from .schema import MAX_TARGET, MIN_TARGET, TARGET_STEP, RoomConfig, Timing

COOL: Final = "cool"
OFF: Final = "off"
HOUR: Final = 3600.0
# Temperatures are compared to a hundredth of a degree.
_TOLERANCE: Final = 0.005
# A stored target outside this window is damage, not a setting (issue #133).
PLAUSIBLE_MINIMUM: Final = -50.0
PLAUSIBLE_MAXIMUM: Final = 100.0
# Seconds a restored moment may lie beyond the longest time that could have produced it (issue
# #169): a clock synchronised between the store and the restart steps by seconds, and none of
# C5's and C9's times is so short that a minute more matters.
RESTORED_TOLERANCE: Final = 60.0
# C10: a target the unit reports within this of the one sent is its own rounding or clamping.
CONFIRM_WINDOW: Final = 1.0
FAN_SILENT: Final = "silent"
FAN_AUTO: Final = "auto"
PRESET_NONE: Final = "none"
# C1: the heating room's reasons under which its radiators are meant to be off (section 5.3).
HEATING_OFF_REASONS: Final = ("summer", "room_off")
# C12: a thermostat in one of these states is named in a notification with what to check.
ATTENTION_STATUSES: Final = ("blocked", "unavailable", "missing")

_LOGGER = logging.getLogger(__package__)


def plausible_target(value: object) -> float | None:
    """A stored target as it is from -50 to 100 °C; None for anything else (not a number, an
    infinity, a string), which only a file edited by hand holds (issue #133)."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value) if PLAUSIBLE_MINIMUM <= value <= PLAUSIBLE_MAXIMUM else None


def same(first: float | None, second: float | None) -> bool:
    """Whether two temperatures are equal, allowing for float representation."""
    return first is not None and second is not None and abs(first - second) < _TOLERANCE


@dataclass(frozen=True, slots=True)
class TargetRange:
    """A range of targets and the step between them: what a unit reports (``min_temp``,
    ``max_temp``, ``target_temp_step``), or what the room's target T may be set to (work
    package 48)."""

    minimum: float
    maximum: float
    step: float

    def accepts(self, value: float) -> bool:
        """Whether ``value`` lies within the range (the step is rounded to, not checked)."""
        return self.minimum - _TOLERANCE <= value <= self.maximum + _TOLERANCE

    def fit(self, value: float) -> float:
        """The accepted value nearest to ``value``: rounded to the step, half up, then
        clamped. A value more than a step beyond the range is first brought to a step beyond it,
        which rounds to the same end, so that no finite value is too large to round (issue
        #133); not a number raises ``ValueError``."""
        if math.isnan(value):
            raise ValueError("a target that is not a number cannot be fitted")
        value = min(max(value, self.minimum - self.step), self.maximum + self.step)
        step = Decimal(str(self.step))
        rounded = (Decimal(str(value)) / step).quantize(Decimal(1), rounding=ROUND_HALF_UP) * step
        low, high = Decimal(str(self.minimum)), Decimal(str(self.maximum))
        return float(min(max(rounded, low), high))


# Until the unit has reported: the PortaSplit's range, as before work package 48.
DEFAULT_RANGE: Final = TargetRange(MIN_TARGET, MAX_TARGET, TARGET_STEP)


def room_range(unit: TargetRange) -> TargetRange:
    """What the room's target T may be set to on ``unit``: the unit's range in 0.5 K steps.

    T is never sent; T less ``setpoint_offset``, rounded down to ``unit_step``, is (C4). So only
    the unit's range bounds T, and T keeps its own half degrees, narrowed to the half degrees
    within the range so that a fitted target fits to itself.
    """
    low = math.ceil(unit.minimum / TARGET_STEP - 1e-6) * TARGET_STEP
    high = math.floor(unit.maximum / TARGET_STEP + 1e-6) * TARGET_STEP
    if low > high:
        return TargetRange(unit.minimum, unit.minimum, TARGET_STEP)
    return TargetRange(low, high, TARGET_STEP)


def target_range(minimum: float, maximum: float, step: float | None) -> TargetRange | None:
    """A unit's range from what it reports; 0.5 K without a step. None for a range that is not
    one (not finite, or its minimum above its maximum)."""
    if not (math.isfinite(minimum) and math.isfinite(maximum)) or minimum > maximum:
        return None
    if step is None or not math.isfinite(step) or step <= 0:
        step = TARGET_STEP
    return TargetRange(float(minimum), float(maximum), float(step))


def unit_target(target: float, timing: Timing, low: float, high: float) -> float:
    """The unit's own target while it cools (C4): the room's target less ``setpoint_offset``,
    rounded down to ``unit_step`` and clamped to the unit's range."""
    step = timing.unit_step
    wanted = math.floor((target - timing.setpoint_offset) / step + 1e-9) * step
    return float(min(max(wanted, low), high))


class Reason(StrEnum):
    """Why the room cools or does not (``sensor.cave_cooling_<room>_reason``). The first that
    applies wins, in this order."""

    OVERRIDE = "override"
    ROOM_OFF = "room_off"
    UNREACHABLE = "unreachable"
    STARTING = "starting"
    CANNOT_COOL = "cannot_cool"
    HEATING = "heating"
    AWAY = "away"
    SCHEDULE = "schedule"
    NO_TEMPERATURE = "no_temperature"
    PROTECTION = "protection"
    COOLING = "cooling"
    START_DELAY = "start_delay"
    IDLE = "idle"


class UnitStatus(StrEnum):
    """The unit as the problem sensor's attribute ``unit`` shows it."""

    OK = "ok"
    PENDING = "pending"
    UNRESPONSIVE = "unresponsive"
    REFUSED = "refused"
    HELD = "held"
    UNREACHABLE = "unreachable"


@dataclass(frozen=True, slots=True)
class UnitReport:
    """What the unit's climate entity shows. ``mode`` is None while it is missing, unavailable
    or unknown: then it cannot be reached (C8)."""

    mode: str | None
    target: float | None = None
    current: float | None = None
    fan: str | None = None
    preset: str | None = None
    modes: tuple[str, ...] = ()
    fan_modes: tuple[str, ...] = ()
    min_temp: float = 16.0
    max_temp: float = 30.0
    step: float | None = None  # target_temp_step, when the unit reports one

    @property
    def reachable(self) -> bool:
        """Whether the unit reports a mode."""
        return self.mode is not None

    @property
    def on(self) -> bool:
        """Whether the unit is on, in any mode."""
        return self.mode is not None and self.mode != OFF

    @property
    def cooling(self) -> bool:
        """Whether the unit is in ``cool``."""
        return self.mode == COOL

    @property
    def preset_active(self) -> bool:
        """Whether a preset other than none is on (ECO, sleep and the others: C4)."""
        return self.preset not in (None, PRESET_NONE)


@dataclass(frozen=True, slots=True)
class Thermostat:
    """A radiator thermostat as C1 sees it: the status the heating's problem sensor gives it in
    its attribute ``thermostats`` (None while the sensor or the entry is missing or
    unavailable), and its own climate entity (``state`` None while it is missing)."""

    entity: str
    status: str | None
    state: str | None
    target: float | None = None
    min_temp: float | None = None
    modes: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Heating:
    """What C1 reads of the heating (concept section 14.4)."""

    named: bool
    home_mode: str | None = None
    reason: str | None = None
    thermostats: tuple[Thermostat, ...] = ()


@dataclass(frozen=True, slots=True)
class Environment:
    """Everything else the rules read, as the runtime found it."""

    occupied: bool = True
    schedule: bool = True
    quiet: bool = False
    # The room sensor's reading while it is configured, available and fresh (C3).
    sensor: float | None = None
    # Why a configured room sensor is not used: "stale", "unavailable" or "missing".
    sensor_problem: str | None = None
    # The outdoor unit's silent switch: on, off, or None while it is not configured, missing or
    # unavailable.
    silent_switch: bool | None = None
    # Configured entities that do not exist (the schedules, the silent switch).
    missing: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class RadiatorCheck:
    """The outcome of C1."""

    holds: bool
    why: str
    statuses: Mapping[str, str]
    # Thermostats that keep the room from cooling and need a person: blocked, unavailable or
    # missing, while the heating itself has its radiators off (C12).
    attention: tuple[str, ...] = ()


def thermostat_status(thermostat: Thermostat) -> str:
    """``off`` when the thermostat counts as off under C1, otherwise what makes it count as
    heating."""
    if thermostat.status is None:
        return "unknown"
    if thermostat.status != "ok":
        return thermostat.status
    state = thermostat.state
    if state is None:
        return "missing"
    if state in ("unavailable", "unknown"):
        return state
    if state == OFF:
        return OFF
    if OFF not in thermostat.modes and same(thermostat.target, thermostat.min_temp):
        return OFF
    return "heating"


def radiators_off(heating: Heating) -> RadiatorCheck:
    """Rule C1: whether every radiator that could warm the room is confirmed off."""
    statuses = {t.entity: thermostat_status(t) for t in heating.thermostats}
    if heating.named:
        side = heating.reason in HEATING_OFF_REASONS
        why = f"the heating room's reason is {heating.reason or 'unknown'}, not summer or room_off"
    else:
        side = heating.home_mode == OFF
        why = f"the heating's home mode is {heating.home_mode or 'unknown'}, not off"
    not_off = [entity for entity, status in statuses.items() if status != OFF]
    if side and not_off:
        why = "not every radiator is confirmed off: " + ", ".join(
            f"{entity} is {statuses[entity]}" for entity in not_off
        )
    attention = (
        tuple(entity for entity in not_off if statuses[entity] in ATTENTION_STATUSES)
        if side
        else ()
    )
    return RadiatorCheck(
        holds=side and not not_off, why=why, statuses=statuses, attention=attention
    )


# --- Actions ----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Command:
    """One command to the unit (or its silent switch), with what confirms it (C10)."""

    kind: str  # "start", "stop", "target", "fan", "silent"
    domain: str
    service: str
    data: Mapping[str, Any]
    mode: str | None = None
    target: float | None = None
    fan: str | None = None
    switch: bool | None = None


@dataclass(frozen=True, slots=True)
class Notify:
    """A notification through ``script.cave_notify`` (C12); ``key`` names it per room."""

    key: str
    message: str


@dataclass(frozen=True, slots=True)
class Dismiss:
    """Remove the persistent notification of ``key``."""

    key: str


type Action = Command | Notify | Dismiss


@dataclass(slots=True)
class _Pending:
    command: Command
    sent_at: float
    # The unit's target when the command was sent.
    before: float | None = None
    # A start or target command whose power and mode were confirmed, waiting one more report
    # for a target within 1 K (C10).
    awaiting_target: bool = False


# --- What outlasts a restart ------------------------------------------------------------------


@dataclass(slots=True)
class Stored:
    """A room's state that is stored and restored (C11)."""

    mode_on: bool = True
    target: float | None = None
    override_until: float | None = None
    override_schedule: bool | None = None
    override_c1_notified: bool = False
    demand: bool = False
    above_since: float | None = None
    last_start: float | None = None
    last_stop: float | None = None
    running: bool = False
    starts: list[float] = field(default_factory=list)
    unit_cooling: bool | None = None
    absorbed: tuple[float, float] | None = None
    quiet_seen: bool = False
    quiet_fan_done: bool = False
    quiet_switch_done: bool = False
    restore_due: bool = False
    fan_before_quiet: str | None = None
    person_fan: bool = False
    c1_notified_day: str | None = None
    # The range the unit reported last, as (minimum, maximum, step): work package 48.
    unit_range: tuple[float, float, float] | None = None
    exists: bool = False

    def to_dict(self) -> dict[str, Any]:
        """The JSON form."""
        return {
            "mode_on": self.mode_on,
            "target": self.target,
            "override_until": self.override_until,
            "override_schedule": self.override_schedule,
            "override_c1_notified": self.override_c1_notified,
            "demand": self.demand,
            "above_since": self.above_since,
            "last_start": self.last_start,
            "last_stop": self.last_stop,
            "running": self.running,
            "starts": list(self.starts),
            "unit_cooling": self.unit_cooling,
            "absorbed": list(self.absorbed) if self.absorbed is not None else None,
            "quiet_seen": self.quiet_seen,
            "quiet_fan_done": self.quiet_fan_done,
            "quiet_switch_done": self.quiet_switch_done,
            "restore_due": self.restore_due,
            "fan_before_quiet": self.fan_before_quiet,
            "person_fan": self.person_fan,
            "c1_notified_day": self.c1_notified_day,
            "unit_range": list(self.unit_range) if self.unit_range is not None else None,
        }

    @classmethod
    def from_dict(cls, data: object) -> Stored:
        """Read what ``to_dict`` wrote; anything unreadable is left at its default."""
        if not isinstance(data, dict):
            return cls()

        def number(key: str) -> float | None:
            value = data.get(key)
            if isinstance(value, bool) or not isinstance(value, int | float):
                return None
            return float(value) if math.isfinite(value) else None

        def flag(key: str, default: bool = False) -> bool:
            value = data.get(key)
            return value if isinstance(value, bool) else default

        absorbed = data.get("absorbed")
        starts = data.get("starts")
        fan = data.get("fan_before_quiet")
        day = data.get("c1_notified_day")
        cooling = data.get("unit_cooling")
        schedule = data.get("override_schedule")
        raw_range = data.get("unit_range")
        known_range = (
            target_range(float(raw_range[0]), float(raw_range[1]), float(raw_range[2]))
            if isinstance(raw_range, list)
            and len(raw_range) == 3
            and all(
                isinstance(item, int | float) and not isinstance(item, bool) for item in raw_range
            )
            else None
        )
        return cls(
            mode_on=flag("mode_on", True),
            target=plausible_target(data.get("target")),
            override_until=number("override_until"),
            override_schedule=schedule if isinstance(schedule, bool) else None,
            override_c1_notified=flag("override_c1_notified"),
            demand=flag("demand"),
            above_since=number("above_since"),
            last_start=number("last_start"),
            last_stop=number("last_stop"),
            running=flag("running"),
            starts=[
                float(item)
                for item in (starts if isinstance(starts, list) else [])
                if isinstance(item, int | float) and not isinstance(item, bool)
            ],
            unit_cooling=cooling if isinstance(cooling, bool) else None,
            absorbed=(
                (float(absorbed[0]), float(absorbed[1]))
                if isinstance(absorbed, list)
                and len(absorbed) == 2
                and all(
                    isinstance(item, int | float) and not isinstance(item, bool)
                    for item in absorbed
                )
                else None
            ),
            quiet_seen=flag("quiet_seen"),
            quiet_fan_done=flag("quiet_fan_done"),
            quiet_switch_done=flag("quiet_switch_done"),
            restore_due=flag("restore_due"),
            fan_before_quiet=fan if isinstance(fan, str) else None,
            person_fan=flag("person_fan"),
            c1_notified_day=day if isinstance(day, str) else None,
            unit_range=(
                (known_range.minimum, known_range.maximum, known_range.step)
                if known_range is not None
                else None
            ),
            exists=True,
        )


def restored_moment(
    moment: float | None, now: float, longest: float, what: str, *, instead: str = "is not used"
) -> float | None:
    """A moment read from the state file, or ``None`` when it lies further ahead of ``now`` than
    ``longest`` seconds, the longest time that could have produced it (an override's end:
    ``override_max``; a start or a stop: none), and ``RESTORED_TOLERANCE``. Such a moment was
    stored by a clock that was ahead (a start before the time was synchronised); one warning
    names ``what`` and what is done ``instead`` (issue #169)."""
    if moment is None or moment <= now + longest + RESTORED_TOLERANCE:
        return moment
    _LOGGER.warning(
        "The state file holds a moment %.0f s ahead of now for %s, more than the %.0f s it can "
        "lie ahead: it was stored by a clock that was ahead and %s",
        moment - now,
        what,
        longest,
        instead,
    )
    return None


def restored_moments(stored: Stored, now: float, timing: Timing, room: str) -> Stored:
    """``stored`` with the moments that lie further ahead than they can (``restored_moment``)
    replaced (C11, issues #169 and #188): an override that would end later than ``override_max``
    from now is cut to end ``override_max`` from now, as the heating's (also when
    ``override_max`` was lowered since), and the last start and stop, the start delay's start
    and the starts of the last hour (``max_starts_per_hour``) count as just now, as C5 counts a
    time it does not know, so that ``min_off`` is not cut short and nothing waits longer than C4
    and C5 say."""
    result = replace(stored, starts=list(stored.starts))
    name = f"room {room}"
    override_max = timing.override_max.total_seconds()
    if (
        result.override_until is not None
        and restored_moment(
            result.override_until,
            now,
            override_max,
            f"{name}: the end of the override",
            instead=f"is cut to {override_max:.0f} s from now",
        )
        is None
    ):
        result.override_until = now + override_max

    def started(moment: float | None, what: str) -> float | None:
        kept = restored_moment(moment, now, 0.0, f"{name}: {what}", instead="counts as now")
        return now if moment is not None and kept is None else kept

    result.last_start = started(result.last_start, "the last start")
    result.last_stop = started(result.last_stop, "the last stop")
    result.above_since = started(result.above_since, "the start delay")
    result.starts = [
        moment
        for start in result.starts
        if (moment := started(start, "a start of the last hour")) is not None
    ]
    return result


# --- The room ---------------------------------------------------------------------------------


def _local_time_default(seconds: float) -> str:
    return f"{seconds:.0f}"


def _signature(command: Command) -> tuple[Any, ...]:
    """What makes two commands the same command (C10: a refused one is not repeated)."""
    return (command.kind, command.domain, command.service, tuple(sorted(command.data.items())))


class RoomLogic:
    """The rules of concept section 14.3 for one cooled room."""

    def __init__(
        self,
        config: RoomConfig,
        stored: Stored | None = None,
        *,
        day_key: Callable[[float], str] = lambda seconds: str(int(seconds // 86400)),
        format_time: Callable[[float], str] = _local_time_default,
    ) -> None:
        """Start from what was stored, or from the configuration's first-start values."""
        self.config = config
        self.timing = config.timing
        self._day_key = day_key
        self._format_time = format_time
        state = stored if stored is not None else Stored()
        self.state = replace(state, starts=list(state.starts))
        if self.state.target is None:
            self.state.target = config.target
        self._has_stored = state.exists
        self.unit: UnitReport | None = None
        self._seen = False  # a reachable report since this start
        self._last_key: tuple[str | None, float | None] | None = None
        self.started = False
        self.waiting_until: float | None = None
        self.unreachable_since: float | None = None
        self._unreachable_notified = False
        self.pending: _Pending | None = None
        self._failures = 0
        self.unresponsive = False
        self._retry_at: float | None = None
        self._unresponsive_notified = False
        self.refused: str | None = None
        self._refused_at: tuple[Any, ...] | None = None
        # The refused command itself and when it was refused: only it is held back (C10).
        self._refused_command: tuple[Any, ...] | None = None
        self._refused_time: float | None = None
        self._commands: list[float] = []
        self._last_command_at: float | None = None
        self._schedule_seen: bool | None = None
        self._sensor_notified = False
        self._attention_notified: set[str] = set()
        self.switch_state: bool | None = None
        # What the last evaluation found, for the entities.
        self.reason = Reason.STARTING
        self.temperature: float | None = None
        self.source: str | None = None
        self.radiators: RadiatorCheck = RadiatorCheck(holds=False, why="not checked", statuses={})
        self.problems: list[str] = []
        self.protection_until: float | None = None
        self.wanted_unit_target: float | None = None

    # --- the entities' view -------------------------------------------------------------------

    @property
    def target(self) -> float:
        """The room's cooling target T."""
        return self.config.target if self.state.target is None else self.state.target

    @property
    def target_range(self) -> TargetRange:
        """What the room's target may be set to: the range the unit reported last, kept across
        restarts, in 0.5 K steps (``room_range``), or the PortaSplit's until it has reported
        (work package 48)."""
        known = self.state.unit_range
        return room_range(TargetRange(*known)) if known is not None else DEFAULT_RANGE

    def fit_target(self) -> tuple[float, float] | None:
        """Bring a stored or configured target outside the range to the nearest accepted value;
        the old and new target when it changed. Only once the unit has reported its range: the
        default never rewrites a target."""
        if self.state.unit_range is None:
            return None
        before = self.target
        fitted = self.target_range.fit(before)
        if same(fitted, before):
            return None
        self.state.target = fitted
        return before, fitted

    @property
    def mode_on(self) -> bool:
        """Whether the room is switched on in the UI."""
        return self.state.mode_on

    @property
    def override_until(self) -> float | None:
        """When the current override ends, or None."""
        return self.state.override_until

    @property
    def cooling(self) -> bool:
        """Whether the unit cools now."""
        return self.unit is not None and self.unit.cooling

    @property
    def unit_status(self) -> UnitStatus:
        """The unit's status for the problem sensor."""
        if self.unit is None or not self.unit.reachable:
            return UnitStatus.UNREACHABLE
        if self.unresponsive:
            return UnitStatus.UNRESPONSIVE
        if self.refused is not None:
            return UnitStatus.REFUSED
        if self.pending is not None:
            return UnitStatus.PENDING
        if self._budget_full(self._now_hint):
            return UnitStatus.HELD
        return UnitStatus.OK

    _now_hint: float = 0.0

    def stored(self) -> Stored:
        """What is stored now."""
        return replace(self.state, starts=list(self.state.starts))

    # --- a person in the UI -------------------------------------------------------------------

    def set_mode(self, now: float, on: bool) -> None:
        """The room switched on or off in the UI. Off ends an override and a run at once (C5,
        C9)."""
        if not on:
            self._end_override()
        self.state.mode_on = on

    def set_target(self, now: float, target: float) -> None:
        """A new cooling target set in the UI (C4)."""
        self.state.target = target

    def resume(self, now: float) -> None:
        """The resume button or service: the override ends, and a refused or unresponsive unit
        is tried again at once (C9, C10)."""
        self._end_override()
        self._clear_refusal()
        if self.unresponsive:
            self._retry_at = now

    # --- what is heard ------------------------------------------------------------------------

    def home_assistant_started(self, now: float) -> None:
        """Home Assistant has started: nothing was sent before; the waiting time of C8 runs."""
        self.started = True
        self.waiting_until = now + self.timing.confirm_timeout.total_seconds()

    def switch_report(self, now: float, on: bool | None) -> None:
        """The outdoor unit's silent switch reported. Confirms a pending silent command."""
        self.switch_state = on
        pending = self.pending
        if (
            pending is not None
            and pending.command.kind == "silent"
            and on is pending.command.switch
        ):
            self._confirmed()

    def unit_report(self, now: float, report: UnitReport) -> list[Action]:
        """The unit's climate entity was written: a change or the same state again."""
        self._now_hint = now
        actions: list[Action] = []
        previous = self.unit
        self.unit = report
        if report.reachable and (
            known := target_range(report.min_temp, report.max_temp, report.step)
        ):
            self.state.unit_range = (known.minimum, known.maximum, known.step)
        if not report.reachable:
            if self.unreachable_since is None:
                self.unreachable_since = now
                # Nothing is sent and nothing is kept to be sent later (C8).
                self.pending = None
            return actions
        key = (report.mode, report.target)
        if self.unreachable_since is not None or not self._seen:
            self._back(now, report)
            if self._unreachable_notified:
                self._unreachable_notified = False
                actions.append(
                    Notify(
                        "unreachable",
                        f"{self.config.name}: the air conditioner ({self.config.unit}) can be "
                        "reached again. Cooling follows the rules again in a moment.",
                    )
                )
            self.unreachable_since = None
            self._last_key = key
            self._track_power(now, previous, report)
            return actions
        if self._refused_at is not None and self._refused_at != key:
            # A refused command is tried again once the unit's state changes (C10).
            self._clear_refusal()
        changed = key != self._last_key
        fan_changed = previous is not None and previous.fan != report.fan
        handled = self._confirm(now, report)
        if changed and not handled and not self._waiting(now):
            preset = report.preset_active or (previous is not None and previous.preset_active)
            target_only = self._last_key is not None and self._last_key[0] == report.mode
            if not (preset and target_only):
                actions += self._hand_change(now, previous, report)
        if (
            fan_changed
            and not handled
            and self.state.quiet_fan_done
            and not self._waiting(now)
            and self.state.override_until is None
        ):
            # A person changed the fan during quiet hours: it is left as they set it (C6).
            self.state.person_fan = True
        self._last_key = key
        self._track_power(now, previous, report)
        return actions

    def _track_power(self, now: float, previous: UnitReport | None, report: UnitReport) -> None:
        was = previous is not None and previous.cooling
        if was and not report.cooling:
            self.state.last_stop = now
            self.state.running = False
        if report.cooling != self.state.unit_cooling:
            self.state.unit_cooling = report.cooling
        if not report.cooling:
            self.state.running = False

    def _back(self, now: float, report: UnitReport) -> None:
        """The first report since the start, or the first after the unit was unreachable (C5,
        C8, C11)."""
        state = self.state
        first = not self._seen
        self._seen = True
        self._clear_refusal()
        # The unit answers again: the failures before count no more (C8, C10).
        self.pending = None
        self._failures = 0
        self.unresponsive = False
        self._retry_at = None
        self._unresponsive_notified = False
        if self.started:
            self.waiting_until = now + self.timing.confirm_timeout.total_seconds()
        unknown = (not self._has_stored) or (not first) or self.unreachable_since is not None
        if unknown:
            # Nothing stored, or the unit was unreachable: its times count as just now.
            state.last_start = now
            state.last_stop = now
            state.running = False
        elif state.unit_cooling is not None and state.unit_cooling != report.cooling:
            # It changed at an unknown time during the outage.
            if report.cooling:
                state.last_start = now
                state.running = False
            else:
                state.last_stop = now
                state.running = False
        state.unit_cooling = report.cooling

    def _waiting(self, now: float) -> bool:
        return not self.started or (self.waiting_until is not None and now < self.waiting_until)

    def _confirm(self, now: float, report: UnitReport) -> bool:
        """Whether this report confirms the command in flight (C10)."""
        pending = self.pending
        if pending is None:
            return False
        command = pending.command
        if command.kind == "silent":
            return False
        if command.kind == "fan":
            if report.fan == command.fan:
                self._confirmed()
                return True
            return False
        if pending.awaiting_target:
            if self._absorb(report.target, command.target):
                self._confirmed()
                return True
            # Outside 1 K in the confirming report and the next: not the unit's rounding.
            self._confirmed()
            return False
        if report.mode != command.mode:
            return False
        if (
            command.kind == "target"
            and not same(report.target, command.target)
            and same(report.target, pending.before)
        ):
            # The target is as it was before the command: not confirmed yet.
            return False
        if command.kind == "stop":
            self.state.running = False
            self._confirmed()
            return True
        if command.kind == "start":
            self.state.last_start = now
            self.state.running = True
        if command.target is None or report.preset_active:
            self._confirmed()
            return True
        if self._absorb(report.target, command.target):
            self._confirmed()
            return True
        pending.awaiting_target = True
        return True

    def _absorb(self, reported: float | None, sent: float | None) -> bool:
        """Whether ``reported`` is within 1 K of ``sent``: then it is the unit's own rounding,
        remembered so that it is not corrected (C10)."""
        if reported is None or sent is None or abs(reported - sent) > CONFIRM_WINDOW + _TOLERANCE:
            return False
        self.state.absorbed = (sent, reported)
        return True

    def _confirmed(self) -> None:
        self.pending = None
        self._failures = 0
        self.unresponsive = False
        self._unresponsive_notified = False
        self._retry_at = None

    def _hand_change(
        self, now: float, previous: UnitReport | None, report: UnitReport
    ) -> list[Action]:
        """A report the system did not cause: an override (C9)."""
        actions: list[Action] = []
        state = self.state
        was_running = state.running or (
            previous is not None
            and previous.cooling
            and (self.reason in (Reason.COOLING, Reason.PROTECTION))
        )
        self.pending = None
        if state.override_until is None:
            state.override_schedule = self._schedule_seen
            state.override_c1_notified = False
        state.override_until = now + self.timing.override_max.total_seconds()
        if was_running and not report.cooling:
            actions.append(
                Notify(
                    "stopped",
                    f"{self.config.name}: the air conditioner stopped while the system was "
                    "cooling, by itself or by a person. If nobody switched it off, its water "
                    "tank may be full (P1 or EH44 on its display). The system leaves it off until "
                    f"{self._format_time(state.override_until)}, the next change of the "
                    "schedule, or the resume button.",
                )
            )
        state.running = False
        return actions

    def _end_override(self) -> None:
        state = self.state
        state.override_until = None
        state.override_schedule = None
        state.override_c1_notified = False

    def _clear_refusal(self) -> None:
        self.refused = None
        self._refused_at = None
        self._refused_command = None
        self._refused_time = None

    def command_result(self, now: float, command: Command, error: str | None) -> None:
        """The runtime sent ``command``; ``error`` is Home Assistant's refusal, if any."""
        if error is None:
            return
        # This command is not repeated until the unit's state changes (C10); other commands, and
        # a stop in any case, still go out.
        self.pending = None
        self.refused = error
        self._refused_command = _signature(command)
        self._refused_time = now
        self._refused_at = (self.unit.mode, self.unit.target) if self.unit is not None else None
        if command.kind == "silent":
            self._refused_at = ("silent", self.switch_state)

    # --- evaluation ---------------------------------------------------------------------------

    def evaluate(self, now: float, env: Environment, heating: Heating) -> list[Action]:
        """Apply C1 to C12 now; return what is to be done."""
        self._now_hint = now
        actions: list[Action] = []

        # The silent switch's refusal ends with its change, like the unit's.
        refused = self._refused_at
        if refused is not None and refused[0] == "silent" and refused[1] is not env.silent_switch:
            self._clear_refusal()
        self.switch_state = env.silent_switch

        # Before Home Assistant has started, the schedules may not exist yet: a missing one would
        # count as on, a missing quiet schedule as off. Their changes are taken only from then on.
        if self.started:
            self._schedule_changes(now, env)
        return self._decide(now, env, heating, actions)

    def _schedule_changes(self, now: float, env: Environment) -> None:
        """The override's end (C9) and quiet hours beginning and ending (C6)."""
        state = self.state
        unit = self.unit
        # The override ends at override_max or the next change of the room's schedule (C9).
        if self._schedule_seen is not None and env.schedule != self._schedule_seen:
            self._end_override()
        if state.override_until is not None and (
            now >= state.override_until
            or (state.override_schedule is not None and env.schedule != state.override_schedule)
        ):
            self._end_override()
        self._schedule_seen = env.schedule

        # Quiet hours begin and end (C6).
        if env.quiet and not state.quiet_seen:
            state.fan_before_quiet = (
                unit.fan if unit is not None and unit.on and unit.fan else FAN_AUTO
            )
            state.person_fan = False
            state.quiet_fan_done = False
            state.quiet_switch_done = False
            state.restore_due = False
        elif not env.quiet and state.quiet_seen:
            state.restore_due = state.quiet_fan_done or state.quiet_switch_done
            state.quiet_fan_done = False
            state.quiet_switch_done = False
        state.quiet_seen = env.quiet

    def _decide(
        self, now: float, env: Environment, heating: Heating, actions: list[Action]
    ) -> list[Action]:
        """C1 to C12 on what was heard: the reason, the notifications and the command."""
        state = self.state
        timing = self.timing
        unit = self.unit
        reachable = unit is not None and unit.reachable

        # The deciding temperature (C3) and the start delay (C4).
        if env.sensor is not None:
            temperature, source = env.sensor, self.config.temperature_sensor
        elif reachable and unit is not None and unit.current is not None:
            temperature, source = unit.current, self.config.unit
        else:
            temperature, source = None, None
        self.temperature, self.source = temperature, source
        target = self.target
        if temperature is None:
            state.above_since = None
            state.demand = False
        else:
            if temperature >= target + timing.start_above - _TOLERANCE:
                if state.above_since is None:
                    state.above_since = now
                if now - state.above_since >= timing.start_delay.total_seconds() - 1e-6:
                    state.demand = True
            else:
                state.above_since = None
            if temperature <= target - timing.stop_below + _TOLERANCE:
                state.demand = False

        check = radiators_off(heating)
        self.radiators = check
        can_cool = reachable and unit is not None and COOL in unit.modes
        self.wanted_unit_target = (
            unit_target(target, timing, unit.min_temp, unit.max_temp) if unit is not None else None
        )

        # What C1 to C7 want.
        want: str | None
        urgent = False
        if state.override_until is not None:
            reason, want = Reason.OVERRIDE, None
        elif not state.mode_on:
            reason, want, urgent = Reason.ROOM_OFF, OFF, True
        elif not reachable:
            reason, want = Reason.UNREACHABLE, None
        elif self._waiting(now):
            reason, want = Reason.STARTING, None
        elif not can_cool:
            reason, want = Reason.CANNOT_COOL, OFF
        elif not check.holds:
            reason, want, urgent = Reason.HEATING, OFF, True
        elif not env.occupied:
            reason, want = Reason.AWAY, OFF
        elif not env.schedule:
            reason, want = Reason.SCHEDULE, OFF
        elif temperature is None:
            reason, want = Reason.NO_TEMPERATURE, OFF
        elif state.demand:
            reason, want = Reason.COOLING, COOL
        elif state.above_since is not None:
            reason, want = Reason.START_DELAY, OFF
        else:
            reason, want = Reason.IDLE, OFF

        # The compressor's protection (C5).
        self.protection_until = None
        self._prune(now)
        if (
            want == OFF
            and unit is not None
            and unit.cooling
            and not urgent
            and state.last_start is not None
        ):
            until = state.last_start + timing.min_run.total_seconds()
            if now < until:
                reason, want, self.protection_until = Reason.PROTECTION, None, until
        if want == COOL and unit is not None and not unit.cooling:
            until = self._start_allowed_at()
            if now < until:
                reason, want, self.protection_until = Reason.PROTECTION, None, until
        self.reason = reason

        # Notifications of C1, C9 and the room sensor (C12).
        should_cool = (
            state.mode_on
            and state.override_until is None
            and reachable
            and can_cool
            and not self._waiting(now)
            and env.occupied
            and env.schedule
            and temperature is not None
            and state.demand
        )
        actions += self._notify_c1(now, should_cool, check)
        if (
            state.override_until is not None
            and unit is not None
            and unit.cooling
            and not check.holds
            and not state.override_c1_notified
        ):
            state.override_c1_notified = True
            actions.append(
                Notify(
                    "hand_cooling",
                    f"{self.config.name}: the air conditioner cools by hand while the radiators "
                    f"are not confirmed off ({check.why}). It and the heating may work against "
                    "each other.",
                )
            )
        actions += self._notify_sensor(env)
        actions += self._notify_unreachable(now)

        # The command in flight (C10).
        actions += self._timeouts(now)

        # The command to send, if any.
        command = self._command(now, want, env)
        if command is not None and self._may_send(now, command, urgent=urgent):
            actions.append(command)
            self._sent(now, command)

        self.problems = self._problems(now, env, check, can_cool)
        return actions

    def _prune(self, now: float) -> None:
        self.state.starts = [t for t in self.state.starts if now - t < HOUR]
        self._commands = [t for t in self._commands if now - t < HOUR]

    def _start_allowed_at(self) -> float:
        state = self.state
        timing = self.timing
        allowed = 0.0
        if state.last_stop is not None:
            allowed = state.last_stop + timing.min_off.total_seconds()
        if len(state.starts) >= timing.max_starts_per_hour:
            allowed = max(allowed, sorted(state.starts)[-timing.max_starts_per_hour] + HOUR)
        return allowed

    def _command(self, now: float, want: str | None, env: Environment) -> Command | None:
        unit = self.unit
        if unit is None or not unit.reachable or self.state.override_until is not None:
            return None
        if self._waiting(now):
            return None
        entity = self.config.unit
        if want == OFF and unit.on:
            return Command(
                "stop",
                "climate",
                "set_hvac_mode",
                {"entity_id": entity, "hvac_mode": OFF},
                mode=OFF,
            )
        wanted = self.wanted_unit_target
        if want == COOL and wanted is not None:
            if not unit.cooling:
                if unit.preset_active:
                    return Command(
                        "start",
                        "climate",
                        "set_hvac_mode",
                        {"entity_id": entity, "hvac_mode": COOL},
                        mode=COOL,
                    )
                return Command(
                    "start",
                    "climate",
                    "set_temperature",
                    {"entity_id": entity, "temperature": wanted, "hvac_mode": COOL},
                    mode=COOL,
                    target=wanted,
                )
            if not unit.preset_active and not self._target_matches(wanted, unit.target):
                return Command(
                    "target",
                    "climate",
                    "set_temperature",
                    {"entity_id": entity, "temperature": wanted, "hvac_mode": COOL},
                    mode=COOL,
                    target=wanted,
                )
        return self._quiet_command(unit, want, env)

    def _target_matches(self, wanted: float, reported: float | None) -> bool:
        if same(wanted, reported):
            return True
        absorbed = self.state.absorbed
        return absorbed is not None and same(absorbed[0], wanted) and same(absorbed[1], reported)

    def _quiet_command(
        self, unit: UnitReport, want: str | None, env: Environment
    ) -> Command | None:
        """Quiet hours: the fan and the silent switch, once at each change (C6)."""
        state = self.state
        entity = self.config.unit
        switch = self.config.silent_switch
        if env.quiet and unit.cooling and (want == COOL or self.reason == Reason.PROTECTION):
            if not state.quiet_fan_done:
                if unit.fan == FAN_SILENT or FAN_SILENT not in unit.fan_modes:
                    state.quiet_fan_done = True
                else:
                    return Command(
                        "fan",
                        "climate",
                        "set_fan_mode",
                        {"entity_id": entity, "fan_mode": FAN_SILENT},
                        fan=FAN_SILENT,
                    )
            if not state.quiet_switch_done:
                if switch is None or env.silent_switch is True:
                    state.quiet_switch_done = True
                elif env.silent_switch is False:
                    return Command(
                        "silent", "switch", "turn_on", {"entity_id": switch}, switch=True
                    )
            return None
        if not env.quiet and state.restore_due:
            fan = state.fan_before_quiet or FAN_AUTO
            if (
                not state.person_fan
                and unit.fan is not None
                and unit.fan != fan
                and fan in unit.fan_modes
            ):
                return Command(
                    "fan",
                    "climate",
                    "set_fan_mode",
                    {"entity_id": entity, "fan_mode": fan},
                    fan=fan,
                )
            if switch is not None and env.silent_switch is True:
                return Command("silent", "switch", "turn_off", {"entity_id": switch}, switch=False)
            state.restore_due = False
            state.person_fan = False
            state.fan_before_quiet = None
        return None

    def _may_send(self, now: float, command: Command, *, urgent: bool) -> bool:
        """Whether ``command`` may go out now (C10). A stop is never held back for long: a refused
        command holds back only its own repeat, and a stop by C1 or by the room switched off
        (``urgent``) goes out also while the unit is unresponsive or the budget is used up; the
        command in flight and the spacing still apply to it."""
        stop = command.kind == "stop"
        urgent_stop = stop and urgent
        if self.pending is not None:
            return False
        if self._refused_command is not None and _signature(command) == self._refused_command:
            if not stop:
                return False
            # A refused stop is tried again after the confirmation time, not at every report.
            refused_at = self._refused_time if self._refused_time is not None else now
            if now < refused_at + self.timing.confirm_timeout.total_seconds():
                return False
        if (
            self.unresponsive
            and not urgent_stop
            and (self._retry_at is None or now < self._retry_at)
        ):
            return False
        if self._last_command_at is not None and (
            now < self._last_command_at + self.timing.command_spacing.total_seconds()
        ):
            return False
        return urgent_stop or not self._budget_full(now)

    def _budget_full(self, now: float) -> bool:
        recent = [t for t in self._commands if now - t < HOUR]
        return len(recent) >= self.timing.command_budget_per_hour

    def _sent(self, now: float, command: Command) -> None:
        self.pending = _Pending(command, now, self.unit.target if self.unit is not None else None)
        self._commands.append(now)
        self._last_command_at = now
        if self.unresponsive:
            self._retry_at = now + self.timing.retry_interval.total_seconds()
        if command.kind == "start":
            self.state.starts.append(now)
        if command.kind == "fan" and self.state.quiet_seen:
            self.state.quiet_fan_done = True
        if command.kind == "silent" and command.switch:
            self.state.quiet_switch_done = True

    def _timeouts(self, now: float) -> list[Action]:
        pending = self.pending
        if pending is None:
            return []
        if now < pending.sent_at + self.timing.confirm_timeout.total_seconds():
            return []
        # Not confirmed in time: sent again at most resend_attempts times (C10).
        self.pending = None
        if pending.awaiting_target:
            return []
        self._failures += 1
        if self._failures <= self.timing.resend_attempts:
            if pending.command.kind == "fan":
                self.state.quiet_fan_done = False
            if pending.command.kind == "silent" and pending.command.switch:
                self.state.quiet_switch_done = False
            return []
        if pending.command.kind == "fan":
            self.state.quiet_fan_done = False
        if pending.command.kind == "silent" and pending.command.switch:
            self.state.quiet_switch_done = False
        self.unresponsive = True
        self._retry_at = now + self.timing.retry_interval.total_seconds()
        if self._unresponsive_notified:
            return []
        self._unresponsive_notified = True
        return [
            Notify(
                "unresponsive",
                f"{self.config.name}: the air conditioner ({self.config.unit}) did not confirm "
                f"{1 + self.timing.resend_attempts} commands in a row. The system tries again "
                "every "
                f"{self.timing.retry_interval.total_seconds() / 60:g} minutes.",
            )
        ]

    def _notify_c1(self, now: float, should_cool: bool, check: RadiatorCheck) -> list[Action]:
        if not should_cool or check.holds:
            if check.holds:
                self._attention_notified.clear()
            return []
        actions: list[Action] = []
        attention = [entity for entity in check.attention if entity not in self._attention_notified]
        day = self._day_key(now)
        advice = (
            " Check the named thermostats: their batteries, whether they are paired, and "
            "whether the FRITZ!Box's own summer mode or the key lock refuses commands."
        )
        if attention:
            # A thermostat that needs a person is named in a notification of its own, which
            # also says why the room does not cool: the day's general one is not sent as well.
            self._attention_notified.update(attention)
            self.state.c1_notified_day = day
            names = ", ".join(f"{entity} ({check.statuses[entity]})" for entity in attention)
            actions.append(
                Notify(
                    "thermostats",
                    f"{self.config.name} does not cool because of {names}.{advice}",
                )
            )
        elif self.state.c1_notified_day != day:
            self.state.c1_notified_day = day
            actions.append(
                Notify(
                    "heating",
                    f"{self.config.name} should cool but does not: the radiators are not "
                    f"confirmed off ({check.why}).",
                )
            )
        return actions

    def _notify_sensor(self, env: Environment) -> list[Action]:
        sensor = self.config.temperature_sensor
        if sensor is None:
            return []
        if env.sensor_problem is None:
            if self._sensor_notified:
                self._sensor_notified = False
                return [Dismiss("sensor")]
            return []
        if self._sensor_notified:
            return []
        self._sensor_notified = True
        return [
            Notify(
                "sensor",
                f"{self.config.name}: the room sensor {sensor} is {env.sensor_problem}; the air "
                "conditioner's own reading decides meanwhile.",
            )
        ]

    def _notify_unreachable(self, now: float) -> list[Action]:
        since = self.unreachable_since
        if since is None or self._unreachable_notified:
            return []
        if now < since + self.timing.unreachable_grace.total_seconds():
            return []
        self._unreachable_notified = True
        return [
            Notify(
                "unreachable",
                f"{self.config.name}: the air conditioner ({self.config.unit}) cannot be reached "
                f"since {self._format_time(since)}. Nothing is sent to it meanwhile.",
            )
        ]

    def _problems(
        self, now: float, env: Environment, check: RadiatorCheck, can_cool: bool
    ) -> list[str]:
        problems: list[str] = []
        unit = self.unit
        since = self.unreachable_since
        if since is not None and now >= since + self.timing.unreachable_grace.total_seconds():
            problems.append(
                f"The air conditioner {self.config.unit} cannot be reached since "
                f"{self._format_time(since)}."
            )
        if unit is not None and unit.reachable and not can_cool:
            problems.append(f"The air conditioner {self.config.unit} does not offer the mode cool.")
        if self.unresponsive:
            problems.append(f"The air conditioner {self.config.unit} does not confirm commands.")
        if self.refused is not None:
            problems.append(f"Home Assistant refused a command: {self.refused}")
        if self._budget_full(now):
            problems.append(
                "The command budget of the hour is used up; commands are held until it renews."
            )
        if env.sensor_problem is not None:
            problems.append(
                f"The room sensor {self.config.temperature_sensor} is {env.sensor_problem}; the "
                "air conditioner's own reading decides."
            )
        for entity in check.attention:
            problems.append(
                f"The thermostat {entity} is {check.statuses[entity]} and keeps the room from "
                "cooling."
            )
        for entity in env.missing:
            problems.append(f"The entity {entity} does not exist.")
        return problems

    # --- time ---------------------------------------------------------------------------------

    def next_wakeup(self, now: float) -> float | None:
        """When the rules have to be applied again without a report."""
        state = self.state
        timing = self.timing
        times: list[float] = []
        if state.above_since is not None and not state.demand:
            times.append(state.above_since + timing.start_delay.total_seconds())
        if self.waiting_until is not None and now < self.waiting_until:
            times.append(self.waiting_until)
        if self.pending is not None:
            times.append(self.pending.sent_at + timing.confirm_timeout.total_seconds())
        if self._last_command_at is not None:
            times.append(self._last_command_at + timing.command_spacing.total_seconds())
        if self.protection_until is not None:
            times.append(self.protection_until)
        if state.override_until is not None:
            times.append(state.override_until)
        if self.unreachable_since is not None and not self._unreachable_notified:
            times.append(self.unreachable_since + timing.unreachable_grace.total_seconds())
        if self.unresponsive and self._retry_at is not None:
            times.append(self._retry_at)
        if self._commands:
            times.append(min(self._commands) + HOUR)
        future = [t for t in times if t > now]
        return min(future) if future else None
