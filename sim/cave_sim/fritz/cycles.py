"""Scripted cycles of a washing machine and a dryer, by seconds from their start (concept 17).

A cycle is a list of steps, each the moment from the cycle's start (in seconds) from which the
machine draws a power (in watts) until the next step; after the last step it draws the last
step's power. The figures are typical of the machines, not a recording: the plan of work package
55 gives them (docs/work-packages/055-laundry-done.md), and they hold no date and no time of day.

* **The washing machine**: water and a first wash at 150 W, heating the water at about 2 kW,
  washing at 100 to 300 W with pauses near 2 W of up to four minutes, rinsing, spinning at 450 W,
  then standby below 1 W. With a delayed start it first waits 30 minutes at 1.5 W with its
  display on.
* **The dryer**: its program (the heater at about 2.1 kW, cycling down to the drum's 250 W, then
  ten minutes of cooling at 220 W), then crease protection: the drum turns at about 150 W for
  20 seconds every five minutes for two hours, at 1 W between the turns; then standby at 0.5 W.

The demo has short cycles of the same shapes, ``washing_machine_demo`` and ``dryer_demo``.

``energy_wh`` integrates a cycle exactly, step by step, so that a plug's counter does not depend
on how often it is read.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final


@dataclass(frozen=True)
class Cycle:
    """A machine's program as steps of (seconds from the start, watts)."""

    name: str
    steps: tuple[tuple[float, float], ...]

    def __post_init__(self) -> None:
        moments = [moment for moment, _ in self.steps]
        if not self.steps or moments[0] != 0 or moments != sorted(set(moments)):
            raise ValueError("a cycle's steps start at 0 s and rise strictly")
        if any(watts < 0 for _, watts in self.steps):
            raise ValueError("a cycle draws no negative power")

    @property
    def end(self) -> float:
        """When its last step begins: from then on it draws that step's power for ever."""
        return self.steps[-1][0]

    def power(self, elapsed: float) -> float:
        """The power in W ``elapsed`` seconds after the start; before it, the first step's."""
        watts = self.steps[0][1]
        for moment, value in self.steps:
            if moment > elapsed:
                break
            watts = value
        return watts

    def energy_wh(self, start: float, stop: float) -> float:
        """The energy in Wh drawn from ``start`` to ``stop`` seconds after the cycle's start."""
        if stop <= start:
            return 0.0
        total = 0.0
        bounds = [*self.steps[1:], (float("inf"), 0.0)]
        for (moment, watts), (following, _) in zip(self.steps, bounds, strict=True):
            low, high = max(moment, start), min(following, stop)
            if high > low:
                total += watts * (high - low)
        return total / 3600.0


def _steps(pairs: Sequence[tuple[float, float]]) -> tuple[tuple[float, float], ...]:
    """Steps from (duration, watts) pairs, the last one's duration ignored."""
    steps: list[tuple[float, float]] = []
    moment = 0.0
    for duration, watts in pairs:
        steps.append((moment, watts))
        moment += duration
    return tuple(steps)


_WASH: Final = (
    (120, 150.0),  # water and a first wash
    (900, 2000.0),  # heating the water
    (300, 300.0),
    (240, 2.0),  # a pause of four minutes
    (300, 120.0),
    (180, 2.0),
    (360, 250.0),
    (240, 2.0),
    (300, 100.0),  # rinsing
    (120, 2.0),
    (300, 200.0),
    (480, 450.0),  # spinning
    (0, 0.8),  # standby
)
WASHING_MACHINE: Final = Cycle("washing_machine", _steps(_WASH))
# When the washing machine's program ends and its standby begins.
WASHING_MACHINE_END: Final = WASHING_MACHINE.end
WASHING_MACHINE_DELAYED: Final = Cycle("washing_machine_delayed", _steps(((1800, 1.5), *_WASH)))

_PROGRAM: Final = [(600, 2100.0), (120, 250.0)] * 5 + [(600, 220.0)]
_CREASE: Final = [(280, 1.0), (20, 150.0)] * 24
DRYER: Final = Cycle("dryer", _steps((*_PROGRAM, *_CREASE, (0, 0.5))))
# When the dryer's program ends and its crease protection begins, and when that ends.
DRYER_PROGRAM_END: Final = float(sum(duration for duration, _ in _PROGRAM))
DRYER_CREASE_END: Final = DRYER.end

# The demo's short cycles (sim/demo/laundry.yaml): the same shapes in minutes, so that a
# scenario of the end-to-end tests takes minutes with the demo box's refresh of 10 seconds.
WASHING_MACHINE_DEMO: Final = Cycle(
    "washing_machine_demo",
    _steps(
        (
            (20, 150.0),
            (40, 2000.0),
            (30, 300.0),
            (20, 2.0),  # a pause
            (30, 250.0),
            (30, 450.0),  # spinning
            (0, 0.8),
        )
    ),
)
# The demo dryer's crease protection turns every 47 seconds: never as often as Home Assistant
# asks the box (every 30 seconds) or the demo box refreshes (every 10), so that no alignment of
# the three shows a turn at every poll, which would hold the dryer's end back for the whole
# crease protection (tests/demo/test_demo_laundry.py).
_DEMO_PROGRAM: Final = ((50, 2100.0), (20, 250.0), (50, 2100.0), (30, 220.0))
DRYER_DEMO: Final = Cycle(
    "dryer_demo", _steps((*_DEMO_PROGRAM, *[(42, 1.0), (5, 150.0)] * 6, (0, 0.5)))
)

# When each demo cycle's program ends: the washing machine's standby, the dryer's crease
# protection.
DEMO_ENDS: Final = {
    WASHING_MACHINE_DEMO.name: WASHING_MACHINE_DEMO.end,
    DRYER_DEMO.name: float(sum(duration for duration, _ in _DEMO_PROGRAM)),
}

CYCLES: Final = {
    cycle.name: cycle
    for cycle in (
        WASHING_MACHINE,
        WASHING_MACHINE_DELAYED,
        DRYER,
        WASHING_MACHINE_DEMO,
        DRYER_DEMO,
    )
}
