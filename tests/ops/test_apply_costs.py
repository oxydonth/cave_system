"""``cave apply`` with ``cave/costs.yaml`` (concept sections 4.4 and 15.9): the cost
configuration is validated against the heating's file being applied, both are stored only when
both are valid, the dashboard gets the costs view, and ``cave_costs`` is reloaded. A home without
costs applies exactly as before (``test_apply.py``). Nothing here imports Home Assistant.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from cave_ops.health import check_health

CONTAINER = ["docker", "compose", "run"]
HEATING = (
    "version: 1\nrooms:\n  - id: office\n    name: Office\n    trvs:\n      - entity: climate.a\n"
)
COSTS = (
    "version: 1\nreference_date: '12-31'\nradiators:\n  - id: desk\n    room: office\n"
    "    allocator: {serial: '1', from: 2025-01-01}\n"
)


@pytest.fixture
def home(ctx, run_cave, fake_ha):
    assert run_cave("init").code == 0
    fake_ha.services["cave_heating"] = ["reload"]
    fake_ha.services["cave_costs"] = ["reload"]
    ctx.paths.heating.write_text(HEATING)
    ctx.paths.edited("costs").write_text(COSTS)
    return ctx.paths


def one_offs(fake_runner, home, statuses, seen):
    """The one-off containers in order: what each was asked, and its exit status."""

    def record(call):
        seen.append(call.args)
        if "/cave/tools/render_dashboard.py" in call.args:
            home.dashboard.write_text("# generated\n")
        if "custom_components.cave_costs.validate" in call.args:
            # The staged files are exactly the bytes about to be applied.
            staged = [arg for arg in call.args if arg.startswith("/config/cave/.validating-")]
            texts = [
                (home.ha_config / Path(name).relative_to("/config")).read_text() for name in staged
            ]
            seen.append(tuple(texts))

    fake_runner.on(
        CONTAINER, sequence=[(status, "", "") for status in statuses], side_effect=record
    )


def test_valid_costs_are_applied_with_the_heating_and_cave_costs_is_reloaded(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0, 0], seen)

    result = run_cave("apply")

    assert result.code == 0, result.err
    assert "custom_components.cave_heating.validate" in seen[0]
    assert "custom_components.cave_costs.validate" in seen[1]
    assert seen[1][-3] == "--heating"
    assert seen[1][-1] == "--no-cooling"  # there is no cave/cooling.yaml
    assert seen[2] == (COSTS, HEATING)  # the costs validated against the heating being applied
    assert seen[3][-7:] == (
        "/cave/tools/render_dashboard.py",
        "/config/cave/.applied/heating.yaml",
        "/config/dashboards/heating.yaml",
        "--costs",
        "/config/cave/.applied/costs.yaml",
        "--automations",
        "/config/cave/.automations",
    )
    assert home.heating_applied.read_text() == HEATING
    assert home.applied("costs").read_text() == COSTS
    assert fake_ha.service_calls == [("cave_heating", "reload", {}), ("cave_costs", "reload", {})]
    assert "Applied costs:   updated" in result.out


COOLING = (
    "version: 1\nrooms:\n  - id: office\n    name: Office\n    unit: climate.air_conditioner\n"
)


def test_the_costs_are_validated_against_the_cooling_being_applied(
    home, run_cave, fake_runner, fake_ha, write_token
):
    """Issue #90: a costed room must be a room of the cooling.yaml applied with the costs."""
    write_token()
    fake_ha.services["cave_cooling"] = ["reload"]
    home.edited("costs").write_text(COSTS)
    home.edited("cooling").write_text(COOLING)
    home.applied("cooling").parent.mkdir(parents=True, exist_ok=True)
    home.applied("cooling").write_text("version: 1\nrooms: []\n")  # the old one is not judged
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0, 0, 0], seen)

    result = run_cave("apply")

    assert result.code == 0, result.err
    validator = seen[1]
    assert "custom_components.cave_costs.validate" in validator
    assert validator[-2] == "--cooling"
    assert "--no-cooling" not in validator
    assert seen[2] == (COSTS, HEATING, COOLING)
    assert not list((home.ha_config / "cave").glob(".validating-*"))


def test_a_costed_room_the_cooling_does_not_cool_changes_nothing(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    home.edited("cooling").write_text(COOLING)

    def refused(call):
        """The validator's answer, which names the staged cooling file."""
        cooling = call.args[call.args.index("--cooling") + 1]
        return (
            'Cooled room 1 (cooling.rooms[0]), field "room": "bedroom" is not a cooled room of '
            f"{cooling}.\n"
        )

    fake_runner.on(CONTAINER, sequence=[(0, "", ""), (1, refused, "")])

    result = run_cave("apply")

    assert result.code == 1
    assert f"{home.edited('costs')} is not valid:" in result.err
    assert '"bedroom" is not a cooled room of cooling.yaml.' in result.err
    assert ".validating-" not in result.err
    assert "Nothing was changed" in result.err
    assert not home.applied("costs").exists()
    assert not home.applied("cooling").exists()
    assert fake_ha.service_calls == []


def test_invalid_costs_change_nothing_not_even_the_valid_heating(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    home.heating_applied.write_text("version: 1\n")
    seen: list[tuple[str, ...]] = []
    fake_runner.on(
        CONTAINER,
        sequence=[
            (0, "", ""),
            (
                1,
                "",
                'cave/costs.yaml is not valid (1 problem):\nRadiator "desk", field "room": nope.\n',
            ),
        ],
        side_effect=lambda call: seen.append(call.args),
    )

    result = run_cave("apply")

    assert result.code == 1
    assert f"{home.edited('costs')} is not valid:" in result.err
    assert 'Radiator "desk", field "room": nope.' in result.err
    assert "Nothing was changed: the applied copies, the dashboard and Home Assistant" in result.err
    assert home.heating_applied.read_text() == "version: 1\n"
    assert not home.applied("costs").exists()
    assert len(seen) == 2  # no generator
    assert fake_ha.service_calls == []


def test_removing_costs_yaml_removes_the_applied_copy_and_reloads_cave_costs(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    home.applied("costs").write_text(COSTS)
    home.edited("costs").unlink()
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0], seen)

    result = run_cave("apply")

    assert result.code == 0, result.err
    assert not home.applied("costs").exists()
    assert "--costs" not in seen[-1]
    assert fake_ha.service_calls == [("cave_heating", "reload", {}), ("cave_costs", "reload", {})]
    assert "Applied costs:   removed: there is no cave/costs.yaml any more" in result.out


def test_a_home_without_costs_runs_no_costs_validator_and_reloads_only_the_heating(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    home.edited("costs").unlink()
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0], seen)

    assert run_cave("apply").code == 0
    assert not any("custom_components.cave_costs.validate" in args for args in seen)
    assert fake_ha.service_calls == [("cave_heating", "reload", {})]
    assert not home.applied("costs").exists()


def test_with_costs_applied_home_assistant_must_have_set_up_cave_costs(
    ctx, fake_runner, fake_ha, write_token
):
    """Concept section 4.5: "Healthy" includes cave_costs while costs are configured."""
    fake_runner.on(["docker", "compose", "config", "--services"], out="homeassistant\n")
    fake_runner.on(
        ["docker", "compose", "ps"],
        out='{"Service": "homeassistant", "State": "running", "Health": "healthy"}\n',
    )
    write_token()
    assert check_health(ctx).healthy  # no costs configured: cave_costs is not asked for
    ctx.paths.applied("costs").parent.mkdir(parents=True, exist_ok=True)
    ctx.paths.applied("costs").write_text(COSTS)
    assert check_health(ctx).problems == (
        "Home Assistant has not set up cave_costs: it has no config entry of it",
    )
    fake_ha.components.append("cave_costs")
    assert check_health(ctx).healthy
