"""What ``cave`` runs and stores for each optional file (``integrations.ROWS``,
``optional_file.py``): the validator's command line, the files staged for it, and the applied copy
with its mode. The expected values are written out here, not taken from the table, because the
table is what they are made from. Nothing here imports Home Assistant.
"""

from __future__ import annotations

import stat

import pytest

from cave_ops import integrations
from cave_ops.integrations import Integration

CONTAINER = ["docker", "compose", "run"]
KEYS = [row.key for row in integrations.ROWS]

# For each file its mode, its validator's command line in a home with every optional file, and in
# one with this file alone. A name stands for the staged copy of that file.
COMMANDS: dict[str, tuple[int, str, str]] = {
    "costs": (
        0o600,
        "-m custom_components.cave_costs.validate costs --heating heating --cooling cooling",
        "-m custom_components.cave_costs.validate costs --heating heating --no-cooling",
    ),
    "garage": (
        0o644,
        "-m custom_components.cave_garage.validate garage",
        "-m custom_components.cave_garage.validate garage",
    ),
    "cooling": (
        0o644,
        "-m custom_components.cave_cooling.validate cooling --heating heating",
        "-m custom_components.cave_cooling.validate cooling --heating heating",
    ),
    "lamps": (
        0o644,
        "/cave/tools/lamps.py lamps --heating heating --garage garage --laundry laundry",
        "/cave/tools/lamps.py lamps --heating heating --no-laundry",
    ),
    "laundry": (
        0o644,
        "-m custom_components.cave_laundry.validate laundry",
        "-m custom_components.cave_laundry.validate laundry",
    ),
    "parcels": (
        0o644,
        "-m custom_components.cave_parcels.validate parcels",
        "-m custom_components.cave_parcels.validate parcels",
    ),
    "cameras": (
        0o644,
        "/cave/tools/cameras.py cameras --heating heating --garage garage --lamps lamps "
        "--laundry laundry",
        "/cave/tools/cameras.py cameras --heating heating",
    ),
    "bins": (
        0o600,
        "-m custom_components.cave_bins.validate bins",
        "-m custom_components.cave_bins.validate bins",
    ),
    "dwd": (
        0o600,
        "-m custom_components.cave_dwd.validate dwd",
        "-m custom_components.cave_dwd.validate dwd",
    ),
    "batteries": (
        0o644,
        "-m custom_components.cave_batteries.validate batteries",
        "-m custom_components.cave_batteries.validate batteries",
    ),
    "tv": (
        0o644,
        "/cave/tools/tv.py tv --heating heating --lamps lamps",
        "/cave/tools/tv.py tv --heating heating",
    ),
    "household": (
        0o644,
        "/cave/tools/household.py household --heating heating",
        "/cave/tools/household.py household --heating heating",
    ),
    # Beside these, `--edited` for the file as a person edits it (test_apply_plan.py).
    "plan": (
        0o644,
        "/cave/tools/plan.py plan --heating heating --lamps lamps --laundry laundry --tv tv "
        "--cameras cameras",
        "/cave/tools/plan.py plan --heating heating",
    ),
}


@pytest.fixture
def home(ctx, run_cave):
    assert run_cave("init").code == 0
    return ctx.paths


@pytest.fixture
def ran(fake_runner, home):
    """The commands of the validators, each staged file by what it holds, and the files' modes."""
    commands: list[str] = []
    modes: set[int] = set()

    def record(call):
        command = " ".join(call.args[call.args.index("homeassistant") + 1 :])
        for staged in (home.ha_config / "cave").glob(".validating-*"):
            command = command.replace(f"/config/cave/{staged.name}", staged.read_text())
            modes.add(stat.S_IMODE(staged.stat().st_mode))
        commands.append(command)

    fake_runner.on(CONTAINER, side_effect=record)
    return commands, modes


def test_every_row_has_its_command_here():
    assert list(COMMANDS) == KEYS


@pytest.mark.parametrize("alone", [False, True], ids=["every file", "alone"])
@pytest.mark.parametrize("row", integrations.ROWS, ids=lambda row: row.key)
def test_the_validators_command_line(row: Integration, alone: bool, ctx, home, ran):
    mode, with_all, by_itself = COMMANDS[row.key]
    expected = by_itself if alone else with_all
    commands, modes = ran
    home.heating_applied.write_text("heating")
    for key in [row.key] if alone else KEYS:
        home.applied(key).write_text(key)

    result, _ = row.validation_result(ctx)
    assert result.ok
    others = {key: None if alone else key.encode() for key in row.needs}
    result, _ = row.validate(ctx, row.key.encode(), "the file", b"heating", others)
    assert result.ok

    # The applied copy, then the edited file.
    assert commands == [expected, f"{expected} --edited" if row.key == "plan" else expected]
    assert modes == {mode}
    assert list((home.ha_config / "cave").glob(".validating-*")) == []


@pytest.mark.parametrize("row", integrations.ROWS, ids=lambda row: row.key)
def test_the_applied_copy_is_stored_with_its_mode_and_removed(row: Integration, ctx, home, ran):
    applied = home.ha_config / "cave" / ".applied" / f"{row.key}.yaml"

    assert row.store_applied(ctx, b"version: 1\n") is True
    assert applied.read_bytes() == b"version: 1\n"
    assert stat.S_IMODE(applied.stat().st_mode) == COMMANDS[row.key][0]
    written = applied.stat()
    assert row.store_applied(ctx, b"version: 1\n") is False
    assert (applied.stat().st_ino, applied.stat().st_mtime_ns) == (
        written.st_ino,
        written.st_mtime_ns,
    )
    assert row.store_applied(ctx, b"version: 2\n") is True
    assert applied.read_bytes() == b"version: 2\n"
    assert row.store_applied(ctx, None) is True
    assert not applied.exists()
    assert row.store_applied(ctx, None) is False


def test_the_messages_name_the_files_a_person_knows(ctx, home, fake_runner):
    fake_runner.on(CONTAINER, out=lambda call: f"  {' and '.join(call.args[-5:])}  \n\n \n")

    result, messages = integrations.COSTS.validate(
        ctx, b"costs", "cave/costs.yaml", b"heating", {"cooling": b"cooling"}
    )

    assert result.ok
    assert messages == (
        "  cave/costs.yaml and --heating and heating.yaml and --cooling and cooling.yaml",
    )


def test_a_file_that_nothing_else_is_special_about_needs_a_row_only(ctx, home, ran):
    """No module, no path and no mode of its own anywhere: the row says it all."""
    pump = Integration(
        key="pump",
        component="cave_pump",
        against_heating=True,
        needs=("garage", "lamps"),
        told_without=("lamps",),
        mode=0o600,
    )

    result, _ = pump.validate(ctx, b"pump", "the file", b"heating", {"garage": None, "lamps": None})
    assert result.ok
    assert pump.store_applied(ctx, b"pump") is True
    home.heating_applied.write_text("heating")
    home.applied("garage").write_text("garage")
    assert pump.validation_result(ctx)[0].ok

    assert ran == (
        [
            "-m custom_components.cave_pump.validate pump --heating heating --no-lamps",
            "-m custom_components.cave_pump.validate pump --heating heating --garage garage "
            "--no-lamps",
        ],
        {0o600},
    )
    assert pump.edited(home) == home.ha_config / "cave" / "pump.yaml"
    assert pump.applied(home).read_text() == "pump"
    assert stat.S_IMODE(pump.applied(home).stat().st_mode) == 0o600
