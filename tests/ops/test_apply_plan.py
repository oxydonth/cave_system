"""``cave apply`` with ``cave/plan.yaml`` (concept sections 4.4, 4.5 and 6, work package 68): the
floor plan's file is validated against the heating and lamps files it is applied with, by
``tools/plan.py`` beside the generator; all files are stored only when all are valid; the
generator gets the applied copy. A home without the file applies exactly as before
(``test_apply.py``): no validator runs for it, and the generator gets no ``--plan``. Nothing
here imports Home Assistant.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from cave_ops.runner import Result

CONTAINER = ["docker", "compose", "run"]
GENERATOR = "/cave/tools/render_dashboard.py"
VALIDATOR = "/cave/tools/plan.py"
REAL_VALIDATOR = Path(__file__).resolve().parents[2] / "tools" / "plan.py"
LAMPS_VALIDATOR = "/cave/tools/lamps.py"
HEAD = "0123456789abcdef0123456789abcdef01234567"
HEATING = (
    "version: 1\nrooms:\n  - id: office\n    name: Office\n    trvs:\n      - entity: climate.a\n"
)
LAMPS = (
    "version: 1\nlamps:\n  - id: desk\n    name: Desk lamp\n    entity: switch.desk_lamp\n"
    "    room: office\n"
)
PLAN = (
    "version: 2\nfloors:\n  - id: ground\n    name: Ground\n    view_box: [0, 0, 100, 100]\n"
    "    rooms:\n      - {id: office, shape: {rect: [0, 0, 50, 50]}}\n"
)
LAUNDRY = "version: 1\nmachines:\n  - id: dryer\n    name: Dryer\n"


@pytest.fixture
def home(ctx, run_cave, fake_ha, fake_runner):
    assert run_cave("init").code == 0
    fake_ha.services["cave_heating"] = ["reload"]
    fake_ha.services["automation"] = ["reload"]
    fake_runner.on(["git", "rev-parse", "--verify", "HEAD"], out=HEAD + "\n")
    ctx.paths.heating.write_text(HEATING)
    ctx.paths.edited("plan").write_text(PLAN)
    return ctx.paths


def one_offs(fake_runner, home, statuses, seen):
    """The one-off containers in order: what each was asked, and for a validator of the plan the
    staged files it was given, which are exactly the bytes about to be applied."""

    def record(call):
        seen.append(call.args)
        if VALIDATOR in call.args:
            staged = [arg for arg in call.args if arg.startswith("/config/cave/.validating-")]
            seen.append(
                tuple(
                    (home.ha_config / Path(name).relative_to("/config")).read_text()
                    for name in staged
                )
            )
        if GENERATOR in call.args:
            home.dashboard.write_text("# generated\n")

    fake_runner.on(
        CONTAINER, sequence=[(status, "", "") for status in statuses], side_effect=record
    )


def test_a_valid_plan_is_validated_against_the_new_heating_and_its_copy_stored(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0, 0], seen)

    result = run_cave("apply")

    assert result.code == 0, result.err
    validator = next(args for args in seen if VALIDATOR in args)
    start = validator.index(VALIDATOR)
    assert validator[start + 2] == "--heating"
    assert validator[-1] == "--edited"
    assert validator[validator.index("--workdir") + 1] == "/config"
    assert seen[seen.index(validator) + 1] == (PLAN, HEATING)
    generator = next(args for args in seen if GENERATOR in args)
    assert generator[-4:-2] == ("--plan", "/config/cave/.applied/plan.yaml")
    assert home.applied("plan").read_text() == PLAN
    assert "Applied plan:    updated" in result.out
    assert f"{home.edited('plan')} is valid." in result.out
    assert not list((home.ha_config / "cave").glob(".validating-*"))


def test_in_a_home_with_lamps_the_plan_is_validated_against_them(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    home.edited("lamps").write_text(LAMPS)
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0, 0, 0], seen)

    result = run_cave("apply")

    assert result.code == 0, result.err
    validator = next(args for args in seen if VALIDATOR in args)
    assert validator[-3] == "--lamps"
    assert seen[seen.index(validator) + 1] == (PLAN, HEATING, LAMPS)
    # After the lamps' own validator, which judges their file first.
    lamps_first = next(i for i, args in enumerate(seen) if LAMPS_VALIDATOR in args)
    assert lamps_first < seen.index(validator)


def test_an_invalid_plan_changes_nothing_not_even_the_valid_heating(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    message = 'Room "office" (rooms[0]), field "x": must be a number from 0 to 100.'
    fake_runner.on(CONTAINER, sequence=[(0, "", ""), (1, "", message + "\n")])
    applied_before = home.heating_applied.read_bytes()
    dashboard_before = home.dashboard.read_bytes()

    result = run_cave("apply")

    assert result.code == 1
    assert f"{home.edited('plan')} is not valid:" in result.err
    assert message in result.err
    assert "Nothing was changed" in result.err
    assert home.heating_applied.read_bytes() == applied_before
    assert home.dashboard.read_bytes() == dashboard_before
    assert not home.applied("plan").exists()
    assert not any(GENERATOR in call.args for call in fake_runner.calls)
    assert fake_ha.service_calls == []


def test_a_plan_taken_out_removes_its_copy_and_the_generator_gets_none(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0, 0, 0, 0], seen)
    assert run_cave("apply").code == 0
    assert home.applied("plan").is_file()
    home.edited("plan").unlink()
    seen.clear()

    result = run_cave("apply")

    assert result.code == 0, result.err
    assert not home.applied("plan").exists()
    assert not any(VALIDATOR in args for args in seen)
    assert "--plan" not in next(args for args in seen if GENERATOR in args)
    assert "removed: there is no cave/plan.yaml any more" in result.out


def test_a_home_without_a_plan_applies_as_before(home, run_cave, fake_runner, fake_ha, write_token):
    write_token()
    home.edited("plan").unlink()
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0], seen)

    result = run_cave("apply")

    assert result.code == 0, result.err
    assert not any(VALIDATOR in args for args in seen)
    assert "--plan" not in seen[1]
    assert "Applied plan" not in result.out
    assert not home.applied("plan").exists()
    assert fake_ha.service_calls == [("cave_heating", "reload", {})]


def test_in_a_home_with_laundry_the_plan_is_validated_against_it(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    fake_ha.services["cave_laundry"] = ["reload"]
    home.edited("laundry").write_text(LAUNDRY)
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0, 0, 0], seen)

    result = run_cave("apply")

    assert result.code == 0, result.err
    validator = next(args for args in seen if VALIDATOR in args)
    assert validator[-3] == "--laundry"
    assert seen[seen.index(validator) + 1] == (PLAN, HEATING, LAUNDRY)


def test_what_finder_leaves_in_the_cards_mount_does_not_stop_apply(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    (home.own_www / ".DS_Store").write_bytes(b"\0")
    one_offs(fake_runner, home, [0, 0, 0], [])

    result = run_cave("apply")

    assert result.code == 0, result.err


@pytest.mark.parametrize("what", ["a file", "a directory with a file", "a link"])
def test_what_the_cards_mount_would_hide_stops_apply_by_its_name(home, run_cave, fake_runner, what):
    """``www/cave`` of the owner's own would be hidden by the release's cards."""
    mount = home.own_www
    mount.rmdir()
    named = mount
    if what == "a file":
        mount.write_text("mine")
    elif what == "a link":
        empty = home.data / "elsewhere"
        empty.mkdir()
        mount.symlink_to(empty)
    else:
        mount.mkdir()
        named = mount / "picture.png"
        named.write_text("mine")
    before = home.heating_applied.read_bytes() if home.heating_applied.exists() else None

    result = run_cave("apply")

    assert result.code == 1
    assert str(named) in result.err
    assert "Nothing was changed" in result.err
    after = home.heating_applied.read_bytes() if home.heating_applied.exists() else None
    assert after == before
    assert not any(GENERATOR in call.args for call in fake_runner.calls)


def test_the_check_of_an_applied_copy_takes_an_old_version(
    ctx, home, run_cave, fake_runner, fake_ha, write_token
):
    """Version 1 is refused by `apply` and passes the check of an applied copy, which is what
    keeps an update from being held back by it."""
    write_token()
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0, 0], seen)
    assert run_cave("apply").code == 0
    from cave_ops import plan

    seen.clear()
    one_offs(fake_runner, home, [0], seen)
    result, _ = plan.validation_result(ctx)

    assert result.ok
    validator = next(args for args in seen if VALIDATOR in args)
    assert "--edited" not in validator


def test_the_plans_validator_gets_the_tv_yaml_it_is_applied_with(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    tv_yaml = "version: 1\nname: TV\ntv: media_player.tv\n"
    home.edited("tv").write_text(tv_yaml)
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0, 0, 0], seen)

    result = run_cave("apply")

    assert result.code == 0, result.err
    validator = next(args for args in seen if VALIDATOR in args)
    assert "--tv" in validator
    assert tv_yaml in seen[seen.index(validator) + 1]


CAMERAS = (
    "version: 1\ncameras:\n  - id: hall\n    name: Hall\n    motion: event.hall\n"
    "    detection: switch.hall\n"
)


def test_the_plans_validator_gets_the_cameras_yaml_it_is_applied_with(
    ctx, home, run_cave, fake_runner, fake_ha, write_token
):
    """At `apply` the edited file; for the check of an update and a restore the applied copy."""
    from cave_ops import plan

    write_token()
    home.edited("cameras").write_text(CAMERAS)
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0, 0, 0], seen)

    result = run_cave("apply")

    assert result.code == 0, result.err
    validator = next(args for args in seen if VALIDATOR in args)
    assert validator[-3] == "--cameras"
    assert seen[seen.index(validator) + 1] == (PLAN, HEATING, CAMERAS)

    home.edited("cameras").write_text("edited since\n")
    seen.clear()
    one_offs(fake_runner, home, [0], seen)
    checked, _ = plan.validation_result(ctx)

    assert checked.ok
    assert seen[0][-2] == "--cameras"
    assert seen[1] == (PLAN, HEATING, CAMERAS)


@pytest.fixture
def real_validator(home, fake_runner, monkeypatch):
    """The plan's validator is the real ``tools/plan.py``, run on the files the command staged."""
    fake_runner.on(CONTAINER)
    fake = fake_runner.run

    def run(args, **options):
        answer = fake(args, **options)
        if VALIDATOR not in args:
            return answer
        config = str(home.ha_config)
        given = [
            config + arg.removeprefix("/config") if arg.startswith("/config/") else arg
            for arg in args[list(args).index(VALIDATOR) + 1 :]
        ]
        done = subprocess.run(
            [sys.executable, "-I", str(REAL_VALIDATOR), *given],
            capture_output=True,
            text=True,
            check=False,
        )
        out, err = (text.replace(config, "/config") for text in (done.stdout, done.stderr))
        return Result(tuple(args), done.returncode, out, err)

    monkeypatch.setattr(fake_runner, "run", run)


@pytest.mark.usefixtures("real_validator")
@pytest.mark.parametrize("change", ["the file", "one camera"])
def test_a_camera_taken_out_while_the_plan_still_places_it_changes_nothing(
    home, run_cave, fake_runner, fake_ha, write_token, change
):
    """As for a machine or the TV."""
    write_token()
    home.edited("cameras").write_text(CAMERAS)
    home.edited("plan").write_text(PLAN + "    cameras: [{id: hall, at: [20, 20]}]\n")
    result = run_cave("apply")
    assert result.code == 0, result.err
    applied = [home.applied("plan").read_bytes(), home.applied("cameras").read_bytes()]

    if change == "the file":
        home.edited("cameras").unlink()
        said = 'field "cameras": the home has no cameras.yaml, so there is nothing to place'
    else:
        home.edited("cameras").write_text(CAMERAS.replace("id: hall", "id: door"))
        said = '"hall" is not a camera of cameras.yaml; its cameras are: "door"'
    calls = len(fake_runner.calls)
    refused = run_cave("apply")

    assert refused.code == 1
    assert said in refused.err
    assert "Nothing was changed" in refused.err
    assert [home.applied("plan").read_bytes(), home.applied("cameras").read_bytes()] == applied
    assert not any(GENERATOR in call.args for call in fake_runner.calls[calls:])

    home.edited("plan").write_text(PLAN)
    assert run_cave("apply").code == 0
    assert home.applied("cameras").exists() == (change != "the file")
