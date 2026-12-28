"""``cave apply``, ``status`` and "Healthy" with ``cave/parcels.yaml`` (concept sections 4.4, 4.5
and 19.4), all through the table of the optional integrations. Nothing here imports Home
Assistant.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from cave_ops.health import check_health

CONTAINER = ["docker", "compose", "run"]
HEATING = (
    "version: 1\nrooms:\n  - id: office\n    name: Office\n    trvs:\n      - entity: climate.a\n"
)
PARCELS = "version: 1\nmailbox: sensor.parcel_mailbox\n"


@pytest.fixture
def home(ctx, run_cave, fake_ha):
    assert run_cave("init").code == 0
    fake_ha.services["cave_heating"] = ["reload"]
    fake_ha.services["cave_parcels"] = ["reload"]
    ctx.paths.heating.write_text(HEATING)
    ctx.paths.edited("parcels").write_text(PARCELS)
    return ctx.paths


def one_offs(fake_runner, home, statuses, seen):
    def record(call):
        seen.append(call.args)
        if "/cave/tools/render_dashboard.py" in call.args:
            home.dashboard.write_text("# generated\n")
        if "custom_components.cave_parcels.validate" in call.args:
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


def test_valid_parcels_are_applied_drawn_and_reloaded(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0, 0], seen)

    result = run_cave("apply")

    assert result.code == 0, result.err
    assert "custom_components.cave_parcels.validate" in seen[1]
    assert seen[2] == (PARCELS,)
    assert "/config/cave/.applied/parcels.yaml" in seen[3]
    assert seen[3][seen[3].index("/config/cave/.applied/parcels.yaml") - 1] == "--parcels"
    assert home.applied("parcels").read_text() == PARCELS
    assert ("cave_parcels", "reload", {}) in fake_ha.service_calls
    assert "Applied parcels: updated" in result.out
    fake_runner.on(["git"], out="v1\n")
    fake_runner.on(["docker"])
    assert "parcels.yaml" in run_cave("status").out


def test_invalid_parcels_change_nothing(home, run_cave, fake_runner, fake_ha, write_token):
    write_token()
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 1], seen)

    result = run_cave("apply")

    assert result.code == 1
    assert f"{home.edited('parcels')} is not valid:" in result.err
    assert not home.applied("parcels").exists()
    assert fake_ha.service_calls == []


def test_healthy_asks_for_cave_parcels_only_with_its_applied_copy(
    ctx, fake_runner, fake_ha, write_token
):
    fake_runner.on(["docker", "compose", "config", "--services"], out="homeassistant\n")
    fake_runner.on(
        ["docker", "compose", "ps"],
        out='{"Service": "homeassistant", "State": "running", "Health": "healthy"}\n',
    )
    write_token()
    assert check_health(ctx).healthy
    ctx.paths.applied("parcels").parent.mkdir(parents=True, exist_ok=True)
    ctx.paths.applied("parcels").write_text(PARCELS)
    assert check_health(ctx).problems == (
        "Home Assistant has not set up cave_parcels: it has no config entry of it",
    )
    fake_ha.components.append("cave_parcels")
    assert check_health(ctx).healthy
    # The notices about the IMAP entry's settings do not make the stack unhealthy.
    fake_ha.issues.add(("cave_parcels", "imap_settings"))
    assert check_health(ctx).healthy
    fake_ha.issues.add(("cave_parcels", "applied_file_invalid"))
    assert not check_health(ctx).healthy
