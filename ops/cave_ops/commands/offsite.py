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
   and not yet recorded. Nothing is deleted on the word of anything but root's record, and only
   temporary files and what the retention does not keep are ever deleted.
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

Everything that lies on the server as a file on the way (the record, the lock, a download, the
test's unpacked copy) is in root's directory ``offsite.PRIVATE_BELOW``; a run removes what an
earlier one that was cut off left there.

``--new-key``, ``--confirm-key`` and ``--import-key`` manage the key; ``--list`` shows the names
at the provider; ``--fetch`` downloads a file and writes the backup archive in it for ``cave
restore``, also on a new server without ``.env``.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime
import errno
import getpass
import grp
import hashlib
import json
import os
import shutil
import tarfile
from collections.abc import Iterator
from pathlib import Path

from .. import alert, offsite, records
from ..context import Context
from ..errors import CaveError
from ..lock import Lock, LockBusy
from ..notify import notify
from ..texts import Text, msg, quoted
from . import _archives, _server
from . import _offsite_keys as keys
from . import _offsite_provider as provider
from . import _offsite_test as monthly
from ._common import require_initialised

HELP = "Copy the newest backup, encrypted, to storage outside the home, and test such a copy"

TITLE = msg("title.offsite")
TEST_EVERY = 30 * 86400
NIGHTS = 3
"""Nights on which an archive waits before it is alerted."""
_PARTIAL = ".cave-offsite-fetch-"


def _reason_text(reason: str | None) -> Text:
    """Why a test failed, one of the fixed words of ``offsite.REASONS``, as a message says it."""
    name = offsite.REASONS.get(reason or "")
    return quoted(reason) if name is None else msg(f"offsite.reason.{name}")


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
    what.add_argument(
        "--list", action="store_true", help="show the files at the provider, the newest first"
    )
    parser.add_argument(
        "--from",
        dest="source",
        metavar="REMOTE:PATH",
        help=f"with --fetch or --list: the place at the provider (default: {offsite.TO})",
    )
    parser.add_argument("--name", help="with --fetch: this file instead of the newest one")
    parser.add_argument(
        "--any-time",
        action="store_true",
        help="with --fetch --name: take the file although its backup was not made at the time "
        "its name says",
    )
    parser.add_argument(
        "--into",
        metavar="DIR",
        help="with --fetch: where the archive is written (default: CAVE_BACKUP_DIR)",
    )


def run(ctx: Context, args: argparse.Namespace) -> int:
    if not args.fetch and (args.name or args.into):
        raise CaveError("--name and --into belong to --fetch")
    if args.any_time and not (args.fetch and args.name):
        raise CaveError("--any-time belongs to --fetch with --name")
    if args.source and not (args.fetch or args.list):
        raise CaveError("--from belongs to --fetch and --list")
    # Everything this command makes is 0600 (directories 0700) from the moment it exists.
    previous = os.umask(0o077)
    try:
        if args.new_key:
            return _new_key(ctx)
        if args.confirm_key:
            return _confirm_key(ctx)
        if args.import_key:
            return _import_key(ctx)
        if args.list:
            return _list(ctx, args)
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
    with _key_change(ctx):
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
    # Read first: the lock is not held while somebody types.
    with _key_change(ctx):
        confirmed = keys.confirm(ctx, typed)
    if not confirmed:
        ctx.warn("These are not the last six characters of the current key. Nothing changed.")
        return 1
    ctx.say("Confirmed: the next run uploads.")
    return 0


def _import_key(ctx: Context) -> int:
    secret = _read_secret(ctx, "Paste the key (it is not shown): ")
    with _key_change(ctx):
        recipient = keys.import_secret(ctx, secret)
    ctx.say(f"Stored. Its public key is {recipient}; new files are encrypted for it.")
    return 0


# ---------------------------------------------------------------------------------- list, fetch
def _source(ctx: Context, args: argparse.Namespace) -> offsite.Target:
    value = args.source or ctx.env.get(offsite.TO, "").strip()
    if not value:
        raise CaveError(f"say where from: --from <remote>:<path>, or set {offsite.TO} in .env")
    return offsite.parse_target(value)


def _list(ctx: Context, args: argparse.Namespace) -> int:
    target = _source(ctx, args)
    provider.check_config(ctx, target)
    listing = provider.listing(ctx, target)
    names = sorted((n for n in listing if offsite.is_final(n)), key=offsite.order, reverse=True)
    if not names:
        ctx.say(f"There is no file of cave offsite in {target}.")
        return 0
    for name in names:
        size = listing[name]
        line = f"{name}  " + ("size unclear" if size is None else f"{size / 2**20:.1f} MiB")
        if offsite.in_the_future(name, ctx.wall()):
            line += "  (dated ahead of this server's clock)"
        ctx.say(line)
    return 0


@contextlib.contextmanager
def _locked(ctx: Context) -> Iterator[None]:
    """One run at a time uses root's directory."""
    monthly.private_directory(ctx)
    lock = Lock(
        offsite.lock_path(ctx.host),
        "offsite",
        wait_for_check=False,
        sleep=ctx.sleep,
        monotonic=ctx.monotonic,
    )
    with lock:
        yield


@contextlib.contextmanager
def _key_change(ctx: Context) -> Iterator[None]:
    """The keys change only while no run uses them: a run removes keys no file needs."""
    try:
        with _locked(ctx):
            yield
    except LockBusy as busy:
        raise CaveError(
            f"not done: {busy.holder} is running; try again when it has ended. Nothing was changed"
        ) from busy


def _fetch(ctx: Context, args: argparse.Namespace) -> int:
    target = _source(ctx, args)
    if args.name is not None and not offsite.is_final(args.name):
        raise CaveError("--name takes a name as at the provider, such as 20260101T023000Z.age")
    into = Path(args.into).expanduser() if args.into else _archives.backup_dir(ctx.env)
    try:
        with _locked(ctx):
            try:
                return _fetch_into(ctx, target, args.name, into, args.any_time)
            finally:
                monthly.clear_work(ctx)
    except LockBusy as busy:
        ctx.warn(f"Not run: {busy}.")
        return 1


def _remove_partials(directory: Path) -> None:
    """What a fetch that was cut off while it copied to another file system left there."""
    with contextlib.suppress(OSError):
        for name in os.listdir(directory):
            if name.startswith(_PARTIAL):
                os.unlink(directory / name)


def _fetch_into(
    ctx: Context, target: offsite.Target, wanted: str | None, into: Path, any_time: bool
) -> int:
    monthly.clear_work(ctx)
    _remove_partials(into)
    provider.check_config(ctx, target)
    listing = provider.listing(ctx, target)
    finals = [n for n in listing if offsite.is_final(n)]
    name = wanted or offsite.newest_name(finals, ctx.wall())
    if name is None:
        raise CaveError(f"there is no file of cave offsite in {target}")
    size = listing.get(name)
    if size is None:
        raise CaveError(f"{name} is not in {target} as one file; `--list` shows what is there")
    ahead = [n for n in finals if offsite.in_the_future(n, ctx.wall())]
    if wanted is None and ahead and name not in ahead:
        ctx.warn(f"Passed over, dated ahead of this server's clock: {', '.join(sorted(ahead))}.")
    into.mkdir(parents=True, exist_ok=True, mode=0o700)
    archive = into / f"{_archives.PREFIX}{name.removesuffix('.age')}{_archives.SUFFIX}"
    if os.path.lexists(archive):
        raise CaveError(f"{archive} exists already. Nothing was downloaded.")
    work = monthly.fresh_work(ctx)
    if (
        _server.free_bytes(work) < 2 * size + monthly.MARGIN
        or _server.free_bytes(into) < size + monthly.MARGIN
    ):
        raise CaveError(f"too little free space in {work} or {into} for {name}")
    record = offsite.read(ctx.host)
    # The record is of one place: a file of that name elsewhere is another file.
    here = record is not None and record.target == str(target)
    known = record.files.get(name) if record is not None and here else None
    encrypted, plain = work / "file.age", work / "archive.tar.gz"
    ctx.say(f"Downloading {name} ({size / 2**20:.1f} MiB) ...")
    sha256 = monthly.download(ctx, target, name, encrypted, size)
    if known is not None and known.sha256 not in (None, sha256):
        raise CaveError(f"{name}: {offsite.CHANGED}. Nothing was written.")
    if not monthly.decrypt(ctx, encrypted, plain):
        raise CaveError(
            f"{name}: {offsite.UNDECRYPTABLE}. Nothing was written. A file from before a change "
            "of the key needs the older key: import every key you kept, the current one last. "
            "`--list` shows the other files; `--name` takes one of them."
        )
    times = monthly.check_archive(name, plain, any_time)
    _place(plain, into, archive.name)
    checked = known is not None and known.sha256 is not None
    ctx.say(
        f"Written {archive}"
        + ("" if checked else " (no checksum of its upload is known on this server)")
        + (f". {times}" if any_time else "")
        + f". Restore it with `sudo ./cave restore {archive}`."
    )
    return 0


def _place(source: Path, into: Path, name: str) -> None:
    """``source`` as ``into/name``, which must not be there. ``into`` may be another user's: it
    is opened once, and nothing is written through a name that user could have put there."""
    directory = os.open(into, os.O_RDONLY | os.O_DIRECTORY)
    try:
        try:
            os.link(source, name, dst_dir_fd=directory)
        except OSError as error:
            if error.errno not in (errno.EXDEV, errno.EPERM, errno.ENOTSUP):
                raise
            partial = f"{_PARTIAL}{name}"
            fd = os.open(
                partial,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                0o600,
                dir_fd=directory,
            )
            with os.fdopen(fd, "wb") as handle, open(source, "rb") as content:
                shutil.copyfileobj(content, handle, 1 << 20)
                handle.flush()
                os.fsync(handle.fileno())
            os.rename(partial, name, src_dir_fd=directory, dst_dir_fd=directory)
        os.fsync(directory)
    finally:
        os.close(directory)


# -------------------------------------------------------------------------------- the night's run
def _scheduled(ctx: Context, check_only: bool) -> int:
    if not offsite.configured(ctx.env):
        ctx.say(f"{offsite.TO} is not set: nothing leaves the server.")
        if monthly.work_directory(ctx).parent.is_dir():
            # Switched off after a run that was cut off: its files go now.
            with contextlib.suppress(CaveError, OSError, LockBusy), _locked(ctx):
                monthly.clear_work(ctx)
        return 0
    require_initialised(ctx)
    _server.refuse_a_link(_server.cave_dir(ctx))
    try:
        with _locked(ctx):
            monthly.clear_work(ctx)
            _remove_partials(_archives.backup_dir(ctx.env))
            try:
                return _Night(ctx, check_only).run()
            finally:
                monthly.clear_work(ctx)
    except LockBusy as busy:
        ctx.warn(f"Not run: {busy}.")
        return 1


def _newest_archive(ctx: Context) -> Path | None:
    """The newest finished archive: ``backup`` gives such a name to a complete file only. The
    newest by the time in its name, as at the provider: the file's time is that of the last
    copy, so an old archive that was copied or fetched into the directory would pass for the
    newest. One that is dated ahead of the clock (made while the clock was wrong), by its name
    or its file's time, is not taken as the newest while there are others, or it would stay the
    newest for good."""
    directory = _archives.backup_dir(ctx.env)
    now = ctx.wall()
    past: list[str] = []
    ahead: list[str] = []
    try:
        for name in sorted(
            _archives.archives(directory),
            key=lambda each: offsite.order(_upload_name(directory / each)),
        ):
            early = not offsite.in_the_future(_upload_name(directory / name), now)
            written = (directory / name).stat().st_mtime
            (past if early and written <= now + offsite.FUTURE else ahead).append(name)
    except OSError as error:
        ctx.warn(f"The backup directory {directory} cannot be read: {error.strerror}.")
        return None
    if ahead and past:
        ctx.warn(
            f"Dated ahead of the clock and not taken as the newest: {', '.join(ahead)}. Check the "
            "server's clock, and remove such an archive."
        )
    names = past or ahead
    return directory / names[-1] if names else None


def _upload_name(archive: Path) -> str:
    return f"{archive.name.removeprefix(_archives.PREFIX).removesuffix(_archives.SUFFIX)}.age"


class _Night:
    def __init__(self, ctx: Context, check_only: bool) -> None:
        self.ctx = ctx
        self.check_only = check_only
        self.now = ctx.wall()
        found = offsite.read(ctx.host)
        self.lost = found is None
        self.record = found or offsite.Record()
        self.archive = _newest_archive(ctx)
        self.status = 0
        self.unwritten: str | None = None

    def run(self) -> int:
        record = self.record
        if not self.check_only:
            self._note_waiting()
            # Saved before the work, a lost record too (it has no target, and is made anew from
            # the provider's list): a run that is killed counts as a night. And what has waited
            # through earlier nights is told before the long work, which may be killed again.
            self._save()
            self._tell_waiting(before_the_work=True)
        try:
            self._work()
        except (CaveError, OSError) as error:
            self.status = 1
            self.ctx.warn(f"cave offsite: {error}.")
        self._tell()
        if not self.check_only:
            record.last_run = self.now
        self._save()
        if self.unwritten is not None:
            self.ctx.warn(f"cave offsite: its record cannot be written: {self.unwritten}.")
            self._say("offsite cannot write its record", msg("offsite.record_unwritten"))
        return self.status

    def _save(self) -> None:
        try:
            offsite.write(self.ctx.host, self.ctx.paths, self.record)
        except OSError as error:
            self.status = 1
            self.unwritten = error.strerror or type(error).__name__

    def _note_waiting(self) -> None:
        archive = self.archive
        if archive is None or _upload_name(archive) in self.record.files:
            self.record.waiting = []
            return
        today = datetime.datetime.fromtimestamp(self.now, datetime.UTC).date().isoformat()
        if today not in self.record.waiting:
            # One more than the nights: today's, which has not been tried yet, and three before.
            self.record.waiting = [*self.record.waiting, today][-NIGHTS - 1 :]

    # ------------------------------------------------------------------------------ the work
    def _work(self) -> None:
        ctx, record = self.ctx, self.record
        target = offsite.parse_target(ctx.env.get(offsite.TO, "").strip())
        days, months = offsite.keep(ctx.env)
        if record.target is None:
            self.lost = True
        elif record.target != str(target):
            # Another place: what was known is not about what is there.
            self.lost = True
        self._empty_outbox()
        provider.check_config(ctx, target)
        listing = provider.listing(ctx, target)
        if self.lost:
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
        again, and confirm it. One that is not what was sent is left there, and not counted: it
        is not deleted, and the same archive's next upload replaces it."""
        record = self.record
        for name, file in list(record.pending.items()):
            if name in listing and name not in record.files:
                if self._reads_back(target, name, file):
                    self._confirm(name, file)
                else:
                    self.ctx.warn(f"{name} at the provider is not what was sent; it is left there.")
            record.pending.pop(name, None)
            self._save()

    def _reads_back(self, target: offsite.Target, name: str, file: offsite.File) -> bool:
        """Whether ``name`` at the provider is byte for byte what was encrypted. Hashed as it
        comes: nothing of it is written anywhere."""
        try:
            return monthly.receive(self.ctx, target, name, file.size) == file.sha256
        except monthly.Changed:
            return False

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
            unpacked, manifest = 0, None
            with tarfile.open(archive, "r:gz") as opened:
                for member in opened:
                    if not member.isreg():
                        continue
                    unpacked += member.size
                    if member.name == "manifest.json" and (handle := opened.extractfile(member)):
                        with contextlib.suppress(ValueError):
                            manifest = json.loads(handle.read())
        except (tarfile.TarError, EOFError) as error:
            raise CaveError(f"{archive.name} cannot be read as an archive: {error}") from error
        name = _upload_name(archive)
        if isinstance(manifest, dict) and not monthly.made_at_its_name(name, manifest):
            # Uploaded all the same: it may well be good. But `--fetch` will ask for more.
            self.ctx.warn(
                f"{archive.name} was not made at the time its name says (was the clock corrected "
                f"meanwhile?). To fetch it: `--fetch --name {name} --any-time`."
            )
            self._tell_time(name)
        os.close(os.open(into, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
        # From a file, so that the public key, which a forger of a file would need, is not in
        # the process list.
        recipients = monthly.fresh_work(self.ctx) / "recipient"
        records.write_atomic(recipients, f"{recipient}\n".encode(), 0o600)
        made = self.ctx.runner.run(
            ["age", "-R", str(recipients), "-o", str(into), str(archive)],
            timeout=monthly.AGE_TIMEOUT,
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
        try:
            provider.upload(ctx, source, target, temporary)
            if not self._reads_back(target, temporary, file):
                raise CaveError("what was read back from the provider is not what was sent")
            record.pending = {name: file}
            self._save()
            provider.rename(ctx, target, temporary, name)
            found = provider.listing(ctx, target)
            if found.get(name) != file.size:
                raise CaveError("after the rename the provider does not list the file as sent")
        except BaseException:
            # Best effort, the temporary file only: a file under a final name is never deleted
            # here; the next run reads it back again.
            provider.delete(ctx, target, temporary)
            raise
        self._confirm(name, file)
        self._save()
        ctx.say(f"Uploaded and read back: {name}.")

    def _retain(self, target: offsite.Target, days: int, months: int, uploaded: str) -> None:
        ctx, record = self.ctx, self.record
        listing = provider.listing(ctx, target)
        names = [n for n in record.files if listing.get(n) is not None]
        ahead = [n for n in names if offsite.in_the_future(n, self.now)]
        if ahead:
            ctx.warn(f"Dated ahead of the clock, kept and not counted: {', '.join(sorted(ahead))}.")
        keeping = offsite.kept(names, days, months, self.now) | {uploaded}
        confirmed = offsite.newest_name((n for n in names if record.files[n].sha256), self.now)
        if confirmed is not None:
            keeping.add(confirmed)
        for name in sorted(set(names) - keeping, key=offsite.order):
            if provider.delete(ctx, target, name):
                del record.files[name]
                ctx.say(f"Deleted {name} at the provider (older than what is kept).")
            else:
                ctx.warn(f"{name} could not be deleted at the provider; the next upload retries.")
        newest = offsite.newest_name(record.files, self.now)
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
        found = monthly.run_test(ctx, target, record, listing, self.now)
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
                msg("offsite.test_failed", reason=_reason_text(record.reason)),
            )
            record.test_alerted = record.test_alerted or sent
        elif record.tested == monthly.PASSED and record.test_alerted:
            record.test_alerted = not self._say(
                "offsite test passes again",
                msg("offsite.test_passes"),
            )
        self._tell_waiting(before_the_work=False)
        if record.waiting_alerted and not record.waiting:
            record.waiting_alerted = not self._say(
                "offsite upload works again",
                msg("offsite.upload_works"),
            )

    def _tell_waiting(self, before_the_work: bool) -> None:
        record = self.record
        today = datetime.datetime.fromtimestamp(self.now, datetime.UTC).date().isoformat()
        # Before the work, tonight has not failed yet: only the nights before it count.
        nights = [day for day in record.waiting if not (before_the_work and day == today)]
        if len(nights) >= NIGHTS and not record.waiting_alerted:
            record.waiting_alerted = self._say(
                "offsite upload waiting",
                msg("offsite.upload_waits"),
            )
            if record.waiting_alerted and before_the_work:
                self._save()

    def _tell_time(self, name: str) -> None:
        """Once for each archive, however many nights its upload takes."""
        if self.record.time_told == name:
            return
        if self._say(
            "offsite backup time differs from its name",
            msg("offsite.time_differs"),
        ):
            self.record.time_told = name
            self._save()  # now: the run may be cut off before its end

    def _say(self, headline: str, happened: Text) -> bool:
        """Tell the owner, in the household's language through Home Assistant and in English through
        the alert; whether it arrived, so that it is tried again if not."""
        ctx = self.ctx
        of_this_kind = f"cave_{headline.replace(' ', '_')}"  # a new try replaces the last one
        notification = notify(ctx, TITLE, happened, notification_id=of_this_kind)
        sent = alert.warn_owner(ctx, "offsite", headline, happened)
        return sent.delivered if alert.configured(ctx) else notification.delivered
