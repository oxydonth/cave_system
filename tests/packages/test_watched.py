""" "High humidity" for a room without a thermostat (``watched_rooms``, work package 51).

cave_heating lists such rooms in the attribute ``rooms`` of ``sensor.cave_watched_rooms``; the
package reads each one's humidity sensor itself, with the thresholds, the hold without a reading
and the mould guard's exclusion of a heated room. The list, the switch, the room thermostat and
the humidity sensor are stand-ins with the entity IDs of concept section 5.2.
"""

import logging
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant

from tests.packages.helpers import Shown, advance, load_package, room, set_humidity

LIST = "sensor.cave_watched_rooms"
SWITCH = "switch.cave_mould_protection"
HUMIDITY = "sensor.bathroom_humidity"
ID = f"cave_humidity_{HUMIDITY}"
BEDROOM_ID = "cave_humidity_climate.cave_bedroom"
BATHROOM = {
    "id": "bathroom",
    "name": "Bathroom",
    "temperature_sensor": "sensor.bathroom_temperature",
    "humidity_sensor": HUMIDITY,
}
HALLWAY = {
    "id": "hallway",
    "name": "Hallway",
    "temperature_sensor": "sensor.hallway_temperature",
    "humidity_sensor": None,
}


def listed(hass: HomeAssistant, state: str = "2", rooms: Any = None) -> None:
    attributes = {} if state == "unavailable" else {"rooms": rooms or [BATHROOM, HALLWAY]}
    hass.states.async_set(LIST, state, attributes)


def humidity(hass: HomeAssistant, value: str) -> None:
    hass.states.async_set(HUMIDITY, value, {"unit_of_measurement": "%"})


@pytest.fixture
async def shown(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> Shown:
    """A heated bedroom and a watched bathroom, both dry, then the package."""
    room(hass, "Schlafzimmer", "bedroom", humidity=50)
    listed(hass)
    humidity(hass, "50")
    return await load_package(hass, freezer)


async def test_a_watched_room_is_told_and_ends_as_a_heated_one(
    hass: HomeAssistant, shown: Shown, freezer: FrozenDateTimeFactory
) -> None:
    humidity(hass, "75")
    set_humidity(hass, "bedroom", 72)
    await advance(hass, freezer, 1)
    assert shown.titles == ["High humidity", "High humidity"]
    assert shown.messages == [
        "Bathroom: humidity is 75 %, time to air the room",
        "Schlafzimmer: humidity is 72 %, time to air the room",
    ]
    assert ID in shown.current
    humidity(hass, "66")
    await advance(hass, freezer, 1)
    assert ID in shown.current, "at or above 65 it stays"
    humidity(hass, "64.5")
    await advance(hass, freezer, 1)
    assert shown.messages == ["Schlafzimmer: humidity is 72 %, time to air the room"]
    assert ID in shown.removed
    humidity(hass, "70")
    await advance(hass, freezer, 1)
    assert ID not in shown.current, "70 is not above 70"


@pytest.mark.parametrize("state", ["on", "off"])
async def test_a_watched_room_the_guard_covers_gets_no_high_humidity(
    hass: HomeAssistant, shown: Shown, freezer: FrozenDateTimeFactory, state: str
) -> None:
    hass.states.async_set(SWITCH, state, {"rooms": ["bathroom"]})
    humidity(hass, "75")
    set_humidity(hass, "bedroom", 75)
    await advance(hass, freezer, 1)
    assert shown.messages == ["Schlafzimmer: humidity is 75 %, time to air the room"]


async def test_with_the_switch_unavailable_the_watched_room_is_told(
    hass: HomeAssistant, shown: Shown, freezer: FrozenDateTimeFactory
) -> None:
    hass.states.async_set(SWITCH, "unavailable", {"rooms": ["bathroom"]})
    humidity(hass, "75")
    await advance(hass, freezer, 1)
    assert shown.messages == ["Bathroom: humidity is 75 %, time to air the room"]


async def test_a_reading_that_goes_missing_keeps_the_entry_for_an_hour(
    hass: HomeAssistant, shown: Shown, freezer: FrozenDateTimeFactory
) -> None:
    humidity(hass, "75")
    await advance(hass, freezer, 1)
    humidity(hass, "unavailable")
    await advance(hass, freezer, 59)
    assert shown.messages == ["Bathroom: humidity is 75 %, time to air the room"]
    await advance(hass, freezer, 2)
    assert shown.messages == []
    assert ID in shown.removed


async def test_while_cave_heating_is_unavailable_the_entry_is_kept_for_an_hour(
    hass: HomeAssistant, shown: Shown, freezer: FrozenDateTimeFactory
) -> None:
    humidity(hass, "75")
    await advance(hass, freezer, 1)
    listed(hass, "unavailable")
    await advance(hass, freezer, 59)
    assert shown.messages == ["Bathroom: humidity is 75 %, time to air the room"]
    await advance(hass, freezer, 2)
    assert shown.messages == []


async def test_while_cave_heating_is_unavailable_a_heated_room_follows_its_own_reading(
    hass: HomeAssistant, shown: Shown, freezer: FrozenDateTimeFactory
) -> None:
    """The list unavailable while the room thermostats are live (cave_heating's start or reload)
    does not take a heated room's reading: its entry is not held as one without a reading."""
    set_humidity(hass, "bedroom", 72)
    await advance(hass, freezer, 1)
    listed(hass, "unavailable")
    await advance(hass, freezer, 1)
    set_humidity(hass, "bedroom", 60)
    await advance(hass, freezer, 1)
    assert shown.messages == [], "dry again, its entry ends at once"
    assert BEDROOM_ID in shown.removed


async def test_while_cave_heating_is_unavailable_a_heated_room_is_not_pushed_again(
    hass: HomeAssistant, shown: Shown, freezer: FrozenDateTimeFactory
) -> None:
    """A heated room still humid keeps its entry past the hour's hold without a reading, neither
    dismissed nor pushed again."""
    set_humidity(hass, "bedroom", 72)
    await advance(hass, freezer, 1)
    listed(hass, "unavailable")
    await advance(hass, freezer, 62)
    assert shown.messages == ["Schlafzimmer: humidity is 72 %, time to air the room"]
    assert BEDROOM_ID not in shown.removed


async def test_a_room_no_longer_listed_ends_at_once(
    hass: HomeAssistant, shown: Shown, freezer: FrozenDateTimeFactory
) -> None:
    humidity(hass, "75")
    await advance(hass, freezer, 1)
    listed(hass, "1", [HALLWAY])
    await advance(hass, freezer, 1)
    assert shown.messages == []
    assert ID in shown.removed
    listed(hass, "2")
    await advance(hass, freezer, 1)
    hass.states.async_remove(LIST)
    await advance(hass, freezer, 1)
    assert shown.messages == [], "no watched_rooms any more"


@pytest.mark.parametrize("value", ["nan", "inf", "-inf", "1e400"])
async def test_a_reading_that_is_not_finite_is_no_reading(
    hass: HomeAssistant,
    shown: Shown,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
    value: str,
) -> None:
    humidity(hass, value)
    set_humidity(hass, "bedroom", 72)
    await advance(hass, freezer, 1)
    assert shown.messages == ["Schlafzimmer: humidity is 72 %, time to air the room"]
    assert [record for record in caplog.records if record.levelno >= logging.ERROR] == []


async def test_without_the_list_nothing_reads_the_sensor(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    humidity(hass, "90")
    shown = await load_package(hass, freezer)
    await advance(hass, freezer, 1)
    assert shown.messages == []


@pytest.mark.parametrize(
    ("sensor", "advice"),
    [
        ("on", "airing would probably have brought damp in. Air it only while the dashboard"),
        ("off", "time to air the room"),
        ("unavailable", "time to air the room"),
    ],
)
async def test_while_airing_brings_damp_in_it_is_not_advised(
    hass: HomeAssistant, shown: Shown, freezer: FrozenDateTimeFactory, sensor: str, advice: str
) -> None:
    """Work package 87 (E16). The level (when it is told) is the same in all three."""
    listed(hass)
    hass.states.async_set("binary_sensor.cave_bathroom_airing_damp", sensor)
    humidity(hass, "75")
    await advance(hass, freezer, 1)
    assert [advice in message for message in shown.messages] == [True], shown.messages
