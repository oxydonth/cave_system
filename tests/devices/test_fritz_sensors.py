"""The rows of the FRITZ!Smart Control 440 and 350 alone (work package 19), through Home
Assistant's real FRITZ!SmartHome integration and the fake FRITZ!Box, with a FRITZ!Smart Thermo
302 as the room's thermostat. The rows they share with the Zigbee sensor and contact are in
``test_sensors.py``.

The integration polls the box every 30 seconds; a change reaches Home Assistant with the next
poll. What a real box shows, and what is assumed, is in ``sim/cave_sim/fritz/box.py``.
"""

from __future__ import annotations

import pytest
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from tests.devices.capabilities import devices
from tests.devices.rig import (
    CONTACT_ID,
    FRITZ_302,
    FRITZ_CONTACT,
    HOUR,
    HUMIDITY,
    ROOM,
    ROOM_CLIMATE,
    SEC,
    SENSOR_ID,
    TEMPERATURE,
    Rig,
)

POLL = 30 * SEC  # the FRITZ!SmartHome integration's interval


def _entities_of(rig: Rig, device_id: str) -> dict[str, er.RegistryEntry]:
    """The entities of a device of the simulated home, found by its AIN as Home Assistant's
    integration identifies it."""
    ain = rig.sim.home.device_state(device_id)["ain"]
    found = dr.async_get(rig.hass).async_get_devices(identifiers={("fritzbox", ain)})
    assert len(found) == 1, f"one device for {ain}"
    device = found[0]
    entries = er.async_entries_for_device(
        er.async_get(rig.hass), device.id, include_disabled_entities=True
    )
    return {entry.entity_id: entry for entry in entries}


@pytest.mark.parametrize("device", devices("fritz_sensor_entities"))
async def test_fritz_sensor_entities(rig: Rig, device: str) -> None:
    """The entities heating.yaml and the notifications name, with the IDs pairing.md lists.

    A 440 named "Wohnzimmer" gives ``sensor.wohnzimmer_temperature``, ``_humidity`` and
    ``_battery`` (and a battery-low sensor, disabled by default); its buttons give nothing. A 350
    named "Wohnzimmer Fenster" is one device in Home Assistant with its battery and, from its
    unit ``<AIN>-1``, ``binary_sensor.wohnzimmer_fenster_alarm`` of class window, on while the
    window is open.
    """
    await rig.start(FRITZ_302, fritz_sensors=True, heating=False)
    registry = dr.async_get(rig.hass)
    if device == "FRITZ-440":
        entities = _entities_of(rig, SENSOR_ID)
        assert set(entities) == {
            TEMPERATURE,
            HUMIDITY,
            f"sensor.{SENSOR_ID}_battery",
            f"binary_sensor.{SENSOR_ID}_battery",
        }
        assert entities[f"binary_sensor.{SENSOR_ID}_battery"].disabled_by is not None
        temperature, humidity = rig.state(TEMPERATURE), rig.state(HUMIDITY)
        assert temperature.attributes["device_class"] == "temperature"
        assert temperature.attributes["unit_of_measurement"] == "°C"
        assert float(temperature.state) == 19.0
        assert humidity.attributes["device_class"] == "humidity"
        assert float(humidity.state) == 50.0
        assert rig.state(f"sensor.{SENSOR_ID}_battery").state == "100"
        model = "FRITZ!Smart Control 440"
    else:
        entities = _entities_of(rig, CONTACT_ID)
        assert set(entities) == {
            FRITZ_CONTACT,
            f"sensor.{CONTACT_ID}_battery",
            f"binary_sensor.{CONTACT_ID}_battery",
        }
        unit_ain = rig.sim.home.device_state(CONTACT_ID)["unit_ain"]
        assert entities[FRITZ_CONTACT].unique_id == f"{unit_ain}_alarm", "from the unit"
        contact = rig.state(FRITZ_CONTACT)
        assert contact.attributes["device_class"] == "window"
        assert contact.state == "off"
        rig.sim.home.set_window(CONTACT_ID, True)
        await rig.advance(POLL + 1 * SEC)
        assert rig.state(FRITZ_CONTACT).state == "on", "on while open"
        model = "FRITZ!Smart Control 350"
    shown = [entry for entry in registry.devices if entry.model == model]
    assert len(shown) == 1, "one device in Home Assistant"
    assert shown[0].manufacturer == "AVM"


@pytest.mark.parametrize("device", devices("sensor_not_present_and_back"))
async def test_sensor_not_present_and_back(rig: Rig, device: str) -> None:
    """Concept 5.4: a FRITZ! sensor is not judged by age, since every poll of the box is a
    report; a 440 out of reach is reported not present by the box, which Home Assistant shows as
    unavailable at its next poll. The room then shows its thermostat's own reading (1.5 K high
    here, as in a cove); when the 440 is back, the room shows the 440 again."""
    await rig.start(
        FRITZ_302, contact=False, fritz_sensors=True, fritz_thermostat={"sensor_bias": 1.5}
    )
    assert rig.room_runtime().sensor_fresh
    assert rig.state(ROOM_CLIMATE).attributes["current_temperature"] == 19.0

    rig.sim.home.set_online(SENSOR_ID, False)
    await rig.advance(POLL + 1 * SEC)
    assert rig.state(TEMPERATURE).state == "unavailable"
    assert not rig.room_runtime().sensor_fresh
    own = rig.state(FRITZ_302.climate).attributes["current_temperature"]
    assert own >= 20.0, "the thermostat reads high"
    assert rig.state(ROOM_CLIMATE).attributes["current_temperature"] == round(own, 1)

    rig.sim.home.set_room_temperature(ROOM, 20.0)
    rig.sim.home.set_online(SENSOR_ID, True)
    await rig.advance(POLL + 1 * SEC)
    assert rig.room_runtime().sensor_fresh
    shown = rig.state(ROOM_CLIMATE).attributes["current_temperature"]
    assert shown == float(rig.state(TEMPERATURE).state)
    assert abs(shown - 20.0) < 0.2, "the 440's reading, not the thermostat's"


@pytest.mark.parametrize("device", devices("box_regulates_on_the_440"))
async def test_box_regulates_on_the_440(rig: Rig, device: str) -> None:
    """Knowledge base article 3422: with the 440 chosen in the box as the thermostat's external
    sensor ("Automatische Offset-Anpassung mittels externem Temperatursensor"), the box adjusts
    the thermostat's offset so that it regulates on the 440's reading.

    The thermostat reads 1.5 K high (a cove). Without the offset it closes early and the room
    stays clearly below its comfort temperature of 21 °C; with it the room comes within the
    thermostat's proportional band of 21 °C. The offset changes neither the target nor the mode,
    so cave_heating sends nothing and takes nothing for a change by hand (concept 5.5): the
    room's reason stays comfort.
    """
    await rig.start(
        FRITZ_302, contact=False, fritz_sensors=True, fritz_thermostat={"sensor_bias": 1.5}
    )
    await rig.advance(8 * HOUR)
    assert rig.room() == (21.0, "comfort", "comfort")
    without = rig.state(ROOM_CLIMATE).attributes["current_temperature"]
    assert without < 18.5, f"the room stays clearly below its target, {without} °C"
    assert rig.sim.home.device_state(FRITZ_302.device_id)["state"]["offset"] == 0.0

    rig.mark()
    box = rig.sim.home.fritzbox
    thermostat_ain = rig.sim.home.device_state(FRITZ_302.device_id)["ain"]
    sensor_ain = rig.sim.home.device_state(SENSOR_ID)["ain"]
    box.use_external_sensor(box.thermostats[thermostat_ain], box.room_sensors[sensor_ain])
    await rig.advance(8 * HOUR)
    with_offset = rig.state(ROOM_CLIMATE).attributes["current_temperature"]
    assert with_offset >= 20.0, f"within the proportional band of 21 °C, {with_offset} °C"
    # At least the cove's 1.5 K; more while the valve is open and the radiator warms the
    # thermostat (sim/README.md, the room model).
    assert rig.sim.home.device_state(FRITZ_302.device_id)["state"]["offset"] <= -1.5
    own = rig.state(FRITZ_302.climate).attributes["current_temperature"]
    assert abs(own - with_offset) <= 0.5, "the thermostat now reads what the 440 reads"
    assert rig.commands(FRITZ_302) == [], "nothing sent"
    assert rig.room() == (21.0, "comfort", "comfort"), "not taken for a change by hand"
