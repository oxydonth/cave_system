"""Files in the state directory and the checkout, read and written without following a symbolic
link.

The state directory (``CAVE_DATA``) holds the services' own directories, Home Assistant's
``/config`` among them (``CAVE_DATA/homeassistant``), and ``cave`` reads and writes some files
there: the applied copies, the staged copies the validators judge, the dashboard, the script
token. Some commands do so as root (``update``, ``backup``, any command run with ``sudo``).
They reach such a file only through real directories and accept only a regular file: each
directory below the state directory is opened from its parent with ``O_NOFOLLOW |
O_DIRECTORY``, the file itself with ``O_NOFOLLOW``, and its type is checked on the open
descriptor. A symbolic link anywhere below the state directory, or a file that is not a regular
file (a pipe, a device), is refused with ``NotRegularFile``, and nothing behind it is read or
written. The state directory itself may be reached through a link: it is the owner's choice.

The checkout's own files are read the same way, with the checkout as ``top``: ``.env`` (by
``backup`` and ``restore``) and ``compose.override.yaml`` (by ``restore``).
"""

from __future__ import annotations

import errno
import os
import secrets
import shutil
import stat
import tempfile
from contextlib import suppress
from pathlib import Path
from types import TracebackType

from .texts import msg

_DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
# O_NONBLOCK: opening a pipe must not wait for a writer; the type check then refuses it.
_FILE = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_NOCTTY | os.O_CLOEXEC
_NEW = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC
# What opening a link with O_NOFOLLOW gives: ELOOP on Linux and macOS, EMLINK on FreeBSD; a
# directory part that is a file gives ENOTDIR.
_LINK = (errno.ELOOP, errno.EMLINK)
_LETTERS = "abcdefghijklmnopqrstuvwxyz0123456789_"
DIRECTORY = _DIRECTORY
"""The flags that open a directory without following a link (with ``dir_fd``: its parent's)."""
FILE = _FILE
"""The flags that open a file for reading without following a link or waiting on a pipe; check
its type on the descriptor, then ``os.set_blocking(fd, True)``."""
LINK_ERRORS = _LINK
"""The ``errno`` values of opening a link with ``O_NOFOLLOW``."""


class NotRegularFile(OSError):
    """A path in the state directory that is a symbolic link, passes through one, or is not a
    regular file (a directory part: not a directory). Nothing behind it was read or written."""


def _with_path(error: OSError, path: Path) -> OSError:
    """``error`` naming the whole ``path`` rather than the part opened from its parent."""
    return type(error)(error.errno, error.strerror, str(path))


def _parts(path: Path, top: Path) -> tuple[str, ...]:
    parts = path.relative_to(top).parts
    if ".." in parts:
        raise ValueError(f"{path} is not inside {top}")
    return parts


def open_directory(directory: Path, top: Path, *, make: bool = False) -> int:
    """A descriptor of ``directory`` (``top`` or a directory below it), each part opened from its
    parent without following a link; with ``make``, missing parts are made first, as
    ``Path.mkdir(parents=True)`` makes them. The caller closes it."""
    fd = os.open(top, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    current = top
    try:
        for part in _parts(directory, top):
            current = current / part
            if make:
                with suppress(FileExistsError):
                    os.mkdir(part, dir_fd=fd)
            try:
                child = os.open(part, _DIRECTORY, dir_fd=fd)
            except OSError as error:
                if error.errno in (*_LINK, errno.ENOTDIR):
                    raise NotRegularFile(msg("error.linked_directory", path=current)) from error
                raise _with_path(error, current) from error
            os.close(fd)
            fd = child
    except BaseException:
        os.close(fd)
        raise
    return fd


def open_file(path: Path, top: Path) -> int:
    """A read-only descriptor of the regular file ``path`` below ``top`` (see the module). The
    caller closes it. A missing file or directory raises ``FileNotFoundError`` as before."""
    parent = open_directory(path.parent, top)
    try:
        fd = os.open(path.name, _FILE, dir_fd=parent)
    except OSError as error:
        if error.errno in _LINK:
            raise NotRegularFile(msg("error.linked_file", path=path)) from error
        raise _with_path(error, path) from error
    finally:
        os.close(parent)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise NotRegularFile(msg("error.not_regular", path=path))
        os.set_blocking(fd, True)
    except BaseException:
        os.close(fd)
        raise
    return fd


def read_bytes_and_mode(path: Path, top: Path) -> tuple[bytes, int]:
    """The bytes and permission bits of the regular file ``path`` below ``top``."""
    with os.fdopen(open_file(path, top), "rb") as handle:
        return handle.read(), stat.S_IMODE(os.fstat(handle.fileno()).st_mode)


def read_bytes(path: Path, top: Path) -> bytes:
    """The bytes of the regular file ``path`` below ``top``."""
    return read_bytes_and_mode(path, top)[0]


def holds(path: Path, top: Path, content: bytes) -> bool:
    """Whether ``path`` is a regular file below ``top`` with exactly ``content``. A missing file,
    a link or anything else that is not such a file does not hold it."""
    try:
        return read_bytes(path, top) == content
    except (FileNotFoundError, NotRegularFile):
        return False


def remove(path: Path, top: Path) -> bool:
    """Remove ``path`` below ``top`` (a link itself, never what it points to), through its
    directory opened without following a link. Returns whether something was removed: nothing is
    when it is missing or its directory is a link or not a directory."""
    try:
        directory = open_directory(path.parent, top)
    except (FileNotFoundError, NotRegularFile):
        return False
    try:
        os.unlink(path.name, dir_fd=directory)
    except FileNotFoundError:
        return False
    finally:
        os.close(directory)
    return True


def make_directory(parent: int, name: str, mode: int, *, exist_ok: bool = False) -> int:
    """A descriptor of the new directory ``name`` in the opened ``parent``, made with ``mode``
    (less the umask) and opened without following a link; with ``exist_ok`` one that is there
    is opened instead. The caller closes it."""
    try:
        os.mkdir(name, mode, dir_fd=parent)
    except FileExistsError:
        if not exist_ok:
            raise
    return os.open(name, _DIRECTORY, dir_fd=parent)


def remove_tree(path: Path, top: Path) -> None:
    """Remove ``path`` below ``top`` through its directory opened without following a link: a
    link or a file itself, or a directory with everything in it, each directory opened from its
    parent's descriptor and checked to be the one looked at (``shutil.rmtree`` with ``dir_fd``),
    so that no link is followed. Nothing when it or its directory is missing; ``NotRegularFile``
    when its directory is a link or not a directory."""
    try:
        directory = open_directory(path.parent, top)
    except FileNotFoundError:
        return
    try:
        try:
            info = os.stat(path.name, dir_fd=directory, follow_symlinks=False)
        except FileNotFoundError:
            return
        if stat.S_ISDIR(info.st_mode):
            shutil.rmtree(path.name, dir_fd=directory)
        else:
            os.unlink(path.name, dir_fd=directory)
    finally:
        os.close(directory)


def _create(directory: int, prefix: str, suffix: str) -> tuple[int, str]:
    """A new file, mode 0600, under a name of its own in the opened ``directory``."""
    for _ in range(tempfile.TMP_MAX):
        name = prefix + "".join(secrets.choice(_LETTERS) for _ in range(8)) + suffix
        try:
            return os.open(name, _NEW, 0o600, dir_fd=directory), name
        except FileExistsError:
            continue
    raise FileExistsError(errno.EEXIST, "no unused name for a new file", prefix)


def replace(
    path: Path,
    top: Path,
    content: bytes,
    mode: int,
    prefix: str,
    *,
    keep_owner: bool = False,
    directory_owner: bool = False,
    regular_only: bool = False,
    make: bool = True,
) -> None:
    """Replace ``path`` below ``top`` with ``content`` and ``mode`` in one step: a new file in the
    same directory (made when missing and ``make``), renamed over it. A link at ``path`` is
    replaced, never followed, unless ``regular_only``, which refuses a ``path`` that exists and is
    not a regular file (``NotRegularFile``).

    ``keep_owner``, as root: the new file gets the owner of the one it replaces, or of its
    directory when there is none, both taken without following a link and set on the open file.
    ``directory_owner``, as root: the owner of its directory, whoever had the replaced file.
    """
    directory = open_directory(path.parent, top, make=make)
    try:
        owner: tuple[int, int] | None = None
        info: os.stat_result | None = None
        if regular_only or keep_owner:
            try:
                info = os.stat(path.name, dir_fd=directory, follow_symlinks=False)
            except FileNotFoundError:
                info = None
            if regular_only and info is not None and not stat.S_ISREG(info.st_mode):
                raise NotRegularFile(msg("error.not_replaced", path=path))
        if (keep_owner or directory_owner) and os.geteuid() == 0:
            known = os.fstat(directory) if directory_owner or info is None else info
            owner = (known.st_uid, known.st_gid)
        fd, name = _create(directory, prefix, ".tmp")
        try:
            with os.fdopen(fd, "wb") as handle:
                os.fchmod(handle.fileno(), mode)
                if owner is not None:
                    os.fchown(handle.fileno(), *owner)
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(name, path.name, src_dir_fd=directory, dst_dir_fd=directory)
        except BaseException:
            with suppress(FileNotFoundError):
                os.unlink(name, dir_fd=directory)
            raise
    finally:
        os.close(directory)


class Staging:
    """New files for one run in ``directory`` below ``top`` (made when missing), each under a
    name of its own, all removed by ``close``. The directory is opened once, without following a
    link, and every file is made and removed through that descriptor."""

    def __init__(self, directory: Path, top: Path) -> None:
        self.directory = directory
        self._fd = open_directory(directory, top, make=True)
        self._names: list[str] = []

    def add(self, content: bytes, prefix: str, suffix: str, mode: int) -> str:
        """Stage ``content`` with ``mode``; returns the file's name in the directory."""
        fd, name = _create(self._fd, prefix, suffix)
        self._names.append(name)
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
            os.fchmod(handle.fileno(), mode)
        return name

    def close(self) -> None:
        try:
            for name in self._names:
                with suppress(FileNotFoundError):
                    os.unlink(name, dir_fd=self._fd)
        finally:
            os.close(self._fd)

    def __enter__(self) -> Staging:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()
