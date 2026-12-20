"""The lamps' Shelly Plug M Gen3 through Home Assistant's real Shelly integration (WP64).

Home Assistant's ``shelly`` integration, with its real client ``aioshelly``, talks to the simulated
plugs over HTTP and their RPC WebSockets on 127.0.0.1 (``cave_sim.testing``), one config entry per
plug; nothing of the integration or its client is replaced by a mock. The test library's
``mock_bluetooth`` and ``mock_async_zeroconf`` stand in for the radio and the network discovery
the integration depends on. Each test is a row of the device matrix
(``tests/devices/capabilities.py``).

The entity IDs asserted here follow the plug's device name; work package 64's lamps file and its
automations rely on them. The homes here use the demo home's two names with MAC addresses of
their own, all invented.
"""

import asyncio
from collections.abc import Callable
from typing import Any

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er

from cave_sim.home import HomeSpec, PlugSpec
from cave_sim.shelly.plug import PlugSettings, ShellyPlugM
from cave_sim.testing import SimulatedHomeHandle, async_advance
from tests.devices.capabilities import devices

LIVING = "wohnzimmer_lampe"
GARDEN = "wintergarten_lampe"
SWITCH = f"switch.{LIVING}"
POWER = f"sensor.{LIVING}_power"
ENERGY = f"sensor.{LIVING}_energy"
MAC = "02CA0E0000D1"  # invented, locally administered
GARDEN_MAC = "02CA0E0000D2"
LOAD = 7.5  # W
GARDEN_LOAD = 9.0


def lamps_home(on: bool = False) -> HomeSpec:
    return HomeSpec(
        rooms=(),
        plugs=(
            PlugSpec(name="Wohnzimmer Lampe", mac=MAC, power=LOAD, on=on),
            PlugSpec(name="Wintergarten Lampe", mac=GARDEN_MAC, power=GARDEN_LOAD),
        ),
    )


async def wait_for(
    hass: HomeAssistant, condition: Callable[[], bool], what: str, rounds: int = 2000
) -> int:
    """Let the event loop run, without moving Home Assistant's clock, until ``condition`` holds.

    As in ``test_garage_door.py``: the device's frames reach Home Assistant through a socket,
    which ``async_block_till_done`` does not wait for, so this yields to the loop round by round.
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


def number(hass: HomeAssistant, entity_id: str) -> float | None:
    value = state(hass, entity_id)
    try:
        return None if value is None else float(value)
    except ValueError:
        return None


def plug(sim: SimulatedHomeHandle, slug: str = LIVING) -> ShellyPlugM:
    return sim.home.plug(slug)


async def start(simulated_home: Any, on: bool = False) -> SimulatedHomeHandle:
    handle: SimulatedHomeHandle = await simulated_home(lamps_home(on))
    for slug in (LIVING, GARDEN):
        assert handle.plug_entries[slug].state is ConfigEntryState.LOADED
    return handle


async def switch(hass: HomeAssistant, service: str) -> None:
    await hass.services.async_call("switch", service, {"entity_id": SWITCH}, blocking=True)


@pytest.mark.parametrize("device", devices("plug_entities"))
async def test_plug_entities(hass: HomeAssistant, simulated_home: Any, device: str) -> None:
    sim = await start(simulated_home)
    registry = er.async_get(hass)
    entry = sim.plug_entries[LIVING]
    entities = {
        found.entity_id: found
        for found in registry.entities.values()
        if found.config_entry_id == entry.entry_id
    }

    # The switch and its meter: what the lamps rely on.
    expected = {
        SWITCH: (f"{MAC}-switch:0", None, None),
        POWER: (f"{MAC}-switch:0-power", "power", None),
        ENERGY: (f"{MAC}-switch:0-energy", "energy", None),
        f"sensor.{LIVING}_voltage": (f"{MAC}-switch:0-voltage", "voltage", "integration"),
        f"sensor.{LIVING}_current": (f"{MAC}-switch:0-current", "current", "integration"),
        f"sensor.{LIVING}_temperature": (
            f"{MAC}-switch:0-temperature",
            "temperature",
            "integration",
        ),
    }
    for entity_id, (unique_id, device_class, disabled_by) in expected.items():
        found = entities[entity_id]
        assert found.unique_id == unique_id, entity_id
        assert found.original_device_class == device_class, entity_id
        assert (found.disabled_by and found.disabled_by.value) == disabled_by, entity_id
    assert state(hass, SWITCH) == STATE_OFF
    assert number(hass, POWER) == 0.0
    assert number(hass, ENERGY) == 0.0
    # The real plug's meter counts the returned energy as well, which a lamp never gives back;
    # the consumed energy, the counter less the returned energy, is disabled by default.
    assert state(hass, f"sensor.{LIVING}_energy_returned") == "0.0"
    assert entities[f"sensor.{LIVING}_energy_consumed"].disabled_by is not None

    # Everything the integration creates for the plug, so that a change shows: a switch, not a
    # light (the consumption type is not set to lights), the LED mode of PLUGS_UI, the meter's
    # problem sensors, and what every Shelly has.
    assert sorted(entities) == [
        f"binary_sensor.{LIVING}_cloud",
        f"binary_sensor.{LIVING}_overcurrent",
        f"binary_sensor.{LIVING}_overheating",
        f"binary_sensor.{LIVING}_overpowering",
        f"binary_sensor.{LIVING}_overvoltage",
        f"binary_sensor.{LIVING}_restart_required",
        f"button.{LIVING}_restart",
        f"select.{LIVING}_led_mode",
        f"sensor.{LIVING}_current",
        ENERGY,
        f"sensor.{LIVING}_energy_consumed",
        f"sensor.{LIVING}_energy_returned",
        f"sensor.{LIVING}_last_command_source",
        POWER,
        f"sensor.{LIVING}_signal_strength",
        f"sensor.{LIVING}_temperature",
        f"sensor.{LIVING}_uptime",
        f"sensor.{LIVING}_voltage",
        SWITCH,
        f"update.{LIVING}_beta_firmware",
        f"update.{LIVING}_firmware",
    ]
    assert state(hass, f"select.{LIVING}_led_mode") == "power"
    assert entry.unique_id == MAC
    assert entry.title == "Wohnzimmer Lampe"
    assert entry.data == {
        "host": "127.0.0.1",
        "port": sim.plug_ports[LIVING],
        "sleep_period": 0,
        "model": "S3PL-30110EU",
        "gen": 3,
    }
    # The second plug: its own entry, its entity IDs from its own name.
    garden = sim.plug_entries[GARDEN]
    assert garden.unique_id == GARDEN_MAC
    garden_switch = registry.async_get(f"switch.{GARDEN}")
    garden_power = registry.async_get(f"sensor.{GARDEN}_power")
    assert garden_switch is not None
    assert garden_switch.config_entry_id == garden.entry_id
    assert garden_power is not None
    assert garden_power.unique_id == f"{GARDEN_MAC}-switch:0-power"

    # Voltage, current and temperature are disabled by default; enabled, they read the meter.
    for name in ("voltage", "current", "temperature"):
        registry.async_update_entity(f"sensor.{LIVING}_{name}", disabled_by=None)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert number(hass, f"sensor.{LIVING}_voltage") == 230.0
    assert number(hass, f"sensor.{LIVING}_current") == 0.0
    assert number(hass, f"sensor.{LIVING}_temperature") == 28.5
    await switch(hass, "turn_on")
    await wait_for(hass, lambda: number(hass, f"sensor.{LIVING}_current") == 0.033, "the current")


@pytest.mark.parametrize("device", devices("plug_switched_from_home_assistant"))
async def test_plug_switched_from_home_assistant(
    hass: HomeAssistant, simulated_home: Any, device: str
) -> None:
    sim = await start(simulated_home)
    seen: list[str] = []
    hass.bus.async_listen(
        "state_changed",
        # A callback runs in the event loop, in the order of the changes; a plain function would
        # run in the executor, later and in any order.
        callback(
            lambda event: (
                seen.append(event.data["new_state"].state)
                if event.data["entity_id"] == SWITCH
                else None
            )
        ),
    )

    await switch(hass, "turn_on")
    assert plug(sim).output
    await wait_for(hass, lambda: state(hass, SWITCH) == STATE_ON, "the switch on")
    await switch(hass, "turn_off")
    assert not plug(sim).output
    await wait_for(hass, lambda: state(hass, SWITCH) == STATE_OFF, "the switch off")

    assert seen == [STATE_ON, STATE_OFF]
    assert plug(sim).set_commands == 2
    assert plug(sim, GARDEN).set_commands == 0  # the other lamp is not touched
    assert state(hass, f"switch.{GARDEN}") == STATE_OFF


@pytest.mark.parametrize("device", devices("plug_switched_at_the_device"))
async def test_plug_switched_at_the_device(
    hass: HomeAssistant, simulated_home: Any, device: str
) -> None:
    sim = await start(simulated_home)

    # Pushed by the plug: Home Assistant's clock does not move while the test waits.
    sim.home.press_plug_button(LIVING)
    await wait_for(hass, lambda: state(hass, SWITCH) == STATE_ON, "the switch on")
    await wait_for(hass, lambda: number(hass, POWER) == LOAD, "the lamp's power")
    sim.home.press_plug_button(LIVING)
    await wait_for(hass, lambda: state(hass, SWITCH) == STATE_OFF, "the switch off")
    assert plug(sim).set_commands == 0  # nothing came from Home Assistant


@pytest.mark.parametrize("device", devices("plug_power_and_energy"))
async def test_plug_power_and_energy(
    hass: HomeAssistant, simulated_home: Any, freezer: Any, device: str
) -> None:
    sim = await start(simulated_home)
    await async_advance(hass, freezer, 600)
    assert number(hass, ENERGY) == 0.0

    await switch(hass, "turn_on")
    await wait_for(hass, lambda: number(hass, POWER) == LOAD, "the lamp's power")
    await async_advance(hass, freezer, 3600)
    # 7.5 W for an hour: 7.5 Wh, which Home Assistant shows in kWh.
    await wait_for(hass, lambda: number(hass, ENERGY) == 0.0075, "an hour's energy")

    await switch(hass, "turn_off")
    await wait_for(hass, lambda: number(hass, POWER) == 0.0, "no power")
    await async_advance(hass, freezer, 3600)
    await wait_for(hass, lambda: plug(sim).energy == pytest.approx(LOAD), "the plug's counter")
    assert number(hass, ENERGY) == 0.0075
    assert number(hass, f"sensor.{GARDEN}_energy") == 0.0


@pytest.mark.parametrize("device", devices("plug_wifi_lost_and_back"))
async def test_plug_wifi_lost_and_back(
    hass: HomeAssistant, simulated_home: Any, freezer: Any, device: str
) -> None:
    sim = await start(simulated_home)

    sim.home.set_plug_wifi(LIVING, False)
    await wait_for(hass, lambda: state(hass, SWITCH) == STATE_UNAVAILABLE, "unavailable")
    assert state(hass, POWER) == STATE_UNAVAILABLE
    assert state(hass, f"switch.{GARDEN}") == STATE_OFF  # the other plug stays
    # Home Assistant skips an unavailable entity in a service call: nothing is sent.
    await switch(hass, "turn_on")
    assert plug(sim).set_commands == 0

    # Meanwhile a person switches the lamp on at the plug. The integration tries again every
    # 60 s.
    sim.home.press_plug_button(LIVING)
    sim.home.set_plug_wifi(LIVING, True)
    await async_advance(hass, freezer, 30, step=30)
    assert state(hass, SWITCH) == STATE_UNAVAILABLE
    await async_advance(hass, freezer, 30, step=30)
    await wait_for(hass, lambda: state(hass, SWITCH) == STATE_ON, "back, with the lamp on")
    await wait_for(hass, lambda: number(hass, POWER) == LOAD, "the lamp's power")
    assert plug(sim).set_commands == 0


@pytest.mark.parametrize(("device", "variant"), devices("plug_restore_last_after_power_cut"))
async def test_plug_restore_last_after_power_cut(
    hass: HomeAssistant, simulated_home: Any, freezer: Any, device: str, variant: str
) -> None:
    on_before = variant == "on-before"
    sim = await start(simulated_home, on=on_before)
    expected = STATE_ON if on_before else STATE_OFF
    # The plug comes with "off"; the guide sets "restore last" (lamps.md, part 2.1).
    sim.home.configure_plug(LIVING, PlugSettings(initial_state="restore_last"))
    assert plug(sim).config["switch:0"]["initial_state"] == "restore_last"
    assert state(hass, SWITCH) == expected

    sim.home.set_plug_power(LIVING, False)
    await wait_for(hass, lambda: state(hass, SWITCH) == STATE_UNAVAILABLE, "unavailable")
    assert not plug(sim).output  # the relay dropped with the power
    await async_advance(hass, freezer, 300, step=60)
    sim.home.set_plug_power(LIVING, True)
    assert plug(sim).output is on_before

    await async_advance(hass, freezer, 60, step=60)
    await wait_for(hass, lambda: state(hass, SWITCH) == expected, "back as before the cut")
    await wait_for(hass, lambda: number(hass, POWER) == (LOAD if on_before else 0.0), "power")
    assert plug(sim).set_commands == 0  # the plug restored it, not Home Assistant
