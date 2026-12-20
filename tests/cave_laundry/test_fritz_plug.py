"""The laundry on the simulated FRITZ! plugs, read by Home Assistant's real FRITZ!SmartHome
integration: the box refreshes the power every two minutes, Home Assistant asks every 30 seconds,
and cave_laundry tells when each machine is done (concept sections 17.2 and 17.3)."""

from __future__ import annotations

import re
from typing import Any

import yaml
from homeassistant.components import persistent_notification as pn
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

from cave_sim.fritz.cycles import DRYER_PROGRAM_END, WASHING_MACHINE_END
from cave_sim.home import FRITZ_ENERGY_201, FritzBoxSpec, FritzPlugSpec, HomeSpec
from cave_sim.testing import SimulatedHomeHandle, async_advance
from custom_components.cave_laundry.const import DOMAIN

WASHER = "sensor.cave_laundry_washing_machine"
DRYER = "sensor.cave_laundry_dryer"
LAUNDRY = {
    "version": 1,
    "machines": [
        {
            "id": "washing_machine",
            "name": "Waschmaschine",
            "power": "sensor.waschmaschine_power",
            "energy": "sensor.waschmaschine_energy",
            "switch": "switch.waschmaschine",
            "max_power": 2300,
        },
        {
            "id": "dryer",
            "name": "Trockner",
            "power": "sensor.trockner_power",
            "energy": "sensor.trockner_energy",
            "switch": "switch.trockner",
            "max_power": 3680,
        },
    ],
}
HOME = HomeSpec(
    rooms=(),
    fritzbox=FritzBoxSpec(power_refresh=120.0),
    fritz_plugs=(
        FritzPlugSpec(name="Waschmaschine", standby=0.8),
        FritzPlugSpec(name="Trockner", model=FRITZ_ENERGY_201, standby=0.5),
    ),
)
REFRESH = 120.0
POLL = 30.0


async def start(hass: HomeAssistant, simulated_home: Any) -> SimulatedHomeHandle:
    sim = await simulated_home(HOME)
    path = hass.config.path("cave", ".applied", "laundry.yaml")
    await hass.async_add_executor_job(_write, path)
    assert await async_setup_component(hass, "persistent_notification", {})
    assert await async_setup_component(hass, DOMAIN, {DOMAIN: {}})
    await hass.async_block_till_done()
    return sim


def _write(path: str) -> None:
    from pathlib import Path

    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(yaml.safe_dump(LAUNDRY), encoding="utf-8")


def notifications(hass: HomeAssistant) -> dict[str, str]:
    return {
        key: value["message"] for key, value in pn._async_get_or_create_notifications(hass).items()
    }


async def test_both_cycles_are_told_once_when_each_machine_is_done(
    hass: HomeAssistant, simulated_home: Any, freezer: Any
) -> None:
    sim = await start(hass, simulated_home)
    assert hass.states.get(WASHER).state == "idle"
    began = dt_util.utcnow().timestamp()
    sim.home.start_cycle("waschmaschine", "washing_machine")
    sim.home.start_cycle("trockner", "dryer")
    told: dict[str, float] = {}
    for _ in range(int((DRYER_PROGRAM_END + 3600) / POLL)):
        await async_advance(hass, freezer, POLL, step=POLL)
        now = dt_util.utcnow().timestamp() - began
        for key in notifications(hass):
            told.setdefault(key, now)
    assert set(told) == {"cave_laundry_washing_machine", "cave_laundry_dryer"}
    # Done stop_after after the end, seen up to a refresh and a poll late.
    assert told["cave_laundry_washing_machine"] >= WASHING_MACHINE_END + 600
    assert told["cave_laundry_washing_machine"] <= WASHING_MACHINE_END + 600 + REFRESH + 2 * POLL
    # The crease protection's turns delay nothing and start no run.
    assert told["cave_laundry_dryer"] >= DRYER_PROGRAM_END + 300
    assert told["cave_laundry_dryer"] <= DRYER_PROGRAM_END + 300 + REFRESH + 2 * POLL
    assert hass.states.get(DRYER).state == "done"
    messages = notifications(hass)
    # The program's length, give or take what a refresh hides at its start and its end.
    washer = re.fullmatch(
        r"Waschmaschine is done: 1 h (\d+) min, 0\.7 kWh\.",
        messages["cave_laundry_washing_machine"],
    )
    assert washer is not None, messages
    assert abs(60 + int(washer[1]) - WASHING_MACHINE_END / 60) <= 3
    dryer = re.fullmatch(
        r"Trockner is done: 1 h (\d+) min, (\d+\.\d) kWh\.", messages["cave_laundry_dryer"]
    )
    assert dryer is not None, messages
    assert abs(60 + int(dryer[1]) - DRYER_PROGRAM_END / 60) <= 3
    assert sim.home.fritz_plugs_state()["waschmaschine"]["switch_commands"] == 0
    assert sim.home.fritz_plugs_state()["trockner"]["switch_commands"] == 0


async def _run(hass: HomeAssistant, sim: SimulatedHomeHandle, freezer: Any, minutes: int) -> None:
    sim.home.start_cycle("waschmaschine", steps=[[0, 400], [3600, 0.8]])
    await async_advance(hass, freezer, minutes * 60, step=POLL)
    assert hass.states.get(WASHER).state == "running"


async def test_a_loss_shorter_than_a_refresh_ends_nothing(
    hass: HomeAssistant, simulated_home: Any, freezer: Any
) -> None:
    sim = await start(hass, simulated_home)
    await _run(hass, sim, freezer, 20)
    sim.home.set_online("waschmaschine", False)
    await async_advance(hass, freezer, 60, step=POLL)
    assert hass.states.get("sensor.waschmaschine_power").state == "unavailable"
    sim.home.set_online("waschmaschine", True)
    await async_advance(hass, freezer, 3 * 3600, step=POLL)
    assert hass.states.get(WASHER).state == "done"


async def test_a_longer_loss_or_a_switched_off_plug_ends_the_run_as_stopped(
    hass: HomeAssistant, simulated_home: Any, freezer: Any
) -> None:
    sim = await start(hass, simulated_home)
    await _run(hass, sim, freezer, 20)
    sim.home.set_online("waschmaschine", False)
    await async_advance(hass, freezer, 5 * 60, step=POLL)
    sim.home.set_online("waschmaschine", True)
    await async_advance(hass, freezer, 2 * 3600, step=POLL)
    assert hass.states.get(WASHER).state == "stopped"
    assert hass.states.get(WASHER).attributes["reason"] == "unreachable"
    assert "could not be reached from" in notifications(hass)["cave_laundry_washing_machine"]

    await _run(hass, sim, freezer, 20)
    sim.home.switch_fritz_plug("waschmaschine", False)  # by its own button
    await async_advance(hass, freezer, 20 * 60, step=POLL)
    state = hass.states.get(WASHER)
    assert state.state == "stopped"
    assert state.attributes["reason"] == "switched_off"
    assert "its plug was switched off" in notifications(hass)["cave_laundry_washing_machine"]
