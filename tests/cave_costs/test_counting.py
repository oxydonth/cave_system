"""The counters in Home Assistant fed by the heating's entities (concept section 15.7), here set
by hand as ``cave_heating`` would show them, with an outdoor temperature entity."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import async_fire_time_changed

from custom_components.cave_costs.const import DOMAIN
from custom_components.cave_costs.counters import hour_key
from custom_components.cave_costs.runtime import CostsRuntime
from tests.cave_costs.rig import start_costs
from tests.cave_costs.synthetic import at, config_data

START = at(2026, 1, 20, 12)
CELSIUS = {"unit_of_measurement": "°C", "device_class": "temperature"}


@pytest.fixture(autouse=True)
async def clock(freezer: FrozenDateTimeFactory, hass: HomeAssistant) -> FrozenDateTimeFactory:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(START)
    return freezer


def heating(hass: HomeAssistant, room: str, reason: str, target: float) -> None:
    hass.states.async_set(f"sensor.cave_{room}_reason", reason)
    hass.states.async_set(f"climate.cave_{room}", "heat", {"temperature": target})
    hass.states.async_set(f"number.cave_{room}_comfort_temperature", "21.0")
    hass.states.async_set(f"number.cave_{room}_eco_temperature", "17.0")


async def tick(hass: HomeAssistant, freezer: FrozenDateTimeFactory, minutes: int) -> None:
    for _ in range(minutes):
        freezer.tick(timedelta(minutes=1))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()


def runtime(hass: HomeAssistant) -> CostsRuntime:
    found: CostsRuntime = hass.config_entries.async_entries(DOMAIN)[0].runtime_data
    return found


async def test_the_outdoor_entity_is_used_while_it_has_a_number(
    hass: HomeAssistant, clock: FrozenDateTimeFactory
) -> None:
    hass.states.async_set("number.cave_away_temperature", "16.0")
    hass.states.async_set("sensor.outdoor_temperature", "5.0", CELSIUS)
    for room in ("living_room", "bedroom", "bathroom"):
        heating(hass, room, "comfort", 21.0)
    await start_costs(
        hass, config_data(outdoor_temperatures={"entity": "sensor.outdoor_temperature"})
    )
    await tick(hass, clock, 60)  # 12:00 to 13:00: 21 - 5
    hass.states.async_set("sensor.outdoor_temperature", "unavailable")
    await hass.async_block_till_done()
    heating(hass, "living_room", "window", 21.0)
    await tick(hass, clock, 30)  # 13:00 to 13:30: the window, nothing
    heating(hass, "living_room", "eco", 17.0)
    await tick(hass, clock, 30)  # 13:30 to 14:00: 17 - 0.9, the table's January mean
    counters = runtime(hass).counters
    noon = counters.hours["living_room"][hour_key(START)]
    assert noon.degree_hours == pytest.approx(16.0)
    assert noon.real == pytest.approx(1.0)
    one = counters.hours["living_room"][hour_key(START) + 1]
    assert one.degree_hours == pytest.approx(0.5 * 16.1, abs=0.01)
    assert one.on == pytest.approx(0.5, abs=0.001)
    assert one.real == pytest.approx(0, abs=0.001)
    assert one.reason_hours("eco") == (pytest.approx(0.5, abs=0.001), pytest.approx(17.0))
    assert one.setpoint("comfort") == pytest.approx(21.0)
    assert one.setpoint("away") == pytest.approx(16.0)
    state = hass.states.get("sensor.cave_costs_living_room_degree_hours")
    assert state is not None
    assert float(state.state) == pytest.approx(16.0 + 0.5 * 16.1, abs=0.01)
    hours = hass.states.get("sensor.cave_costs_bedroom_heating_hours")
    assert hours is not None
    assert float(hours.state) == pytest.approx(2.0, abs=0.01)


async def test_counts_are_stored_and_survive_a_reload(
    hass: HomeAssistant, clock: FrozenDateTimeFactory, hass_storage: dict
) -> None:
    for room in ("living_room", "bedroom", "bathroom"):
        heating(hass, room, "comfort", 21.0)
    await start_costs(hass, config_data())
    await tick(hass, clock, 90)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert "cave_costs.weights" in hass_storage
    await tick(hass, clock, 30)
    # Two hours at 21 - 0.9, as if nothing had happened.
    assert runtime(hass).counters.degree_hours("living_room") == pytest.approx(2 * 20.1, abs=0.01)
    assert runtime(hass).counters.heating_hours("living_room") == pytest.approx(2.0, abs=0.001)


async def test_a_room_of_its_own_has_no_counters(hass: HomeAssistant) -> None:
    data = config_data(rooms=[{"id": "hall", "name": "Flur"}])
    data["radiators"][0]["room"] = "hall"
    await start_costs(hass, data)
    assert hass.states.get("sensor.cave_costs_hall_degree_hours") is None
    assert hass.states.get("sensor.cave_costs_bedroom_degree_hours") is not None
    assert hass.states.get("sensor.cave_costs_living_room_degree_hours") is None  # no radiator


@pytest.mark.parametrize(
    ("attributes", "used", "problem"),
    [
        ({"unit_of_measurement": "°F", "device_class": "temperature"}, 5.0, None),
        ({"unit_of_measurement": "K", "device_class": "temperature"}, None, "has the unit K"),
        ({}, None, "has the unit none"),
        ({"unit_of_measurement": "°C", "device_class": "humidity"}, None, "not a temperature"),
    ],
)
async def test_the_outdoor_entity_must_be_a_temperature_in_celsius_or_fahrenheit(
    hass: HomeAssistant,
    clock: FrozenDateTimeFactory,
    attributes: dict[str, str],
    used: float | None,
    problem: str | None,
) -> None:
    """41 °F is 5 °C; anything that is not a temperature in °C or °F is not used, the table is,
    and the problem sensor says why (concept section 15.9)."""
    hass.states.async_set("sensor.outdoor_temperature", "41", attributes)
    for room in ("living_room", "bedroom", "bathroom"):
        heating(hass, room, "comfort", 21.0)
    await start_costs(
        hass, config_data(outdoor_temperatures={"entity": "sensor.outdoor_temperature"})
    )
    await tick(hass, clock, 60)
    noon = runtime(hass).counters.hours["living_room"][hour_key(START)]
    expected = 21.0 - (used if used is not None else 0.9)  # 0.9: the table's January mean
    assert noon.degree_hours == pytest.approx(expected, abs=0.01)
    state = hass.states.get("binary_sensor.cave_costs_problem")
    assert state is not None
    messages = " ".join(state.attributes.get("messages", []))
    if problem is None:
        assert "outdoor" not in messages
        assert noon.real == pytest.approx(1.0, abs=0.001)
    else:
        assert problem in messages
        assert state.state == "on"
        assert noon.real == pytest.approx(0, abs=0.001)


async def test_an_unavailable_room_thermostat_keeps_its_last_target(
    hass: HomeAssistant, clock: FrozenDateTimeFactory
) -> None:
    """The FRITZ!Box unreachable for an hour: the heating's entities are unavailable, the
    thermostats keep heating at their last target (R9), and so the hour counts as before."""
    for room in ("living_room", "bedroom", "bathroom"):
        heating(hass, room, "comfort", 21.0)
    await start_costs(hass, config_data())
    await tick(hass, clock, 30)
    hass.states.async_set("climate.cave_living_room", "unavailable")
    hass.states.async_set("sensor.cave_living_room_reason", "unavailable")
    await hass.async_block_till_done()
    await tick(hass, clock, 60)
    heating(hass, "living_room", "eco", 17.0)
    await tick(hass, clock, 30)
    counters = runtime(hass).counters
    assert counters.hours["living_room"][hour_key(START)].degree_hours == pytest.approx(
        20.1, abs=0.01
    )
    assert counters.hours["living_room"][hour_key(START) + 1].degree_hours == pytest.approx(
        0.5 * 20.1 + 0.5 * 16.1, abs=0.01
    )


async def test_after_a_start_the_counters_are_shown_at_once(
    hass: HomeAssistant, hass_storage: dict[str, Any]
) -> None:
    """Stored two hours ago with the living room at comfort: at the start the two hours are
    counted, and the sensor shows them at once, not from the next full hour."""
    hass_storage["cave_costs.weights"] = {
        "version": 1,
        "minor_version": 1,
        "key": "cave_costs.weights",
        "data": {
            "until": (START - timedelta(hours=2)).isoformat(),
            "last": {"living_room": ["comfort", 21.0, 21.0, 17.0, 16.0]},
            "hours": {"living_room": {}},
        },
    }
    for room in ("living_room", "bedroom", "bathroom"):
        heating(hass, room, "comfort", 21.0)
    await start_costs(hass, config_data())
    state = hass.states.get("sensor.cave_costs_living_room_degree_hours")
    assert state is not None
    assert float(state.state) == pytest.approx(2 * 20.1, abs=0.01)


async def test_a_clock_put_back_books_no_hour_twice_and_skips_none(
    hass: HomeAssistant, clock: FrozenDateTimeFactory
) -> None:
    """The clock is five hours ahead at the start and is put right half an hour later. The
    hourly booking waits for the hour already reached (issue #255): until then nothing is
    counted again, and from then on every hour is, with no state changing."""
    ahead = START + timedelta(hours=5)
    clock.move_to(ahead)
    for room in ("living_room", "bedroom", "bathroom"):
        heating(hass, room, "comfort", 21.0)
    await start_costs(hass, config_data())

    async def run(until: datetime) -> None:
        # Every timer is run at every step: one at a time of day arms itself anew while the
        # clock has not reached its moment, an interval one acts, as after a real correction.
        while dt_util.utcnow() < until:
            clock.tick(timedelta(minutes=5))
            async_fire_time_changed(hass, fire_all=True)
            await hass.async_block_till_done()

    await run(ahead + timedelta(minutes=30))
    clock.move_to(START)
    heating(hass, "living_room", "eco", 17.0)
    await hass.async_block_till_done()
    heating(hass, "living_room", "comfort", 21.0)
    await run(ahead + timedelta(hours=3, minutes=5))

    hours = runtime(hass).counters.hours["living_room"]
    full = [hour_key(ahead) + i for i in range(3)]
    assert sorted(hours)[:3] == full
    assert [hours[key].seen for key in full] == [pytest.approx(1.0)] * 3
    # The fourth is the running hour, begun by the booking at its start.
    assert sorted(hours)[3:] == [full[-1] + 1]
    assert hours[full[-1] + 1].seen < 0.1
    degree_hours = runtime(hass).counters.degree_hours("living_room")
    assert degree_hours == pytest.approx(3 * 20.1, abs=0.01)
