"""Waiting in tests, with one generous limit.

A runner that is busy is many times slower than a developer's machine, so a tight limit fails a
test without a fault. With one generous limit, a test still fails when what it waits for never
comes.
"""

from __future__ import annotations

import threading
import time

LIMIT = 30  # seconds


def threads_ended(prefix: str, before: frozenset[threading.Thread] = frozenset()) -> None:
    """Let the threads whose name begins with ``prefix``, those in ``before`` left out, end before
    the test library counts threads: one can still be there when its work is done. One that runs
    on after the limit is left for the library to report."""
    deadline = time.monotonic() + LIMIT  # for all of them together
    for thread in threading.enumerate():
        if thread.name.startswith(prefix) and thread not in before:
            thread.join(max(0.0, deadline - time.monotonic()))
