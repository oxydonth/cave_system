"""``cave check``: Home Assistant's ``check_config`` runs on a copy of the state, never on the live
``/config``, as the update's does (``ops/cave_ops/commands/check.py``,
``ops/cave_ops/commands/_update_precheck.py``).

The check may write what it reads: a Home Assistant newer than the one that wrote the stored
registries writes them back in its own format. Docker is faked; the copy is real.
"""

from __future__ import annotations

import io
import os
import stat
from pathlib import Path

import pytest

from cave_ops import lock, nofollow
from cave_ops.commands import _server
from cave_ops.commands import _update_precheck as precheck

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


def test_a_directory_this_user_may_not_open_is_left_out_and_named(
    initialised, ctx, run_cave, fake_runner
):
    if os.geteuid() == 0:
        pytest.skip("root opens a directory of mode 000")
    storage = ctx.paths.ha_config / ".storage"
    storage.mkdir(exist_ok=True)
    (storage / "core.config_entries").write_text("{}\n")
    private = ctx.paths.ha_config / "private"
    private.mkdir()
    (private / "inside").write_text("root's alone\n")
    private.chmod(0)
    copied: list[bool] = []
    on_check(
        fake_runner,
        effect=lambda stand_in: copied.append(
            os.path.lexists(stand_in / "homeassistant/private")
            or not (stand_in / "homeassistant/.storage/core.config_entries").is_file()
        ),
    )
    try:
        result = run_cave("check")
    finally:
        private.chmod(0o700)

    assert result.code == 0, result.err
    assert copied == [False]
    assert "as this user may not read them (`sudo ./cave check` copies them too): 'private'." in (
        result.out
    )


def test_a_live_directory_without_write_permission_is_copied_so_that_the_copy_can_be_removed(
    initialised, ctx, run_cave, fake_runner
):
    """As the service user the copy's directories keep read, write and search for it, whatever
    the live ones allow; the check, as root in its container, reads the same."""
    if os.geteuid() == 0:
        pytest.skip("root removes from a directory of mode 0555")
    read_only = ctx.paths.ha_config / "read-only"
    read_only.mkdir()
    (read_only / "file.yaml").write_text("a: 1\n")
    read_only.chmod(0o555)
    modes: list[int] = []
    on_check(
        fake_runner,
        effect=lambda stand_in: modes.append(
            stat.S_IMODE((stand_in / "homeassistant/read-only").stat().st_mode)
        ),
    )
    try:
        result = run_cave("check")
    finally:
        read_only.chmod(0o755)

    assert result.code == 0, result.err
    assert modes == [0o755]
    assert "could not be removed" not in result.err
    assert not copy_dir(ctx).exists()


def make_unremovable(top: Path) -> Path:
    """A tree at ``top`` that this user cannot remove: a file in a directory without write
    permission, as a copy written by another user leaves it. Returns that directory."""
    locked = top / "homeassistant/locked"
    locked.mkdir(parents=True)
    (locked / "file").write_text("left behind\n")
    locked.chmod(0o500)
    return locked


def test_a_left_over_copy_this_user_cannot_remove_names_the_command_that_does(
    initialised, ctx, run_cave, fake_runner
):
    if os.geteuid() == 0:
        pytest.skip("root removes anything")
    locked = make_unremovable(copy_dir(ctx))
    try:
        result = run_cave("check")
    finally:
        locked.chmod(0o700)

    assert result.code == 1
    assert f"{copy_dir(ctx)} is left from an earlier configuration check" in result.err
    assert f"`sudo rm -r {copy_dir(ctx)}` does" in result.err
    assert not fake_runner.ran(*CHECK)


def test_a_copy_left_by_root_does_not_stand_in_the_way_of_the_service_user(
    initialised, ctx, run_cave, fake_runner
):
    if os.geteuid() == 0:
        pytest.skip("the test plays the service user")
    locked = make_unremovable(ctx.paths.data / ".cave/ops/check")
    on_check(fake_runner)
    try:
        result = run_cave("check")
    finally:
        locked.chmod(0o700)

    assert result.code == 0, result.err
    (call,) = fake_runner.matching(*CHECK)
    assert call.env["CAVE_DATA"] == str(copy_dir(ctx))
    assert not copy_dir(ctx).exists()


def test_root_makes_its_copy_in_its_own_ops_directory(
    initialised, ctx, run_cave, fake_runner, monkeypatch
):
    monkeypatch.setattr(_server, "is_root", lambda: True)
    leftover = ctx.paths.data / ".cave/ops/check/homeassistant/stale.yaml"
    leftover.parent.mkdir(parents=True)
    leftover.write_text("from a check that was killed\n")
    seen: list[bool] = []
    on_check(
        fake_runner,
        effect=lambda stand_in: seen.append((stand_in / "homeassistant/stale.yaml").exists()),
    )

    result = run_cave("check")

    assert result.code == 0, result.err
    (call,) = fake_runner.matching(*CHECK)
    assert call.env["CAVE_DATA"] == str(ctx.paths.data / ".cave/ops/check")
    assert seen == [False]
    assert not (ctx.paths.data / ".cave/ops/check").exists()
    assert not copy_dir(ctx).exists()


def test_root_refuses_an_ops_directory_that_is_not_its_own(
    initialised, ctx, run_cave, fake_runner, monkeypatch
):
    monkeypatch.setattr(_server, "is_root", lambda: True)
    ops = ctx.paths.data / ".cave/ops"
    ops.mkdir(exist_ok=True)
    ops.chmod(0o777)
    try:
        result = run_cave("check")
    finally:
        ops.chmod(0o755)

    assert result.code == 1
    assert f"{ops} can be written by its group or others" in result.err
    assert not fake_runner.ran(*CHECK)
    assert not (ops / "check").exists()


def test_root_names_its_own_way_out_for_a_left_over_copy_it_cannot_remove(
    initialised, ctx, run_cave, fake_runner, monkeypatch
):
    """As root the removal never fails for want of permission; here the test, playing root
    without being it, cannot remove the copy, which stands for any other failure."""
    if os.geteuid() == 0:
        pytest.skip("root removes anything")
    monkeypatch.setattr(_server, "is_root", lambda: True)
    root_copy = ctx.paths.data / ".cave/ops/check"
    locked = make_unremovable(root_copy)
    try:
        result = run_cave("check")
    finally:
        locked.chmod(0o700)

    assert result.code == 1
    assert (
        f"{root_copy} is left from an earlier configuration check and cannot be removed"
        in result.err
    )
    assert "The next `sudo ./cave check` or update removes it." in result.err
    assert "sudo rm" not in result.err
    assert not fake_runner.ran(*CHECK)


def test_roots_copy_keeps_the_live_modes(initialised, ctx, run_cave, fake_runner, monkeypatch):
    """Only another user gives itself 0700 on the copy's directories; root keeps the live mode."""
    if os.geteuid() == 0:
        pytest.skip("the test plays root without being it")
    monkeypatch.setattr(_server, "is_root", lambda: True)
    read_only = ctx.paths.ha_config / "read-only"
    read_only.mkdir()
    (read_only / "file.yaml").write_text("a: 1\n")
    read_only.chmod(0o555)
    modes: list[int] = []
    on_check(
        fake_runner,
        effect=lambda stand_in: modes.append(
            stat.S_IMODE((stand_in / "homeassistant/read-only").stat().st_mode)
        ),
    )
    try:
        result = run_cave("check")
    finally:
        read_only.chmod(0o755)
        copied = ctx.paths.data / ".cave/ops/check/homeassistant/read-only"
        if copied.exists():  # the test is not root and cannot remove what root could
            copied.chmod(0o755)

    assert result.code == 0, result.err
    assert modes == [0o555]


@pytest.mark.parametrize("as_root", [False, True], ids=["user", "root"])
def test_a_stand_in_that_becomes_a_link_is_not_written_through(
    initialised, ctx, run_cave, fake_runner, monkeypatch, tmp_path, as_root
):
    """``cave check`` writes its copy through open directories, as the update does: a stand-in
    that becomes a link once made gets nothing through it, and the link is removed."""
    monkeypatch.setattr(_server, "is_root", lambda: as_root)
    folder = ctx.paths.data / (".cave/ops/check" if as_root else ".cave/check")
    place = tmp_path / "elsewhere"
    place.mkdir()
    (place / "keep").write_text("not of the copy\n")
    before = sorted(os.listdir(place)), stat.S_IMODE(place.stat().st_mode)
    real = os.mkdir

    def mkdir(path, *args, **kwargs):
        real(path, *args, **kwargs)
        if path == folder.name and kwargs.get("dir_fd") is not None and not folder.is_symlink():
            folder.rename(folder.with_name("check.moved"))
            folder.symlink_to(place)

    monkeypatch.setattr(os, "mkdir", mkdir)

    result = run_cave("check")

    assert result.code == 1
    assert (
        "The copy of the state for the configuration check could not be made: "
        f"{folder} is a symbolic link or not a directory; a link is not followed" in result.err
    )
    assert not fake_runner.ran(*CHECK)
    assert (sorted(os.listdir(place)), stat.S_IMODE(place.stat().st_mode)) == before
    assert not os.path.lexists(folder)


@pytest.mark.parametrize("for_check", [True, False], ids=["check", "update"])
def test_a_copy_whose_directory_becomes_a_link_is_not_removed_through_it(
    initialised, ctx, tmp_path, for_check
):
    """The copy is removed through its directories' descriptors: once the directory that holds
    the stand-in (``.cave`` for the check, ``.cave/ops`` for the update) is a link, nothing is
    removed through it, and the warning says the copy could not be removed."""
    folder = precheck.check_dir(ctx) if for_check else precheck.precheck_dir(ctx)
    folder.parent.mkdir(mode=0o755, exist_ok=True)
    place = tmp_path / "elsewhere"
    (place / folder.name).mkdir(parents=True)
    (place / folder.name / "keep").write_text("not of the copy\n")
    ctx.err = io.StringIO()

    with precheck.config_copy(ctx, for_check=for_check) as stand_in:
        assert (stand_in / "homeassistant").is_dir()
        directory = folder.parent
        directory.rename(directory.with_name(f"{directory.name}.moved"))
        directory.symlink_to(place)

    assert (place / folder.name / "keep").read_text() == "not of the copy\n"
    assert sorted(os.listdir(place)) == [folder.name]
    assert (
        "The copy of the state that the configuration check ran on could not be removed"
        in ctx.err.getvalue()
    )


def test_a_cave_directory_that_is_a_link_is_named(
    initialised, ctx, run_cave, fake_runner, tmp_path
):
    """A link as ``CAVE_DATA/.cave`` is not followed: the check says which directory it is, and
    neither that something is left over nor how to remove it."""
    cave = ctx.paths.data / ".cave"
    moved = tmp_path / "cave-elsewhere"
    cave.rename(moved)
    cave.symlink_to(moved)

    result = run_cave("check")

    assert result.code == 1
    assert (
        "The copy of the state for the configuration check could not be made: "
        f"{cave} is a symbolic link or not a directory; a link is not followed" in result.err
    )
    assert "left from an earlier" not in result.err
    assert "sudo rm" not in result.err
    assert not fake_runner.ran(*CHECK)
    assert not (moved / "check").exists()


@pytest.mark.parametrize("for_check", [True, False], ids=["check", "update"])
def test_a_stand_in_is_not_made_through_a_linked_directory(
    initialised, ctx, tmp_path, monkeypatch, for_check
):
    """The stand-in itself is made from its directory's descriptor, as the rest of the copy:
    once the directory that holds it is a link, nothing is made there."""
    folder = precheck.check_dir(ctx) if for_check else precheck.precheck_dir(ctx)
    folder.parent.mkdir(mode=0o755, exist_ok=True)
    place = tmp_path / "elsewhere"
    place.mkdir()
    (place / "keep").write_text("not of the copy\n")
    real = precheck.remove_stand_in
    calls: list[Path] = []

    def remove(path, data):
        real(path, data)
        calls.append(path)
        if len(calls) == 1:  # the one left behind is gone; the stand-in is made next
            directory = folder.parent
            directory.rename(directory.with_name(f"{directory.name}.moved"))
            directory.symlink_to(place)

    monkeypatch.setattr(precheck, "remove_stand_in", remove)
    ctx.err = io.StringIO()

    with pytest.raises(nofollow.NotRegularFile), precheck.config_copy(ctx, for_check=for_check):
        pytest.fail("no copy is made")

    assert os.listdir(place) == ["keep"]
