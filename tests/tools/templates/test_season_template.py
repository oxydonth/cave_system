"""The season's text in the home's section, rendered by Home Assistant's own template engine,
strictly, as the markdown card does.

``sensor.cave_season`` is set by hand here with the attributes concept section 5.7 gives it
(``since``, an ISO 8601 time or none; ``held``; ``streak``; ``weather``), as the maintenance
templates' tests set the sensors they read.
"""

from pathlib import Path
from typing import Any

import pytest
import yaml
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import Template

from tools.render_dashboard import SEASON, render_file

GOLDEN = Path(__file__).parents[1] / "golden" / "weather"
HELD = (
    "**A hand change holds**: the summer mode leaves the home mode as it is until the season "
    "changes."
)


def _template() -> str:
    dashboard = yaml.safe_load(render_file(GOLDEN / "heating.yaml"))
    for card in dashboard["views"][0]["sections"][0]["cards"]:
        if card["type"] == "markdown" and card.get("entity_id") == [SEASON]:
            return str(card["content"])
    raise AssertionError("no season text in the home's section")


def _render(hass: HomeAssistant) -> list[str]:
    text = Template(_template(), hass).async_render(parse_result=False, strict=True)
    return [line for line in str(text).splitlines() if line.strip()]


@pytest.fixture(autouse=True)
async def berlin(hass: HomeAssistant) -> None:
    """The home's time zone, so that a time is shown as the clock on the wall reads it."""
    await hass.config.async_set_time_zone("Europe/Berlin")


def _season(hass: HomeAssistant, state: str, **attributes: Any) -> None:
    hass.states.async_set(
        SEASON, state, {"streak": 0, "weather": "ok", "device_class": "enum", **attributes}
    )


async def test_before_the_integration_has_loaded(hass: HomeAssistant) -> None:
    assert _render(hass) == ["The season is not available."]
    hass.states.async_set(SEASON, STATE_UNAVAILABLE)
    assert _render(hass) == ["The season is not available."]


async def test_summer_since_a_local_time_and_nothing_held(hass: HomeAssistant) -> None:
    _season(hass, "summer", since="2026-06-03T00:01:00+02:00", held=False)

    assert _render(hass) == ["Since 3 June 2026, 00:01.", "No hand change holds."]


async def test_a_time_in_utc_is_shown_in_the_homes_time_zone(hass: HomeAssistant) -> None:
    """22:05 UTC on 1 October is 00:05 on 2 October in Berlin (summer time)."""
    _season(hass, "heating", since="2026-10-01T22:05:00+00:00", held=True)

    assert _render(hass) == ["Since 2 October 2026, 00:05.", HELD]


async def test_an_unknown_season_says_that_the_summer_mode_changes_nothing(
    hass: HomeAssistant,
) -> None:
    _season(hass, "unknown", since="2026-11-20T00:00:30+01:00", held=True, weather="missing")

    assert _render(hass) == [
        "Since 20 November 2026, 00:00.",
        "Without a season the summer mode changes nothing.",
        HELD,
    ]


@pytest.mark.parametrize(
    "attributes",
    [{"since": None, "held": False}, {"since": "not a time"}, {}],
    ids=["none", "not_a_time", "no_attributes"],
)
async def test_a_season_not_judged_yet(hass: HomeAssistant, attributes: dict[str, Any]) -> None:
    """At the first start there is no time to show; a missing attribute is no error."""
    hass.states.async_set(SEASON, "unknown", attributes)

    assert _render(hass) == [
        "Not judged yet.",
        "Without a season the summer mode changes nothing.",
        "No hand change holds.",
    ]


async def test_each_line_is_a_paragraph_of_its_own(hass: HomeAssistant) -> None:
    """The markdown card turns a single line break into a ``<br>`` inside one paragraph; the
    browser check reads the text of the card's innermost elements, which such a paragraph is
    not. So the lines are separated by a blank line, each a paragraph."""
    _season(hass, "unknown", since=None, held=True)

    text = str(Template(_template(), hass).async_render(parse_result=False, strict=True))
    assert text.strip().split("\n\n") == [
        "Not judged yet.",
        "Without a season the summer mode changes nothing.",
        HELD,
    ]
