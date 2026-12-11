"""Rooms without a thermostat in Home Assistant (``watched_rooms``, concept sections 5.1, 5.2 and
5.12, work package 51).

A watched bathroom beside a heated bedroom: the bathroom gets the home's list of watched rooms, its
mould risk sensor and the guard's notification without the protection, and nothing that heats;
the bedroom heats exactly as it would without it. At 17.5 °C and 64 % in a room and 2 °C outside,
the coldest wall is at about 86 %: high. The bedroom stays low (21 °C, 40 %).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from custom_components.cave_heating.const import DOMAIN
from tests.cave_heating.fakes import FakeHome, FakeThermostat, config, room
from tests.cave_heating.test_mould_ha import Notes

MIN = timedelta(minutes=1)
HOUR = timedelta(hours=1)
ZONE = ZoneInfo("Europe/Berlin")
START = datetime(2026, 12, 7, 6, 0, tzinfo=ZONE)
TRV = "climate.schlafzimmer_heizung"
BED_TEMPERATURE = "sensor.schlafzimmer_temperature"
BED_HUMIDITY = "sensor.schlafzimmer_humidity"
PLAN = "input_boolean.schlafzimmer_plan"
TEMPERATURE = "sensor.bathroom_temperature"
HUMIDITY = "sensor.bathroom_humidity"
OUTDOOR = "sensor.outdoor_temperature"
WATCHED = "sensor.cave_watched_rooms"
RISK = "sensor.cave_bathroom_mould_risk"
SWITCH = "switch.cave_mould_protection"
ID = "cave_heating_mould_bathroom"
TEXT = (
    "Bathroom: risk of mould for 2 hours. On the coldest spot of its outer walls the humidity is "
    "about 86 % (17.5 °C and 64 % in the room, dew point 10.6 °C, 2 °C outside). Air the room "
    "briefly with the window wide open, and warm it to at least 16 °C by other means: the heating "
    "has no thermostat in it."
)
OVER = (
    "Bathroom: the risk of mould is over. On the coldest spot of its outer walls the humidity is "
    "about 61 % now."
)


@pytest.fixture(autouse=True)
async def berlin(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(START)


@pytest.fixture
def notes(hass: HomeAssistant) -> Notes:
    return Notes(hass)


def bathroom(**fields: Any) -> dict[str, Any]:
    return {
        "id": "bathroom",
        "name": "Bathroom",
        "temperature_sensor": TEMPERATURE,
        "humidity_sensor": HUMIDITY,
    } | fields


def bedroom() -> dict[str, Any]:
    return room(
        "bedroom",
        TRV,
        name="Schlafzimmer",
        temperature_sensor=BED_TEMPERATURE,
        humidity_sensor=BED_HUMIDITY,
        schedule=PLAN,
        comfort_temperature=21.0,
        eco_temperature=15.0,
    )


def heating(*watched: dict[str, Any], **fields: Any) -> dict[str, Any]:
    """The bedroom, the outdoor temperature, the guard (unless ``mould=None``) and the rooms."""
    fields.setdefault("mould", {})
    if fields["mould"] is None:
        del fields["mould"]
    return config(
        bedroom(),
        outdoor_temperature=OUTDOOR,
        timing={"debounce": 0},
        **({"watched_rooms": list(watched)} if watched else {}),
        **fields,
    )


def readings(home: FakeHome, humidity: str | None = "64") -> None:
    """Every sensor reports; ``humidity=None`` leaves the bathroom's humidity sensor silent."""
    home.set(OUTDOOR, "2.0", unit_of_measurement="°C")
    home.set(BED_TEMPERATURE, "21.0", unit_of_measurement="°C")
    home.set(BED_HUMIDITY, "40", unit_of_measurement="%")
    home.set(TEMPERATURE, "17.5", unit_of_measurement="°C")
    if humidity is not None:
        home.set(HUMIDITY, humidity, unit_of_measurement="%")


async def keep(
    home: FakeHome, freezer: FrozenDateTimeFactory, duration: timedelta, **values: Any
) -> None:
    end = home.now() + duration
    while home.now() < end:
        readings(home, **values)
        await home.advance(freezer, min(10 * MIN, end - home.now()))


async def started(home: FakeHome, cfg: dict[str, Any]) -> FakeThermostat:
    """The bedroom at eco (15 °C) with its readings."""
    home.set(PLAN, "off")
    readings(home)
    trv = await home.thermostat(TRV, target=15.0, current=20.0)
    await home.start(cfg)
    trv.commands.clear()
    return trv


async def switch(hass: HomeAssistant, on: bool) -> None:
    service = "turn_on" if on else "turn_off"
    await hass.services.async_call("switch", service, {"entity_id": SWITCH}, blocking=True)
    await hass.async_block_till_done()


def device(hass: HomeAssistant, identifier: str) -> dr.DeviceEntry | None:
    """The integration's device with the identifier, if there is one."""
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    for item in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id):
        if (DOMAIN, identifier) in item.identifiers:
            return item
    return None


def device_entities(hass: HomeAssistant, identifier: str) -> list[str]:
    found = device(hass, identifier)
    if found is None:
        return []
    return sorted(
        entry.entity_id for entry in er.async_entries_for_device(er.async_get(hass), found.id)
    )


async def test_a_home_without_the_key_has_nothing_new(hass: HomeAssistant, home: FakeHome) -> None:
    await started(home, heating())
    assert hass.states.get(WATCHED) is None
    assert er.async_get(hass).async_get_entity_id("sensor", DOMAIN, "home_watched_rooms") is None
    assert home.runtime().watched == {}
    assert home.state(SWITCH).attributes["rooms"] == ["bedroom"]


async def test_the_list_of_watched_rooms(hass: HomeAssistant, home: FakeHome) -> None:
    hallway = {"id": "hallway", "name": "Hallway", "temperature_sensor": "sensor.hall"}
    await started(home, heating(bathroom(), hallway, mould=None))
    state = home.state(WATCHED)
    assert state.state == "2"
    assert state.attributes["rooms"] == [
        {
            "id": "bathroom",
            "name": "Bathroom",
            "temperature_sensor": TEMPERATURE,
            "humidity_sensor": HUMIDITY,
        },
        {
            "id": "hallway",
            "name": "Hallway",
            "temperature_sensor": "sensor.hall",
            "humidity_sensor": None,
        },
    ]
    sensor = hass.data["entity_components"]["sensor"].get_entity(WATCHED)
    assert "rooms" in sensor._unrecorded_attributes, "the list is not recorded"
    assert er.async_get(hass).async_get_entity_id("sensor", DOMAIN, "home_watched_rooms") == WATCHED
    assert hass.states.get(RISK) is None, "no guard, no mould risk"
    assert TEMPERATURE not in home.runtime()._sensor_entities, "without the guard nothing reads it"
    assert device_entities(hass, "watched_bathroom") == []


async def test_a_watched_room_gets_its_risk_and_nothing_that_heats(
    hass: HomeAssistant, home: FakeHome
) -> None:
    await started(home, heating(bathroom()))
    risk = home.state(RISK)
    assert risk.state == "high"
    assert risk.attributes["surface_humidity"] == 86.3
    assert risk.attributes["protection"] is False
    assert home.state(SWITCH).attributes["rooms"] == ["bedroom", "bathroom"]
    assert device_entities(hass, "watched_bathroom") == [RISK], "its device has the risk only"
    found = device(hass, "watched_bathroom")
    assert found is not None
    assert found.model == "Room without a thermostat"
    area = ar.async_get(hass).async_get_area(found.area_id or "")
    assert area is not None
    assert area.name == "Bathroom"
    for entity_id in hass.states.async_entity_ids():
        assert not entity_id.startswith(("climate.cave_bathroom", "number.cave_bathroom")), (
            entity_id
        )
    assert "bathroom" not in home.runtime().rooms
    assert {TEMPERATURE, HUMIDITY} <= home.runtime()._sensor_entities, "judged by its reports (M2)"


async def test_the_notification_without_the_protection_and_its_end(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    trv = await started(home, heating(bathroom()))
    await switch(hass, True)
    await keep(home, freezer, 119 * MIN)
    assert notes.calls == []
    await keep(home, freezer, 2 * MIN)
    assert notes.sent() == [
        {
            "title": "Mould risk",
            "message": TEXT,
            "notification_id": ID,
            "actions": [{"action": "URI", "title": "Open dashboard", "uri": "/cave-heating/rooms"}],
        },
    ]
    assert home.state(RISK).attributes["protection"] is False, "the switch is on: still none"
    await keep(home, freezer, HOUR)
    await keep(home, freezer, 10 * MIN, humidity="45")
    assert notes.pushed() == [TEXT, OVER]
    assert trv.commands == [], "the bedroom is low: nothing was sent to any thermostat"
    assert home.state("sensor.cave_bedroom_reason").state == "eco"


async def test_a_stale_sensor_makes_the_risk_unavailable(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    await started(home, heating(bathroom()))
    await keep(home, freezer, 3 * HOUR + 10 * MIN, humidity=None)
    assert home.state(RISK).state == "unavailable"


async def test_a_reload_that_removes_the_room(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home, heating(bathroom()))
    await keep(home, freezer, 2 * HOUR + MIN)
    await home.reload(heating())
    assert notes.dismissed() == [ID]
    registry = er.async_get(hass)
    assert registry.async_get_entity_id("sensor", DOMAIN, "bathroom_mould_risk") is None
    assert registry.async_get_entity_id("sensor", DOMAIN, "home_watched_rooms") is None
    assert device(hass, "watched_bathroom") is None
    assert home.state(SWITCH).attributes["rooms"] == ["bedroom"]


async def test_a_reload_that_adds_the_room_and_one_that_leaves_it_out_of_the_guard(
    hass: HomeAssistant, home: FakeHome
) -> None:
    await started(home, heating())
    await home.reload(heating(bathroom()))
    assert home.state(RISK).state == "high"
    assert home.state(WATCHED).state == "1"
    await home.reload(heating(bathroom(mould=False)))
    assert er.async_get(hass).async_get_entity_id("sensor", DOMAIN, "bathroom_mould_risk") is None
    assert home.state(WATCHED).state == "1", "still watched"
    assert home.state(SWITCH).attributes["rooms"] == ["bedroom"]
    assert device(hass, "watched_bathroom") is None, "no risk, no device"
    assert TEMPERATURE not in home.runtime()._sensor_entities, "nothing reads a room left out"
    assert HUMIDITY not in home.runtime()._roles
    await home.reload(heating(bathroom()))
    assert device_entities(hass, "watched_bathroom") == [RISK]
    await home.reload(heating(bathroom(), mould=None))
    assert device(hass, "watched_bathroom") is None, "no guard, no device"
    assert home.state(WATCHED).state == "1"


@pytest.mark.parametrize("silent", [TEMPERATURE, HUMIDITY])
async def test_a_watched_sensor_that_alone_falls_silent(
    home: FakeHome, freezer: FrozenDateTimeFactory, silent: str
) -> None:
    """Nothing else is due when it turns stale: the room's own deadline makes it unavailable."""
    await started(home, heating(bathroom()))
    await home.advance(freezer, 30 * MIN)
    for entity_id, value in [
        (OUTDOOR, "2.0"),
        (BED_TEMPERATURE, "21.0"),
        (BED_HUMIDITY, "40"),
        (TEMPERATURE, "17.5"),
        (HUMIDITY, "64"),
    ]:
        if entity_id != silent:
            unit = "%" if entity_id.endswith("humidity") else "°C"
            home.set(entity_id, value, unit_of_measurement=unit)
    await home.advance(freezer, 2 * HOUR + 29 * MIN)
    assert home.state(RISK).state == "high"
    await home.advance(freezer, 2 * MIN)
    assert home.state(RISK).state == "unavailable"
    assert home.state("sensor.cave_bedroom_mould_risk").state == "low", "the bedroom is fresh"


async def test_a_watched_rooms_temperature_is_its_sensors(
    hass: HomeAssistant, home: FakeHome
) -> None:
    await started(home, heating(bathroom()))
    home.set(TEMPERATURE, "21.0", unit_of_measurement="°C")
    await hass.async_block_till_done()
    risk = home.state(RISK)
    assert risk.attributes["temperature"] == 21.0
    assert risk.attributes["dew_point"] == 13.9, "64 % at 21 °C"


async def test_a_change_of_a_watched_sensor_is_evaluated_at_once(
    hass: HomeAssistant, home: FakeHome
) -> None:
    await started(home, heating(bathroom()))
    assert home.state(RISK).state == "high"
    home.set(HUMIDITY, "45", unit_of_measurement="%")
    await hass.async_block_till_done()
    assert home.state(RISK).state == "low"


async def test_a_reload_keeps_the_watched_room_unheated(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home, heating(bathroom()))
    await switch(hass, True)
    await home.reload(heating(bathroom()))
    await keep(home, freezer, 121 * MIN)
    assert notes.pushed() == [TEXT]
    assert notes.sent()[0]["actions"][0]["uri"] == "/cave-heating/rooms"
    assert home.state(RISK).attributes["protection"] is False


async def test_a_room_moved_between_the_lists_keeps_its_risk(
    hass: HomeAssistant, home: FakeHome
) -> None:
    await started(home, heating(bathroom()))
    await home.thermostat("climate.bathroom", target=15.0, current=17.5)
    watched_risk = hass.data["entity_components"]["sensor"].get_entity(RISK)
    heated = room(
        "bathroom",
        "climate.bathroom",
        name="Bathroom",
        temperature_sensor=TEMPERATURE,
        humidity_sensor=HUMIDITY,
    )
    moved = config(bedroom(), heated, outdoor_temperature=OUTDOOR, timing={"debounce": 0}, mould={})
    await home.reload(moved)
    assert watched_risk is not None
    assert not watched_risk.available, "the watched room's entity is not the heated room's"
    assert home.state(RISK).state == "high"
    assert device(hass, "watched_bathroom") is None
    assert RISK in device_entities(hass, "room_bathroom")
    assert hass.states.get(WATCHED) is None
    await home.reload(heating(bathroom()))
    assert home.state(RISK).state == "high"
    assert device(hass, "room_bathroom") is None
    assert device_entities(hass, "watched_bathroom") == [RISK]
