"""``cave backup``: archive the state directory, ``.env`` and ``compose.override.yaml`` without
stopping anything.

Concept section 11. Runs as root (see ``_server``), holding the lock of section 4.5, so it never
overlaps ``update`` or ``restore``. Home Assistant's database, and any other SQLite database in
the state, is copied with SQLite's online backup, so the copy is consistent although Home
Assistant keeps writing. The archive (``_archives``) goes to ``CAVE_BACKUP_DIR``; the newest
``CAVE_BACKUP_KEEP`` are kept there and, if ``CAVE_BACKUP_COPY_TO`` names a directory, a copy
goes there with the same retention. The checkout's ``compose.override.yaml``, where there is one,
goes into the archive beside ``.env`` (``_archives.add_override``). ``.env`` is read as a regular
file, as the override is (``_archives.add_env``): anything else fails the backup, since an archive
without it could not be restored. Every outcome is reported
through the notification contract, and one whose message is a warning also through an alert
(concept section 4.5): also a value in ``.env`` that cannot be used, which is read inside the part
that turns a failure into both, and a database that was archived as it is because it could not
be read. ``cave restore`` reads the archive back, also on a new server. The garage door's
switch for arrival opening (``.storage/cave_garage.arrival_opening``) is left out, so that it is
off after a restore (concept section 13.4).
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import sqlite3
import tarfile
from pathlib import Path
from typing import Any

from .. import alert, nofollow
from ..context import Context
from ..errors import CaveError
from ..lock import LockBusy
from ..notify import notify
from . import _archives, _releases, _server
from ._common import require_initialised
from ._update_state import load as load_update_record

HELP = "Archive the state and .env without stopping anything (SQLite online backup)"

TITLE = "cave backup"
DEFAULT_DIR = _archives.DEFAULT_DIR
DEFAULT_KEEP = 14


def settings(ctx: Context) -> tuple[Path, int, Path | None]:
    """``CAVE_BACKUP_DIR``, ``CAVE_BACKUP_KEEP`` and ``CAVE_BACKUP_COPY_TO``, checked."""
    directory = _archives.backup_dir(ctx.env)
    raw_keep = ctx.env.get("CAVE_BACKUP_KEEP") or str(DEFAULT_KEEP)
    try:
        keep = int(raw_keep)
    except ValueError:
        keep = 0
    if keep < 1:
        raise CaveError(f"CAVE_BACKUP_KEEP={raw_keep} in .env must be a whole number of at least 1")
    copy_to = ctx.env.get("CAVE_BACKUP_COPY_TO") or None
    return directory, keep, Path(copy_to).expanduser() if copy_to else None


def run(ctx: Context, args: argparse.Namespace) -> int:
    require_initialised(ctx)
    _server.require_state_access(ctx, "backup")
    try:
        with ctx.lock("backup"):
            switch = load_update_record(ctx).switch
            if switch is not None:
                # The state may be half switched or half put back: archiving it now would keep a
                # broken state and, through the retention, push out a good one.
                message = (
                    f"No backup was made: the update to {switch.to_release} was interrupted "
                    f"({switch.phase}) and the state may be incomplete. `sudo ./cave update "
                    "--recover` finishes it; the next backup then runs as usual."
                )
                ctx.warn(message)
                notify(ctx, TITLE, message)
                _alert(ctx, "no backup: an update is interrupted")
                return 1
            restoring = _server.restore_in_progress(ctx)
            if restoring is not None:
                message = (
                    f"No backup was made: a restore of {restoring} was interrupted and the state "
                    "may be half restored. " + _server.RESTORE_WAY_OUT
                )
                ctx.warn(message)
                notify(ctx, TITLE, message)
                _alert(ctx, "no backup: a restore is unfinished")
                return 1
            return _backup(ctx)
    except LockBusy as busy:
        message = f"No backup was made: {busy}."
        ctx.warn(message)
        notify(ctx, TITLE, message)
        _alert(ctx, "no backup: another command was running")
        return 1


WARNINGS = {
    "no backup: an update is interrupted": (
        "No backup was made: an update was interrupted, and the state may be incomplete."
    ),
    "no backup: a restore is unfinished": (
        "No backup was made: a restore stopped half-way, and the state may be half restored."
    ),
    "no backup: another command was running": (
        "No backup was made: another cave command held the lock. The next night tries again."
    ),
    "backup failed": "The backup failed: no new archive was written; the older ones are kept.",
    "backup with an unreadable database": (
        "The backup was written, but a database in the state could not be read (damaged?) and was "
        "archived as it is."
    ),
    "backup copy failed": (
        "The backup was written, but the copy to the second location (CAVE_BACKUP_COPY_TO) failed."
    ),
}
"""What the alert says (``alert.warn_owner``) for each outcome of ``backup`` that is a warning:
fixed words, never the message itself."""


def _alert(ctx: Context, headline: str) -> None:
    alert.warn_owner(ctx, "backup", headline, WARNINGS[headline])


def _release(ctx: Context) -> tuple[str, str | None]:
    described = _server.git(ctx, "describe", "--tags", "--always", "--dirty")
    merged = _server.git(ctx, "tag", "--list", _releases.TAG_PATTERN, "--merged", "HEAD")
    tag = _releases.newest(merged.stdout.split()) if merged.ok else None
    return (described.stdout.strip() if described.ok else "unknown"), (tag.tag if tag else None)


def write_archive(ctx: Context, target: Path) -> dict[str, Any]:
    """Write the archive to ``target``; return its manifest."""
    data = ctx.paths.data
    release, release_tag = _release(ctx)
    databases: list[str] = []
    unreadable: list[str] = []
    left_out: list[str] = []
    owner = ctx.paths.root.stat()
    with (
        _archives.spool_dir(target.parent) as spool_name,
        tarfile.open(target, "w:gz", format=tarfile.PAX_FORMAT) as archive,
    ):
        spool = Path(spool_name)
        try:
            _archives.add_env(archive, ctx.paths.env_file, ctx.paths.root, spool)
        except nofollow.NotRegularFile as error:
            # Without `env` the archive could not be restored: no archive rather than one that
            # would push a restorable one out through the retention.
            raise CaveError(
                f"{error}. .env is read as a regular file, as {_archives.OVERRIDE} is: put the "
                "file itself in its place, then run `sudo ./cave backup`"
            ) from error
        override = _archives.add_override(archive, ctx.paths.root / _archives.OVERRIDE, spool)
        entries = _server.state_entries(data)
        # The switch for arrival opening is left out, so that it is off after a restore
        # (concept section 13.4): `cave_garage` reads a missing file as off.
        switch = ctx.paths.garage_switch
        count = _archives.add_tree(
            archive,
            data,
            (path for path in _server.walk_entries(data, entries) if path != switch),
            spool,
            databases,
            unreadable,
            left_out,
        )
        manifest: dict[str, Any] = {
            "format": _archives.FORMAT,
            "created": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"),
            "release": release,
            "release_tag": release_tag,
            "data": str(data),
            # The service user's ids here; restore maps them to the new server's.
            "owner": {"uid": owner.st_uid, "gid": owner.st_gid},
            "databases": databases,
            "unreadable_databases": unreadable,
            "links_left_out": left_out,
            "entries": count,
            "compose_override": override if override in ("file", "link") else None,
        }
        if override is not None and override not in ("file", "link"):
            manifest["compose_override_left_out"] = override.removeprefix("left out: ")
        manifest_file = spool / "manifest.json"
        manifest_file.write_text(json.dumps(manifest, indent=2) + "\n")
        _archives.add_file(archive, "manifest.json", manifest_file, manifest_file.stat())
    return manifest


def _backup(ctx: Context) -> int:
    partial: Path | None = None
    try:
        # Inside the guarded part: an unusable value in .env is a failure like any other.
        directory, keep, copy_to = settings(ctx)
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        name = _archives.archive_name(directory)
        partial = directory / f".{name}{_archives.PARTIAL}"
        ctx.say(f"Writing {directory / name} ...")
        fd = os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        os.close(fd)
        manifest = write_archive(ctx, partial)
        with open(partial, "rb") as handle:
            os.fsync(handle.fileno())
        archive = directory / name
        os.replace(partial, archive)
        partial = None
        removed = _archives.prune(directory, keep, protect=name)
    except (OSError, sqlite3.Error, tarfile.TarError, CaveError) as error:
        if partial is not None:
            partial.unlink(missing_ok=True)
        message = f"The backup failed: {error}. No new archive was written; older ones are kept."
        ctx.warn(message)
        notify(ctx, TITLE, message)
        _alert(ctx, "backup failed")
        return 1

    size = archive.stat().st_size
    message = (
        f"Backup {name} written to {directory} ({size / 2**20:.1f} MiB, "
        f"{len(manifest['databases'])} database(s) copied online)"
    )
    if manifest["unreadable_databases"]:
        message += (
            f"; WARNING: {', '.join(manifest['unreadable_databases'])} could not be read as a "
            "SQLite database (damaged?) and was archived as it is"
        )
    if manifest.get("compose_override_left_out"):
        message += f"; {_archives.OVERRIDE} was left out ({manifest['compose_override_left_out']})"
    if manifest["links_left_out"]:
        message += (
            f"; {len(manifest['links_left_out'])} symbolic link(s) pointing outside their "
            f"directory were left out ({', '.join(manifest['links_left_out'][:3])})"
        )
    if removed:
        message += f"; {len(removed)} older archive(s) removed, {keep} kept"
    status = 0
    if copy_to is not None:
        if not copy_to.is_dir():
            status = 1
            message += (
                f". The copy to CAVE_BACKUP_COPY_TO={copy_to} FAILED: it is not a directory (not"
                " mounted?); nothing was created there"
            )
        else:
            try:
                _archives.copy_archive(archive, copy_to)
                _archives.prune(copy_to, keep, protect=name)
                message += f"; copied to {copy_to}"
            except OSError as error:
                status = 1
                message += f". The copy to {copy_to} FAILED: {error}"
    message += "."
    warning = bool(manifest["unreadable_databases"])
    (ctx.say if status == 0 and not warning else ctx.warn)(message)
    notify(ctx, TITLE, message)
    if warning:
        _alert(ctx, "backup with an unreadable database")
    if status != 0:
        _alert(ctx, "backup copy failed")
    return status
