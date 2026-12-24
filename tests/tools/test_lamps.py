"""The lamps' file and its validator (``tools/lamps.py``), rule B3's automations, and how the
generator writes them (concept sections 18.3 and 18.4).

The golden home ``golden/lamps`` holds the input (``heating.yaml``, ``lamps.yaml``) and the
expected output: the dashboard (``dashboard.yaml``, checked with the other golden homes in
``test_render_dashboard.py``) and the automations (``automations.yaml``, here). After changing
the generator on purpose, rewrite them and review the diff in Git::

    UPDATE_GOLDEN=1 uv run pytest tests/tools/test_lamps.py tests/tools/test_render_dashboard.py

Whether Home Assistant accepts the automations and what they do there is shown in
``tests/devices/test_lamp_rules.py``. These tests do not use Home Assistant.
"""

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.tools.parts import room_pages, start_cards
from tools import lamps
from tools.render_dashboard import automation_files, main, render_file, write_automations

GOLDEN = Path(__file__).parent / "golden"
HOME = GOLDEN / "lamps"
REPO = Path(__file__).parents[2]
HEATING = {
    "version": 1,
    "presence": "person.someone",
    "rooms": [
        {"id": "living_room", "name": "Living room"},
        {"id": "guest_room", "name": "Guest room", "follows_away": False},
    ],
    "watched_rooms": [
        {"id": "cellar", "name": "Cellar", "temperature_sensor": "sensor.cellar_temperature"}
    ],
}
LAMP = {"id": "desk", "name": "Desk lamp", "entity": "switch.desk_lamp"}


def heating(**changes: Any) -> lamps.Heating:
    return lamps.heating_of({**HEATING, **changes})


def problems(data: Any, home: lamps.Heating | None = None) -> list[str]:
    """The validator's messages for ``data``; none for a valid file."""
    try:
        lamps.parse(data, home or heating())
    except lamps.LampsError as err:
        return err.errors
    return []


def one(**fields: Any) -> dict[str, Any]:
    return {"version": 1, "lamps": [{**LAMP, **fields}]}


def written(tmp_path: Path, text: str, name: str = "lamps.yaml") -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


# ------------------------------------------------------------------------------ the validator
def test_a_valid_file_is_accepted_with_its_defaults() -> None:
    parsed = lamps.parse(one(room="living_room"), heating())

    assert parsed.lamps == (
        lamps.Lamp(
            id="desk",
            name="Desk lamp",
            entity="switch.desk_lamp",
            room="living_room",
            off_when_away=True,
        ),
    )


def test_an_empty_list_of_lamps_is_valid() -> None:
    assert problems({"version": 1, "lamps": []}) == []


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        pytest.param(
            one(entity="sensor.desk_lamp_power"),
            'Lamp "desk" (lamps[0]), field "entity": must be the plug\'s switch or its light '
            '(domain switch or light), but is "sensor.desk_lamp_power".',
            id="entity of another domain",
        ),
        pytest.param(
            one(entity="Desk lamp"),
            'Lamp "desk" (lamps[0]), field "entity": must be an entity ID such as '
            'switch.living_room_lamp, but is "Desk lamp".',
            id="entity that is no entity ID",
        ),
        pytest.param(
            one(entity="switch.desk_lamp\n"),
            'Lamp "desk" (lamps[0]), field "entity": must be an entity ID such as '
            "switch.living_room_lamp, but is 'switch.desk_lamp\\n'.",
            id="entity ID with a trailing newline",
        ),
        pytest.param(
            one(id="desk\n"),
            'Lamps[0], field "id": must be a lower-case ASCII slug (letters a-z, digits and _, '
            "not starting with _), such as living_room_lamp, but is 'desk\\n'.",
            id="id with a trailing newline",
        ),
        pytest.param(
            one(entity="switch.cave_preheat"),
            'Lamp "desk" (lamps[0]), field "entity": "switch.cave_preheat" is an entity of the '
            "system itself, not a plug.",
            id="entity of the system",
        ),
        pytest.param(
            one(room="kitchen"),
            'Lamp "desk" (lamps[0]), field "room": "kitchen" is not a room of heating.yaml; its '
            'rooms are: "living_room", "guest_room".',
            id="room not in rooms",
        ),
        pytest.param(
            one(room="cellar"),
            'Lamp "desk" (lamps[0]), field "room": "cellar" is a room of watched_rooms in '
            "heating.yaml, which has no page and no follows_away: leave room out for a lamp "
            "there, and its tile is in the rooms view only.",
            id="watched room",
        ),
        pytest.param(
            one(room=["living_room"]),
            'Lamp "desk" (lamps[0]), field "room": must be the id of a room, but is '
            "['living_room'].",
            id="room that is no text",
        ),
        pytest.param(
            one(colour="warm"),
            'Lamp "desk" (lamps[0]), field "colour": is not a known field; the known fields are: '
            "dusk, entity, id, lived_in, name, off_when_away, room.",
            id="unknown key of a lamp",
        ),
        pytest.param(
            {"version": 1, "lamps": [], "lights": []},
            'Field "lights": is not a known field; the known fields are: good_night, lamps, '
            "remote, version.",
            id="unknown key of the file",
        ),
        pytest.param(
            one(id="Desk"),
            'Lamps[0], field "id": must be a lower-case ASCII slug (letters a-z, digits and _, '
            'not starting with _), such as living_room_lamp, but is "Desk".',
            id="id that is no slug",
        ),
        pytest.param(
            one(name=" "),
            'Lamp "desk" (lamps[0]), field "name": must be a non-empty text, but is " ".',
            id="empty name",
        ),
        pytest.param(
            one(off_when_away="yes please"),
            'Lamp "desk" (lamps[0]), field "off_when_away": must be true or false, but is '
            '"yes please".',
            id="off_when_away that is no boolean",
        ),
        pytest.param(
            {"version": 1},
            'Field "lamps": is required: the list of lamps (it may be empty).',
            id="no lamps",
        ),
        pytest.param(
            {"version": 1, "lamps": {"desk": LAMP}},
            "Field \"lamps\": must be a list of lamps, but is {'desk': {'id': 'desk', 'name': "
            "'Desk lamp', 'entity': 'switch.desk_lamp'}}.",
            id="lamps that are no list",
        ),
        pytest.param(
            {"version": 1, "lamps": ["switch.desk_lamp"]},
            'Lamps[0]: must be a mapping with id, name and entity, but is "switch.desk_lamp".',
            id="lamp that is no mapping",
        ),
        pytest.param(
            {"version": 2, "lamps": []},
            'Field "version": version 2 is not supported; this release reads version 1.',
            id="newer version",
        ),
        pytest.param(
            {"lamps": []},
            'Field "version": must be a whole number, but is None.',
            id="no version",
        ),
        pytest.param(None, 'The file is empty; it needs at least "version: 1" and "lamps".'),
    ],
)
def test_each_error_is_refused_and_named_by_its_field(data: Any, expected: str) -> None:
    assert problems(data) == [expected]


def test_an_id_given_twice_and_an_entity_given_twice_are_each_named() -> None:
    data = {
        "version": 1,
        "lamps": [
            LAMP,
            {**LAMP, "entity": "switch.other_lamp"},
            {**LAMP, "id": "other"},
        ],
    }

    assert problems(data) == [
        'Lamp "desk" (lamps[1]), field "id": is already used by lamps[0].',
        'Lamp "other" (lamps[2]), field "entity": "switch.desk_lamp" is already lamp "desk"\'s '
        "entity.",
    ]


def test_every_problem_of_a_file_is_listed_not_only_the_first() -> None:
    data = {"version": 1, "lamps": [{**LAMP, "entity": "sensor.x", "room": "kitchen"}]}

    assert len(problems(data)) == 2


def test_a_room_without_rooms_in_heating_yaml_names_none() -> None:
    assert problems(one(room="living_room"), lamps.heating_of({"version": 1})) == [
        'Lamp "desk" (lamps[0]), field "room": "living_room" is not a room of heating.yaml; its '
        "rooms are: none."
    ]


GARAGE = {"version": 1, "relay": "switch.garage", "contact": "binary_sensor.garage_input_0"}


@pytest.mark.parametrize(
    ("entity", "key"),
    [("switch.garage", "relay"), ("binary_sensor.garage_input_0", "contact")],
)
def test_the_garage_doors_relay_and_contact_are_no_lamp(entity: str, key: str) -> None:
    """A lamp's tile switches its entity at a tap: the garage door's relay would push the opener's
    button past every rule of concept section 13."""
    try:
        lamps.parse(one(entity=entity), heating(), lamps.garage_of(GARAGE))
    except lamps.LampsError as err:
        found = err.errors
    else:
        found = []

    assert found == [
        f'Lamp "desk" (lamps[0]), field "entity": "{entity}" is the garage door\'s {key} in '
        "garage.yaml: a lamp's tile switches its entity at a tap, which for the relay is a push "
        "on the opener's button past every rule of the garage door (concept section 13)."
    ]


def test_a_home_without_a_garage_door_takes_any_switch_as_a_lamp() -> None:
    """Without garage.yaml nothing is the garage door's: the same file is valid."""
    assert problems(one(entity="switch.garage")) == []
    assert lamps.garage_of(None) == {}


def test_the_validator_refuses_the_relay_of_the_garage_yaml_it_is_given(tmp_path: Path) -> None:
    source = written(tmp_path, yaml.safe_dump(one(entity="switch.garage")))
    garage = written(tmp_path, yaml.safe_dump(GARAGE), "garage.yaml")
    heating_file = str(HOME / "heating.yaml")

    without = run_validator(str(source), "--heating", heating_file, cwd=tmp_path)
    refused = run_validator(
        str(source), "--heating", heating_file, "--garage", str(garage), cwd=tmp_path
    )

    assert without.returncode == 0, without.stderr
    assert refused.returncode == 1
    assert "is the garage door's relay in garage.yaml" in refused.stderr


@pytest.mark.parametrize("key", ["relay", "contact"])
@pytest.mark.parametrize("value", [f"{GARAGE['relay']}\n", "garage", 5, None])
def test_a_garage_yaml_whose_entity_is_not_an_entity_id_is_a_problem(key: str, value: Any) -> None:
    """The garage door's relay and contact are matched as a whole entity ID: a value that is
    not one makes the lamps' validation fail instead of being left out."""
    with pytest.raises(lamps.LampsError) as caught:
        lamps.garage_of({**GARAGE, key: value})

    assert caught.value.errors == [
        f'Field "{key}" of garage.yaml: must be an entity ID (domain.object_id), but is '
        + (f'"{value}"' if isinstance(value, str) and value.isprintable() else repr(value))
        + "."
    ]


def test_the_validator_fails_for_a_garage_yaml_whose_relay_is_not_an_entity_id(
    tmp_path: Path,
) -> None:
    source = written(tmp_path, yaml.safe_dump(one()))
    garage = written(
        tmp_path, yaml.safe_dump({**GARAGE, "relay": "switch.garage\n"}), "garage.yaml"
    )

    result = run_validator(
        str(source), "--heating", str(HOME / "heating.yaml"), "--garage", str(garage), cwd=tmp_path
    )

    assert result.returncode == 1
    assert result.stderr.splitlines() == [
        f"{source} is not valid (1 problem):",
        f'{garage}: Field "relay" of garage.yaml: must be an entity ID (domain.object_id), but is '
        "'switch.garage\\n'.",
    ]


def test_a_key_given_twice_is_refused_as_heating_yaml_refuses_it(tmp_path: Path) -> None:
    path = written(tmp_path, "version: 1\nlamps: []\nlamps: []\n")

    with pytest.raises(lamps.LampsError, match="found the key 'lamps' twice"):
        lamps.read_file(path)


def run_validator(*args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    """The validator as the container runs it: ``python /cave/tools/lamps.py``, here with ``-I``
    so that nothing of this repository is on the path but what it puts there itself."""
    command = [sys.executable, "-I", str(REPO / "tools" / "lamps.py"), *args]
    # This interpreter running a file of this repository: nothing untrusted.
    return subprocess.run(command, capture_output=True, text=True, check=False, cwd=cwd)


def test_the_validator_says_valid_with_exit_status_0(tmp_path: Path) -> None:
    result = run_validator(
        str(HOME / "lamps.yaml"), "--heating", str(HOME / "heating.yaml"), cwd=tmp_path
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout == (
        f"{HOME / 'lamps.yaml'} is valid: version 1, 4 lamps (living_room_lamp, "
        "winter_garden_lamp, bedroom_lamp, night_light), 3 switched off when the home is "
        "away.\n"
    )


def test_the_validator_lists_every_problem_with_exit_status_1(tmp_path: Path) -> None:
    source = written(
        tmp_path, "version: 1\nlamps:\n  - {id: a, name: A, entity: sensor.a, room: kitchen}\n"
    )

    result = run_validator(str(source), "--heating", str(HOME / "heating.yaml"), cwd=tmp_path)

    assert result.returncode == 1
    lines = result.stderr.splitlines()
    assert lines[0] == f"{source} is not valid (2 problems):"
    assert lines[1].startswith('Lamp "a" (lamps[0]), field "entity": ')
    assert lines[2].startswith('Lamp "a" (lamps[0]), field "room": "kitchen" is not a room')
    assert result.stdout == ""


def test_the_validator_judges_against_the_heating_it_is_given(tmp_path: Path) -> None:
    """The heating file being applied, not the applied one: a room it adds is accepted."""
    source = written(tmp_path, yaml.safe_dump(one(room="kitchen")))
    new_heating = written(
        tmp_path, "version: 1\nrooms:\n  - {id: kitchen, name: Kitchen}\n", "heating.yaml"
    )

    assert run_validator(str(source), "--heating", str(new_heating), cwd=tmp_path).returncode == 0


def test_a_heating_file_that_is_not_there_is_said_in_the_validators_words(tmp_path: Path) -> None:
    """The update's check tells such a failure from a rejection by these words."""
    result = run_validator(
        str(HOME / "lamps.yaml"), "--heating", str(tmp_path / "gone.yaml"), cwd=tmp_path
    )

    assert result.returncode == 1
    assert f"The file {tmp_path / 'gone.yaml'} does not exist." in result.stderr.splitlines()


def test_the_validator_called_wrongly_exits_with_2(tmp_path: Path) -> None:
    assert run_validator(str(HOME / "lamps.yaml"), cwd=tmp_path).returncode == 2


def test_the_validator_does_not_import_the_integration_or_home_assistant() -> None:
    source = (REPO / "tools" / "lamps.py").read_text()
    imported = {
        line.split()[1].split(".")[0]
        for line in source.splitlines()
        if line.startswith(("import ", "from "))
    }

    assert not imported & {"custom_components", "homeassistant"}


# ------------------------------------------------------------------------ rule B3's automations
def test_the_automations_are_the_reviewed_ones() -> None:
    """The golden home: what Home Assistant gets, byte for byte."""
    [(name, actual)] = automation_files(HOME / "heating.yaml", HOME / "lamps.yaml").items()
    golden = HOME / "automations.yaml"
    if os.environ.get("UPDATE_GOLDEN"):
        golden.write_text(actual, encoding="utf-8")

    assert name == "lamps.yaml"
    assert actual == golden.read_text(encoding="utf-8")


def built(data: dict[str, Any], home: lamps.Heating | None = None) -> list[dict[str, Any]]:
    """B3's automations and those of dusk, without the buttons' (test_good_night.py)."""
    parsed = lamps.parse(data, home or heating())
    return lamps.away_automations(parsed) + lamps.dusk_automations(parsed)


def entities(automation: dict[str, Any]) -> list[str]:
    """The lamps an automation switches off, in order."""
    if "if" in str(automation["actions"]):
        return [step["then"][0]["target"]["entity_id"] for step in automation["actions"]]
    return [
        option["sequence"][0]["target"]["entity_id"]
        for option in automation["actions"][0]["choose"]
    ]


def test_each_automation_has_a_stable_id_and_a_named_mode() -> None:
    becomes_away, back = built(one())

    assert (becomes_away["id"], becomes_away["mode"]) == ("cave_lamps_off_when_away", "single")
    assert becomes_away["max_exceeded"] == "silent"
    assert (back["id"], back["mode"]) == ("cave_lamps_off_when_back_while_away", "queued")
    assert built(one()) == [becomes_away, back]


def test_the_triggers_are_the_changes_to_away_and_only_those() -> None:
    becomes_away, _ = built(one(), heating(holiday={}))

    assert becomes_away["triggers"] == [
        {
            "trigger": "state",
            "id": "presence",
            "entity_id": "binary_sensor.cave_home_occupied",
            "from": "on",
            "to": "off",
        },
        {
            "trigger": "state",
            "id": "home_mode",
            "entity_id": "select.cave_home_mode",
            "from": ["auto", "off"],
            "to": "away",
        },
        {
            "trigger": "state",
            "id": "holiday",
            "entity_id": "sensor.cave_holiday",
            "from": ["off", "planned", "warmup"],
            "to": "holiday",
        },
    ]


def test_a_home_without_holiday_has_no_holiday_trigger_nor_condition() -> None:
    becomes_away, back = built(one())

    assert [trigger["id"] for trigger in becomes_away["triggers"]] == ["presence", "home_mode"]
    assert "sensor.cave_holiday" not in str(back)


def test_a_home_without_presence_acts_on_the_home_mode_and_the_holiday_only() -> None:
    home = lamps.heating_of({**HEATING, "presence": None, "holiday": {}})
    becomes_away, back = built(one(), home)

    assert [trigger["id"] for trigger in becomes_away["triggers"]] == ["home_mode", "holiday"]
    assert "binary_sensor.cave_home_occupied" not in str(back)


def test_away_is_the_occupancy_off_the_mode_away_or_the_holiday_in_effect() -> None:
    """Not the warm-up, and not an occupancy sensor that is unavailable: only these states."""
    _, back = built(one(), heating(holiday={}))

    assert back["conditions"] == [
        {
            "condition": "or",
            "conditions": [
                {
                    "condition": "state",
                    "entity_id": "binary_sensor.cave_home_occupied",
                    "state": "off",
                },
                {"condition": "state", "entity_id": "select.cave_home_mode", "state": "away"},
                {"condition": "state", "entity_id": "sensor.cave_holiday", "state": "holiday"},
            ],
        }
    ]


def test_a_lamp_back_from_unavailable_and_on_is_the_trigger_of_the_second_part() -> None:
    _, back = built(one())

    assert back["triggers"] == [
        {
            "trigger": "state",
            "id": "desk",
            "entity_id": "switch.desk_lamp",
            "from": "unavailable",
            "to": "on",
        }
    ]


def test_each_lamp_is_switched_off_by_its_own_domain_only_while_it_is_on() -> None:
    data = {"version": 1, "lamps": [LAMP, {**LAMP, "id": "b", "entity": "light.b"}]}
    becomes_away, back = built(data)

    assert [step["if"] for step in becomes_away["actions"]] == [
        [{"condition": "state", "entity_id": "switch.desk_lamp", "state": "on"}],
        [{"condition": "state", "entity_id": "light.b", "state": "on"}],
    ]
    assert [step["then"][0]["action"] for step in becomes_away["actions"]] == [
        "switch.turn_off",
        "light.turn_off",
    ]
    assert all(step["then"][0]["continue_on_error"] for step in becomes_away["actions"])
    assert [option["sequence"][0]["action"] for option in back["actions"][0]["choose"]] == [
        "switch.turn_off",
        "light.turn_off",
    ]
    assert "turn_on" not in str(becomes_away) + str(back)


def test_lamps_kept_by_the_file_or_by_their_room_are_left_out() -> None:
    data = {
        "version": 1,
        "lamps": [
            LAMP,
            {**LAMP, "id": "kept", "entity": "switch.kept", "off_when_away": False},
            {**LAMP, "id": "guest", "entity": "switch.guest", "room": "guest_room"},
            {**LAMP, "id": "living", "entity": "switch.living", "room": "living_room"},
        ],
    }

    becomes_away, back = built(data)

    assert entities(becomes_away) == ["switch.desk_lamp", "switch.living"]
    assert entities(back) == ["switch.desk_lamp", "switch.living"]
    assert [trigger["entity_id"] for trigger in back["triggers"]] == entities(back)


def test_no_lamp_that_b3_switches_gives_no_automation() -> None:
    assert built({"version": 1, "lamps": []}) == []
    assert built(one(off_when_away=False)) == []
    assert built(one(room="guest_room")) == []


# ------------------------------------------------------------------- writing the automations
def generate(tmp_path: Path, *extra: str, lamps_file: Path | None = HOME / "lamps.yaml") -> int:
    arguments = [str(HOME / "heating.yaml"), str(tmp_path / "dashboard.yaml"), *extra]
    if lamps_file is not None:
        arguments += ["--lamps", str(lamps_file)]
    return main(arguments)


def test_with_lamps_the_generator_writes_the_dashboard_and_the_automations(tmp_path: Path) -> None:
    directory = tmp_path / "automations"

    assert generate(tmp_path, "--automations", str(directory)) == 0

    assert sorted(path.name for path in directory.iterdir()) == ["lamps.yaml"]
    assert (directory / "lamps.yaml").read_text() == (HOME / "automations.yaml").read_text()
    assert (directory / "lamps.yaml").stat().st_mode & 0o777 == 0o644
    assert (tmp_path / "dashboard.yaml").read_text() == (HOME / "dashboard.yaml").read_text()


def test_without_lamps_no_directory_is_made_and_nothing_written(tmp_path: Path) -> None:
    """A home without lamps.yaml, as the owner's is: the include then reads no automation."""
    directory = tmp_path / "automations"

    assert generate(tmp_path, "--automations", str(directory), lamps_file=None) == 0

    assert not directory.exists()


def test_lamps_taken_out_remove_their_automations(tmp_path: Path) -> None:
    directory = tmp_path / "automations"
    assert generate(tmp_path, "--automations", str(directory)) == 0

    assert generate(tmp_path, "--automations", str(directory), lamps_file=None) == 0

    assert list(directory.iterdir()) == []


def test_a_file_without_a_lamp_b3_switches_leaves_no_file(tmp_path: Path) -> None:
    directory = tmp_path / "automations"
    assert generate(tmp_path, "--automations", str(directory)) == 0
    kept = written(tmp_path, yaml.safe_dump(one(off_when_away=False)), "kept.yaml")

    assert generate(tmp_path, "--automations", str(directory), lamps_file=kept) == 0

    [left] = yaml.safe_load((directory / "lamps.yaml").read_text())
    assert left["id"] == "cave_lamps_everything_off"


def test_only_the_generators_files_stay_in_its_directory(tmp_path: Path) -> None:
    """Every other *.yaml would be loaded by the include, and an interrupted write's temporary
    file is left over: both go. What is no *.yaml file of the directory itself stays."""
    directory = tmp_path / "automations"
    directory.mkdir()
    (directory / "old-name.yaml").write_text("- id: gone\n")
    (directory / ".lamps.yaml.abc123").write_text("half")
    (directory / "notes.txt").write_text("kept")
    (directory / "sub").mkdir()

    assert generate(tmp_path, "--automations", str(directory)) == 0

    assert sorted(path.name for path in directory.iterdir()) == ["lamps.yaml", "notes.txt", "sub"]


def test_unchanged_automations_are_not_written_again(tmp_path: Path) -> None:
    directory = tmp_path / "automations"
    assert generate(tmp_path, "--automations", str(directory)) == 0
    target = directory / "lamps.yaml"
    os.utime(target, (1_000_000_000, 1_000_000_000))
    before = target.stat()

    assert generate(tmp_path, "--automations", str(directory)) == 0

    after = target.stat()
    assert (after.st_ino, after.st_mtime_ns) == (before.st_ino, before.st_mtime_ns)


def test_a_lamps_file_the_generator_refuses_writes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    directory = tmp_path / "automations"
    assert generate(tmp_path, "--automations", str(directory)) == 0
    dashboard_before = (tmp_path / "dashboard.yaml").read_bytes()
    automations_before = (directory / "lamps.yaml").read_bytes()
    broken = written(tmp_path, yaml.safe_dump(one(entity="sensor.x")), "broken.yaml")

    assert generate(tmp_path, "--automations", str(directory), lamps_file=broken) == 1

    assert 'field "entity": must be the plug\'s switch or its light' in capsys.readouterr().err
    assert (tmp_path / "dashboard.yaml").read_bytes() == dashboard_before
    assert (directory / "lamps.yaml").read_bytes() == automations_before


def test_the_generator_refuses_a_lamp_that_is_the_garage_doors_relay(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """With --garage, as apply gives it in a home with a garage door, the relay is never a tile:
    nothing is written, neither the dashboard nor the automations."""
    relay = written(tmp_path, yaml.safe_dump(one(entity="switch.garage")), "relay.yaml")
    garage = written(tmp_path, yaml.safe_dump(GARAGE), "garage.yaml")
    directory = tmp_path / "automations"

    status = generate(
        tmp_path, "--garage", str(garage), "--automations", str(directory), lamps_file=relay
    )

    assert status == 1
    assert "is the garage door's relay in garage.yaml" in capsys.readouterr().err
    assert not (tmp_path / "dashboard.yaml").exists()
    assert not directory.exists()


def test_without_the_directory_option_no_automation_is_written(tmp_path: Path) -> None:
    """The option of a release before the lamps, or a look at the dashboard alone."""
    assert generate(tmp_path) == 0

    assert sorted(path.name for path in tmp_path.iterdir()) == [
        "dashboard.yaml",
        "extras.yaml",
        "floor_plan.yaml",
        "month.yaml",
        "neon.yaml",
        "wall.yaml",
    ]


def test_write_automations_makes_no_directory_for_nothing(tmp_path: Path) -> None:
    write_automations(tmp_path / "missing", {})

    assert not (tmp_path / "missing").exists()


def test_it_runs_as_a_script_with_its_lamps_module_beside_it(tmp_path: Path) -> None:
    """In the container it is started as `python /cave/tools/render_dashboard.py`, with
    tools/lamps.py beside it and nothing of this repository on the path."""
    directory = tmp_path / "automations"
    command = [
        sys.executable,
        "-I",
        str(REPO / "tools" / "render_dashboard.py"),
        str(HOME / "heating.yaml"),
        str(tmp_path / "dashboard.yaml"),
        "--lamps",
        str(HOME / "lamps.yaml"),
        "--automations",
        str(directory),
    ]

    # The command is this interpreter running a file of this repository: nothing untrusted.
    result = subprocess.run(command, capture_output=True, text=True, check=False, cwd=tmp_path)

    assert result.returncode == 0, result.stderr
    assert (directory / "lamps.yaml").read_text() == (HOME / "automations.yaml").read_text()


# ---------------------------------------------------------------------------- the dashboard
def lamp_tiles(cards: list[dict[str, Any]]) -> list[str]:
    return [card["entity"] for card in cards if card.get("icon") == "mdi:lamp" and "entity" in card]


def test_every_lamp_has_a_tile_on_the_start_view_after_the_rooms() -> None:
    dashboard = yaml.safe_load(render_file(HOME / "heating.yaml", lamps=HOME / "lamps.yaml"))
    overview = start_cards(dashboard)
    headings = [card.get("heading") for card in overview if card["type"] == "heading"]

    assert headings == ["Who is home", "Rooms", "Lamps"]
    assert lamp_tiles(overview) == [
        "switch.living_room_lamp",
        "light.winter_garden_lamp",
        "switch.bedroom_lamp",
        "switch.night_light",
    ]
    tile = next(card for card in overview if card.get("entity") == "switch.living_room_lamp")
    assert tile["name"] == "Living room lamp"
    assert tile["tap_action"] == {"action": "toggle"}
    assert tile["hold_action"] == {"action": "more-info"}


def test_a_lamp_is_on_the_page_of_the_room_it_names_and_on_no_other() -> None:
    dashboard = yaml.safe_load(render_file(HOME / "heating.yaml", lamps=HOME / "lamps.yaml"))
    pages = {page["path"]: page for page in room_pages(dashboard)}

    def on(path: str) -> list[str]:
        return [
            entity for section in pages[path]["sections"] for entity in lamp_tiles(section["cards"])
        ]

    assert on("room-living_room") == ["switch.living_room_lamp", "switch.night_light"]
    assert on("room-bedroom") == ["switch.bedroom_lamp"]


def test_without_lamps_the_dashboard_has_no_lamp() -> None:
    assert "mdi:lamp" not in render_file(HOME / "heating.yaml")


# ------------------------------------------------------------------- rule B9: on at dusk
DUSK_HOME = GOLDEN / "dusk"
DUSK = {"minutes_from_sunset": -30, "off_at": "22:00"}


def at_dusk(**dusk: Any) -> dict[str, Any]:
    return one(dusk=dusk)


def test_the_dusk_automations_are_the_reviewed_ones() -> None:
    """The golden home: B3's two automations, then one per lamp with dusk, byte for byte."""
    [(name, actual)] = automation_files(
        DUSK_HOME / "heating.yaml", DUSK_HOME / "lamps.yaml"
    ).items()
    golden = DUSK_HOME / "automations.yaml"
    if os.environ.get("UPDATE_GOLDEN"):
        golden.write_text(actual, encoding="utf-8")

    assert name == "lamps.yaml"
    assert actual == golden.read_text(encoding="utf-8")


def test_dusk_is_read_with_its_default() -> None:
    parsed = lamps.parse(at_dusk(off_at="22:00"), heating())

    assert parsed.lamps[0].dusk == lamps.Dusk(minutes=0, off_at="22:00")
    assert lamps.parse(one(), heating()).lamps[0].dusk is None


@pytest.mark.parametrize("minutes", [-180, 0, 180])
def test_the_offset_may_be_three_hours_before_or_after_sunset(minutes: int) -> None:
    assert problems(at_dusk(minutes_from_sunset=minutes, off_at="22:00")) == []


@pytest.mark.parametrize("off_at", ["00:00", "00:30", "11:59", "12:00", "23:59"])
def test_any_time_of_day_is_an_off_time(off_at: str) -> None:
    assert problems(at_dusk(off_at=off_at)) == []


def test_an_off_time_without_quotes_is_read_as_a_time(tmp_path: Path) -> None:
    """YAML 1.1 reads 22:00 as a number of minutes in base 60; the file's reader keeps it a text,
    as heating.yaml's does."""
    path = written(
        tmp_path,
        "version: 1\nlamps:\n  - id: desk\n    name: Desk lamp\n    entity: switch.desk_lamp\n"
        "    dusk:\n      minutes_from_sunset: -30\n      off_at: 22:00\n",
    )

    parsed = lamps.load(path, heating())

    assert parsed.lamps[0].dusk == lamps.Dusk(minutes=-30, off_at="22:00")


DUSK_FIELD = 'Lamp "desk" (lamps[0]), field "dusk'


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        pytest.param(
            one(dusk="22:00"),
            f'{DUSK_FIELD}": must be a mapping with off_at and, optionally, minutes_from_sunset, '
            'but is "22:00".',
            id="dusk that is no mapping",
        ),
        pytest.param(
            one(dusk=True),
            f'{DUSK_FIELD}": must be a mapping with off_at and, optionally, minutes_from_sunset, '
            "but is True.",
            id="dusk that is true",
        ),
        pytest.param(
            at_dusk(off_at="22:00", on_at="17:00"),
            f'{DUSK_FIELD}.on_at": is not a known field; the known fields are: '
            "minutes_from_sunset, off_at.",
            id="unknown key of dusk",
        ),
        pytest.param(
            at_dusk(minutes_from_sunset=-30),
            f'{DUSK_FIELD}.off_at": is required: the time the lamp goes off, such as "22:00" '
            "(before 12:00 is after midnight).",
            id="no off time",
        ),
        pytest.param(
            at_dusk(minutes_from_sunset=181, off_at="22:00"),
            f'{DUSK_FIELD}.minutes_from_sunset": must be from -180 to 180 (three hours before '
            "or after sunset), but is 181.",
            id="more than three hours after sunset",
        ),
        pytest.param(
            at_dusk(minutes_from_sunset=-181, off_at="22:00"),
            f'{DUSK_FIELD}.minutes_from_sunset": must be from -180 to 180 (three hours before '
            "or after sunset), but is -181.",
            id="more than three hours before sunset",
        ),
        pytest.param(
            at_dusk(minutes_from_sunset="-30", off_at="22:00"),
            f'{DUSK_FIELD}.minutes_from_sunset": must be a whole number of minutes from sunset, '
            'negative before it and positive after it, such as -30, but is "-30".',
            id="offset that is a text",
        ),
        pytest.param(
            at_dusk(minutes_from_sunset=True, off_at="22:00"),
            f'{DUSK_FIELD}.minutes_from_sunset": must be a whole number of minutes from sunset, '
            "negative before it and positive after it, such as -30, but is True.",
            id="offset that is true",
        ),
        pytest.param(
            at_dusk(minutes_from_sunset=-30.5, off_at="22:00"),
            f'{DUSK_FIELD}.minutes_from_sunset": must be a whole number of minutes from sunset, '
            "negative before it and positive after it, such as -30, but is -30.5.",
            id="offset with a fraction",
        ),
        *(
            pytest.param(
                at_dusk(off_at=value),
                f'{DUSK_FIELD}.off_at": must be a time of day as HH:MM, from "00:00" to "23:59", '
                f'such as "22:00", but is {shown}.',
                id=f"off time {name}",
            )
            for value, shown, name in [
                ("24:00", '"24:00"', "past the day"),
                ("23:60", '"23:60"', "with minute 60"),
                ("7:30", '"7:30"', "without its leading zero"),
                ("22:00:00", '"22:00:00"', "with seconds"),
                ("22:00\n", "'22:00\\n'", "with a trailing newline"),
                (1320, "1320", "that is a number"),
            ]
        ),
    ],
)
def test_each_error_of_dusk_is_refused_and_named_by_its_field(data: Any, expected: str) -> None:
    assert problems(data) == [expected]


def test_every_problem_of_dusk_is_listed() -> None:
    assert len(problems(at_dusk(minutes_from_sunset=999, off_at="late", colour="warm"))) == 3


def test_a_home_without_presence_takes_dusk_as_always_occupied() -> None:
    """There is no arrival, and no occupancy condition: the sensor is always on there."""
    home = lamps.heating_of({**HEATING, "presence": None})
    [automation] = lamps.dusk_automations(lamps.parse(at_dusk(**DUSK), home))

    assert [trigger["id"] for trigger in automation["triggers"]] == ["dusk", "off_at"]
    assert "binary_sensor.cave_home_occupied" not in str(automation)
    switch_on = automation["actions"][0]["choose"][1]
    assert switch_on["conditions"][0] == {"condition": "trigger", "id": ["dusk"]}


def dusk_of(data: dict[str, Any], home: lamps.Heating | None = None) -> dict[str, Any]:
    [automation] = lamps.dusk_automations(lamps.parse(data, home or heating()))
    return automation


def evening(automation: dict[str, Any]) -> dict[str, Any]:
    """The switch-on's condition of the evening."""
    [found] = [
        condition
        for condition in automation["actions"][0]["choose"][1]["conditions"]
        if str(condition.get("alias", "")).startswith("Between")
    ]
    return found


def test_a_lamp_with_dusk_has_its_three_edges_and_a_stable_id() -> None:
    automation = dusk_of(at_dusk(**DUSK))

    assert (automation["id"], automation["mode"]) == ("cave_lamp_dusk_desk", "queued")
    assert automation["alias"] == ("Cave: Desk lamp on at dusk while someone is home, off at 22:00")
    assert automation["triggers"] == [
        {"trigger": "sun", "id": "dusk", "event": "sunset", "offset": "-00:30:00"},
        {
            "trigger": "state",
            "id": "arrival",
            "entity_id": "binary_sensor.cave_home_occupied",
            "from": "off",
            "to": "on",
        },
        {"trigger": "time", "id": "off_at", "at": "22:00:00"},
    ]


@pytest.mark.parametrize(
    ("minutes", "offset"),
    [(-30, "-00:30:00"), (0, "00:00:00"), (90, "01:30:00"), (-180, "-03:00:00")],
)
def test_the_offset_is_given_to_home_assistant_as_a_time(minutes: int, offset: str) -> None:
    automation = dusk_of(at_dusk(minutes_from_sunset=minutes, off_at="22:00"))

    assert automation["triggers"][0]["offset"] == offset
    assert evening(automation)["conditions"][0]["after_offset"] == offset


def test_an_off_time_the_same_evening_needs_both_after_dusk_and_before_it() -> None:
    assert evening(dusk_of(at_dusk(**DUSK))) == {
        "alias": "Between 30 minutes before sunset and 22:00",
        "condition": "and",
        "conditions": [
            {"condition": "sun", "after": "sunset", "after_offset": "-00:30:00"},
            {"condition": "time", "before": "22:00:00"},
        ],
    }


@pytest.mark.parametrize("off_at", ["00:30", "11:59"])
def test_an_off_time_before_noon_is_after_midnight_and_either_part_will_do(off_at: str) -> None:
    assert evening(dusk_of(at_dusk(off_at=off_at))) == {
        "alias": f"Between sunset and {off_at} after midnight",
        "condition": "or",
        "conditions": [
            {"condition": "sun", "after": "sunset", "after_offset": "00:00:00"},
            {"condition": "time", "before": f"{off_at}:00"},
        ],
    }


def test_noon_is_the_same_evening() -> None:
    assert evening(dusk_of(at_dusk(off_at="12:00")))["condition"] == "and"


def test_an_off_time_at_midnight_ends_the_evening_there() -> None:
    """Home Assistant's time condition reads ``before: "00:00:00"`` as the whole day."""
    assert evening(dusk_of(at_dusk(off_at="00:00"))) == {
        "alias": "Between sunset and midnight",
        "condition": "sun",
        "after": "sunset",
        "after_offset": "00:00:00",
    }


def test_the_lamp_goes_on_only_while_someone_is_home_and_it_is_off() -> None:
    switch_on = dusk_of(at_dusk(**DUSK), heating(holiday={}))["actions"][0]["choose"][1]

    assert switch_on["conditions"][0] == {"condition": "trigger", "id": ["dusk", "arrival"]}
    assert [
        (c.get("entity_id"), c.get("state"))
        for c in switch_on["conditions"]
        if c["condition"] == "state"
    ] == [
        ("binary_sensor.cave_home_occupied", "on"),
        ("select.cave_home_mode", ["auto", "off"]),
        ("sensor.cave_holiday", ["off", "planned", "warmup"]),
        ("switch.desk_lamp", "off"),
    ]
    assert switch_on["sequence"][0] == {
        "action": "switch.turn_on",
        "target": {"entity_id": "switch.desk_lamp"},
    }
    assert switch_on["sequence"][1]["wait_template"] == (
        "{{ not is_state('switch.desk_lamp', 'off') }}"
    )


def test_at_the_off_time_the_lamp_goes_off_by_its_own_domain_if_it_is_on() -> None:
    switch_off = dusk_of(one(entity="light.desk", dusk=DUSK))["actions"][0]["choose"][0]

    assert switch_off == {
        "alias": "At 22:00: off if it is on",
        "conditions": [{"condition": "trigger", "id": "off_at"}],
        "sequence": [
            {
                "if": [{"condition": "state", "entity_id": "light.desk", "state": "on"}],
                "then": [{"action": "light.turn_off", "target": {"entity_id": "light.desk"}}],
            }
        ],
    }


def test_the_dusk_automations_come_after_the_others_and_change_none_of_them() -> None:
    """A file without dusk gives what it gave before; with it, only automations are added."""
    data = {
        "version": 1,
        "lamps": [
            {**LAMP, "dusk": DUSK},
            {**LAMP, "id": "other", "entity": "switch.other"},
        ],
    }
    without = {
        "version": 1,
        "lamps": [LAMP, {**LAMP, "id": "other", "entity": "switch.other"}],
    }

    found = built(data)

    assert found[:-1] == built(without)
    assert [automation["id"] for automation in found] == [
        "cave_lamps_off_when_away",
        "cave_lamps_off_when_back_while_away",
        "cave_lamp_dusk_desk",
    ]


def test_a_lamp_with_dusk_alone_gives_its_automation_file(tmp_path: Path) -> None:
    """No lamp that B3 switches, no mapping: the lamp with dusk is still switched."""
    directory = tmp_path / "automations"
    kept = written(tmp_path, yaml.safe_dump(one(off_when_away=False, dusk=DUSK)), "kept.yaml")

    assert generate(tmp_path, "--automations", str(directory), lamps_file=kept) == 0

    ids = [item["id"] for item in yaml.safe_load((directory / "lamps.yaml").read_text())]
    assert ids == ["cave_lamp_dusk_desk", "cave_lamps_everything_off"]


def test_the_dashboard_does_not_change_for_dusk(tmp_path: Path) -> None:
    """The rule's moments are in the automation's name and trace, not on the tile."""
    source = yaml.safe_load((DUSK_HOME / "lamps.yaml").read_text())
    for lamp in source["lamps"]:
        lamp.pop("dusk", None)
    plain = written(tmp_path, yaml.safe_dump(source))

    assert render_file(DUSK_HOME / "heating.yaml", lamps=DUSK_HOME / "lamps.yaml") == render_file(
        DUSK_HOME / "heating.yaml", lamps=plain
    )


def test_the_validator_counts_the_lamps_at_dusk(tmp_path: Path) -> None:
    result = run_validator(
        str(DUSK_HOME / "lamps.yaml"), "--heating", str(DUSK_HOME / "heating.yaml"), cwd=tmp_path
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.endswith(
        "1 switched off when the home is away. 3 switched on at dusk while someone is home.\n"
    )
