"""``cave apply`` with ``cave/tv.yaml`` (concept sections 4.4 and 23.3): the TV's file is validated
against the heating file, stored only when valid, and given to the generator, which writes the
TV's automations. The TV's validator is the real ``tools/tv.py``, run here on the files the command
staged; every other command is the fake's. Nothing here imports Home Assistant.
"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from cave_ops import integrations
from cave_ops.health import check_health, wait_healthy
from cave_ops.runner import Result

CONTAINER = ["docker", "compose", "run"]
GENERATOR = "/cave/tools/render_dashboard.py"
VALIDATOR = "/cave/tools/tv.py"
REAL_VALIDATOR = Path(__file__).resolve().parents[2] / "tools" / "tv.py"
HEAD = "0123456789abcdef0123456789abcdef01234567"
HEATING = (
    "version: 1\nrooms:\n  - id: office\n    name: Office\n    trvs:\n      - entity: climate.a\n"
)
TV = "version: 1\nname: Living room TV\ntv: media_player.tv\nnotify: notify.tv\n"


@pytest.fixture
def home(ctx, run_cave, fake_ha, fake_runner, monkeypatch):
    assert run_cave("init").code == 0
    fake_ha.services["cave_heating"] = ["reload"]
    fake_ha.services["automation"] = ["reload"]
    fake_runner.on(["git", "rev-parse", "--verify", "HEAD"], out=HEAD + "\n")
    paths = ctx.paths
    paths.heating.write_text(HEATING)
    paths.edited("tv").write_text(TV)

    def generate(call: Any) -> None:
        """Write a dashboard, and the TV's automations when the command names their file."""
        if GENERATOR not in call.args:
            return
        paths.dashboard.write_text("# generated\n")
        target = paths.automations / "tv.yaml"
        if "--tv" in call.args:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(f"# from {paths.applied('tv').read_text()!r}\n")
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


def test_a_valid_tv_is_stored_and_its_automations_generated(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()

    result = run_cave("apply")

    assert result.code == 0, result.out + result.err
    [validator] = calls(fake_runner, VALIDATOR)
    assert "--heating" in validator
    [generator] = calls(fake_runner, GENERATOR)
    assert generator[generator.index("--tv") + 1] == "/config/cave/.applied/tv.yaml"
    assert home.applied("tv").read_text() == TV
    assert (home.automations / "tv.yaml").is_file()
    assert ("automation", "reload", {}) in fake_ha.service_calls
    assert "Applied tv:      updated" in result.out


def test_a_tv_the_heating_names_changes_nothing(home, run_cave, fake_runner, fake_ha, write_token):
    write_token()
    home.heating.write_text(
        HEATING.replace("version: 1\n", "version: 1\npresence: media_player.tv\n")
    )
    applied_before = home.heating_applied.read_bytes()

    result = run_cave("apply")

    assert result.code == 1
    assert "heating.yaml" in result.err
    assert "Nothing was changed" in result.err
    assert home.heating_applied.read_bytes() == applied_before
    assert not home.applied("tv").exists()
    assert calls(fake_runner, GENERATOR) == []


def test_taking_the_file_out_removes_the_copy_and_the_automations(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    assert run_cave("apply").code == 0
    home.edited("tv").unlink()
    fake_runner.calls.clear()

    result = run_cave("apply")

    assert result.code == 0, result.out + result.err
    assert not home.applied("tv").exists()
    assert not (home.automations / "tv.yaml").exists()
    [generator] = calls(fake_runner, GENERATOR)
    assert "--tv" not in generator
    assert calls(fake_runner, VALIDATOR) == []


def test_a_switched_off_tv_leaves_the_stack_healthy_and_holds_no_update_up(
    home, ctx, run_cave, fake_runner, fake_ha, write_token
):
    """After a restart with the TV off, Home Assistant cannot set its integrations up and its
    entities are ``unavailable``. ``status`` says the same as with the TV on, and the health an
    update waits for is there at once."""
    write_token()
    fake_runner.on(["docker", "compose", "config", "--services"], out="homeassistant\n")
    fake_runner.on(
        ["docker", "compose", "ps"],
        out='{"Service": "homeassistant", "State": "running", "Health": "healthy"}\n',
    )
    assert run_cave("apply").code == 0
    for domain in ("androidtv_remote", "cast", "nfandroidtv"):
        fake_ha.components.append(domain)
        fake_ha.entries[domain] = ["setup_retry"]
    for entity in ("media_player.tv", "notify.tv"):
        fake_ha.states[entity] = {"state": "unavailable", "attributes": {"restored": True}}
    fake_ha.requests.clear()
    fake_runner.on(["git"], out="v1\n")

    result = run_cave("status")

    assert result.code == 0, result.out + result.err
    assert check_health(ctx).healthy
    assert wait_healthy(ctx, timeout=0).healthy
    asked = " ".join(path for _, path, _ in fake_ha.requests)
    assert "androidtv_remote" not in asked
    assert "nfandroidtv" not in asked


FILM = "cast: media_player.cast\nfilm_lamp:\n  lamp: reading\n  apps: [Netflix]\n"
LAMPS = "version: 1\nlamps:\n  - {id: reading, name: Reading lamp, entity: switch.reading}\n"


def test_a_film_lamp_is_judged_against_the_lamps_applied_with_it(
    home, ctx, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    home.edited("tv").write_text(TV + FILM)

    refused_without = run_cave("apply")

    assert refused_without.code == 1
    assert "lamps.yaml" in refused_without.err
    assert not home.applied("tv").exists()

    home.edited("lamps").write_text(LAMPS)
    result = run_cave("apply")

    assert result.code == 0, result.out + result.err
    assert home.applied("tv").read_text() == TV + FILM
    # The update's check of a new release judges the applied copies the same way.
    assert integrations.TV.validation_result(ctx)[0].ok
    home.applied("lamps").write_text(LAMPS.replace("reading,", "other,"))
    checked, messages = integrations.TV.validation_result(ctx)
    assert not checked.ok
    assert any('ield "film_lamp.lamp"' in line and "/config" not in line for line in messages)

    home.edited("lamps").write_text(LAMPS.replace("reading,", "other,"))
    result = run_cave("apply")

    assert result.code == 1
    assert "Nothing was changed" in result.err
