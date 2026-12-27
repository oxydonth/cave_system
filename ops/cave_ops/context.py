"""The ``Context`` every command receives: paths, settings and every seam to the outside world.

Commands reach the outside only through the context (the runner, the Home Assistant client, the
journal, the clock), so tests can replace each of them. ``Context.create`` builds the real one.
"""

from __future__ import annotations

import errno
import os
import stat
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import TextIO

from .envfile import NAMES, load_env
from .ha import DEFAULT_URL, HAClient, Transport, read_token, urllib_transport
from .lock import Lock
from .paths import Paths, default_data_dir
from .runner import Result, Runner, SubprocessRunner


def syslog_journal(message: str) -> None:
    """Write a line to the system journal (through syslog); silently nothing where there is none."""
    try:
        import syslog  # not available everywhere

        syslog.openlog("cave")
        syslog.syslog(syslog.LOG_INFO, message)
        syslog.closelog()
    except (ImportError, OSError):
        pass


def write_line(stream: TextIO, message: str) -> None:
    """Write one line of a command's output, at once and never at the command's expense.

    Flushed at once: under systemd the output is a pipe to the journal, which Python would buffer,
    so that the journal showed a run's progress only at its end, out of order with its warnings,
    and lost it to a kill or a power cut (found by the server rehearsal).

    Best effort: the reader may be gone (a pager closed early, `| head`, a dropped SSH session, a
    restarted journal). Python ignores SIGPIPE, so the write raises instead, and that must never
    stop an update or a restore half-way, least of all on its way back. The stream is then pointed
    at /dev/null, so that neither later lines, nor the programs a command starts with this output,
    nor Python's final flush at exit fail on it again.

    That holds only where the reader is gone: ``BrokenPipeError``, ``ConnectionResetError``, a
    closed stream (``ValueError``) or a terminal that hung up (``EIO``). Any other ``OSError``
    (``EAGAIN`` on a full non-blocking pipe, ``ENOSPC`` on a full disk) is passed over: the stream
    stays and the command goes on. The line is lost, or comes out late with the next one, because
    Python's buffered writer usually keeps the bytes it could not write (a very long line may leave
    a part without its newline).
    """
    try:
        print(message, file=stream, flush=True)
    except (BrokenPipeError, ConnectionResetError, ValueError):
        _silence(stream)
    except OSError as error:
        if error.errno == errno.EIO and _is_device(stream):
            _silence(stream)


def _is_device(stream: TextIO) -> bool:
    """Whether ``stream`` is a terminal, also one that hung up, which ``isatty`` denies: a character
    device. ``EIO`` from a file is a disk's, and may pass."""
    try:
        return stat.S_ISCHR(os.fstat(stream.fileno()).st_mode)
    except (OSError, ValueError, AttributeError):
        return False


def _silence(stream: TextIO) -> None:
    """Send whatever ``stream`` still has, and everything after it, to /dev/null."""
    try:
        target = stream.fileno()
    except (OSError, ValueError, AttributeError):
        return  # not a file descriptor (a test's buffer): the next write simply fails again
    try:
        devnull = os.open(os.devnull, os.O_WRONLY)
        try:
            os.dup2(devnull, target)
        finally:
            os.close(devnull)
        stream.flush()
    except (OSError, ValueError):
        pass


@dataclass
class Context:
    """Everything a command needs. Fields are replaceable; the methods are conveniences."""

    paths: Paths
    env: dict[str, str]
    """``.env`` overlaid by the process environment, for the names in ``envfile.VARIABLES``."""
    runner: Runner = field(default_factory=SubprocessRunner)
    out: TextIO = field(default_factory=lambda: sys.stdout)
    err: TextIO = field(default_factory=lambda: sys.stderr)
    stdin: TextIO = field(default_factory=lambda: sys.stdin)
    """Where a secret is read from, never an argument (``cave offsite --import-key``)."""
    transport: Transport = urllib_transport
    ha_url: str = DEFAULT_URL
    journal: Callable[[str], None] = syslog_journal
    sleep: Callable[[float], None] = time.sleep
    monotonic: Callable[[], float] = time.monotonic
    wall: Callable[[], float] = time.time
    """Seconds since the epoch: for what has to be compared across runs (``cave watch``)."""
    host: Path = Path("/")
    """The root of the host's own files, where ``cave watch`` and ``status`` read the state of the
    operating system's updates (``commands/_os_updates.py``); tests give a directory of their
    own."""
    language_answers: list[str | None] = field(default_factory=list)
    """What Home Assistant answered about the dashboard's language in this run
    (``dashboard.asked_language``); empty until it was asked."""
    compose_files: tuple[str, ...] = ()
    """Overlay files given to Compose after ``compose.yaml`` (the demo adds ``compose.sim.yaml``).

    Empty means Compose's own default: ``compose.yaml`` and, if present, ``compose.override.yaml``.
    Non-empty: ``compose.yaml``, then ``compose.override.yaml`` if present, then these files.
    """
    compose_env: dict[str, str] = field(default_factory=dict)
    """Environment added to every Compose call, over the process environment and ``.env``
    (Compose lets the environment win). The demo sets ``CAVE_DATA`` here for a state directory
    of its own."""

    @classmethod
    def create(cls, root: Path, environ: Mapping[str, str] | None = None) -> Context:
        """The real context for the checkout at ``root``, reading ``.env`` if it exists."""
        environ = os.environ if environ is None else environ
        env = load_env(root / ".env")
        env.update({name: environ[name] for name in NAMES if name in environ})
        data = env.get("CAVE_DATA") or str(default_data_dir(root, environ))
        return cls(paths=Paths(root=root, data=Path(data)), env=env)

    # --- output
    def say(self, message: str = "") -> None:
        write_line(self.out, message)

    def warn(self, message: str) -> None:
        write_line(self.err, message)

    # --- external programs, always from the checkout so Compose finds compose.yaml and .env
    def docker(
        self,
        *args: str,
        capture: bool = True,
        check: bool = False,
        input_text: str | None = None,
        timeout: float | None = None,
        env: Mapping[str, str] | None = None,
    ) -> Result:
        """``docker <args>``; the keywords are those of ``Runner.run``."""
        return self.runner.run(
            ["docker", *args],
            cwd=self.paths.root,
            env=env,
            capture=capture,
            check=check,
            input_text=input_text,
            timeout=timeout,
        )

    def compose_prefix(self) -> list[str]:
        """The ``-f`` options of ``compose_files``; empty when Compose may choose its files."""
        if not self.compose_files:
            return []
        files = ["compose.yaml"]
        if (self.paths.root / "compose.override.yaml").is_file():
            files.append("compose.override.yaml")
        return [part for name in (*files, *self.compose_files) for part in ("-f", name)]

    def compose(
        self,
        *args: str,
        capture: bool = True,
        check: bool = False,
        input_text: str | None = None,
        timeout: float | None = None,
        env: Mapping[str, str] | None = None,
    ) -> Result:
        """``docker compose <args>`` for the active profiles, ``compose_files`` and ``compose_env``.

        ``env`` is added to ``compose_env`` for this call.
        """
        merged = {**self.compose_env, **(env or {})}
        return self.docker(
            "compose",
            *self.compose_prefix(),
            *args,
            capture=capture,
            check=check,
            input_text=input_text,
            timeout=timeout,
            env=merged or None,
        )

    def git(
        self, *args: str, capture: bool = True, check: bool = False, timeout: float | None = 120.0
    ) -> Result:
        """``git <args>`` in the checkout. Bounded by ``timeout`` (``None``: unbounded)."""
        return self.runner.run(
            ["git", *args], cwd=self.paths.root, capture=capture, check=check, timeout=timeout
        )

    # --- Home Assistant
    def ha(self, *, timeout: float = 10.0) -> HAClient | None:
        """A client with the script token, or ``None`` before ``cave bootstrap`` has made one."""
        token = read_token(self.paths)
        if token is None:
            return None
        return HAClient(token, base_url=self.ha_url, transport=self.transport, timeout=timeout)

    # --- the lock of concept section 4.5
    def lock(self, command: str, *, name: str | None = None, wait_for_check: bool = True) -> Lock:
        """``with ctx.lock("update"):`` raises ``LockBusy`` if another command holds it, after
        waiting for the release check (``lock.CHECK_WAIT``) or trying for ``lock.PATIENCE``
        seconds. ``name`` and ``wait_for_check`` are for the release check itself."""
        return Lock(
            self.paths.lock_file,
            command,
            name=name,
            wait_for_check=wait_for_check,
            sleep=self.sleep,
            monotonic=self.monotonic,
        )
