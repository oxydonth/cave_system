"""``cave offsite``: an encrypted copy of the newest backup outside the home, and once a month the
proof that such a copy can be read back (concept section 11, docs/offsite.md).

``cave-offsite.timer`` runs it at 04:15, as root, after the backup and the update. It does not
hold the lock of concept section 4.5, so an upload that takes long neither stops another command
nor makes a good backup look failed; it has a lock of its own. It does nothing while
``CAVE_OFFSITE_TO`` is empty.

Each run:

1. Lists the files at the provider. With the record lost, it is made anew from their names; a file
   whose checksum is not known is told as such until it has been read back. Removes what an
   interrupted upload left (``upload-*.partial``), and confirms or removes one that was renamed
   and not yet recorded.
2. Uploads the newest finished archive of ``CAVE_BACKUP_DIR`` unless it is there already: it is
   encrypted with ``age`` for the current key, which the owner must have confirmed, uploaded under
   a temporary name by ``rclone`` running as the user ``cave-offsite``, downloaded again, compared
   by SHA-256, and only then renamed at the provider; then its name and size are checked in the
   provider's list.
3. After a confirmed upload, and only then, deletes what the retention does not keep.
4. When the last test is a month old (or did not finish), tests the newest file
   (``_offsite_test``). ``--check`` runs the test at once.

It notifies and alerts at once when a test fails, when an archive has waited for three nights
without a confirmed upload, and once when it works again. That it does not run at all is
``cave watch``'s to say.

``--new-key``, ``--confirm-key`` and ``--import-key`` manage the key; ``--fetch`` downloads a file
and writes the backup archive in it for ``cave restore``, also on a new server without ``.env``.
"""

from __future__ import annotations

import argparse
import datetime
import getpass
import grp
import hashlib
import os
import tarfile
import tempfile
from pathlib import Path

from .. import alert, offsite
from ..context import Context
from ..errors import CaveError
from ..lock import Lock, LockBusy
from ..notify import notify
from . import _archives, _server
from . import _offsite_keys as keys
from . import _offsite_provider as provider
from . import _offsite_test as monthly
from ._common import require_initialised

HELP = "Copy the newest backup, encrypted, to storage outside the home, and test such a copy"

TITLE = "cave offsite"
TEST_EVERY = 30 * 86400
NIGHTS = 3
"""Nights on which an archive waits before it is alerted."""


def add_arguments(parser: argparse.ArgumentParser) -> None:
    what = parser.add_mutually_exclusive_group()
    what.add_argument("--check", action="store_true", help="test the newest file now")
    what.add_argument(
        "--new-key", action="store_true", help="make a new key and show it once, in a terminal"
    )
    what.add_argument(
        "--confirm-key",
        action="store_true",
        help="confirm that the current key is written down, by its last six characters",
    )
    what.add_argument(
        "--import-key", action="store_true", help="read a key you kept from standard input"
    )
    what.add_argument(
        "--fetch",
        action="store_true",
        help="download the newest file and write the backup archive in it, for cave restore",
    )
    parser.add_argument(
        "--from",
        dest="source",
        metavar="REMOTE:PATH",
        help=f"with --fetch: where to fetch from (default: {offsite.TO})",
    )
    parser.add_argument("--name", help="with --fetch: this file instead of the newest one")
    parser.add_argument(
        "--into",
        metavar="DIR",
        help="with --fetch: where the archive is written (default: CAVE_BACKUP_DIR)",
    )


def run(ctx: Context, args: argparse.Namespace) -> int:
    if not args.fetch and (args.source or args.name or args.into):
        raise CaveError("--from, --name and --into belong to --fetch")
    # Everything this command makes is 0600 (directories 0700) from the moment it exists.
    previous = os.umask(0o077)
    try:
        if args.new_key:
            return _new_key(ctx)
        if args.confirm_key:
            return _confirm_key(ctx)
        if args.import_key:
            return _import_key(ctx)
        if args.fetch:
            return _fetch(ctx, args)
        return _scheduled(ctx, args.check)
    finally:
        os.umask(previous)


# ----------------------------------------------------------------------------------------- keys
def _is_terminal(ctx: Context) -> bool:
    return ctx.out.isatty()


def _read_secret(ctx: Context, prompt: str) -> str:
    """From standard input, never from an argument; not echoed on a terminal."""
    if ctx.stdin.isatty():
        return getpass.getpass(prompt).strip()
    return ctx.stdin.readline().strip()


def _new_key(ctx: Context) -> int:
    if not _is_terminal(ctx):
        raise CaveError(
            "--new-key shows the key, so it runs only in a terminal: not in a pipe, a script or "
            "a unit, whose output is kept. Nothing was made."
        )
    secret = keys.new(ctx)
    ctx.say("The new key. Put this line into your password manager NOW; it is not shown again:")
    ctx.say("")
    ctx.say(f"    {secret}")
    ctx.say("")
    ctx.say(
        "Without it the copies outside the home cannot be read once this server is gone. Then run "
        "`sudo ./cave offsite --confirm-key` and type its last six characters, from the password "
        "manager. Nothing is uploaded before that. Keep older keys there too."
    )
    return 0


def _confirm_key(ctx: Context) -> int:
    typed = _read_secret(ctx, "The last six characters of the key in your password manager: ")
    if not keys.confirm(ctx, typed):
        ctx.warn("These are not the last six characters of the current key. Nothing changed.")
        return 1
    ctx.say("Confirmed: the next run uploads.")
    return 0


def _import_key(ctx: Context) -> int:
    recipient = keys.import_secret(ctx, _read_secret(ctx, "Paste the key (it is not shown): "))
    ctx.say(f"Stored. Its public key is {recipient}; new files are encrypted for it.")
    return 0


# ---------------------------------------------------------------------------------------- fetch
def _fetch(ctx: Context, args: argparse.Namespace) -> int:
    value = args.source or ctx.env.get(offsite.TO, "").strip()
    if not value:
        raise CaveError(f"say where from: --from <remote>:<path>, or set {offsite.TO} in .env")
    target = offsite.parse_target(value)
    if args.name is not None and not offsite.is_final(args.name):
        raise CaveError("--name takes a name as at the provider, such as 20260101T023000Z.age")
    provider.check_config(ctx, target)
    listing = provider.listing(ctx, target)
    name = args.name or offsite.newest_name(n for n in listing if offsite.is_final(n))
    if name is None:
        raise CaveError(f"there is no file of cave offsite in {target}")
    size = listing.get(name)
    if size is None:
        raise CaveError(f"{name} is not in {target} as one file")
    into = Path(args.into).expanduser() if args.into else _archives.backup_dir(ctx.env)
    into.mkdir(parents=True, exist_ok=True, mode=0o700)
    archive = into / f"{_archives.PREFIX}{name.removesuffix('.age')}{_archives.SUFFIX}"
    if os.path.lexists(archive):
        raise CaveError(f"{archive} exists already. Nothing was downloaded.")
    if _server.free_bytes(into) < 2 * size + monthly.MARGIN:
        raise CaveError(f"too little free space in {into} for {name}")
    record = offsite.read(ctx.paths)
    known = record.files.get(name) if record is not None else None
    with tempfile.TemporaryDirectory(prefix=".cave-offsite-", dir=into) as work:
        encrypted, plain = Path(work) / "file.age", Path(work) / "archive.tar.gz"
        ctx.say(f"Downloading {name} ({size / 2**20:.1f} MiB) ...")
        sha256 = monthly.download(ctx, target, name, encrypted, size)
        if known is not None and known.sha256 not in (None, sha256):
            raise CaveError(f"{name}: {monthly.CHANGED}. Nothing was written.")
        if not monthly.decrypt(ctx, encrypted, plain):
            raise CaveError(f"{name}: {monthly.UNDECRYPTABLE}. Nothing was written.")
        monthly.check_archive(plain)
        os.replace(plain, archive)
    checked = known is not None and known.sha256 is not None
    ctx.say(
        f"Written {archive}"
        + ("" if checked else " (no checksum of its upload is known on this server)")
        + f". Restore it with `sudo ./cave restore {archive}`."
    )
    return 0


# -------------------------------------------------------------------------------- the night's run
def _scheduled(ctx: Context, check_only: bool) -> int:
    if not offsite.configured(ctx.env):
        ctx.say(f"{offsite.TO} is not set: nothing leaves the server.")
        return 0
    require_initialised(ctx)
    _server.require_state_access(ctx, "offsite")
    lock = Lock(
        offsite.lock_path(ctx.paths),
        "offsite",
        wait_for_check=False,
        sleep=ctx.sleep,
        monotonic=ctx.monotonic,
    )
    try:
        with lock:
            return _Night(ctx, check_only).run()
    except LockBusy as busy:
        ctx.warn(f"Not run: {busy}.")
        return 1


def _newest_archive(ctx: Context) -> Path | None:
    """The newest finished archive: ``backup`` gives such a name to a complete file only."""
    directory = _archives.backup_dir(ctx.env)
    try:
        names = _archives.archives(directory)
    except OSError as error:
        ctx.warn(f"The backup directory {directory} cannot be read: {error.strerror}.")
        return None
    return directory / names[-1] if names else None


def _upload_name(archive: Path) -> str:
    return f"{archive.name.removeprefix(_archives.PREFIX).removesuffix(_archives.SUFFIX)}.age"


class _Night:
    def __init__(self, ctx: Context, check_only: bool) -> None:
        self.ctx = ctx
        self.check_only = check_only
        self.now = ctx.wall()
        found = offsite.read(ctx.paths)
        self.lost = found is None
        self.record = found or offsite.Record()
        self.archive = _newest_archive(ctx)
        self.status = 0

    def run(self) -> int:
        record = self.record
        if not self.check_only:
            self._note_waiting()
            if not self.lost:
                # Also a run that is killed counts as a night on which an archive waited. A lost
                # record is not written before it was made anew from the provider's list.
                self._save()
        try:
            self._work()
        except (CaveError, OSError) as error:
            self.status = 1
            self.ctx.warn(f"cave offsite: {error}.")
        self._tell()
        if not self.check_only:
            record.last_run = self.now
        self._save()
        return self.status

    def _save(self) -> None:
        offsite.write(self.ctx.paths, self.record)

    def _note_waiting(self) -> None:
        archive = self.archive
        if archive is None or _upload_name(archive) in self.record.files:
            self.record.waiting = []
            return
        today = datetime.datetime.fromtimestamp(self.now, datetime.UTC).date().isoformat()
        if today not in self.record.waiting:
            self.record.waiting = [*self.record.waiting, today][-NIGHTS:]

    # ------------------------------------------------------------------------------ the work
    def _work(self) -> None:
        ctx, record = self.ctx, self.record
        target = offsite.parse_target(ctx.env.get(offsite.TO, "").strip())
        days, months = offsite.keep(ctx.env)
        if record.target is not None and record.target != str(target):
            # Another place: what was known is not about what is there.
            self.lost = True
        self._empty_outbox()
        provider.check_config(ctx, target)
        listing = provider.listing(ctx, target)
        if self.lost or record.target is None:
            record.target = str(target)
            record.uploaded = record.uploaded_size = record.uploaded_at = None
            record.pending = {}
            record.files = {
                name: offsite.File(size)
                for name, size in listing.items()
                if size is not None and offsite.is_final(name)
            }
            self.lost = False
            if record.files:
                ctx.say(
                    f"The record was made anew from {len(record.files)} file(s) at the provider; "
                    "their checksums are not known until they are read back."
                )
        for name in [n for n in listing if offsite.is_temporary(n)]:
            if provider.delete(ctx, target, name):
                ctx.say(f"Removed {name}, left by an interrupted upload.")
        self._finish_pending(target, listing)
        if not self.check_only:
            try:
                self._upload_newest(target, listing, days, months)
            except (CaveError, OSError) as error:
                self.status = 1
                ctx.warn(f"Not uploaded: {error}.")
            listing = provider.listing(ctx, target)
        if self.check_only or self._test_due():
            self._test(target, listing)

    def _empty_outbox(self) -> None:
        outbox = provider.spool(self.ctx) / "outbox"
        if not outbox.is_dir():
            raise CaveError(
                f"{outbox} is missing: `sudo /opt/cave/scripts/provision-host.sh --offsite` "
                "makes it"
            )
        for entry in outbox.iterdir():
            entry.unlink()

    def _finish_pending(self, target: offsite.Target, listing: dict[str, int | None]) -> None:
        """A file renamed at the provider whose upload was not recorded any more: read it back
        again, and confirm or remove it."""
        record = self.record
        for name, file in list(record.pending.items()):
            if name in listing and name not in record.files:
                if self._reads_back(target, name, file):
                    self._confirm(name, file)
                elif provider.delete(self.ctx, target, name):
                    del listing[name]
            record.pending.pop(name, None)
            self._save()

    def _reads_back(self, target: offsite.Target, name: str, file: offsite.File) -> bool:
        """Whether ``name`` at the provider is byte for byte what was encrypted."""
        with tempfile.TemporaryDirectory(prefix="offsite-", dir=_server.cave_dir(self.ctx)) as work:
            try:
                back = monthly.download(self.ctx, target, name, Path(work) / "file.age", file.size)
            except monthly.Changed:
                return False
        return back == file.sha256

    def _confirm(self, name: str, file: offsite.File) -> None:
        record = self.record
        record.files[name] = file
        record.pending.pop(name, None)
        record.uploaded, record.uploaded_size = name, file.size
        record.uploaded_at = self.now
        if self.archive is not None and _upload_name(self.archive) == name:
            record.waiting = []

    def _upload_newest(
        self,
        target: offsite.Target,
        listing: dict[str, int | None],
        days: int,
        months: int,
    ) -> None:
        ctx, record, archive = self.ctx, self.record, self.archive
        if archive is None:
            ctx.say("There is no backup archive to upload.")
            return
        name = _upload_name(archive)
        if not offsite.is_final(name):
            raise CaveError(f"{archive.name} has no time stamp that a file can be named by")
        if name in record.files:
            ctx.say(f"{archive.name} is at the provider already.")
            record.waiting = []
            return
        key = keys.current(ctx)
        if key is None:
            raise CaveError(
                "there is no key yet: `sudo ./cave offsite --new-key` makes one (docs/offsite.md)"
            )
        if not key.confirmed:
            raise CaveError(
                "the key is not confirmed as written down: `sudo ./cave offsite --confirm-key`. "
                "Nothing is uploaded before that"
            )
        provider.require_server_side_rename(ctx, target)
        outbox = provider.spool(ctx) / "outbox"
        if _server.free_bytes(outbox) < archive.stat().st_size + monthly.MARGIN:
            raise CaveError(f"too little free space in {outbox} for the encrypted copy")
        encrypted = outbox / name
        temporary = f"upload-{name.removesuffix('.age')}.partial"
        try:
            file = self._encrypt(archive, encrypted, key.recipient)
            ctx.say(f"Uploading {archive.name} as {name} ({file.size / 2**20:.1f} MiB) ...")
            self._send(target, encrypted, temporary, name, file, listing)
        finally:
            encrypted.unlink(missing_ok=True)
        self._retain(target, days, months, name)
        self._drop_old_keys(target)

    def _encrypt(self, archive: Path, into: Path, recipient: str) -> offsite.File:
        """``archive`` encrypted into ``into``, which ``cave-offsite`` may read and no more."""
        try:
            with tarfile.open(archive, "r:gz") as opened:
                unpacked = sum(member.size for member in opened if member.isreg())
        except (tarfile.TarError, EOFError) as error:
            raise CaveError(f"{archive.name} cannot be read as an archive: {error}") from error
        os.close(os.open(into, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
        made = self.ctx.runner.run(
            ["age", "-r", recipient, "-o", str(into), str(archive)], timeout=monthly.AGE_TIMEOUT
        )
        if not made.ok:
            raise CaveError(f"age could not encrypt (exit status {made.returncode})")
        digest = hashlib.sha256()
        with open(into, "rb") as handle:
            while block := handle.read(1 << 20):
                digest.update(block)
        size = into.stat().st_size
        if _server.is_root():
            os.chown(into, -1, grp.getgrnam(offsite.USER).gr_gid)
            os.chmod(into, 0o640)
        return offsite.File(size, digest.hexdigest(), archive.name, recipient, unpacked)

    def _send(
        self,
        target: offsite.Target,
        source: Path,
        temporary: str,
        name: str,
        file: offsite.File,
        listing: dict[str, int | None],
    ) -> None:
        """Upload, read back, rename, look: the file has its final name only once it was read
        back with the right checksum."""
        ctx, record = self.ctx, self.record
        renaming = False
        try:
            provider.upload(ctx, source, target, temporary)
            if not self._reads_back(target, temporary, file):
                raise CaveError("what was read back from the provider is not what was sent")
            record.pending = {name: file}
            self._save()
            renaming = True
            provider.rename(ctx, target, temporary, name)
            found = provider.listing(ctx, target)
            if found.get(name) != file.size:
                raise CaveError("after the rename the provider does not list the file as sent")
        except BaseException:
            # Best effort: what stays is removed or checked again by the next run.
            provider.delete(ctx, target, temporary)
            if renaming and name not in listing:
                provider.delete(ctx, target, name)
            raise
        self._confirm(name, file)
        self._save()
        ctx.say(f"Uploaded and read back: {name}.")

    def _retain(self, target: offsite.Target, days: int, months: int, uploaded: str) -> None:
        ctx, record = self.ctx, self.record
        listing = provider.listing(ctx, target)
        names = [n for n in record.files if listing.get(n) is not None]
        keeping = offsite.kept(names, days, months, self.now) | {uploaded}
        confirmed = offsite.newest_name(n for n in names if record.files[n].sha256)
        if confirmed is not None:
            keeping.add(confirmed)
        for name in sorted(set(names) - keeping, key=offsite.order):
            if provider.delete(ctx, target, name):
                del record.files[name]
                ctx.say(f"Deleted {name} at the provider (older than what is kept).")
            else:
                ctx.warn(f"{name} could not be deleted at the provider; the next upload retries.")
        newest = offsite.newest_name(record.files)
        for name in [n for n in record.files if n not in listing and n != newest]:
            del record.files[name]
        self._save()

    def _drop_old_keys(self, target: offsite.Target) -> None:
        """Remove a key that is not the current one once no file at the provider may need it."""
        ctx = self.ctx
        key = keys.current(ctx)
        finals = [n for n in provider.listing(ctx, target) if offsite.is_final(n)]
        entries = [self.record.files.get(name) for name in finals]
        if key is None or not any(e is not None and e.key == key.recipient for e in entries):
            return
        needed = {entry.key if entry is not None else None for entry in entries}
        if None in needed:  # a file whose key is not known may need any of them
            return
        for recipient in keys.identities(ctx):
            if recipient != key.recipient and recipient not in needed:
                keys.remove(ctx, recipient)
                ctx.say("Removed an older key: no file at the provider was made for it.")

    # ------------------------------------------------------------------------------ the test
    def _test_due(self) -> bool:
        record = self.record
        if record.tested is None or record.tested_at is None or record.tested == "unfinished":
            return True
        # An hour short of the interval: the timer's noise must not add a night.
        return not 0 <= self.now - record.tested_at < TEST_EVERY - 3600

    def _test(self, target: offsite.Target, listing: dict[str, int | None]) -> None:
        ctx, record = self.ctx, self.record
        found = monthly.run_test(ctx, target, record, listing)
        if found is None:
            ctx.say("There is nothing at the provider to test yet.")
            return
        record.tested_at, record.tested_name = self.now, found.name
        record.tested, record.reason = found.outcome, found.reason
        if found.outcome == monthly.PASSED:
            record.passed_at = self.now
            entry = record.files.get(found.name or "")
            if entry is not None:
                entry.sha256, entry.unpacked = found.sha256, found.unpacked
            ctx.say(f"The test passed: {found.name} was read back, unpacked and checked.")
            return
        self.status = 1
        word = "FAILED" if found.outcome == monthly.FAILED else "did not finish"
        ctx.warn(f"The test of {found.name} {word}: {found.reason}.")

    # --------------------------------------------------------------------------- what is said
    def _tell(self) -> None:
        record = self.record
        tested_now = record.tested_at == self.now
        if record.tested == monthly.FAILED and (tested_now or not record.test_alerted):
            sent = self._say(
                "offsite test failed",
                f"The test of the backup outside the home failed: {record.reason}.",
            )
            record.test_alerted = record.test_alerted or sent
        elif record.tested == monthly.PASSED and record.test_alerted:
            record.test_alerted = not self._say(
                "offsite test passes again",
                "The test of the backup outside the home passes again.",
            )
        if len(record.waiting) >= NIGHTS and not record.waiting_alerted:
            record.waiting_alerted = self._say(
                "offsite upload waiting",
                "A backup has waited for three nights without a confirmed upload to the storage "
                "outside the home.",
            )
        elif record.waiting_alerted and not record.waiting:
            record.waiting_alerted = not self._say(
                "offsite upload works again",
                "The backup was uploaded to the storage outside the home again.",
            )

    def _say(self, headline: str, happened: str) -> bool:
        """Tell the owner; whether it arrived, so that it is tried again if not."""
        ctx = self.ctx
        notification = notify(ctx, TITLE, happened)
        sent = alert.warn_owner(ctx, "offsite", headline, happened)
        return sent.delivered if alert.configured(ctx) else notification.delivered
