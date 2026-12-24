"""The page "Extras" (work package 102) asks Home Assistant for the heating's switches and
entities by their IDs: a home with every block has each of them."""

from __future__ import annotations

from typing import Final

from homeassistant.core import HomeAssistant

from tests.cave_heating.fakes import FakeHome, config, room
from tools import features

TRV: Final = "climate.bad_heizung"


async def test_every_entity_the_page_asks_for_exists(hass: HomeAssistant, home: FakeHome) -> None:
    home.set("sensor.bad_temperature", "20.0", device_class="temperature")
    home.set("sensor.bad_humidity", "50", device_class="humidity")
    home.set("sensor.outside_temperature", "5.0", device_class="temperature")
    home.set("sensor.outside_humidity", "70", device_class="humidity")
    home.set("person.alex", "home")
    home.set("schedule.bad", "off")
    home.set("binary_sensor.bad_window", "off", device_class="window")
    await home.thermostat(TRV, target=21.0, current=20.0)
    bathroom = room(
        "bathroom",
        TRV,
        name="Bad",
        schedule="schedule.bad",
        windows=["binary_sensor.bad_window"],
        temperature_sensor="sensor.bad_temperature",
        humidity_sensor="sensor.bad_humidity",
    )
    blocks = {row.key: {} for row in features.ROWS if row.file == "heating" and row.block}
    await home.start(
        config(
            bathroom,
            presence=["person.alex"],
            outdoor_temperature="sensor.outside_temperature",
            outdoor_humidity="sensor.outside_humidity",
            **blocks,
        )
    )

    asked = {
        entity
        for row in features.ROWS
        if row.file == "heating" and (entity := row.switch or row.runs)
    }
    assert asked, "the table asks for nothing"
    missing = {entity for entity in asked if hass.states.get(entity) is None}
    assert missing == set()
