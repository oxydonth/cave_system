"""Fixtures for the tests of Home Assistant's own ``ring`` integration (work package 115).

The integration and its libraries are the installed ones. Played are Ring's servers (``cloud.py``)
and Google's push service (``push.py``). Three guards hold for every test, whatever the code under
test swallows: nothing outside this machine is asked for, no request reaches the cloud that it does
not know, and no program is started but the ``/bin/false`` that ``ffmpeg_bin`` names.
"""

from __future__ import annotations

import os
import socket
import subprocess
from collections.abc import AsyncGenerator, Iterator
from pathlib import Path
from typing import Any, NoReturn

import aiodns
import aiohttp
import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import aiohttp_client

import custom_components.cave_heating  # noqa: F401  (import-time side effect, see CLAUDE.md)
from tests.ring import cloud as played
from tests.ring.push import Google
from tests.ring.rig import Ring

#: ``ffmpeg_bin`` in homeassistant/configuration.yaml (rule C9), and where a Mac has the same.
NOTHING = "/bin/false"
NOTHING_ON_A_MAC = "/usr/bin/false"

HERE = (None, "", "localhost", "127.0.0.1")

#: Every way of ``socket`` and of aiodns to ask for a name or an address.
LOOK_UPS = ("getaddrinfo", "gethostbyname", "gethostbyname_ex", "gethostbyaddr", "getnameinfo")
RESOLVER_LOOK_UPS = (
    "getaddrinfo",
    "gethostbyname",
    "gethostbyaddr",
    "getnameinfo",
    "query",
    "query_dns",
)


@pytest.fixture(scope="session")
def certificate(tmp_path_factory: pytest.TempPathFactory) -> played.Certificate:
    return played.certificate(tmp_path_factory.mktemp("cloud"))


@pytest.fixture(autouse=True)
def strangers(socket_enabled: None, monkeypatch: pytest.MonkeyPatch) -> Iterator[list[str]]:
    """What the test tried to reach outside this machine: the test fails for it at its end.

    Names are looked up through the system (``socket``) or, by aiohttp where aiodns is installed,
    past it: a session that is not Home Assistant's own does that too."""
    found: list[str] = []

    def refuse(what: str) -> NoReturn:
        found.append(what)
        raise OSError("no test reaches the network")

    def guard_address(name: str) -> None:
        real = getattr(socket.socket, name)

        def guarded(self: socket.socket, *args: Any) -> Any:
            # The address is the last argument, also of sendto(data, flags, address); sendmsg on a
            # socket that is connected has none.
            unnamed = name == "sendmsg" and len(args) < 4
            network = self.family in (socket.AF_INET, socket.AF_INET6)
            if network and not unnamed and args[-1][0] != "127.0.0.1":
                refuse(f"{name} {args[-1]}")
            return real(self, *args)

        monkeypatch.setattr(socket.socket, name, guarded)

    def guard_look_up(name: str) -> None:
        real = getattr(socket, name)

        def guarded(host: Any, *args: Any, **kwargs: Any) -> Any:
            if (host[0] if isinstance(host, tuple) else host) not in HERE:
                refuse(f"{name} {host}")
            return real(host, *args, **kwargs)

        monkeypatch.setattr(socket, name, guarded)

    def guard_resolver(name: str) -> None:
        def guarded(_self: aiodns.DNSResolver, host: Any, *_args: Any, **_options: Any) -> NoReturn:
            refuse(f"aiodns {host}")

        monkeypatch.setattr(aiodns.DNSResolver, name, guarded)

    for name in ("connect", "connect_ex", "sendto", "sendmsg"):
        guard_address(name)
    for name in LOOK_UPS:
        guard_look_up(name)
    for name in RESOLVER_LOOK_UPS:
        guard_resolver(name)
    yield found
    assert found == []


@pytest.fixture(autouse=True)
def programs(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[list[str]]]:
    """Every program that was started or tried: only the one that does nothing (rule C9)."""
    found: list[list[str]] = []
    real = subprocess.Popen

    class Recorded(real):  # type: ignore[misc, valid-type]
        def __init__(self, args: Any, *more: Any, **options: Any) -> None:
            program = [args] if isinstance(args, str) else [str(part) for part in args]
            found.append(program)
            if program[0] == NOTHING and not Path(NOTHING).exists():
                args = [NOTHING_ON_A_MAC, *program[1:]]
            super().__init__(args, *more, **options)

    def system(command: str) -> int:
        found.append([command])
        return 1

    monkeypatch.setattr(subprocess, "Popen", Recorded)
    monkeypatch.setattr(os, "system", system)
    yield found
    assert {program[0] for program in found} <= {NOTHING}


@pytest.fixture(autouse=True)
def _custom_integrations(
    strangers: list[str], programs: list[list[str]], enable_custom_integrations: None
) -> None:
    """As in ``tests/cave_heating/conftest.py``. The guards are asked for first, so that they
    outlast Home Assistant."""


@pytest.fixture
def hass_config_dir(tmp_path: Path) -> str:
    return str(tmp_path)


@pytest.fixture
def expected_lingering_timers() -> bool:
    """The automations' waits and Home Assistant's retry of an entry may outlive the test."""
    return True


@pytest.fixture
async def ring(
    hass: HomeAssistant,
    certificate: played.Certificate,
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
) -> AsyncGenerator[Ring]:
    """The played cloud and push service, and Home Assistant led to them. ``await ring.start()``
    sets the integration up."""
    cloud = played.Cloud()
    google = Google()
    trusted = certificate.client()
    monkeypatch.setattr(aiohttp_client, "_async_make_resolver", lambda _hass: cloud.names)
    monkeypatch.setattr(aiohttp_client.ssl_util, "client_context", lambda *_args: trusted)
    ask = aiohttp.ClientSession._request

    async def counted(self: aiohttp.ClientSession, *args: Any, **options: Any) -> Any:
        cloud.asking += 1
        try:
            return await ask(self, *args, **options)
        finally:
            cloud.asking -= 1

    monkeypatch.setattr(aiohttp.ClientSession, "_request", counted)
    monkeypatch.setattr("ring_doorbell.listen.eventlistener.RingFcmPushClient", google.receiver())
    freezer = request.getfixturevalue("freezer") if "freezer" in request.fixturenames else None
    rig = Ring(hass, cloud, google, freezer)
    try:
        await cloud.start(certificate)
        await rig.prepare()
        yield rig
        await rig.stop()
    finally:
        await cloud.stop()
    assert cloud.names.strangers == []
    assert cloud.unknown == []
