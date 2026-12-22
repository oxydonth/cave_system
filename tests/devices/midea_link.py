"""Waiting, with Home Assistant's clock standing still, for what midea-local's connection to the
simulated PortaSplit still has to receive.

What one end of a connection on 127.0.0.1 does (a refusal, a close, a reply) reaches the other end
once the kernel has delivered it. Linux delivers on the loopback interface before the sender's call
returns, so the event loop's next round sees it; macOS queues the packet for the loopback
interface's own input thread, so it can come after any number of rounds that take no real time.
A rig that moves the clock on meanwhile lets midea-local's timeouts (10 s) end a connection attempt
whose answer was on its way, and counts the seconds (issue 213). The same holds on an open
connection for a command, a reply, a push or a close: each end's sending is counted against the
other end's receiving, and a close against its being noticed, so the clock stands still while
anything is on its way (issue 242).

A unit that answers correctly but some simulated seconds late fails with "midea-local's
connection attempt did not end": while it answers, an attempt is waited for without time passing.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import pytest
from midealocal.device import MideaDevice

from cave_sim.midea import server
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


@dataclass(eq=False)
class _ClientEnd:
    """midea-local's end of one TCP connection, from its handshake on."""

    reader: asyncio.StreamReader
    writer: asyncio.StreamWriter
    sent: int = 0
    received: int = 0


@dataclass(eq=False)
class _UnitEnd:
    """The simulated unit's end of one TCP connection."""

    transport: asyncio.BaseTransport
    open_at: set[asyncio.Transport]
    """The server's connections that have not been lost yet."""
    sent: int = 0
    received: int = 0


class _Traffic:
    """What is on its way between midea-local and the simulated unit. The two ends of a
    connection are paired by midea-local's port."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._clients: dict[int, _ClientEnd] = {}
        self._units: dict[int, _UnitEnd] = {}
        self._hook_client(monkeypatch)
        self._hook_unit(monkeypatch)

    def _hook_client(self, monkeypatch: pytest.MonkeyPatch) -> None:
        authenticate = MideaDevice.authenticate

        async def counted(device: MideaDevice) -> None:
            reader, writer = device._reader, device._writer
            assert reader is not None
            assert writer is not None
            end = _ClientEnd(reader, writer)
            self._clients[writer.get_extra_info("sockname")[1]] = end
            write, feed_data = writer.transport.write, reader.feed_data

            def sent(data: bytes) -> None:
                end.sent += len(data)
                write(data)

            def received(data: bytes) -> None:
                end.received += len(data)
                feed_data(data)

            monkeypatch.setattr(writer.transport, "write", sent)
            monkeypatch.setattr(reader, "feed_data", received)
            await authenticate(device)

        monkeypatch.setattr(MideaDevice, "authenticate", counted)

    def _hook_unit(self, monkeypatch: pytest.MonkeyPatch) -> None:
        protocol = server._UnitProtocol
        connection_made, data_received = protocol.connection_made, protocol.data_received

        def made(unit_end: Any, transport: asyncio.Transport) -> None:
            end = _UnitEnd(transport, unit_end._server.transports)
            self._units[transport.get_extra_info("peername")[1]] = end
            write = transport.write

            def sent(data: bytes) -> None:
                end.sent += len(data)
                write(data)

            monkeypatch.setattr(transport, "write", sent)
            connection_made(unit_end, transport)

        def received(unit_end: Any, data: bytes) -> None:
            self._units[unit_end._transport.get_extra_info("peername")[1]].received += len(data)
            data_received(unit_end, data)

        monkeypatch.setattr(protocol, "connection_made", made)
        monkeypatch.setattr(protocol, "data_received", received)

    def arrived(self) -> tuple[object, ...]:
        """What has arrived so far, data and closes, to tell whether anything arrived meanwhile."""
        return (
            tuple(
                (end, end.received, end.reader.at_eof(), end.reader.exception() is not None)
                for end in self._clients.values()
            ),
            tuple(
                (end, end.received, end.transport in end.open_at) for end in self._units.values()
            ),
        )

    def quiet(self) -> bool:
        """Nothing is on its way: what either end has sent the other has received, and a
        connection one end has closed the other has seen closed. What is sent to an end that has
        closed never arrives and is not waited for."""
        for port, client in self._clients.items():
            unit = self._units.get(port)
            client_closed = client.writer.is_closing()
            unit_closed = unit is not None and unit.transport.is_closing()
            if not client_closed:
                noticed = client.reader.at_eof() or client.reader.exception() is not None
                if unit_closed and not noticed:
                    return False
                if not unit_closed and unit is not None and client.received < unit.sent:
                    return False
            if not unit_closed:
                if client_closed:
                    if unit is not None and unit.transport in unit.open_at:
                        return False
                elif client.sent > (0 if unit is None else unit.received):
                    return False
        return True


class ConnectionAttempts:
    """midea-local's connection attempts under way (the TCP connection, the handshake and the
    first queries), and what is on its way on its connections."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._pending: set[_Attempt] = set()
        self._traffic = _Traffic(monkeypatch)
        self.made = 0
        """How many connection attempts have begun."""
        self._served = self._traffic.arrived()
        connect = MideaDevice.connect

        async def tracked(device: MideaDevice, *args: Any, **kwargs: Any) -> bool:
            attempt = _Attempt(device)
            self._pending.add(attempt)
            self.made += 1
            try:
                return await connect(device, *args, **kwargs)
            finally:
                self._pending.discard(attempt)

        monkeypatch.setattr(MideaDevice, "connect", tracked)

    def settled(self) -> bool:
        """Nothing to wait for and nothing to serve: nothing on its way, no attempt that waits for
        the kernel, and nothing arrived since :meth:`let_end` last returned."""
        return (
            self._traffic.arrived() == self._served
            and self._traffic.quiet()
            and not any(attempt.waits_for_the_kernel() for attempt in self._pending)
        )

    async def let_end(self, unit: PortaSplit, handle: Callable[[], Awaitable[None]]) -> None:
        """Return once nothing is under way that only waits for the kernel, before the clock
        moves: nothing is on its way on a connection, what arrived has been served, and an
        attempt's TCP connection is up (or
        refused) and, while the unit answers, the attempt has ended. An attempt made while the
        unit answers nothing (no power, silent Wi-Fi) is left, once connected, to midea-local's
        timeouts, also after the unit is back.

        ``handle`` is what Home Assistant does with what arrived; it can send again, so the link
        is looked at after it."""

        async def serve() -> None:
            """Let the event loop serve its sockets, and Home Assistant what they brought."""
            for _ in range(20):
                await asyncio.sleep(0)
            await handle()

        before = self._traffic.arrived()

        def ended() -> bool:
            nonlocal before
            # What arrived while ``serve`` ran may not be handled yet: that takes another round.
            before, last = self._traffic.arrived(), before
            # Here, not before: the attempt may have begun while ``serve`` ran.
            if not (unit.reachable or unit.network == "refused"):
                for attempt in self._pending:
                    attempt.answerable = False
            return (
                before == last
                and self._traffic.quiet()
                and not any(attempt.waits_for_the_kernel() for attempt in self._pending)
            )

        # Far longer than a delivery takes on a loaded machine: 10 s of real time at least.
        await without_time(
            serve,
            ended,
            "midea-local's connection attempt did not end, or its traffic did not arrive",
            rounds=5000,
        )
        self._served = before
