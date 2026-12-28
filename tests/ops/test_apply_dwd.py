"""``cave apply``, ``status`` and "Healthy" with ``cave/dwd.yaml`` (concept sections 4.4, 4.5
and 22.5), all through the table of the optional integrations. Nothing here imports Home
Assistant.
"""

from __future__ import annotations

import stat
from pathlib import Path

import pytest

from cave_ops.health import check_health

CONTAINER = ["docker", "compose", "run"]
HEATING = (
    "version: 1\nrooms:\n  - id: office\n    name: Office\n    trvs:\n      - entity: climate.a\n"
)
WEATHER = "version: 1\nrecipients:\n  - notify.mobile_app_example\n"


@pytest.fixture
def home(ctx, run_cave, fake_ha):
    assert run_cave("init").code == 0
    fake_ha.services["cave_heating"] = ["reload"]
    fake_ha.services["cave_dwd"] = ["reload"]
    ctx.paths.heating.write_text(HEATING)
    ctx.paths.edited("dwd").write_text(WEATHER)
    return ctx.paths


def one_offs(fake_runner, home, statuses, seen):
    def record(call):
        seen.append(call.args)
        if "/cave/tools/render_dashboard.py" in call.args:
            home.dashboard.write_text("# generated\n")
        if "custom_components.cave_dwd.validate" in call.args:
            staged = [arg for arg in call.args if arg.startswith("/config/cave/.validating-")]
            seen.append(
                tuple(
                    (home.ha_config / Path(name).relative_to("/config")).read_text()
                    for name in staged
                )
            )

    fake_runner.on(
        CONTAINER, sequence=[(status, "", "") for status in statuses], side_effect=record
    )


def test_a_valid_file_is_applied_drawn_and_reloaded(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0, 0], seen)

    result = run_cave("apply")

    assert result.code == 0, result.err
    assert "custom_components.cave_dwd.validate" in seen[1]
    assert seen[2] == (WEATHER,)
    assert "/config/cave/.applied/dwd.yaml" in seen[3]
    assert seen[3][seen[3].index("/config/cave/.applied/dwd.yaml") - 1] == "--dwd"
    assert home.applied("dwd").read_text() == WEATHER
    assert ("cave_dwd", "reload", {}) in fake_ha.service_calls
    assert "Applied dwd:     updated" in result.out
    fake_runner.on(["git"], out="v1\n")
    fake_runner.on(["docker"])
    assert "dwd.yaml" in run_cave("status").out


def mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


@pytest.mark.parametrize("earlier", [0o644, 0o640, 0o660])
def test_every_copy_is_for_its_owner_only(home, run_cave, fake_runner, write_token, earlier):
    write_token()
    modes: list[int] = []

    def record(call):
        if "custom_components.cave_dwd.validate" in call.args:
            (staged,) = [arg for arg in call.args if arg.startswith("/config/cave/.validating-")]
            modes.append(mode(home.ha_config / Path(staged).relative_to("/config")))
        if "/cave/tools/render_dashboard.py" in call.args:
            home.dashboard.write_text("# generated\n")

    fake_runner.on(CONTAINER, out="", side_effect=record)
    home.edited("dwd").chmod(earlier)

    result = run_cave("apply")

    assert result.code == 0, result.err
    assert modes == [0o600]
    assert mode(home.edited("dwd")) == 0o600
    assert mode(home.applied("dwd")) == 0o600
    assert "may hold private settings: its mode is now 0600" in result.out
    # A copy an earlier release wrote is tightened although nothing changed.
    home.applied("dwd").chmod(earlier)
    result = run_cave("apply")
    assert result.code == 0, result.err
    assert "Applied dwd:     unchanged" in result.out
    assert mode(home.applied("dwd")) == 0o600
    assert home.applied("dwd").read_text() == WEATHER


def test_an_invalid_file_changes_nothing(home, run_cave, fake_runner, fake_ha, write_token):
    write_token()
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 1], seen)

    result = run_cave("apply")

    assert result.code == 1
    assert f"{home.edited('dwd')} is not valid:" in result.err
    assert not home.applied("dwd").exists()
    assert fake_ha.service_calls == []


def test_healthy_asks_for_cave_dwd_only_with_its_applied_copy(
    ctx, fake_runner, fake_ha, write_token
):
    fake_runner.on(["docker", "compose", "config", "--services"], out="homeassistant\n")
    fake_runner.on(
        ["docker", "compose", "ps"],
        out='{"Service": "homeassistant", "State": "running", "Health": "healthy"}\n',
    )
    write_token()
    assert check_health(ctx).healthy
    ctx.paths.applied("dwd").parent.mkdir(parents=True, exist_ok=True)
    ctx.paths.applied("dwd").write_text(WEATHER)
    assert check_health(ctx).problems == (
        "Home Assistant has not set up cave_dwd: it has no config entry of it",
    )
    fake_ha.components.append("cave_dwd")
    assert check_health(ctx).healthy
    # The notices about the DWD's set-up do not make the stack unhealthy.
    fake_ha.issues.add(("cave_dwd", "dwd_entry"))
    assert check_health(ctx).healthy
    fake_ha.issues.add(("cave_dwd", "applied_file_invalid"))
    assert not check_health(ctx).healthy
