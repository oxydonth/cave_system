"""The remote's key ``remote`` of the lamps' file (``tools/lamps.py``), its automations and its
words on the dashboard (concept sections 18.3, rules B4, B5 and B7, and 18.4).

The golden home ``golden/remote`` holds the input (``heating.yaml``, ``lamps.yaml``) and the
expected output: the dashboard (``dashboard.yaml``, checked with the other golden homes in
``test_render_dashboard.py``) and the automations (``automations.yaml``, here). After changing
the generator on purpose, rewrite them and review the diff in Git::

    UPDATE_GOLDEN=1 uv run pytest tests/tools/test_remote.py tests/tools/test_render_dashboard.py

What the automations do in Home Assistant, with its real BTHome integration and the simulated
remote, is shown in ``tests/devices/test_remote_rules.py``. These tests do not use Home Assistant.
"""

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.tools.parts import room_pages, rooms_view
from tools import lamps
from tools.render_dashboard import automation_files, main, render_file

GOLDEN = Path(__file__).parent / "golden"
HOME = GOLDEN / "remote"
LAMPS_HOME = GOLDEN / "lamps"
REPO = Path(__file__).parents[2]
HEATING = lamps.heating_of(
    {
        "version": 1,
        "presence": "person.someone",
        "rooms": [{"id": "living_room", "name": "Living room"}],
    }
)
BUTTON_1 = "event.sbbt_104cus_53b4_button_1"
BUTTON_2 = "event.sbbt_104cus_53b4_button_2"
DESK = {"id": "desk", "name": "Desk lamp", "entity": "switch.desk_lamp"}
SHELF = {"id": "shelf", "name": "Shelf lamp", "entity": "light.shelf_lamp", "off_when_away": False}
KINDS = (
    "press",
    "double_press",
    "triple_press",
    "long_press",
    "long_double_press",
    "long_triple_press",
    "hold_press",
)


def mapping(**fields: Any) -> dict[str, Any]:
    return {"event": BUTTON_1, "press": "press", "lamp": "desk", **fields}


def remote(*mappings: Any, lamps_: list[Any] | None = None) -> dict[str, Any]:
    return {
        "version": 1,
        "lamps": [DESK, SHELF] if lamps_ is None else lamps_,
        "remote": list(mappings),
    }


def problems(data: Any) -> list[str]:
    try:
        lamps.parse(data, HEATING)
    except lamps.LampsError as err:
        return err.errors
    return []


def parsed(data: Any) -> lamps.Lamps:
    return lamps.parse(data, HEATING)


# ------------------------------------------------------------------------------ the validator
def test_the_owners_two_mappings_are_accepted() -> None:
    found = parsed(remote(mapping(), mapping(event=BUTTON_2, lamp="shelf"))).remote

    assert [(m.event, m.press, m.lamp.id) for m in found] == [
        (BUTTON_1, "press", "desk"),
        (BUTTON_2, "press", "shelf"),
    ]


@pytest.mark.parametrize("kind", KINDS)
def test_every_kind_the_remote_sends_is_accepted(kind: str) -> None:
    assert problems(remote(mapping(press=kind))) == []


def test_a_file_without_remote_has_no_mapping_and_an_empty_list_is_valid() -> None:
    assert parsed({"version": 1, "lamps": [DESK]}).remote == ()
    assert parsed(remote()).remote == ()


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        # B4: every action other than a lamp's toggle, each named by its field.
        pytest.param(
            remote(mapping(action="cover.open_cover")),
            'Remote[0], field "action": is not a known field: a button only toggles a lamp of '
            'this file, named by "lamp" (rule B4); the known fields are: event, lamp, press.',
            id="an action",
        ),
        pytest.param(
            remote({**mapping(), "service": "select.select_option"}),
            'Remote[0], field "service": is not a known field: a button only toggles a lamp of '
            'this file, named by "lamp" (rule B4); the known fields are: event, lamp, press.',
            id="a service",
        ),
        pytest.param(
            remote({**mapping(), "entity": "switch.garage"}),
            'Remote[0], field "entity": is not a known field: a button only toggles a lamp of '
            'this file, named by "lamp" (rule B4); the known fields are: event, lamp, press.',
            id="an entity beside the lamp",
        ),
        pytest.param(
            remote(mapping(lamp={"action": "climate.set_temperature"})),
            'Remote[0], field "lamp": must be the id of a lamp of this file: a button only '
            "toggles a lamp (rule B4); but is {'action': 'climate.set_temperature'}.",
            id="an action as the lamp",
        ),
        pytest.param(
            remote(mapping(lamp="switch.desk_lamp")),
            'Remote[0], field "lamp": "switch.desk_lamp" is not a lamp of this file; its lamps '
            'are: "desk", "shelf".',
            id="an entity as the lamp",
        ),
        pytest.param(
            remote(mapping(lamp="garage")),
            'Remote[0], field "lamp": "garage" is not a lamp of this file; its lamps are: '
            '"desk", "shelf".',
            id="a lamp that is not in the file",
        ),
        pytest.param(
            remote(mapping(lamp="desk"), lamps_=[]),
            'Remote[0], field "lamp": "desk" is not a lamp of this file; its lamps are: none.',
            id="a file without lamps",
        ),
        pytest.param(
            remote({"event": BUTTON_1, "press": "press"}),
            'Remote[0], field "lamp": must be the id of a lamp of this file: a button only '
            "toggles a lamp (rule B4); but is None.",
            id="no lamp",
        ),
        # Kinds of press the remote does not send.
        pytest.param(
            remote(mapping(press="hold_release")),
            'Remote[0], field "press": "hold_release" is never sent: BTHome lists it, but the '
            "Shelly BLU RC Button 4 does not send it; use one of: press, double_press, "
            "triple_press, long_press, long_double_press, long_triple_press, hold_press.",
            id="hold_release",
        ),
        pytest.param(
            remote(mapping(press="rotate_left")),
            'Remote[0], field "press": must be a kind of press the remote sends, one of: press, '
            "double_press, triple_press, long_press, long_double_press, long_triple_press, "
            'hold_press; but is "rotate_left".',
            id="a kind of another device",
        ),
        pytest.param(
            remote(mapping(press="Press")),
            'Remote[0], field "press": must be a kind of press the remote sends, one of: press, '
            "double_press, triple_press, long_press, long_double_press, long_triple_press, "
            'hold_press; but is "Press".',
            id="a kind in other letters",
        ),
        pytest.param(
            remote({"event": BUTTON_1, "lamp": "desk"}),
            'Remote[0], field "press": must be a kind of press the remote sends, one of: press, '
            "double_press, triple_press, long_press, long_double_press, long_triple_press, "
            "hold_press; but is None.",
            id="no kind",
        ),
        # The event entity.
        pytest.param(
            remote(mapping(event="switch.sbbt_104cus_53b4_button_1")),
            'Remote[0], field "event": must be a button\'s event entity (domain event), but is '
            '"switch.sbbt_104cus_53b4_button_1".',
            id="an entity of another domain",
        ),
        pytest.param(
            remote(mapping(event="sensor.sbbt_104cus_53b4_battery")),
            'Remote[0], field "event": must be a button\'s event entity (domain event), but is '
            '"sensor.sbbt_104cus_53b4_battery".',
            id="the remote's battery",
        ),
        pytest.param(
            remote(mapping(event="Button 1")),
            'Remote[0], field "event": must be a button\'s event entity such as '
            'event.sbbt_104cus_53b4_button_1, but is "Button 1".',
            id="no entity ID",
        ),
        pytest.param(
            remote(mapping(event=f"{BUTTON_1}\n")),
            'Remote[0], field "event": must be a button\'s event entity such as '
            "event.sbbt_104cus_53b4_button_1, but is 'event.sbbt_104cus_53b4_button_1\\n'.",
            id="an entity ID with a trailing newline",
        ),
        pytest.param(
            remote({"press": "press", "lamp": "desk"}),
            'Remote[0], field "event": must be a button\'s event entity such as '
            "event.sbbt_104cus_53b4_button_1, but is None.",
            id="no event",
        ),
        # The shape.
        pytest.param(
            {"version": 1, "lamps": [DESK], "remote": {"button_1": "desk"}},
            'Field "remote": must be a list of mappings with event, press and lamp, but is '
            "{'button_1': 'desk'}.",
            id="remote that is no list",
        ),
        pytest.param(
            remote("button_1"),
            'Remote[0]: must be a mapping with event, press and lamp, but is "button_1".',
            id="mapping that is no mapping",
        ),
    ],
)
def test_each_error_of_the_remote_is_refused_and_named_by_its_field(
    data: Any, expected: str
) -> None:
    assert problems(data) == [expected]


def test_a_button_and_kind_mapped_twice_is_refused() -> None:
    data = remote(mapping(), mapping(press="long_press"), mapping(lamp="shelf"))

    assert problems(data) == [
        'Remote[2], field "press": "press" of event.sbbt_104cus_53b4_button_1 is already mapped '
        "by remote[0]: a button and kind does one thing."
    ]


def test_another_kind_of_the_same_button_and_the_same_kind_of_another_are_not_twice() -> None:
    data = remote(mapping(), mapping(press="double_press"), mapping(event=BUTTON_2))

    assert problems(data) == []


def test_a_mapping_of_a_lamp_with_problems_of_its_own_adds_none() -> None:
    """The lamp's own problem is named; the mapping that names it is not refused a second time."""
    data = remote(mapping(), lamps_=[{**DESK, "entity": "sensor.desk_power"}])

    [only] = problems(data)
    assert only.startswith('Lamp "desk" (lamps[0]), field "entity": ')


def test_every_problem_of_the_remote_is_listed_not_only_the_first() -> None:
    data = remote(mapping(event="switch.a", press="hold_release", lamp="nope", action="x"))

    assert [error.split(":", 1)[0] for error in problems(data)] == [
        'Remote[0], field "action"',
        'Remote[0], field "event"',
        'Remote[0], field "press"',
        'Remote[0], field "lamp"',
    ]


def run_validator(*args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, "-I", str(REPO / "tools" / "lamps.py"), *args]
    # This interpreter running a file of this repository: nothing untrusted.
    return subprocess.run(command, capture_output=True, text=True, check=False, cwd=cwd)


def test_the_validator_counts_the_mappings(tmp_path: Path) -> None:
    result = run_validator(
        str(HOME / "lamps.yaml"), "--heating", str(HOME / "heating.yaml"), cwd=tmp_path
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout == (
        f"{HOME / 'lamps.yaml'} is valid: version 1, 2 lamps (living_room_lamp, "
        "winter_garden_lamp), 2 switched off when the home is away. The remote: 3 buttons and "
        "kinds of press mapped.\n"
    )


def test_the_validator_refuses_a_mapping_with_exit_status_1(tmp_path: Path) -> None:
    source = tmp_path / "lamps.yaml"
    source.write_text(yaml.safe_dump(remote(mapping(action="lock.unlock"))))

    result = run_validator(str(source), "--heating", str(HOME / "heating.yaml"), cwd=tmp_path)

    assert result.returncode == 1
    assert result.stderr.splitlines()[1].startswith('Remote[0], field "action": ')


# ------------------------------------------------------------------------------ the automations
def test_the_automations_are_the_reviewed_ones() -> None:
    """The golden home: B3's two automations, then one per mapping, byte for byte."""
    [(name, actual)] = automation_files(HOME / "heating.yaml", HOME / "lamps.yaml").items()
    golden = HOME / "automations.yaml"
    if os.environ.get("UPDATE_GOLDEN"):
        golden.write_text(actual, encoding="utf-8")

    assert name == "lamps.yaml"
    assert actual == golden.read_text(encoding="utf-8")


def built(data: dict[str, Any]) -> list[dict[str, Any]]:
    return lamps.remote_automations(parsed(data))


def test_one_automation_per_mapping_after_b3s_with_a_stable_id_and_mode_queued() -> None:
    data = remote(mapping(), mapping(event=BUTTON_2, press="long_press", lamp="shelf"))
    every = lamps.automations(parsed(data))

    assert [item["id"] for item in every] == [
        "cave_lamps_off_when_away",
        "cave_lamps_off_when_back_while_away",
        "cave_remote_press_sbbt_104cus_53b4_button_1",
        "cave_remote_long_press_sbbt_104cus_53b4_button_2",
        "cave_lamps_everything_off",
    ]
    assert [item["mode"] for item in every[2:4]] == ["queued", "queued"]
    assert lamps.automations(parsed(data)) == every


def test_the_trigger_is_event_received_for_the_button_and_kind_only() -> None:
    [automation] = built(remote(mapping(press="double_press")))

    assert automation["triggers"] == [
        {
            "trigger": "event.received",
            "target": {"entity_id": BUTTON_1},
            "options": {"event_type": ["double_press"]},
        }
    ]


def test_the_action_toggles_the_lamp_by_its_own_domain_and_nothing_else() -> None:
    desk, shelf = built(remote(mapping(), mapping(event=BUTTON_2, lamp="shelf")))

    def calls(automation: dict[str, Any]) -> list[tuple[str, Any]]:
        return [
            (step["action"], step["target"]) for step in automation["actions"] if "action" in step
        ]

    assert calls(desk) == [("switch.toggle", {"entity_id": "switch.desk_lamp"})]
    assert calls(shelf) == [("light.toggle", {"entity_id": "light.shelf_lamp"})]


def test_a_lamp_whose_plug_is_unavailable_is_not_switched() -> None:
    [automation] = built(remote(mapping()))

    created, condition = automation["conditions"]
    assert created["alias"] == "Not the press that created the button's entity"
    assert created["value_template"] == (
        "{% set gap = as_timestamp(trigger.to_state.last_changed)"
        " - as_timestamp(trigger.from_state.last_changed) %}\n"
        "{{ gap | abs >= 0.1 }}\n"
    )
    assert condition["condition"] == "state"
    assert condition["entity_id"] == "switch.desk_lamp"
    assert condition["state"] == ["on", "off"]
    assert condition["alias"] == "Desk lamp: its plug is available"


def test_the_toggle_waits_for_the_plugs_report_so_a_queued_press_toggles_from_it() -> None:
    [automation] = built(remote(mapping()))
    before, _toggle, wait = automation["actions"]

    assert before == {"variables": {"before": "{{ states('switch.desk_lamp') }}"}}
    assert wait["wait_template"] == "{{ not is_state('switch.desk_lamp', before) }}"
    assert wait["timeout"] == {"seconds": 5}
    assert wait["continue_on_timeout"] is True


def test_ids_never_collide_whatever_the_entities_are_named() -> None:
    """A kind followed by ``_`` never begins another kind, so kind-first ids are unique."""
    data = remote(
        mapping(event="event.foo_double", press="press"),
        mapping(event="event.foo", press="double_press"),
        mapping(event="event.press_foo", press="long_press"),
        mapping(event="event.foo", press="long_double_press"),
    )
    ids = [item["id"] for item in built(data)]

    assert len(set(ids)) == len(ids)
    for kind in KINDS:
        for other in KINDS:
            assert kind == other or not f"{other}_".startswith(f"{kind}_")


def test_a_file_with_a_remote_and_no_lamp_b3_switches_has_only_the_remotes() -> None:
    data = remote(mapping(lamp="shelf"), lamps_=[SHELF])

    assert [item["id"] for item in lamps.automations(parsed(data))] == [
        "cave_remote_press_sbbt_104cus_53b4_button_1",
        "cave_lamps_everything_off",
    ]


def test_a_file_without_remote_has_the_automations_it_had() -> None:
    """A home of work package 64, as the owner's will be: the same bytes as before."""
    files = automation_files(LAMPS_HOME / "heating.yaml", LAMPS_HOME / "lamps.yaml")

    assert files == {"lamps.yaml": (LAMPS_HOME / "automations.yaml").read_text()}
    assert "cave_remote_" not in files["lamps.yaml"]


def test_the_generator_writes_the_remotes_automations(tmp_path: Path) -> None:
    directory = tmp_path / "automations"
    arguments = [str(HOME / "heating.yaml"), str(tmp_path / "dashboard.yaml")]

    status = main(
        [*arguments, "--lamps", str(HOME / "lamps.yaml"), "--automations", str(directory)]
    )

    assert status == 0
    assert (directory / "lamps.yaml").read_text() == (HOME / "automations.yaml").read_text()


def test_the_generator_writes_nothing_for_a_refused_mapping(tmp_path: Path) -> None:
    directory = tmp_path / "automations"
    directory.mkdir()
    (directory / "lamps.yaml").write_text("before\n")
    (tmp_path / "dashboard.yaml").write_text("before\n")
    source = tmp_path / "lamps.yaml"
    source.write_text(yaml.safe_dump(remote(mapping(press="hold_release"))))
    arguments = [str(HOME / "heating.yaml"), str(tmp_path / "dashboard.yaml")]

    status = main([*arguments, "--lamps", str(source), "--automations", str(directory)])

    assert status == 1
    assert (directory / "lamps.yaml").read_text() == "before\n"
    assert (tmp_path / "dashboard.yaml").read_text() == "before\n"


# ------------------------------------------------------------------------------ the dashboard
def remote_cards(cards: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [card for card in cards if card["type"] == "markdown" and "Remote" in card["content"]]


def test_the_mapping_is_in_words_under_the_lamps_tiles() -> None:
    dashboard = yaml.safe_load(render_file(HOME / "heating.yaml", lamps=HOME / "lamps.yaml"))
    overview = rooms_view(dashboard)["sections"][2]["cards"]
    [card] = remote_cards(overview)
    position = overview.index(card)

    assert overview[0]["heading"] == "Lamps"
    tiles = [item["entity"] for item in overview if item["type"] == "tile"]
    assert tiles[-2:] == [
        "light.winter_garden_lamp",  # the last lamp
        "input_button.cave_everything_off",
    ]
    assert position == len(overview) - 1
    assert overview[position - 1]["content"].endswith(
        "{%- if ns.lost %} Not reachable: {{\n  ns.lost | join(', ') }}.{% endif %}\n"
    )
    assert card["content"] == (
        "**Remote**\n"
        "\n"
        '- {{ "Button 1: Living room lamp" }}\n'
        '- {{ "Button 2: Winter garden lamp" }}\n'
        '- {{ "Button 2, long press: Living room lamp" }}\n'
    )


def test_a_room_page_has_no_remote_card() -> None:
    dashboard = yaml.safe_load(render_file(HOME / "heating.yaml", lamps=HOME / "lamps.yaml"))

    for page in room_pages(dashboard):
        for section in page["sections"]:
            assert remote_cards(section["cards"]) == []


@pytest.mark.parametrize(
    "data",
    [
        pytest.param({"version": 1, "lamps": [DESK]}, id="no remote"),
        pytest.param(remote(), id="an empty remote"),
    ],
)
def test_without_a_mapping_the_dashboard_has_no_remote(tmp_path: Path, data: Any) -> None:
    source = tmp_path / "lamps.yaml"
    source.write_text(yaml.safe_dump(data))

    assert "Remote" not in render_file(HOME / "heating.yaml", lamps=source)


def test_a_lamps_name_is_never_read_as_a_template_nor_as_markdown(tmp_path: Path) -> None:
    """A markdown card renders its content as a template: the name is a Jinja string literal."""
    name = 'Lamp {{ states("lock.door") }} *bold* "quoted"'
    source = tmp_path / "lamps.yaml"
    source.write_text(yaml.safe_dump(remote(mapping(), lamps_=[{**DESK, "name": name}])))
    dashboard = yaml.safe_load(render_file(HOME / "heating.yaml", lamps=source))
    [card] = remote_cards(rooms_view(dashboard)["sections"][2]["cards"])
    [line] = [line for line in card["content"].splitlines() if line.startswith("- {{")]

    literal = line.removeprefix("- {{ ").removesuffix(" }}")
    assert json.loads(literal) == 'Button 1: Lamp {{ states("lock.door") }} \\*bold\\* "quoted"'


@pytest.mark.parametrize(
    ("event", "press", "words"),
    [
        (BUTTON_1, "press", "Button 1: Desk lamp"),
        (BUTTON_2, "long_double_press", "Button 2, long double press: Desk lamp"),
        ("event.sofa_remote_top", "hold_press", "event.sofa_remote_top, hold press: Desk lamp"),
    ],
)
def test_a_button_is_named_by_its_number_or_its_entity(event: str, press: str, words: str) -> None:
    [found] = parsed(remote(mapping(event=event, press=press))).remote

    assert found.words == words
