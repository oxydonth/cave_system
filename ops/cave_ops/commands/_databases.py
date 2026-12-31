"""The databases that a container writes, copied and checked without root.

``cave backup`` and the test of the backup outside the home run as root, because only root can
read every file the containers own. SQLite is not part of that: it opens a database only in a
process of its own (``_database_child``), which has no root, no capabilities and no network, sees
no other process, and has one directory for its whole file system, the *cell*: a new directory
with the database's bytes and room for the copy.

**Into the cell** go the bytes of the live files, copied here without reading them as a database
(``_live_copy``). The file is opened once, from its directory's descriptor and without following a
link, and everything after that goes through that descriptor. So that the copied bytes are one
moment, this holds meanwhile the locks a reader of the database holds (SQLite's file format, "File
locking" and "WAL-mode file format"):

- a shared lock on the database, so that no writer without a WAL changes it, and the last
  connection of one with a WAL does not fold that in and delete it;
- with a WAL, a shared lock on the first read mark of the ``-shm`` file, so that the WAL is not
  started over. A checkpoint may still write pages of the WAL into the database while it is
  copied; those pages are in the WAL, which is copied after it, and count from there. A WAL that
  had been started over just before, and gets its new beginning while it is copied, shows it in
  its header, which is compared at the end.

And no other lock on the ``-shm`` file. The byte after the read marks (128) says that somebody has
the database open: whoever opens it first finds it free, throws the ``-shm`` file away and makes
it anew from the WAL, which is what puts a database right after a power cut. The backup reads no
``-shm`` file, so it leaves that byte alone, and Home Assistant starting while the copy is made
does what it does without a backup. It keeps the read mark that is held here at nothing, so the
WAL is neither folded in nor started over until the copy is done.

Home Assistant goes on writing: into the WAL. A lock that is held, a file that is not the one at
its name any more when the copy is done, or a WAL that began anew, is tried again for ``PATIENCE``
seconds.

**Out of the cell** comes one new regular file, or a word (``ok``, ``full``, ``damaged``, the
schema's number). A child that ends without its word, killed or after ``TIMEOUT``, has said nothing
about the database: ``NotCopied``, and the backup archives the file as it is, the test of a backup
calls it not checked. One that did not say that it is confined has opened nothing:
``NotConfined``, and there is no backup; it is never done with root instead.

Where nothing runs as root (a development machine, the tests), the child runs as the user it is,
with the same cell but without the walls.
"""

from __future__ import annotations

import errno
import fcntl
import os
import shutil
import stat
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from .. import nofollow
from ..errors import CaveError
from ..runner import Runner
from ..texts import msg

CHILD = Path(__file__).with_name("_database_child.py")
NOBODY = 65534
"""The user and group the child goes on as: Debian's ``nobody`` and ``nogroup``, who own nothing.
Its own process namespace keeps it from other processes of that user."""
TIMEOUT = 1800.0
"""Seconds for one database; a gigabyte takes a minute or two on a slow disk."""
GRACE = 60.0
"""What the runner waits longer than that for a child that ``timeout`` ends."""
PATIENCE = 60.0
SLACK = 64 * 1024 * 1024
"""What a copy may be larger than the database with its WAL, before it is stopped."""
_BLOCK = 1 << 20

# SQLite's lock bytes (os.h, os_unix.c, wal.c); part of its file format, so they do not change.
_PENDING, _SHARED, _SHARED_SIZE = 0x40000000, 0x40000002, 510
_SHM_READ_1 = 124
_READ_VERSION, _WAL, _WAL_HEADER = 19, b"\x02", 32
TIMED_OUT = 124
"""The runner's exit status for a program it stopped after its time."""


class NotCopied(CaveError):
    """The database cannot be copied, or checked, as one."""


class Damaged(NotCopied):
    """SQLite says that it is no whole database."""


class NotConfined(CaveError):
    """The child could not be shut in, so it opened nothing."""


def is_root() -> bool:
    return os.geteuid() == 0


# --------------------------------------------------------------------------- into the cell
def _open(name: str, directory: int) -> int:
    fd = os.open(name, nofollow.FILE, dir_fd=directory)
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise OSError(errno.EINVAL, "not a regular file", name)
    os.set_blocking(fd, True)
    return fd


def _share(fd: int, start: int, length: int) -> bool:
    """A shared lock, as SQLite takes it, held until ``fd`` is closed; whether it was free."""
    try:
        fcntl.lockf(fd, fcntl.LOCK_SH | fcntl.LOCK_NB, length, start)
    except OSError as error:
        if error.errno in (errno.EACCES, errno.EAGAIN):
            return False
        raise
    return True


def _share_database(fd: int) -> bool:
    # Through the pending byte, as every reader: a writer that waits for the readers goes first.
    if not _share(fd, _PENDING, 1):
        return False
    try:
        return _share(fd, _SHARED, _SHARED_SIZE)
    finally:
        fcntl.lockf(fd, fcntl.LOCK_UN, 1, _PENDING)


def _write(fd: int, target: Path) -> None:
    """The bytes of ``fd``, up to the size it has now, into the new file ``target``. Never through
    a duplicate of ``fd``: closing one would give up the locks on the file."""
    left, offset = os.fstat(fd).st_size, 0
    new = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(new, "wb") as copy:
        while left > 0 and (block := os.pread(fd, min(left, _BLOCK), offset)):
            copy.write(block)
            offset += len(block)
            left -= len(block)
        if is_root():
            os.fchown(copy.fileno(), NOBODY, NOBODY)


def _is_at(name: str, directory: int, fd: int | None) -> bool:
    """Whether the file ``fd`` is still the one at ``name``; with ``None``, that there is none."""
    try:
        now = os.stat(name, dir_fd=directory, follow_symlinks=False)
    except FileNotFoundError:
        return fd is None
    if fd is None:
        return False
    opened = os.fstat(fd)
    return (now.st_dev, now.st_ino) == (opened.st_dev, opened.st_ino)


def _begins_with(copied: Path, header: bytes) -> bool:
    with copied.open("rb") as file:
        return file.read(_WAL_HEADER) == header


def _once(name: str, directory: int, cell: Path) -> bool:
    """One try of ``_live_copy``; ``False`` when a lock was held, or a file was exchanged or the
    WAL began anew meanwhile."""
    opened: list[int] = []

    def take(which: str) -> int | None:
        try:
            opened.append(_open(which, directory))
        except FileNotFoundError:
            return None
        return opened[-1]

    try:
        database = take(name)
        if database is None or not _share_database(database):
            return False
        before = os.fstat(database)
        wal = os.pread(database, 1, _READ_VERSION) == _WAL
        index = take(f"{name}-shm") if wal else None
        if index is not None and not _share(index, _SHM_READ_1, 1):
            return False
        _write(database, cell / "db")
        suffix = "-wal" if wal else "-journal"
        beside = take(f"{name}{suffix}")
        if beside is not None:
            _write(beside, cell / f"db{suffix}")
            if wal and not _begins_with(cell / f"db{suffix}", os.pread(beside, _WAL_HEADER, 0)):
                return False
        if not _is_at(name, directory, database):
            return False
        if wal and not _is_at(f"{name}-shm", directory, index):
            return False
        if wal and index is None:  # nobody had it open, and nobody opened it meanwhile
            after = os.fstat(database)
            return (before.st_size, before.st_mtime_ns) == (after.st_size, after.st_mtime_ns)
        return True
    finally:
        for fd in opened:
            os.close(fd)


def _live_copy(name: str, directory: int, cell: Path) -> None:
    """The bytes of the database ``name`` in the opened ``directory`` into ``cell`` as ``db``, with
    its WAL or journal, all of one moment (see the module)."""
    deadline = time.monotonic() + PATIENCE
    while True:
        try:
            if _once(name, directory, cell):
                return
        except OSError as error:
            # ENXIO: a socket, which cannot even be opened.
            if error.errno in (*nofollow.LINK_ERRORS, errno.EINVAL, errno.ENXIO):
                raise NotCopied(f"{name} is not a regular file any more") from error
            raise
        for left in os.listdir(cell):
            os.unlink(cell / left)
        if time.monotonic() >= deadline:
            raise NotCopied(f"{name} was in use for {PATIENCE:.0f} seconds")
        time.sleep(0.2)


# ------------------------------------------------------------------------------- the child
@contextmanager
def _cell(work: Path) -> Iterator[Path]:
    """A new, empty directory below ``work``, which only root may enter; gone afterwards."""
    cell = work / "database"
    shutil.rmtree(cell, ignore_errors=True)
    cell.mkdir(mode=0o700)
    try:
        yield cell
    finally:
        shutil.rmtree(cell, ignore_errors=True)


def confined() -> tuple[str, ...]:
    """How root starts the child: with programs of Debian's util-linux and coreutils, which are
    always there. ``timeout`` is the first process of the new process namespace, so the child ends
    with it, whoever ends it."""
    return (
        *("env", "-i", "PATH=/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL=C.UTF-8"),
        *("unshare", "--net", "--ipc", "--uts", "--pid", "--fork", "--kill-child", "--"),
        *("timeout", "--signal=KILL", f"{TIMEOUT:.0f}"),
        # What the child needs to shut itself in, and gives up with it.
        *("setpriv", "--no-new-privs", "--inh-caps=-all"),
        *("--bounding-set=-all,+sys_chroot,+setuid,+setgid", "--"),
    )


def _child(runner: Runner, cell: Path, task: str) -> str:
    """The child's word on ``task`` in ``cell``."""
    room = sum((cell / name).lstat().st_size for name in os.listdir(cell)) + SLACK
    start: tuple[str, ...] = ()
    user, limit = "-", TIMEOUT
    if is_root():
        # The child enters it as a root without the capability to pass over modes; nobody else
        # reaches it, the directory above is root's alone.
        cell.chmod(0o701)
        os.chown(cell, NOBODY, NOBODY)
        start, user, limit = confined(), str(NOBODY), TIMEOUT + GRACE
    python = (sys.executable, "-I", "-S", "-B", "-")
    result = runner.run(
        [*start, *python, task, user, str(room)],
        cwd=cell,
        input_text=CHILD.read_text(encoding="utf-8"),
        timeout=limit,
    )
    if result.returncode == TIMED_OUT:
        raise NotCopied(f"SQLite was not done after {limit:.0f} seconds")
    said = result.stdout.split()
    if said[:1] != ["confined"]:
        lines = result.stderr.strip().splitlines() or [f"exit status {result.returncode}"]
        raise NotConfined(msg("error.not_confined", cause=lines[-1]))
    if len(said) < 2:  # killed, by ``timeout`` (status 137) or for want of memory
        raise NotCopied(f"SQLite was stopped before it was done (status {result.returncode})")
    return said[1]


def copy(runner: Runner, name: str, directory: int, work: Path, target: Path) -> None:
    """The database ``name`` in the opened ``directory`` as it is at one moment into ``target``,
    checked, while others write to it. ``NotCopied``: it cannot be, as a damaged one cannot;
    ``OSError`` (``ENOSPC``): there was no room, which says nothing about the database."""
    with _cell(work) as cell:
        _live_copy(name, directory, cell)
        word = _child(runner, cell, "copy")
        if word == "full":
            raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC), str(target))
        made = cell / "copy"
        if word != "ok" or not _is_plain(made):
            raise NotCopied(f"SQLite cannot copy {name}")
        os.replace(made, target)


def schema_version(runner: Runner, name: str, directory: int, work: Path) -> int | None:
    """The version of the recorder's schema in the database ``name`` in the opened ``directory``,
    while others write to it; ``None``: it has none. ``Damaged``: SQLite says that it is no whole
    database; ``NotCopied``: that could not be found out."""
    with _cell(work) as cell:
        _live_copy(name, directory, cell)
        word = _child(runner, cell, "schema")
    if word == "none":
        return None
    if word == "damaged":
        raise Damaged(f"SQLite cannot read {name}")
    if not word.isdecimal():
        raise NotCopied(f"SQLite did not say which schema {name} has")
    return int(word)


def _is_plain(path: Path) -> bool:
    """A regular file under one name. Nothing runs in the cell any more when this is asked."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISREG(info.st_mode) and info.st_nlink == 1


def is_whole(runner: Runner, path: Path, work: Path) -> bool:
    """SQLite's integrity check on ``path``, a database in a directory of root's own, which nothing
    writes. ``NotCopied``: the check did not end."""
    with _cell(work) as cell:
        os.link(path, cell / "db", follow_symlinks=False)
        if is_root():
            os.chown(cell / "db", NOBODY, NOBODY, follow_symlinks=False)
        return _child(runner, cell, "check") == "ok"
