"""How "High humidity" goes beside the mould guard (concept section 5.12, M11).

While ``switch.cave_mould_protection`` is ``on`` or ``off``, the package leaves out the rooms named
in its attribute ``rooms``: the guard tells of their humidity itself, judged by the temperature of
the coldest wall. While the switch is unavailable, or does not exist, every room's "High
humidity" works as before. The switch and the room thermostats are stand-ins with the entity IDs
of concept section 5.2, as in the package's own humidity tests.
"""

from datetime import timedelta

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant

from tests.cave_heating.fakes import FakeHome, config
from tests.cave_heating.fakes import room as heating_room
from tests.packages.helpers import Shown, advance, load_package, room, set_humidity

SWITCH = "switch.cave_mould_protection"
BEDROOM_TEXT = "Schlafzimmer: humidity is 75 %, time to air the room"
BATHROOM_TEXT = "Bad: humidity is 75 %, time to air the room"


@pytest.fixture
async def shown(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> Shown:
    """Two rooms with a humidity reading below the threshold, then the package."""
    room(hass, "Schlafzimmer", "bedroom", humidity=50)
    room(hass, "Bad", "bathroom", humidity=50)
    return await load_package(hass, freezer)


def guard(hass: HomeAssistant, state: str, rooms: list[str] | None = None) -> None:
    attributes = {} if rooms is None else {"rooms": rooms}
    hass.states.async_set(SWITCH, state, attributes)


async def both_humid(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    set_humidity(hass, "bedroom", 75)
    set_humidity(hass, "bathroom", 75)
    await advance(hass, freezer, 1)


@pytest.mark.parametrize("state", ["on", "off"])
async def test_a_room_the_guard_covers_gets_no_high_humidity(
    hass: HomeAssistant, shown: Shown, freezer: FrozenDateTimeFactory, state: str
) -> None:
    guard(hass, state, ["bedroom"])
    await both_humid(hass, freezer)
    assert shown.titles == ["High humidity"]
    assert shown.messages == [BATHROOM_TEXT], "the room not named is told as before"


@pytest.mark.parametrize("state", ["unavailable", "unknown", None])
async def test_with_the_switch_unavailable_or_missing_every_room_is_told_as_before(
    hass: HomeAssistant, shown: Shown, freezer: FrozenDateTimeFactory, state: str | None
) -> None:
    if state is not None:
        guard(hass, state, ["bedroom"])
    await both_humid(hass, freezer)
    assert shown.messages == [BATHROOM_TEXT, BEDROOM_TEXT]


async def test_a_covered_rooms_entry_from_before_the_switch_appeared_is_dismissed(
    hass: HomeAssistant, shown: Shown, freezer: FrozenDateTimeFactory
) -> None:
    await both_humid(hass, freezer)
    assert shown.messages == [BATHROOM_TEXT, BEDROOM_TEXT]
    guard(hass, "off", ["bedroom"])
    await advance(hass, freezer, 1)
    assert shown.messages == [BATHROOM_TEXT]
    assert "cave_humidity_climate.cave_bedroom" in shown.removed


async def test_a_switch_that_becomes_unavailable_brings_the_room_back(
    hass: HomeAssistant, shown: Shown, freezer: FrozenDateTimeFactory
) -> None:
    guard(hass, "off", ["bedroom", "bathroom"])
    await both_humid(hass, freezer)
    assert shown.messages == []
    guard(hass, "unavailable")
    await advance(hass, freezer, 1)
    assert shown.messages == [BATHROOM_TEXT, BEDROOM_TEXT]


async def test_with_the_real_integration_the_guard_takes_the_place_of_high_humidity(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """cave_heating's own switch and guard, through the package's real script.cave_notify: a
    bedroom at 17.5 °C and 75 % is told as a mould risk after two hours, never as "High
    humidity"; a room the guard does not cover is told as before."""
    await home.thermostat("climate.schlafzimmer", target=15.0)
    await home.thermostat("climate.bad", target=21.0)
    sensors = {
        "sensor.schlafzimmer_temperature": ("17.5", "°C"),
        "sensor.schlafzimmer_humidity": ("75", "%"),
        "sensor.bad_humidity": ("75", "%"),
        "sensor.outdoor": ("2.0", "°C"),
    }

    def report() -> None:
        for entity, (value, unit) in sensors.items():
            home.set(entity, value, unit_of_measurement=unit)

    report()
    await home.start(
        config(
            heating_room(
                "bedroom",
                "climate.schlafzimmer",
                name="Schlafzimmer",
                temperature_sensor="sensor.schlafzimmer_temperature",
                humidity_sensor="sensor.schlafzimmer_humidity",
            ),
            heating_room(
                "bathroom", "climate.bad", name="Bad", humidity_sensor="sensor.bad_humidity"
            ),
            outdoor_temperature="sensor.outdoor",
            mould={},
        )
    )
    shown = await load_package(hass)
    for _ in range(13):
        report()
        await home.advance(freezer, timedelta(minutes=10))
    assert home.state(SWITCH).attributes["rooms"] == ["bedroom"]
    assert sorted(shown.current) == [
        "cave_heating_mould_bedroom",
        "cave_humidity_climate.cave_bathroom",
    ]
    assert shown.titles == ["High humidity", "Mould risk"]
