"""The room sensor (SNZB-02P) and the window contact (SNZB-04P) through Home Assistant's MQTT
integration, with cave_heating on top. A TRVZB is the room's thermostat throughout.

Where a row also applies to the FRITZ!Smart Control 440 or 350 (work package 19), its test runs
them through Home Assistant's FRITZ!SmartHome integration and the fake FRITZ!Box, with a
FRITZ!Smart Thermo 302 as the room's thermostat; the rows of the FRITZ! devices alone are in
``test_fritz_sensors.py``. The integration polls the box every 30 seconds, so a change reaches
Home Assistant within 30 seconds, not at once.
"""

from __future__ import annotations

from datetime import timedelta

import pytest
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from cave_sim.testing import HOME_ASSISTANT_CLIENT
from cave_sim.zigbee.discovery import project_device_options
from tests.devices.capabilities import devices
from tests.devices.rig import (
    CONTACT,
    CONTACT_ID,
    FRITZ_302,
    FRITZ_CONTACT,
    HOUR,
    HUMIDITY,
    MIN,
    OFF,
    ROOM,
    ROOM_CLIMATE,
    SEC,
    SENSOR_ID,
    SENSOR_NAME,
    TEMPERATURE,
    TRVZB,
    WINDOW_OPEN,
    Rig,
    ThermostatModel,
    heat,
)

pytestmark = pytest.mark.usefixtures("hass")

EXTERNAL = "external_temperature_input"
LAST_SEEN = f"sensor.{SENSOR_ID}_last_seen"
POLL = 30 * SEC  # the FRITZ!SmartHome integration's interval


def _fritz(device: str) -> bool:
    return device.startswith("FRITZ-")


def _contact_entity(device: str) -> str:
    return FRITZ_CONTACT if _fritz(device) else CONTACT


def _thermostat(device: str) -> ThermostatModel:
    """The room's thermostat: a FRITZ! one beside FRITZ! sensors, else the TRVZB."""
    return FRITZ_302 if _fritz(device) else TRVZB


@pytest.mark.parametrize("device", devices("room_temperature_and_humidity"))
async def test_room_temperature_and_humidity(rig: Rig, device: str) -> None:
    """Concept 5.4 and 6: the room thermostat shows the room sensor's temperature and humidity,
    not the thermostats' own readings, and follows their changes. A FRITZ!Smart Control 440's
    change arrives with the next poll of the box, within 30 seconds; the FRITZ! thermostat beside
    it reads 1.5 K high, as in a cove, and the room does not show that."""
    fritz = _fritz(device)
    await rig.start(
        _thermostat(device),
        contact=False,
        fritz_sensors=fritz,
        fritz_thermostat={"sensor_bias": 1.5},
    )
    attributes = rig.state(ROOM_CLIMATE).attributes
    assert attributes["current_temperature"] == float(rig.state(TEMPERATURE).state) == 19.0
    assert attributes["current_humidity"] == float(rig.state(HUMIDITY).state) == 50.0
    rig.sim.home.set_room_temperature(ROOM, 20.5)
    rig.sim.home.set_room_humidity(ROOM, 65)
    await rig.advance(POLL + 1 * SEC if fritz else 15 * SEC)
    attributes = rig.state(ROOM_CLIMATE).attributes
    assert attributes["current_temperature"] == 20.5
    assert attributes["current_humidity"] == 65.0
    if fritz:
        own = rig.state(FRITZ_302.climate).attributes["current_temperature"]
        assert own >= 22.0, "the thermostat's own reading is not what the room shows"


@pytest.mark.parametrize("device", devices("sensor_going_stale"))
async def test_sensor_going_stale(rig: Rig, device: str) -> None:
    """Concept 5.4: a room sensor whose device has not reported (temperature, humidity or
    battery) for sensor_stale (3 h) counts as unavailable. The room then shows the average of its
    thermostats' readings and the temperature feed stops; when the sensor reports again, the
    feed writes at once.

    The SNZB-02P falls silent (a dead battery): Zigbee2MQTT keeps it available for 25 hours and
    Home Assistant keeps showing its last value, so only the staleness rule notices.
    """
    await rig.start(TRVZB, contact=False)
    sensor_entities = (TEMPERATURE, HUMIDITY, f"sensor.{SENSOR_ID}_battery")
    rig.sim.home.set_silent(SENSOR_ID, True)
    await rig.advance(1 * SEC)
    last = max(rig.state(entity).last_reported for entity in sensor_entities)
    stale_at = last.timestamp() + 3 * HOUR
    await rig.advance(stale_at - rig.now().timestamp() - 1 * MIN)
    assert rig.state(TEMPERATURE).state != "unavailable"
    assert rig.state(ROOM_CLIMATE).attributes["current_temperature"] == float(
        rig.state(TEMPERATURE).state
    ), "still fresh"
    await rig.advance(2 * MIN)
    thermostat = rig.state(TRVZB.climate).attributes["current_temperature"]
    assert rig.state(ROOM_CLIMATE).attributes["current_temperature"] == round(thermostat, 1)
    rig.mark()
    await rig.advance(1 * HOUR)
    assert rig.writes(TRVZB.name, EXTERNAL) == [], "the feed stopped"

    rig.sim.home.set_room_temperature(ROOM, 22.0)
    rig.sim.home.set_silent(SENSOR_ID, False)
    await rig.advance(3 * SEC)
    assert rig.writes(TRVZB.name, EXTERNAL) == [22.0], "written at once when the feed resumes"
    assert rig.state(ROOM_CLIMATE).attributes["current_temperature"] == 22.0


@pytest.mark.parametrize(("device", "case"), devices("sensor_stays_fresh_while_it_reports"))
async def test_sensor_stays_fresh_while_it_reports(rig: Rig, device: str, case: str) -> None:
    """Concept 5.4: the room sensor counts as stale only when neither it nor any other entity of
    the same device has reported for sensor_stale (3 h), because Home Assistant does not record a
    repeated identical value as a new report. In a steady room (19 °C inside and out, comfort
    19 °C) the temperature never changes for 4.5 hours; the sensor stays fresh, so the room keeps
    showing its reading and the feed keeps writing it every 25 minutes past the three hours.

    ``humidity-changing``: the humidity changes every half hour, so the device's humidity entity
    reports. ``everything-steady``: nothing changes for twelve hours, so Home Assistant records
    no report of the temperature, humidity or battery entity; the SNZB-02P still sends its values
    every hour (its maximum reporting interval). Its ``last_seen`` sensor, which this project's
    Zigbee2MQTT enables (``device_options`` in compose.yaml), changes with every message, and the
    room stays on the sensor (issue #21, F4).

    FRITZ-440 ``everything-steady``: Home Assistant's FRITZ!SmartHome integration writes every
    entity at each poll of the box, every 30 seconds, and a write of the same value is recorded
    as a report; so the 440's temperature is reported every 30 seconds without any change, and
    the room stays on it. A FRITZ! thermostat has no feed of the room's temperature.
    """
    fritz = _fritz(device)

    async def steady(rig: Rig) -> None:
        rig.sim.home.set_outdoor_temperature(19.0)

    await rig.start(
        _thermostat(device),
        contact=False,
        fritz_sensors=fritz,
        room={"comfort_temperature": 19.0},
        before_heating=steady,
    )
    reported = rig.state(TEMPERATURE).last_reported
    start = len(rig.sim.broker.log)
    humidity = 50
    for half_hour in range(1, 25):
        if case == "humidity-changing":
            humidity = 52 if humidity == 50 else 50
            rig.sim.home.set_room_humidity(ROOM, humidity)
        await rig.advance(30 * MIN)
        if half_hour == 6:
            rig.mark()  # three hours in: what follows is past sensor_stale
        assert rig.room_runtime().sensor_fresh, f"fresh after {half_hour / 2} h"
        assert rig.state(ROOM_CLIMATE).attributes["current_temperature"] == 19.0
    assert float(rig.state(TEMPERATURE).state) == 19.0, "the temperature never changed"
    if fritz:
        age = rig.now() - rig.state(TEMPERATURE).last_reported
        assert age <= timedelta(seconds=30), f"reported at the last poll, {age} ago"
        assert rig.state(TEMPERATURE).last_changed <= reported
        return
    sent = [
        message
        for message in rig.sim.broker.log[start:]
        if message.topic == f"zigbee2mqtt/{SENSOR_NAME}"
    ]
    assert len(sent) >= 12, "the sensor sent its values at least every hour"
    if case == "everything-steady":
        assert rig.state(TEMPERATURE).last_reported == reported, "no report was recorded"
        assert rig.state(HUMIDITY).last_reported <= reported
    writes = rig.writes(TRVZB.name, EXTERNAL)
    assert len(writes) >= 20, f"the feed goes on past sensor_stale, got {writes}"
    assert set(writes) == {19.0}


@pytest.mark.parametrize("device", devices("sensor_last_seen_enabled_after_an_upgrade"))
async def test_sensor_last_seen_enabled_after_an_upgrade(rig: Rig, device: str) -> None:
    """Issue #21: a home paired before this project's Zigbee2MQTT enabled ``last_seen``.

    Home Assistant registered every device's ``last_seen`` sensor disabled, and keeps it so
    when Zigbee2MQTT, started again with the new ``device_options``, rediscovers it as enabled
    by default: ``enabled_by_default`` counts only at registration. cave_heating enables the
    room sensor's at its start; Home Assistant reloads the MQTT integration 30 s later, which
    makes every MQTT entity unavailable for a moment and then unknown until Zigbee2MQTT
    publishes the states again, 30 s after Home Assistant's birth message. A window pause in
    effect holds through it, nothing is sent to the thermostat but what the rules ask for, and
    nothing reaches Zigbee2MQTT but those commands. Afterwards the steady room stays on its
    sensor for twelve hours.
    """
    registry = er.async_get(rig.hass)

    async def before_upgrade(rig: Rig) -> None:
        assert registry.async_get(LAST_SEEN).disabled_by is er.RegistryEntryDisabler.INTEGRATION
        rig.sim.home.zigbee.set_device_options(project_device_options())
        await rig.sim.async_flush_subscriptions()
        await rig.advance(1 * SEC)
        entry = registry.async_get(LAST_SEEN)
        assert entry.disabled_by is er.RegistryEntryDisabler.INTEGRATION, "still disabled"
        rig.sim.home.set_outdoor_temperature(19.0)
        rig.sim.home.set_window(CONTACT_ID, True)
        await rig.advance(2 * MIN)

    await rig.start(
        TRVZB,
        zigbee2mqtt={"device_options": {}},
        # A close delay far shorter than the reload, so that only window_unavailable_grace can
        # hold the pause through it.
        room={"comfort_temperature": 19.0, "window_close_delay": "00:00:05"},
        before_heating=before_upgrade,
    )
    assert registry.async_get(LAST_SEEN).disabled_by is None, "enabled by cave_heating"
    others = [
        entry.entity_id
        for entry in registry.entities.values()
        if entry.unique_id.endswith("_last_seen_zigbee2mqtt") and entry.entity_id != LAST_SEEN
    ]
    assert others, "the other devices have one too"
    assert all(registry.async_get(entity_id).disabled_by for entity_id in others), "left alone"
    assert rig.state(WINDOW_OPEN).state == "on"
    assert rig.commands(TRVZB) == OFF
    rig.mark()
    log_start = len(rig.sim.broker.log)
    watched = (CONTACT, TRVZB.climate, TEMPERATURE)
    seen: dict[str, list[str]] = {entity_id: [] for entity_id in (*watched, WINDOW_OPEN)}

    async def second() -> None:
        await rig.advance(1 * SEC)
        for entity_id, states in seen.items():
            state = rig.hass.states.get(entity_id)
            if state is not None and (not states or states[-1] != state.state):
                states.append(state.state)

    for _ in range(40):
        await second()
        if rig.state(CONTACT).state == "unavailable":
            break
    assert all(seen[entity_id][-1] == "unavailable" for entity_id in watched), "the reload"
    await rig.mqtt_reconnected()
    for _ in range(40):
        await second()
    assert seen[CONTACT] == ["on", "unavailable", "unknown", "on"]
    assert seen[TRVZB.climate] == ["off", "unavailable", "unknown", "off"]
    assert seen[WINDOW_OPEN] == ["on"], "the grace held the pause through the reload"
    assert rig.commands(TRVZB) == [], "no mode or target command"
    to_zigbee2mqtt = [
        (message.topic, message.payload.decode())
        for message in rig.sim.broker.log[log_start:]
        if message.sender == HOME_ASSISTANT_CLIENT and message.topic.startswith("zigbee2mqtt/")
    ]
    # The thermostat came back while its settings entities were still unknown (concept 5.5,
    # device settings): those are written once more, with the configured values. Nothing else.
    settings = {
        f"zigbee2mqtt/{TRVZB.name}/set/temperature_sensor_select": "remote_temperature",
        f"zigbee2mqtt/{TRVZB.name}/set/open_window": "OFF",
    }
    assert all(settings.get(topic) == payload for topic, payload in to_zigbee2mqtt), to_zigbee2mqtt
    # Not restored by Home Assistant (an MQTT sensor without expire_after is not), and not
    # recorded: the value comes from Zigbee2MQTT's republish, and it is the time the sensor was
    # last heard, not the time of the republish.
    last_seen = dt_util.parse_datetime(rig.state(LAST_SEEN).state)
    assert last_seen is not None
    heard = rig.sim.home.zigbee.last_heard(rig.sim.home.zigbee.devices[SENSOR_NAME])
    assert abs(last_seen.timestamp() - heard) < 1
    assert last_seen < rig.state(LAST_SEEN).last_reported - timedelta(seconds=30)
    assert not rig.problem()

    rig.sim.home.set_window(CONTACT_ID, False)
    await rig.advance(3 * MIN)
    rig.mark()
    for half_hour in range(1, 25):
        await rig.advance(30 * MIN)
        assert rig.room_runtime().sensor_fresh, f"fresh after {half_hour / 2} h"
    assert len(rig.writes(TRVZB.name, EXTERNAL)) >= 25, "the feed went on for twelve hours"


@pytest.mark.parametrize("device", devices("contact_starts_and_ends_window_pause"))
async def test_contact_starts_and_ends_window_pause(rig: Rig, device: str) -> None:
    """Concept 5.3, window pause: it starts when the contact has been open for window_open_delay
    (1 min) and ends when it has been closed for window_close_delay (2 min). Airing for less than
    a minute changes nothing and sends nothing.

    A FRITZ!Smart Control 350 reaches Home Assistant with the next poll of the box, up to 30
    seconds later, so the pause starts 60 to 90 seconds after the window opens and ends 120 to
    150 seconds after it closes."""
    contact, thermostat = _contact_entity(device), _thermostat(device)
    late = POLL if _fritz(device) else 0.0
    await rig.start(thermostat, sensor=False, fritz_sensors=_fritz(device))
    rig.mark()
    rig.sim.home.set_window(CONTACT_ID, True)
    await rig.advance(30 * SEC + (1 * SEC if late else 0.0))
    assert rig.state(contact).state == "on"
    rig.sim.home.set_window(CONTACT_ID, False)
    await rig.advance(5 * MIN)
    assert rig.state(WINDOW_OPEN).state == "off"
    assert rig.commands(thermostat) == []

    rig.sim.home.set_window(CONTACT_ID, True)
    await rig.advance(59 * SEC)
    assert rig.state(WINDOW_OPEN).state == "off"
    await rig.advance(5 * SEC + late)
    assert rig.state(WINDOW_OPEN).state == "on"
    assert rig.room() == (21.0, "comfort", "window")
    assert rig.commands(thermostat) == OFF
    rig.sim.home.set_window(CONTACT_ID, False)
    await rig.advance(1 * MIN + 55 * SEC)
    assert rig.state(WINDOW_OPEN).state == "on"
    await rig.advance(10 * SEC + late)
    assert rig.state(WINDOW_OPEN).state == "off"
    assert rig.room() == (21.0, "comfort", "comfort")
    assert rig.commands(thermostat) == OFF + heat(thermostat, 21.0, with_mode=True)


@pytest.mark.parametrize("device", devices("contact_silent_while_open"))
async def test_contact_silent_while_open(rig: Rig, device: str) -> None:
    """Concept 5.4: a contact that goes silent while open keeps reading open until Zigbee2MQTT
    declares it unavailable (25 hours by default; 2 hours here, set through Zigbee2MQTT's
    passive timeout to keep the test short). From then the pause continues for
    window_unavailable_grace (30 min) and ends, and the problem sensor turns on. When the contact
    answers again (closed), the problem clears.

    A FRITZ!Smart Control 350 out of reach is shown by the box as not present, which Home
    Assistant shows as unavailable at its next poll; the box learns nothing of the window
    meanwhile, and the closed window when the contact is back."""
    await _contact_silent_while_open_until_the_grace_ends(rig, device)
    if _fritz(device):
        rig.sim.home.set_online(CONTACT_ID, True)
        await rig.advance(POLL + 1 * SEC)
    else:
        rig.sim.home.set_silent(CONTACT_ID, False)
        await rig.advance(3 * SEC)
    assert rig.state(_contact_entity(device)).state == "off"
    assert not rig.problem()


async def _contact_silent_while_open_until_the_grace_ends(rig: Rig, device: str) -> None:
    contact, thermostat = _contact_entity(device), _thermostat(device)
    fritz = _fritz(device)
    if fritz:
        await rig.start(thermostat, sensor=False, fritz_sensors=True)
    else:
        await rig.start(thermostat, sensor=False, zigbee2mqtt={"passive_timeout_minutes": 120})
    rig.sim.home.set_window(CONTACT_ID, True)
    await rig.advance(2 * MIN)
    assert rig.state(WINDOW_OPEN).state == "on"
    rig.mark()
    if fritz:
        # Out of reach at once: the box marks a device that stopped answering as not present
        # by itself, after a time it does not document (docs/hardware-acceptance.md).
        rig.sim.home.set_online(CONTACT_ID, False)
        rig.sim.home.set_window(CONTACT_ID, False)  # closed, but nobody hears it
        await rig.advance(POLL + 1 * SEC)
        assert rig.state(contact).state == "unavailable"
        seen_unavailable = POLL + 1 * SEC
    else:
        rig.sim.home.set_silent(CONTACT_ID, True)
        rig.sim.home.set_window(CONTACT_ID, False)  # closed, but nobody hears it
        await rig.advance(2 * HOUR - 1 * MIN)
        assert rig.state(contact).state == "on", "still available, still open"
        assert rig.state(WINDOW_OPEN).state == "on"
        await rig.advance(1 * MIN + 5 * SEC)
        assert rig.state(contact).state == "unavailable"
        seen_unavailable = 5 * SEC
    assert rig.state(WINDOW_OPEN).state == "on", "the grace runs"
    await rig.advance(29 * MIN)
    assert rig.state(WINDOW_OPEN).state == "on"
    assert rig.commands(thermostat) == []
    await rig.advance(1 * MIN + 10 * SEC - seen_unavailable + (POLL if fritz else 0.0))
    assert rig.state(WINDOW_OPEN).state == "off"
    assert rig.problem()
    assert rig.commands(thermostat) == heat(thermostat, 21.0, with_mode=True)


@pytest.mark.parametrize("device", devices("contact_returns_closed_after_grace"))
async def test_contact_returns_closed_after_grace(rig: Rig, device: str) -> None:
    """Concept 5.3 and 5.4: after the grace has ended the pause, the contact answers again and
    reports the window closed. The window pause starts when a contact has been open for
    window_open_delay; a closed contact starts nothing, so nothing changes and nothing is sent.

    Zigbee2MQTT publishes the device's availability before its new state, so Home Assistant
    first shows the contact with its last known state (open) and at the same instant the new one
    (closed); a real Zigbee2MQTT does the same (``onLastSeenChanged`` comes before the publish).
    A FRITZ!Smart Control 350 back in reach is shown by the box with the window as it is now.
    """
    await _contact_silent_while_open_until_the_grace_ends(rig, device)
    rig.mark()
    if _fritz(device):
        rig.sim.home.set_online(CONTACT_ID, True)
    else:
        rig.sim.home.set_silent(CONTACT_ID, False)
    await rig.advance(3 * MIN)
    assert rig.state(_contact_entity(device)).state == "off"
    assert rig.state(WINDOW_OPEN).state == "off"
    assert rig.commands(_thermostat(device)) == []
