"""Rooms without a thermostat on the heating dashboard (``watched_rooms``, work package 51).

Each is a read-only line of the start view after the heated rooms: its temperature sensor named by
the room and its humidity sensor beside it. It has no page of its own, no problem sensor in the
banner and nothing that heats; with the mould guard its risk is in the guard's section. The golden
home ``watched`` is compared byte for byte by ``test_render_dashboard.py``; every other golden home
is without the key and renders as before there. These tests do not use Home Assistant.
"""

from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.tools.parts import more_view, room_pages, rooms_view
from tools.render_dashboard import (
    DashboardError,
    build_dashboard,
    check_dashboard,
    parse_home,
)

GOLDEN = Path(__file__).parent / "golden"


def _data(home: str = "watched") -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load((GOLDEN / home / "heating.yaml").read_text())
    return data


def _dashboard(data: dict[str, Any]) -> dict[str, Any]:
    dashboard = build_dashboard(parse_home(data))
    assert check_dashboard(dashboard) == [], "built-in cards and options only"
    return dashboard


def _cards(dashboard: dict[str, Any], section: int = 1) -> list[dict[str, Any]]:
    """The cards of a section of the start view; the rooms' lines are its second."""
    cards: list[dict[str, Any]] = rooms_view(dashboard)["sections"][section]["cards"]
    return cards


def _all_cards(dashboard: dict[str, Any]) -> list[dict[str, Any]]:
    """Every card of the start view and of "More", section after section."""
    return [
        card
        for view in (rooms_view(dashboard), more_view(dashboard))
        for section in view["sections"]
        for card in section["cards"]
    ]


def test_each_watched_room_is_a_read_only_line_after_the_heated_rooms() -> None:
    cards = _cards(_dashboard(_data()))
    heading = next(i for i, card in enumerate(cards) if card.get("heading") == "Rooms")
    assert [card.get("entity") for card in cards[heading + 1 :]] == [
        "climate.cave_office",
        "sensor.bathroom_temperature",
        "sensor.bathroom_humidity",
        "sensor.hallway_temperature",
    ]
    bathroom, humidity, hallway = cards[heading + 2 :]
    assert bathroom == {"type": "tile", "entity": "sensor.bathroom_temperature", "name": "Bathroom"}
    assert humidity == {"type": "tile", "entity": "sensor.bathroom_humidity", "name": "Humidity"}
    assert hallway["name"] == "Hallway"
    assert hallway["grid_options"] == {"columns": "full"}, "alone, it takes the line"
    for card in (bathroom, humidity, hallway):
        assert not {"tap_action", "hold_action", "features"} & card.keys(), "read-only"


def test_a_watched_rooms_name_is_stripped_as_the_heating_does() -> None:
    data = _data()
    data["watched_rooms"][0]["name"] = "  Bathroom "
    cards = _cards(_dashboard(data))
    assert {"type": "tile", "entity": "sensor.bathroom_temperature", "name": "Bathroom"} in cards


def test_a_watched_room_has_no_page_no_problem_and_nothing_that_heats() -> None:
    dashboard = _dashboard(_data())
    assert [page["path"] for page in room_pages(dashboard)] == ["room-office"]
    text = yaml.safe_dump(dashboard)
    for room_id in ("bathroom", "hallway"):
        for entity in (f"climate.cave_{room_id}", f"binary_sensor.cave_{room_id}_problem"):
            assert entity not in text, entity
        assert f"room-{room_id}" not in text


def test_the_mould_guard_shows_a_watched_rooms_risk() -> None:
    data = _data() | {"mould": {}}
    cards = _all_cards(_dashboard(data))
    risks = [card["entity"] for card in cards if card.get("entity", "").endswith("_mould_risk")]
    assert risks == ["sensor.cave_bathroom_mould_risk"], "the hallway has no humidity sensor"
    data["watched_rooms"][0]["mould"] = False
    cards = _all_cards(_dashboard(data))
    assert not [card for card in cards if card.get("entity", "").endswith("_mould_risk")]


def test_a_home_of_watched_rooms_only() -> None:
    data = {"version": 1, "watched_rooms": _data()["watched_rooms"]}
    dashboard = _dashboard(data)
    cards = _cards(dashboard)
    assert {"type": "heading", "heading": "Rooms", "icon": "mdi:radiator"} in cards
    maintenance = next(view for view in dashboard["views"] if view["path"] == "maintenance")
    problems = maintenance["sections"][-1]["cards"]
    assert problems[-1]["content"] == "No room with a thermostat is configured yet.\n"


@pytest.mark.parametrize(
    ("watched", "message"),
    [
        ({"id": "office", "name": "B", "temperature_sensor": "sensor.t"}, "office is used twice"),
        ({"id": "bath", "name": "B"}, "temperature_sensor"),
        ({"id": "Bath", "name": "B", "temperature_sensor": "sensor.t"}, "lower-case ASCII slug"),
        (
            {"id": "bath", "name": "B", "temperature_sensor": "sensor.t", "mould": 1},
            "true or false",
        ),
    ],
)
def test_a_watched_room_the_generator_cannot_use(watched: dict[str, Any], message: str) -> None:
    data = _data() | {"watched_rooms": [watched]}
    with pytest.raises(DashboardError, match=message):
        parse_home(data)
