"""The floor plan (work packages 68 and 70): the validator ``tools/plan.py`` and what the
generator makes of the file.

The golden home ``plan`` has invented rooms on two floors (a guest room, a room without a
thermostat, a room with only a name), lamps, a dryer, two cameras and a neighbour's shape. Its
dashboards are compared byte for byte by ``test_golden.py``.
No real geometry is in the repository. These tests do not use Home Assistant.
"""

import copy
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.tools.parts import view
from tools import lamps as lamp_file
from tools import plan
from tools.render_dashboard import (
    DashboardError,
    check_dashboard,
    main,
    render_file,
    render_plan_file,
)

GOLDEN = Path(__file__).parent / "golden"
HOME = GOLDEN / "plan"
REPO = Path(__file__).parents[2]
LAMPS = ("desk_lamp", "pantry_lamp")
MACHINES = ("dryer",)
CAMERAS = ("door_camera", "cellar_camera")


def _data() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load((HOME / "plan.yaml").read_text())
    return data


def _heating() -> lamp_file.Heating:
    return plan.load_heating(HOME / "heating.yaml")


def _parse(data: object, **options: Any) -> plan.Plan:
    lamps = options.pop("lamps", LAMPS)
    machines = options.pop("machines", MACHINES)
    options.setdefault("cameras", CAMERAS)
    return plan.parse(data, _heating(), lamps, machines, **options)


def _errors(data: object, **options: Any) -> list[str]:
    with pytest.raises(plan.PlanError) as raised:
        _parse(data, **options)
    return raised.value.errors


def _ground(data: dict[str, Any]) -> dict[str, Any]:
    floor: dict[str, Any] = data["floors"][0]
    return floor


# --- The validator -------------------------------------------------------------------------------


def test_the_golden_plan_is_valid() -> None:
    found = _parse(_data(), edited=True)
    ground, cellar = found.floors
    assert [room.id or room.name for room in ground.rooms] == [
        "kitchen",
        "study",
        "pantry",
        "Store|room",
    ]
    assert [lamp.id for lamp in ground.lamps] == ["desk_lamp", "pantry_lamp"]
    assert [machine.id for machine in ground.machines] == ["dryer"]
    assert cellar.rooms[0].guest_switch_at == (450, 200)


@pytest.mark.parametrize(
    ("change", "said"),
    [
        (
            lambda d: _ground(d)["rooms"][0].update(id="attic"),
            'rooms[0].id": "attic" is not a room',
        ),
        (lambda d: _ground(d)["rooms"][1].update(id="kitchen"), "is already placed by"),
        (
            lambda d: d["floors"][1]["rooms"][0].update(id="study"),
            'floor "cellar", field "rooms[0].id"',
        ),
        (lambda d: _ground(d)["rooms"][0].update(name="x"), "and not both"),
        (lambda d: _ground(d)["rooms"][0].pop("id"), "and not both"),
        (lambda d: d["floors"][1].update(id="ground"), '"ground" is used twice'),
        (lambda d: _ground(d).update(id="Ground floor"), 'field "id": must be'),
        (lambda d: _ground(d).update(view_box=[0, 0, 0, 800]), 'view_box": needs a width'),
        (lambda d: _ground(d).update(view_box=[0, 0, 1000]), 'view_box": must be [x, y'),
        (lambda d: _ground(d).update(view_box=[0, 0, float("inf"), 800]), 'view_box": must be'),
        (
            lambda d: _ground(d)["lamps"][0].update(at=[1051, 10]),
            'lamps[0].at": [1051, 10] lies outside',
        ),
        (lambda d: _ground(d)["lamps"][0].update(at=[1, True]), 'lamps[0].at": must be a point'),
        (
            lambda d: _ground(d)["lamps"][0].update(id="attic"),
            '"attic" is not a lamp of lamps.yaml',
        ),
        (lambda d: _ground(d)["lamps"][1].update(id="desk_lamp"), '"desk_lamp" is already placed'),
        (
            lambda d: _ground(d)["machines"][0].update(id="washer"),
            "is not a machine of laundry.yaml",
        ),
        (
            lambda d: _ground(d)["rooms"][1].update(
                shape={"polygon": [[0, 0], [10, 10], [10, 0], [0, 10]]}
            ),
            "cross or touch",
        ),
        (
            lambda d: _ground(d)["rooms"][1].update(
                shape={"polygon": [[0, 0], [10, 10], [20, 20]]}
            ),
            "cross or touch",
        ),
        (
            lambda d: _ground(d)["rooms"][1].update(shape={"polygon": [[0, 0], [10, 10]]}),
            "at least three points",
        ),
        (
            lambda d: _ground(d)["rooms"][0].update(shape={"rect": [0, 0, -1, 5]}),
            "a width and a height",
        ),
        (
            lambda d: _ground(d)["rooms"][0].update(shape={"circle": [0, 0]}),
            'shape": must be {rect',
        ),
        (
            lambda d: _ground(d)["rooms"][0].update(label_box=[900, 0, 200, 100]),
            'label_box": lies outside',
        ),
        (lambda d: _ground(d).update(name="x" * 41), 'name": is 41 characters long'),
        (lambda d: _ground(d)["labels"][0].update(text="a\nb"), 'labels[0].text": has a control'),
        (lambda d: _ground(d)["outside"][0].update(label=5), 'outside[0].label": must be a text'),
        (lambda d: _ground(d).update(colour="red"), 'field "colour": is not a known field'),
        (lambda d: _ground(d)["rooms"][0].update(climate="climate.x"), 'rooms[0].climate": is not'),
        (lambda d: _ground(d)["lamps"][0].update(entity="lock.door"), 'lamps[0].entity": is not'),
        (lambda d: _ground(d)["arrows"][0].update(points=[[1, 1]]), 'arrows[0]": must be'),
        (lambda d: _ground(d)["walls_open"].append([[1, 1]]), 'walls_open[1]": must be a segment'),
        (lambda d: d.update(picture="x.png"), 'Field "picture": is not a known field'),
        (lambda d: d.update(floors=[]), 'Field "floors": is required'),
    ],
)
def test_every_problem_names_its_floor_and_field(change: Any, said: str) -> None:
    data = _data()
    change(data)
    errors = _errors(data)
    assert any(said.lower() in error.lower() for error in errors), errors


def test_every_problem_is_named_at_once() -> None:
    data = _data()
    _ground(data)["rooms"][0]["id"] = "attic"
    _ground(data)["lamps"][0]["id"] = "nothing"
    data["floors"][1]["name"] = ""
    assert len(_errors(data)) == 3


def test_a_home_without_lamps_or_laundry_places_none() -> None:
    errors = _errors(_data(), lamps=None, machines=None)
    assert [e.split(", ", 1)[1] for e in errors] == [
        'field "lamps": the home has no lamps.yaml, so there is nothing to place; leave it out.',
        'field "machines": the home has no laundry.yaml, so there is nothing to place; leave it '
        "out.",
    ]


def _at_the_limits() -> dict[str, Any]:
    room = {"name": "x" * 40, "shape": {"polygon": []}}
    points = [[x * 10, 0] for x in range(20)] + [[x * 10, 100] for x in reversed(range(20))]
    room["shape"]["polygon"] = points
    floor = {
        "name": "n",
        "view_box": [0, 0, 1000, 800],
        "rooms": [copy.deepcopy(room) for _ in range(plan.MAX_ROOMS)],
        "labels": [{"at": [1, 1], "text": "t"}] * plan.MAX_MARKS,
    }
    floors = [{**copy.deepcopy(floor), "id": f"f{n}"} for n in range(plan.MAX_FLOORS)]
    return {"version": 2, "floors": floors}


def test_the_limits_are_accepted_and_one_more_is_refused() -> None:
    assert len(_parse(_at_the_limits()).floors) == plan.MAX_FLOORS
    for change in (
        lambda d: d["floors"].append({**copy.deepcopy(d["floors"][0]), "id": "more"}),
        lambda d: _ground(d)["rooms"].append(copy.deepcopy(_ground(d)["rooms"][0])),
        lambda d: _ground(d)["rooms"][0]["shape"]["polygon"].append([0, 50]),
        lambda d: _ground(d)["labels"].append({"at": [1, 1], "text": "t"}),
    ):
        data = _at_the_limits()
        change(data)
        assert "at most" in " ".join(_errors(data))


def test_the_margin_around_the_view_box_is_a_twentieth_of_the_longer_side() -> None:
    data = _data()
    _ground(data)["lamps"][0]["at"] = [1050, -50]
    assert _parse(data)
    _ground(data)["lamps"][0]["at"] = [1050, -51]
    assert "lies outside" in _errors(data)[0]


@pytest.mark.parametrize(
    ("data", "said"),
    [
        (None, "the file is empty"),
        ([1], "must be a mapping"),
        ({"version": "2"}, 'Field "version": must be a whole number'),
        ({"version": 3}, "version 3 is not supported"),
    ],
)
def test_a_file_of_the_wrong_shape_is_refused(data: object, said: str) -> None:
    assert said.lower() in _errors(data)[0].lower()


def test_version_1_is_refused_as_edited_with_a_hint_and_passes_as_an_applied_copy() -> None:
    """An update's check and restore's judge an applied copy: an old one must not block them."""
    old = {"version": 1, "picture": "x.png", "rooms": [{"id": "gone", "x": 1, "y": 2}]}
    (error,) = _errors(old, edited=True)
    assert "rewrite cave/plan.yaml as version 2" in error
    assert "./cave apply" in error
    assert _parse(old).outdated


# --- The command ---------------------------------------------------------------------------------


def _validate(tmp_path: Path, text: str, *extra: str) -> subprocess.CompletedProcess[str]:
    path = tmp_path / "plan.yaml"
    path.write_text(text)
    return subprocess.run(
        [
            sys.executable,
            "-I",
            str(REPO / "tools" / "plan.py"),
            str(path),
            "--heating",
            str(HOME / "heating.yaml"),
            *extra,
        ],
        capture_output=True,
        text=True,
        check=False,
    )


def test_the_command_says_valid_or_names_every_problem(tmp_path: Path) -> None:
    files = ("--lamps", str(HOME / "lamps.yaml"), "--laundry", str(HOME / "laundry.yaml"))
    files += ("--cameras", str(HOME / "cameras.yaml"))
    valid = _validate(tmp_path, (HOME / "plan.yaml").read_text(), *files, "--edited")
    assert valid.returncode == 0, valid.stderr
    assert valid.stdout.endswith("is valid: version 2, 2 floors, 5 rooms, 2 lamps and 1 machine.\n")
    invalid = _validate(tmp_path, (HOME / "plan.yaml").read_text())
    assert invalid.returncode == 1
    assert "is not valid (4 problems):" in invalid.stderr
    old = "version: 1\npicture: x.png\n"
    assert "not drawn any more" in _validate(tmp_path, old).stdout
    assert _validate(tmp_path, old, "--edited").returncode == 1
    assert plan.main([str(tmp_path / "plan.yaml")]) == plan.EXIT_USAGE
    assert plan.main(["--help"]) == plan.EXIT_VALID


# --- What the generator makes of it --------------------------------------------------------------


def _render(plan_file: Path | None = HOME / "plan.yaml", heating: Path | None = None) -> Any:
    return yaml.safe_load(
        render_file(
            heating or HOME / "heating.yaml",
            lamps=HOME / "lamps.yaml",
            laundry=HOME / "laundry.yaml",
            plan=plan_file,
            cameras=HOME / "cameras.yaml",
        )
    )


def _cards(dashboard: Any) -> list[dict[str, Any]]:
    (section,) = view(dashboard, "plan")["sections"]
    cards: list[dict[str, Any]] = section["cards"]
    return cards


def test_every_entity_is_derived_from_the_ids_the_file_names() -> None:
    card, map_card = _cards(_render())
    ground, cellar = card["floors"]
    kitchen, _, pantry, store = ground["rooms"]
    assert kitchen["climate"] == "climate.cave_kitchen"
    assert kitchen["temperature"] == "sensor.cave_kitchen_temperature"
    assert kitchen["humidity"] == "sensor.kitchen_humidity"
    assert kitchen["page"] == "/cave-heating/room-kitchen"
    assert pantry["temperature"] == "sensor.pantry_temperature"
    assert "climate" not in pantry
    assert "page" not in pantry
    assert set(store) == {"name", "shape"}
    assert [lamp["entity"] for lamp in ground["lamps"]] == ["switch.desk_lamp", "light.pantry_lamp"]
    assert ground["machines"][0]["entity"] == "sensor.cave_laundry_dryer"
    assert ground["machines"][0]["emptied"] == "button.cave_laundry_dryer_emptied"
    assert card["outdoor_temperature"] == "sensor.cave_outdoor_temperature"
    assert card["outdoor_humidity"] == "sensor.garden_humidity"
    assert card["weather"] == "weather.cave_outdoor"
    assert map_card["type"] == "map"
    assert map_card["entities"] == ["device_tracker.phone", "zone.home"]
    assert "hours_to_show" not in map_card  # no trail: nothing records a device_tracker
    # The guest room alone has a switch: the one that is its schedule.
    assert cellar["rooms"][0]["switch"] == {"entity": "input_boolean.guest_mode", "at": [450, 200]}
    assert not any("switch" in room for room in ground["rooms"])


def test_a_room_with_a_schedule_helper_has_no_switch(tmp_path: Path) -> None:
    heating = tmp_path / "heating.yaml"
    heating.write_text(
        (HOME / "heating.yaml")
        .read_text()
        .replace("input_boolean.guest_mode", "schedule.guest_heating")
        .replace("device_tracker.phone", "input_boolean.someone_home")
    )
    cards = _cards(_render(heating=heating))
    assert len(cards) == 1  # nobody who can be on a map: no map card
    assert "switch" not in cards[0]["floors"][1]["rooms"][0]


def test_the_map_draws_a_trail_for_a_person(tmp_path: Path) -> None:
    heating = tmp_path / "heating.yaml"
    heating.write_text(
        (HOME / "heating.yaml").read_text().replace("device_tracker.phone", "person.alex")
    )
    map_card = _cards(_render(heating=heating))[1]
    assert map_card["entities"] == ["person.alex", "zone.home"]
    assert map_card["hours_to_show"] == 6


def test_a_home_without_the_file_has_no_plan_view_and_nothing_else_changes() -> None:
    with_plan, without = _render(), _render(None)
    assert [v for v in with_plan["views"] if v["path"] != "plan"] == without["views"]
    assert "cave-plan-card" not in yaml.safe_dump(without)
    assert check_dashboard(with_plan) == []


def test_an_applied_plan_of_version_1_shows_what_to_do(tmp_path: Path) -> None:
    source = tmp_path / "plan.yaml"
    source.write_text("version: 1\npicture: plan.png\n")
    (card,) = _cards(_render(source))
    assert card["type"] == "markdown"
    assert "version 1" in card["content"]
    assert "./cave apply" in card["content"]


def test_a_plan_the_generator_cannot_use_is_refused_in_one_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "plan.yaml"
    data = _data()
    data["floors"][0]["lamps"][0]["at"] = [5000, 0]
    source.write_text(yaml.safe_dump(data))
    output = tmp_path / "heating.yaml"
    output.write_text("before\n")
    arguments = [str(HOME / "heating.yaml"), str(output), "--lamps", str(HOME / "lamps.yaml")]
    arguments += ["--laundry", str(HOME / "laundry.yaml")]
    arguments += ["--cameras", str(HOME / "cameras.yaml")]

    assert main([*arguments, "--plan", str(source)]) == 1

    error = capsys.readouterr().err
    assert error.count("\n") == 1
    assert "lies outside the floor's view_box" in error
    assert output.read_text() == "before\n"
    assert not output.with_name("wall.yaml").exists()
    assert not output.with_name("neon.yaml").exists()
    with pytest.raises(DashboardError, match=r"has no lamps\.yaml"):
        render_file(HOME / "heating.yaml", plan=HOME / "plan.yaml")


def test_the_check_holds_the_system_cards_and_the_map_to_their_options() -> None:
    dashboard = _render()
    index = [v["path"] for v in dashboard["views"]].index("plan")
    card, map_card = dashboard["views"][index]["sections"][0]["cards"]
    card["service"] = "lock.unlock"
    map_card["camera_image"] = "camera.door"
    where = f"views[{index}].sections[0].cards"
    assert check_dashboard(dashboard) == [
        f"{where}[0]: card option `service` is not allowed",
        f"{where}[1]: card option `camera_image` is not allowed",
    ]


# --- The TV (work package 104) --------------------------------------------------------------------


def _with_tv(floor: int = 0, value: object = None) -> dict[str, Any]:
    data = _data()
    data["floors"][floor]["tv"] = value if value is not None else {"at": [100, 100]}
    return data


def test_a_tv_is_placed_on_one_floor_and_only_where_there_is_a_tv_yaml() -> None:
    assert _parse(_with_tv(), has_tv=True).floors[0].tv == (100, 100)
    assert _parse(_data()).floors[0].tv is None
    assert 'field "tv": the home has no tv.yaml' in " ".join(_errors(_with_tv()))


@pytest.mark.parametrize(
    ("value", "said"),
    [
        ([100, 100], 'field "tv": must be a mapping with at'),
        ({}, 'field "tv.at": must be a point'),
        ({"at": [100, 100], "id": "x"}, 'field "tv.id": is not a known field'),
        ({"at": [-900, 100]}, "lies outside the floor's view_box"),
    ],
)
def test_a_wrong_tv_is_named(value: object, said: str) -> None:
    assert said in " ".join(_errors(_with_tv(value=value), has_tv=True))


def test_the_tv_stands_once_in_the_file() -> None:
    data = _with_tv()
    data["floors"][1]["tv"] = {"at": [100, 100]}

    assert 'Floor "cellar", field "tv": the TV is already placed' in " ".join(
        _errors(data, has_tv=True)
    )


def test_the_command_takes_the_tv_yaml_as_the_proof_that_there_is_a_tv(tmp_path: Path) -> None:
    text = yaml.safe_dump(_with_tv())
    other = ["--lamps", str(HOME / "lamps.yaml"), "--laundry", str(HOME / "laundry.yaml")]
    other += ["--cameras", str(HOME / "cameras.yaml")]
    tv_file = tmp_path / "tv.yaml"
    tv_file.write_text("version: 1\n", encoding="utf-8")

    without = _validate(tmp_path, text, *other)
    with_it = _validate(tmp_path, text, *other, "--tv", str(tv_file))

    assert without.returncode == 1
    assert "no tv.yaml" in without.stderr
    assert with_it.returncode == 0, with_it.stderr


# --- The cameras (work package 114) ---------------------------------------------------------------


def _placed_cameras(*cameras: Any) -> dict[str, Any]:
    """The golden plan with exactly these cameras, all on its first floor."""
    data = _data()
    del data["floors"][1]["cameras"]
    data["floors"][0]["cameras"] = list(cameras)
    return data


def test_a_camera_is_placed_by_its_id_and_only_where_there_is_a_cameras_yaml() -> None:
    ground, cellar = _parse(_data()).floors
    assert ground.cameras == (plan.Placed("door_camera", (600, 60)),)
    assert cellar.cameras == (plan.Placed("cellar_camera", (450, 80)),)

    assert _errors(_placed_cameras({"id": "door_camera", "at": [600, 60]}), cameras=None) == [
        'Floor "ground", field "cameras": the home has no cameras.yaml, so there is nothing to '
        "place; leave it out."
    ]


@pytest.mark.parametrize(
    ("camera", "said"),
    [
        ("door_camera", 'field "cameras[0]": must be a mapping with id and at'),
        ({"at": [600, 60]}, 'field "cameras[0].id": must be an id'),
        ({"id": "door_camera"}, 'field "cameras[0].at": must be a point'),
        ({"id": "door_camera", "at": [-900, 60]}, "lies outside the floor's view_box"),
        (
            {"id": "door_camera", "at": [600, 60], "live": "camera.x"},
            'field "cameras[0].live": is not a known field',
        ),
        (
            {"id": "gone_camera", "at": [600, 60]},
            '"gone_camera" is not a camera of cameras.yaml; its cameras are: "door_camera", '
            '"cellar_camera"',
        ),
    ],
)
def test_a_wrong_camera_is_named(camera: object, said: str) -> None:
    (error,) = _errors(_placed_cameras(camera))
    assert said in error


def test_a_camera_stands_once_in_the_file() -> None:
    data = _data()
    data["floors"][1]["cameras"][0]["id"] = "door_camera"

    assert _errors(data) == [
        'Floor "cellar", field "cameras[0].id": "door_camera" is already placed by floor '
        '"ground", cameras[0].'
    ]


def test_the_command_takes_the_cameras_of_the_cameras_yaml(tmp_path: Path) -> None:
    text = (HOME / "plan.yaml").read_text()
    other = ["--lamps", str(HOME / "lamps.yaml"), "--laundry", str(HOME / "laundry.yaml")]
    fewer = yaml.safe_load((HOME / "cameras.yaml").read_text())
    del fewer["cameras"][1]
    one = tmp_path / "cameras.yaml"
    one.write_text(yaml.safe_dump(fewer))

    without = _validate(tmp_path, text, *other)
    removed = _validate(tmp_path, text, *other, "--cameras", str(one))

    assert without.returncode == removed.returncode == 1
    assert "no cameras.yaml" in without.stderr
    assert '"cellar_camera" is not a camera of cameras.yaml' in removed.stderr


OCCUPIED = "binary_sensor.cave_home_occupied"
PAUSE = "input_boolean.cave_camera_pause"


def test_a_cameras_button_has_its_states_from_the_ids_the_files_name() -> None:
    card = _cards(_render())[0]
    ((door,), (cellar,)) = (floor["cameras"] for floor in card["floors"])

    detection = "switch.door_detection"
    assert door == {
        "name": "Door camera",
        "at": [600, 60],
        "live": "camera.door_camera_live_view",
        "states": [
            {
                "state": "not_reachable",
                "word": "not reachable",
                "when": [["device_tracker.door_camera", "not_home"]],
            },
            {
                "state": "reports_nothing",
                "word": "reports nothing",
                "when": [[detection, "on"], ["event.door_camera_motion", "unavailable"]],
            },
            {"state": "watching", "word": "watching", "when": [[detection, "on"]]},
            {"state": "paused", "word": "paused", "when": [[detection, "off"], [PAUSE, "on"]]},
            {"state": "not_watching", "word": "not watching", "when": [[detection, "off"]]},
            {"state": "not_reachable", "word": "not reachable"},
        ],
    }
    # Without `live` nothing to open, without `network` no tracker, as on the camera's own card.
    assert "live" not in cellar
    assert [state["state"] for state in cellar["states"]] == [
        "reports_nothing",
        "watching",
        "paused",
        "not_watching",
        "not_reachable",
    ]


def test_every_look_of_the_plan_always_has_the_cameras(tmp_path: Path) -> None:
    """The neon look too, a wall's screen: a camera is not hidden while somebody is home."""
    output = tmp_path / "heating.yaml"
    arguments = [str(HOME / "heating.yaml"), str(output)]
    for name in ("lamps", "laundry", "cameras", "plan"):
        arguments += [f"--{name}", str(HOME / f"{name}.yaml")]
    assert main(arguments) == 0

    def cameras(card: dict[str, Any]) -> list[dict[str, Any]]:
        return [camera for floor in card["floors"] for camera in floor["cameras"]]

    tab = _cards(yaml.safe_load(output.read_text()))[0]
    alone = yaml.safe_load((tmp_path / "floor_plan.yaml").read_text())["views"][0]["cards"][0]
    neon = yaml.safe_load((tmp_path / "neon.yaml").read_text())["views"][1]["cards"][0]
    assert cameras(neon) == cameras(tab) == cameras(alone)
    assert "shown_while" not in str(cameras(neon))
    assert [state["state"] for state in cameras(neon)[0]["states"]] == [
        "not_reachable",
        "reports_nothing",
        "watching",
        "paused",
        "not_watching",
        "not_reachable",
    ]


def test_without_the_key_the_cameras_change_nothing_on_the_plan(tmp_path: Path) -> None:
    data = _data()
    for floor in data["floors"]:
        del floor["cameras"]
    source = tmp_path / "plan.yaml"
    source.write_text(yaml.safe_dump(data))
    files = {"lamps": HOME / "lamps.yaml", "laundry": HOME / "laundry.yaml", "plan": source}

    with_them = render_plan_file(HOME / "heating.yaml", cameras=HOME / "cameras.yaml", **files)

    assert with_them == render_plan_file(HOME / "heating.yaml", **files)
    assert "cameras" not in with_them


def test_the_buttons_words_are_those_of_the_file_language() -> None:
    text = render_plan_file(
        HOME / "heating.yaml",
        lamps=HOME / "lamps.yaml",
        laundry=HOME / "laundry.yaml",
        cameras=HOME / "cameras.yaml",
        plan=HOME / "plan.yaml",
        language="de",
    )
    (card,) = yaml.safe_load(text)["views"][0]["cards"]

    assert [state["word"] for state in card["floors"][1]["cameras"][0]["states"]] == [
        "meldet nichts",
        "beobachtet",
        "pausiert",
        "beobachtet nicht",
        "nicht erreichbar",
    ]
