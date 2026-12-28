"""``cave apply`` with ``cave/laundry.yaml`` (concept sections 4.4 and 17.4): the laundry's
configuration is validated, every file is stored only when all are valid, the dashboard gets the
laundry's card, and ``cave_laundry`` is reloaded. A home without the file, as the owner's is,
applies exactly as before: nothing of the laundry is validated, stored, generated or reloaded.
"Healthy" asks for ``cave_laundry`` only while its applied copy exists, and ``cave status`` has a
line for the file only in a home with laundry. Nothing here imports Home Assistant.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from cave_ops.dashboard import generator_arguments
from cave_ops.health import check_health

CONTAINER = ["docker", "compose", "run"]
HEATING = (
    "version: 1\nrooms:\n  - id: office\n    name: Office\n    trvs:\n      - entity: climate.a\n"
)
LAUNDRY = (
    "version: 1\nmachines:\n  - id: washing_machine\n    name: Waschmaschine\n"
    "    power: sensor.waschmaschine_power\n    max_power: 2300\n"
)
GARAGE = (
    "version: 1\nrelay: switch.garage\ncontact: binary_sensor.garage_input_0\n"
    "phones: device_tracker.max_phone\n"
)


@pytest.fixture
def home(ctx, run_cave, fake_ha):
    assert run_cave("init").code == 0
    fake_ha.services["cave_heating"] = ["reload"]
    fake_ha.services["cave_laundry"] = ["reload"]
    ctx.paths.heating.write_text(HEATING)
    ctx.paths.edited("laundry").write_text(LAUNDRY)
    return ctx.paths


def one_offs(fake_runner, home, statuses, seen):
    """The one-off containers in order: what each was asked, and its exit status."""

    def record(call):
        seen.append(call.args)
        if "/cave/tools/render_dashboard.py" in call.args:
            home.dashboard.write_text("# generated\n")
        if "custom_components.cave_laundry.validate" in call.args:
            staged = [arg for arg in call.args if arg.startswith("/config/cave/.validating-")]
            texts = [
                (home.ha_config / Path(name).relative_to("/config")).read_text() for name in staged
            ]
            seen.append(tuple(texts))

    fake_runner.on(
        CONTAINER, sequence=[(status, "", "") for status in statuses], side_effect=record
    )


def test_a_valid_laundry_is_applied_with_the_heating_and_cave_laundry_is_reloaded(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0, 0], seen)

    result = run_cave("apply")

    assert result.code == 0, result.err
    assert "custom_components.cave_heating.validate" in seen[0]
    assert "custom_components.cave_laundry.validate" in seen[1]
    assert seen[2] == (LAUNDRY,)
    assert seen[3][-7:] == (
        "/cave/tools/render_dashboard.py",
        "/config/cave/.applied/heating.yaml",
        "/config/dashboards/heating.yaml",
        "--laundry",
        "/config/cave/.applied/laundry.yaml",
        "--automations",
        "/config/cave/.automations",
    )
    assert home.applied("laundry").read_text() == LAUNDRY
    assert fake_ha.service_calls == [
        ("cave_heating", "reload", {}),
        ("cave_laundry", "reload", {}),
    ]
    assert "Applied laundry: updated" in result.out
    assert "cave_laundry reloaded" in result.out


def test_an_invalid_laundry_changes_nothing_not_even_the_valid_heating(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    seen: list[tuple[str, ...]] = []
    applied_before = home.heating_applied.read_bytes()
    one_offs(fake_runner, home, [0, 1], seen)

    result = run_cave("apply")

    assert result.code == 1
    assert f"{home.edited('laundry')} is not valid:" in result.err
    assert "Nothing was changed" in result.err
    assert home.heating_applied.read_bytes() == applied_before
    assert not home.applied("laundry").exists()
    assert not any("/cave/tools/render_dashboard.py" in args for args in seen)
    assert fake_ha.service_calls == []


def test_laundry_taken_out_removes_its_applied_copy_and_reloads_cave_laundry(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    home.applied("laundry").write_text(LAUNDRY)
    home.edited("laundry").unlink()
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0], seen)

    result = run_cave("apply")

    assert result.code == 0, result.err
    assert not home.applied("laundry").exists()
    assert "--laundry" not in seen[1]
    assert fake_ha.service_calls == [
        ("cave_heating", "reload", {}),
        ("cave_laundry", "reload", {}),
    ]
    assert "removed: there is no cave/laundry.yaml any more" in result.out


def test_a_home_without_laundry_applies_exactly_as_before(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    home.edited("laundry").unlink()
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0], seen)

    result = run_cave("apply")

    assert result.code == 0, result.err
    assert fake_ha.service_calls == [("cave_heating", "reload", {})]
    assert not any("custom_components.cave_laundry.validate" in args for args in seen)
    assert not any("--laundry" in args for args in seen)
    assert "Applied laundry" not in result.out
    assert not home.applied("laundry").exists()
    assert generator_arguments(home) == [
        "/cave/tools/render_dashboard.py",
        "/config/cave/.applied/heating.yaml",
        "/config/dashboards/heating.yaml",
        "--automations",
        "/config/cave/.automations",
    ]


def test_heating_garage_and_laundry_are_all_validated_before_any_is_stored(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    fake_ha.services["cave_garage"] = ["reload"]
    home.edited("garage").write_text(GARAGE)
    heating_before = home.heating_applied.read_bytes()
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0, 1], seen)  # heating and garage valid; laundry refused

    result = run_cave("apply")

    assert result.code == 1
    assert "custom_components.cave_garage.validate" in seen[1]
    assert "custom_components.cave_laundry.validate" in seen[2]
    assert home.heating_applied.read_bytes() == heating_before
    assert not home.applied("garage").exists()
    assert not home.applied("laundry").exists()
    assert fake_ha.service_calls == []


def test_with_laundry_applied_home_assistant_must_have_set_up_cave_laundry(
    ctx, fake_runner, fake_ha, write_token
):
    """Concept section 4.5: "Healthy" includes cave_laundry while laundry is configured, and
    its refusal of the applied copy."""
    fake_runner.on(["docker", "compose", "config", "--services"], out="homeassistant\n")
    fake_runner.on(
        ["docker", "compose", "ps"],
        out='{"Service": "homeassistant", "State": "running", "Health": "healthy"}\n',
    )
    write_token()
    assert check_health(ctx).healthy  # no laundry: cave_laundry is not asked for
    ctx.paths.applied("laundry").parent.mkdir(parents=True, exist_ok=True)
    ctx.paths.applied("laundry").write_text(LAUNDRY)
    assert check_health(ctx).problems == (
        "Home Assistant has not set up cave_laundry: it has no config entry of it",
    )
    fake_ha.components.append("cave_laundry")
    assert check_health(ctx).healthy
    fake_ha.issues.add(("cave_laundry", "applied_file_invalid"))
    assert check_health(ctx).problems == (
        "cave_laundry refused its applied file cave/.applied/laundry.yaml: Home Assistant's "
        "repair notice of it says why",
    )
