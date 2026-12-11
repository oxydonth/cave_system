"""What the Compose files grant the containers (work package 53): no privileged container, no
capability beyond those the concept and the files' own comments name, the default set recorded
where a service keeps it, every bind mount read-only that can be, and nothing of the host's
namespaces but Home Assistant's network. compose.bluetooth.yaml is included: it is the one file
that adds capabilities to a home."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
FILES = ("compose.yaml", "compose.sim.yaml", "compose.bluetooth.yaml")

# (file, service) -> (capabilities dropped, capabilities added). "default" is Docker's default
# set, which the service keeps; the comments of compose.yaml and compose.bluetooth.yaml say why
# each change is made.
CAPABILITIES = {
    ("compose.yaml", "homeassistant"): (["MKNOD"], "default"),
    ("compose.yaml", "mosquitto"): ("default", "default"),
    ("compose.yaml", "zigbee2mqtt"): ("default", "default"),
    ("compose.yaml", "wmbusmeters"): (["ALL"], ["DAC_OVERRIDE"]),
    ("compose.sim.yaml", "sim"): ("default", "default"),
    ("compose.sim.yaml", "wmbusmeters"): ("default", "default"),
    ("compose.bluetooth.yaml", "homeassistant"): ("default", ["NET_ADMIN", "NET_RAW"]),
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


def grants(spec: dict[str, Any]) -> tuple[Any, Any]:
    return spec.get("cap_drop", "default"), spec.get("cap_add", "default")


def writable_binds(spec: dict[str, Any]) -> list[str]:
    return [
        volume
        for volume in spec.get("volumes", [])
        if isinstance(volume, str) and not volume.endswith(":ro")
    ]


def test_every_service_is_known():
    assert {(name, service) for name, service, _ in all_services()} == set(CAPABILITIES)


@pytest.mark.parametrize(("name", "service", "spec"), all_services())
def test_no_service_is_privileged_or_shares_more_of_the_host(name, service, spec):
    assert not spec.get("privileged", False)
    assert not any(key in spec for key in HOST_NAMESPACES), (name, service)
    # Only Home Assistant shares the host's network (concept section 4.1).
    host_network = (name, service) == ("compose.yaml", "homeassistant")
    assert spec.get("network_mode") == ("host" if host_network else None), (name, service)
    for option in spec.get("security_opt", []):
        assert "unconfined" not in option, (name, service, option)


@pytest.mark.parametrize(("name", "service", "spec"), all_services())
def test_the_capabilities_are_those_recorded(name, service, spec):
    assert grants(spec) == CAPABILITIES[(name, service)]


@pytest.mark.parametrize(("name", "service", "spec"), all_services())
def test_every_bind_mount_that_can_be_read_only_is(name, service, spec):
    assert writable_binds(spec) == WRITABLE.get((name, service), [])


def test_a_privileged_service_a_new_capability_or_a_writable_mount_is_caught():
    spec = services("compose.yaml")["mosquitto"]
    assert grants({**spec, "cap_add": ["SYS_ADMIN"]}) != CAPABILITIES[("compose.yaml", "mosquitto")]
    changed = {**spec, "volumes": [v.removesuffix(":ro") for v in spec["volumes"]]}
    assert writable_binds(changed) != WRITABLE[("compose.yaml", "mosquitto")]
    with pytest.raises(AssertionError):
        test_no_service_is_privileged_or_shares_more_of_the_host(
            "compose.yaml", "mosquitto", {**spec, "privileged": True}
        )
