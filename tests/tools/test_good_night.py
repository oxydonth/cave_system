"""The buttons "Everything off" and "Good night" without Home Assistant: the key ``good_night`` of
the lamps' file, the machines' plugs that are no lamp, what the two automations may call, and what
the dashboards are given (work package 76, concept sections 6, 18.3 and 18.4).
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

from tools import lamps
from tools.render_dashboard import automation_files, render_file, render_wall_file

REPO = Path(__file__).parents[2]
HEATING = lamps.heating_of({"version": 1, "rooms": [{"id": "kitchen", "name": "Kitchen"}]})
DESK = {"id": "desk", "name": "Desk lamp", "entity": "switch.desk_lamp"}
HALL = {"id": "hall", "name": "Hall lamp", "entity": "light.hall_lamp"}
LAUNDRY = {
    "version": 1,
    "machines": [{"id": "washer", "name": "Washer", "switch": "switch.washer"}],
}
BUTTONS = ("cave_lamps_everything_off", "cave_lamps_good_night")


def parsed(data: dict[str, Any], laundry: dict[str, str] | None = None) -> lamps.Lamps:
    return lamps.parse(data, HEATING, None, laundry)


def file(**extra: Any) -> dict[str, Any]:
    return {"version": 1, "lamps": [DESK, HALL], **extra}


def problems(data: dict[str, Any], laundry: dict[str, str] | None = None) -> list[str]:
    try:
        parsed(data, laundry)
    except lamps.LampsError as err:
        return err.errors
    return []


def buttons(data: dict[str, Any]) -> list[dict[str, Any]]:
    return lamps.button_automations(parsed(data))


# ------------------------------------------------------------------------------ the file
def test_good_night_is_optional_and_empty_means_every_default() -> None:
    assert parsed(file()).stays_on is None
    assert parsed(file(good_night={})).stays_on == frozenset()
    assert parsed(file(good_night={"stays_on": ["desk"]})).stays_on == {"desk"}


@pytest.mark.parametrize(
    ("value", "said"),
    [
        (None, 'field "good_night": must be a mapping'),
        (["desk"], 'field "good_night": must be a mapping'),
        ({"stays": []}, 'field "good_night.stays": is not a known field'),
        ({"stays_on": "desk"}, 'field "good_night.stays_on": must be a list'),
        ({"stays_on": ["desk", "attic"]}, 'field "good_night.stays_on[1]": "attic" is not a lamp'),
        ({"stays_on": [3]}, 'field "good_night.stays_on[0]": 3 is not a lamp'),
    ],
)
def test_a_wrong_good_night_is_refused_and_named_by_its_field(value: Any, said: str) -> None:
    found = problems(file(good_night=value))

    assert any(said.lower() in error.lower() for error in found), found


# ------------------------------------------------------------------------------ the laundry
def test_a_lamp_that_is_a_machines_switch_is_refused_by_its_field() -> None:
    data = {"version": 1, "lamps": [{**DESK, "entity": "switch.washer"}]}

    [error] = problems(data, dict(lamps.laundry_of(LAUNDRY)))

    assert error.startswith('Lamp "desk" (lamps[0]), field "entity": "switch.washer" is the switch')
    assert '"washer"' in error
    assert problems(data) == []  # a home without a laundry


def test_a_machine_without_a_switch_is_not_seen() -> None:
    assert lamps.laundry_of({"machines": [{"id": "washer"}]}) == {}
    assert lamps.laundry_of("not a mapping") == {}


@pytest.mark.parametrize(
    ("flags", "status"),
    [
        (["--laundry", "laundry.yaml"], 1),
        (["--no-laundry"], 0),
        ([], 0),
        (["--no-laundry", "--laundry", "laundry.yaml"], 2),
    ],
)
def test_the_validator_takes_the_laundry_or_that_there_is_none(
    tmp_path: Path, flags: list[str], status: int
) -> None:
    (tmp_path / "heating.yaml").write_text("version: 1\nrooms: []\n")
    (tmp_path / "laundry.yaml").write_text(yaml.safe_dump(LAUNDRY))
    (tmp_path / "lamps.yaml").write_text(
        yaml.safe_dump({"version": 1, "lamps": [{**DESK, "entity": "switch.washer"}]})
    )
    command = [sys.executable, "-I", str(REPO / "tools" / "lamps.py"), "lamps.yaml"]

    found = subprocess.run(
        [*command, "--heating", "heating.yaml", *flags],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )

    assert found.returncode == status, found.stderr


# ------------------------------------------------------------------------------ the automations
def test_one_automation_per_button_and_good_night_leaves_out_what_stays_on() -> None:
    off, night = buttons(file(good_night={"stays_on": ["desk"]}))

    assert (off["id"], night["id"]) == BUTTONS
    assert targets(off) == ["switch.desk_lamp", "light.hall_lamp"]
    assert targets(night) == ["light.hall_lamp"]


def test_without_good_night_or_a_lamp_to_switch_there_is_no_automation_for_it() -> None:
    assert [item["id"] for item in buttons(file())] == [BUTTONS[0]]
    assert [item["id"] for item in buttons(file(good_night={"stays_on": ["desk", "hall"]}))] == [
        BUTTONS[0]
    ]
    assert buttons({"version": 1, "lamps": [], "good_night": {}}) == []


def targets(automation: dict[str, Any]) -> list[str]:
    return [step["then"][0]["target"]["entity_id"] for step in automation["actions"][:-1]]


def actions_of(node: Any) -> list[tuple[str, str]]:
    """Every service call anywhere in an automation: its name and target."""
    if isinstance(node, dict):
        if "action" in node or "service" in node:
            return [(node.get("action", node.get("service")), node["target"]["entity_id"])]
        return [call for value in node.values() for call in actions_of(value)]
    if isinstance(node, list):
        return [call for value in node for call in actions_of(value)]
    return []


def test_the_two_automations_call_turn_off_of_a_lamp_of_the_file_and_nothing_else() -> None:
    """B10: no heating, no cooling, no garage door, nothing switched on."""
    data = file(good_night={"stays_on": ["desk"]})
    allowed = {("switch.turn_off", "switch.desk_lamp"), ("light.turn_off", "light.hall_lamp")}

    for automation in buttons(data):
        calls = actions_of(automation["actions"])
        assert calls
        assert set(calls) <= allowed, calls
        assert set(automation) == {"id", "alias", "description", "mode", "triggers", "actions"}
        assert [trigger["trigger"] for trigger in automation["triggers"]] == ["button.pressed"]
        assert automation["mode"] == "queued"


# ------------------------------------------------------------------------------ the dashboards
def write(tmp_path: Path, **files: Any) -> dict[str, Path]:
    found = {}
    for name, data in files.items():
        found[name] = tmp_path / f"{name}.yaml"
        found[name].write_text(yaml.safe_dump(data))
    return found


ROOMS = {"version": 1, "rooms": [{"id": "kitchen", "name": "Kitchen", "trvs": ["climate.k"]}]}


def wall(tmp_path: Path, data: dict[str, Any]) -> dict[str, Any]:
    paths = write(tmp_path, heating=ROOMS, lamps=data)
    text = render_wall_file(paths["heating"], lamps=paths["lamps"])
    card: dict[str, Any] = yaml.safe_load(text)["views"][0]["cards"][0]
    return card


def test_the_wall_card_gets_the_buttons_as_the_file_has_them(tmp_path: Path) -> None:
    card = wall(tmp_path, file(good_night={"stays_on": ["desk"]}))

    assert card["everything_off"] == "input_button.cave_everything_off"
    assert card["good_night"] == {
        "button": "input_button.cave_good_night",
        "windows": "sensor.cave_open_windows",
        "rooms": 1,
    }
    assert [lamp.get("stays_on", False) for lamp in card["lamps"]] == [True, False]

    card = wall(tmp_path, file())
    assert card["everything_off"] == "input_button.cave_everything_off"
    assert "good_night" not in card
    card = wall(tmp_path, {"version": 1, "lamps": [], "good_night": {}})
    assert "everything_off" not in card
    assert "good_night" not in card


def test_the_dashboard_has_good_night_only_with_the_key(tmp_path: Path) -> None:
    paths = write(tmp_path, heating=ROOMS, lamps=file())
    without = render_file(paths["heating"], lamps=paths["lamps"])
    paths = write(tmp_path, heating=ROOMS, lamps=file(good_night={}))
    with_it = render_file(paths["heating"], lamps=paths["lamps"])

    assert "input_button.cave_everything_off" in without
    assert "input_button.cave_good_night" not in without
    assert "cave_open_windows" not in without
    assert "input_button.cave_good_night" in with_it
    assert "cave_open_windows" in with_it


def test_the_generator_refuses_a_lamp_that_is_a_machines_switch(tmp_path: Path) -> None:
    paths = write(
        tmp_path,
        heating=ROOMS,
        lamps={"version": 1, "lamps": [{**DESK, "entity": "switch.washer"}]},
        laundry=LAUNDRY,
    )

    with pytest.raises(Exception, match="switch of the machine"):
        automation_files(paths["heating"], paths["lamps"], laundry=paths["laundry"])
    with pytest.raises(Exception, match="switch of the machine"):
        render_wall_file(paths["heating"], lamps=paths["lamps"], laundry=paths["laundry"])
    with pytest.raises(Exception, match="switch of the machine"):
        render_file(paths["heating"], lamps=paths["lamps"], laundry=paths["laundry"])
