"""container_rights.py: what it says about a container, from Docker's and the kernel's output."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location(
    "container_rights", Path(__file__).with_name("container_rights.py")
)
assert _SPEC is not None
assert _SPEC.loader is not None
rights = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(rights)

# The broker of compose.yaml, as Docker 29 inspects it and as LOOK printed it (shortened).
HOST_CONFIG: dict[str, Any] = {
    "CapAdd": ["CAP_CHOWN", "CAP_DAC_OVERRIDE", "CAP_SETGID", "CAP_SETUID"],
    "CapDrop": ["ALL"],
    "ReadonlyRootfs": True,
}
BROKER = """Name:\tmosquitto
Pid:\t1
Uid:\t1883\t1883\t1883\t1883
CapEff:\t0000000000000000
CapBnd:\t00000000000000c3
NoNewPrivs:\t1

"""
SHELL = """Name:\tsh
Pid:\t18
Uid:\t0\t0\t0\t0
CapEff:\t00000000000000c3
CapBnd:\t00000000000000c3
NoNewPrivs:\t1

"""
READ_ONLY = "ROOT\nro,relatime,lowerdir=/a\n"
SEEN = BROKER + SHELL + READ_ONLY
LOG = """chown: /mosquitto/config/acl: Read-only file system
chown: /mosquitto/config: Read-only file system
1798340277: New connection from 127.0.0.1:35444 on port 1883.
"""


def test_the_broker_as_it_runs_is_as_asked():
    assert rights.problems(HOST_CONFIG, SEEN, LOG) == []


@pytest.mark.parametrize(
    ("config", "seen", "log", "expected"),
    [
        ({"CapDrop": ["MKNOD"]}, SEEN, LOG, "it does not drop every capability"),
        ({"CapDrop": None}, SEEN, LOG, "it does not drop every capability"),
        ({"CapAdd": ["SYS_ADMIN"]}, SEEN, LOG, "does not know: SYS_ADMIN"),
        ({"CapAdd": ["CHOWN"]}, SEEN, LOG, "process 18 (sh) has capabilities 0xc3"),
        (
            {},
            SEEN.replace("CapBnd:\t00000000000000c3", "CapBnd:\t00000000a80425fb"),
            LOG,
            "could get capabilities 0xa80425fb",
        ),
        ({}, SEEN.replace("0000000000000000", "0000000000000001"), LOG, "is not root and has"),
        ({}, SEEN.replace("NoNewPrivs:\t1", "NoNewPrivs:\t0"), LOG, "may gain privileges"),
        ({}, SEEN.replace("ro,", "rw,"), LOG, "is mounted rw,"),
        ({"ReadonlyRootfs": False}, SEEN, LOG, "is mounted ro,"),
        ({}, READ_ONLY, LOG, "no process was seen"),
        ({}, SEEN, LOG + "chown: /mosquitto/acl: Operation not permitted\n", "/mosquitto/acl"),
        ({}, SEEN, "Error: EACCES: permission denied, open '/app/data/state.json'\n", "EACCES"),
        ({}, SEEN, "OSError: [Errno 30] Read-only file system: '/x'\n", "Errno 30"),
    ],
)
def test_each_difference_is_named(config, seen, log, expected):
    found = rights.problems({**HOST_CONFIG, **config}, seen, log)
    assert any(expected in problem for problem in found), found


def test_it_knows_every_capability_the_compose_files_add():
    documents = [
        yaml.safe_load((ROOT / name).read_text(encoding="utf-8"))
        for name in ("compose.yaml", "compose.bluetooth.yaml")
    ]
    added = {
        name
        for document in documents
        for service in document["services"].values()
        for name in service.get("cap_add", [])
    }
    assert added == set(rights.BITS)


def test_without_a_container_it_fails():
    assert rights.main([]) != 0
