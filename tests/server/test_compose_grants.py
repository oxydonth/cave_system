"""What the Compose files grant the containers (work package 53): no privileged container, no
capability but those listed here with their reason, no way to gain one, a read-only root file
system wherever the image copes with it, every bind mount read-only that can be, and nothing of the
host's namespaces but Home Assistant's network. compose.bluetooth.yaml is included: it is the one
file that adds capabilities to a home. container_rights.py asks the running containers the same."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
FILES = ("compose.yaml", "compose.sim.yaml", "compose.bluetooth.yaml")

# (file, service) -> {capability: what fails without it}. Every service drops all of them and adds
# these. Each was taken away in turn and the failure seen; docs/operations.md, "The containers'
# rights", says the same for the owner.
CAPABILITIES: dict[tuple[str, str], dict[str, str]] = {
    ("compose.yaml", "homeassistant"): {
        "DAC_OVERRIDE": "root in the container writes into the service user's state directory and "
        "reads its files of mode 0600 (the applied costs, the token)",
        "CHOWN": "`cave bootstrap` gives the script token to the service user, and SQLite gives "
        "the recorder's new -wal and -shm the database's owner",
        "FOWNER": "`cave bootstrap` corrects the mode of a token file that is the service user's",
    },
    ("compose.yaml", "mosquitto"): {
        "CHOWN": "the entry points make the access control list's copy and the state the broker's",
        "DAC_OVERRIDE": "the image's entry point opens a state directory that only the service "
        "user may open (made with umask 077), to make it the broker's",
        "SETUID": "the broker becomes its own user",
        "SETGID": "the broker takes its own group",
    },
    ("compose.yaml", "zigbee2mqtt"): {
        "DAC_OVERRIDE": "root in the container writes into the service user's state directory",
    },
    ("compose.yaml", "wmbusmeters"): {
        "DAC_OVERRIDE": "root in the container reads the service user's meter files, mode 0600",
    },
    ("compose.sim.yaml", "sim"): {},
    ("compose.bluetooth.yaml", "homeassistant"): {
        "NET_ADMIN": "BlueZ's management socket, to reset an adapter that stops answering",
        "NET_RAW": "BlueZ's management socket, to receive the advertisements directly",
    },
}
# These change a service of compose.yaml, which has dropped everything already; Compose adds what
# they name to its list.
OVERLAYS = {("compose.sim.yaml", "wmbusmeters"), ("compose.bluetooth.yaml", "homeassistant")}
# service -> why its root file system stays writable. Every other one is read-only, with a tmpfs for
# what the image writes outside its mounts.
WRITABLE_ROOT = {
    ("compose.yaml", "homeassistant"): "Home Assistant installs into it the Python packages of an "
    "integration that the image lacks",
}
TMPFS = {
    # The copy of the access control list (mosquitto/entrypoint.sh).
    ("compose.yaml", "mosquitto"): ["/mosquitto:mode=0755,size=1m"],
    ("compose.yaml", "zigbee2mqtt"): ["/tmp"],  # noqa: S108 - in the container
    ("compose.yaml", "wmbusmeters"): ["/tmp"],  # noqa: S108 - in the container
}
# The bind mounts a service writes to: the state it keeps, and the Install button's request
# directory (concept section 4.6). Every other bind mount is read-only.
WRITABLE = {
    ("compose.yaml", "homeassistant"): [
        "${CAVE_DATA:?run ./cave init first}/homeassistant:/config",
        "${CAVE_DATA:?run ./cave init first}/.cave/update/request:/cave/update/request",
    ],
    ("compose.yaml", "mosquitto"): [
        "${CAVE_DATA:?run ./cave init first}/mosquitto:/mosquitto/data"
    ],
    ("compose.yaml", "zigbee2mqtt"): ["${CAVE_DATA:?run ./cave init first}/zigbee2mqtt:/app/data"],
}
HOST_NAMESPACES = ("pid", "ipc", "uts", "userns_mode", "cgroup")


class _ComposeLoader(yaml.SafeLoader):
    """Reads Compose's `!reset` (compose.sim.yaml) as the value it is written with."""


_ComposeLoader.add_constructor(
    "!reset",
    lambda loader, node: loader.construct_sequence(node),  # type: ignore[arg-type]
)


def services(name: str) -> dict[str, dict[str, Any]]:
    document = yaml.load((ROOT / name).read_text(encoding="utf-8"), Loader=_ComposeLoader)  # noqa: S506
    return dict(document["services"])


def all_services() -> list[tuple[str, str, dict[str, Any]]]:
    return [(name, service, spec) for name in FILES for service, spec in services(name).items()]


def grants(spec: dict[str, Any]) -> tuple[set[str], set[str]]:
    return set(spec.get("cap_drop", [])), set(spec.get("cap_add", []))


def writable_binds(spec: dict[str, Any]) -> list[str]:
    return [
        volume
        for volume in spec.get("volumes", [])
        if isinstance(volume, str) and not volume.endswith(":ro")
    ]


def test_every_service_is_known():
    assert {(name, service) for name, service, _ in all_services()} == {*CAPABILITIES, *OVERLAYS}


@pytest.mark.parametrize(("name", "service", "spec"), all_services())
def test_no_service_is_privileged_or_shares_more_of_the_host(name, service, spec):
    assert not spec.get("privileged", False)
    assert not any(key in spec for key in HOST_NAMESPACES), (name, service)
    # Only Home Assistant shares the host's network (concept section 4.1).
    host_network = (name, service) == ("compose.yaml", "homeassistant")
    assert spec.get("network_mode") == ("host" if host_network else None), (name, service)


@pytest.mark.parametrize(("name", "service", "spec"), all_services())
def test_the_capabilities_are_those_recorded(name, service, spec):
    dropped, added = grants(spec)
    assert dropped == (set() if (name, service) in OVERLAYS else {"ALL"})
    assert added == set(CAPABILITIES.get((name, service), {}))


@pytest.mark.parametrize(("name", "service", "spec"), all_services())
def test_no_service_can_gain_a_right(name, service, spec):
    overlay = (name, service) in OVERLAYS
    assert spec.get("security_opt", []) == ([] if overlay else ["no-new-privileges:true"])


@pytest.mark.parametrize(("name", "service", "spec"), all_services())
def test_the_root_file_system_is_read_only_where_it_can_be(name, service, spec):
    if (name, service) in OVERLAYS:
        assert "read_only" not in spec
    else:
        assert spec.get("read_only", False) is ((name, service) not in WRITABLE_ROOT)
    assert spec.get("tmpfs", []) == TMPFS.get((name, service), [])


@pytest.mark.parametrize(("name", "service", "spec"), all_services())
def test_every_bind_mount_that_can_be_read_only_is(name, service, spec):
    assert writable_binds(spec) == WRITABLE.get((name, service), [])


def test_a_privileged_service_a_new_capability_or_a_writable_mount_is_caught():
    spec = services("compose.yaml")["mosquitto"]
    for change in ({"cap_add": [*spec["cap_add"], "SYS_ADMIN"]}, {"cap_drop": ["MKNOD"]}):
        with pytest.raises(AssertionError):
            test_the_capabilities_are_those_recorded(
                "compose.yaml", "mosquitto", {**spec, **change}
            )
    with pytest.raises(AssertionError):
        test_no_service_can_gain_a_right("compose.yaml", "mosquitto", {**spec, "security_opt": []})
    with pytest.raises(AssertionError):
        test_the_root_file_system_is_read_only_where_it_can_be(
            "compose.yaml", "mosquitto", {**spec, "read_only": False}
        )
    changed = {**spec, "volumes": [v.removesuffix(":ro") for v in spec["volumes"]]}
    assert writable_binds(changed) != WRITABLE[("compose.yaml", "mosquitto")]
    with pytest.raises(AssertionError):
        test_no_service_is_privileged_or_shares_more_of_the_host(
            "compose.yaml", "mosquitto", {**spec, "privileged": True}
        )
