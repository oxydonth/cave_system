"""What the devices accept: a temperature range and step (concept section 5.2, work package 48).

Every temperature a user sets in ``cave_heating`` (a room's target, comfort and eco, the away,
holiday and mould protection temperatures, the boost service's) is offered only within what the
thermostats it reaches accept. A room's range is the intersection of its thermostats' reported
``min_temp`` to ``max_temp``, its step the coarsest of theirs; a setting of the home is the
intersection over the rooms it applies to. Until a thermostat has reported, the range it last
reported stands for it; a room none of whose thermostats was ever seen keeps 5 to 30 °C in
0.5 K steps, as before. Nothing here imports Home Assistant.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any, Final

from .const import MAX_TEMPERATURE, MIN_TEMPERATURE, TEMPERATURE_STEP
from .driver import DEFAULT_STEP, round_target

# Temperatures are compared to a hundredth of a degree, as in the driver.
_TOLERANCE: Final = 0.005


@dataclass(frozen=True, slots=True)
class Limits:
    """A range of temperatures and the step between them."""

    minimum: float
    maximum: float
    step: float

    def accepts(self, value: float) -> bool:
        """Whether ``value`` lies within the range (the step is not checked: it is rounded to)."""
        return self.minimum - _TOLERANCE <= value <= self.maximum + _TOLERANCE

    def fit(self, value: float) -> float:
        """The accepted value nearest to ``value``: rounded to the step, half up, then clamped,
        as a thermostat's target is (concept section 5.5)."""
        return round_target(value, self.step, self.minimum, self.maximum)

    def to_dict(self) -> dict[str, float]:
        """The JSON form, for the state file and the diagnostics."""
        return {"min": self.minimum, "max": self.maximum, "step": self.step}

    @classmethod
    def from_dict(cls, data: object) -> Limits | None:
        """Read what ``to_dict`` wrote; None for anything that is not a usable range."""
        if not isinstance(data, Mapping):
            return None
        values: list[float] = []
        for key in ("min", "max", "step"):
            value = data.get(key)
            if isinstance(value, bool) or not isinstance(value, int | float):
                return None
            values.append(float(value))
        return device_limits(*values)


# Before any thermostat has reported: the range every setting had before work package 48.
DEFAULT_LIMITS: Final = Limits(MIN_TEMPERATURE, MAX_TEMPERATURE, TEMPERATURE_STEP)


def device_limits(
    minimum: float | None, maximum: float | None, step: float | None, precision: float | None = None
) -> Limits | None:
    """What one thermostat accepts, from what it reports: ``min_temp``, ``max_temp`` and
    ``target_temp_step``. Without a step it is 0.5 K, or the thermostat's precision where that
    is coarser, since the driver rounds to it (concept section 5.5). None for a report without a
    finite range, or with a minimum above its maximum."""
    if minimum is None or maximum is None:
        return None
    if not (math.isfinite(minimum) and math.isfinite(maximum)) or minimum > maximum:
        return None
    if step is None or not math.isfinite(step) or step <= 0:
        step = max(DEFAULT_STEP, precision) if precision and precision > 0 else DEFAULT_STEP
    return Limits(float(minimum), float(maximum), float(step))


@dataclass(frozen=True, slots=True)
class Combined:
    """Several ranges made one: their intersection, or, where they have none in common, the
    widest of them (``conflict``)."""

    limits: Limits
    conflict: bool = False


def combine(ranges: Iterable[Limits]) -> Combined:
    """The intersection of ``ranges``, with the coarsest step; the default range without any.

    Where the ranges have no temperature in common, the widest single range is used instead, with
    the coarsest step, and ``conflict`` says so: a setting then cannot suit every device, and the
    driver clamps it for each of them as it did before.
    """
    items = list(ranges)
    if not items:
        return Combined(DEFAULT_LIMITS)
    step = max(item.step for item in items)
    low = max(item.minimum for item in items)
    high = min(item.maximum for item in items)
    if low <= high + _TOLERANCE:
        return Combined(Limits(low, max(low, high), step))
    widest = max(items, key=lambda item: item.maximum - item.minimum)
    return Combined(Limits(widest.minimum, widest.maximum, step), conflict=True)


def ranges_to_dict(ranges: Mapping[str, Limits]) -> dict[str, dict[str, float]]:
    """The thermostats' last reported ranges, for the state file."""
    return {entity: limits.to_dict() for entity, limits in sorted(ranges.items())}


def ranges_from_dict(data: Any) -> dict[str, Limits]:
    """Read what ``ranges_to_dict`` wrote; an entry that cannot be read is left out."""
    if not isinstance(data, Mapping):
        return {}
    ranges: dict[str, Limits] = {}
    for entity, raw in data.items():
        if isinstance(entity, str) and (limits := Limits.from_dict(raw)) is not None:
            ranges[entity] = limits
    return ranges
