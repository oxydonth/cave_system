"""The flat at a glance, at the top of the rooms view (work package 50, concept section 6).

After the banner and before the rooms' lines: the heading "At a glance", one list with every
room's temperature and the outdoor temperature, and one 24-hour history graph with all of them.
A room's temperature is its sensor ``sensor.cave_<room>_temperature``, the number its thermostat
shows as its current temperature and its line shows; the outdoor temperature is
``sensor.cave_outdoor_temperature``, only while it is configured. A room without a thermostat
(``watched_rooms``, work package 51) comes after the heated rooms with its own temperature sensor.
The graph has nothing else: no
climate entity, whose target and heating Home Assistant would draw as well. These tests do not use
Home Assistant (``tests/cave_heating/test_room_temperature.py`` has the sensor); the browser check
of the end-to-end job renders the cards.
"""

from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.tools.parts import rooms_view
from tools.render_dashboard import (
    OUTDOOR_TEMPERATURE,
    build_dashboard,
    check_dashboard,
    load_home,
    parse_home,
)

GOLDEN = Path(__file__).parent / "golden"
HOMES = sorted(path.name for path in GOLDEN.iterdir() if (path / "heating.yaml").is_file())
OWN_NAME = {"type": "entity"}


def _data(home: str) -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load((GOLDEN / home / "heating.yaml").read_text())
    return data


def _first(dashboard: dict[str, Any]) -> list[dict[str, Any]]:
    cards: list[dict[str, Any]] = rooms_view(dashboard)["sections"][0]["cards"]
    return cards


def _glance(dashboard: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """The heading, the list and the graph, right after the banner."""
    banner, heading, listing, graph, *_ = _first(dashboard)
    assert banner["type"] == "markdown"
    return heading, listing, graph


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


def _row(room_id: str, name: str) -> dict[str, Any]:
    return {"entity": f"sensor.cave_{room_id}_temperature", "name": name}


@pytest.mark.parametrize("home", [home for home in HOMES if home != "no_rooms"])
def test_every_room_of_the_file_and_the_outdoor_temperature_where_configured(home: str) -> None:
    """In the order of the file, each room by its name, the rooms without a thermostat after
    the heated ones with their own temperature sensor; outdoor last, only with its key."""
    data = _data(home)
    rooms = data["rooms"]
    watched = data.get("watched_rooms") or []
    outdoor = data.get("outdoor_temperature") is not None
    heading, listing, graph = _glance(build_dashboard(load_home(GOLDEN / home / "heating.yaml")))

    assert heading == {
        "type": "heading",
        "heading": "At a glance",
        "icon": "mdi:home-thermometer-outline",
    }
    rows = [_row(room["id"], room["name"]) for room in rooms]
    rows += [{"entity": room["temperature_sensor"], "name": room["name"]} for room in watched]
    assert listing == {
        "type": "entities",
        "show_header_toggle": False,
        "color": "none",
        "entities": rows + ([{"entity": OUTDOOR_TEMPERATURE, "name": OWN_NAME}] * outdoor),
    }
    sensors = [f"sensor.cave_{room['id']}_temperature" for room in rooms]
    sensors += [room["temperature_sensor"] for room in watched]
    assert graph == {
        "type": "history-graph",
        "hours_to_show": 24,
        "entities": sensors + [OUTDOOR_TEMPERATURE] * outdoor,
    }


def test_a_golden_home_has_watched_rooms() -> None:
    """So that the test above shows them, and does not pass for want of one."""
    assert any(_data(home).get("watched_rooms") for home in HOMES)


def test_a_home_of_watched_rooms_only_has_them_at_a_glance() -> None:
    """Without a heated room the glance still lists the watched rooms, by their names."""
    data: dict[str, Any] = {
        "version": 1,
        "outdoor_temperature": "weather.cave_outdoor",
        "watched_rooms": [
            {"id": "bathroom", "name": " Bad ", "temperature_sensor": "sensor.bad_temperature"},
            {"id": "hallway", "name": "Flur", "temperature_sensor": "sensor.flur_temperature"},
        ],
    }
    dashboard = build_dashboard(parse_home(data))
    heading, listing, graph = _glance(dashboard)

    assert heading["heading"] == "At a glance"
    assert listing["entities"] == [
        {"entity": "sensor.bad_temperature", "name": "Bad"},
        {"entity": "sensor.flur_temperature", "name": "Flur"},
        {"entity": OUTDOOR_TEMPERATURE, "name": OWN_NAME},
    ]
    assert graph["entities"] == [
        "sensor.bad_temperature",
        "sensor.flur_temperature",
        OUTDOOR_TEMPERATURE,
    ]
    assert check_dashboard(dashboard) == []


def test_the_golden_homes_cover_both_with_and_without_the_outdoor_temperature() -> None:
    """So that the test above shows both cases, and does not pass for want of one."""
    configured = {home: "outdoor_temperature" in _data(home) for home in HOMES}
    assert set(configured.values()) == {True, False}


@pytest.mark.parametrize("count", [1, 2, 5, 12])
@pytest.mark.parametrize("outdoor", [None, "weather.cave_outdoor", "sensor.balkon_temperature"])
def test_any_number_of_rooms_has_one_list_and_one_graph(count: int, outdoor: str | None) -> None:
    """One room still gets the list and the graph; twelve rooms get one row and one line each,
    still in one list and one graph. The outdoor line is the heating's own sensor, whatever its
    source, never the weather entity or the sensor it reads."""
    dashboard = build_dashboard(parse_home(_home(count, outdoor)))
    first = _first(dashboard)
    _, listing, graph = _glance(dashboard)

    assert [card["type"] for card in first].count("entities") == 1
    assert [card["type"] for card in first].count("history-graph") == 1
    rows = [_row(f"room_{n}", f"Room {n}") for n in range(1, count + 1)]
    sensors = [f"sensor.cave_room_{n}_temperature" for n in range(1, count + 1)]
    if outdoor is None:
        assert listing["entities"] == rows
        assert graph["entities"] == sensors
    else:
        assert listing["entities"] == [*rows, {"entity": OUTDOOR_TEMPERATURE, "name": OWN_NAME}]
        assert graph["entities"] == [*sensors, OUTDOOR_TEMPERATURE]
        assert outdoor not in str(listing) + str(graph)
    assert check_dashboard(dashboard) == []


def test_the_graph_draws_temperatures_only() -> None:
    """One line per room and one for outdoor: no climate entity, which Home Assistant would draw
    with its target and a band while it heats, and every entity a sensor of the heating."""
    _, listing, graph = _glance(build_dashboard(parse_home(_home(3, "weather.cave_outdoor"))))

    for entity in [*graph["entities"], *(row["entity"] for row in listing["entities"])]:
        assert entity.startswith("sensor.cave_"), entity
        assert entity.endswith("_temperature"), entity


def test_the_icons_are_not_coloured_by_state() -> None:
    """The entities card colours icons by state unless told otherwise (its default ``color``,
    ``state``, in the frontend 20261028.8): every row looks alike."""
    _, listing, _ = _glance(build_dashboard(parse_home(_home(2, "weather.cave_outdoor"))))

    assert listing["color"] == "none"
    assert all("color" not in row for row in listing["entities"])


def test_a_home_without_rooms_has_nothing_at_a_glance() -> None:
    """Not even the outdoor temperature, which the home's section shows already."""
    dashboard = build_dashboard(parse_home(_home(0, "weather.cave_outdoor")))

    assert [card["type"] for card in _first(dashboard)] == ["markdown"]
    assert "At a glance" not in str(rooms_view(dashboard))


def test_it_comes_after_the_banner_and_before_the_rooms_lines() -> None:
    """The banner stays first, so that what needs attention is still on top."""
    first = _first(build_dashboard(parse_home(_home(2, "weather.cave_outdoor"))))

    assert [card["type"] for card in first] == [
        "markdown",
        "heading",
        "entities",
        "history-graph",
        "heading",
        "tile",
        "tile",
    ]
    assert first[0]["content"].lstrip().startswith("{% set rooms")
    assert [first[1]["heading"], first[4]["heading"]] == ["At a glance", "Rooms"]
