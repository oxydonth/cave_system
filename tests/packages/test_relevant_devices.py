"""Which devices the notification package reports: only those that matter (work package 45).

The package is loaded into a real Home Assistant, as in test_cave_notifications.py. The devices
are registered in Home Assistant's real device and entity registries the way their integrations
register them. A network client of the FRITZ!Box is registered as FRITZ!Box Tools does it
(``manage_device_info`` in ``homeassistant/components/fritz/coordinator.py``: a MAC address as
its only connection, no identifiers, model "FRITZ!Box Tracked device", linked through the router
device), with its device tracker (``<mac>_tracker``, created disabled, as every network tracker
is since Home Assistant 2026.11) and its switch for internet access (``<mac>_internet_access``).
"""

from collections.abc import Callable
from pathlib import Path

import pytest
import yaml
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import label_registry as lr
from homeassistant.helpers.entity import entity_sources
from homeassistant.helpers.template import Template
from pytest_homeassistant.common import MockConfigEntry, async_mock_service

from tests.cave_heating.fakes import FakeHome, config, room
from tests.packages.helpers import Shown, advance, load_package, set_helper
from tests.packages.test_restarts_and_limits import START_SECONDS, real_start
from tools.render_dashboard import render_file

UNAVAILABLE = "sensor.cave_attention_unavailable"
BATTERY = "sensor.cave_attention_battery"
OCCUPIED = "binary_sensor.cave_home_occupied"
GARAGE = "cover.cave_garage_door"


def gone(name: str) -> str:
    return f"{name} has been unavailable for more than 60 minutes"


@pytest.fixture
def phone(hass: HomeAssistant) -> list[ServiceCall]:
    """The owner's phone, ``notify.test_phone``, recording what it is sent."""
    return async_mock_service(hass, "notify", "test_phone")


@pytest.fixture
async def shown(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, phone: list[ServiceCall]
) -> Shown:
    """The package, with the phone set as the notify service."""
    result = await load_package(hass, freezer)
    await set_helper(hass, "cave_notify_service", "notify.test_phone")
    return result


class Home:
    """Devices of a home, registered as their integrations register them."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.devices = dr.async_get(hass)
        self.entities = er.async_get(hass)
        self.fritz = self._entry("fritz")
        self.router = self.devices.async_get_or_create(
            config_entry_id=self.fritz.entry_id,
            identifiers={("fritz", "box-uid")},
            connections={(dr.CONNECTION_NETWORK_MAC, "00:00:5e:00:53:01")},
            manufacturer="AVM",
            model="FRITZ!Box 6660 Cable",
            name="FRITZ!Box 6660 Cable",
        )
        self._entity(self.fritz, self.router, "binary_sensor", "fritz_box_connection", "on")
        self._entity(self.fritz, self.router, "sensor", "fritz_box_uptime", "2026-01-01")

    def _entry(self, domain: str) -> MockConfigEntry:
        entry = MockConfigEntry(domain=domain)
        entry.add_to_hass(self.hass)
        return entry

    def _entity(
        self,
        entry: MockConfigEntry,
        device: dr.DeviceEntry,
        domain: str,
        object_id: str,
        state: str | None,
        **attributes: str,
    ) -> str:
        """An entity of ``device``; ``state`` None registers it disabled, without a state."""
        entity = self.entities.async_get_or_create(
            domain,
            entry.domain,
            f"{device.id}_{object_id}",
            suggested_object_id=object_id,
            config_entry=entry,
            device_id=device.id,
            disabled_by=None if state is not None else er.RegistryEntryDisabler.INTEGRATION,
        )
        if state is not None:
            self.hass.states.async_set(entity.entity_id, state, attributes)
        return entity.entity_id

    def client(self, name: str, mac: str, *, tracker: bool = True) -> list[str]:
        """A network client of the FRITZ!Box, connected; its tracker enabled or not.

        Returns the IDs of the entities that have a state.
        """
        device = self.devices.async_get_or_create(
            config_entry_id=self.fritz.entry_id,
            connections={(dr.CONNECTION_NETWORK_MAC, mac)},
            manufacturer="FRITZ!",
            model="FRITZ!Box Tracked device",
            name=name,
            via_device_id=self.router.id,
        )
        slug = name.lower().replace(" ", "_").replace("'", "")
        ids = [self._entity(self.fritz, device, "switch", f"{slug}_internet_access", "on")]
        tracker_id = self._entity(
            self.fritz,
            device,
            "device_tracker",
            slug,
            "home" if tracker else None,
            source_type="router",
        )
        return [tracker_id, *ids] if tracker else ids

    def scanned(self, name: str, mac: str) -> list[str]:
        """A device tracker of another router integration, with Home Assistant's default device:
        only the MAC address, not linked to anything (``ScannerEntity`` in
        ``homeassistant/components/device_tracker/entity.py``)."""
        entry = self._entry("nmap_tracker")
        device = self.devices.async_get_or_create(
            config_entry_id=entry.entry_id,
            connections={(dr.CONNECTION_NETWORK_MAC, mac)},
            name=name,
        )
        slug = name.lower().replace(" ", "_")
        return [self._entity(entry, device, "device_tracker", slug, "home", source_type="router")]

    def device(
        self,
        domain: str,
        name: str,
        states: dict[str, str],
        *,
        identifier: str | None = None,
        mac: str | None = None,
        zigbee: str | None = None,
        linked: bool = False,
    ) -> list[str]:
        """A device of another integration, with an identifier, a MAC address or a Zigbee
        address; ``linked`` links it through the router, as a hub's devices are linked."""
        entry = self._entry(domain)
        connections = {(dr.CONNECTION_NETWORK_MAC, mac)} if mac else set()
        if zigbee:
            connections.add((dr.CONNECTION_ZIGBEE, zigbee))
        device = self.devices.async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={(domain, identifier)} if identifier else None,
            connections=connections or None,
            name=name,
            via_device_id=self.router.id if linked else None,
        )
        return [
            self._entity(entry, device, entity_id.split(".")[0], entity_id.split(".")[1], state)
            for entity_id, state in states.items()
        ]

    def device_of(self, entity_id: str) -> str:
        entity = self.entities.async_get(entity_id)
        assert entity is not None
        assert entity.device_id is not None
        return entity.device_id

    def label(self, entity_id: str, name: str) -> None:
        """Give the device of ``entity_id`` the label ``name``, creating the label if needed."""
        labels = lr.async_get(self.hass)
        label = labels.async_get_label_by_name(name) or labels.async_create(name)
        device = self.device_of(entity_id)
        current = self.devices.async_get(device)
        assert current is not None
        self.devices.async_update_device(device, labels={*current.labels, label.label_id})

    def unlabel(self, entity_id: str) -> None:
        self.devices.async_update_device(self.device_of(entity_id), labels=set())

    def off(self, *groups: list[str]) -> None:
        """Every entity of the groups goes unavailable, as a device does that has gone."""
        for ids in groups:
            for entity_id in ids:
                self.hass.states.async_set(entity_id, "unavailable")


@pytest.fixture
def home(hass: HomeAssistant) -> Home:
    return Home(hass)


def label_id(hass: HomeAssistant, name: str) -> str:
    label = lr.async_get(hass).async_get_label_by_name(name)
    assert label is not None
    return label.label_id


def entries(hass: HomeAssistant, sensor: str = UNAVAILABLE) -> list[str]:
    """The sentences the attention sensor lists, sorted."""
    state = hass.states.get(sensor)
    assert state is not None
    return sorted(state.attributes["entries"].values())


# ---------------------------------------------------------------------------------------------
# By rule, without any configuration
# ---------------------------------------------------------------------------------------------


async def test_network_clients_of_the_fritzbox_raise_nothing(
    hass: HomeAssistant,
    home: Home,
    shown: Shown,
    phone: list[ServiceCall],
    freezer: FrozenDateTimeFactory,
) -> None:
    """A guest's phone with its tracker enabled, a PC with it disabled: gone is no news."""
    guest = home.client("Guest's phone", "02:00:00:00:00:01")
    pc = home.client("PC", "02:00:00:00:00:02", tracker=False)
    assert len(guest) == 2
    assert len(pc) == 1  # its tracker is disabled: only the switch has a state
    home.off(guest, pc)

    await advance(hass, freezer, 120)

    assert entries(hass) == []
    assert shown.current == {}
    assert phone == []


async def test_the_router_itself_is_reported(
    hass: HomeAssistant, home: Home, shown: Shown, freezer: FrozenDateTimeFactory
) -> None:
    """The FRITZ!Box's own device is the system's infrastructure, not a client of it."""
    home.off(["binary_sensor.fritz_box_connection", "sensor.fritz_box_uptime"])
    await advance(hass, freezer, 61)

    assert shown.messages == [gone("FRITZ!Box 6660 Cable")]


async def test_a_tracker_of_another_router_is_a_network_client_too(
    hass: HomeAssistant, home: Home, shown: Shown, freezer: FrozenDateTimeFactory
) -> None:
    """Home Assistant's default device of a network tracker: a MAC address and a tracker."""
    home.off(home.scanned("Television", "02:00:00:00:00:03"))
    await advance(hass, freezer, 120)

    assert entries(hass) == []


async def test_a_phone_of_a_person_is_reported_exactly_as_before(
    hass: HomeAssistant,
    home: Home,
    shown: Shown,
    phone: list[ServiceCall],
    freezer: FrozenDateTimeFactory,
) -> None:
    """Presence depends on it: after 60 minutes, once, with the same sentence."""
    mine = home.client("Max phone", "02:00:00:00:00:04")
    hass.states.async_set("person.max", "home", {"device_trackers": [mine[0]]})
    home.off(mine)

    await advance(hass, freezer, 59)
    assert shown.current == {}
    await advance(hass, freezer, 2)
    assert shown.titles == ["Device unavailable"]
    assert shown.messages == [gone("Max phone")]
    await advance(hass, freezer, 30)
    assert [call.data["message"] for call in phone] == [gone("Max phone")]


async def test_a_phone_the_heating_reads_for_presence_is_reported(
    hass: HomeAssistant, home: Home, shown: Shown, freezer: FrozenDateTimeFactory
) -> None:
    """Named under ``presence`` in heating.yaml (attribute of the occupancy sensor)."""
    mine = home.client("Max phone", "02:00:00:00:00:04")
    guest = home.client("Guest's phone", "02:00:00:00:00:01")
    hass.states.async_set(OCCUPIED, "on", {"presence": ["person.max", mine[0]]})
    home.off(mine, guest)

    await advance(hass, freezer, 61)

    assert shown.messages == [gone("Max phone")]


@pytest.mark.parametrize(
    ("phones", "arrival"), [(["device_tracker.max_phone"], None), ([], "device_tracker.max_phone")]
)
async def test_a_phone_the_garage_door_reads_is_reported(
    hass: HomeAssistant,
    home: Home,
    shown: Shown,
    freezer: FrozenDateTimeFactory,
    phones: list[str],
    arrival: str | None,
) -> None:
    """One of the door's phones, or its arrival entity."""
    mine = home.client("Max phone", "02:00:00:00:00:04")
    assert mine[0] == "device_tracker.max_phone"
    hass.states.async_set(GARAGE, "closed", {"phones": phones, "arrival_entity": arrival})
    home.off(mine, home.client("Guest's phone", "02:00:00:00:00:01"))

    await advance(hass, freezer, 61)

    assert shown.messages == [gone("Max phone")]


async def test_the_systems_devices_and_other_integrations_devices_are_reported_as_before(
    hass: HomeAssistant, home: Home, shown: Shown, freezer: FrozenDateTimeFactory
) -> None:
    """A thermostat and the weather service; and devices that each lack one mark of a router's
    client: a relay with a contact (a Shelly, known by its MAC address), a plug with nothing but
    a switch that is linked to no router and has no tracker (an ESPHome device), a plug linked
    through a hub with identifiers of its integration, a plug linked through a hub with a Zigbee
    address and not a MAC address, and a car with a GPS tracker and a battery sensor."""
    home.off(
        home.device(
            "fritzbox",
            "Heizung Bad",
            {"climate.heizung_bad": "heat", "sensor.heizung_bad_battery": "80"},
            identifier="11960 0000001",
        ),
        home.device("met", "Forecast", {"weather.forecast": "sunny"}, identifier="home"),
        home.device(
            "shelly",
            "Garage",
            {"switch.garage": "off", "binary_sensor.garage_input_0": "on"},
            mac="02:00:00:00:00:05",
        ),
        home.device("esphome", "Plug", {"switch.plug": "on"}, mac="02:00:00:00:00:06"),
        home.device(
            "tplink",
            "Hub plug",
            {"switch.hub_plug": "on", "button.hub_plug_restart": "unknown"},
            identifier="hub-plug",
            mac="02:00:00:00:00:08",
            linked=True,
        ),
        home.device(
            "zigbee_hub",
            "Hub socket",
            {"switch.hub_socket": "on"},
            zigbee="00:12:4b:00:00:00:00:02",
            linked=True,
        ),
        home.device(
            "car",
            "Car",
            {"device_tracker.car": "home", "sensor.car_battery": "80"},
            mac="02:00:00:00:00:09",
        ),
    )

    await advance(hass, freezer, 61)

    assert shown.messages == [
        gone("Car"),
        gone("Forecast"),
        gone("Garage"),
        gone("Heizung Bad"),
        gone("Hub plug"),
        gone("Hub socket"),
        gone("Plug"),
    ]


async def test_a_laundry_plug_that_stays_unavailable_is_reported(
    hass: HomeAssistant, home: Home, shown: Shown, freezer: FrozenDateTimeFactory
) -> None:
    """Concept section 17.3, L5: the laundry relies on its plugs, and a FRITZ! plug is a device
    that matters by the rules of work package 45 (identifiers of its integration, not a network
    client), as a Shelly plug is (a relay known by its MAC address)."""
    home.off(
        home.device(
            "fritzbox",
            "Waschmaschine",
            {
                "switch.waschmaschine": "on",
                "sensor.waschmaschine_power": "0.8",
                "sensor.waschmaschine_energy": "12.3",
            },
            identifier="11657 0000001",
        ),
        home.device(
            "shelly",
            "Trockner",
            {"switch.trockner": "on", "sensor.trockner_power": "0.5"},
            mac="02:00:00:00:00:0a",
        ),
    )

    await advance(hass, freezer, 61)

    assert shown.messages == [gone("Trockner"), gone("Waschmaschine")]


# ---------------------------------------------------------------------------------------------
# The labels
# ---------------------------------------------------------------------------------------------


async def test_the_label_cave_ignore_silences_any_device(
    hass: HomeAssistant,
    home: Home,
    shown: Shown,
    phone: list[ServiceCall],
    freezer: FrozenDateTimeFactory,
) -> None:
    """A thermostat with the label: neither unavailable nor its low battery, in percent or as
    the low-battery flag that a FRITZ! thermostat has."""
    thermostat = home.device(
        "fritzbox",
        "Heizung Bad",
        {
            "climate.heizung_bad": "heat",
            "sensor.heizung_bad_battery": "80",
            "binary_sensor.heizung_bad_battery_low": "off",
        },
        identifier="11960 0000001",
    )
    hass.states.async_set(
        thermostat[1],
        "10",
        {"device_class": "battery", "unit_of_measurement": "%", "friendly_name": "Heizung Bad"},
    )
    hass.states.async_set(
        thermostat[2], "on", {"device_class": "battery", "friendly_name": "Heizung Bad battery"}
    )
    home.label(thermostat[0], "Cave ignore")
    await advance(hass, freezer, 1)
    assert entries(hass, BATTERY) == []

    home.off(thermostat)
    await advance(hass, freezer, 61)

    assert entries(hass) == []
    assert shown.current == {}
    assert phone == []


async def test_the_label_cave_watch_reports_a_network_client(
    hass: HomeAssistant, home: Home, shown: Shown, freezer: FrozenDateTimeFactory
) -> None:
    """A PC the owner wants to hear of, also where it also has "Cave ignore"."""
    pc = home.client("PC", "02:00:00:00:00:02", tracker=False)
    home.label(pc[0], "Cave watch")
    home.off(pc)
    await advance(hass, freezer, 61)
    assert shown.messages == [gone("PC")]

    home.label(pc[0], "Cave ignore")
    await advance(hass, freezer, 1)
    assert shown.messages == [gone("PC")]


async def test_the_label_cave_watch_checks_a_phones_battery(
    hass: HomeAssistant, home: Home, shown: Shown, freezer: FrozenDateTimeFactory
) -> None:
    """A tablet with the Home Assistant app on the wall: its battery, in percent and as a
    low-battery flag, is checked once watched, also with "Cave ignore"."""
    tablet = home.device(
        "mobile_app",
        "Wall tablet",
        {"sensor.wall_tablet_battery_level": "80", "binary_sensor.wall_tablet_battery_low": "off"},
        identifier="t",
    )
    # `integration_entities('mobile_app')` asks which integration added an entity, which Home
    # Assistant records for every entity a platform adds; the test records it by hand.
    for entity_id in tablet:
        entity_sources(hass)[entity_id] = {"domain": "mobile_app", "custom_component": False}
    battery = {"device_class": "battery", "unit_of_measurement": "%", "friendly_name": "Tablet"}
    hass.states.async_set(tablet[0], "15", battery)
    flag = {"device_class": "battery", "friendly_name": "Tablet battery"}
    hass.states.async_set(tablet[1], "on", flag)
    await advance(hass, freezer, 1)
    assert entries(hass, BATTERY) == []

    low = ["Tablet battery reports a low battery", "Tablet is at 15 %"]
    home.label(tablet[0], "Cave watch")
    await advance(hass, freezer, 1)
    assert entries(hass, BATTERY) == low

    home.label(tablet[0], "Cave ignore")
    await advance(hass, freezer, 1)
    assert entries(hass, BATTERY) == low


async def test_the_label_is_found_by_its_name_or_by_its_id(
    hass: HomeAssistant, home: Home, shown: Shown, freezer: FrozenDateTimeFactory
) -> None:
    """The first "Cave ignore" gets the ID cave_ignore and is renamed: found by its ID. A new
    label "cave IGNORE" then gets the ID cave_ignore_2: found by its name, in other letters.
    "cave: watch" gets the ID cave_watch. A label of another name is neither."""
    labels = lr.async_get(hass)
    by_id = home.device("fritzbox", "Heizung 1", {"climate.heizung_1": "heat"}, identifier="1")
    home.label(by_id[0], "Cave ignore")
    renamed = labels.async_get_label("cave_ignore")
    assert renamed is not None
    labels.async_update(renamed.label_id, name="Nicht melden")
    by_name = home.device("fritzbox", "Heizung 2", {"climate.heizung_2": "heat"}, identifier="2")
    home.label(by_name[0], "cave IGNORE")
    assert label_id(hass, "Cave ignore") == "cave_ignore_2"
    other = home.device("fritzbox", "Heizung 3", {"climate.heizung_3": "heat"}, identifier="3")
    home.label(other[0], "Ignore")
    pc = home.client("PC", "02:00:00:00:00:02", tracker=False)
    home.label(pc[0], "cave: watch")
    assert label_id(hass, "cave: watch") == "cave_watch"
    home.off(by_id, by_name, other, pc)

    await advance(hass, freezer, 61)

    assert entries(hass) == [gone("Heizung 3"), gone("PC")]


# ---------------------------------------------------------------------------------------------
# A device that stops mattering, and one whose relevance is not known for a while
# ---------------------------------------------------------------------------------------------


async def test_an_entry_of_a_device_that_stops_mattering_goes_without_a_push(
    hass: HomeAssistant,
    home: Home,
    shown: Shown,
    phone: list[ServiceCall],
    freezer: FrozenDateTimeFactory,
) -> None:
    """The person no longer has the tracker, or the device gets "Cave ignore": the entry
    goes at the next check, its notification is dismissed, and the phone is told nothing."""
    first = home.client("Old phone", "02:00:00:00:00:07")
    second = home.device("fritzbox", "Heizung", {"climate.heizung": "heat"}, identifier="1")
    hass.states.async_set("person.max", "home", {"device_trackers": [first[0]]})
    home.off(first, second)
    await advance(hass, freezer, 61)
    assert shown.messages == [gone("Heizung"), gone("Old phone")]
    pushed = len(phone)

    hass.states.async_set("person.max", "home", {"device_trackers": []})
    home.label(second[0], "Cave ignore")
    await advance(hass, freezer, 1)

    assert entries(hass) == []
    assert shown.current == {}
    assert sorted(shown.removed) == sorted(
        f"cave_unavailable_{home.device_of(entity_id)}" for entity_id in (first[0], second[0])
    )
    assert len(phone) == pushed


@pytest.mark.parametrize(
    ("entity_id", "state", "names"),
    [
        (OCCUPIED, "on", lambda ids: {"presence": ids}),
        (GARAGE, "closed", lambda ids: {"phones": ids, "arrival_entity": None}),
    ],
    ids=["heating", "garage door"],
)
async def test_while_the_heating_or_the_door_is_unavailable_clients_keep_their_entries(
    hass: HomeAssistant,
    home: Home,
    shown: Shown,
    phone: list[ServiceCall],
    freezer: FrozenDateTimeFactory,
    entity_id: str,
    state: str,
    names: Callable[[list[str]], dict[str, object]],
) -> None:
    """The occupancy sensor or the garage door unavailable (its integration not loaded, or
    reloading): a client keeps its entry and none gets a new one; once it is back, its list
    decides again."""
    mine = home.client("Max phone", "02:00:00:00:00:04")
    guest = home.client("Guest's phone", "02:00:00:00:00:01")
    hass.states.async_set(entity_id, state, names([mine[0]]))
    home.off(mine)
    await advance(hass, freezer, 61)
    assert shown.messages == [gone("Max phone")]
    pushed = len(phone)

    hass.states.async_set(entity_id, "unavailable")
    home.off(guest)
    await advance(hass, freezer, 61)
    assert shown.messages == [gone("Max phone")]

    hass.states.async_set(entity_id, state, names([]))
    await advance(hass, freezer, 1)
    assert shown.current == {}
    assert len(phone) == pushed


# ---------------------------------------------------------------------------------------------
# With the real heating, and on the dashboard
# ---------------------------------------------------------------------------------------------


async def test_with_the_real_heating_its_presence_phone_is_reported_and_shown_in_the_banner(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, tmp_path: Path
) -> None:
    """cave_heating's own attribute, the package, and the rooms view's banner, which shows the
    entries of the package's sensor: the household's phone, and not the guest's."""
    fake = FakeHome(hass)
    await fake.async_setup()
    devices = Home(hass)
    mine = devices.client("Max phone", "02:00:00:00:00:04")
    guest = devices.client("Guest's phone", "02:00:00:00:00:01")
    await fake.thermostat("climate.trv", target=21.0)
    heating = config(room("living_room", "climate.trv", name="Wohnzimmer"), presence=[mine[0]])
    await fake.start(heating)
    await load_package(hass, freezer)
    devices.off(mine, guest)
    await advance(hass, freezer, 61)

    assert entries(hass) == [gone("Max phone")]

    source = tmp_path / "heating.yaml"
    source.write_text(yaml.safe_dump(heating, sort_keys=False))
    banner = yaml.safe_load(render_file(source))["views"][0]["sections"][0]["cards"][0]
    text = str(Template(banner["content"], hass).async_render(parse_result=False))
    assert f"- {gone('Max phone')}" in text
    assert "Guest" not in text

    await fake.reload(config(room("living_room", "climate.trv", name="Wohnzimmer")))
    await advance(hass, freezer, 1)
    assert entries(hass) == []


# ---------------------------------------------------------------------------------------------
# The update that brings this: the restart after it
# ---------------------------------------------------------------------------------------------


@START_SECONDS
async def test_after_the_update_a_guests_phone_reported_before_is_gone_and_nothing_is_pushed(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    phone: list[ServiceCall],
    start_second: float,
) -> None:
    """The sensor restores the entries of the release before, a guest's phone among them, and
    a thermostat that is still gone: the phone's entry goes at the start, without a push and
    without coming back, and the thermostat's stays, shown again and not pushed again."""
    home = Home(hass)
    guest = home.client("Guest's phone", "02:00:00:00:00:01")
    thermostat = home.device("fritzbox", "Heizung", {"climate.heizung": "heat"}, identifier="1")
    home.off(guest, thermostat)
    restored = {
        home.device_of(guest[0]): gone("Guest's phone"),
        home.device_of(thermostat[0]): gone("Heizung"),
    }
    shown, _ = await real_start(hass, freezer, start_second, {"unavailable": restored})

    await advance(hass, freezer, 5)

    assert entries(hass) == [gone("Heizung")]
    assert shown.messages == [gone("Heizung")]
    assert phone == []


async def test_the_weather_services_device_is_never_reported(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, shown: Shown, phone: list[ServiceCall]
) -> None:
    """The DWD's device is named after the place, and cave_dwd says itself since when there is no
    news (concept section 22.3, U7). Its entities are unavailable while the service is."""
    home = Home(hass)
    entry = home._entry("dwd_weather_warnings")
    device = home.devices.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={("dwd_weather_warnings", "899999999")},
        name="Zzyzxingen",
    )
    home._entity(entry, device, "sensor", "dwd_current", "unavailable")
    other = home.devices.async_get_or_create(
        config_entry_id=home.fritz.entry_id, identifiers={("fritz", "plug")}, name="Plug"
    )
    home._entity(home.fritz, other, "switch", "plug", "unavailable")

    await advance(hass, freezer, minutes=62)

    state = hass.states.get(UNAVAILABLE)
    assert list(state.attributes["entries"].values()) == [gone("Plug")]
    assert not [call for call in phone if "Zzyzxingen" in str(call.data)]
