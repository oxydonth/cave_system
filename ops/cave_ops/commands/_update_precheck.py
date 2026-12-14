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
directory. The copy is taken while Home Assistant runs; it writes its stored files by writing a
temporary file and renaming it over the old one, so a file copied is always one it wrote whole,
and a file that disappears while the copy is made (such a temporary file) is skipped.

The copy is removed when the check is over, whatever its outcome, also on an error, Ctrl-C or
SIGTERM; one left by a kill or a power cut is removed by the next update (``clean_leftovers``).
It lives in ``.cave/ops``, which no snapshot and no backup holds, and is root's alone on the
server. It never needs more room than the snapshot that the update has made sure of before
(``update.check_release``): it is a part of what the snapshot copies, and it is gone before the
snapshot is taken.
"""

from __future__ import annotations

import os
import shutil
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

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


def left_out(name: str) -> bool:
    """Whether the entry ``name`` at the top of ``/config`` stays out of the copy."""
    return name.startswith((DATABASE, LOG)) or name == BACKUPS


def precheck_dir(ctx: Context) -> Path:
    return _server.ops_dir(ctx) / PRECHECK_DIR


@contextmanager
def config_copy(ctx: Context) -> Iterator[Path]:
    """Make the stand-in state directory with a copy of ``/config``, yield it, remove it.

    The stand-in is made anew (one left behind is removed first) as a directory of the commands'
    own (``_server.require_own_directory``). A failure to copy raises ``OSError`` after the
    partial copy is removed. A failure to remove it afterwards is a warning: the next update
    removes it.
    """
    folder = precheck_dir(ctx)
    _server.remove(folder)
    try:
        _server.require_own_directory(folder, create=0o700)
        _copy_config(ctx.paths.ha_config, folder / "homeassistant")
        for mount in UPDATE_MOUNTS:
            (folder / mount).mkdir(parents=True, mode=0o700)
        yield folder
    finally:
        try:
            _server.remove(folder)
        except OSError as error:
            ctx.warn(
                f"The copy of the state that the configuration check ran on could not be removed: "
                f"{error}. The next update removes it."
            )


def _copy_config(source: Path, target: Path) -> None:
    """``source`` to ``target`` without the entries ``left_out`` names, as ``_copy`` does."""
    info = source.lstat()
    target.mkdir(mode=0o700)
    for name in sorted(os.listdir(source)):
        if not left_out(name):
            _copy(source / name, target / name)
    _finish(target, info)


def _copy(source: Path, target: Path) -> None:
    """A file, symbolic link or directory tree with its modes, times and, as root, owners, like
    ``_server.copy_entry``, except that an entry that disappears while it is copied is skipped:
    Home Assistant keeps running and writing. Sockets, pipes and devices are skipped too."""
    try:
        info = source.lstat()
        if stat.S_ISLNK(info.st_mode):
            os.symlink(os.readlink(source), target)
            _keep_owner(target, info)
        elif stat.S_ISDIR(info.st_mode):
            names = sorted(os.listdir(source))
            target.mkdir(mode=0o700)
            for name in names:
                _copy(source / name, target / name)
            _finish(target, info)
        elif stat.S_ISREG(info.st_mode):
            shutil.copy2(source, target, follow_symlinks=False)
            _keep_owner(target, info)
            os.chmod(target, stat.S_IMODE(info.st_mode))
    except FileNotFoundError:
        if os.path.lexists(source):
            raise
        _server.remove(target)  # what was copied of it before it disappeared


def _finish(directory: Path, info: os.stat_result) -> None:
    _keep_owner(directory, info)
    os.chmod(directory, stat.S_IMODE(info.st_mode))
    os.utime(directory, ns=(info.st_atime_ns, info.st_mtime_ns))


def _keep_owner(path: Path, info: os.stat_result) -> None:
    if _server.is_root():
        os.lchown(path, info.st_uid, info.st_gid)
