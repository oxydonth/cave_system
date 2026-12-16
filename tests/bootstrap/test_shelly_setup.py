"""The first-run tool's step for the demo's Shellies: each through the Shelly config flow.

Home Assistant's real Shelly config flow runs against the simulated Shelly 1 Gen4 of the garage
door and the simulated Shelly Plug M Gen3 of a lamp on 127.0.0.1, with the real ``aioshelly``: it
reads ``/shelly``, connects to the device's RPC WebSocket and initialises it, as for a device on
the network. Only the entry's own set-up is replaced, as for the FRITZ! integrations in
``conftest.py``: what it does is the device tests' business (``tests/devices/test_garage_door.py``,
``tests/devices/test_shelly_plug.py``).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from aiohttp import web

from cave_sim.clock import ManualClock
from cave_sim.shelly import server
from cave_sim.shelly.device import ShellyOne, ShellySettings
from cave_sim.shelly.door import GarageDoor
from cave_sim.shelly.plug import PlugSettings, ShellyPlugM
from tests.bootstrap.conftest import Home
from tools.bootstrap import BootstrapError, Settings, ShellyDevice

MAC = "02CA0E000077"  # invented, locally administered
PLUG_MAC = "02CA0E000078"
DEVICE_PASSWORD = "shelly-pass-for-tests"


@dataclass
class Shelly:
    device: ShellyOne
    port: int
    plug: ShellyPlugM
    plug_port: int

    def settings(self, password: str | None = None) -> tuple[ShellyDevice, ...]:
        return (ShellyDevice("127.0.0.1", self.port, password),)

    def with_plug(self) -> tuple[ShellyDevice, ...]:
        return (*self.settings(), ShellyDevice("127.0.0.1", self.plug_port))


@pytest.fixture
async def shelly(
    home: Home, mock_bluetooth: None, mock_async_zeroconf: Any
) -> AsyncIterator[Shelly]:
    clock = ManualClock()
    device = ShellyOne(
        clock,
        GarageDoor(clock),
        mac=MAC,
        name="Garage",
        settings=ShellySettings(in_mode="detached", initial_state="off", auto_off=True),
    )
    plug = ShellyPlugM(
        clock, mac=PLUG_MAC, name="Wohnzimmer Lampe", settings=PlugSettings("restore_last")
    )
    runners = [web.AppRunner(server.create_app(simulated)) for simulated in (device, plug)]
    for runner in runners:
        await runner.setup()
        await web.TCPSite(runner, "127.0.0.1", 0).start()
    with (
        patch("homeassistant.components.shelly.async_setup_entry", AsyncMock(return_value=None)),
        patch("homeassistant.components.shelly.async_unload_entry", AsyncMock(return_value=None)),
    ):
        yield Shelly(device, runners[0].addresses[0][1], plug, runners[1].addresses[0][1])
        for entry in home.hass.config_entries.async_entries("shelly"):
            await home.hass.config_entries.async_unload(entry.entry_id)
    for runner in runners:
        await runner.cleanup()


async def test_without_the_setting_no_shelly_is_set_up(home: Home) -> None:
    run = await home.run()
    assert run.ok, run.output
    assert home.hass.config_entries.async_entries("shelly") == []
    assert "Shelly" not in run.output


async def test_the_demos_shelly_is_set_up_through_its_config_flow(
    home: Home, shelly: Shelly
) -> None:
    run = await home.run(shellies=shelly.settings())
    assert run.ok, run.output
    assert f"set up the Shelly at 127.0.0.1:{shelly.port} (Garage)" in run.output

    (entry,) = home.hass.config_entries.async_entries("shelly")
    assert entry.unique_id == MAC
    assert entry.title == "Garage"
    assert entry.data == {
        "host": "127.0.0.1",
        "port": shelly.port,
        "sleep_period": 0,
        "model": "S4SW-001X16EU",
        "gen": 4,
    }
    assert home.hass.config_entries.flow.async_progress_by_handler("shelly") == []


async def test_a_second_run_finds_the_shelly_set_up(
    home: Home, shelly: Shelly, monkeypatch: pytest.MonkeyPatch
) -> None:
    await home.run(shellies=shelly.settings())
    (entry,) = home.hass.config_entries.async_entries("shelly")
    # The tool reads an entry's data from Home Assistant's storage file, which this in-process
    # Home Assistant does not write; the entry's own data stands in for it.
    monkeypatch.setattr(
        "tools.bootstrap.Bootstrap.stored_entry_data",
        lambda self, entry_id: dict(entry.data) if entry_id == entry.entry_id else None,
    )

    again = await home.run(shellies=shelly.settings())
    assert again.ok, again.output
    assert f"the Shelly at 127.0.0.1:{shelly.port} is set up (Garage)" in again.output
    assert again.last_line == "bootstrap: done, nothing to change"
    assert len(home.hass.config_entries.async_entries("shelly")) == 1


async def test_a_shelly_with_a_password_is_given_it_and_the_password_is_never_printed(
    home: Home, shelly: Shelly
) -> None:
    shelly.device.set_password(DEVICE_PASSWORD)

    run = await home.run(shellies=shelly.settings(DEVICE_PASSWORD))
    assert run.ok, run.output
    (entry,) = home.hass.config_entries.async_entries("shelly")
    assert entry.data["password"] == DEVICE_PASSWORD
    assert entry.data["username"] == "admin"
    assert DEVICE_PASSWORD not in run.output


@pytest.mark.parametrize("password", [None, "wrong"])
async def test_a_shelly_that_refuses_stops_the_run_and_leaves_no_flow(
    home: Home, shelly: Shelly, password: str | None
) -> None:
    shelly.device.set_password(DEVICE_PASSWORD)

    run = await home.run(shellies=shelly.settings(password))
    assert run.code == 1
    assert f"the Shelly at 127.0.0.1:{shelly.port} could not be set up" in run.error
    assert home.hass.config_entries.async_entries("shelly") == []
    assert home.hass.config_entries.flow.async_progress_by_handler("shelly") == []


async def test_a_shelly_that_cannot_be_reached_stops_the_run(home: Home, shelly: Shelly) -> None:
    shelly.device.set_wifi(False)
    run = await home.run(shellies=shelly.settings())
    assert run.code == 1
    assert "cannot_connect" in run.error
    assert home.hass.config_entries.flow.async_progress_by_handler("shelly") == []


async def test_the_garage_door_and_a_plug_are_set_up_each_with_its_entry(
    home: Home, shelly: Shelly, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = await home.run(shellies=shelly.with_plug())
    assert run.ok, run.output
    assert f"set up the Shelly at 127.0.0.1:{shelly.port} (Garage)" in run.output
    assert f"set up the Shelly at 127.0.0.1:{shelly.plug_port} (Wohnzimmer Lampe)" in run.output
    entries = {entry.unique_id: entry for entry in home.hass.config_entries.async_entries("shelly")}
    assert set(entries) == {MAC, PLUG_MAC}
    assert entries[PLUG_MAC].data == {
        "host": "127.0.0.1",
        "port": shelly.plug_port,
        "sleep_period": 0,
        "model": "S3PL-30110EU",
        "gen": 3,
    }

    # A second run finds both set up and changes nothing (see the test above for the storage).
    monkeypatch.setattr(
        "tools.bootstrap.Bootstrap.stored_entry_data",
        lambda self, entry_id: next(
            (dict(e.data) for e in entries.values() if e.entry_id == entry_id), None
        ),
    )
    again = await home.run(shellies=shelly.with_plug())
    assert again.ok, again.output
    assert f"the Shelly at 127.0.0.1:{shelly.plug_port} is set up" in again.output
    assert again.last_line == "bootstrap: done, nothing to change"
    assert len(home.hass.config_entries.async_entries("shelly")) == 2


async def test_a_plug_that_cannot_be_reached_stops_the_run_after_the_garage_door(
    home: Home, shelly: Shelly
) -> None:
    shelly.plug.set_wifi(False)
    run = await home.run(shellies=shelly.with_plug())
    assert run.code == 1
    assert f"the Shelly at 127.0.0.1:{shelly.plug_port} could not be set up" in run.error
    (entry,) = home.hass.config_entries.async_entries("shelly")
    assert entry.unique_id == MAC


def test_the_shelly_setting_is_read_and_checked() -> None:
    base = {
        "owner_name": "Max",
        "owner_user": "max",
        "owner_password": "x",
        "time_zone": "Europe/Berlin",
        "mqtt_host": "127.0.0.1",
        "mqtt_user": "cave",
        "mqtt_password": "y",
    }
    assert Settings.from_json(base).shellies == ()
    settings = Settings.from_json({**base, "shelly": {"host": "127.0.0.1", "port": 8482}})
    assert settings.shellies == (ShellyDevice("127.0.0.1", 8482, None),)
    with_password = Settings.from_json({**base, "shelly": {"host": "h", "password": "z"}})
    assert with_password.shellies == (ShellyDevice("h", 80, "z"),)
    assert "z" in with_password.secrets
    # The demo's: the garage door and the two lamps, in this order.
    demo = Settings.from_json(
        {
            **base,
            "shelly": [
                {"host": "127.0.0.1", "port": 8482},
                {"host": "127.0.0.1", "port": 8483},
                {"host": "127.0.0.1", "port": 8484, "password": "w"},
            ],
        }
    )
    assert demo.shellies == (
        ShellyDevice("127.0.0.1", 8482),
        ShellyDevice("127.0.0.1", 8483),
        ShellyDevice("127.0.0.1", 8484, "w"),
    )
    assert "w" in demo.secrets
    for wrong in (
        {"port": 80},
        {"host": "h", "port": "80"},
        {"host": "h", "user": "admin"},
        [],
        [{"host": "h"}, {"port": 80}],
        [{"host": "h", "port": 80}, {"host": "h"}],  # the same device twice
        "127.0.0.1:8482",
    ):
        with pytest.raises(BootstrapError, match="setting 'shelly'"):
            Settings.from_json({**base, "shelly": wrong})
