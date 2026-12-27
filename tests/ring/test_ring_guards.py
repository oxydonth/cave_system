"""The guards of ``conftest.py`` see what they are there for: a request that leaves this machine and
a program that is started, also where the code that made it swallows the error."""

from __future__ import annotations

import asyncio
import os
import socket
from typing import Any

import aiodns
import aiohttp
import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from tests.ring.cloud import API
from tests.ring.rig import Ring


async def test_a_name_that_is_not_rings_is_refused_and_kept(
    hass: HomeAssistant, ring: Ring
) -> None:
    with pytest.raises(aiohttp.ClientError):
        await async_get_clientsession(hass).get("https://elsewhere.example.invalid/")

    assert ring.cloud.names.strangers == ["elsewhere.example.invalid"]
    ring.cloud.names.strangers.clear()


async def test_a_request_the_played_cloud_does_not_know_is_kept(
    hass: HomeAssistant, ring: Ring
) -> None:
    token = ring.cloud.new_token()["access_token"]
    answer = await async_get_clientsession(hass).post(
        f"https://{API}/clients_api/doorbots/1/siren_on",
        headers={"Authorization": f"Bearer {token}", "hardware_id": "invented"},
    )

    assert answer.status == 404
    assert ring.cloud.unknown == [f"POST {API}/clients_api/doorbots/1/siren_on"]
    ring.cloud.unknown.clear()


async def test_a_connection_and_a_look_up_past_home_assistants_session_are_kept(
    strangers: list[str],
) -> None:
    with pytest.raises(OSError, match="no test reaches the network"):
        await asyncio.open_connection("192.0.2.1", 5228)
    with pytest.raises(OSError, match="no test reaches the network"):
        socket.getaddrinfo("mtalk.google.com", 5228)

    assert strangers == ["connect ('192.0.2.1', 5228)", "getaddrinfo mtalk.google.com"]
    strangers.clear()


async def test_a_session_that_is_not_home_assistants_is_kept_too(strangers: list[str]) -> None:
    """The library makes one of its own when it is given none; aiohttp then asks by aiodns."""
    async with aiohttp.ClientSession() as session:
        with pytest.raises(aiohttp.ClientError):
            await session.get(f"https://{API}/")

    assert set(strangers) == {f"aiodns {API}"}
    strangers.clear()


def test_the_other_ways_out_are_kept(strangers: list[str]) -> None:
    address = ("192.0.2.1", 53)
    with (
        socket.socket(socket.AF_INET, socket.SOCK_STREAM) as stream,
        pytest.raises(OSError, match="no test reaches the network"),
    ):
        stream.connect_ex(address)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as datagram:
        with pytest.raises(OSError, match="no test reaches the network"):
            datagram.sendto(b"?", address)
        with pytest.raises(OSError, match="no test reaches the network"):
            datagram.sendto(b"?", 0, address)
        with pytest.raises(OSError, match="no test reaches the network"):
            datagram.sendmsg([b"?"], [], 0, address)

    assert strangers == [
        f"connect_ex {address}",
        f"sendto {address}",
        f"sendto {address}",
        f"sendmsg {address}",
    ]
    strangers.clear()


ELSEWHERE = ("192.0.2.1", 443)


@pytest.mark.parametrize(
    ("way", "asked"),
    [
        ("getaddrinfo", ("elsewhere.example.invalid", 443)),
        ("gethostbyname", ("elsewhere.example.invalid",)),
        ("gethostbyname_ex", ("elsewhere.example.invalid",)),
        ("gethostbyaddr", ("192.0.2.1",)),
        ("getnameinfo", (ELSEWHERE, 0)),
    ],
)
def test_every_look_up_of_the_system_is_kept(
    strangers: list[str], way: str, asked: tuple[Any, ...]
) -> None:
    with pytest.raises(OSError, match="no test reaches the network"):
        getattr(socket, way)(*asked)

    assert strangers == [f"{way} {asked[0]}"]
    strangers.clear()


@pytest.mark.parametrize(
    ("way", "asked"),
    [
        ("getaddrinfo", ("elsewhere.example.invalid",)),
        ("gethostbyname", ("elsewhere.example.invalid", socket.AF_INET)),
        ("gethostbyaddr", ("192.0.2.1",)),
        ("getnameinfo", (ELSEWHERE,)),
        ("query", ("elsewhere.example.invalid", "A")),
        ("query_dns", ("elsewhere.example.invalid", "A")),
    ],
)
async def test_every_look_up_past_the_system_is_kept(
    strangers: list[str], way: str, asked: tuple[Any, ...]
) -> None:
    resolver = aiodns.DNSResolver()
    with pytest.raises(OSError, match="no test reaches the network"):
        await getattr(resolver, way)(*asked)

    assert strangers == [f"aiodns {asked[0]}"]
    strangers.clear()


def test_a_command_of_the_shell_is_kept_and_not_run(programs: list[list[str]]) -> None:
    os.system("invented-program -version")  # noqa: S605

    assert programs == [["invented-program -version"]]
    programs.clear()


async def test_a_program_that_is_started_is_kept(programs: list[list[str]]) -> None:
    process = await asyncio.create_subprocess_exec("/usr/bin/true", "-version")
    await process.wait()

    assert programs == [["/usr/bin/true", "-version"]]
    programs.clear()
