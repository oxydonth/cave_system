"""On our way's sentence (work package 109), rendered by Home Assistant's own template engine,
strictly, as the markdown card does. Every date is synthetic."""

from __future__ import annotations

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import Template

from tools import render_dashboard as generator

WAY = "switch.cave_on_our_way"


@pytest.mark.parametrize(
    ("language", "said"),
    [
        (
            "en",
            "The rooms are warming up until you arrive, until 00:05 at the latest. "
            "Tap here to stop.",
        ),
        (
            "de",
            "Die Räume heizen auf, bis ihr da seid, längstens bis 00:05. "
            "Zum Abbrechen hier tippen.",
        ),
    ],
)
async def test_it_says_until_when_by_the_clock_on_the_wall(
    hass: HomeAssistant, language: str, said: str
) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")
    with generator.speaking(language):
        source = generator.on_our_way_template()

    def shown() -> str:
        return str(Template(source, hass).async_render(parse_result=False, strict=True)).strip()

    assert shown() == ""  # before the switch exists
    hass.states.async_set(WAY, "off", {"until": None})
    assert shown() == ""
    hass.states.async_set(WAY, "on", {"until": "2030-01-09T23:05:12+00:00"})
    assert shown() == said
