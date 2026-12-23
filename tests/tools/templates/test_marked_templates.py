"""Every template of the dashboards made in the guard's made-up language, whose marks hold what
each place has to escape, is read and rendered by a real Home Assistant (work package 79, rule
N4)."""

from __future__ import annotations

import html
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml
from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import Template

from tests.tools.dashboard_inputs import inputs, render_home
from tests.tools.text_guard import HARD, LANGUAGE, mark_table


def _markdown(value: Any) -> Iterator[str]:
    if isinstance(value, dict):
        if value.get("type") == "markdown":
            yield value["content"]
        for item in value.values():
            yield from _markdown(item)
    elif isinstance(value, list):
        for item in value:
            yield from _markdown(item)


def _holds_the_signs(mark: str) -> bool:
    """Whether a mark starts with the hard signs, plain or escaped for HTML or Markdown."""
    text = html.unescape(mark)
    return "\\" in text and text.replace("\\", "").startswith(HARD.replace("\\", ""))


async def test_every_template_renders(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    mark_table(monkeypatch)
    templates = {
        content
        for name, home in inputs().items()
        for text in render_home(home, tmp_path / name, LANGUAGE)
        for content in _markdown(yaml.safe_load(text))
    }

    rendered = "".join(
        str(Template(content, hass).async_render(parse_result=False)) for content in templates
    )

    # The signs of every mark come out as they went in: none of them was read as a template.
    marks = re.findall(r"⟦\d+:([^⟧]*)⟧", rendered)
    assert marks
    assert len(marks) == rendered.count("⟦")
    assert [mark for mark in marks if not _holds_the_signs(mark)] == []
