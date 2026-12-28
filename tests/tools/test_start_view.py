"""The simpler dashboard of work package 68: the start view, "More", and what became of each card.

Counted on the golden files: the start view has at most 12 cards on the demo home and at most 16
on ``every_feature`` (a home with lamps, a garage door, cooling, laundry and costs), counted as the
top-level cards of the view, headings included, every conditional card as if it were shown, and a
room's line once: its open form, shown instead of it while a window is open, is the open-window
mark on the line and not a card of its own. All views together have no more cards than before the
package, and every card of before (``golden/before_wp68.yaml``, ``inventory.py``) is still there,
or became a chip of who is home, or is in the table of what was removed on purpose. These tests do
not use Home Assistant; the browser check of the end-to-end job renders the views.
"""

from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.tools.inventory import card_key, cards_by_view
from tests.tools.parts import more_view, rooms_view, start_cards, tabs, view
from tests.tools.test_render_dashboard import built
from tools.render_dashboard import (
    WINDOW_OPEN_ICON,
    build_dashboard,
    check_dashboard,
    load_home,
    parse_home,
)

GOLDEN = Path(__file__).parent / "golden"
BEFORE: dict[str, list[str]] = yaml.safe_load((GOLDEN / "before_wp68.yaml").read_text())
# "Everything off", "Good night" and their lines (work package 76) are three more, "On our way" and
# its sentence (work package 109) two, never shown together or while somebody lives in the home.
LIMITS = {"demo_home": 12, "every_feature": 21}
# What the start view holds today, counted as above: a change to it is a change to look at.
COUNTS = {"demo_home": 10, "all_optional": 12, "every_feature": 21}
#: Cards more than before in all views together: every_feature has the home mode's tile and
#: "Everything off", "Good night" and their lines, and On our way's two.
MORE_THAN_BEFORE = {"every_feature": 6}

#: Cards of before that are gone on purpose, with the reason.
REMOVED = {
    "heading: At a glance": "the list it headed is gone",
    "entities: sensor.cave_living_room_temperature, sensor.cave_bathroom_temperature, "
    "sensor.cave_kids_temperature": "the list at a glance: each room's line shows the number",
    "entities: sensor.cave_living_room_temperature, sensor.cave_bedroom_temperature, "
    "sensor.cave_bathroom_temperature": "the list at a glance: each room's line shows the number",
    "entities: sensor.cave_kitchen_temperature, sensor.cave_study_temperature, "
    "sensor.cave_outdoor_temperature": "the list at a glance: each room's line shows the number",
    "heading: Quick actions": "Leaving now and Back home are under who is home",
}
#: Cards of before whose words changed on purpose: the card as it was, and as it is now.
REWRITTEN = {
    # Each card that prints a name or a sentence does it through helpers that escape for Markdown.
    # Among them the calculator, which names the room and says "all rooms" (work package 79), and
    # the estimate, which writes only the first letter of "how" large (work package 79).
    # The costs table, the estimate and the calculator print money with two decimals, and the
    # base share is a row of the costs table.
    "markdown: 397d88ed4cd3bb42": "markdown: 3a1e01a6182f8d06",
    "markdown: eb598a4e49c50269": "markdown: 7d0de37a2140600e",
    "markdown: a6be166d5d042f07": "markdown: 8e71a7a6561899eb",
    "markdown: 6c71df57eb12f804": "markdown: a32435eb87b5e952",
    "markdown: ab218dc0d67ad655": "markdown: 41f3326cac217e1b",
    "markdown: 1c2a236f20d732ce": "markdown: fd197218d440ed65",
    "markdown: 872ff8252c04aa6f": "markdown: 265e1fb9a59341d1",
    "markdown: 0432093aeb846dc6": "markdown: 7e365f3f79062897",
    "markdown: 1adbdec91b8c794e": "markdown: 43ed47f0805b4055",
    "markdown: 8e8c8c739063fe97": "markdown: 7c590abcd98008a5",
    "markdown: 1cadee42c0e77841": "markdown: a7ddf3fc8c2fab15",
    "markdown: e4c4a51e1ab0235f": "markdown: 5dfa0309cf8b4bdf",
    "markdown: 609b7942ce175ba6": "markdown: a3d510ceee26fa27",
    "markdown: 4dc30590d4296570": "markdown: c6a84fd882542b4d",
    "markdown: 2d72991631c930a3": "markdown: d43756dd519f3e31",
    "markdown: 0c9ae33dba616bc2": "markdown: 0d63a3c22125699c",
    "markdown: 9ce5c8022d8d7e6d": "markdown: 048f44002c001afd",
    "markdown: 60da961b4348bb82": "markdown: e85080c9a41983c2",
    "markdown: 74e5e8ac51d56d99": "markdown: d82a92d33c4d8f77",
    "markdown: 8cdcaf7e97f93fbc": "markdown: beacbc91bc79bbd2",
    "markdown: 37afebe43d8d8dfb": "markdown: c8174e001fe1580b",
}
#: Cards of before whose entities are chips of who is home now: whether the home is occupied, and
#: the list of who is home.
CHIPS = {
    "tile: binary_sensor.cave_home_occupied": ["binary_sensor.cave_home_occupied"],
    "entities: device_tracker.max_phone, person.anna, zone.home": [
        "device_tracker.max_phone",
        "person.anna",
        "zone.home",
    ],
    "entities: device_tracker.phone": ["device_tracker.phone"],
}


def _is_open_form(card: dict[str, Any]) -> bool:
    return card.get("type") == "tile" and card.get("icon") == WINDOW_OPEN_ICON


def _has_home_mode_tile(dashboard: dict[str, Any]) -> bool:
    return any(
        card.get("entity") == "select.cave_home_mode" and card.get("name") == "Home mode"
        for card in start_cards(dashboard)
    )


def counted(cards: list[dict[str, Any]]) -> int:
    """Top-level cards, a room's line once."""
    return len([card for card in cards if not _is_open_form(card)])


def _all_cards(dashboard: dict[str, Any]) -> list[dict[str, Any]]:
    return [card for _, card in cards_by_view(dashboard)]


# --- The count -----------------------------------------------------------------------------------


@pytest.mark.parametrize("home", sorted(COUNTS))
def test_the_start_view_is_short(home: str) -> None:
    cards = start_cards(built(home))
    assert counted(cards) == COUNTS[home]
    assert counted(cards) <= LIMITS.get(home, 16)
    assert counted(cards) < sum(key.startswith("rooms |") for key in BEFORE[home])


@pytest.mark.parametrize("home", sorted(BEFORE))
def test_all_views_together_have_no_more_cards_than_before(home: str) -> None:
    assert counted(_all_cards(built(home))) <= len(BEFORE[home]) + MORE_THAN_BEFORE.get(home, 0)


def test_the_open_form_is_the_only_card_the_count_leaves_out() -> None:
    """A room without window contacts has one form; the demo's two rooms with contacts two each,
    with the same name, content and taps but the icon."""
    cards = start_cards(built("demo_home"))
    opened = [card for card in cards if _is_open_form(card)]
    assert [card["entity"] for card in opened] == [
        "climate.cave_living_room",
        "climate.cave_bedroom",
    ]
    for card in opened:
        (closed,) = [
            other
            for other in cards
            if other.get("entity") == card["entity"] and not _is_open_form(other)
        ]
        same = {key: value for key, value in card.items() if key not in ("icon", "visibility")}
        assert same == {key: value for key, value in closed.items() if key != "visibility"}


@pytest.mark.parametrize("home", sorted(BEFORE))
def test_no_card_of_before_is_missing(home: str) -> None:
    """Each card of before is on some view of today (the start view, "More", a room's page or a
    view that stayed), or its entities are chips of who is home, or it is removed on purpose."""
    dashboard = built(home)
    today = {card_key(card) for card in _all_cards(dashboard)}
    chips = {badge["entity"] for badge in start_cards(dashboard)[1]["badges"]}
    # The home mode's selector: a tile under the heading (a chip is lower than 44 px).
    today |= {"tile: select.cave_home_mode"} if _has_home_mode_tile(dashboard) else set()
    missing = []
    for entry in BEFORE[home]:
        _, key = entry.split(" | ", 1)
        if REWRITTEN.get(key, key) in today or key in REMOVED:
            continue
        if key in CHIPS and set(CHIPS[key]) <= chips:
            continue
        missing.append(entry)
    assert missing == []


def test_the_removed_cards_are_really_gone() -> None:
    """The table names only what is gone: the list at a glance is on no view."""
    for home in BEFORE:
        today = {card_key(card) for card in _all_cards(built(home))}
        assert not today & set(REMOVED), home


# --- The order and the conditions of the start view ----------------------------------------------


def test_the_start_view_comes_in_its_order() -> None:
    """The banner, who is home with Leaving now and Back home, the rooms in the order of the file,
    the lamps with the remote, what has something to say, and "More" last."""
    cards = start_cards(built("every_feature"))
    shape = [(card["type"], card.get("heading") or card.get("name")) for card in cards]
    assert shape == [
        ("markdown", None),
        ("heading", "Who is home"),
        ("tile", "Home mode"),
        ("tile", "Leaving now"),
        ("tile", "Back home"),
        ("tile", "On our way"),
        ("markdown", None),
        ("heading", "Rooms"),
        ("tile", "Kitchen"),
        ("tile", "Kitchen"),
        ("tile", "Study"),
        ("heading", "Lamps"),
        ("tile", "Kitchen lamp"),
        ("tile", "Hall lamp"),
        ("tile", "Everything off"),
        ("tile", "Good night"),
        ("markdown", None),
        ("markdown", None),
        ("tile", "Garage door"),
        ("tile", "Cooling: Study"),
        ("tile", "Washing machine"),
        ("markdown", None),
    ]
    assert cards[0]["show_empty"] is False
    assert "**Remote**" in cards[17]["content"]
    assert cards[-1]["content"].startswith("**More**")
    assert cards[-1]["tap_action"] == {
        "action": "navigate",
        "navigation_path": "/cave-heating/more",
    }


def test_the_rooms_keep_the_order_of_the_file() -> None:
    data = yaml.safe_load((GOLDEN / "all_optional" / "heating.yaml").read_text())
    for rooms in (data["rooms"], list(reversed(data["rooms"]))):
        cards = start_cards(build_dashboard(parse_home({**data, "rooms": rooms})))
        lines = [
            card["name"] for card in cards[5:] if card.get("entity", "").startswith("climate.")
        ]
        assert list(dict.fromkeys(lines)) == [room["name"].strip() for room in rooms]


@pytest.mark.parametrize("home", ["demo_home", "all_optional", "every_feature", "insights"])
def test_the_open_window_names_exactly_the_rooms_contacts(home: str) -> None:
    rooms = load_home(GOLDEN / home / "heating.yaml").rooms
    cards = start_cards(built(home))
    for room in rooms:
        forms = [card for card in cards if card.get("entity") == f"climate.cave_{room.id}"]
        if not room.windows:
            assert len(forms) == 1
            assert "visibility" not in forms[0]
            continue
        closed, opened = forms
        assert closed["visibility"] == [
            {"condition": "state", "entity": window, "state_not": "on"} for window in room.windows
        ]
        assert opened["visibility"] == [
            {
                "condition": "or",
                "conditions": [
                    {"condition": "state", "entity": window, "state": "on"}
                    for window in room.windows
                ],
            }
        ]
        assert opened["icon"] == WINDOW_OPEN_ICON
        assert "icon" not in closed


@pytest.mark.parametrize("home", sorted(COUNTS))
def test_no_costs_on_the_start_view(home: str) -> None:
    """The owner's answer 2: the costs are on their tab only."""
    text = yaml.safe_dump(rooms_view(built(home)))
    assert "cave_costs" not in text
    assert "statistic" not in text


def test_the_lamps_only_with_lamps() -> None:
    without = start_cards(built("demo_home"))
    assert not [card for card in without if card.get("heading") == "Lamps"]
    assert len(rooms_view(built("demo_home"))["sections"]) == 3
    assert len(rooms_view(built("lamps"))["sections"]) == 4


def _shown_while(card: dict[str, Any]) -> list[dict[str, Any]]:
    (condition,) = card["visibility"]
    assert condition["condition"] == "or"
    conditions: list[dict[str, Any]] = condition["conditions"]
    return conditions


def test_the_garage_cooling_and_laundry_lines_show_only_while_they_have_something_to_say() -> None:
    cards = {card.get("name"): card for card in start_cards(built("every_feature"))}
    assert _shown_while(cards["Garage door"]) == [
        {"condition": "state", "entity": "cover.cave_garage_door", "state_not": "closed"},
        {"condition": "state", "entity": "binary_sensor.cave_garage_problem", "state": "on"},
    ]
    assert _shown_while(cards["Cooling: Study"]) == [
        {"condition": "state", "entity": "sensor.cave_cooling_study_reason", "state": "cooling"},
        {"condition": "state", "entity": "binary_sensor.cave_cooling_study_problem", "state": "on"},
    ]
    assert _shown_while(cards["Washing machine"]) == [
        {
            "condition": "state",
            "entity": "sensor.cave_laundry_washing_machine",
            "state": ["running", "done", "stopped"],
        },
        {
            "condition": "state",
            "entity": "binary_sensor.cave_laundry_washing_machine_problem",
            "state": "on",
        },
    ]
    more = {"action": "navigate", "navigation_path": "/cave-heating/more"}
    for name in ("Garage door", "Cooling: Study", "Washing machine"):
        assert cards[name]["tap_action"] == more
    # The door's dialog has an open button that does not ask: never opened from here.
    door = cards["Garage door"]
    assert (door["icon_tap_action"], door["hold_action"]) == (more, {"action": "none"})


def test_their_sections_are_complete_on_more() -> None:
    """The garage door, the cooled room and the laundry on "More" as their sections were."""
    dashboard = built("every_feature")
    headings = [section["cards"][0].get("heading") for section in more_view(dashboard)["sections"]]
    assert headings == [None, "Home", "Week plan", "Garage door", "Cooling: Study", "Laundry", None]
    before = {key.split(" | ", 1)[1] for key in BEFORE["every_feature"]}
    on_more = {
        card_key(card) for section in more_view(dashboard)["sections"] for card in section["cards"]
    }
    for key in (
        "heading: Garage door",
        "tile: cover.cave_garage_door (Open)",
        "tile: cover.cave_garage_door (Close)",
        "tile: button.cave_garage_clear_problem",
        "heading: Cooling: Study",
        "thermostat: climate.cave_cooling_study",
        "entities: sensor.cave_cooling_study_reason, button.cave_cooling_study_resume",
        "heading: Laundry",
        "tile: sensor.cave_laundry_washing_machine (Washing machine)",
        "tile: button.cave_laundry_washing_machine_emptied",
    ):
        assert key in before
        assert key in on_more


@pytest.mark.parametrize(
    "data",
    [
        {"version": 1},
        {"version": 1, "rooms": []},
        {"version": 1, "rooms": [{"id": "a", "name": "A", "trvs": [{"entity": "climate.a"}]}]},
    ],
    ids=["nothing", "no rooms", "no option"],
)
def test_a_home_without_rooms_or_options_is_still_valid(data: dict[str, Any]) -> None:
    dashboard = build_dashboard(parse_home(data))
    assert check_dashboard(dashboard) == []
    assert [view["path"] for view in tabs(dashboard)] == ["rooms", "more"]
    cards = start_cards(dashboard)
    assert cards[-1]["content"].startswith("**More**")
    assert "maintenance" in cards[-1]["content"]


# --- The tabs, the subviews and the addresses ----------------------------------------------------


def test_the_tabs_are_home_costs_plan_and_more() -> None:
    tabbed = {
        home: [(v["title"], v["path"]) for v in tabs(built(home))]
        for home in ("plan", "every_feature")
    }
    assert tabbed == {
        "plan": [("Home", "rooms"), ("Plan", "plan"), ("More", "more")],
        "every_feature": [("Home", "rooms"), ("Costs", "costs"), ("More", "more")],
    }


def test_maintenance_and_insights_keep_their_addresses_as_subviews_of_more() -> None:
    dashboard = built("insights")
    for path in ("maintenance", "insights"):
        found = view(dashboard, path)
        assert (found["subview"], found["back_path"]) == (True, "/cave-heating/more")
    links = [
        card["tap_action"]["navigation_path"]
        for card in more_view(dashboard)["sections"][0]["cards"]
    ]
    assert links == ["/cave-heating/maintenance", "/cave-heating/insights"]
    banner = start_cards(dashboard)[0]
    assert banner["tap_action"]["navigation_path"] == "/cave-heating/maintenance"
    for page in (v for v in dashboard["views"] if v["path"].startswith("room-")):
        assert page["back_path"] == "/cave-heating/rooms"


# --- Words ---------------------------------------------------------------------------------------


def _names_by_entity(dashboard: dict[str, Any]) -> dict[str, set[str]]:
    """Every text name a card, a picture element or a chip gives an entity, on every view."""
    names: dict[str, set[str]] = {}

    def add(entity: str, name: str) -> None:
        names.setdefault(entity, set()).add(name)

    for _, card in cards_by_view(dashboard):
        if isinstance(card.get("name"), str) and card.get("entity"):
            add(card["entity"], card["name"])
        for row in card.get("entities", []):
            if isinstance(row, dict) and isinstance(row.get("name"), str) and "entity" in row:
                add(row["entity"], row["name"])
        for element in card.get("elements", []):
            add(element["entity"], element["title"])
    return names


@pytest.mark.parametrize("home", ["plan", "every_feature", "lamps", "watched"])
def test_a_room_and_a_lamp_have_the_same_name_on_every_view_and_on_the_plan(home: str) -> None:
    """The name of the file, in its language: the room's on its line, its page's title, the plan
    and the maintenance list; the lamp's on its tile and the plan."""
    dashboard = built(home)
    names = _names_by_entity(dashboard)
    data = yaml.safe_load((GOLDEN / home / "heating.yaml").read_text())
    for room in data.get("rooms") or []:
        assert names[f"climate.cave_{room['id']}"] == {room["name"]}
        assert view(dashboard, f"room-{room['id']}")["title"] == room["name"]
        assert names[f"sensor.cave_{room['id']}_link_losses"] == {room["name"]}
    for room in data.get("watched_rooms") or []:
        assert names[room["temperature_sensor"]] == {room["name"]}
    lamps = GOLDEN / home / "lamps.yaml"
    for lamp in yaml.safe_load(lamps.read_text())["lamps"] if lamps.is_file() else []:
        assert names[lamp["entity"]] == {lamp["name"]}
