"""The broker's access control list against the pinned Mosquitto image (work package 62).

Run by the e2e job with ``CAVE_E2E=broker`` (it needs Docker; skipped everywhere else). The broker
is the image, entry point and command of the mosquitto service of ``compose.yaml``, with
``mosquitto/mosquitto.conf`` and ``mosquitto/entrypoint.sh`` as they are and ``mosquitto/acl`` with
one block more at its end: a test-only login, ``observer``, which may read and write every topic.
It publishes what a login is to read, and reads what a login writes, so that a refused topic is
shown to stay refused; Mosquitto checks each login against its own block only, so the observer
changes nothing for the others (``test_the_observer_changes_no_other_login``).

Under MQTT 3.1.1 a refused publish is dropped without an error (the broker still acknowledges a
QoS 1 message), and a refused read is a message that is not delivered. So every check sends a
message with a fresh payload and then waits for an acknowledgement on the receiving client's own
connection: the broker routes a message before it acknowledges it, and writes to each connection
in order, so once the receiver has the acknowledgement of a publish it made after the message was
routed, a message that was let through has arrived. A message that arrives where the list refuses
it fails the test; ``test_a_wider_list_fails_these_checks`` shows that with a list that allows one
topic too many.
"""

from __future__ import annotations

import json
import os
import queue
import secrets
import shutil
import subprocess
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import paho.mqtt.client as paho
import pytest
import yaml

from cave_ops.mosquitto import password_line

REPO = Path(__file__).resolve().parents[2]
OBSERVER = "observer"
LOGINS = ("cave", "zigbee2mqtt", "wmbusmeters", "healthcheck", "simulator")
TIMEOUT = 10.0


@pytest.fixture(scope="module", autouse=True)
def only_with_docker() -> None:
    if os.environ.get("CAVE_E2E") != "broker":
        pytest.skip("runs against the pinned Mosquitto image: CAVE_E2E=broker (the e2e job)")


@dataclass
class Broker:
    """A running broker of the pinned image: its port and every login's password."""

    port: int
    passwords: dict[str, str]
    name: str

    def client(self, user: str | None, password: str | None = None) -> Client:
        if user is not None and password is None:
            password = self.passwords[user]
        return Client(self.port, user, password)

    def log(self) -> str:
        done = subprocess.run(
            ["docker", "logs", self.name], capture_output=True, text=True, check=False
        )
        return done.stdout + done.stderr


@dataclass
class Client:
    """A paho client under MQTT 3.1.1 whose messages are collected."""

    port: int
    user: str | None
    password: str | None
    messages: queue.Queue[tuple[str, bytes]] = field(default_factory=queue.Queue)
    seen: list[tuple[str, bytes]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self._connected = threading.Event()
        self._subscribed = threading.Event()
        self.reason: paho.ReasonCode | None = None
        self._client = paho.Client(
            paho.CallbackAPIVersion.VERSION2,
            client_id=f"acl-test-{self.user}-{secrets.token_hex(4)}",
            protocol=paho.MQTTv311,
        )
        if self.user is not None:
            self._client.username_pw_set(self.user, self.password)
        self._client.on_connect = self._on_connect
        self._client.on_subscribe = lambda *args: self._subscribed.set()
        self._client.on_message = lambda _c, _u, m: self.messages.put((m.topic, m.payload))

    def _on_connect(self, _client: object, _userdata: object, _flags: object, reason, _p) -> None:
        self.reason = reason
        self._connected.set()

    def connect(self) -> bool:
        """Connect; whether the broker accepted the login."""
        self._client.connect("127.0.0.1", self.port)
        self._client.loop_start()
        assert self._connected.wait(TIMEOUT), "no answer to CONNECT"
        assert self.reason is not None
        return not self.reason.is_failure

    def close(self) -> None:
        self._client.disconnect()
        self._client.loop_stop()

    def subscribe(self, *filters: str) -> None:
        for topic_filter in filters:
            self._subscribed.clear()
            result, _ = self._client.subscribe(topic_filter, qos=1)
            assert result == paho.MQTT_ERR_SUCCESS
            assert self._subscribed.wait(TIMEOUT), f"no SUBACK for {topic_filter}"

    def publish(self, topic: str, payload: str | bytes, *, retain: bool = False) -> None:
        """Publish at QoS 1 and wait for the broker's acknowledgement, which it sends after it
        routed the message, or dropped it as refused."""
        info = self._client.publish(topic, payload, qos=1, retain=retain)
        info.wait_for_publish(TIMEOUT)
        assert info.is_published(), f"no PUBACK for {topic}"

    def sync(self) -> list[tuple[str, bytes]]:
        """Everything delivered to this client so far: its own acknowledged publish comes after
        every message routed to it before (the topic is one nobody may write; the broker
        acknowledges it all the same)."""
        self.publish("acl-test/sync", b"")
        while True:
            try:
                self.seen.append(self.messages.get_nowait())
            except queue.Empty:
                return self.seen


def _compose_service() -> dict[str, object]:
    compose = yaml.safe_load((REPO / "compose.yaml").read_text())
    service: dict[str, object] = compose["services"]["mosquitto"]
    return service


def _rights(service: dict[str, object]) -> list[str]:
    """``docker create`` options for the rights compose.yaml gives the broker's container."""
    options = ["--read-only"] if service["read_only"] else []
    for key, flag in (
        ("cap_drop", "--cap-drop"),
        ("cap_add", "--cap-add"),
        ("security_opt", "--security-opt"),
        ("tmpfs", "--tmpfs"),
    ):
        for value in service[key]:  # type: ignore[attr-defined]
            options += [flag, str(value)]
    return options


def _start(work: Path, acl: str) -> Broker:
    service = _compose_service()
    entrypoint = list(service["entrypoint"])  # type: ignore[call-overload]
    command = list(service["command"])  # type: ignore[call-overload]
    passwords = {user: secrets.token_hex(16) for user in (*LOGINS, OBSERVER)}
    config = work / "config"
    config.mkdir(parents=True)
    for name in ("mosquitto.conf", "entrypoint.sh"):
        shutil.copyfile(REPO / "mosquitto" / name, config / name)
    (config / "acl").write_text(acl)
    for path in config.iterdir():
        path.chmod(0o644)
    config.chmod(0o755)
    passwd = work / "passwd"
    passwd.write_text("".join(password_line(u, p) for u, p in passwords.items()))
    passwd.chmod(0o600)
    name = f"cave-acl-test-{secrets.token_hex(4)}"
    subprocess.run(
        [
            "docker",
            "create",
            "--name",
            name,
            "--publish",
            "127.0.0.1::1883",
            "--volume",
            f"{config}:/mosquitto/config:ro",
            *_rights(service),
            "--entrypoint",
            entrypoint[0],
            str(service["image"]),
            *entrypoint[1:],
            *command,
        ],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["docker", "cp", str(passwd), f"{name}:/mosquitto/data/passwd"],
        check=True,
        capture_output=True,
    )
    subprocess.run(["docker", "start", name], check=True, capture_output=True)
    address = subprocess.run(
        ["docker", "port", name, "1883/tcp"], check=True, capture_output=True, text=True
    ).stdout.split()[0]
    broker = Broker(int(address.rpartition(":")[2]), passwords, name)
    deadline = time.monotonic() + 30
    while True:
        try:
            client = broker.client("healthcheck")
            if client.connect():
                client.close()
                return broker
        except OSError:
            pass
        if time.monotonic() > deadline:
            raise AssertionError(f"the broker did not start:\n{broker.log()}")
        time.sleep(0.5)


def _stop(broker: Broker) -> None:
    subprocess.run(["docker", "rm", "--force", "--volumes", broker.name], check=False)


OBSERVER_BLOCK = (
    f"\n# Test only: reads and writes every topic.\nuser {OBSERVER}\ntopic readwrite #\n"
)


@pytest.fixture(scope="module")
def broker(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Broker]:
    acl = (REPO / "mosquitto/acl").read_text() + OBSERVER_BLOCK
    started = _start(tmp_path_factory.mktemp("broker"), acl)
    try:
        yield started
    finally:
        _stop(started)


@pytest.fixture
def connect(broker: Broker) -> Iterator[object]:
    clients: list[Client] = []

    def connect(user: str, *filters: str) -> Client:
        client = broker.client(user)
        assert client.connect(), f"{user} was not let in"
        client.subscribe(*filters)
        clients.append(client)
        return client

    yield connect
    for client in clients:
        client.close()


def _nonce() -> bytes:
    return secrets.token_hex(8).encode()


def reads(connect: object, user: str, topic: str, filters: tuple[str, ...]) -> bool:
    """Whether ``user``, subscribed to ``filters``, receives what the observer publishes on
    ``topic``."""
    reader = connect(user, *filters)  # type: ignore[operator]
    observer = connect(OBSERVER)  # type: ignore[operator]
    payload = _nonce()
    observer.publish(topic, payload)
    return (topic, payload) in reader.sync()


def writes(connect: object, user: str, topic: str, *, retain: bool = False) -> bool:
    """Whether what ``user`` publishes on ``topic`` reaches the observer, subscribed to ``#``."""
    observer = connect(OBSERVER, "#")  # type: ignore[operator]
    writer = connect(user)  # type: ignore[operator]
    payload = _nonce()
    writer.publish(topic, payload, retain=retain)
    return (topic, payload) in observer.sync()


EVERYTHING = ("#",)

# (login, topic, the filters its client subscribes to): what each client really reads.
READ = [
    # Home Assistant: MQTT discovery (homeassistant/<component>/[<node>/]<object>/config and the
    # device-based form), its own birth, the states of Zigbee2MQTT's devices and bridge, the
    # allocators' telegrams and problems, the demo's outdoor sensor.
    ("cave", "homeassistant/climate/0x00158d0001/climate/config", ("homeassistant/+/+/+/config",)),
    ("cave", "homeassistant/sensor/balkon_temperature/config", ("homeassistant/+/+/config",)),
    ("cave", "homeassistant/device/0x00158d0001/config", ("homeassistant/device/+/config",)),
    ("cave", "homeassistant/status", ("homeassistant/status",)),
    ("cave", "zigbee2mqtt/Living room thermostat", ("zigbee2mqtt/Living room thermostat",)),
    ("cave", "zigbee2mqtt/floor/1/thermostat/availability", ("zigbee2mqtt/#",)),
    ("cave", "zigbee2mqtt/bridge/state", ("zigbee2mqtt/bridge/state",)),
    ("cave", "zigbee2mqtt/bridge/response/networkmap", ("zigbee2mqtt/bridge/response/+",)),
    ("cave", "cave/radio/telegram/20000001", ("cave/radio/telegram/+",)),
    ("cave", "cave/radio/problem/20000001", ("cave/radio/problem/+",)),
    ("cave", "cave_sim/outdoor/balkon/temperature", ("cave_sim/outdoor/balkon/temperature",)),
    # Zigbee2MQTT: its base topic (commands, bridge requests), Home Assistant's birth, and the
    # discovery messages it clears at its start.
    ("zigbee2mqtt", "zigbee2mqtt/Living room thermostat/set", ("zigbee2mqtt/#",)),
    ("zigbee2mqtt", "zigbee2mqtt/bridge/request/permit_join", ("zigbee2mqtt/#",)),
    ("zigbee2mqtt", "homeassistant/status", ("homeassistant/status",)),
    ("zigbee2mqtt", "homeassistant/sensor/0x00158d0001/temperature/config", ("homeassistant/#",)),
    # wmbusmeters: the owner watches its topics with mosquitto_sub inside its container.
    ("wmbusmeters", "cave/radio/telegram/20000001", ("cave/radio/#",)),
    ("wmbusmeters", "cave/radio/problem/20000001", ("cave/radio/#",)),
    # The simulator: commands to its devices, bridge requests, Home Assistant's birth.
    (
        "simulator",
        "zigbee2mqtt/Living room thermostat/set/occupied_heating_setpoint",
        ("zigbee2mqtt/#",),
    ),
    ("simulator", "zigbee2mqtt/bridge/request/device/remove", ("zigbee2mqtt/#",)),
    ("simulator", "homeassistant/status", ("homeassistant/status",)),
]

# (login, topic, retained): what each client really writes.
WRITE = [
    ("cave", "homeassistant/status", False),
    ("cave", "homeassistant/sensor/0x00158d0001/temperature/config", True),
    ("cave", "zigbee2mqtt/Living room thermostat/set", False),
    ("cave", "zigbee2mqtt/floor/1/thermostat/set/occupied_heating_setpoint", False),
    ("cave", "zigbee2mqtt/Living room thermostat/get", False),
    ("cave", "zigbee2mqtt/bridge/request/restart", False),
    ("zigbee2mqtt", "zigbee2mqtt/Living room thermostat", False),
    ("zigbee2mqtt", "zigbee2mqtt/Living room thermostat/availability", True),
    ("zigbee2mqtt", "zigbee2mqtt/bridge/state", True),
    ("zigbee2mqtt", "zigbee2mqtt/bridge/response/networkmap", False),
    ("zigbee2mqtt", "homeassistant/climate/0x00158d0001/climate/config", True),
    ("wmbusmeters", "cave/radio/telegram/20000001", False),
    ("wmbusmeters", "cave/radio/problem/20000001", True),
    ("simulator", "zigbee2mqtt/Living room thermostat", False),
    ("simulator", "zigbee2mqtt/bridge/state", True),
    ("simulator", "zigbee2mqtt/bridge/response/device/remove", False),
    ("simulator", "homeassistant/sensor/0xa4c1380000000001/temperature/config", True),
    ("simulator", "homeassistant/sensor/cave_sim/balkon_temperature/config", True),
    ("simulator", "cave_sim/outdoor/balkon/temperature", False),
    ("simulator", "cave_sim/outdoor/balkon/availability", True),
]

# A topic of each other client and one outside all of them, per login: neither read nor written.
OUTSIDE = "outside/acl-test"
FOREIGN = {
    "cave": {
        "read": [OUTSIDE],
        "write": ["cave/radio/telegram/20000001", "cave_sim/outdoor/balkon/temperature", OUTSIDE],
    },
    "zigbee2mqtt": {
        "read": ["cave/radio/telegram/20000001", "cave_sim/outdoor/balkon/temperature", OUTSIDE],
        "write": ["cave/radio/telegram/20000001", "cave_sim/outdoor/balkon/temperature", OUTSIDE],
    },
    "wmbusmeters": {
        "read": [
            "homeassistant/status",
            "zigbee2mqtt/Living room thermostat",
            "cave_sim/outdoor/balkon/temperature",
            OUTSIDE,
        ],
        "write": [
            "homeassistant/sensor/20000001/consumption/config",
            "zigbee2mqtt/Living room thermostat/set",
            "cave_sim/outdoor/balkon/temperature",
            OUTSIDE,
        ],
    },
    "healthcheck": {
        "read": [
            "homeassistant/status",
            "zigbee2mqtt/Living room thermostat",
            "cave/radio/telegram/20000001",
            "cave_sim/outdoor/balkon/temperature",
            OUTSIDE,
        ],
        "write": [
            "homeassistant/status",
            "zigbee2mqtt/Living room thermostat/set",
            "cave/radio/telegram/20000001",
            "cave_sim/outdoor/balkon/temperature",
            OUTSIDE,
        ],
    },
    "simulator": {
        "read": [
            "homeassistant/climate/0x00158d0001/climate/config",
            "cave/radio/telegram/20000001",
            "cave_sim/outdoor/balkon/temperature",
            OUTSIDE,
        ],
        "write": ["cave/radio/telegram/20000001", OUTSIDE],
    },
}
REFUSED_READ = [(user, topic) for user, sides in FOREIGN.items() for topic in sides["read"]]
REFUSED_WRITE = [(user, topic) for user, sides in FOREIGN.items() for topic in sides["write"]]


@pytest.mark.parametrize(("user", "topic", "filters"), READ)
def test_a_login_reads_what_its_client_subscribes_to(connect, user, topic, filters) -> None:
    assert reads(connect, user, topic, filters)


@pytest.mark.parametrize(("user", "topic", "retain"), WRITE)
def test_a_login_writes_what_its_client_publishes(connect, user, topic, retain) -> None:
    assert writes(connect, user, topic, retain=retain)


@pytest.mark.parametrize(("user", "topic"), REFUSED_READ)
def test_a_login_reads_nothing_of_another_client_or_outside(connect, user, topic) -> None:
    assert not reads(connect, user, topic, EVERYTHING)


@pytest.mark.parametrize(("user", "topic"), REFUSED_WRITE)
def test_a_login_writes_nothing_of_another_client_or_outside(connect, user, topic) -> None:
    assert not writes(connect, user, topic)


@pytest.mark.parametrize("user", [u for u in LOGINS if u != "healthcheck"])
def test_only_the_health_check_reads_the_brokers_version(connect, user) -> None:
    """``$SYS/broker/version`` is retained by the broker; a login that may read it gets it on
    subscribing."""
    client = connect(user, "$SYS/broker/version", "$SYS/#")
    assert not [topic for topic, _ in client.sync() if topic.startswith("$SYS/")]


def test_the_health_check_reads_the_brokers_version_and_no_other_of_its_topics(connect) -> None:
    client = connect("healthcheck", "$SYS/#")
    topics = {topic for topic, _ in client.sync()}
    assert topics == {"$SYS/broker/version"}


def test_home_assistant_reads_retained_discovery_and_clears_it(connect) -> None:
    """Retained config messages reach Home Assistant when it subscribes (after a restart), and
    the empty retained message it writes when an entity is removed clears one."""
    topic = "homeassistant/sensor/0x00158d0002/temperature/config"
    payload = json.dumps({"name": "temperature"}).encode()
    connect("zigbee2mqtt").publish(topic, payload, retain=True)

    first = connect("cave", "homeassistant/+/+/+/config")
    assert (topic, payload) in first.sync()
    first.publish(topic, b"", retain=True)
    again = connect("cave", "homeassistant/+/+/+/config")
    assert topic not in {t for t, p in again.sync() if p}


def test_the_observer_changes_no_other_login(broker: Broker) -> None:
    """The file the broker runs is the tracked list and the observer's block after it."""
    acl = subprocess.run(
        ["docker", "exec", broker.name, "cat", "/mosquitto/acl"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    assert acl == (REPO / "mosquitto/acl").read_text() + OBSERVER_BLOCK
    assert "\npattern " not in acl
    mode = subprocess.run(
        ["docker", "exec", broker.name, "stat", "-c", "%U %a", "/mosquitto/acl"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.split()
    assert mode == ["mosquitto", "600"]


@pytest.mark.parametrize(
    ("user", "password"),
    [
        (None, None),
        ("cave", "not-the-password"),
        ("nobody", "not-the-password"),
        ("zigbee2mqtt", "the simulator's"),
    ],
    ids=["anonymous", "wrong password", "unknown login", "another login's password"],
)
def test_the_broker_refuses_whoever_has_no_login(broker: Broker, user, password) -> None:
    if password == "the simulator's":
        password = broker.passwords["simulator"]
    client = broker.client(user, password)
    try:
        assert not client.connect()
    finally:
        client.close()


def test_the_broker_logs_no_warning_about_its_files(broker: Broker) -> None:
    """Mosquitto 2.0 warns about an access control list or password file that others may read
    or that is not its own; the entry point's copy and the password file are neither."""
    log = broker.log()
    assert "Warning:" not in log
    assert "Error:" not in log


def test_a_wider_list_fails_these_checks(tmp_path: Path) -> None:
    """With one rule too wide in the block of each login, its refused checks see the topics."""
    acl = (REPO / "mosquitto/acl").read_text()
    for user in LOGINS:
        assert f"\nuser {user}\n" in acl
        acl = acl.replace(f"\nuser {user}\n", f"\nuser {user}\ntopic readwrite outside/#\n")
    wider = _start(tmp_path, acl + OBSERVER_BLOCK)
    clients: list[Client] = []

    def connect(user: str, *filters: str) -> Client:
        client = wider.client(user)
        assert client.connect()
        client.subscribe(*filters)
        clients.append(client)
        return client

    try:
        for user in LOGINS:
            assert reads(connect, user, OUTSIDE, EVERYTHING), user
            assert writes(connect, user, OUTSIDE), user
        assert not writes(connect, "wmbusmeters", "homeassistant/status")
    finally:
        for client in clients:
            client.close()
        _stop(wider)
