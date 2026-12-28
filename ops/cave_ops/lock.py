"""The one lock (``CAVE_DATA/.cave/lock``) of ``apply``, ``bootstrap``, ``update``, ``backup`` and
``restore``.

It is an advisory ``flock``, so the operating system releases it when the holder dies, however
it dies. A second holder does not wait for the first: it tries for ``PATIENCE`` seconds and then
fails. That short patience is for ``held_by``, which ``status`` and ``cave watch`` use to see who
holds the lock: it takes a shared lock for an instant, and a command that starts in exactly that
instant must not be refused because of it.

Root (``update``, ``backup``, ``restore``) and the service user (``apply``) both take it, in either
order. So the lock needs no write access (``flock`` works on a read-only descriptor; only the
holder's name is then not written), and when root takes it, it gives ``CAVE_DATA/.cave`` and the
lock file to the owner of ``CAVE_DATA``: the file root created, or found as its own, becomes the
service user's again. That also repairs a server where an earlier version left them root's.

The name in the file is the last one written. A holder that could not write it leaves its
predecessor's there, so a name is believed only while the process it names is alive.

**The release check** (``cave update --check``, concept section 4.6) holds the lock under a name of
its own, ``release check``, which no other command writes, for at most 90 seconds. A command that
finds the lock held by it waits for it, at most ``CHECK_WAIT`` seconds, and then refuses naming it;
for every other holder it tries for ``PATIENCE`` seconds as before. It reads the holder again at
every try, so that a command that waited for the check and then finds another holder gives up after
``PATIENCE`` seconds counted from that change.
"""

from __future__ import annotations

import fcntl
import os
import re
import time
from collections.abc import Callable
from pathlib import Path
from types import TracebackType

from .errors import CaveError
from .texts import ENGLISH, Text, msg, render

PATIENCE = 2.0
"""Seconds a command keeps trying to take a lock that is held, before it gives up. Covers an
instant probe by ``held_by``; a command that really holds the lock takes far longer."""
RETRY = 0.05
CHECK_NAME = "release check"
"""The lock's name for the release check: no command name in backquotes, so that no other command
can be taken for it."""
CHECK_WAIT = 130.0
"""Seconds a command waits for the release check: its unit's backstop (``TimeoutStartSec=2min``)
and a margin."""
CHECK_RETRY = 0.5
UNKNOWN_HOLDER = "another cave command"
_PID = re.compile(r"\(pid (\d+)[,)]")
_SINCE = re.compile(r"since (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)")


class LockBusy(CaveError):
    """Another ``cave`` command holds the lock."""

    def __init__(self, holder: str) -> None:
        self.text = msg("lock.busy", holder=holder_text(holder))
        super().__init__(str(self.text))
        self.holder = holder


def is_release_check(holder: str | None) -> bool:
    """Whether the holder ``_holder`` or ``held_by`` named is the release check."""
    return bool(holder) and str(holder).startswith(f"{CHECK_NAME} (pid ")


HOLDER_WORDS = (
    ("`cave backup`", "a backup"),
    ("`cave restore`", "a restore"),
    ("`cave apply`", "apply"),
    ("`cave bootstrap`", "bootstrap"),
    ("`cave update`", "another update"),
    ("`cave check`", "a configuration check"),
)


def holder_words(holder: str | None) -> str:
    """The holder in the fixed words of the last request's ``waiting`` (concept section 4.6)."""
    text = str(holder or "")
    if is_release_check(text):
        return "the release check"
    for name, words in HOLDER_WORDS:
        if text.startswith(f"{name} (pid "):
            return words
    return "another command"


_HOLDER_KEYS = {
    "a backup": "backup",
    "a restore": "restore",
    "apply": "apply",
    "bootstrap": "bootstrap",
    "another update": "update",
    "a configuration check": "check",
    "the release check": "release_check",
    "another command": "other",
}


def holder_text(holder: str | None) -> Text:
    """The holder as a message names it: in English as the lock file says it, else in the words
    of its kind."""
    key = f"lock.holder.{_HOLDER_KEYS.get(holder_words(holder), 'other')}"
    return Text(
        lambda language, _: str(holder) if language == ENGLISH else render(key, language, {})
    )


def _euid() -> int:
    """The effective user; a function so that tests can pretend to be root."""
    return os.geteuid()


def _owner_of(path: Path) -> tuple[int, int]:
    """Who owns ``path``; a function so that tests can pretend another owner."""
    info = path.stat()
    return info.st_uid, info.st_gid


def _hand_over(path: Path, owner: tuple[int, int], fd: int | None = None) -> None:
    """As root, make ``path`` (or the open ``fd``) belong to ``owner`` if it does not already."""
    info = os.fstat(fd) if fd is not None else path.lstat()
    if (info.st_uid, info.st_gid) == owner:
        return
    if fd is not None:
        os.fchown(fd, *owner)
    else:
        os.lchown(path, *owner)  # never through a link


def _alive(pid: int) -> bool:
    """Whether a process ``pid`` exists (of any user)."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # it exists, it is only someone else's
    except OSError:
        return False
    return True


def _started_at(pid: int) -> float | None:
    """When process ``pid`` started, in seconds since the epoch; ``None`` where that cannot be
    read (only Linux's ``/proc`` says it, which is what the server runs)."""
    try:
        stat = Path(f"/proc/{pid}/stat").read_text(encoding="ascii", errors="replace")
        boot = next(
            float(line.split()[1])
            for line in Path("/proc/stat").read_text(encoding="ascii").splitlines()
            if line.startswith("btime ")
        )
        ticks = float(stat.rsplit(")", 1)[1].split()[19])  # field 22, after "(comm)"
        return boot + ticks / os.sysconf("SC_CLK_TCK")
    except (OSError, ValueError, IndexError, StopIteration):
        return None


def _holder(fd: int) -> str:
    """The holder named in the lock file, if that process still lives; else ``UNKNOWN_HOLDER``.

    A holder that could not write the file (the service user, while an earlier version's lock
    file is still root's) leaves the previous holder's name in it: a process that has ended, or
    whose number another process has since been given (after a reboot, say). So the name is
    believed only while a process with that number lives and, where its start can be read, did
    not start after the time the name was written.
    """
    text = os.pread(fd, 200, 0).decode(errors="replace").strip()
    found = _PID.search(text)
    if not text or found is None or not _alive(int(found.group(1))):
        return UNKNOWN_HOLDER
    since = _SINCE.search(text)
    started = _started_at(int(found.group(1)))
    if since is not None and started is not None:
        try:
            written = time.mktime(time.strptime(since.group(1), "%Y-%m-%d %H:%M:%S"))
        except (ValueError, OverflowError):
            return UNKNOWN_HOLDER
        if started > written + 2:  # a later process with the same number
            return UNKNOWN_HOLDER
    return text


def held_by(path: Path) -> str | None:
    """Who holds the lock at ``path`` right now, or ``None``. Needs only read access.

    For ``status`` and ``cave watch``, which must not take the lock. It probes with a shared lock
    for an instant; a command that tries to take the lock in exactly that instant keeps trying
    for ``PATIENCE`` seconds, so it is not refused because of the probe.
    """
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return None
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return _holder(fd)
        fcntl.flock(fd, fcntl.LOCK_UN)
        return None
    finally:
        os.close(fd)


class Lock:
    """``with Lock(path, "update"): ...``. Raises ``LockBusy`` naming the holder if it is taken.

    ``name`` is what is written into the file (default: the command in backquotes; the release check
    writes ``CHECK_NAME``). ``wait_for_check`` makes ``acquire`` wait up to ``CHECK_WAIT`` seconds
    for the release check; the release check itself does not wait for anything. ``sleep`` and
    ``monotonic`` are the clock of the patience (``ctx.lock`` passes the context's, so that tests do
    not wait).
    """

    def __init__(
        self,
        path: Path,
        command: str,
        *,
        name: str | None = None,
        wait_for_check: bool = True,
        sleep: Callable[[float], None] = time.sleep,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._path = path
        self._command = command
        self._name = name or f"`cave {command}`"
        self._wait_for_check = wait_for_check
        self._sleep = sleep
        self._monotonic = monotonic
        self._fd: int | None = None

    def acquire(self) -> None:
        fd, writable = self._open()
        try:
            self._wait(fd)
        except BaseException:
            os.close(fd)
            raise
        self._took(fd, writable)

    def try_acquire(self) -> str | None:
        """One try, without any patience: ``None`` when the lock is now held, else who holds it.
        For a caller that waits on its own terms (an install requested from Home Assistant)."""
        fd, writable = self._open()
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            holder = _holder(fd)
            os.close(fd)
            return holder
        self._took(fd, writable)
        return None

    def _wait(self, fd: int) -> None:
        """Take the lock on ``fd``, trying as the holder at each try allows, else ``LockBusy``."""
        other_since: float | None = self._monotonic()
        check_until: float | None = None
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return
            except BlockingIOError:
                holder = _holder(fd)
                now = self._monotonic()
                if self._wait_for_check and is_release_check(holder):
                    other_since = None
                    if check_until is None:
                        check_until = now + CHECK_WAIT
                    if now >= check_until:
                        raise LockBusy(holder) from None
                    self._sleep(CHECK_RETRY)
                    continue
                if other_since is None:
                    other_since = now
                if now >= other_since + PATIENCE:
                    raise LockBusy(holder) from None
                self._sleep(RETRY)

    def _open(self) -> tuple[int, bool]:
        directory = self._path.parent
        root = _euid() == 0
        directory.mkdir(parents=True, exist_ok=True)
        if root:
            if directory.is_symlink():
                # Root would create the lock and hand files over wherever the link points.
                raise CaveError(
                    f"{directory} is a symbolic link; it must be a directory. Nothing was changed."
                )
            _hand_over(directory, _owner_of(directory.parent))
        writable = True
        try:
            fd = os.open(self._path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o644)
        except PermissionError:
            # A lock file that another user made (root's, from an earlier version): flock needs
            # no write access, only the holder's name cannot be written.
            writable = False
            try:
                fd = os.open(self._path, os.O_RDONLY | os.O_NOFOLLOW)
            except OSError as error:
                raise CaveError(
                    f"cannot take the lock {self._path}: {error.strerror}. {directory} must "
                    "belong to the service user: the next root command that takes the lock (the "
                    "nightly backup, or `sudo ./cave backup`) gives it back, or run "
                    f"`sudo chown -R <service user>: {directory}`."
                ) from error
        return fd, writable

    def _took(self, fd: int, writable: bool) -> None:
        """The lock is held on ``fd``: as root give the file to the owner of its directory, and
        write the holder's name."""
        if _euid() == 0:
            _hand_over(self._path, _owner_of(self._path.parent), fd)
            os.fchmod(fd, 0o644)
        if writable:
            stamp = time.strftime("%Y-%m-%d %H:%M:%S")
            os.ftruncate(fd, 0)
            text = f"{self._name} (pid {os.getpid()}, since {stamp})\n"
            os.pwrite(fd, text.encode(), 0)
        self._fd = fd

    def release(self) -> None:
        if self._fd is not None:
            os.close(self._fd)  # closing the descriptor drops the flock
            self._fd = None

    def __enter__(self) -> Lock:
        self.acquire()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.release()
