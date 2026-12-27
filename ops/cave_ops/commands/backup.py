"""``cave backup``: archive the state directory, ``.env`` and ``compose.override.yaml`` without
stopping anything.

Concept section 11. Runs as root (see ``_server``), holding the lock of section 4.5, so it never
overlaps ``update`` or ``restore``. Home Assistant's database, and any other SQLite database in
the state, is copied consistently and compactly (``VACUUM INTO``), although Home Assistant keeps
writing. The archive (``_archives``) goes to ``CAVE_BACKUP_DIR`` and, if ``CAVE_BACKUP_COPY_TO``
names a directory, a copy goes there. It is renamed to its name only after it was read back
whole. Room is made before writing, old archives go by the same rule at each of the two places
(``retention.py``, ``_places.py``), and what was seen is recorded in ``CAVE_DATA/.cave/backup.json``
for ``status`` and ``watch``. The checkout's ``compose.override.yaml``, where there is one,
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
import tarfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .. import alert, nofollow, retention
from ..context import Context
from ..errors import CaveError, worded
from ..lock import LockBusy
from ..notify import BACKUP_WAITS, can_wait, notify
from ..signals import outlives_the_terminal
from ..texts import Text, join, msg, word
from . import _archives, _places, _releases, _server
from . import _update_button as button
from ._common import require_initialised
from ._update_state import at_rest
from ._update_state import load as load_update_record

HELP = "Archive the state and .env without stopping anything"

TITLE = msg("title.backup")
DEFAULT_DIR = _archives.DEFAULT_DIR
DEFAULT_KEEP = 14
DEFAULT_WEEKS = 4
DEFAULT_MONTHS = 3


@dataclass(frozen=True)
class Settings:
    directory: Path
    keep: _places.Keep
    copy_to: Path | None


def settings(ctx: Context) -> Settings:
    """``CAVE_BACKUP_DIR``, ``CAVE_BACKUP_KEEP``, ``_KEEP_WEEKS``, ``_KEEP_MONTHS`` and
    ``CAVE_BACKUP_COPY_TO``, checked."""
    directory = _archives.backup_dir(ctx.env)
    numbers = []
    for name, default, least, key in (
        ("CAVE_BACKUP_KEEP", DEFAULT_KEEP, 1, "backup.keep_invalid"),
        ("CAVE_BACKUP_KEEP_WEEKS", DEFAULT_WEEKS, 0, "backup.weeks_invalid"),
        ("CAVE_BACKUP_KEEP_MONTHS", DEFAULT_MONTHS, 0, "backup.months_invalid"),
    ):
        raw = ctx.env.get(name) or str(default)
        try:
            value = int(raw)
        except ValueError:
            value = -1
        if value < least:
            raise CaveError(msg(key, value=raw))
        numbers.append(value)
    copy_to = ctx.env.get("CAVE_BACKUP_COPY_TO") or None
    return Settings(
        directory, _places.Keep(*numbers), Path(copy_to).expanduser() if copy_to else None
    )


@outlives_the_terminal()
def run(ctx: Context, args: argparse.Namespace) -> int:
    require_initialised(ctx)
    _server.require_state_access(ctx, "backup")
    try:
        with ctx.lock("backup"):
            record = load_update_record(ctx)
            switch = record.switch
            if switch is not None and not at_rest(ctx, record):
                # The state may be half switched or half put back: archiving it now would keep a
                # broken state and, through the retention, push out a good one.
                message = msg(
                    "backup.update_interrupted",
                    release=switch.to_release,
                    phase=word("phase", switch.phase),
                )
                ctx.warn(message)
                notify(ctx, TITLE, message)
                _alert(ctx, "no backup: an update is interrupted")
                return 1
            restoring = _server.restore_in_progress(ctx)
            if restoring is not None:
                message = msg(
                    "backup.restore_interrupted",
                    archive=restoring,
                    way_out=_server.RESTORE_WAY_OUT,
                )
                ctx.warn(message)
                notify(ctx, TITLE, message)
                _alert(ctx, "no backup: a restore is unfinished")
                return 1
            return _backup(ctx)
    except LockBusy as busy:
        message = msg("backup.busy", busy=busy.text)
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
    "backup failed": "The backup failed: no new archive was written.",
    "no room for the backup": (
        "There is not enough room in the backup directory: no new archive was written."
    ),
    "new backup not whole": (
        "The new archive was not whole when read back from the disk, so it was removed: no new "
        "archive was written."
    ),
    "backup with an unreadable database": (
        "The backup was written, but a database in the state could not be read (damaged?) and was "
        "archived as it is."
    ),
    "backup copy failed": (
        "The copy of the backup to the second place (CAVE_BACKUP_COPY_TO) failed."
    ),
    "archives deleted for room": (
        "Older backups were deleted to make room, among them some that would have been kept: "
        "the history of the backups is getting shorter."
    ),
    "no room for the backup copy": (
        "There is not enough room at the second place: the copy of the backup was not made."
    ),
    "no whole backup in the backup directory": (
        "Room is short in the backup directory, and none of its newest archives can be read "
        "whole, so nothing was deleted there."
    ),
    "no whole backup at the second place": (
        "Room is short at the second place, and none of its newest archives can be read whole, so "
        "nothing was deleted there."
    ),
}
"""What the alert says (``alert.warn_owner``) for each outcome of ``backup`` that is a warning:
fixed words, never the message itself, and a place only by its role."""


def _alert(ctx: Context, headline: str) -> None:
    alert.warn_owner(ctx, "backup", headline, WARNINGS[headline])


def _release(ctx: Context) -> tuple[str, str | None]:
    described = button.describe(ctx, _server.git, "--dirty")
    merged = _server.git(ctx, "tag", "--list", _releases.TAG_PATTERN, "--merged", "HEAD")
    tag = _releases.newest(merged.stdout.split(), _releases.day(ctx.wall())) if merged.ok else None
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
                msg("backup.env_irregular", cause=worded(error), override=_archives.OVERRIDE)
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
            ctx.runner,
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
            manifest["compose_override_left_out"] = override
        manifest_file = spool / "manifest.json"
        manifest_file.write_text(json.dumps(manifest, indent=2) + "\n")
        _archives.add_file(archive, "manifest.json", manifest_file, manifest_file.stat())
    return manifest


def _mib(size: int) -> float:
    return size / 2**20


class _NotWhole(CaveError):
    """The new archive did not read back whole."""


class _Backup:
    """One run under the lock: the archive in the backup directory, then its copy."""

    def __init__(self, ctx: Context, wanted: Settings) -> None:
        self.ctx = ctx
        self.wanted = wanted
        self.now = ctx.wall()
        self.record = retention.read_record(ctx.paths) or retention.Record()
        for key in (retention.DIRECTORY, retention.COPY):
            place = self.record.places.setdefault(key, retention.Place())
            place.room, place.needed = False, None
        self.before = {key: place.count for key, place in self.record.places.items()}
        """The archives each place was left with by the last run."""
        self.lost: set[str] = set()
        """The places where archives that would have been kept were deleted for room."""
        self.notes: list[Text] = []
        """What follows the first sentence of the notification."""
        self.alerts: list[str] = []
        self.status = 0
        self.manifest: dict[str, Any] = {}
        self.sha256 = ""
        self.cause: Text | str = ""

    # ------------------------------------------------------------------------- shared by places
    def _room(self, key: str, directory: Path, size: int) -> _places.Room:
        place = self.record.places[key]
        good = _places.find_good(directory, place, self.now)
        # More may be there than the last run counted: it had no record, or the stick was missing.
        self.before[key] = max(self.before[key], len(_places.scan(directory)))
        room = _places.make_room(
            directory,
            size,
            self.wanted.keep,
            self.now,
            good,
            self.ctx.warn,
            place=place,
            save=lambda: retention.write_record(self.ctx.paths, self.record),
            sleep=self.ctx.sleep,
        )
        if room.held and place.held is not None:
            self.notes.append(msg("backup.room_held", directory=directory, needed=_mib(place.held)))
        if room.none_whole:
            where = (
                "in the backup directory" if key == retention.DIRECTORY else "at the second place"
            )
            self.alerts.append(f"no whole backup {where}")
            self.notes.append(msg("backup.none_whole", directory=directory))
        if room.lost:
            place.room = True
            self.lost.add(key)
            self.notes.append(
                msg(
                    "backup.room_deleted",
                    directory=directory,
                    deleted=len(room.deleted),
                    left=len(_places.scan(directory)),
                )
            )
            if room.recent:
                self.notes.append(msg("backup.room_recent", names=", ".join(room.recent)))
        elif room.deleted:
            self.notes.append(
                msg("backup.pruned", removed=len(room.deleted), left=len(_places.scan(directory)))
            )
        return room

    def _rotate(self, key: str, directory: Path, name: str, good: frozenset[str]) -> None:
        removed = _places.rotate(directory, self.wanted.keep, self.now, name, good, self.ctx.warn)
        if removed:
            self.notes.append(
                msg("backup.pruned", removed=len(removed), left=len(_places.scan(directory)))
            )

    # ------------------------------------------------------------------------ the backup itself
    def write(self) -> Path | Text:
        """The new archive in the backup directory, or why there is none."""
        ctx, directory = self.ctx, self.wanted.directory
        partial: Path | None = None
        room: _places.Room | None = None
        estimate: int | None = None
        try:
            directory.mkdir(parents=True, exist_ok=True, mode=0o700)
            _places.remove_leftovers(directory)
            state, database = _places.measure(ctx.paths.data)
            self.record.state_size, self.record.database_size = state, database
            estimate = _places.needed(directory, self.record, state, database, self.now)
            if estimate is not None:
                room = self._room(retention.DIRECTORY, directory, estimate)
                # Where no archive could be shown to be whole, a new one matters most: it is
                # tried, and nothing is deleted for it.
                if not room.fits and not room.none_whole:
                    return self._no_room(directory, estimate)
            when = datetime.datetime.fromtimestamp(self.now, datetime.UTC)
            name = _archives.archive_name(directory, when)
            partial = directory / f".{name}{_archives.PARTIAL}"
            ctx.say(f"Writing {directory / name} ...")
            fd = os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            os.close(fd)
            self.manifest = write_archive(ctx, partial)
            _archives.drop_cache(partial)
            found = _archives.inspect(partial)
            if not found.whole:
                raise _NotWhole(msg("backup.not_whole"))
            self.sha256 = found.sha256
            archive = directory / name
            os.replace(partial, archive)
            partial = None
        except (OSError, tarfile.TarError, CaveError) as error:
            if partial is not None:
                partial.unlink(missing_ok=True)
            if _places.full(error):
                return self._no_room(directory, estimate)
            headline = "new backup not whole" if isinstance(error, _NotWhole) else "backup failed"
            self.alerts.append(headline)
            self.cause = worded(error)
            return msg("backup.failed", cause=self.cause)
        self.record.archive, self.record.archive_state_size = name, self.record.state_size
        return archive

    def _no_room(self, directory: Path, estimate: int | None) -> Text:
        self.alerts.append("no room for the backup")
        try:
            free = _server.free_bytes(directory)
        except OSError:
            free = 0
        self.record.places[retention.DIRECTORY].needed = estimate
        if estimate is None or estimate <= free:
            return msg("backup.disk_full", directory=directory, free=_mib(free))
        return msg("backup.no_room", directory=directory, needed=_mib(estimate), free=_mib(free))

    def keep_here(self, archive: Path) -> None:
        directory = self.wanted.directory
        place = self.record.places[retention.DIRECTORY]
        try:
            if self.manifest["unreadable_databases"]:
                good = _places.find_good(directory, place, self.now)
            else:
                place.good = _places.known(archive)
                good = frozenset({archive.name})
            self._rotate(retention.DIRECTORY, directory, archive.name, good)
        except OSError as error:
            self.ctx.warn(f"Old archives in {directory} were not looked at: {error}")

    # ------------------------------------------------------------------------------- the copy
    def copy(self, archive: Path | None) -> None:
        """To the second place: the new archive, or without one the newest that is there."""
        directory, copy_to = self.wanted.directory, self.wanted.copy_to
        if copy_to is None:
            return
        if not _places.is_directory(copy_to):
            self.status = 1
            self.notes.append(msg("backup.no_copy_dir", directory=copy_to))
            self.alerts.append("backup copy failed")
            return
        try:
            if os.path.samefile(copy_to, directory):
                self.notes.append(msg("backup.same_directory", directory=copy_to))
                return
        except OSError:
            pass  # no backup directory: nothing to compare with, and nothing to copy
        estimate: int | None = None
        new = archive is not None
        try:
            _places.remove_leftovers(copy_to)
            sha256, unreadable = self.sha256, bool(self.manifest.get("unreadable_databases"))
            if archive is None:
                found = self._older(directory, copy_to)
                if found is None:
                    return
                archive, sha256, unreadable = found
            estimate = archive.stat().st_size + _places.MARGIN
            room = self._room(retention.COPY, copy_to, estimate)
            if not room.fits and not room.none_whole:
                self._no_room_there(copy_to, estimate)
                return
            _archives.copy_archive(archive, copy_to, sha256)
            self.notes.append(msg("backup.copied", directory=copy_to))
            if _places.on_own_disk(copy_to, self.ctx.paths.data, directory):
                self.notes.append(msg("backup.same_disk", directory=copy_to))
            place = self.record.places[retention.COPY]
            # An older one, copied because there is no new one, need not be the newest there.
            if unreadable or not new:
                good = _places.find_good(copy_to, place, self.now)
            else:
                place.good = _places.known(copy_to / archive.name)
                good = frozenset({archive.name})
            self._rotate(retention.COPY, copy_to, archive.name, good)
        except (OSError, CaveError) as error:
            if _places.full(error):
                self._no_room_there(copy_to, estimate)
                return
            self.status = 1
            self.notes.append(msg("backup.copy_failed", directory=copy_to, cause=worded(error)))
            self.alerts.append("backup copy failed")

    def _older(self, directory: Path, copy_to: Path) -> tuple[Path, str, bool] | None:
        """The newest whole archive of the backup directory, if the second place lacks it."""
        if not _places.is_directory(directory):
            return None
        for one in sorted(
            _places.scan(directory),
            key=lambda a: (not retention.dated_ahead(a, self.now), retention.order(a.stem)),
            reverse=True,
        ):
            found = _archives.inspect(directory / one.name)
            if found.whole:
                if (copy_to / one.name).exists():
                    return None
                return directory / one.name, found.sha256, found.unreadable
        return None

    def _no_room_there(self, copy_to: Path, estimate: int | None) -> None:
        self.status = 1
        self.alerts.append("no room for the backup copy")
        self.record.places[retention.COPY].needed = estimate
        try:
            free = _server.free_bytes(copy_to)
        except OSError:
            free = 0
        self.notes.append(
            msg(
                "backup.copy_no_room",
                directory=copy_to,
                needed=_mib(estimate or 0),
                free=_mib(free),
            )
        )

    # -------------------------------------------------------------------------------- the end
    def remember(self) -> None:
        left: dict[str, int] = {}
        for key, directory in (
            (retention.DIRECTORY, self.wanted.directory),
            (retention.COPY, self.wanted.copy_to),
        ):
            if directory is not None and _places.is_directory(directory):
                try:
                    left[key] = self.record.places[key].count = len(_places.scan(directory))
                except OSError:
                    continue
        # A disk that is simply small deletes one for each new one every night: the history gets
        # shorter, and the owner is alerted, only where fewer are left than there were.
        if any(key not in left or left[key] < self.before[key] for key in self.lost):
            self.alerts.insert(0, "archives deleted for room")
        try:
            retention.write_record(self.ctx.paths, self.record)
        except OSError as error:
            self.ctx.warn(f"{retention.record_path(self.ctx.paths)} could not be written: {error}")

    def written(self, archive: Path) -> Text:
        manifest = self.manifest
        parts: list[Text] = [
            msg(
                "backup.written",
                name=archive.name,
                directory=self.wanted.directory,
                size=_mib(archive.stat().st_size),
                databases=len(manifest["databases"]),
            )
        ]
        if manifest["unreadable_databases"]:
            self.alerts.append("backup with an unreadable database")
            parts.append(
                msg("backup.unreadable", files=", ".join(manifest["unreadable_databases"]))
            )
        if manifest.get("compose_override_left_out"):
            parts.append(
                msg(
                    "backup.override_left_out",
                    file=_archives.OVERRIDE,
                    why=manifest["compose_override_left_out"],
                )
            )
        if manifest["links_left_out"]:
            parts.append(
                msg(
                    "backup.links_left_out",
                    count=len(manifest["links_left_out"]),
                    links=", ".join(manifest["links_left_out"][:3]),
                )
            )
        return join(parts)


def _backup(ctx: Context) -> int:
    try:
        # Inside the guarded part: an unusable value in .env is a failure like any other.
        wanted = settings(ctx)
    except CaveError as error:
        message = msg("backup.failed", cause=worded(error))
        ctx.warn(message)
        notify(ctx, TITLE, message)
        _alert(ctx, "backup failed")
        return 1

    run_ = _Backup(ctx, wanted)
    result = run_.write()
    archive: Path | None = None
    if isinstance(result, Path):
        archive = result
        first = run_.written(archive)
        run_.keep_here(archive)
        run_.copy(archive)
    else:
        first = result
        run_.status = 1
        if "no room for the backup" in run_.alerts:
            # The other place is served all the same.
            run_.copy(None)
    run_.remember()
    if archive is not None or "no room for the backup" in run_.alerts:
        message = join([first, *run_.notes, "."])
    elif run_.notes:
        # Archives may have been deleted for the archive that then failed.
        cause = run_.cause
        message = join([msg("backup.failed_after_room", cause=cause), *run_.notes, "."])
    else:
        message = first
    warning = (
        archive is None
        or bool(run_.lost)
        or any(headline != "backup copy failed" for headline in run_.alerts)
    )
    (ctx.say if run_.status == 0 and not warning else ctx.warn)(message)
    # Not ``warning``: the same disk and unfreed space are warnings in the text alone.
    notify(ctx, TITLE, message, later=can_wait(message, BACKUP_WAITS))
    for headline in run_.alerts:
        _alert(ctx, headline)
    return run_.status
