"""``cave apply`` with ``cave/lamps.yaml`` (concept sections 4.4 and 18.4): the lamps' file is
validated against the heating file it is applied with, by ``tools/lamps.py`` beside the
generator; all files are stored only when all are valid; the generator gets the applied copy and
writes rule B3's automations; Home Assistant reloads its automations while lamps are or were
configured; and what it was told to load is recorded for the update. A home without lamps applies
exactly as before (``test_apply.py``): no automation is reloaded, nothing is written for them.
Nothing here imports Home Assistant.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cave_ops import lamps
from cave_ops.commands import _update_dashboard

CONTAINER = ["docker", "compose", "run"]
GENERATOR = "/cave/tools/render_dashboard.py"
VALIDATOR = "/cave/tools/lamps.py"
HEAD = "0123456789abcdef0123456789abcdef01234567"
HEATING = (
    "version: 1\nrooms:\n  - id: office\n    name: Office\n    trvs:\n      - entity: climate.a\n"
)
LAMPS = (
    "version: 1\nlamps:\n  - id: desk\n    name: Desk lamp\n    entity: switch.desk_lamp\n"
    "    room: office\n"
)


@pytest.fixture
def home(ctx, run_cave, fake_ha, fake_runner):
    assert run_cave("init").code == 0
    fake_ha.services["cave_heating"] = ["reload"]
    fake_ha.services["automation"] = ["reload"]
    fake_runner.on(["git", "rev-parse", "--verify", "HEAD"], out=HEAD + "\n")
    ctx.paths.heating.write_text(HEATING)
    ctx.paths.edited("lamps").write_text(LAMPS)
    return ctx.paths


def one_offs(fake_runner, home, statuses, seen):
    """The one-off containers in order: what each was asked, and its exit status. The generator
    writes a dashboard, and the lamps' automations from the applied copy it is given, or removes
    them without one, as the real one does with ``--automations``."""

    def record(call):
        seen.append(call.args)
        if VALIDATOR in call.args:
            # The staged files are exactly the bytes about to be applied.
            staged = [arg for arg in call.args if arg.startswith("/config/cave/.validating-")]
            seen.append(
                tuple(
                    (home.ha_config / Path(name).relative_to("/config")).read_text()
                    for name in staged
                )
            )
        if GENERATOR in call.args:
            home.dashboard.write_text("# generated\n")
            target = home.automations / "lamps.yaml"
            if "--lamps" in call.args:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(f"# from {home.applied('lamps').read_text()!r}\n")
            elif target.exists():
                target.unlink()

    fake_runner.on(
        CONTAINER, sequence=[(status, "", "") for status in statuses], side_effect=record
    )


def record(home) -> dict[str, object]:
    return json.loads((home.data / ".cave/dashboard.json").read_text())


def test_valid_lamps_are_applied_against_the_new_heating_and_the_automations_reloaded(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0, 0], seen)

    result = run_cave("apply")

    assert result.code == 0, result.err
    assert "custom_components.cave_heating.validate" in seen[0]
    validator = seen[1]
    assert validator[-5:-2] == (VALIDATOR, validator[-4], "--heating")
    assert validator[-1] == "--no-laundry"
    assert validator[validator.index("--workdir") + 1] == "/config"
    # Validated against the heating file being applied, not the old applied copy.
    assert seen[2] == (LAMPS, HEATING)
    assert seen[3][-4:] == (
        "--lamps",
        "/config/cave/.applied/lamps.yaml",
        "--automations",
        "/config/cave/.automations",
    )
    assert home.applied("lamps").read_text() == LAMPS
    assert (home.automations / "lamps.yaml").is_file()
    # The automations are reloaded after the generator wrote them, and after cave_heating.
    assert fake_ha.service_calls == [("cave_heating", "reload", {}), ("automation", "reload", {})]
    assert "Applied lamps:   updated" in result.out
    assert "automation reloaded" in result.out
    # Home Assistant was told to load what is there: nothing is owed.
    assert record(home)["automations"] == lamps.automations_digest(home)
    assert record(home)["automations"] is not None
    assert not list((home.ha_config / "cave").glob(".validating-*"))


def test_an_invalid_lamps_file_changes_nothing_not_even_the_valid_heating(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    message = 'Lamp "desk" (lamps[0]), field "entity": must be the plug\'s switch or its light.'
    fake_runner.on(CONTAINER, sequence=[(0, "", ""), (1, "", message + "\n")])
    applied_before = home.heating_applied.read_bytes()
    dashboard_before = home.dashboard.read_bytes()

    result = run_cave("apply")

    assert result.code == 1
    assert f"{home.edited('lamps')} is not valid:" in result.err
    assert message in result.err
    assert "Nothing was changed" in result.err
    assert home.heating_applied.read_bytes() == applied_before
    assert home.dashboard.read_bytes() == dashboard_before
    assert not home.applied("lamps").exists()
    assert not home.automations.exists()
    assert not any(GENERATOR in call.args for call in fake_runner.calls)
    assert fake_ha.service_calls == []


def test_lamps_taken_out_remove_the_copy_and_their_automations_and_reload(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0, 0, 0], seen)
    assert run_cave("apply").code == 0
    home.edited("lamps").unlink()
    seen.clear()
    fake_ha.service_calls.clear()

    result = run_cave("apply")

    assert result.code == 0, result.err
    assert not home.applied("lamps").exists()
    assert "--lamps" not in seen[1]
    assert not (home.automations / "lamps.yaml").exists()
    assert fake_ha.service_calls == [("cave_heating", "reload", {}), ("automation", "reload", {})]
    assert "removed: there is no cave/lamps.yaml any more" in result.out
    assert record(home)["automations"] is None


def test_a_home_without_lamps_reloads_no_automation_and_writes_nothing_for_them(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    home.edited("lamps").unlink()
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0], seen)

    result = run_cave("apply")

    assert result.code == 0, result.err
    assert fake_ha.service_calls == [("cave_heating", "reload", {})]
    assert not any(VALIDATOR in args for args in seen)
    assert "--lamps" not in seen[1]
    assert not home.automations.exists()
    assert "Applied lamps" not in result.out
    assert "automation" not in result.out
    assert record(home)["automations"] is None


def test_unchanged_lamps_are_reloaded_when_only_the_heating_changed(
    home, run_cave, fake_runner, fake_ha, write_token
):
    """B3 reads the rooms' follows_away, presence and holiday of heating.yaml: an apply that
    changes only the heating still has Home Assistant reload the automations."""
    write_token()
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0, 0, 0, 0, 0], seen)
    assert run_cave("apply").code == 0
    home.heating.write_text(HEATING.replace("Office", "Study"))
    fake_ha.service_calls.clear()

    result = run_cave("apply")

    assert result.code == 0, result.err
    assert "Applied lamps:   unchanged" in result.out
    assert ("automation", "reload", {}) in fake_ha.service_calls


def test_a_reload_that_did_not_happen_is_left_owed_for_the_update(
    home, run_cave, fake_runner, fake_ha, write_token, ctx
):
    """Home Assistant refuses the reload: the files are written, the record keeps what it was
    last told to load, so the next run of `cave update` finds the automations owed and tells
    it again."""
    write_token()
    del fake_ha.services["automation"]
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0, 0], seen)

    result = run_cave("apply")

    assert result.code == 1
    assert "not told: the running Home Assistant has no automation.reload" in result.out
    assert (home.automations / "lamps.yaml").is_file()
    assert record(home)["automations"] is None
    assert _update_dashboard.owed(ctx) == HEAD


def test_without_a_token_the_automations_are_left_owed(home, run_cave, fake_runner, fake_ha, ctx):
    """Before `cave bootstrap` nothing can be told: Home Assistant loads the automations when it
    starts, and the record leaves them owed until a run tells it."""
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0, 0], seen)

    result = run_cave("apply")

    assert result.code == 0, result.err
    assert fake_ha.service_calls == []
    assert record(home)["automations"] is None
    assert _update_dashboard.owed(ctx) == HEAD


def test_a_generator_that_fails_reloads_no_automation(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0, 1], seen)

    result = run_cave("apply")

    assert result.code == 1
    assert fake_ha.service_calls == [("cave_heating", "reload", {})]
    assert "automations not reloaded: the generator did not run through" in result.out
    assert not (home.data / ".cave/dashboard.json").exists()


GARAGE = (
    "version: 1\nrelay: switch.garage\ncontact: binary_sensor.garage_input_0\n"
    "phones: device_tracker.max_phone\n"
)


def test_in_a_home_with_a_garage_door_the_lamps_are_validated_against_it(
    home, run_cave, fake_runner, fake_ha, write_token
):
    """The garage door's relay is no lamp: the validator gets the garage.yaml being applied with
    the lamps, and names it so in its messages."""
    write_token()
    fake_ha.services["cave_garage"] = ["reload"]
    home.edited("garage").write_text(GARAGE)
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0, 0, 0], seen)

    result = run_cave("apply")

    assert result.code == 0, result.err
    validator = next(args for args in seen if VALIDATOR in args)
    assert validator[-5] == "--heating"
    assert validator[-3] == "--garage"
    assert validator[-1] == "--no-laundry"
    staged = seen[seen.index(validator) + 1]
    assert staged == (LAMPS, HEATING, GARAGE)


def test_a_lamp_that_is_the_garage_doors_relay_changes_nothing(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    fake_ha.services["cave_garage"] = ["reload"]
    home.edited("garage").write_text(GARAGE)
    message = (
        'Lamp "desk" (lamps[0]), field "entity": "switch.garage" is the garage door\'s relay in '
        "garage.yaml: …"
    )
    fake_runner.on(CONTAINER, sequence=[(0, "", ""), (0, "", ""), (1, "", message + "\n")])

    result = run_cave("apply")

    assert result.code == 1
    assert message in result.err
    assert not home.applied("garage").exists()
    assert not home.applied("lamps").exists()
    assert fake_ha.service_calls == []


def test_without_a_garage_door_the_validator_gets_no_garage(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0, 0], seen)

    assert run_cave("apply").code == 0

    validator = next(args for args in seen if VALIDATOR in args)
    assert "--garage" not in validator
    assert "--laundry" not in validator
    assert validator[-3] == "--heating"
    assert validator[-1] == "--no-laundry"


LAUNDRY = """\
version: 1
phones: notify.mobile_app_phone
machines:
  - id: washing_machine
    name: Washing machine
    kind: washing_machine
    switch: switch.washing_plug
    power: sensor.washing_plug_power
"""


def test_in_a_home_with_a_laundry_the_lamps_are_validated_against_it(
    home, run_cave, fake_runner, fake_ha, write_token
):
    """A machine's plug is no lamp (rule L1): the validator gets the laundry.yaml being applied
    with the lamps."""
    write_token()
    fake_ha.services["cave_laundry"] = ["reload"]
    home.edited("laundry").write_text(LAUNDRY)
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0, 0, 0], seen)

    result = run_cave("apply")

    assert result.code == 0, result.err
    validator = next(args for args in seen if VALIDATOR in args)
    assert validator[-2] == "--laundry"
    assert "--no-laundry" not in validator
    staged = seen[seen.index(validator) + 1]
    assert staged == (LAMPS, HEATING, LAUNDRY)


# --------------------------------------------------- what Home Assistant's include would read
def test_a_subdirectory_is_never_taken_for_what_the_generator_made(ctx):
    """Home Assistant's include reads every *.yaml below the directory, at any depth, but what is
    hidden; the generator writes no subdirectory. One there makes the digest unknown, and a
    hidden one does not."""
    paths = ctx.paths
    paths.automations.mkdir(parents=True)
    (paths.automations / "lamps.yaml").write_text("[]\n")
    (paths.automations / ".hidden").mkdir()
    (paths.automations / ".hidden" / "x.yaml").write_text("- id: skipped\n")
    assert lamps.automations_digest(paths) is not None

    for name in ("sub", "x.yaml"):
        (paths.automations / name).mkdir()
        with pytest.raises(lamps.NotRegularFile, match="include reads"):
            lamps.automations_digest(paths)
        (paths.automations / name).rmdir()


def test_apply_never_records_automations_it_cannot_read_as_loaded(
    home, run_cave, fake_runner, fake_ha, write_token, ctx
):
    """A directory in cave/.automations, which the include reads and the generator leaves: the
    reload is asked for, but the record keeps what was loaded before, apply says why and ends
    with status 1, and the next run of `cave update` finds them owed."""
    write_token()
    (home.automations / "left").mkdir(parents=True)
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0, 0], seen)

    result = run_cave("apply")

    assert result.code == 1
    assert "The generated automations are not known to be loaded" in result.err
    assert record(home)["automations"] is None
    assert _update_dashboard.owed(ctx) == HEAD
