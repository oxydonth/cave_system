"""The learning pre-heat on the dashboard (concept sections 5.9 and 6).

Only while ``preheat`` is in ``heating.yaml`` (a mapping, also an empty one): the home's section
has ``switch.cave_preheat`` after its own controls, and each room that takes part the line of
``sensor.cave_<room>_preheat`` right under its reason; a room with ``preheat: false``, or whose
schedule is not a ``schedule`` entity, has none. The golden home ``preheat`` has all four kinds of
room. A home without the key gets the dashboard it got before (the other golden files). These
tests do not use Home Assistant.
"""

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from tools.render_dashboard import (
    PREHEAT_SWITCH,
    DashboardError,
    build_dashboard,
    check_dashboard,
    parse_home,
    render_file,
)

GOLDEN = Path(__file__).parent / "golden"
WITHOUT = ["no_rooms", "one_room", "all_optional", "demo_home", "costs", "weather", "insights"]
OWN_NAME = {"type": "entity"}


def _data(home: str) -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load((GOLDEN / home / "heating.yaml").read_text())
    return data


def _sections(data: dict[str, Any]) -> list[dict[str, Any]]:
    dashboard = build_dashboard(parse_home(data))
    check_dashboard(dashboard)
    sections: list[dict[str, Any]] = dashboard["views"][0]["sections"]
    return sections


def _home_entities(data: dict[str, Any]) -> list[str]:
    return [card["entity"] for card in _sections(data)[0]["cards"] if card["type"] == "tile"]


def _room_rows(data: dict[str, Any]) -> dict[str, list[str]]:
    """Per room heading, the entities of its card's rows."""
    found: dict[str, list[str]] = {}
    for section in _sections(data)[1:]:
        cards = section["cards"]
        if cards[0].get("icon") != "mdi:radiator":
            continue
        (rows,) = [card for card in cards if card["type"] == "entities"]
        found[cards[0]["heading"]] = [
            row if isinstance(row, str) else row["entity"] for row in rows["entities"]
        ]
    return found


@pytest.mark.parametrize("home", WITHOUT)
def test_a_home_without_preheat_gets_the_dashboard_it_got_before(home: str, tmp_path: Path) -> None:
    """Byte for byte the reviewed golden file, also with the key present but empty (null)."""
    data = _data(home)
    assert "preheat" not in data
    golden = (GOLDEN / home / "dashboard.yaml").read_text(encoding="utf-8")
    source = tmp_path / "heating.yaml"
    source.write_text(yaml.safe_dump({**data, "preheat": None}), encoding="utf-8")
    costs = GOLDEN / home / "costs.yaml"
    assert render_file(source, costs if costs.is_file() else None) == golden
    assert "preheat" not in golden


def test_the_switch_comes_after_the_homes_own_controls() -> None:
    assert _home_entities(_data("preheat")) == [
        "select.cave_home_mode",
        "number.cave_away_temperature",
        "binary_sensor.cave_home_occupied",
        PREHEAT_SWITCH,
    ]
    (tile,) = [
        card
        for card in _sections(_data("preheat"))[0]["cards"]
        if card.get("entity") == PREHEAT_SWITCH
    ]
    assert tile == {"type": "tile", "entity": PREHEAT_SWITCH, "name": OWN_NAME}


def test_an_empty_block_is_enough() -> None:
    data = {**_data("one_room"), "preheat": {}}
    assert PREHEAT_SWITCH in _home_entities(data)


def test_the_line_is_shown_for_exactly_the_rooms_that_take_part() -> None:
    rows = _room_rows(_data("preheat"))
    assert rows["Wohnzimmer"][:2] == [
        "sensor.cave_living_room_reason",
        "sensor.cave_living_room_preheat",
    ]
    assert rows["Küche"][:2] == ["sensor.cave_kitchen_reason", "sensor.cave_kitchen_preheat"]
    for left_out, room_id in (("Schlafzimmer", "bedroom"), ("Bad", "bathroom")):
        assert f"sensor.cave_{room_id}_preheat" not in rows[left_out]


def test_a_room_without_a_schedule_has_no_line() -> None:
    data = _data("preheat")
    del data["rooms"][0]["schedule"]
    assert "sensor.cave_living_room_preheat" not in _room_rows(data)["Wohnzimmer"]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"preheat": []}, "preheat: expected a mapping of the pre-heat's settings, or {}"),
        ({"preheat": "on"}, "preheat: expected a mapping of the pre-heat's settings, or {}"),
    ],
)
def test_a_wrong_block_is_refused_in_one_line(change: dict[str, Any], message: str) -> None:
    with pytest.raises(DashboardError, match=f"^{re.escape(message)}$"):
        parse_home({**_data("preheat"), **change})


def test_a_wrong_room_key_is_refused_in_one_line() -> None:
    data = _data("preheat")
    data["rooms"][0]["preheat"] = "yes"
    with pytest.raises(
        DashboardError, match=r"^room living_room, preheat: expected true or false$"
    ):
        parse_home(data)
