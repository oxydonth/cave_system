"""A new phone on the Wi-Fi asks whether a guest stays (work package 103, step 3, rules G13 to
G17, concept section 5.19): the controller, real registries and a played router integration that
does what ``fritz`` does: a device for each client, known by its network address only, and a
``device_tracker`` of the real class for it, which Home Assistant creates disabled. Every date is
synthetic, in 2030, in Europe/Berlin; every name and address is invented.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.device_tracker import ScannerEntity
from homeassistant.const import (
    EVENT_CALL_SERVICE,
    EVENT_HOMEASSISTANT_STOP,
    EVENT_STATE_CHANGED,
)
from homeassistant.core import CoreState, Event, HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry, MockEntityPlatform

from custom_components.cave_heating.const import STORAGE_KEY
from custom_components.cave_heating.diagnostics import async_get_config_entry_diagnostics
from custom_components.cave_heating.language import SETTING
from tests.cave_heating.fakes import FakeHome
from tests.cave_heating.test_guest_mode_ha import (
    HOUR,
    MIN,
    T0,
    Notes,
    has_started,
    heating,
    meanwhile,
    restart,
    started,
    switch,
    until,
)
from tests.empty_home import says_empty_home

ASKED = "A new phone is on the Wi-Fi. Is a guest staying?"
QUESTION = "guest_question"
ADDRESS = "02:00:00:aa:bb:01"
NAME = "Zebulons-phone"
IP = "192.0.2.77"
GATHERED = 10 * MIN + timedelta(seconds=1)


@pytest.fixture(autouse=True)
async def berlin(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(T0)


@pytest.fixture
def notes(hass: HomeAssistant) -> Notes:
    return Notes(hass)


def ask(**block: Any) -> dict[str, Any]:
    return heating(block={"ask_new_devices": True} | block)


def address(number: int) -> str:
    return f"02:00:00:aa:{number // 256:02x}:{number % 256:02x}"


def placeholder(mac: str) -> str:
    return "PC-" + mac.upper().replace(":", "-")


def one(name: str) -> str:
    return f"A new phone ({name}) is on the Wi-Fi. Is a guest staying?"


class Tracker(ScannerEntity):
    """A router integration's tracker, with the device info ``fritz`` gives it."""

    _attr_has_entity_name = True

    def __init__(self, mac: str, name: str) -> None:
        self._attr_mac_address = mac
        self._attr_hostname = name
        self._attr_ip_address = IP
        self._attr_name = name
        self._attr_device_info = dr.DeviceInfo(
            connections={(dr.CONNECTION_NETWORK_MAC, mac)}, name=name
        )

    @property
    def unique_id(self) -> str:
        return f"{self.mac_address}_tracker"

    @property
    def is_connected(self) -> bool:
        return True


class Router:
    """A played router integration, added a month ago."""

    def __init__(self, hass: HomeAssistant, *, added: datetime | None = None) -> None:
        self.hass = hass
        self.entry = MockConfigEntry(domain="fritz", created_at=added or T0 - timedelta(days=30))
        self.entry.add_to_hass(hass)
        self.platform = MockEntityPlatform(hass, domain="device_tracker", platform_name="fritz")
        self.platform.config_entry = self.entry

    async def lists(self, mac: str, name: str | None = None, *, sensors: str = "before") -> str:
        """The box lists a device for the first time, as ``fritz`` does: its device, the link
        sensors of a mesh client, disabled, and its tracker. ``sensors``: ``before`` or
        ``after`` the tracker. Without ``name`` the box's own for a client that gave none."""
        if name is None:
            name = placeholder(mac)
        device = dr.async_get(self.hass).async_get_or_create(
            config_entry_id=self.entry.entry_id,
            connections={(dr.CONNECTION_NETWORK_MAC, mac)},
            manufacturer="FRITZ!",
            model="FRITZ!Box Tracked device",
            name=name,
        )
        if sensors == "before":
            self._link_sensors(mac, device.id)
        await self.platform.async_add_entities([Tracker(mac, name)])
        if sensors == "after":
            self._link_sensors(mac, device.id)
        await self.hass.async_block_till_done()
        entity_id = er.async_get(self.hass).async_get_entity_id(
            "device_tracker", "fritz", f"{mac}_tracker"
        )
        assert entity_id is not None
        return entity_id

    def _link_sensors(self, mac: str, device_id: str) -> None:
        for key in ("link_signal_strength", "link_kb_s_received"):
            er.async_get(self.hass).async_get_or_create(
                "sensor",
                "fritz",
                f"{mac}-{key}",
                config_entry=self.entry,
                device_id=device_id,
                disabled_by=er.RegistryEntryDisabler.INTEGRATION,
            )

    async def forgets(self, mac: str) -> None:
        """The box drops a device: ``fritz`` removes its entity and its device."""
        entities, devices = er.async_get(self.hass), dr.async_get(self.hass)
        entity_id = entities.async_get_entity_id("device_tracker", "fritz", f"{mac}_tracker")
        assert entity_id is not None
        entities.async_remove(entity_id)
        for device in devices.async_get_devices(connections={(dr.CONNECTION_NETWORK_MAC, mac)}):
            devices.async_remove_device(device.id)
        await self.hass.async_block_till_done()


async def ready(
    hass: HomeAssistant, home: FakeHome, cfg: dict[str, Any] | None = None, **router: Any
) -> Router:
    await started(home, cfg if cfg is not None else ask())
    return Router(hass, **router)


def asked(notes: Notes) -> list[str]:
    return [data["message"] for data in notes.of("notify", QUESTION)]


def cleared(notes: Notes) -> int:
    return len(notes.of("clear", QUESTION))


def stored(hass_storage: dict[str, Any]) -> dict[str, Any]:
    return dict(hass_storage[STORAGE_KEY]["data"]["guest_devices"])


# --- G13 to G15: one new client, several, too many ----------------------------------------------


async def test_one_new_client_is_asked_about_after_ten_minutes(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """G13 and G15: one message with one button to the dashboard, and G17: the tracker stays
    disabled."""
    router = await ready(hass, home)
    entity_id = await router.lists(ADDRESS)
    await home.advance(freezer, 9 * MIN)
    assert asked(notes) == []
    await home.advance(freezer, 2 * MIN)
    (message,) = notes.of("notify", QUESTION)
    assert message["message"] == ASKED
    assert message["title"] == "Guest mode"
    assert message["actions"] == [
        {"action": "URI", "title": "Open dashboard", "uri": "/cave-heating/rooms"}
    ]
    assert message["tag"] == "cave_heating_guest_question"
    assert not says_empty_home(message["message"])
    entry = er.async_get(hass).async_get(entity_id)
    assert entry is not None
    assert entry.disabled_by is er.RegistryEntryDisabler.INTEGRATION
    assert hass.states.get(entity_id) is None
    assert home.hass.states.get("input_boolean.guest_mode").state == "off"


async def test_a_stop_event_while_home_assistant_runs_ends_no_question(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """The core's state says whether Home Assistant stops, not the event."""
    router = await ready(hass, home)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STOP)
    await hass.async_block_till_done()
    await router.lists(ADDRESS)
    await home.advance(freezer, 11 * MIN)
    assert asked(notes) == [ASKED]


async def test_three_within_ten_minutes_and_those_while_it_stands_are_one_question(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    router = await ready(hass, home)
    for number in range(1, 4):
        await router.lists(address(number))
        await home.advance(freezer, 3 * MIN)
    await home.advance(freezer, HOUR)
    await router.lists(address(4))
    await home.advance(freezer, HOUR)
    assert asked(notes) == [ASKED]


async def test_five_ask_and_six_at_once_are_a_router(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    hass_storage: dict[str, Any],
) -> None:
    """G14: more than five within ten minutes count for nothing."""
    router = await ready(hass, home)
    for number in range(1, 7):
        await router.lists(address(number))
    await home.advance(freezer, HOUR)
    assert asked(notes) == []
    await restart(hass, home, ask())
    assert stored(hass_storage)["known"] == {}
    assert stored(hass_storage)["waiting"] == {}
    # Five, after the ten minutes are over, are one question.
    for number in range(11, 16):
        await router.lists(address(number))
    await home.advance(freezer, GATHERED)
    assert asked(notes) == [ASKED]


async def test_a_reset_router_that_lists_them_bit_by_bit_is_not_asked(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """Three, and three more nine minutes later: six within ten minutes."""
    router = await ready(hass, home)
    for number in range(1, 4):
        await router.lists(address(number))
    await home.advance(freezer, 9 * MIN)
    for number in range(4, 7):
        await router.lists(address(number))
    await home.advance(freezer, HOUR)
    assert asked(notes) == []


@pytest.mark.parametrize("sensors", ["before", "after"])
async def test_a_clients_disabled_link_sensors_do_not_stand_in_the_way(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    sensors: str,
) -> None:
    router = await ready(hass, home)
    await router.lists(ADDRESS, sensors=sensors)
    await home.advance(freezer, GATHERED)
    assert asked(notes) == [ASKED]


# --- G14: what does not count -------------------------------------------------------------------


def other_tracker(
    hass: HomeAssistant,
    platform: str,
    *,
    identifiers: set[tuple[str, str]] | None = None,
    connections: set[tuple[str, str]] | None = None,
    unique_id: str = "one",
) -> str:
    entry = MockConfigEntry(domain=platform, created_at=T0 - timedelta(days=30))
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers=identifiers,
        connections=connections,
        name=NAME,
    )
    return (
        er.async_get(hass)
        .async_get_or_create(
            "device_tracker", platform, unique_id, config_entry=entry, device_id=device.id
        )
        .entity_id
    )


async def test_only_a_clients_tracker_counts_and_not_its_other_entities(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """A phone the router listed before: its integration gives it a switch now."""
    router = Router(hass)
    tracker = await router.lists(ADDRESS)
    await started(home, ask())
    listed = er.async_get(hass).async_get(tracker)
    assert listed is not None
    er.async_get(hass).async_get_or_create(
        "switch", "fritz", "access", config_entry=router.entry, device_id=listed.device_id
    )
    await home.advance(freezer, GATHERED)
    assert asked(notes) == []
    await router.lists(address(2))
    await home.advance(freezer, GATHERED)
    assert asked(notes) == [ASKED], "a new one is asked about"


async def test_an_apps_own_tracker_and_a_client_with_identifiers_do_not_count(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    router = await ready(hass, home)
    mac = dr.CONNECTION_NETWORK_MAC
    # The phone app's tracker.
    other_tracker(hass, "mobile_app", identifiers={("mobile_app", "abc")})
    # A client that its router knows by an identifier of its own.
    other_tracker(
        hass,
        "unifi",
        identifiers={("unifi", "x")},
        connections={(mac, address(2))},
        unique_id="two",
    )
    # A gadget another integration drives, which the router sees as well.
    plug = MockConfigEntry(domain="shelly", created_at=T0 - timedelta(days=30))
    plug.add_to_hass(hass)
    dr.async_get(hass).async_get_or_create(
        config_entry_id=plug.entry_id,
        identifiers={("shelly", "p1")},
        connections={(mac, address(3))},
    )
    await router.lists(address(3))
    # A tracker without a device.
    er.async_get(hass).async_get_or_create("device_tracker", "legacy", "three")
    await home.advance(freezer, HOUR)
    assert asked(notes) == []


async def test_a_device_with_an_enabled_entity_of_another_kind_does_not_count(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    router = await ready(hass, home)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=router.entry.entry_id,
        connections={(dr.CONNECTION_NETWORK_MAC, ADDRESS)},
        name=placeholder(ADDRESS),
    )
    er.async_get(hass).async_get_or_create(
        "sensor", "fritz", "s", config_entry=router.entry, device_id=device.id
    )
    await router.lists(ADDRESS)
    await home.advance(freezer, HOUR)
    assert asked(notes) == []


async def test_a_rename_a_new_entity_id_and_an_enabled_tracker_are_no_new_device(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """Only a creation counts: the registry says ``update`` for all of these."""
    router = Router(hass)
    entity_id = await router.lists(ADDRESS)
    await started(home, ask())
    entities = er.async_get(hass)
    entities.async_update_entity(entity_id, name="Another name")
    entities.async_update_entity(entity_id, disabled_by=None)
    entities.async_update_entity(entity_id, disabled_by=er.RegistryEntryDisabler.USER)
    entities.async_update_entity(entity_id, new_entity_id="device_tracker.something_else")
    await home.advance(freezer, HOUR)
    assert asked(notes) == []


async def test_nothing_that_comes_while_home_assistant_starts_counts(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    hass.set_state(CoreState.not_running)
    router = await ready(hass, home)
    await router.lists(ADDRESS)
    await has_started(hass)
    await home.advance(freezer, HOUR)
    assert asked(notes) == []
    await router.lists(address(2))
    await home.advance(freezer, GATHERED)
    assert asked(notes) == [ASKED]


async def test_nothing_counts_in_the_first_hour_after_the_router_was_added(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    router = await ready(hass, home, added=T0)
    await home.advance(freezer, 59 * MIN)
    await router.lists(ADDRESS)
    await home.advance(freezer, HOUR)
    assert asked(notes) == []
    await router.lists(address(2))
    await home.advance(freezer, GATHERED)
    assert asked(notes) == [ASKED]


async def test_a_device_that_is_forgotten_and_returns_is_asked_about_once(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """G16: Home Assistant creates its tracker again; the hash says it was asked about."""
    router = await ready(hass, home)
    await router.lists(ADDRESS)
    await home.advance(freezer, GATHERED)
    await home.advance(freezer, timedelta(days=3))
    await router.forgets(ADDRESS)
    await router.lists(ADDRESS)
    await home.advance(freezer, HOUR)
    assert asked(notes) == [ASKED]
    await router.lists(address(2))
    await home.advance(freezer, GATHERED)
    assert asked(notes) == [ASKED, ASKED]


# --- G15: the hours, one a day, guest mode, a day -----------------------------------------------


@pytest.mark.parametrize(
    ("joins", "comes"),
    [
        ((8, 23, 0), (9, 8, 0)),
        ((8, 21, 49), (8, 21, 59)),
        ((8, 21, 51), (9, 8, 0)),
        ((9, 0, 5), (9, 8, 0)),
        ((9, 7, 55), (9, 8, 5)),
    ],
)
async def test_it_asks_from_8_to_22(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    joins: tuple[int, int, int],
    comes: tuple[int, int, int],
) -> None:
    def at(day: int, hour: int, minute: int) -> datetime:
        return T0.replace(day=day, hour=hour, minute=minute)

    router = await ready(hass, home)
    await until(home, freezer, at(*joins))
    await router.lists(ADDRESS)
    await until(home, freezer, at(*comes) - timedelta(seconds=1))
    assert asked(notes) == []
    await until(home, freezer, at(*comes) + timedelta(seconds=1))
    assert asked(notes) == [ASKED]


async def test_the_question_is_removed_after_24_hours(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    hass_storage: dict[str, Any],
) -> None:
    router = await ready(hass, home)
    await router.lists(ADDRESS)
    await home.advance(freezer, GATHERED)
    await restart(hass, home, ask())
    removed = datetime.fromisoformat(stored(hass_storage)["until"])
    assert (removed.minute, removed.second, removed.microsecond) == (0, 0, 0)
    await home.advance(freezer, timedelta(hours=23, minutes=45))
    assert cleared(notes) == 0
    # It stands a full day, and at most until the next full hour.
    await home.advance(freezer, 75 * MIN)
    assert cleared(notes) == 1


async def test_nothing_is_asked_while_guest_mode_is_on_and_on_removes_the_question(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    router = await ready(hass, home)
    await router.lists(ADDRESS)
    await home.advance(freezer, GATHERED)
    await switch(home, "on")
    assert cleared(notes) == 1
    await router.lists(address(2))
    await home.advance(freezer, timedelta(days=2))
    await switch(home, "off")
    await home.advance(freezer, HOUR)
    assert asked(notes) == [ASKED]


async def test_guest_mode_on_between_storing_and_sending_asks_nothing(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    router = await ready(hass, home)
    done = meanwhile(home, monkeypatch, "guest_devices", "until", "on")
    await router.lists(ADDRESS)
    await home.advance(freezer, GATHERED)
    assert done, "it came between"
    assert asked(notes) == []


async def test_guest_mode_switched_on_before_it_is_asked_answers_it(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    router = await ready(hass, home)
    await router.lists(ADDRESS)
    await home.advance(freezer, 5 * MIN)
    await switch(home, "on")
    await switch(home, "off")
    await home.advance(freezer, timedelta(days=1))
    assert asked(notes) == []


async def test_one_question_a_day_and_the_next_one_comes_the_next_morning(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    router = await ready(hass, home)
    await router.lists(ADDRESS)
    await home.advance(freezer, GATHERED)
    await switch(home, "on")
    await switch(home, "off")
    await router.lists(address(2))
    await home.advance(freezer, HOUR)
    assert asked(notes) == [ASKED]
    await until(home, freezer, T0.replace(day=9, hour=8, minute=0) + timedelta(seconds=1))
    assert asked(notes) == [ASKED, ASKED]


# --- across restarts and reloads ----------------------------------------------------------------


async def test_a_restart_between_the_arrival_and_the_question_asks_once(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    router = await ready(hass, home)
    await router.lists(ADDRESS)
    await home.advance(freezer, 5 * MIN)
    await restart(hass, home, ask(), starting=True)
    assert asked(notes) == []
    await has_started(hass)
    await home.advance(freezer, GATHERED)
    assert asked(notes) == [ASKED]
    await restart(hass, home, ask())
    await router.forgets(ADDRESS)
    await router.lists(ADDRESS)
    await home.advance(freezer, timedelta(days=2))
    assert asked(notes) == [ASKED]
    assert cleared(notes) == 1  # after its day, across the restart


async def test_a_device_that_waited_through_a_long_stop_is_not_asked_about(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    router = await ready(hass, home)
    await router.lists(ADDRESS)
    freezer.tick(timedelta(days=3))
    await restart(hass, home, ask())
    await home.advance(freezer, HOUR)
    assert asked(notes) == []


async def test_a_clock_set_back_neither_holds_the_question_nor_asks_twice(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    router = await ready(hass, home)
    await router.lists(ADDRESS)
    freezer.move_to(T0 - timedelta(days=2))
    await restart(hass, home, ask())
    await home.advance(freezer, GATHERED)
    assert asked(notes) == [ASKED]
    freezer.move_to(T0 - timedelta(days=4))
    await restart(hass, home, ask())
    await home.advance(freezer, timedelta(days=1, hours=2))
    assert asked(notes) == [ASKED]
    assert cleared(notes) == 1


# --- off: nothing listens and nothing is kept ---------------------------------------------------


def listeners(hass: HomeAssistant) -> int:
    return hass.bus.async_listeners().get(er.EVENT_ENTITY_REGISTRY_UPDATED, 0)


@pytest.mark.parametrize("block", [True, {"ask_new_devices": False}, False])
async def test_without_the_key_nothing_listens_and_nothing_is_kept(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    hass_storage: dict[str, Any],
    block: Any,
) -> None:
    await started(home, heating(block=block))
    before = listeners(hass)
    router = Router(hass)
    await router.lists(ADDRESS)
    await home.advance(freezer, HOUR)
    assert notes.of("notify", QUESTION) == []
    await restart(hass, home, heating(block=block))
    assert "guest_devices" not in hass_storage[STORAGE_KEY]["data"]
    assert listeners(hass) <= before
    await home.reload(ask())
    assert listeners(hass) == before + 1
    await home.reload(heating(block=block))
    assert listeners(hass) == before


async def test_switched_off_the_question_goes_and_the_hashes_with_it(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    hass_storage: dict[str, Any],
) -> None:
    router = await ready(hass, home)
    await router.lists(ADDRESS)
    await home.advance(freezer, GATHERED)
    await home.reload(heating())
    assert cleared(notes) == 1
    await restart(hass, home, heating())
    assert "guest_devices" not in hass_storage[STORAGE_KEY]["data"]


async def test_a_question_from_before_a_start_without_the_key_is_removed(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    router = await ready(hass, home, ask(recipients=["notify.mobile_app_a"]))
    await router.lists(ADDRESS)
    await home.advance(freezer, GATHERED)
    await restart(hass, home, heating())
    (call,) = notes.of("clear", QUESTION)
    assert call["notify_service"] == "notify.mobile_app_a"


async def test_unloading_stops_listening(hass: HomeAssistant, home: FakeHome) -> None:
    hass.set_state(CoreState.not_running)
    before = listeners(hass)
    await started(home, ask())
    (entry,) = hass.config_entries.async_entries("cave_heating")
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert listeners(hass) == before


async def test_each_recipient_gets_the_question(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    router = await ready(hass, home, ask(recipients=["notify.mobile_app_a", "notify.mobile_app_b"]))
    await router.lists(ADDRESS)
    await home.advance(freezer, GATHERED)
    assert [data["notify_service"] for data in notes.of("notify", QUESTION)] == [
        "notify.mobile_app_a",
        "notify.mobile_app_b",
    ]


# --- privacy ------------------------------------------------------------------------------------


async def test_no_name_address_or_hash_is_told_logged_recorded_or_downloaded(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    hass_storage: dict[str, Any],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """What the system writes: the name is in the message that asks, and so in the call that sends
    it, and nowhere else: not in the log, the diagnostics or the state file; no address and no
    hash is told at all."""
    caplog.set_level(logging.DEBUG)
    recorded: list[str] = []

    states: list[str] = []

    @callback
    def heard(event: Event) -> None:
        (states if event.event_type == EVENT_STATE_CHANGED else recorded).append(
            str(dict(event.data))
        )

    router = await ready(hass, home)
    hass.bus.async_listen(EVENT_STATE_CHANGED, heard)
    hass.bus.async_listen(EVENT_CALL_SERVICE, heard)
    await router.lists(ADDRESS, NAME)
    await home.advance(freezer, GATHERED)
    await switch(home, "on")
    await switch(home, "off")
    await router.lists(address(2), "Yolandas-phone")
    await home.advance(freezer, HOUR)
    (entry,) = hass.config_entries.async_entries("cave_heating")
    diagnostics = json.dumps(await async_get_config_entry_diagnostics(hass, entry), default=str)
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    kept = stored(hass_storage)
    hashes = [*kept["known"], *kept["waiting"]]
    assert len(hashes) == 2
    everywhere = {
        "messages": str(notes.calls),
        "states": "\n".join(states),
        "log": "\n".join(
            record.getMessage()
            for record in caplog.records
            if record.name.startswith("custom_components")
        ),
        "recorder": "\n".join(recorded),
        "diagnostics": diagnostics,
        "state file": json.dumps(hass_storage[STORAGE_KEY]["data"]),
    }
    assert NAME in everywhere["messages"]
    for where, text in everywhere.items():
        for secret in [ADDRESS, ADDRESS.replace(":", ""), address(2), IP]:
            assert secret.lower() not in text.lower(), (where, secret)
    for where in ("log", "diagnostics", "state file", "states"):
        for name in (NAME, "Yolandas", "zebulon"):
            assert name.lower() not in everywhere[where].lower(), (where, name)
    # The second waits for the morning: its name has been told nowhere.
    assert "Yolandas" not in everywhere["messages"] + everywhere["recorder"]
    for secret in [kept["secret"], *hashes]:
        for where in ("messages", "log", "recorder", "diagnostics", "states"):
            assert secret not in everywhere[where], where
    # Kept for each: a date, no time.
    assert set(kept["known"].values()) | set(kept["waiting"].values()) == {"2030-01-08"}
    assert kept["until"] is None
    assert set(kept) == {"secret", "known", "waiting", "asked_on", "until", "sent_to"}


# --- G14: only a phone --------------------------------------------------------------------------

UNIVERSAL = "00:00:5e:00:53:01"


@pytest.mark.parametrize(
    ("name", "mac"),
    [
        ("Balcony-Camera", UNIVERSAL),
        ("shellyplugsg3-00005e005301", UNIVERSAL),
        ("tasmota-plug-2", ADDRESS),
        ("Living-Room-TV", UNIVERSAL),
        ("Quirins-ThinkPad", ADDRESS),
        ("PC-00-00-5E-00-53-01", UNIVERSAL),
    ],
)
async def test_what_is_no_phone_is_not_asked_about_nor_kept(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    hass_storage: dict[str, Any],
    name: str,
    mac: str,
) -> None:
    router = await ready(hass, home)
    await router.lists(mac, name)
    await home.advance(freezer, HOUR)
    assert asked(notes) == []
    await restart(hass, home, ask())
    assert stored(hass_storage)["known"] == stored(hass_storage)["waiting"] == {}


async def test_the_clients_that_are_no_phones_count_towards_a_reset_router(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    router = await ready(hass, home)
    await router.lists(address(1), "Pixel-9a")
    for number in range(2, 7):
        await router.lists(address(number), f"Camera-{number}")
    await home.advance(freezer, HOUR)
    assert asked(notes) == []


@pytest.mark.parametrize(
    "name", ["Pixel-9a", "pixel 9A", "Quirins-iPhone", "3f2b8c1e-9d4a-4c6b-8e21-7a5f0c9d1b34"]
)
async def test_a_phone_with_another_address_is_not_asked_about_again(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes, name: str
) -> None:
    router = Router(hass)
    await router.lists(address(1), name.lower())
    await started(home, ask())
    await router.lists(address(2), name)
    await home.advance(freezer, HOUR)
    assert asked(notes) == []


async def test_the_boxs_own_names_tell_no_phone_from_another(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """A "PC-" name made of an IP address goes to whoever gets that address next."""
    router = Router(hass)
    await router.lists(address(1), "PC-192-0-2-7")
    await started(home, ask())
    await router.lists(address(2), "PC-192-0-2-7")
    await home.advance(freezer, GATHERED)
    assert asked(notes) == [ASKED]


@pytest.mark.parametrize(
    ("state", "asks"),
    [("home", True), ("not_home", False), ("unavailable", True), ("unknown", True), (None, True)],
)
async def test_a_bare_name_is_the_same_phone_only_while_the_other_is_away(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    state: str | None,
    asks: bool,
) -> None:
    """``None``: the other's tracker is disabled, so nothing says whether it is connected."""
    router = Router(hass)
    first = await router.lists(address(1), "iPhone")
    await started(home, ask())
    if state is not None:
        er.async_get(hass).async_update_entity(first, disabled_by=None)
        hass.states.async_set(first, state)
    await router.lists(address(2), "iPhone")
    await home.advance(freezer, GATHERED)
    assert asked(notes) == ([one("iPhone")] if asks else [])


@pytest.mark.parametrize(
    ("known_as", "joins", "asks"),
    [
        ("Quirin's iPhone", "Quirins-iPhone", False),
        ("Pixel 9a", "Pixel-9a", False),
        ("Quirin's iPhone", "Ottilies-iPhone", True),
    ],
)
async def test_the_phone_of_somebody_with_the_app_is_not_asked_about(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    known_as: str,
    joins: str,
    asks: bool,
) -> None:
    app = MockConfigEntry(domain="mobile_app")
    app.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=app.entry_id, identifiers={("mobile_app", "abc")}, name=known_as
    )
    er.async_get(hass).async_get_or_create(
        "device_tracker", "mobile_app", "abc", config_entry=app, device_id=device.id
    )
    router = await ready(hass, home)
    await router.lists(ADDRESS, joins)
    await home.advance(freezer, GATHERED)
    assert asked(notes) == ([one(joins)] if asks else [])


@pytest.mark.parametrize("renamed_to", ["Quirins-Fairphone", "Fairphone"])
async def test_the_owners_name_for_a_known_phone_counts_too(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    renamed_to: str,
) -> None:
    router = Router(hass)
    await router.lists(address(1), "PC-02-00-00-AA-00-01")
    devices = dr.async_get(hass)
    (device,) = devices.async_get_devices(connections={(dr.CONNECTION_NETWORK_MAC, address(1))})
    devices.async_update_device(device.id, name_by_user=renamed_to)
    await started(home, ask())
    await router.lists(address(2), "Quirins-Fairphone")
    await home.advance(freezer, GATHERED)
    # A bare "Fairphone" is another name.
    assert asked(notes) == ([] if renamed_to != "Fairphone" else [one("Quirins-Fairphone")])


async def test_the_name_the_router_gave_counts_after_the_owner_renamed_the_device(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    router = Router(hass)
    await router.lists(address(1), "Pixel-9a")
    devices = dr.async_get(hass)
    (device,) = devices.async_get_devices(connections={(dr.CONNECTION_NETWORK_MAC, address(1))})
    devices.async_update_device(device.id, name_by_user="Quirin's phone")
    await started(home, ask())
    await router.lists(address(2), "Pixel-9a")
    await home.advance(freezer, HOUR)
    assert asked(notes) == []


# --- G13: the name in the question --------------------------------------------------------------


@pytest.mark.parametrize(
    ("count", "said"),
    [
        (2, "New phones (Pixel-1, Pixel-2) are on the Wi-Fi. Is a guest staying?"),
        (3, "New phones (Pixel-1, Pixel-2, Pixel-3) are on the Wi-Fi. Is a guest staying?"),
        (
            5,
            "New phones (Pixel-1, Pixel-2, Pixel-3 and 2 more) are on the Wi-Fi. "
            "Is a guest staying?",
        ),
    ],
)
async def test_several_are_named_three_at_most(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    count: int,
    said: str,
) -> None:
    """Also one that came a minute before the question: it is part of it."""
    router = await ready(hass, home)
    for number in range(1, count):
        await router.lists(address(number), f"Pixel-{number}")
    await home.advance(freezer, 9 * MIN)
    await router.lists(address(count), f"Pixel-{count}")
    await home.advance(freezer, HOUR)
    assert asked(notes) == [said]


async def test_the_name_is_read_when_it_asks_the_owners_first(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    router = await ready(hass, home)
    await router.lists(ADDRESS, "Pixel-9a")
    devices = dr.async_get(hass)
    (device,) = devices.async_get_devices(connections={(dr.CONNECTION_NETWORK_MAC, ADDRESS)})
    devices.async_update_device(device.id, name_by_user="Ottilie")
    await restart(hass, home, ask())
    await home.advance(freezer, GATHERED)
    assert asked(notes) == [one("Ottilie")]


async def test_a_phone_that_left_the_registry_is_asked_about_without_a_name(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    router = await ready(hass, home)
    await router.lists(ADDRESS, "Pixel-9a")
    await router.forgets(ADDRESS)
    await home.advance(freezer, GATHERED)
    assert asked(notes) == [ASKED]
    (message,) = notes.of("notify", QUESTION)
    assert "ui_message" not in message


async def test_a_phone_named_with_an_address_is_asked_about_without_a_name(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    router = await ready(hass, home)
    await router.lists(ADDRESS, "[Phone](http://example.org)")
    await home.advance(freezer, GATHERED)
    assert asked(notes) == [ASKED]
    (message,) = notes.of("notify", QUESTION)
    assert "ui_message" not in message


# Each as its owner chose it, what the phone shows, and what the UI's Markdown says.
HOSTILE = [
    ("Phone **big** _x_", "Phone **big** _x_", r"Phone \*\*big\*\* \_x\_"),
    ("[Phone](x)", "[Phone](x)", r"\[Phone\]\(x\)"),
    ("Phone <b>x</b><img src=y>", "Phone bx/bimg src=y", r"Phone bx\/bimg src\=y"),
    ("Phone {{ states('x.y') }}", "Phone {{ states('x.y') }}", r"Phone \{\{ states\(\'x\.y"),
    ("Phone\nsecond\x00 \u202eline", "Phone second line", "Phone second line"),
    ("Phone " + "a" * 200, "Phone " + "a" * 33 + "\u2026", "Phone " + "a" * 33),
    ("Phone \U0001f600 [1]", "Phone \U0001f600 [1]", "Phone \U0001f600 \\[1\\]"),
]


@pytest.mark.parametrize(("name", "shown", "escaped"), HOSTILE)
async def test_a_name_is_outside_text(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    caplog: pytest.LogCaptureFixture,
    name: str,
    shown: str,
    escaped: str,
) -> None:
    caplog.set_level(logging.DEBUG)
    router = await ready(hass, home)
    await router.lists(ADDRESS, name)
    await home.advance(freezer, GATHERED)
    (message,) = notes.of("notify", QUESTION)
    assert message["message"] == one(shown)
    assert escaped in message["ui_message"]
    assert not any(
        "Phone" in record.getMessage()
        for record in caplog.records
        if record.name.startswith("custom_components")
    )


@pytest.mark.parametrize("works", [False, None])
async def test_without_the_script_the_ui_gets_the_escaped_name_and_no_log_has_it(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
    works: bool | None,
) -> None:
    """``False``: the script fails, with the name in its error; ``None``: there is none."""
    shown: list[str] = []

    async def create(call: ServiceCall) -> None:
        shown.append(call.data["message"])

    async def fail(call: ServiceCall) -> None:
        raise HomeAssistantError(f"refused: {call.data['message']}")

    hass.services.async_register("persistent_notification", "create", create)
    if works is False:
        hass.services.async_register("script", "cave_notify", fail)
    router = await ready(hass, home)
    await router.lists(ADDRESS, "Phone_[1]")
    await home.advance(freezer, GATHERED)
    assert one(r"Phone\_\[1\]") in shown
    assert not any(
        "Phone" in record.getMessage()
        for record in caplog.records
        if record.name.startswith("custom_components")
    )


async def test_the_question_names_the_phone_in_german(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    hass.states.async_set(SETTING, "Deutsch")
    router = await ready(hass, home)
    for number in range(1, 5):
        await router.lists(address(number), f"Pixel-{number}")
    await home.advance(freezer, GATHERED)
    assert asked(notes) == [
        "Neue Handys (Pixel-1, Pixel-2, Pixel-3 und 1 weitere) sind im WLAN. Bleibt ein Gast?"
    ]


@pytest.mark.parametrize("name", ["Apple-iPhone", "Samsung-Galaxy", "Google-Pixel"])
async def test_a_maker_beside_the_word_makes_no_name_of_its_own(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes, name: str
) -> None:
    router = Router(hass)
    await router.lists(address(1), name)
    await started(home, ask())
    await router.lists(address(2), name)
    await home.advance(freezer, GATHERED)
    assert asked(notes) == [one(name)]


async def test_names_without_a_letter_or_digit_tell_no_phone_from_another(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    router = Router(hass)
    await router.lists(address(1), "---")
    await started(home, ask())
    await router.lists(address(2), "+++")
    await home.advance(freezer, GATHERED)
    assert asked(notes) == [one("+++")]


async def test_a_device_that_an_integration_drives_is_no_known_phone(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """Its name is that integration's, such as a gadget called after a phone."""
    other_tracker(
        hass,
        "unifi",
        identifiers={("unifi", "x")},
        connections={(dr.CONNECTION_NETWORK_MAC, address(1))},
    )
    router = await ready(hass, home)
    await router.lists(address(2), NAME)
    await home.advance(freezer, GATHERED)
    assert asked(notes) == [one(NAME)]


async def second_router(hass: HomeAssistant, mac: str, name: str) -> None:
    """Another router integration lists a client: a device and a tracker of its own."""
    entry = MockConfigEntry(domain="unifi", created_at=T0 - timedelta(days=30))
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        connections={(dr.CONNECTION_NETWORK_MAC, mac)},
        name=name,
    )
    er.async_get(hass).async_get_or_create(
        "device_tracker", "unifi", mac, config_entry=entry, device_id=device.id
    )
    await hass.async_block_till_done()


async def test_two_integrations_that_list_a_new_phone_at_once_ask_once(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    router = await ready(hass, home)
    await router.lists(ADDRESS, "Pixel-9a")
    await second_router(hass, ADDRESS, "Pixel-9a")
    devices = dr.async_get(hass).async_get_devices(
        connections={(dr.CONNECTION_NETWORK_MAC, ADDRESS)}
    )
    assert len(devices) == 2
    await home.advance(freezer, timedelta(days=2))
    assert asked(notes) == [one("Pixel-9a")]


async def test_an_address_another_integration_listed_before_is_not_asked_about(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """Also under another name, and with the other's tracker disabled."""
    router = Router(hass)
    await router.lists(ADDRESS, "PC-02-00-00-AA-BB-01")
    await started(home, ask())
    await second_router(hass, ADDRESS, "Pixel-9a")
    await home.advance(freezer, HOUR)
    assert asked(notes) == []
