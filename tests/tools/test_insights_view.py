"""The insights view of the generated dashboard (concept sections 5.8 and 6).

The golden home ``tests/tools/golden/insights/`` has a window contact in the living room, the
bathroom thermostat's own window detection under ``window_detection``, no window source in the
bedroom and a costs view; its ``dashboard.yaml`` is checked with the other golden files in
test_render_dashboard.py. The table's template is rendered in tests/tools/templates.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

from tests.tools.parts import tabs
from tools.render_dashboard import Loaded, build_dashboard, load_costs, load_home, parse_home

GOLDEN = Path(__file__).parent / "golden"
INSIGHTS = GOLDEN / "insights"


def _dashboard(data: dict[str, Any], costs: Path | None = None) -> dict[str, Any]:
    home = parse_home(data)
    return build_dashboard(home, Loaded(costs=load_costs(costs, home) if costs else None))


def _home() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load((INSIGHTS / "heating.yaml").read_text(encoding="utf-8"))
    return data


def _view(dashboard: dict[str, Any]) -> dict[str, Any]:
    (view,) = (view for view in dashboard["views"] if view["path"] == "insights")
    return view


def _graphs(view: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The statistics graphs, by the heading of their section."""
    return {
        section["cards"][0]["heading"]: card
        for section in view["sections"]
        for card in section["cards"]
        if card["type"] == "statistics-graph"
    }


def test_the_view_is_a_subview_of_more_while_insights_are_configured() -> None:
    """Work package 68: no tab any more; after maintenance, with its back arrow to "More", which
    has the way to it. Its address stays."""
    for costs in (INSIGHTS / "costs.yaml", None):
        dashboard = _dashboard(_home(), costs)
        tabbed = ["rooms", *(["costs"] if costs else []), "more"]
        assert [view["path"] for view in tabs(dashboard)] == tabbed
        paths = [view["path"] for view in dashboard["views"]]
        assert paths[len(tabbed) : len(tabbed) + 2] == ["maintenance", "insights"]
        view = _view(dashboard)
        assert (view["subview"], view["back_path"]) == (True, "/cave-heating/more")
        links = [card["tap_action"]["navigation_path"] for card in _more_links(dashboard)]
        assert links == ["/cave-heating/maintenance", "/cave-heating/insights"]


def _more_links(dashboard: dict[str, Any]) -> list[dict[str, Any]]:
    (more,) = (view for view in dashboard["views"] if view["path"] == "more")
    cards: list[dict[str, Any]] = more["sections"][0]["cards"]
    return cards


def test_without_insights_there_is_no_view_and_nothing_else_changes() -> None:
    data = _home()
    del data["insights"]
    for room in data["rooms"]:
        room.pop("window_detection", None)
    dashboard = _dashboard(data)
    assert [view["path"] for view in tabs(dashboard)] == ["rooms", "more"]
    assert "_time" not in yaml.safe_dump(dashboard)
    assert [card["tap_action"]["navigation_path"] for card in _more_links(dashboard)] == [
        "/cave-heating/maintenance"
    ]
    with_insights = _dashboard(_home())["views"]
    others = ("rooms", "more", "insights")
    assert [view for view in dashboard["views"] if view["path"] not in others] == [
        view for view in with_insights if view["path"] not in others
    ]


def test_an_empty_insights_block_is_enough() -> None:
    assert _view(_dashboard({**_home(), "insights": {}}))["title"] == "Insights"


def test_the_heat_graph_shows_every_room_as_a_bar_per_day_from_the_statistics() -> None:
    heat = _graphs(_view(_dashboard(_home())))["Called for heat"]
    assert heat["entities"] == [
        "sensor.cave_living_room_heat_call_time",
        "sensor.cave_bedroom_heat_call_time",
        "sensor.cave_bathroom_heat_call_time",
    ]
    assert (heat["period"], heat["stat_types"], heat["chart_type"]) == ("day", ["change"], "bar")


def test_the_window_graph_has_exactly_the_rooms_with_a_window_source() -> None:
    windows = _graphs(_view(_dashboard(_home())))["Windows open"]
    assert windows["entities"] == [
        "sensor.cave_living_room_window_open_time",
        "sensor.cave_bathroom_window_open_time",
    ]
    assert (windows["period"], windows["stat_types"]) == ("day", ["change"])


def test_a_home_without_any_window_source_has_no_window_graph() -> None:
    data = _home()
    for room in data["rooms"]:
        room.pop("windows", None)
        room.pop("window_detection", None)
    view = _view(_dashboard(data))
    assert list(_graphs(view)) == ["Called for heat"]
    assert not re.search(r"sensor\.cave_\w+_window_open_time", yaml.safe_dump(view))


def test_the_view_says_these_are_durations_and_not_energy() -> None:
    texts = [
        card["content"]
        for section in _view(_dashboard(_home()))["sections"]
        for card in section["cards"]
        if card["type"] == "markdown" and "entity_id" not in card
    ]
    assert any("**durations, not energy**" in text for text in texts)


def test_a_home_without_rooms_says_so_in_the_view() -> None:
    view = _view(_dashboard({"version": 1, "insights": {}}))
    (section,) = view["sections"]
    assert section["cards"][-1]["content"] == "No rooms are configured yet.\n"


def test_the_golden_home_loads_from_its_file() -> None:
    home = load_home(INSIGHTS / "heating.yaml")
    assert home.insights
    assert [room.window_sources for room in home.rooms] == [True, False, True]
    assert home.rooms[2].window_detection == ("binary_sensor.bad_heizung_open_window_detected",)
