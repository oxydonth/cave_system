"""What cannot call ``shown.py`` is held to its rules (work package 119): the generator's
``markdown_text`` (``tools/`` imports nothing from an integration) and the templates that the
running home renders. One list of difficult texts goes through each of them, the templates in a
real Home Assistant, and through the rule of the same purpose."""

from __future__ import annotations

import string

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import Template

from custom_components.cave_costs import shown
from tools import render_dashboard as dashboard
from tools import tv as tv_file

ZWSP = "\N{ZERO WIDTH SPACE}"
CUT = "\N{HORIZONTAL ELLIPSIS}"
TEXTS = [
    "Kitchen",
    "",
    " \n\t ",
    "  a \n\t b\r\nc\vd\fe\x1cf\x85g  ",
    "a\N{NO-BREAK SPACE}\N{IDEOGRAPHIC SPACE}b\N{LINE SEPARATOR}c",
    string.punctuation,
    string.punctuation * 6,
    "a *b* _c_ | <b>d</b> `e` [f](http://x.invalid) \\h &amp; ~i~ #j",
    "<img src=x onerror=alert(1)> ![p](http://x.invalid/p.png)",
    "&lt;b&gt; &#60; &&amp; &<amp; a&b Tom & Jerry <",
    "{{ states('person.someone') }} {% for x in range(9) %} {# x #}",
    "\\1 \\\\ \\n \\g<0> $1",
    "# a\n- b\n1. c\n> d",
    "www.x.invalid someone@x.invalid",
    "1e3",
    "[1, 2]",
    "None",
    f"so\N{SOFT HYPHEN}ft {ZWSP} x\N{RIGHT-TO-LEFT OVERRIDE}cba\N{POP DIRECTIONAL FORMATTING}",
    "a\x00b\x1b[0m\ue000\u0378",
    "e" + "\u0301" * 5 + "<" + "\u0301" * 2,
    "Käse, größer \U0001f468\N{ZERO WIDTH JOINER}\U0001f469 1\ufe0f\u20e3 \u5bbf",
    # Around the lengths at which the TV's texts are cut: 40, 80 and 160.
    *("y" * length for length in (39, 40, 41, 79, 80, 81, 159, 160, 161, 5000)),
    *(f"{'y' * length} z{'y' * 200}" for length in (37, 38, 39, 40, 77, 78, 79, 80, 159, 160)),
    *("*" * length for length in (80, 81)),
    "abcdefghij " * 40,
    "a " * 200,
    "\U0001f600" * 81,
]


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


async def test_the_tvs_title_is_folded_cut_and_escaped_as_the_module_does(
    hass: HomeAssistant,
) -> None:
    """Rule F4. The name of the app goes the same way."""
    template = dashboard.tv_template(tv_file.Tv("TV", "media_player.tv", cast="media_player.cast"))
    hass.states.async_set("media_player.tv", "on")
    for text in TEXTS:
        said = shown.markdown_stranger(shown.cut(shown.one_line(text), dashboard.TV_TITLE_LIMIT))
        hass.states.async_set("media_player.cast", "playing", {"media_title": text})
        # A title of nothing but blanks is none.
        assert _render(hass, template) == f"**TV**\n\n{said or 'On'}", ascii(text)
        if said:
            both = {"media_title": "x", "app_name": text}
            hass.states.async_set("media_player.cast", "playing", both)
            assert _render(hass, template) == f"**TV**\n\nx \N{MIDDLE DOT} {said}", ascii(text)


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
