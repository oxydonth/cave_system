"""Backup archives: what ``backup`` writes, ``restore`` reads and ``status`` lists.

An archive ``cave-backup-YYYYMMDDTHHMMSSZ.tar.gz`` (mode 0600: it holds every secret) contains

``manifest.json``
    ``format``, ``created``, ``release`` (``git describe`` of the checkout), ``release_tag`` (the
    newest release it contains, or ``null``), ``data`` (``CAVE_DATA`` it was taken from) and
    ``databases`` (the SQLite files copied with the online backup).
``env``
    The checkout's ``.env``, read as a regular file (``add_env``).
``compose.override.yaml``
    The checkout's local Compose override (``OVERRIDE``), where there is one: a regular file, or a
    symbolic link whose target is relative and has no ``..`` (the Bluetooth guide's link to
    ``compose.bluetooth.yaml``). It is not tracked, and it names what only this home has: a USB
    coordinator's device path, Bluetooth. The manifest's ``compose_override`` says which
    (``file``, ``link`` or ``null``).
``data/...``
    The state entries of ``CAVE_DATA`` (``_server.state_entries``) with their modes, times and
    owners. Every SQLite database is copied with SQLite's online backup, which gives a
    consistent copy while Home Assistant writes to it; its ``-wal``, ``-shm`` and ``-journal``
    files are left out, because the copy already contains what they hold. Every other file is
    copied as it is at that moment.
"""

from __future__ import annotations

import datetime
import errno
import os
import re
import shutil
import sqlite3
import stat
import tarfile
import tempfile
import urllib.parse
from collections.abc import Mapping
from pathlib import Path, PurePosixPath
from typing import Any

from .. import nofollow
from ..errors import CaveError
from ..records import ahead_of_clock
from ..texts import msg
from ._server import safe_link_target, touches_reserved

DEFAULT_DIR = "/var/backups/cave"
"""Where the archives go without ``CAVE_BACKUP_DIR``."""
OVERRIDE = "compose.override.yaml"
"""The checkout's local Compose override, which an archive holds beside ``env``."""
PREFIX = "cave-backup-"
SUFFIX = ".tar.gz"
PARTIAL = ".partial"
FORMAT = 1
_NAME = re.compile(rf"^{PREFIX}(\d{{8}}T\d{{6}}Z)(?:-(\d+))?{re.escape(SUFFIX)}$")
_SQLITE_HEADER = b"SQLite format 3\x00"
SIDECARS = ("-wal", "-shm", "-journal")


def backup_dir(env: Mapping[str, str]) -> Path:
    """``CAVE_BACKUP_DIR`` of ``env`` (``.env``), where ``backup`` writes the archives and
    ``status`` and ``cave watch`` look for them."""
    return Path(env.get("CAVE_BACKUP_DIR") or DEFAULT_DIR).expanduser()


def archive_name(directory: Path, when: datetime.datetime | None = None) -> str:
    """A new archive name in ``directory`` that sorts after every existing one of that second."""
    when = when or datetime.datetime.now(datetime.UTC)
    stamp = when.strftime("%Y%m%dT%H%M%SZ")
    counters = [
        int(match.group(2) or 1)
        for name in archives(directory)
        if (match := _NAME.fullmatch(name)) and match.group(1) == stamp
    ]
    if not counters:
        return f"{PREFIX}{stamp}{SUFFIX}"
    return f"{PREFIX}{stamp}-{max(counters) + 1}{SUFFIX}"


def archives(directory: Path) -> list[str]:
    """The archives in ``directory``, oldest first by the time they were written.

    Not by the time in the name: one archive named by a clock that was once ahead (a Raspberry
    Pi without a clock before its first time sync, or archives copied in from elsewhere) would
    otherwise always count as the newest.
    """
    try:
        names = os.listdir(directory)
    except FileNotFoundError:
        return []
    found = []
    for name in names:
        match = _NAME.fullmatch(name)
        if match is None:
            continue
        try:
            written = (directory / name).stat().st_mtime
        except OSError:
            continue
        found.append(((written, match.group(1), int(match.group(2) or 1)), name))
    found.sort()
    return [name for _key, name in found]


def newest(directory: Path, now: float) -> tuple[str, float] | None:
    """The newest archive in ``directory`` and when it was written (seconds since the epoch), or
    ``None`` when there is none. One dated ahead of ``now`` does not count. Raises ``OSError`` when
    the directory cannot be read."""
    found: tuple[str, float] | None = None
    for name in os.listdir(directory):
        if _NAME.fullmatch(name) is None:
            continue
        try:
            written = (directory / name).stat().st_mtime
        except OSError:
            continue
        if ahead_of_clock(written, now):
            continue
        if found is None or written > found[1]:
            found = (name, written)
    return found


def age(seconds: float) -> str:
    """How old an archive written ``seconds`` ago is, in words: minutes, hours or days."""
    seconds = max(seconds, 0.0)
    if seconds < 3600:
        return f"{int(seconds // 60)} min old"
    if seconds < 48 * 3600:
        return f"{int(seconds // 3600)} h old"
    return f"{int(seconds // 86400)} days old"


def prune(directory: Path, keep: int, protect: str | None = None) -> list[str]:
    """Remove all but the newest ``keep`` archives, and unfinished ones; return what went.

    ``protect`` (the archive just written) is never removed, whatever the others say.
    """
    names = [name for name in archives(directory) if name != protect]
    kept = keep - 1 if protect is not None else keep
    removed = names[:-kept] if kept > 0 else names
    for name in removed:
        (directory / name).unlink()
    for name in os.listdir(directory):
        if name.startswith(f".{PREFIX}") and name.endswith(PARTIAL):
            (directory / name).unlink()
    return removed


def copy_archive(source: Path, directory: Path) -> Path:
    """Copy ``source`` into ``directory`` under the same name; complete or not at all."""
    partial = directory / f".{source.name}{PARTIAL}"
    try:
        shutil.copyfile(source, partial)
        os.chmod(partial, 0o600)
        with open(partial, "rb") as handle:
            os.fsync(handle.fileno())
        target = directory / source.name
        os.replace(partial, target)
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
    return target


# ----------------------------------------------------------------------------------- SQLite
_READ = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_NOCTTY | os.O_CLOEXEC


def _starts_as_sqlite(fd: int) -> bool:
    return os.pread(fd, len(_SQLITE_HEADER), 0) == _SQLITE_HEADER


def is_sqlite(name: str, directory: int) -> bool:
    """Whether ``name`` in the opened ``directory`` is a regular file that starts as a SQLite
    database; a link is not followed."""
    try:
        fd = os.open(name, _READ, dir_fd=directory)
    except OSError:
        return False
    try:
        return stat.S_ISREG(os.fstat(fd).st_mode) and _starts_as_sqlite(fd)
    except OSError:
        return False
    finally:
        os.close(fd)


def is_sidecar(name: str, directory: int) -> bool:
    """A ``-wal``, ``-shm`` or ``-journal`` file next to a SQLite database."""
    for suffix in SIDECARS:
        if name.endswith(suffix):
            return is_sqlite(name[: -len(suffix)], directory)
    return False


def online_copy(source: Path, target: Path) -> None:
    """Copy a live SQLite database with SQLite's online backup, and check the copy.

    The backup runs in one step under one read transaction, so the copy is the database as it
    was at one moment, whatever another process writes meanwhile.
    """
    uri = f"file:{urllib.parse.quote(str(source))}?mode=ro"
    reader = sqlite3.connect(uri, uri=True, timeout=60)
    try:
        writer = sqlite3.connect(target)
        try:
            reader.backup(writer)
            verdict = writer.execute("PRAGMA quick_check").fetchone()[0]
        finally:
            writer.close()
    finally:
        reader.close()
    if verdict != "ok":
        raise CaveError(msg("error.sqlite_check", source=source, verdict=verdict))


# --------------------------------------------------------------------------------- writing
def _info(name: str, info: os.stat_result, kind: bytes, size: int = 0) -> tarfile.TarInfo:
    entry = tarfile.TarInfo(name)
    entry.type = kind
    entry.mode = stat.S_IMODE(info.st_mode)
    entry.uid, entry.gid = info.st_uid, info.st_gid
    entry.mtime = int(info.st_mtime)
    entry.size = size
    return entry


def add_file(archive: tarfile.TarFile, name: str, source: Path, info: os.stat_result) -> None:
    """Add the file ``source`` (a spooled copy) under ``name`` with the metadata ``info``."""
    with open(source, "rb") as handle:
        size = os.fstat(handle.fileno()).st_size
        archive.addfile(_info(name, info, tarfile.REGTYPE, size), handle)


def _exposes_reserved(link: Path, data: Path) -> bool:
    """Whether a link in the state resolves to the commands' own records or a directory that
    contains them, as `restore` checks on the unpacked tree."""
    real = os.path.realpath(link)
    top = os.path.realpath(data)
    if not (real == top or real.startswith(top + os.sep)):
        return True
    lands = PurePosixPath(Path(real).relative_to(top).as_posix())
    return touches_reserved(lands) is not None


def _copy_from(fd: int, target: Path) -> None:
    with os.fdopen(os.dup(fd), "rb") as source, open(target, "wb") as copy:
        shutil.copyfileobj(source, copy)


def add_tree(
    archive: tarfile.TarFile,
    data: Path,
    paths: Any,
    spool: Path,
    databases: list[str],
    unreadable: list[str],
    left_out: list[str],
) -> int:
    """Add every path of ``paths`` (below ``data``) as ``data/<relative>``; return the count.

    A file is first copied to ``spool``, so that one which grows or shrinks while it is read
    (a log) cannot break the archive. A file that disappears meanwhile is left out. A SQLite
    database that cannot be copied online (a damaged one, such as the
    ``home-assistant_v2.db.corrupt.*`` Home Assistant keeps) is archived as it is and listed in
    ``unreadable``, so that it cannot stop the backup of everything else. A symbolic link that is
    absolute or contains ``..`` is left out and listed in ``left_out``: ``restore`` refuses such
    links (``_server.safe_link_target``), and no service keeps one in its state.

    Each path is reached through its directories without following a link (``nofollow``), and a
    file is read only through a descriptor opened without following one; a file replaced while the
    backup ran is archived as it is then. A path whose directory became a link while the backup
    ran is left out like a file that disappeared.
    """
    count = 0
    for path in paths:
        relative = path.relative_to(data).as_posix()
        name = f"data/{relative}"
        try:
            directory = nofollow.open_directory(path.parent, data)
        except (FileNotFoundError, nofollow.NotRegularFile):
            continue
        try:
            if _add_entry(
                archive, data, path, name, directory, spool, databases, unreadable, left_out
            ):
                count += 1
        except FileNotFoundError:
            continue
        finally:
            os.close(directory)
    return count


def _add_entry(
    archive: tarfile.TarFile,
    data: Path,
    path: Path,
    name: str,
    directory: int,
    spool: Path,
    databases: list[str],
    unreadable: list[str],
    left_out: list[str],
) -> bool:
    """Add ``path``, ``path.name`` in the opened ``directory``, as ``name``; whether it was."""
    relative = name.removeprefix("data/")
    info = os.stat(path.name, dir_fd=directory, follow_symlinks=False)
    if stat.S_ISDIR(info.st_mode):
        archive.addfile(_info(name, info, tarfile.DIRTYPE))
    elif stat.S_ISLNK(info.st_mode):
        link = os.readlink(path.name, dir_fd=directory)
        if not safe_link_target(link) or _exposes_reserved(path, data):
            # `restore` refuses such a link; leaving it out keeps the archive restorable.
            left_out.append(f"{relative} -> {link}")
            return False
        entry = _info(name, info, tarfile.SYMTYPE)
        entry.linkname = link
        archive.addfile(entry)
    elif stat.S_ISREG(info.st_mode):
        if is_sidecar(path.name, directory):
            return False
        try:
            fd = os.open(path.name, _READ, dir_fd=directory)
        except OSError as error:
            if error.errno in (errno.ELOOP, errno.EMLINK):
                return False  # replaced by a link since it was looked at
            raise
        copy = spool / "file"
        try:
            # The descriptor is the file now at this name, reached without following a link. A
            # file replaced since it was looked at (a service saving it atomically) is archived
            # as it is now, with its own metadata.
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode):
                return False
            os.set_blocking(fd, True)
            if _starts_as_sqlite(fd):
                copy.unlink(missing_ok=True)
                try:
                    online_copy(path, copy)
                    databases.append(relative)
                except (sqlite3.Error, CaveError):
                    copy.unlink(missing_ok=True)
                    _copy_from(fd, copy)
                    unreadable.append(relative)
            else:
                _copy_from(fd, copy)
        finally:
            os.close(fd)
        add_file(archive, name, copy, info)
        copy.unlink()
    else:
        return False
    return True


def add_env(archive: tarfile.TarFile, path: Path, top: Path, spool: Path) -> None:
    """Add the checkout's ``.env`` (``path``, in the checkout ``top``) as ``env``, with its mode.

    It is read as a regular file, as ``compose.override.yaml`` is: through a descriptor opened
    without following a link. Anything else raises ``nofollow.NotRegularFile`` and nothing of it is
    added; an archive without ``env`` is not one ``restore`` takes."""
    fd = nofollow.open_file(path, top)
    copy = spool / "env"
    try:
        info = os.fstat(fd)
        _copy_from(fd, copy)
    finally:
        os.close(fd)
    add_file(archive, "env", copy, info)
    copy.unlink()


def add_override(archive: tarfile.TarFile, path: Path, spool: Path) -> str | None:
    """Add the checkout's ``compose.override.yaml`` (``path``) as ``OVERRIDE``; return ``file``
    or ``link`` for what was added, ``None`` when there is none, or why it was left out (a
    ``Text``).

    A regular file is read only through a descriptor opened without following a link, so that
    root never archives what a link in the checkout points to. A symbolic link is archived as a
    link, only with a target that ``restore`` accepts (``_server.safe_link_target``): relative and
    without ``..``, so it can only name a file in the checkout."""
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return None
    if stat.S_ISLNK(info.st_mode):
        link = os.readlink(path)
        if not safe_link_target(link):
            return msg("override.unsafe_link", link=link)
        entry = _info(OVERRIDE, info, tarfile.SYMTYPE)
        entry.linkname = link
        archive.addfile(entry)
        return "link"
    if not stat.S_ISREG(info.st_mode):
        return msg("override.not_regular")
    try:
        fd = os.open(path, _READ)
    except OSError as error:
        if error.errno in (errno.ELOOP, errno.EMLINK):
            return msg("override.replaced")
        raise
    copy = spool / "override"
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            return msg("override.not_regular")
        os.set_blocking(fd, True)
        _copy_from(fd, copy)
    finally:
        os.close(fd)
    add_file(archive, OVERRIDE, copy, info)
    copy.unlink()
    return "file"


def spool_dir(directory: Path) -> tempfile.TemporaryDirectory[str]:
    return tempfile.TemporaryDirectory(prefix=".cave-backup-spool-", dir=directory)
