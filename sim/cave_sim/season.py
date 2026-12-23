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

**What a real home adds** (:class:`Upsets`, work package 89), off unless asked for: the sun through
the window, a building whose heat loss is not the same every week (wind, the neighbours) and the
habits of the people in a room (a curtain, a door left open). :func:`daily_heat` makes the same
for many invented homes at the level of days, where an hour-by-hour run would take too long.

**Rooms side by side, minute by minute** (:class:`MinuteHome`, work package 38): the rooms of one
home through the same weather in steps of one minute, each with what real valves and the owner's
home have: a valve with integral action (``cave_sim.room.IntegralValve``), a radiator that warms
only after the hot water has come (``cave_sim.room.DelayedRadiator``), a boiler that gives no heat
outside its day, a thermostat that has a new target only some minutes after it was sent (a FRITZ!
thermostat over DECT), and, on chosen mornings, a radiator that gives no heat at all (a stuck valve
pin). A thermostat regulates on the room sensor (``air``, one with an ``external_temperature``
input) or on its own reading next to the radiator (``reading``, a FRITZ! thermostat), which reads
high while the radiator is warm. What heats is decided outside, a minute at a time
(:meth:`MinuteHome.want`): the pre-heat's tests drive it with the heating's own rules and know
when each room really got warm. None of this changes :func:`simulate`.
"""

from __future__ import annotations

import math
import random
from collections import deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from typing import Final, Literal
from zoneinfo import ZoneInfo

from cave_sim.room import (
    PROPORTIONAL_BAND,
    RADIATOR_BIAS,
    DelayedRadiator,
    IntegralValve,
    RadiatorBias,
    Room,
    RoomParameters,
)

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
        rng = random.Random(self.seed)  # noqa: S311 - reproducible weather, not a secret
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
class Upsets:
    """What makes the same weather give different heating; all of it off by default."""

    sun: float = 0.0
    """The kelvin the sun adds to a room on a clear day."""
    building: float = 0.0
    """The standard deviation of the whole home's weekly ups and downs, as a share."""
    habits: float = 0.0
    """The same for each room's own."""
    daily: float = 0.0
    """The same from day to day, for each room."""
    seed: int = 1


def _slow(rng: random.Random, count: int, sigma: float, carried: float) -> list[float]:
    """An AR(1) series of ``count`` values with standard deviation ``sigma``."""
    value = rng.gauss(0.0, sigma)
    found = []
    for _ in range(count):
        found.append(value)
        value = carried * value + rng.gauss(0.0, sigma * math.sqrt(1 - carried * carried))
    return found


def _factor(departure: float) -> float:
    return max(1.0 + departure, 0.1)


@dataclass(frozen=True)
class DailyRoom:
    """A room of an invented home: the heat it needs per kelvin and day, and how much of the sun
    gets in (0 to 1)."""

    room_id: str
    loss: float = 1.0
    sun: float = 0.5


def daily_heat(
    rooms: Sequence[DailyRoom],
    outdoor: Sequence[float],
    upsets: Upsets,
    *,
    inside: float = 18.0,
    less: Mapping[str, tuple[int, float]] | None = None,
    sunlight: Sequence[float] | None = None,
) -> dict[str, list[float]]:
    """The heat each room's radiators give on each day of ``outdoor`` (daily means): the room's
    loss times the kelvin below ``inside`` less the sun, times the home's, the room's and the
    day's ups and downs. ``less``: per room the index of the day of a change and the share of
    heat it saves at equal weather from then on. ``sunlight``: per day a factor of the sun, for
    a sun that grows towards spring."""
    rng = random.Random(upsets.seed)  # noqa: S311 - reproducible invented homes, not a secret
    days = len(outdoor)
    weeks = days // 7 + 1
    cloud = [min(max(0.5 + value, 0.0), 1.0) for value in _slow(rng, days, 0.3, 0.5)]
    home = _slow(rng, weeks, upsets.building, 0.6)
    found: dict[str, list[float]] = {}
    for room in rooms:
        own = _slow(rng, weeks, upsets.habits, 0.6)
        changed, saved = (less or {}).get(room.room_id, (days, 0.0))
        values = []
        for index in range(days):
            bright = upsets.sun * room.sun * cloud[index] * (sunlight[index] if sunlight else 1.0)
            need = max(inside - outdoor[index] - bright, 0.0)
            noise = _factor(rng.gauss(0.0, upsets.daily))
            value = room.loss * need * _factor(home[index // 7]) * _factor(own[index // 7]) * noise
            values.append(value * (1 - saved if index >= changed else 1.0))
        found[room.room_id] = values
    return found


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
    upsets: Upsets = field(default_factory=Upsets)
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

    upsets = spec.upsets
    rng = random.Random(upsets.seed)  # noqa: S311 - reproducible upsets, not a secret
    cloud = [min(max(0.5 + value, 0.0), 1.0) for value in _slow(rng, spec.days + 3, 0.3, 0.5)]
    building = _slow(rng, spec.days // 7 + 2, upsets.building, 0.6)
    habits = _slow(rng, spec.days // 7 + 2, upsets.habits, 0.6)
    daily = [rng.gauss(0.0, upsets.daily) for _ in range(spec.days + 3)]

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
        index = max((local.date() - spec.start).days, 0)
        if instant >= start:
            felt = _factor(building[index // 7]) * _factor(habits[index // 7])
            felt *= _factor(daily[index])
            bucket["heat"] = bucket.get("heat", 0.0) + felt * spec.parameters.heating_per_hour * (
                opening * seconds / 3600
            )
            bucket["room"] = bucket.get("room", 0.0) + room.temperature
            bucket["reading"] = bucket.get("reading", 0.0) + reading
            bucket["outdoor"] = bucket.get("outdoor", 0.0) + out
            bucket["n"] = bucket.get("n", 0.0) + 1
            bucket_reasons[reason] = bucket_reasons.get(reason, 0.0) + 1
        room.step(seconds, out)
        if upsets.sun and 9 <= local.hour < 16:
            room.temperature += upsets.sun * cloud[index] * seconds / (7 * 3600)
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


# --- Work package 38: the rooms of one home side by side, minute by minute -----------------------

MINUTE: Final = timedelta(minutes=1)
# A room sensor reports the air in steps of 0.1 K, a FRITZ! thermostat its own reading in 0.5 K.
SENSOR_STEP: Final = 0.1
READING_STEP: Final = 0.5
# Assumption: a FRITZ! thermostat has a new target about 3 minutes after it is sent, over DECT
# (concept section 5.9).
TARGET_DELAY: Final = timedelta(minutes=3)


@dataclass(frozen=True)
class MinuteRoom:
    """One room of a :class:`MinuteHome`, with its thermostat."""

    room_id: str
    regulates_on: Literal["air", "reading"] = "reading"
    """``air``: a thermostat fed the room sensor; ``reading``: a FRITZ! thermostat regulating on
    its own reading next to the radiator."""
    target_delay: timedelta = TARGET_DELAY
    bias: float = RADIATOR_BIAS
    """K the thermostat's own reading shows above the air while the radiator is fully warm."""
    no_heat_until: Mapping[date, time] = field(default_factory=dict)
    """Local days on which the radiator gives no heat until the time given (a stuck valve pin)."""
    power: Mapping[date, float] = field(default_factory=dict)
    """Local days on which the radiator gives the room only this share of its heat."""
    cold: Mapping[date, float] = field(default_factory=dict)
    """Local days on which the radiator itself is only this warm, as the thermostat's own reading
    shows it (air in it, a stuck valve). Without it, a weak radiator reads as a covered one."""


@dataclass(frozen=True)
class MinuteSpec:
    """The rooms of one home through ``days`` days from ``start``."""

    rooms: tuple[MinuteRoom, ...]
    start: date
    days: int
    weather: Weather = field(default_factory=Weather)
    parameters: RoomParameters = field(
        default_factory=lambda: RoomParameters(heating_per_hour=6.0, loss_per_hour=0.04)
    )
    heat_hours: tuple[time, time] | None = (time(5), time(23))
    """The boiler's day, local time: no heat outside it. ``None``: heat around the clock."""
    night_share: float = 1.0
    """The share of its heat that a radiator gives before ``night_until`` (a boiler that is
    lowered at night)."""
    night_until: time = time(6)
    temperature: float = 17.5
    """Where every room starts, and the target its thermostat has at first."""
    settle_days: int = 2
    """Days run before ``start``, so that the rooms begin as lived-in rooms."""
    tz: tzinfo = BERLIN


class _MinuteRoomState:
    """What one room of a :class:`MinuteHome` is doing."""

    def __init__(self, spec: MinuteRoom, home: MinuteSpec) -> None:
        self.spec = spec
        self.valve = IntegralValve()
        self.radiator = DelayedRadiator()
        self.window = False
        self.power = 1.0
        self.cold = 1.0
        self.targets: deque[tuple[datetime, float]] = deque()
        self.target = home.temperature
        self.room = Room(
            spec.room_id,
            spec.room_id,
            temperature=home.temperature,
            humidity=50.0,
            parameters=home.parameters,
            valve_openings=[lambda: self.radiator.warmth * self.power],
            window_states=[lambda: self.window],
        )


class MinuteHome:
    """The rooms of one home, one minute at a time; see the module's documentation."""

    def __init__(self, spec: MinuteSpec) -> None:
        self.spec = spec
        first = datetime.combine(spec.start, time(0), tzinfo=spec.tz).astimezone(UTC)
        self.start = first
        self.now = first - timedelta(days=spec.settle_days)
        self._rooms = {room.room_id: _MinuteRoomState(room, spec) for room in spec.rooms}
        self._departures = spec.weather.daily_departures(spec.start, spec.days + 1)
        self._clock = 0.0

    @property
    def end(self) -> datetime:
        """Where the last day ends."""
        return datetime.combine(
            self.spec.start + timedelta(days=self.spec.days), time(0), tzinfo=self.spec.tz
        ).astimezone(UTC)

    def local(self, instant: datetime | None = None) -> datetime:
        """``instant`` (by default now) in the home's time zone."""
        return (instant or self.now).astimezone(self.spec.tz)

    def outdoor(self, instant: datetime | None = None) -> float:
        """The outdoor temperature, as :func:`simulate` makes it; the days before ``start`` are
        like the first day."""
        local = self.local(instant)
        index = max((local.date() - self.spec.start).days, 0)
        day = self.spec.start + timedelta(days=index)
        hour = local.hour + local.minute / 60
        departures = self._departures
        departure = departures[index] + (departures[index + 1] - departures[index]) * hour / 24
        weather = self.spec.weather
        mean = weather.means[day.month] + weather.anomalies.get((day.year, day.month), 0.0)
        return mean + departure - weather.swing * math.cos(2 * math.pi * (hour - 5) / 24)

    def air(self, room_id: str) -> float:
        """The room's real air temperature."""
        return self._rooms[room_id].room.temperature

    def sensor(self, room_id: str) -> float:
        """What a room sensor reports: the air in steps of 0.1 K."""
        return round(self.air(room_id) / SENSOR_STEP) * SENSOR_STEP

    def reading(self, room_id: str) -> float:
        """What the thermostat reports as its own reading: next to the radiator, in 0.5 K."""
        state = self._rooms[room_id]
        true = state.room.temperature + state.spec.bias * state.radiator.warmth * state.cold
        return round(true / READING_STEP) * READING_STEP

    def target(self, room_id: str) -> float:
        """The target the thermostat has now (after its delay)."""
        return self._rooms[room_id].target

    def warmth(self, room_id: str) -> float:
        """How warm the radiator is, from 0 to 1."""
        return self._rooms[room_id].radiator.warmth

    def want(self, room_id: str, target: float) -> None:
        """Send ``target`` to the room's thermostat now; it has it after ``target_delay``."""
        state = self._rooms[room_id]
        if not state.targets or state.targets[-1][1] != target:
            state.targets.append((self.now, target))

    def set_window(self, room_id: str, is_open: bool) -> None:
        """Open or close the room's window; the thermostat closes its valve while it is open."""
        self._rooms[room_id].window = is_open

    def heat_available(self, room_id: str, instant: datetime | None = None) -> bool:
        """Whether the boiler, and the room's radiator, give heat at ``instant``."""
        local = self.local(instant)
        hours = self.spec.heat_hours
        if hours is not None and not hours[0] <= local.time() < hours[1]:
            return False
        stuck = self._rooms[room_id].spec.no_heat_until.get(local.date())
        return stuck is None or local.time() >= stuck

    def step(self) -> None:
        """One minute: each thermostat regulates, each radiator and room follows."""
        seconds = MINUTE.total_seconds()
        outdoor = self.outdoor()
        today = self.local().date()
        lowered = self.local().time() < self.spec.night_until
        boiler = self.spec.night_share if lowered else 1.0
        for state in self._rooms.values():
            state.power = state.spec.power.get(today, 1.0) * boiler
            state.cold = state.spec.cold.get(today, 1.0)
        for room_id, state in self._rooms.items():
            while state.targets and state.targets[0][0] <= self.now - state.spec.target_delay:
                state.target = state.targets.popleft()[1]
            reading = state.room.temperature + state.spec.bias * state.radiator.warmth
            regulated = reading if state.spec.regulates_on == "reading" else state.room.temperature
            opening = state.valve.opening(state.target - regulated, seconds)
            if state.window:
                opening = 0.0
            state.radiator.step(self._clock, seconds, opening, self.heat_available(room_id))
            state.room.step(seconds, outdoor)
        self._clock += seconds
        self.now += MINUTE
