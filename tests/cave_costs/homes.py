"""Invented homes for the tests of "what did it bring?" (work package 89): rooms with radiators,
the units their allocators count day by day, readings of them on chosen days, and the hours the
counters would hold. Every figure is made up (concept section 15.10).
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from fractions import Fraction
from itertools import pairwise
from typing import Any, Final

from cave_sim.season import BERLIN, DailyRoom, Upsets, Weather, daily_heat
from custom_components.cave_costs import effect, model
from custom_components.cave_costs.counters import Hour, hour_key
from custom_components.cave_costs.schema import Change, CostsConfig, Radiator, parse

TZ: Final = BERLIN
#: Five rooms and eight radiators; the factor is the allocator's rated units per displayed one.
ROOMS: Final[Mapping[str, tuple[str, ...]]] = {
    "living_room": ("living_a", "living_b"),
    "bedroom": ("bedroom_a", "bedroom_b"),
    "kitchen": ("kitchen_a",),
    "bathroom": ("bathroom_a",),
    "study": ("study_a", "study_b"),
}
NAMES: Final = {
    "living_room": "Wohnzimmer",
    "bedroom": "Schlafzimmer",
    "kitchen": "Küche",
    "bathroom": "Bad",
    "study": "Arbeitszimmer",
}
FACTORS: Final = ("1.2", "0.8", "1", "0.5", "1.5", "0.9", "1.1", "0.7")
ALL_RADIATORS: Final = tuple(r for radiators in ROOMS.values() for r in radiators)
SERIALS: Final = {r: str(90000000 + index) for index, r in enumerate(ALL_RADIATORS)}


def config(
    rooms: Mapping[str, tuple[str, ...]] = ROOMS,
    *,
    factors: Mapping[str, str | None] | None = None,
    confirmed: Iterable[str] = (),
    confirmed_new: Mapping[str, str] | None = None,
    changes: Sequence[dict[str, Any]] = (),
    reference_date: str = "06-30",
    outdoor: dict[str, Any] | None = None,
    exchanges: Mapping[str, list[dict[str, Any]]] | None = None,
    ratings: Mapping[str, list[dict[str, Any]]] | None = None,
) -> CostsConfig:
    """A parsed configuration; ``confirmed`` radiators get a bill with their factor, the serials
    in ``confirmed_new`` a line with the factor of the radiator they were put on."""
    radiators = []
    for room, ids in rooms.items():
        for radiator in ids:
            factor = dict(zip(ALL_RADIATORS, FACTORS, strict=True)).get(radiator, "1")
            if factors is not None and radiator in factors:
                factor = factors[radiator]  # type: ignore[assignment]
            entry: dict[str, Any] = {
                "id": radiator,
                "name": f"{NAMES[room]} {radiator[-1].upper()}",
                "room": room,
                "allocator": {"serial": SERIALS[radiator], "from": "2020-10-01"},
                "ratings": [{"from": "2020-10-01", "scale": "unit", "factor": factor}],
            }
            if factor is None:
                entry["ratings"] = [{"from": "2020-10-01", "scale": "unit"}]
            if ratings and radiator in ratings:
                entry["ratings"] = ratings[radiator]
            if exchanges and radiator in exchanges:
                entry["exchanges"] = exchanges[radiator]
            radiators.append(entry)
    data: dict[str, Any] = {"version": 1, "reference_date": reference_date, "radiators": radiators}
    by_id = {entry["id"]: entry for entry in radiators}
    winters = {
        ("2023-07-01", "2024-06-30"): {SERIALS[radiator]: radiator for radiator in confirmed},
        ("2026-07-01", "2027-06-30"): confirmed_new or {},
    }
    bills = [
        {
            "from": first,
            "to": last,
            "price_per_unit": "0.1",
            "base_share": "100",
            "heating_total": "500",
            "allocators": [
                {
                    "serial": serial,
                    "rated_units": "100",
                    "factor": by_id[radiator]["ratings"][0]["factor"],
                }
                for serial, radiator in serials.items()
            ],
        }
        for (first, last), serials in winters.items()
        if serials
    ]
    if bills:
        data["bills"] = bills
    if changes:
        data["changes"] = list(changes)
    if outdoor is not None:
        data["outdoor_temperatures"] = outdoor
    return parse(data, {room: NAMES[room] for room in rooms})


def days_from(start: date, count: int) -> list[date]:
    return [start + timedelta(days=index) for index in range(count)]


def daily_means(start: date, count: int, seed: int = 1, **weather: Any) -> list[float]:
    """The real mean outdoor temperature of each day."""
    found = Weather(seed=seed, **weather)
    departures = found.daily_departures(start, count)
    result = []
    for index in range(count):
        day = start + timedelta(days=index)
        mean = found.means[day.month] + found.anomalies.get((day.year, day.month), 0.0)
        result.append(mean + departures[index])
    return result


@dataclass(frozen=True)
class Schedule:
    """What the heating wanted: ``comfort`` for ``comfort_hours`` a day, ``eco`` else."""

    comfort: float = 21.0
    eco: float = 17.0
    comfort_hours: int = 16
    away: bool = False


def hours_of(
    day: date, temperature: float, schedule: Schedule, *, real: bool = True
) -> dict[int, Hour]:
    """The counters' hours of one room and day."""
    first = hour_key(datetime.combine(day, time(0), tzinfo=TZ))
    last = hour_key(datetime.combine(day + timedelta(days=1), time(0), tzinfo=TZ))
    found = {}
    for index, key in enumerate(range(first, last)):
        comfort = 6 <= index < 6 + schedule.comfort_hours
        target = schedule.comfort if comfort else schedule.eco
        reason = "away" if schedule.away else "comfort" if comfort else "eco"
        found[key] = Hour(
            degree_hours=max(target - temperature, 0.0),
            on=1.0,
            seen=1.0,
            outdoor_sum=temperature,
            real=1.0 if real else 0.0,
            reasons={reason: [1.0, target]},
            setpoints={"comfort": [1.0, schedule.comfort], "eco": [1.0, schedule.eco]},
        )
    return found


def hours_for(
    start: date,
    means: Sequence[float],
    rooms: Iterable[str] = ROOMS,
    *,
    schedules: Mapping[str, Sequence[tuple[date, Schedule]]] | None = None,
    real: bool = True,
) -> dict[str, dict[int, Hour]]:
    """The hours of every room; ``schedules``: per room from which day which schedule holds."""
    found: dict[str, dict[int, Hour]] = {}
    for room in rooms:
        found[room] = {}
        for day, temperature in zip(days_from(start, len(means)), means, strict=True):
            schedule = Schedule()
            for since, other in (schedules or {}).get(room, ()):
                if day >= since:
                    schedule = other
            found[room].update(hours_of(day, temperature, schedule, real=real))
    return found


def chain_of(
    radiator: Radiator, readings: Sequence[tuple[datetime, float]], rounding: bool = True
) -> model.Chain:
    """A chain from the display's values (never reset) at the times read."""
    device = radiator.devices[0]
    links = []
    for at, value in readings:
        shown = Fraction(math.floor(value + 1e-9)) if rounding else Fraction(value)
        links.append(model.Link(at, 4, device, shown, "reading"))
    rating = radiator.rating_on(device.start)
    steps = []
    for before, after in pairwise(links):
        assert before.value is not None
        assert after.value is not None
        raw = after.value - before.value
        steps.append(model.Step(before.at, after.at, device, raw, rating.rated(raw)))
    return model.Chain(radiator, tuple(links), tuple(steps))


@dataclass
class Home:
    """A home's radiators, their units day by day from ``start`` and when they are read."""

    config: CostsConfig
    start: date
    units: dict[str, list[float]]
    reading_days: list[date]
    hours: dict[str, dict[int, Hour]]
    read_on: dict[str, list[date]] = field(default_factory=dict)
    """Per radiator its own reading days, where they differ."""

    def chains(self, *, rounding: bool = True) -> dict[str, model.Chain]:
        found = {}
        for radiator in self.config.radiators:
            units = self.units[radiator.id]
            total = 100.0
            readings = []
            wanted = set(self.read_on.get(radiator.id, self.reading_days))
            for index, day in enumerate(days_from(self.start, len(units) + 1)):
                if day in wanted:
                    readings.append((datetime.combine(day, time(10), tzinfo=TZ), total))
                if index < len(units):
                    total += units[index]
            found[radiator.id] = chain_of(radiator, readings, rounding)
        return found

    def evaluate(
        self,
        today: date,
        *,
        changes: Sequence[Change] | None = None,
        rounding: bool = True,
    ) -> tuple[effect.Result, ...]:
        return effect.evaluate(
            self.config,
            self.config.changes if changes is None else changes,
            self.chains(rounding=rounding),
            self.hours,
            today,
            TZ,
        )


def units_from(
    config: CostsConfig,
    heat: Mapping[str, Sequence[float]],
    split: Mapping[str, float] | None = None,
) -> dict[str, list[float]]:
    """A room's heat given by its radiators, in displayed units: each radiator its ``split``."""
    found = {}
    for radiator in config.radiators:
        room = [other for other in config.radiators if other.room == radiator.room]
        share = (split or {}).get(radiator.id, 1 / len(room))
        rating = radiator.rating_on(radiator.start)
        factor = float(rating.factor or 1)
        found[radiator.id] = [value * share / factor for value in heat[radiator.room]]
    return found


def invented(
    seed: int,
    start: date,
    days: int,
    change: date,
    every: int,
    means: Sequence[float],
    hours: dict[str, dict[int, Hour]],
    cfg: CostsConfig,
    *,
    less: Mapping[str, float] | None = None,
    upsets: Upsets | None = None,
) -> Home:
    """A home with sun, a building's ups and downs and habits, read every ``every`` days, one of
    them the day of the change; ``less``: the share a room's heat saves from that day on."""
    rooms = [
        DailyRoom(room, loss=0.6 + 0.1 * ((seed + index * 3) % 7), sun=((seed + index) % 4) / 3)
        for index, room in enumerate(ROOMS)
    ]
    offset = (change - start).days
    heat = daily_heat(
        rooms,
        means[:days],
        upsets if upsets is not None else real_home(seed),
        less={room: (offset, share) for room, share in (less or {}).items()},
    )
    reading = [day for day in days_from(start, days + 1) if (day - change).days % every == 0]
    return Home(cfg, start, units_from(cfg, heat), reading, hours)


def real_home(seed: int) -> Upsets:
    """Sun, a building that is not the same every week, and habits."""
    return Upsets(sun=4.0, building=0.05, habits=0.08, daily=0.15, seed=seed)
