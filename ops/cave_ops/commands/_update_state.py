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
    Where the current state entries go while the run that switched puts its snapshot back; removed
    afterwards. A later run moves them into a snapshot of their own (``make_aside``).

A snapshot is put back by renaming, not by copying, so a rollback needs no free space: the
current entries are moved away and the snapshot's entries into their place, one entry at a time,
each step repeatable after an interruption. The snapshot is used up by that; ``Switch.restored``
records that it was put back.
"""

from __future__ import annotations

import contextlib
import datetime
import errno
import json
import os
import re
import stat
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from ..context import Context
from ..errors import CaveError, worded
from ..records import note_stopped
from ..texts import msg
from . import _record_names, _server

STATE_FILE = "update.json"
SNAPSHOTS = _server.SNAPSHOTS_DIR
KEEP_SNAPSHOTS = 2
PARTIAL = ".partial"

SUPERSEDED = "superseded by a restore"
"""In the reason of a release in ``UpdateRecord.failed`` whose update a restore ended."""
LEFT_BEHIND = "went back"
"""``failed[tag]["by"]`` of a release that ``cave update --back`` left."""
BROKEN = "broken"
"""The outcome of a run whose way back did not bring back all of what was there."""

# The phases of an update in flight. See docs/operations.md, "Interrupted updates".
BEFORE_SWITCH = "before-switch"
"""Stopping the stack or taking the snapshot: the checkout and the state are as they were."""
SWITCHING = "switching"
"""The snapshot is complete, or none is needed because the switch restarts nothing; the checkout,
the containers and the state may have changed."""
ROLLING_BACK = "rolling-back"
"""Putting back the snapshot and the previous release."""
ASKED = "asked"
"""A run has ended with the stack running in order and the snapshot not back. What runs learns from
then on, so no run puts the snapshot back by itself: the owner decides (``cave update --back``)."""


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
    unwell: list[str] = field(default_factory=list)
    """The parts the heating does not need that were not in order before (``Health.parts``): they
    may stay so, on the new release and on the way back."""
    repairs: bool = False
    """The release it started from was not healthy: the way back ends where it was, which is no
    more than that."""
    back: bool = False
    """``cave update --back``: ``to_release`` is the release from before the installed one."""
    put_back: str | None = None
    """With ``back``: the snapshot of the state from before the installed release that the switch
    puts back, after ``snapshot`` was taken of today's."""
    ran: list[str] | None = None
    """The services the heating needs that ran before (``Health.up``): the way back is not over
    while one of them does not. ``None``: a record from before this was written."""
    unsteady: list[str] = field(default_factory=list)
    """Those of ``ran`` that Docker was starting again, or that had not passed their health check
    since their start: only of these is it as before when Docker starts them again afterwards."""
    waits_for: dict[str, str] | None = None
    """The way back is complete but for these services, which did not start again, each with the
    device it misses (or empty). While nothing of that changes, ``--recover`` does not try again."""
    leaves: list[str] = field(default_factory=list)
    """With ``back``: the releases that it leaves behind, skipped once it has ended well."""


@dataclass
class UpdateRecord:
    switch: Switch | None = None
    failed: dict[str, dict[str, str]] = field(default_factory=dict)
    """Releases that failed, by tag: ``{"time": ..., "reason": ...}``, and ``"over":
    "unhealthy"`` when the installed release was not healthy either (``_releases.installable``):
    such an entry goes once it is."""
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
    postponed: dict[str, float] | None = None
    """Since when every look before a switch found a thermostat held (``since``), and the last
    such look (``last``), in seconds since the epoch; ``None`` once a look found none, or the
    update went on."""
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
    bad = _unreadable(raw)
    if bad is not None:
        return UpdateRecord(problem=f"{path} could not be read ({bad}); starting afresh")
    switch = raw.get("switch")
    return UpdateRecord(
        switch=_switch(switch) if isinstance(switch, dict) else None,
        failed=dict(raw.get("failed") or {}),
        last_result=raw.get("last_result"),
        last_check=raw.get("last_check"),
        previous=raw.get("previous") if isinstance(raw.get("previous"), dict) else None,
        last_switch=raw.get("last_switch") if isinstance(raw.get("last_switch"), dict) else None,
        postponed=_postponed(raw.get("postponed")),
    )


def passed_over(record: UpdateRecord) -> set[str]:
    """The releases that this server leaves out by its owner's decision, by tag, which nobody
    waits for (``cave watch``): those whose interrupted update a restore took the place of, and
    those that ``cave update --back`` left behind (``LEFT_BEHIND``). The others in ``failed`` are
    not among them: nobody decided that, and the server is behind as long as nothing newer is
    installed. Another way to pass over a release adds its own here."""
    return {
        tag
        for tag, failure in record.failed.items()
        if isinstance(failure, dict)
        and (SUPERSEDED in str(failure.get("reason", "")) or failure.get("by") == LEFT_BEHIND)
    }


def ended(record: UpdateRecord) -> bool:
    """A run of the way back in flight has ended, as far as the record says."""
    switch, last = record.switch, record.last_result or {}
    return switch is not None and (last.get("outcome"), last.get("release")) == (
        BROKEN,
        switch.to_release,
    )


def only_the_start_is_left(ctx: Context, record: UpdateRecord) -> bool:
    """The way back in flight has put back the state and the release from before, whole, and what
    is left of it is to start something. Only the record of a run that ended says so, never that
    of one that was cut off. A tracked file edited while some services are waited for is the
    owner's: that way back had checked out the release whole."""
    switch = record.switch
    if switch is None or not ended(record):
        return False
    needs_none = switch.restarts is not None and not switch.restarts
    if not (switch.phase == BEFORE_SWITCH or switch.restored or needs_none):
        return False
    return checked_out(ctx, switch.from_commit, edited=bool(switch.waits_for))


def waited_for(ctx: Context, record: UpdateRecord) -> dict[str, str]:
    """``only_the_start_is_left``, of these services (``Switch.waits_for``) while the others
    run."""
    waits = record.switch.waits_for if record.switch is not None else None
    return waits if waits and only_the_start_is_left(ctx, record) else {}


def at_rest(ctx: Context, record: UpdateRecord) -> bool:
    """An update is in flight, and no run changes the state or the release of what runs by itself
    any more: it only waits for a service to start, or for its owner. The state is a running
    home's like any other: it is backed up, and the owner's commands run."""
    asked = record.switch is not None and record.switch.phase == ASKED
    return asked or bool(waited_for(ctx, record))


def checked_out(ctx: Context, commit: str, edited: bool = False) -> bool:
    """``commit`` is checked out, without local changes unless they may be there (``edited``)."""
    head = _server.git(ctx, "rev-parse", "--verify", "HEAD")
    if not head.ok or head.stdout.strip() != commit:
        return False
    if edited:
        return True
    dirty = _server.git(ctx, "status", "--porcelain", "--untracked-files=no")
    return dirty.ok and not dirty.stdout.strip()


def _postponed(raw: Any) -> dict[str, float] | None:
    """``UpdateRecord.postponed`` as it was written, or ``None``: without both times it says
    nothing."""
    if not isinstance(raw, dict):
        return None
    times = {name: raw.get(name) for name in ("since", "last")}
    if any(isinstance(at, bool) or not isinstance(at, int | float) for at in times.values()):
        return None
    return {name: float(at) for name, at in times.items() if at is not None}


def _unreadable(raw: Any) -> str | None:
    """What makes the record unreadable, by its place, or ``None``.

    The record's commits go to ``git checkout``, ``git show`` and ``git diff`` as they are, and
    the snapshot's name is joined to the snapshot directory, whose entry of that name is read, put
    back and removed. Only root writes the record, and ``update`` writes nothing there but what
    ``git rev-parse`` printed and what ``take_snapshot`` named (``_record_names``); so a value of
    another form means a damaged record, and it never reaches Git, where one beginning with ``-``
    would be read as an option, nor becomes a path.
    """
    if not isinstance(raw, dict):
        return "it is not one JSON object"
    switch = raw.get("switch")
    if isinstance(switch, dict):
        bad = _record_names.switch_problem(switch, "switch")
        if bad is not None:
            return bad
    for name in ("previous", "last_switch"):
        entry = raw.get(name)
        if (
            isinstance(entry, dict)
            and "commit" in entry
            and not _record_names.matches(_record_names.COMMIT, entry["commit"])
        ):
            return f"{name}.commit is not a full commit hash"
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
    series = _server.read_restore_marker(marker)
    if not series or not series.get("undone"):  # none, or one that cannot be read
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
            if SUPERSEDED in str(failure.get("reason", "")):
                del record.failed[record.switch.to_release]  # its way back records its own
            save(ctx, record)
    marker.unlink(missing_ok=True)
    return True


def maintenance_pending(ctx: Context) -> str | None:
    """What an owner command (``apply``, ``bootstrap``, ``up``, ``restart``) must not run into, or
    ``None``: an update that was interrupted (its way back would put a snapshot back over whatever
    is changed now, and the stack started now would run on a state that is half switched) or a
    restore that stopped half-way (the state is half restored). ``backup`` refuses for the same.
    Not an update ``at_rest``: no later run puts anything back over a change made now by itself,
    and the heating has to stay adjustable for as long as it waits."""
    record = load(ctx)
    switch = record.switch
    if switch is not None and not at_rest(ctx, record):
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


def refused_while_pending(ctx: Context, not_done: str) -> bool:
    """Refuse an owner command while ``maintenance_pending`` names something: say ``not_done``
    (``Not applied``) with what it is and its way out, then that nothing was changed. Returns
    whether it refused; the command then ends with exit status 1."""
    pending = maintenance_pending(ctx)
    if pending is None:
        return False
    ctx.warn(f"{not_done}: {pending}.")
    ctx.warn("Nothing was changed.")
    return True


def save(ctx: Context, record: UpdateRecord) -> None:
    data = {
        "switch": asdict(record.switch) if record.switch else None,
        "failed": record.failed,
        "last_result": record.last_result,
        "last_check": record.last_check,
        "previous": record.previous,
        "last_switch": record.last_switch,
        "postponed": record.postponed,
    }
    ops = _server.ops_dir(ctx)
    _server.refuse_a_link(ops.parent)
    ops.parent.mkdir(parents=True, exist_ok=True)
    _server.require_own_directory(ops, create=0o755)
    _server.write_atomic(state_file(ctx), (json.dumps(data, indent=2) + "\n").encode(), 0o644)


# ------------------------------------------------------------------------------------ snapshots
def snapshots_dir(ctx: Context) -> Path:
    return _server.ops_dir(ctx) / SNAPSHOTS


def snapshot_path(ctx: Context, name: str) -> Path | None:
    """Snapshot ``name``'s directory, or ``None`` when there is none: ``name`` is not one plain
    name of the form ``take_snapshot`` makes (``_record_names.SNAPSHOT``), or the snapshot directory
    holds no directory of that name itself (a symbolic link is none). Nothing else is read, put
    back or removed as a snapshot."""
    if not _record_names.matches(_record_names.SNAPSHOT, name):
        return None
    path = snapshots_dir(ctx) / name
    try:
        return path if stat.S_ISDIR(path.lstat().st_mode) else None
    except FileNotFoundError:
        return None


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


PROOF = "proven-healthy"
"""``CAVE_DATA/.cave/ops/proven-healthy``: a symbolic link to nowhere whose target is the commit
that the switch in flight has found healthy. A link needs no room on the disk for its content, so
it can be made where the record cannot be written any more."""


def prove(ctx: Context, commit: str) -> None:
    """The switch to ``commit`` has passed its health check. Never raises: without it a run that
    cannot record its end is taken back."""
    try:
        os.symlink(commit, _server.ops_dir(ctx) / PROOF)
    except OSError:
        return


def proven(ctx: Context) -> str | None:
    try:
        return os.readlink(_server.ops_dir(ctx) / PROOF)
    except OSError:
        return None


def forget_proof(ctx: Context) -> None:
    (_server.ops_dir(ctx) / PROOF).unlink(missing_ok=True)


def cannot_put_back(ctx: Context, name: str) -> str | None:
    """Why snapshot ``name`` cannot be put back, as far as that shows without stopping anything,
    or ``None``."""
    source = snapshot_path(ctx, name)
    if source is None:
        return msg("error.no_snapshot", name=repr(name), directory=snapshots_dir(ctx))
    try:
        read_manifest(source)
        _require_own_data(source)
        _server.require_own_ops(ctx)
    except (OSError, ValueError, CaveError) as error:
        return worded(error)
    return None


ASIDE = "until-back-to-"
"""Begins the label of a snapshot that ``make_aside`` made."""


def _next_name(ctx: Context, label: str) -> str:
    existing = [int(name[:4]) for name in snapshots(ctx)]
    safe_label = re.sub(r"[^A-Za-z0-9._-]+", "_", label)[:80].rstrip(".")
    return f"{max(existing, default=0) + 1:04d}-{safe_label}"


def take_snapshot(
    ctx: Context,
    label: str,
    entries: list[str] | None = None,
    commits: tuple[str, str] | None = None,
    copy: bool = True,
) -> str:
    """Copy the state entries, with every service that writes them stopped, into a new snapshot;
    return its name. ``entries``: only those that exist of them (a switch that restarts some
    services), and when none of them exists, ``OSError``: a snapshot that holds nothing would be
    taken for one that holds the state; ``None``: all of them. ``commits`` are those the switch
    goes from and to, for ``snapshot_before``. Without ``copy`` it only lists the ``entries``,
    which ``restore_snapshot`` then moves into it (``make_aside``).

    The copy is written as ``<name>.partial``, flushed to disk and only then renamed. On any
    failure the partial copy is removed and the error raised. The name is ``NNNN-<label>``, the
    only form a record may name (``_record_names.SNAPSHOT``).
    """
    folder = snapshots_dir(ctx)
    folder.parent.parent.mkdir(parents=True, exist_ok=True)
    _server.require_own_directory(folder.parent, create=0o755)
    _server.require_own_directory(folder, create=0o700)
    remove_partial_snapshots(ctx)
    name = _next_name(ctx, label)
    partial = folder / f"{name}{PARTIAL}"
    present = _server.state_entries(ctx.paths.data)
    copied = present if entries is None else [entry for entry in present if entry in entries]
    if entries is not None and not copied:
        raise FileNotFoundError(
            msg(
                "error.no_state",
                entries=", ".join(entries) or msg("error.none"),
                data=ctx.paths.data,
            )
        )
    try:
        (partial / "data").mkdir(parents=True, mode=0o700)
        for entry in copied if copy else ():
            target = partial / "data" / entry
            target.parent.mkdir(parents=True, exist_ok=True)
            _server.copy_entry(ctx.paths.data / entry, target)
        manifest = {
            "entries": present,
            "copied": copied,
            "label": label,
            "created": now(),
            "commits": list(commits) if commits else None,
        }
        (partial / "snapshot.json").write_text(json.dumps(manifest, indent=2) + "\n")
        _server.sync()
        os.rename(partial, folder / name)
        _server.sync()
    except BaseException:
        _server.remove(partial)
        raise
    return name


def snapshot_before(ctx: Context, commits: tuple[str, str], label: str) -> str | None:
    """The newest snapshot that the update between these two commits took, if it still holds every
    entry it copied; else ``None``. The commits stay when a release is withdrawn and its tag goes;
    a snapshot from before they were recorded is known by its ``label``."""
    for name in reversed(snapshots(ctx)):
        source = snapshots_dir(ctx) / name
        try:
            manifest = json.loads((source / "snapshot.json").read_text(encoding="utf-8"))
            recorded = manifest.get("commits")
            if recorded == list(commits) or (recorded is None and manifest.get("label") == label):
                return name if is_whole(ctx, name) else None
        except (OSError, ValueError, AttributeError):
            continue
    return None


def is_whole(ctx: Context, name: str) -> bool:
    """Whether snapshot ``name`` still holds every entry it copied, and copied any."""
    source = snapshot_path(ctx, name)
    if source is None:
        return False
    try:
        _entries, copied = read_manifest(source)
        _require_own_data(source)
    except (OSError, ValueError, CaveError):
        return False
    return bool(copied) and all(os.path.lexists(source / "data" / entry) for entry in copied)


def snapshot_said(ctx: Context, name: str) -> tuple[str, list[str] | None]:
    """When snapshot ``name`` was made, and the entries it holds (``None``: all there were)."""
    source = snapshots_dir(ctx) / name
    created = json.loads((source / "snapshot.json").read_text(encoding="utf-8")).get("created")
    entries, copied = read_manifest(source)
    return str(created or "?"), None if set(copied) == set(entries) else copied


def aside_of(ctx: Context, name: str) -> str | None:
    """The snapshot that holds what putting back snapshot ``name`` replaced, if it was kept."""
    label = _next_name(ctx, ASIDE + name)[5:]
    return next(
        (n for n in snapshots(ctx) if n[5:] == label and not snapshot_put_back(ctx, n)), None
    )


def make_aside(ctx: Context, name: str) -> str | None:
    """Before anything is stopped: the snapshot that is to take what putting back ``name`` replaces
    (``restore_snapshot``), so far only a list of it; or the one that a put-back cut off half-way
    had begun to fill. ``None``: there is nothing to replace. Raises as ``take_snapshot`` does."""
    entries, copied = read_manifest(snapshots_dir(ctx) / name)
    replaced = [
        entry
        for entry in _server.state_entries(ctx.paths.data)
        if entry not in entries
        or (entry in copied and os.path.lexists(snapshots_dir(ctx) / name / "data" / entry))
    ]
    return aside_of(ctx, name) or (
        take_snapshot(ctx, ASIDE + name, replaced, copy=False) if replaced else None
    )


def restore_snapshot(ctx: Context, name: str, aside: str | None = None) -> None:
    """Put the state entries of snapshot ``name`` back in place of the current ones, by renaming.

    Needs no free space. Entry by entry: the current one goes to ``discard/``, or into the
    snapshot ``aside`` that ``make_aside`` made to keep it, and the snapshot's takes its place. An
    entry the snapshot no longer holds was put back by an earlier, interrupted run and stays.
    Entries that only the new release created (not among ``entries``) go to the same place; an
    entry that was there and not copied (a service that kept running wrote it) stays as it is. So
    this can be repeated after an interruption until it completes; when a step fails, those before
    it are taken back, so that the state stays one whole. The stack must be stopped.
    """
    source = snapshot_path(ctx, name)
    if source is None:
        raise FileNotFoundError(
            msg("error.no_snapshot", name=repr(name), directory=snapshots_dir(ctx))
        )
    entries, copied = read_manifest(source)
    _require_own_data(source)
    _server.require_own_ops(ctx)
    discard = _server.require_own_directory(
        snapshots_dir(ctx) / aside / "data"
        if aside is not None
        else _server.ops_dir(ctx) / _server.DISCARD_DIR,
        create=0o700,
    )
    data = ctx.paths.data
    moved: list[tuple[Path, Path]] = []

    def move(old: Path, new: Path) -> None:
        new.parent.mkdir(parents=True, exist_ok=True)
        os.rename(old, new)
        moved.append((old, new))

    def set_aside(entry: str) -> None:
        if aside is None:
            _server.remove(discard / entry)
        elif os.path.lexists(discard / entry):
            raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), str(discard / entry))
        move(data / entry, discard / entry)

    try:
        for entry in copied:
            saved = source / "data" / entry
            if not os.path.lexists(saved):
                continue  # already put back
            if os.path.lexists(data / entry):
                set_aside(entry)
            move(saved, data / entry)
        for entry in _server.state_entries(data):
            if entry not in entries:
                set_aside(entry)
    except OSError:
        for old, new in reversed(moved):
            with contextlib.suppress(OSError):
                os.rename(new, old)
        raise
    _server.sync()


def snapshot_put_back(ctx: Context, name: str) -> bool:
    """Whether snapshot ``name`` has been put back completely: the disk says so, not the record,
    which a full disk may have kept from saying it. A directory without its manifest, or whose
    ``data/`` holds none of the entries it copied any more, has been used up; one that copied
    none of the entries that were there (``holds_nothing``) never is. No snapshot of that name
    (``snapshot_path``) is one used up; one whose manifest cannot be read (``read_manifest``) is
    not, so that the way back tries to put it back and names why it cannot."""
    source = snapshot_path(ctx, name)
    if source is None:
        return True
    try:
        entries, copied = read_manifest(source)
        _require_own_data(source)
    except FileNotFoundError:
        return True
    except (OSError, ValueError, CaveError):
        return False
    if _holds_nothing(entries, copied):
        return False
    return not any(os.path.lexists(source / "data" / entry) for entry in copied)


def holds_nothing(ctx: Context, name: str) -> bool:
    """Whether snapshot ``name`` copied none of the state entries that were there when it was
    taken: putting it back would put back no state. ``take_snapshot`` makes none such."""
    source = snapshot_path(ctx, name)
    if source is None:
        return False
    try:
        entries, copied = read_manifest(source)
    except (FileNotFoundError, ValueError):
        return False
    return _holds_nothing(entries, copied)


def _holds_nothing(entries: list[str], copied: list[str]) -> bool:
    return bool(entries) and not copied


def _require_own_data(source: Path) -> None:
    """The snapshot's ``data/``, whose entries are put back by renaming, is a directory of its own
    (``_server.require_own_directory``), or there is none: ``CaveError`` otherwise."""
    if os.path.lexists(source / "data"):
        _server.require_own_directory(source / "data")


def read_manifest(source: Path) -> tuple[list[str], list[str]]:
    """The ``entries`` and ``copied`` of the snapshot in ``source`` (``copied`` defaults to
    ``entries``: a manifest from before work package 47).

    Each is joined to ``CAVE_DATA``, to ``data/`` of the snapshot and to ``discard/``, so it is
    accepted only in the form ``_server.state_entries`` gives it (``_record_names.STATE_ENTRY``);
    a manifest that is not JSON, or holds anything else, is one that cannot be read: ``ValueError``
    naming the place, and nothing of the snapshot is put back. ``FileNotFoundError`` when there is
    no manifest."""
    path = source / "snapshot.json"
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as error:
        raise ValueError(msg("error.record_unread", path=path, why=str(error))) from error
    if not isinstance(manifest, dict):
        raise ValueError(msg("error.record_unread", path=path, why=msg("record.not_object")))
    entries: Any = manifest.get("entries")
    copied: Any = manifest.get("copied", entries)
    for place, value in (("entries", entries), ("copied", copied)):
        bad = _record_names.entries_problem(value, place, _server.is_record)
        if bad is not None:
            raise ValueError(msg("error.record_unread", path=path, why=bad))
    return entries, copied  # lists of state entries, as checked


def discard_after_restore(ctx: Context, name: str) -> None:
    """Remove what ``restore_snapshot`` set aside, and the used-up snapshot: only a name of the
    form ``take_snapshot`` makes, in the snapshot directory (a link there of that name goes, not
    what it points to)."""
    _server.remove(_server.ops_dir(ctx) / "discard")
    if _record_names.matches(_record_names.SNAPSHOT, name):
        _server.remove(snapshots_dir(ctx) / name)


def prune_snapshots(ctx: Context, keep: int = KEEP_SNAPSHOTS) -> list[str]:
    """Remove the used-up snapshots (``snapshot_put_back``; one that is gone counts as used up)
    and, of the others, all but the newest ``keep``; return the removed names."""
    names = snapshots(ctx)
    spent = [name for name in names if snapshot_put_back(ctx, name)]
    left = [name for name in names if name not in spent]
    removed = spent + (left[:-keep] if keep > 0 else left)
    for name in removed:
        _server.remove(snapshots_dir(ctx) / name)
    return removed
