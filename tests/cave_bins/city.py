"""An invented city's form on the test machine, with a certificate authority of its own (work
package 81, step 2). Nothing here is taken from a real city: pages, names and address are made
up from the plan's description of the page."""

from __future__ import annotations

import contextlib
import datetime as dt
import ipaddress
import socket
import ssl
import threading
from collections.abc import Callable
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

# A name that names the invented town: a search for it finds a leaked address of the form.
HOST = "kalender.quellbrunn.example"
PATH = "/WasteManagementExample/WasteManagementServlet"
STREET = "Zaunkoenigstieg"
HOUSE = "47qz9"


@dataclass(frozen=True)
class Authority:
    """A certificate authority and a server certificate of its own."""

    pem: bytes
    server: Path

    def trusted(self) -> ssl.SSLContext:
        context = ssl.create_default_context()
        context.load_verify_locations(cadata=self.pem.decode())
        return context


def authority(directory: Path) -> Authority:
    now = dt.datetime.now(dt.UTC)

    def name(text: str) -> x509.Name:
        return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, text)])

    def certificate(subject, issuer, public, signer, *extensions):
        builder = (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(issuer)
            .public_key(public)
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - dt.timedelta(days=4000))
            .not_valid_after(now + dt.timedelta(days=4000))
        )
        for value, critical in extensions:
            builder = builder.add_extension(value, critical)
        return builder.sign(signer, hashes.SHA256())

    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca = certificate(
        name("Invented CA"),
        name("Invented CA"),
        ca_key.public_key(),
        ca_key,
        (x509.BasicConstraints(ca=True, path_length=None), True),
        (
            x509.KeyUsage(True, False, False, False, False, True, True, False, False),
            True,
        ),
        (x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), False),
    )
    key = ec.generate_private_key(ec.SECP256R1())
    leaf = certificate(
        name(HOST),
        ca.subject,
        key.public_key(),
        ca_key,
        (
            x509.SubjectAlternativeName(
                [x509.DNSName(HOST), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
            ),
            False,
        ),
        (x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), False),
    )
    server = directory / "server.pem"
    server.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        + leaf.public_bytes(serialization.Encoding.PEM)
    )
    return Authority(ca.public_bytes(serialization.Encoding.PEM), server)


@dataclass(frozen=True)
class Request:
    method: str
    path: str
    query: str
    headers: dict[str, str]
    body: bytes

    def form(self, encoding: str = "utf-8") -> dict[str, str]:
        found = parse_qs(self.body.decode("ascii"), keep_blank_values=True, encoding=encoding)
        return {name: values[0] for name, values in found.items()}

    @property
    def step(self) -> str:
        if self.method == "GET":
            return "first"
        return {
            "CITYCHANGED": "streets",
            "forward": "address",
            "filedownload_ICAL": "calendar",
        }.get(self.form("latin-1").get("SubmitAction", ""), "?")


def escaped(markup: str) -> str:
    """``markup`` as the text of a script."""
    return markup.replace("\\", "\\\\").replace("'", "\\'").replace("</", "<\\/")


def page(markup: str, encoding: str = "utf-8") -> bytes:
    return (
        f'<!DOCTYPE html><html><head><meta charset="{encoding}">\n'
        "<script type='text/javascript'>\n"
        f"var text = '{escaped(markup)}';\n"
        "document.write(text);\n"
        "</script></head><body></body></html>\n"
    ).encode(encoding)


def hidden(**values: str) -> str:
    return "".join(
        f'<input type="hidden" name="{name}" value="{value}">' for name, value in values.items()
    )


class City:
    """The form: each step answers as the plan describes it, or as ``override`` says."""

    def __init__(self, calendar: bytes, *, encoding: str = "utf-8") -> None:
        self.calendar = calendar
        self.encoding = encoding
        self.streets = ["Zaunfeld", STREET, "Zeisigweg"]
        self.requests: list[Request] = []
        # step -> a function that writes the whole answer itself
        self.override: dict[str, Callable[[Handler, Request], None]] = {}
        self.port = 0

    @property
    def url(self) -> str:
        return f"https://{HOST}:{self.port}{PATH}"

    def steps(self) -> list[str]:
        return [request.step for request in self.requests]

    def first(self) -> str:
        return (
            '<form action="https://elsewhere.invalid/steal" method="post">'
            + hidden(
                ApplicationName="com.example.invented.Start",
                SessionId="session-one",
                PageName="Lageplan",
                SomethingElse="not to be sent back",
            )
            + '<select name="Ort"><option value="A">A</option><option value="Z">Z</option>'
            "</select></form>"
        )

    def street_list(self) -> str:
        options = "".join(f'<option value="{name}">{name}</option>' for name in self.streets)
        return (
            "<form>"
            + hidden(ApplicationName="com.example.invented.Start", SessionId="session-two")
            + f'<select name="Strasse"><option value="">Bitte</option>{options}</select>'
            + '<input type="checkbox" name="ContainerGewaehlt_1">'
            + '<select name="Zeitraum"><option selected value="Jahr 1">Jahr 1</option></select>'
            + "</form>"
        )

    def dates_page(self) -> str:
        return (
            "<form>"
            + hidden(
                ApplicationName="com.example.invented.AbfuhrTerminModel",
                SessionId="session-three",
                PageName="Terminliste",
            )
            + "</form>"
        )

    def answer(self, handler: Handler, request: Request) -> None:
        if (own := self.override.get(request.step)) is not None:
            own(handler, request)
            return
        headers = {}
        if request.step == "first":
            content = page(self.first(), self.encoding)
            headers["Set-Cookie"] = "JSESSIONID=abc; Path=/; Secure; HttpOnly"
        elif request.step == "streets":
            content = page(self.street_list(), self.encoding)
        elif request.step == "address":
            content = page(self.dates_page(), self.encoding)
        else:
            content = self.calendar
            headers["Content-Type"] = "text/calendar; charset=utf-8"
        handler.reply(200, content, headers)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server: Server

    def reply(self, status: int, content: bytes = b"", headers: dict[str, str] | None = None):
        self.send_response(status)
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def _take(self) -> None:
        parts = urlsplit(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        request = Request(
            self.command,
            parts.path,
            parts.query,
            dict(self.headers),
            self.rfile.read(length),
        )
        self.server.city.requests.append(request)
        try:
            self.server.city.answer(self, request)
        except OSError:
            self.close_connection = True

    do_GET = do_POST = _take

    def log_message(self, *args: object) -> None:
        pass


class Server(ThreadingHTTPServer):
    daemon_threads = True
    block_on_close = False

    def __init__(self, city: City, certificate: Path) -> None:
        super().__init__(("127.0.0.1", 0), Handler)
        self.city = city
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(certificate)
        self.socket = context.wrap_socket(self.socket, server_side=True)
        city.port = self.server_address[1]
        self.closing = threading.Event()
        self.open: list[socket.socket] = []
        self.threads: list[threading.Thread] = []

    def wait(self, seconds: float) -> None:
        """Pause an answer; the end of the test ends it."""
        if self.closing.wait(seconds):
            raise OSError("the test is over")

    def process_request_thread(self, request, client_address) -> None:
        self.open.append(request)
        self.threads.append(threading.current_thread())
        super().process_request_thread(request, client_address)

    def close_all(self) -> None:
        self.closing.set()
        for connection in self.open:
            with contextlib.suppress(OSError):
                socket.socket.shutdown(connection, socket.SHUT_RDWR)
        for thread in self.threads:
            thread.join(5)

    def handle_error(self, request: object, client_address: object) -> None:
        pass  # a client that gave up


def serve(city: City, certificate: Path) -> Callable[[], None]:
    """Serve ``city`` in a thread; returns what stops it."""
    server = Server(city, certificate)
    thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
    thread.start()

    def stop() -> None:
        server.shutdown()
        server.close_all()
        server.server_close()
        thread.join(5)

    return stop


_REAL = socket.getaddrinfo


def resolve(host, port, *args, **kwargs):
    """``HOST`` is the test machine."""
    return _REAL("127.0.0.1" if host == HOST else host, port, *args, **kwargs)
