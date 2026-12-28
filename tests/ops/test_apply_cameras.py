"""``cave apply`` with ``cave/cameras.yaml`` (concept sections 4.4 and 20.4): the cameras' file is
validated against the heating file and the other files it is applied with, stored only when all are
valid, and given to the generator, which writes the cameras' automations. The cameras' validator is
the real ``tools/cameras.py``, run here on the files the command staged; every other command is the
fake's. Nothing here imports Home Assistant.
"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from cave_ops.runner import Result

CONTAINER = ["docker", "compose", "run"]
GENERATOR = "/cave/tools/render_dashboard.py"
VALIDATOR = "/cave/tools/cameras.py"
REAL_VALIDATOR = Path(__file__).resolve().parents[2] / "tools" / "cameras.py"
HEAD = "0123456789abcdef0123456789abcdef01234567"
HEATING = (
    "version: 1\npresence: person.someone\nrooms:\n  - id: office\n    name: Office\n"
    "    trvs:\n      - entity: climate.a\n"
)
CAMERAS = (
    "version: 1\ncameras:\n  - id: hall\n    name: Hall\n    motion: event.hall_motion\n"
    "    detection: switch.hall_detection\n    live: camera.hall\n    room: office\n"
)
GARAGE = (
    "version: 1\nrelay: switch.garage\ncontact: binary_sensor.garage_input_0\n"
    "phones: device_tracker.phone\n"
)


@pytest.fixture
def home(ctx, run_cave, fake_ha, fake_runner, monkeypatch):
    assert run_cave("init").code == 0
    fake_ha.services["cave_heating"] = ["reload"]
    fake_ha.services["cave_garage"] = ["reload"]
    fake_ha.services["automation"] = ["reload"]
    fake_runner.on(["git", "rev-parse", "--verify", "HEAD"], out=HEAD + "\n")
    paths = ctx.paths
    paths.heating.write_text(HEATING)
    paths.edited("cameras").write_text(CAMERAS)

    def generate(call: Any) -> None:
        """Write a dashboard, and the cameras' automations when the command names their file."""
        if GENERATOR not in call.args:
            return
        paths.dashboard.write_text("# generated\n")
        target = paths.automations / "cameras.yaml"
        if "--cameras" in call.args:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(f"# from {paths.applied('cameras').read_text()!r}\n")
        elif target.exists():
            target.unlink()

    fake_runner.on(CONTAINER, side_effect=generate)
    fake = fake_runner.run

    def run(args: Sequence[str], **options: Any) -> Result:
        answer = fake(args, **options)
        if VALIDATOR not in args:
            return answer
        config = str(paths.ha_config)
        given = [
            config + arg.removeprefix("/config") if arg.startswith("/config/") else arg
            for arg in list(args)[list(args).index(VALIDATOR) + 1 :]
        ]
        done = subprocess.run(
            [sys.executable, "-I", str(REAL_VALIDATOR), *given],
            capture_output=True,
            text=True,
            check=False,
        )
        return Result(
            tuple(args),
            done.returncode,
            done.stdout.replace(config, "/config"),
            done.stderr.replace(config, "/config"),
        )

    monkeypatch.setattr(fake_runner, "run", run)
    return paths


def calls(fake_runner, program):
    return [call.args for call in fake_runner.calls if program in call.args]


def test_valid_cameras_are_stored_and_their_automations_generated(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    home.edited("garage").write_text(GARAGE)

    result = run_cave("apply")

    assert result.code == 0, result.out + result.err
    [validator] = calls(fake_runner, VALIDATOR)
    assert "--heating" in validator
    assert "--garage" in validator
    [generator] = calls(fake_runner, GENERATOR)
    assert generator[generator.index("--cameras") + 1] == "/config/cave/.applied/cameras.yaml"
    assert home.applied("cameras").read_text() == CAMERAS
    assert (home.automations / "cameras.yaml").is_file()
    assert ("automation", "reload", {}) in fake_ha.service_calls
    assert "Applied cameras: updated" in result.out


@pytest.mark.parametrize(
    ("heating", "cameras", "said"),
    [
        (
            HEATING,
            CAMERAS.replace("switch.hall_detection", "switch.garage"),
            "garage.yaml",
        ),
        (HEATING.replace("presence: person.someone\n", ""), CAMERAS, "has no presence"),
    ],
    ids=["the garage door's relay", "no presence"],
)
def test_cameras_the_validator_refuses_change_nothing(
    home, run_cave, fake_runner, fake_ha, write_token, heating, cameras, said
):
    write_token()
    home.edited("garage").write_text(GARAGE)
    home.heating.write_text(heating)
    home.edited("cameras").write_text(cameras)
    applied_before = home.heating_applied.read_bytes()

    result = run_cave("apply")

    assert result.code == 1
    assert said in result.err
    assert "Nothing was changed" in result.err
    assert home.heating_applied.read_bytes() == applied_before
    assert not home.applied("cameras").exists()
    assert not home.applied("garage").exists()
    assert calls(fake_runner, GENERATOR) == []
    assert fake_ha.service_calls == []


def test_cameras_taken_out_remove_the_copy_and_their_automations(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    assert run_cave("apply").code == 0
    assert (home.automations / "cameras.yaml").is_file()
    home.edited("cameras").unlink()
    fake_ha.service_calls.clear()

    result = run_cave("apply")

    assert result.code == 0, result.err
    assert not home.applied("cameras").exists()
    assert not (home.automations / "cameras.yaml").exists()
    assert "--cameras" not in calls(fake_runner, GENERATOR)[-1]
    assert ("automation", "reload", {}) in fake_ha.service_calls
    assert "removed: there is no cave/cameras.yaml any more" in result.out
