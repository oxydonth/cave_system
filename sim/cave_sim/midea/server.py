"""The simulated PortaSplit's network side: discovery over UDP and the encrypted TCP connection.

What ``midea-local`` 15.2.1 does on the network (``discover.py``, ``discover``; ``device.py``,
``connect``, ``authenticate``, ``_read_loop``): it sends its discovery message to UDP port 6445 of
the address it is given and takes the unit's address from the sender of the reply; it opens one
TCP connection to the port the unit names, sends the token, and reads the handshake's 72 bytes;
then it exchanges 8370 frames, each holding one V2 packet with one appliance message, and sends a
heartbeat every 10 s.

The unit answers only while it is :attr:`~cave_sim.midea.unit.PortaSplit.reachable`. Without
power or Wi-Fi (``silent``) it reads and drops whatever arrives and sends nothing, on open
connections and new ones alike: a client notices only by its own timeouts. ``refused`` closes the
listening socket, so a connection is refused at once, and closes the open ones.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from dataclasses import dataclass

from cave_sim.midea.protocol import (
    ENCRYPTED_REQUEST,
    ENCRYPTED_RESPONSE,
    HANDSHAKE_REQUEST,
    TOKEN_LENGTH,
    ApplianceMessage,
    DiscoveryInfo,
    ProtocolError,
    Session8370,
    build_heartbeat_reply,
    build_v2,
    discovery_reply,
    is_discovery_request,
    parse_v2,
)
from cave_sim.midea.unit import Connection, PortaSplit

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class Identity:
    """Who the unit is on the network: what its discovery reply says, and its token and key."""

    device_id: int
    serial_number: str
    ssid: str
    subtype: int
    mac: bytes
    token: bytes
    key: bytes


class _UnitProtocol(asyncio.Protocol):
    """One TCP connection, from the unit's side."""

    def __init__(self, server: MideaServer) -> None:
        self._server = server
        self._unit = server.unit
        self._session = Session8370()
        self._transport: asyncio.Transport | None = None
        self._connection: Connection | None = None
        self._message_id = 0

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        if not isinstance(transport, asyncio.Transport):
            raise TypeError("the unit serves TCP")
        self._transport = transport
        self._server.transports.add(transport)

    def connection_lost(self, exc: Exception | None) -> None:
        if self._transport is not None:
            self._server.transports.discard(self._transport)
        if self._connection is not None:
            self._unit.disconnect(self._connection)
            self._connection = None

    def data_received(self, data: bytes) -> None:
        if not self._unit.reachable or self._transport is None:
            return
        try:
            frames = self._session.feed(data)
        except ProtocolError as error:
            _LOGGER.warning("Closing a connection that sent something unreadable: %s", error)
            self._transport.abort()
            return
        for frame in frames:
            if frame.message_type == HANDSHAKE_REQUEST:
                self._handshake(frame.payload)
            elif frame.message_type == ENCRYPTED_REQUEST and self._connection is not None:
                self._packet(frame.payload)

    def _handshake(self, token: bytes) -> None:
        if self._transport is None:
            return
        identity = self._server.identity
        if len(token) != TOKEN_LENGTH or token != identity.token:
            _LOGGER.info("Refusing a handshake with a token this unit does not have")
            self._server.handshakes_refused += 1
            self._transport.write(self._session.handshake_error())
            self._transport.close()
            return
        self._transport.write(self._session.handshake_reply(identity.key))
        self._connection = Connection(send=self.send, close=self._abort)
        self._unit.connect(self._connection)

    def _packet(self, payload: bytes) -> None:
        try:
            packet = parse_v2(payload)
        except ProtocolError as error:
            _LOGGER.warning("Ignoring a packet the unit cannot read: %s", error)
            return
        now = self._unit.clock.now()
        if packet.message is None:
            self._write(build_heartbeat_reply(self._server.identity.device_id, now))
            return
        try:
            message = ApplianceMessage.parse(packet.message)
        except ProtocolError as error:
            _LOGGER.warning("Ignoring a message the unit cannot read: %s", error)
            return
        for reply in self._unit.handle(message):
            self.send(reply)

    def send(self, message: ApplianceMessage) -> None:
        """Send one appliance message to the client."""
        self._message_id = (self._message_id + 1) & 0xFFFFFFFF
        self._write(
            build_v2(
                self._server.identity.device_id,
                message.serialize(),
                self._unit.clock.now(),
                self._message_id,
            )
        )

    def _write(self, packet: bytes) -> None:
        if self._transport is None or self._transport.is_closing() or not self._unit.reachable:
            return
        self._transport.write(self._session.encode(packet, ENCRYPTED_RESPONSE))

    def _abort(self) -> None:
        """Drop the connection without a word: the client sees a reset."""
        if self._transport is not None:
            self._transport.abort()


class _DiscoveryProtocol(asyncio.DatagramProtocol):
    def __init__(self, server: MideaServer) -> None:
        self._server = server
        self._transport: asyncio.DatagramTransport | None = None
        self.closed: asyncio.Future[None] = asyncio.get_running_loop().create_future()

    def connection_lost(self, exc: Exception | None) -> None:
        if not self.closed.done():
            self.closed.set_result(None)

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        if not isinstance(transport, asyncio.DatagramTransport):
            raise TypeError("discovery is UDP")
        self._transport = transport

    def datagram_received(self, data: bytes, addr: tuple[str | object, ...]) -> None:
        if self._transport is None or not self._server.unit.reachable:
            return
        if not is_discovery_request(data):
            return
        self._transport.sendto(self._server.discovery_reply(), addr)


class MideaServer:
    """The unit's TCP port and, optionally, its discovery port."""

    def __init__(
        self,
        unit: PortaSplit,
        identity: Identity,
        *,
        host: str = "127.0.0.1",
        port: int = 0,
        discovery_host: str | None = None,
        discovery_port: int | None = None,
        announced_port: int | None = None,
    ) -> None:
        """``port`` 0 takes a free port. ``discovery_port`` ``None`` serves no discovery.
        ``announced_port`` is the TCP port the discovery reply names, when it differs from the
        one listened on (a published port in Docker)."""
        self.unit = unit
        self.identity = identity
        self.host = host
        self.port = port
        self.discovery_host = discovery_host if discovery_host is not None else host
        self.discovery_port = discovery_port
        self.announced_port = announced_port
        self.transports: set[asyncio.Transport] = set()
        self.handshakes_refused = 0
        """How many handshakes came with a token other than the unit's."""
        self._server: asyncio.Server | None = None
        self._discovery: asyncio.DatagramTransport | None = None
        self._discovery_protocol: _DiscoveryProtocol | None = None
        self._relisten: asyncio.Task[None] | None = None
        unit.on_network_change = self._network_changed

    def discovery_info(self) -> DiscoveryInfo:
        """What the discovery reply says."""
        identity = self.identity
        return DiscoveryInfo(
            device_id=identity.device_id,
            port=self.announced_port or self.port,
            serial_number=identity.serial_number,
            ssid=identity.ssid,
            subtype=identity.subtype,
            mac=identity.mac,
        )

    def discovery_reply(self) -> bytes:
        """The reply to a discovery message."""
        return discovery_reply(self.discovery_info(), self.unit.clock.now())

    async def start(self) -> None:
        """Listen; with ``port`` 0 the port taken is in :attr:`port` afterwards."""
        if self.unit.network != "refused":
            await self._listen()
        if self.discovery_port is not None:
            await self.start_discovery(self.discovery_port)

    async def start_discovery(self, port: int) -> None:
        """Answer discovery on UDP ``port`` (the client sends to 6445) of the discovery host."""
        if self._discovery is not None:
            return
        loop = asyncio.get_running_loop()
        transport, protocol = await loop.create_datagram_endpoint(
            lambda: _DiscoveryProtocol(self), local_addr=(self.discovery_host, port)
        )
        self.discovery_port = port
        self._discovery = transport
        self._discovery_protocol = protocol

    async def stop_discovery(self) -> None:
        """Stop answering discovery, and return once its port is free."""
        transport, self._discovery = self._discovery, None
        protocol, self._discovery_protocol = self._discovery_protocol, None
        if transport is not None:
            transport.close()
        if protocol is not None:
            await protocol.closed

    async def _listen(self) -> None:
        if self._server is not None:
            return
        loop = asyncio.get_running_loop()
        self._server = await loop.create_server(
            lambda: _UnitProtocol(self), self.host, self.port, reuse_address=True
        )
        self.port = self._server.sockets[0].getsockname()[1]

    def _network_changed(self) -> None:
        refusing = self.unit.network == "refused"
        if refusing:
            self._refuse()
        elif self._server is None and self._relisten is None:
            with contextlib.suppress(RuntimeError):
                self._relisten = asyncio.get_running_loop().create_task(self._listen_again())

    def _refuse(self) -> None:
        """Close the port and every connection on it."""
        server, self._server = self._server, None
        if server is not None:
            server.close()
        for transport in list(self.transports):
            transport.abort()

    async def _listen_again(self) -> None:
        # The network may have changed again since this was scheduled (refused, online and
        # refused again in one turn of the loop), or while the port opened: it opens only for a
        # unit still online, and closes again for one that refuses by now.
        try:
            if self.unit.network != "refused":
                await self._listen()
            if self.unit.network == "refused":
                self._refuse()
        finally:
            self._relisten = None

    async def async_settle(self) -> None:
        """Wait until a change of :attr:`~PortaSplit.network` has taken effect on the socket."""
        if self._relisten is not None:
            await asyncio.shield(self._relisten)
        if self.unit.network != "refused" and self._server is None:
            await self._listen()

    async def stop(self) -> None:
        """Close everything."""
        if self._relisten is not None:
            await asyncio.shield(self._relisten)
        await self.stop_discovery()
        server, self._server = self._server, None
        if server is not None:
            server.close()
            # Also a connection accepted whose protocol has not started yet, which is in no list
            # of ours: wait_closed waits for every connection of the server.
            server.abort_clients()
        for transport in list(self.transports):
            transport.abort()
        if server is not None:
            await server.wait_closed()
        else:
            await asyncio.sleep(0)
