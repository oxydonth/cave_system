"""The season's text in the home's section, rendered by Home Assistant's own template engine,
strictly, as the markdown card does.

``sensor.cave_season`` is set by hand here with the attributes concept section 5.7 gives it
(``since``, an ISO 8601 time or none; ``held``; ``streak``; ``weather``), and
``select.cave_home_mode`` with its attribute ``set_by``, as the maintenance templates' tests set
the sensors they read.
"""

from pathlib import Path
from typing import Any

import pytest
import yaml
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import Template

from tests.tools.parts import home_cards
from tools.render_dashboard import SEASON, render_file

GOLDEN = Path(__file__).parents[1] / "golden" / "weather"
HELD = (
    "**A hand change holds**: the summer mode leaves the home mode as it is until the season "
    "changes."
)


def _template() -> str:
    dashboard = yaml.safe_load(render_file(GOLDEN / "heating.yaml"))
    for card in home_cards(dashboard):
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


HAND_OFF = "**The home mode off was set by hand**: the summer mode never switches it to auto."
AWAY = "**The home mode is away**: the summer mode never changes it."


def _mode(hass: HomeAssistant, mode: str, set_by: str) -> None:
    hass.states.async_set("select.cave_home_mode", mode, {"set_by": set_by})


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


@pytest.mark.parametrize("held", [True, False])
async def test_an_off_set_by_hand_is_never_switched_to_auto_held_or_not(
    hass: HomeAssistant, held: bool
) -> None:
    """A hand off set in summer is held until the heating season begins, and then no longer, but
    the summer mode never switches it to auto either way (S5, S6): the text says that, not that
    nothing holds."""
    _mode(hass, "off", "hand")
    _season(hass, "heating", since="2026-10-01T22:05:00+00:00", held=held)

    assert _render(hass) == ["Since 2 October 2026, 00:05.", HAND_OFF]


@pytest.mark.parametrize("held", [True, False])
async def test_away_is_never_changed_held_or_not(hass: HomeAssistant, held: bool) -> None:
    _mode(hass, "away", "hand")
    _season(hass, "summer", since="2026-06-03T00:01:00+02:00", held=held)

    assert _render(hass) == ["Since 3 June 2026, 00:01.", AWAY]


@pytest.mark.parametrize(
    ("mode", "set_by", "held", "line"),
    [
        ("off", "summer", False, "No hand change holds."),
        ("auto", "hand", True, HELD),
        ("auto", "hand", False, "No hand change holds."),
        ("auto", "summer", False, "No hand change holds."),
    ],
)
async def test_the_summer_modes_own_off_and_auto_by_the_hold(
    hass: HomeAssistant, mode: str, set_by: str, held: bool, line: str
) -> None:
    _mode(hass, mode, set_by)
    _season(hass, "summer", since="2026-06-03T00:01:00+02:00", held=held)

    assert _render(hass) == ["Since 3 June 2026, 00:01.", line]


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
