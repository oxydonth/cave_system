"""The cooling card's template, rendered by Home Assistant's own template engine, strictly, as
the markdown card does.

The cooled room's climate entity and problem sensor are set by hand here with the attributes of
concept section 14.5 (``source``, ``cooling``, ``unit_target``, ``unit_reported_target``,
``override_until`` and ``protection_until`` as ISO 8601 times or none; ``messages``), as the
season's tests set the sensors they read.
"""

from pathlib import Path
from typing import Any

import pytest
import yaml
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import Template

from tools.render_dashboard import render_file

GOLDEN = Path(__file__).parents[1] / "golden" / "cooling"
CLIMATE = "climate.cave_cooling_bedroom"
PROBLEM = "binary_sensor.cave_cooling_bedroom_problem"


@pytest.fixture(autouse=True)
async def berlin(hass: HomeAssistant) -> None:
    """The home's time zone, so that a time is shown as the clock on the wall reads it."""
    await hass.config.async_set_time_zone("Europe/Berlin")


def _template() -> str:
    dashboard = yaml.safe_load(
        render_file(GOLDEN / "heating.yaml", cooling=GOLDEN / "cooling.yaml")
    )
    (more,) = (view for view in dashboard["views"] if view["path"] == "more")
    for section in more["sections"]:
        for card in section["cards"]:
            if card["type"] == "markdown" and CLIMATE in card["content"]:
                return str(card["content"])
    raise AssertionError("no cooling template for the bedroom")


def _text(hass: HomeAssistant) -> str:
    return str(Template(_template(), hass).async_render(parse_result=False, strict=True))


def _render(hass: HomeAssistant) -> list[str]:
    return [line for line in _text(hass).splitlines() if line.strip()]


def _room(hass: HomeAssistant, state: str = "cool", **attributes: Any) -> None:
    hass.states.async_set(
        CLIMATE,
        state,
        {
            "current_temperature": 26.5,
            "temperature": 25.0,
            "source": "sensor.bedroom_temperature",
            "cooling": False,
            "unit_target": None,
            "unit_reported_target": None,
            "override_until": None,
            "protection_until": None,
            **attributes,
        },
    )


async def test_before_the_integration_has_loaded(hass: HomeAssistant) -> None:
    assert _render(hass) == ["Not known yet.", "No problem."]
    _room(hass, STATE_UNAVAILABLE)
    hass.states.async_set(PROBLEM, STATE_UNAVAILABLE)
    assert _render(hass) == ["Not known yet.", "No problem."]


async def test_the_deciding_temperature_names_its_source(hass: HomeAssistant) -> None:
    hass.states.async_set("sensor.bedroom_temperature", "26.5", {"friendly_name": "Bettsensor"})
    _room(hass)
    assert _render(hass)[0] == "- **Deciding temperature**: 26.5 °C, Bettsensor"
    # A stale sensor: the air conditioner's own reading decides, and the card says so.
    _room(hass, current_temperature=27.0, source="climate.air_conditioner")
    assert _render(hass)[0] == (
        "- **Deciding temperature**: 27.0 °C, the air conditioner's own reading"
    )
    # Neither reading.
    _room(hass, current_temperature=None, source=None)
    assert _render(hass)[0] == "- **Deciding temperature**: none"


async def test_whether_the_unit_cools_and_at_which_target(hass: HomeAssistant) -> None:
    _room(hass)
    assert _render(hass)[1] == "- **The air conditioner does not cool**"
    _room(hass, cooling=True, unit_target=24.0, unit_reported_target=24.0)
    assert _render(hass)[1] == "- **The air conditioner cools** at 24.0 °C"
    # The unit rounded what it was sent (concept rule C10): both are shown.
    _room(hass, cooling=True, unit_target=23.5, unit_reported_target=24.0)
    assert _render(hass)[1] == "- **The air conditioner cools** at 23.5 °C (it shows 24.0 °C)"


async def test_a_change_at_the_unit_and_the_compressors_rest_with_their_end(
    hass: HomeAssistant,
) -> None:
    _room(
        hass,
        override_until="2026-07-14T16:30:00+00:00",
        protection_until="2026-07-14T10:05:00+00:00",
    )
    assert _render(hass)[2:4] == [
        "- A change at the air conditioner holds until 18:30",
        "- The compressor rests until 12:05",
    ]


async def test_a_problem_with_its_messages_after_a_blank_line(hass: HomeAssistant) -> None:
    _room(hass)
    hass.states.async_set(
        PROBLEM,
        "on",
        {"messages": ["The air conditioner cannot be reached.", "Bettsensor is stale."]},
    )
    lines = _render(hass)
    assert lines[2:] == [
        "**Problem:**",
        "- The air conditioner cannot be reached\\.",
        "- Bettsensor is stale\\.",
    ]
    # Without the blank line Markdown would read the problem as part of the last bullet.
    assert "\n\n**Problem:**" in _text(hass)
    hass.states.async_set(PROBLEM, "off", {"messages": []})
    assert _render(hass)[2:] == ["No problem."]
    assert "\n\nNo problem." in _text(hass)
