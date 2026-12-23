"""The flat's temperatures over 24 hours, on the "More" view (work packages 50 and 68).

Work package 50 put "At a glance" at the top of the rooms view: a list of every room's temperature
and the outdoor temperature, and a 24-hour graph of them. Work package 68 removed the list, since
each room's line on the start view shows the same number, and kept the graph, on "More" only (the
owner's answer 1). A room's temperature is its sensor ``sensor.cave_<room>_temperature``, the number
its thermostat shows as its current temperature and its line shows; the outdoor temperature is
``sensor.cave_outdoor_temperature``, only while it is configured. A room without a thermostat
(``watched_rooms``, work package 51) comes after the heated rooms with its own temperature sensor.
The graph has nothing else: no climate entity, whose target and heating Home Assistant would draw
as well. These tests do not use Home Assistant; the browser check of the end-to-end job renders the
cards.
"""

from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.tools.parts import more_view, rooms_view
from tools import dashboard_texts
from tools.render_dashboard import (
    OUTDOOR_TEMPERATURE,
    build_dashboard,
    check_dashboard,
    load_home,
    parse_home,
)

GOLDEN = Path(__file__).parent / "golden"
HOMES = sorted(path.name for path in GOLDEN.iterdir() if (path / "heating.yaml").is_file())

GRAPH_TITLE = dashboard_texts.text("graph_title", "en")


def _data(home: str) -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load((GOLDEN / home / "heating.yaml").read_text())
    return data


def _graphs(dashboard: dict[str, Any]) -> list[dict[str, Any]]:
    """The history graphs of the start view and of "More" (the rooms' pages have their own)."""
    return [
        card
        for view in (rooms_view(dashboard), more_view(dashboard))
        for section in view["sections"]
        for card in section["cards"]
        if card["type"] == "history-graph"
    ]


def _graph(dashboard: dict[str, Any]) -> dict[str, Any]:
    """The one graph: on "More", in a section of its own, and not on the start view."""
    (graph,) = _graphs(dashboard)
    sections = more_view(dashboard)["sections"]
    assert [section["cards"] for section in sections].count([graph]) == 1
    return graph


def _home(rooms: int, outdoor: str | None = None) -> dict[str, Any]:
    data: dict[str, Any] = {
        "version": 1,
        "rooms": [
            {"id": f"room_{n}", "name": f"Room {n}", "trvs": [{"entity": f"climate.trv_{n}"}]}
            for n in range(1, rooms + 1)
        ],
    }
    if outdoor is not None:
        data["outdoor_temperature"] = outdoor
    return data


@pytest.mark.parametrize("home", [home for home in HOMES if home != "no_rooms"])
def test_every_room_of_the_file_and_the_outdoor_temperature_where_configured(home: str) -> None:
    """In the order of the file, the rooms without a thermostat after the heated ones with their
    own temperature sensor; outdoor last, only with its key."""
    data = _data(home)
    rooms = data.get("rooms") or []
    watched = data.get("watched_rooms") or []
    outdoor = data.get("outdoor_temperature") is not None
    graph = _graph(build_dashboard(load_home(GOLDEN / home / "heating.yaml")))

    sensors = [f"sensor.cave_{room['id']}_temperature" for room in rooms]
    sensors += [room["temperature_sensor"] for room in watched]
    assert graph == {
        "type": "history-graph",
        "title": GRAPH_TITLE,
        "hours_to_show": 24,
        "entities": sensors + [OUTDOOR_TEMPERATURE] * outdoor,
    }


def test_a_golden_home_has_watched_rooms() -> None:
    """So that the test above shows them, and does not pass for want of one."""
    assert any(_data(home).get("watched_rooms") for home in HOMES)


def test_the_golden_homes_cover_both_with_and_without_the_outdoor_temperature() -> None:
    """So that the test above shows both cases, and does not pass for want of one."""
    configured = {home: "outdoor_temperature" in _data(home) for home in HOMES}
    assert set(configured.values()) == {True, False}


def test_the_list_at_a_glance_is_gone_from_every_view() -> None:
    """The room lines show the same numbers (work package 68): no view has the heading or a list
    of the rooms' temperature sensors."""
    for home in HOMES:
        dashboard = build_dashboard(load_home(GOLDEN / home / "heating.yaml"))
        text = yaml.safe_dump(dashboard)
        assert "At a glance" not in text
        for view in dashboard["views"]:
            for section in view["sections"]:
                for card in section["cards"]:
                    if card["type"] == "entities":
                        rows = [
                            row.get("entity") if isinstance(row, dict) else row
                            for row in card["entities"]
                        ]
                        rooms = [
                            row
                            for row in rows
                            if isinstance(row, str)
                            and row.startswith("sensor.cave_")
                            and row.endswith("_temperature")
                        ]
                        assert rooms == [], (home, card)


@pytest.mark.parametrize("count", [1, 2, 5, 12])
@pytest.mark.parametrize("outdoor", [None, "weather.cave_outdoor", "sensor.balkon_temperature"])
def test_any_number_of_rooms_has_one_graph(count: int, outdoor: str | None) -> None:
    """One room still gets the graph; twelve rooms get one line each, still in one graph. The
    outdoor line is the heating's own sensor, whatever its source, never the weather entity or the
    sensor it reads."""
    dashboard = build_dashboard(parse_home(_home(count, outdoor)))
    graph = _graph(dashboard)

    sensors = [f"sensor.cave_room_{n}_temperature" for n in range(1, count + 1)]
    if outdoor is None:
        assert graph["entities"] == sensors
    else:
        assert graph["entities"] == [*sensors, OUTDOOR_TEMPERATURE]
        assert outdoor not in str(graph)
    assert check_dashboard(dashboard) == []


def test_the_graph_draws_temperatures_only() -> None:
    """One line per room and one for outdoor: no climate entity, which Home Assistant would draw
    with its target and a band while it heats, and every entity a sensor of the heating."""
    graph = _graph(build_dashboard(parse_home(_home(3, "weather.cave_outdoor"))))

    for entity in graph["entities"]:
        assert entity.startswith("sensor.cave_"), entity
        assert entity.endswith("_temperature"), entity


def test_a_home_of_watched_rooms_only_has_them_in_the_graph() -> None:
    data: dict[str, Any] = {
        "version": 1,
        "outdoor_temperature": "weather.cave_outdoor",
        "watched_rooms": [
            {"id": "bathroom", "name": " Bad ", "temperature_sensor": "sensor.bad_temperature"},
            {"id": "hallway", "name": "Flur", "temperature_sensor": "sensor.flur_temperature"},
        ],
    }
    dashboard = build_dashboard(parse_home(data))

    assert _graph(dashboard)["entities"] == [
        "sensor.bad_temperature",
        "sensor.flur_temperature",
        OUTDOOR_TEMPERATURE,
    ]
    assert check_dashboard(dashboard) == []


def test_a_home_without_rooms_has_no_graph() -> None:
    """Not even of the outdoor temperature, which the home's section shows already."""
    dashboard = build_dashboard(parse_home(_home(0, "weather.cave_outdoor")))

    assert _graphs(dashboard) == []
