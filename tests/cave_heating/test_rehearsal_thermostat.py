"""The server rehearsal's stand-in thermostat (tests/server/offline-thermostat.json, its part
"unplugged"): what the part expects of it, here, where it can run without the machine."""

import json
from datetime import timedelta
from pathlib import Path

import yaml
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import async_fire_mqtt_message
from pytest_homeassistant.typing import MqttMockHAClient

from tests.cave_heating.fakes import FakeHome

ROOT = Path(__file__).resolve().parents[2]


async def test_a_room_s_target_reaches_the_rehearsal_s_thermostat(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, mqtt_mock: MqttMockHAClient
) -> None:
    discovery = (ROOT / "tests/server/offline-thermostat.json").read_text(encoding="utf-8")
    applied = ROOT / "tests/tools/golden/one_room/heating.yaml"
    async_fire_mqtt_message(hass, "homeassistant/climate/office_thermostat/config", discovery)
    async_fire_mqtt_message(hass, "zigbee2mqtt/office_thermostat/current", "19.0")
    await home.settle()
    await home.start(yaml.safe_load(applied.read_text(encoding="utf-8")))
    await home.settle()
    assert hass.states.get("climate.cave_office").state == "heat"
    assert hass.states.get("climate.cave_office").attributes["temperature"] != 22.5

    await hass.services.async_call(
        "climate",
        "set_temperature",
        {"entity_id": "climate.cave_office", "temperature": 22.5},
        blocking=True,
    )
    await home.advance(freezer, timedelta(minutes=2))

    topic = json.loads(discovery)["temperature_command_topic"]
    sent = [call.args for call in mqtt_mock.async_publish.call_args_list if call.args[0] == topic]
    assert sent[-1][1] in (22.5, "22.5")
    assert sent[-1][3] is True  # retained, as the part reads it back
    assert hass.states.get("climate.office_thermostat").attributes["temperature"] == 22.5
    assert hass.states.get("climate.cave_office").attributes["temperature"] == 22.5

    await hass.services.async_call(
        "cave_heating", "resume_schedule", {"entity_id": "climate.cave_office"}, blocking=True
    )
    await home.settle()
    assert hass.states.get("climate.cave_office").attributes["temperature"] != 22.5

    # The part ends by emptying the discovery: the room is as before, without a thermostat.
    async_fire_mqtt_message(hass, "homeassistant/climate/office_thermostat/config", "")
    await home.settle()
    assert hass.states.get("climate.cave_office").state == "unavailable"
