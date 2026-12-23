"""The laundry on a Shelly Plug M Gen3 instead of a FRITZ! plug (concept section 17.1 leaves the
model open): cave_laundry reads any Home Assistant power sensor, here the one Home Assistant's
real Shelly integration makes for the simulated plug of work package 64, and its switch."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import yaml
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component

from cave_sim.home import HomeSpec, PlugSpec
from cave_sim.testing import async_advance
from custom_components.cave_laundry.const import DOMAIN

PLUG = "keller_trockner"
HOME = HomeSpec(rooms=(), plugs=(PlugSpec(name="Keller Trockner", power=900.0, on=False),))
LAUNDRY = {
    "version": 1,
    "refresh": 5,  # a plug on Wi-Fi reports a change within seconds
    "machines": [
        {
            "id": "dryer",
            "name": "Trockner",
            "power": f"sensor.{PLUG}_power",
            "energy": f"sensor.{PLUG}_energy",
            "switch": f"switch.{PLUG}",
            "max_power": 2990,
            "min_run": 60,
        }
    ],
}


def _write(name: str) -> None:
    path = Path(name)
    path.parent.mkdir(parents=True)
    path.write_text(yaml.safe_dump(LAUNDRY), encoding="utf-8")


async def _settle(hass: HomeAssistant, switch: str) -> None:
    """Without moving the clock, until the plug's message about its switch has come: it comes
    through a socket, which ``async_block_till_done`` does not wait for."""
    for _ in range(2000):
        if hass.states.get(f"switch.{PLUG}").state == switch:
            return
        await asyncio.sleep(0)
        await hass.async_block_till_done()
    raise AssertionError(f"the plug did not say that it is {switch}")


async def _advance(hass: HomeAssistant, freezer: Any, seconds: int) -> None:
    """Ten seconds at a time, and after each step the event loop gets twenty turns for the plug's
    traffic, which ``async_block_till_done`` does not wait for: a step that came before the answer
    to a heartbeat would count it as missing. Nothing proves that the traffic is over then."""
    for _ in range(seconds // 10):
        await async_advance(hass, freezer, 10, step=10)
        for _ in range(20):
            await asyncio.sleep(0)
            await hass.async_block_till_done()


async def test_a_shelly_plugs_power_and_switch_are_read(
    hass: HomeAssistant, simulated_home: Any, freezer: Any
) -> None:
    sim = await simulated_home(HOME)
    _write(hass.config.path("cave", ".applied", "laundry.yaml"))
    assert await async_setup_component(hass, "persistent_notification", {})
    assert await async_setup_component(hass, DOMAIN, {DOMAIN: {}})
    await hass.async_block_till_done()
    assert hass.states.get("sensor.cave_laundry_dryer").state == "idle"

    sim.home.press_plug_button(PLUG)  # the dryer gets power: 900 W
    await _settle(hass, "on")
    await _advance(hass, freezer, 120)
    state = hass.states.get("sensor.cave_laundry_dryer")
    assert state.attributes["power"] == 900.0
    assert state.state == "running"

    sim.home.press_plug_button(PLUG)  # switched off at the plug's own button
    await _settle(hass, "off")
    await _advance(hass, freezer, 600)
    state = hass.states.get("sensor.cave_laundry_dryer")
    assert state.state == "stopped"
    assert state.attributes["reason"] == "switched_off"
    assert sim.home.plugs[PLUG].snapshot()["set_commands"] == 0
