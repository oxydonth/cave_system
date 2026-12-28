"""What only the demo asks the bootstrap for, against a real Home Assistant: the household's list
and calendar, the template helpers that stand in for a camera and a TV, and a switch left off."""

from __future__ import annotations

import importlib
import importlib.util
import sys
from collections.abc import AsyncIterator
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from cave_ops.commands.demo import GUEST_SWITCH, PRESENCE_SWITCH, bootstrap_settings
from tests.bootstrap.conftest import Home, _StubLibrary
from tools.bootstrap import BootstrapError, Settings

# The test library does not install ical, the client library of Home Assistant's local lists.
ICAL = (
    "ical",
    "ical.calendar",
    "ical.calendar_stream",
    "ical.compat",
    "ical.event",
    "ical.exceptions",
    "ical.store",
    "ical.todo",
    "ical.types",
)


@pytest.fixture
async def local_lists(hass: Any, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[None]:
    """The config flows of Local to-do and Local calendar, and their entries set up without
    ical: what is checked here is that the bootstrap's answers fit the flows."""
    before = set(sys.modules)
    missing = importlib.util.find_spec("ical") is None
    if missing:
        for name in ICAL:
            monkeypatch.setitem(sys.modules, name, _StubLibrary(name))
    domains = ("local_todo", "local_calendar")
    for domain in domains:
        importlib.import_module(f"homeassistant.components.{domain}.config_flow")
    set_up, unload = AsyncMock(return_value=None), AsyncMock(return_value=None)
    with (
        patch("homeassistant.requirements.RequirementsManager.async_process_requirements"),
        patch("homeassistant.components.local_todo.async_setup_entry", set_up),
        patch("homeassistant.components.local_todo.async_unload_entry", unload),
        patch("homeassistant.components.local_calendar.async_setup_entry", set_up),
        patch("homeassistant.components.local_calendar.async_unload_entry", unload),
    ):
        yield
        for domain in domains:
            for entry in hass.config_entries.async_entries(domain):
                await hass.config_entries.async_unload(entry.entry_id)
    if missing:
        for name in set(sys.modules) - before:
            if name.startswith(("homeassistant.components.local_", "ical")):
                del sys.modules[name]


def demo_changes() -> dict[str, Any]:
    """The fields of the settings that ``cave demo`` sets for its helpers, as it sends them."""
    env = {
        "CAVE_HA_OWNER_NAME": "Max",
        "CAVE_HA_OWNER_USER": "max",
        "CAVE_HA_OWNER_PASSWORD": "unused",
        "TZ": "Europe/Berlin",
        "CAVE_MQTT_USER": "cave",
        "CAVE_MQTT_PASSWORD": "unused",
    }
    parsed = Settings.from_json(bootstrap_settings(env, 10))
    return {
        "switches": tuple(s for s in parsed.switches if s[0] in (GUEST_SWITCH[0],)),
        "switches_off": parsed.switches_off,
        "local_todo": parsed.local_todo,
        "local_calendar": parsed.local_calendar,
        "templates": parsed.templates,
    }


async def test_the_demos_helpers_are_set_up_once_and_the_guest_switch_stays_off(
    home: Home, local_lists: None
) -> None:
    changes = demo_changes()
    assert PRESENCE_SWITCH[0] not in changes["switches_off"]

    run = await home.run(**changes)
    await home.hass.async_block_till_done()

    assert run.ok, run.output
    states = {state.entity_id: state.state for state in home.hass.states.async_all()}
    assert states[GUEST_SWITCH[0]] == "off"
    assert states["media_player.demo_tv"] == "off"
    # Off from the start, not unknown until the camera's rule switches it.
    assert states["switch.demo_camera_motion_detection"] == "off"
    # The event has fired once: it has a time of day as its state, not "unknown".
    assert states["event.demo_camera_motion"] not in ("unknown", "unavailable")
    assert [e.title for e in home.hass.config_entries.async_entries("local_todo")] == [
        "Demo shopping"
    ]
    assert [e.title for e in home.hass.config_entries.async_entries("local_calendar")] == [
        "Demo home"
    ]

    again = await home.run(**changes)

    assert again.ok, again.output
    assert again.last_line.endswith("nothing to change"), again.output
    assert len(home.hass.config_entries.async_entries("template")) == 3


@pytest.mark.parametrize("templates", [{}, [{"type": "switch"}], [{"type": 1, "options": {}}]])
def test_the_templates_setting_is_checked(templates: object) -> None:
    with pytest.raises(BootstrapError, match="templates"):
        Settings.from_json(
            {
                "owner_name": "Max",
                "owner_user": "max",
                "owner_password": "p",
                "time_zone": "Europe/Berlin",
                "mqtt_host": "h",
                "mqtt_user": "u",
                "mqtt_password": "p",
                "templates": templates,
            }
        )
