"""The floor plan (work package 68): the validator ``tools/plan.py`` and the plan view.

The golden home ``plan`` has three invented rooms (one without a thermostat), a lamp and an
invented picture name; its ``dashboard.yaml`` is compared byte for byte by
``test_render_dashboard.py``. No real picture or position is in the repository. These tests do
not use Home Assistant.
"""

import copy
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.tools.parts import view
from tools import lamps as lamp_file
from tools import plan
from tools.render_dashboard import DashboardError, check_dashboard, main, render_file

GOLDEN = Path(__file__).parent / "golden"
HOME = GOLDEN / "plan"
REPO = Path(__file__).parents[2]


def _data() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load((HOME / "plan.yaml").read_text())
    return data


def _heating() -> lamp_file.Heating:
    return plan.load_heating(HOME / "heating.yaml")


def _errors(data: object, lamps: tuple[str, ...] | None = ("desk_lamp",)) -> list[str]:
    with pytest.raises(plan.PlanError) as raised:
        plan.parse(data, _heating(), lamps)
    return raised.value.errors


# --- The validator -------------------------------------------------------------------------------


def test_the_golden_plan_is_valid() -> None:
    found = plan.parse(_data(), _heating(), ("desk_lamp",))
    assert found.image == "/local/test/floor-plan.svg"
    assert [place.id for place in found.rooms] == ["kitchen", "study", "pantry"]
    assert found.rooms[1] == plan.Place("study", 70.5, 30.0)
    assert [place.id for place in found.lamps] == ["desk_lamp"]


def test_a_room_that_is_not_in_heating_yaml_is_refused_by_its_field() -> None:
    data = _data()
    data["rooms"][1]["id"] = "attic"
    assert _errors(data) == [
        'Room "attic" (rooms[1]), field "id": "attic" is not a room of heating.yaml; its rooms '
        'are: "kitchen", "study", "pantry".'
    ]


def test_a_lamp_that_is_not_in_lamps_yaml_is_refused_by_its_field() -> None:
    data = _data()
    data["lamps"][0]["id"] = "floor_lamp"
    assert _errors(data) == [
        'Lamp "floor_lamp" (lamps[0]), field "id": "floor_lamp" is not a lamp of lamps.yaml; its '
        'lamps are: "desk_lamp".'
    ]
    (message,) = _errors(_data(), lamps=None)
    assert message.startswith('Field "lamps": the home has no lamps.yaml')


@pytest.mark.parametrize(
    ("axis", "value"), [("x", -1), ("x", 100.5), ("y", 101), ("y", "50%"), ("x", True), ("y", None)]
)
def test_a_position_outside_0_to_100_is_refused_by_its_field(axis: str, value: object) -> None:
    data = _data()
    data["rooms"][0][axis] = value
    (message,) = _errors(data)
    assert message.startswith(f'Room "kitchen" (rooms[0]), field "{axis}": must be a number from 0')
    data = _data()
    data["lamps"][0][axis] = value
    (message,) = _errors(data)
    assert message.startswith(f'Lamp "desk_lamp" (lamps[0]), field "{axis}": must be a number')


@pytest.mark.parametrize("value", [0, 100, 0.0, 99.9])
def test_the_edges_are_positions(value: float) -> None:
    data = _data()
    data["rooms"][0]["x"] = value
    assert plan.parse(data, _heating(), ("desk_lamp",)).rooms[0].x == value


def test_a_missing_picture_name_is_refused_by_its_field() -> None:
    data = _data()
    del data["picture"]
    (message,) = _errors(data)
    assert message.startswith('Field "picture": is required')


@pytest.mark.parametrize(
    "picture",
    ["../secrets.png", "/etc/plan.png", ".hidden.png", "plan.gif", "my plan.png", 5, "a//b.png"],
)
def test_a_picture_name_outside_www_or_not_a_picture_is_refused(picture: object) -> None:
    data = {**_data(), "picture": picture}
    (message,) = _errors(data)
    assert message.startswith('Field "picture": must be the name of a picture in /config/www')


def test_every_problem_is_named_at_once_and_unknown_fields_too() -> None:
    data = _data()
    data["rooms"].append({"id": "kitchen", "x": 1, "y": 1, "z": 3})
    data["colour"] = "red"
    assert _errors(data) == [
        'Field "colour": is not a known field; the known fields are: lamps, picture, rooms, '
        "version.",
        'Room "kitchen" (rooms[3]), field "z": is not a known field; the known fields are: id, x, '
        "y.",
        'Room "kitchen" (rooms[3]), field "id": is already placed by rooms[0].',
    ]


@pytest.mark.parametrize(
    ("data", "start"),
    [
        (None, "The file is empty"),
        ([], "The file must be a mapping"),
        ({"picture": "a.png"}, 'Field "version": must be a whole number'),
        ({"version": 2, "picture": "a.png"}, 'Field "version": version 2 is not supported'),
        ({"version": 1, "picture": "a.png", "rooms": {}}, 'Field "rooms": must be a list'),
        ({"version": 1, "picture": "a.png", "rooms": ["kitchen"]}, "Rooms[0]: must be a mapping"),
    ],
)
def test_a_file_of_the_wrong_shape_is_refused(data: object, start: str) -> None:
    (message,) = _errors(data)
    assert message.startswith(start)


def _validate(tmp_path: Path, text: str, *lamps: str) -> subprocess.CompletedProcess[str]:
    path = tmp_path / "plan.yaml"
    path.write_text(text)
    command = [
        sys.executable,
        "-I",
        str(REPO / "tools" / "plan.py"),
        str(path),
        "--heating",
        str(HOME / "heating.yaml"),
        *lamps,
    ]
    # The command is this interpreter running a file of this repository: nothing untrusted.
    return subprocess.run(command, capture_output=True, text=True, check=False, cwd=tmp_path)


def test_the_command_says_valid_or_names_every_problem(tmp_path: Path) -> None:
    """Run as cave runs it, with ``python -I`` and the lamps' file beside it: 0 valid, 1 not."""
    lamps = ["--lamps", str(HOME / "lamps.yaml")]
    valid = _validate(tmp_path, (HOME / "plan.yaml").read_text(), *lamps)
    assert valid.returncode == 0, valid.stderr
    assert valid.stdout.endswith(
        "is valid: version 1, the picture /local/test/floor-plan.svg, 3 rooms and 1 lamp placed.\n"
    )
    invalid = _validate(tmp_path, "version: 1\nrooms:\n  - {id: attic, x: 1, y: 200}\n", *lamps)
    assert invalid.returncode == 1
    lines = invalid.stderr.splitlines()
    assert lines[0].endswith("is not valid (3 problems):")
    assert lines[1].startswith('Field "picture": is required')
    assert lines[2].startswith('Room "attic" (rooms[0]), field "id"')
    assert lines[3].startswith('Room "attic" (rooms[0]), field "y"')
    broken = _validate(tmp_path, "version: 1\npicture: [\n", *lamps)
    assert broken.returncode == 1
    assert "is not valid YAML" in broken.stderr


def test_the_command_called_wrongly_says_so(tmp_path: Path) -> None:
    assert plan.main([str(tmp_path / "plan.yaml")]) == plan.EXIT_USAGE
    assert plan.main(["--help"]) == plan.EXIT_VALID


# --- The plan view -------------------------------------------------------------------------------


def _dashboard(plan_file: Path | None = HOME / "plan.yaml") -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(
        render_file(HOME / "heating.yaml", lamps=HOME / "lamps.yaml", plan=plan_file)
    )
    return data


def _elements() -> list[dict[str, Any]]:
    (section,) = view(_dashboard(), "plan")["sections"]
    (card,) = section["cards"]
    assert card["type"] == "picture-elements"
    assert card["image"] == "/local/test/floor-plan.svg"
    elements: list[dict[str, Any]] = card["elements"]
    return elements


def test_each_room_and_lamp_is_where_the_file_puts_it_with_the_start_views_taps() -> None:
    elements = _elements()
    assert [(e["type"], e["entity"], e["style"]["left"], e["style"]["top"]) for e in elements] == [
        ("state-label", "climate.cave_kitchen", "25%", "30%"),
        ("state-label", "climate.cave_kitchen", "25%", "30%"),
        ("state-label", "climate.cave_study", "70.5%", "30%"),
        ("state-label", "climate.cave_study", "70.5%", "30%"),
        ("state-label", "sensor.pantry_temperature", "25%", "80%"),
        ("state-icon", "switch.desk_lamp", "85%", "60%"),
    ]
    temperature, target = elements[:2]
    assert (temperature["attribute"], target["attribute"]) == ("current_temperature", "temperature")
    assert temperature["prefix"] == "Kitchen "
    start = {
        card["entity"]: card
        for section in view(_dashboard(), "rooms")["sections"]
        for card in section["cards"]
        if "entity" in card
    }
    for element in elements:
        card = start[element["entity"]]
        assert element["title"] == card["name"]
        assert element["tap_action"] == card.get("tap_action", {"action": "more-info"})
        if "hold_action" in element:
            assert element["hold_action"] == card["hold_action"]


def test_a_home_without_the_file_has_no_plan_view_and_nothing_else_changes() -> None:
    with_plan, without = _dashboard(), _dashboard(None)
    assert [v["path"] for v in with_plan["views"] if v["path"] != "plan"] == [
        v["path"] for v in without["views"]
    ]
    assert [v for v in with_plan["views"] if v["path"] != "plan"] == without["views"]
    assert "picture-elements" not in yaml.safe_dump(without)


def test_a_plan_the_generator_cannot_use_is_refused_in_one_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "plan.yaml"
    data = _data()
    data["lamps"][0]["x"] = 120
    source.write_text(yaml.safe_dump(data))
    output = tmp_path / "dashboard.yaml"
    output.write_text("before\n")
    arguments = [str(HOME / "heating.yaml"), str(output), "--lamps", str(HOME / "lamps.yaml")]

    assert main([*arguments, "--plan", str(source)]) == 1

    error = capsys.readouterr().err
    assert error.count("\n") == 1
    assert 'field "x": must be a number from 0 to 100' in error
    assert output.read_text() == "before\n"
    with pytest.raises(DashboardError, match=r"has no lamps\.yaml"):
        render_file(HOME / "heating.yaml", plan=HOME / "plan.yaml")


def test_the_check_refuses_a_misused_picture_elements_card() -> None:
    dashboard = _dashboard()
    index = [v["path"] for v in dashboard["views"]].index("plan")
    card = dashboard["views"][index]["sections"][0]["cards"][0]
    assert check_dashboard(dashboard) == []
    broken = copy.deepcopy(dashboard)
    bad = broken["views"][index]["sections"][0]["cards"][0]
    bad["camera_image"] = "camera.door"
    bad["elements"][0]["state_color"] = True
    bad["elements"][1]["style"]["position"] = "fixed"
    bad["elements"].append({"type": "service-button", "service": "lock.unlock"})
    bad["elements"][2]["style"] = "left: 1%"
    where = f"views[{index}].sections[0].cards[0]"
    assert check_dashboard(broken) == [
        f"{where}: card option `camera_image` is not allowed",
        f"{where}.elements[0]: element option `state_color` is not allowed",
        f"{where}.elements[1].style: style option `position` is not allowed",
        f"{where}.elements[2].style: expected a mapping",
        f"{where}.elements[6]: element type `service-button` is not allowed",
    ]
    card["elements"] = "none"
    assert check_dashboard(dashboard) == [f"{where}.elements: expected a list of elements"]


def test_labels_scale_with_the_screen_and_the_target_is_smaller_than_the_temperature() -> None:
    """The labels' size follows the screen's width (a phone shows the picture 360 px wide), never a
    fixed size, the target is smaller than the name and temperature, the lamp's icon scales too."""
    elements = _elements()
    temperature, target = elements[0]["style"], elements[1]["style"]
    icon = elements[-1]["style"]

    def bounds(value: str) -> tuple[int, int]:
        match = re.fullmatch(r"clamp\((\d+)px, [\d.]+vw, (\d+)px\)", value)
        assert match, value
        return int(match[1]), int(match[2])

    for label in (e["style"] for e in elements if e["type"] == "state-label"):
        assert label["white-space"] == "nowrap"
        assert "padding" not in label
        assert bounds(label["font-size"])[1] <= 16
    low, high = bounds(temperature["font-size"])
    target_low, target_high = bounds(target["font-size"])
    assert (target_low, target_high) < (low, high)
    assert bounds(icon["--mdc-icon-size"])[1] <= 30
