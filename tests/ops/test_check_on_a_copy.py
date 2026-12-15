"""``cave check``: Home Assistant's ``check_config`` runs on a copy of the state, never on the live
``/config``, as the update's does (``ops/cave_ops/commands/check.py``,
``ops/cave_ops/commands/_update_precheck.py``).

The check may write what it reads: a Home Assistant newer than the one that wrote the stored
registries writes them back in its own format. Docker is faked; the copy is real.
"""

from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest

from cave_ops import lock

CHECK = ("docker", "compose", "run")


@pytest.fixture
def initialised(run_cave, fake_runner):
    assert run_cave("init").code == 0
    fake_runner.on(["docker", "compose", "config"])
    fake_runner.on(list(CHECK), out="Testing configuration at /config\n")


def copy_dir(ctx) -> Path:
    return ctx.paths.data / ".cave/check"


def live_files(config: Path) -> dict[str, tuple[bytes, int]]:
    return {
        str(path.relative_to(config)): (path.read_bytes(), stat.S_IMODE(path.stat().st_mode))
        for path in sorted(config.rglob("*"))
        if path.is_file()
    }


def on_check(fake_runner, rc=0, out="Testing configuration at /config\n", effect=None):
    """Answer the check's ``docker compose run`` and run ``effect(stand_in)`` on the stand-in
    state directory the check got as ``CAVE_DATA``."""

    def side_effect(call):
        if effect is not None:
            effect(Path(call.env["CAVE_DATA"]))

    fake_runner.on(list(CHECK), rc=rc, out=out, side_effect=side_effect)


def test_the_check_gets_a_copy_and_what_it_writes_there_leaves_the_live_state_as_it_was(
    initialised, ctx, run_cave, fake_runner
):
    config = ctx.paths.ha_config
    registry = config / ".storage/core.area_registry"
    registry.parent.mkdir(exist_ok=True)
    registry.write_text('{"version": 1, "minor_version": 8}\n')
    registry.chmod(0o600)
    before = live_files(config)
    seen: dict[str, object] = {}

    def migrate(stand_in: Path) -> None:
        copy = stand_in / "homeassistant"
        seen["files"] = live_files(copy)
        seen["holder"] = lock.held_by(ctx.paths.lock_file)
        (copy / ".storage/core.area_registry").write_text('{"version": 1, "minor_version": 9}\n')

    on_check(fake_runner, effect=migrate)

    result = run_cave("check")

    assert result.code == 0, result.err
    (call,) = fake_runner.matching(*CHECK)
    assert call.env["CAVE_DATA"] == str(copy_dir(ctx))
    live = (str(ctx.paths.data), str(config))
    assert not [word for word in call.args if word.startswith(live)]
    assert seen["files"] == before
    assert str(seen["holder"]).startswith("`cave check`")
    assert live_files(config) == before
    assert not copy_dir(ctx).exists()
    assert "Home Assistant configuration, on a copy of the state ...\n  ok\n" in result.out


def test_a_rejected_configuration_fails_the_check_and_the_copy_is_gone(
    initialised, ctx, run_cave, fake_runner
):
    on_check(fake_runner, rc=1, out="Invalid config for 'recorder': bad value\n")

    result = run_cave("check")

    assert result.code == 1
    assert "Invalid config for 'recorder'" in result.err
    assert not copy_dir(ctx).exists()


def test_a_copy_left_by_a_kill_is_replaced(initialised, ctx, run_cave, fake_runner):
    leftover = copy_dir(ctx) / "homeassistant/stale.yaml"
    leftover.parent.mkdir(parents=True)
    leftover.write_text("from a check that was killed\n")
    copied: list[bool] = []
    on_check(
        fake_runner,
        effect=lambda stand_in: copied.append((stand_in / "homeassistant/stale.yaml").exists()),
    )

    assert run_cave("check").code == 0

    assert copied == [False]
    assert not copy_dir(ctx).exists()


def test_files_this_user_may_not_read_are_left_out_and_named(
    initialised, ctx, run_cave, fake_runner
):
    if os.geteuid() == 0:
        pytest.skip("root reads a file of mode 000")
    storage = ctx.paths.ha_config / ".storage"
    storage.mkdir(exist_ok=True)
    private = storage / "auth"
    private.write_text("root's alone\n")
    private.chmod(0)
    (storage / "core.config_entries").write_text("{}\n")
    copied: dict[str, bool] = {}

    def look(stand_in: Path) -> None:
        copy = stand_in / "homeassistant/.storage"
        copied.update(
            auth=(copy / "auth").exists(), entries=(copy / "core.config_entries").exists()
        )

    on_check(fake_runner, effect=look)
    try:
        result = run_cave("check")
    finally:
        private.chmod(0o600)

    assert result.code == 0, result.err
    assert copied == {"auth": False, "entries": True}
    assert (
        "Left out of the copy for the configuration check, as this user may not read them "
        "(`sudo ./cave check` copies them too): '.storage/auth'." in result.out
    )


def test_a_copy_that_cannot_be_made_fails_the_check_without_running_it(
    initialised, ctx, run_cave, fake_runner, tmp_path
):
    config = ctx.paths.ha_config
    config.rename(tmp_path / "moved")
    os.symlink(tmp_path / "moved", config)

    result = run_cave("check")

    assert result.code == 1
    assert "The copy of the state for the configuration check could not be made" in result.err
    assert not fake_runner.ran(*CHECK)
    assert not copy_dir(ctx).exists()


def test_the_check_refuses_while_another_command_holds_the_lock(
    initialised, ctx, run_cave, fake_runner
):
    with ctx.lock("apply"):
        result = run_cave("check")

    assert result.code == 1
    assert "`cave apply`" in result.err
    assert not fake_runner.ran(*CHECK)
    assert not copy_dir(ctx).exists()
