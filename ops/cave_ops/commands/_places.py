"""The places where the archives lie, ``CAVE_BACKUP_DIR`` and ``CAVE_BACKUP_COPY_TO``: what
``cave backup`` reads and deletes there (rules V8 to V11 of work package 78). What is kept and
what may go is ``retention.py``.

Every deletion of an archive is in this module (``rotate`` and ``make_room``), and only of a
regular file with the command's own name (``scan``).
"""

from __future__ import annotations

import errno
import os
import shutil
import stat
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .. import retention
from ..retention import Archive, Known, Place, Record
from . import _archives, _server

MARGIN = 256 * 1024 * 1024
"""Left free beside what a backup is expected to need."""
_LEFTOVER = f".{_archives.PREFIX}"
_SPOOL = f".{_archives.PREFIX}spool-"
SETTLE_TRIES = 60
"""How often, a second apart, the free space is looked at again after a deletion that has not
shown yet: a file system may free only at its next commit."""


@dataclass(frozen=True)
class Keep:
    days: int
    weeks: int
    months: int


def full(error: BaseException) -> bool:
    return isinstance(error, OSError) and error.errno in (errno.ENOSPC, errno.EDQUOT)


def is_directory(path: Path) -> bool:
    """Whether ``path`` is a directory that can be looked at. ``Path.is_dir`` raises on Python
    3.11 for a share that is gone or a directory that may not be entered; this never does."""
    try:
        return stat.S_ISDIR(path.stat().st_mode)
    except OSError:
        return False


def denied(place: Path) -> bool:
    """Whether this user may not look for archives at ``place``: it, or a directory above it,
    is closed to them. ``False`` for a path that is not there or is no directory."""
    try:
        scan(place)
    except PermissionError:
        return True
    except OSError:
        return False
    return False


def known(path: Path) -> Known:
    info = path.lstat()
    return Known(path.name, info.st_size, info.st_mtime_ns)


def scan(directory: Path) -> list[Archive]:
    """The archives in ``directory``. A link or anything but a regular file is not one."""
    found = []
    for name in os.listdir(directory):
        match = _archives._NAME.fullmatch(name)
        if match is None:
            continue
        try:
            info = (directory / name).lstat()
        except FileNotFoundError:
            continue
        if not stat.S_ISREG(info.st_mode):
            continue
        stem = name.removeprefix(_archives.PREFIX).removesuffix(_archives.SUFFIX)
        frees = info.st_blocks * 512 if info.st_nlink == 1 else 0
        found.append(Archive(name, stem, info.st_mtime, frees))
    return found


def remove_leftovers(directory: Path) -> None:
    """V9: the partial file and the spool directory of a backup that was killed. Only under the
    command's lock: a running backup has such files too."""
    for name in os.listdir(directory):
        if not name.startswith(_LEFTOVER):
            continue
        path = directory / name
        try:
            if stat.S_ISDIR(path.lstat().st_mode):
                if name.startswith(_SPOOL):
                    shutil.rmtree(path)
            elif name.endswith(_archives.PARTIAL):
                path.unlink()
        except OSError:
            continue  # tried again by the next backup


def find_good(directory: Path, place: Place, now: float) -> frozenset[str]:
    """V8: the newest archive whose manifest lists no unreadable database, the one the record
    names or else found by reading, newest first; with every newer one that could not be read at
    all, which may be it. ``place`` remembers what was found."""
    archives = scan(directory)
    names = {a.name for a in archives}
    bad = {seen.name: seen for seen in place.bad if seen.name in names}
    newest_first = sorted(
        archives,
        key=lambda a: (not retention.dated_ahead(a, now), retention.order(a.stem)),
        reverse=True,
    )
    unread: set[str] = set()
    good = None
    for archive in newest_first:
        try:
            seen = known(directory / archive.name)
            if bad.get(archive.name) == seen:
                continue
            if seen != place.good:
                found = _archives.inspect(directory / archive.name)
                if not found.whole or found.unreadable:
                    bad[archive.name] = seen
                    continue
        except OSError:
            unread.add(archive.name)
            continue
        good = seen
        break
    place.good, place.bad = good, [bad[name] for name in sorted(bad)]
    return frozenset(unread | ({good.name} if good else set()))


def measure(data: Path) -> tuple[int, int]:
    """The bytes of the state, and of its largest SQLite database with its ``-wal`` file."""
    state = largest = 0
    for path in _server.walk_entries(data, _server.state_entries(data)):
        try:
            info = path.lstat()
            if not stat.S_ISREG(info.st_mode):
                continue
            state += info.st_size
            fd = os.open(path, _archives._READ)
            try:
                if not _archives._starts_as_sqlite(fd):
                    continue
            finally:
                os.close(fd)
            wal = path.with_name(f"{path.name}-wal")
            size = info.st_size + (wal.lstat().st_size if os.path.lexists(wal) else 0)
            largest = max(largest, size)
        except OSError:
            continue
    return state, largest


def needed(directory: Path, record: Record, state: int, database: int, now: float) -> int | None:
    """V9: an upper bound of what the next archive needs in ``CAVE_BACKUP_DIR``; ``None``
    without an archive to judge by. The largest database counts twice: beside the archive there is
    room for its files and for the copy made of them (``_databases``)."""
    archives = scan(directory)
    past = [a for a in archives if not retention.dated_ahead(a, now)] or archives
    if not past:
        return None
    newest = directory / max(past, key=lambda a: retention.order(a.stem)).name
    then = record.archive_state_size if record.archive == newest.name else None
    if then is None:
        try:
            found = _archives.inspect(newest)
            then = found.unpacked if found.whole else 0
        except OSError:
            then = 0
    return newest.stat().st_size * 5 // 4 + max(0, state - then) + 2 * database + MARGIN


@dataclass
class Room:
    needed: int
    free: int
    deleted: list[str] = field(default_factory=list)
    lost: list[str] = field(default_factory=list)
    """Of ``deleted``, what V8 would have kept."""
    recent: list[str] = field(default_factory=list)
    """Of ``deleted``, what was written within the last 7 days."""
    none_whole: bool = False
    """Nothing was deleted: none of the newest archives could be read whole."""
    held: bool = False
    """A deletion, now or in an earlier run, has not been seen to free space: no more are made."""

    @property
    def fits(self) -> bool:
        return self.free >= self.needed


def _whole(path: Path) -> bool:
    try:
        return _archives.inspect(path).whole
    except OSError:
        return False


def _free_after(directory: Path, wanted_bytes: int, sleep: Callable[[float], None]) -> int:
    """The free bytes once ``wanted_bytes`` are free, or after waiting for that in vain."""
    free = _server.free_bytes(directory)
    if free >= wanted_bytes:
        return free
    os.sync()
    for _ in range(SETTLE_TRIES):
        free = _server.free_bytes(directory)
        if free >= wanted_bytes:
            break
        sleep(1.0)
    return free


def make_room(
    directory: Path,
    wanted_bytes: int,
    keep: Keep,
    now: float,
    good: frozenset[str],
    warn: Callable[[str], None],
    *,
    place: Place,
    save: Callable[[], None],
    sleep: Callable[[float], None] = time.sleep,
) -> Room:
    """V9: delete in ``directory``, one archive at a time, until ``wanted_bytes`` are free.
    Nothing when deleting everything that may go would not be enough.

    A deletion that does not free its space (snapshots of the file system) stops it, and
    ``place.held`` keeps it stopped in later runs until the space shows. ``save`` records that
    before each deletion, so that a run that is killed, or cannot write afterwards, has said so
    already; without that record nothing is deleted. It records the release too, at once: what
    this run writes next takes the space, and a run killed then would otherwise stay held."""

    def release() -> bool:
        place.held = place.held_for = None
        try:
            save()
        except OSError as error:
            warn(
                f"Nothing more is deleted for room in {directory}: what was done could not be "
                f"recorded: {error}"
            )
            return False
        return True

    room = Room(wanted_bytes, _server.free_bytes(directory))
    if place.held is not None:
        # A run killed between the record and the deletion left the archive where it was.
        deleted = place.held_for is None or not os.path.lexists(directory / place.held_for)
        if deleted and not room.fits and room.free < place.held:
            room.held = True
            return room
        if not release():
            return room
    if room.fits:
        return room
    archives = scan(directory)
    wanted = retention.keeps(archives, keep.days, keep.weeks, keep.months, now, good=good)
    candidates = retention.room_order(archives, wanted, now, good)
    remaining = sum(a.frees for a in candidates)
    if not candidates or room.free + remaining < wanted_bytes:
        return room
    newest = retention.never_for_room(archives, wanted, now, good)[: retention.NEVER]
    if not any(_whole(directory / a.name) for a in newest):
        room.none_whole = True
        return room
    for archive in candidates:
        before = _server.free_bytes(directory)
        if before >= wanted_bytes or before + remaining < wanted_bytes:
            break
        remaining -= archive.frees
        shown = before + archive.frees // 2
        place.held, place.held_for = shown, archive.name
        try:
            save()
        except OSError as error:
            place.held = place.held_for = None
            warn(
                f"Nothing more is deleted for room in {directory}: it could not be recorded "
                f"first: {error}"
            )
            break
        try:
            (directory / archive.name).unlink()
        except OSError as error:
            place.held = place.held_for = None
            warn(f"{directory / archive.name} could not be deleted: {error}")
            continue
        room.deleted.append(archive.name)
        if archive.name in wanted:
            room.lost.append(archive.name)
        if archive.written > now - retention.RECENT:
            room.recent.append(archive.name)
        # Where deleting gives nothing back, deleting more of them would only lose them.
        if _free_after(directory, shown, sleep) < shown:
            room.held = True
            break
        if not release():
            break
    room.free = _server.free_bytes(directory)
    return room


def rotate(
    directory: Path,
    keep: Keep,
    now: float,
    just: str,
    good: frozenset[str],
    warn: Callable[[str], None],
) -> list[str]:
    """V8: delete what is not kept, after ``just`` was written there and found whole."""
    archives = scan(directory)
    if not any(a.name == just for a in archives):
        return []
    wanted = retention.keeps(
        archives, keep.days, keep.weeks, keep.months, now, just=just, good=good
    )
    removed = []
    for archive in archives:
        if archive.name in wanted:
            continue
        try:
            (directory / archive.name).unlink()
        except OSError as error:
            warn(f"{directory / archive.name} could not be deleted: {error}")
            continue
        removed.append(archive.name)
    return removed


def on_own_disk(place: Path, *own: Path) -> bool:
    """V11: whether ``place`` is on the same file system as one of ``own``: most likely the empty
    mount point of a drive that is not there."""
    try:
        device = place.stat().st_dev
    except OSError:
        return False
    for path in own:
        try:
            if path.stat().st_dev == device:
                return True
        except OSError:
            continue
    return False


def free_and_count(place: Path) -> tuple[int | None, int | None]:
    """For ``cave status``: the free bytes and the number of archives at ``place``, ``None``
    where it cannot be said."""
    try:
        free: int | None = _server.free_bytes(place)
    except OSError:
        free = None
    try:
        count: int | None = len(scan(place))
    except OSError:
        count = None
    return free, count
