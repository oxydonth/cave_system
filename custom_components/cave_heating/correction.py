"""The room-sensor correction: concept section 5.13 (work package 13).

A thermostat without an input for an external temperature, such as a FRITZ!Smart Thermo 302,
regulates on its own sensor next to the radiator, which reads warmer than the room while the
radiator is warm. A room that names a ``temperature_sensor`` and says ``sensor_correction: true``
gets a slow, bounded correction: the target sent to its thermostats is the room's target plus an
offset, which moves every ``sensor_correction_interval`` by ``GAIN`` times what the room sensor is
below the room's target (above it: down), at most ``MAX_STEP``, never beyond
``sensor_correction_max`` either way, and never further beyond what the thermostats accept. The
room's own target, which the entities show and the costs count, stays what it is.

It does not move (``holding``) while moving would only wind it up: while the radiators are off, a
boost, away, a holiday or its warm-up, or a pre-heat is in effect, while a thermostat is held, has
a command in flight or cannot be reached, while the room's target has changed within the last
interval, while the room is already moving towards its target faster than ``SETTLING_RATE``, and
while the room is too warm with every thermostat reading at least ``CLOSED_ABOVE`` above the
target it has, its valve shut, as after a change to a lower target. It drops to zero at once when
the room sensor has no fresh reading, and when a target is set at the thermostat by hand: the hand
change wins (concept section 5.5), and the correction stays at zero until the override it became
has ended, and then starts again from zero.

Nothing here imports Home Assistant; ``runtime.py`` calls :meth:`Correction.update` at every
evaluation of the room and adds what it returns to the target it wants from the thermostats.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from typing import Any, Final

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
_TOLERANCE: Final = 1e-6


class CorrectionState(StrEnum):
    """What the correction does now: the room's attribute ``sensor_correction_state``."""

    ACTIVE = "active"  # follows the room sensor
    HOLDING = "holding"  # kept as it is, not moved now
    NO_SENSOR = "no_sensor"  # zero: the room sensor has no fresh reading
    HAND = "hand"  # zero: a change at the thermostat wins until its override ends


class Hold(StrEnum):
    """Why a kept correction does not move (the diagnostics' ``holding``)."""

    RADIATORS_OFF = "radiators_off"  # summer, the room switched off, the window pause
    BOOST = "boost"
    AWAY = "away"
    HOLIDAY = "holiday"  # the holiday or its warm-up
    PREHEAT = "preheat"
    THERMOSTATS = "thermostats"  # held, a command in flight, or none can be reached
    TARGET_CHANGED = "target_changed"  # within the last interval
    ON_ITS_WAY = "on_its_way"  # moving towards its target faster than SETTLING_RATE
    CLOSED = "closed"  # too warm, and the thermostats read above their target: valves shut
    LIMIT = "limit"  # at sensor_correction_max, or at what the thermostats accept
    STARTING = "starting"  # the first interval, or waiting for a reading after a restart


def _snap(value: float, step: float) -> float:
    """``value`` to the nearest multiple of ``step``, halves away from zero."""
    exact = Decimal(str(value)) / Decimal(str(step))
    return float(exact.quantize(Decimal(1), rounding=ROUND_HALF_UP) * Decimal(str(step)))


def _datetime(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


@dataclass(slots=True)
class Correction:
    """One room's correction."""

    max_offset: float
    interval: timedelta
    offset: float = 0.0  # K, before it is rounded to the thermostats' step
    state: CorrectionState = CorrectionState.NO_SENSOR
    holding: Hold | None = None
    # The end of the override a change at the thermostat became; the correction is zero while
    # that override lasts.
    hand_until: datetime | None = None
    due: datetime | None = None  # the next step
    last_target: float | None = None  # the room's target at the last step
    last_temperature: float | None = None  # the room sensor's reading at the last step
    checked: datetime | None = None  # the last step with a fresh reading, as stored
    # A correction taken from the state file is kept until this time, unless a fresh reading
    # comes first: after a restart the room sensor may take a while to report.
    keep_until: datetime | None = None

    def give_way(self, until: datetime) -> None:
        """A target set at the thermostat became an override that lasts until ``until``."""
        self.hand_until = until
        self._restart()
        self.state = CorrectionState.HAND

    def _restart(self) -> None:
        self.offset = 0.0
        self.holding = None
        self.due = None
        self.last_target = None
        self.last_temperature = None
        self.checked = None
        self.keep_until = None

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
    ) -> float:
        """Take the room as it is now and return what to add to its target.

        ``temperature`` is the room sensor's reading while it is fresh, else None;
        ``override_until`` the end of the room's override, if one is in effect; ``hold`` why
        the room does not let the correction move now, if anything; ``closed`` whether the
        thermostats read at least ``CLOSED_ABOVE`` above the target they have, so that their
        valves are shut and a lower target would change nothing.
        """
        if self.hand_until is not None:
            if override_until is not None and override_until == self.hand_until:
                self.state = CorrectionState.HAND
                return 0.0
            self.hand_until = None
            self._restart()
        if temperature is None:
            if self.keep_until is not None and now < self.keep_until:
                self._show(Hold.STARTING)
                return self.applied(target, limits)
            self._restart()
            self.state = CorrectionState.NO_SENSOR
            return 0.0
        self.keep_until = None
        if self.due is None:
            self.due = now + self.interval
            self.last_target, self.last_temperature = target, temperature
            self._show(hold or Hold.STARTING)
        elif now >= self.due:
            self._step(now, temperature, target, hold, limits, closed=closed)
            self.due = now + self.interval
        return self.applied(target, limits)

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
        before = self.offset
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
            or abs(self.offset - before) > _TOLERANCE
        ):
            self.checked = now

    def _on_its_way(self, error: float, change: float) -> bool:
        """Whether the room moves towards its target faster than ``SETTLING_RATE``."""
        rate = change / (self.interval.total_seconds() / 3600)
        return rate > SETTLING_RATE if error > 0 else rate < -SETTLING_RATE

    def _move(self, error: float, target: float, limits: Limits) -> Hold | None:
        """One step towards the room's target; ``LIMIT`` if a bound kept it from moving."""
        delta = max(-MAX_STEP, min(MAX_STEP, GAIN * error))
        moved = max(-self.max_offset, min(self.max_offset, self.offset + delta))
        # Not further beyond what the thermostats accept: a valve fully open at the maximum
        # can do no more (anti-windup); nor is a correction pulled back by it.
        if delta > 0:
            moved = min(moved, max(self.offset, limits.maximum - target))
        else:
            moved = max(moved, min(self.offset, limits.minimum - target))
        stuck = abs(moved - self.offset) <= _TOLERANCE
        self.offset = moved
        return Hold.LIMIT if stuck else None

    def applied(self, target: float, limits: Limits) -> float:
        """What is added to ``target`` now: the correction in the thermostats' step, within what
        they accept."""
        if self.state in (CorrectionState.HAND, CorrectionState.NO_SENSOR):
            return 0.0
        sent = limits.fit(target + _snap(self.offset, limits.step))
        return round(sent - target, 3)

    def next_deadline(self) -> datetime | None:
        """When the correction moves next, or a kept one is dropped without a fresh reading."""
        return self.keep_until or self.due

    def to_dict(self) -> dict[str, Any]:
        """The state file's form: the correction, the override it gives way to, and when it was
        last followed with a fresh reading."""
        return {
            "offset": round(self.offset, 4),
            "hand_until": self.hand_until.isoformat() if self.hand_until else None,
            "checked": self.checked.isoformat() if self.checked else None,
        }

    def restore(self, data: object, now: datetime, stale: timedelta) -> None:
        """Take what ``to_dict`` wrote. A correction last followed more than ``stale`` ago is
        dropped: the room may have changed meanwhile."""
        if not isinstance(data, Mapping):
            return
        self.hand_until = _datetime(data.get("hand_until"))
        if self.hand_until is not None:
            self.state = CorrectionState.HAND
        offset = data.get("offset")
        checked = _datetime(data.get("checked"))
        if (
            isinstance(offset, bool)
            or not isinstance(offset, int | float)
            or checked is None
            or now - checked > stale
            or checked > now
        ):
            return
        self.offset = max(-self.max_offset, min(self.max_offset, float(offset)))
        self.checked = checked
        self.keep_until = checked + stale
        if self.hand_until is None:
            self._show(Hold.STARTING)

    def diagnostics(self) -> dict[str, Any]:
        """Everything about the correction, for the diagnostics download."""
        return {
            "state": self.state.value,
            "holding": self.holding.value if self.holding else None,
            "offset": round(self.offset, 4),
            "max_offset": self.max_offset,
            "hand_until": self.hand_until.isoformat() if self.hand_until else None,
            "due": self.due.isoformat() if self.due else None,
            "last_target": self.last_target,
            "last_temperature": self.last_temperature,
            "checked": self.checked.isoformat() if self.checked else None,
            "keep_until": self.keep_until.isoformat() if self.keep_until else None,
        }
