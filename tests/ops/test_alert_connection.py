"""How a message gets to a receiver (``alert.post``): one address of each family, each with its
own short time, TLS verified, and nothing sent twice.

A "dead" address is played by a socket whose ``connect`` waits out its time and times out, so
that no test depends on an address that the network drops. TLS is real, against receivers on the
loopback with a certificate made by ``openssl``.
"""

from __future__ import annotations

import http.server
import shutil
import socket
import ssl
import subprocess
import threading
import time

import pytest

from cave_ops import alert, silence

DEAD6 = "2001:db8::1"
DEAD4 = "192.0.2.1"
NAME = "ntfy.example.test"
HEADERS = {"X-Sequence-ID": "abc", "Title": "t"}


def six(host: str, port: int):
    return (socket.AF_INET6, socket.SOCK_STREAM, 6, "", (host, port, 0, 0))


def four(host: str, port: int):
    return (socket.AF_INET, socket.SOCK_STREAM, 6, "", (host, port))


@pytest.fixture(autouse=True)
def loopback(request) -> None:
    """Sockets on both loopbacks. Home Assistant's test plugin, loaded with the whole suite on
    Python 3.14, blocks sockets through pytest-socket; on 3.11 neither is installed."""
    if request.config.pluginmanager.hasplugin("socket"):
        import pytest_socket

        request.getfixturevalue("socket_enabled")
        pytest_socket.socket_allow_hosts(["127.0.0.1", "::1"], allow_unix_socket=True)


@pytest.fixture
def waits(monkeypatch) -> list[float]:
    """The time each try at a dead address was given."""
    given: list[float] = []
    real = socket.socket
    never = threading.Event()

    class Swallowing(real):
        def connect(self, address):
            if address[0] in (DEAD6, DEAD4):
                given.append(self.gettimeout())
                never.wait(self.gettimeout())
                raise TimeoutError("timed out")
            super().connect(address)

    monkeypatch.setattr(socket, "socket", Swallowing)
    monkeypatch.setattr(alert, "CONNECT", 0.2)
    return given


def resolve(monkeypatch, *entries) -> None:
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs: list(entries))


def post(url: str, **more):
    return alert.post(url, HEADERS, b"body", variable="CAVE_SILENCE_URL", **more)


def test_an_address_gets_three_seconds_within_the_ten():
    assert (alert.CONNECT, alert.TIMEOUT) == (3.0, 10.0)


def test_a_first_address_that_never_answers_leaves_the_other_family_its_time(
    alert_endpoint, monkeypatch, waits
):
    port = alert_endpoint.server.server_address[1]
    resolve(monkeypatch, six(DEAD6, port), four("127.0.0.1", port))

    started = time.monotonic()
    posted = post(f"http://{NAME}:{port}/topic?auth=x")

    assert (posted.status, posted.error, posted.sent, posted.private) == (200, None, True, True)
    assert waits == [0.2]
    assert time.monotonic() - started < 2
    (got,) = alert_endpoint.received
    assert got.path == "/topic?auth=x"
    assert got.headers["Host"] == f"{NAME}:{port}"
    assert got.headers["X-Sequence-ID"] == "abc"


def test_a_dead_family_listed_second_costs_nothing(alert_endpoint, monkeypatch, waits):
    """IPv4 listed first, IPv6 dead: delivered at once."""
    port = alert_endpoint.server.server_address[1]
    resolve(monkeypatch, four("127.0.0.1", port), six(DEAD6, port))

    assert post(f"http://{NAME}:{port}/topic").status == 200
    assert waits == []


def test_the_first_of_each_family_is_tried_first_then_every_other(monkeypatch, waits):
    tried = []
    swallowing = socket.socket

    class Noting(swallowing):
        def connect(self, address):
            tried.append(address[0])
            if address[0] == "127.0.0.1" or address[0] == "::1":
                raise ConnectionRefusedError(111, "Connection refused")
            super().connect(address)

    monkeypatch.setattr(socket, "socket", Noting)
    resolve(monkeypatch, four(DEAD4, 1), four("127.0.0.1", 1), six(DEAD6, 1), six("::1", 1))

    posted = post(f"http://{NAME}:1/topic")

    assert (posted.status, posted.sent) == (None, False)
    assert tried == [DEAD4, DEAD6, "127.0.0.1", "::1"], "the families in the resolver's order"
    assert waits == [0.2, 0.2]


@pytest.mark.parametrize("family", [four, six])
def test_the_only_address_gets_all_the_time(monkeypatch, waits, family):
    monkeypatch.setattr(alert, "TIMEOUT", 0.6)
    resolve(monkeypatch, family(DEAD4 if family is four else DEAD6, 1))

    posted = post(f"http://{NAME}:1/topic")
    for thread in threading.enumerate():
        if thread.name == "cave-alert":
            thread.join(10)

    assert posted.status is None
    (given,) = waits
    assert 0.5 < given <= 0.6, "not only CONNECT"


def closed_port(family: int = socket.AF_INET) -> int:
    with socket.socket(family) as probe:
        probe.bind(("::1" if family == socket.AF_INET6 else "127.0.0.1", 0))
        return probe.getsockname()[1]


def test_a_refused_first_ipv4_address_goes_on_to_the_second(alert_endpoint, monkeypatch):
    port = alert_endpoint.server.server_address[1]
    resolve(monkeypatch, four("127.0.0.1", closed_port()), four("127.0.0.1", port))

    assert post(f"http://{NAME}:{port}/topic").status == 200


def test_two_refused_firsts_go_on_to_a_second_address(alert_endpoint, monkeypatch):
    port = alert_endpoint.server.server_address[1]
    resolve(
        monkeypatch,
        six("::1", closed_port()),
        four("127.0.0.1", closed_port()),
        four("127.0.0.1", port),
    )

    assert post(f"http://{NAME}:{port}/topic").status == 200


def test_many_dead_addresses_end_with_the_send_s_time(monkeypatch, waits):
    monkeypatch.setattr(alert, "TIMEOUT", 0.7)
    resolve(monkeypatch, six(DEAD6, 1), *[four(DEAD4, port) for port in range(1, 9)])

    started = time.monotonic()
    posted = post(f"http://{NAME}:1/topic")
    for thread in threading.enumerate():
        if thread.name == "cave-alert":
            thread.join(10)

    assert posted.sent is False
    assert time.monotonic() - started < 1.5, "the thread too stops trying"
    assert sum(waits) <= 0.75


def test_one_family_that_answers_is_enough(alert_endpoint, monkeypatch, waits):
    port = alert_endpoint.server.server_address[1]
    resolve(monkeypatch, four("127.0.0.1", port))

    assert post(f"http://{NAME}:{port}/topic").status == 200
    assert waits == []


def test_a_refused_first_family_goes_on_to_the_second(alert_endpoint, monkeypatch):
    port = alert_endpoint.server.server_address[1]
    resolve(monkeypatch, six("::1", 1), four("127.0.0.1", port))

    assert post(f"http://{NAME}:{port}/topic").status == 200


def test_a_name_that_takes_too_long_sends_nothing_later(alert_endpoint, monkeypatch):
    port = alert_endpoint.server.server_address[1]
    release = threading.Event()

    def slow(*args, **kwargs):
        release.wait(10)
        return [four("127.0.0.1", port)]

    monkeypatch.setattr(socket, "getaddrinfo", slow)
    monkeypatch.setattr(alert, "TIMEOUT", 0.3)

    posted = post(f"http://{NAME}:{port}/topic")
    release.set()
    for thread in threading.enumerate():
        if thread.name == "cave-alert":
            thread.join(10)

    assert (posted.error, posted.sent) == ("no answer within 0.3 s", False)
    assert alert_endpoint.received == []


def test_an_answer_that_never_comes_may_have_arrived(alert_endpoint, monkeypatch):
    monkeypatch.setattr(alert, "TIMEOUT", 0.3)
    alert_endpoint.mode = "hang"

    posted = post(alert_endpoint.url)

    assert (posted.sent, posted.status) == (True, None)
    assert posted.error == "no answer within 0.3 s"
    assert len(alert_endpoint.received) == 1, "never sent twice"
    alert_endpoint.release.set()
    for thread in threading.enumerate():
        if thread.name == "cave-alert":
            thread.join(10)


def test_a_redirect_is_returned_not_followed(alert_endpoint):
    alert_endpoint.mode = "redirect"

    assert post(alert_endpoint.url).status == 302
    assert [item.path for item in alert_endpoint.received] == ["/cave-alerts"]


def test_a_token_goes_as_basic_authentication(alert_endpoint):
    post(alert_endpoint.url.replace("//", "//:tk_x@"))

    assert alert_endpoint.received[0].headers["Authorization"].startswith("Basic ")


def test_a_proxy_in_the_environment_is_not_used(alert_endpoint, monkeypatch):
    for name in ("http_proxy", "HTTP_PROXY", "all_proxy"):
        monkeypatch.setenv(name, "http://127.0.0.1:1")

    assert post(alert_endpoint.url).status == 200


# ------------------------------------------------------------------------------------- TLS
@pytest.fixture(scope="module")
def certificate(tmp_path_factory):
    """A certificate of an authority nobody knows, for ``NAME``."""
    openssl = shutil.which("openssl")
    if openssl is None:
        pytest.skip("openssl is not installed")
    directory = tmp_path_factory.mktemp("certificate")
    key, cert = directory / "key.pem", directory / "cert.pem"
    subprocess.run(
        [openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(key), "-out",
         str(cert), "-days", "2", "-subj", f"/CN={NAME}", "-addext",
         f"subjectAltName=DNS:{NAME}"],
        check=True,
        capture_output=True,
    )  # fmt: skip
    return cert, key


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, format: str, *args: object) -> None:
        pass


class _Quiet(http.server.HTTPServer):
    def handle_error(self, request, client_address) -> None:
        pass  # a client that refused the certificate


@pytest.fixture
def tls_receiver(certificate):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(*certificate)
    server = _Quiet(("127.0.0.1", 0), _Handler)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server.server_address[1]
    server.shutdown()
    server.server_close()
    thread.join()


def test_a_certificate_nobody_vouches_for_is_refused(tls_receiver, monkeypatch):
    resolve(monkeypatch, four("127.0.0.1", tls_receiver))

    posted = post(f"https://{NAME}:{tls_receiver}/topic")

    assert (posted.status, posted.sent) == (None, False)
    assert "SSLCertVerificationError: self" in posted.error


def test_an_own_authority_is_trusted_as_before(tls_receiver, certificate, monkeypatch):
    monkeypatch.setenv("SSL_CERT_FILE", str(certificate[0]))
    resolve(monkeypatch, four("127.0.0.1", tls_receiver))

    assert post(f"https://{NAME}:{tls_receiver}/topic").status == 200


def test_the_lowest_version_of_tls_is_the_codes_own(tls_receiver, certificate, monkeypatch):
    """TLS 1.2, whatever Python's default is: here it starts at another one."""
    monkeypatch.setenv("SSL_CERT_FILE", str(certificate[0]))
    resolve(monkeypatch, four("127.0.0.1", tls_receiver))
    default = ssl.create_default_context()
    default.minimum_version = ssl.TLSVersion.TLSv1_3
    monkeypatch.setattr(ssl, "create_default_context", lambda: default)

    assert post(f"https://{NAME}:{tls_receiver}/topic").status == 200
    assert default.minimum_version == ssl.TLSVersion.TLSv1_2


def test_the_certificate_has_to_name_the_host(tls_receiver, certificate, monkeypatch):
    monkeypatch.setenv("SSL_CERT_FILE", str(certificate[0]))
    resolve(monkeypatch, four("127.0.0.1", tls_receiver))

    posted = post(f"https://other.example.test:{tls_receiver}/topic")

    assert posted.error == (
        "the receiver could not be reached (SSLCertVerificationError: the certificate is for "
        "another name)"
    )


def test_a_certificate_for_another_name_does_not_put_the_name_anywhere(
    ctx, journal, tls_receiver, certificate, monkeypatch
):
    """Python's own words for it quote the host: for neither variable are they used."""
    monkeypatch.setenv("SSL_CERT_FILE", str(certificate[0]))
    resolve(monkeypatch, four("127.0.0.1", tls_receiver))
    (ctx.paths.data / ".cave").mkdir(parents=True)
    url = f"https://secret.example.test:{tls_receiver}/topic"
    ctx.env["CAVE_ALERT_URL"] = ctx.env["CAVE_SILENCE_URL"] = url

    sent = alert.send(ctx, "title", "body")
    silence.run(ctx)
    silence.test(ctx)

    said = "\n".join(
        [
            str(sent.error),
            ctx.out.getvalue(),
            ctx.err.getvalue(),
            *journal,
            ctx.paths.silence_record.read_text(),
            str(silence.describe(ctx)),
        ]
    )
    assert said.count("the certificate is for another name") >= 4
    assert "secret.example" not in said


def test_a_one_address_receiver_slower_than_an_address_s_share_is_reached(
    slow_tls_receiver, certificate, monkeypatch
):
    """With nothing else to try, the handshake has the whole send's time."""
    monkeypatch.setattr(alert, "CONNECT", 0.2)
    monkeypatch.setenv("SSL_CERT_FILE", str(certificate[0]))
    resolve(monkeypatch, four("127.0.0.1", slow_tls_receiver))

    assert post(f"https://{NAME}:{slow_tls_receiver}/topic").status == 200


@pytest.fixture
def slow_tls_receiver(certificate):
    """Answers the TLS handshake only after 0.6 s."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(*certificate)

    class Slow(_Quiet):
        def get_request(self):
            connection, address = self.socket.accept()
            threading.Event().wait(0.6)
            return context.wrap_socket(connection, server_side=True), address

    server = Slow(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server.server_address[1]
    server.shutdown()
    server.server_close()
    thread.join()


def test_a_connection_that_breaks_after_the_request_may_have_arrived():
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    read = []

    def take_and_close() -> None:
        connection, _ = listener.accept()
        connection.settimeout(5)
        data = b""
        while not data.endswith(b"body"):
            data += connection.recv(4096)
        read.append(data)
        connection.close()

    thread = threading.Thread(target=take_and_close, daemon=True)
    thread.start()

    posted = post(f"http://127.0.0.1:{listener.getsockname()[1]}/topic")
    thread.join(10)
    listener.close()

    assert read
    assert (posted.status, posted.sent) == (None, True)


@pytest.mark.parametrize(
    ("url", "target"),
    [
        ("https://ntfy.example.test//topic", "//topic"),
        ("https://ntfy.example.test/topic?auth=a#b", "/topic?auth=a"),
        ("https://ntfy.example.test", "/"),
        ("https://ntfy.example.test?auth=a", "/?auth=a"),
    ],
)
def test_the_path_is_sent_as_it_is_written(url, target):
    assert alert._endpoint(url)[3] == target


@pytest.fixture
def silent_receiver():
    """Accepts connections on ``::1`` and never says a word: a TLS handshake with it hangs."""
    listener = socket.socket(socket.AF_INET6)
    try:
        listener.bind(("::1", 0))
    except OSError:
        listener.close()
        pytest.skip("no IPv6 loopback")
    listener.listen(8)
    yield listener.getsockname()[1]
    listener.close()


def test_a_tls_handshake_that_hangs_ends_with_the_address_s_time(
    silent_receiver, tls_receiver, certificate, monkeypatch
):
    """The first address takes the connection and hangs in TLS: the report gets out through the
    other family."""
    monkeypatch.setattr(alert, "CONNECT", 0.5)
    monkeypatch.setenv("SSL_CERT_FILE", str(certificate[0]))
    resolve(monkeypatch, six("::1", silent_receiver), four("127.0.0.1", tls_receiver))

    started = time.monotonic()
    posted = post(f"https://{NAME}:{tls_receiver}/topic")

    assert posted.status == 200
    assert 0.4 < time.monotonic() - started < 3
