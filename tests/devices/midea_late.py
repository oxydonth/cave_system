"""The simulated PortaSplit's TCP traffic held back by real milliseconds in both directions, as a
busy machine's loopback interface delivers it (``tests/devices/midea_link.py``).

What one end sends arrives, and a close is noticed, ``delay`` seconds of real time later than the
kernel delivers it; the order stays. ``hold_client`` comes before ``ConnectionAttempts`` is made
and ``hold_server`` after it, so that the link's own count sees the sending at once and the
arrival only when it happens.
"""

from __future__ import annotations

import asyncio
import queue
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

import pytest
from midealocal.device import MideaDevice

from cave_sim.midea import server


def _now() -> float:
    # Not time.monotonic: the freezer fixture freezes it.
    return time.clock_gettime(time.CLOCK_MONOTONIC)


class LateLink:
    """A thread that hands each held call back to the event loop once it is due."""

    def __init__(self, delay: float) -> None:
        self.delay = delay
        self.held = 0
        """How many calls have been held back."""
        self._calls: queue.Queue[tuple[float, Callable[[], object] | None]] = queue.Queue()
        self._loop: asyncio.AbstractEventLoop
        self._thread = threading.Thread(target=self._run, daemon=True)

    def hold(self, call: Callable[..., object]) -> Callable[..., None]:
        def held(*args: Any) -> None:
            self._loop = asyncio.get_running_loop()
            self.held += 1
            self._calls.put((_now() + self.delay, lambda: call(*args)))

        return held

    def _run(self) -> None:
        while True:
            due, call = self._calls.get()
            if call is None:
                return
            time.sleep(max(0.0, due - _now()))
            if not self._loop.is_closed():
                self._loop.call_soon_threadsafe(call)

    def hold_client(self, monkeypatch: pytest.MonkeyPatch) -> None:
        authenticate = MideaDevice.authenticate

        async def late(device: MideaDevice) -> None:
            reader = device._reader
            assert reader is not None
            for name in ("feed_data", "feed_eof", "set_exception"):
                setattr(reader, name, self.hold(getattr(reader, name)))
            await authenticate(device)

        monkeypatch.setattr(MideaDevice, "authenticate", late)

    def hold_server(self, monkeypatch: pytest.MonkeyPatch) -> None:
        protocol = server._UnitProtocol
        for name in ("data_received", "connection_lost"):
            original = getattr(protocol, name)

            def late(unit_end: Any, *args: Any, original: Any = original) -> None:
                self.hold(original)(unit_end, *args)

            monkeypatch.setattr(protocol, name, late)


@contextmanager
def late_link(delay: float) -> Iterator[LateLink]:
    link = LateLink(delay)
    link._thread.start()
    try:
        yield link
    finally:
        link._calls.put((0.0, None))
        link._thread.join()
