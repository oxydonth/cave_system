"""``cave update``: the new release's ``check_config`` runs on a copy of the state (issue #168).

``check_config`` loads Home Assistant's registries, and a newer Home Assistant migrates a stored
file it reads and writes it back. The check's one-off container gets a stand-in state directory
(``CAVE_DATA``) with a copy of ``/config``, never the live one, and the copy is gone afterwards,
whatever the outcome (``ops/cave_ops/commands/_update_precheck.py``).
"""

from __future__ import annotations

import os
import shutil
import stat
from pathlib import Path

import pytest

from cave_ops.commands import _update_precheck as precheck
from cave_ops.commands import update

NEW = "v2026.11.15.1"
MIGRATED = '{"version": 1, "minor_version": 9, "key": "core.area_registry"}\n'
LEFT_OUT = (
    "home-assistant_v2.db",
    "home-assistant_v2.db-wal",
    "home-assistant_v2.db-shm",
    "home-assistant.log",
    "home-assistant.log.1",
    "backups/one.tar",
)


def precheck_dir(server) -> Path:
    return server.data / ".cave/ops/precheck"


def check_config_calls(server):
    return [
        call
        for call in server.runner.fake.calls
        if call.args[:2] == ("docker", "compose") and "check_config" in call.args
    ]


def stand_in(server) -> Path:
    """The ``CAVE_DATA`` of the check now running: the last call recorded is the check's."""
    return Path(server.runner.fake.calls[-1].env["CAVE_DATA"])


def files_with_modes(path: Path) -> dict[str, tuple[bytes, int]]:
    return {
        str(p.relative_to(path)): (p.read_bytes(), stat.S_IMODE(p.stat().st_mode))
        for p in sorted(path.rglob("*"))
        if p.is_file() and not p.is_symlink()
    }


def write_left_out(server) -> None:
    for name in LEFT_OUT:
        path = server.data / "homeassistant" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"{name}: large, and not read by check_config\n")


def migrate(server):
    """``before["check_config"]``: what a newer Home Assistant's check does to the ``/config`` it
    is given, as in issue #168: it writes a registry back in its own format."""

    def write(release):
        registry = stand_in(server) / "homeassistant/.storage/core.area_registry"
        registry.write_text(MIGRATED)

    return write


# ------------------------------------------------------------------------- what is mounted
def test_the_check_never_gets_the_live_state_directory(server, run_cave):
    server.release(NEW)

    assert run_cave("update").code == 0

    (call,) = check_config_calls(server)
    assert call.env["CAVE_DATA"] == str(precheck_dir(server))
    live = (str(server.data), str(server.data / "homeassistant"))
    assert not [word for word in call.args if word.startswith(live)]
    assert not [value for value in call.env.values() if value in live]


def test_the_check_gets_a_copy_of_config_with_its_modes_without_the_database(server, run_cave):
    write_left_out(server)
    live = server.data / "homeassistant"
    seen: dict[str, object] = {}

    def look(release):
        copy = stand_in(server) / "homeassistant"
        seen["files"] = files_with_modes(copy)
        seen["live"] = files_with_modes(live)
        seen["mode"] = stat.S_IMODE(copy.stat().st_mode)
        seen["mounts"] = [(stand_in(server) / mount).is_dir() for mount in precheck.UPDATE_MOUNTS]

    server.stack.before["check_config"] = look
    server.release(NEW)

    assert run_cave("update").code == 0

    live_files = seen["live"]
    assert isinstance(live_files, dict)
    expected = {name: content for name, content in live_files.items() if name not in LEFT_OUT}
    assert seen["files"] == expected
    assert ".storage/core.config_entries" in expected
    assert expected[".storage/core.config_entries"][1] == 0o600
    assert ".cave/token" in expected
    assert seen["mode"] == stat.S_IMODE(live.stat().st_mode)
    assert seen["mounts"] == [True, True]
    # The live files left out are still there, untouched.
    for name in LEFT_OUT:
        assert (live / name).is_file()


# ------------------------------------------------------------------- the live state unchanged
def test_a_check_that_writes_what_it_reads_changes_nothing_in_the_live_state(
    server, run_cave, state_tree
):
    registry = server.data / "homeassistant/.storage/core.area_registry"
    registry.write_text('{"version": 1, "minor_version": 8, "key": "core.area_registry"}\n')
    before = state_tree(server.data)
    server.stack.before["check_config"] = migrate(server)
    server.stack.fail["check_config"] = 1  # and then it refuses the configuration
    server.release(NEW)

    result = run_cave("update")

    assert result.code == update.NOT_UPDATED
    assert "its Home Assistant rejects the configuration" in result.err + result.out
    assert state_tree(server.data) == before
    assert not precheck_dir(server).exists()


# ------------------------------------------------------------------- the copy is removed
def test_the_copy_is_gone_after_an_install(server, run_cave):
    server.release(NEW)
    made: list[bool] = []
    server.stack.before["check_config"] = lambda release: made.append(precheck_dir(server).is_dir())

    assert run_cave("update").code == 0

    assert made == [True]
    assert not precheck_dir(server).exists()


@pytest.mark.parametrize(
    ("status", "outcome"),
    [(1, "rejects the configuration"), (125, "could not run")],
    ids=["refused", "error"],
)
def test_the_copy_is_gone_after_a_refusal_or_an_error(server, run_cave, status, outcome):
    server.stack.fail["check_config"] = status
    server.release(NEW)

    result = run_cave("update")

    assert result.code == update.NOT_UPDATED
    assert outcome in result.err + result.out
    assert not precheck_dir(server).exists()
    assert server.stack.running == "v2026.11.14.1"


@pytest.mark.parametrize(
    ("signal", "code"), [(SystemExit(143), 143), (KeyboardInterrupt(), 130)], ids=["SIGTERM", "^C"]
)
def test_the_copy_is_gone_after_an_interrupt(server, run_cave, signal, code):
    def stop(release):
        assert precheck_dir(server).is_dir()
        raise signal

    server.stack.before["check_config"] = stop
    server.release(NEW)

    assert run_cave("update").code == code

    assert not precheck_dir(server).exists()
    assert server.stack.running == "v2026.11.14.1"


def test_a_copy_left_by_a_kill_is_removed_by_the_next_update(server, run_cave):
    # SIGKILL or a power cut during the check: no `finally` ran.
    leftover = precheck_dir(server) / "homeassistant/.storage/core.config_entries"
    leftover.parent.mkdir(parents=True)
    leftover.write_text("a copy of the state\n")
    server.stack.fail["pull"] = 1  # the next run ends before it makes a copy of its own
    server.release(NEW)

    assert run_cave("update").code == update.NOT_UPDATED

    assert ("check_config", NEW) not in server.stack.ops
    assert not precheck_dir(server).exists()


def test_a_copy_that_cannot_be_made_refuses_the_update_and_is_not_remembered(
    server, run_cave, state_tree
):
    if os.geteuid() == 0:
        pytest.skip("root reads a file of mode 000")
    before = state_tree(server.data)
    unreadable = server.data / "homeassistant/.storage/core.config_entries"
    unreadable.chmod(0)
    server.release(NEW)

    try:
        result = run_cave("update")
    finally:
        unreadable.chmod(0o600)

    assert result.code == update.NOT_UPDATED
    assert "the copy of the state for the configuration check could not be made" in (
        result.err + result.out
    )
    assert ("check_config", NEW) not in server.stack.ops
    assert not precheck_dir(server).exists()
    assert NEW not in server.record()["failed"]
    assert state_tree(server.data) == before
    assert server.stack.running == "v2026.11.14.1"


# ------------------------------------------------------------------- Home Assistant writing
def test_a_file_that_disappears_while_it_is_copied_is_skipped(monkeypatch, ctx):
    live = ctx.paths.ha_config
    precheck.precheck_dir(ctx).parent.mkdir(parents=True, exist_ok=True)
    (live / ".storage/core.restore_state.tmp").write_text("being written\n")
    real = shutil.copy2

    def renamed_away(source, target, **kwargs):
        if Path(source).name == "core.restore_state.tmp":
            Path(source).unlink()  # Home Assistant renamed it into place meanwhile
        return real(source, target, **kwargs)

    monkeypatch.setattr(precheck.shutil, "copy2", renamed_away)

    with precheck.config_copy(ctx) as folder:
        copied = folder / "homeassistant/.storage"
        assert (copied / "core.config_entries").is_file()
        assert not (copied / "core.restore_state.tmp").exists()

    assert not folder.exists()
