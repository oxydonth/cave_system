"""Ring's servers, played on this machine (work package 115).

A real HTTPS server on 127.0.0.1 answers for the names the library ``ring-doorbell`` calls, with a
certificate of its own. So everything on Home Assistant's side of the wire is the real thing: its
HTTP session, the library's login, requests and signalling websocket. Only the names are led here
(``Names``) and the certificate is trusted (``conftest.py``).

What the servers answer is made up after what the library reads; a change at Ring itself is not
noticed here, only one in Home Assistant or its libraries. Account, ids, names and tokens are
invented.
"""

from __future__ import annotations

import asyncio
import base64
import datetime as dt
import json
import socket
import ssl
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from aiohttp import WSMsgType, abc, web
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from tests.ring.names import CAMERA_NAME

LOGIN: Final = "oauth.ring.com"
API: Final = "api.ring.com"
TICKETS: Final = "prd-api-us.prd.rings.solutions"
SIGNALLING: Final = "api.prod.signalling.ring.devices.a2z.com"
HOSTS: Final = (LOGIN, API, TICKETS, SIGNALLING)

USERNAME: Final = "camera.owner@example.invalid"
PASSWORD: Final = "invented-password"
SECOND_FACTOR: Final = "123456"
CAMERA_ID: Final = 987001
CAMERA_MAC: Final = "02005e100001"
LOCATION: Final = "00000000-0000-4000-8000-000000000001"
RECORDING_URL: Final = "https://recordings.example.invalid/last.mp4"

#: What the library sends at each login.
APP: Final = "Basic " + base64.b64encode(b"ring_official_android:").decode()
SESSION: Final = "invented-session-0123456789"

SETTINGS: Final = f"/devices/v1/devices/{CAMERA_ID}/settings"
TICKET: Final = "/api/v1/clap/ticket/request/signalsocket"
DEVICES: Final = "/clients_api/ring_devices"
SUBSCRIPTION: Final = "/clients_api/device"

type Answer = Callable[[web.Request], Awaitable[web.StreamResponse]]


@dataclass(frozen=True)
class Certificate:
    """A certificate for ``HOSTS`` that vouches for itself, and who trusts it."""

    path: Path

    def server(self) -> ssl.SSLContext:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(self.path)
        return context

    def client(self) -> ssl.SSLContext:
        """Trusts this certificate and no other: no real server gets past it."""
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.load_verify_locations(self.path)
        return context


def certificate(directory: Path) -> Certificate:
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Invented cloud")])
    now = dt.datetime.now(dt.UTC)
    made = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(days=1))
        .not_valid_after(now + dt.timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(host) for host in HOSTS]), False)
        .sign(key, hashes.SHA256())
    )
    path = directory / "cloud.pem"
    path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        + made.public_bytes(serialization.Encoding.PEM)
    )
    return Certificate(path)


class Names(abc.AbstractResolver):
    """The names of ``HOSTS`` lie on this machine. Any other is refused and kept, so that the test
    fails even where the library swallows the error."""

    def __init__(self, port: int) -> None:
        self._port = port
        self.reachable = True
        self.strangers: list[str] = []

    async def resolve(
        self, host: str, port: int = 0, family: socket.AddressFamily = socket.AF_INET
    ) -> list[abc.ResolveResult]:
        if host not in HOSTS:
            self.strangers.append(host)
            raise OSError(f"{host} is not part of the played cloud")
        if not self.reachable:
            raise OSError("no internet")
        return [
            abc.ResolveResult(
                hostname=host,
                host="127.0.0.1",
                port=self._port,
                family=socket.AF_INET,
                proto=0,
                flags=0,
            )
        ]

    async def close(self) -> None:
        """Nothing is open."""

    async def real_close(self) -> None:
        """Home Assistant's name for it."""


@dataclass(frozen=True)
class Call:
    """One request that reached the cloud."""

    method: str
    host: str
    path: str
    body: Any
    token: str | None
    #: The id under which the account lists this Home Assistant.
    hardware: str | None

    def __str__(self) -> str:
        return f"{self.method} {self.host}{self.path}"


@dataclass
class Session:
    """One websocket of the live picture's signalling."""

    socket: web.WebSocketResponse
    ticket: str
    received: list[dict[str, Any]] = field(default_factory=list)
    closed: bool = False

    def methods(self) -> list[str]:
        return [message["method"] for message in self.received]

    async def say(self, method: str, **body: Any) -> None:
        await self.socket.send_json({"method": method, "body": body})


class Cloud:
    """What Ring knows of the account, and every request it got."""

    def __init__(self) -> None:
        self.calls: list[Call] = []
        #: Requests no part of this cloud knows: the test fails (``conftest.py``).
        self.unknown: list[str] = []
        #: Answers instead of the usual one, by path, used up one by one.
        self.instead: dict[str, list[Answer]] = {}
        self.detection = True
        #: Without it the answer about the camera lacks the setting of the motion detection.
        self.tells_detection = True
        self.subscription = False
        self.history: list[dict[str, Any]] = []
        self.refuses_login = False
        self._issued = 0
        self.valid_tokens: set[str] = set()
        self.sessions: list[Session] = []
        #: What the signalling answers to an offer; by default an answer and one candidate.
        self.on_offer: Callable[[Session, dict[str, Any]], Awaitable[None]] = self.accept
        self._runner: web.AppRunner | None = None
        self.names: Names
        #: What ``rig.settle`` waits for: requests under way on Home Assistant's side
        #: (``conftest.py`` counts them), those this cloud leaves without an answer, and how many
        #: ever arrived or were answered here.
        self.asking = 0
        self.unanswered = 0
        self.progress = 0
        self.hanging = asyncio.Event()

    # ---- Running ---------------------------------------------------------------------------------

    async def start(self, certificate: Certificate) -> None:
        app = web.Application()
        app.router.add_route("*", "/{path:.*}", self._answer)
        # A request the other side gave up is over here too.
        self._runner = web.AppRunner(
            app, access_log=None, shutdown_timeout=0.1, handler_cancellation=True
        )
        await self._runner.setup()
        site = web.TCPSite(self._runner, "127.0.0.1", 0, ssl_context=certificate.server())
        await site.start()
        self.names = Names(self._runner.addresses[0][1])

    async def stop(self) -> None:
        self.hanging.set()
        for session in self.sessions:
            await session.socket.close()
        if self._runner is not None:
            await self._runner.cleanup()

    # ---- What a test sets and reads --------------------------------------------------------------

    def new_token(self) -> dict[str, Any]:
        """A login that is valid, as Ring hands it out."""
        self._issued += 1
        access = f"invented-access-{self._issued}"
        self.valid_tokens.add(access)
        return {
            "access_token": access,
            "refresh_token": f"invented-refresh-{self._issued}",
            "expires_in": 14400,
            "scope": "client",
            "token_type": "Bearer",
        }

    def detection_requests(self) -> list[bool]:
        """Each request to switch the motion detection, with what it asked for. Any other shape of
        the request is a ``KeyError``."""
        return [
            call.body["motion_settings"]["motion_detection_enabled"]
            for call in self.calls
            if (call.method, call.host, call.path) == ("PATCH", API, SETTINGS)
        ]

    def asked(self, path: str) -> list[Call]:
        return [call for call in self.calls if call.path == path]

    def next(self, path: str, *answers: Answer) -> None:
        """The next requests of ``path`` get these answers, one each."""
        self.instead.setdefault(path, []).extend(answers)

    @staticmethod
    def status(code: int) -> Answer:
        async def answer(_request: web.Request) -> web.StreamResponse:
            return web.json_response({"error": "invented"}, status=code)

        return answer

    def silence(self) -> Answer:
        """No answer, until the cloud stops."""

        async def answer(_request: web.Request) -> web.StreamResponse:
            self.unanswered += 1
            try:
                await self.hanging.wait()
            finally:
                self.unanswered -= 1
            return web.Response(status=503)

        return answer

    def camera(self) -> dict[str, Any]:
        """The camera as the list of devices has it."""
        settings: dict[str, Any] = {"doorbell_volume": 5, "enable_vod": True}
        if self.tells_detection:
            settings["motion_detection_enabled"] = self.detection
        return {
            "id": CAMERA_ID,
            "description": CAMERA_NAME,
            "device_id": CAMERA_MAC,
            "kind": "stickup_cam_mini_v2",
            "location_id": LOCATION,
            "firmware_version": "Up to Date",
            "time_zone": "Europe/Berlin",
            "battery_life": None,
            "subscribed": True,
            "subscribed_motions": True,
            "alerts": {"connection": "online"},
            "settings": settings,
            "siren_status": {"seconds_remaining": 0},
            "features": {
                "motions_enabled": True,
                "show_recordings": self.subscription,
            },
        }

    # ---- The answers -----------------------------------------------------------------------------

    async def _answer(self, request: web.Request) -> web.StreamResponse:
        self.progress += 1
        try:
            return await self._answered(request)
        finally:
            self.progress += 1

    @property
    def busy(self) -> bool:
        return self.asking > self.unanswered

    async def _answered(self, request: web.Request) -> web.StreamResponse:
        host = request.url.host or ""
        raw = await request.read()
        body: Any = None
        if raw:
            is_json = request.content_type == "application/json"
            body = json.loads(raw) if is_json else dict(await request.post())
        token = request.headers.get("Authorization", "").removeprefix("Bearer ") or None
        self.calls.append(
            Call(
                request.method, host, request.path, body, token, request.headers.get("hardware_id")
            )
        )

        if instead := self.instead.get(request.path):
            return await instead.pop(0)(request)
        if host == LOGIN and request.path == "/oauth/token":
            return self._login(request, body)
        if host == SIGNALLING and request.path == "/ws":
            return await self._signalling(request)
        if token not in self.valid_tokens:
            return web.json_response({"error": "invalid token"}, status=401)
        if "hardware_id" not in request.headers:
            return self._malformed(request)
        match request.method, host, request.path:
            case "POST", str(h), "/clients_api/session" if h == API:
                return web.json_response({"profile": {"id": 42}}, status=201)
            case "PATCH", str(h), str(p) if (h, p) == (API, SUBSCRIPTION):
                return web.Response(status=204)
            case "GET", str(h), str(p) if (h, p) == (API, DEVICES):
                return web.json_response({"stickup_cams": [self.camera()], "doorbots": []})
            case "GET", str(h), "/clients_api/dings/active" if h == API:
                return web.json_response([])
            case "GET", str(h), str(p) if (h, p) == (
                API,
                f"/groups/v1/locations/{LOCATION}/groups",
            ):
                return web.json_response({"device_groups": []})
            case "GET", str(h), str(p) if (h, p) == (
                API,
                f"/clients_api/doorbots/{CAMERA_ID}/history",
            ):
                return web.json_response(self.history)
            case "GET", str(h), str(p) if (h, p) == (
                API,
                f"/clients_api/doorbots/{CAMERA_ID}/health",
            ):
                return web.json_response(
                    {
                        "device_health": {
                            "wifi_name": "invented",
                            "latest_signal_strength": -50,
                            "latest_signal_category": "good",
                        }
                    }
                )
            case "GET", str(h), str(p) if (
                h == API and p.startswith("/clients_api/dings/") and p.endswith("/share/play")
            ):
                return web.json_response({"url": RECORDING_URL})
            case "PATCH", str(h), str(p) if (h, p) == (API, SETTINGS):
                self.detection = body["motion_settings"]["motion_detection_enabled"]
                return web.Response(status=204)
            case "POST", str(h), str(p) if (h, p) == (TICKETS, TICKET):
                return web.json_response({"ticket": f"invented-ticket-{len(self.sessions) + 1}"})
        self.unknown.append(f"{request.method} {host}{request.path}")
        return web.Response(status=404)

    def _malformed(self, request: web.Request) -> web.Response:
        """A known request without something the library always sends with it."""
        self.unknown.append(f"{request.method} {request.url.host}{request.path}, incomplete")
        return web.json_response({"error": "invalid_request"}, status=400)

    def _login(self, request: web.Request, body: dict[str, str]) -> web.Response:
        if request.headers.get("Authorization") != APP:
            return self._malformed(request)
        if self.refuses_login:
            return web.json_response({"error": "invalid_grant"}, status=401)
        if body.get("grant_type") == "password":
            if "hardware_id" not in request.headers or (
                "2fa-code" in request.headers and request.headers.get("2fa-support") != "true"
            ):
                return self._malformed(request)
            if (body["username"], body["password"]) != (USERNAME, PASSWORD):
                return web.json_response({"error": "access_denied"}, status=401)
            if request.headers.get("2fa-code") != SECOND_FACTOR:
                return web.json_response({"phone": "+xx-xxxxx00"}, status=412)
            return web.json_response(self.new_token())
        if not body.get("refresh_token", "").startswith("invented-refresh-"):
            return web.json_response({"error": "invalid_grant"}, status=401)
        return web.json_response(self.new_token())

    async def _signalling(self, request: web.Request) -> web.WebSocketResponse:
        """The websocket of one live picture: the ticket is its only credential."""
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        session = Session(ws, request.query.get("token", ""))
        self.sessions.append(session)
        async for message in ws:
            if message.type is not WSMsgType.TEXT:
                break
            said = json.loads(message.data)
            session.received.append(said)
            if said["method"] == "live_view":
                await self.on_offer(session, said["body"])
        session.closed = True
        return ws

    @staticmethod
    async def accept(session: Session, _offer: dict[str, Any]) -> None:
        await session.say("session_created", session_id=SESSION)
        await session.say("sdp", sdp=ANSWER, type="answer")
        await session.say("ice", ice=CANDIDATE, mlineindex=1)


OFFER: Final = (
    "v=0\r\no=- 4611731400430051336 2 IN IP4 127.0.0.1\r\ns=-\r\nt=0 0\r\n"
    "m=audio 9 UDP/TLS/RTP/SAVPF 111\r\na=mid:0\r\na=recvonly\r\n"
    "m=video 9 UDP/TLS/RTP/SAVPF 96\r\na=mid:1\r\na=recvonly\r\n"
)
ANSWER: Final = (
    "v=0\r\no=- 1 1 IN IP4 127.0.0.1\r\ns=-\r\nt=0 0\r\n"
    "m=audio 9 UDP/TLS/RTP/SAVPF 111\r\na=mid:0\r\na=sendrecv\r\n"
    "m=video 9 UDP/TLS/RTP/SAVPF 96\r\na=mid:1\r\na=sendrecv\r\n"
)
CANDIDATE: Final = "candidate:1 1 udp 2113937151 192.0.2.7 50000 typ host"
