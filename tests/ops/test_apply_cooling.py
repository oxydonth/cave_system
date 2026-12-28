"""``cave apply`` with ``cave/cooling.yaml`` (concept sections 4.4 and 14.5): the cooling's
configuration is validated against the heating file it is applied with, all files are stored only
when all are valid, the dashboard gets the cooling card, and ``cave_cooling`` is reloaded, also
when only the heating changed. A home without cooling applies exactly as before
(``test_apply.py``). Nothing here imports Home Assistant.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from cave_ops.health import check_health

CONTAINER = ["docker", "compose", "run"]
HEATING = (
    "version: 1\nrooms:\n  - id: office\n    name: Office\n    trvs:\n      - entity: climate.a\n"
)
COOLING = (
    "version: 1\nrooms:\n  - id: office\n    name: Office\n    unit: climate.air_conditioner\n"
    "    heating_room: office\n"
)
GARAGE = (
    "version: 1\nrelay: switch.garage\ncontact: binary_sensor.garage_input_0\n"
    "phones: device_tracker.max_phone\n"
)


@pytest.fixture
def home(ctx, run_cave, fake_ha):
    assert run_cave("init").code == 0
    fake_ha.services["cave_heating"] = ["reload"]
    fake_ha.services["cave_cooling"] = ["reload"]
    ctx.paths.heating.write_text(HEATING)
    ctx.paths.edited("cooling").write_text(COOLING)
    return ctx.paths


def one_offs(fake_runner, home, statuses, seen):
    """The one-off containers in order: what each was asked, and its exit status."""

    def record(call):
        seen.append(call.args)
        if "/cave/tools/render_dashboard.py" in call.args:
            home.dashboard.write_text("# generated\n")
        if "custom_components.cave_cooling.validate" in call.args:
            # The staged files are exactly the bytes about to be applied: the cooling's, then
            # the heating's it is checked against.
            staged = [arg for arg in call.args if arg.startswith("/config/cave/.validating-")]
            texts = [
                (home.ha_config / Path(name).relative_to("/config")).read_text() for name in staged
            ]
            seen.append(tuple(texts))

    fake_runner.on(
        CONTAINER, sequence=[(status, "", "") for status in statuses], side_effect=record
    )


def test_a_valid_cooling_is_applied_against_the_new_heating_and_cave_cooling_is_reloaded(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0, 0], seen)

    result = run_cave("apply")

    assert result.code == 0, result.err
    assert "custom_components.cave_heating.validate" in seen[0]
    validator = seen[1]
    assert "custom_components.cave_cooling.validate" in validator
    assert validator[-2] == "--heating"
    # Validated against the heating file being applied, not the old applied copy.
    assert seen[2] == (COOLING, HEATING)
    assert seen[3][-7:] == (
        "/cave/tools/render_dashboard.py",
        "/config/cave/.applied/heating.yaml",
        "/config/dashboards/heating.yaml",
        "--cooling",
        "/config/cave/.applied/cooling.yaml",
        "--automations",
        "/config/cave/.automations",
    )
    assert home.heating_applied.read_text() == HEATING
    assert home.applied("cooling").read_text() == COOLING
    assert fake_ha.service_calls == [
        ("cave_heating", "reload", {}),
        ("cave_cooling", "reload", {}),
    ]
    assert "Applied cooling: updated" in result.out
    assert "cave_cooling reloaded" in result.out
    # The staged files were removed again.
    assert not list((home.ha_config / "cave").glob(".validating-*"))


def test_an_invalid_cooling_changes_nothing_not_even_the_valid_heating(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    fake_runner.on(
        CONTAINER,
        sequence=[(0, "", ""), (1, "", 'Room "office" (rooms[0]), field "unit": bad.\n')],
    )
    applied_before = home.heating_applied.read_bytes()

    result = run_cave("apply")

    assert result.code == 1
    assert f"{home.edited('cooling')} is not valid:" in result.err
    assert 'field "unit": bad.' in result.err
    assert "Nothing was changed" in result.err
    assert home.heating_applied.read_bytes() == applied_before
    assert not home.applied("cooling").exists()
    assert not any("/cave/tools/render_dashboard.py" in call.args for call in fake_runner.calls)
    assert fake_ha.service_calls == []


def test_an_invalid_heating_stops_before_the_cooling_is_looked_at(
    home, run_cave, fake_runner, fake_ha
):
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [1], seen)

    assert run_cave("apply").code == 1
    assert len(seen) == 1
    assert not home.applied("cooling").exists()


def test_cooling_taken_out_removes_its_applied_copy_and_reloads_cave_cooling(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    home.applied("cooling").write_text(COOLING)
    home.edited("cooling").unlink()
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0], seen)

    result = run_cave("apply")

    assert result.code == 0, result.err
    assert not home.applied("cooling").exists()
    assert "--cooling" not in seen[1]
    assert fake_ha.service_calls == [
        ("cave_heating", "reload", {}),
        ("cave_cooling", "reload", {}),
    ]
    assert "removed: there is no cave/cooling.yaml any more" in result.out


def test_a_home_without_cooling_does_not_touch_cave_cooling(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    home.edited("cooling").unlink()
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0], seen)

    result = run_cave("apply")

    assert result.code == 0, result.err
    assert fake_ha.service_calls == [("cave_heating", "reload", {})]
    assert not any("custom_components.cave_cooling.validate" in args for args in seen)
    assert "--cooling" not in seen[1]
    assert "Applied cooling" not in result.out


def test_an_unchanged_cooling_is_reloaded_when_the_heating_changed(
    home, run_cave, fake_runner, fake_ha, write_token
):
    """The cooled rooms read the heating's thermostats (C1): a new heating.yaml with the same
    cooling.yaml still reloads cave_cooling."""
    write_token()
    home.applied("cooling").write_text(COOLING)
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0, 0], seen)

    result = run_cave("apply")

    assert result.code == 0, result.err
    assert "Applied cooling: unchanged" in result.out
    assert ("cave_cooling", "reload", {}) in fake_ha.service_calls


def test_with_cooling_applied_home_assistant_must_have_set_up_cave_cooling(
    ctx, fake_runner, fake_ha, write_token
):
    """Concept section 4.5: "Healthy" includes cave_cooling while cooling is configured."""
    fake_runner.on(["docker", "compose", "config", "--services"], out="homeassistant\n")
    fake_runner.on(
        ["docker", "compose", "ps"],
        out='{"Service": "homeassistant", "State": "running", "Health": "healthy"}\n',
    )
    write_token()
    assert check_health(ctx).healthy  # no cooling: cave_cooling is not asked for
    ctx.paths.applied("cooling").parent.mkdir(parents=True, exist_ok=True)
    ctx.paths.applied("cooling").write_text(COOLING)
    assert check_health(ctx).problems == (
        "Home Assistant has not set up cave_cooling: it has no config entry of it",
    )
    fake_ha.components.append("cave_cooling")
    assert check_health(ctx).healthy


def test_heating_garage_and_cooling_are_all_validated_before_any_is_stored(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    fake_ha.services["cave_garage"] = ["reload"]
    home.edited("garage").write_text(GARAGE)
    heating_before = home.heating_applied.read_bytes()
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0, 1], seen)  # heating, garage valid; cooling refused

    result = run_cave("apply")

    assert result.code == 1
    assert "custom_components.cave_heating.validate" in seen[0]
    assert "custom_components.cave_garage.validate" in seen[1]
    assert "custom_components.cave_cooling.validate" in seen[2]
    assert home.heating_applied.read_bytes() == heating_before
    assert not home.applied("garage").exists()
    assert not home.applied("cooling").exists()
    assert fake_ha.service_calls == []


def test_heating_garage_and_cooling_applied_together(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    fake_ha.services["cave_garage"] = ["reload"]
    home.edited("garage").write_text(GARAGE)
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0, 0, 0], seen)

    result = run_cave("apply")

    assert result.code == 0, result.err
    generator = next(args for args in seen if "/cave/tools/render_dashboard.py" in args)
    assert generator[-6:] == (
        "--garage",
        "/config/cave/.applied/garage.yaml",
        "--cooling",
        "/config/cave/.applied/cooling.yaml",
        "--automations",
        "/config/cave/.automations",
    )
    assert fake_ha.service_calls == [
        ("cave_heating", "reload", {}),
        ("cave_garage", "reload", {}),
        ("cave_cooling", "reload", {}),
    ]
