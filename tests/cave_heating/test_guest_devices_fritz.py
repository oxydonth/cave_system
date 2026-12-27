"""The question about a new phone with Home Assistant's own ``fritz`` integration (work package
103, step 3, rule G14): its coordinator, ``device_tracker`` and ``sensor`` modules of the installed
release run as they are; only the library ``fritzconnection`` and the box's answers are played. A
release that registers a client's entities differently is noticed here. Every name and address is
invented.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import timedelta
from typing import Any
from unittest.mock import patch

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from tests.cave_heating.fakes import FakeHome
from tests.cave_heating.test_guest_devices_ha import ask, asked, one
from tests.cave_heating.test_guest_mode_ha import MIN, T0, Notes, started

BOX = "02:00:00:00:00:01"
CLIENT = "02:00:00:AA:BB:01"
NAME = "Zebulons-phone"


@pytest.fixture(autouse=True)
async def berlin(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(T0)


@pytest.fixture
def notes(hass: HomeAssistant) -> Notes:
    return Notes(hass)


class Box:
    """What a FRITZ!Box with mesh answers."""

    def __init__(self) -> None:
        self.clients: list[str] = []
        #: The host names that differ from ``NAME``.
        self.names: dict[str, str] = {}

    def hosts(self) -> list[dict[str, Any]]:
        return [
            {
                "MACAddress": mac,
                "HostName": self.names.get(mac, NAME),
                "Active": True,
                "IPAddress": "192.0.2.77",
                "X_AVM-DE_WANAccess": "granted",
            }
            for mac in self.clients
        ]

    def topology(self) -> dict[str, Any]:
        link = {
            "state": "CONNECTED",
            "node_interface_1_uid": "ni-1",
            "rx_rcpi": 180,
            "cur_data_rate_tx": 1000,
            "cur_data_rate_rx": 1000,
            "max_data_rate_tx": 2000,
            "max_data_rate_rx": 2000,
        }
        box = {
            "is_meshed": True,
            "device_name": "fritz.box",
            "mesh_role": "master",
            "node_interfaces": [
                {
                    "uid": "ni-1",
                    "mac_address": BOX,
                    "type": "WLAN",
                    "name": "AP:2G:0",
                    "op_mode": "AP",
                    "ssid": "home",
                }
            ],
        }
        clients = [
            {
                "is_meshed": False,
                "node_interfaces": [{"mac_address": mac, "node_links": [link]}],
            }
            for mac in self.clients
        ]
        return {"nodes": [box, *clients]}


class Connection:
    services: dict[str, Any] = {}

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        pass

    def clear_cache(self) -> None:
        pass

    def call_action(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return {}


class Status:
    has_wan_support = False
    has_wan_enabled = False
    device_has_mesh_support = True
    connection_service = None
    device_uptime = 1000

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        pass

    def get_device_info(self) -> Any:
        class Info:
            serial_number = BOX.replace(":", "")
            model_name = "FRITZ!Box 7590"
            software_version = "7.57"

        return Info()

    def get_default_connection_service(self) -> Any:
        class Service:
            connection_service = ""

        return Service()

    def get_monitor_data(self) -> dict[str, Any]:
        return {}

    def get_cpu_temperatures(self) -> list[int]:
        return []


@pytest.fixture
def box() -> Iterator[Box]:
    played = Box()

    class Hosts:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def get_hosts_attributes(self) -> list[dict[str, Any]]:
            return played.hosts()

        def get_mesh_topology(self) -> dict[str, Any]:
            return played.topology()

    class GuestWifi:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def get_info(self) -> dict[str, Any]:
            return {}

    base = "homeassistant.components.fritz"
    with (
        patch(f"{base}.coordinator.FritzConnectionCached", Connection),
        patch(f"{base}.coordinator.FritzHosts", Hosts),
        patch(f"{base}.coordinator.FritzStatus", Status),
        patch(f"{base}.coordinator.FritzGuestWLAN", GuestWifi),
        patch(f"{base}.coordinator.FritzCall"),
        patch(f"{base}.PLATFORMS", [Platform.DEVICE_TRACKER, Platform.SENSOR]),
    ):
        yield played


async def fritz(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain="fritz",
        data={"host": "fritz.box", "port": 49000, "username": "u", "password": "p", "ssl": False},
        created_at=T0 - timedelta(days=30),
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def joins(hass: HomeAssistant, box: Box, entry: MockConfigEntry, *clients: str) -> None:
    box.clients.extend(clients)
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()


async def test_a_new_client_of_a_box_with_mesh_is_asked_about(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    box: Box,
) -> None:
    await started(home, ask())
    entry = await fritz(hass)
    await joins(hass, box, entry, CLIENT)

    devices = dr.async_get(hass).async_get_devices(
        connections={(dr.CONNECTION_NETWORK_MAC, dr.format_mac(CLIENT))}
    )
    (device,) = devices
    entities = er.async_entries_for_device(
        er.async_get(hass), device.id, include_disabled_entities=True
    )
    # What the release registers for a mesh client: trackers and its link sensors, all disabled.
    assert {item.domain for item in entities} == {"device_tracker", "sensor"}
    assert all(item.disabled for item in entities)

    await home.advance(freezer, 11 * MIN)
    assert asked(notes) == [one(NAME)]
    assert entry.runtime_data.last_update_success
    await hass.config_entries.async_unload(entry.entry_id)


# One refresh of the box lists them all, so their devices are registered before any tracker.
PHONE_CLIENT = "02:00:00:AA:BB:02"
CAMERA = "00:00:5E:00:53:01"
PLUG = "00:00:5E:00:53:02"
LAPTOP = "02:00:00:AA:BB:03"
NAMELESS = "02:00:00:AA:BB:04"


async def test_of_what_a_box_lists_only_the_phones_are_asked_about(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    box: Box,
) -> None:
    await started(home, ask())
    entry = await fritz(hass)
    box.names = {
        CAMERA: "PC-00-00-5E-00-53-01",
        PLUG: "shellyplugsg3-00005e005302",
        LAPTOP: "Quirins-MacBook",
        PHONE_CLIENT: "Pixel-9a",
        NAMELESS: "PC-02-00-00-AA-BB-04",
    }
    await joins(hass, box, entry, CAMERA, PLUG, LAPTOP, PHONE_CLIENT, NAMELESS)
    await home.advance(freezer, 11 * MIN)
    assert asked(notes) == [
        "New phones (Pixel-9a and 1 more) are on the Wi-Fi. Is a guest staying?"
    ]
    await hass.config_entries.async_unload(entry.entry_id)


async def test_two_new_ones_of_one_name_at_once_are_one_phone(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    box: Box,
) -> None:
    """The first one's tracker is not held back by the second, whose tracker comes after it."""
    await started(home, ask())
    entry = await fritz(hass)
    await joins(hass, box, entry, CLIENT, PHONE_CLIENT)
    await home.advance(freezer, 11 * MIN)
    assert asked(notes) == [one(NAME)]
    await hass.config_entries.async_unload(entry.entry_id)


async def test_a_phone_the_box_knows_with_another_address_is_not_asked_about_again(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    box: Box,
) -> None:
    box.clients = [CLIENT]  # the box lists it before guest mode asks
    entry = await fritz(hass)
    await started(home, ask())
    await joins(hass, box, entry, PHONE_CLIENT)
    await home.advance(freezer, 11 * MIN)
    assert asked(notes) == []
    await hass.config_entries.async_unload(entry.entry_id)


async def test_a_box_and_a_repeater_that_list_a_new_phone_at_once_ask_once(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    box: Box,
) -> None:
    """Two entries of ``fritz``: a device for each, one tracker between them."""
    await started(home, ask())
    entries = [await fritz(hass), await fritz(hass)]
    box.clients.append(CLIENT)
    for entry in entries:
        await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    devices = dr.async_get(hass).async_get_devices(
        connections={(dr.CONNECTION_NETWORK_MAC, dr.format_mac(CLIENT))}
    )
    assert len(devices) == 2
    await home.advance(freezer, timedelta(days=2))
    assert asked(notes) == [one(NAME)]
    for entry in entries:
        await hass.config_entries.async_unload(entry.entry_id)
