"""The dashboard generator: golden files, determinism, the allow-list and failing cleanly.

Golden files live in ``tests/tools/golden/<home>/``: ``heating.yaml`` is the input and
``dashboard.yaml`` the expected output. After changing the generator on purpose, rewrite them
and review the diff in Git::

    UPDATE_GOLDEN=1 uv run pytest tests/tools/test_render_dashboard.py

These tests do not use Home Assistant. The templates of the maintenance view are rendered in
tests/tools/templates.
"""

import copy
import difflib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.tools.parts import (
    home_cards,
    home_section_index,
    more_view,
    room_pages,
    room_sections,
    rooms_view,
    start_cards,
    tabs,
    view,
)
from tools import render_dashboard
from tools.render_dashboard import (
    NEON,
    WALL,
    DashboardError,
    Loaded,
    Look,
    build_dashboard,
    check_dashboard,
    load_home,
    load_plan,
    main,
    parse_costs,
    parse_home,
    render,
    render_file,
    render_month_file,
    render_plan_file,
    render_wall_file,
    wall_dashboard,
)

GOLDEN = Path(__file__).parent / "golden"
HOMES = [
    "no_rooms",
    "one_room",
    "all_optional",
    "demo_home",
    "costs",
    "cooling_costs",
    "measured_costs",
    "weather",
    "insights",
    "preheat",
    "mould",
    "watched",
    "lamps",
    "remote",
    "every_feature",
    "plan",
]
WALL_GOLDENS = ["no_rooms", "demo_home", "every_feature", "plan"]
REPO = Path(__file__).parents[2]

# Written out here on purpose, apart from the generator's own allow-list: a card type added to
# the generator by mistake must fail this test, not silently extend both lists.
BUILT_IN_CARDS = {
    "entities",
    "todo-list",
    "calendar",
    "heading",
    "history-graph",
    "markdown",
    "thermostat",
    "tile",
    "statistics-graph",
    "statistic",
    # Only around the one card of a panel view and a notice above it (a file's cards failed).
    "vertical-stack",
    # Home Assistant's map card beside the plan card, and the system's own two cards.
    "map",
    "custom:cave-plan-card",
    "custom:cave-wall-card",
    "custom:cave-neon-card",
    "custom:cave-neon-plan-card",
    "custom:cave-month-card",
    # Only on the parcels' page, only with details_for (work package 92).
    "custom:cave-parcels-card",
}
BUILT_IN_FEATURES = {
    "climate-hvac-modes",
    "climate-preset-modes",
    "media-player-playback",
    "numeric-input",
}
BUILT_IN_BADGES = {"entity"}
# Name items of the frontend (`name: {type: ...}`), filled in from the registries.
BUILT_IN_NAME_ITEMS = {"entity"}
# Special rows of the entities card, and the conditions of a card's `visibility`.
BUILT_IN_SPECIAL_ROWS = {"buttons", "attribute"}
BUILT_IN_CONDITIONS = {"state", "numeric_state", "or"}
# The options of a view: a tab, or a subview with a back arrow.
BUILT_IN_VIEW_OPTIONS = {
    "title",
    "path",
    "icon",
    "type",
    "sections",
    "subview",
    "back_path",
    "max_columns",
}
# The size of a card in a section, as the card editor's Layout tab writes it.
# ``rows`` is the calendar card's alone.
BUILT_IN_GRID_OPTIONS = {"columns", "rows"}
OWN_NAME = {"type": "entity"}


def _optional(home: str, name: str) -> Path | None:
    path = GOLDEN / home / name
    return path if path.is_file() else None


def rendered(home: str, language: str = "en") -> str:
    """The golden home's dashboard, with each optional file it has beside its heating.yaml: the
    costs, the garage door, the cooling, the lamps, the laundry, the plan and the cameras."""
    return render_file(
        GOLDEN / home / "heating.yaml",
        _optional(home, "costs.yaml"),
        garage=_optional(home, "garage.yaml"),
        cooling=_optional(home, "cooling.yaml"),
        lamps=_optional(home, "lamps.yaml"),
        laundry=_optional(home, "laundry.yaml"),
        plan=_optional(home, "plan.yaml"),
        cameras=_optional(home, "cameras.yaml"),
        language=language,
    )


def built(home: str) -> dict[str, Any]:
    result: dict[str, Any] = yaml.safe_load(rendered(home))
    return result


def rendered_wall(home: str, look: Look = WALL) -> str:
    """The golden home's wall dashboard, or the same in another look."""
    folder = GOLDEN / home
    return render_wall_file(
        folder / "heating.yaml",
        garage=_optional(home, "garage.yaml"),
        lamps=_optional(home, "lamps.yaml"),
        laundry=_optional(home, "laundry.yaml"),
        look=look,
        plan=_optional(home, "plan.yaml"),
        cameras=_optional(home, "cameras.yaml"),
    )


def rendered_month(home: str, language: str = "en") -> str:
    """The golden home's month dashboard."""
    return render_month_file(
        GOLDEN / home / "heating.yaml",
        costs=_optional(home, "costs.yaml"),
        laundry=_optional(home, "laundry.yaml"),
        language=language,
    )


@pytest.mark.parametrize("home", WALL_GOLDENS)
def test_the_month_dashboard_matches_the_golden_file(home: str) -> None:
    actual = rendered_month(home)
    golden = GOLDEN / home / "month.yaml"
    if os.environ.get("UPDATE_GOLDEN"):
        golden.write_text(actual, encoding="utf-8")
    assert actual == golden.read_text(encoding="utf-8")


@pytest.mark.parametrize(("language", "file"), [("en", "month.yaml"), ("de", "month.de.yaml")])
def test_the_month_card_of_a_home_with_everything_matches_the_golden_file(
    language: str, file: str
) -> None:
    """What the generator hands the card: the language, each room's page and which parts exist."""
    actual = rendered_month("month_full", language)
    golden = GOLDEN / "month_full" / file
    if os.environ.get("UPDATE_GOLDEN"):
        golden.write_text(actual, encoding="utf-8")
    assert actual == golden.read_text(encoding="utf-8")


@pytest.mark.parametrize("look", [WALL, NEON], ids=["wall", "neon"])
@pytest.mark.parametrize("home", WALL_GOLDENS)
def test_the_wall_dashboard_matches_the_golden_file(home: str, look: Look) -> None:
    actual = rendered_wall(home, look)
    golden = GOLDEN / home / look.file
    if os.environ.get("UPDATE_GOLDEN"):
        golden.write_text(actual, encoding="utf-8")
    assert actual == golden.read_text(encoding="utf-8")


def test_the_german_dashboard_matches_the_golden_file() -> None:
    """One home in German (work package 79): what the English golden file does not show."""
    actual = rendered("every_feature", "de")
    golden = GOLDEN / "every_feature" / "dashboard_de.yaml"
    if os.environ.get("UPDATE_GOLDEN"):
        golden.write_text(actual, encoding="utf-8")
    expected = golden.read_text(encoding="utf-8")

    assert actual == expected, "\n" + _golden_diff(expected, actual, "every_feature")


#: The golden homes that have a floor plan of the current version.
PLAN_GOLDENS = sorted(path.parent.name for path in GOLDEN.glob("*/plan.yaml"))
TABS = [
    {"kind": "rooms", "path": "/cave-neon/neon"},
    {"kind": "plan", "path": "/cave-neon/plan"},
]


def heating_plan_card(home: str) -> dict[str, Any]:
    """The plan card of the heating dashboard's Plan tab."""
    (view,) = [view for view in built(home)["views"] if view["path"] == "plan"]
    card: dict[str, Any] = view["sections"][0]["cards"][0]
    assert card["type"] == "custom:cave-plan-card"
    return card


def on_the_wall(plan_card: dict[str, Any]) -> dict[str, Any]:
    """The Plan tab's card as the neon look has it: with the tabs."""
    return copy.deepcopy(plan_card) | {"type": "custom:cave-neon-plan-card", "tabs": TABS}


def expected_neon(wall: dict[str, Any], plan_card: dict[str, Any] | None) -> dict[str, Any]:
    """The neon dashboard that goes with a wall dashboard: the wall's, renamed and in the other
    card; with a plan card (the heating dashboard's) the tabs and the plan as a second view."""
    expected = copy.deepcopy(wall)
    expected["title"] = expected["views"][0]["title"] = "Neon"
    expected["views"][0]["path"] = "neon"
    (card,) = expected["views"][0]["cards"]
    if card["type"] != "custom:cave-wall-card":
        return expected  # the note of a home without rooms
    card["type"] = "custom:cave-neon-card"
    if plan_card is not None:
        card["tabs"] = TABS
        floors = on_the_wall(plan_card)
        expected["views"].append(
            {"title": "Plan", "path": "plan", "type": "panel", "cards": [floors]}
        )
    return expected


@pytest.mark.parametrize("home", WALL_GOLDENS)
def test_the_neon_dashboard_is_the_wall_dashboard_with_another_card(home: str) -> None:
    """Everything shown and everything that may be switched is the wall's: only the card's type
    and the dashboard's own name differ, and with a plan the tabs and the second view."""
    wall = yaml.safe_load(rendered_wall(home))
    neon = yaml.safe_load(rendered_wall(home, NEON))
    plan = heating_plan_card(home) if home in PLAN_GOLDENS else None
    assert neon == expected_neon(wall, plan)
    assert [view["type"] for view in neon["views"]] == ["panel"] * len(neon["views"])


def test_a_golden_home_has_a_plan() -> None:
    assert PLAN_GOLDENS
    assert set(PLAN_GOLDENS) & set(WALL_GOLDENS)


@pytest.mark.parametrize(
    "folder",
    sorted(path.parent for path in Path(__file__).parent.glob("golden*/**/wall.yaml")),
    ids=lambda folder: folder.name,
)
def test_every_golden_homes_two_wall_dashboards_differ_in_name_and_card_type_only(
    folder: Path,
) -> None:
    """The homes with parcels and bins have their golden files elsewhere: the same holds there."""
    wall = (folder / "wall.yaml").read_text(encoding="utf-8")
    neon = (folder / "neon.yaml").read_text(encoding="utf-8")
    plan = heating_plan_card(folder.name) if (folder / "plan.yaml").is_file() else None
    assert yaml.safe_load(neon) == expected_neon(yaml.safe_load(wall), plan)


def plan_home(name: str, tmp_path: Path) -> dict[str, Path | None]:
    """The files of a test home with a floor plan: a golden one, the demo's, or the golden plan's
    home with a TV in the plan too, so that everything a plan can show is on it."""
    folder = REPO / "sim" / "demo" if name == "demo" else GOLDEN / "plan"
    if name == "with a TV":
        folder = tmp_path / "home"
        shutil.copytree(GOLDEN / "plan", folder)
        shutil.copy(GOLDEN.parent / "golden_tv" / "tv.yaml", folder / "tv.yaml")
        plan = (folder / "plan.yaml").read_text(encoding="utf-8")
        plan = plan.replace("    cameras:", "    tv: {at: [430, 370]}\n    cameras:", 1)
        (folder / "plan.yaml").write_text(plan, encoding="utf-8")
    names = ("heating", "lamps", "laundry", "cameras", "tv", "plan")
    return {one: path if (path := folder / f"{one}.yaml").is_file() else None for one in names}


@pytest.mark.parametrize("language", ["en", "de"])
@pytest.mark.parametrize("name", ["plan", "demo", "with a TV"])
def test_the_neon_look_shows_what_the_plan_and_the_wall_show(
    tmp_path: Path, name: str, language: str
) -> None:
    """A change to one is made in both: the plan card of the Plan tab, of the page "Plan" and of
    the neon look differ in nothing but the neon one's type and tabs, and the neon card differs
    from the wall card in the same two only."""
    files = plan_home(name, tmp_path)
    heating = files.pop("heating")
    assert heating is not None

    def cards_of(text: str) -> list[dict[str, Any]]:
        return [view["cards"][0] for view in yaml.safe_load(text)["views"]]

    (wall,) = cards_of(render_wall_file(heating, language=language, **files))
    neon, neon_plan = cards_of(render_wall_file(heating, language=language, look=NEON, **files))
    (alone,) = cards_of(render_plan_file(heating, language=language, **files))
    views = yaml.safe_load(render_file(heating, language=language, **files))["views"]
    (tab,) = [view for view in views if view["path"] == "plan"]
    tab_card = tab["sections"][0]["cards"][0]

    assert alone == tab_card
    assert neon_plan == on_the_wall(tab_card)
    assert neon == wall | {"type": "custom:cave-neon-card", "tabs": TABS}
    if name == "with a TV":  # the comparison is of a home that has all of it
        assert {"cameras", "lamps", "machines", "tv"} <= {k for f in tab_card["floors"] for k in f}
        assert {"cameras", "lamps", "machines", "tv"} <= set(wall)


@pytest.mark.parametrize("home", PLAN_GOLDENS)
@pytest.mark.parametrize("plan", [None, "version: 1\n"], ids=["no file", "version 1"])
def test_without_a_plan_of_the_current_version_the_neon_dashboard_has_no_tab(
    tmp_path: Path, home: str, plan: str | None
) -> None:
    """D10: the file of before, byte for byte: one view, no `tabs`."""
    folder = tmp_path / home
    shutil.copytree(GOLDEN / home, folder)
    (folder / "plan.yaml").unlink()
    if plan is not None:
        (folder / "plan.yaml").write_text(plan, encoding="utf-8")
    files = {
        "lamps": folder / "lamps.yaml",
        "laundry": folder / "laundry.yaml",
    }
    if (folder / "cameras.yaml").is_file():
        files["cameras"] = folder / "cameras.yaml"
    neon = render_wall_file(folder / "heating.yaml", look=NEON, **files)
    with_plan = render_wall_file(
        folder / "heating.yaml",
        look=NEON,
        plan=folder / "plan.yaml" if plan is not None else None,
        **files,
    )
    assert with_plan == neon
    assert "tabs" not in neon
    assert len(yaml.safe_load(neon)["views"]) == 1


def test_a_home_with_a_plan_and_no_rooms_to_show_gets_no_second_view() -> None:
    """The note of a home without rooms has no tabs, so nothing could lead to a plan."""
    home = load_home(GOLDEN / "no_rooms" / "heating.yaml")
    plan = load_plan(
        GOLDEN / "plan" / "plan.yaml",
        GOLDEN / "plan" / "heating.yaml",
        GOLDEN / "plan" / "lamps.yaml",
        GOLDEN / "plan" / "laundry.yaml",
        cameras=GOLDEN / "plan" / "cameras.yaml",
    )
    assert len(wall_dashboard(home, Loaded(plan=plan), NEON)["views"]) == 1


@pytest.mark.parametrize(
    "kind",
    [
        "custom:cave-wall-card",
        "custom:cave-plan-card",
        "custom:cave-neon-card",
        "custom:cave-neon-plan-card",
    ],
)
def test_only_the_neon_cards_accept_tabs(kind: str) -> None:
    view = {"title": "x", "path": "x", "type": "panel", "cards": [{"type": kind, "tabs": []}]}
    problems = render_dashboard.check_dashboard({"title": "x", "views": [view]})
    assert any("`tabs` is not allowed" in problem for problem in problems) == ("neon" not in kind)


def _golden_diff(expected: str, actual: str, name: str) -> str:
    diff = difflib.unified_diff(
        expected.splitlines(keepends=True),
        actual.splitlines(keepends=True),
        fromfile=f"golden/{name}/dashboard.yaml",
        tofile="generated",
    )
    return "".join(diff)


@pytest.mark.parametrize("home", HOMES)
def test_output_matches_the_golden_file(home: str) -> None:
    """The generated dashboard is the reviewed one, byte for byte."""
    actual = rendered(home)
    golden = GOLDEN / home / "dashboard.yaml"
    if os.environ.get("UPDATE_GOLDEN"):
        golden.write_text(actual, encoding="utf-8")
    expected = golden.read_text(encoding="utf-8")

    assert actual == expected, "\n" + _golden_diff(expected, actual, home)


@pytest.mark.parametrize("home", HOMES)
def test_same_input_gives_identical_bytes(home: str) -> None:
    """Nothing in the output depends on the run: no timestamps, no hash order."""
    first = rendered(home)
    second = rendered(home)

    assert first == second


def test_rooms_keep_the_order_of_the_file(tmp_path: Path) -> None:
    """Reversing the rooms in the input reverses the rooms' lines and their pages."""
    data = yaml.safe_load((GOLDEN / "demo_home" / "heating.yaml").read_text())

    def headings(rooms: list[dict[str, Any]]) -> list[str]:
        dashboard = build_dashboard(parse_home({**data, "rooms": rooms}))
        pages = [section["cards"][0]["heading"] for section in room_sections(dashboard)]
        lines = rooms_view(dashboard)["sections"][1]["cards"]
        names = [card["name"] for card in lines if card["type"] == "tile"]
        # A room with window contacts has its line in two forms (the open window on it).
        assert list(dict.fromkeys(names)) == pages
        return pages

    assert headings(data["rooms"]) == ["Wohnzimmer", "Schlafzimmer", "Bad"]
    assert headings(list(reversed(data["rooms"]))) == ["Bad", "Schlafzimmer", "Wohnzimmer"]


@pytest.mark.parametrize("home", HOMES)
def test_output_parses_back_to_the_dashboard_that_was_built(home: str) -> None:
    """Writing as text loses nothing: multi-line templates survive as literal blocks."""
    dashboard = built(home)

    assert yaml.safe_load(render(dashboard)) == dashboard


def test_no_rooms_gives_a_dashboard_that_says_so() -> None:
    """A home without rooms still has its views and no room page; the start view explains itself,
    keeps the banner (for the batteries and devices) and the home-wide quick actions."""
    dashboard = yaml.safe_load(render_file(GOLDEN / "no_rooms" / "heating.yaml"))

    assert [view["path"] for view in dashboard["views"]] == ["rooms", "more", "maintenance"]
    home, rooms, to_say = rooms_view(dashboard)["sections"]
    assert [card.get("name") for card in home["cards"][2:]] == [
        "Home mode",
        "Leaving now",
        "Back home",
    ]
    assert [card["type"] for card in rooms["cards"]] == ["markdown"]
    assert "No rooms are configured" in rooms["cards"][0]["content"]
    assert [card["type"] for card in to_say["cards"]] == ["markdown"]
    assert len(view(dashboard, "maintenance")["sections"]) == 3


def test_a_room_with_nothing_optional_has_only_what_it_always_has() -> None:
    """Without sensors, windows or a schedule, the room shows its own entities only.

    Its window pause exists, but without a contact nothing can start it: neither its row nor its
    badge is shown, as on the card of a room with a FRITZ! thermostat and nothing else.
    """
    dashboard = yaml.safe_load(render_file(GOLDEN / "one_room" / "heating.yaml"))

    (room,) = room_sections(dashboard)
    heading, thermostat, rows, history = room["cards"]
    assert heading["heading"] == "Office"
    assert heading["badges"] == [
        {"type": "entity", "entity": "binary_sensor.cave_office_problem", "show_state": True}
    ]
    assert thermostat["entity"] == "climate.cave_office"
    assert rows["entities"] == [
        {"entity": "sensor.cave_office_reason", "name": OWN_NAME},
        {"entity": "number.cave_office_comfort_temperature", "name": OWN_NAME},
        {"entity": "number.cave_office_eco_temperature", "name": OWN_NAME},
        {"entity": "button.cave_office_resume_schedule", "name": OWN_NAME},
    ]
    assert history["entities"] == ["climate.cave_office"]


def test_the_window_pause_is_shown_exactly_for_the_rooms_with_contacts() -> None:
    """A room with a contact shows the pause as a row and a badge; the one without shows neither."""
    data = yaml.safe_load((GOLDEN / "all_optional" / "heating.yaml").read_text())
    (room,) = data["rooms"][:1]
    bare = {"id": "hall", "name": "Flur", "trvs": room["trvs"]}
    dashboard = build_dashboard(parse_home({**data, "rooms": [room, bare]}))

    ids = {room["name"]: room["id"], "Flur": "hall"}
    shown = {}
    for section in room_sections(dashboard):
        heading, _, rows, _ = section["cards"]
        pause = f"binary_sensor.cave_{ids[heading['heading']]}_window_open"
        in_rows = any(isinstance(r, dict) and r.get("entity") == pause for r in rows["entities"])
        in_badges = any(badge["entity"] == pause for badge in heading["badges"])
        shown[heading["heading"]] = (in_rows, in_badges)
    assert shown == {room["name"]: (True, True), "Flur": (False, False)}
    assert room.get("windows")


def test_every_optional_key_reaches_the_dashboard() -> None:
    """Presence, sensors, window contacts and schedule each show up where a person looks."""
    dashboard = yaml.safe_load(render_file(GOLDEN / "all_optional" / "heating.yaml"))

    who = start_cards(dashboard)[1]
    assert who["heading"] == "Who is home"
    assert [badge["entity"] for badge in who["badges"][1:]] == [
        "device_tracker.max_phone",
        "person.anna",
        "zone.home",
    ]
    for badge in who["badges"][2:]:
        # The entity's name in place of its state; the icon coloured by the state, so by the
        # frontend's rule for a device tracker or person: coloured unless `not_home`.
        assert "name" not in badge
        assert badge["show_icon"] is True
        assert badge["state_content"] == "name"
        assert badge["color"] == "state"
    occupied = who["badges"][0]
    assert occupied["entity"] == "binary_sensor.cave_home_occupied"
    assert "state_content" not in occupied
    assert "color" not in occupied
    living, bathroom, _ = (section["cards"] for section in room_sections(dashboard))
    assert living[2]["entities"] == [
        {"entity": "sensor.cave_living_room_reason", "name": OWN_NAME},
        {"entity": "binary_sensor.cave_living_room_window_open", "name": OWN_NAME},
        {"entity": "number.cave_living_room_comfort_temperature", "name": OWN_NAME},
        {"entity": "number.cave_living_room_eco_temperature", "name": OWN_NAME},
        {"entity": "button.cave_living_room_resume_schedule", "name": OWN_NAME},
        "schedule.living_room_heating",
        {"entity": "binary_sensor.wohnzimmer_fenster_contact", "name": "Window contact 1"},
        {"entity": "binary_sensor.wohnzimmer_balkontuer_contact", "name": "Window contact 2"},
    ]
    assert living[3]["entities"] == [
        "climate.cave_living_room",
        "sensor.wohnzimmer_temperature",
        "sensor.wohnzimmer_humidity",
    ]
    assert {"entity": "binary_sensor.bad_fenster_contact", "name": "Window contact"} in bathroom[2][
        "entities"
    ]


def _rows(dashboard: dict[str, Any]) -> Iterator[dict[str, Any] | str]:
    """The entity rows of the rooms view and the rooms' pages (not the special rows)."""
    for shown in [rooms_view(dashboard), more_view(dashboard), *room_pages(dashboard)]:
        for section in shown["sections"]:
            for card in section["cards"]:
                if card["type"] == "entities":
                    yield from (row for row in card["entities"] if "type" not in row)


@pytest.mark.parametrize("home", HOMES)
def test_no_window_contact_is_left_to_the_name_of_its_device_class(home: str) -> None:
    """Every contact of `windows` has a name of its own, not "Wohnzimmer Fenster Door".

    Home Assistant names a Zigbee contact after its device and its device class, so the row of a
    window would read as a door.
    """
    source = GOLDEN / home / "heating.yaml"
    windows = {w for room in load_home(source).rooms for w in room.windows}
    dashboard = yaml.safe_load(render_file(source))

    named = {row["entity"]: row["name"] for row in _rows(dashboard) if isinstance(row, dict)}

    assert windows <= set(named)
    assert all(named[window].startswith("Window contact") for window in windows)


@pytest.mark.parametrize(
    ("windows", "names"),
    [
        (["binary_sensor.a"], ["Window contact"]),
        (
            ["binary_sensor.fenster", "binary_sensor.balkontuer", "input_boolean.x"],
            ["Window contact 1", "Window contact 2", "Window contact 3"],
        ),
    ],
    ids=["one", "several"],
)
def test_window_contacts_are_numbered_in_the_order_of_the_file_when_there_are_several(
    windows: list[str], names: list[str]
) -> None:
    rows = render_dashboard.window_rows(windows)

    assert rows == [
        {"entity": window, "name": name} for window, name in zip(windows, names, strict=True)
    ]


def test_the_rooms_and_the_homes_own_entities_are_named_without_their_device() -> None:
    """Under the heading "Wohnzimmer" a row says "Comfort temperature", not the room again.

    Home Assistant's name, "Wohnzimmer Comfort temperature", is cut to "Wohnzimmer Comf..." on a
    phone. Every `cave_` entity in a row, a tile of the home's section or a chip of who is home is
    named by its own name, and nothing else is.
    """
    source = GOLDEN / "all_optional" / "heating.yaml"
    dashboard = yaml.safe_load(render_file(source))
    tiles = [card for card in home_cards(dashboard) if card["type"] == "tile"]
    rows = [row for row in _rows(dashboard) if isinstance(row, dict)]
    chips = start_cards(dashboard)[1]["badges"]

    for item in [*tiles, *rows, *chips]:
        is_cave = item["entity"].split(".")[1].startswith("cave_")
        assert (item.get("name") == OWN_NAME) == is_cave, item
    assert len(tiles) == 1
    assert "schedule.living_room_heating" in list(_rows(dashboard))


def test_the_start_view_has_the_home_mode_and_occupancy_and_more_the_away_temperature() -> None:
    """Occupancy is a chip of who is home and the home mode a tile under it (a chip is lower than
    44 px); the away temperature is a setting, in the home's section on "More"."""
    dashboard = yaml.safe_load(render_file(GOLDEN / "one_room" / "heating.yaml"))

    assert [badge["entity"] for badge in start_cards(dashboard)[1]["badges"]] == [
        "binary_sensor.cave_home_occupied",
    ]
    assert [card.get("entity") for card in home_cards(dashboard)[1:]] == [
        "number.cave_away_temperature"
    ]


def test_the_problem_card_lists_exactly_the_configured_rooms() -> None:
    """The maintenance view names each room's problem sensor, and no other room's."""
    dashboard = yaml.safe_load(render_file(GOLDEN / "demo_home" / "heating.yaml"))

    problems = view(dashboard, "maintenance")["sections"][2]["cards"][1]
    assert problems["entity_id"] == [
        "binary_sensor.cave_living_room_problem",
        "binary_sensor.cave_bedroom_problem",
        "binary_sensor.cave_bathroom_problem",
    ]
    assert "thermostats" in problems["content"]
    assert "messages" in problems["content"]


def test_the_maintenance_view_shows_each_rooms_link_losses() -> None:
    """Work package 49: one row per configured room, its link losses sensor under its name; a
    home without rooms has no such section."""
    dashboard = yaml.safe_load(render_file(GOLDEN / "demo_home" / "heating.yaml"))

    heading, losses = view(dashboard, "maintenance")["sections"][3]["cards"]
    assert heading["heading"] == "Thermostat link losses, 7 days"
    assert losses == {
        "type": "entities",
        "entities": [
            {"entity": "sensor.cave_living_room_link_losses", "name": "Wohnzimmer"},
            {"entity": "sensor.cave_bedroom_link_losses", "name": "Schlafzimmer"},
            {"entity": "sensor.cave_bathroom_link_losses", "name": "Bad"},
        ],
    }
    empty = yaml.safe_load(render_file(GOLDEN / "no_rooms" / "heating.yaml"))
    maintenance = view(empty, "maintenance")
    assert maintenance["path"] == "maintenance"
    headings = [
        card["heading"]
        for section in maintenance["sections"]
        for card in section["cards"]
        if card["type"] == "heading"
    ]
    assert headings, "the maintenance view of a home without rooms has its other sections"
    assert "Thermostat link losses, 7 days" not in headings


def test_the_generator_names_no_device(tmp_path: Path) -> None:
    """Battery and availability come from templates, so no thermostat or sensor id is in them."""
    dashboard = yaml.safe_load(render_file(GOLDEN / "demo_home" / "heating.yaml"))

    batteries, unavailable = view(dashboard, "maintenance")["sections"][:2]
    for section in (batteries, unavailable):
        content = section["cards"][1]["content"]
        assert "wohnzimmer" not in content
        assert "climate." not in content


# ---------------------------------------------------------------------------------------------
# Built-in cards only
# ---------------------------------------------------------------------------------------------


def _conditions(conditions: list[dict[str, Any]]) -> Iterator[tuple[str, str]]:
    for condition in conditions:
        yield "condition", condition["condition"]
        yield from _conditions(condition.get("conditions", []))


def _walk_types(dashboard: dict[str, Any]) -> Iterator[tuple[str, str]]:
    """Every ``(kind, type)`` the dashboard uses: cards, features, heading badges, name items,
    special rows, visibility conditions, and the options of the views."""
    for shown in dashboard["views"]:
        for option in shown:
            yield "view option", option
        for section in shown["sections"]:
            for card in section["cards"]:
                yield "card", card["type"]
                for feature in card.get("features", []):
                    yield "feature", feature["type"]
                for badge in card.get("badges", []):
                    yield "badge", badge["type"]
                yield from _conditions(card.get("visibility", []))
                yield from (("grid option", key) for key in card.get("grid_options", {}))
                rows = [row for row in card.get("entities", []) if isinstance(row, dict)]
                yield from (("special row", row["type"]) for row in rows if "type" in row)
                buttons = [button for row in rows for button in row.get("entities", [])]
                for item in [card, *card.get("badges", []), *rows, *buttons]:
                    if isinstance(item.get("name"), dict):
                        yield "name item", item["name"]["type"]


def _all_used_types() -> set[tuple[str, str]]:
    used: set[tuple[str, str]] = set()
    for home in HOMES:
        used.update(_walk_types(yaml.safe_load(rendered(home))))
        for look in (WALL, NEON):
            for shown in yaml.safe_load(rendered_wall(home, look))["views"]:
                used.update(("card", card["type"]) for card in shown["cards"])
        (month,) = yaml.safe_load(rendered_month(home))["views"]
        used.update(("card", card["type"]) for card in month["cards"])
    # The TV's cards are pinned in golden_tv/ (test_tv.py), beside the golden homes.
    tv = GOLDEN.parent / "golden_tv"
    used.update(_walk_types(yaml.safe_load(render_file(tv / "heating.yaml", tv=tv / "tv.yaml"))))
    # The shopping list's card is pinned in golden_household/ (test_shopping_card.py).
    home_dir = GOLDEN.parent / "golden_household"
    listed = render_file(home_dir / "heating.yaml", household=home_dir / "household.yaml")
    used.update(_walk_types(yaml.safe_load(listed)))
    # And the calendar card in golden_appointments/ (test_appointments_card.py).
    days = GOLDEN.parent / "golden_appointments"
    shown = render_file(days / "heating.yaml", household=days / "household.yaml")
    used.update(_walk_types(yaml.safe_load(shown)))
    # The card of what is in the parcels needs ``details_for``, which no golden home has.
    parcels = GOLDEN.parent / "golden_parcels"
    with tempfile.TemporaryDirectory() as folder:
        named = Path(folder) / "parcels.yaml"
        text = (parcels / "parcels.yaml").read_text(encoding="utf-8")
        named.write_text(text + "details_for: [person.alex]\n", encoding="utf-8")
        shown = render_file(parcels / "heating.yaml", parcels=named)
    used.update(_walk_types(yaml.safe_load(shown)))
    return used


def test_only_listed_cards_features_and_badges_are_used() -> None:
    """Everything the generator emits for the golden homes is on the written-out list."""
    used = _all_used_types()

    assert {t for kind, t in used if kind == "card"} <= BUILT_IN_CARDS
    assert {t for kind, t in used if kind == "feature"} <= BUILT_IN_FEATURES
    assert {t for kind, t in used if kind == "badge"} <= BUILT_IN_BADGES
    assert {t for kind, t in used if kind == "name item"} <= BUILT_IN_NAME_ITEMS
    assert {t for kind, t in used if kind == "special row"} <= BUILT_IN_SPECIAL_ROWS
    assert {t for kind, t in used if kind == "condition"} <= BUILT_IN_CONDITIONS
    assert {t for kind, t in used if kind == "view option"} <= BUILT_IN_VIEW_OPTIONS
    assert {t for kind, t in used if kind == "grid option"} <= BUILT_IN_GRID_OPTIONS
    custom = {t for _, t in used if t.startswith("custom:")}
    assert custom == {
        "custom:cave-month-card",
        "custom:cave-plan-card",
        "custom:cave-wall-card",
        "custom:cave-neon-card",
        "custom:cave-neon-plan-card",
        "custom:cave-parcels-card",
    }


def test_the_generators_allow_list_is_the_written_out_list() -> None:
    """Widening the allow-list is a change this test makes someone look at."""
    assert render_dashboard.ALLOWED_CARD_TYPES == BUILT_IN_CARDS
    assert set(render_dashboard.ALLOWED_FEATURE_OPTIONS) == BUILT_IN_FEATURES
    assert set(render_dashboard.ALLOWED_BADGE_OPTIONS) == BUILT_IN_BADGES
    assert set(render_dashboard.ALLOWED_NAME_ITEM_OPTIONS) == BUILT_IN_NAME_ITEMS
    assert set(render_dashboard.ALLOWED_SPECIAL_ROW_OPTIONS) == BUILT_IN_SPECIAL_ROWS
    assert set(render_dashboard.ALLOWED_CONDITION_OPTIONS) == BUILT_IN_CONDITIONS
    assert render_dashboard.ALLOWED_VIEW_OPTIONS == BUILT_IN_VIEW_OPTIONS
    assert render_dashboard.CALENDAR_GRID_OPTIONS == BUILT_IN_GRID_OPTIONS
    assert frozenset({"columns"}) == render_dashboard.ALLOWED_GRID_OPTIONS


def test_the_allow_list_is_not_wider_than_what_is_used() -> None:
    """Every allowed card type, feature, badge, name item, special row, condition and view option
    is exercised by a golden file."""
    used = _all_used_types()

    # The stack stands only around a notice of a failure (test_contained.py), in no golden file.
    assert {t for kind, t in used if kind == "card"} == BUILT_IN_CARDS - {"vertical-stack"}
    assert {t for kind, t in used if kind == "feature"} == BUILT_IN_FEATURES
    assert {t for kind, t in used if kind == "badge"} == BUILT_IN_BADGES
    assert {t for kind, t in used if kind == "name item"} == BUILT_IN_NAME_ITEMS
    assert {t for kind, t in used if kind == "special row"} == BUILT_IN_SPECIAL_ROWS
    assert {t for kind, t in used if kind == "condition"} == BUILT_IN_CONDITIONS
    assert {t for kind, t in used if kind == "view option"} == BUILT_IN_VIEW_OPTIONS
    assert {t for kind, t in used if kind == "grid option"} == BUILT_IN_GRID_OPTIONS


@pytest.mark.parametrize("home", HOMES)
def test_the_golden_dashboards_pass_the_check(home: str) -> None:
    """The check reports nothing for what the generator produces."""
    assert check_dashboard(yaml.safe_load(rendered(home))) == []


def _dashboard() -> dict[str, Any]:
    result: dict[str, Any] = yaml.safe_load(render_file(GOLDEN / "all_optional" / "heating.yaml"))
    return result


# In `_dashboard()` the first room's page is the fourth view (after the start view, "More" and
# maintenance), its card the page's first section; the home's section is the second of "More".
ROOM = "views[3].sections[0]"
HOME = "views[1].sections[1]"


def _room_cards(dashboard: dict[str, Any]) -> list[dict[str, Any]]:
    page = dashboard["views"][3]
    assert page["subview"]
    cards: list[dict[str, Any]] = page["sections"][0]["cards"]
    return cards


def test_the_check_rejects_a_custom_card() -> None:
    """A card type outside the allow-list is reported with where it is."""
    dashboard = _dashboard()
    _room_cards(dashboard)[1]["type"] = "custom:better-thermostat-ui-card"

    (problem,) = check_dashboard(dashboard)

    assert f"{ROOM}.cards[1]" in problem
    assert "custom:better-thermostat-ui-card" in problem


def test_the_check_rejects_a_card_that_exists_but_is_not_on_the_list() -> None:
    """A built-in card the generator does not use is refused as well."""
    dashboard = _dashboard()
    dashboard["views"][0]["sections"][0]["cards"].append({"type": "gauge", "entity": "sensor.x"})

    (problem,) = check_dashboard(dashboard)

    assert "`gauge`" in problem


@pytest.mark.parametrize("cards", [0, 2])
def test_the_check_rejects_a_panel_view_without_exactly_one_card(cards: int) -> None:
    card = {"type": "markdown", "content": "x"}
    view = {"title": "Wall", "path": "wall", "type": "panel", "cards": [card] * cards}

    (problem,) = check_dashboard({"title": "Wall", "views": [view]})

    assert "exactly one card" in problem


def test_the_check_rejects_an_option_the_card_does_not_have() -> None:
    """A misspelt option would show an error card in the browser, so it fails here."""
    dashboard = _dashboard()
    _room_cards(dashboard)[2]["show_header_toogle"] = False

    (problem,) = check_dashboard(dashboard)

    assert "show_header_toogle" in problem


def test_the_check_rejects_a_feature_badge_or_row_outside_the_lists() -> None:
    """Features, heading badges and entity rows are checked like cards."""
    dashboard = _dashboard()
    cards = _room_cards(dashboard)
    cards[1]["features"].append({"type": "custom:feature"})
    cards[0]["badges"].append({"type": "button", "text": "x"})
    cards[2]["entities"].append({"type": "button", "entity": "button.x"})

    problems = check_dashboard(dashboard)

    assert len(problems) == 3
    assert any("feature type" in p for p in problems)
    assert any("badge type" in p for p in problems)
    assert any("row type" in p for p in problems)


def test_the_check_rejects_a_name_item_outside_the_list() -> None:
    """A name item the generator does not use, or a misspelt one, is refused wherever it is."""
    dashboard = _dashboard()
    cards = _room_cards(dashboard)
    cards[0]["badges"][0]["name"] = {"type": "device"}
    cards[2]["entities"][0]["name"] = [{"type": "entity"}, {"type": "aera"}]
    assert home_section_index(dashboard) == 1
    home_cards(dashboard)[1]["name"] = {"type": "entity", "x": 1}

    problems = check_dashboard(dashboard)

    assert problems == [
        f"{HOME}.cards[1].name: name item option `x` is not allowed",
        f"{ROOM}.cards[0].badges[0].name: name item `device` is not allowed",
        f"{ROOM}.cards[2].entities[0].name[1]: name item `aera` is not allowed",
    ]


def test_the_check_rejects_a_special_row_or_button_option_outside_the_lists() -> None:
    """The rows of the warm-up buttons are checked: their type, their options, their buttons."""
    dashboard = _dashboard()
    rows = dashboard["views"][3]["sections"][1]["cards"][1]["entities"]
    (warm_up,) = rows
    warm_up["entities"][0]["show_state"] = True
    warm_up["entities"][1]["name"] = {"type": "aera"}
    warm_up["style"] = "big"
    rows.append({"type": "divider"})

    problems = check_dashboard(dashboard)

    where = "views[3].sections[1].cards[1].entities"
    assert problems == [
        f"{where}[0]: row option `style` is not allowed",
        f"{where}[0].entities[0]: button option `show_state` is not allowed",
        f"{where}[0].entities[1].name: name item `aera` is not allowed",
        f"{where}[1]: row type `divider` is not allowed",
    ]


def test_the_check_rejects_a_condition_outside_the_list() -> None:
    """The conditions of `visibility`, also inside an `or`, and their options are checked."""
    dashboard = _dashboard()
    overview = rooms_view(dashboard)["sections"][0]["cards"]
    banner = overview[0]
    banner["visibility"][0]["conditions"].append({"condition": "screen", "media_query": "x"})
    banner["visibility"].append({"condition": "user", "users": ["x"]})
    leaving = overview[3]
    leaving["visibility"][0]["attribute"] = "options"
    # A card type that takes no conditions.
    overview[1] = {"type": "thermostat", "visibility": [{"condition": "state"}]}

    problems = check_dashboard(dashboard)

    count = len(banner["visibility"][0]["conditions"]) - 1
    assert problems == [
        f"views[0].sections[0].cards[0].visibility[0].conditions[{count}]: "
        "condition `screen` is not allowed",
        "views[0].sections[0].cards[0].visibility[1]: condition `user` is not allowed",
        "views[0].sections[0].cards[1]: card option `visibility` is not allowed",
        "views[0].sections[0].cards[3].visibility[0]: condition option `attribute` is not allowed",
    ]


def test_the_check_rejects_a_view_option_outside_the_list() -> None:
    """A view's options are checked like a card's: here the masonry view's `dense_section`."""
    dashboard = _dashboard()
    dashboard["views"][2]["dense_section_placement"] = True

    (problem,) = check_dashboard(dashboard)

    assert problem == "views[2]: view option `dense_section_placement` is not allowed"


def test_the_check_rejects_a_grid_option_outside_the_list() -> None:
    """The width of a room's line: `columns` only, not the unused `rows`, nor an older name."""
    dashboard = _dashboard()
    cards = rooms_view(dashboard)["sections"][0]["cards"]
    first, second = [index for index, card in enumerate(cards) if card["type"] == "tile"][:2]
    cards[first]["grid_options"]["rows"] = 2
    cards[first]["grid_options"]["grid_columns"] = 4
    cards[second]["grid_options"] = "full"

    problems = check_dashboard(dashboard)

    where = "views[0].sections[0].cards"
    assert problems == [
        f"{where}[{first}].grid_options: grid option `rows` is not allowed",
        f"{where}[{first}].grid_options: grid option `grid_columns` is not allowed",
        f"{where}[{second}].grid_options: expected a mapping",
    ]


def test_the_check_rejects_a_view_type_outside_sections() -> None:
    """Only the sections view is used."""
    dashboard = _dashboard()
    dashboard["views"][0]["type"] = "custom:grid-layout"

    (problem,) = check_dashboard(dashboard)

    assert "view type" in problem


def test_the_generator_refuses_to_write_a_card_outside_the_allow_list(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If the generator ever produced a disallowed card, it fails instead of writing it."""
    original = render_dashboard._room_section

    def with_custom_card(room: render_dashboard.Room) -> dict[str, Any]:
        section = original(room)
        section["cards"].append({"type": "custom:mushroom-chips-card"})
        return section

    monkeypatch.setattr(render_dashboard, "_room_section", with_custom_card)

    with pytest.raises(DashboardError, match=r"not allowed.*custom:mushroom-chips-card"):
        render_file(GOLDEN / "one_room" / "heating.yaml")


# ---------------------------------------------------------------------------------------------
# Reading the file and failing cleanly
# ---------------------------------------------------------------------------------------------


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "heating.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_unknown_keys_and_a_single_presence_entity_are_accepted(tmp_path: Path) -> None:
    """Keys the dashboard does not use, from this or a later release, do not matter."""
    path = _write(
        tmp_path,
        "version: 1\nfuture_key: {a: 1}\npresence: person.max\n"
        "rooms:\n  - id: a\n    name: A\n    something_new: true\n    trvs: []\n",
    )

    home = load_home(path)

    assert home.presence == ("person.max",)
    assert [room.id for room in home.rooms] == ["a"]


def test_a_missing_rooms_key_means_no_rooms(tmp_path: Path) -> None:
    """The starter file has no rooms; `rooms:` empty or absent is the same."""
    assert load_home(_write(tmp_path, "version: 1\n")).rooms == ()
    assert load_home(_write(tmp_path, "version: 1\nrooms:\n")).rooms == ()


def test_umlauts_are_written_as_they_are(tmp_path: Path) -> None:
    """Room names are shown to people, so the file is UTF-8 text, not escapes."""
    path = _write(tmp_path, "rooms:\n  - id: kitchen\n    name: Küche\n")

    text = render_file(path)

    assert "heading: Küche" in text


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("rooms: [", "not valid YAML at line"),
        ("- a\n- b\n", "must be a mapping"),
        ("", "must be a mapping"),
        ("version: 2\nrooms: []\n", "version 2 is not supported"),
        ("rooms: living_room\n", "`rooms` must be a list"),
        ("rooms:\n  - just text\n", r"rooms\[0\]: expected a mapping"),
        ("rooms:\n  - name: A\n", r"rooms\[0\]: id None must be"),
        ("rooms:\n  - id: Living Room\n    name: A\n", "id 'Living Room' must be"),
        ("rooms:\n  - id: a\n", "room a: name must be"),
        ("rooms:\n  - {id: a, name: A}\n  - {id: a, name: B}\n", "room id a is used twice"),
        (
            "rooms:\n  - {id: a, name: A, humidity_sensor: not an entity}\n",
            "room a, humidity_sensor: 'not an entity' is not an entity ID",
        ),
        ("rooms:\n  - {id: a, name: A, windows: [1]}\n", "room a, windows: 1 is not an entity ID"),
        ("rooms:\n  - {id: a, name: A, windows: {x: 1}}\n", "expected an entity ID or a list"),
        ("presence: [Person.Max]\n", "presence: 'Person.Max' is not an entity ID"),
        ('presence: ["person.a\\n"]\n', r"presence: 'person.a\\n' is not an entity ID"),
        ('rooms:\n  - {id: "a\\n", name: A}\n', r"id 'a\\n' must be"),
        ("insights: []\n", "insights: expected a mapping"),
        (
            "rooms:\n  - {id: a, name: A, window_detection: [1]}\n",
            "room a, window_detection: 1 is not an entity ID",
        ),
    ],
)
def test_a_file_it_cannot_use_is_refused_with_one_clear_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str, message: str
) -> None:
    """No traceback, a non-zero status, and a message that says what to fix."""
    path = _write(tmp_path, text)
    output = tmp_path / "out" / "heating.yaml"

    status = main([str(path), str(output)])

    captured = capsys.readouterr()
    assert status == 1
    assert captured.out == ""
    assert captured.err.startswith("render_dashboard: ")
    assert captured.err.count("\n") == 1
    assert "Traceback" not in captured.err
    assert str(path) in captured.err
    assert re.search(message, captured.err)
    assert not output.exists()


def test_a_missing_file_is_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """The message names the path."""
    status = main([str(tmp_path / "nope.yaml"), str(tmp_path / "out.yaml")])

    assert status == 1
    assert "nope.yaml: no such file" in capsys.readouterr().err


def test_a_failed_run_leaves_the_existing_dashboard_alone(tmp_path: Path) -> None:
    """Home Assistant keeps serving the last good dashboard when the new one cannot be made."""
    output = tmp_path / "heating.dashboard.yaml"
    output.write_text("previous\n")
    source = _write(tmp_path, "rooms: [")

    assert main([str(source), str(output)]) == 1

    assert output.read_text() == "previous\n"


def test_the_dashboard_is_written_to_the_given_file(tmp_path: Path) -> None:
    """The file appears with the directories above it, readable by the container user."""
    output = tmp_path / "dashboards" / "heating.yaml"

    status = main([str(GOLDEN / "demo_home" / "heating.yaml"), str(output)])

    assert status == 0
    assert output.read_text() == (GOLDEN / "demo_home" / "dashboard.yaml").read_text()
    assert output.stat().st_mode & 0o777 == 0o644
    wall = output.with_name("wall.yaml")
    assert wall.read_text() == rendered_wall("demo_home")
    assert wall.stat().st_mode & 0o777 == 0o644
    floor_plan = output.with_name("floor_plan.yaml")
    assert floor_plan.stat().st_mode & 0o777 == 0o644
    neon = output.with_name("neon.yaml")
    assert neon.read_text() == rendered_wall("demo_home", NEON)
    assert neon.stat().st_mode & 0o777 == 0o644
    month = output.with_name("month.yaml")
    assert month.read_text() == rendered_month("demo_home")
    assert month.stat().st_mode & 0o777 == 0o644
    extras = output.with_name("extras.yaml")
    assert sorted(output.parent.iterdir()) == [extras, floor_plan, output, month, neon, wall]


def test_the_command_gives_the_neon_dashboard_the_plan(tmp_path: Path) -> None:
    output = tmp_path / "dashboards" / "heating.yaml"
    folder = GOLDEN / "plan"
    arguments = [str(folder / "heating.yaml"), str(output)]
    for name in ("lamps", "laundry", "plan", "cameras"):
        arguments += [f"--{name}", str(folder / f"{name}.yaml")]

    assert main(arguments) == 0

    neon = output.with_name("neon.yaml").read_text(encoding="utf-8")
    assert neon == (folder / "neon.yaml").read_text(encoding="utf-8")


def test_a_dashboard_that_is_already_right_is_not_written_again(tmp_path: Path) -> None:
    """Home Assistant reads a YAML dashboard again when its file is newer and then reloads it in
    every open browser: the same bytes are not written again, the file keeps its time and inode."""
    output = tmp_path / "dashboards" / "heating.yaml"
    source = GOLDEN / "demo_home" / "heating.yaml"
    assert main([str(source), str(output)]) == 0
    os.utime(output, (1_000_000_000, 1_000_000_000))
    before = output.stat()

    assert main([str(source), str(output)]) == 0

    after = output.stat()
    assert (after.st_ino, after.st_mtime_ns) == (before.st_ino, before.st_mtime_ns)
    assert sorted(output.parent.iterdir()) == [
        output.with_name("extras.yaml"),
        output.with_name("floor_plan.yaml"),
        output,
        output.with_name("month.yaml"),
        output.with_name("neon.yaml"),
        output.with_name("wall.yaml"),
    ]


@pytest.mark.parametrize(
    ("previous", "mode"),
    [("an older dashboard\n", 0o644), (None, 0o600)],
    ids=["other bytes", "same bytes, other mode"],
)
def test_a_dashboard_that_differs_is_replaced(
    tmp_path: Path, previous: str | None, mode: int
) -> None:
    """Other bytes, or the same bytes with a mode the container user cannot read, are replaced."""
    output = tmp_path / "heating.yaml"
    source = GOLDEN / "demo_home" / "heating.yaml"
    expected = (GOLDEN / "demo_home" / "dashboard.yaml").read_text()
    output.write_text(expected if previous is None else previous)
    output.chmod(mode)
    os.utime(output, (1_000_000_000, 1_000_000_000))

    assert main([str(source), str(output)]) == 0

    assert output.read_text() == expected
    assert output.stat().st_mode & 0o777 == 0o644
    assert output.stat().st_mtime > 1_000_000_000


def test_the_dashboard_can_go_to_standard_output(capsys: pytest.CaptureFixture[str]) -> None:
    """`-` as the output prints it, for a look without writing anything."""
    assert main([str(GOLDEN / "no_rooms" / "heating.yaml"), "-"]) == 0

    assert capsys.readouterr().out == (GOLDEN / "no_rooms" / "dashboard.yaml").read_text()


def test_it_runs_as_a_script_without_the_repository_on_the_path(tmp_path: Path) -> None:
    """In the container it is started as `python /cave/tools/render_dashboard.py`."""
    output = tmp_path / "heating.yaml"
    command = [
        sys.executable,
        "-I",
        str(REPO / "tools" / "render_dashboard.py"),
        str(GOLDEN / "one_room" / "heating.yaml"),
        str(output),
    ]

    # The command is this interpreter running a file of this repository: nothing untrusted.
    result = subprocess.run(command, capture_output=True, text=True, check=False, cwd=tmp_path)

    assert result.returncode == 0, result.stderr
    assert output.read_text() == (GOLDEN / "one_room" / "dashboard.yaml").read_text()


def test_the_generator_does_not_import_the_integration() -> None:
    """It must stay runnable on its own, so it never depends on custom_components."""
    source = (REPO / "tools" / "render_dashboard.py").read_text()
    imported = {
        line.split()[1].split(".")[0]
        for line in source.splitlines()
        if line.startswith(("import ", "from "))
    }

    assert not imported & {"custom_components", "homeassistant"}


def test_the_inputs_are_not_modified() -> None:
    """Building twice from one parsed home gives the same dashboard and leaves it untouched."""
    home = load_home(GOLDEN / "all_optional" / "heating.yaml")
    snapshot = copy.deepcopy(home)

    assert build_dashboard(home) == build_dashboard(home)
    assert home == snapshot


# --- The costs view (concept section 15.8) ------------------------------------------------------


def _costs_view() -> dict[str, Any]:
    views = tabs(yaml.safe_load(rendered("costs")))
    assert [view["path"] for view in views] == ["rooms", "costs", "more"]
    found: dict[str, Any] = views[1]
    return found


def test_no_view_without_a_cost_configuration() -> None:
    for home in ("no_rooms", "one_room", "all_optional", "demo_home"):
        paths = [view["path"] for view in tabs(yaml.safe_load(rendered(home)))]
        assert paths == ["rooms", "more"]


def test_the_costs_view_has_the_form_the_statistics_and_every_radiator() -> None:
    view = _costs_view()
    headings = [section["cards"][0]["heading"] for section in view["sections"]]
    assert headings == [
        "Enter a reading",
        "Allocators",
        "Units",
        "Two weeks",
        "Euros",
        "Days and weeks",
        "Calculator",
        "Bills",
    ]
    form = view["sections"][0]["cards"][2]["entities"]
    assert [row["entity"] for row in form] == [
        "select.cave_costs_reading_radiator",
        "number.cave_costs_reading_value",
        "number.cave_costs_reading_reference_value",
        "button.cave_costs_record_reading",
        "button.cave_costs_correct_reading",
        "button.cave_costs_confirm_reading",
    ]
    units = view["sections"][2]["cards"]
    graph = units[2]
    assert graph["type"] == "statistics-graph"
    assert graph["entities"] == [
        "cave_costs:living_window_units",
        "cave_costs:bedroom_wall_units",
        "cave_costs:hall_wall_units",
    ]
    assert (graph["period"], graph["stat_types"], graph["chart_type"]) == (
        "month",
        ["change"],
        "bar",
    )
    assert [card["entity"] for card in units[3:]] == graph["entities"]
    assert all(card["type"] == "statistic" for card in units[3:])
    # The rooms the radiators are in, the heating's first, then the costs' own; not the
    # bathroom, which has no allocator here.
    assert (
        '  ["home", "Flat"],\n  ["living_room", "Wohnzimmer"],\n  ["bedroom", "Schlafzimmer"],\n'
        '  ["hall", "Flur"]\n]'
    ) in units[1]["content"]
    calculator = view["sections"][6]["cards"]
    assert [row["entity"] for row in calculator[2]["entities"]] == [
        "select.cave_costs_calculator_room",
        "select.cave_costs_calculator_change",
        "number.cave_costs_calculator_amount",
        "date.cave_costs_calculator_from",
        "date.cave_costs_calculator_to",
        "button.cave_costs_calculate",
    ]
    assert calculator[3]["entity_id"] == ["sensor.cave_costs_calculator"]
    days = view["sections"][5]["cards"][1]
    assert "sensor.cave_costs_hall_units_today" in days["entity_id"]
    assert "sensor.cave_costs_home_cost_last_week" in days["entity_id"]
    exchanges = view["sections"][1]["cards"][2]["content"]
    assert exchanges == (
        "**Exchanges**\n\n- Wohnzimmer Fenster: allocator 90000009 since 2025-03-10\n"
    )


def test_the_costs_view_needs_radiators(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    costs = tmp_path / "costs.yaml"
    costs.write_text("version: 1\nreference_date: '12-31'\n")
    status = main([str(GOLDEN / "one_room" / "heating.yaml"), "-", "--costs", str(costs)])
    assert status == 1
    assert capsys.readouterr().err == (
        f"render_dashboard: {costs}: the cost configuration has no `radiators` list\n"
    )


def test_a_costs_file_of_another_version_is_refused() -> None:
    with pytest.raises(DashboardError, match=r"costs\.yaml version 2 is not supported"):
        parse_costs(
            {"version": 2, "radiators": [{"id": "r1", "room": "bad"}]},
            parse_home(
                yaml.safe_load(
                    "version: 1\nrooms: [{id: bad, name: Bad, trvs: [{entity: climate.bad}]}]\n"
                )
            ),
        )
