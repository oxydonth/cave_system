"""The indoor camera's file, what the generator makes of it and what it may do (concept section
20): the validator's rules, the automations' actions (C6), the dashboard (C1, C8) and a home
without the file. The automations in a running Home Assistant: tests/packages/test_cameras_ha.py.
"""

from __future__ import annotations

import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml

from tools import cameras, lamps
from tools.render_dashboard import (
    DashboardError,
    automation_files,
    main,
    render_file,
    render_wall_file,
)

ROOT = Path(__file__).resolve().parents[2]
HEATING = {
    "version": 1,
    "presence": ["device_tracker.phone"],
    "rooms": [{"id": "hall", "name": "Hall", "radiators": ["climate.hall"]}],
}
CAMERA = {
    "id": "hall_camera",
    "name": "Hall camera",
    "motion": "event.hall_camera_motion",
    "detection": "switch.hall_camera_motion_detection",
    "live": "camera.hall_camera_live_view",
    "room": "hall",
}


def source(**extra: Any) -> dict[str, Any]:
    return {"version": 1, "cameras": [dict(CAMERA)], **extra}


def camera_with(**changes: Any) -> dict[str, Any]:
    return {"version": 1, "cameras": [{**CAMERA, **changes}]}


def errors(data: object, heating: Any = None, used: Any = None) -> str:
    with pytest.raises(cameras.CamerasError) as raised:
        cameras.parse(data, lamps.heating_of(heating or HEATING), used)
    return " ".join(raised.value.errors)


def parsed(data: object) -> cameras.Cameras:
    return cameras.parse(data, lamps.heating_of(HEATING))


def test_the_defaults() -> None:
    found = parsed(source())

    assert (found.wait_for_arrival, found.quiet_for, found.recipients) == (2, 10, ())
    assert found.cameras[0].motion_type == "motion"


def test_without_presence_the_file_is_refused() -> None:
    assert "Heating.yaml has no presence" in errors(source(), {"version": 1, "rooms": []})


@pytest.mark.parametrize(
    ("data", "said"),
    [
        (source(wait_for_arrival=11), 'field "wait_for_arrival"'),
        (source(wait_for_arrival=-1), 'field "wait_for_arrival"'),
        (source(wait_for_arrival=True), 'field "wait_for_arrival"'),
        (source(wait_for_arrival=1.5), 'field "wait_for_arrival"'),
        (source(quiet_for=0), 'field "quiet_for"'),
        (source(quiet_for=121), 'field "quiet_for"'),
        (source(recipients="notify.a"), 'field "recipients"'),
        (source(recipients=["script.a"]), 'field "recipients[0]"'),
        (source(recipients=["notify.a", "notify.a"]), 'field "recipients[1]"'),
        (source(other=1), 'field "other"'),
        ({"version": 1}, 'field "cameras"'),
        ({"version": 2, "cameras": []}, "version 2 is not supported"),
        (None, "the file is empty"),
        (camera_with(id="Hall"), 'field "id"'),
        (camera_with(name=" "), 'field "name"'),
        (camera_with(motion="binary_sensor.x"), 'field "motion"'),
        (camera_with(motion=None), 'field "motion"'),
        (camera_with(detection="input_boolean.x"), 'field "detection"'),
        (camera_with(detection="switch.cave_garage_arrival_opening"), "the system itself"),
        (camera_with(live="switch.x"), 'field "live"'),
        (camera_with(motion_type="Motion detected"), 'field "motion_type"'),
        (camera_with(room="attic"), 'field "room"'),
        (camera_with(siren=True), 'field "siren"'),
        ({"version": 1, "cameras": [dict(CAMERA), dict(CAMERA)]}, 'field "id": is already used'),
        (
            {"version": 1, "cameras": [dict(CAMERA), {**CAMERA, "id": "other"}]},
            "already camera",
        ),
    ],
)
def test_each_problem_is_named_by_its_field(data: object, said: str) -> None:
    assert said.lower() in errors(data).lower()


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("heating.yaml", {**HEATING, "presence": ["event.hall_camera_motion"]}),
        ("heating.yaml", {**HEATING, "holiday": CAMERA["live"]}),
        ("garage.yaml", {"version": 1, "relay": CAMERA["detection"]}),
        ("garage.yaml", {"version": 1, "contact": CAMERA["motion"]}),
        ("lamps.yaml", {"version": 1, "lamps": [{"entity": CAMERA["detection"]}]}),
        ("laundry.yaml", {"version": 1, "machines": [{"switch": CAMERA["detection"]}]}),
    ],
)
def test_no_entity_of_a_camera_serves_the_heating_the_garage_door_or_a_lamp(
    tmp_path: Path, name: str, content: dict[str, Any]
) -> None:
    """C6 and C7: a movement decides nothing, and the detection switch is switched on whenever the
    home is empty, which must never be the garage door's relay."""
    files = {"cameras.yaml": source(), "heating.yaml": HEATING, name: content}
    for file, data in files.items():
        (tmp_path / file).write_text(yaml.safe_dump(data), encoding="utf-8")
    optional = {
        key: tmp_path / f"{key}.yaml"
        for key in ("garage", "lamps", "laundry")
        if f"{key}.yaml" in files
    }

    with pytest.raises(cameras.CamerasError) as raised:
        cameras.load(tmp_path / "cameras.yaml", tmp_path / "heating.yaml", **optional)

    assert f"is named in {name}" in " ".join(raised.value.errors)


def write(tmp_path: Path, **files: Any) -> dict[str, Path]:
    found = {}
    for name, data in {"heating": HEATING, "cameras": source(), **files}.items():
        found[name] = tmp_path / f"{name}.yaml"
        found[name].write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return found


@pytest.mark.parametrize("isolated", [[], ["-I"]])
def test_the_validator_runs_alone_as_the_container_runs_it(
    tmp_path: Path, isolated: list[str]
) -> None:
    files = write(tmp_path)
    command = [sys.executable, *isolated, str(ROOT / "tools" / "cameras.py")]
    command += [str(files["cameras"]), "--heating", str(files["heating"])]

    good = subprocess.run(command, capture_output=True, text=True, cwd=tmp_path, check=False)
    files["cameras"].write_text("version: 1\ncameras: 3\n", encoding="utf-8")
    bad = subprocess.run(command, capture_output=True, text=True, cwd=tmp_path, check=False)

    assert (good.returncode, "1 camera (hall_camera)" in good.stdout) == (0, True), good.stderr
    assert bad.returncode == 1
    assert 'Field "cameras"' in bad.stderr


# ---- C6: what the automations do -----------------------------------------------------------------


def walk(data: object) -> Iterator[dict[str, Any]]:
    if isinstance(data, dict):
        yield data
        for value in data.values():
            yield from walk(value)
    elif isinstance(data, list):
        for value in data:
            yield from walk(value)


def test_the_automations_only_switch_the_detection_and_notify(tmp_path: Path) -> None:
    second = {
        "id": "attic",
        "name": "Attic",
        "motion": "event.attic_motion",
        "detection": "switch.attic_detection",
    }
    files = write(
        tmp_path,
        cameras=source(cameras=[dict(CAMERA), second], recipients=["notify.a", "notify.b"]),
    )
    text = automation_files(files["heating"], None, cameras=files["cameras"])["cameras.yaml"]
    found = yaml.safe_load(text)
    detections = {CAMERA["detection"], second["detection"]}

    allowed = {
        "switch.turn_on",
        "switch.turn_off",
        "script.cave_notify",
        "script.cave_notify_clear",
        "input_text.set_value",
    }
    steps = [step for automation in found for step in walk(automation["actions"])]
    assert {step["action"] for step in steps if "action" in step and "uri" not in step} <= allowed
    assert not [step for step in steps if {"service", "scene", "device_id", "event"} & set(step)]
    switched = {
        step["target"]["entity_id"]
        for step in steps
        if step.get("action", "").startswith("switch.")
    }
    assert switched == detections
    assert {
        step["target"]["entity_id"]
        for step in steps
        if step.get("action", "") == "input_text.set_value"
    } == {"input_text.cave_camera_silent_told"}
    # The live picture appears nowhere, and no automation lies outside the three kinds.
    assert "camera." not in text
    assert sorted(automation["id"] for automation in found) == [
        "cave_camera_detection_attic",
        "cave_camera_detection_hall_camera",
        "cave_camera_motion_attic",
        "cave_camera_motion_hall_camera",
        "cave_camera_silent_attic",
        "cave_camera_silent_hall_camera",
    ]


TRACKER = "device_tracker.hall_camera"


def test_only_a_camera_with_network_has_the_fourth_automation(tmp_path: Path) -> None:
    attic = {
        "id": "attic",
        "name": "Attic",
        "motion": "event.attic_motion",
        "detection": "switch.attic_detection",
    }
    files = write(tmp_path, cameras=source(cameras=[{**CAMERA, "network": TRACKER}, attic]))
    text = automation_files(files["heating"], None, cameras=files["cameras"])["cameras.yaml"]
    found = {automation["id"]: automation for automation in yaml.safe_load(text)}

    assert sorted(found) == [
        "cave_camera_detection_attic",
        "cave_camera_detection_hall_camera",
        "cave_camera_motion_attic",
        "cave_camera_motion_hall_camera",
        "cave_camera_offline_hall_camera",
        "cave_camera_silent_attic",
        "cave_camera_silent_hall_camera",
    ]
    offline = found["cave_camera_offline_hall_camera"]
    steps = [step for step in walk(offline["actions"]) if "action" in step]
    assert {step["action"] for step in steps} == {
        "input_text.set_value",
        "script.cave_notify",
        "script.cave_notify_clear",
    }
    assert {
        step["target"]["entity_id"] for step in steps if step["action"].startswith("input_text")
    } == {"input_text.cave_camera_told"}


def test_without_the_key_the_automations_are_as_before(tmp_path: Path) -> None:
    files = write(tmp_path)
    text = automation_files(files["heating"], None, cameras=files["cameras"])["cameras.yaml"]

    assert "offline" not in text
    assert "device_tracker" not in text
    assert "cave_camera_told" not in text


@pytest.mark.parametrize(
    "ids",
    [
        ["unknown", "unavailable"],
        ["x" * 300],
        [f"camera_number_{number}" for number in range(15)],
    ],
    ids=["named like a state", "very long", "many"],
)
def test_any_id_that_was_valid_stays_valid_and_its_key_fits_the_helper(ids: list[str]) -> None:
    """Without ``network`` the validator knows no rule for the helper of rule C10, and the helper
    of rule C11 asks for none: it holds a short key, never the id."""
    data = {
        "version": 1,
        "cameras": [
            {"id": name, "name": "A", "motion": f"event.m{n}", "detection": f"switch.d{n}"}
            for n, name in enumerate(ids)
        ],
    }
    keys = [cameras.silent_key(camera) for camera in parsed(data).cameras]

    assert len(set(keys)) == len(keys)
    assert len(",".join(f"{key}~" for key in keys)) <= cameras.TOLD_LENGTH
    assert all(re.fullmatch(r"c[0-9a-f]{6}", key) for key in keys)


@pytest.mark.parametrize(
    ("data", "said"),
    [
        (camera_with(network="switch.x"), 'field "network"'),
        (camera_with(network="x"), 'field "network"'),
        (camera_with(network="device_tracker.cave_phone"), "the system itself"),
        (
            {
                "version": 1,
                "cameras": [
                    {**CAMERA, "network": TRACKER},
                    {
                        **CAMERA,
                        "id": "other",
                        "motion": "event.o",
                        "detection": "switch.o",
                        "live": "camera.o",
                        "network": TRACKER,
                    },
                ],
            },
            "already camera",
        ),
        (
            {
                "version": 1,
                "cameras": [
                    {
                        "id": f"camera_number_{number}",
                        "name": "A",
                        "motion": f"event.m{number}",
                        "detection": f"switch.d{number}",
                        "network": f"device_tracker.t{number}",
                    }
                    for number in range(15)
                ],
            },
            "use shorter ids",
        ),
    ],
)
def test_each_problem_of_network_is_named(data: object, said: str) -> None:
    assert said.lower() in errors(data).lower()


@pytest.mark.parametrize("camera_id", ["unknown", "unavailable"])
def test_a_camera_with_network_is_not_named_like_a_state(camera_id: str) -> None:
    """The helper that remembers what was told reads so while it holds nothing."""
    assert f'"{camera_id}" cannot be the id' in errors(camera_with(id=camera_id, network=TRACKER))
    assert parsed(camera_with(id=camera_id)).cameras[0].id == camera_id


def test_a_phone_that_tells_who_is_home_is_no_cameras_tracker(tmp_path: Path) -> None:
    files = write(tmp_path, cameras=camera_with(network="device_tracker.phone"))

    with pytest.raises(cameras.CamerasError) as raised:
        cameras.load(files["cameras"], files["heating"])

    assert 'field "network": "device_tracker.phone" is named in heating.yaml' in " ".join(
        raised.value.errors
    )


def test_the_card_and_the_wall_get_the_tracker_only_with_the_key(tmp_path: Path) -> None:
    files = write(tmp_path, cameras=camera_with(network=TRACKER))
    [card] = camera_cards(views(files)["more"])
    wall = yaml.safe_load(render_wall_file(files["heating"], cameras=files["cameras"]))

    assert TRACKER in card["content"]
    assert wall["views"][0]["cards"][0]["cameras"][0]["network"] == TRACKER
    plain = write(tmp_path)
    [before] = camera_cards(views(plain)["more"])
    assert "device_tracker" not in before["content"]
    assert "network" not in render_wall_file(plain["heating"], cameras=plain["cameras"])


def test_the_message_never_says_that_nobody_is_home() -> None:
    for sentences in cameras.TEXTS.values():
        for sentence in sentences.values():
            assert not any(
                word in sentence.lower().replace("home assistant", "")
                for word in ("home", "away", "empty", "nobody", "hause", "niemand", "abwesend")
            ), sentence


# ---- The dashboard -------------------------------------------------------------------------------


def views(files: dict[str, Path], **extra: Any) -> dict[str, Any]:
    text = render_file(files["heating"], cameras=files.get("cameras"), **extra)
    return {view["path"]: view for view in yaml.safe_load(text)["views"]}


def camera_cards(view: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        card
        for section in view["sections"]
        for card in section["cards"]
        if card.get("type") == "markdown" and "Hall camera" in card["content"]
    ]


def test_the_start_view_shows_a_camera_while_nobody_is_home_or_it_still_watches(
    tmp_path: Path,
) -> None:
    found = views(write(tmp_path))
    [card] = camera_cards(found["rooms"])

    assert card["visibility"] == [
        {
            "condition": "or",
            "conditions": [
                {
                    "condition": "state",
                    "entity": "binary_sensor.cave_home_occupied",
                    "state": "off",
                },
                {"condition": "state", "entity": CAMERA["detection"], "state": "on"},
            ],
        }
    ]
    for path in ("more", "room-hall"):
        [always] = camera_cards(found[path])
        assert "visibility" not in always


def test_a_tap_opens_the_live_view_and_nothing_else_names_the_picture(tmp_path: Path) -> None:
    files = write(tmp_path)
    found = views(files)
    wall = yaml.safe_load(render_wall_file(files["heating"], cameras=files["cameras"]))

    mentions = [
        (key, item)
        for item in walk([*found.values(), *wall["views"]])
        for key, value in item.items()
        if value == CAMERA["live"]
    ]
    assert mentions
    for key, item in mentions:
        assert (key, item.get("action")) == ("entity", "more-info") or key == "live"
    types = {item["type"] for item in walk(list(found.values())) if "type" in item}
    assert not {name for name in types if name.startswith("picture")}
    assert not [item for item in walk(list(found.values())) if "camera_image" in item]


def test_more_has_the_pause_and_says_that_it_is_no_alarm_system(tmp_path: Path) -> None:
    found = views(write(tmp_path))
    cards = [card for section in found["more"]["sections"] for card in section["cards"]]

    assert [c for c in cards if c.get("entity") == "input_boolean.cave_camera_pause"]
    assert any("Not an alarm system" in card.get("content", "") for card in cards)
    assert "cameras" in next(
        card["content"]
        for section in found["rooms"]["sections"]
        for card in section["cards"]
        if card.get("content", "").startswith("**More**")
    )


def test_without_a_live_picture_the_card_has_no_tap(tmp_path: Path) -> None:
    without = {key: value for key, value in CAMERA.items() if key != "live"}
    [card] = camera_cards(views(write(tmp_path, cameras=source(cameras=[without])))["more"])

    assert "tap_action" not in card


def test_the_wall_card_gets_the_cameras_and_not_the_occupancy(tmp_path: Path) -> None:
    files = write(tmp_path)
    wall = yaml.safe_load(render_wall_file(files["heating"], cameras=files["cameras"]))
    [card] = wall["views"][0]["cards"]

    # The wall shows a camera whether or not somebody is home.
    assert "occupied" not in card
    assert card["cameras"] == [
        {
            "name": "Hall camera",
            "detection": CAMERA["detection"],
            "motion": CAMERA["motion"],
            "live": CAMERA["live"],
        }
    ]


def test_a_home_without_the_file_has_nothing_of_it(tmp_path: Path) -> None:
    files = write(tmp_path)
    del files["cameras"]
    dashboard = render_file(files["heating"]) + render_wall_file(files["heating"])

    assert "camera" not in dashboard.lower()
    assert automation_files(files["heating"], None) == {}


def test_the_generator_writes_the_automations_and_removes_them_again(tmp_path: Path) -> None:
    files = write(tmp_path)
    directory = tmp_path / ".automations"
    arguments = [str(files["heating"]), str(tmp_path / "out" / "heating.yaml")]
    arguments += ["--automations", str(directory)]

    assert main([*arguments, "--cameras", str(files["cameras"])]) == 0
    assert [path.name for path in directory.iterdir()] == ["cameras.yaml"]
    assert main(arguments) == 0
    assert list(directory.iterdir()) == []


def test_the_generator_refuses_what_the_validator_refuses(tmp_path: Path) -> None:
    files = write(tmp_path, cameras=camera_with(detection="switch.cave_preheat"))

    with pytest.raises(DashboardError, match="the system itself"):
        render_file(files["heating"], cameras=files["cameras"])


def test_the_recorder_leaves_out_the_cameras() -> None:
    class Loader(yaml.SafeLoader):
        pass

    Loader.add_multi_constructor("!", lambda loader, suffix, node: None)
    text = (ROOT / "homeassistant" / "configuration.yaml").read_text(encoding="utf-8")
    configuration = yaml.load(text, Loader)  # noqa: S506

    assert "camera" in configuration["recorder"]["exclude"]["domains"]
