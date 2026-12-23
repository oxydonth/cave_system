"""The weak radiator check on the dashboard (work package 88, concept sections 5.15 and 6): only
while ``radiator_check`` is in heating.yaml, a line per room that the pre-heat records in the
maintenance view, and on such a room's page its radiator and the button while it is ``slow``."""

from pathlib import Path
from typing import Any

import pytest
import yaml

from tools.render_dashboard import DashboardError, build_dashboard, check_dashboard, parse_home

GOLDEN = Path(__file__).parent / "golden"


def _data(**more: Any) -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load((GOLDEN / "preheat" / "heating.yaml").read_text())
    return data | more


def _views(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    dashboard = build_dashboard(parse_home(data))
    assert check_dashboard(dashboard) == []
    return {view["path"]: view for view in dashboard["views"]}


def _cards(view: dict[str, Any]) -> list[dict[str, Any]]:
    return [card for section in view["sections"] for card in section["cards"]]


def _mentions(value: Any) -> bool:
    return "_radiator" in yaml.safe_dump(value)


def test_without_the_block_the_dashboard_has_nothing_of_it() -> None:
    assert not _mentions(build_dashboard(parse_home(_data())))


def test_maintenance_has_a_line_per_room_that_takes_part() -> None:
    home = parse_home(_data(radiator_check={}))
    taking = [room for room in home.rooms if room.takes_part]
    assert 0 < len(taking) < len(home.rooms)
    cards = _cards(_views(_data(radiator_check={}))["maintenance"])
    (rows,) = [card for card in cards if card["type"] == "entities" and _mentions(card)]
    assert rows["entities"] == [
        {"entity": f"sensor.cave_{room.id}_radiator", "name": room.name} for room in taking
    ]


def test_a_rooms_page_shows_the_button_only_while_it_is_slow() -> None:
    home = parse_home(_data(radiator_check={}))
    views = _views(_data(radiator_check={}))
    for room in home.rooms:
        cards = [card for card in _cards(views[f"room-{room.id}"]) if _mentions(card)]
        if not room.takes_part:
            assert cards == []
            continue
        sensor = f"sensor.cave_{room.id}_radiator"
        slow = {"condition": "state", "entity": sensor, "state": "slow"}
        assert all(card["visibility"][0] == slow for card in cards)
        button = f"button.cave_{room.id}_radiator_reset"
        # a heading and a button for each message language, and the sensor between them
        assert [card.get("entity") for card in cards] == [None, None, sensor, button, button]
        assert [card["heading"] for card in cards[:2]] == ["Radiator", "Heizkörper"]
        for english, german in (cards[:2], cards[3:]):
            assert english["visibility"][1]["state_not"] == "Deutsch"
            assert german["visibility"][1]["state"] == "Deutsch"
        for card in cards[3:]:
            assert card["tap_action"]["target"] == {"entity_id": button}
            assert card["tap_action"]["confirmation"]["text"]


def test_a_block_that_is_no_mapping_is_refused() -> None:
    with pytest.raises(DashboardError, match="radiator_check"):
        parse_home(_data(radiator_check=True))
