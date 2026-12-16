"""The garage door's Shelly 1 Gen4 through Home Assistant's real Shelly integration (WP21).

Home Assistant's ``shelly`` integration, with its real client ``aioshelly``, talks to the simulated
Shelly over HTTP and its RPC WebSocket on 127.0.0.1 (``cave_sim.testing``); nothing of the
integration or its client is replaced by a mock. The test library's ``mock_bluetooth`` and
``mock_async_zeroconf`` stand in for the radio and the network discovery the integration depends
on. Each test is a row of the device matrix (``tests/devices/capabilities.py``).

The entity IDs asserted here are the ones work package 22's validator and work package 23's guide
rely on; they follow the Shelly's device name, ``Garage`` in these homes and in the demo home.
"""

import asyncio
import logging
from collections.abc import Callable
from typing import Any

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from cave_sim.home import GarageDoorSpec, HomeSpec
from cave_sim.shelly.device import ShellyOne, ShellySettings
from cave_sim.shelly.door import GarageDoor
from cave_sim.testing import SimulatedHomeHandle, async_advance
from tests.devices.capabilities import devices

RELAY = "switch.garage"
CONTACT = "binary_sensor.garage_input_0"
BUTTON_EVENTS = "event.garage_input"  # what a button input gets instead
MAC = "02CA0E000099"  # invented, locally administered
PASSWORD = "not-a-real-password"  # an obviously fake device password
TRAVEL = 10.0
SAFE = ShellySettings(
    input_type="switch",
    input_invert=False,
    in_mode="detached",
    initial_state="off",
    auto_off=True,
    auto_off_delay=1.0,
)


def garage_home(settings: ShellySettings = SAFE, password: str | None = None) -> HomeSpec:
    return HomeSpec(
        rooms=(),
        garage_door=GarageDoorSpec(
            name="Garage", mac=MAC, password=password, travel_time=TRAVEL, shelly=settings
        ),
    )


async def wait_for(
    hass: HomeAssistant, condition: Callable[[], bool], what: str, rounds: int = 2000
) -> int:
    """Let the event loop run, without moving Home Assistant's clock, until ``condition`` holds.

    The device's frames reach Home Assistant through a socket, which ``async_block_till_done``
    does not wait for. Time is frozen in these tests (the ``freezer`` fixture freezes the loop's
    clock too), so this yields to the loop round by round instead of sleeping; each round lets
    the loop serve the sockets once. Returns how many rounds it took.
    """
    for done in range(rounds):
        if condition():
            return done
        await asyncio.sleep(0)
        await hass.async_block_till_done()
    raise AssertionError(f"{what}: not within {rounds} rounds of the event loop")


def state(hass: HomeAssistant, entity_id: str) -> str | None:
    found = hass.states.get(entity_id)
    return None if found is None else found.state


def parts(sim: SimulatedHomeHandle) -> tuple[ShellyOne, GarageDoor]:
    """The simulated Shelly and its door."""
    shelly, door = sim.home.shelly, sim.home.garage_door
    assert shelly is not None
    assert door is not None
    return shelly, door


async def start(
    simulated_home: Any, settings: ShellySettings = SAFE, password: str | None = None
) -> SimulatedHomeHandle:
    handle: SimulatedHomeHandle = await simulated_home(garage_home(settings, password))
    assert handle.shelly_entry is not None
    assert handle.shelly_entry.state is ConfigEntryState.LOADED
    return handle


@pytest.mark.parametrize("device", devices("shelly_entities"))
async def test_shelly_entities(hass: HomeAssistant, simulated_home: Any, device: str) -> None:
    sim = await start(simulated_home)
    registry = er.async_get(hass)
    shelly = {
        entry.entity_id: entry
        for entry in registry.entities.values()
        if entry.config_entry_id == sim.shelly_entry.entry_id  # type: ignore[union-attr]
    }

    # The relay, and the contact on the input: what the garage door needs.
    assert shelly[RELAY].unique_id == f"{MAC}-switch:0"
    assert shelly[CONTACT].unique_id == f"{MAC}-input:0-input"
    assert shelly[CONTACT].original_device_class == "power"
    assert state(hass, RELAY) == STATE_OFF
    assert state(hass, CONTACT) == STATE_ON  # the door is closed, so is the contact

    # Everything else the integration creates for this device, so that a change shows. None of
    # it is a setting of G7: the integration has no entity for them (concept section 13.3). Since
    # Home Assistant 2026.12 it has one for the output's "Lock inputs" (`in_locked`, off by the
    # setup sheet, docs/garage-door.md, row 18), a configuration switch disabled by default.
    assert sorted(shelly) == [
        "binary_sensor.garage_cloud",
        CONTACT,
        "binary_sensor.garage_restart_required",
        "button.garage_restart",
        "sensor.garage_last_command_source",
        "sensor.garage_signal_strength",
        "sensor.garage_uptime",
        RELAY,
        "switch.garage_input_lock",
        "update.garage_beta_firmware",
        "update.garage_firmware",
    ]
    entry = sim.shelly_entry
    assert entry is not None
    assert entry.unique_id == MAC
    assert entry.data == {
        "host": "127.0.0.1",
        "port": sim.shelly_port,
        "sleep_period": 0,
        "model": "S4SW-001X16EU",
        "gen": 4,
    }


@pytest.mark.parametrize("device", devices("shelly_no_sensor_for_a_button_input"))
async def test_shelly_no_sensor_for_a_button_input(
    hass: HomeAssistant,
    simulated_home: Any,
    freezer: Any,
    caplog: pytest.LogCaptureFixture,
    device: str,
) -> None:
    caplog.set_level(logging.INFO, logger="homeassistant.components.shelly")
    button = ShellySettings(
        input_type="button", in_mode="detached", initial_state="off", auto_off=True
    )
    sim = await start(simulated_home, button)
    assert hass.states.get(CONTACT) is None
    assert er.async_get(hass).async_get(CONTACT) is None
    assert state(hass, RELAY) == STATE_OFF
    # In its place, an event entity for the pushes (shelly/event.py): no state of the contact.
    assert er.async_get(hass).async_get(BUTTON_EVENTS) is not None

    async def change_input(kind: str) -> None:
        """As in the device's own page: the device announces the change (config_changed), and
        the integration reloads the entry after its cooldown of 60 s."""
        announced = caplog.text.count("reloading entry")
        sim.home.configure_shelly(ShellySettings(input_type=kind))  # type: ignore[arg-type]
        await wait_for(
            hass, lambda: caplog.text.count("reloading entry") > announced, "the announcement"
        )
        await async_advance(hass, freezer, 61, step=61)

    await change_input("switch")
    await wait_for(hass, lambda: state(hass, CONTACT) == STATE_ON, "the contact's sensor")
    await change_input("button")
    await wait_for(hass, lambda: hass.states.get(CONTACT) is None, "the sensor removed")
    assert er.async_get(hass).async_get(CONTACT) is None


@pytest.mark.parametrize("device", devices("shelly_impulse_on_then_off"))
async def test_shelly_impulse_on_then_off(
    hass: HomeAssistant, simulated_home: Any, freezer: Any, device: str
) -> None:
    sim = await start(simulated_home)
    shelly, door = parts(sim)
    seen: list[str] = []
    hass.bus.async_listen(
        "state_changed",
        # A callback runs in the event loop, in the order of the changes; a plain function would
        # run in the executor, later and in any order.
        callback(
            lambda event: (
                seen.append(event.data["new_state"].state)
                if event.data["entity_id"] == RELAY
                else None
            )
        ),
    )

    await hass.services.async_call("switch", "turn_on", {"entity_id": RELAY}, blocking=True)
    await wait_for(hass, lambda: state(hass, RELAY) == STATE_ON, "the relay on")
    assert door.state == "opening"
    await wait_for(hass, lambda: state(hass, CONTACT) == STATE_OFF, "the contact open")

    await async_advance(hass, freezer, 1, step=1)  # auto_off after 1 s
    await wait_for(hass, lambda: state(hass, RELAY) == STATE_OFF, "the relay off")
    assert seen == [STATE_ON, STATE_OFF]
    assert shelly.set_commands == 1
    assert door.impulses == {"relay": 1, "remote": 0}


@pytest.mark.parametrize("device", devices("shelly_contact_reaches_home_assistant"))
async def test_shelly_contact_reaches_home_assistant(
    hass: HomeAssistant, simulated_home: Any, freezer: Any, device: str
) -> None:
    sim = await start(simulated_home)
    assert state(hass, CONTACT) == STATE_ON

    # The remote opens the door. Home Assistant's clock does not move while the test waits, so
    # the change arrives in no time at all: pushed by the device, not found by the
    # integration's poll (every 60 s). How long a real device takes is a checklist point.
    before = dt_util.utcnow()
    sim.home.garage_remote()
    await wait_for(hass, lambda: state(hass, CONTACT) == STATE_OFF, "the contact open")
    changed = hass.states.get(CONTACT)
    assert changed is not None
    assert changed.last_changed == before
    assert parts(sim)[0].relay_on_count == 0

    await async_advance(hass, freezer, TRAVEL)
    sim.home.garage_remote()
    await async_advance(hass, freezer, TRAVEL - 1)
    assert state(hass, CONTACT) == STATE_OFF  # still closing
    await async_advance(hass, freezer, 1, step=1)
    await wait_for(hass, lambda: state(hass, CONTACT) == STATE_ON, "the contact closed")


@pytest.mark.parametrize(("device", "variant"), devices("shelly_unavailable_and_back"))
async def test_shelly_unavailable_and_back(
    hass: HomeAssistant, simulated_home: Any, freezer: Any, device: str, variant: str
) -> None:
    sim = await start(simulated_home)
    cut = sim.home.set_shelly_wifi if variant == "wifi" else sim.home.set_shelly_power

    cut(False)
    await wait_for(hass, lambda: state(hass, RELAY) == STATE_UNAVAILABLE, "the relay unavailable")
    assert state(hass, CONTACT) == STATE_UNAVAILABLE
    # Home Assistant skips an unavailable entity in a service call: nothing is sent.
    await hass.services.async_call("switch", "turn_on", {"entity_id": RELAY}, blocking=True)
    assert parts(sim)[0].set_commands == 0

    # Meanwhile the remote opens the door. The integration tries again every 60 s.
    sim.home.garage_remote()
    cut(True)
    await async_advance(hass, freezer, 30, step=30)
    assert state(hass, RELAY) == STATE_UNAVAILABLE
    await async_advance(hass, freezer, 30, step=30)
    await wait_for(hass, lambda: state(hass, CONTACT) == STATE_OFF, "back, with the door open")
    assert state(hass, RELAY) == STATE_OFF
    assert sim.home.garage_door is not None
    assert sim.home.garage_door.impulses["relay"] == 0


@pytest.mark.parametrize(("device", "variant"), devices("shelly_command_as_connection_drops"))
async def test_shelly_command_as_connection_drops(
    hass: HomeAssistant, simulated_home: Any, freezer: Any, device: str, variant: str
) -> None:
    sim = await start(simulated_home)
    door = sim.home.garage_door
    assert door is not None
    sim.home.drop_next_shelly_command(variant.replace("-", "_"))

    with pytest.raises(HomeAssistantError):
        await hass.services.async_call("switch", "turn_on", {"entity_id": RELAY}, blocking=True)
    assert door.impulses["relay"] == (1 if variant == "executed" else 0)
    assert door.state == ("opening" if variant == "executed" else "closed")

    # The integration connects again at once and shows what the device did.
    await wait_for(hass, lambda: state(hass, RELAY) not in (None, STATE_UNAVAILABLE), "back")
    expected_contact = STATE_OFF if variant == "executed" else STATE_ON
    await wait_for(hass, lambda: state(hass, CONTACT) == expected_contact, "the contact")


@pytest.mark.parametrize("device", devices("shelly_device_password"))
async def test_shelly_device_password(
    hass: HomeAssistant, simulated_home: Any, freezer: Any, device: str
) -> None:
    sim = await start(simulated_home, password=PASSWORD)
    entry = sim.shelly_entry
    assert entry is not None
    assert entry.data["password"] == PASSWORD
    assert entry.data["username"] == "admin"

    await hass.services.async_call("switch", "turn_on", {"entity_id": RELAY}, blocking=True)
    await wait_for(hass, lambda: state(hass, RELAY) == STATE_ON, "the relay on")

    # A wrong password is refused in the config flow.
    flow = await hass.config_entries.flow.async_init("shelly", context={"source": "user"})
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"host": "127.0.0.1", "port": sim.shelly_port}
    )
    assert result["type"] == "abort"  # the same device: already configured
    assert result["reason"] == "already_configured"

    # The owner changes the password on the device: the next command is refused by the device,
    # and Home Assistant asks for the password again instead of retrying.
    await async_advance(hass, freezer, 1, step=1)  # auto_off
    door = parts(sim)[1]
    assert door.impulses["relay"] == 1
    sim.home.set_shelly_password("another-fake-password")
    await hass.services.async_call("switch", "turn_on", {"entity_id": RELAY}, blocking=True)
    assert door.impulses["relay"] == 1
    await wait_for(
        hass,
        lambda: any(
            flow["context"]["source"] == "reauth"
            for flow in hass.config_entries.flow.async_progress_by_handler("shelly")
        ),
        "a reauthentication flow",
    )
