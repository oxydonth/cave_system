"""The buttons "Everything off" and "Good night" in a running Home Assistant (rules B10 to B12,
concept section 18.3): the helpers of ``packages/cave_lamps.yaml`` and the automations the
generator makes from a lamps' file, on stand-in plugs that record every call.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
import yaml
from freezegun.api import FrozenDateTimeFactory
from homeassistant.config import merge_packages_config
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, HomeAssistant, ServiceCall, State
from homeassistant.helpers.sun import get_astral_event_next
from homeassistant.setup import async_setup_component
from homeassistant.util.yaml import load_yaml_dict
from pytest_homeassistant.common import (
    async_fire_time_changed,
    mock_restore_cache,
)

from tests.packages.helpers import _fail, idle
from tools import lamps

PACKAGE = Path(__file__).resolve().parents[2] / "homeassistant" / "packages" / "cave_lamps.yaml"
OFF_BUTTON = "input_button.cave_everything_off"
NIGHT_BUTTON = "input_button.cave_good_night"
PRESSED = "2026-01-01T10:00:00+00:00"
LAMPS = {
    "version": 1,
    "lamps": [
        {"id": "desk", "name": "Desk", "entity": "switch.desk"},
        {"id": "hall", "name": "Hall", "entity": "light.hall"},
        {"id": "shelf", "name": "Shelf", "entity": "switch.shelf"},
        {"id": "garden", "name": "Garden", "entity": "switch.garden"},
    ],
    "good_night": {"stays_on": ["garden"]},
}
ENTITIES = ["switch.desk", "light.hall", "switch.shelf", "switch.garden"]


class Plugs:
    """Stand-in plugs: every ``turn_on`` and ``turn_off`` recorded; ``report`` False leaves the
    state as it was, as a plug that has not answered yet."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.calls: list[tuple[str, str]] = []
        self.report = True
        for domain in ("switch", "light"):
            hass.services.async_register(domain, "turn_off", self._call)
            hass.services.async_register(domain, "turn_on", self._call)

    async def _call(self, call: ServiceCall) -> None:
        entity = call.data["entity_id"]
        entity = entity[0] if isinstance(entity, list) else entity
        self.calls.append((f"{call.domain}.{call.service}", entity))
        if self.report:
            self.hass.states.async_set(entity, "on" if call.service == "turn_on" else "off")

    def set(self, *states: str) -> None:
        for entity, state in zip(ENTITIES, states, strict=True):
            self.hass.states.async_set(entity, state)


@pytest.fixture
def plugs(hass: HomeAssistant) -> Plugs:
    return Plugs(hass)


def automations(data: dict[str, Any] = LAMPS) -> list[dict[str, Any]]:
    heating = lamps.heating_of({"version": 1, "rooms": []})
    found = lamps.automations(lamps.parse(data, heating))
    loaded: list[dict[str, Any]] = yaml.safe_load(lamps.render_automations(found))
    return loaded


async def set_up(hass: HomeAssistant, data: dict[str, Any] = LAMPS) -> None:
    package = load_yaml_dict(str(PACKAGE))
    config = await merge_packages_config(hass, {}, {"cave_lamps": package}, _fail)
    assert await async_setup_component(hass, "input_button", config)
    assert await async_setup_component(hass, "automation", {"automation": automations(data)})
    await hass.async_block_till_done()


async def press(hass: HomeAssistant, button: str) -> None:
    await hass.services.async_call("input_button", "press", {"entity_id": button}, blocking=True)
    await idle(hass)


OFF = "turn_off"


async def test_the_first_press_ever_switches_off_the_lamps_that_are_on_and_no_other(
    hass: HomeAssistant, plugs: Plugs
) -> None:
    await set_up(hass)
    plugs.set("on", "on", "off", "unavailable")
    assert hass.states.get(OFF_BUTTON).state == "unknown"  # type: ignore[union-attr]

    await press(hass, OFF_BUTTON)

    assert plugs.calls == [(f"switch.{OFF}", "switch.desk"), (f"light.{OFF}", "light.hall")]


async def test_good_night_leaves_the_lamp_that_stays_on(hass: HomeAssistant, plugs: Plugs) -> None:
    await set_up(hass)
    plugs.set("on", "off", "on", "on")

    await press(hass, NIGHT_BUTTON)

    assert plugs.calls == [(f"switch.{OFF}", "switch.desk"), (f"switch.{OFF}", "switch.shelf")]
    plugs.calls.clear()
    await press(hass, OFF_BUTTON)
    assert plugs.calls == [(f"switch.{OFF}", "switch.garden")]


async def test_with_nothing_on_a_press_calls_nothing(hass: HomeAssistant, plugs: Plugs) -> None:
    await set_up(hass)
    plugs.set("off", "off", "unavailable", "unknown")

    await press(hass, OFF_BUTTON)
    await press(hass, NIGHT_BUTTON)

    assert plugs.calls == []


@pytest.mark.parametrize("button", [OFF_BUTTON, NIGHT_BUTTON])
async def test_a_second_press_before_the_plugs_report_calls_nothing_again(
    hass: HomeAssistant, plugs: Plugs, button: str, freezer: FrozenDateTimeFactory
) -> None:
    """Pressed twice quickly: the second run waits for the first, which waits for the plugs."""
    await set_up(hass)
    plugs.set("on", "off", "off", "off")
    plugs.report = False

    for _ in range(2):
        await hass.services.async_call(
            "input_button", "press", {"entity_id": button}, blocking=True
        )
        freezer.tick(timedelta(milliseconds=200))  # two presses, two times of press
    for _ in range(20):
        await asyncio.sleep(0)
    assert plugs.calls == [(f"switch.{OFF}", "switch.desk")]
    hass.states.async_set("switch.desk", "off")
    await idle(hass)

    assert plugs.calls == [(f"switch.{OFF}", "switch.desk")]


async def test_a_press_while_the_dusk_run_waits_for_its_plug_switches_only_what_is_on(
    hass: HomeAssistant, plugs: Plugs, freezer: FrozenDateTimeFactory
) -> None:
    data = {
        "version": 1,
        "lamps": [
            {"id": "desk", "name": "Desk", "entity": "switch.desk", "dusk": {"off_at": "23:59"}},
            {"id": "hall", "name": "Hall", "entity": "light.hall"},
        ],
        "good_night": {},
    }
    hass.states.async_set("select.cave_home_mode", "auto")
    assert await async_setup_component(hass, "sun", {})
    await set_up(hass, data)
    hass.states.async_set("switch.desk", "off")
    hass.states.async_set("light.hall", "on")
    plugs.report = False
    sunset = get_astral_event_next(hass, "sunset")
    freezer.move_to(sunset + timedelta(seconds=1))
    async_fire_time_changed(hass)
    for _ in range(20):
        await asyncio.sleep(0)
    assert plugs.calls == [("switch.turn_on", "switch.desk")]  # the dusk run waits

    await hass.services.async_call(
        "input_button", "press", {"entity_id": NIGHT_BUTTON}, blocking=True
    )
    for _ in range(20):
        await asyncio.sleep(0)

    assert plugs.calls[1:] == [(f"light.{OFF}", "light.hall")]
    hass.states.async_set("light.hall", "off")
    hass.states.async_set("switch.desk", "on")
    await idle(hass)


async def test_a_restart_with_a_restored_press_calls_nothing(
    hass: HomeAssistant, plugs: Plugs
) -> None:
    mock_restore_cache(hass, [State(OFF_BUTTON, PRESSED), State(NIGHT_BUTTON, PRESSED)])
    plugs.set("on", "on", "on", "on")
    hass.set_state(CoreState.starting)
    await set_up(hass)
    assert hass.states.get(OFF_BUTTON).state == PRESSED  # type: ignore[union-attr]

    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await idle(hass)

    assert plugs.calls == []


async def test_a_reload_and_a_helper_back_from_unavailable_call_nothing(
    hass: HomeAssistant, plugs: Plugs
) -> None:
    await set_up(hass)
    plugs.set("on", "on", "on", "on")
    package = load_yaml_dict(str(PACKAGE))
    await press(hass, OFF_BUTTON)
    plugs.calls.clear()
    plugs.set("on", "on", "on", "on")

    with patch(
        "homeassistant.config.load_yaml_config_file",
        return_value={"input_button": package["input_button"], "automation": automations()},
    ):
        for domain in ("input_button", "automation"):
            await hass.services.async_call(domain, "reload", blocking=True)
    await idle(hass)
    for button in (OFF_BUTTON, NIGHT_BUTTON):
        hass.states.async_set(button, "unavailable")
        hass.states.async_set(button, PRESSED)
        await idle(hass)

    assert plugs.calls == []
    await press(hass, OFF_BUTTON)  # the automations still run after the reload
    assert len(plugs.calls) == len(ENTITIES)


async def test_one_plug_that_fails_does_not_keep_the_others_on(
    hass: HomeAssistant, plugs: Plugs, expected_errors: list[str]
) -> None:
    expected_errors.append(r"(?s).*Error for call_service at pos 1: the plug does not answer.*")

    async def fail(call: ServiceCall) -> None:
        if call.data["entity_id"] in ("switch.desk", ["switch.desk"]):
            raise RuntimeError("the plug does not answer")
        hass.states.async_set("switch.shelf", "off")
        plugs.calls.append(("switch.turn_off", "switch.shelf"))

    hass.services.async_register("switch", "turn_off", fail)
    await set_up(hass)
    plugs.set("on", "off", "on", "off")

    await hass.services.async_call(
        "input_button", "press", {"entity_id": OFF_BUTTON}, blocking=True
    )
    for _ in range(20):
        await asyncio.sleep(0)

    assert plugs.calls == [("switch.turn_off", "switch.shelf")]
    hass.states.async_set("switch.desk", "off")
    await idle(hass)
