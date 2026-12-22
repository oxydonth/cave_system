"""Waiting, with Home Assistant's clock standing still, for what midea-local's connection to the
simulated PortaSplit still has to receive.

What one end of a connection on 127.0.0.1 does (a refusal, a close, a reply) reaches the other end
once the kernel has delivered it. Linux delivers on the loopback interface before the sender's call
returns, so the event loop's next round sees it; macOS queues the packet for the loopback
interface's own input thread, so it can come after any number of rounds that take no real time.
A rig that moves the clock on meanwhile lets midea-local's timeouts (10 s) end a connection attempt
whose answer was on its way, and counts the seconds (issue 213).
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import pytest
from midealocal.device import MideaDevice

from cave_sim.midea.unit import PortaSplit


async def without_time(
    serve: Callable[[], Awaitable[None]],
    condition: Callable[[], bool],
    what: str,
    rounds: int = 1000,
) -> None:
    """Run ``serve`` until ``condition`` holds, Home Assistant's clock standing still; between
    rounds the operating system gets 2 ms of real time. No time passes in ``rounds`` rounds (2 s of
    real time at least): what needs one of midea-local's timeouts never shows."""
    for _ in range(rounds):
        await serve()
        if condition():
            return
        # Blocks the event loop on purpose: with the clock frozen nothing falls due meanwhile,
        # and an await cannot wait in real time (asyncio.sleep runs on the frozen clock).
        time.sleep(0.002)  # noqa: ASYNC251 - real time for the kernel, see above
    raise AssertionError(f"{what}: not without time passing")


@dataclass(eq=False)
class _Attempt:
    """One ``MideaDevice.connect`` that has not returned."""

    device: MideaDevice
    answerable: bool = True
    """Whether the unit has answered all along: only then does it end without a timeout."""

    def waits_for_the_kernel(self) -> bool:
        """The TCP connection is not up yet (the kernel makes it also for a unit that then
        answers nothing: midea-local's own 10 s for the handshake begin after it), or the unit
        answers."""
        return self.device._writer is None or self.answerable


class ConnectionAttempts:
    """midea-local's connection attempts under way: the TCP connection, the handshake and the
    first queries."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._pending: set[_Attempt] = set()
        connect = MideaDevice.connect

        async def tracked(device: MideaDevice, *args: Any, **kwargs: Any) -> bool:
            attempt = _Attempt(device)
            self._pending.add(attempt)
            try:
                return await connect(device, *args, **kwargs)
            finally:
                self._pending.discard(attempt)

        monkeypatch.setattr(MideaDevice, "connect", tracked)

    async def let_end(self, unit: PortaSplit) -> None:
        """Return once nothing is under way that only waits for the kernel: an attempt's TCP
        connection is up (or refused) and, while the unit answers, the attempt has ended, before
        the clock moves. An attempt made while the unit answers nothing (no power, silent Wi-Fi)
        is left, once connected, to midea-local's timeouts, also after the unit is back. Returns
        at once when there is nothing to wait for."""
        if not (unit.reachable or unit.network == "refused"):
            for attempt in self._pending:
                attempt.answerable = False

        def ended() -> bool:
            return not any(attempt.waits_for_the_kernel() for attempt in self._pending)

        if not ended():
            # Far longer than a delivery takes on a loaded machine: 10 s of real time at least.
            await without_time(
                _yield, ended, "midea-local's connection attempt did not end", rounds=5000
            )


async def _yield() -> None:
    """Let the event loop serve its sockets."""
    for _ in range(20):
        await asyncio.sleep(0)
