"""Reading a file back from the provider: the download into a file of root's own, the decryption,
and the monthly test (docs/offsite.md).

A downloaded file is untrusted until its SHA-256 is the one kept at its upload. The archive in it
is unpacked only by the code of ``cave restore``, with its checks, into a private directory in
``CAVE_DATA/.cave/ops``, which no backup holds; this release's validators then read that copy,
never the live ``cave/``. What this returns as a reason is fixed words only: it goes into a
message, an alert and ``cave status``.
"""

from __future__ import annotations

import dataclasses
import hashlib
import os
import sqlite3
import tarfile
import urllib.parse
from dataclasses import dataclass
from pathlib import Path

from .. import offsite
from ..context import Context
from ..errors import CaveError
from ..paths import Paths
from . import _offsite_keys as keys
from . import _offsite_provider as provider
from . import _server
from .restore import _Archive, run_validators

WORK = "offsite"
"""The private directory of the test, in ``CAVE_DATA/.cave/ops``."""
MARGIN = 256 * 1024 * 1024
UNPACKED_GUESS = 8
"""Times the encrypted size, where the size of the unpacked archive is not known."""
AGE_TIMEOUT = 3600.0
HA_DATABASE = "homeassistant/home-assistant_v2.db"

PASSED, FAILED, UNFINISHED = "passed", "failed", "unfinished"

CHANGED = "the file at the provider is not the one that was uploaded (changed or cut)"
FOREIGN = "the newest file at the provider is not one this server uploaded"
MISSING = "the newest uploaded file is no longer at the provider"
NO_DOWNLOAD = "the file could not be downloaded"
NO_SPACE = "too little free space for the test"
NO_AGE = "the file could not be decrypted: age did not run to its end"
UNDECRYPTABLE = "no key on this server opens the file, or it is damaged"
NOT_A_BACKUP = "what is in the file is not a backup that cave restore accepts"
NO_HA_DATABASE = "Home Assistant's database is not in the backup as a readable copy"
BAD_DATABASE = "a database in the backup fails SQLite's integrity check"
REJECTED = "this release's validators do not accept the home's files in the backup"
NOT_CHECKED = "a validator could not run"
NOT_UNPACKED = "the backup could not be unpacked (a full disk?)"


@dataclass(frozen=True)
class Outcome:
    outcome: str
    reason: str | None = None
    name: str | None = None
    sha256: str | None = None
    unpacked: int | None = None


class Changed(CaveError):
    """What came is not of the size the provider's list said."""


def download(ctx: Context, target: offsite.Target, name: str, into: Path, size: int) -> str:
    """Download ``name`` into the new file ``into`` (0600), at most ``size`` bytes of it; return
    the SHA-256 of what came. Block by block: nothing is held in memory whole."""
    digest = hashlib.sha256()
    written = 0
    fd = os.open(into, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as handle:

        def sink(block: bytes) -> None:
            nonlocal written
            written += len(block)
            if written > size:
                raise Changed(CHANGED)
            digest.update(block)
            handle.write(block)

        provider.download(ctx, target, name, sink)
    if written != size:
        raise Changed(CHANGED)
    return digest.hexdigest()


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


def check_archive(path: Path) -> None:
    """The checks ``cave restore`` makes on an archive as a whole."""
    _Archive(path)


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


def work_directory(ctx: Context) -> Path:
    return _server.ops_dir(ctx) / WORK


def run_test(
    ctx: Context,
    target: offsite.Target,
    record: offsite.Record,
    listing: dict[str, int | None],
) -> Outcome | None:
    """The monthly test of the newest file; ``None`` when there is nothing to test yet."""
    names = set(record.files) | {name for name in listing if offsite.is_final(name)}
    name = offsite.newest_name(names)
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
    _server.require_own_ops(ctx)
    work = work_directory(ctx)
    _server.remove(work)
    try:
        work.mkdir(mode=0o700, parents=True)
        return _test(ctx, target, name, entry, size, work)
    except OSError:
        return Outcome(UNFINISHED, NOT_UNPACKED, name)
    finally:
        _server.remove(work)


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
