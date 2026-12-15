"""The copy of Home Assistant's state that the update's configuration check runs on.

Before an update stops anything, the new release's Home Assistant checks the configuration
(``check_config``). That check is not read-only: it loads Home Assistant's registries from
``.storage``, and a newer Home Assistant migrates a stored file it reads to its own format and
writes it back. Run on the live ``/config``, it would change the state under the running Home
Assistant of the installed release, before the snapshot is taken, and an update the check then
refuses (or a switch rolled back later) would leave those files in the new release's format
(issue #168, finding F6.1 of ``docs/reviews/architecture.md``).

So the check runs on a copy, and the live state directory is not mounted in its container at all.
``config_copy`` makes ``CAVE_DATA/.cave/ops/precheck``, a stand-in for the state directory that
the one-off container gets as ``CAVE_DATA``:

``homeassistant/``
    A copy of ``CAVE_DATA/homeassistant`` (``/config``) with the owners, modes and times of the
    live files: the YAML files, ``.storage``, ``custom_components`` and whatever else is there,
    except what ``left_out`` names, which the check does not read and which can be large: the
    recorder's database with its journal files, Home Assistant's log files and its own backups.
``.cave/update/status`` and ``.cave/update/request``
    Empty directories for the two mounts of the Install button (concept section 4.6), so that
    nothing of the live ``.cave`` is mounted either.

The check sees the release's own read-only mounts over the copy, as it saw them over the live
directory. The state directory's mounts are all named through ``CAVE_DATA`` in ``compose.yaml``;
a ``compose.override.yaml`` of the server's own that mounts a path of the state by its absolute
path would still reach the check.

The copy reads the state through open directories and copies regular files only, as the backup
does (``nofollow``): ``CAVE_DATA/homeassistant`` is opened without following a link (a link there
refuses the copy), each directory below it is opened from its parent's descriptor with
``O_NOFOLLOW | O_DIRECTORY``, each file from its directory's descriptor with ``O_NOFOLLOW |
O_NONBLOCK``, and its type is checked on the open descriptor. Anything that is not a regular file
or a directory (a symbolic link, a pipe, a socket, a device) is left out and named in the output
(quoted, at most ``SHOWN`` names and the number of the others).
A file is copied up to the size it had when it was opened. The copy is taken while Home Assistant
runs; it writes its stored files by writing a temporary file and renaming it over the old one, so
a file copied is always one it wrote whole. An entry that disappears while the copy is made
(such a temporary file), or that is a link by the time it is opened, is left out without a word.

The copy is removed when the check is over, whatever its outcome, also on an error, Ctrl-C or
SIGTERM; one left by a kill or a power cut is removed by the next update (``clean_leftovers``).
It lives in ``.cave/ops``, which no snapshot and no backup holds, and is root's alone on the
server. It never needs more room than the snapshot that the update has made sure of before
(``update.check_release``): it is a part of what the snapshot copies, and it is gone before the
snapshot is taken.
"""

from __future__ import annotations

import errno
import os
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from .. import nofollow
from ..context import Context
from . import _server

PRECHECK_DIR = "precheck"
"""``CAVE_DATA/.cave/ops/precheck``: the stand-in state directory of the configuration check."""

DATABASE = "home-assistant_v2.db"
"""The recorder's database: with its ``-wal``, ``-shm`` and ``-journal`` files, and the copies the
recorder makes of a damaged one (``home-assistant_v2.db.corrupt.<time>``), all named after it."""
LOG = "home-assistant.log"
"""Home Assistant's log, with ``.1``, ``.old`` and ``.fault`` beside it."""
BACKUPS = "backups"
"""Home Assistant's own backups (its ``backup`` integration)."""
UPDATE_MOUNTS = (".cave/update/status", ".cave/update/request")
"""The state directory's paths besides ``homeassistant`` that ``compose.yaml`` mounts into Home
Assistant's container."""
SHOWN = 20
"""How many names of entries left out of the copy the output shows; the rest are counted."""
CHUNK = 1024 * 1024
_NEW = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC
_GONE = (errno.ENOENT, errno.ENOTDIR, *nofollow.LINK_ERRORS)
"""What opening an entry gives when it disappeared or became a link (or its directory did) since
it was looked at."""


def left_out(name: str) -> bool:
    """Whether the entry ``name`` at the top of ``/config`` stays out of the copy."""
    return name.startswith((DATABASE, LOG)) or name == BACKUPS


def named(paths: list[str]) -> str:
    """``paths`` for the output: each quoted by ``repr``, which escapes whatever a name in
    ``/config`` may hold (a line break, a control character), the first ``SHOWN`` of them and the
    number of the others."""
    shown = ", ".join(repr(path) for path in paths[:SHOWN])
    rest = len(paths) - SHOWN
    return f"{shown} and {rest} more" if rest > 0 else shown


def precheck_dir(ctx: Context) -> Path:
    return _server.ops_dir(ctx) / PRECHECK_DIR


@contextmanager
def config_copy(ctx: Context) -> Iterator[Path]:
    """Make the stand-in state directory with a copy of ``/config``, yield it, remove it.

    The stand-in is made anew (one left behind is removed first) as a directory of the commands'
    own (``_server.require_own_directory``); every directory in it is made with mode 0700. A
    failure to copy raises ``OSError`` (``nofollow.NotRegularFile`` when
    ``CAVE_DATA/homeassistant`` is a link or not a directory) after the partial copy is removed.
    The entries left out because they are neither regular files nor directories are named. A
    failure to remove the copy afterwards is a warning: the next update removes it.
    """
    folder = precheck_dir(ctx)
    _server.remove(folder)
    try:
        _server.require_own_directory(folder, create=0o700)
        skipped = copy_config(ctx.paths.ha_config, ctx.paths.data, folder / "homeassistant")
        if skipped:
            ctx.say(
                "Left out of the copy for the configuration check, as neither regular files nor "
                f"directories: {named(skipped)}."
            )
        for mount in UPDATE_MOUNTS:
            path = folder
            for part in Path(mount).parts:
                path = path / part
                path.mkdir(mode=0o700, exist_ok=True)
        yield folder
    finally:
        try:
            _server.remove(folder)
        except OSError as error:
            ctx.warn(
                f"The copy of the state that the configuration check ran on could not be removed: "
                f"{error}. The next update removes it."
            )


def copy_config(config: Path, data: Path, target: Path) -> list[str]:
    """Copy ``config`` (below ``data``) to the new directory ``target`` without the entries that
    ``left_out`` names, with the owners (as root), modes and times of the live entries; return
    the paths, relative to ``config``, that were left out as neither regular files nor
    directories. See the module for how the state is read.

    The walk goes depth first, in the order of the names, without recursion: ``below`` holds the
    directories open on the way down, each with the names still to copy, so that a tree of any
    depth is copied, or fails with an ``OSError`` (too many open files), and never ends in
    Python's ``RecursionError``. Every descriptor is closed, whatever the outcome."""
    skipped: list[str] = []
    below: list[_Open] = []
    try:
        _enter(below, nofollow.open_directory(config, data), target, "")
        while below:
            here = below[-1]
            name = next(here.names, None)
            if name is None:
                below.pop()
                try:
                    _finish(here.target, here.info)
                finally:
                    os.close(here.fd)
                continue
            if not here.relative and left_out(name):
                continue
            where = f"{here.relative}{name}"
            try:
                info = os.stat(name, dir_fd=here.fd, follow_symlinks=False)
            except FileNotFoundError:
                continue
            if stat.S_ISDIR(info.st_mode):
                child = _open_subdirectory(here.fd, name)
                if child is not None:
                    _enter(below, child, here.target / name, f"{where}/")
            elif stat.S_ISREG(info.st_mode):
                _copy_file(here.fd, name, here.target / name, where, skipped)
            else:
                skipped.append(where)
    finally:
        for left in below:
            os.close(left.fd)
    return skipped


@dataclass
class _Open:
    """A directory of the live tree open in the walk, and its copy."""

    fd: int
    info: os.stat_result
    target: Path
    relative: str
    names: Iterator[str]


def _enter(below: list[_Open], fd: int, target: Path, relative: str) -> None:
    """Make ``target`` for the opened directory ``fd`` and put it on top of ``below``, which
    closes it in the end; ``fd`` is closed here when that fails."""
    try:
        info = os.fstat(fd)
        names = sorted(os.listdir(fd))
        target.mkdir(mode=0o700)
    except BaseException:
        os.close(fd)
        raise
    below.append(_Open(fd, info, target, relative, iter(names)))


def _open_subdirectory(directory: int, name: str) -> int | None:
    """The directory ``name`` of the opened ``directory``, opened; ``None`` when it is gone."""
    try:
        return os.open(name, nofollow.DIRECTORY, dir_fd=directory)
    except OSError as error:
        if error.errno in _GONE:
            return None
        raise


def _copy_file(directory: int, name: str, target: Path, where: str, skipped: list[str]) -> None:
    """The regular file ``name`` of the opened ``directory``, up to the size it has when opened."""
    try:
        source = os.open(name, nofollow.FILE, dir_fd=directory)
    except OSError as error:
        if error.errno in _GONE:
            return
        raise
    try:
        info = os.fstat(source)
        if not stat.S_ISREG(info.st_mode):
            skipped.append(where)
            return
        os.set_blocking(source, True)
        copy = os.open(target, _NEW, 0o600)
        try:
            left = info.st_size
            while left > 0:
                chunk = os.read(source, min(CHUNK, left))
                if not chunk:
                    break
                _write_all(copy, chunk)
                left -= len(chunk)
            if _server.is_root():
                os.fchown(copy, info.st_uid, info.st_gid)
            os.fchmod(copy, stat.S_IMODE(info.st_mode))
            os.utime(copy, ns=(info.st_atime_ns, info.st_mtime_ns))
        finally:
            os.close(copy)
    finally:
        os.close(source)


def _write_all(fd: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        view = view[os.write(fd, view) :]


def _finish(directory: Path, info: os.stat_result) -> None:
    if _server.is_root():
        os.chown(directory, info.st_uid, info.st_gid)
    os.chmod(directory, stat.S_IMODE(info.st_mode))
    os.utime(directory, ns=(info.st_atime_ns, info.st_mtime_ns))
