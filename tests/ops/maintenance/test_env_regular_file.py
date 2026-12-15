"""``cave backup`` and ``cave restore`` read ``.env`` as a regular file, as they read
``compose.override.yaml``: through a descriptor opened without following a link. ``cave down``
reads the record of a stop it may put back (``records.read_stopped``) the same way.

The server is the fake one of ``conftest.py``: real state, Git and archives, Docker faked."""

from __future__ import annotations

import gzip
import json
import os
import stat
import tarfile

import pytest

from .test_backup import archives
from .test_watch import headlines

FIRST = "v2026.11.14.1"
OTHER = b"OTHER_FILE_CONTENT=only-in-the-other-file\n"
NOT_REGULAR = "is not a regular file: it is a symbolic link, which is not followed"


@pytest.fixture
def backups(ctx, tmp_path):
    """``CAVE_BACKUP_DIR`` of the test, as in ``test_backup``."""
    directory = tmp_path / "backups"
    ctx.env["CAVE_BACKUP_DIR"] = str(directory)
    return directory


@pytest.fixture
def other(tmp_path):
    """A file outside the checkout, with content of its own."""
    path = tmp_path / "elsewhere" / "other.env"
    path.parent.mkdir()
    path.write_bytes(OTHER)
    path.chmod(0o600)
    return path


def env_as_link(server, target):
    """Replace the checkout's ``.env`` by a link to ``target``; return the ``.env`` it was."""
    env_file = server.root / ".env"
    was = env_file.read_bytes()
    env_file.unlink()
    env_file.symlink_to(target)
    return was


def everything_in(directory):
    """The bytes of every file below ``directory``, and of every member of every archive there."""
    found = []
    for path in sorted(directory.rglob("*")):
        if path.is_symlink() or not path.is_file():
            continue
        content = path.read_bytes()
        found.append(content)
        if content[:2] == b"\x1f\x8b":
            found.append(gzip.decompress(content))
            with tarfile.open(path) as tar:
                for member in tar.getmembers():
                    if member.isreg():
                        found.append(tar.extractfile(member).read())
    return found


def holds(directory, content):
    return any(content in found for found in everything_in(directory))


# ---------------------------------------------------------------------------------- backup
def test_a_regular_env_is_archived_byte_for_byte_with_its_mode(server, run_cave, backups):
    env_file = server.root / ".env"
    text = env_file.read_bytes() + b"# a line of the owner's own\n"
    env_file.write_bytes(text)
    env_file.chmod(0o600)

    assert run_cave("backup").code == 0

    [archive] = archives(backups)
    with tarfile.open(archive) as tar:
        member = tar.getmember("env")
        assert member.isreg()
        assert member.mode == 0o600
        assert tar.extractfile(member).read() == text


def test_an_env_that_is_a_link_is_not_archived_and_the_backup_fails(
    server, run_cave, backups, ctx, other, notifications, alert_endpoint
):
    ctx.env["CAVE_ALERT_URL"] = alert_endpoint.url
    make_older = run_cave("backup")
    assert make_older.code == 0
    [older] = archives(backups)
    env_as_link(server, other)

    result = run_cave("backup")

    assert result.code == 1
    message = (
        f"The backup failed: {server.root / '.env'} {NOT_REGULAR}. .env is read as a regular "
        "file, as compose.override.yaml is: put the file itself in its place, then run `sudo "
        "./cave backup`. No new archive was written; older ones are kept."
    )
    assert notifications()[-1] == message
    assert message in result.err
    assert headlines(alert_endpoint) == ["backup failed"]
    assert archives(backups) == [older]
    assert sorted(p.name for p in backups.iterdir()) == [older.name]
    assert not holds(backups, OTHER)
    assert other.read_bytes() == OTHER


# --------------------------------------------------------------------------------- restore
def test_a_regular_env_is_kept_byte_for_byte_with_mode_0600(server, run_cave, backups):
    assert run_cave("backup").code == 0
    [archive] = archives(backups)
    env_file = server.root / ".env"
    text = env_file.read_bytes() + b"# written after the backup\n"
    env_file.write_bytes(text)
    env_file.chmod(0o640)

    result = run_cave("restore", str(archive))

    assert result.code == 0, result.err
    [kept] = server.root.glob(".env.before-restore-*")
    assert kept.read_bytes() == text
    assert stat.S_IMODE(kept.stat().st_mode) == 0o600
    assert "No copy of the .env from before was kept" not in result.out + result.err


@pytest.mark.parametrize("data", [False, True], ids=["CAVE_DATA from .env", "--data"])
def test_an_env_that_is_a_link_is_refused_before_anything_changes(
    server, run_cave, backups, other, state_tree, data
):
    assert run_cave("backup").code == 0
    [archive] = archives(backups)
    env_as_link(server, other)
    before = state_tree(server.data)

    extra = ["--data", str(server.data)] if data else []
    result = run_cave("restore", str(archive), *extra)

    assert result.code == 1
    assert result.err == (
        f"cave: {server.root / '.env'} {NOT_REGULAR}. .env is read as a regular file, as "
        "compose.override.yaml is: put the file itself in its place, then run the command again. "
        "Nothing was changed.\n"
    )
    assert server.stack.ops == []
    assert state_tree(server.data) == before
    assert (server.root / ".env").is_symlink()
    assert list(server.root.glob(".env.before-restore-*")) == []
    assert not holds(server.root, OTHER)
    assert not holds(server.data, OTHER)
    assert other.read_bytes() == OTHER


def test_an_env_replaced_during_the_restore_by_a_link_is_replaced_without_a_copy(
    server, run_cave, backups, other
):
    """A ``.env`` that is a link where the copy is made is replaced without a copy, and the
    message says so."""
    assert run_cave("backup").code == 0
    [archive] = archives(backups)
    env_file = server.root / ".env"

    def replace_env(release):
        del server.stack.before["down"]
        env_as_link(server, other)

    server.stack.before["down"] = replace_env

    result = run_cave("restore", str(archive))

    assert result.code == 0, result.err
    assert f"No copy of the .env from before was kept ({env_file} {NOT_REGULAR})." in result.out
    assert list(server.root.glob(".env.before-restore-*")) == []
    assert not env_file.is_symlink()
    assert env_file.read_text().count(f"CAVE_DATA={server.data}") == 1
    assert stat.S_IMODE(env_file.stat().st_mode) == 0o600
    assert not holds(server.root, OTHER)
    assert other.read_bytes() == OTHER
    assert server.stack.running == FIRST


def test_an_undo_with_an_env_that_is_a_link_is_refused(
    server, run_cave, backups, other, state_tree
):
    assert run_cave("backup").code == 0
    [archive] = archives(backups)
    server.stack.unhealthy.add(FIRST)
    assert run_cave("restore", str(archive), "--timeout", "10").code == 1
    marker = server.data / ".cave/ops/restore.json"
    recorded = json.loads(marker.read_text())
    assert recorded["started"] is True
    env_as_link(server, other)
    before = state_tree(server.data)
    ops = list(server.stack.ops)

    result = run_cave("restore", "--undo")

    assert result.code == 1
    assert f"{server.root / '.env'} {NOT_REGULAR}." in result.err
    assert "Nothing was changed." in result.err
    assert server.stack.ops == ops
    assert state_tree(server.data) == before
    assert json.loads(marker.read_text()) == recorded
    assert not holds(server.root, OTHER)


# --------------------------------------------------------------------- the record of a stop
def test_a_failed_down_puts_a_regular_record_back_byte_for_byte(server, run_cave, ctx):
    record = ctx.paths.stopped_record
    text = b'{"what": "an earlier stop", "since": "2026-12-01T10:00:00Z", "at": 1}\n'
    record.write_bytes(text)
    server.stack.fail["down"] = 1

    assert run_cave("down").code == 1

    assert record.read_bytes() == text


def test_a_failed_down_takes_a_record_that_is_a_link_as_none(server, run_cave, ctx, other):
    """The record is read as a regular file, as ``.env`` is: a link counts as no record."""
    record = ctx.paths.stopped_record
    record.symlink_to(other)
    server.stack.fail["down"] = 1

    assert run_cave("down").code == 1

    assert not os.path.lexists(record)
    assert not holds(server.data, OTHER)
    assert other.read_bytes() == OTHER
