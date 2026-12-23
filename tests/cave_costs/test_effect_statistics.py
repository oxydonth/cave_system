"""The statistical acceptance of work package 89: how often the rules say ``less`` or ``more``
over hundreds of invented homes of eight radiators (``homes.py``) with sun, a building that is not
the same every week and the habits of its people. Fixed seeds, so a run is the same every time.

Two cases are harder than a plain winter: holidays on one side of the change, and a change from
mid-February on, when winter is compared with spring.
"""

from __future__ import annotations

import functools
import random
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Final

from cave_sim.season import DailyRoom, daily_heat
from custom_components.cave_costs import effect
from custom_components.cave_costs.counters import Hour
from custom_components.cave_costs.schema import Change
from tests.cave_costs import homes

HOMES: Final = 500
START: Final = date(2026, 10, 1)
DAYS: Final = 190
WEATHERS: Final = 10
LOOKS: Final = (14, 28, 56)


@dataclass(frozen=True)
class _Winter:
    means: Sequence[float]
    hours: dict[str, dict[int, Hour]]


@functools.cache
def _winters() -> tuple[_Winter, ...]:
    found = []
    for index in range(WEATHERS):
        means = homes.daily_means(START, DAYS, seed=101 + index)
        found.append(_Winter(means, homes.hours_for(START, means)))
    return tuple(found)


def _looks(saving: float) -> list[tuple[effect.Result, ...]]:
    """Per home the answer at each of the three looks. The homes are read every week or every
    day; one room of each is named in the change, between 10 December and 8 January."""
    config = homes.config()
    found = []
    for index in range(HOMES):
        winter = _winters()[index % WEATHERS]
        rng = random.Random(index)
        change = START + timedelta(days=rng.randrange(70, 100))
        room = list(homes.ROOMS)[index % len(homes.ROOMS)]
        every = 1 if index % 10 == 0 else 7
        home = homes.invented(
            index,
            START,
            DAYS,
            change,
            every,
            winter.means,
            winter.hours,
            config,
            less={room: saving} if saving else None,
        )
        chains = home.chains()
        results = []
        for look in LOOKS:
            # The first reading three to seven days after the change, then the look's days.
            settled = 3 if every == 1 else 7
            (result,) = effect.evaluate(
                config,
                [Change(change, "a change", (room,))],
                chains,
                winter.hours,
                change + timedelta(days=settled + look),
                homes.TZ,
            )
            assert result.look_days == look
            results.append(result)
        found.append(tuple(results))
    return found


def test_homes_without_a_change_are_rarely_told_of_one() -> None:
    claimed = sum(
        any(result.outcome in (effect.Outcome.LESS, effect.Outcome.MORE) for result in looks)
        for looks in _looks(0.0)
    )
    assert claimed <= HOMES / 20, f"{claimed} of {HOMES} homes"


def test_thirty_percent_less_shows_after_28_days() -> None:
    looks = _looks(0.30)
    said = sum(results[1].outcome is effect.Outcome.LESS for results in looks)
    assert said >= HOMES * 9 / 10, f"{said} of {HOMES} homes"
    assert not any(result.outcome is effect.Outcome.MORE for results in looks for result in results)


def test_four_percent_less_cannot_be_told() -> None:
    said = sum(results[-1].outcome is effect.Outcome.CANNOT_TELL for results in _looks(0.04))
    assert said >= HOMES * 9 / 10, f"{said} of {HOMES} homes"


def _claims(home: homes.Home, room: str, change: date) -> bool:
    """Whether any of the three looks says ``less`` or ``more``, the home read every week."""
    chains = home.chains()
    for look in LOOKS:
        (result,) = effect.evaluate(
            home.config,
            [Change(change, "a change", (room,))],
            chains,
            home.hours,
            change + timedelta(days=7 + look),
            homes.TZ,
        )
        if result.outcome in (effect.Outcome.LESS, effect.Outcome.MORE):
            return True
    return False


def _holiday(offset: int, days: int, level: float, count: int) -> int:
    """Homes without a change whose residents are away for ``days`` days from ``offset`` days
    after the day named (before it where negative), the radiators giving ``level`` of their
    heat: how many are told of one."""
    config = homes.config()
    hours: dict[int, dict[str, dict[int, Hour]]] = {}
    claimed = 0
    for index in range(count):
        which = index % WEATHERS
        winter = _winters()[which]
        change = START + timedelta(days=70 + 3 * which)
        first = change + timedelta(days=offset)
        if which not in hours:
            away = [
                (first, homes.Schedule(away=True)),
                (first + timedelta(days=days), homes.Schedule()),
            ]
            hours[which] = homes.hours_for(
                START, winter.means, schedules=dict.fromkeys(homes.ROOMS, away)
            )
        home = homes.invented(index, START, DAYS, change, 7, winter.means, hours[which], config)
        for values in home.units.values():
            for day in range((first - START).days, (first - START).days + days):
                values[day] *= level
        claimed += _claims(home, list(homes.ROOMS)[index % len(homes.ROOMS)], change)
    return claimed


def test_a_holiday_after_the_day_is_not_taken_for_a_saving() -> None:
    """A holiday only widens the range, so it makes claims rarer than without one."""
    claimed = sum(_holiday(15, days, level, 100) for days in (7, 14) for level in (0.6, 0.4))
    assert claimed <= 400 / 100, f"{claimed} of 400 homes"


def test_a_holiday_before_the_day_is_not_taken_for_using_more() -> None:
    claimed = sum(_holiday(-30, days, level, 50) for days in (7, 14) for level in (0.6, 0.4))
    assert claimed <= 200 / 100, f"{claimed} of 200 homes"


def test_a_change_from_mid_february_on_is_rarely_claimed_without_one() -> None:
    """The weakest case: winter before, spring after, a sun that grows, two, three or five
    rooms, every second home well insulated."""
    start, days, count = date(2026, 12, 1), 200, 300
    sunlight = [0.5 + 1.5 * day / days for day in range(days)]
    winters: dict[tuple[int, int], tuple[list[float], dict[str, dict[int, Hour]]]] = {}
    claimed = 0
    for index in range(count):
        ids = list(homes.ROOMS)[: (2, 3, 5)[index % 3]]
        which = (index % 10, len(ids))
        if which not in winters:
            means = homes.daily_means(start, days, seed=201 + which[0])
            winters[which] = (means, homes.hours_for(start, means, ids))
        means, hours = winters[which]
        rng = random.Random(index)
        change = date(2027, 2, 15) + timedelta(days=rng.randrange(29))
        config = homes.config({room: homes.ROOMS[room] for room in ids})
        rooms = [
            DailyRoom(room, loss=0.6 + 0.1 * ((index + n * 3) % 7), sun=((index + n) % 4) / 3)
            for n, room in enumerate(ids)
        ]
        heat = daily_heat(
            rooms,
            means,
            homes.real_home(index),
            inside=(15.0, 18.0)[index % 2],
            sunlight=sunlight,
        )
        reading = [d for d in homes.days_from(start, days + 1) if (d - change).days % 7 == 0]
        home = homes.Home(config, start, homes.units_from(config, heat), reading, hours)
        claimed += _claims(home, ids[index % len(ids)], change)
    assert claimed <= count / 20, f"{claimed} of {count} homes"
