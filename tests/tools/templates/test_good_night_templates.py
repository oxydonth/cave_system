"""The two lines under "Everything off" and "Good night" (rules B13 and B14), rendered by a real
Home Assistant in both languages."""

from __future__ import annotations

from typing import Any

import pytest
import yaml
from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import Template

from tools import lamps as lamp_file
from tools import render_dashboard

HOSTILE = "Lamp *1* {{ 7 * 7 }} <b>"
ESCAPED = "Lamp \\*1\\* {{ 7 \\* 7 }} \\<b\\>"
HEATING: dict[str, Any] = {
    "version": 1,
    "rooms": [{"id": "kitchen", "name": "Kitchen", "trvs": ["climate.kitchen"]}],
    "window_reminder": {"other_rooms": [{"id": "cellar", "name": "Cellar", "windows": []}]},
    "watched_rooms": [{"id": "bath", "name": "Bath_1", "temperature_sensor": "sensor.bath"}],
}
LAMPS = {
    "version": 1,
    "lamps": [
        {"id": "desk", "name": HOSTILE, "entity": "switch.desk"},
        {"id": "hall", "name": "Hall", "entity": "light.hall"},
        {"id": "garden", "name": "Garden", "entity": "switch.garden"},
    ],
    "good_night": {"stays_on": ["garden"]},
}


def content(data: dict[str, Any] = LAMPS, language: str = "en") -> str:
    home = render_dashboard.parse_home(HEATING)
    parsed = lamp_file.parse(data, lamp_file.heating_of(HEATING))
    with render_dashboard.speaking(language):
        night = parsed.stays_on is not None
        windows = render_dashboard.windows_line_template(home) if night else ""
        markdown = render_dashboard.good_night_cards(parsed, windows)[-1]
    assert markdown["type"] == "markdown"
    # Through the YAML that the generator writes, as Home Assistant reads it.
    return str(yaml.safe_load(yaml.safe_dump(markdown))["content"])


async def lines(
    hass: HomeAssistant, data: dict[str, Any] = LAMPS, language: str = "en"
) -> list[str]:
    rendered = Template(content(data, language), hass).async_render(parse_result=False)
    return [line for line in rendered.split("\n") if line]


def plugs(hass: HomeAssistant, desk: str, hall: str, garden: str) -> None:
    hass.states.async_set("switch.desk", desk)
    hass.states.async_set("light.hall", hall)
    hass.states.async_set("switch.garden", garden)


def windows(hass: HomeAssistant, opened: list[tuple[str, str]], watched: int) -> None:
    hass.states.async_set(
        "sensor.cave_open_windows",
        str(len(opened)),
        {
            "rooms": [{"id": i, "name": "from the sensor", "source": s} for i, s in opened],
            "watched": [{"id": str(i)} for i in range(watched)],
        },
    )


@pytest.mark.parametrize(
    ("states", "english", "deutsch"),
    [
        (
            ("on", "off", "on"),
            f"On: {ESCAPED}, Garden (stays on).",
            f"An: {ESCAPED}, Garden (bleibt an).",
        ),
        (("off", "off", "off"), "No lamp is on.", "Keine Lampe ist an."),
        (
            ("unavailable", "on", "off"),
            f"On: Hall. Not reachable: {ESCAPED}.",
            f"An: Hall. Nicht erreichbar: {ESCAPED}.",
        ),
        (
            ("off", "unknown", "off"),
            "No reachable lamp is on. Not reachable: Hall.",
            "Keine erreichbare Lampe ist an. Nicht erreichbar: Hall.",
        ),
    ],
)
async def test_the_lamps_line(
    hass: HomeAssistant, states: tuple[str, str, str], english: str, deutsch: str
) -> None:
    plugs(hass, *states)
    windows(hass, [], 3)

    assert (await lines(hass))[0] == english
    assert (await lines(hass, language="de"))[0] == deutsch


@pytest.mark.parametrize(
    ("opened", "watched", "english", "deutsch"),
    [
        ([], 3, "No open window known.", "Kein offenes Fenster bekannt."),
        (
            [],
            1,
            "No open window known. Watched: 1 of 3 rooms.",
            "Kein offenes Fenster bekannt. Überwacht: 1 von 3 Räumen.",
        ),
        (
            [("kitchen", "contact"), ("cellar", "contact")],
            3,
            "Window open: Kitchen, Cellar.",
            "Fenster offen: Kitchen, Cellar.",
        ),
        (
            [("kitchen", "detection"), ("bath", "guess")],
            2,
            "Maybe open: Kitchen, Bath\\_1. Watched: 2 of 3 rooms.",
            "Vielleicht offen: Kitchen, Bath\\_1. Überwacht: 2 von 3 Räumen.",
        ),
        (
            [("kitchen", "guess"), ("cellar", "contact")],
            3,
            "Window open: Cellar. Maybe open: Kitchen.",
            "Fenster offen: Cellar. Vielleicht offen: Kitchen.",
        ),
    ],
)
async def test_the_windows_line(
    hass: HomeAssistant,
    opened: list[tuple[str, str]],
    watched: int,
    english: str,
    deutsch: str,
) -> None:
    plugs(hass, "off", "off", "off")
    windows(hass, opened, watched)

    assert (await lines(hass))[1].strip() == english
    assert (await lines(hass, language="de"))[1].strip() == deutsch


async def test_without_the_sensor_nothing_is_said_to_be_closed(hass: HomeAssistant) -> None:
    plugs(hass, "off", "off", "off")

    assert (await lines(hass))[1] == "No open window known. Watched: 0 of 3 rooms."


async def test_without_good_night_there_is_the_lamps_line_only(hass: HomeAssistant) -> None:
    plugs(hass, "off", "off", "on")
    data = {key: value for key, value in LAMPS.items() if key != "good_night"}

    assert await lines(hass, data) == ["On: Garden."]
