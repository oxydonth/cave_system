"""Rule V1 of work package 78: a measured number that moved a little waits up to five minutes.

``climate.cave_<room>``, ``sensor.cave_<room>_temperature`` and
``sensor.cave_<room>_mould_risk`` show one stored snapshot of their room. Every written change of
a state is a row in the recorder's database; these tests count them as ``state_changed`` events.
"""

from __future__ import annotations

import itertools
from collections.abc import Iterator
from datetime import datetime, timedelta
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import EVENT_STATE_CHANGED
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er

from custom_components.cave_heating.entity import WRITE_AFTER, Snapshot, View
from tests.cave_heating.fakes import FakeHome, FakeThermostat, config, room

SEC = timedelta(seconds=1)
MIN = timedelta(minutes=1)
TEMPERATURE = "sensor.living_temperature"
HUMIDITY = "sensor.living_humidity"
BATH_TEMPERATURE = "sensor.bathroom_temperature"
BATH_HUMIDITY = "sensor.bathroom_humidity"
CLIMATE = "climate.cave_living_room"
ROOM = "sensor.cave_living_room_temperature"
RISK = "sensor.cave_living_room_mould_risk"
BATH = "sensor.cave_bathroom_mould_risk"
THREE = (CLIMATE, ROOM, RISK)
# Outside the guard's thresholds by far, so that a flicker changes no level.
DRY = "35.0"


class Written:
    """When each entity's state changed: what the recorder writes a row for."""

    def __init__(self, hass: HomeAssistant, *entities: str) -> None:
        self.rows: dict[str, list[datetime]] = {entity_id: [] for entity_id in entities}
        hass.bus.async_listen(EVENT_STATE_CHANGED, self._changed)

    @callback
    def _changed(self, event: Event[EventStateChangedData]) -> None:
        if (rows := self.rows.get(event.data["entity_id"])) is not None:
            rows.append(event.time_fired)

    def clear(self) -> None:
        for rows in self.rows.values():
            rows.clear()

    @property
    def counts(self) -> list[int]:
        return [len(rows) for rows in self.rows.values()]


@pytest.fixture
async def bedsit(hass: HomeAssistant, home: FakeHome) -> FakeThermostat:
    """One room with a thermometer and a watched bathroom, both under the mould guard."""
    thermostat = await home.thermostat("climate.a", target=21.0, current=20.0)
    reading(home, "21.1", DRY)
    reading(home, "21.1", DRY, BATH_TEMPERATURE, BATH_HUMIDITY)
    await home.start(
        config(
            room(
                "living_room",
                "climate.a",
                temperature_sensor=TEMPERATURE,
                humidity_sensor=HUMIDITY,
            ),
            mould={},
            watched_rooms=[
                {
                    "id": "bathroom",
                    "name": "Bathroom",
                    "temperature_sensor": BATH_TEMPERATURE,
                    "humidity_sensor": BATH_HUMIDITY,
                }
            ],
        )
    )
    return thermostat


def reading(
    home: FakeHome,
    temperature: str,
    humidity: str,
    temperature_sensor: str = TEMPERATURE,
    humidity_sensor: str = HUMIDITY,
) -> None:
    home.set(temperature_sensor, temperature, device_class="temperature")
    home.set(humidity_sensor, humidity, device_class="humidity")


def shows(home: FakeHome) -> Iterator[tuple[Any, ...]]:
    """Temperature and humidity as each of the three entities shows them."""
    climate = home.state(CLIMATE).attributes
    risk = home.state(RISK).attributes
    yield climate["current_temperature"], climate["current_humidity"]
    yield float(home.state(ROOM).state), climate["current_humidity"]
    yield risk["temperature"], risk["humidity"]


def agree(home: FakeHome, temperature: float, humidity: float) -> None:
    assert list(shows(home)) == [(temperature, humidity)] * 3


async def later(home: FakeHome, freezer: FrozenDateTimeFactory, delta: timedelta) -> None:
    await home.advance(freezer, delta)
    await home.settle()


async def test_a_flicker_writes_at_most_one_row_in_five_minutes(
    hass: HomeAssistant, home: FakeHome, bedsit: FakeThermostat, freezer: FrozenDateTimeFactory
) -> None:
    """0.1 °C and 0.5 % back and forth every ten seconds, and a slow drift, for half an hour."""
    written = Written(hass, *THREE, BATH)

    for step in range(180):
        temperature = "21.1" if step % 2 else "21.2"
        humidity = DRY if step % 2 else "35.5"
        reading(home, temperature, humidity)
        reading(home, temperature, humidity, BATH_TEMPERATURE, BATH_HUMIDITY)
        await later(home, freezer, 10 * SEC)

    for entity_id, rows in written.rows.items():
        assert rows, f"{entity_id} is written at all"
        assert len(rows) <= 7, entity_id
        gaps = [after - before for before, after in itertools.pairwise(rows)]
        assert all(gap >= WRITE_AFTER for gap in gaps), (entity_id, gaps)


@pytest.mark.parametrize(
    ("temperature", "humidity"),
    [
        ("21.3", DRY),  # 0.2 °C up, from 21.1: less than 0.2 in floats
        ("20.9", DRY),
        ("21.1", "37.0"),
        ("21.1", "33.0"),
    ],
)
async def test_a_step_is_written_at_once(
    hass: HomeAssistant,
    home: FakeHome,
    bedsit: FakeThermostat,
    temperature: str,
    humidity: str,
) -> None:
    reading(home, temperature, humidity)
    await home.settle()

    agree(home, float(temperature), float(humidity))


@pytest.mark.parametrize(("temperature", "humidity"), [("21.2", DRY), ("21.1", "36.9")])
async def test_less_than_a_step_waits_five_minutes_and_needs_no_further_reading(
    hass: HomeAssistant,
    home: FakeHome,
    bedsit: FakeThermostat,
    freezer: FrozenDateTimeFactory,
    temperature: str,
    humidity: str,
) -> None:
    """Five minutes after the last write, by a timer."""
    reading(home, "21.5", DRY)  # a step: the moment of the last write
    await home.settle()
    reading(home, "21.1", DRY)
    await home.settle()
    written = Written(hass, *THREE)

    reading(home, temperature, humidity)
    await later(home, freezer, WRITE_AFTER - SEC)
    agree(home, 21.1, 35.0)
    assert written.counts == [0, 0, 0]

    await later(home, freezer, SEC)

    agree(home, float(temperature), float(humidity))


async def test_what_is_not_a_measured_number_is_written_at_once_and_takes_the_numbers_along(
    hass: HomeAssistant, home: FakeHome, bedsit: FakeThermostat
) -> None:
    """A target, a mode and the reason that goes with them, each with a held reading."""
    reading(home, "21.2", DRY)
    await home.settle()
    agree(home, 21.1, 35.0)

    await hass.services.async_call(
        "climate", "set_temperature", {"entity_id": CLIMATE, "temperature": 23.0}, blocking=True
    )
    state = home.state(CLIMATE)
    assert state.attributes["temperature"] == 23.0
    assert state.attributes["reason"] == "override"
    agree(home, 21.2, 35.0)

    reading(home, "21.3", DRY)
    await home.settle()
    await hass.services.async_call(
        "climate", "set_hvac_mode", {"entity_id": CLIMATE, "hvac_mode": "off"}, blocking=True
    )
    assert home.state(CLIMATE).state == "off"
    agree(home, 21.3, 35.0)


async def test_the_level_and_the_availability_are_written_at_once(
    hass: HomeAssistant, home: FakeHome, bedsit: FakeThermostat, freezer: FrozenDateTimeFactory
) -> None:
    """A humidity of 75 % makes the level high; the humidity sensor and then the thermostat go."""
    assert home.state(RISK).state == "low"

    reading(home, "21.1", "75.0")
    await home.settle()
    changed = home.state(RISK)
    assert changed.state == "high"
    assert changed.attributes["high_since"] is not None

    home.set(HUMIDITY, "unavailable")
    await home.settle()
    assert home.state(RISK).state == "unavailable"
    assert home.state(CLIMATE).attributes.get("current_humidity") is None
    home.set(HUMIDITY, str(changed.attributes["humidity"]))
    await home.settle()
    assert home.state(RISK).state == changed.state

    bedsit.set_available(False)
    await home.settle()
    assert home.state(CLIMATE).state == "unavailable"
    assert home.state(ROOM).state == "unavailable"


async def test_a_write_home_assistant_makes_by_itself_shows_no_held_value(
    hass: HomeAssistant, home: FakeHome, bedsit: FakeThermostat, freezer: FrozenDateTimeFactory
) -> None:
    """A renamed entity is written by Home Assistant at once; the three still agree."""
    reading(home, "21.2", "35.5")
    await home.settle()
    written = Written(hass, *THREE)

    registry = er.async_get(hass)
    for entity_id in THREE:
        registry.async_update_entity(entity_id, name=f"Renamed {entity_id}")
    await home.settle()

    assert written.counts == [1, 1, 1], "Home Assistant wrote them"
    agree(home, 21.1, 35.0)
    await later(home, freezer, WRITE_AFTER)
    agree(home, 21.2, 35.5)


async def test_a_watched_rooms_mould_sensor_follows_the_rule_alone(
    hass: HomeAssistant, home: FakeHome, bedsit: FakeThermostat, freezer: FrozenDateTimeFactory
) -> None:
    def shown() -> tuple[float, float]:
        attributes = home.state(BATH).attributes
        return attributes["temperature"], attributes["humidity"]

    reading(home, "21.2", DRY, BATH_TEMPERATURE, BATH_HUMIDITY)
    await home.settle()
    assert shown() == (21.1, 35.0)
    reading(home, "21.3", DRY, BATH_TEMPERATURE, BATH_HUMIDITY)
    await home.settle()
    assert shown() == (21.3, 35.0)
    reading(home, "21.4", DRY, BATH_TEMPERATURE, BATH_HUMIDITY)
    await later(home, freezer, WRITE_AFTER)
    assert shown() == (21.4, 35.0)


def test_the_first_offer_after_the_clock_was_set_back_writes_what_was_held() -> None:
    """The snapshot written at a time now in the future is taken as due. Only an offer finds
    that out: the timer of a held value still waits for its wall-clock time."""
    start = datetime.fromisoformat("2026-01-14T12:00:00+00:00")
    snapshot = Snapshot()
    first = {"a": View({}, temperature=20.0)}
    second = {"a": View({}, temperature=20.1)}
    assert snapshot.offer(first, start) == (True, None)
    assert snapshot.offer(second, start + SEC) == (False, start + WRITE_AFTER)
    assert snapshot.offer(second, start - timedelta(hours=1)) == (True, None)


async def test_the_recorder_keeps_none_of_what_the_mould_sensor_measures_and_computes(
    home: FakeHome, bedsit: FakeThermostat
) -> None:
    """V3: the level, ``high_since``, ``protection`` and ``outdoor_assumed`` stay recorded."""
    for entity_id in (RISK, BATH):
        state = home.state(entity_id)
        assert state.state_info is not None
        left_out = state.state_info["unrecorded_attributes"] & set(state.attributes)
        assert left_out - {"options"} == {
            "dew_point",
            "surface_humidity",
            "surface_temperature",
            "temperature",
            "humidity",
            "outdoor",
        }
