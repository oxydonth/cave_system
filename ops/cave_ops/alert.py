"""Alerts that do not depend on Home Assistant (concept section 4.5).

When ``CAVE_ALERT_URL`` in ``.env`` names a URL, ``send`` posts a short text to it with an HTTP
POST: a plain UTF-8 body and the title in a ``Title`` header, which is ntfy's format and what most
webhook receivers accept. When it is unset or empty, nothing leaves the server.

What goes out is fixed, never a command's own message: the server's name, the command, what
happened in fixed words, and the stack's state in fixed words (``Health.state``). No room, no
device and no reading (concept section 10).

The URL may carry a token, in its query or as ``user:password@`` (sent as HTTP basic
authentication). It is never printed or logged, and it is sent nowhere but to itself: no proxy
from the environment, and no redirect is followed.

A send takes at most ``TIMEOUT`` seconds in all, whatever the receiver or the name lookup does
(it runs in a thread that is abandoned after that), never raises, and never changes a command's
exit status. Of a name with several addresses the first of each family (IPv6, IPv4) is tried, in
the order the system lists them, and then the others, each for at most ``CONNECT`` seconds until
the connection stands and the last one for what is left of ``TIMEOUT``, so that a dead path of one
family does not use up the whole time (``post``, which the silence alarm uses too).

``cave watch`` remembers in ``CAVE_DATA/.cave/watch.json`` (``Memory``) what it has alerted. A
command's warning that was delivered while the stack was not healthy counts as that incident's
alert, so the watch does not alert it again and sends the all-clear once the stack is healthy.
"""

from __future__ import annotations

import base64
import http.client
import ipaddress
import json
import os
import socket
import ssl
import sys
import threading
import time
from dataclasses import asdict, dataclass, field
from threading import Lock
from typing import TYPE_CHECKING
from urllib.parse import unquote, urlsplit

from . import retention
from .health import Health, check_health
from .paths import Paths
from .records import ahead_of_clock, give_to_directory_owner, write_atomic
from .texts import msg

if TYPE_CHECKING:
    from .context import Context

VARIABLE = "CAVE_ALERT_URL"
TIMEOUT = 10.0
"""Seconds one send may take in all."""
CONNECT = 3.0
"""Seconds an address gets until its connection stands, TLS included, while another one is
still to be tried; the last one gets what is left of ``TIMEOUT``."""


@dataclass(frozen=True)
class Sent:
    """Whether the receiver took the alert; ``error`` says why not (``None``: not configured)."""

    delivered: bool
    error: str | None = None


def configured(ctx: Context) -> bool:
    return bool(ctx.env.get(VARIABLE, "").strip())


def server_name() -> str:
    return socket.gethostname() or "the server"


def compose(command: str, headline: str, happened: str, stack: str) -> tuple[str, str]:
    """The title and body of an alert. Only these fixed parts go out."""
    host = server_name()
    title = f"{host}: {headline}"
    body = (
        f"{happened}\n\n"
        f"Server: {host}\n"
        f"Command: {command}\n"
        f"Stack: {stack}\n\n"
        "On the server, `./cave status` shows more; docs/operations.md says what to do.\n"
    )
    return title, body


@dataclass(frozen=True)
class Posted:
    """What became of one POST (``post``)."""

    status: int | None = None
    body: bytes = b""
    error: str | None = None
    """Why there is no answer, in words that cannot contain the URL."""
    sent: bool = False
    """The request was handed to a standing connection: it may have arrived."""
    private: bool = False
    """The address that was reached is a private one (``ipaddress``)."""
    unstarted: str = ""
    """Why no thread could be started to send it."""


class _Progress:
    """What the thread that sends and the one that waits for it tell each other."""

    def __init__(self) -> None:
        self.lock = Lock()
        self.sent = False
        self.abandoned = False


def _connect(host: str, port: int, tls: bool) -> socket.socket:
    """A standing connection to an address of ``host``: the first one of each family (IPv6, IPv4)
    in the system's order, then the others. Each gets ``CONNECT`` seconds, the last one what is
    left of ``TIMEOUT``. ``socket.create_connection`` would give every address the whole time in
    turn, so that one dead path used it up before the others were tried."""
    end = time.monotonic() + TIMEOUT
    found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    families = dict.fromkeys(
        entry[0] for entry in found if entry[0] in (socket.AF_INET6, socket.AF_INET)
    )
    firsts = [next(entry for entry in found if entry[0] == family) for family in families]
    chosen = firsts + [entry for entry in found if entry not in firsts]
    context = ssl.create_default_context() if tls else None
    if context is not None:
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.set_alpn_protocols(["http/1.1"])
    last = OSError("the name has no address")
    for index, (family, kind, protocol, _, address) in enumerate(chosen):
        left = end - time.monotonic()
        if left <= 0:  # nobody waits any longer
            break
        allowed = left if index == len(chosen) - 1 else min(CONNECT, left)
        until = time.monotonic() + allowed
        connection: socket.socket | None = None
        try:
            connection = socket.socket(family, kind, protocol)
            connection.settimeout(allowed)
            connection.connect(address)
            if context is not None:
                connection.settimeout(max(until - time.monotonic(), 0.001))
                connection = context.wrap_socket(connection, server_hostname=host)
            connection.settimeout(TIMEOUT)
            return connection
        except OSError as error:
            if connection is not None:
                connection.close()
            last = error
    raise last


def _private(address: str) -> bool:
    try:
        return ipaddress.ip_address(address).is_private
    except ValueError:
        return False


def _endpoint(url: str) -> tuple[str, str, int, str, dict[str, str]]:
    """Scheme, host, port, path with query, and the basic authentication's header of ``url``.
    ``ValueError`` when it is no http or https URL."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("not an http or https URL")
    port = parts.port
    if port is None:
        port = 443 if parts.scheme == "https" else 80
    # Not ``urlunsplit``, which turns a path that begins with ``//`` into one with ``////``.
    target = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    headers = {}
    if parts.username is not None or parts.password is not None:
        credentials = f"{unquote(parts.username or '')}:{unquote(parts.password or '')}"
        headers["Authorization"] = "Basic " + base64.b64encode(credentials.encode()).decode()
    return parts.scheme, parts.hostname, port, target, headers


def _exchange(
    url: str, headers: dict[str, str], body: bytes, progress: _Progress, read: int
) -> Posted:
    scheme, host, port, target, authorization = _endpoint(url)
    tls = scheme == "https"
    sock = _connect(host, port, tls)
    try:
        private = _private(sock.getpeername()[0])
        factory = http.client.HTTPSConnection if tls else http.client.HTTPConnection
        connection = factory(host, port, timeout=TIMEOUT)
        connection.sock = sock
        with progress.lock:
            if progress.abandoned:  # nobody waits any more: it must not arrive unrecorded
                return Posted(error=_late())
            progress.sent = True
        every = {
            "User-Agent": f"Python-urllib/{sys.version_info[0]}.{sys.version_info[1]}",
            "Connection": "close",
            **authorization,
            **headers,
        }
        connection.request("POST", target, body=body, headers=every)
        response = connection.getresponse()
        return Posted(response.status, response.read(read), sent=True, private=private)
    finally:
        sock.close()


def _late() -> str:
    return f"no answer within {TIMEOUT:g} s"


def post(
    url: str, headers: dict[str, str], body: bytes, *, variable: str, read: int = 65536
) -> Posted:
    """One POST to ``url``, the value of the variable ``variable``: through no proxy, after no
    redirect (an answer that redirects is returned as it is), at most ``TIMEOUT`` seconds in all
    whatever the receiver or the name lookup does. Never raises; no error quotes the URL."""
    progress = _Progress()
    outcome: list[Posted] = []

    def work() -> None:
        try:
            outcome.append(_exchange(url, headers, body, progress, read))
        except BaseException as error:  # the contract: whatever happens, never raise
            outcome.append(Posted(error=_why(error, variable), sent=progress.sent))

    try:
        worker = threading.Thread(target=work, name="cave-alert", daemon=True)
        worker.start()
    except RuntimeError as no_thread:
        return Posted(error=f"no thread could be started ({no_thread})", unstarted=str(no_thread))
    worker.join(TIMEOUT)
    with progress.lock:
        progress.abandoned = True
    if outcome:
        return outcome[0]
    return Posted(error=_late(), sent=progress.sent)


def _why(error: BaseException, variable: str) -> str:
    """What went wrong, in words that cannot contain the URL."""
    if isinstance(error, TimeoutError):
        return _late()
    if isinstance(error, ssl.SSLCertVerificationError):
        # Python's own words quote the host where the certificate is for another one (the codes
        # of a host name and of an IP address that do not match).
        reason = (
            "the certificate is for another name"
            if error.verify_code in (62, 64)
            else error.verify_message
        )
        return f"the receiver could not be reached (SSLCertVerificationError: {reason})"
    if isinstance(error, ValueError | http.client.InvalidURL):
        return f"{variable} is not a usable http or https URL"
    if isinstance(error, OSError):
        detail = f": {error.strerror}" if error.strerror else ""
        return f"the receiver could not be reached ({type(error).__name__}{detail})"
    if isinstance(error, http.client.HTTPException):
        return f"the receiver's answer was not HTTP ({type(error).__name__})"
    return f"unexpected {type(error).__name__}"


def send(ctx: Context, title: str, body: str) -> Sent:
    """Post an alert to ``CAVE_ALERT_URL``; nothing when it is unset. Never raises, and takes at
    most ``TIMEOUT`` seconds. The journal gets a line saying whether it went out."""
    url = ctx.env.get(VARIABLE, "").strip()
    if not url:
        return Sent(False)
    headers = {
        # Header values are sent as Latin-1: keep the title plain ASCII.
        "Title": title.encode("ascii", "replace").decode("ascii"),
        "Content-Type": "text/plain; charset=utf-8",
    }
    posted = post(url, headers, body.encode(), variable=VARIABLE, read=4096)
    if posted.unstarted:  # no thread to be had: the send fails, nothing raises
        ctx.journal(
            f"cave alert NOT sent (no thread could be started: {posted.unstarted}): {title}"
        )
        return Sent(False, posted.error)
    error = posted.error
    if error is None and not (posted.status is not None and 200 <= posted.status < 300):
        error = f"the receiver answered {posted.status}"  # a redirect is one too
    if error is None:
        ctx.journal(f"cave alert sent: {title}")
        return Sent(True)
    ctx.journal(f"cave alert NOT sent ({error}): {title}")
    return Sent(False, error)


def warn_owner(
    ctx: Context,
    command: str,
    headline: str,
    happened: str,
    health: Health | None = None,
    *,
    about_the_stack: bool = False,
    about_the_update: bool = False,
) -> Sent:
    """The alert for a command's warning (concept section 4.5), in addition to its notification.

    ``health`` is the stack's state if the caller knows it; else it is asked. An alert that is
    ``about_the_stack`` (an update left it not healthy or not running; a restore stopped half-way
    or did not get it started or healthy) and was delivered while the stack was not healthy is
    that incident's alert for ``cave watch`` too. Any other warning (a backup that was not made)
    says nothing about the stack, so the watch still alerts the stack itself. So does one that is
    ``about_the_update`` (it waits for a service or for its owner), an incident of its own.
    """
    if not configured(ctx):
        return Sent(False)
    if health is None:
        try:
            health = check_health(ctx)
        except Exception:  # the stack's state is reported as unknown, the alert still goes out
            health = Health(False, (msg("health.docker_unasked"),), None)
    title, body = compose(f"cave {command}", headline, happened, health.state())
    sent = send(ctx, title, body)
    if sent.delivered and (about_the_update or (about_the_stack and not health.healthy)):
        try:
            mark_alerted(ctx, f"cave {command}: {headline}", update=about_the_update)
        except OSError as error:
            ctx.warn(f"What was alerted could not be recorded: {error}")
    elif not sent.delivered:
        ctx.warn(f"The alert to {VARIABLE} could not be sent: {sent.error}.")
    return sent


# ------------------------------------------------------------------------- what was alerted
@dataclass
class Memory:
    """What ``cave watch`` has seen and said, in seconds since the epoch (``ctx.wall``)."""

    since: float | None = None
    """When the watch first saw the current incident, with no command at work."""
    alerted: float | None = None
    """When the current incident's alert was delivered; ``None`` while none was."""
    last: float | None = None
    """The watch's last run."""
    what: str | None = None
    """What the delivered alert said, in its headline."""
    watching: float | None = None
    """When the watch began to look without a break as long as ``watch.BACKUP_GAP``: the backups
    are measured from here when no archive is newer."""
    backup_alerted: float | None = None
    """When the alert that no backup was made for two nights was delivered; ``None`` while none
    was, or once a backup was made again."""
    os_watching: float | None = None
    """When the watch began to look at the operating system's updates without a break as long as
    ``watch.BACKUP_GAP``: neither of their alerts is measured from before it. Its own key, so that
    the first release that watches them starts it afresh on a server whose watch ran before."""
    reboot_alerted: float | None = None
    """When the alert that a reboot has been pending for three days was delivered; ``None`` while
    none was, or once the reboot was made."""
    os_updates_alerted: float | None = None
    """When the alert that the operating system's updates are off or have not run for three days
    was delivered; ``None`` while none was, or once they ran again."""
    host_alerted: float | None = None
    """When the alert that installed units or scripts differ from the checkout's was delivered;
    ``None`` while none was, or once they are the checkout's again."""
    offsite_watching: float | None = None
    """When the watch began to look at the backup outside the home without a break as long as
    ``watch.BACKUP_GAP``, while it is configured: a command that never ran is measured from
    here."""
    offsite_run_alerted: float | None = None
    """When the alert that ``cave offsite`` has not run for three nights was delivered."""
    offsite_test_alerted: float | None = None
    """When the alert that no test of the copy succeeded for 40 days was delivered."""
    space_low: float | None = None
    """Since when the disk of the state or of the backups has been short of room without a
    break."""
    space_alerted: float | None = None
    """When the alert that it has been short for an hour was delivered; ``None`` while none was,
    or once there was room again."""
    release_watching: float | None = None
    """When the watch began to look at the releases without a break as long as
    ``watch.BACKUP_GAP``: neither of their alerts is measured from before it."""
    releases_waiting: dict[str, float] = field(default_factory=dict)
    """The releases newer than the installed one that the owner has not passed over, by tag, each
    with when the watch first saw it here. Empty while ``CAVE_AUTO_UPDATE`` is off."""
    release_alerted: float | None = None
    """When the alert that a newer release has waited for three days was delivered; ``None`` while
    none was, or once none waited any more."""
    release_check_alerted: float | None = None
    """When the alert that nobody has looked for a release for three days was delivered; ``None``
    while none was, or once somebody looked again."""
    update_alerted: float | None = None
    """When the alert was delivered that an update waits for a service to start or for its owner
    (``_update_state.at_rest``); ``None`` while none was, or once it does not any more."""
    ahead: list[str] = field(default_factory=list)
    """The names of the archives that were seen dated ahead of the clock and are still there: none
    of them counts as a backup, also once the clock has reached its date."""


def load_memory(paths: Paths, now: float) -> Memory:
    """The memory, without the times that are ahead of ``now`` (``ahead_of_clock``): an alert
    remembered at such a time counts as not sent, so that it cannot keep the next one silent. At
    worst it is sent once more, at the time the clock then has."""
    try:
        raw = json.loads(paths.watch_record.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Memory()
    if not isinstance(raw, dict):
        return Memory()

    def number(name: str) -> float | None:
        value = raw.get(name)
        if not isinstance(value, int | float) or ahead_of_clock(value, now):
            return None
        return float(value)

    def times(name: str) -> dict[str, float]:
        value = raw.get(name)
        if not isinstance(value, dict):
            return {}
        return {
            key: float(at)
            for key, at in value.items()
            if isinstance(at, int | float) and not ahead_of_clock(at, now)
        }

    what = raw.get("what")
    ahead = raw.get("ahead")
    return Memory(
        number("since"),
        number("alerted"),
        number("last"),
        what if what else None,
        number("watching"),
        number("backup_alerted"),
        number("os_watching"),
        number("reboot_alerted"),
        number("os_updates_alerted"),
        number("host_alerted"),
        number("offsite_watching"),
        number("offsite_run_alerted"),
        number("offsite_test_alerted"),
        number("space_low"),
        number("space_alerted"),
        number("release_watching"),
        times("releases_waiting"),
        number("release_alerted"),
        number("release_check_alerted"),
        number("update_alerted"),
        [n for n in ahead if isinstance(n, str) and retention._NAME.fullmatch(n)]
        if isinstance(ahead, list)
        else [],
    )


def save_memory(paths: Paths, memory: Memory, keep_marked: float | None = None) -> None:
    """Write the memory. Two writers share it: the watch (the service user) and the commands'
    ``mark_alerted`` (root). ``keep_marked`` (the time now) reads the file again right before
    writing and keeps an alert marked there since ``memory`` was loaded; the watch passes it unless
    its own run changed what was alerted. Each writer has its own temporary file. What can still be
    lost is a mark made in the instant between that read and the rename: then the watch alerts
    the incident once more, which is the worst case."""
    if keep_marked is not None and memory.alerted is None:
        on_disk = load_memory(paths, keep_marked)
        if on_disk.alerted is not None:
            memory.alerted, memory.what = on_disk.alerted, on_disk.what
    text = (json.dumps(asdict(memory)) + "\n").encode()
    write_atomic(paths.watch_record, text, 0o644, writer=str(os.getpid()))
    give_to_directory_owner(paths.watch_record)


def mark_alerted(ctx: Context, what: str, update: bool = False) -> None:
    """A command's alert went out while the stack was not healthy, or about an ``update`` that
    waits: the watch treats that incident as alerted."""
    now = ctx.wall()
    memory = load_memory(ctx.paths, now)
    if update:
        memory.update_alerted = now
        save_memory(ctx.paths, memory)
    elif memory.alerted is None:
        memory.since = memory.since if memory.since is not None else now
        memory.alerted = now
        memory.what = what
        save_memory(ctx.paths, memory)
