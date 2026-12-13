"""What ``update`` remembers, and its snapshots of the state directory.

Everything lives in ``CAVE_DATA/.cave/ops/``, which neither a snapshot nor a backup contains, so
restoring one never turns back this record:

``update.json``
    The update in flight (``switch``: written before the stack is stopped, so that a run after
    a kill or a power cut knows what to finish), the releases that failed, the last result and
    the last check. Readable by everyone (``status`` runs as the service user), written
    atomically by root.
``snapshots/NNNN-<from>-to-<to>/``
    ``data/`` (a copy of state entries taken with every service that writes them stopped) and
    ``snapshot.json``: ``entries``, every state entry present when it was taken, and ``copied``,
    those of them that ``data/`` holds. A switch that restarts the whole stack copies every entry;
    one that restarts some services (``_update_plan``) only the entries those services mount,
    while the others keep running and writing their own. A manifest from before work package 47
    has no ``copied``: it copied all its ``entries``. Putting one back puts back what ``data/``
    holds and sets aside every entry that is not among ``entries`` (made since): so the code from
    before work package 47, which knows no ``copied``, puts back a snapshot of some services the
    same way, and leaves the entries of the services that kept running as they are. A snapshot
    is written as ``<name>.partial`` and renamed when complete and on disk, so a directory
    without the suffix is always whole. The last ``KEEP_SNAPSHOTS`` are kept.
``discard/``
    Where the current state entries go while a snapshot is put back; removed afterwards.

A snapshot is put back by renaming, not by copying, so a rollback needs no free space: the
current entries are moved to ``discard/`` and the snapshot's entries into their place, one entry
at a time, each step repeatable after an interruption. The snapshot is used up by that;
``Switch.restored`` records that it was put back.
"""

from __future__ import annotations

import datetime
import json
import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from ..context import Context
from ..records import note_stopped
from . import _server

STATE_FILE = "update.json"
SNAPSHOTS = "snapshots"
KEEP_SNAPSHOTS = 2
PARTIAL = ".partial"

# The phases of an update in flight. See docs/operations.md, "Interrupted updates".
BEFORE_SWITCH = "before-switch"
"""Stopping the stack or taking the snapshot: the checkout and the state are as they were."""
SWITCHING = "switching"
"""The snapshot is complete, or none is needed because the switch restarts nothing; the checkout,
the containers and the state may have changed."""
ROLLING_BACK = "rolling-back"
"""Putting back the snapshot and the previous release."""


def now() -> str:
    return datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%d %H:%M UTC")


@dataclass
class Switch:
    """An update between stopping the stack and its outcome."""

    phase: str
    from_commit: str
    from_label: str
    to_release: str
    to_commit: str
    snapshot: str | None = None
    started: str = field(default_factory=now)
    restored: bool = False
    """The snapshot has been put back (and so used up)."""
    restarts: list[str] | None = None
    """The services the switch stops and starts again (``_update_plan``): ``None`` the whole
    stack, as every switch before work package 47; an empty list none, and then no snapshot is
    taken. The way back always stops and starts the whole stack."""


@dataclass
class UpdateRecord:
    switch: Switch | None = None
    failed: dict[str, dict[str, str]] = field(default_factory=dict)
    """Releases that failed, by tag: ``{"time": ..., "reason": ...}``."""
    last_result: dict[str, Any] | None = None
    """The last run that did something: ``time``, ``outcome``, ``release``, ``message`` and
    ``status``."""
    last_check: dict[str, Any] | None = None
    """The last run at all: ``time`` and ``message``."""
    previous: dict[str, str] | None = None
    """The release the last installed update came from: ``release`` and ``commit``. Its images
    are kept with the running release's (``_images``)."""
    last_switch: dict[str, str] | None = None
    """The release the last switch started from (``release`` and ``commit``), whatever came of
    it: the one a way back by hand returns to. Its images are kept too."""
    problem: str | None = None
    """Set when the file could not be read; the record then starts empty."""


def state_file(ctx: Context) -> Path:
    return _server.ops_dir(ctx) / STATE_FILE


def load(ctx: Context) -> UpdateRecord:
    path = state_file(ctx)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return UpdateRecord()
    except (OSError, ValueError) as error:
        return UpdateRecord(problem=f"{path} could not be read ({error}); starting afresh")
    switch = raw.get("switch")
    bad = _not_a_commit(raw)
    if bad is not None:
        return UpdateRecord(
            problem=f"{path} could not be read ({bad} is not a full commit hash); starting afresh"
        )
    return UpdateRecord(
        switch=_switch(switch) if isinstance(switch, dict) else None,
        failed=dict(raw.get("failed") or {}),
        last_result=raw.get("last_result"),
        last_check=raw.get("last_check"),
        previous=raw.get("previous") if isinstance(raw.get("previous"), dict) else None,
        last_switch=raw.get("last_switch") if isinstance(raw.get("last_switch"), dict) else None,
    )


COMMIT = re.compile(r"[0-9a-f]{40}")
"""A commit as ``git rev-parse --verify`` writes it into the record."""


def _not_a_commit(raw: dict[str, Any]) -> str | None:
    """The first commit of the record that is not a full hash, by its place, or ``None``.

    The record's commits go to ``git checkout``, ``git show`` and ``git diff`` as they are. Only
    root writes the record, and ``update`` writes nothing there but what ``git rev-parse``
    printed; so a value that is not a full hash means a damaged record, and it never reaches Git,
    where one beginning with ``-`` would be read as an option.
    """
    places: list[tuple[str, Any]] = []
    switch = raw.get("switch")
    if isinstance(switch, dict):
        places += [(f"switch.{name}", switch.get(name)) for name in ("from_commit", "to_commit")]
    for name in ("previous", "last_switch"):
        entry = raw.get(name)
        if isinstance(entry, dict) and "commit" in entry:
            places.append((f"{name}.commit", entry["commit"]))
    for place, value in places:
        if not isinstance(value, str) or COMMIT.fullmatch(value) is None:
            return place
    return None


def _switch(raw: dict[str, Any]) -> Switch:
    known = {name: raw[name] for name in Switch.__dataclass_fields__ if name in raw}
    return Switch(**known)


def complete_undo(ctx: Context) -> bool:
    """Carry a ``cave restore --undo`` that had put the state from before back (its marker says
    ``undone``) to its last phase. Returns whether there was such a marker.

    If the restore had superseded an interrupted update, that update is written back and the
    marker removed: the update's way back then owns the state and starts the stack. Otherwise the
    marker moves to ``start_owed``, or, if the undo was run with ``--no-start``, it is replaced by
    the record of a stack stopped on purpose (``records.py``). No step leaves the state from
    before in place without a record that says what is still to do. ``update`` calls this first,
    so the next run at boot finishes what ``--undo`` began; ``restore --undo`` itself calls it too.
    """
    marker = _server.ops_dir(ctx) / _server.RESTORE_MARKER
    try:
        series = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(series, dict) or not series.get("undone"):
        return False
    superseded = series.get("superseded_update")
    if not isinstance(superseded, dict):
        if series.get("no_start"):
            note_stopped(
                ctx.paths,
                f"the undo of the restore of {series.get('archive')} finished with --no-start",
                ctx.wall(),
            )
            marker.unlink(missing_ok=True)
        elif not series.get("start_owed"):
            series["start_owed"] = True
            _server.write_atomic(marker, (json.dumps(series, indent=2) + "\n").encode(), 0o644)
        return True
    if isinstance(superseded, dict):
        record = load(ctx)
        if record.switch is None:
            record.switch = _switch(superseded)
            failure = record.failed.get(record.switch.to_release, {})
            if "superseded by a restore" in str(failure.get("reason", "")):
                del record.failed[record.switch.to_release]  # its way back records its own
            save(ctx, record)
    marker.unlink(missing_ok=True)
    return True


def maintenance_pending(ctx: Context) -> str | None:
    """What an owner command (``apply``, ``bootstrap``) must not run into, or ``None``: an update
    that was interrupted (its way back would put a snapshot back over whatever is changed now) or a
    restore that stopped half-way (the state is half restored). ``backup`` refuses for the same."""
    switch = load(ctx).switch
    if switch is not None:
        return (
            f"an update to {switch.to_release} was interrupted ({switch.phase}); its way back "
            "would undo a change made now. `sudo ./cave update --recover` finishes it"
        )
    restoring = _server.restore_in_progress(ctx)
    if restoring is not None:
        return (
            f"a restore of {restoring} stopped half-way and the state is half restored. "
            + _server.RESTORE_WAY_OUT.rstrip(".")
        )
    return None


def save(ctx: Context, record: UpdateRecord) -> None:
    data = {
        "switch": asdict(record.switch) if record.switch else None,
        "failed": record.failed,
        "last_result": record.last_result,
        "last_check": record.last_check,
        "previous": record.previous,
        "last_switch": record.last_switch,
    }
    ops = _server.ops_dir(ctx)
    ops.mkdir(parents=True, exist_ok=True)
    _server.write_atomic(state_file(ctx), (json.dumps(data, indent=2) + "\n").encode(), 0o644)


# ------------------------------------------------------------------------------------ snapshots
def snapshots_dir(ctx: Context) -> Path:
    return _server.ops_dir(ctx) / SNAPSHOTS


def snapshots(ctx: Context) -> list[str]:
    """Complete snapshots, oldest first."""
    folder = snapshots_dir(ctx)
    if not folder.is_dir():
        return []
    return sorted(
        name
        for name in os.listdir(folder)
        if re.match(r"^\d{4}-", name)
        and not name.endswith(PARTIAL)
        and (folder / name / "snapshot.json").is_file()
    )


def remove_partial_snapshots(ctx: Context) -> list[str]:
    """Remove snapshots that were never finished (a kill or a power cut while copying)."""
    folder = snapshots_dir(ctx)
    if not folder.is_dir():
        return []
    removed = sorted(name for name in os.listdir(folder) if name.endswith(PARTIAL))
    for name in removed:
        _server.remove(folder / name)
    return removed


def take_snapshot(ctx: Context, label: str, entries: list[str] | None = None) -> str:
    """Copy the state entries, with every service that writes them stopped, into a new snapshot;
    return its name. ``entries``: only those that exist of them (a switch that restarts some
    services), and when none of them exists, ``OSError``: a snapshot that holds nothing would be
    taken for one that holds the state; ``None``: all of them.

    The copy is written as ``<name>.partial``, flushed to disk and only then renamed. On any
    failure the partial copy is removed and the error raised.
    """
    folder = snapshots_dir(ctx)
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    remove_partial_snapshots(ctx)
    existing = [int(name[:4]) for name in snapshots(ctx)]
    safe_label = re.sub(r"[^A-Za-z0-9._-]+", "_", label)[:80].rstrip(".")
    name = f"{max(existing, default=0) + 1:04d}-{safe_label}"
    partial = folder / f"{name}{PARTIAL}"
    present = _server.state_entries(ctx.paths.data)
    copied = present if entries is None else [entry for entry in present if entry in entries]
    if entries is not None and not copied:
        raise FileNotFoundError(
            f"none of the state entries {', '.join(entries) or '(none)'} exists in {ctx.paths.data}"
        )
    try:
        (partial / "data").mkdir(parents=True, mode=0o700)
        for entry in copied:
            target = partial / "data" / entry
            target.parent.mkdir(parents=True, exist_ok=True)
            _server.copy_entry(ctx.paths.data / entry, target)
        manifest = {"entries": present, "copied": copied, "label": label, "created": now()}
        (partial / "snapshot.json").write_text(json.dumps(manifest, indent=2) + "\n")
        _server.sync()
        os.rename(partial, folder / name)
        _server.sync()
    except BaseException:
        _server.remove(partial)
        raise
    return name


def restore_snapshot(ctx: Context, name: str) -> None:
    """Put the state entries of snapshot ``name`` back in place of the current ones, by renaming.

    Needs no free space. Entry by entry: the current one goes to ``discard/``, the snapshot's
    takes its place. An entry the snapshot no longer holds was put back by an earlier, interrupted
    run and stays. Entries that only the new release created (not among ``entries``) go to
    ``discard/`` too; an entry that was there and not copied (a service that kept running wrote
    it) stays as it is. So this can be repeated after an interruption until it completes. The
    stack must be stopped.
    """
    source = snapshots_dir(ctx) / name
    manifest = json.loads((source / "snapshot.json").read_text(encoding="utf-8"))
    entries = manifest["entries"]
    copied = manifest.get("copied", entries)
    discard = _server.ops_dir(ctx) / "discard"
    discard.mkdir(parents=True, exist_ok=True, mode=0o700)
    data = ctx.paths.data

    def set_aside(entry: str) -> None:
        target = discard / entry
        _server.remove(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        os.rename(data / entry, target)

    for entry in copied:
        saved = source / "data" / entry
        if not os.path.lexists(saved):
            continue  # already put back
        if os.path.lexists(data / entry):
            set_aside(entry)
        (data / entry).parent.mkdir(parents=True, exist_ok=True)
        os.rename(saved, data / entry)
    for entry in _server.state_entries(data):
        if entry not in entries:
            set_aside(entry)
    _server.sync()


def snapshot_put_back(ctx: Context, name: str) -> bool:
    """Whether snapshot ``name`` has been put back completely: the disk says so, not the record,
    which a full disk may have kept from saying it. A directory without its manifest, or whose
    ``data/`` holds none of the entries it copied any more, has been used up; one that copied
    none of the entries that were there (``holds_nothing``) never is."""
    source = snapshots_dir(ctx) / name
    try:
        manifest = json.loads((source / "snapshot.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return True
    if _holds_nothing(manifest):
        return False
    copied = manifest.get("copied", manifest["entries"])
    return not any(os.path.lexists(source / "data" / entry) for entry in copied)


def holds_nothing(ctx: Context, name: str) -> bool:
    """Whether snapshot ``name`` copied none of the state entries that were there when it was
    taken: putting it back would put back no state. ``take_snapshot`` makes none such."""
    try:
        manifest = json.loads(
            (snapshots_dir(ctx) / name / "snapshot.json").read_text(encoding="utf-8")
        )
    except FileNotFoundError:
        return False
    return _holds_nothing(manifest)


def _holds_nothing(manifest: dict[str, Any]) -> bool:
    return bool(manifest["entries"]) and not manifest.get("copied", manifest["entries"])


def discard_after_restore(ctx: Context, name: str) -> None:
    """Remove what ``restore_snapshot`` set aside, and the used-up snapshot."""
    _server.remove(_server.ops_dir(ctx) / "discard")
    _server.remove(snapshots_dir(ctx) / name)


def prune_snapshots(ctx: Context, keep: int = KEEP_SNAPSHOTS) -> list[str]:
    """Remove all but the newest ``keep`` complete snapshots; return the removed names."""
    names = snapshots(ctx)
    removed = names[:-keep] if keep > 0 else names
    for name in removed:
        _server.remove(snapshots_dir(ctx) / name)
    return removed
