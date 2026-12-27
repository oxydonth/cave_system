"""A home without the block ``guest_mode`` (work package 103): its state file and its entities are
what they were before guest mode existed, also with a guest switch as a room's schedule. The
expected values below were taken from the release before this work package.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from custom_components.cave_heating.const import DOMAIN, STORAGE_KEY
from tests.cave_heating.fakes import FakeHome, config, room

LIVING, GUEST_ROOM = "climate.living_room_trv", "climate.guest_room_trv"
PHONE, GUEST = "device_tracker.phone_a", "input_boolean.guest_mode"
MIN = timedelta(minutes=1)


async def test_the_state_file_and_the_entities_are_as_before(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(datetime(2030, 1, 8, 12, 0, tzinfo=ZoneInfo("Europe/Berlin")))
    home.set(PHONE, "home")
    home.set(GUEST, "off")
    await home.thermostat(LIVING, target=21.0, current=20.0)
    await home.thermostat(GUEST_ROOM, target=21.0, current=20.0)
    await home.start(
        config(
            room("living_room", LIVING),
            room("guest_room", GUEST_ROOM, schedule=GUEST, follows_away=False),
            presence=[PHONE],
            holiday={},
            timing={"debounce": 0},
        )
    )
    home.set(PHONE, "not_home")
    await home.settle()
    await home.advance(freezer, 45 * MIN)
    home.set(GUEST, "on")
    await home.settle()
    await home.advance(freezer, 5 * MIN)
    (entry,) = hass.config_entries.async_entries(DOMAIN)
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    entities = sorted(
        item.entity_id for item in er.async_get(hass).entities.values() if item.platform == DOMAIN
    )
    assert entities == ENTITIES
    assert hass_storage[STORAGE_KEY]["data"] == STORED


ENTITIES: list[str] = [
    "binary_sensor.cave_guest_room_problem",
    "binary_sensor.cave_guest_room_window_open",
    "binary_sensor.cave_home_occupied",
    "binary_sensor.cave_living_room_problem",
    "binary_sensor.cave_living_room_window_open",
    "button.cave_end_holiday",
    "button.cave_guest_room_resume_schedule",
    "button.cave_living_room_resume_schedule",
    "climate.cave_guest_room",
    "climate.cave_living_room",
    "datetime.cave_holiday_end",
    "datetime.cave_holiday_start",
    "number.cave_away_temperature",
    "number.cave_guest_room_comfort_temperature",
    "number.cave_guest_room_eco_temperature",
    "number.cave_holiday_temperature",
    "number.cave_holiday_warmup_lead",
    "number.cave_living_room_comfort_temperature",
    "number.cave_living_room_eco_temperature",
    "select.cave_home_mode",
    "sensor.cave_guest_room_link_losses",
    "sensor.cave_guest_room_reason",
    "sensor.cave_guest_room_temperature",
    "sensor.cave_holiday",
    "sensor.cave_living_room_link_losses",
    "sensor.cave_living_room_reason",
    "sensor.cave_living_room_temperature",
    "switch.cave_holiday",
    "switch.cave_holiday_warmup",
    "switch.cave_on_our_way",  # work package 109: with presence, whether pressed or not
]
STORED: dict[str, Any] = {
    "holiday": {
        "armed": False,
        "begun": [],
        "calendar": None,
        "done": [],
        "end": None,
        "entered": [],  # added since: holidays whose beginning is dealt with
        "spans": [],
        "start": None,
        "temperature": 8.0,
        "title": None,
        "told": [],
        "warmup": True,
        "warmup_lead": 25200.0,
    },
    "home": {
        "away_temperature": 16.0,
        "held": False,
        "held_season": None,
        "mode": "auto",
        "nobody_home_since": "2030-01-08T11:00:00+00:00",
        "presence": {"device_tracker.phone_a": "not_home"},
        "set_by": "hand",
    },
    "rooms": {
        room_id: {
            "comfort_temperature": 21.0,
            "eco_temperature": 17.5,
            "hand": None,
            "mode": "heat",
            "window_paused": False,
        }
        for room_id in ("guest_room", "living_room")
    },
    "summer": {
        "cold": 0,
        "days": [],
        "last_known": None,
        "missing": 0,
        "season": "unknown",
        "since": None,
        "warm": 0,
        "weather_missing": False,
    },
    "thermostat_ranges": {
        trv: {"max": 30.0, "min": 5.0, "step": 0.5} for trv in (LIVING, GUEST_ROOM)
    },
}
