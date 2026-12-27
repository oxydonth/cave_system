"""The full target in a warm-up, and the correction kept for the next one: concept section 5.13
(work package 108), for a room with ``full_warmup: true``.

The correction (``correction.py``) finds its way in steps of a quarter of an hour, and goes down
again in every night's eco. So in a room far below its target it needs hours to get where it ends
anyway. Two things spare it that way:

* **The full target.** While the room is at least ``BEGIN`` below its target, its thermostats are
  sent the target plus the room's whole ``sensor_correction_max``, which is where the correction
  would climb to by itself, until the room is ``END`` below. The correction itself goes on by its
  own rules: it stands still while the room rises fast, and climbs in a room that rises slowly
  even so, which will need more than the last time. It is what is stored.
* **The memory.** The correction that last held the room at comfort is remembered (``held``), and
  a warm-up after a lower target begins with it, and so does what follows a drop to zero (the room
  sensor gone, a dial turned all the way down or up).

Both only in the rows that warm a room for people. The full target waits until something is
remembered: without it the room would fall back by a kelvin once it ends, so a room's first day is
as without the key. It needs a room sensor that has reported within ``TRUST`` and has not fallen by
``FALL`` meanwhile, as beside an open window that no contact reports. After it ended because the
room is warm, or because the sensor falls, it pauses for ``PAUSE``.

Nothing here imports Home Assistant.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Final

from .clock_step import ClockStep
from .values import moment, number

BEGIN: Final = 1.0  # K below its target: a room this cold gets the full target (P4's min_rise)
# K below its target: the end, where the correction's dead band begins and a warm-up counts as
# reached (P4). Ended earlier, rooms fell back and got there later than without the full target.
END: Final = 0.2
# The room sensor's last report counts this long, and a fall is looked for this far back.
TRUST: Final = timedelta(minutes=30)
FALL: Final = 0.5  # K below the highest reading within TRUST
PAUSE: Final = timedelta(hours=1)
SETTLED: Final = 0.5  # K: within this of its target the correction holds the room
SETTLED_STEPS: Final = 2  # steps in a row before the correction is remembered
_TOLERANCE: Final = 1e-6


@dataclass(slots=True)
class FullWarmup:
    """One room's full target and its memory."""

    runs: bool = False
    paused_until: datetime | None = None
    # When the room sensor last reported, and until when that counts.
    reported: datetime | None = None
    trusted_until: datetime | None = None
    # The highest readings within TRUST, falling: a reading at or below a later one is left out,
    # since the later one counts for longer.
    readings: list[tuple[datetime, float]] = field(default_factory=list)
    # The correction that last held the room at comfort; None until one did.
    held: float | None = None
    # The next row that warms the room takes ``held`` up: a row with a lower target came since the
    # last warming one, or the correction was dropped.
    lowered: bool = False
    settled: int = 0  # steps in a row at which the correction held the room
    falls: bool = False  # by FALL within TRUST, as of the last reading
    stored_report: datetime | None = None  # ``reported`` as the state file has it

    def stop(self) -> None:
        """The correction was dropped: the full target with it. The memory stays, and the next
        row that warms the room takes it up again, the present one included."""
        self.runs = False
        self.lowered = True
        self.readings.clear()
        self.trusted_until = None
        self.settled = 0

    def forget(self) -> None:
        """Another room sensor or thermostat: what was learnt does not fit."""
        self.held = None
        self.settled = 0

    def follow(
        self,
        now: datetime,
        *,
        temperature: float | None,
        target: float,
        reported: datetime | None,
        warms: bool | None,
        goes_on: bool = False,
    ) -> None:
        """Take the room as it is now: ``temperature`` is the room sensor's reading while it is
        fresh, ``reported`` when it last reported, ``warms`` as in ``Correction.update``.
        ``goes_on``: the row is an override from a turn at the dial, in which a full target that
        is sent already goes on, so that the display stays where it was turned to; none begins."""
        self._trust(now, temperature, reported)
        if self.paused_until is not None:
            # Never longer from now than a pause lasts: the clock may have been set back.
            self.paused_until = min(self.paused_until, now + PAUSE)
            if now >= self.paused_until:
                self.paused_until = None
        wanted = warms is True or (self.runs and goes_on and warms is None)
        if not wanted or self.trusted_until is None or now >= self.trusted_until:
            self.runs = False
            return
        if temperature is None:
            return  # unavailable for a moment: a running one goes on, none begins
        below = target - temperature
        if self.runs:
            if self.falls or below <= END + _TOLERANCE:
                self.runs = False
                self.paused_until = now + PAUSE
        elif (
            self.held is not None
            and self.paused_until is None
            and not self.falls
            and below >= BEGIN - _TOLERANCE
        ):
            self.runs = True
            self.stored_report = self.reported

    def _trust(self, now: datetime, temperature: float | None, reported: datetime | None) -> None:
        if temperature is not None:
            seen = reported if reported is not None else now
            if seen != self.reported or self.trusted_until is None:
                self.reported = seen
                self.trusted_until = seen + TRUST
            while self.readings and self.readings[-1][1] <= temperature:
                self.readings.pop()
            self.readings.append((now, temperature))
        if self.trusted_until is not None:
            # Never longer from now than a report counts: the clock may have been set back.
            self.trusted_until = min(self.trusted_until, now + TRUST)
        # A reading from after now is one from before the clock was set back.
        self.readings = [(at, reading) for at, reading in self.readings if now - TRUST <= at <= now]
        if temperature is not None:
            self.falls = self.readings[0][1] - temperature >= FALL - _TOLERANCE

    def clock_stepped(self, step: ClockStep) -> None:
        """The clock was set back: neither the pause nor the trust in the sensor lasts longer."""
        step.ends(self, "paused_until")
        # It stays when the sensor falls silent.
        self.trusted_until = step.until(self.trusted_until, TRUST)
        step.starts(self, "reported", "stored_report")
        self.readings = sorted(
            ((step.start(at), reading) for at, reading in self.readings), key=lambda item: item[0]
        )

    def radiators_off(self) -> None:
        """A window pause, the summer, the room switched off: what the room lost meanwhile is
        explained, so a fall counts from the first reading after it."""
        self.readings.clear()

    def begin_with(self, offset: float, warms: bool | None) -> float:
        """The correction to go on with: the remembered one, if it is higher, once a row that
        warms the room follows one with a lower target."""
        if warms is False:
            self.lowered = True
        elif warms and self.lowered:
            self.lowered = False
            if self.held is not None:
                return max(offset, self.held)
        return offset

    def learn(self, offset: float, below: float, *, free: bool, limit: bool) -> None:
        """A step of the correction in a warming row, the room ``below`` its target: remember
        ``offset`` once it held the room ``SETTLED_STEPS`` times in a row. ``free``: it could
        move; ``limit``: it is at its bound, so that it can do no more for a room still too
        cold, which counts unless the room falls."""
        held = (free and abs(below) <= SETTLED + _TOLERANCE) or (
            limit and below > 0 and not self.falls
        )
        self.settled = self.settled + 1 if held and not self.runs else 0
        if self.settled >= SETTLED_STEPS:
            self.held = offset

    def note_report(self) -> None:
        """At a step of the correction, so that the state file is not written at each report."""
        self.stored_report = self.reported

    def bound(self, most: float) -> None:
        if self.held is not None:
            self.held = max(-most, min(most, self.held))

    def to_dict(self) -> dict[str, Any]:
        """For the state file. ``full_report`` is the sensor's last report while the full
        target is sent, else None."""
        report = self.stored_report if self.runs else None
        return {
            "held": None if self.held is None else round(self.held, 4),
            "lowered": self.lowered,
            "full_report": report.isoformat() if report else None,
            "paused_until": self.paused_until.isoformat() if self.paused_until else None,
        }

    def restore(self, data: object, now: datetime) -> None:
        """Take what ``to_dict`` wrote; what cannot be read counts as nothing remembered."""
        if not isinstance(data, Mapping):
            return
        self.held = number(data.get("held"))
        self.lowered = data.get("lowered") is True
        self.paused_until = moment(data.get("paused_until"))  # ``follow`` bounds it
        report = moment(data.get("full_report"))
        if report is not None and report <= now:
            # It goes on until the sensor's last report no longer counts, unless a new one comes.
            self.runs = True
            self.reported = self.stored_report = report
            self.trusted_until = report + TRUST
