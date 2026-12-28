"""``cave apply`` with ``cave/garage.yaml`` (concept sections 4.4 and 13.5): the garage door's
configuration is validated, both files are stored only when both are valid, the dashboard gets
the door's card, and ``cave_garage`` is reloaded. A home without a garage door applies exactly as
before (``test_apply.py``). Nothing here imports Home Assistant.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from cave_ops.health import check_health

CONTAINER = ["docker", "compose", "run"]
HEATING = (
    "version: 1\nrooms:\n  - id: office\n    name: Office\n    trvs:\n      - entity: climate.a\n"
)
GARAGE = (
    "version: 1\nrelay: switch.garage\ncontact: binary_sensor.garage_input_0\n"
    "phones: device_tracker.max_phone\n"
)


@pytest.fixture
def home(ctx, run_cave, fake_ha):
    assert run_cave("init").code == 0
    fake_ha.services["cave_heating"] = ["reload"]
    fake_ha.services["cave_garage"] = ["reload"]
    ctx.paths.heating.write_text(HEATING)
    ctx.paths.edited("garage").write_text(GARAGE)
    return ctx.paths


def one_offs(fake_runner, home, statuses, seen):
    """The one-off containers in order: what each was asked, and its exit status."""

    def record(call):
        seen.append(call.args)
        if "/cave/tools/render_dashboard.py" in call.args:
            home.dashboard.write_text("# generated\n")
        if "custom_components.cave_garage.validate" in call.args:
            # The staged file is exactly the bytes about to be applied.
            staged = [arg for arg in call.args if arg.startswith("/config/cave/.validating-")]
            texts = [
                (home.ha_config / Path(name).relative_to("/config")).read_text() for name in staged
            ]
            seen.append(tuple(texts))

    fake_runner.on(
        CONTAINER, sequence=[(status, "", "") for status in statuses], side_effect=record
    )


def test_a_valid_garage_door_is_applied_with_the_heating_and_cave_garage_is_reloaded(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0, 0], seen)

    result = run_cave("apply")

    assert result.code == 0, result.err
    assert "custom_components.cave_heating.validate" in seen[0]
    assert "custom_components.cave_garage.validate" in seen[1]
    assert seen[2] == (GARAGE,)
    assert seen[3][-7:] == (
        "/cave/tools/render_dashboard.py",
        "/config/cave/.applied/heating.yaml",
        "/config/dashboards/heating.yaml",
        "--garage",
        "/config/cave/.applied/garage.yaml",
        "--automations",
        "/config/cave/.automations",
    )
    assert home.heating_applied.read_text() == HEATING
    assert home.applied("garage").read_text() == GARAGE
    assert fake_ha.service_calls == [("cave_heating", "reload", {}), ("cave_garage", "reload", {})]
    assert "Applied garage:  updated" in result.out
    assert "cave_garage reloaded" in result.out


def test_an_invalid_garage_door_changes_nothing_not_even_the_valid_heating(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    seen: list[tuple[str, ...]] = []
    applied_before = home.heating_applied.read_bytes()
    one_offs(fake_runner, home, [0, 1], seen)

    result = run_cave("apply")

    assert result.code == 1
    assert f"{home.edited('garage')} is not valid:" in result.err
    assert "Nothing was changed" in result.err
    assert home.heating_applied.read_bytes() == applied_before
    assert not home.applied("garage").exists()
    assert not any("/cave/tools/render_dashboard.py" in args for args in seen)
    assert fake_ha.service_calls == []


def test_an_invalid_heating_stops_before_the_garage_door_is_looked_at(
    home, run_cave, fake_runner, fake_ha
):
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [1], seen)

    assert run_cave("apply").code == 1
    assert len(seen) == 1
    assert not home.applied("garage").exists()


def test_a_garage_door_taken_out_removes_its_applied_copy_and_reloads_cave_garage(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    home.applied("garage").write_text(GARAGE)
    home.edited("garage").unlink()
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0], seen)

    result = run_cave("apply")

    assert result.code == 0, result.err
    assert not home.applied("garage").exists()
    assert "--garage" not in seen[1]
    assert fake_ha.service_calls == [("cave_heating", "reload", {}), ("cave_garage", "reload", {})]
    assert "removed: there is no cave/garage.yaml any more" in result.out


def test_a_home_without_a_garage_door_does_not_touch_cave_garage(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    home.edited("garage").unlink()
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0], seen)

    result = run_cave("apply")

    assert result.code == 0, result.err
    assert fake_ha.service_calls == [("cave_heating", "reload", {})]
    assert not any("custom_components.cave_garage.validate" in args for args in seen)
    assert "Applied garage" not in result.out


def test_with_a_garage_door_applied_home_assistant_must_have_set_up_cave_garage(
    ctx, fake_runner, fake_ha, write_token
):
    """Concept section 4.5: "Healthy" includes cave_garage while a garage door is configured."""
    fake_runner.on(["docker", "compose", "config", "--services"], out="homeassistant\n")
    fake_runner.on(
        ["docker", "compose", "ps"],
        out='{"Service": "homeassistant", "State": "running", "Health": "healthy"}\n',
    )
    write_token()
    assert check_health(ctx).healthy  # no garage door: cave_garage is not asked for
    ctx.paths.applied("garage").parent.mkdir(parents=True, exist_ok=True)
    ctx.paths.applied("garage").write_text(GARAGE)
    assert check_health(ctx).problems == (
        "Home Assistant has not set up cave_garage: it has no config entry of it",
    )
    fake_ha.components.append("cave_garage")
    assert check_health(ctx).healthy


COSTS = (
    "version: 1\nreference_date: '12-31'\nradiators:\n  - id: desk\n    room: office\n"
    "    allocator: {serial: '1', from: 2025-01-01}\n"
)


def test_an_unchanged_garage_door_is_reloaded_too_so_a_failed_reload_is_repaired(
    home, run_cave, fake_runner, fake_ha, write_token
):
    """The first apply stores the copy, but its reload fails; the second finds the copy
    unchanged and still asks cave_garage to reload, which restarts the door only when what it
    reads differs from what runs (tests/cave_garage, the reload of an unchanged file)."""
    write_token()
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0, 0, 0, 0, 0], seen)
    fake_ha.services["cave_garage"] = []  # not loaded: the reload cannot be called

    first = run_cave("apply")
    assert first.code == 1
    assert "no cave_garage.reload" in first.out

    fake_ha.services["cave_garage"] = ["reload"]
    second = run_cave("apply")

    assert second.code == 0, second.err
    assert "Applied garage:  unchanged" in second.out
    assert ("cave_garage", "reload", {}) in fake_ha.service_calls


def test_heating_costs_and_garage_are_all_validated_before_any_is_stored(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    fake_ha.services["cave_costs"] = ["reload"]
    home.edited("costs").write_text(COSTS)
    heating_before = home.heating_applied.read_bytes()
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0, 1], seen)  # heating, costs valid; garage refused

    result = run_cave("apply")

    assert result.code == 1
    assert "custom_components.cave_heating.validate" in seen[0]
    assert "custom_components.cave_costs.validate" in seen[1]
    assert "custom_components.cave_garage.validate" in seen[2]
    # Nothing was stored: not the valid heating, not the valid costs.
    assert home.heating_applied.read_bytes() == heating_before
    assert not home.applied("costs").exists()
    assert not home.applied("garage").exists()
    assert fake_ha.service_calls == []


def test_heating_costs_and_garage_applied_together(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    fake_ha.services["cave_costs"] = ["reload"]
    home.edited("costs").write_text(COSTS)
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0, 0, 0], seen)

    result = run_cave("apply")

    assert result.code == 0, result.err
    generator = next(args for args in seen if "/cave/tools/render_dashboard.py" in args)
    assert generator[-6:] == (
        "--costs",
        "/config/cave/.applied/costs.yaml",
        "--garage",
        "/config/cave/.applied/garage.yaml",
        "--automations",
        "/config/cave/.automations",
    )
    assert home.applied("costs").read_text() == COSTS
    assert home.applied("garage").read_text() == GARAGE
    assert fake_ha.service_calls == [
        ("cave_heating", "reload", {}),
        ("cave_costs", "reload", {}),
        ("cave_garage", "reload", {}),
    ]
