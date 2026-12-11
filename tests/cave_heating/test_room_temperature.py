"""``sensor.cave_<room>_temperature``: the room's temperature as a state (work package 50).

The number ``climate.cave_<room>`` shows as ``current_temperature`` (concept section 5.2): the
room sensor while it is fresh, otherwise the average of the thermostats' own readings (section
5.4). The dashboard's graph "At a glance" draws one line per room from it.
"""

from __future__ import annotations

from datetime import timedelta

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.translation import async_get_translations

from custom_components.cave_heating.const import DOMAIN
from tests.cave_heating.fakes import FakeHome, config, room

SEC = timedelta(seconds=1)
HOUR = timedelta(hours=1)
LIVING = "climate.cave_living_room"
SENSOR = "sensor.cave_living_room_temperature"


def _climate_shows(home: FakeHome) -> str:
    """The climate entity's current temperature as a sensor's state would read."""
    state = home.state(LIVING)
    if state.state == "unavailable":
        return "unavailable"
    current = state.attributes["current_temperature"]
    return "unknown" if current is None else str(current)


def _same(home: FakeHome, expected: str) -> None:
    """The sensor shows what the climate entity shows, and that is ``expected``."""
    assert _climate_shows(home) == expected
    assert home.state(SENSOR).state == expected


async def test_the_sensor_of_a_room_is_a_temperature_on_the_room_s_device(
    hass: HomeAssistant, home: FakeHome
) -> None:
    """Unique ID ``<room>_temperature``, on the room's device, °C, a measurement, to a tenth,
    named "Temperature" ("Temperatur")."""
    await home.thermostat("climate.a", current=20.0)
    await home.thermostat("climate.b", current=21.0)
    await home.start(
        config(
            room("living_room", "climate.a", name="Wohnzimmer"),
            room("bedroom", "climate.b", name="Schlafzimmer"),
        )
    )
    registry = er.async_get(hass)
    devices = dr.async_get(hass)
    for room_id, name in (("living_room", "Wohnzimmer"), ("bedroom", "Schlafzimmer")):
        entry = registry.async_get(f"sensor.cave_{room_id}_temperature")
        assert entry is not None
        assert entry.platform == DOMAIN
        assert entry.unique_id == f"{room_id}_temperature"
        assert entry.translation_key == "temperature"
        assert entry.original_name == "Temperature"
        assert entry.original_device_class == "temperature"
        assert entry.options["sensor"]["suggested_display_precision"] == 1
        climate = registry.async_get(f"climate.cave_{room_id}")
        assert climate is not None
        assert entry.device_id == climate.device_id
        device = devices.async_get(entry.device_id or "")
        assert device is not None
        assert device.name == name
        attributes = home.state(f"sensor.cave_{room_id}_temperature").attributes
        assert attributes["device_class"] == "temperature"
        assert attributes["state_class"] == "measurement"
        assert attributes["unit_of_measurement"] == "°C"
        assert attributes["friendly_name"] == f"{name} Temperature"
    assert home.state("sensor.cave_living_room_temperature").state == "20.0"
    assert home.state("sensor.cave_bedroom_temperature").state == "21.0"
    for language, expected in (("en", "Temperature"), ("de", "Temperatur")):
        translations = await async_get_translations(hass, language, "entity", [DOMAIN])
        assert translations[f"component.{DOMAIN}.entity.sensor.temperature.name"] == expected


async def test_it_follows_the_room_sensor_and_falls_back_to_the_thermostats_average(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """Fresh room sensor, stale, again, unavailable; then a thermostat gone, then both."""
    first = await home.thermostat("climate.a", target=21.0, current=22.0)
    second = await home.thermostat("climate.b", target=21.0, current=23.3)
    home.set("sensor.room", "20.5")
    await home.start(
        config(room("living_room", "climate.a", "climate.b", temperature_sensor="sensor.room"))
    )
    _same(home, "20.5")
    home.set("sensor.room", "19.8")
    await home.settle()
    _same(home, "19.8")
    await home.advance(freezer, 3 * HOUR - SEC, step=HOUR)
    _same(home, "19.8")
    await home.advance(freezer, SEC)
    _same(home, "22.6")  # stale: the average of 22.0 and 23.3, 22.65, to a tenth as shown
    home.set("sensor.room", "20.25")
    await home.settle()
    _same(home, "20.2")  # rounded as the climate entity rounds it
    home.set("sensor.room", "unavailable")
    await home.settle()
    _same(home, "22.6")
    second.report(current=24.0)
    await home.settle()
    _same(home, "23.0")
    second.set_available(False)
    await home.settle()
    _same(home, "22.0")
    first.set_available(False)
    await home.settle()
    _same(home, "unavailable")
    first.set_available(True)
    await home.settle()
    _same(home, "22.0")


async def test_unknown_while_the_room_has_no_temperature(
    hass: HomeAssistant, home: FakeHome
) -> None:
    """A thermostat that reports no reading and no room sensor: the climate entity shows none."""
    thermostat = await home.thermostat("climate.a", current=None)
    await home.start(config(room("living_room", "climate.a")))
    _same(home, "unknown")
    thermostat.report(current=18.5)
    await home.settle()
    _same(home, "18.5")


async def test_an_evaluation_that_leaves_the_number_writes_no_new_state(
    hass: HomeAssistant, home: FakeHome
) -> None:
    """The recorder keeps a row only when the temperature changes, not at every evaluation."""
    await home.thermostat("climate.a", target=21.0, current=20.0)
    await home.start(config(room("living_room", "climate.a")))
    before = home.state(SENSOR)
    await hass.services.async_call(
        "climate", "set_temperature", {"entity_id": LIVING, "temperature": 23.0}, blocking=True
    )
    await home.settle()
    assert home.state(LIVING).attributes["temperature"] == 23.0, "evaluated again"
    after = home.state(SENSOR)
    assert after.state == "20.0"
    assert after.last_updated == before.last_updated


async def test_a_room_added_by_a_reload_gets_one_and_a_removed_room_loses_it(
    hass: HomeAssistant, home: FakeHome
) -> None:
    """The sensor comes and goes with its room."""
    await home.thermostat("climate.a", current=20.0)
    await home.thermostat("climate.b", current=19.0)
    await home.start(config(room("living_room", "climate.a")))
    assert hass.states.get("sensor.cave_bedroom_temperature") is None
    await home.reload(config(room("living_room", "climate.a"), room("bedroom", "climate.b")))
    assert home.state("sensor.cave_bedroom_temperature").state == "19.0"
    await home.reload(config(room("bedroom", "climate.b")))
    assert er.async_get(hass).async_get(SENSOR) is None
    assert home.state("sensor.cave_bedroom_temperature").state == "19.0"


async def test_no_two_entities_of_the_integration_share_a_unique_id(
    hass: HomeAssistant, home: FakeHome
) -> None:
    """Every entity of a home with every option is registered, each under its own unique ID."""
    await home.thermostat("climate.a", current=20.0)
    await home.thermostat("climate.b", current=19.0)
    home.set("sensor.balkon", "5.0", unit_of_measurement="°C")
    await home.start(
        config(
            room("home", "climate.a"),
            room("outdoor_room", "climate.b"),
            outdoor_temperature="sensor.balkon",
            insights={},
        )
    )
    entries = er.async_entries_for_config_entry(
        er.async_get(hass), hass.config_entries.async_entries(DOMAIN)[0].entry_id
    )
    states = {state.entity_id for state in hass.states.async_all()}
    assert {entry.entity_id for entry in entries} <= states
    sensors = {entry.entity_id: entry.unique_id for entry in entries if entry.domain == "sensor"}
    assert sensors["sensor.cave_outdoor_temperature"] == "home_outdoor_temperature"
    assert sensors["sensor.cave_home_temperature"] == "home_temperature"
    assert sensors["sensor.cave_outdoor_room_temperature"] == "outdoor_room_temperature"
    assert home.state("sensor.cave_outdoor_temperature").state == "5.0"
