"""On our way on the start view (work package 109, concept section 5.21): when its tile is there,
what a tap does, and that a home without the switch has none of it. Invented homes.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.tools.parts import start_cards
from tools.render_dashboard import build_dashboard, parse_home, render, wall_dashboard

WAY = "switch.cave_on_our_way"
GUEST = "input_boolean.guest_mode"
MODE, OCCUPIED = "select.cave_home_mode", "binary_sensor.cave_home_occupied"
HOLIDAY = "sensor.cave_holiday"
ROOM = {"id": "study", "name": "Study", "trvs": [{"entity": "climate.study_trv"}]}
STAYS = {**ROOM, "id": "guest", "name": "Guest", "follows_away": False}
HOME: dict[str, Any] = {
    "version": 1,
    "presence": ["device_tracker.phone"],
    "holiday": {},
    "guest_mode": {"entity": GUEST},
    "rooms": [ROOM, STAYS],
}
LIVED_IN = {WAY: "off", MODE: "auto", OCCUPIED: "on", HOLIDAY: "off", GUEST: "off"}


def cards(data: dict[str, Any]) -> list[dict[str, Any]]:
    """The start view's cards that press or show the switch: its tile, then its sentence."""
    return [card for card in start_cards(build_dashboard(parse_home(data))) if WAY in str(card)]


def met(condition: dict[str, Any], states: dict[str, str]) -> bool:
    """One condition as the frontend judges it."""
    if condition["condition"] == "or":
        return any(met(one, states) for one in condition["conditions"])
    assert condition["condition"] == "state"
    now = states[condition["entity"]]
    return now == condition["state"] if "state" in condition else now != condition["state_not"]


@pytest.mark.parametrize(
    ("states", "shown"),
    [
        ({}, []),
        ({OCCUPIED: "off"}, ["tile"]),
        ({MODE: "away"}, ["tile"]),
        ({OCCUPIED: "off", HOLIDAY: "holiday"}, ["tile"]),
        ({HOLIDAY: "holiday"}, ["tile"]),
        ({HOLIDAY: "planned"}, []),
        ({OCCUPIED: "off", WAY: "on"}, ["markdown"]),
        ({MODE: "away", WAY: "on"}, ["markdown"]),
        ({OCCUPIED: "off", MODE: "off"}, []),
        ({OCCUPIED: "off", GUEST: "on"}, []),
        ({OCCUPIED: "unavailable", WAY: "unavailable"}, []),
    ],
)
def test_it_is_there_while_the_home_is_set_back(states: dict[str, str], shown: list[str]) -> None:
    """The tile while a press would do something, the sentence while it runs, never both."""
    found = [
        card["type"]
        for card in cards(HOME)
        if all(met(condition, LIVED_IN | states) for condition in card["visibility"])
    ]
    assert found == shown


def test_a_tap_presses_it_and_a_tap_on_the_sentence_takes_it_back() -> None:
    tile, sentence = cards(HOME)
    assert tile["name"] == "On our way"
    for card, service in ((tile, "switch.turn_on"), (sentence, "switch.turn_off")):
        assert card["tap_action"] == {
            "action": "perform-action",
            "perform_action": service,
            "target": {"entity_id": WAY},
            "data": {},
        }
    assert tile["icon_tap_action"] == tile["tap_action"]
    # A hold does nothing, as on Leaving now and Back home.
    assert tile["hold_action"] == {"action": "none"}


def test_it_stands_under_back_home() -> None:
    names = [card.get("name") for card in start_cards(build_dashboard(parse_home(HOME)))]
    assert names.index("On our way") == names.index("Back home") + 1


@pytest.mark.parametrize(
    "changed",
    [{"presence": []}, {"rooms": [STAYS]}, {"rooms": []}],
    ids=["no presence", "no room follows away", "no rooms"],
)
def test_a_home_without_the_switch_has_none_of_it(changed: dict[str, Any]) -> None:
    data = {**HOME, **changed}
    assert cards(data) == []
    assert "On our way" not in render(build_dashboard(parse_home(data)))


def test_it_reads_only_what_the_home_has() -> None:
    plain = {key: value for key, value in HOME.items() if key not in ("holiday", "guest_mode")}
    assert HOLIDAY not in str(cards(plain))
    assert GUEST not in str(cards(plain))


def wall(data: dict[str, Any]) -> dict[str, Any]:
    [view] = wall_dashboard(parse_home(data))["views"]
    return dict(view["cards"][0])


def test_the_wall_card_gets_the_switch_and_what_its_button_depends_on() -> None:
    """Its conditions are those of the start view; the browser tests press it."""
    found = wall(HOME)
    assert found["on_our_way"] == {
        "entity": WAY,
        "occupied": OCCUPIED,
        "holiday": HOLIDAY,
        "guest": GUEST,
    }
    plain = {key: value for key, value in HOME.items() if key not in ("holiday", "guest_mode")}
    assert wall(plain)["on_our_way"] == {"entity": WAY, "occupied": OCCUPIED}
    assert "On our way" in str(found["words"])


@pytest.mark.parametrize("changed", [{"presence": []}, {"rooms": [STAYS]}])
def test_the_wall_card_of_a_home_without_the_switch_has_none_of_it(changed: dict[str, Any]) -> None:
    found = wall({**HOME, **changed})
    assert "on_our_way" not in found
    assert "On our way" not in str(found)
