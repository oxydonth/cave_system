"""``cave apply`` and ``status`` with ``cave/batteries.yaml`` (concept sections 4.4 and 4.5), all
through the table of the optional integrations. Nothing here imports Home Assistant.
"""

from __future__ import annotations

import pytest

CONTAINER = ["docker", "compose", "run"]
HEATING = (
    "version: 1\nrooms:\n  - id: office\n    name: Office\n    trvs:\n      - entity: climate.a\n"
)
BATTERIES = "version: 1\n"


@pytest.fixture
def home(ctx, run_cave, fake_ha):
    assert run_cave("init").code == 0
    fake_ha.services["cave_heating"] = ["reload"]
    fake_ha.services["cave_batteries"] = ["reload"]
    ctx.paths.heating.write_text(HEATING)
    ctx.paths.edited("batteries").write_text(BATTERIES)
    return ctx.paths


def one_offs(fake_runner, home, statuses, seen):
    def record(call):
        seen.append(call.args)
        if "/cave/tools/render_dashboard.py" in call.args:
            home.dashboard.write_text("# generated\n")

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
    assert "custom_components.cave_batteries.validate" in seen[1]
    assert seen[2][seen[2].index("/config/cave/.applied/batteries.yaml") - 1] == "--batteries"
    assert home.applied("batteries").read_text() == BATTERIES
    assert ("cave_batteries", "reload", {}) in fake_ha.service_calls
    assert "Applied batteries:updated" in result.out
    fake_runner.on(["git"], out="v1\n")
    fake_runner.on(["docker"])
    assert "batteries.yaml" in run_cave("status").out


def test_an_invalid_file_changes_nothing(home, run_cave, fake_runner, write_token):
    write_token()
    one_offs(fake_runner, home, [0, 1], [])

    result = run_cave("apply")

    assert result.code != 0
    assert not home.applied("batteries").exists()


def test_a_removed_file_takes_the_copy_with_it(home, run_cave, fake_runner, write_token):
    write_token()
    home.applied("batteries").parent.mkdir(parents=True, exist_ok=True)
    home.applied("batteries").write_text(BATTERIES)
    home.edited("batteries").unlink()
    one_offs(fake_runner, home, [0, 0], [])

    assert run_cave("apply").code == 0
    assert not home.applied("batteries").exists()
