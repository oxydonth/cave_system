"""The lines of rule F3 and F4 on the heating dashboard (concept section 23.2), rendered by Home
Assistant's own template engine, as a file of each language holds them.
"""

from __future__ import annotations

import re
import warnings
from typing import Any

import jinja2
import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import Template

from tools import render_dashboard, tv

FILE = {
    "version": 1,
    "name": "Living [room] TV",
    "tv": "media_player.tv",
    "cast": "media_player.cast",
}
CAST = "media_player.cast"
TV = "media_player.tv"
NAME = r"**Living \[room\] TV**"
UNREACHABLE = {
    "en": "Off\n\nNot reachable. Switch it on with its own remote control.",
    "de": "Aus\n\nNicht erreichbar. Schalte ihn mit seiner eigenen Fernbedienung ein.",
}


def shown(hass: HomeAssistant, source: dict[str, Any] | None = None, language: str = "en") -> str:
    with render_dashboard.speaking(language):
        template = render_dashboard.tv_template(tv.parse(source or FILE))
    return str(Template(template, hass).async_render(parse_result=False)).strip()


def playing(hass: HomeAssistant, state: str = "playing", **attributes: Any) -> None:
    hass.states.async_set(TV, "on", {"app_id": "com.netflix.ninja"})
    hass.states.async_set(CAST, state, attributes)


@pytest.mark.parametrize("language", ["en", "de"])
@pytest.mark.parametrize("state", ["unavailable", "unknown", None])
async def test_a_tv_that_cannot_be_reached_says_off_and_how_to_switch_it_on(
    hass: HomeAssistant, state: str | None, language: str
) -> None:
    if state is not None:
        hass.states.async_set(TV, state)

    assert shown(hass, language=language) == f"{NAME}\n\n{UNREACHABLE[language]}"


@pytest.mark.parametrize(("language", "off"), [("en", "Off"), ("de", "Aus")])
async def test_a_tv_that_is_off_says_off_whatever_cast_says(
    hass: HomeAssistant, language: str, off: str
) -> None:
    playing(hass, media_title="Film")
    hass.states.async_set(TV, "off")

    assert shown(hass, language=language) == f"{NAME}\n\n{off}"


@pytest.mark.parametrize("state", ["playing", "paused", "buffering"])
async def test_what_cast_plays_is_named_with_its_app(hass: HomeAssistant, state: str) -> None:
    playing(hass, state, media_title="A film", app_name="Netflix")

    assert shown(hass) == f"{NAME}\n\nA film · Netflix"


@pytest.mark.parametrize("state", ["off", "idle", "unavailable"])
async def test_otherwise_the_app_in_front_or_on(hass: HomeAssistant, state: str) -> None:
    playing(hass, state, media_title="Yesterday's film")
    assert shown(hass) == f"{NAME}\n\nNetflix"

    hass.states.async_set(TV, "on", {"app_id": "com.example.unknown"})
    assert shown(hass) == f"{NAME}\n\nOn"
    assert shown(hass, language="de") == f"{NAME}\n\nAn"


async def test_without_cast_and_without_a_title_it_is_the_app(hass: HomeAssistant) -> None:
    playing(hass, media_title=None, app_name="Netflix")
    assert shown(hass) == f"{NAME}\n\nNetflix"

    playing(hass, media_title="A film")
    source = {key: value for key, value in FILE.items() if key != "cast"}
    assert shown(hass, source) == f"{NAME}\n\nNetflix"


HOSTILE = [
    "<img src=x onerror=alert(1)>",
    "![a](http://example.invalid/pixel.png)",
    "[click](http://example.invalid)",
    "{{ states('person.someone') }}",
    "{% for x in range(9) %}",
    "\"quoted\" 'quoted' `code`",
    "# heading\n\n| a | b |\r\n- item",
    "a\\b",
]


@pytest.mark.parametrize("title", HOSTILE)
async def test_a_hostile_title_is_text(hass: HomeAssistant, title: str) -> None:
    playing(hass, media_title=title, app_name=title)

    line = shown(hass).split("\n\n", 1)[1]

    assert "\n" not in line
    # Every punctuation character of the two texts has its backslash, so Markdown and HTML read
    # nothing of it as more than a character; the middle dot between them is ours.
    bare = re.sub(r"\\[!-/:-@\[-`{-~]", "", line)
    assert not re.search(r"[!-/:-@\[-`{-~]", bare), line
    assert re.sub(r"\\(.)", r"\1", line) == " · ".join([" ".join(title.split())] * 2)


async def test_a_long_title_is_cut_at_eighty_characters(hass: HomeAssistant) -> None:
    playing(hass, media_title="x" * 5000)

    assert shown(hass) == f"{NAME}\n\n{'x' * 79}…"

    playing(hass, media_title="y" * 80)
    assert shown(hass) == f"{NAME}\n\n{'y' * 80}"


async def test_a_title_cut_after_a_word_has_no_blank_before_the_sign(hass: HomeAssistant) -> None:
    playing(hass, media_title="x" * 78 + " and more")

    assert shown(hass) == f"{NAME}\n\n{'x' * 78}\N{HORIZONTAL ELLIPSIS}"


def test_the_cards_template_has_no_escape_that_jinja_will_refuse() -> None:
    template = render_dashboard.tv_template(tv.parse(FILE))

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        jinja2.Environment(autoescape=True).parse(template)
