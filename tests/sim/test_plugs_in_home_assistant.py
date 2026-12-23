"""The plugs inside Home Assistant's tests (``cave_sim.testing``): one ``shelly`` entry per plug,
set up at the start or later, and an entry unloaded and loaded again as at a restart."""

import asyncio
from collections.abc import Callable
from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import ATTR_RESTORED, STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant, callback

from cave_sim.home import HomeSpec, PlugSpec

LAMPS = HomeSpec(
    rooms=(),
    plugs=(
        PlugSpec(name="Wohnzimmer Lampe", mac="02CA0E0000E1", on=True),
        PlugSpec(name="Wintergarten Lampe", mac="02CA0E0000E2", password="not-a-real-password"),
    ),
)


def state(hass: HomeAssistant, entity_id: str) -> str | None:
    found = hass.states.get(entity_id)
    return None if found is None else found.state


async def wait_for(hass: HomeAssistant, condition: Callable[[], bool], what: str) -> None:
    for _ in range(2000):
        if condition():
            return
        await asyncio.sleep(0)
        await hass.async_block_till_done()
    raise AssertionError(f"{what}: not within 2000 rounds of the event loop")


async def test_each_plug_gets_its_own_port_and_entry(
    hass: HomeAssistant, simulated_home: Any
) -> None:
    sim = await simulated_home(LAMPS)
    assert list(sim.plug_ports) == ["wohnzimmer_lampe", "wintergarten_lampe"]
    assert len(set(sim.plug_ports.values())) == 2
    living, garden = sim.plug_entries["wohnzimmer_lampe"], sim.plug_entries["wintergarten_lampe"]
    assert (living.unique_id, garden.unique_id) == ("02CA0E0000E1", "02CA0E0000E2")
    assert living.data["port"] == sim.plug_ports["wohnzimmer_lampe"]
    assert garden.data["password"] == "not-a-real-password"  # asked for, and given
    assert {entry.state for entry in (living, garden)} == {ConfigEntryState.LOADED}
    assert state(hass, "switch.wohnzimmer_lampe") == STATE_ON
    assert state(hass, "switch.wintergarten_lampe") == "off"
    assert sim.shelly_entry is None  # no garage door in this home


async def test_the_plugs_can_be_set_up_later(hass: HomeAssistant, simulated_home: Any) -> None:
    sim = await simulated_home(LAMPS, setup_plugs=False)
    assert sim.plug_entries == {}
    assert hass.config_entries.async_entries("shelly") == []
    assert hass.states.get("switch.wohnzimmer_lampe") is None
    assert all(plug.reachable for plug in sim.home.plugs.values())  # listening meanwhile

    entries = await sim.async_setup_plugs()
    assert list(entries) == ["wohnzimmer_lampe", "wintergarten_lampe"]
    assert state(hass, "switch.wohnzimmer_lampe") == STATE_ON
    assert await sim.async_setup_plugs() == entries  # once only
    assert len(hass.config_entries.async_entries("shelly")) == 2


async def test_an_unloaded_entry_leaves_its_plug_unavailable_until_it_loads_again(
    hass: HomeAssistant, simulated_home: Any
) -> None:
    """What a restart in which the Shelly entry loads late looks like to the lamps' automations:
    the switch is unavailable (restored from the registry), then on again when the entry loads."""
    sim = await simulated_home(LAMPS)
    entry = sim.plug_entries["wohnzimmer_lampe"]
    seen: list[str] = []
    hass.bus.async_listen(
        "state_changed",
        # A callback runs in the event loop, in the order of the changes; a plain function would
        # run in the executor, later and in any order.
        callback(
            lambda event: (
                seen.append(event.data["new_state"].state)
                if event.data["entity_id"] == "switch.wohnzimmer_lampe"
                and event.data["new_state"] is not None
                else None
            )
        ),
    )

    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    unloaded = hass.states.get("switch.wohnzimmer_lampe")
    assert unloaded is not None
    assert unloaded.state == STATE_UNAVAILABLE
    assert unloaded.attributes.get(ATTR_RESTORED) is True

    assert await hass.config_entries.async_setup(entry.entry_id)
    await wait_for(hass, lambda: state(hass, "switch.wohnzimmer_lampe") == STATE_ON, "on again")
    assert seen == [STATE_UNAVAILABLE, STATE_ON]
    assert sim.home.plug("wohnzimmer_lampe").set_commands == 0
