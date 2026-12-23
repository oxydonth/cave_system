"""The names that a template of the dashboards shows are never read as a template (work package
79, rule N4): rendered by a real Home Assistant."""

from __future__ import annotations

import copy
from pathlib import Path

import yaml
from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import Template

from tests.tools.dashboard_inputs import inputs, render_home
from tests.tools.templates.test_marked_templates import _markdown
from tools.render_dashboard import markdown_text

# Each name is its own, so that a place that reads one as a template cannot hide behind another.
HARD_NAME = """{{ 7 * 7 }} {% raw %} {# 'a' "q" {"""


async def test_a_name_is_shown_as_the_file_has_it(hass: HomeAssistant, tmp_path: Path) -> None:
    names = {
        kind: f"{kind} {HARD_NAME}" for kind in ("machine", "radiator", "serial", "day", "room")
    }
    home = copy.deepcopy(inputs()["everything"])
    home["laundry"]["machines"][0]["name"] = names["machine"]
    home["costs"]["radiators"][0]["name"] = names["radiator"]
    home["costs"]["radiators"][0]["exchanges"] = [
        {"date": names["day"], "serial": names["serial"], "from": "2025-11-03"}
    ]
    home["heating"]["rooms"][0]["name"] = names["room"]

    rendered = "".join(
        str(Template(content, hass).async_render(parse_result=False))
        for text in render_home(home, tmp_path, "en")
        for content in _markdown(yaml.safe_load(text))
    )

    shown = {kind: markdown_text(name) for kind, name in names.items()}
    assert f"**{shown['machine']}**" in rendered
    assert f"- {shown['radiator']}: allocator {shown['serial']} since {shown['day']}" in rendered
    assert shown["room"] in rendered
