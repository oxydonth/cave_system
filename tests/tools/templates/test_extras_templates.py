"""The templates of the page "Extras" in a real Home Assistant (work package 102): a switch on
and off, an integration that is not running, a device that is only out of reach, a helper that is
empty or set, and a room's name whatever it holds. Invented homes.
"""

from __future__ import annotations

import itertools
from pathlib import Path
from typing import Any

import pytest
import yaml
from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import Template

from tests.tools.dashboard_inputs import Home, render_home
from tools import dashboard_texts
from tools.render_dashboard import markdown_text

_HOMES = itertools.count()


async def _shown(hass: HomeAssistant, home: Home, tmp_path: Path, language: str = "en") -> str:
    """The text of the page's cards, rendered."""
    text = render_home(home, tmp_path / str(next(_HOMES)), language)[5]
    (view,) = yaml.safe_load(text)["views"]
    return "\n\n".join(
        str(Template(card["content"], hass).async_render(parse_result=False))
        for section in view["sections"]
        for card in section["cards"]
    )


def _state_of(shown: str, name: str) -> str:
    """The first line of the option called ``name``: its name and state."""
    (line,) = [line for line in shown.splitlines() if line.startswith(f"**{name}**")]
    return line.removeprefix(f"**{name}**").removeprefix(" · ")


def _heating(**more: Any) -> dict[str, Any]:
    room = {"id": "attic", "name": "Attic", "trvs": [{"entity": "climate.attic_trv"}]}
    return {"version": 1, "rooms": [room], **more}


_SWITCHED: list[tuple[str, str, str, str]] = [
    ("window_reminder", "Window reminder", "window_reminder", "switched off"),
    ("preheat", "Pre-heat", "preheat", "learns only"),
    ("mould", "Mould protection", "mould_protection", "warns only"),
]


@pytest.mark.parametrize(("block", "name", "switch", "off"), _SWITCHED)
async def test_a_switch_shows_its_state_in_words(
    hass: HomeAssistant, tmp_path: Path, block: str, name: str, switch: str, off: str
) -> None:
    home = {"heating": _heating(**{block: {}})}
    hass.states.async_set(f"switch.cave_{switch}", "on")
    assert _state_of(await _shown(hass, home, tmp_path), name) == "Set up · acts"

    hass.states.async_set(f"switch.cave_{switch}", "off")
    assert _state_of(await _shown(hass, home, tmp_path), name) == f"Set up · {off}"


@pytest.mark.parametrize("language", dashboard_texts.LANGUAGES)
async def test_a_feature_whose_switch_is_not_there_is_not_running(
    hass: HomeAssistant, tmp_path: Path, language: str
) -> None:
    """Not loaded, or its applied copy refused: the entity is missing, or only restored."""
    home = {"heating": _heating(window_reminder={})}
    name = dashboard_texts.TEXTS["extras_window_reminder_name"][language]
    said = dashboard_texts.TEXTS["extras_not_running"][language]

    assert _state_of(await _shown(hass, home, tmp_path, language), name) == said

    hass.states.async_set("switch.cave_window_reminder", "unavailable", {"restored": True})
    assert _state_of(await _shown(hass, home, tmp_path, language), name) == said


async def test_an_integration_is_running_while_its_entity_is_provided(
    hass: HomeAssistant, tmp_path: Path
) -> None:
    home = {"heating": _heating(insights={}), "bins": {"version": 1, "bins": []}}
    said = "Set up, but not running: see Settings → Repairs."

    shown = await _shown(hass, home, tmp_path)
    assert _state_of(shown, "Insights") == said
    assert _state_of(shown, "Bin days") == said

    hass.states.async_set("select.cave_home_mode", "auto")
    hass.states.async_set("sensor.cave_bins", "unavailable", {"restored": True})
    shown = await _shown(hass, home, tmp_path)
    assert _state_of(shown, "Insights") == "Set up"
    assert _state_of(shown, "Bin days") == said

    # A device out of reach leaves its entity unavailable, which is not "not running".
    hass.states.async_set("sensor.cave_bins", "unavailable")
    assert _state_of(await _shown(hass, home, tmp_path), "Bin days") == "Set up"


@pytest.mark.parametrize(
    ("value", "state"),
    [
        ("", "Not set up"),
        ("   ", "Not set up"),
        ("unknown", "Not set up"),
        ("notify.mobile_app_zzmarked", "Set up"),
    ],
)
async def test_a_helper_is_set_up_or_not_and_its_value_is_never_shown(
    hass: HomeAssistant, tmp_path: Path, value: str, state: str
) -> None:
    hass.states.async_set("input_text.cave_notify_service", value)

    shown = await _shown(hass, {"heating": _heating()}, tmp_path)

    assert _state_of(shown, "Messages to the phone") == state
    assert "zzmarked" not in shown


async def test_the_welcome_music_says_its_switch(hass: HomeAssistant, tmp_path: Path) -> None:
    home = {
        "heating": _heating(presence=["person.guest"]),
        "tv": {
            "version": 1,
            "name": "TV",
            "tv": "media_player.tv",
            "cast": "media_player.cast",
            "welcome": {"video": "example-id_", "from": "17:00", "until": "21:00", "volume": 20},
        },
    }
    hass.states.async_set("input_boolean.cave_tv_welcome", "off")

    shown = await _shown(hass, home, tmp_path)

    assert _state_of(shown, "Music when coming home") == "Set up · switched off"


async def test_a_rooms_name_is_shown_as_the_file_has_it(
    hass: HomeAssistant, tmp_path: Path
) -> None:
    name = '*A* <b>`{{ 1 }}` {% x %} "q"'
    room = {"id": "a", "name": name, "trvs": [], "follows_away": False}

    shown = await _shown(hass, {"heating": {"version": 1, "rooms": [room], "mould": {}}}, tmp_path)

    assert f"In: {markdown_text(name)}." in shown
    assert f"Not: {markdown_text(name)} (no temperature sensor)." in shown
