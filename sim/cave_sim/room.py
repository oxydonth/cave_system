"""A simple thermal model of a room.

The room temperature ``T`` follows

    dT/dt = heating * sum(openings) + units - (loss + window_loss * open_windows) * (T - T_out)

with rates per hour; ``units`` is what an air conditioner in the room adds (negative while it
cools; ``cave_sim.midea.unit``). Between two steps the valve openings, the windows and the units
are held constant, which makes the equation linear, so each step is integrated exactly rather
than with Euler steps: the result does not depend on the step length. Humidity is not modelled;
it stays where it was set.

This is deliberately crude. It exists so that temperatures move in the right direction and at a
plausible speed when a valve opens or a window is opened, not to predict a real flat.

Work package 38 (the learning pre-heat, concept section 5.9) adds what real valves and the owner's
home have, as options that nothing uses unless asked to: a valve controller with integral action
(:class:`IntegralValve`), a radiator that warms only after the hot water has come
(:class:`DelayedRadiator`), and a boiler that gives no heat outside its day (``heat_available``).
"""

import math
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Final

# Assumption: a thermostat's own sensor sits next to the radiator and, once the radiator is warm,
# reads this much above the room per unit of valve opening, unless the room says otherwise
# (``radiator_bias`` of ``home.yaml``); it gets there with this time constant.
RADIATOR_BIAS: Final = 2.0
RADIATOR_TIME_CONSTANT: Final = 600.0
# Assumption: a proportional valve that is fully open 1 K below the setpoint.
PROPORTIONAL_BAND: Final = 1.0
# Assumptions of work package 38: a real valve controller acts on the integral of the error as
# well (an integral time of 40 minutes), so that the reading it regulates on reaches its target;
# and a radiator starts to warm 8 minutes after its valve opens while the boiler heats (the hot
# water's way from the riser), with a time constant of 12 minutes. Together with the bias above
# they make the first rise of a FRITZ! thermostat's reading come 12 to 22 minutes after the boiler
# starts, as the owner saw about 15 (concept section 5.9).
INTEGRAL_TIME: Final = 40 * 60.0
RADIATOR_DELAY: Final = 8 * 60.0
RADIATOR_WARMING: Final = 12 * 60.0


@dataclass
class RoomParameters:
    """Rates per hour; the defaults give a room that settles at T_out + 20 K with one open valve."""

    heating_per_hour: float = 2.0
    loss_per_hour: float = 0.1
    window_loss_per_hour: float = 2.0


@dataclass
class Room:
    """One room: its air temperature and humidity, its valves and its windows."""

    room_id: str
    name: str
    temperature: float
    humidity: float
    parameters: RoomParameters = field(default_factory=RoomParameters)
    valve_openings: list[Callable[[], float]] = field(default_factory=list)
    window_states: list[Callable[[], bool]] = field(default_factory=list)
    extra_inputs: list[Callable[[], float]] = field(default_factory=list)
    """K/h added by other devices, such as an air conditioner: negative while it cools."""
    radiator_bias: float = RADIATOR_BIAS
    """K a thermostat's own sensor in this room reads above it beside a fully open radiator."""
    heat_available: Callable[[], bool] = lambda: True
    """Whether the building's boiler gives heat now (``heat_hours`` of ``home.yaml``): outside its
    day an open valve brings nothing."""

    def open_windows(self) -> int:
        """How many of the room's windows are open."""
        return sum(1 for is_open in self.window_states if is_open())

    def heating_input(self) -> float:
        """The sum of the valve openings, each between 0 and 1; none while the boiler gives no
        heat."""
        if not self.heat_available():
            return 0.0
        return sum(min(max(opening(), 0.0), 1.0) for opening in self.valve_openings)

    def step(self, seconds: float, outdoor: float) -> None:
        """Advance the temperature by ``seconds`` with the current valves and windows."""
        hours = seconds / 3600.0
        params = self.parameters
        heating = params.heating_per_hour * self.heating_input() + sum(
            extra() for extra in self.extra_inputs
        )
        loss = params.loss_per_hour + params.window_loss_per_hour * self.open_windows()
        if loss <= 0:
            self.temperature += heating * hours
            return
        equilibrium = outdoor + heating / loss
        self.temperature = equilibrium + (self.temperature - equilibrium) * math.exp(-loss * hours)


class RadiatorBias:
    """How much a sensor next to the radiator reads above the room; follows the valve with a lag."""

    def __init__(self, now: float, full: float = RADIATOR_BIAS) -> None:
        self.bias = 0.0
        self.full = full  # K beside a fully open radiator
        self._updated = now

    def update(self, now: float, opening: float) -> None:
        """Move towards ``full * opening`` for the time since the last update."""
        elapsed = max(now - self._updated, 0.0)
        self._updated = now
        target = self.full * opening
        self.bias += (target - self.bias) * (1 - math.exp(-elapsed / RADIATOR_TIME_CONSTANT))


class IntegralValve:
    """A valve controller with integral action, as real ones have (work package 38).

    The opening is the error over the proportional band plus the integral of that over the integral
    time, between closed and open. The integral stops while the valve is at an end and the error
    would drive it further (anti-windup), so that it does not overshoot after a long climb.
    """

    def __init__(
        self, band: float = PROPORTIONAL_BAND, integral_time: float = INTEGRAL_TIME
    ) -> None:
        self.band = band
        self.integral_time = integral_time
        self.integral = 0.0

    def opening(self, error: float, seconds: float) -> float:
        """The opening for ``error`` (target minus what it regulates on), held for ``seconds``."""
        unclamped = error / self.band + self.integral
        if (
            0.0 < unclamped < 1.0
            or (unclamped >= 1.0 and error < 0)
            or (unclamped <= 0.0 and error > 0)
        ):
            self.integral += error / self.band * seconds / self.integral_time
            self.integral = min(max(self.integral, -1.0), 1.0)
        return min(max(error / self.band + self.integral, 0.0), 1.0)


class DelayedRadiator:
    """How warm a radiator is, from 0 to 1 of its full output (work package 38).

    The valve's opening reaches the radiator ``delay`` seconds later, and only while the boiler
    gives heat, or the radiator itself does (a stuck valve pin gives none); the radiator follows it
    with ``time_constant``. Stepped with the time, as the room model is.
    """

    def __init__(
        self, delay: float = RADIATOR_DELAY, time_constant: float = RADIATOR_WARMING
    ) -> None:
        self.delay = delay
        self.time_constant = time_constant
        self.warmth = 0.0
        self._supply: deque[tuple[float, float]] = deque()

    def step(self, now: float, seconds: float, opening: float, heat: bool) -> float:
        """Advance by ``seconds`` with ``opening`` sent at ``now``; returns the new warmth."""
        self._supply.append((now, opening if heat else 0.0))
        cutoff = now - self.delay + 1e-9
        while len(self._supply) > 1 and self._supply[1][0] <= cutoff:
            self._supply.popleft()
        sent, value = self._supply[0]
        arrived = value if sent <= cutoff else 0.0
        self.warmth += (arrived - self.warmth) * (1 - math.exp(-seconds / self.time_constant))
        return self.warmth
