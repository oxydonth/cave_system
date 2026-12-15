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
A file is copied up to the size it had when it was opened.

The copy is written through open directories, as it is read: the stand-in itself is made and
opened from its directory's descriptor, reached from the state directory without following a
link, and checked to be the commands' own on its descriptor; each directory of the copy is made
and opened from its parent's descriptor, each file is made there with ``O_EXCL | O_NOFOLLOW``,
owners, modes and times are set on the open descriptors, and the copy is removed through its
directories' descriptors as well (``nofollow.remove_tree``), here and by the next update's
``clean_leftovers``.

The copy is taken while Home Assistant runs; it writes its stored files by writing a temporary
file and renaming it over the old one, so a file copied is always one it wrote whole. An entry
that disappears while the copy is made (such a temporary file), or that is a link by the time it
is opened, is left out without a word.

The copy is removed when the check is over, whatever its outcome, also on an error, Ctrl-C or
SIGTERM; one left by a kill or a power cut is removed by the next update (``clean_leftovers``).
It lives in ``.cave/ops``, which no snapshot and no backup holds, and is root's alone on the
server. It never needs more room than the snapshot that the update has made sure of before
(``update.check_release``): it is a part of what the snapshot copies, and it is gone before the
snapshot is taken.

``cave check`` runs Home Assistant's ``check_config`` on such a copy as well, never on the live
``/config``: before ``up``, the checked-out release's Home Assistant may be newer than the one that
wrote the stored files. Its stand-in (``check_dir``) is root's ``CAVE_DATA/.cave/ops/check`` when
root runs it, and ``CAVE_DATA/.cave/check``, a record of the commands (``_server.NOT_STATE``) like
``.cave/ops``, when the service user does; it is made while the command holds the lock and removed
when the check is over. The service user's copy keeps read, write and search on every directory
for that user, so that it can always remove it. ``cave check`` may run as the service user, which
cannot read what root's containers keep to themselves (Home Assistant's ``.storage/auth``, for
example): it leaves out what it may not open and names it, where the update, which runs as root
and must copy everything, fails.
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
from ..errors import CaveError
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


def check_dir(ctx: Context) -> Path:
    """The stand-in state directory of ``cave check``: as root ``CAVE_DATA/.cave/ops/check``, in
    root's own ``.cave/ops`` as the update's (the caller makes sure of it with
    ``_server.require_own_ops``), and as any other user ``CAVE_DATA/.cave/check``, in ``.cave``,
    which is the service user's. So a copy that root left behind never stands in the way of the
    service user's next check."""
    if _server.is_root():
        return _server.ops_dir(ctx) / _server.CHECK_DIR
    return _server.cave_dir(ctx) / _server.CHECK_DIR


def removed_by(folder: Path, for_check: bool) -> str:
    """What removes the stand-in ``folder`` of ``cave check`` when this run could not, for a
    message; nothing for the update's, which root failed to remove just now."""
    if not for_check:
        return ""
    if _server.is_root():
        return "The next `sudo ./cave check` or update removes it."
    return (
        f"The next `cave check` as this user removes it; if it cannot, `sudo rm -r {folder}` does."
    )


@contextmanager
def config_copy(ctx: Context, *, for_check: bool = False) -> Iterator[Path]:
    """Make the stand-in state directory with a copy of ``/config``, yield it, remove it.

    The stand-in is the update's (``precheck_dir``), or with ``for_check`` that of ``cave check``
    (``check_dir``). It is made anew (one left behind is removed first) from its directory's
    descriptor and checked to be a directory of the commands' own on its own descriptor
    (``_server.require_own_descriptor``); every directory in it is made with mode 0700. A
    failure to copy raises ``OSError`` (``nofollow.NotRegularFile`` when
    ``CAVE_DATA/homeassistant`` is a link or not a directory) after the partial copy is removed;
    with ``for_check``, an entry this user may not open is left out instead. The entries left
    out, but for those ``left_out`` names, are named. A stand-in left behind that cannot be
    removed is a ``CaveError`` that names the command which removes it; a directory of the
    stand-in's path that is a link or not a directory is ``nofollow.NotRegularFile`` that names
    it; a failure to remove the copy afterwards is a warning that says what removes it
    (``removed_by``).
    """
    folder = check_dir(ctx) if for_check else precheck_dir(ctx)
    data = ctx.paths.data
    unreadable: list[str] | None = [] if for_check else None
    try:
        remove_stand_in(folder, data)
    except nofollow.NotRegularFile:
        raise  # its directory is a link or not a directory: nothing is left there
    except OSError as error:
        way = removed_by(folder, for_check)
        raise CaveError(
            f"{folder} is left from an earlier configuration check and cannot be removed "
            f"({error})" + (f". {way}" if way else "")
        ) from error
    try:
        stand_in = _make_stand_in(folder, data)
        try:
            skipped = copy_config(ctx.paths.ha_config, data, stand_in, "homeassistant", unreadable)
            if skipped:
                ctx.say(
                    "Left out of the copy for the configuration check, as neither regular files "
                    f"nor directories: {named(skipped)}."
                )
            if unreadable:
                ctx.say(
                    "Left out of the copy for the configuration check, as this user may not read "
                    f"them (`sudo ./cave check` copies them too): {named(unreadable)}."
                )
            for mount in UPDATE_MOUNTS:
                _make_directories(stand_in, Path(mount).parts)
        finally:
            os.close(stand_in)
        yield folder
    finally:
        try:
            remove_stand_in(folder, data)
        except OSError as error:
            ctx.warn(
                f"The copy of the state that the configuration check ran on could not be removed: "
                f"{error}. {removed_by(folder, for_check) or 'The next update tries again.'}"
            )


def _make_stand_in(folder: Path, data: Path) -> int:
    """The stand-in ``folder`` (below ``data``), made with mode 0700 from its directory's
    descriptor, as the rest of the copy, opened without following a link and checked on its
    descriptor to be one of the commands' own directories (``_server.require_own_descriptor``).
    The caller closes it."""
    parent = nofollow.open_directory(folder.parent, data)
    try:
        try:
            fd = nofollow.make_directory(parent, folder.name, 0o700, exist_ok=True)
        except OSError as error:
            if error.errno in (errno.ENOTDIR, *nofollow.LINK_ERRORS):
                raise nofollow.NotRegularFile(
                    f"{folder} is a symbolic link or not a directory; a link is not followed"
                ) from error
            raise
    finally:
        os.close(parent)
    try:
        _server.require_own_descriptor(fd, folder)
    except BaseException:
        os.close(fd)
        raise
    return fd


def remove_stand_in(folder: Path, data: Path) -> None:
    """Remove the stand-in ``folder`` (below ``data``) with everything in it, if it is there,
    through its directories' descriptors (``nofollow.remove_tree``)."""
    nofollow.remove_tree(folder, data)


def _make_directories(directory: int, parts: tuple[str, ...]) -> None:
    """The directories ``parts`` below the opened ``directory``, each made with mode 0700 when it
    is missing and opened from its parent's descriptor."""
    fd = os.dup(directory)
    try:
        for part in parts:
            child = nofollow.make_directory(fd, part, 0o700, exist_ok=True)
            os.close(fd)
            fd = child
    finally:
        os.close(fd)


def copy_config(
    config: Path, data: Path, into: int, copy: str, unreadable: list[str] | None = None
) -> list[str]:
    """Copy ``config`` (below ``data``) to the new directory ``copy`` in the opened directory
    ``into``, without the entries that ``left_out`` names, with the owners (as root), modes and
    times of the live entries; return the paths, relative to ``config``, that were left out as
    neither regular files nor directories. See the module for how the state is read and the copy
    written. An entry below ``config`` that this user may not open (``PermissionError``) fails
    the copy, or, given the list ``unreadable``, is left out and its path added to it.

    The walk goes depth first, in the order of the names, without recursion: ``below`` holds the
    directories open on the way down, each with the names still to copy, so that a tree of any
    depth is copied, or fails with an ``OSError`` (too many open files), and never ends in
    Python's ``RecursionError``. Every descriptor is closed, whatever the outcome."""
    skipped: list[str] = []
    below: list[_Open] = []
    try:
        _enter(below, nofollow.open_directory(config, data), into, copy, "")
        while below:
            here = below[-1]
            name = next(here.names, None)
            if name is None:
                below.pop()
                try:
                    _finish(here.target, here.info)
                finally:
                    _close(here)
                continue
            if not here.relative and left_out(name):
                continue
            where = f"{here.relative}{name}"
            try:
                info = os.stat(name, dir_fd=here.fd, follow_symlinks=False)
            except FileNotFoundError:
                continue
            except PermissionError:
                if unreadable is None:
                    raise
                unreadable.append(where)
                continue
            if stat.S_ISDIR(info.st_mode):
                child = _open_subdirectory(here.fd, name, where, unreadable)
                if child is not None:
                    _enter(below, child, here.target, name, f"{where}/")
            elif stat.S_ISREG(info.st_mode):
                _copy_file(here.fd, name, here.target, where, skipped, unreadable)
            else:
                skipped.append(where)
    finally:
        for left in below:
            _close(left)
    return skipped


@dataclass
class _Open:
    """A directory of the live tree open in the walk, and its copy, open as well."""

    fd: int
    info: os.stat_result
    target: int
    relative: str
    names: Iterator[str]


def _close(entry: _Open) -> None:
    try:
        os.close(entry.target)
    finally:
        os.close(entry.fd)


def _enter(below: list[_Open], fd: int, into: int, name: str, relative: str) -> None:
    """Make the directory ``name`` in the opened ``into`` for the opened directory ``fd``, open
    it, and put both on top of ``below``, which closes them in the end; ``fd`` is closed here
    when that fails."""
    try:
        info = os.fstat(fd)
        names = sorted(os.listdir(fd))
        target = nofollow.make_directory(into, name, 0o700)
    except BaseException:
        os.close(fd)
        raise
    below.append(_Open(fd, info, target, relative, iter(names)))


def _open_subdirectory(
    directory: int, name: str, where: str, unreadable: list[str] | None
) -> int | None:
    """The directory ``name`` of the opened ``directory``, opened; ``None`` when it is gone, or
    when this user may not open it and ``unreadable`` takes its path."""
    try:
        return os.open(name, nofollow.DIRECTORY, dir_fd=directory)
    except PermissionError:
        if unreadable is None:
            raise
        unreadable.append(where)
        return None
    except OSError as error:
        if error.errno in _GONE:
            return None
        raise


def _copy_file(
    directory: int,
    name: str,
    target: int,
    where: str,
    skipped: list[str],
    unreadable: list[str] | None,
) -> None:
    """The regular file ``name`` of the opened ``directory``, up to the size it has when opened,
    to a new file of the same name in the opened directory ``target``."""
    try:
        source = os.open(name, nofollow.FILE, dir_fd=directory)
    except PermissionError:
        if unreadable is None:
            raise
        unreadable.append(where)
        return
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
        copy = os.open(name, _NEW, 0o600, dir_fd=target)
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


def _finish(directory: int, info: os.stat_result) -> None:
    """The live directory's owner (as root), mode and times for its copy, opened as
    ``directory``. Another user keeps read, write and search for itself (``0o700`` added), or it
    could not remove what it copied into a directory without them (``cave check`` as the service
    user); the check reads the copy as root, so the mode changes nothing it sees."""
    mode = stat.S_IMODE(info.st_mode)
    if _server.is_root():
        os.fchown(directory, info.st_uid, info.st_gid)
    else:
        mode |= 0o700
    os.fchmod(directory, mode)
    os.utime(directory, ns=(info.st_atime_ns, info.st_mtime_ns))
