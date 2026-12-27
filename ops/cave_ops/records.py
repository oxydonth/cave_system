"""Small records in ``CAVE_DATA/.cave`` that several commands share, and how they are written.

**A stack stopped on purpose** (concept section 4.5), ``.cave/stopped.json``: ``cave down``, a
restore or ``restore --undo`` with ``--no-start``, and ``cave init`` for a state directory it has
just created write it; every start of the stack by ``cave`` removes it (``cave up`` before it
starts, a restore and the recovery when they start). ``cave status`` shows it while the stack does
not run, and ``cave watch`` raises no alert for a stopped stack while it exists. A record that
containers still outlive by more than the watch's interval is stale (a ``down`` whose Docker
failed): ``cave watch`` removes it. It does not cover
a stack that runs but is unhealthy, nor an interrupted update or a restore that stopped half-way.

It lies in ``.cave`` itself, which belongs to the service user, not in ``.cave/ops``, which is
root's: the service user's ``up`` must be able to remove what root's restore wrote. Neither a
snapshot nor a backup contains it (``_server.state_entries``), so no restore or rollback brings an
old one back. Version v2026.11.22.1 kept the note of a ``--no-start`` in
``.cave/ops/not-started.json``; it is still read, and removed by whoever may. The service user
cannot (the directory is root's): a start by it writes ``{"started": true}`` into the new record,
which then takes precedence over the old note.

A command that fails or refuses before it has changed anything leaves the record as it was
(``read_stopped`` and ``restore_stopped``).

The record states an intent, and it can be stale (a start without ``cave``, an ``up`` or ``down``
cut off between its steps). So no decision to leave a stack stopped, or to stay silent about it,
rests on the record alone: ``status``, ``cave watch`` and a restore that cannot unpack also look at
whether anything of the stack runs.
"""

from __future__ import annotations

import datetime
import json
import os
import time
from dataclasses import dataclass
from pathlib import Path

from . import nofollow
from .paths import Paths

LEGACY_NOT_STARTED = Path("ops") / "not-started.json"
"""Where v2026.11.22.1 noted a ``--no-start``, relative to ``CAVE_DATA/.cave``."""
CLOCK_SLACK = 5 * 60
"""How far ahead of the clock a stored time may be and still count: the clock is corrected by
seconds or minutes all the time."""


def ahead_of_clock(when: float, now: float) -> bool:
    """Whether ``when``, a time read from a record or a file, was written by a clock that was
    ahead. Such a time says nothing: taken as it is, what it stands for would count as just done,
    and nothing would be said or done about it until the clock has reached it."""
    return when > now + CLOCK_SLACK


def write_atomic(path: Path, data: bytes, mode: int = 0o644, writer: str = "") -> None:
    """Replace ``path`` with ``data`` so that a reader, or a power cut, sees old or new only.

    The temporary file is created fresh and never through a symbolic link, because this runs as
    root in directories that other users can write. ``writer`` goes into its name
    (``.<name>.<writer>.tmp``) where two processes may write the same file at once, so that
    neither removes the other's temporary file.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{writer}.tmp" if writer else f".{path.name}.tmp")
    tmp.unlink(missing_ok=True)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
            # On the open file, not by its name: the mode is that of the file just written.
            os.fchmod(handle.fileno(), mode)
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    directory = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def give_to_directory_owner(path: Path) -> None:
    """Run as root, give ``path`` to the owner of its directory.

    The records in ``CAVE_DATA/.cave`` (``stopped.json``, ``watch.json``) are written by root
    (a restore, a command's alert) as well as by the service user, in a directory that is the
    service user's. Written by root, a record would stay root's, so that the owners in the state
    changed with each such run (found by the server rehearsal, hardware-acceptance 6.2).
    """
    if os.geteuid() != 0:
        return
    info = path.parent.stat()
    os.lchown(path, info.st_uid, info.st_gid)


def utc_now() -> str:
    return datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%d %H:%M UTC")


@dataclass(frozen=True)
class Stopped:
    """Why the stack does not run, in words that complete "… so the stack was not started"."""

    what: str
    since: str
    at: float | None = None
    """When it was written, in seconds since the epoch (``None`` for the note of v2026.11.22.1)."""
    unreadable: bool = False
    """The record is there and cannot be read, so nobody knows that the stop was on purpose.
    Whoever would start the stack still takes it as one; the watch does not."""


def note_stopped(paths: Paths, what: str, at: float | None = None) -> None:
    """Record that the stack is stopped on purpose; ``what`` says by what, ``at`` when (the
    caller's ``ctx.wall()``; now if not given)."""
    when = time.time() if at is None else at
    text = json.dumps({"what": what, "since": utc_now(), "at": when}) + "\n"
    write_atomic(paths.stopped_record, text.encode(), 0o644)
    give_to_directory_owner(paths.stopped_record)


def stopped(paths: Paths) -> Stopped | None:
    """The record of a stack stopped on purpose, or ``None``.

    A record that says the stack was started since (``clear_stopped`` as the service user, who
    cannot remove the note of v2026.11.22.1) means none, whatever that old note says.
    """
    for path in (paths.stopped_record, paths.lock_file.parent / LEGACY_NOT_STARTED):
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            continue
        except (OSError, ValueError):
            raw = None
        unreadable = not isinstance(raw, dict)
        if unreadable:
            raw = {}
        if raw.get("started"):
            return None
        what = str(raw.get("what") or "a restore")
        if path != paths.stopped_record:
            what += " finished with --no-start"  # the wording v2026.11.22.1 had in status
        at = raw.get("at")
        return Stopped(
            what,
            str(raw.get("since") or "an unknown time"),
            float(at) if isinstance(at, int | float) else None,
            unreadable,
        )
    return None


def clear_stopped(paths: Paths, at: float | None = None) -> None:
    """The stack is being started: forget that it was stopped on purpose.

    The note of v2026.11.22.1 lies in root's ``.cave/ops``, which the service user cannot change.
    When it cannot be removed, the record says instead that the stack was started (``at``), which
    ``stopped`` reads first; the next root command that starts the stack removes both.
    """
    legacy = paths.lock_file.parent / LEGACY_NOT_STARTED
    try:
        legacy.unlink(missing_ok=True)
    except PermissionError:
        when = time.time() if at is None else at
        text = json.dumps({"started": True, "since": utc_now(), "at": when}) + "\n"
        write_atomic(paths.stopped_record, text.encode(), 0o644)
        return
    paths.stopped_record.unlink(missing_ok=True)


def restore_stopped(paths: Paths, before: bytes | None) -> None:
    """Put the record back as it was (``read_stopped``): a command that failed before it changed
    anything leaves it so."""
    if before is None:
        paths.stopped_record.unlink(missing_ok=True)
    else:
        write_atomic(paths.stopped_record, before, 0o644)
        give_to_directory_owner(paths.stopped_record)


def read_stopped(paths: Paths) -> bytes | None:
    """The record as it is, to be put back with ``restore_stopped``. It is read as a regular file,
    as ``.env`` is (``nofollow``); anything else counts as no record."""
    try:
        return nofollow.read_bytes(paths.stopped_record, paths.data)
    except (FileNotFoundError, nofollow.NotRegularFile):
        return None
