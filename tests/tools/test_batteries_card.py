"""The battery forecast's card on the maintenance view (concept section 6.1).

The golden file in ``tests/tools/golden_batteries/``: rewrite it after a deliberate change with
``UPDATE_GOLDEN=1 uv run pytest tests/tools/test_batteries_card.py`` and review the diff. The
template is rendered by Home Assistant's own engine. Invented names.
"""

import os
from pathlib import Path
from typing import Any

import pytest
import yaml
from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import Template

from tools.render_dashboard import (
    BATTERIES,
    DashboardError,
    battery_outlook_template,
    check_dashboard,
    main,
    render_file,
    speaking,
)

HOME = Path(__file__).parent / "golden_batteries"
HEATING, FILE = HOME / "heating.yaml", HOME / "batteries.yaml"


def test_output_matches_the_golden_file() -> None:
    actual = render_file(HEATING, batteries=FILE)
    golden = HOME / "dashboard.yaml"
    if os.environ.get("UPDATE_GOLDEN"):
        golden.write_text(actual, encoding="utf-8")
    assert actual == golden.read_text(encoding="utf-8")


def test_only_the_maintenance_view_gets_a_card() -> None:
    dashboard: dict[str, Any] = yaml.safe_load(render_file(HEATING, batteries=FILE))
    assert check_dashboard(dashboard) == []
    views = [view["path"] for view in dashboard["views"] if BATTERIES in str(view)]
    assert views == ["maintenance"]
    assert BATTERIES not in render_file(HEATING)


@pytest.mark.parametrize("text", ["version: 2\n", "- a\n", "version: [\n"])
def test_an_unreadable_file_is_refused(text: str, tmp_path: Path) -> None:
    path = tmp_path / "batteries.yaml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(DashboardError):
        render_file(HEATING, batteries=path)


def test_the_command_line_takes_the_file(tmp_path: Path) -> None:
    output = tmp_path / "heating.yaml"
    assert main([str(HEATING), str(output), "--batteries", str(FILE)]) == 0
    assert output.read_text(encoding="utf-8") == render_file(HEATING, batteries=FILE)


def entry(name: str, outlook: str, weeks: int | None = None, kind: str | None = None) -> Any:
    return {
        "name": name,
        "outlook": outlook,
        "weeks": weeks,
        "type": kind,
        "count": None if kind is None else 2,
    }


def rendered(hass: HomeAssistant, german: bool, **attributes: Any) -> str:
    with speaking("de" if german else "en"):
        source = battery_outlook_template()
    hass.states.async_set(BATTERIES, "1", attributes)
    return str(Template(source, hass).async_render(parse_result=False)).strip()


async def test_the_card_says_what_to_buy_and_how_long(hass: HomeAssistant) -> None:
    batteries = [
        entry("Hall", "weeks", 3, "CR2032"),
        entry("Shed", "weeks", 1),
        entry("Loft", "months"),
        entry("Attic", "unknown"),
        entry("Cellar", "low"),
        entry("Leak", "flag"),
    ]
    attributes = {
        "batteries": batteries,
        "to_buy": [{"type": "CR2032", "count": 2}, {"type": "AA", "count": 4}],
        "without_type": ["Shed", "Cellar"],
    }

    english = rendered(hass, False, **attributes)
    german = rendered(hass, True, **attributes)

    assert "**To buy:** 2 x CR2032, 4 x AA" in english
    assert "To change, no type written: Shed, Cellar" in english
    assert "- Hall: **about 3 weeks** (2 x CR2032)" in english
    assert "- Shed: **about 1 week**" in english
    assert "- Loft: **more than 2 months**" in english
    assert "- Attic: **not known yet**" in english
    assert "- Cellar: **low**" in english
    assert "- Leak: **ok (no forecast)**" in english
    assert "**Zu kaufen:** 2 x CR2032, 4 x AA" in german
    assert "- Hall: **etwa 3 Wochen** (2 x CR2032)" in german
    assert "- Attic: **noch nicht bekannt**" in german


async def test_a_name_cannot_break_the_card(hass: HomeAssistant) -> None:
    said = rendered(hass, False, batteries=[entry("**x** {{ 1 }}", "months")])

    assert "- \\*\\*x\\*\\* {{ 1 }}: **more than 2 months**" in said


async def test_nothing_to_buy_is_not_said(hass: HomeAssistant) -> None:
    said = rendered(hass, False, batteries=[entry("Loft", "months")], to_buy=[], without_type=[])

    assert said == "- Loft: **more than 2 months**"


async def test_without_the_attribute_it_is_not_known_yet(hass: HomeAssistant) -> None:
    """The entity is not there yet: that is not "no battery sensors"."""
    assert rendered(hass, False) == "not known yet"
    assert rendered(hass, False, batteries=[]) == "No battery sensors known to Home Assistant."
