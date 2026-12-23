"""The weak radiator check through whole winters of the simulator (work package 88, concept section
5.15): the real pre-heat drives the rooms of ``preheat_season``, the check reads what it reads in
Home Assistant, and the simulator knows which radiator is weak.

Half power is judged on rooms that take about an hour to warm up. A room that takes half an hour
takes about 15 minutes longer at half power, which is the margin below which nothing is said.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from datetime import date, datetime, time, timedelta

import pytest

from custom_components.cave_heating.preheat import Preheat
from custom_components.cave_heating.radiator_check import RadiatorCheck, RadiatorConfig, Reading

from .preheat_season import FIRST, HOME_ROOMS, SEEDS, Mode, Scenario, run
from .preheat_season import TestRoom as HomeRoom

DAYS = 75
FAULT = 45  # the day (from 0) from which a radiator is weak
COMFORT_START = time(6, 30)


def _told(
    rooms: tuple[HomeRoom, ...] = HOME_ROOMS,
    seed: int = 3,
    mode: Mode = "preheat",
    comfort_start: time = COMFORT_START,
    switch_on: int | None = None,
    days: int = DAYS,
) -> list[tuple[int, str]]:
    """Every message of the check in one winter: the day (from 0) and its key."""
    scenario = Scenario(rooms, comfort_start, seed, days=days, mode=mode)
    check: RadiatorCheck | None = None
    told: list[tuple[int, str]] = []

    def watch(now: datetime, preheat: Preheat, readings: Mapping[str, Reading]) -> None:
        nonlocal check
        if check is None:
            check = RadiatorCheck(RadiatorConfig(), preheat.zone)
        day = (now.astimezone(preheat.zone).date() - FIRST).days
        if day == switch_on:
            preheat.set_switch(True)
        for message in check.step(now, preheat, readings):
            if message.message is not None:
                told.append((day, message.key))

    run(scenario, watch)
    return told


def _days(shares: Mapping[int, float]) -> dict[date, float]:
    return {FIRST + timedelta(days=day): share for day, share in shares.items()}


def _weak(
    room: HomeRoom, power: float = 1.0, *, after: float = 1.0, cold: bool = False
) -> HomeRoom:
    """The room with ``power`` of its radiator's heat, and from ``FAULT`` on ``after`` of that."""
    shares = _days({day: power * (after if day >= FAULT else 1.0) for day in range(DAYS)})
    reading = _days(dict.fromkeys(range(FAULT, DAYS), after)) if cold else {}
    return replace(room, room=replace(room.room, power=shares, cold=reading))


@pytest.mark.parametrize("seed", SEEDS)
def test_no_healthy_room_is_told_in_a_winter(seed: int) -> None:
    assert _told(seed=seed) == []


def test_pre_heat_switched_on_in_mid_winter_tells_nothing() -> None:
    assert _told(mode="plain", switch_on=30) == []


def test_a_radiator_that_gives_nothing_is_told_within_five_mornings() -> None:
    fed, *others = HOME_ROOMS
    told = _told((_weak(fed, after=0.0, cold=True), *others))
    assert {key for _, key in told} == {"radiator_fed"}
    # five judgeable mornings, and not every morning can be judged
    assert FAULT + 4 <= told[0][0] <= FAULT + 8


def test_a_radiator_at_half_power_is_told_within_ten_mornings() -> None:
    fed, fritz_sensor, _ = HOME_ROOMS
    told = _told((_weak(fed, 0.5, after=0.5), _weak(fritz_sensor, 0.5)), mode="plain")
    assert {key for _, key in told} == {"radiator_fed"}
    assert FAULT + 4 <= told[0][0] <= FAULT + 11


def test_a_radiator_that_sinks_slowly_is_told_once_it_is_past_the_limit() -> None:
    fed, *others = HOME_ROOMS
    power = _days({day: max(0.3, 1 - 0.012 * max(0, day - 30)) for day in range(90)})
    sinking = replace(fed, room=replace(fed.room, power=power))
    told = _told((sinking, *others), days=90)
    assert [key for _, key in told] == ["radiator_fed"]
    # half power is reached on day 72
    assert 66 <= told[0][0] <= 85


def test_all_radiators_weak_at_once_is_the_buildings_heating_and_no_room() -> None:
    rooms = tuple(_weak(room, after=0.3) for room in HOME_ROOMS)
    told = _told(rooms, mode="plain")
    assert {key for _, key in told} == {"radiator_building"}
    assert told[0][0] <= FAULT + 5


def test_a_boiler_that_is_off_one_morning_is_said_and_its_end() -> None:
    # Heat from 09:00, while the warm-ups of 06:30 still run: the end is said too.
    off = {FIRST + timedelta(days=30): time(9, 0)}
    rooms = tuple(replace(r, room=replace(r.room, no_heat_until=off)) for r in HOME_ROOMS)
    told = _told(rooms, mode="plain")
    assert told == [(30, "radiator_no_heat"), (30, "radiator_no_heat")]


def test_comfort_two_hours_before_the_boilers_day_is_not_the_heating_being_off() -> None:
    assert _told(mode="plain", comfort_start=time(3, 0)) == []
