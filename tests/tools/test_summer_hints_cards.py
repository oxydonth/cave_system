"""The summer hints on the dashboard (concept sections 5.15 and 6)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest
import yaml
from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import Template

from tests.tools.test_render_dashboard import home_cards
from tools.render_dashboard import (
    DashboardError,
    build_dashboard,
    check_dashboard,
    damp_line,
    parse_home,
    render,
    render_file,
)

HINTS = Path(__file__).parent / "golden_hints"
TILE = {"type": "tile", "entity": "switch.cave_summer_hints", "name": {"type": "entity"}}


def _data() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load((HINTS / "heating.yaml").read_text())
    return data


def test_the_golden_home_renders_as_reviewed_byte_for_byte() -> None:
    actual = render_file(HINTS / "heating.yaml")
    golden = HINTS / "dashboard.yaml"
    if os.environ.get("UPDATE_GOLDEN"):
        golden.write_text(actual, encoding="utf-8")
    assert actual == golden.read_text(encoding="utf-8")


def test_the_switch_and_the_marked_rooms_lines() -> None:
    dashboard = build_dashboard(parse_home(_data()))
    cards = home_cards(dashboard)
    assert cards.count(TILE) == 1
    text = render(dashboard)
    # Start view and the heated room's page for the workshop, start view for the cellar.
    assert text.count("states('binary_sensor.cave_workshop_airing_damp')") == 2
    assert text.count("states('binary_sensor.cave_cellar_airing_damp')") == 1
    assert "cave_room_a_airing_damp" not in text
    assert check_dashboard(dashboard) == []


def test_without_the_block_a_mark_adds_nothing() -> None:
    data = _data()
    del data["summer_hints"]
    text = render(build_dashboard(parse_home(data)))
    assert "airing_damp" not in text
    assert "cave_summer_hints" not in text


def test_a_block_that_is_not_a_mapping_is_refused() -> None:
    with pytest.raises(DashboardError, match=r"^summer_hints: expected a mapping"):
        parse_home({**_data(), "summer_hints": True})


@pytest.mark.parametrize(
    ("state", "english", "german"),
    [
        ("on", "Airing brings damp in now", "Lüften bringt jetzt Feuchte hinein"),
        ("off", "Airing does no harm now", "Lüften schadet jetzt nicht"),
        (
            "unavailable",
            "Whether airing does harm is not known",
            "Ob Lüften schadet, ist nicht bekannt",
        ),
    ],
)
async def test_the_line_says_it_in_the_message_language(
    hass: HomeAssistant, state: str, english: str, german: str
) -> None:
    room = parse_home(_data()).watched_rooms[0]
    content = damp_line(room)["content"]
    hass.states.async_set("binary_sensor.cave_cellar_airing_damp", state)
    assert Template(content, hass).async_render() == english
    hass.states.async_set("input_select.cave_message_language", "Deutsch")
    assert Template(content, hass).async_render() == german
