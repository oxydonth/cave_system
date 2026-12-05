"""The first-run tool's step for the demo's PortaSplit: the Midea integration's manual flow.

Home Assistant's real Midea config flow runs against the simulated PortaSplit on 127.0.0.1, with
the real ``midea-local``: it discovers the unit on UDP port 6445, connects with the token and key,
reads its capabilities and state, as for a unit on the network. Only the entry's own set-up is
replaced, as for the Shelly in ``test_shelly_setup.py``: what it does is the device tests'
business (``tests/devices/test_portasplit.py``). The discovery port is shared by every test
process, so a test holds it only while the tool runs (``cave_sim.testing.midea_discovery``).
"""

from __future__ import annotations

import hashlib
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from cave_sim.clock import ManualClock
from cave_sim.midea.server import Identity, MideaServer
from cave_sim.midea.unit import PortaSplit
from cave_sim.room import Room
from cave_sim.testing import midea_discovery
from tests.bootstrap.conftest import Home, Run
from tools.bootstrap import BootstrapError, MideaUnit, Settings

DEVICE_ID = 151_000_000_000_077  # invented
MAC = "02ca0e000077"  # invented, locally administered
TOKEN = hashlib.sha512(b"wp24 bootstrap token").hexdigest()  # obviously fake
KEY = hashlib.sha256(b"wp24 bootstrap key").hexdigest()


@dataclass
class Unit:
    unit: PortaSplit
    server: MideaServer

    def settings(self, key: str = KEY) -> MideaUnit:
        return MideaUnit(
            device_id=DEVICE_ID,
            host="127.0.0.1",
            port=self.server.port,
            token=TOKEN,
            key=key,
            model="00000Q16",
            subtype=44204,
        )


@pytest.fixture
async def unit(home: Home) -> AsyncIterator[Unit]:
    clock = ManualClock()
    portasplit = PortaSplit(
        clock, Room("bedroom", "Schlafzimmer", 24.0, 50.0), outdoor_temperature=lambda: 28.0
    )
    server = MideaServer(
        portasplit,
        Identity(
            device_id=DEVICE_ID,
            serial_number=f"0000AC00000000Q16{MAC.upper()}000",
            ssid="net_ac_0077",
            subtype=44204,
            mac=bytes.fromhex(MAC),
            token=bytes.fromhex(TOKEN),
            key=bytes.fromhex(KEY),
        ),
    )
    await server.start()
    with (
        patch("homeassistant.components.midea.async_setup_entry", AsyncMock(return_value=None)),
        patch("homeassistant.components.midea.async_unload_entry", AsyncMock(return_value=None)),
    ):
        yield Unit(portasplit, server)
        for entry in home.hass.config_entries.async_entries("midea"):
            await home.hass.config_entries.async_unload(entry.entry_id)
    await server.stop()
    portasplit.stop()


async def run(home: Home, unit: Unit, **changes: Any) -> Run:
    """Run the tool while the unit answers discovery."""
    async with midea_discovery(unit.server, home.hass.async_add_executor_job):
        return await home.run(**changes)


async def test_without_the_setting_no_midea_unit_is_set_up(home: Home) -> None:
    run_ = await home.run()
    assert run_.ok
    assert home.hass.config_entries.async_entries("midea") == []


async def test_the_demos_unit_is_set_up_through_the_manual_flow(home: Home, unit: Unit) -> None:
    result = await run(home, unit, midea=unit.settings())

    assert result.ok, result.output
    assert f"set up the Midea unit at 127.0.0.1:{unit.server.port} (Air Conditioner)" in (
        result.output
    )
    (entry,) = home.hass.config_entries.async_entries("midea")
    assert entry.unique_id == str(DEVICE_ID)
    assert {key: entry.data[key] for key in ("device_id", "ip_address", "port", "protocol")} == {
        "device_id": DEVICE_ID,
        "ip_address": "127.0.0.1",
        "port": unit.server.port,
        "protocol": 3,
    }
    assert (entry.data["token"], entry.data["key"]) == (TOKEN, KEY)
    assert (entry.data["model"], entry.data["subtype"], entry.data["mac"]) == (
        "00000Q16",
        44204,
        MAC,
    )
    assert TOKEN not in result.output
    assert KEY not in result.output
    assert home.hass.config_entries.flow.async_progress_by_handler("midea") == []
    assert unit.unit.commands == []  # setting it up changes nothing at the unit


async def test_a_second_run_finds_the_unit_set_up(
    home: Home, unit: Unit, monkeypatch: pytest.MonkeyPatch
) -> None:
    await run(home, unit, midea=unit.settings())
    (entry,) = home.hass.config_entries.async_entries("midea")

    # Without the entry's data (Home Assistant's storage file, which this in-process Home
    # Assistant does not write), the flow itself finds the unit set up and aborts.
    again = await run(home, unit, midea=unit.settings())
    assert again.ok, again.output
    assert f"the Midea unit at 127.0.0.1:{unit.server.port} is set up\n" in again.output

    monkeypatch.setattr(
        "tools.bootstrap.Bootstrap.stored_entry_data",
        lambda self, entry_id: dict(entry.data) if entry_id == entry.entry_id else None,
    )
    third = await home.run(midea=unit.settings())  # no flow, so no discovery needed
    assert third.ok, third.output
    assert (
        f"the Midea unit at 127.0.0.1:{unit.server.port} is set up (Air Conditioner)"
        in third.output
    )
    assert third.last_line == "bootstrap: done, nothing to change"
    assert len(home.hass.config_entries.async_entries("midea")) == 1


async def test_a_wrong_key_stops_the_run_and_is_never_printed(home: Home, unit: Unit) -> None:
    wrong = "00" * 32
    result = await run(home, unit, midea=unit.settings(key=wrong))
    assert result.code == 1
    assert f"the Midea unit at 127.0.0.1:{unit.server.port} could not be set up" in result.error
    assert "device_auth_failed" in result.error
    assert wrong not in result.output
    assert home.hass.config_entries.async_entries("midea") == []
    assert home.hass.config_entries.flow.async_progress_by_handler("midea") == []


async def test_a_unit_that_does_not_answer_stops_the_run(home: Home, unit: Unit) -> None:
    unit.unit.set_network("silent")
    result = await run(home, unit, midea=unit.settings())
    assert result.code == 1
    assert "invalid_device_ip" in result.error
    assert home.hass.config_entries.flow.async_progress_by_handler("midea") == []


def test_the_midea_setting_is_read_and_checked() -> None:
    base = {
        "owner_name": "Max",
        "owner_user": "max",
        "owner_password": "x",
        "time_zone": "Europe/Berlin",
        "mqtt_host": "127.0.0.1",
        "mqtt_user": "cave",
        "mqtt_password": "y",
    }
    assert Settings.from_json(base).midea is None
    raw = {"device_id": DEVICE_ID, "host": "127.0.0.1", "token": TOKEN, "key": KEY}
    settings = Settings.from_json({**base, "midea": raw})
    assert settings.midea == MideaUnit(DEVICE_ID, "127.0.0.1", TOKEN, KEY, 6444, "Unknown", 0)
    assert TOKEN in settings.secrets
    assert KEY in settings.secrets
    for wrong in (
        {**raw, "token": TOKEN[:-2]},
        {**raw, "key": "zz" * 32},
        {**raw, "device_id": "1"},
        {**raw, "port": 0},
        {**raw, "protocol": 3},
        {key: value for key, value in raw.items() if key != "host"},
    ):
        with pytest.raises(BootstrapError, match="setting 'midea'"):
            Settings.from_json({**base, "midea": wrong})
