"""Every template of the guard's inputs as a pair, English and German, to be rendered in the
states that a template test leaves behind (work package 79). What is checked: where the English
renders, the German renders too, and it writes no decimal point before a unit. That the German says
the same values is what the golden file and the tests of the single cards check."""

from __future__ import annotations

import re
import tempfile
from collections.abc import Iterator, Mapping
from functools import cache
from pathlib import Path

import yaml
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import TemplateError
from homeassistant.helpers.template import Template

from tests.tools.dashboard_inputs import inputs, render_home

from .test_marked_templates import _markdown

_ENTITY = re.compile(r"'([a-z_]+\.[a-z0-9_]+)'")
# A number with a decimal point before its unit: how English writes it and German does not.
_POINT = re.compile(r"\d+\.\d+ ?(?=°C|%|€|kWh)")


@cache
def pairs() -> tuple[tuple[str, str, frozenset[str]], ...]:
    """``(English, German, the entities it names)``, each pair once."""
    found: dict[str, str] = {}
    with tempfile.TemporaryDirectory() as folder:
        for name, home in inputs().items():
            english, german = (
                [
                    content
                    for text in render_home(home, Path(folder) / f"{name}_{language}", language)
                    for content in _markdown(yaml.safe_load(text))
                ]
                for language in ("en", "de")
            )
            assert len(english) == len(german), name
            found.update(zip(english, german, strict=True))
    return tuple(
        (english, german, frozenset(_ENTITY.findall(english))) for english, german in found.items()
    )


_DONE: set[tuple[str, bool]] = set()
"""The pairs rendered already, with whether a state they read was unavailable or unknown: each
template once in ordinary states and once without them, so that the whole stays quick."""


def _without_a_value(hass: HomeAssistant, entities: frozenset[str]) -> bool:
    found = (hass.states.get(entity) for entity in entities)
    return any(state is not None and state.state in ("unavailable", "unknown") for state in found)


def _texts(value: object) -> Iterator[str]:
    """The strings in an attribute: an integration's sentences come to a card as they are."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, Mapping):
        for item in value.values():
            yield from _texts(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _texts(item)


def check(hass: HomeAssistant) -> int:
    """Render each pair that reads an entity there is; returns how many rendered. A German one
    fails only where its English one does not, and writes no number with a decimal point that the
    states do not hold in a sentence."""
    states = hass.states.async_all()
    known = {state.entity_id for state in states}
    said = " ".join(
        text for state in states for text in (state.state, *_texts(state.attributes)) if " " in text
    )
    rendered = 0
    for english, german, entities in pairs():
        if not (entities & known or "for s in states" in english):
            continue
        key = (german, _without_a_value(hass, entities))
        if key in _DONE:
            continue
        try:
            Template(english, hass).async_render(parse_result=False)
        except TemplateError:
            continue
        text = str(Template(german, hass).async_render(parse_result=False))
        points = [n for n in _POINT.findall(text) if n.strip() not in said]
        assert not points, f"a decimal point in German: {points} in {german[:300]}"
        _DONE.add(key)
        rendered += 1
    return rendered
