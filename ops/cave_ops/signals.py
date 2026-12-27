"""Signals while a command runs: one way to set a handler for a while, and what a dropped SSH
session does.

When the connection drops, the terminal goes away and the kernel and the login shell send SIGHUP to
everything that was started in it, which ends a program that does nothing about it. A command that
changes the home must not end there: a restore cut off half-way leaves the stack stopped, and
nobody is at the terminal any more to run it again. Nor is a dropped connection a wish to stop, as
Ctrl-C and SIGTERM are: an update that took it for one would undo a good release and never try it
again by itself. So those commands finish (``outlives_the_terminal``), and what became of them is in
the notification and in ``cave status``.

* **The programs they start** (Git, Docker Compose, the copy of a database) are in the same session
  and get SIGHUP too. A program inherits an ignored signal, so they go on as well.
* **The output** goes nowhere: ``context.write_line`` never lets that end a command.
* **Ctrl-C and SIGTERM** do what they always did. After a dropped connection, SIGTERM is the way to
  stop the command.
* **A SIGHUP that was ignored already** (``nohup``) stays ignored, whatever handler a command sets.
"""

from __future__ import annotations

import contextlib
import signal
from collections.abc import Callable, Iterable, Iterator
from types import FrameType
from typing import Any

Handler = Callable[[int, FrameType | None], Any] | signal.Handlers


@contextlib.contextmanager
def handled(numbers: Iterable[signal.Signals], handler: Handler) -> Iterator[None]:
    """``handler`` for these signals while the block runs; the handlers from before are back after
    it. Off the main thread, where Python sets no handler, nothing changes."""
    previous: dict[signal.Signals, Any] = {}
    try:
        with contextlib.suppress(ValueError):  # not the main thread
            for number in numbers:
                if number == signal.SIGHUP and signal.getsignal(number) is signal.SIG_IGN:
                    continue
                previous[number] = signal.signal(number, handler)
        yield
    finally:
        for number, before in previous.items():
            signal.signal(number, before)


@contextlib.contextmanager
def outlives_the_terminal() -> Iterator[None]:
    """For the ``run`` of a command that changes the home (``@outlives_the_terminal()``): a dropped
    SSH session neither ends it nor the programs it starts (module docstring)."""
    with handled((signal.SIGHUP,), signal.SIG_IGN):
        yield
