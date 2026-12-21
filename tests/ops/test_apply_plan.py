"""``cave apply`` with ``cave/plan.yaml`` (concept sections 4.4, 4.5 and 6, work package 68): the
floor plan's file is validated against the heating and lamps files it is applied with, by
``tools/plan.py`` beside the generator; all files are stored only when all are valid; the
generator gets the applied copy. A home without the file applies exactly as before
(``test_apply.py``): no validator runs for it, and the generator gets no ``--plan``. Nothing
here imports Home Assistant.
"""

from __future__ import annotations

from pathlib import Path

import pytest

CONTAINER = ["docker", "compose", "run"]
GENERATOR = "/cave/tools/render_dashboard.py"
VALIDATOR = "/cave/tools/plan.py"
LAMPS_VALIDATOR = "/cave/tools/lamps.py"
HEAD = "0123456789abcdef0123456789abcdef01234567"
HEATING = (
    "version: 1\nrooms:\n  - id: office\n    name: Office\n    trvs:\n      - entity: climate.a\n"
)
LAMPS = (
    "version: 1\nlamps:\n  - id: desk\n    name: Desk lamp\n    entity: switch.desk_lamp\n"
    "    room: office\n"
)
PLAN = "version: 1\npicture: plan.png\nrooms:\n  - {id: office, x: 20, y: 30}\n"


@pytest.fixture
def home(ctx, run_cave, fake_ha, fake_runner):
    assert run_cave("init").code == 0
    fake_ha.services["cave_heating"] = ["reload"]
    fake_ha.services["automation"] = ["reload"]
    fake_runner.on(["git", "rev-parse", "--verify", "HEAD"], out=HEAD + "\n")
    ctx.paths.heating.write_text(HEATING)
    ctx.paths.plan.write_text(PLAN)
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
    assert validator[-4:-1] == (VALIDATOR, validator[-3], "--heating")
    assert validator[validator.index("--workdir") + 1] == "/config"
    assert seen[seen.index(validator) + 1] == (PLAN, HEATING)
    generator = next(args for args in seen if GENERATOR in args)
    assert generator[-4:-2] == ("--plan", "/config/cave/.applied/plan.yaml")
    assert home.plan_applied.read_text() == PLAN
    assert "Applied plan:    updated" in result.out
    assert f"{home.plan} is valid." in result.out
    assert not list((home.ha_config / "cave").glob(".validating-*"))


def test_in_a_home_with_lamps_the_plan_is_validated_against_them(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    home.lamps.write_text(LAMPS)
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0, 0, 0], seen)

    result = run_cave("apply")

    assert result.code == 0, result.err
    validator = next(args for args in seen if VALIDATOR in args)
    assert validator[-4] == "--heating"
    assert validator[-2] == "--lamps"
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
    assert f"{home.plan} is not valid:" in result.err
    assert message in result.err
    assert "Nothing was changed" in result.err
    assert home.heating_applied.read_bytes() == applied_before
    assert home.dashboard.read_bytes() == dashboard_before
    assert not home.plan_applied.exists()
    assert not any(GENERATOR in call.args for call in fake_runner.calls)
    assert fake_ha.service_calls == []


def test_a_plan_taken_out_removes_its_copy_and_the_generator_gets_none(
    home, run_cave, fake_runner, fake_ha, write_token
):
    write_token()
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0, 0, 0, 0], seen)
    assert run_cave("apply").code == 0
    assert home.plan_applied.is_file()
    home.plan.unlink()
    seen.clear()

    result = run_cave("apply")

    assert result.code == 0, result.err
    assert not home.plan_applied.exists()
    assert not any(VALIDATOR in args for args in seen)
    assert "--plan" not in next(args for args in seen if GENERATOR in args)
    assert "removed: there is no cave/plan.yaml any more" in result.out


def test_a_home_without_a_plan_applies_as_before(home, run_cave, fake_runner, fake_ha, write_token):
    write_token()
    home.plan.unlink()
    seen: list[tuple[str, ...]] = []
    one_offs(fake_runner, home, [0, 0], seen)

    result = run_cave("apply")

    assert result.code == 0, result.err
    assert not any(VALIDATOR in args for args in seen)
    assert "--plan" not in seen[1]
    assert "Applied plan" not in result.out
    assert not home.plan_applied.exists()
    assert fake_ha.service_calls == [("cave_heating", "reload", {})]
