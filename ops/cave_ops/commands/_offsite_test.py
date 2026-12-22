"""Reading a file back from the provider: the hash of what comes, the download into root's work
directory, the decryption, and the monthly test (docs/offsite.md).

A downloaded file is untrusted until its SHA-256 is the one kept at its upload. The archive in it
is unpacked only by the code of ``cave restore``, with its checks, into root's work directory
(``offsite.PRIVATE_BELOW``), outside ``CAVE_DATA`` and ``CAVE_BACKUP_DIR``, so that no backup can
hold it; this release's validators then read that copy, never the live ``cave/``. What this
returns as a reason is fixed words only: it goes into a message, an alert and ``cave status``.
"""

from __future__ import annotations

import dataclasses
import datetime
import hashlib
import os
import sqlite3
import tarfile
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .. import offsite
from ..context import Context
from ..errors import CaveError
from ..offsite import (
    BAD_DATABASE,
    CHANGED,
    FOREIGN,
    MISSING,
    NO_AGE,
    NO_DOWNLOAD,
    NO_HA_DATABASE,
    NO_SPACE,
    NOT_A_BACKUP,
    NOT_CHECKED,
    NOT_UNPACKED,
    REJECTED,
    STALE,
    UNDECRYPTABLE,
)
from ..paths import Paths
from . import _offsite_keys as keys
from . import _offsite_provider as provider
from . import _server
from .restore import _Archive, run_validators

MARGIN = 256 * 1024 * 1024
UNPACKED_GUESS = 8
"""Times the encrypted size, where the size of the unpacked archive is not known."""
AGE_TIMEOUT = 3600.0
CREATED_SLACK = (-300.0, 2 * 3600.0)
"""How long before and after the time in its name a backup's manifest may say it was made:
``cave backup`` names the archive, then writes it."""
HA_DATABASE = "homeassistant/home-assistant_v2.db"

PASSED, FAILED, UNFINISHED = "passed", "failed", "unfinished"


@dataclass(frozen=True)
class Outcome:
    outcome: str
    reason: str | None = None
    name: str | None = None
    sha256: str | None = None
    unpacked: int | None = None


class Changed(CaveError):
    """What came is not of the size the provider's list said."""


def receive(
    ctx: Context,
    target: offsite.Target,
    name: str,
    size: int,
    write: Callable[[bytes], object] = len,
) -> str:
    """``name`` as it comes from the provider, block by block and at most ``size`` bytes of it:
    handed to ``write`` (by default nowhere: no file) and hashed. Returns the SHA-256."""
    digest = hashlib.sha256()
    written = 0

    def sink(block: bytes) -> None:
        nonlocal written
        written += len(block)
        if written > size:
            raise Changed(CHANGED)
        digest.update(block)
        write(block)

    provider.download(ctx, target, name, sink)
    if written != size:
        raise Changed(CHANGED)
    return digest.hexdigest()


def download(ctx: Context, target: offsite.Target, name: str, into: Path, size: int) -> str:
    """``receive`` into the new file ``into`` (0600), in root's work directory."""
    fd = os.open(into, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as handle:
        return receive(ctx, target, name, size, handle.write)


def decrypt(ctx: Context, source: Path, into: Path) -> bool:
    """``source`` into the new file ``into`` (0600) with whichever key opens it."""
    arguments = [part for path in keys.identities(ctx).values() for part in ("-i", str(path))]
    if not arguments:
        raise CaveError(
            "there is no key: `sudo ./cave offsite --import-key` reads the one you kept"
        )
    os.close(os.open(into, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
    result = ctx.runner.run(
        ["age", "-d", *arguments, "-o", str(into), str(source)], timeout=AGE_TIMEOUT
    )
    if result.returncode in (124, 127):
        raise CaveError(NO_AGE)
    return result.ok


def made_at_its_name(name: str, manifest: dict[str, Any]) -> bool:
    """Whether the manifest says the backup was made when the file's name says: without the
    record, the only sign that an older backup was put under a newer name."""
    named, created = offsite.stamp(name), _created(manifest)
    if named is None or created is None:
        return False
    return CREATED_SLACK[0] <= created - named <= CREATED_SLACK[1]


def _created(manifest: dict[str, Any]) -> float | None:
    try:
        return datetime.datetime.fromisoformat(manifest["created"]).timestamp()
    except (KeyError, TypeError, ValueError, OverflowError):
        return None


def both_times(name: str, manifest: dict[str, Any]) -> str:
    """The time in the name and the one the manifest gives, so that a difference of hours can be
    told from one of months."""
    created = _created(manifest)
    try:
        made = None if created is None else offsite.when(created)
    except (ValueError, OverflowError, OSError):
        made = None
    said = (
        "its manifest gives no readable time of the backup"
        if made is None
        else f"its manifest says the backup was made {made}"
    )
    return f"The name says {offsite.when(offsite.stamp(name))}; {said}"


def check_archive(name: str, path: Path, any_time: bool = False) -> str:
    """The checks ``cave restore`` makes on an archive as a whole, and, unless ``any_time``, that
    it is the backup ``name`` says. Returns ``both_times``."""
    archive = _Archive(path)
    if not any_time and not made_at_its_name(name, archive.manifest):
        raise CaveError(
            f"{name}: {STALE}. {both_times(name, archive.manifest)}. Nothing was written. If "
            "you know that the clock was corrected while this backup was made, "
            f"`--fetch --name {name} --any-time` takes it."
        )
    return both_times(name, archive.manifest)


def _database_problem(data: Path, archive: _Archive) -> str | None:
    """SQLite's integrity check on every database the manifest lists as copied; Home Assistant's
    own has to be among them. One the backup named as unreadable is not checked."""
    listed = archive.manifest.get("databases")
    if not isinstance(listed, list) or HA_DATABASE not in listed:
        return NO_HA_DATABASE
    members = {member.name for member in archive.data if member.isreg()}
    for name in listed:
        # Only a name that is a file of the archive: the manifest names no other path.
        if not isinstance(name, str) or name not in members:
            return NO_HA_DATABASE if name == HA_DATABASE else BAD_DATABASE
        uri = f"file:{urllib.parse.quote(str(data / name))}?mode=ro&immutable=1"
        try:
            database = sqlite3.connect(uri, uri=True)
            try:
                verdict = database.execute("PRAGMA integrity_check").fetchone()[0]
            finally:
                database.close()
        except sqlite3.Error:
            return BAD_DATABASE
        if verdict != "ok":
            return BAD_DATABASE
    return None


def private_directory(ctx: Context) -> Path:
    """Root's directory of the record, the lock and the work (``offsite.PRIVATE_BELOW``), after
    making sure that it is a directory of this user's own that no other can write."""
    path = offsite.private(ctx.host)
    try:
        return _server.require_own_directory(path, create=0o700)
    except OSError as error:
        raise CaveError(
            f"cannot use {path} ({error.strerror}): run it with sudo; `sudo "
            "/opt/cave/scripts/provision-host.sh --offsite` makes it"
        ) from error


def work_directory(ctx: Context) -> Path:
    return offsite.private(ctx.host) / "work"


def clear_work(ctx: Context) -> None:
    """Remove what an earlier run that was cut off left in the work directory."""
    _server.remove(work_directory(ctx))


def fresh_work(ctx: Context) -> Path:
    clear_work(ctx)
    work = work_directory(ctx)
    work.mkdir(mode=0o700)
    return work


def run_test(
    ctx: Context,
    target: offsite.Target,
    record: offsite.Record,
    listing: dict[str, int | None],
    now: float,
) -> Outcome | None:
    """The monthly test of the newest file; ``None`` when there is nothing to test yet."""
    names = set(record.files) | {name for name in listing if offsite.is_final(name)}
    name = offsite.newest_name(names, now)
    if name is None:
        return None
    entry = record.files.get(name)
    if entry is None:
        return Outcome(FAILED, FOREIGN, name)
    if name not in listing:
        return Outcome(FAILED, MISSING, name)
    size = listing[name]
    if size is None or size != entry.size:
        return Outcome(FAILED, CHANGED, name)
    try:
        return _test(ctx, target, name, entry, size, fresh_work(ctx))
    except OSError:
        return Outcome(UNFINISHED, NOT_UNPACKED, name)
    finally:
        clear_work(ctx)


def _test(
    ctx: Context,
    target: offsite.Target,
    name: str,
    entry: offsite.File,
    size: int,
    work: Path,
) -> Outcome:
    unpacked = entry.unpacked if entry.unpacked is not None else size * UNPACKED_GUESS
    # Before the download: it, the decrypted archive (as large, encryption adds next to nothing)
    # and the unpacked state.
    if _server.free_bytes(work) < 2 * size + unpacked + MARGIN:
        return Outcome(UNFINISHED, NO_SPACE, name)
    encrypted, plain, data = work / "file.age", work / "archive.tar.gz", work / "data"
    try:
        sha256 = download(ctx, target, name, encrypted, size)
    except Changed:
        return Outcome(FAILED, CHANGED, name)
    except CaveError:
        return Outcome(UNFINISHED, NO_DOWNLOAD, name)
    if entry.sha256 is not None and sha256 != entry.sha256:
        return Outcome(FAILED, CHANGED, name)
    try:
        opened = decrypt(ctx, encrypted, plain)
    except CaveError:
        return Outcome(UNFINISHED, NO_AGE, name)
    if not opened:
        return Outcome(FAILED, UNDECRYPTABLE, name)
    encrypted.unlink()
    try:
        archive = _Archive(plain)
        if _server.free_bytes(work) < archive.size + MARGIN:
            return Outcome(UNFINISHED, NO_SPACE, name)
        data.mkdir(mode=0o700)
        info = ctx.paths.root.stat()
        archive.extract(data, archive.owners(info.st_uid, info.st_gid))
    except (CaveError, tarfile.TarError, EOFError, ValueError, KeyError, TypeError, AttributeError):
        return Outcome(FAILED, NOT_A_BACKUP, name)
    if not made_at_its_name(name, archive.manifest):
        return Outcome(FAILED, STALE, name)
    done = Outcome(PASSED, None, name, sha256, archive.size)
    problem = _database_problem(data, archive)
    if problem is not None:
        return dataclasses.replace(done, outcome=FAILED, reason=problem)
    unreadable = archive.manifest.get("unreadable_databases")
    if unreadable:
        ctx.warn(f"The backup itself named these as unreadable databases: {unreadable}.")
    staged = dataclasses.replace(
        ctx,
        paths=Paths(root=ctx.paths.root, data=data),
        compose_env={**ctx.compose_env, "CAVE_DATA": str(data)},
    )
    if not staged.paths.heating_applied.is_file():
        return dataclasses.replace(done, outcome=FAILED, reason=REJECTED)
    rejected, unchecked = run_validators(staged)
    if rejected:
        return dataclasses.replace(done, outcome=FAILED, reason=REJECTED)
    if unchecked:
        return dataclasses.replace(done, outcome=UNFINISHED, reason=NOT_CHECKED)
    return done
