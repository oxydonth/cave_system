"""The start view for a phone and the rooms' pages (concept section 6, work package 68).

The banner, who is home with the quick actions and every room on one line on the start view (it
kept the rooms view's path); the week plan on "More"; each room's full card on a page of its own.
The templates of the banner and the week plan are rendered by Home Assistant in
tests/tools/templates/test_rooms_view_templates.py. These tests do not use Home Assistant.
"""

from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.tools.parts import (
    home_section_index,
    more_view,
    room_pages,
    room_sections,
    rooms_view,
    tabs,
)
from tools.render_dashboard import (
    DashboardError,
    Loaded,
    build_dashboard,
    load_cooling,
    load_garage,
    load_home,
    parse_home,
)

GOLDEN = Path(__file__).parent / "golden"
HOMES = ["no_rooms", "one_room", "all_optional", "demo_home", "costs", "preheat", "insights"]
ATTENTION = ["sensor.cave_attention_battery", "sensor.cave_attention_unavailable"]
HOME_MODE = "select.cave_home_mode"
ATTENTION_AUTOMATION = "automation.cave_notify_about_what_needs_attention"


def _data(home: str) -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load((GOLDEN / home / "heating.yaml").read_text())
    return data


def _dashboard(home: str) -> dict[str, Any]:
    return build_dashboard(load_home(GOLDEN / home / "heating.yaml"))


def _ids(home: str) -> list[str]:
    return [room["id"] for room in _data(home).get("rooms") or []]


def _banner(dashboard: dict[str, Any]) -> dict[str, Any]:
    banner: dict[str, Any] = rooms_view(dashboard)["sections"][0]["cards"][0]
    return banner


def _tiles(dashboard: dict[str, Any]) -> list[dict[str, Any]]:
    """The rooms' lines, each once (a room with window contacts has a second form, with the open
    window on it)."""
    cards = rooms_view(dashboard)["sections"][1]["cards"]
    return [
        card
        for card in cards
        if card["type"] == "tile" and card.get("icon") != "mdi:window-open-variant"
    ]


def _actions(dashboard: dict[str, Any]) -> list[dict[str, Any]]:
    """Who is home: its heading with the chips, Leaving now and Back home."""
    section = rooms_view(dashboard)["sections"][0]
    assert section["cards"][1]["heading"] == "Who is home"
    cards: list[dict[str, Any]] = section["cards"][1:]
    return cards


def _warm_up_rows(dashboard: dict[str, Any]) -> list[dict[str, Any]]:
    """Every row of warm-up buttons in the whole dashboard, in the order of the views."""
    return [
        row
        for view in dashboard["views"]
        for section in view["sections"]
        for card in section["cards"]
        if card["type"] == "entities"
        for row in card["entities"]
        if isinstance(row, dict) and row.get("type") == "buttons"
    ]


# --- The order of the rooms view, and the pages -------------------------------------------------


def test_the_start_view_comes_in_the_order_made_for_a_phone() -> None:
    """Banner and who is home, the rooms, then what has something to say and "More"; on "More"
    the ways on, the home, the week, the garage door, the cooled rooms and the graph."""
    home = GOLDEN / "cooling_costs"
    dashboard = build_dashboard(
        load_home(home / "heating.yaml"),
        Loaded(
            garage=load_garage(GOLDEN / "garage_no_barrier" / "garage.yaml"),
            cooling=load_cooling(home / "cooling.yaml"),
        ),
    )
    sections = rooms_view(dashboard)["sections"]
    assert [[card["type"] for card in section["cards"]] for section in sections] == [
        ["markdown", "heading", "tile", "tile", "tile", "tile", "markdown"],
        ["heading", "tile", "tile", "tile"],
        ["tile", "tile", "tile", "markdown"],
    ]
    assert sections[0]["cards"][1]["heading"] == "Who is home"
    assert sections[1]["cards"][0]["heading"] == "Rooms"
    assert [card.get("name") for card in sections[2]["cards"][:3]] == [
        "Garage door",
        "Cooling: Schlafzimmer",
        "Cooling: Dachboden",
    ]
    more = more_view(dashboard)["sections"]
    assert [section["cards"][0].get("heading") for section in more] == [
        None,
        "Home",
        "Week plan",
        "Garage door",
        "Cooling: Schlafzimmer",
        "Cooling: Dachboden",
        None,
    ]
    assert more[-1]["cards"][0]["type"] == "history-graph"


@pytest.mark.parametrize("home", HOMES)
def test_each_room_has_one_page_after_the_tabs_in_the_order_of_the_file(home: str) -> None:
    dashboard = _dashboard(home)
    ids = _ids(home)
    paths = [view["path"] for view in dashboard["views"]]
    subviews = ["maintenance", *(["insights"] if "insights" in paths else [])]
    assert paths[len(tabs(dashboard)) :] == [*subviews, *(f"room-{room}" for room in ids)]
    names = [room["name"] for room in _data(home).get("rooms") or []]
    for page, name in zip(room_pages(dashboard), names, strict=True):
        assert page["title"] == name
        assert page["subview"] is True
        assert page["back_path"] == "/cave-heating/rooms"
        assert page["type"] == "sections"
    # The room's card is the one the rooms view used to have: heading, thermostat, rows, history.
    for section, name in zip(room_sections(dashboard), names, strict=True):
        assert [card["type"] for card in section["cards"]] == [
            "heading",
            "thermostat",
            "entities",
            "history-graph",
        ]
        assert section["cards"][0]["heading"] == name


@pytest.mark.parametrize("home", HOMES)
def test_each_rooms_line_opens_its_page(home: str) -> None:
    """A tap on the line opens the room's page; a tap on its icon the thermostat's dialog."""
    dashboard = _dashboard(home)
    ids = _ids(home)
    tiles = _tiles(dashboard)
    assert [tile["entity"] for tile in tiles] == [f"climate.cave_{room}" for room in ids]
    pages = {page["path"] for page in room_pages(dashboard)}
    for tile, room in zip(tiles, ids, strict=True):
        assert tile["tap_action"] == {
            "action": "navigate",
            "navigation_path": f"/cave-heating/room-{room}",
        }
        assert tile["tap_action"]["navigation_path"].removeprefix("/cave-heating/") in pages
        assert tile["icon_tap_action"] == {"action": "more-info"}
        assert tile["hold_action"] == {"action": "more-info"}
        assert tile["state_content"] == ["current_temperature", "reason", "temperature"]
        # The whole width, so that a phone shows the target too.
        assert tile["grid_options"] == {"columns": "full"}


# --- The banner ---------------------------------------------------------------------------------


@pytest.mark.parametrize("home", HOMES)
def test_the_banner_watches_exactly_the_rooms_problems_and_the_attention_sensors(
    home: str,
) -> None:
    banner = _banner(_dashboard(home))
    problems = [f"binary_sensor.cave_{room}_problem" for room in _ids(home)]
    (condition,) = banner["visibility"]
    assert condition["condition"] == "or"
    assert condition["conditions"] == [
        *({"condition": "state", "entity": entity, "state_not": "off"} for entity in problems),
        *({"condition": "numeric_state", "entity": entity, "above": 0} for entity in ATTENTION),
    ]
    # The automation too: the banner shows the attention sensors only while it is on.
    assert banner["entity_id"] == [*problems, *ATTENTION, ATTENTION_AUTOMATION]
    assert f"is_state(\"{ATTENTION_AUTOMATION}\", 'on')" in banner["content"]
    for entity in [*problems, *ATTENTION]:
        assert f'"{entity}"' in banner["content"]


def test_the_banner_opens_the_maintenance_view_and_hides_when_empty() -> None:
    dashboard = _dashboard("demo_home")
    banner = _banner(dashboard)
    assert banner["type"] == "markdown"
    assert banner["show_empty"] is False
    assert banner["tap_action"] == {
        "action": "navigate",
        "navigation_path": "/cave-heating/maintenance",
    }
    assert "maintenance" in [view["path"] for view in dashboard["views"]]


# --- The quick actions --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "shown_in", "option"),
    [("Leaving now", "auto", "away"), ("Back home", "away", "auto")],
)
def test_leaving_and_back_set_the_home_mode_behind_a_confirmation(
    name: str, shown_in: str, option: str
) -> None:
    """Each shown only in the mode it leaves, so neither turns a home in `off` back on."""
    (card,) = [card for card in _actions(_dashboard("demo_home")) if card.get("name") == name]
    action = {
        "action": "perform-action",
        "perform_action": "select.select_option",
        "target": {"entity_id": HOME_MODE},
        "data": {"option": option},
        "confirmation": {"text": card["tap_action"]["confirmation"]["text"]},
    }
    assert card["entity"] == HOME_MODE
    assert card["tap_action"] == action
    assert card["icon_tap_action"] == action
    assert card["hold_action"] == {"action": "none"}
    assert card["visibility"] == [{"condition": "state", "entity": HOME_MODE, "state": shown_in}]


def test_the_confirmations_say_what_happens() -> None:
    cards = {card.get("name"): card for card in _actions(_dashboard("demo_home"))}
    leaving = cards["Leaving now"]["tap_action"]["confirmation"]["text"]
    back = cards["Back home"]["tap_action"]["confirmation"]["text"]
    assert leaving == (
        "Set the home to away? Every room heats to the away temperature until you choose Back home."
    )
    assert back.startswith("Set the home to auto?")


def _leaving(*follows_away: bool | None) -> str:
    """What Leaving now asks in a home of rooms named A, B, ... with these ``follows_away``
    (``None``: the key left out)."""
    rooms = [
        {"id": f"room_{index}", "name": chr(ord("A") + index), "trvs": [{"entity": "climate.x"}]}
        | ({} if value is None else {"follows_away": value})
        for index, value in enumerate(follows_away)
    ]
    cards = {
        card.get("name"): card
        for card in _actions(build_dashboard(parse_home({"version": 1, "rooms": rooms})))
    }
    text: str = cards["Leaving now"]["tap_action"]["confirmation"]["text"]
    return text


def test_leaving_names_the_rooms_that_keep_their_schedule_while_away() -> None:
    """A room with ``follows_away: false`` is not set back (concept section 5.3, row 5), so the
    question does not say that every room is; without such a room it is as before."""
    every = (
        "Set the home to away? Every room heats to the away temperature until you choose Back home."
    )
    assert _leaving(None, True) == every
    assert _leaving(None, False) == (
        "Set the home to away? Every room but B heats to the away temperature until you choose "
        "Back home; B keeps its schedule."
    )
    assert _leaving(False, True, False, False) == (
        "Set the home to away? Every room but A, C and D heats to the away temperature until you "
        "choose Back home; A, C and D keep their schedule."
    )
    assert _leaving(False, False) == (
        "Set the home to away? A and B keep their schedule: no room heats to the away temperature."
    )


@pytest.mark.parametrize("value", [0, None, "false"])
def test_follows_away_must_be_true_or_false(value: object) -> None:
    """As cave_heating's validator: ``null`` too is refused, not taken as the default."""
    room = {"id": "guest", "name": "Guest", "trvs": [{"entity": "climate.x"}]}
    room["follows_away"] = value
    with pytest.raises(DashboardError, match="room guest, follows_away: expected true or false"):
        parse_home({"version": 1, "rooms": [room]})


@pytest.mark.parametrize("home", HOMES)
def test_the_warm_up_buttons_boost_their_own_room_for_30_60_and_120_minutes(home: str) -> None:
    """At once, without a question and without a temperature (so at the room's boost
    temperature); holding or double-tapping a button does nothing."""
    dashboard = _dashboard(home)
    ids = _ids(home)
    rows = _warm_up_rows(dashboard)
    # One row on each room's page, and nowhere else (the owner's decision of 9 December 2026).
    assert rows == [
        page["sections"][1]["cards"][1]["entities"][0] for page in room_pages(dashboard)
    ]
    for row, room in zip(rows, ids, strict=True):
        climate = f"climate.cave_{room}"
        minutes = []
        for button in row["entities"]:
            assert button["entity"] == climate
            action = button["tap_action"]
            assert action["action"] == "perform-action"
            assert action["perform_action"] == "cave_heating.boost"
            assert action["target"] == {"entity_id": climate}
            assert set(action["data"]) == {"duration"}
            assert "confirmation" not in action
            assert button["hold_action"] == {"action": "none"}
            assert button["double_tap_action"] == {"action": "none"}
            assert button["show_name"] is True
            hours, mins, secs = (int(part) for part in action["data"]["duration"].split(":"))
            minutes.append(
                timedelta(hours=hours, minutes=mins, seconds=secs) / timedelta(minutes=1)
            )
        assert minutes == [30, 60, 120]
        assert [button["name"] for button in row["entities"]] == ["30 min", "1 h", "2 h"]


@pytest.mark.parametrize("home", ["no_rooms", "demo_home"])
def test_the_start_views_quick_actions_are_leaving_and_back_only(home: str) -> None:
    """The warm-up buttons are on the rooms' pages, not on the start view."""
    cards = _actions(_dashboard(home))
    assert [(card["type"], card.get("name")) for card in cards] == [
        ("heading", None),
        ("tile", "Home mode"),
        ("tile", "Leaving now"),
        ("tile", "Back home"),
    ]
    assert "cave_heating.boost" not in yaml.safe_dump(rooms_view(_dashboard(home)))


def test_each_rooms_page_has_its_warm_up_buttons_under_a_heading() -> None:
    for page in room_pages(_dashboard("demo_home")):
        heading, buttons, *_ = page["sections"][1]["cards"]
        assert heading["heading"] == "Warm up now"
        assert buttons["type"] == "entities"
        assert [row["type"] for row in buttons["entities"]] == ["buttons"]


# --- The week plan ------------------------------------------------------------------------------


def _week(cards: list[dict[str, Any]]) -> dict[str, Any] | None:
    for index, card in enumerate(cards):
        if card.get("heading") == "Week plan":
            week: dict[str, Any] = cards[index + 1]
            return week
    return None


def test_the_week_plan_shows_exactly_the_rooms_with_a_schedule_helper() -> None:
    """The preheat home: three rooms with a schedule helper, the bathroom with an input_boolean."""
    dashboard = _dashboard("preheat")
    week = _week(more_view(dashboard)["sections"][2]["cards"])
    assert week is not None
    reasons = [
        f"sensor.cave_{room['id']}_reason"
        for room in _data("preheat")["rooms"]
        if str(room.get("schedule", "")).startswith("schedule.")
    ]
    assert reasons == [
        "sensor.cave_living_room_reason",
        "sensor.cave_kitchen_reason",
        "sensor.cave_bedroom_reason",
    ]
    assert week["entity_id"] == reasons
    assert "sensor.cave_bathroom_reason" not in week["content"]
    # Each page shows its own room's week, and the bathroom's page none.
    for page in room_pages(dashboard):
        own = _week(page["sections"][1]["cards"])
        room = page["path"].removeprefix("room-")
        if room == "bathroom":
            assert own is None
        else:
            assert own is not None
            assert own["entity_id"] == [f"sensor.cave_{room}_reason"]


@pytest.mark.parametrize("home", ["no_rooms", "one_room", "demo_home"])
def test_without_a_schedule_helper_there_is_no_week_plan(home: str) -> None:
    dashboard = _dashboard(home)
    assert "Week plan" not in yaml.safe_dump(dashboard)
    headings = [section["cards"][0].get("heading") for section in more_view(dashboard)["sections"]]
    assert headings[:2] == [None, "Home"]
    assert "Week plan" not in headings


def test_the_week_plan_says_where_to_change_the_times_and_mentions_preheat_only_with_it() -> None:
    with_preheat = _week(more_view(_dashboard("preheat"))["sections"][2]["cards"])
    without = _week(more_view(_dashboard("costs"))["sections"][2]["cards"])
    assert with_preheat is not None
    assert without is not None
    for card in (with_preheat, without):
        assert "(/config/helpers)" in card["content"]
    assert "pre-heat" in with_preheat["content"]
    assert "pre-heat" not in without["content"]


def test_a_room_without_a_schedule_helper_is_left_out_of_the_week_plan() -> None:
    data = _data("costs")
    data["rooms"][1]["schedule"] = "input_boolean.bedroom_heating"
    dashboard = build_dashboard(parse_home(data))
    week = _week(more_view(dashboard)["sections"][2]["cards"])
    assert week is not None
    assert week["entity_id"] == ["sensor.cave_living_room_reason", "sensor.cave_bathroom_reason"]
    assert home_section_index(dashboard) == 1


def test_the_home_mode_is_a_full_width_tile_whose_dialog_sets_it() -> None:
    """The home mode is a tile under the heading of who is home, not a chip: a heading badge is
    lower than the 44 px a tap target needs. Its tap opens the dialog, which sets auto, away or
    off (the dropdown on the home's section did the same), so it has no action of its own."""
    (heading, tile, *_) = _actions(_dashboard("demo_home"))
    assert HOME_MODE not in [badge["entity"] for badge in heading["badges"]]
    assert tile == {
        "type": "tile",
        "entity": HOME_MODE,
        "name": "Home mode",
        "grid_options": {"columns": "full"},
    }
