"""A simulated Shelly's network side: ``GET /shelly`` and the RPC WebSocket at ``/rpc``, for
either model (:class:`~cave_sim.shelly.rpc.ShellyRpcDevice`).

These are the two things ``aioshelly`` 14.0.1 uses for a Gen2+ device on the network
(``common.py``, ``get_info``: ``GET /shelly``; ``rpc_device/wsrpc.py``, ``WsRPC.connect``: a
WebSocket to ``/rpc``). ``GET /shelly`` needs no authentication (Shelly's documentation, General,
Authentication). The HTTP form of RPC (``GET /rpc/<method>``) is not served: Home Assistant does
not use it.

While the device is not reachable (no power, no Wi-Fi), every request is answered with nothing:
the connection is closed before a response, which ``aiohttp`` raises as a ``ClientError`` and
``aioshelly`` as ``DeviceConnectionError``. A real device that has left the network is not there
at all, so a client waits for its connection timeout instead; ``aioshelly`` and Home Assistant take
the same path for both. An open WebSocket is closed the same way, at once; a real one that loses
the Wi-Fi is noticed by the client only by its heartbeat (``aioshelly``'s ``WS_HEARTBEAT``, 55 s)
or by a call that times out (10 s).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from typing import Any

from aiohttp import WSMsgType, web

from cave_sim.shelly.rpc import Connection, ShellyRpcDevice

_LOGGER = logging.getLogger(__name__)


def _abort(request: web.Request) -> web.Response:
    """Close the connection under the client; what aiohttp then writes goes nowhere."""
    if request.transport is not None:
        request.transport.abort()
    return web.Response(status=503)


def create_app(device: ShellyRpcDevice) -> web.Application:
    """The aiohttp application serving ``device``."""

    async def shelly(request: web.Request) -> web.StreamResponse:
        if not device.reachable:
            return _abort(request)
        return web.json_response(device.device_info())

    async def rpc(request: web.Request) -> web.StreamResponse:
        if not device.reachable:
            return _abort(request)
        socket = web.WebSocketResponse(protocols=("json-rpc",))
        await socket.prepare(request)
        outbox: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()

        def close() -> None:
            outbox.put_nowait(None)
            if request.transport is not None:
                request.transport.abort()

        connection = Connection(send=outbox.put_nowait, close=close)
        try:
            device.connect(connection)
        except ConnectionRefusedError:
            return _abort(request)

        async def write() -> None:
            while (frame := await outbox.get()) is not None:
                with contextlib.suppress(ConnectionResetError, RuntimeError):
                    await socket.send_str(json.dumps(frame))

        writer = asyncio.create_task(write())
        try:
            async for message in socket:
                if message.type is not WSMsgType.TEXT:
                    continue
                try:
                    frame = json.loads(message.data)
                except ValueError:
                    _LOGGER.debug("Ignoring a frame that is not JSON: %r", message.data)
                    continue
                if isinstance(frame, dict):
                    device.handle_frame(connection, frame)
                if connection.closed:
                    break
        finally:
            device.disconnect(connection)
            outbox.put_nowait(None)
            await writer
        return socket

    async def close_connections(_app: web.Application) -> None:
        """At shutdown, drop the clients' WebSockets: aiohttp would wait a minute for each."""
        for connection in list(device.connections):
            device.disconnect(connection)
            connection.close()

    app = web.Application()
    app.router.add_get("/shelly", shelly)
    app.router.add_get("/rpc", rpc)
    app.on_shutdown.append(close_connections)
    return app
