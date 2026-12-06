"""The control API's allocator endpoints (work package 30), on the demo home."""

import asyncio
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from aiohttp import web

from cave_sim import control_api
from cave_sim.clock import ManualClock
from cave_sim.home import load_home
from cave_sim.mqtt import InMemoryBroker
from cave_sim.runtime import SimulatedHome
from cave_sim.testing import DEMO_HOME
from tests.sim.test_control_api import Api

BERLIN = ZoneInfo("Europe/Berlin")
OURS = "90000004"  # the demo hall's allocator (sim/demo/home.yaml)
NOW = datetime(2026, 3, 1, 11, tzinfo=UTC)


@pytest.fixture
async def api(socket_enabled: None) -> AsyncGenerator[Api]:
    broker = InMemoryBroker()
    home = SimulatedHome(
        load_home(DEMO_HOME),
        ManualClock(NOW.timestamp()),
        broker.client("sim"),
        fritz_username="u",
        fritz_password="p",
        tz=BERLIN,
    )
    home.start()
    runner = web.AppRunner(control_api.create_app(home))
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", 0).start()
    client = Api(home, broker, f"http://127.0.0.1:{runner.addresses[0][1]}")
    yield client
    await client.session.close()
    await runner.cleanup()


def ours(state: dict[str, Any]) -> dict[str, Any]:
    (found,) = [a for a in state["allocators"] if a["serial"] == OURS]
    return found


async def test_the_allocators_and_what_their_displays_show(api: Api) -> None:
    status, state = await api.get("/api/allocators")

    assert status == 200
    assert state["interval"] == 450
    assert [a["serial"] for a in state["allocators"]] == [OURS]
    hall = ours(state)
    assert hall["encrypted"] is True
    assert hall["neighbour"] is False
    assert hall["manufacturer"] == "QDS"
    # Installed on 1 January 2026, 12 units a day in January scaled by the season: by 1 March
    # it has counted, and its period has not ended yet.
    assert hall["current"] > 0
    assert hall["reference_date"] is None
    assert hall["month_date"] == "2026-02-28"
    assert [(n["serial"], n["manufacturer"], n["neighbour"]) for n in state["neighbours"]] == [
        ("91000001", "QDS", True),
        (OURS, "LSE", True),
    ]
    assert "key" not in str(state)
    assert (await api.get("/api/state"))[1]["allocators"] == state


async def test_units_added_and_the_key_changed(api: Api) -> None:
    before = ours((await api.get("/api/allocators"))[1])

    status, state = await api.post(f"/api/allocators/{OURS}", {"add_units": 5})
    assert status == 200
    assert ours(state)["current"] == before["current"] + 5

    _, state = await api.post(f"/api/allocators/{OURS}", {"key": None})
    assert ours(state)["encrypted"] is False
    _, state = await api.post(f"/api/allocators/{OURS}", {"key": "00" * 16, "add_units": 0})
    assert ours(state)["encrypted"] is True
    assert ours(state)["current"] == before["current"] + 5


async def readline(stream: Any) -> str:
    line: bytes = await asyncio.wait_for(stream.content.readline(), 5)
    return line.decode().rstrip("\n")


async def test_the_stream_starts_with_one_round_and_carries_every_telegram_sent(api: Api) -> None:
    async with api.session.get(api.url + "/api/wmbus/rtlwmbus") as stream:
        assert stream.status == 200
        first = [await readline(stream) for _ in range(3)]
        # rtl_wmbus's lines: C1, then the serial number in the seventh field, then the frame.
        assert [line.split(";")[6] for line in first] == [OURS, "91000001", OURS]
        assert all(line.startswith("C1;1;1;") for line in first)
        assert ";0x" in first[0]

        status, state = await api.post("/api/allocators/send", {"serial": OURS})
        assert status == 200
        again = await readline(stream)
        assert again.split(";")[6] == OURS
        # The access number (byte 11 of the frame) counts on.
        assert int(again.split(";0x")[1][22:24], 16) == int(first[0].split(";0x")[1][22:24], 16) + 1
        assert ours(state)["telegrams_sent"] == 2

        await api.post("/api/allocators/send", {})
        assert [(await readline(stream)).split(";")[6] for _ in range(3)] == [
            OURS,
            "91000001",
            OURS,
        ]

        # The interval's round reaches the stream too.
        api.home.allocators.clock.advance(450)  # type: ignore[union-attr]
        assert (await readline(stream)).split(";")[6] == OURS


@pytest.mark.parametrize(
    ("path", "body", "status"),
    [
        (f"/api/allocators/{OURS}", {"add_units": -1}, 400),
        (f"/api/allocators/{OURS}", {"add_units": "many"}, 400),
        (f"/api/allocators/{OURS}", {"key": "xyz"}, 400),
        (f"/api/allocators/{OURS}", {"key": "0" * 31}, 400),
        (f"/api/allocators/{OURS}", {}, 400),
        (f"/api/allocators/{OURS}", {"colour": "red"}, 400),
        ("/api/allocators/91000001", {"add_units": 1}, 404),  # a neighbour is not ours
        ("/api/allocators/12345678", {"add_units": 1}, 404),
        ("/api/allocators/send", {"serial": "12345678"}, 404),
        ("/api/allocators/send", {"everything": True}, 400),
    ],
)
async def test_invalid_allocator_requests(api: Api, path: str, body: Any, status: int) -> None:
    actual, response = await api.post(path, body)
    assert actual == status
    assert "error" in response
