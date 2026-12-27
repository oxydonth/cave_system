"""Fixtures for ``update``, ``status``, ``backup`` and ``restore``: a server with real files.

These build on ``tests/ops/conftest.py`` (``fake_runner``, ``fake_ha``, ``clock``, ``journal``,
``run_cave``, ``write_token``) and replace its ``ctx`` with one for a server:

``server``
    A ``Server``: ``origin`` (a real Git repository, standing in for GitHub, with the release
    ``v2026.11.14.1``), ``root`` (a real clone of it: the checkout, with ``.env``), ``data`` (a
    real state directory with Home Assistant's, Zigbee2MQTT's and Mosquitto's files and the
    script token) and ``stack`` (a ``FakeStack`` running that release). ``server.release(tag)``
    publishes a newer release on ``origin``.
``ctx``
    A ``Context`` for that server. Git runs for real (with a neutral configuration); ``docker
    compose`` reaches the ``FakeStack``; anything else goes to ``fake_runner`` and fails the test.
    Every call is recorded in ``fake_runner.calls``.

Each file of a release says which release it is (``RELEASE``), so the fake knows what was
checked out when ``up`` runs, and which release's files the checks ran with. Starting a release
leaves traces in the state, as a migration would: ``homeassistant/schema`` moves forward to the
release, and ``homeassistant/started-<release>`` appears. The dashboard generator of a release is
its file ``tools/render_dashboard.py`` (``GENERATOR_FILE``); a release without one has the first
release's (``FIRST_GENERATOR``). ``server.release(tag, {GENERATOR_FILE: "..."})`` publishes one
whose dashboard differs. With ``--lamps`` the same generator writes the lamps' automations into
``homeassistant/cave/.automations/lamps.yaml`` (``fake_automations``), and without it removes the
``*.yaml`` files there, as the real one does with ``--automations``. The server starts with the
update's record that its dashboard is the one the checked-out release makes
(``dashboard_made_by``), as a server has once this release ran.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import sqlite3
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from cave_ops import logins
from cave_ops.commands.update import SCHEMA_KNOWN
from cave_ops.context import Context
from cave_ops.envfile import load_env
from cave_ops.paths import Paths
from cave_ops.runner import CommandError, Result, SubprocessRunner

HOME_PASSWORDS = logins.HOME_VARIABLES[1:]

FIRST = "v2026.11.14.1"
SCHEMA = 50
"""The schema of the recorder's database that a release has unless ``FakeStack.recorder`` says."""
VALIDATED = {
    "validate": "cave_heating",
    "validate_costs": "cave_costs",
    "validate_garage": "cave_garage",
    "validate_cooling": "cave_cooling",
    "validate_laundry": "cave_laundry",
}
SERVICES = ("homeassistant", "mosquitto")
MOUNTS: dict[str, tuple[str, ...]] = {
    "homeassistant": ("RELEASE", "homeassistant", "custom_components", "tools"),
    "mosquitto": ("RELEASE", "mosquitto"),
}
"""The paths of the checkout each service of the fake mounts: by default also ``RELEASE``, which
every release changes, so that every release restarts the whole stack, as before work package 47.
``SEPARATE_MOUNTS`` leaves it out: then only what a release changes in the services' own paths,
or in their image line, restarts them."""
SEPARATE_MOUNTS: dict[str, tuple[str, ...]] = {
    "homeassistant": ("homeassistant", "custom_components", "tools"),
    "mosquitto": ("mosquitto",),
}
GENERATOR_FILE = "tools/render_dashboard.py"
FIRST_GENERATOR = "the first release's generator"
GENERATOR_IN_CONTAINER = "/cave/tools/render_dashboard.py"


def fake_dashboard(generator: str, applied: str, options: Sequence[str] = ()) -> str:
    """What the fake generator writes: which generator made it, from which applied copy, and the
    options it was given (but ``--automations``, which every run of this release has). Like the
    real one, it says in its header a language that is not English."""
    lines = [f"# made by {generator}", f"# from {applied!r}", *(f"# {o}" for o in options)]
    if "--language" in options:
        lines.insert(0, f"# Language: {options[list(options).index('--language') + 1]}")
    return "\n".join(lines) + "\n"


AUTOMATIONS_IN_CONTAINER = "/config/cave/.automations"


def fake_automations(generator: str, lamps: str) -> str:
    """What the fake generator writes as the lamps' automations: which generator made them from
    which applied ``lamps.yaml``."""
    return f"# automations made by {generator}\n# from {lamps!r}\n"


GIT_ENV = {
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "Release Bot",
    "GIT_AUTHOR_EMAIL": "release@example.invalid",
    "GIT_COMMITTER_NAME": "Release Bot",
    "GIT_COMMITTER_EMAIL": "release@example.invalid",
    "GIT_TERMINAL_PROMPT": "0",
}


class SimulatedKill(BaseException):
    """Stands for SIGKILL or a power cut: no handler in ``cave`` catches it, nothing cleans up."""


def git(*args: str, cwd: Path) -> str:
    done = subprocess.run(
        ["git", *args],
        cwd=cwd,
        env={**os.environ, **GIT_ENV},
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {done.stderr}")
    return done.stdout.strip()


# -------------------------------------------------------------------------------- Docker stack
@dataclass
class FakeContainer:
    """A service's container: the release whose checkout it was created from, its image, the
    image's id and Compose's hash of its definition, as Docker records them."""

    id: str
    release: str | None
    image: str
    image_id: str
    config_hash: str | None
    """``None``: the container carries no hash label (not made by Compose's ``up``)."""
    up: bool = True
    made: bool = True
    """Whether it was ever started: ``created``, not ``exited``, says Docker of one that was not."""
    loops: bool = False
    """It exits soon after every start, and Docker starts it again."""

    @property
    def state(self) -> str:
        if self.loops:
            return "restarting"
        return "running" if self.up else "exited" if self.made else "created"


def image_line(service: str, reference: str) -> str:
    """A line of the fake ``compose.yaml`` that gives ``service`` the image ``reference``."""
    return f"# image {service} {reference}\n"


def _hash(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


@dataclass
class FakeStack:
    """``docker compose`` for the home's project (``cave``) and the update's checks.

    ``running`` is the release whose containers run, or ``None``. Make things fail with
    ``unhealthy`` (releases that start but never become healthy), ``fail`` (operation to exit
    status: ``down``, ``up``, ``pull``, ``check_config``, ``validate``, ``validate_costs`` (the
    cost configuration's validator), ``validate_garage`` (the garage door's), ``validate_cooling``
    (the cooling's), ``validate_lamps`` (the lamps', ``tools/lamps.py``), ``validate_laundry``
    (the laundry's), ``validate_cameras`` (the cameras', ``tools/cameras.py``),
    ``validate_plan`` (the floor plan's, ``tools/plan.py``), ``dashboard`` (the
    dashboard generator, in the home's project) and ``config``
    for the check of a release's Compose files), ``fail_times``
    (operation to a number of failures before it works), ``fail_up`` (releases whose ``up``
    fails), ``starting`` (releases that report "starting" for a number of polls), and run code
    at an operation with
    ``before``/``after`` (for example a ``SimulatedKill``; ``before["ps"]`` runs at every look at
    the containers, also by the health check). ``ops`` lists
    ``(operation, release)`` in order. The dashboard generator is not in ``ops``: ``generated``
    lists the releases whose generator ran, and it writes ``homeassistant/dashboards/heating.yaml``
    (``fake_dashboard``) only when that changes the file, as the real one does.

    What ``_update_plan`` looks at: ``docker compose config --format json`` describes each service
    with its image (``# image <service> <reference>`` in the project's ``compose.yaml``, else
    ``example/<service>:1``), a bind mount of each of its ``mounts`` below the project's
    directory and one of its state directory ``CAVE_DATA/<service>`` (and of those named in
    ``shared``), with ``CAVE_DATA`` written as ``data_spelling`` when that is set, as Compose
    writes ``${CAVE_DATA}/<service>`` from ``.env``; Home Assistant depends on the broker. More
    lines of ``compose.yaml``: ``# service <name>`` adds a service that mounts nothing and has no
    container; ``# set <service> <key> <JSON>`` sets a key of a service's definition;
    ``# volume <service> <JSON>`` adds a mount to it; ``# top <section> <name>`` adds an entry
    to a top-level section (``networks``, ``configs``, ...). ``uninspectable`` lists image
    references that ``docker image inspect`` cannot find. ``containers`` holds each service's
    container: ``up`` (all services, or with
    ``--no-deps`` the named ones) creates it from the checkout with that image's id
    (``image_ids``, else one made from the reference) and the hash of its definition, which
    ``config --hash`` gives for the checkout now; ``stop`` stops the named ones (op ``stop``). A
    start of Home Assistant leaves its traces in the state (``start``); one of the broker leaves
    none.

    **An ``up`` that fails because of one service** (``cannot_start``) leaves every container it
    was to start created and not running, as Compose may: it stops at the first that fails. So a
    service that must not take others with it has to be started by itself. A broker that never
    becomes healthy (``sick_broker``) runs, and keeps Home Assistant, which waits for it, from
    being started, unless that is started with ``--no-deps``.

    **The validators** of a release refuse what its integrations refuse (``refusing``), as they
    are the same code; not those of a release in ``disagreeing``.

    **The recorder:** when ``home-assistant_v2.db`` is a real database (``recorder_database``), a
    start of Home Assistant raises its schema to the release's (``recorder``, else ``SCHEMA``); one
    with a newer schema stays as it is, and ``recording`` is then false while the stack is as
    healthy as ever.
    """

    data: Path
    ha: Any
    services: tuple[str, ...] = SERVICES
    """Those of the active profiles; ``wmbusmeters`` or ``zigbee2mqtt`` may be added."""
    devices: dict[str, str] = field(default_factory=dict)
    """Service -> the device of the host that its container gets."""
    host: Path = Path("/")
    failing: dict[str, set[str]] = field(default_factory=dict)
    """Service -> the releases whose container of it does not start."""
    looping: dict[str, set[str]] = field(default_factory=dict)
    """Service -> the releases whose container of it starts, and exits again and again."""
    sick_broker: set[str] = field(default_factory=set)
    disagreeing: set[str] = field(default_factory=set)
    recorder: dict[str, int] = field(default_factory=dict)
    recording: bool = True
    root: Path | None = None
    """The checkout, whose definition ``start`` creates the containers from."""
    mounts: dict[str, tuple[str, ...]] = field(default_factory=lambda: dict(MOUNTS))
    image_ids: dict[str, str] = field(default_factory=dict)
    """Reference -> the id of the image it names now (a tag moved by its publisher)."""
    shared: dict[str, tuple[str, ...]] = field(default_factory=dict)
    """Service -> the state directories of other services that it mounts too."""
    data_spelling: str | None = None
    """How Compose writes ``CAVE_DATA`` (``None``: as ``data``)."""
    stateless: set[str] = field(default_factory=set)
    """Services that mount no state directory."""
    uninspectable: set[str] = field(default_factory=set)
    containers: dict[str, FakeContainer] = field(default_factory=dict)
    extra: list[tuple[str, FakeContainer]] = field(default_factory=list)
    """More containers of a service, beside its one in ``containers`` (a service scaled up by
    hand, or a container left behind): ``ps`` and ``inspect`` show them; ``down`` removes them."""
    unhashed: set[str] = field(default_factory=set)
    """Services that ``config --hash`` leaves out."""
    created: int = 0
    running: str | None = None
    unhealthy: set[str] = field(default_factory=set)
    fail: dict[str, int] = field(default_factory=dict)
    fail_up: set[str] = field(default_factory=set)
    said: str = ""
    """What a generator that succeeds writes to standard error."""
    fail_times: dict[str, int] = field(default_factory=dict)
    """Operation -> how many of its next calls fail (then it works again)."""
    starting: dict[str, int] = field(default_factory=dict)
    """Release -> for how many ``ps`` polls after its start it reports "starting", as Home
    Assistant does during its start period."""
    _polls_left: int = 0
    entry_states: dict[str, list[str]] = field(default_factory=dict)
    """Release -> the states that ``cave_heating``'s config entry goes through after its start,
    one for each look at the containers (each health check looks first), the last one staying. A
    start of a release not named leaves the entries to ``ha`` (its default: ``loaded``)."""
    _entry_left: list[str] = field(default_factory=list)
    refusing: dict[str, set[tuple[str, str]]] = field(default_factory=dict)
    """Release -> the repair issues (``(domain, issue_id)``) its integrations raise at its start,
    for an applied copy they refuse. A start of a release not named raises none. Any start
    without the applied heating copy raises ``cave_heating``'s ``applied_file_missing``, as the
    real integration does."""
    before: dict[str, Callable[[str | None], None]] = field(default_factory=dict)
    after: dict[str, Callable[[str | None], None]] = field(default_factory=dict)
    validator_errors: str = (
        "heating.yaml is not valid:\n"
        "Room 'Bad room': the field 'thermostats' must list at least one thermostat.\n"
    )
    ops: list[tuple[str, str | None]] = field(default_factory=list)
    configured: list[str] = field(default_factory=list)
    """The ``COMPOSE_FILE`` of every ``config`` check of a release."""
    docker_down: bool = False
    """The Docker daemon does not answer: every Compose command fails."""
    generated: list[str | None] = field(default_factory=list)
    """The release whose dashboard generator ran, for each run of it."""

    #: What the fake generator writes to ``dashboards/wall.yaml``; ``None``: it writes none.
    wall: str | None = None
    #: The same for ``dashboards/floor_plan.yaml``.
    floor_plan: str | None = None
    #: The same for ``dashboards/neon.yaml``.
    neon: str | None = None
    #: The same for ``dashboards/month.yaml``.
    month: str | None = None
    #: The same for ``dashboards/extras.yaml``.
    extras: str | None = None

    def cannot_start(self, service: str, release: str) -> bool:
        device = self.devices.get(service)
        missing = device is not None and not (self.host / device.lstrip("/")).exists()
        return missing or release in self.failing.get(service, set())

    def create(self, release: str, services: Sequence[str]) -> None:
        """``services``' containers from the checkout, none of them started."""
        self.start(release, services, up=False)

    def start(
        self, release: str, services: Sequence[str] | None = None, *, up: bool = True
    ) -> None:
        """Create ``services``' containers from the checkout, as ``up`` does."""
        services = self.services if services is None else services
        self.running = release
        self._polls_left = self.starting.get(release, 0)
        if self.root is not None:
            config = self.config_of(self.root)["services"]
            for service in services:
                self.created += 1
                image = config[service]["image"]
                self.containers[service] = FakeContainer(
                    f"cave-{service}-{self.created}",
                    release,
                    image,
                    self.image_id(image),
                    _hash(config[service]),
                    up=up,
                    made=up,
                    loops=up and release in self.looping.get(service, set()),
                )
        if "homeassistant" not in services:
            return
        if not up:
            self.ha.down = True
            return
        self.record(release)
        self.ha.down = release in self.looping.get("homeassistant", set())
        self._entry_left = list(self.entry_states.get(release, []))
        if self._entry_left:
            self.ha.entries["cave_heating"] = self._entry_left[:1]
        else:
            self.ha.entries.pop("cave_heating", None)
        self.ha.issues = set(self.refusing.get(release, set()))
        ha = self.data / "homeassistant"
        if not (ha / "cave/.applied/heating.yaml").is_file():
            self.ha.issues.add(("cave_heating", "applied_file_missing"))
        (ha / f"started-{release}").write_text("started\n")
        schema = ha / "schema"
        if not schema.exists() or schema.read_text().strip() < release:
            schema.write_text(release + "\n")

    def record(self, release: str) -> None:
        """What the recorder does at Home Assistant's start (see the class)."""
        self.recording = True
        path = self.data / "homeassistant/home-assistant_v2.db"
        if not path.is_file() or not path.read_bytes().startswith(b"SQLite format 3\0"):
            return
        known = self.recorder.get(release, SCHEMA)
        with closing(sqlite3.connect(path)) as database, database:
            if not database.execute(
                "SELECT 1 FROM sqlite_master WHERE name = 'schema_changes'"
            ).fetchone():
                return  # a test's own database, which no recorder has written
            [[found]] = database.execute(
                "SELECT schema_version FROM schema_changes ORDER BY change_id DESC LIMIT 1"
            )
            if found < known:
                database.execute("INSERT INTO schema_changes (schema_version) VALUES (?)", [known])
        self.recording = found <= known

    def names(self) -> list[str]:
        return [name for name, _ in self.ops]

    def image_id(self, reference: str) -> str:
        default = "sha256:" + hashlib.sha256(reference.encode()).hexdigest()
        return self.image_ids.get(reference, default)

    def config_of(self, directory: Path, project: str = "cave") -> dict[str, Any]:
        """What ``docker compose config --format json`` prints for the project in
        ``directory``."""
        compose = directory / "compose.yaml"
        text = compose.read_text() if compose.is_file() else ""
        images = {service: f"example/{service}:1" for service in self.services}
        added = []
        settings: list[tuple[str, str, Any]] = []
        mounted: list[tuple[str, Any]] = []
        top: list[tuple[str, str]] = []
        for line in text.splitlines():
            words = line.split()
            if len(words) == 4 and words[:2] == ["#", "image"] and words[2] in images:
                images[words[2]] = words[3]
            if len(words) == 3 and words[:2] == ["#", "service"]:
                added.append(words[2])
            if len(words) >= 5 and words[:2] == ["#", "set"]:
                settings.append((words[2], words[3], json.loads(" ".join(words[4:]))))
            if len(words) >= 4 and words[:2] == ["#", "volume"]:
                mounted.append((words[2], json.loads(" ".join(words[3:]))))
            if len(words) == 4 and words[:2] == ["#", "top"]:
                top.append((words[2], words[3]))
        data = self.data_spelling if self.data_spelling is not None else str(self.data)
        services: dict[str, Any] = {
            name: {"image": f"example/{name}:1", "networks": {"default": None}} for name in added
        }
        for service in self.services:
            volumes = [
                {
                    "type": "bind",
                    "source": str(directory / path),
                    "target": f"/cave/{path}",
                    "read_only": True,
                }
                for path in self.mounts.get(service, ())
            ]
            if service not in self.stateless:
                volumes.append({"type": "bind", "source": f"{data}/{service}", "target": "/data"})
            for other in self.shared.get(service, ()):
                volumes.append({"type": "bind", "source": f"{data}/{other}", "target": f"/{other}"})
            volumes += [volume for name, volume in mounted if name == service]
            definition: dict[str, Any] = {
                "image": images[service],
                "networks": {"default": None},
                "volumes": volumes,
            }
            if service in self.devices:
                device = self.devices[service]
                definition["devices"] = [{"source": device, "target": device, "permissions": "rwm"}]
            if service == "homeassistant":
                definition["depends_on"] = {
                    "mosquitto": {"condition": "service_healthy", "required": True}
                }
            services[service] = definition
        for service, key, value in settings:
            services[service][key] = value
        config: dict[str, Any] = {
            "name": project,
            "services": services,
            "networks": {"default": {"name": f"{project}_default"}},
        }
        for section, name in top:
            config.setdefault(section, {})[name] = {"name": f"{project}_{name}", "file": name}
        return config

    def inspect(self, args: tuple[str, ...]) -> Result:
        """``docker inspect <container>...``: Docker's JSON for the containers named."""
        found = []
        for wanted in args[2:]:
            for service, container in [*self.containers.items(), *self.extra]:
                if container.id == wanted:
                    found.append(
                        {
                            "Id": container.id,
                            "Image": container.image_id,
                            "State": {"Running": container.up},
                            "Config": {
                                "Image": container.image,
                                "Labels": {
                                    "com.docker.compose.service": service,
                                    "com.docker.compose.oneoff": "False",
                                    **(
                                        {}
                                        if container.config_hash is None
                                        else {
                                            "com.docker.compose.config-hash": container.config_hash
                                        }
                                    ),
                                },
                            },
                        }
                    )
        if len(found) != len(args) - 2:
            return Result(args, 1, json.dumps(found), "Error: No such object\n")
        return Result(args, 0, json.dumps(found))

    def image_inspect(self, args: tuple[str, ...]) -> Result:
        """``docker image inspect --format {{.Id}} <reference>``."""
        assert args[3:5] == ("--format", "{{.Id}}"), args
        if args[5] in self.uninspectable:
            return Result(args, 1, "", f"Error: No such image: {args[5]}\n")
        return Result(args, 0, self.image_id(args[5]) + "\n")

    def version(self, args: tuple[str, ...]) -> Result:
        """``docker version``: whether the daemon answers."""
        assert args[2:] == ("--format", "{{.Server.Version}}"), args
        if "version" in self.before:
            self.before["version"](self.running)
        if self.docker_down:
            return Result(args, 1, "", "Cannot connect to the Docker daemon. Is it running?\n")
        return Result(args, 0, "29.0.1\n")

    def handle(self, args: tuple[str, ...], cwd: Path | None, env: Mapping[str, str]) -> Result:
        if self.docker_down:
            return Result(args, 1, "", "Cannot connect to the Docker daemon. Is it running?\n")
        rest = list(args[2:])
        while rest and rest[0] == "-f":
            del rest[:2]
        project = env.get("COMPOSE_PROJECT_NAME", "cave")
        if env.get("COMPOSE_FILE"):
            directory = Path(env["COMPOSE_FILE"].split(os.pathsep)[0]).parent
        else:
            assert cwd is not None
            directory = cwd
        release_file = directory / "RELEASE"
        release = release_file.read_text().strip() if release_file.is_file() else None
        command = rest[0]

        if command == "config" and "--format" in rest:
            assert rest[rest.index("--format") + 1] == "json", rest
            return Result(args, 0, json.dumps(self.config_of(directory, project)))
        if command == "config" and "--hash" in rest:
            assert project == "cave", project
            assert not env.get("COMPOSE_FILE"), env
            config = self.config_of(directory)["services"]
            lines = [
                f"{service} {_hash(config[service])}"
                for service in self.services
                if service not in self.unhashed
            ]
            return Result(args, 0, "\n".join(lines) + "\n")
        if command == "config" and project != "cave":
            # The update's check of the release's Compose files (not recorded in ``ops``).
            self.configured.append(env["COMPOSE_FILE"])
            if self.fail.get("config"):
                return Result(args, self.fail["config"], "", "service zigbee2mqtt: invalid\n")
            return Result(args, 0, "")
        if command == "config":
            return Result(args, 0, "\n".join(self.services) + "\n")
        if command == "ps":
            if "ps" in self.before:
                self.before["ps"](self.running)
            if self.running is None:
                return Result(args, 0, "")
            starting = self._polls_left > 0
            if starting:
                self._polls_left -= 1
            if self._entry_left:
                left = self._entry_left
                self.ha.entries["cave_heating"] = [left.pop(0) if len(left) > 1 else left[0]]
            lines = []
            for service in self.services:
                container = self.containers.get(service)
                if container is None and self.containers:
                    continue
                release_of = container.release if container is not None else self.running
                sick = service == "mosquitto" and release_of in self.sick_broker
                health = "unhealthy" if sick or release_of in self.unhealthy else "healthy"
                if starting:
                    health = "starting"
                up = container is None or container.up
                item = {
                    "ID": container.id if container is not None else f"cave-{service}",
                    "Service": service,
                    "State": container.state if container is not None else "running",
                    "Health": health if up and not (container and container.loops) else "",
                }
                lines.append(json.dumps(item))
            for service, container in self.extra:
                item = {
                    "ID": container.id,
                    "Service": service,
                    "State": "running" if container.up else "exited",
                    "Health": "healthy" if container.up else "",
                }
                lines.append(json.dumps(item))
            return Result(args, 0, "\n".join(lines) + "\n")

        if command == "run" and GENERATOR_IN_CONTAINER in rest:
            assert project == "cave", project
            assert cwd is not None
            return self.generate(args, cwd, release, rest[rest.index(GENERATOR_IN_CONTAINER) :])
        if command == "run":
            if rest[-1] == SCHEMA_KNOWN:
                assert rest[rest.index("homeassistant") + 1 : -1] == ["-P", "-c"], rest
                op = "recorder_schema"
            elif "check_config" in rest:
                op = "check_config"
            elif "custom_components.cave_heating.validate" in rest:
                op = "validate"
            elif "custom_components.cave_costs.validate" in rest:
                op = "validate_costs"
            elif "custom_components.cave_garage.validate" in rest:
                op = "validate_garage"
            elif "custom_components.cave_cooling.validate" in rest:
                op = "validate_cooling"
            elif "/cave/tools/lamps.py" in rest:
                op = "validate_lamps"
            elif "custom_components.cave_laundry.validate" in rest:
                op = "validate_laundry"
            elif "/cave/tools/cameras.py" in rest:
                op = "validate_cameras"
            elif "/cave/tools/plan.py" in rest:
                op = "validate_plan"
            else:
                raise AssertionError(f"unexpected one-off command: {args}")
        else:
            op = command
        if project == "cave" and op.startswith("validate"):
            # `cave apply` validates the edited heating.yaml in the running project, and
            # `cave restore` the applied copies it has put in place.
            pass
        elif project != "cave":
            assert project == "cave-update", project
            assert op in (
                "pull",
                "recorder_schema",
                "check_config",
                "validate",
                "validate_costs",
                "validate_garage",
                "validate_cooling",
                "validate_lamps",
                "validate_laundry",
                "validate_cameras",
                "validate_plan",
            ), op
        else:
            assert op in ("down", "up", "stop", "restart"), op

        if op in self.before:
            self.before[op](release)
        self.ops.append((op, release))
        status = self.fail.get(op, 0)
        if self.fail_times.get(op, 0) > 0:
            self.fail_times[op] -= 1
            status = 1
        if op == "up" and release in self.fail_up:
            status = 1
        if op in VALIDATED and project != "cave" and release not in self.disagreeing:
            component = VALIDATED[op]
            if (component, "applied_file_invalid") in self.refusing.get(release or "", set()):
                status = 1
        if status:
            err = (
                self.validator_errors if op.startswith("validate") else f"{op} failed in the fake\n"
            )
            return Result(args, status, "", err)
        if op == "recorder_schema":
            return Result(args, 0, f"{self.recorder.get(release or '', SCHEMA)}\n")
        named = tuple(word for word in rest[1:] if not word.startswith("-"))
        if op == "down":
            self.running = None
            self.containers.clear()
            self.extra.clear()
            self.ha.down = True
        elif op == "stop":
            assert named, "the fake stops named services only"
            for service in named:
                self.containers[service].up = False
            if "homeassistant" in named:
                self.ha.down = True
        elif op == "restart":
            assert named, "the fake restarts named services only"
            assert all(self.containers[service].up for service in named)
        elif op == "up":
            assert release is not None
            alone = "--no-deps" in rest
            wanted = named or self.services
            assert alone or {"mosquitto", "homeassistant"} <= set(wanted), rest
            broken = [service for service in wanted if self.cannot_start(service, release)]
            if broken:
                self.create(release, wanted)
                return Result(args, 1, "", f"Error: {broken[0]} does not start in the fake\n")
            if release in self.sick_broker and not alone:
                self.start(release, ["mosquitto"])
                self.create(release, [name for name in wanted if name != "mosquitto"])
                return Result(args, 1, "", "dependency failed to start: mosquitto is unhealthy\n")
            self.start(release, wanted)
        if op in self.after:
            self.after[op](release)
        return Result(args, 0, "")

    def generate(
        self, args: tuple[str, ...], root: Path, release: str | None, command: list[str]
    ) -> Result:
        """``tools/render_dashboard.py`` of the checkout, in a one-off container: it reads the
        applied copies and replaces the dashboard in one step, or leaves it as it is when it
        already holds that text with mode 0644."""
        _, applied, output, *options = command
        assert applied == "/config/cave/.applied/heating.yaml", command
        assert output == "/config/dashboards/heating.yaml", command
        automations = None
        if "--automations" in options:
            where = options.index("--automations")
            automations = options[where + 1]
            del options[where : where + 2]
            assert automations == AUTOMATIONS_IN_CONTAINER, command
        if "dashboard" in self.before:
            self.before["dashboard"](release)
        self.generated.append(release)
        status = self.fail.get("dashboard", 0)
        if self.fail_times.get("dashboard", 0) > 0:
            self.fail_times["dashboard"] -= 1
            status = 1
        if status:
            return Result(args, status, "", "render_dashboard: rooms[0]: broken in the fake\n")
        source = root / GENERATOR_FILE
        generator = source.read_text().strip() if source.is_file() else FIRST_GENERATOR
        ha = self.data / "homeassistant"
        text = fake_dashboard(generator, (ha / "cave/.applied/heating.yaml").read_text(), options)
        target = ha / "dashboards/heating.yaml"
        right = target.is_file() and target.read_text() == text
        if not right or target.stat().st_mode & 0o777 != 0o644:
            temporary = target.with_name(".heating.yaml.fake")
            temporary.write_text(text)
            temporary.chmod(0o644)
            temporary.replace(target)
        if self.wall is not None:
            (ha / "dashboards/wall.yaml").write_text(self.wall)
        if self.floor_plan is not None:
            (ha / "dashboards/floor_plan.yaml").write_text(self.floor_plan)
        if self.neon is not None:
            (ha / "dashboards/neon.yaml").write_text(self.neon)
        if self.month is not None:
            (ha / "dashboards/month.yaml").write_text(self.month)
        if self.extras is not None:
            (ha / "dashboards/extras.yaml").write_text(self.extras)
        if automations is not None:
            if "automations" in self.before:
                self.before["automations"](release)
            self._write_automations(ha, generator, "--lamps" in options)
        if "dashboard" in self.after:
            self.after["dashboard"](release)
        return Result(args, 0, "", self.said)

    def _write_automations(self, ha: Path, generator: str, lamps: bool) -> None:
        """The lamps' automations, as the real generator writes them: the file only with lamps,
        each in one step and left alone when it holds the same, and no directory made for
        nothing."""
        directory = ha / "cave/.automations"
        if not lamps:
            for stale in directory.glob("*.yaml") if directory.is_dir() else ():
                stale.unlink()
            return
        text = fake_automations(generator, (ha / "cave/.applied/lamps.yaml").read_text())
        target = directory / "lamps.yaml"
        if target.is_file() and target.read_text() == text:
            return
        directory.mkdir(parents=True, exist_ok=True)
        temporary = directory / ".lamps.yaml.fake"
        temporary.write_text(text)
        temporary.chmod(0o644)
        temporary.replace(target)


@dataclass
class FakeImages:
    """Docker's image store, for ``docker image ls`` and ``docker image rm``.

    ``store`` maps each reference (``repository:tag``, or ``repository@digest`` for an image
    without a tag) to its digest. ``in_use`` lists references a container uses: removing them is
    refused, as Docker refuses without ``--force``. ``removed`` lists what was removed, in order.
    """

    store: dict[str, str] = field(default_factory=dict)
    in_use: set[str] = field(default_factory=set)
    removed: list[str] = field(default_factory=list)

    def add(self, *references: str) -> None:
        for reference in references:
            self.store[reference] = f"sha256:{abs(hash(reference)):064x}"[:71]

    def handle(self, args: tuple[str, ...]) -> Result:
        command = args[2]
        if command == "ls":
            assert "--format" in args, args
            lines = []
            for reference, digest in sorted(self.store.items()):
                if "@" in reference:
                    name, tag = reference.split("@", 1)[0], "<none>"
                else:
                    name, tag = reference.rsplit(":", 1)
                # As Docker does: without --digests the column says nothing.
                shown = digest if "--digests" in args else "<none>"
                lines.append(f"{name}\t{tag}\t{shown}")
            return Result(args, 0, "".join(line + "\n" for line in lines))
        if command == "rm":
            assert "--force" not in args, "never forced"
            assert "-f" not in args, "never forced"
            reference = args[-1]
            if reference in self.in_use:
                return Result(args, 1, "", f"conflict: unable to remove {reference}: in use\n")
            if reference not in self.store:
                return Result(args, 1, "", f"No such image: {reference}\n")
            del self.store[reference]
            self.removed.append(reference)
            return Result(args, 0, f"Untagged: {reference}\n")
        raise AssertionError(f"unexpected image command: {args}")


class ServerRunner:
    """Git for real, ``docker compose``, ``docker inspect`` and ``docker image inspect`` through
    the ``FakeStack``, the rest of ``docker image`` through ``FakeImages``, the rest to
    ``fake_runner``."""

    def __init__(self, fake_runner: Any, stack: FakeStack) -> None:
        self.fake = fake_runner
        self.stack = stack
        self.images = FakeImages()
        self.git_fail: dict[str, list[tuple[int, str]]] = {}
        """Git subcommand -> answers ``(exit status, standard error)`` given instead of running
        it, one per call, in order; once used up, Git runs for real."""
        self.git_before: dict[str, Callable[[tuple[str, ...]], None]] = {}
        """Git subcommand -> code run before it, with its arguments."""
        self.git_refuse: list[tuple[Callable[[tuple[str, ...]], bool], int, str]] = []
        """``(match, exit status, standard error)``: the first call of Git whose arguments
        ``match`` gets that answer instead of running, once."""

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
        argv = tuple(args)
        if argv[:1] == (sys.executable,):  # the process that copies a database (``_databases``)
            self.fake.calls.append(
                RecordedCall(argv, cwd, capture, check, input_text, env, timeout)
            )
            return SubprocessRunner().run(argv, cwd=cwd, input_text=input_text, timeout=timeout)
        routed = tuple(("docker", word) for word in ("compose", "image", "inspect", "version"))
        if argv[:1] == ("git",) or argv[:2] in routed:
            self.fake.calls.append(
                RecordedCall(argv, cwd, capture, check, input_text, env, timeout)
            )
            if argv[0] == "git":
                result = self._git(argv, cwd)
            elif argv[1:3] == ("image", "inspect"):
                result = self.stack.image_inspect(argv)
            elif argv[1] == "image":
                result = self.images.handle(argv)
            elif argv[1] == "inspect":
                result = self.stack.inspect(argv)
            elif argv[1] == "version":
                result = self.stack.version(argv)
            else:
                result = self.stack.handle(argv, cwd, env or {})
            if check and not result.ok:
                raise CommandError(result)
            return result
        return self.fake.run(
            argv,
            cwd=cwd,
            env=env,
            capture=capture,
            check=check,
            input_text=input_text,
            timeout=timeout,
        )

    def _git(self, argv: tuple[str, ...], cwd: Path | None) -> Result:
        sub = argv[1] if len(argv) > 1 else ""
        if sub in self.git_before:
            self.git_before[sub](argv)
        if self.git_fail.get(sub):
            status, err = self.git_fail[sub].pop(0)
            return Result(argv, status, "", err)
        for index, (match, status, err) in enumerate(self.git_refuse):
            if match(argv):
                del self.git_refuse[index]
                return Result(argv, status, "", err)
        done = subprocess.run(
            argv,
            cwd=cwd,
            env={**os.environ, **GIT_ENV},
            capture_output=True,
            text=True,
            check=False,
        )
        return Result(argv, done.returncode, done.stdout, done.stderr)


@dataclass(frozen=True)
class RecordedCall:
    """The fields of ``Call`` in ``tests/ops/conftest.py``, which cannot be imported here."""

    args: tuple[str, ...]
    cwd: Path | None
    capture: bool
    check: bool
    input_text: str | None
    env: Mapping[str, str] | None
    timeout: float | None


# ------------------------------------------------------------------------------------- server
@dataclass
class Server:
    origin: Path
    root: Path
    data: Path
    stack: FakeStack
    runner: ServerRunner

    def release(self, tag: str, files: Mapping[str, str] | None = None) -> str:
        """Publish ``tag`` on ``origin``: a commit whose files say it is ``tag``."""
        (self.origin / "RELEASE").write_text(tag + "\n")
        for name, text in (files or {}).items():
            path = self.origin / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        git("add", "-A", cwd=self.origin)
        git("commit", "-q", "-m", f"release {tag}", cwd=self.origin)
        git("tag", tag, cwd=self.origin)
        return git("rev-parse", "HEAD", cwd=self.origin)

    def head(self) -> str:
        return git("rev-parse", "HEAD", cwd=self.root)

    def commit_of(self, tag: str) -> str:
        return git("rev-parse", f"{tag}^{{commit}}", cwd=self.origin)

    def checked_out(self) -> str:
        return (self.root / "RELEASE").read_text().strip()

    def record(self) -> dict[str, Any]:
        path = self.data / ".cave" / "ops" / "update.json"
        result: dict[str, Any] = json.loads(path.read_text())
        return result

    def schema(self) -> str:
        return (self.data / "homeassistant" / "schema").read_text().strip()


def _state(data: Path, token: str) -> None:
    """A state directory as a running server has it (concept section 4.2)."""
    files = {
        "homeassistant/configuration.yaml": "",
        "homeassistant/secrets.yaml": "# empty\n",
        "homeassistant/automations.yaml": "[]\n",
        "homeassistant/cave/heating.yaml": "version: 1\nrooms: []\n",
        "homeassistant/cave/.applied/heating.yaml": "version: 1\nrooms: []\n",
        "homeassistant/dashboards/heating.yaml": "title: Heizung\n",
        "homeassistant/.storage/core.config_entries": '{"data": {"entries": []}}\n',
        "homeassistant/home-assistant_v2.db": "not really a database\n",
        "homeassistant/schema": FIRST + "\n",
        "homeassistant/.cave/token": token + "\n",
        "zigbee2mqtt/configuration.yaml": "homeassistant: true\n",
        "zigbee2mqtt/database.db": '{"id": 1}\n',
    }
    for name, text in files.items():
        path = data / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    (data / "homeassistant/.cave/token").chmod(0o600)
    (data / "homeassistant/.storage/core.config_entries").chmod(0o600)


@pytest.fixture
def server(tmp_path: Path, fake_runner: Any, fake_ha: Any, host_root: Path) -> Server:
    origin = tmp_path / "origin"
    origin.mkdir()
    git("init", "-q", "-b", "main", cwd=origin)
    (origin / "compose.yaml").write_text("name: cave\nservices: {}\n")
    (origin / ".gitignore").write_text(".env\n")
    root = tmp_path / "checkout"
    data = tmp_path / "state"
    stack = FakeStack(data=data, ha=fake_ha, host=host_root)
    server = Server(origin, root, data, stack, ServerRunner(fake_runner, stack))
    server.release(FIRST)
    git("clone", "-q", str(origin), str(root), cwd=tmp_path)
    env_file = root / ".env"
    passwords = {
        name: f"{name.lower()}-for-tests" for name in ("CAVE_MQTT_PASSWORD", *HOME_PASSWORDS)
    }
    env_file.write_text(
        f"CAVE_DATA={data}\nCAVE_AUTO_UPDATE=1\n"
        + "".join(f"{name}={value}\n" for name, value in passwords.items())
    )
    env_file.chmod(0o600)
    _state(data, fake_ha.token)
    # A server that has every broker login, as one that ran this release for a night does.
    (data / "mosquitto").mkdir(parents=True, exist_ok=True)
    logins.write_passwords(Paths(root=root, data=data), load_env(env_file))
    dashboard_made_by(data, git("rev-parse", "HEAD", cwd=root))
    stack.root = root
    fake_ha.services["script"] = ["cave_notify"]
    stack.start(FIRST)
    return server


def recorder_database(data: Path, schema: int = SCHEMA) -> None:
    """A real recorder's database, as far as its schema goes, in place of the fake's text."""
    path = data / "homeassistant/home-assistant_v2.db"
    path.unlink()
    with closing(sqlite3.connect(path)) as database, database:
        database.execute(
            "CREATE TABLE schema_changes (change_id INTEGER PRIMARY KEY, schema_version INTEGER)"
        )
        database.execute("INSERT INTO schema_changes (schema_version) VALUES (?)", [schema])


def dashboard_made_by(data: Path, commit: str) -> None:
    """Record, as the update does, that the dashboard file as it is now is what ``commit``'s
    generator makes: the state of a server that has run this release for a while."""
    made = hashlib.sha256((data / "homeassistant/dashboards/heating.yaml").read_bytes())
    record = {"commit": commit, "dashboard": made.hexdigest(), "notified": None}
    (data / ".cave").mkdir(parents=True, exist_ok=True)
    (data / ".cave/dashboard.json").write_text(json.dumps(record) + "\n")


@pytest.fixture
def ctx(server: Server, fake_ha: Any, clock: Any, journal: list[str], host_root: Path) -> Context:
    return Context(
        paths=Paths(root=server.root, data=server.data),
        env=load_env(server.root / ".env"),
        runner=server.runner,
        out=io.StringIO(),
        err=io.StringIO(),
        transport=fake_ha,
        journal=journal.append,
        sleep=clock.sleep,
        monotonic=clock.monotonic,
        host=host_root,
    )


@pytest.fixture
def notifications(fake_ha: Any) -> Callable[[], list[str]]:
    """The messages that reached Home Assistant through ``script.cave_notify``."""

    def read() -> list[str]:
        return [
            data["message"]
            for domain, service, data in fake_ha.service_calls
            if (domain, service) == ("script", "cave_notify")
        ]

    return read


def tree(path: Path) -> dict[str, bytes]:
    """Every file below ``path`` with its content, to compare states."""
    return {
        str(p.relative_to(path)): p.read_bytes()
        for p in sorted(path.rglob("*"))
        if p.is_file() and not p.is_symlink()
    }


@pytest.fixture
def state_tree() -> Callable[[Path], dict[str, bytes]]:
    """``state_tree(data)``: the state entries' files, without the commands' own records: the
    lock, ``.cave/ops``, the record of a stack stopped on purpose, the watch's memory, the record
    of the heating dashboard, the record of the backups and the files Home Assistant and the
    update exchange (``.cave/update``)."""

    def read(data: Path) -> dict[str, bytes]:
        records = (
            ".cave/ops/",
            ".cave/lock",
            ".cave/stopped.json",
            ".cave/watch.json",
            ".cave/dashboard.json",
            ".cave/backup.json",
            ".cave/update/",
        )
        return {
            name: content for name, content in tree(data).items() if not name.startswith(records)
        }

    return read


@pytest.fixture
def killed() -> type[BaseException]:
    """``SimulatedKill``: raise it from a hook to stop ``cave`` the way SIGKILL or a power cut
    would, without any of its handlers running."""
    return SimulatedKill
