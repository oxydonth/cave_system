"""A made-up DWD pollen file, and a local server that answers with it or with something hostile.
Nothing here asks the DWD; every value is invented.
"""

from __future__ import annotations

import json
import socket
import threading
import time
from collections.abc import Callable, Mapping
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from custom_components.cave_dwd.pollen import DWD_NAMES, REGIONS, WHOLE

PARENT = {11: 10, 12: 10}


def parent(region: int) -> int:
    return PARENT.get(region, region // 10 * 10)


def days(today: str = "0", tomorrow: str = "0", after: str = "0") -> dict[str, str]:
    return {"today": today, "tomorrow": tomorrow, "dayafter_to": after}


def document(
    day: str,
    values: Mapping[int, Mapping[str, Any]] | None = None,
    *,
    regions: tuple[int, ...] = REGIONS,
    **extra: Any,
) -> dict[str, Any]:
    """The file dated ``day``. ``values`` per region and our kind name: ``days(...)`` or any other
    object; every other kind of every region is at 0."""
    content = []
    for region in regions:
        chosen = (values or {}).get(region, {})
        pollen = {name: chosen.get(kind, days()) for kind, name in DWD_NAMES.items()}
        whole = region in WHOLE
        content.append(
            {
                "region_id": region if whole else parent(region),
                "partregion_id": -1 if whole else region,
                "region_name": "Planted region name",
                "partregion_name": "",
                "Pollen": {name: value for name, value in pollen.items() if value is not None},
            }
        )
    return {
        "name": "Planted name text",
        "sender": "Planted sender text",
        "legend": {"id1": "0", "id1_desc": "Planted legend text"},
        "next_update": "2030-03-04 11:00 Uhr",
        "last_update": f"{day} 11:00 Uhr",
        "content": content,
        **extra,
    }


def body(day: str, values: Mapping[int, Mapping[str, Any]] | None = None, **more: Any) -> bytes:
    return json.dumps(document(day, values, **more)).encode()


type Answer = Callable[[BaseHTTPRequestHandler], None]


def answer(
    content: bytes = b"", status: int = 200, headers: Mapping[str, str] | None = None
) -> Answer:
    def send(handler: BaseHTTPRequestHandler) -> None:
        handler.send_response(status)
        for name, value in (headers or {}).items():
            handler.send_header(name, value)
        handler.send_header("Content-Length", str(len(content)))
        handler.end_headers()
        handler.wfile.write(content)

    return send


def endless(handler: BaseHTTPRequestHandler) -> None:
    handler.send_response(200)
    handler.end_headers()
    stop = handler.server.stopping  # type: ignore[attr-defined]
    while not stop.is_set():
        handler.wfile.write(b" " * 65536)


def silent(handler: BaseHTTPRequestHandler) -> None:
    """Headers, then nothing: until the client goes or the server stops."""
    handler.send_response(200)
    handler.send_header("Content-Length", "100")
    handler.end_headers()
    connection = handler.connection
    connection.settimeout(0.05)
    stop = handler.server.stopping  # type: ignore[attr-defined]
    while not stop.is_set():
        try:
            if not connection.recv(1, socket.MSG_PEEK):
                break
        except TimeoutError:
            continue
        time.sleep(0.01)
    handler.server.closed.set()  # type: ignore[attr-defined]


class Server:
    """The DWD's server, on this computer."""

    def __init__(self) -> None:
        self.answer: Answer = answer(status=404)
        #: Each request's path and headers.
        self.requests: list[tuple[str, dict[str, str]]] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                outer.requests.append((self.path, dict(self.headers.items())))
                try:
                    outer.answer(self)
                except OSError:
                    outer.http.closed.set()  # type: ignore[attr-defined]

            def log_message(self, format: str, *args: Any) -> None:
                """Nothing."""

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.http.daemon_threads = False
        self.http.stopping = threading.Event()  # type: ignore[attr-defined]
        self.http.closed = threading.Event()  # type: ignore[attr-defined]
        self._thread = threading.Thread(target=self.http.serve_forever, args=(0.02,))
        self._thread.start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.http.server_address[1]}/s31fg.json"

    @property
    def closed(self) -> threading.Event:
        """Set when a request's connection was ended by the client."""
        closed: threading.Event = self.http.closed  # type: ignore[attr-defined]
        return closed

    def stop(self) -> None:
        self.http.stopping.set()  # type: ignore[attr-defined]
        self.http.shutdown()
        self._thread.join()
        self.http.server_close()
