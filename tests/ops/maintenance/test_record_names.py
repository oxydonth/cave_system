"""The update record and the restore marker name snapshots and directories only by plain names.

``update`` writes into the record only the name ``take_snapshot`` gave, and ``restore`` into its
marker only the names it gave the directory and the copy of ``.env`` that keep the state from
before; only root writes either. A value of another form means a damaged file, which is then
read as one that could not be read (``… could not be read (<place> is not …)``): nothing it
names is read, put back, renamed or removed. A snapshot of the record's name is used only when
it is a directory in the snapshot directory itself, and the same holds for the marker's
directory and copy of ``.env``.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from cave_ops.commands import _archives, _record_names, _server, _update_state, restore
from cave_ops.errors import CaveError

GOOD = "0123456789abcdef0123456789abcdef01234567"
OTHER = "fedcba9876543210fedcba9876543210fedcba98"
OLD = "v2026.11.14.1"
NEW = "v2026.11.15.1"
SNAPSHOT = f"0001-{OLD}-to-{NEW}"
ASIDE = "before-restore-20261122T210000Z"

NOT_PLAIN_NAMES = [
    "..",
    ".",
    "../x",
    "../../outside",
    "/etc",
    "/srv/outside",
    "a/b",
    "",
    " ",
    "\n",
    None,
    1,
    ["x"],
    {"name": "x"},
]
"""Not one plain name of a directory, whatever the form a place asks for."""
NOT_SNAPSHOTS = [
    *[value for value in NOT_PLAIN_NAMES if value is not None],  # None: no snapshot (yet)
    "0001-x/../../outside",
    "0001-x/y",
    "0001-",
    "1-x",
    "00001-x",
    "x-0001",
    "snapshot",
    "0001-a b",
    f"{SNAPSHOT}\n",
    f" {SNAPSHOT}",
    "0001-" + "x" * 81,
    ASIDE,
]
NOT_ASIDES = [
    *[value for value in NOT_PLAIN_NAMES if value is not None],  # None: an earlier version's
    "before-restore-x",
    "before-restore-",
    f"{ASIDE}/../../outside",
    f"{ASIDE}-",
    f"{ASIDE}-x",
    f"{ASIDE}\n",
    "before-restore-2026-11-22",
    SNAPSHOT,
]
NOT_ENV_BACKUPS = [
    *[value for value in NOT_PLAIN_NAMES if value is not None],  # None: .env was not replaced
    ".env",
    "../.env",
    "/etc/passwd",
    ASIDE,
    f".env.{ASIDE}/../x",
    ".env.before-restore-x",
]

NOT_STATE_ENTRIES = [
    "",
    ".",
    "..",
    "../outside",
    "../../outside",
    "/srv/outside",
    "homeassistant/../../outside",
    "homeassistant/x",
    ".cave",
    ".cave/",
    ".cave/.",
    ".cave/..",
    ".cave/../outside",
    ".cave/a/b",
    "a\x00b",
    ".cave/ops",
    ".cave/lock",
    ".cave/stopped.json",
    ".cave/watch.json",
    ".cave/dashboard.json",
    ".cave/backup.json",
    ".cave/update",
    ".cave/check",
    ".cave/.stopped.json.tmp",
    None,
    1,
    ["homeassistant"],
]
"""Not a state entry as ``_server.state_entries`` names it: the commands' own records in
``.cave`` are none either."""


def switch(**changes: Any) -> dict[str, Any]:
    """A switch as ``update`` records it after taking the snapshot."""
    return {
        "phase": _update_state.SWITCHING,
        "from_commit": GOOD,
        "from_label": OLD,
        "to_release": NEW,
        "to_commit": OTHER,
        "snapshot": SNAPSHOT,
        **changes,
    }


def write_record(ctx: Any, raw: Any) -> None:
    path = _update_state.state_file(ctx)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(raw), encoding="utf-8")


def marker_path(ctx: Any) -> Path:
    return _server.ops_dir(ctx) / _server.RESTORE_MARKER


def write_marker(ctx: Any, **changes: Any) -> dict[str, Any]:
    """A marker as ``restore`` writes it for a restore that stopped half-way."""
    series = {
        "archive": "/var/backups/cave/cave-backup-x.tar.gz",
        "aside": ASIDE,
        "original_entries": ["homeassistant", "mosquitto"],
        "env_backup": f".env.{ASIDE}",
        "superseded_update": None,
        **changes,
    }
    path = marker_path(ctx)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(series), encoding="utf-8")
    return series


# ----------------------------------------------------------------- what touches a directory
_WATCHED: list[Path] = []
_TOUCHED: list[tuple[str, str]] = []
_HOOKED: list[bool] = []


def _audit(event: str, args: tuple[Any, ...]) -> None:
    if not _WATCHED:
        return
    for arg in args:
        if isinstance(arg, (str, bytes, os.PathLike)):
            path = os.path.abspath(os.fsdecode(arg))
            if any(path == str(top) or path.startswith(f"{top}{os.sep}") for top in _WATCHED):
                _TOUCHED.append((event, path))


@pytest.fixture
def touched() -> Iterator[Any]:
    """``touched.watch(path)``; then ``touched.events``: what was opened, listed, renamed,
    removed or changed below that path, by Python's audit events, the path taken as written
    (``..`` resolved, links not). Python cannot remove an audit hook, so one is added once per
    process and does nothing while nothing is watched."""
    if not _HOOKED:
        sys.addaudithook(_audit)
        _HOOKED.append(True)

    class Touched:
        events = _TOUCHED

        @staticmethod
        def watch(path: Path) -> None:
            _WATCHED.append(Path(os.path.abspath(path)))

    yield Touched
    _WATCHED.clear()
    _TOUCHED.clear()


def tree(top: Path) -> dict[str, bytes | None]:
    """Every path below ``top`` with its content (``None`` for a directory)."""
    found: dict[str, bytes | None] = {}
    for current, dirs, files in os.walk(top):
        for name in dirs:
            found[os.path.relpath(Path(current) / name, top)] = None
        for name in files:
            found[os.path.relpath(Path(current) / name, top)] = (Path(current) / name).read_bytes()
    return found


def snapshot_like(directory: Path) -> None:
    """A directory that a snapshot's code would put back: its manifest and one entry."""
    (directory / "data" / "homeassistant").mkdir(parents=True)
    (directory / "data" / "homeassistant" / "kept.txt").write_text("not a snapshot of cave\n")
    manifest = {"entries": ["homeassistant"], "copied": ["homeassistant"], "label": "x"}
    (directory / "snapshot.json").write_text(json.dumps(manifest))


# ---------------------------------------------------------------------- the record's snapshot
@pytest.mark.parametrize("name", [SNAPSHOT, "0042-x", "9999-a.b_c-d", None])
def test_a_snapshot_named_as_the_update_names_it_is_read_as_it_is(ctx, name):
    write_record(ctx, {"switch": switch(snapshot=name), "failed": {}})

    loaded = _update_state.load(ctx)

    assert loaded.problem is None
    assert loaded.switch is not None
    assert loaded.switch.snapshot == name


def test_the_name_take_snapshot_makes_is_one_the_record_may_hold(server, ctx):
    name = _update_state.take_snapshot(ctx, "../v2026.11.14.1 / ../..-to-v2026.11.15.1")
    write_record(ctx, {"switch": switch(snapshot=name), "failed": {}})

    assert _record_names.matches(_record_names.SNAPSHOT, name)
    assert _update_state.load(ctx).switch is not None
    assert _update_state.snapshot_path(ctx, name) == _update_state.snapshots_dir(ctx) / name


@pytest.mark.parametrize("name", NOT_SNAPSHOTS, ids=repr)
def test_a_snapshot_name_of_another_form_makes_the_record_unreadable(ctx, name):
    write_record(
        ctx,
        {
            "switch": switch(snapshot=name),
            "failed": {},
            "previous": {"release": OLD, "commit": GOOD},
        },
    )

    loaded = _update_state.load(ctx)

    assert loaded.problem is not None
    assert "(switch.snapshot is not the name of a snapshot); starting afresh" in loaded.problem
    assert loaded.switch is None
    assert loaded.previous is None
    assert _update_state.snapshot_path(ctx, name) is None


@pytest.mark.parametrize("raw", [[], "x", 1, None], ids=repr)
def test_a_record_that_is_not_one_object_is_unreadable(ctx, raw):
    write_record(ctx, raw)

    loaded = _update_state.load(ctx)

    assert loaded.problem is not None
    assert "(it is not one JSON object); starting afresh" in loaded.problem


def test_a_snapshot_is_only_a_directory_in_the_snapshot_directory_itself(server, ctx, tmp_path):
    """A link of a snapshot's name there is no snapshot: nothing behind it is read, put back or
    removed; the link itself goes as a used-up snapshot does."""
    outside = tmp_path / "elsewhere"
    snapshot_like(outside)
    before = tree(outside)
    folder = _update_state.snapshots_dir(ctx)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "0007-link").symlink_to(outside)
    (folder / "0008-file").write_text("{}")

    for name in ("0007-link", "0008-file", "0009-missing"):
        assert _update_state.snapshot_path(ctx, name) is None
        assert _update_state.snapshot_put_back(ctx, name) is True  # as a used-up snapshot
        assert _update_state.holds_nothing(ctx, name) is False
        with pytest.raises(FileNotFoundError):
            _update_state.restore_snapshot(ctx, name)
    _update_state.discard_after_restore(ctx, "0007-link")

    assert not os.path.lexists(folder / "0007-link")
    assert tree(outside) == before


@pytest.mark.parametrize("name", ["..", "../elsewhere", "0001-x/../../elsewhere"])
def test_a_snapshot_is_used_and_removed_only_by_a_plain_name(server, ctx, tmp_path, name):
    ops = _server.ops_dir(ctx)
    (ops / "snapshots").mkdir(parents=True, exist_ok=True)
    (ops / "elsewhere").mkdir()
    (ops / "elsewhere" / "kept.txt").write_text("kept\n")

    # A directory is there under each of these names, but none is a snapshot.
    assert _update_state.snapshot_path(ctx, name) is None
    assert _update_state.snapshot_put_back(ctx, name) is True
    with pytest.raises(FileNotFoundError):
        _update_state.restore_snapshot(ctx, name)
    _update_state.discard_after_restore(ctx, name)

    assert (ops / "snapshots").is_dir()
    assert (ops / "elsewhere" / "kept.txt").read_text() == "kept\n"


# ------------------------------------------------------------------ the snapshot's manifest
def test_the_manifest_take_snapshot_writes_is_read_as_it_is(server, ctx):
    name = _update_state.take_snapshot(ctx, "some", ["homeassistant"])

    entries, copied = _update_state.read_manifest(_update_state.snapshots_dir(ctx) / name)

    assert entries == _server.state_entries(server.data)
    assert copied == ["homeassistant"]
    assert any(entry.startswith(".cave/") for entry in entries)


@pytest.mark.parametrize("place", ["entries", "copied"])
@pytest.mark.parametrize("entry", NOT_STATE_ENTRIES, ids=repr)
def test_a_manifest_entry_of_another_form_makes_the_snapshot_unreadable(
    server, ctx, place, entry, state_tree
):
    """Such a snapshot is not put back, and nothing it names is read or moved."""
    name = _update_state.take_snapshot(ctx, "some")
    source = _update_state.snapshots_dir(ctx) / name
    manifest = json.loads((source / "snapshot.json").read_text())
    manifest[place].append(entry)
    (source / "snapshot.json").write_text(json.dumps(manifest))
    before = state_tree(server.data)
    held = tree(source)

    with pytest.raises(ValueError, match=re.escape(f"could not be read ({place}[")):
        _update_state.read_manifest(source)
    assert _update_state.snapshot_put_back(ctx, name) is False
    assert _update_state.holds_nothing(ctx, name) is False
    with pytest.raises(ValueError, match="is not the name of a state entry"):
        _update_state.restore_snapshot(ctx, name)

    assert state_tree(server.data) == before
    assert tree(source) == held


@pytest.mark.parametrize(
    ("manifest", "says"),
    [
        ([], "it is not one JSON object"),
        ({"copied": []}, "entries is not a list of state entries"),
        ({"entries": "homeassistant"}, "entries is not a list of state entries"),
        ({"entries": ["homeassistant"], "copied": None}, "copied is not a list of state entries"),
    ],
    ids=repr,
)
def test_a_manifest_of_another_shape_makes_the_snapshot_unreadable(server, ctx, manifest, says):
    name = _update_state.take_snapshot(ctx, "some")
    source = _update_state.snapshots_dir(ctx) / name
    (source / "snapshot.json").write_text(json.dumps(manifest))

    with pytest.raises(ValueError, match=re.escape(f"({says})")):
        _update_state.read_manifest(source)
    assert _update_state.snapshot_put_back(ctx, name) is False


# ----------------------------------------------------------------------- the restore marker
def test_a_marker_as_restore_writes_it_is_read_as_it_is(ctx):
    series = write_marker(
        ctx, aside=f"{ASIDE}-2", env_backup=f".env.{ASIDE}-3", superseded_update=switch()
    )

    assert _server.read_restore_marker(marker_path(ctx)) == series
    assert _server.restore_in_progress(ctx) == series["archive"]


@pytest.mark.parametrize(
    ("place", "value", "says"),
    [
        *[
            ("aside", value, "aside is not the name of a before-restore directory")
            for value in NOT_ASIDES
        ],
        *[
            ("env_backup", value, "env_backup is not the name of a copy of .env from before")
            for value in NOT_ENV_BACKUPS
        ],
        *[
            ("original_entries", [value], "original_entries[0] is not the name of a state entry")
            for value in NOT_STATE_ENTRIES
        ],
        ("original_entries", "homeassistant", "original_entries is not a list of state entries"),
        ("original_entries", None, "original_entries is not a list of state entries"),
        ("superseded_update", "x", "superseded_update is not an update in flight"),
        ("superseded_update", [], "superseded_update is not an update in flight"),
    ],
    ids=repr,
)
def test_a_name_of_another_form_makes_the_marker_unreadable(ctx, place, value, says):
    write_marker(ctx, **{place: value}, start_owed=True)

    series = _server.read_restore_marker(marker_path(ctx))

    assert series is not None
    assert list(series) == ["problem"]
    assert f"could not be read ({says}" in series["problem"]
    # Unreadable, it is a restore that stopped half-way: the guards refuse, and no start is owed.
    assert _server.restore_in_progress(ctx) == "an archive"
    assert _server.restore_start_owed(ctx) is None
    assert _update_state.maintenance_pending(ctx) is not None


@pytest.mark.parametrize(
    ("changes", "says"),
    [
        ({"snapshot": "../../outside"}, "superseded_update.snapshot is not the name of a snapshot"),
        ({"snapshot": "/outside"}, "superseded_update.snapshot is not the name of a snapshot"),
        ({"from_commit": "--orphan=x"}, "superseded_update.from_commit is not a full commit hash"),
        ({"to_commit": None}, "superseded_update.to_commit is not a full commit hash"),
    ],
    ids=repr,
)
def test_an_undo_never_puts_an_unreadable_update_back_in_flight(ctx, changes, says):
    """``complete_undo`` writes the update a restore superseded back into the record: one with a
    value of another form stays where it is, with its marker, and the record is not written."""
    write_marker(ctx, superseded_update=switch(**changes), undone=True, no_start=False)
    before = marker_path(ctx).read_bytes()
    record = _update_state.state_file(ctx)
    record_before = record.read_bytes() if record.exists() else None

    assert _update_state.complete_undo(ctx) is False

    assert marker_path(ctx).read_bytes() == before
    assert (record.read_bytes() if record.exists() else None) == record_before
    problem = _server.read_restore_marker(marker_path(ctx))
    assert problem is not None
    assert says in problem["problem"]


# ---------------------------------------------------------------------- the whole commands
def interrupted_switch(server: Any, run_cave: Any, killed: Any) -> None:
    """An update killed after its snapshot and checkout, before the new release started."""
    server.release(NEW)

    def die(release: str | None) -> None:
        if release == NEW:
            raise killed

    server.stack.before["up"] = die
    with pytest.raises(killed):
        run_cave("update")
    server.stack.before.clear()
    assert server.record()["switch"]["snapshot"] == SNAPSHOT


@pytest.mark.parametrize("where", ["beside", "absolute", "through"])
def test_a_recovery_reads_renames_and_removes_nothing_a_bad_snapshot_name_names(
    server, run_cave, ctx, killed, touched, tmp_path, where
):
    interrupted_switch(server, run_cave, killed)
    # Outside the state directory, which other steps (the check of its owners) walk as a whole.
    outside = tmp_path / "outside"
    folder = _update_state.snapshots_dir(ctx)
    name = {
        "beside": os.path.relpath(outside, folder),
        "absolute": str(outside),
        "through": f"{SNAPSHOT}/{os.path.relpath(outside, folder / SNAPSHOT)}",
    }[where]
    snapshot_like(outside)
    before = tree(outside)
    snapshots_before = tree(_update_state.snapshots_dir(ctx))
    record = server.record()
    record["switch"]["snapshot"] = name
    write_record(ctx, record)
    touched.watch(outside)

    result = run_cave("update", "--recover")

    assert "(switch.snapshot is not the name of a snapshot); starting afresh" in result.err
    assert touched.events == []
    assert tree(outside) == before
    # The update's own snapshot is not touched either: the record that named it was unreadable.
    assert tree(_update_state.snapshots_dir(ctx)) == snapshots_before


def test_a_recovery_takes_a_link_in_the_snapshot_directory_for_no_snapshot(
    server, run_cave, ctx, killed, touched, tmp_path
):
    interrupted_switch(server, run_cave, killed)
    outside = tmp_path / "outside"
    snapshot_like(outside)
    before = tree(outside)
    link = _update_state.snapshots_dir(ctx) / "0002-link"
    link.symlink_to(outside)
    record = server.record()
    record["switch"]["snapshot"] = link.name
    write_record(ctx, record)
    touched.watch(outside)
    touched.watch(link)

    run_cave("update", "--recover")

    # Only the link itself was removed, as a used-up snapshot; nothing was read through it.
    assert [path for _, path in touched.events] == [str(link)]
    assert not os.path.lexists(link)
    assert tree(outside) == before
    assert server.record()["switch"] is None


def test_a_recovery_moves_nothing_a_manifest_entry_of_another_form_names(
    server, run_cave, ctx, killed, touched
):
    """The update's own snapshot, whose manifest also names a directory beside ``CAVE_DATA``:
    the way back does not put it back, says why, and keeps the update in flight."""
    interrupted_switch(server, run_cave, killed)
    source = _update_state.snapshots_dir(ctx) / SNAPSHOT
    outside = server.data.parent / "outside"
    outside.mkdir()
    (outside / "kept.txt").write_text("kept\n")
    entry = os.path.relpath(outside, server.data)
    # Where the snapshot's ``data/`` would hold it, and where ``discard/`` would take it.
    beside = Path(os.path.normpath(source / "data" / entry))
    beside.mkdir(parents=True)
    (beside / "other.txt").write_text("other\n")
    manifest = json.loads((source / "snapshot.json").read_text())
    manifest["entries"].append(entry)
    manifest["copied"].append(entry)
    (source / "snapshot.json").write_text(json.dumps(manifest))
    before, held = tree(outside), tree(beside)
    # ``beside`` is inside the state directory, which the check of its owners walks as a whole;
    # that it stays as it was shows that nothing was moved out of it.
    touched.watch(outside)
    touched.watch(Path(os.path.normpath(_server.ops_dir(ctx) / "discard" / entry)))

    result = run_cave("update", "--recover")

    assert touched.events == []
    assert tree(outside) == before
    assert tree(beside) == held
    assert f"the snapshot {SNAPSHOT} could not be put back" in result.err
    assert "(entries[" in result.err
    assert "is not the name of a state entry" in result.err
    assert server.record()["switch"] is not None, "the way back is to be tried again"


# ------------------------------------------------------------ the commands' own directories
def own_directory(ctx: Any, which: str) -> Path:
    ops = _server.ops_dir(ctx)
    return {
        "ops": ops,
        "snapshots": ops / "snapshots",
        "discard": ops / "discard",
        "data": ops / "snapshots" / SNAPSHOT / "data",
    }[which]


def test_the_directories_as_a_server_has_them_are_accepted(server, ctx):
    """``.cave/ops`` 0755, ``snapshots``, ``taken``, ``discard`` and a snapshot's ``data``
    0700, all of the user who runs the command (root on a server)."""
    _update_state.take_snapshot(ctx, "some")
    ops = _server.ops_dir(ctx)
    (ops / "taken").mkdir(mode=0o700)
    (ops / "discard").mkdir(mode=0o700)
    ops.chmod(0o755)
    for path in (ops / "snapshots", ops / "taken", ops / "discard"):
        path.chmod(0o700)

    _server.require_own_ops(ctx)


def test_ops_is_made_without_write_permission_for_others_whatever_the_umask(server, ctx):
    ops = _server.ops_dir(ctx)
    _server.remove(ops)
    umask = os.umask(0)
    try:
        _server.require_own_ops(ctx)
    finally:
        os.umask(umask)

    assert ops.is_dir()
    assert ops.stat().st_mode & 0o777 == 0o755


def interrupted_with(
    server: Any, run_cave: Any, ctx: Any, killed: Any, tmp_path: Path, which: str
) -> Path:
    """An interrupted switch whose directory ``which`` is a link to ``outside``, which holds what
    the directory held (or, for ``discard``, which no switch has yet, a file of its own)."""
    interrupted_switch(server, run_cave, killed)
    path = own_directory(ctx, which)
    outside = tmp_path / "outside"
    if path.exists():
        path.rename(outside)
    else:
        (outside / "homeassistant").mkdir(parents=True)
        (outside / "homeassistant" / "kept.txt").write_text("kept\n")
    path.symlink_to(outside)
    return outside


@pytest.mark.parametrize("which", ["ops", "snapshots", "discard", "data"])
@pytest.mark.parametrize("command", [("update", "--recover"), ("update",), ("backup",)])
def test_a_command_refuses_a_directory_of_ops_that_is_a_link(
    server, run_cave, ctx, killed, touched, tmp_path, which, command
):
    outside = interrupted_with(server, run_cave, ctx, killed, tmp_path, which)
    before = tree(outside)
    state_before = tree(server.data / "homeassistant")
    touched.watch(outside)
    server.stack.ops.clear()

    result = run_cave(*command)

    assert result.code == 1
    assert f"{own_directory(ctx, which)} is a symbolic link" in result.err
    assert "Nothing was changed." in result.err
    assert touched.events == []
    assert tree(outside) == before
    assert tree(server.data / "homeassistant") == state_before
    assert server.stack.ops == [], "the stack was stopped or started"


@pytest.mark.parametrize("which", ["ops", "snapshots", "discard", "data"])
def test_a_restore_refuses_a_directory_of_ops_that_is_a_link(
    server, run_cave, ctx, killed, touched, tmp_path, which
):
    outside = interrupted_with(server, run_cave, ctx, killed, tmp_path, which)
    before = tree(outside)
    touched.watch(outside)
    server.stack.ops.clear()

    result = run_cave("restore", "--undo")

    assert result.code == 1
    assert f"{own_directory(ctx, which)} is a symbolic link" in result.err
    assert touched.events == []
    assert tree(outside) == before
    assert server.stack.ops == []


@pytest.mark.parametrize("which", ["ops", "snapshots", "discard", "data"])
@pytest.mark.parametrize(
    ("change", "says"),
    [
        ("owner", "belongs to uid"),
        ("group", "can be written by its group or others (mode 0775)"),
        ("others", "can be written by its group or others (mode 0757)"),
    ],
)
def test_a_command_refuses_a_directory_of_ops_of_another_owner_or_writable_by_others(
    server, run_cave, ctx, killed, monkeypatch, which, change, says
):
    """Tests cannot give a directory to another user: its owner is changed where cave reads it,
    and cave runs as root would (which skips the check that every file is the user's own)."""
    interrupted_switch(server, run_cave, killed)
    path = own_directory(ctx, which)
    path.mkdir(mode=0o700, exist_ok=True)
    if change == "owner":
        monkeypatch.setattr(_server, "is_root", lambda: True)
        real_lstat = Path.lstat

        def lstat(self: Path) -> os.stat_result:
            info = real_lstat(self)
            if self != path:
                return info
            fields = list(info)
            fields[4] = info.st_uid + 1
            return os.stat_result(fields)

        monkeypatch.setattr(Path, "lstat", lstat)
    else:
        path.chmod(0o775 if change == "group" else 0o757)
    record_before = server.record()
    snapshot_before = tree(_update_state.snapshots_dir(ctx))
    server.stack.ops.clear()

    result = run_cave("update", "--recover")

    assert result.code == 1
    assert f"{path} {says}" in result.err
    assert server.record() == record_before
    assert tree(_update_state.snapshots_dir(ctx)) == snapshot_before
    assert server.stack.ops == []


def test_a_command_refuses_a_cave_directory_that_is_a_link(
    server, run_cave, ctx, killed, touched, tmp_path
):
    """``.cave`` itself, in which ``ops`` lies: the commands refuse it, and so does writing the
    update record."""
    interrupted_switch(server, run_cave, killed)
    cave = server.data / ".cave"
    outside = tmp_path / "outside"
    cave.rename(outside)
    cave.symlink_to(outside)
    before = tree(outside)
    touched.watch(outside)
    server.stack.ops.clear()

    result = run_cave("update", "--recover")

    assert result.code == 1
    assert f"{cave} is a symbolic link; cave uses only the directory itself" in result.err
    with pytest.raises(CaveError, match="is a symbolic link"):
        _update_state.save(ctx, _update_state.UpdateRecord())
    assert touched.events == []
    assert tree(outside) == before
    assert server.stack.ops == []


@pytest.mark.parametrize("which", ["discard", "data"])
def test_the_way_back_looks_again_before_it_puts_a_snapshot_back(
    server, run_cave, ctx, killed, touched, tmp_path, which
):
    """``discard`` or the snapshot's ``data`` becomes a link after the command's first look,
    while the stack stops: the snapshot is not put back, the way back says why and stays in
    flight, and nothing outside is touched."""
    interrupted_switch(server, run_cave, killed)
    path = own_directory(ctx, which)
    outside = tmp_path / "outside"
    if which == "data":
        path.rename(outside)
    else:
        (outside / "homeassistant").mkdir(parents=True)
        (outside / "homeassistant" / "kept.txt").write_text("kept\n")
    before = tree(outside)

    def swap(release: str | None) -> None:
        if which == "discard" and not os.path.islink(path):
            path.rmdir()  # made, and still empty, when the first look found that it can be
        if not os.path.lexists(path):
            path.symlink_to(outside)
            touched.watch(outside)

    server.stack.before["down"] = swap

    result = run_cave("update", "--recover")

    assert os.path.islink(path), "the link was not made in time"
    assert f"the snapshot {SNAPSHOT} could not be put back" in result.err
    assert f"{path} is a symbolic link" in result.err
    assert touched.events == []
    assert tree(outside) == before
    assert server.record()["switch"] is not None, "the way back is to be tried again"


def test_a_link_where_a_directory_is_to_be_made_is_refused(server, ctx, tmp_path, touched):
    outside = tmp_path / "outside"
    outside.mkdir()
    folder = _update_state.snapshots_dir(ctx)
    folder.parent.mkdir(mode=0o755, exist_ok=True)
    folder.symlink_to(outside)
    touched.watch(outside)

    with pytest.raises(CaveError, match="is a symbolic link"):
        _update_state.take_snapshot(ctx, "some")

    assert touched.events == []
    assert list(outside.iterdir()) == []


def _undo_refused(server: Any, result: Any) -> None:
    assert result.code == 1
    assert "cannot be undone automatically" in result.err
    assert "Nothing was changed." in result.err
    assert server.stack.ops == [], "the stack was stopped or started"
    assert server.stack.running == OLD


@pytest.mark.parametrize(
    ("place", "where"),
    [
        ("aside", "beside"),
        ("aside", "absolute"),
        ("aside", "through"),
        ("env_backup", "beside"),
        ("env_backup", "absolute"),
    ],
)
def test_an_undo_reads_renames_and_removes_nothing_a_bad_marker_names(
    server, run_cave, ctx, touched, tmp_path, place, where
):
    ops = _server.ops_dir(ctx)
    # Outside the state directory, which other steps (the check of its owners) walk as a whole.
    outside = tmp_path / "outside"
    snapshot_like(outside)
    (outside / ".env").write_text("CAVE_DATA=/elsewhere\n")
    before = tree(outside)
    env_before = server.root.joinpath(".env").read_bytes()
    # Each name, joined to where the undo looks for it (``ops``, the checkout), is ``outside``.
    name = {
        ("aside", "beside"): os.path.relpath(outside, ops),
        ("aside", "absolute"): str(outside),
        ("aside", "through"): f"{ASIDE}/{os.path.relpath(outside, ops / ASIDE)}",
        ("env_backup", "beside"): os.path.relpath(outside / ".env", server.root),
        ("env_backup", "absolute"): str(outside / ".env"),
    }[(place, where)]
    write_marker(ctx, **{place: name})
    (ops / ASIDE).mkdir()
    touched.watch(outside)
    server.stack.ops.clear()

    result = run_cave("restore", "--undo")

    _undo_refused(server, result)
    assert f"could not be read ({place} is not the name of" in result.err
    assert touched.events == []
    assert tree(outside) == before
    assert server.root.joinpath(".env").read_bytes() == env_before


def test_an_undo_refuses_a_set_aside_directory_that_is_a_link(
    server, run_cave, ctx, touched, tmp_path
):
    outside = tmp_path / "outside"
    snapshot_like(outside)
    before = tree(outside)
    write_marker(ctx)
    (_server.ops_dir(ctx) / ASIDE).symlink_to(outside)
    touched.watch(outside)
    server.stack.ops.clear()

    result = run_cave("restore", "--undo")

    _undo_refused(server, result)
    assert "is not a directory (a symbolic link or a file)" in result.err
    assert touched.events == []
    assert tree(outside) == before


def test_an_undo_puts_back_only_a_copy_of_env_that_is_a_file_of_its_own(
    server, run_cave, ctx, tmp_path, state_tree
):
    """The marker's copy of ``.env`` is a link: the undo puts the state back as always, but
    leaves ``.env`` as it is instead of putting the link in its place."""
    outside = tmp_path / "outside.env"
    outside.write_text("CAVE_DATA=/elsewhere\n")
    env = server.root / ".env"
    env_before = env.read_bytes()
    ops = _server.ops_dir(ctx)
    (ops / ASIDE).mkdir(parents=True)
    write_marker(ctx, original_entries=_server.state_entries(server.data))
    (server.root / f".env.{ASIDE}").symlink_to(outside)

    result = run_cave("restore", "--undo")

    assert result.code == 0, result.err
    assert not env.is_symlink()
    assert env.read_bytes() == env_before
    assert outside.read_text() == "CAVE_DATA=/elsewhere\n"


def test_a_restore_reads_the_marker_again_once_it_holds_the_lock(
    server, run_cave, ctx, tmp_path, monkeypatch
):
    """A marker written between the first look and the lock (by a restore that held the lock
    then) is checked again under the lock, before anything is stopped."""
    backups = tmp_path / "backups"
    ctx.env["CAVE_BACKUP_DIR"] = str(backups)
    assert run_cave("backup").code == 0, "no archive to restore"
    [archive] = [backups / name for name in _archives.archives(backups)]
    real_check = restore._check_release

    def meanwhile(*args: Any, **kwargs: Any) -> None:
        real_check(*args, **kwargs)
        write_marker(ctx, aside="../outside")

    monkeypatch.setattr(restore, "_check_release", meanwhile)
    server.stack.ops.clear()

    result = run_cave("restore", str(archive))

    assert result.code == 1
    assert "(aside is not the name of a before-restore directory)" in result.err
    assert server.stack.ops == []
    assert server.stack.running == OLD


def test_a_restore_refuses_a_marker_it_cannot_continue_before_it_stops_anything(
    server, run_cave, ctx, tmp_path
):
    backups = tmp_path / "backups"
    ctx.env["CAVE_BACKUP_DIR"] = str(backups)
    assert run_cave("backup").code == 0, "no archive to restore"
    [archive] = [backups / name for name in _archives.archives(backups)]
    write_marker(ctx, aside="../outside")
    server.stack.ops.clear()

    result = run_cave("restore", str(archive))

    assert result.code == 1
    assert "a restore stopped half-way here, but" in result.err
    assert "(aside is not the name of a before-restore directory)" in result.err
    assert "Neither a repeat nor --undo can continue it" in result.err
    assert server.stack.ops == []
    assert server.stack.running == OLD


def test_a_name_with_a_trailing_newline_is_no_archive(tmp_path: Path) -> None:
    """An archive is a file whose whole name has the archives' form: one that only begins with
    it, a line break after it included, is not listed, not taken for the newest, and does not
    count for the next name."""
    good = f"{_archives.PREFIX}20261201T010000Z{_archives.SUFFIX}"
    (tmp_path / good).write_bytes(b"")
    (tmp_path / f"{_archives.PREFIX}20261201T020000Z{_archives.SUFFIX}\n").write_bytes(b"")
    (tmp_path / f"{_archives.PREFIX}20261201T010000Z-5{_archives.SUFFIX}\n").write_bytes(b"")
    os.utime(tmp_path / good, (1, 1))

    assert _archives.archives(tmp_path) == [good]
    newest = _archives.newest(tmp_path, time.time())
    assert newest is not None
    assert newest[0] == good
    when = datetime.datetime(2026, 12, 1, 1, 0, tzinfo=datetime.UTC)
    assert _archives.archive_name(tmp_path, when) == (
        f"{_archives.PREFIX}20261201T010000Z-2{_archives.SUFFIX}"
    )
