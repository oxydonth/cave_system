"""Running external programs (``docker``, ``git``) through one replaceable seam.

Commands never call ``subprocess`` themselves: they call ``ctx.runner`` (a ``Runner``), so tests
swap in the ``fake_runner`` fixture of ``tests/ops/conftest.py``.
"""

from __future__ import annotations

import os
import subprocess
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from .errors import CaveError
from .texts import msg


@dataclass(frozen=True)
class Result:
    """What a finished program left behind."""

    args: tuple[str, ...]
    returncode: int
    stdout: str = ""
    stderr: str = ""

    @property
    def ok(self) -> bool:
        return self.returncode == 0

    @property
    def output(self) -> str:
        """Standard output followed by standard error, for messages."""
        return self.stdout + self.stderr


def tail(result: Result, lines: int = 5) -> str:
    """The last ``lines`` lines of ``result``'s output on one line, for a message; its exit
    status when it printed nothing."""
    text = result.output.strip().splitlines()[-lines:]
    return " / ".join(line.strip() for line in text) or msg(
        "check.status", status=result.returncode
    )


class CommandError(CaveError):
    """A program exited with a failure and the caller asked for ``check=True``."""

    def __init__(self, result: Result) -> None:
        self.result = result
        tail = result.output.strip().splitlines()[-5:]
        detail = ("\n  " + "\n  ".join(tail)) if tail else ""
        super().__init__(
            f"`{' '.join(result.args)}` failed with status {result.returncode}{detail}"
        )


class Runner(Protocol):
    """Runs a program and reports what happened.

    ``capture=True`` collects the output in the ``Result``; ``capture=False`` lets the program
    write to the terminal (for ``logs`` and long-running ``up``), and the ``Result`` then has
    empty output. A program that cannot be started yields status 127 and a message in
    ``stderr`` rather than an exception. ``check=True`` raises ``CommandError`` on any failure.

    With ``sink``, the standard output is binary and handed to it block by block as it comes, and
    nothing of it or of the standard error is kept: for a download, so that the program writes
    into nothing but a pipe. An exception from ``sink`` kills the program and is raised.
    """

    def run(
        self,
        args: Sequence[str],
        *,
        cwd: Path | None = None,
        env: Mapping[str, str] | None = None,
        capture: bool = True,
        check: bool = False,
        input_text: str | None = None,
        timeout: float | None = None,
        sink: Callable[[bytes], None] | None = None,
    ) -> Result: ...


class SubprocessRunner:
    """The real runner."""

    def run(
        self,
        args: Sequence[str],
        *,
        cwd: Path | None = None,
        env: Mapping[str, str] | None = None,
        capture: bool = True,
        check: bool = False,
        input_text: str | None = None,
        timeout: float | None = None,
        sink: Callable[[bytes], None] | None = None,
    ) -> Result:
        argv = tuple(args)
        full_env = {**os.environ, **env} if env else None
        if sink is not None:
            return _stream(argv, sink, cwd, full_env, timeout)
        try:
            # Every program runs from a list of arguments, never through a shell, and is found on
            # PATH (sudo's secure_path, the units' fixed one). The callers pass constants, service
            # names of the tracked Compose files, values of .env, commit ids from Git and from the
            # update record, and release tags rebuilt from their numbers. What Home Assistant can
            # write (the update request) is compared with the tags, never passed on.
            done = subprocess.run(  # noqa: S603
                argv,
                cwd=cwd,
                env=full_env,
                input=input_text,
                capture_output=capture,
                text=True,
                timeout=timeout,
                check=False,
            )
            result = Result(argv, done.returncode, done.stdout or "", done.stderr or "")
        except FileNotFoundError:
            result = Result(argv, 127, "", f"{argv[0]}: command not found\n")
        except subprocess.TimeoutExpired:
            result = Result(argv, 124, "", f"{argv[0]}: timed out after {timeout} seconds\n")
        if check and not result.ok:
            raise CommandError(result)
        return result


def _stream(
    argv: tuple[str, ...],
    sink: Callable[[bytes], None],
    cwd: Path | None,
    env: Mapping[str, str] | None,
    timeout: float | None,
) -> Result:
    try:
        # As above: a list of arguments, never a shell.
        process = subprocess.Popen(  # noqa: S603
            argv, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
        )
    except FileNotFoundError:
        return Result(argv, 127, "", f"{argv[0]}: command not found\n")
    expired = threading.Event()

    def stop() -> None:
        expired.set()
        process.kill()

    timer = threading.Timer(timeout, stop) if timeout is not None else None
    if timer is not None:
        timer.start()
    try:
        assert process.stdout is not None  # noqa: S101 (PIPE was asked for)
        while block := process.stdout.read(1 << 20):
            sink(block)
        status = process.wait()
    finally:
        if timer is not None:
            timer.cancel()
        if process.poll() is None:
            process.kill()
            process.wait()
        if process.stdout is not None:
            process.stdout.close()
        if timer is not None:
            timer.join()  # its thread goes on for a moment after cancel()
    if expired.is_set():
        return Result(argv, 124, "", f"{argv[0]}: timed out after {timeout} seconds\n")
    return Result(argv, status)
