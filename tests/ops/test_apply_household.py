"""``cave apply`` with ``cave/household.yaml`` (concept sections 4.4 and 24.3): the file is
validated, stored only when valid, given to the generator and removed when the file is gone. The
validator is the real ``tools/household.py``, run here on the file the command staged; every other
command is the fake's. Nothing here imports Home Assistant.
"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from cave_ops import integrations
from cave_ops.runner import Result

CONTAINER = ["docker", "compose", "run"]
GENERATOR = "/cave/tools/render_dashboard.py"
VALIDATOR = "/cave/tools/household.py"
REAL_VALIDATOR = Path(__file__).resolve().parents[2] / "tools" / "household.py"
HEAD = "0123456789abcdef0123456789abcdef01234567"
HEATING = (
    "version: 1\nrooms:\n  - id: office\n    name: Office\n    trvs:\n      - entity: climate.a\n"
)
HOUSEHOLD = "version: 1\nshopping: todo.shopping_list\n"


@pytest.fixture
def home(ctx, run_cave, fake_ha, fake_runner, monkeypatch):
    assert run_cave("init").code == 0
    fake_ha.services["cave_heating"] = ["reload"]
    fake_ha.services["automation"] = ["reload"]
    fake_runner.on(["git", "rev-parse", "--verify", "HEAD"], out=HEAD + "\n")
    paths = ctx.paths
    paths.heating.write_text(HEATING)
    paths.edited("household").write_text(HOUSEHOLD)

    def generate(call: Any) -> None:
        if GENERATOR in call.args:
            paths.dashboard.write_text("# generated\n")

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


def generator_calls(fake_runner):
    return [call.args for call in fake_runner.calls if GENERATOR in call.args]


def test_a_valid_file_is_stored_and_given_to_the_generator(
    home, run_cave, fake_runner, write_token
):
    write_token()

    result = run_cave("apply")

    assert result.code == 0, result.out + result.err
    assert home.applied("household").read_text() == HOUSEHOLD
    (call,) = generator_calls(fake_runner)
    assert call[call.index("--household") + 1] == "/config/cave/.applied/household.yaml"


def test_an_invalid_file_changes_nothing(home, run_cave, write_token):
    write_token()
    home.edited("household").write_text("version: 1\nshopping: sensor.list\n")

    result = run_cave("apply")

    assert result.code == 1
    assert 'field "shopping"' in (result.out + result.err).lower()
    assert not home.applied("household").exists()
    assert home.dashboard.read_text() != "# generated\n"  # the generator never ran


def test_a_file_taken_out_takes_its_copy_with_it(home, run_cave, fake_runner, write_token):
    write_token()
    assert run_cave("apply").code == 0
    home.edited("household").unlink()

    result = run_cave("apply")

    assert result.code == 0, result.out + result.err
    assert not home.applied("household").exists()
    assert "--household" not in generator_calls(fake_runner)[-1]


def test_a_calendar_that_steers_the_home_changes_nothing(home, run_cave, write_token):
    write_token()
    home.heating.write_text(HEATING + "holiday:\n  calendar: calendar.home\n  title: Away\n")
    home.edited("household").write_text("version: 1\ncalendars: [calendar.home]\n")

    result = run_cave("apply")

    said = result.out + result.err
    assert result.code == 1
    assert "calendar.home is holiday.calendar in heating.yaml" in said
    assert "the calendars' automation" in said
    assert not home.applied("household").exists()


def test_the_check_of_the_applied_copy_reads_the_applied_heating(home, run_cave, ctx, write_token):
    write_token()
    assert run_cave("apply").code == 0
    home.applied("household").write_text("version: 1\ncalendars: [calendar.home]\n")
    home.heating_applied.write_text(HEATING + "holiday:\n  calendar: calendar.home\n  title: A\n")

    result, messages = integrations.HOUSEHOLD.validation_result(ctx)

    assert not result.ok
    assert any("holiday.calendar" in line for line in messages)
