"""Synthetic heating seasons from the room model, with a known truth (work package 28).

A season runs one room of ``cave_sim.room`` through weeks or months of weather and a heating
schedule, in steps of ten minutes, as a thermostat on the radiator would drive it: a proportional
valve regulating on its own sensor, which sits next to the radiator and reads high while it
heats (``RadiatorBias``). It records what the cost integration can see, through the heating's
contracts (concept sections 5.2 and 5.3): every change of the room's reason, target and schedule
temperatures; and what it cannot see, the truth: the heat the radiator gave each hour, the room's
real temperature, the thermostat's own reading and the real outdoor temperature.

The heat is the room model's heating input, ``heating_per_hour`` times the valve's opening, in
kelvin of room temperature (K·h per hour). An allocator on that radiator counts units in
proportion to it (``units_per_heat``); its display shows whole units.

Nothing here is a real flat: every figure is invented, and the weather is a seeded random
series around a month's mean (concept section 15.10: synthetic histories only).
"""

from __future__ import annotations

import math
import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta, tzinfo
from typing import Final
from zoneinfo import ZoneInfo

from cave_sim.room import PROPORTIONAL_BAND, RadiatorBias, Room, RoomParameters

BERLIN: Final = ZoneInfo("Europe/Berlin")
STEP: Final = timedelta(minutes=10)

# The reasons of concept section 5.3 during which the radiators are wanted on.
WANTED_ON: Final = frozenset({"comfort", "eco", "away", "boost", "override"})

# The DWD's long-term monthly means for Germany, 1991 to 2020 (as in
# custom_components/cave_costs/outdoor.py, which the seasons are compared against).
LONG_TERM_MEANS: Final[Mapping[int, float]] = {
    1: 0.9,
    2: 1.5,
    3: 4.6,
    4: 9.0,
    5: 13.1,
    6: 16.4,
    7: 18.3,
    8: 18.0,
    9: 13.8,
    10: 9.4,
    11: 4.8,
    12: 1.8,
}


@dataclass(frozen=True)
class Weather:
    """The outdoor temperature: a month's mean, plus a per-month anomaly, a day-to-day random
    walk and a daily swing (coldest at 05:00 local, warmest at 17:00)."""

    means: Mapping[int, float] = field(default_factory=lambda: dict(LONG_TERM_MEANS))
    anomalies: Mapping[tuple[int, int], float] = field(default_factory=dict)
    """Added to the mean of a year and month: a month 2 K colder than its mean is ``-2``."""
    day_sigma: float = 3.0
    """Standard deviation of a day's departure from the month's mean."""
    day_correlation: float = 0.7
    """How much of yesterday's departure carries into today (an AR(1) series)."""
    swing: float = 3.0
    """Half the difference between the warmest and the coldest hour of a day."""
    seed: int = 1

    def daily_departures(self, first: date, days: int) -> list[float]:
        """A departure per day from ``first`` on, the same for the same seed. The departures of
        each calendar month add up to nothing, so that a month's real mean is its mean plus its
        anomaly."""
        rng = random.Random(self.seed)
        rho = self.day_correlation
        innovation = self.day_sigma * math.sqrt(1 - rho * rho)
        value = rng.gauss(0.0, self.day_sigma)
        found = []
        for _ in range(days + 2):
            found.append(value)
            value = rho * value + rng.gauss(0.0, innovation)
        months: dict[tuple[int, int], list[int]] = {}
        for index in range(len(found)):
            day = first + timedelta(days=index)
            months.setdefault((day.year, day.month), []).append(index)
        for indices in months.values():
            mean = sum(found[i] for i in indices) / len(indices)
            for i in indices:
                found[i] -= mean
        return found


@dataclass(frozen=True)
class Schedule:
    """The heating as the owner set it: comfort from ``comfort_start`` up to ``comfort_end``
    (local hours), eco otherwise; ``away`` and ``off`` days (inclusive date ranges); and a window
    opened every morning for ``window_minutes``."""

    comfort: float = 21.0
    eco: float = 17.0
    away_temperature: float = 15.0
    comfort_start: float = 6.0
    comfort_end: float = 22.0
    away: Sequence[tuple[date, date]] = ()
    off: Sequence[tuple[date, date]] = ()
    """Days with the home mode ``off`` (reason ``summer``): the radiators are off."""
    window_at: float = 7.5
    window_minutes: float = 0.0

    def reason_and_target(self, local: datetime) -> tuple[str, float]:
        day = local.date()
        hour = local.hour + local.minute / 60
        target = self.comfort if self.comfort_start <= hour < self.comfort_end else self.eco
        reason = "comfort" if target == self.comfort else "eco"
        if any(first <= day <= last for first, last in self.away):
            reason, target = "away", self.away_temperature
        if any(first <= day <= last for first, last in self.off):
            return "summer", target
        if self.window_minutes and self.window_at <= hour < self.window_at + (
            self.window_minutes / 60
        ):
            return "window", target
        return reason, target


@dataclass(frozen=True)
class SeasonSpec:
    """One room through a stretch of days."""

    start: date
    days: int
    room: str = "living_room"
    schedule: Schedule = field(default_factory=Schedule)
    weather: Weather = field(default_factory=Weather)
    parameters: RoomParameters = field(
        default_factory=lambda: RoomParameters(heating_per_hour=4.0, loss_per_hour=0.08)
    )
    units_per_heat: float = 1.0
    """Allocator units per K·h of heat (the allocator's sensitivity on this radiator)."""
    tz: tzinfo = BERLIN


@dataclass(frozen=True)
class Change:
    """What the heating's contracts showed from ``at`` on: the room's reason
    (``sensor.cave_<room>_reason``), its target (``climate.cave_<room>``) and its schedule
    temperatures (``number.cave_<room>_comfort_temperature``, ``..._eco_temperature`` and
    ``number.cave_away_temperature``)."""

    at: datetime
    reason: str
    target: float
    comfort: float
    eco: float
    away: float


@dataclass(frozen=True)
class TrueHour:
    """What really happened in one hour (starting at ``start``, UTC)."""

    start: datetime
    heat: float
    """K·h the radiator gave."""
    room: float
    """The room's mean temperature."""
    reading: float
    """The mean of the thermostat's own reading, next to the radiator."""
    outdoor: float
    """The real mean outdoor temperature."""
    reason: str


@dataclass(frozen=True)
class Season:
    """The heating's contracts as the cost integration sees them, and the truth."""

    spec: SeasonSpec
    changes: tuple[Change, ...]
    hours: tuple[TrueHour, ...]

    @property
    def start(self) -> datetime:
        return self.hours[0].start

    @property
    def end(self) -> datetime:
        return self.hours[-1].start + timedelta(hours=1)

    def units_until(self, instant: datetime) -> float:
        """The units the allocator counted from the season's start up to ``instant``."""
        total = 0.0
        for hour in self.hours:
            if hour.start >= instant:
                break
            share = min((instant - hour.start) / timedelta(hours=1), 1.0)
            total += hour.heat * share
        return total * self.spec.units_per_heat

    def display(self, instant: datetime, offset: int = 0) -> int:
        """What the allocator's display shows at ``instant``: whole units, plus ``offset``."""
        return offset + math.floor(self.units_until(instant) + 1e-9)

    def true_units_by_day(self) -> dict[date, float]:
        """The units the allocator counted on each local day."""
        found: dict[date, float] = {}
        tz = self.spec.tz
        for hour in self.hours:
            day = hour.start.astimezone(tz).date()
            found[day] = found.get(day, 0.0) + hour.heat * self.spec.units_per_heat
        return found


def simulate(spec: SeasonSpec) -> Season:
    """Run the room through the season. Deterministic for the same specification."""
    tz = spec.tz
    start = datetime.combine(spec.start, datetime.min.time(), tzinfo=tz).astimezone(UTC)
    end = datetime.combine(
        spec.start + timedelta(days=spec.days), datetime.min.time(), tzinfo=tz
    ).astimezone(UTC)
    departures = spec.weather.daily_departures(spec.start, spec.days)
    schedule = spec.schedule
    opening = 0.0
    window_open = False
    room = Room(
        spec.room,
        spec.room,
        temperature=schedule.eco,
        humidity=50.0,
        parameters=spec.parameters,
        valve_openings=[lambda: opening],
        window_states=[lambda: window_open],
    )
    bias = RadiatorBias(0.0)

    def outdoor(instant: datetime) -> float:
        local = instant.astimezone(tz)
        index = (local.date() - spec.start).days
        hour = local.hour + local.minute / 60
        # The day's departure moves smoothly to the next day's over the day.
        departure = departures[index] + (departures[index + 1] - departures[index]) * hour / 24
        mean = spec.weather.means[local.month] + spec.weather.anomalies.get(
            (local.year, local.month), 0.0
        )
        return mean + departure - spec.weather.swing * math.cos(2 * math.pi * (hour - 5) / 24)

    # Settle the room for two days before the season, so that it starts as a lived-in room.
    instant = start - timedelta(days=2)
    changes: list[Change] = []
    hours: list[TrueHour] = []
    last: tuple[str, float] | None = None
    bucket: dict[str, float] = {}
    bucket_reasons: dict[str, float] = {}
    seconds = STEP.total_seconds()
    clock = 0.0
    while instant < end:
        local = instant.astimezone(tz)
        reason, target = schedule.reason_and_target(local)
        if instant >= start and (reason, target) != last:
            changes.append(
                Change(
                    instant,
                    reason,
                    target,
                    schedule.comfort,
                    schedule.eco,
                    schedule.away_temperature,
                )
            )
            last = (reason, target)
        window_open = reason == "window"
        reading = room.temperature + bias.bias
        if reason in WANTED_ON:
            opening = min(max((target - reading) / PROPORTIONAL_BAND, 0.0), 1.0)
        else:
            opening = 0.0
        out = outdoor(instant + STEP / 2)
        if instant >= start:
            bucket["heat"] = bucket.get("heat", 0.0) + spec.parameters.heating_per_hour * (
                opening * seconds / 3600
            )
            bucket["room"] = bucket.get("room", 0.0) + room.temperature
            bucket["reading"] = bucket.get("reading", 0.0) + reading
            bucket["outdoor"] = bucket.get("outdoor", 0.0) + out
            bucket["n"] = bucket.get("n", 0.0) + 1
            bucket_reasons[reason] = bucket_reasons.get(reason, 0.0) + 1
        room.step(seconds, out)
        clock += seconds
        bias.update(clock, opening)
        instant += STEP
        if instant >= start and instant.minute == 0 and bucket:
            count = bucket["n"]
            hours.append(
                TrueHour(
                    instant - timedelta(hours=1),
                    bucket["heat"],
                    bucket["room"] / count,
                    bucket["reading"] / count,
                    bucket["outdoor"] / count,
                    max(bucket_reasons, key=lambda key: bucket_reasons[key]),
                )
            )
            bucket = {}
            bucket_reasons = {}
    return Season(spec, tuple(changes), tuple(hours))
