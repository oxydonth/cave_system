"""The room-sensor correction: concept section 5.13 (work package 13).

A thermostat without an input for an external temperature, such as a FRITZ!Smart Thermo 302,
regulates on its own sensor next to the radiator, which reads warmer than the room while the
radiator is warm. A room that names a ``temperature_sensor`` and says ``sensor_correction: true``
gets a slow, bounded correction: the target sent to its thermostats is the room's target plus an
offset, which moves every ``sensor_correction_interval`` by ``GAIN`` times what the room sensor is
below the room's target (above it: down), at most ``MAX_STEP``, never beyond
``sensor_correction_max`` either way, and never further beyond what the thermostats accept. The
room's own target, which the entities show and the costs count, stays what it is.

While the home is away or on holiday it moves as on any evening: what was learnt at comfort beside
a hot radiator does not fit a room that only cools, and would open the valves well above the lower
target. It is remembered as it was before (``before_setback``) and taken up again, at once, with
the warm-up or the return. In a holiday's warm-up, which is at the comfort temperature and may last
for hours, it moves as in any comfort period.

It does not move (``holding``) while moving would only wind it up: while the radiators are off, a
boost or a pre-heat is in effect, while a thermostat is held, has a command in flight or cannot be
reached, while the room's target has changed within the last
interval, while the room is already moving towards its target faster than ``SETTLING_RATE``, and
while the room is too warm with every thermostat reading at least ``CLOSED_ABOVE`` above the
target it has, its valve shut, as after a change to a lower target, and while the room sensor has
not reported for ``QUIET_INTERVALS`` intervals, so that its reading may be frozen. It drops to
zero when the room sensor's reading turns stale, ``SENSOR_GRACE`` after the room sensor last
reported when it turns unavailable (back within that time, it goes on).

A turn at the thermostat's dial moves the room's target by as much (concept section 5.5), and the
display stays where it was turned to (:class:`Turn`).

A room with ``full_warmup: true`` also has what ``full_warmup.py`` adds: far below its target it is
sent the target plus the whole ``sensor_correction_max`` at once, while the correction goes on by
the rules above, and a warm-up begins with the correction that last held the room. So does a room
whose correction had dropped to zero, once the reason for that is over.

Nothing here imports Home Assistant; ``runtime.py`` calls :meth:`Correction.update` at every
evaluation of the room and adds what it returns to the target it wants from the thermostats.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal
from enum import StrEnum
from math import isfinite
from typing import Any, Final

from .clock_step import ClockStep
from .full_warmup import FullWarmup
from .limits import Limits

GAIN: Final = 0.5  # K of correction per K the room is off its target, per step
MAX_STEP: Final = 0.5  # K: the most one step moves the correction
DEAD_BAND: Final = 0.2  # K: within this of its target the room counts as there
SETTLING_RATE: Final = 0.5  # K per hour: a room moving towards its target faster is on its way
# K: a thermostat that reads this much above the target it has keeps its valve shut.
CLOSED_ABOVE: Final = 0.5
# The stored ``checked`` is renewed at least this often while the correction is followed, so
# that the state file is not written at every step.
REFRESH: Final = timedelta(hours=1)
# A room sensor that has not reported for this many intervals may have a frozen reading: the
# correction holds until it reports again, or until its reading turns stale.
QUIET_INTERVALS: Final = 2
# An unavailable room sensor keeps the correction held this long after it last reported: a
# short dropout of the sensor or its integration does not throw it away.
SENSOR_GRACE: Final = timedelta(minutes=30)
_TOLERANCE: Final = 1e-6


class CorrectionState(StrEnum):
    """What the correction does now: the room's attribute ``sensor_correction_state``."""

    ACTIVE = "active"  # follows the room sensor
    HOLDING = "holding"  # kept as it is, not moved now
    NO_SENSOR = "no_sensor"  # zero: the room sensor has no fresh reading
    # The whole sensor_correction_max is sent, whatever the correction does meanwhile: shown by
    # ``shown`` alone, never the correction's own state (``full_warmup.py``).
    FULL = "full"
    # Zero: the correction itself failed (an error, logged once). Set by ``runtime.py``, which
    # shows it while the failure lasts; never by the correction.
    FAILED = "failed"


class Hold(StrEnum):
    """Why a kept correction does not move (the diagnostics' ``holding``)."""

    RADIATORS_OFF = "radiators_off"  # summer, the room switched off, the window pause
    BOOST = "boost"
    PREHEAT = "preheat"
    THERMOSTATS = "thermostats"  # held, a command in flight, or none can be reached
    TARGET_CHANGED = "target_changed"  # within the last interval
    ON_ITS_WAY = "on_its_way"  # moving towards its target faster than SETTLING_RATE
    CLOSED = "closed"  # too warm, and the thermostats read above their target: valves shut
    LIMIT = "limit"  # at sensor_correction_max, or at what the thermostats accept
    # The room sensor has not reported for QUIET_INTERVALS intervals, or is unavailable for less
    # than SENSOR_GRACE.
    QUIET = "quiet"
    STARTING = "starting"  # the first interval, or waiting for a reading after a restart


def _snap(value: float, step: float) -> float:
    """``value`` to the nearest multiple of ``step``, halves away from zero."""
    exact = Decimal(str(value)) / Decimal(str(step))
    return float(exact.quantize(Decimal(1), rounding=ROUND_HALF_UP) * Decimal(str(step)))


def _within(value: float, bound: float, step: float) -> float:
    """``value``, a multiple of ``step``, cut back towards zero to the largest multiple of
    ``step`` that is at most ``bound`` in magnitude, if it is beyond that."""
    if abs(value) <= bound + _TOLERANCE:
        return value
    most = Decimal(str(bound)) / Decimal(str(step))
    largest = float(most.to_integral_value(rounding=ROUND_DOWN) * Decimal(str(step)))
    return largest if value > 0 else -largest


def _datetime(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float) or not isfinite(value):
        return None
    return float(value)


@dataclass(slots=True)
class Turn:
    """What a turn at the dial adds to the correction, for as long as its override lasts.

    The display stays where it was turned to, although the correction alone would show another
    figure, and the next turn has to know what the display stands for."""

    until: datetime  # the end of the override it became
    # K by which the dial asked for less (below zero: for more) than the room's lowest (highest)
    # target: turned back, the dial first undoes this.
    hidden: float = 0.0
    # K of the correction that are held back, so that the display stays.
    back: float = 0.0
    # What a full target adds in this override, None for the whole ``max_offset``.
    level: float | None = None
    # Only when the first turn came at a full target: the room's target until then and what the
    # display showed beyond it. The display falls by itself when the full target ends, and the
    # figure of before must not heat the room by as much then (``Correction.meant``).
    first: tuple[float, float] | None = None
    down: bool = False  # it asked for less than before

    def to_dict(self) -> dict[str, Any]:
        return {
            "until": self.until.isoformat(),
            "hidden": self.hidden,
            "back": round(self.back, 4),
            "level": self.level,
            "first": None if self.first is None else list(self.first),
            "down": self.down,
        }

    @classmethod
    def restored(cls, data: object) -> Turn | None:
        """What ``to_dict`` wrote; None when it cannot be read."""
        until = _datetime(data.get("until")) if isinstance(data, Mapping) else None
        if until is None or not isinstance(data, Mapping):
            return None
        hidden, back = _number(data.get("hidden")), _number(data.get("back"))
        turn = cls(until, hidden or 0.0, back or 0.0, _number(data.get("level")))
        turn.down = data.get("down") is True
        first = data.get("first")
        if isinstance(first, list) and len(first) == 2:
            target, distance = _number(first[0]), _number(first[1])
            if target is not None and distance is not None:
                turn.first = target, distance
        return turn


@dataclass(slots=True)
class Correction:
    """One room's correction."""

    max_offset: float
    interval: timedelta
    offset: float = 0.0  # K, before it is rounded to the thermostats' step
    state: CorrectionState = CorrectionState.NO_SENSOR
    holding: Hold | None = None
    # The last turn at the dial, while the override it became lasts.
    turn: Turn | None = None
    due: datetime | None = None  # the next step
    last_target: float | None = None  # the room's target at the last step
    last_temperature: float | None = None  # the room sensor's reading at the last step
    checked: datetime | None = None  # the last step with a fresh reading, as stored
    # A correction taken from the state file, or held while the room sensor is unavailable, is
    # kept until this time, unless a fresh reading comes first: after a restart the room sensor
    # may take a while to report.
    keep_until: datetime | None = None
    # How long ``keep_until`` lies after the time it counts from: never further from now, so
    # that a clock set back does not keep it for hours.
    keep_for: timedelta | None = None
    # When the room sensor last reported, as of the last update with a fresh reading.
    last_report: datetime | None = None
    # The correction as it was when the home went away or a holiday began, while either lasts.
    before_setback: float | None = None
    # The full target and the memory, only for a room with ``full_warmup: true``.
    full: FullWarmup | None = None
    # The room sensor and the thermostats ``full`` learnt with.
    identity: tuple[str, ...] = ()

    def meant(self, dial: float, distance: float, target: float) -> float:
        """The room's target that a dial turned to ``dial`` asks for, which may lie beyond the
        room's range. ``distance`` is how much more than the room's ``target`` the display showed.

        When a full target ends after a turn, the display falls by itself, to little more than
        the room's target. Turned back up, the dial asks for the target the room had before the
        first turn at most, or for what the figure would have meant then, if that is more."""
        meant = round(dial - distance, 3)
        if self.turn is None or self.turn.first is None:
            return meant
        first, shown = self.turn.first
        return min(meant, max(first, target - self.hidden, round(dial - shown, 3)))

    def turned(
        self,
        until: datetime,
        *,
        dial: float,
        meant: float,
        target: float,
        before: float,
        distance: float,
        limits: Limits,
    ) -> None:
        """The dial was turned to ``dial``, which asks for ``meant`` and became an override with
        ``target``, the nearest the room accepts, until ``until``. Before, the room's target was
        ``before``, and the display showed ``distance`` more. The display stays at ``dial``."""
        self._follow_setback(False)  # what it was before the home went away counts again
        first = self.turn.first if self.turn is not None else None
        if first is None and self.full_target:
            first = round(before - self.hidden, 3), distance
        self.turn = turn = Turn(until, first=first, down=meant < before - self.hidden)
        full, carried = self.full, round(dial - target, 3)
        if full is not None:
            full.runs = False
        clamped = abs(meant - target) > _TOLERANCE
        if self.state is not CorrectionState.NO_SENSOR:
            usual = self.applied(target, limits)
            if full is not None and not clamped and carried > usual + _TOLERANCE:
                # A full target goes on, with what the display carries of it, until the room is
                # there; what the correction itself has learnt stays.
                full.runs, turn.level = True, carried
                full.stored_report = full.reported  # as where one begins, for a restart
            elif abs(carried - usual) > _TOLERANCE:
                turn.back = self.offset - carried
        if clamped:
            turn.hidden = round(dial - meant - self.applied(target, limits), 3)

    @property
    def hidden(self) -> float:
        """K by which the dial asks for less than the room's target (:class:`Turn`)."""
        return 0.0 if self.turn is None else self.turn.hidden

    def _restart(self) -> None:
        self.offset = 0.0
        self.holding = None
        self.due = None
        self.last_target = None
        self.last_temperature = None
        self.checked = None
        self.keep_until = None
        self.keep_for = None
        self.last_report = None
        self.before_setback = None
        if self.turn is not None:
            self.turn.back = 0.0
        if self.full is not None:
            self.full.stop()

    def _follow_setback(self, setback: bool | None) -> None:
        """Remember the correction when a setback begins, and take it up again when it ends."""
        if setback and self.before_setback is None:
            self.before_setback = self.offset
        elif setback is False and self.before_setback is not None:
            self.offset, self.before_setback = self.before_setback, None

    def update(
        self,
        now: datetime,
        *,
        temperature: float | None,
        target: float,
        override_until: datetime | None,
        hold: Hold | None,
        limits: Limits,
        closed: bool = False,
        reported: datetime | None = None,
        unavailable: bool = False,
        setback: bool | None = False,
        warms: bool | None = None,
        starting: bool = False,
    ) -> float:
        """Take the room as it is now and return what to add to its target.

        ``temperature`` is the room sensor's reading while it is fresh, else None; ``reported``
        when the room sensor last reported; ``unavailable`` whether it is unavailable or
        unknown, rather than silent for too long; ``override_until`` the end of the room's
        override, if one is in effect; ``hold`` why the room does not let the correction move
        now, if anything; ``closed`` whether the thermostats read at least ``CLOSED_ABOVE``
        above the target they have, so that their valves are shut and a lower target would
        change nothing; ``setback`` whether the room is set back because the home is away or on
        holiday, None while its radiators are off, which neither begins nor ends a setback;
        ``warms`` whether the room's row warms it for people (comfort, a warm-up, a pre-heat, a
        boost), False with a lower target, None in an override and while the radiators are off;
        ``starting`` that Home Assistant still starts, so that the row may not be the right one
        yet and nothing is sent: what ``full_warmup.py`` does stands still.
        """
        if self.turn is not None and self.turn.until != override_until:
            self.turn = None
        self._follow_setback(setback)
        full = self.full
        if full is not None and not starting:
            ran = full.runs
            full.follow(
                now,
                temperature=temperature,
                target=target,
                reported=reported,
                warms=warms,
                goes_on=self.turn is not None and hold is not Hold.RADIATORS_OFF,
            )
            if hold is Hold.RADIATORS_OFF:
                full.radiators_off()
            self.offset = full.begin_with(self.offset, warms)
            if ran and not full.runs:
                self.due = None  # the target sent has just dropped: an interval's rest first
                turn = self.turn
                if turn is not None and turn.first and not turn.down and target >= turn.first[0]:
                    turn.first = None  # the room got what was asked for: a new beginning
            elif full.runs and not ran:
                self.checked = now  # kept for a restart, as after a step
        if temperature is None:
            if (
                unavailable
                and self.keep_until is None
                and self.last_report is not None
                and self.state in (CorrectionState.ACTIVE, CorrectionState.HOLDING)
            ):
                self.keep_until = self.last_report + SENSOR_GRACE
                self.keep_for = SENSOR_GRACE
                self._show(Hold.QUIET)
            if (
                self.keep_until is not None
                and self.keep_for is not None
                and self.keep_until - now > self.keep_for
            ):
                # The clock was set back: kept for at most that long from now, as ``due`` below.
                self.keep_until = now + self.keep_for
            if self.keep_until is not None and now < self.keep_until:
                # Kept as it is (taken from the state file, or within the grace).
                return self.applied(target, limits)
            self._restart()
            self.state = CorrectionState.NO_SENSOR
            return 0.0
        self.keep_until = None
        self.keep_for = None
        self.last_report = reported if reported is not None else now
        if (
            hold is None
            and reported is not None
            and now - reported > QUIET_INTERVALS * self.interval
        ):
            hold = Hold.QUIET
        if self.due is None:
            self.due = now + self.interval
            self.last_target, self.last_temperature = target, temperature
            self._show(hold or Hold.STARTING)
        elif now >= self.due:
            self._step(now, temperature, target, hold, limits, closed=closed)
            if full is not None:
                self._learn(full, target - temperature, warms)
            self.due = now + self.interval
        elif self.due - now > self.interval:
            # The clock was set back: the next step one interval from now, not hours later.
            self.due = now + self.interval
        return self.applied(target, limits)

    def clock_stepped(self, step: ClockStep) -> None:
        """The clock was set back: no step and no grace waits longer for it. The override that a
        turn at the dial became moves by the same (``RoomState.clock_stepped``)."""
        step.ends(self, "due", "keep_until")
        if self.turn is not None:
            step.ends(self.turn, "until")
        step.starts(self, "checked", "last_report")
        if self.full is not None:
            self.full.clock_stepped(step)

    def _learn(self, full: FullWarmup, below: float, warms: bool | None) -> None:
        """What a step says about the correction that holds the room (``full_warmup.py``)."""
        full.note_report()
        if warms:
            limit = self.holding is Hold.LIMIT
            full.learn(self.offset, below, free=self.holding is None, limit=limit)

    def _show(self, holding: Hold | None) -> None:
        self.holding = holding
        self.state = CorrectionState.ACTIVE if holding is None else CorrectionState.HOLDING

    def _step(
        self,
        now: datetime,
        temperature: float,
        target: float,
        hold: Hold | None,
        limits: Limits,
        *,
        closed: bool,
    ) -> None:
        previous, self.last_temperature = self.last_temperature, temperature
        changed = self.last_target is None or abs(target - self.last_target) > _TOLERANCE
        self.last_target = target
        before = self._usual
        error = target - temperature
        if hold is not None:
            self._show(hold)
        elif changed:
            self._show(Hold.TARGET_CHANGED)
        elif abs(error) <= DEAD_BAND:
            self._show(None)
        elif error < 0 and closed:
            # Cooling down with the valves shut, after a lower target: no lower one would help.
            self._show(Hold.CLOSED)
        elif previous is not None and self._on_its_way(error, temperature - previous):
            self._show(Hold.ON_ITS_WAY)
        else:
            self._show(self._move(error, target, limits))
        if (
            self.checked is None
            or now - self.checked >= REFRESH
            or abs(self._usual - before) > _TOLERANCE
        ):
            self.checked = now

    def _on_its_way(self, error: float, change: float) -> bool:
        """Whether the room moves towards its target faster than ``SETTLING_RATE``."""
        rate = change / (self.interval.total_seconds() / 3600)
        return rate > SETTLING_RATE if error > 0 else rate < -SETTLING_RATE

    def _move(self, error: float, target: float, limits: Limits) -> Hold | None:
        """One step towards the room's target; ``LIMIT`` if a bound kept it from moving. What a
        turn at the dial holds back of the correction is given back before that itself moves."""
        usual = self._usual
        delta = max(-MAX_STEP, min(MAX_STEP, GAIN * error))
        moved = max(-self.max_offset, min(self.max_offset, usual + delta))
        # Not further beyond what the thermostats accept: a valve fully open at the maximum
        # can do no more (anti-windup); nor is a correction pulled back by it.
        if delta > 0:
            moved = min(moved, max(usual, limits.maximum - target))
        else:
            moved = max(moved, min(usual, limits.minimum - target))
        change = moved - usual
        if self.turn is not None and self.turn.back * change > 0:
            given = min(abs(self.turn.back), abs(change))
            self.turn.back -= given if change > 0 else -given
            self.offset = moved + self.turn.back
        else:
            self.offset += change
        return Hold.LIMIT if abs(change) <= _TOLERANCE else None

    @property
    def _usual(self) -> float:
        """The correction without a full target: less what a turn at the dial holds back."""
        return self.offset - (self.turn.back if self.turn is not None else 0.0)

    def applied(self, target: float, limits: Limits) -> float:
        """What is added to ``target`` now: the correction, or the most of it while the full
        target is sent, in the thermostats' step, within what they accept."""
        if self.state is CorrectionState.NO_SENSOR:
            return 0.0
        wanted = self._usual
        if self.full_target:
            level = None if self.turn is None else self.turn.level
            wanted = self.max_offset if level is None else max(level, wanted)
        offset = _within(_snap(wanted, limits.step), self.max_offset, limits.step)
        sent = limits.fit(target + offset)
        return round(sent - target, 3)

    @property
    def full_target(self) -> bool:
        """Whether the whole ``max_offset`` is sent now."""
        return (
            self.full is not None and self.full.runs and self.state is not CorrectionState.NO_SENSOR
        )

    @property
    def shown(self) -> CorrectionState:
        """The room's attribute ``sensor_correction_state``."""
        return CorrectionState.FULL if self.full_target else self.state

    def next_deadline(self) -> datetime | None:
        """When the correction moves next, or a kept one is dropped without a fresh reading, or
        the full target ends without a new report of the room sensor."""
        due = self.keep_until or self.due
        ends = self.full.trusted_until if self.full is not None and self.full.runs else None
        return min((moment for moment in (due, ends) if moment is not None), default=None)

    def to_dict(self) -> dict[str, Any]:
        """The state file's form: the correction, when it was last followed with a fresh reading,
        and the turn at the dial whose override lasts."""
        before = self.before_setback
        stored: dict[str, Any] = {
            "offset": round(self.offset, 4),
            "checked": self.checked.isoformat() if self.checked else None,
            "before_setback": None if before is None else round(before, 4),
        }
        if self.full is not None:
            stored["full_warmup"] = self.full.to_dict() | {"identity": list(self.identity)}
        if self.turn is not None:
            stored["turn"] = self.turn.to_dict()
        return stored

    def set_full_warmup(self, on: bool, identity: tuple[str, ...]) -> None:
        """The room's ``full_warmup``, and the room sensor and thermostats it has now: with other
        ones, what was remembered is forgotten."""
        if not on:
            self.full = None
        elif self.full is None:
            self.full = FullWarmup()
        elif identity != self.identity:
            self.full.forget()
        self.identity = identity

    def bound(self, max_offset: float) -> None:
        """Keep what is and what was remembered within ``max_offset``, the bound from now on."""
        self.max_offset = max_offset
        self.offset = max(-max_offset, min(max_offset, self.offset))
        if self.before_setback is not None:
            self.before_setback = max(-max_offset, min(max_offset, self.before_setback))
        if self.full is not None:
            self.full.bound(max_offset)

    def restore(self, data: object, now: datetime, stale: timedelta) -> None:
        """Take what ``to_dict`` wrote. A correction last followed more than ``stale`` ago is
        dropped: the room may have changed meanwhile."""
        if not isinstance(data, Mapping):
            return
        self.turn = Turn.restored(data.get("turn"))
        if self.full is not None:
            self._restore_full(self.full, data.get("full_warmup"), now)
        offset = _number(data.get("offset"))
        checked = _datetime(data.get("checked"))
        if offset is None or checked is None or now - checked > stale or checked > now:
            if self.full is not None:
                self.full.lowered = True  # dropped here: as in ``FullWarmup.stop``
            if self.turn is not None:
                self.turn.back = 0.0
            return
        self.offset = offset
        self.before_setback = _number(data.get("before_setback"))
        self.bound(self.max_offset)
        self.checked = checked
        self.keep_until = checked + stale
        self.keep_for = stale
        self._show(Hold.STARTING)

    def _restore_full(self, full: FullWarmup, data: object, now: datetime) -> None:
        full.restore(data, now)
        known = data.get("identity") if isinstance(data, Mapping) else None
        if not isinstance(known, list) or tuple(known) != self.identity:
            full.forget()
        full.bound(self.max_offset)

    def follow_cut(self, stored: datetime | None, until: datetime) -> None:
        """The override that a turn at the dial became, stored to end at ``stored``, was cut to
        ``until`` at the restore (``logic.restored_end``, issue #188): what the turn left goes on
        until its new end (concept section 5.13). Nothing changes for another override."""
        if self.turn is not None and self.turn.until == stored:
            self.turn.until = until

    def diagnostics(self) -> dict[str, Any]:
        """Everything about the correction, for the diagnostics download."""
        return {
            "state": self.state.value,
            "holding": self.holding.value if self.holding else None,
            "offset": round(self.offset, 4),
            "max_offset": self.max_offset,
            "turn": None if self.turn is None else self.turn.to_dict(),
            "due": self.due.isoformat() if self.due else None,
            "last_target": self.last_target,
            "last_temperature": self.last_temperature,
            "checked": self.checked.isoformat() if self.checked else None,
            "keep_until": self.keep_until.isoformat() if self.keep_until else None,
            "last_report": self.last_report.isoformat() if self.last_report else None,
            "before_setback": self.before_setback,
            "full_warmup": None if self.full is None else self.full.to_dict(),
        }
