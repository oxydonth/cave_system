"""What work package 38 adds to the simulator for the learning pre-heat (concept section 5.9):
a valve with integral action, a radiator that warms only after the hot water has come, a boiler
day, a stuck radiator, the FRITZ! thermostat's 3 minutes to a new target, and ``heat_hours`` of
``home.yaml``; and that together they time a first rise as the owner saw it."""

from __future__ import annotations

import math
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

import pytest

from cave_sim.clock import ManualClock
from cave_sim.home import HomeError, parse_home
from cave_sim.mqtt import InMemoryBroker
from cave_sim.room import (
    INTEGRAL_TIME,
    RADIATOR_DELAY,
    RADIATOR_WARMING,
    DelayedRadiator,
    IntegralValve,
    Room,
    RoomParameters,
)
from cave_sim.runtime import SimulatedHome
from cave_sim.season import MinuteHome, MinuteRoom, MinuteSpec, Weather

BERLIN = ZoneInfo("Europe/Berlin")
JANUARY = Weather(means={1: 0.9}, anomalies={(2027, 1): -1.0}, day_sigma=5.0, seed=3)


# --- the valve -------------------------------------------------------------------------------


def test_the_integral_brings_the_reading_to_its_target() -> None:
    """At first proportional (1 K band); an error held for the integral time adds as much
    again; with no error left the valve stays as open as it was, so the reading stays there."""
    valve = IntegralValve()
    assert valve.opening(0.3, 0.0) == pytest.approx(0.3)
    for _ in range(40):
        opening = valve.opening(0.3, 60.0)
    assert INTEGRAL_TIME == 40 * 60
    assert opening == pytest.approx(0.6, abs=0.01)
    assert valve.opening(0.0, 60.0) == pytest.approx(0.3, abs=0.01)


def test_the_integral_does_not_wind_up_while_the_valve_is_open() -> None:
    """An hour fully open does not store anything: when the error is gone, it closes."""
    valve = IntegralValve()
    for _ in range(60):
        assert valve.opening(3.0, 60.0) == 1.0
    assert valve.integral == 0.0
    assert valve.opening(0.0, 60.0) == 0.0
    assert valve.opening(-0.5, 60.0) == 0.0


# --- the radiator and the boiler ---------------------------------------------------------------


def test_a_radiator_warms_8_minutes_after_its_valve_opened_with_a_time_constant_of_12() -> None:
    radiator = DelayedRadiator()
    assert (RADIATOR_DELAY, RADIATOR_WARMING) == (8 * 60, 12 * 60)
    warmth = []
    for minute in range(40):
        warmth.append(radiator.step(minute * 60.0, 60.0, 1.0, heat=True))
    assert warmth[7] == 0.0, "nothing before the water has come"
    assert warmth[8] > 0.0
    # From minute 8 on it follows with 12 minutes: 1 - e^-1 twelve minutes later.
    assert warmth[8 + 12] == pytest.approx(1 - math.exp(-13 / 12), abs=0.01)


def test_a_radiator_without_heat_stays_cold_however_open_its_valve() -> None:
    radiator = DelayedRadiator()
    for minute in range(60):
        assert radiator.step(minute * 60.0, 60.0, 1.0, heat=False) == 0.0


def test_a_room_whose_boiler_gives_no_heat_gets_none_from_an_open_valve() -> None:
    heat = [False]
    room = Room(
        "r",
        "R",
        18.0,
        50.0,
        RoomParameters(6.0, 0.04, 2.0),
        valve_openings=[lambda: 1.0],
        heat_available=lambda: heat[0],
    )
    assert room.heating_input() == 0.0
    heat[0] = True
    assert room.heating_input() == 1.0


# --- the minute home ---------------------------------------------------------------------------


def minute_home(**rooms: MinuteRoom) -> MinuteHome:
    return MinuteHome(
        MinuteSpec(rooms=tuple(rooms.values()), start=date(2027, 1, 1), days=31, weather=JANUARY)
    )


def run_until(home: MinuteHome, local: datetime) -> None:
    while home.now < local.astimezone(UTC):
        home.step()


def test_a_fritz_thermostat_has_a_new_target_3_minutes_after_it_is_sent() -> None:
    home = minute_home(room=MinuteRoom("room"))
    run_until(home, datetime(2027, 1, 1, 10, tzinfo=BERLIN))
    home.want("room", 21.0)
    sent = home.now
    while home.target("room") != 21.0:
        home.step()
    assert home.now - sent == timedelta(minutes=4), "had it after 3 minutes, at the next step"


def test_the_boiler_day_and_a_stuck_radiator() -> None:
    stuck = MinuteRoom("stuck", no_heat_until={date(2027, 1, 2): time(6, 40)})
    home = minute_home(room=MinuteRoom("room"), stuck=stuck)

    def at(day: int, hour: int, minute: int = 0) -> datetime:
        return datetime(2027, 1, day, hour, minute, tzinfo=BERLIN)

    assert not home.heat_available("room", at(1, 4, 59))
    assert home.heat_available("room", at(1, 5))
    assert home.heat_available("room", at(1, 22, 59))
    assert not home.heat_available("room", at(1, 23))
    assert home.heat_available("stuck", at(1, 5))
    assert not home.heat_available("stuck", at(2, 6, 39))
    assert home.heat_available("stuck", at(2, 6, 40))
    assert home.heat_available("room", at(2, 5))


def first_rises(regulates_on: Literal["air", "reading"], shows: str, seed: int) -> list[float]:
    """Minutes from 05:00, when the boiler starts, to the first rise of 0.5 K of what the room
    shows above what it showed at 04:00, when it was given the comfort target, on each morning of
    the simulated January; at 23:00 it goes back to eco. As the plan's scratch runs measured it.
    """
    weather = Weather(means={1: 0.9}, anomalies={(2027, 1): -1.0}, day_sigma=5.0, seed=seed)
    home = MinuteHome(
        MinuteSpec(
            rooms=(MinuteRoom("room", regulates_on=regulates_on),),
            start=date(2027, 1, 1),
            days=31,
            weather=weather,
        )
    )
    show = home.reading if shows == "reading" else home.sensor
    found: list[float] = []
    for day in range(1, 32):
        run_until(home, datetime(2027, 1, day, 4, tzinfo=BERLIN))
        home.want("room", 21.0)
        start = show("room")
        while show("room") < start + 0.5 - 1e-9:
            home.step()
        five = datetime(2027, 1, day, 5, tzinfo=BERLIN).astimezone(UTC)
        found.append((home.now - five).total_seconds() / 60)
        run_until(home, datetime(2027, 1, day, 23, tzinfo=BERLIN))
        home.want("room", 17.5)
    return found


@pytest.mark.parametrize("seed", [3, 7, 11])
def test_a_fritz_thermostats_reading_first_rises_12_to_22_minutes_after_the_boiler_starts(
    seed: int,
) -> None:
    """As the owner saw: about 15 minutes after 05:00 (concept section 5.9)."""
    rises = first_rises("reading", "reading", seed)
    assert all(12 <= minutes <= 22 for minutes in rises), rises


@pytest.mark.parametrize("seed", [3, 7, 11])
@pytest.mark.parametrize("regulates_on", ["reading", "air"])
def test_a_room_sensor_first_rises_30_to_43_minutes_after_the_boiler_starts(
    seed: int, regulates_on: Literal["air", "reading"]
) -> None:
    """Beside a FRITZ! thermostat regulating on its own reading, and with a thermostat fed it."""
    rises = first_rises(regulates_on, "sensor", seed)
    assert all(30 <= minutes <= 43 for minutes in rises), rises


# --- heat_hours in home.yaml -------------------------------------------------------------------


def _home(**extra: object) -> dict[str, object]:
    return {
        "rooms": [
            {
                "id": "living_room",
                "name": "Wohnzimmer",
                "temperature": 18.0,
                "devices": [{"model": "FRITZ!Smart Thermo 302", "name": "Wohnzimmer Heizung"}],
            }
        ],
        **extra,
    }


def test_heat_hours_are_read_from_home_yaml() -> None:
    assert parse_home(_home()).heat_hours is None
    spec = parse_home(_home(heat_hours="05:00-23:00"))
    assert spec.heat_hours == (300, 1380)
    assert not spec.heats(datetime(2027, 1, 1, 4, 59, tzinfo=BERLIN))
    assert spec.heats(datetime(2027, 1, 1, 5, tzinfo=BERLIN))
    assert not spec.heats(datetime(2027, 1, 1, 23, tzinfo=BERLIN))
    assert parse_home(_home(heat_hours="00:00-24:00")).heat_hours == (0, 1440)


@pytest.mark.parametrize("value", ["23:00-05:00", "05:00-05:00", "5:00-23:00", "05:00", 300])
def test_wrong_heat_hours_are_refused(value: object) -> None:
    with pytest.raises(HomeError, match="heat_hours"):
        parse_home(_home(heat_hours=value))


@pytest.mark.parametrize(("hour", "heats"), [(4, False), (6, True)])
def test_a_simulated_home_with_heat_hours_gives_no_heat_outside_them(
    hour: int, heats: bool
) -> None:
    """The running simulator (``python -m cave_sim``, the tests of Home Assistant) reads the
    boiler day in the home's time zone: before 05:00 an open valve warms nothing."""
    at = datetime(2027, 1, 4, hour, tzinfo=BERLIN)
    home = SimulatedHome(
        parse_home(_home(heat_hours="05:00-23:00")),
        ManualClock(at.timestamp()),
        InMemoryBroker().client("sim"),
        fritz_username="u",
        fritz_password="p",
        tz=BERLIN,
    )
    room = home.room("living_room")
    room.valve_openings.append(lambda: 1.0)
    assert (room.heating_input() > 0) is heats
    before = room.temperature
    home.step()
    assert (room.temperature > before) is heats
