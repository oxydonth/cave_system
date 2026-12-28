"""What cannot call ``shown.py`` is held to its rules (work package 119): the generator's
``markdown_text`` (``tools/`` imports nothing from an integration) and the templates that the
running home renders. One list of difficult texts goes through each of them, the templates in a
real Home Assistant, and through the rule of the same purpose."""

from __future__ import annotations

import re
import string
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import Template
from homeassistant.util.yaml import load_yaml_dict

from custom_components.cave_costs import shown
from tests.difficult_texts import TEXTS
from tools import render_dashboard as dashboard
from tools import tv as tv_file

PACKAGE = Path(__file__).parents[3] / "homeassistant" / "packages" / "cave_notifications.yaml"


def _render(hass: HomeAssistant, template: str, **variables: object) -> str:
    return str(Template(template, hass).async_render(variables, parse_result=False))


@pytest.mark.parametrize("text", TEXTS, ids=ascii)
def test_the_generator_escapes_a_name_as_the_module_does(text: str) -> None:
    assert dashboard.markdown_text(text) == shown.markdown_own(text)


@pytest.mark.parametrize("macro", ["cave_name", "cave_sentence"])
async def test_the_dashboards_macros_escape_as_the_module_does(
    hass: HomeAssistant, macro: str
) -> None:
    template = dashboard._with_helpers(f"{{{{ {macro}(value) }}}}")
    for text in TEXTS:
        assert _render(hass, template, value=text) == shown.markdown_own(text), ascii(text)


async def test_a_text_from_outside_is_cleaned_and_escaped_as_the_module_does(
    hass: HomeAssistant,
) -> None:
    """By design only the combining marks of the general blocks are counted."""
    template = dashboard._with_helpers("{{ cave_stranger(value) }}")
    for text in TEXTS:
        said = shown.markdown_stranger(shown.cleaned(text))
        assert _render(hass, template, value=text) == said, ascii(text)


@pytest.mark.parametrize("value", [None, 5, 21.5, True, ["a", 1], {"a": "b"}], ids=repr)
async def test_what_is_no_text_is_shown_as_one(hass: HomeAssistant, value: object) -> None:
    template = dashboard._with_helpers("{{ cave_stranger(value) }}")

    assert _render(hass, template, value=value) == shown.markdown_stranger(str(value))


@pytest.mark.parametrize(
    "name", ["Küche (groß)", "Tom & Jerry", "Flur-Thermostat 2", "[Bad] 1. OG", "Zoë's Lampe"]
)
async def test_an_ordinary_name_reads_as_it_is(hass: HomeAssistant, name: str) -> None:
    """Markdown shows a punctuation mark after a backslash as the mark alone."""
    said = _render(hass, dashboard._with_helpers("{{ cave_stranger(value) }}"), value=name)

    assert re.sub(rf"\\([{re.escape(string.punctuation)}])", r"\1", said) == name


async def test_the_tvs_title_is_cleaned_cut_and_escaped_as_the_module_does(
    hass: HomeAssistant,
) -> None:
    """Rule F4. The name of the app goes the same way. The TV card's own rule is held to the module
    in ``tests/e2e/test_cards_browser.py``."""
    template = dashboard.tv_template(tv_file.Tv("TV", "media_player.tv", cast="media_player.cast"))
    hass.states.async_set("media_player.tv", "on")
    for text in TEXTS:
        said = shown.markdown_stranger(shown.cut(shown.cleaned(text), dashboard.TV_TITLE_LIMIT))
        hass.states.async_set("media_player.cast", "playing", {"media_title": text})
        # A title or a name of nothing that shows is none.
        assert _render(hass, template) == f"**TV**\n\n{said or 'On'}", ascii(text)
        both = {"media_title": "x", "app_name": text}
        hass.states.async_set("media_player.cast", "playing", both)
        app = f" \N{MIDDLE DOT} {said}" if said else ""
        assert _render(hass, template) == f"**TV**\n\nx{app}", ascii(text)


async def test_a_message_on_the_tv_is_folded_and_cut_as_the_module_does(
    hass: HomeAssistant,
) -> None:
    """Rule F14: without the signs of HTML, folded, and cut with the same sign. By design the TV
    takes out every "&", not only one that could begin an entity, and it cuts after a whole word:
    where the module cuts at the length, the TV may cut earlier."""
    (send,) = (
        action
        for action in tv_file.message_automation(tv_file.Tv("TV", "media_player.tv"))["actions"]
        if action.get("action") == "nfandroidtv.send_message"
    )
    no_signs = str.maketrans("", "", "<>&")
    for field, limit in (("title", tv_file.TITLE_LIMIT), ("message", tv_file.TEXT_LIMIT)):
        for text in TEXTS:
            trigger = {"event": {"data": {"title": "", "message": "", field: text}}}
            said = _render(hass, send["data"][field], trigger=trigger)

            whole = shown.one_line(text.translate(no_signs))
            words = whole[:limit].rpartition(" ")[0]
            longest = limit if len(whole) <= limit or not words else len(words) + 1
            assert longest <= limit
            assert said == shown.cut(whole, longest), (field, ascii(text))


def _said(part: Any) -> Iterator[str]:
    """Every template of the package's variable ``said``, at any depth."""
    if isinstance(part, list):
        for item in part:
            yield from _said(item)
    elif isinstance(part, dict):
        for key, value in part.items():
            if key == "said":
                yield value
            else:
                yield from _said(value)


async def test_the_packages_own_notifications_show_a_text_as_the_module_does(
    hass: HomeAssistant,
) -> None:
    """A device's name in "Low battery" and the other four: ``phone`` for the phones, ``ui`` where
    Markdown is read. By design the template counts only the combining marks of the general
    blocks, since a template cannot ask what kind of character one is."""
    first, *others = _said(load_yaml_dict(str(PACKAGE))["automation"])
    assert others == [first]
    after = {str(number): text for number, text in enumerate(TEXTS)}

    said = Template(first, hass).async_render({"after": after})

    assert said == {
        str(number): {
            "phone": shown.for_phone(shown.cleaned(text)),
            "ui": shown.markdown_stranger(shown.cleaned(text)),
        }
        for number, text in enumerate(TEXTS)
    }
