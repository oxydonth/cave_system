"""The mould guard on the heating dashboard (concept sections 5.12 and 6).

While ``mould`` is in ``heating.yaml`` (a mapping, also an empty one), the rooms view has a section
of its own after the home's: each guarded room's ``sensor.cave_<room>_mould_risk``, named by the
room, then ``switch.cave_mould_protection`` and ``number.cave_mould_protection_temperature``. A
guarded room's page has one more section: its risk, the humidity at the coldest wall and the dew
point, the latter two as attribute rows of the entities card. Every other golden home is without
the guard and renders as before; ``test_golden.py`` compares all of them. These tests do
not use Home Assistant.
"""

from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.tools.golden_files import golden_dashboard
from tests.tools.parts import home_section_index, more_view, room_pages
from tools.render_dashboard import (
    MOULD_PROTECTION,
    MOULD_PROTECTION_TEMPERATURE,
    DashboardError,
    build_dashboard,
    check_dashboard,
    parse_home,
    render,
    render_file,
)

GOLDEN = Path(__file__).parent / "golden"
OTHERS = sorted(
    path.name
    for path in GOLDEN.iterdir()
    if (path / "heating.yaml").is_file()
    and path.name != "mould"
    and not (path / "garage.yaml").is_file()
    and not (path / "cooling.yaml").is_file()
    and not (path / "lamps.yaml").is_file()
    and not (path / "laundry.yaml").is_file()
    and not (path / "plan.yaml").is_file()
)


def _data(home: str = "mould") -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load((GOLDEN / home / "heating.yaml").read_text())
    return data


def _sections(dashboard: dict[str, Any]) -> list[dict[str, Any]]:
    """The sections of "More", where the guard's section follows the home's."""
    sections: list[dict[str, Any]] = more_view(dashboard)["sections"]
    return sections


@pytest.mark.parametrize("home", OTHERS)
def test_no_other_golden_home_has_the_guard_and_each_renders_as_before(home: str) -> None:
    data = _data(home)
    assert "mould" not in data
    costs = GOLDEN / home / "costs.yaml"
    golden = golden_dashboard(home)
    assert render_file(GOLDEN / home / "heating.yaml", costs if costs.is_file() else None) == golden
    assert "mould" not in golden


@pytest.mark.parametrize("block", [{}, {"surface_factor": 0.6, "high_for": "01:00:00"}])
def test_the_block_adds_a_section_after_the_homes_and_a_section_on_the_rooms_page(
    block: dict[str, Any],
) -> None:
    data = _data()
    del data["mould"]
    before = build_dashboard(parse_home(data))
    dashboard = build_dashboard(parse_home({**data, "mould": block}))

    sections = _sections(dashboard)
    index = home_section_index(dashboard)
    assert sections[index + 1]["cards"] == [
        {"type": "heading", "heading": "Mould risk", "icon": "mdi:water-percent"},
        {"type": "tile", "entity": "sensor.cave_bedroom_mould_risk", "name": "Schlafzimmer"},
        {"type": "tile", "entity": MOULD_PROTECTION, "name": {"type": "entity"}},
        {
            "type": "tile",
            "entity": MOULD_PROTECTION_TEMPERATURE,
            "name": {"type": "entity"},
            "features": [{"type": "numeric-input", "style": "buttons"}],
        },
    ]
    assert sections[: index + 1] + sections[index + 2 :] == _sections(before)

    pages = {page["path"]: page for page in room_pages(dashboard)}
    old = {page["path"]: page for page in room_pages(before)}
    bedroom = pages["room-bedroom"]["sections"]
    assert bedroom[:-1] == old["room-bedroom"]["sections"]
    risk = "sensor.cave_bedroom_mould_risk"
    assert bedroom[-1]["cards"][1]["entities"] == [
        {"entity": risk, "name": {"type": "entity"}},
        {
            "type": "attribute",
            "entity": risk,
            "attribute": "surface_humidity",
            "name": "Humidity at the coldest wall",
            "suffix": " %",
        },
        {
            "type": "attribute",
            "entity": risk,
            "attribute": "dew_point",
            "name": "Dew point",
            "suffix": " °C",
        },
    ]
    for path in ("room-living_room", "room-bathroom", "room-kitchen"):
        assert pages[path] == old[path], f"{path}: left out, or without both sensors"
    assert check_dashboard(dashboard) == []
    assert render(dashboard).count(MOULD_PROTECTION) == 1


def test_a_guard_without_a_guarded_room_still_has_its_switch_and_number() -> None:
    data = _data()
    for raw in data["rooms"]:
        raw["mould"] = False
    dashboard = build_dashboard(parse_home(data))
    section = _sections(dashboard)[home_section_index(dashboard) + 1]
    assert [card.get("entity") for card in section["cards"]] == [
        None,
        MOULD_PROTECTION,
        MOULD_PROTECTION_TEMPERATURE,
    ]
    assert all(len(page["sections"]) == 2 for page in room_pages(dashboard))


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"mould": "yes"}, "mould: expected a mapping of the mould guard's settings, or {}"),
        ({"mould": []}, "mould: expected a mapping of the mould guard's settings, or {}"),
    ],
)
def test_a_block_that_is_no_mapping_is_refused(change: dict[str, Any], message: str) -> None:
    with pytest.raises(DashboardError, match=message):
        parse_home({**_data(), **change})


def test_a_rooms_mould_that_is_not_true_or_false_is_refused() -> None:
    data = _data()
    data["rooms"][0]["mould"] = "no"
    with pytest.raises(DashboardError, match="room bedroom, mould: expected true or false"):
        parse_home(data)


@pytest.mark.parametrize("option", ["format", "time_format", "tap_action", "secondary_info"])
def test_the_check_refuses_an_attribute_row_option_that_is_not_allowed(option: str) -> None:
    dashboard = build_dashboard(parse_home(_data()))
    page = next(page for page in dashboard["views"] if page.get("path") == "room-bedroom")
    row = page["sections"][-1]["cards"][1]["entities"][1]
    assert row["type"] == "attribute"
    row[option] = "relative"
    (problem,) = check_dashboard(dashboard)
    assert problem.endswith(f"row option `{option}` is not allowed")
