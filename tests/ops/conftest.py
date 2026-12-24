"""Fixtures for testing the ``cave`` command and its core modules.

Nothing here imports Home Assistant: these tests also run on Python 3.11 in an environment that
has only pytest and PyYAML (``make test-py311``). Test modules use the fixtures and never import
this file, because ``--import-mode=importlib`` does not allow it. Later work packages build on:

``repo_root``
    The real repository, for tests of tracked files.
``checkout``
    A scratch checkout (a copy of the tracked files that ``init`` and ``version`` read) in
    ``tmp_path``. Its state directory is ``checkout / "data"``.
``fake_runner``
    Replaces ``docker`` and ``git``. Declare answers with ``fake_runner.on(prefix, ...)``; an
    unexpected command fails the test. See ``FakeRunner``.
``fake_ha``
    Replaces Home Assistant's REST API. See ``FakeHomeAssistant``: ``state``, ``recovery_mode``,
    ``components``, ``services``, ``states``, ``down``, and
    ``on_service(domain, service, callback)`` to react to a service call.
``ctx``
    A ``Context`` wired to all of the above, with captured output, a journal list and a fake clock.
``run_cave``
    ``run_cave("up", "--no-wait")`` runs ``cave_ops.cli.main`` with ``ctx`` and returns a
    ``CaveRun`` (exit status, captured standard output and error).
``write_token``
    ``write_token("secret")`` creates the script token file, so that ``ctx.ha()`` works.
``snapshot``
    ``snapshot(path)`` lists every file and directory below ``path`` with its mode, size and
    modification time, to prove that a command changed nothing.
``alert_endpoint``
    A local HTTP receiver for ``CAVE_ALERT_URL`` (``AlertEndpoint``): ``url``, ``mode`` (``ok``,
    ``error``, ``hang``, ``redirect``), ``refusing_url``, and ``received``.
``deep_tree``
    ``deep_tree(top)`` makes a directory deeper than Python can recurse, with few descriptors
    allowed for the rest of the test.
"""

from __future__ import annotations

import io
import json
import os
import re
import resource
import shutil
import stat
import sys
import types
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from string import Formatter
from typing import Any

import pytest

from cave_ops import cli, integrations, lock, texts
from cave_ops.commands import _update_button
from cave_ops.context import Context
from cave_ops.envfile import NAMES
from cave_ops.ha import REPAIR_ISSUES_TEMPLATE
from cave_ops.paths import Paths
from cave_ops.runner import CommandError, Result

REPO_ROOT = Path(__file__).resolve().parents[2]

# What the checkout needs from the real repository: the files that commands read.
TRACKED_FILES = (
    "compose.yaml",
    "homeassistant/heating.example.yaml",
    "zigbee2mqtt/configuration.template.yaml",
)


# --------------------------------------------------------------------------------------- runner
@dataclass(frozen=True)
class Call:
    """One command that a command under test ran."""

    args: tuple[str, ...]
    cwd: Path | None
    capture: bool
    check: bool
    input_text: str | None
    env: Mapping[str, str] | None = None
    timeout: float | None = None


@dataclass
class _Rule:
    prefix: tuple[str, ...]
    responses: list[tuple[int, str | Callable[[Call], str], str]]
    side_effect: Callable[[Call], None] | None
    used: int = 0


class FakeRunner:
    """A ``Runner`` that runs nothing. Declare what each command prints, then inspect ``calls``.

    ``on(prefix, rc=0, out="", err="")`` answers every call whose arguments start with
    ``prefix``. Later rules win over earlier ones, so a test can override a default.
    ``out`` may be a function of the ``Call`` when the output depends on it.
    ``sequence=[(rc, out, err), ...]`` answers successive calls in order, repeating the last.
    ``side_effect(call)`` runs when the rule matches, to create files the command would create.
    A command with no matching rule raises ``AssertionError``.
    """

    def __init__(self) -> None:
        self.calls: list[Call] = []
        self._rules: list[_Rule] = []

    def on(
        self,
        prefix: Sequence[str],
        *,
        rc: int = 0,
        out: str | Callable[[Call], str] = "",
        err: str = "",
        sequence: Sequence[tuple[int, str, str]] | None = None,
        side_effect: Callable[[Call], None] | None = None,
    ) -> None:
        responses = list(sequence) if sequence else [(rc, out, err)]
        self._rules.append(_Rule(tuple(prefix), responses, side_effect))

    def run(
        self,
        args: Sequence[str],
        *,
        cwd: Path | None = None,
        env: Mapping[str, str] | None = None,
        capture: bool = True,
        check: bool = False,
        input_text: str | None = None,
        timeout: float | None = None,
    ) -> Result:
        call = Call(tuple(args), cwd, capture, check, input_text, env, timeout)
        self.calls.append(call)
        for rule in reversed(self._rules):
            if call.args[: len(rule.prefix)] == rule.prefix:
                index = min(rule.used, len(rule.responses) - 1)
                rule.used += 1
                rc, out, err = rule.responses[index]
                if rule.side_effect is not None:
                    rule.side_effect(call)
                result = Result(call.args, rc, out(call) if callable(out) else out, err)
                if check and not result.ok:
                    raise CommandError(result)
                return result
        raise AssertionError(f"unexpected command: {' '.join(call.args)}")

    def ran(self, *prefix: str) -> bool:
        """Whether any call started with ``prefix``."""
        return bool(self.matching(*prefix))

    def matching(self, *prefix: str) -> list[Call]:
        return [call for call in self.calls if call.args[: len(prefix)] == prefix]


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """No ``CAVE_*`` setting of the developer's shell may leak into a test."""
    for name in NAMES:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def no_systemd() -> Iterator[None]:
    """Whether the Install button is set up is asked of systemd only where a test says that
    there is one (``_update_button.has_systemd``): a Linux runner has systemd, a Mac does not.
    A patch of its own, so that a test's ``monkeypatch.undo()`` does not take it back."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(_update_button, "has_systemd", lambda: False)
        yield


DEEP_TREE = 1200
"""Levels of ``deep_tree``: more than Python's recursion limit (1000) allows, and few enough
that making it takes no more than a second or two on a Mac, which slows down with every level."""
FEW_DESCRIPTORS = 256


@pytest.fixture
def deep_tree() -> Iterator[Callable[[Path], None]]:
    """``deep_tree(top)`` makes the directory ``top`` with ``DEEP_TREE`` levels of directories
    below it and a file at the bottom, through descriptors, because its path is far longer than a
    path may be: a tree the Home Assistant container can make. Until the test ends this process
    may open at most ``FEW_DESCRIPTORS`` descriptors, so that a removal that holds one for each
    level fails here as it would on a server with a low limit."""

    def make(top: Path) -> None:
        os.mkdir(top)
        fd = os.open(top, os.O_RDONLY | os.O_DIRECTORY)
        try:
            for _ in range(DEEP_TREE):
                os.mkdir("d", dir_fd=fd)
                inner = os.open("d", os.O_RDONLY | os.O_DIRECTORY, dir_fd=fd)
                os.close(fd)
                fd = inner
            os.close(os.open("bottom", os.O_WRONLY | os.O_CREAT, 0o644, dir_fd=fd))
        finally:
            os.close(fd)

    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    resource.setrlimit(resource.RLIMIT_NOFILE, (FEW_DESCRIPTORS, hard))
    try:
        yield make
    finally:
        resource.setrlimit(resource.RLIMIT_NOFILE, (soft, hard))


@pytest.fixture
def fake_runner() -> FakeRunner:
    return FakeRunner()


# ------------------------------------------------------------------------------ Home Assistant
class FakeHomeAssistant:
    """Home Assistant's REST API as a ``Transport``.

    Set ``components``, ``services`` (``{domain: [service, ...]}``) and ``states``
    (``{entity_id: {...}}``) to what the test needs. The config entries of a domain
    (``GET /api/config/config_entries/entry?domain=...``) are one ``loaded`` entry when the domain
    is among ``components`` and none otherwise, unless ``entries`` (``{domain: [state, ...]}``)
    names their states. ``issues`` holds the open repair issues as ``(domain, issue_id)``, which
    ``POST /api/template`` renders for ``REPAIR_ISSUES_TEMPLATE`` (another template is a 400).
    ``down = True`` makes every request fail like a refused connection. ``requests`` records
    ``(method, path, body)``; ``service_calls`` the services that were called, as
    ``(domain, service, data)``.
    """

    def __init__(self) -> None:
        self.token = "fake-token-for-tests"
        self.components: list[str] = ["homeassistant", "cave_heating"]
        self.state = "RUNNING"  # what GET /api/config reports; "NOT_RUNNING" while starting
        self.recovery_mode = False
        self.safe_mode = False
        self.services: dict[str, list[str]] = {
            "persistent_notification": ["create", "dismiss"],
            "homeassistant": ["reload_all"],
        }
        self.states: dict[str, dict[str, Any]] = {}
        self.entries: dict[str, list[str]] = {}
        self.issues: set[tuple[str, str]] = set()
        self.down = False
        self.requests: list[tuple[str, str, Any]] = []
        self.service_calls: list[tuple[str, str, dict[str, Any]]] = []
        self._hooks: dict[tuple[str, str], Callable[[dict[str, Any]], None]] = {}

    def on_service(
        self, domain: str, service: str, callback: Callable[[dict[str, Any]], None]
    ) -> None:
        """Declare the service and run ``callback(data)`` whenever it is called, for example to
        change an entry of ``states`` the way a thermostat that confirms a target would."""
        self.services.setdefault(domain, [])
        if service not in self.services[domain]:
            self.services[domain].append(service)
        self._hooks[(domain, service)] = callback

    def __call__(
        self, method: str, url: str, headers: Mapping[str, str], body: bytes | None, timeout: float
    ) -> tuple[int, bytes]:
        if self.down:
            raise ConnectionRefusedError("connection refused")
        path = re.sub(r"^https?://[^/]+", "", url)
        payload = json.loads(body) if body else None
        self.requests.append((method, path, payload))
        if headers.get("Authorization") != f"Bearer {self.token}":
            return 401, b"401: Unauthorized"
        if method == "GET" and path == "/api/config":
            config = {
                "components": self.components,
                "state": self.state,
                "recovery_mode": self.recovery_mode,
                "safe_mode": self.safe_mode,
            }
            return 200, json.dumps(config).encode()
        entries = re.fullmatch(r"/api/config/config_entries/entry\?domain=([a-z_]+)", path)
        if method == "GET" and entries:
            domain = entries.group(1)
            states = self.entries.get(domain, ["loaded"] if domain in self.components else [])
            listing = [
                {"entry_id": f"{domain}-{number}", "domain": domain, "state": state}
                for number, state in enumerate(states)
            ]
            return 200, json.dumps(listing).encode()
        if method == "POST" and path == "/api/template":
            if payload != {"template": REPAIR_ISSUES_TEMPLATE}:
                return 400, b'{"message": "Error rendering template: not one the fake knows"}'
            return 200, json.dumps(sorted(self.issues)).encode()
        if method == "GET" and path == "/api/services":
            listing = [
                {"domain": domain, "services": {name: {} for name in names}}
                for domain, names in self.services.items()
            ]
            return 200, json.dumps(listing).encode()
        if method == "GET" and path == "/api/states":
            listing = [{"entity_id": entity, **state} for entity, state in self.states.items()]
            return 200, json.dumps(listing).encode()
        if method == "GET" and path.startswith("/api/states/"):
            state = self.states.get(path.removeprefix("/api/states/"))
            if state is None:
                return 404, b'{"message": "Entity not found."}'
            return 200, json.dumps(state).encode()
        service = re.fullmatch(r"/api/services/([^/]+)/([^/]+)", path)
        if method == "POST" and service:
            domain, name = service.groups()
            if name not in self.services.get(domain, []):
                return 400, b"Service not found."
            self.service_calls.append((domain, name, payload or {}))
            if (domain, name) in self._hooks:
                self._hooks[(domain, name)](payload or {})
            return 200, b"[]"
        return 404, b"404: Not Found"


@pytest.fixture
def fake_ha() -> FakeHomeAssistant:
    return FakeHomeAssistant()


# --------------------------------------------------------------------------------- the context
@dataclass
class FakeClock:
    """``sleep`` advances ``now`` instead of waiting."""

    now: float = 0.0
    sleeps: list[float] = field(default_factory=list)

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds

    def monotonic(self) -> float:
        return self.now


@dataclass
class CaveRun:
    """The outcome of ``run_cave``."""

    code: int
    out: str
    err: str


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return REPO_ROOT


@pytest.fixture
def checkout(tmp_path: Path) -> Path:
    """A scratch checkout holding copies of the tracked files that commands read."""
    root = tmp_path / "checkout"
    for name in TRACKED_FILES:
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO_ROOT / name, target)
    return root


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def journal() -> list[str]:
    """The lines written to the journal by ``ctx``."""
    return []


@pytest.fixture
def host_root(tmp_path: Path) -> Path:
    """The host's own files as ``ctx`` sees them (``Context.host``): an empty directory, so that no
    test reads the machine's own ``/etc`` or ``/var``. A test of the operating system's updates
    fills it in."""
    root = tmp_path / "host"
    root.mkdir()
    return root


@pytest.fixture
def ctx(
    checkout: Path,
    fake_runner: FakeRunner,
    fake_ha: FakeHomeAssistant,
    clock: FakeClock,
    journal: list[str],
    host_root: Path,
) -> Context:
    return Context(
        paths=Paths(root=checkout, data=checkout / "data"),
        env={},
        runner=fake_runner,
        out=io.StringIO(),
        err=io.StringIO(),
        transport=fake_ha,
        journal=journal.append,
        sleep=clock.sleep,
        monotonic=clock.monotonic,
        host=host_root,
    )


@pytest.fixture
def run_cave(ctx: Context) -> Callable[..., CaveRun]:
    def run(*argv: str) -> CaveRun:
        # Fresh buffers for every call, so a test can run several commands in a row.
        ctx.out, ctx.err = io.StringIO(), io.StringIO()
        code = cli.main(list(argv), ctx=ctx)
        return CaveRun(code, ctx.out.getvalue(), ctx.err.getvalue())

    return run


@pytest.fixture
def write_token(ctx: Context, fake_ha: FakeHomeAssistant) -> Callable[..., None]:
    def write(token: str | None = None) -> None:
        path = ctx.paths.token
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text((token or fake_ha.token) + "\n", encoding="utf-8")
        path.chmod(0o600)

    return write


# ----------------------------------------------------------------------- the alert receiver
@dataclass
class Received:
    """One alert the receiver got."""

    path: str
    headers: dict[str, str]
    body: str


class AlertEndpoint:
    """A local HTTP receiver of alerts, as an ntfy server on the home network would be.

    ``url`` is a topic on it. ``mode`` decides what it answers: ``ok`` (200), ``error`` (500),
    ``hang`` (never answers, until the test ends), ``redirect`` (302 to ``/elsewhere`` on the same
    server). ``refusing_url`` is a port where nothing listens. ``received`` lists every request.
    """

    def __init__(self) -> None:
        import http.server
        import threading

        self.received: list[Received] = []
        self.mode = "ok"
        self.release = threading.Event()
        endpoint = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length).decode("utf-8")
                endpoint.received.append(Received(self.path, dict(self.headers.items()), body))
                if endpoint.mode == "hang":
                    endpoint.release.wait(60)
                    return
                if endpoint.mode == "redirect" and self.path != "/elsewhere":
                    self.send_response(302)
                    self.send_header("Location", "/elsewhere")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                status = 500 if endpoint.mode == "error" else 200
                answer = b'{"id": "abc"}'
                self.send_response(status)
                self.send_header("Content-Length", str(len(answer)))
                self.end_headers()
                self.wfile.write(answer)

            do_GET = do_POST

            # A socket timeout for the handler's reads and writes: closing the receiver waits for
            # every handler thread (below), so a client that never finishes its request must not
            # be able to hold up the suite.
            timeout = 10

            def log_message(self, format: str, *args: Any) -> None:
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        # Each request is handled in a thread of its own, which is still closing the connection
        # after the client has its answer. ThreadingHTTPServer's daemon threads are not waited for
        # when it closes, so such a thread could outlive the test, and Home Assistant's test
        # plugin fails a test that leaves a thread behind. Non-daemon threads are joined by
        # server_close() (socketserver's block_on_close).
        self.server.daemon_threads = False
        self.server.block_on_close = True
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        port = self.server.server_address[1]
        self.base = f"http://127.0.0.1:{port}"
        self.url = f"{self.base}/cave-alerts"

    @property
    def refusing_url(self) -> str:
        import socket

        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        return f"http://127.0.0.1:{port}/cave-alerts"

    def titles(self) -> list[str]:
        return [item.headers.get("Title", "") for item in self.received]

    def close(self) -> None:
        """Stop serving and wait for every thread of the receiver: none outlives it."""
        self.release.set()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()


@pytest.fixture
def alert_endpoint(request: pytest.FixtureRequest) -> Iterator[AlertEndpoint]:
    """``AlertEndpoint``: a local HTTP receiver for ``CAVE_ALERT_URL``.

    Home Assistant's test plugin, loaded with the whole suite on Python 3.14, blocks sockets in
    every test through pytest-socket; its ``socket_enabled`` lifts that. On Python 3.11
    (``make test-py311``) neither plugin is installed and sockets are open anyway.
    """
    if request.config.pluginmanager.hasplugin("socket"):
        request.getfixturevalue("socket_enabled")
    endpoint = AlertEndpoint()
    yield endpoint
    endpoint.close()


def _snapshot(path: Path) -> dict[str, tuple[int, int, int]]:
    entries: dict[str, tuple[int, int, int]] = {}
    for current, dirs, files in os.walk(path):
        for name in [*dirs, *files]:
            full = Path(current) / name
            info = full.lstat()
            entries[str(full.relative_to(path))] = (info.st_mode, info.st_size, info.st_mtime_ns)
    return entries


@pytest.fixture
def snapshot() -> Callable[[Path], dict[str, tuple[int, int, int]]]:
    return _snapshot


# ------------------------------------------------------------------------ a made-up optional row
class Pump:
    """A made-up row of the table of optional integrations (``cave_ops/integrations.py``): a
    "pump", a file ``cave/pump.yaml`` read by an integration ``cave_pump``. Its validator is this
    object, which records what it was asked and accepts or refuses on demand, so that a test can
    show that a reader of the table reaches a row it has never heard of, without Docker or Home
    Assistant."""

    TEXT = "version: 1\npump: yes\n"
    BAD = "pump field wrong"

    def __init__(self) -> None:
        self.asked: list[tuple[str, tuple[str, ...]]] = []
        self.accepts = True

    def verdict(self, what: str) -> tuple[Result, tuple[str, ...]]:
        if self.accepts:
            return Result((what,), 0, "", ""), (f"pump {what} fine",)
        return Result((what,), 1, self.BAD, ""), (self.BAD,)

    def validate(
        self, ctx: Any, content: bytes, label: str, heating: bytes, others: Any
    ) -> tuple[Result, tuple[str, ...]]:
        self.asked.append(("validate", (label, content.decode(), *sorted(others))))
        return self.verdict("validate")

    def validation_result(self, ctx: Any) -> tuple[Result, tuple[str, ...]]:
        self.asked.append(("validation_result", (str(ctx.paths.root),)))
        return self.verdict("check")

    def store_applied(self, ctx: Any, content: bytes | None) -> bool:
        target = ctx.paths.ha_config / "cave" / ".applied" / "pump.yaml"
        if content is None:
            existed = target.exists()
            target.unlink(missing_ok=True)
            return existed
        changed = not target.exists() or target.read_bytes() != content
        target.write_bytes(content)
        return changed

    def row(self) -> integrations.Integration:
        return integrations.Integration(
            key="pump",
            name="pump.yaml",
            component="cave_pump",
            edited=lambda paths: paths.ha_config / "cave" / "pump.yaml",
            applied=lambda paths: paths.ha_config / "cave" / ".applied" / "pump.yaml",
            demo_source=Path("sim") / "demo" / "pump.yaml",
            validate=self.validate,
            validation_result=self.validation_result,
            store_applied=self.store_applied,
            needs=("garage",),
            refusals=("applied_file_invalid", "pump_broken"),
            stay="the pump stays",
            generator_flag="--pump",
        )


@pytest.fixture
def pump(monkeypatch: pytest.MonkeyPatch, fake_ha: FakeHomeAssistant) -> Pump:
    """The table with the pump added as its last row, and a Home Assistant that reloads it."""
    fake = Pump()
    # Its validator's module, which `update` and `restore` load by the row's key.
    monkeypatch.setitem(sys.modules, "cave_ops.pump", types.ModuleType("cave_ops.pump"))
    monkeypatch.setattr(integrations, "ROWS", (*integrations.ROWS, fake.row()))
    fake_ha.services.update(
        {"cave_pump": ["reload"], "cave_heating": ["reload"], "automation": ["reload"]}
    )
    return fake


@pytest.fixture(autouse=True)
def every_message_is_whole(monkeypatch):
    """Whatever a test makes a message of, its key is in the table and every value is given
    (``texts.render`` itself never raises: the phone would read a key, or a hole)."""
    broken: list[str] = []
    render = texts.render

    def checked(key, language, values):
        template = texts.TEXTS.get(key, {}).get(language)
        if template is None:
            broken.append(f"no {language} text for {key}")
        else:
            missing = {name for _, name, _, _ in Formatter().parse(template) if name} - set(values)
            if missing:
                broken.append(f"{key} lacks {sorted(missing)}")
        return render(key, language, values)

    monkeypatch.setattr(texts, "render", checked)
    monkeypatch.setattr(lock, "render", checked)
    yield
    assert broken == []


# ------------------------------------------------------------------------------ owners
class Owners:
    """Who owns what, as ``cave`` sees it: the paths of ``roots`` are root's until ``fchown``
    gives the file that is there to somebody."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.me = os.getuid()
        self.roots: set[Path] = set()
        self.given: dict[int, tuple[int, int]] = {}
        self._monkeypatch = monkeypatch
        real, real_stat = os.fstat, os.stat

        def as_cave_sees(info):
            if info.st_ino in self.given:
                return self._as(info, *self.given[info.st_ino])
            roots = set()
            for path in self.roots:
                with suppress(FileNotFoundError):
                    roots.add(real_stat(path).st_ino)
            return self._as(info, 0, 0) if info.st_ino in roots else info

        def fstat(fd):
            return as_cave_sees(real(fd))

        def stat_(*args, **kwargs):
            return as_cave_sees(real_stat(*args, **kwargs))

        def fchown(fd, uid, gid):
            self.given[real(fd).st_ino] = (uid, gid)

        monkeypatch.setattr(os, "fstat", fstat)
        monkeypatch.setattr(os, "stat", stat_)
        monkeypatch.setattr(os, "fchown", fchown)

    @staticmethod
    def _as(info: os.stat_result, uid: int, gid: int) -> os.stat_result:
        fields = list(info)
        fields[stat.ST_UID], fields[stat.ST_GID] = uid, gid
        return os.stat_result(fields)

    def as_root(self) -> None:
        self._monkeypatch.setattr(os, "geteuid", lambda: 0)
        self._monkeypatch.setattr(os, "chown", lambda *args, **kwargs: None)
        self._monkeypatch.setattr(os, "lchown", lambda *args, **kwargs: None)

    def of(self, path: Path) -> int:
        """The owner of the file at ``path`` as ``cave`` sees it."""
        fd = os.open(path, os.O_RDONLY)
        try:
            return os.fstat(fd).st_uid
        finally:
            os.close(fd)


@pytest.fixture
def owners(monkeypatch) -> Owners:
    assert os.getuid() != 0, "root's files are played by giving them uid 0"
    return Owners(monkeypatch)
