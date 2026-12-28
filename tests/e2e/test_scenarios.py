"""The heating scenarios of concept section 8 on the running demo: real images, simulated devices.

``./cave demo`` has started the stack with the simulators and the demo home's
``sim/demo/heating.yaml`` (timings in seconds). Each scenario acts the way a person or a device
would, through Home Assistant's API or the simulators' control API, and waits for the outcome
with a limit, never for a fixed time. Outcomes are checked at both ends: what the room thermostat
in Home Assistant decides, and what the simulated device then has, Zigbee and FRITZ! alike.

The scenarios of the update in Home Assistant (concept section 4.6) write the server's files
themselves, since the demo has no systemd to take a request.

The tests run in the order written; each leaves the home as it found it. Those of the costs
enter readings of the demo's heat cost allocators (``sim/demo/costs.yaml``), look at the costs,
and receive the hall's allocator by radio (work package 30).
"""

from __future__ import annotations

import json
import re
import secrets
import subprocess
import time
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
import pytest_socket

from cave_ops.commands.demo import (
    ARRIVAL_SWITCHES,
    COOLING_SWITCHES,
    GUEST_SWITCH,
    OVERLAY,
    PRESENCE_SWITCH,
    PROJECT,
)
from cave_ops.ha import HAClient, HAError
from custom_components.cave_cooling.schema import load_file as load_cooling
from custom_components.cave_cooling.schema import load_heating_rooms
from custom_components.cave_garage.schema import load_file as load_garage
from custom_components.cave_heating.schema import load_file
from tests.e2e import demo_optional

FORM = "application/x-www-form-urlencoded"

COMFORT, ECO, AWAY, BOOST = 21.0, 17.5, 16.0, 25.0
DEMO_HEATING = load_file(Path(__file__).parents[2] / "sim" / "demo" / "heating.yaml")
TIMING = DEMO_HEATING.timing
AWAY_DELAY = DEMO_HEATING.away_delay.total_seconds()
CONFIRM_TIMEOUT = TIMING.confirm_timeout.total_seconds()
MANUAL_SETTLE = TIMING.manual_settle.total_seconds()

# Room -> its thermostats: (Home Assistant entity, simulator device ID, family).
ROOMS = {
    "living_room": (
        ("climate.wohnzimmer_heizung_fenster", "wohnzimmer_heizung_fenster", "zigbee"),
        ("climate.wohnzimmer_heizung_tuer", "wohnzimmer_heizung_tuer", "zigbee"),
    ),
    "bedroom": (("climate.schlafzimmer_heizung", "schlafzimmer_heizung", "zigbee"),),
    "bathroom": (("climate.bad_heizung", "bad_heizung", "fritz"),),
}
SCHEDULES = {
    "living_room": "living_room_heating",
    "bedroom": "bedroom_heating",
    "bathroom": "bathroom_heating",
}
ALL_DAY = [{"from": "00:00:00", "to": "24:00:00"}]
DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


@pytest.fixture(scope="module", autouse=True)
def demo_stack(e2e_stack: str) -> None:
    if e2e_stack != "demo":
        pytest.skip("the scenarios need the demo: CAVE_E2E=demo")


class Home:
    """What the scenarios do and look at, on top of the stack's APIs."""

    def __init__(self, stack: Any, wait_until: Callable[..., Any]) -> None:
        self.ready = 0.0  # when the demo was settled: every room at comfort, all confirmed
        self.stack = stack
        self.wait_until = wait_until
        self.api = stack.api()

    # --- Home Assistant
    def state(self, entity_id: str) -> dict[str, Any]:
        state = self.api.get_state(entity_id)
        assert state is not None, f"{entity_id} does not exist"
        return state

    def call(self, domain: str, service: str, **data: Any) -> None:
        self.api.call_service(domain, service, data)

    def room(self, room: str) -> dict[str, Any]:
        return self.state(f"climate.cave_{room}")

    def reason(self, room: str) -> str:
        return str(self.state(f"sensor.cave_{room}_reason")["state"])

    def statuses(self, room: str) -> dict[str, str]:
        return dict(self.state(f"binary_sensor.cave_{room}_problem")["attributes"]["thermostats"])

    def poll_fritzbox(self) -> None:
        """Make Home Assistant ask the FRITZ!Box now instead of at its next 30 s poll."""
        self.call("homeassistant", "update_entity", entity_id="climate.bad_heizung")

    def set_schedule(self, room: str, on: bool) -> None:
        """The room's schedule on or off all week, as an edit in the UI would make it."""
        (items,) = self.stack.ws(("schedule/list", {}))
        item = next(i for i in items if i["id"] == SCHEDULES[room])
        days = {day: ALL_DAY if on else [] for day in DAYS}
        self.stack.ws(
            (
                "schedule/update",
                {"schedule_id": item["id"], "name": item["name"], "icon": item["icon"], **days},
            )
        )
        self.wait_until(
            lambda: self.state(f"schedule.{SCHEDULES[room]}")["state"] == ("on" if on else "off"),
            f"schedule.{SCHEDULES[room]} to be {'on' if on else 'off'}",
            10,
        )

    # --- the simulated devices
    def device_target(self, device: str) -> object:
        """What the device itself is set to: a temperature, or "off"."""
        found = self.stack.device(device)
        state = found["state"]
        if found["family"] == "fritz":
            return state["target_temperature"]
        # Sonoff: system_mode off. Bosch BTH-RA: operating_mode pause, from which Home Assistant's
        # climate mode off comes (sim/cave_sim/zigbee/devices.py, BoschTrv).
        if state.get("system_mode") == "off" or state.get("operating_mode") == "pause":
            return "off"
        return state["occupied_heating_setpoint"]

    def set_commands(self, device: str) -> int:
        """How many set commands the fake FRITZ!Box has received for ``device``."""
        return int(self.stack.device(device)["set_commands"])

    # --- waiting for outcomes
    def room_at(self, room: str, target: float, reason: str, timeout: float = 30) -> None:
        def reached() -> bool:
            climate = self.room(room)
            return (
                climate["attributes"].get("temperature") == target and self.reason(room) == reason
            )

        self.wait_until(reached, f"room {room} to be at {target} °C ({reason})", timeout)

    def devices_at(self, room: str, target: object, timeout: float = 60) -> None:
        """Every thermostat of the room has ``target`` on the device and confirmed it."""

        def reached() -> bool:
            if any(family == "fritz" for _, _, family in ROOMS[room]):
                self.poll_fritzbox()
            on_devices = all(self.device_target(d) == target for _, d, _ in ROOMS[room])
            confirmed = all(status == "ok" for status in self.statuses(room).values())
            return on_devices and confirmed

        self.wait_until(reached, f"the thermostats of {room} to be at {target}, confirmed", timeout)


@pytest.fixture(scope="module")
def home(stack: Any, wait_until: Callable[..., Any]) -> Home:
    """The demo, brought to a known state: everyone home, every schedule on, all at comfort."""
    # Home Assistant's test plugin blocks sockets before each test, and its `socket_enabled`
    # fixture (conftest's `network`) is set up after module fixtures like this one.
    pytest_socket.enable_socket()
    home = Home(stack, wait_until)
    home.wait_until(
        lambda: all(home.api.get_state(f"climate.cave_{room}") for room in ROOMS),
        "cave_heating's room thermostats",
        60,
    )
    home.call("input_boolean", "turn_on", entity_id=PRESENCE_SWITCH[0])
    home.call("select", "select_option", entity_id="select.cave_home_mode", option="auto")
    for room in ROOMS:
        home.set_schedule(room, on=True)
    for room in ROOMS:
        home.room_at(room, COMFORT, "comfort")
        home.devices_at(room, COMFORT, timeout=90)
    home.ready = time.monotonic()
    return home


# ------------------------------------------------------------------------------------ scenarios
def test_the_demo_starts_with_both_families_under_control(home: Home) -> None:
    for room, thermostats in ROOMS.items():
        assert home.statuses(room) == {entity: "ok" for entity, _, _ in thermostats}
        assert home.state(f"binary_sensor.cave_{room}_problem")["state"] == "off"
    assert home.state("binary_sensor.cave_home_occupied")["state"] == "on"
    # FRITZ!SmartHome is set up against the fake FRITZ!Box; FRITZ!Box Tools is not (no TR-064).
    entries = home.api.request("GET", "/api/config/config_entries/entry")
    domains = {entry["domain"]: entry["state"] for entry in entries}
    assert domains["fritzbox"] == "loaded"
    assert "fritz" not in domains
    # The heating dashboard is the one generated for the demo home, not the placeholder.
    (dashboard,) = home.stack.ws(("lovelace/config", {"url_path": "cave-heating"}))
    text = json.dumps(dashboard)
    for room in ROOMS:
        assert f"climate.cave_{room}" in text
    assert "No rooms yet" not in text
    # Home Assistant's own dashboards show each room, the cooled room and the door once: what the
    # system stands in for is hidden there (work package 46).
    hidden = [entity for thermostats in ROOMS.values() for entity, _, _ in thermostats]
    hidden += [AIR_CONDITIONER, GARAGE.relay]
    entries = home.stack.ws(
        *(("config/entity_registry/get", {"entity_id": entity}) for entity in hidden)
    )
    assert {entry["entity_id"]: entry["hidden_by"] for entry in entries} == dict.fromkeys(
        hidden, "integration"
    )


def test_every_optional_block_and_file_of_the_demo_is_loaded(home: Home) -> None:
    expected = {e: s for shown in demo_optional.SHOWN.values() for e, s in shown.items()}
    wrong: dict[str, object] = {}

    def all_shown() -> bool:
        wrong.clear()
        for entity, states in expected.items():
            found = home.api.get_state(entity)
            state = None if found is None else found["state"]
            if state is None or (state == "unavailable" if states is None else state not in states):
                wrong[entity] = state
        return not wrong

    try:
        home.wait_until(all_shown, "the entities of the demo's optional parts", 90)
    except AssertionError as error:
        raise AssertionError(f"{error}: {wrong}") from None
    # The automations of the new files are there and on.
    automations = [
        state
        for state in home.api.request("GET", "/api/states")
        if state["entity_id"].startswith("automation.")
    ]
    for prefix in demo_optional.AUTOMATION_IDS:
        found = [a for a in automations if a["attributes"].get("id", "").startswith(prefix)]
        assert found, f"no automation {prefix}*"
        assert [a["entity_id"] for a in found if a["state"] != "on"] == []
    # A file the integration cannot use, or an entity it cannot find, ends in a repair notice.
    (repairs,) = home.stack.ws(("repairs/list_issues", {}))
    assert [
        issue["issue_id"]
        for issue in repairs["issues"]
        if issue["domain"] in ("cave_heating", "cave_batteries", "cave_bins")
    ] == []


def test_schedule_moves_rooms_between_comfort_and_eco(home: Home) -> None:
    for room in ("living_room", "bathroom"):  # Sonoff and FRITZ!
        home.set_schedule(room, on=False)
    for room in ("living_room", "bathroom"):
        home.room_at(room, ECO, "eco")
        home.devices_at(room, ECO, timeout=90)

    for room in ("living_room", "bathroom"):
        home.set_schedule(room, on=True)
    for room in ("living_room", "bathroom"):
        home.room_at(room, COMFORT, "comfort")
        home.devices_at(room, COMFORT, timeout=90)


def test_an_open_window_pauses_the_room_and_closing_it_resumes(home: Home) -> None:
    home.stack.control("POST", "/api/devices/wohnzimmer_fenster/window", {"open": True})

    home.wait_until(
        lambda: home.state("binary_sensor.cave_living_room_window_open")["state"] == "on",
        "the window pause to start",
        30,
    )
    assert home.reason("living_room") == "window"
    # The radiators are off; the room still shows the target it returns to.
    home.devices_at("living_room", "off")
    assert home.room("living_room")["attributes"]["temperature"] == COMFORT

    home.stack.control("POST", "/api/devices/wohnzimmer_fenster/window", {"open": False})

    home.wait_until(
        lambda: home.state("binary_sensor.cave_living_room_window_open")["state"] == "off",
        "the window pause to end",
        30,
    )
    home.room_at("living_room", COMFORT, "comfort")
    home.devices_at("living_room", COMFORT)


def test_away_sets_back_every_room_and_coming_home_restores_them(home: Home) -> None:
    home.call("input_boolean", "turn_off", entity_id=PRESENCE_SWITCH[0])

    home.wait_until(
        lambda: home.state("binary_sensor.cave_home_occupied")["state"] == "off",
        "the home to count as away after the away delay",
        30,
    )
    for room in ROOMS:
        home.room_at(room, AWAY, "away")
    for room in ROOMS:  # the Bosch, both Sonoffs and the FRITZ!
        home.devices_at(room, AWAY, timeout=90)

    home.call("input_boolean", "turn_on", entity_id=PRESENCE_SWITCH[0])

    home.wait_until(
        lambda: home.state("binary_sensor.cave_home_occupied")["state"] == "on",
        "the home to count as occupied",
        30,
    )
    for room in ROOMS:
        home.room_at(room, COMFORT, "comfort")
    for room in ROOMS:
        home.devices_at(room, COMFORT, timeout=90)


def test_guest_mode_keeps_the_home_occupied_after_everybody_has_left(home: Home) -> None:
    def occupied() -> str:
        return str(home.state("binary_sensor.cave_home_occupied")["state"])

    try:
        home.call("input_boolean", "turn_on", entity_id=GUEST_SWITCH[0])
        home.call("input_boolean", "turn_off", entity_id=PRESENCE_SWITCH[0])
        # That nothing happens cannot be waited for: watch for twice the away delay.
        until = time.monotonic() + 2 * AWAY_DELAY
        while time.monotonic() < until:
            assert occupied() == "on"
            time.sleep(0.5)

        # Without the guest the same absence counts, the away delay from now (G2).
        home.call("input_boolean", "turn_off", entity_id=GUEST_SWITCH[0])
        home.wait_until(lambda: occupied() == "off", "the home to count as away", 30)
    finally:
        home.call("input_boolean", "turn_on", entity_id=PRESENCE_SWITCH[0])
        home.call("input_boolean", "turn_off", entity_id=GUEST_SWITCH[0])
        home.wait_until(lambda: occupied() == "on", "the home to count as occupied", 30)
        for room in ROOMS:
            home.room_at(room, COMFORT, "comfort")
        for room in ROOMS:
            home.devices_at(room, COMFORT, timeout=90)
        # The camera's rule watched the empty home; it is off again with somebody there.
        home.wait_until(
            lambda: home.state("switch.demo_camera_motion_detection")["state"] == "off",
            "the camera's detection to be off again",
            90,
        )


def test_boost_heats_for_its_duration_and_then_ends(home: Home) -> None:
    home.call("cave_heating", "boost", entity_id="climate.cave_bedroom", duration="00:00:15")

    home.room_at("bedroom", BOOST, "boost")
    assert home.room("bedroom")["attributes"]["boost_until"]
    home.devices_at("bedroom", BOOST)  # the Bosch

    home.room_at("bedroom", COMFORT, "comfort", timeout=45)
    home.devices_at("bedroom", COMFORT)


def test_the_room_sensor_feeds_the_thermostats(home: Home) -> None:
    home.stack.control("POST", "/api/rooms/living_room/temperature", {"temperature": 23.4})
    home.stack.control("POST", "/api/rooms/bedroom/temperature", {"temperature": 22.6})

    def sensor(name: str) -> float:
        return float(home.state(f"sensor.{name}_temperature")["state"])

    home.wait_until(
        lambda: abs(sensor("wohnzimmer") - 23.4) < 0.5 and abs(sensor("schlafzimmer") - 22.6) < 0.5,
        "the room sensors to report the new temperatures",
        60,
    )

    def fed() -> bool:
        room = sensor("wohnzimmer")
        sonoffs = all(
            abs(home.stack.device(d)["state"]["external_temperature_input"] - room) <= 0.1
            for d in ("wohnzimmer_heizung_fenster", "wohnzimmer_heizung_tuer")
        )
        bosch = home.stack.device("schlafzimmer_heizung")["state"]["remote_temperature"]
        return sonoffs and abs(bosch - sensor("schlafzimmer")) <= 0.2

    home.wait_until(fed, "the room temperatures to reach the thermostats' inputs", 60)
    # The thermostats regulate on what they were fed.
    for device in ("wohnzimmer_heizung_fenster", "wohnzimmer_heizung_tuer"):
        found = home.stack.device(device)
        assert abs(found["regulation_temperature"] - sensor("wohnzimmer")) <= 0.5


def test_a_slow_fritz_thermostat_is_waited_for_not_resent_to(home: Home) -> None:
    # The box reports the new setpoint after 40 s: longer than confirm_timeout, after which a
    # fast thermostat's command is resent, and shorter than confirm_timeout_slow.
    delay = 40
    assert CONFIRM_TIMEOUT < delay < TIMING.confirm_timeout_slow.total_seconds() - 30
    home.stack.control("POST", "/api/fritzbox", {"report_delay": delay})
    try:
        commands_before = home.set_commands("bad_heizung")
        sent = time.monotonic()
        home.call("climate", "set_temperature", entity_id="climate.cave_bathroom", temperature=23)
        home.room_at("bathroom", 23.0, "override")

        seen: set[str] = set()

        def confirmed() -> bool:
            home.poll_fritzbox()
            status = home.statuses("bathroom")["climate.bad_heizung"]
            seen.add(status)
            reported = home.stack.device("bad_heizung")["state"]["reported_target_temperature"]
            return status == "ok" and reported == 23.0

        home.wait_until(confirmed, "the slow FRITZ! thermostat to confirm 23 °C", 120)
        took = time.monotonic() - sent
        assert took > CONFIRM_TIMEOUT  # longer than a fast thermostat may take
        # Exactly one command for the change: waited for, not resent after confirm_timeout.
        assert home.set_commands("bad_heizung") - commands_before == 1
        assert "pending" in seen
        assert "unresponsive" not in seen
        assert home.state("binary_sensor.cave_bathroom_problem")["state"] == "off"
        assert home.state("climate.bad_heizung")["attributes"]["temperature"] == 23.0
    finally:
        home.stack.control("POST", "/api/fritzbox", {"report_delay": 0})
        home.call("cave_heating", "resume_schedule", entity_id="climate.cave_bathroom")
    home.room_at("bathroom", COMFORT, "comfort")
    home.devices_at("bathroom", COMFORT, timeout=90)


def test_a_dial_turned_on_a_thermostat_becomes_the_rooms_override(home: Home) -> None:
    # A dial turned within confirm_timeout of a start is put back, not adopted
    # (custom_components/cave_heating/README.md); the demo has been settled for longer.
    settled = home.ready + CONFIRM_TIMEOUT + 2
    home.wait_until(lambda: time.monotonic() > settled, "the start's confirm_timeout to pass", 60)

    home.stack.control("POST", "/api/devices/wohnzimmer_heizung_fenster/dial", {"target": 23.5})

    home.room_at("living_room", 23.5, "override", timeout=MANUAL_SETTLE + 30)
    assert home.room("living_room")["attributes"]["override_until"]
    home.devices_at("living_room", 23.5)  # the other Sonoff follows the dial

    home.call("cave_heating", "resume_schedule", entity_id="climate.cave_living_room")
    home.room_at("living_room", COMFORT, "comfort")
    home.devices_at("living_room", COMFORT)


def test_a_zigbee_thermostat_that_goes_offline_is_brought_in_line_when_it_returns(
    home: Home,
) -> None:
    home.stack.control(
        "POST", "/api/devices/wohnzimmer_heizung_tuer/availability", {"online": False}
    )
    home.wait_until(
        lambda: home.statuses("living_room")["climate.wohnzimmer_heizung_tuer"] == "unavailable",
        "the room to see the thermostat unavailable",
        30,
    )
    # The room carries on with its other thermostat.
    home.set_schedule("living_room", on=False)
    home.room_at("living_room", ECO, "eco")
    home.wait_until(
        lambda: home.device_target("wohnzimmer_heizung_fenster") == ECO,
        "the available thermostat to follow",
        30,
    )
    assert home.device_target("wohnzimmer_heizung_tuer") == COMFORT  # out of reach meanwhile
    assert home.room("living_room")["state"] == "heat"

    home.stack.control(
        "POST", "/api/devices/wohnzimmer_heizung_tuer/availability", {"online": True}
    )

    home.devices_at("living_room", ECO)  # brought in line on its return
    home.set_schedule("living_room", on=True)
    home.room_at("living_room", COMFORT, "comfort")
    home.devices_at("living_room", COMFORT)


def test_a_fritz_thermostat_that_goes_offline_is_brought_in_line_when_it_returns(
    home: Home,
) -> None:
    home.stack.control("POST", "/api/devices/bad_heizung/availability", {"online": False})

    def gone() -> bool:
        home.poll_fritzbox()
        return home.room("bathroom")["state"] == "unavailable"

    home.wait_until(gone, "the bathroom, whose only thermostat is gone, to be unavailable", 60)
    assert home.statuses("bathroom")["climate.bad_heizung"] == "unavailable"
    # The room's target changes while the thermostat is gone; nothing can be sent to it.
    commands_while_gone = home.set_commands("bad_heizung")
    home.set_schedule("bathroom", on=False)
    home.wait_until(lambda: home.reason("bathroom") == "eco", "the bathroom to be at eco", 30)
    home.poll_fritzbox()
    assert home.device_target("bad_heizung") == COMFORT
    assert home.set_commands("bad_heizung") == commands_while_gone

    home.stack.control("POST", "/api/devices/bad_heizung/availability", {"online": True})

    def back() -> bool:
        home.poll_fritzbox()
        return home.room("bathroom")["state"] == "heat"

    home.wait_until(back, "the bathroom to be back", 60)
    home.devices_at("bathroom", ECO, timeout=90)  # brought in line on its return
    assert home.set_commands("bad_heizung") > commands_while_gone
    home.set_schedule("bathroom", on=True)
    home.room_at("bathroom", COMFORT, "comfort")
    home.devices_at("bathroom", COMFORT, timeout=90)


# --- the garage door (work packages 21 and 22) ------------------------------------------------

GARAGE = load_garage(Path(__file__).parents[2] / "sim" / "demo" / "garage.yaml")
TRAVEL = GARAGE.travel_time.total_seconds()
COVER = "cover.cave_garage_door"
ARRIVAL_SWITCH = "switch.cave_garage_arrival_opening"
GARAGE_PROBLEM = "binary_sensor.cave_garage_problem"
PHONE_HOME, PHONE_IN_CAR = (entity for entity, _ in ARRIVAL_SWITCHES)
CONTACT = "binary_sensor.garage_input_0"


def garage(home: Home) -> dict[str, Any]:
    result: dict[str, Any] = home.stack.control("GET", "/api/garage")
    return result


def sent(home: Home) -> tuple[int, int]:
    """Impulses the door got through the relay, and commands the Shelly received at all."""
    found = garage(home)
    return int(found["door"]["impulses"]["relay"]), int(found["shelly"]["set_commands"])


def door_is(home: Home, wanted: str) -> None:
    """Bring the simulated door to ``wanted`` (closed or open) with the remote, which the
    system does not see, and wait until cave_garage shows it and takes commands again. A door
    still moving is let finish first: an impulse would stop it on the way."""
    home.wait_until(
        lambda: garage(home)["door"]["state"] in ("closed", "open"),
        "the door to finish its travel",
        TRAVEL + 10,
    )
    if garage(home)["door"]["state"] != wanted:
        home.stack.control("POST", "/api/garage/remote", {})
    home.wait_until(
        lambda: garage(home)["door"]["state"] == wanted, f"the door to be {wanted}", TRAVEL + 10
    )
    home.wait_until(
        lambda: (
            home.state(COVER)["state"] == wanted
            and home.state(COVER)["attributes"].get("blocked_until") is None
        ),
        f"cave_garage to show the door {wanted} and to take commands",
        TRAVEL + 30,
    )
    assert home.state(GARAGE_PROBLEM)["state"] == "off"


def pause(home: Home, seconds: float, why: str) -> None:
    """Let time pass that a rule counts (an away time, a settle time): the one wait for a time."""
    until = time.monotonic() + seconds
    home.wait_until(lambda: time.monotonic() >= until, why, seconds + 5)


def test_the_demos_garage_door_opens_through_home_assistant(home: Home) -> None:
    """The first run set up the simulated Shelly; cave_garage opens the door through it with one
    impulse, and the contact follows. The entity IDs are the ones the device tests record."""
    entries = home.api.request("GET", "/api/config/config_entries/entry?domain=shelly")
    # The garage door's Shelly, and the two plugs of the demo's lamps (work package 64).
    assert sorted((entry["title"], entry["state"]) for entry in entries) == [
        ("Garage", "loaded"),
        ("Wintergarten Lampe", "loaded"),
        ("Wohnzimmer Lampe", "loaded"),
    ]
    door_is(home, "closed")
    assert home.state(CONTACT)["state"] == "on"
    impulses, commands = sent(home)

    home.call("cover", "open_cover", entity_id=COVER)
    home.wait_until(
        lambda: garage(home)["door"]["state"] in ("opening", "open"), "the door to open", 10
    )
    home.wait_until(lambda: home.state(CONTACT)["state"] == "off", "the contact to open", 10)
    home.wait_until(lambda: home.state("switch.garage")["state"] == "off", "the relay off", 10)
    # One impulse; two commands: the relay's on and this system's off a second later (G7).
    home.wait_until(lambda: sent(home) == (impulses + 1, commands + 2), "the system's own off", 10)
    home.wait_until(lambda: garage(home)["door"]["state"] == "open", "the door open", TRAVEL + 10)
    assert home.state(COVER)["attributes"]["last_command_by"] == "person"

    # The remote closes it again, which the Shelly does not see; only the contact tells.
    door_is(home, "closed")
    assert sent(home) == (impulses + 1, commands + 2)


# --- the lamps (work package 64) -----------------------------------------------------------------

LAMPS = ("wohnzimmer_lampe", "wintergarten_lampe")  # sim/demo/lamps.yaml and home.yaml


def plugs(home: Home) -> dict[str, dict[str, Any]]:
    """The simulated plugs, by their slug, as the control API shows them."""
    found: dict[str, dict[str, Any]] = home.stack.control("GET", "/api/plugs")
    return found


def test_leaving_now_switches_both_lamps_off_and_back_home_switches_none_on(home: Home) -> None:
    """Rule B3 on the demo: the lamps' automations that `./cave demo` generated, loaded by Home
    Assistant through the include of configuration.yaml, switch every lamp that is on off when
    the home becomes away, at the plug itself, and coming home switches nothing on."""
    automations = {
        state["entity_id"]: state["state"]
        for state in home.api.states()
        if state["entity_id"].startswith("automation.cave_")
    }
    assert automations["automation.cave_lamps_off_when_the_home_becomes_away"] == "on"
    for lamp in LAMPS:
        home.call("switch", "turn_on", entity_id=f"switch.{lamp}")
    home.wait_until(
        lambda: all(plugs(home)[lamp]["output"] for lamp in LAMPS), "both lamps on, at the plug", 15
    )
    before = {lamp: plugs(home)[lamp]["set_commands"] for lamp in LAMPS}

    home.call("select", "select_option", entity_id="select.cave_home_mode", option="away")
    try:
        home.wait_until(
            lambda: not any(plugs(home)[lamp]["output"] for lamp in LAMPS),
            "both lamps off, at the plug",
            15,
        )
        home.wait_until(
            lambda: all(home.state(f"switch.{lamp}")["state"] == "off" for lamp in LAMPS),
            "both lamps off in Home Assistant",
            15,
        )
        assert {lamp: plugs(home)[lamp]["set_commands"] for lamp in LAMPS} == {
            lamp: count + 1 for lamp, count in before.items()
        }
    finally:
        home.call("select", "select_option", entity_id="select.cave_home_mode", option="auto")
    home.wait_until(
        lambda: home.state("select.cave_home_mode")["state"] == "auto", "the home mode auto", 10
    )
    time.sleep(3)  # long enough for an automation that would switch a lamp on: none does
    assert not any(plugs(home)[lamp]["output"] for lamp in LAMPS)


# --- the laundry (work package 55) ---------------------------------------------------------------

MACHINES = {"washing_machine": "waschmaschine", "dryer": "trockner"}  # sim/demo/laundry.yaml


def laundry_notifications(home: Home) -> dict[str, str]:
    """The laundry's persistent notifications, by id, with their text."""
    (found,) = home.stack.ws(("persistent_notification/get", {}))
    return {
        item["notification_id"]: item["message"]
        for item in found
        if item["notification_id"].startswith("cave_laundry_")
    }


def test_both_machines_run_their_cycles_to_one_notification_each_and_are_emptied(
    home: Home,
) -> None:
    """The demo's short cycles on the simulated FRITZ! plugs, read by Home Assistant's
    FRITZ!SmartHome integration: each machine is running, then done with one notification
    through script.cave_notify; the phone's button "Emptied" empties the washing machine, the
    dashboard's button the dryer; and nothing switched a plug (rule L1)."""
    for plug in MACHINES.values():
        home.stack.control("POST", f"/api/fritz-plugs/{plug}/switch", {"on": True})
    home.stack.control(
        "POST", "/api/fritz-plugs/waschmaschine/cycle", {"cycle": "washing_machine_demo"}
    )
    home.stack.control("POST", "/api/fritz-plugs/trockner/cycle", {"cycle": "dryer_demo"})
    for machine in MACHINES:
        home.wait_until(
            lambda m=machine: home.state(f"sensor.cave_laundry_{m}")["state"] == "running",
            f"the {machine} running",
            90,
        )
    home.wait_until(
        lambda: (
            set(laundry_notifications(home))
            == {"cave_laundry_washing_machine", "cave_laundry_dryer"}
        ),
        "both machines' notifications",
        420,
    )
    messages = laundry_notifications(home)
    assert messages["cave_laundry_washing_machine"].startswith("Waschmaschine is done: ")
    assert messages["cave_laundry_dryer"].startswith("Trockner is done: ")
    # The demo names the costs' price of the measured devices: each run says what it cost.
    for text in messages.values():
        assert text.endswith(" €."), text
    washer = home.state("sensor.cave_laundry_washing_machine")
    assert washer["state"] == "done"

    # The phone's button, as the companion app reports its press.
    ended = int(datetime.fromisoformat(washer["attributes"]["since"]).timestamp())
    home.api.request(
        "POST",
        "/api/events/mobile_app_notification_action",
        {"action": f"CAVE_LAUNDRY_EMPTIED:washing_machine|{ended}"},
    )
    home.wait_until(
        lambda: home.state("sensor.cave_laundry_washing_machine")["state"] == "idle",
        "the washing machine emptied from the phone",
        30,
    )
    # The dashboard's button.
    home.call("button", "press", entity_id="button.cave_laundry_dryer_emptied")
    home.wait_until(
        lambda: home.state("sensor.cave_laundry_dryer")["state"] == "idle",
        "the dryer emptied from the dashboard",
        30,
    )
    assert laundry_notifications(home) == {}
    plugs = home.stack.control("GET", "/api/fritz-plugs")
    assert {plug: plugs[plug]["switch_commands"] for plug in MACHINES.values()} == {
        "waschmaschine": 0,
        "trockner": 0,
    }
    assert all(plugs[plug]["on"] for plug in MACHINES.values())


# --- the air conditioner (work package 24) ------------------------------------------------------

AIR_CONDITIONER = "climate.air_conditioner"


def portasplit(home: Home) -> dict[str, Any]:
    result: dict[str, Any] = home.stack.control("GET", "/api/portasplit")
    return result


def test_the_demos_portasplit_cools_the_bedroom_through_home_assistant(home: Home) -> None:
    """The first run set up the simulated PortaSplit through the Midea integration, which found
    it by discovery through Docker's published UDP port; a command through Home Assistant sets
    the unit, its reply shows in Home Assistant, and the bedroom's temperature follows."""
    entries = home.api.request("GET", "/api/config/config_entries/entry?domain=midea")
    assert [(entry["title"], entry["state"]) for entry in entries] == [
        ("Air Conditioner", "loaded")
    ]
    assert home.state(AIR_CONDITIONER)["state"] == "off"
    assert portasplit(home)["connections"] == 1

    def bedroom() -> float:
        return float(home.stack.control("GET", "/api/state")["rooms"]["bedroom"]["temperature"])

    before = bedroom()
    try:
        home.call(
            "climate",
            "set_temperature",
            entity_id=AIR_CONDITIONER,
            temperature=16,
            hvac_mode="cool",
        )
        home.wait_until(
            lambda: portasplit(home)["mode"] == "cool" and portasplit(home)["target"] == 16.0,
            "the unit to cool to 16 °C",
            10,
        )
        assert portasplit(home)["compressor"] is True
        home.wait_until(
            lambda: home.state(AIR_CONDITIONER)["state"] == "cool", "Home Assistant to show it", 10
        )
        # The room model takes a step a minute; cooling outweighs the bedroom's one radiator.
        start = bedroom()
        home.wait_until(lambda: bedroom() < start, "the bedroom to cool down", 180)
    finally:
        home.call("climate", "set_hvac_mode", entity_id=AIR_CONDITIONER, hvac_mode="off")
        home.wait_until(lambda: portasplit(home)["mode"] == "off", "the unit off again", 10)
        # The scenarios after this one find the bedroom as warm as before.
        home.stack.control("POST", "/api/rooms/bedroom/temperature", {"temperature": before})


def test_the_arrival_rule_opens_once_and_not_twice(home: Home) -> None:
    arrival = GARAGE.arrival
    assert arrival is not None
    away = arrival.away_for.total_seconds()
    settle = arrival.settle_time.total_seconds()
    door_is(home, "closed")
    home.call("input_boolean", "turn_on", entity_id=PHONE_HOME)
    home.call("switch", "turn_on", entity_id=ARRIVAL_SWITCH)
    impulses, _ = sent(home)

    def arrive() -> None:
        home.call("input_boolean", "turn_off", entity_id=PHONE_HOME)
        pause(home, away + 1, "the phone to have been away long enough")
        home.call("input_boolean", "turn_on", entity_id=PHONE_IN_CAR)  # reported on the way
        home.call("input_boolean", "turn_on", entity_id=PHONE_HOME)

    try:
        arrive()
        home.wait_until(
            lambda: garage(home)["door"]["state"] in ("opening", "open"),
            "the arrival to open the door",
            settle + 10,
        )
        assert sent(home)[0] == impulses + 1
        assert home.state(COVER)["attributes"]["last_command_by"] == "arrival"
        door_is(home, "closed")
        # A second arrival within the repeat lock does not open again.
        arrive()
        pause(home, settle + 5, "the second arrival's settle time")
        assert garage(home)["door"]["state"] == "closed"
        assert sent(home)[0] == impulses + 1
    finally:
        home.call("switch", "turn_off", entity_id=ARRIVAL_SWITCH)
        home.call("input_boolean", "turn_on", entity_id=PHONE_HOME)


def restart_home_assistant(home: Home) -> None:
    """``docker compose restart homeassistant`` in the demo's project, then wait until Home
    Assistant runs again with cave_garage set up."""
    subprocess.run(
        [
            "docker",
            "compose",
            "--env-file",
            str(home.stack.env_file),
            "-p",
            PROJECT,
            "-f",
            "compose.yaml",
            "-f",
            OVERLAY,
            "restart",
            "homeassistant",
        ],
        cwd=home.stack.root,
        check=True,
        timeout=300,
    )

    def running() -> bool:
        config = home.api.config()
        return config.get("state") == "RUNNING" and "cave_garage" in config.get("components", [])

    home.wait_until(running, "Home Assistant to run again with cave_garage", 300)


@pytest.mark.parametrize("door", ["closed", "open"])
def test_a_restart_of_home_assistant_sends_no_impulse(home: Home, door: str) -> None:
    """Rule G6, with everything an arrival would need in place, but no arrival."""
    arrival = GARAGE.arrival
    assert arrival is not None
    lock = arrival.repeat_lock

    def unlocked() -> bool:
        """No arrival within the repeat lock, which outlasts a restart: after the arrival's
        scenario it would refuse the very opening this one looks for. The last command does not
        outlast one, but no scenario restarts Home Assistant that soon after an arrival."""
        shown = home.state(COVER)["attributes"]
        if shown["last_command_by"] != "arrival":
            return True
        return datetime.now(UTC) - datetime.fromisoformat(shown["last_command_at"]) > lock

    home.wait_until(unlocked, "the repeat lock to pass", lock.total_seconds() + 10)
    door_is(home, door)
    home.call("input_boolean", "turn_on", entity_id=PHONE_IN_CAR)
    home.call("switch", "turn_on", entity_id=ARRIVAL_SWITCH)
    before = sent(home)
    try:
        restart_home_assistant(home)
        home.wait_until(
            lambda: home.state(COVER)["state"] == door, f"the door to show {door} again", 120
        )
        # The wait after a start (G6) and well beyond: nothing reached the Shelly.
        pause(home, TRAVEL + 10, "one travel time after the start, and more")
        assert sent(home) == before
        assert garage(home)["door"]["state"] == door
        assert home.state(ARRIVAL_SWITCH)["state"] == "on"  # stored at every change
    finally:
        home.call("switch", "turn_off", entity_id=ARRIVAL_SWITCH)
    door_is(home, "closed")


# ------------------------------------------------------------------- the update in Home Assistant
# Concept section 4.6. The demo has no systemd, so nothing takes a request: the scenarios write
# the server's release file themselves and play its part where they need an answer.
UPDATE = "update.cave_system"
CHECK_BUTTON = "button.cave_system_check_for_updates"
INSTALLED_RELEASE, OFFERED_RELEASE = "v2026.12.03.1", "v2026.12.03.2"
PATH_UNIT = "cave-update-request.path"
SET_UP_COMMAND = "sudo /opt/cave/scripts/provision-host.sh"
REQUEST_KEYS = ["format", "kind", "release", "id", "requested_at", "user"]
HEX32 = re.compile(r"[0-9a-f]{32}")


class UpdateFiles:
    """The demo's ``CAVE_DATA/.cave/update/status`` and ``request``, as the server sees them."""

    def __init__(self, data: Path) -> None:
        self.root = data / ".cave" / "update"
        self.status = self.root / "status"
        self.request = self.root / "request"

    def _write(self, name: str, content: dict[str, Any]) -> None:
        temporary = self.status / f".{name}.tmp"
        temporary.write_text(json.dumps(content), encoding="utf-8")
        temporary.rename(self.status / name)

    def write_release(self) -> None:
        now = datetime.now(UTC).isoformat(timespec="seconds")
        self._write(
            "release.json",
            {
                "format": 1,
                "written": now,
                "checked": now,
                "installed": INSTALLED_RELEASE,
                "latest": OFFERED_RELEASE,
                "failed": [],
                "notes": ["WP34: the update in Home Assistant"],
                "notes_url": "",
                "auto_update": False,
                "button": {"state": "ready", "concerned": []},
                "run": None,
            },
        )

    def requests(self) -> list[str]:
        return sorted(path.name for path in self.request.iterdir())

    def waiting(self) -> dict[str, Any] | None:
        try:
            found: dict[str, Any] = json.loads((self.request / "request.json").read_bytes())
        except FileNotFoundError:
            return None
        return found

    def take(self) -> dict[str, Any]:
        """Take the request as the request service does: one rename out of the directory."""
        taken = self.root / "taken.json"
        (self.request / "request.json").rename(taken)
        request: dict[str, Any] = json.loads(taken.read_bytes())
        taken.unlink()
        return request

    def answer(self, request: dict[str, Any], outcome: str, **fields: Any) -> None:
        now = datetime.now(UTC).isoformat(timespec="seconds")
        self._write(
            "last-request.json",
            {
                "format": 1,
                "id": request["id"],
                "kind": request["kind"],
                "release": request["release"],
                "taken": now,
                "waiting": None,
                "outcome": outcome,
                "message": "",
                "newer": None,
                "ended": now,
                "written": now,
                **fields,
            },
        )

    def clear(self) -> None:
        for path in (
            self.status / "release.json",
            self.status / "last-request.json",
            self.request / "request.json",
        ):
            path.unlink(missing_ok=True)


@pytest.fixture(scope="module")
def update_files(home: Home) -> Iterator[UpdateFiles]:
    """A release file with the button ready, shown by ``update.cave_system`` (read every 30 s)."""
    files = UpdateFiles(home.stack.data)
    files.clear()
    files.write_release()
    home.wait_until(
        lambda: home.state(UPDATE)["attributes"].get("latest_version") == OFFERED_RELEASE,
        "update.cave_system to show the release file",
        45,
    )
    yield files
    files.clear()


def summary(home: Home) -> str:
    return str(home.state(UPDATE)["attributes"].get("release_summary") or "")


def ask_until_written(home: Home, files: UpdateFiles, ask: Callable[[], None]) -> dict[str, Any]:
    """Ask for a check until a request is there: at most one a minute, counted from the end of a
    check an earlier scenario may have asked for."""
    deadline = time.monotonic() + 90
    while True:
        ask()
        end = time.monotonic() + 5
        while time.monotonic() < end:
            request = files.waiting()
            if request is not None:
                return request
            time.sleep(0.2)
        if time.monotonic() > deadline:
            pytest.fail("no check request within 90 seconds")


def test_the_update_entry_shows_the_servers_release_file(
    home: Home, update_files: UpdateFiles
) -> None:
    state = home.state(UPDATE)
    attributes = state["attributes"]
    assert state["state"] == "on"
    assert attributes["installed_version"] == INSTALLED_RELEASE
    assert attributes["latest_version"] == OFFERED_RELEASE
    assert attributes["in_progress"] is False
    assert "Manual updates only." in attributes["release_summary"]
    assert "entity_picture" not in attributes
    assert home.state(CHECK_BUTTON)["state"] is not None


def test_an_install_that_nobody_takes_ends_after_60_seconds(
    home: Home, update_files: UpdateFiles
) -> None:
    """The demo has no path unit: an administrator's Install writes one well-formed request, and
    then withdraws it and fails with the message that names the unit."""
    api = home.stack.api(timeout=150)
    started = time.monotonic()
    with ThreadPoolExecutor(max_workers=1) as pool:
        pressed = pool.submit(api.call_service, "update", "install", {"entity_id": UPDATE})
        request = home.wait_until(update_files.waiting, "the install request", 30)
        assert list(request) == REQUEST_KEYS
        assert request["format"] == 1
        assert request["kind"] == "install"
        assert request["release"] == OFFERED_RELEASE
        assert HEX32.fullmatch(request["id"])
        assert datetime.fromisoformat(request["requested_at"]).utcoffset() == timedelta(0)
        assert HEX32.fullmatch(request["user"])  # the owner, whose token the tests use
        assert update_files.requests() == ["request.json"]
        assert home.state(UPDATE)["attributes"]["in_progress"] is True
        with pytest.raises(HAError) as refused:
            pressed.result(timeout=150)
    assert time.monotonic() - started >= 55
    assert refused.value.status == 400
    assert "did not take the request" in str(refused.value)
    assert PATH_UNIT in str(refused.value)
    assert SET_UP_COMMAND in str(refused.value)
    assert update_files.requests() == []
    assert home.state(UPDATE)["attributes"]["in_progress"] is False


def test_home_assistants_check_for_updates_writes_one_check_request(
    home: Home, update_files: UpdateFiles
) -> None:
    """The frontend's "Check for updates": ``homeassistant.update_entity`` on every update
    entity. The test then answers as the server would."""
    updates = [
        state["entity_id"]
        for state in home.api.request("GET", "/api/states")
        if state["entity_id"].startswith("update.")
    ]
    assert UPDATE in updates
    request = ask_until_written(
        home,
        update_files,
        lambda: home.call("homeassistant", "update_entity", entity_id=updates),
    )
    assert list(request) == REQUEST_KEYS
    assert request["kind"] == "check"
    assert request["release"] is None
    assert update_files.requests() == ["request.json"]
    home.wait_until(
        lambda: home.state(UPDATE)["attributes"].get("stage") == "checking", "the stage checking"
    )
    assert home.state(UPDATE)["attributes"]["in_progress"] is False
    update_files.answer(update_files.take(), "checked", newer=False)
    home.wait_until(lambda: "no newer release" in summary(home), "the check's answer", 30)
    assert update_files.requests() == []


def log_in(url: str, username: str, password: str) -> str:
    """Home Assistant's own login, as the browser does it; the user's access token."""
    client_id = f"{url}/"

    def post(path: str, body: bytes, content_type: str) -> dict[str, Any]:
        request = urllib.request.Request(  # noqa: S310 - a fixed http://127.0.0.1 URL
            url + path, data=body, headers={"Content-Type": content_type}, method="POST"
        )
        with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
            found: dict[str, Any] = json.loads(response.read())
            return found

    def post_json(path: str, payload: dict[str, Any]) -> dict[str, Any]:
        return post(path, json.dumps(payload).encode(), "application/json")

    flow = post_json(
        "/auth/login_flow",
        {
            "client_id": client_id,
            "handler": ["homeassistant", None],
            "redirect_uri": f"{url}/?auth_callback=1",
        },
    )
    result = post_json(
        f"/auth/login_flow/{flow['flow_id']}",
        {"client_id": client_id, "username": username, "password": password},
    )
    assert result["type"] == "create_entry", result
    form = {"grant_type": "authorization_code", "code": result["result"], "client_id": client_id}
    tokens = post("/auth/token", urllib.parse.urlencode(form).encode(), FORM)
    return str(tokens["access_token"])


def test_a_user_who_is_not_an_administrator_may_check_but_not_install(
    home: Home, update_files: UpdateFiles
) -> None:
    username = f"e2e-partner-{secrets.token_hex(4)}"
    password = secrets.token_urlsafe(16)
    (created,) = home.stack.ws(
        (
            "config/auth/create",
            {"name": "Partner (end-to-end test)", "group_ids": ["system-users"]},
        )
    )
    user_id = created["user"]["id"]
    try:
        home.stack.ws(
            (
                "config/auth_provider/homeassistant/create",
                {"user_id": user_id, "username": username, "password": password},
            )
        )
        token = log_in(home.stack.url, username, password)
        partner = HAClient(token, base_url=home.stack.url, timeout=30)
        assert partner.get_state(UPDATE) is not None
        with pytest.raises(HAError) as refused:
            partner.call_service("update", "install", {"entity_id": UPDATE})
        assert refused.value.status == 401
        assert update_files.requests() == []

        def press() -> None:
            try:
                partner.call_service("button", "press", {"entity_id": CHECK_BUTTON})
            except HAError as error:
                if error.status != 400:  # 400: within the minute of an earlier check
                    raise

        request = ask_until_written(home, update_files, press)
        assert request["kind"] == "check"
        assert request["user"] == user_id
        update_files.answer(update_files.take(), "checked", newer=False)
        # Home Assistant's own "Check for updates" is allowed too; within the minute it does
        # nothing, and says nothing.
        partner.call_service("homeassistant", "update_entity", {"entity_id": UPDATE})
        assert update_files.requests() == []
    finally:
        home.stack.ws(("config/auth/delete", {"user_id": user_id}))
        (update_files.request / "request.json").unlink(missing_ok=True)


def test_home_assistant_cannot_make_a_device_node(home: Home) -> None:
    """``cap_drop: [ALL]`` without MKNOD: the container that writes into the request directory
    cannot make a device node there or anywhere."""
    done = subprocess.run(
        [
            "docker",
            "compose",
            "--env-file",
            str(home.stack.env_file),
            "-p",
            PROJECT,
            "-f",
            "compose.yaml",
            "-f",
            OVERLAY,
            "exec",
            "-T",
            "homeassistant",
            "mknod",
            "/tmp/cave-e2e-device",  # noqa: S108 - inside the container
            "c",
            "1",
            "3",
        ],
        cwd=home.stack.root,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert done.returncode != 0
    assert "Operation not permitted" in done.stdout + done.stderr


# ----------------------------------------------------------------------------- the summer mode
# Concept section 5.7 on the demo: the simulator's outdoor sensor (sim/README.md) stands in for
# Met.no; sim/demo/heating.yaml makes a day 90 seconds long, two warm days switch the heating off,
# one cold day back on, two missing days make the season unknown, and half a day with values is a
# valid day. Shortened days begin at multiples of their length since the Unix epoch.
SEASON = "sensor.cave_season"
HOME_MODE = "select.cave_home_mode"
DEMO_SUMMER = load_file(Path(__file__).parents[2] / "sim" / "demo" / "heating.yaml").summer
SUMMER_DAY = TIMING.summer_day.total_seconds()
WARM_OUTSIDE, COLD_OUTSIDE = 25.0, 5.0  # the demo home's own outdoor temperature is 5 °C


def outdoor(home: Home, temperature: float | None = None, *, online: bool | None = None) -> None:
    """The simulated outdoor temperature, and whether its sensor is online."""
    if temperature is not None:
        home.stack.control("POST", "/api/outdoor", {"temperature": temperature})
    if online is not None:
        home.stack.control("POST", "/api/outdoor/availability", {"online": online})


def season(home: Home) -> tuple[str, dict[str, Any]]:
    state = home.state(SEASON)
    return str(state["state"]), dict(state["attributes"])


def home_mode(home: Home) -> tuple[str, str]:
    state = home.state(HOME_MODE)
    return str(state["state"]), str(state["attributes"].get("set_by"))


def within_days(days: float) -> float:
    """A limit for something that happens at a day boundary ``days`` whole days from now: the
    running day may need to end first, and the judgement comes just after midnight."""
    return (days + 1) * SUMMER_DAY + 30


def in_the_heating_season(home: Home) -> None:
    """Where every scenario of the summer mode starts and ends: a cold outdoor temperature, the
    sensor online, the heating season, and every room heating at comfort."""
    outdoor(home, COLD_OUTSIDE, online=True)
    home.wait_until(lambda: season(home)[0] == "heating", "the heating season", within_days(1))
    if home_mode(home)[0] != "auto":
        home.call("select", "select_option", entity_id=HOME_MODE, option="auto")
    for room in ROOMS:
        home.room_at(room, COMFORT, "comfort", timeout=60)
        home.devices_at(room, COMFORT, timeout=120)


def test_a_warm_spell_switches_the_heating_off_across_a_restart_and_a_cold_one_back_on(
    home: Home,
) -> None:
    """S2, S3, S5 and S8: warm days switch the home mode to off and every room's reason to
    summer, a restart of Home Assistant in the middle of the streak continues it, and a cold day
    switches the summer mode's own off back to auto."""
    assert DEMO_SUMMER is not None
    in_the_heating_season(home)
    try:
        outdoor(home, WARM_OUTSIDE)
        home.wait_until(
            lambda: season(home)[1]["streak"] >= 1, "the first warm day", within_days(1)
        )
        assert home_mode(home)[0] == "auto"
        # Restart once more than half of the running day has values, so that the day of the
        # restart is a valid warm day however long Home Assistant takes to come back.
        home.wait_until(
            lambda: (time.time() % SUMMER_DAY) >= SUMMER_DAY * DEMO_SUMMER.min_coverage + 5,
            "half of the running day with values",
            SUMMER_DAY,
        )
        streak = season(home)[1]["streak"]
        assert streak == 1, "the restart falls in the middle of the streak"
        stopped = time.time()
        restart_home_assistant(home)
        home.wait_until(lambda: home.api.get_state(SEASON) is not None, "the season again", 60)
        # The day of the restart, the second warm day, is judged at its end, or at the start if
        # Home Assistant came back after it. If it came back only after the day after that had
        # ended as well, that day had no value long enough and is missing, and a missing day
        # judged with the warm one ends the streak (S7): it begins anew and needs two more whole
        # warm days. Home Assistant counts from when it has finished starting, a little after
        # the season is back, hence the margin.
        after_next = (stopped // SUMMER_DAY + 2) * SUMMER_DAY
        continued = time.time() + 20 < after_next
        state, attributes = season(home)
        if continued and state == "heating":
            assert attributes["streak"] >= streak, "the streak is restored"
        # Continued, the off comes within the day; a streak begun anew would need at least two
        # more day boundaries, more than a whole day from now.
        home.wait_until(
            lambda: home_mode(home)[0] == "off",
            "the summer mode's off",
            0.8 * SUMMER_DAY if continued else within_days(DEMO_SUMMER.summer_days),
        )
        assert home_mode(home) == ("off", "summer")
        assert season(home)[0] == "summer"
        for room in ROOMS:
            home.wait_until(lambda room=room: home.reason(room) == "summer", f"{room}: summer", 30)
            home.devices_at(room, "off", timeout=120)

        outdoor(home, COLD_OUTSIDE)
        home.wait_until(lambda: home_mode(home)[0] == "auto", "auto again", within_days(1))
        assert home_mode(home) == ("auto", "summer")
        assert season(home)[0] == "heating"
    finally:
        in_the_heating_season(home)


def test_a_missing_outdoor_temperature_switches_nothing_off_and_a_hand_off_survives_the_cold(
    home: Home,
) -> None:
    """S6 and S7: the sensor offline during a warm spell switches nothing off and makes the
    season unknown; an off set by hand then stays off through a cold spell."""
    assert DEMO_SUMMER is not None
    in_the_heating_season(home)
    try:
        outdoor(home, WARM_OUTSIDE, online=False)
        home.wait_until(
            lambda: home.state("sensor.cave_outdoor_temperature")["state"] == "unavailable",
            "the outdoor temperature to be unavailable",
            30,
        )

        def unknown() -> bool:
            assert home_mode(home)[0] == "auto", "missing data switched the heating off"
            return season(home)[0] == "unknown"

        home.wait_until(unknown, "the season to be unknown", within_days(DEMO_SUMMER.missing_days))
        assert season(home)[1]["weather"] == "missing"
        assert home_mode(home)[0] == "auto"

        home.call("select", "select_option", entity_id=HOME_MODE, option="off")
        assert home_mode(home) == ("off", "hand")
        outdoor(home, COLD_OUTSIDE, online=True)
        home.wait_until(lambda: season(home)[0] == "heating", "the heating season", within_days(1))
        assert home_mode(home) == ("off", "hand"), "a hand off is never switched to auto"
        for room in ROOMS:
            assert home.reason(room) == "summer"
    finally:
        in_the_heating_season(home)


# ------------------------------------------------------------------------- the heating insights
# Concept section 5.8 on the demo: sim/demo/heating.yaml makes the insights' days an hour long
# (timing.insights_day); a figure is shown to a tenth of an hour and updated every minute.
WINDOW_OPEN_TIME = "sensor.cave_living_room_window_open_time"


def window_open_hours(home: Home) -> tuple[float | None, str, list[dict[str, Any]]]:
    """Today's hours with the living room's windows open, the start of today and the days."""
    state = home.state(WINDOW_OPEN_TIME)
    attributes = state["attributes"]
    try:
        hours: float | None = float(state["state"])
    except ValueError:
        hours = None
    return hours, str(attributes["last_reset"]), list(attributes["days"])


def test_a_window_opened_in_the_living_room_shows_as_minutes_open(home: Home) -> None:
    """The window contact counts for the insights as it pauses the room, and the insights'
    sensors are long-term statistics in hours; each room's figure says what it is judged by."""
    attributes = home.state(WINDOW_OPEN_TIME)["attributes"]
    assert (attributes["state_class"], attributes["device_class"]) == ("total", "duration")
    assert attributes["unit_of_measurement"] == "h"
    assert attributes["sources"] == ["binary_sensor.wohnzimmer_fenster_contact"]
    basis = {
        room: home.state(f"sensor.cave_{room}_heat_call_time")["attributes"]["basis"]
        for room in ROOMS
    }
    assert basis == {
        "living_room": "thermostat",
        "bedroom": "thermostat",
        "bathroom": "temperature",
    }
    before, day, _ = window_open_hours(home)

    def counted() -> bool:
        """A tenth of an hour more than before the window was opened, in today's figure or,
        once the day has ended, in the day it ended with."""
        hours, today, days = window_open_hours(home)
        if today == day:
            return hours is not None and hours >= (before or 0.0) + 0.1
        ended = days[-1]["hours"] if days else None
        return (hours or 0.0) >= 0.1 or (ended or 0.0) >= (before or 0.0) + 0.1

    home.stack.control("POST", "/api/devices/wohnzimmer_fenster/window", {"open": True})
    try:
        home.wait_until(
            lambda: home.state("binary_sensor.cave_living_room_window_open")["state"] == "on",
            "the window pause to start",
            30,
        )
        # From 3 minutes on the figure rounds up to a tenth; the sensor is polled every minute.
        home.wait_until(counted, "a tenth of an hour with the window open", 8 * 60)
    finally:
        home.stack.control("POST", "/api/devices/wohnzimmer_fenster/window", {"open": False})
    home.wait_until(
        lambda: home.state("binary_sensor.cave_living_room_window_open")["state"] == "off",
        "the window pause to end",
        30,
    )
    home.room_at("living_room", COMFORT, "comfort")
    home.devices_at("living_room", COMFORT)


# ------------------------------------------------------------------------- the learning pre-heat
# Concept section 5.9 on the demo: every room with a schedule entity learns; none has the 8
# warm-ups it needs before it acts, so switching the pre-heat on changes no target.
PREHEAT_SWITCH = "switch.cave_preheat"


def test_the_pre_heat_switch_is_turned_on_and_off_by_a_service_call(home: Home) -> None:
    for room in ("living_room", "bedroom", "bathroom"):
        shown = home.state(f"sensor.cave_{room}_preheat")
        assert shown["state"] == "learning", (room, shown)
        assert shown["attributes"]["samples"] < 8
    assert home.api.get_state("sensor.cave_hall_preheat") is None, "the hall takes no part"
    assert home.state(PREHEAT_SWITCH)["state"] == "off", "off when it first appears"
    home.call("switch", "turn_on", entity_id=PREHEAT_SWITCH)
    try:
        home.wait_until(
            lambda: home.state(PREHEAT_SWITCH)["state"] == "on", "the pre-heat to be on", 10
        )
        for room in ("living_room", "bedroom", "bathroom"):
            assert home.reason(room) != "preheat"
    finally:
        home.call("switch", "turn_off", entity_id=PREHEAT_SWITCH)
    home.wait_until(
        lambda: home.state(PREHEAT_SWITCH)["state"] == "off", "the pre-heat to be off", 10
    )


# ------------------------------------------------------------------------------------- cooling
# Concept section 14 and work package 25, on the demo's PortaSplit in the bedroom
# (sim/demo/cooling.yaml): what the system sends is read where it arrives, in the simulated
# unit's own list of the command messages it received.
COOLED = "climate.cave_cooling_bedroom"
COOLING_REASON = "sensor.cave_cooling_bedroom_reason"
COOLING_PROBLEM = "binary_sensor.cave_cooling_bedroom_problem"
COOLING_RESUME = "button.cave_cooling_bedroom_resume"
AIR_CONDITIONER = "climate.air_conditioner"
COOLING_SCHEDULE, QUIET_HOURS = (entity for entity, _ in COOLING_SWITCHES)
COOLING_TIMING = (
    load_cooling(
        Path(__file__).parents[2] / "sim" / "demo" / "cooling.yaml",
        load_heating_rooms(Path(__file__).parents[2] / "sim" / "demo" / "heating.yaml"),
    )
    .rooms[0]
    .timing
)


def unit(home: Home) -> dict[str, Any]:
    """The simulated unit as the control API shows it."""
    found: dict[str, Any] = home.stack.control("GET", "/api/portasplit")
    return found


def received(home: Home) -> list[tuple[Any, ...]]:
    """Every command message the unit received, as ``("on", "cool", 23.0, "auto")`` for a set
    and ``("silent", True)`` for the outdoor unit's silent mode."""
    found: list[tuple[Any, ...]] = []
    for command in unit(home)["commands"]:
        fields = command["fields"]
        if command["kind"] == "set":
            fan = {20: "silent", 40: "low", 60: "medium", 80: "high", 100: "full", 102: "auto"}
            mode = {1: "auto", 2: "cool", 3: "dry", 4: "heat", 5: "fan_only"}
            entry: tuple[Any, ...] = (
                "on" if fields["power"] else "off",
                mode.get(fields["mode"], fields["mode"]),
                fields["target"],
                fan.get(fields["fan_speed"], fields["fan_speed"]),
            )
        elif "tag_00cd" in fields:
            entry = ("silent", fields["tag_00cd"].startswith("03"))
        else:
            entry = (command["kind"],)
        found.append((*entry, "lost") if command["lost"] else entry)
    return found


def cooling_reason(home: Home) -> str:
    return str(home.state(COOLING_REASON)["state"])


def cooling_is(home: Home, reason: str, timeout: float) -> None:
    home.wait_until(lambda: cooling_reason(home) == reason, f"cooling: {reason}", timeout)


def summer_in_the_bedroom(home: Home) -> None:
    """The heating off by hand with the bedroom's radiator confirmed off, someone home, the
    cooling schedule on and quiet hours off, the unit off, and a warm room: it starts cooling.
    The resume button first ends what a person, or another scenario, left set at the unit."""
    home.call("button", "press", entity_id=COOLING_RESUME)
    home.call("select", "select_option", entity_id=HOME_MODE, option="off")
    home.devices_at("bedroom", "off", timeout=120)
    home.call("input_boolean", "turn_on", entity_id=PRESENCE_SWITCH[0])
    home.call("input_boolean", "turn_on", entity_id=COOLING_SCHEDULE)
    home.call("input_boolean", "turn_off", entity_id=QUIET_HOURS)
    home.stack.control("POST", "/api/rooms/bedroom/temperature", {"temperature": 28.0})


def back_to_winter(home: Home) -> None:
    """The heating back in auto: C1 ends any cooling at once, and the unit stays off. The resume
    button ends a change at the unit first, which C1 does not end (C9)."""
    home.call("select", "select_option", entity_id=HOME_MODE, option="auto")
    home.call("button", "press", entity_id=COOLING_RESUME)
    home.wait_until(lambda: unit(home)["mode"] == "off", "the unit off", 60)
    home.stack.control("POST", "/api/rooms/bedroom/temperature", {"temperature": 20.0})
    for room in ROOMS:
        home.room_at(room, COMFORT, "comfort", timeout=60)


def test_the_demos_air_conditioner_is_cooled_by_the_rules(home: Home) -> None:
    """C1, C4, C6, C7 and C9 on the demo: cooling starts with the room warm and the radiator
    confirmed off, quiet hours set the silent fan and switch and back, the schedule and presence
    stop and start it, a change at the remote is held until resume, the room cooled below the
    threshold stops it, and the heating's home mode back in auto stops it at once."""
    assert home.state(AIR_CONDITIONER)["state"] == "off"
    before = len(received(home))
    start = ("on", "cool", 23.0, "auto")
    stop = ("off", "cool", 23.0, "auto")
    delay = COOLING_TIMING.start_delay.total_seconds() + COOLING_TIMING.min_off.total_seconds()
    min_run = COOLING_TIMING.min_run.total_seconds()
    try:
        summer_in_the_bedroom(home)
        cooling_is(home, "cooling", delay + 60)
        home.wait_until(lambda: unit(home)["compressor"], "the compressor", 240)
        assert received(home)[before:] == [start]
        assert home.state(COOLED)["attributes"]["hvac_action"] == "cooling"

        # Quiet hours (C6): the silent fan and the outdoor unit's silent mode, once; then back.
        home.call("input_boolean", "turn_on", entity_id=QUIET_HOURS)
        home.wait_until(lambda: unit(home)["out_silent"], "the silent switch", 60)
        quiet = [("on", "cool", 23.0, "silent"), ("silent", True)]
        assert received(home)[before:] == [start, *quiet]
        home.call("input_boolean", "turn_off", entity_id=QUIET_HOURS)
        home.wait_until(lambda: not unit(home)["out_silent"], "the silent switch off", 60)
        loud = [("on", "cool", 23.0, "auto"), ("silent", False)]
        assert received(home)[before:] == [start, *quiet, *loud]

        # The schedule off and on (C6), after min_run and min_off (C5).
        home.call("input_boolean", "turn_off", entity_id=COOLING_SCHEDULE)
        home.wait_until(lambda: unit(home)["mode"] == "off", "off by the schedule", min_run + 60)
        home.call("input_boolean", "turn_on", entity_id=COOLING_SCHEDULE)
        home.wait_until(lambda: unit(home)["mode"] == "cool", "on by the schedule", delay + 60)
        assert received(home)[before:] == [start, *quiet, *loud, stop, start]

        # Away and back (C7): the heating's presence after its away delay.
        home.call("input_boolean", "turn_off", entity_id=PRESENCE_SWITCH[0])
        cooling_is(home, "away", 60)
        home.wait_until(lambda: unit(home)["mode"] == "off", "off while away", min_run + 60)
        home.call("input_boolean", "turn_on", entity_id=PRESENCE_SWITCH[0])
        home.wait_until(lambda: unit(home)["mode"] == "cool", "on when home", delay + 60)
        so_far = [start, *quiet, *loud, stop, start, stop, start]
        assert received(home)[before:] == so_far

        # A change at the remote (C9): held, nothing sent, until the resume button.
        home.stack.control("POST", "/api/portasplit/remote", {"target": 20})
        cooling_is(home, "override", 60)
        pause(home, 30, "the override holds")
        assert received(home)[before:] == so_far
        home.call("button", "press", entity_id=COOLING_RESUME)
        home.wait_until(lambda: unit(home)["target"] == 23.0, "the target back", 60)
        so_far.append(start)
        assert received(home)[before:] == so_far

        # The room cooled below T - stop_below (24 - 0.5): the unit goes off by C4. Set below
        # it, not just above for the unit to cool it the rest of the way: the bedroom's sensor
        # reports a change of 1 °C only (sim/cave_sim/zigbee/models.py, SNZB-02P), so the room
        # would decide only once the sensor counted as stale (sensor_stale, ten minutes, C3).
        home.stack.control("POST", "/api/rooms/bedroom/temperature", {"temperature": 23.4})
        cooling_is(home, "idle", 60)
        home.wait_until(lambda: unit(home)["mode"] == "off", "off by the room", min_run + 60)
        so_far.append(stop)
        assert received(home)[before:] == so_far

        # Warm again, cooling again; the home mode in auto ends it at once (C1).
        home.stack.control("POST", "/api/rooms/bedroom/temperature", {"temperature": 28.0})
        home.wait_until(lambda: unit(home)["mode"] == "cool", "cooling again", delay + 60)
        home.call("select", "select_option", entity_id=HOME_MODE, option="auto")
        home.wait_until(lambda: unit(home)["mode"] == "off", "off by C1", 15)
        cooling_is(home, "heating", 30)
        assert received(home)[before:] == [*so_far, start, stop]
        assert all(entry[-1] != "lost" for entry in received(home)[before:])
    finally:
        back_to_winter(home)


def test_a_restart_of_home_assistant_sends_nothing_to_a_cooling_unit(home: Home) -> None:
    """C11 end to end: Home Assistant restarted while the unit cools under a change at the
    remote. The unit keeps cooling; after the restart nothing is sent to it, during C8's waiting
    time and after, and the override is restored."""
    delay = COOLING_TIMING.start_delay.total_seconds() + COOLING_TIMING.min_off.total_seconds()
    try:
        summer_in_the_bedroom(home)
        home.wait_until(lambda: unit(home)["mode"] == "cool", "cooling", delay + 60)
        home.stack.control("POST", "/api/portasplit/remote", {"target": 22})
        cooling_is(home, "override", 60)
        until = home.state(COOLED)["attributes"]["override_until"]
        before = received(home)
        restart_home_assistant(home)
        home.wait_until(
            lambda: home.api.get_state(COOLED) is not None, "the cooled room again", 120
        )
        pause(home, COOLING_TIMING.confirm_timeout.total_seconds() + 30, "the waiting time")
        assert received(home) == before
        assert unit(home)["mode"] == "cool"
        assert cooling_reason(home) == "override"
        assert home.state(COOLED)["attributes"]["override_until"] == until
    finally:
        back_to_winter(home)


# --------------------------------------------------------------------------------------- costs
COST_RADIATORS = ("living_window", "bedroom_wall", "bathroom_towel")


def newest(api: Any, radiator: str) -> float:
    state = api.get_state(f"sensor.cave_costs_{radiator}_reading")
    assert state is not None, "the demo has no costs: did ./cave demo apply sim/demo/costs.yaml?"
    try:
        return float(state["state"])
    except ValueError:
        return 0.0


def test_readings_from_the_dashboard_change_the_costs(home: Home) -> None:
    """Concept section 15.10: ``./cave demo`` applied ``sim/demo/costs.yaml`` with four allocators
    and one bill. A reading entered through the dashboard's form reaches the costs, sent as the
    frontend sends it. An answer from a phone does not, because no phone was asked here; one that
    was is in tests/fritz_home/test_costs.py. Each reading is the radiator's newest plus a little,
    so that a demo whose state holds readings from an earlier run passes too. The fourth allocator,
    the hall's, is received by radio: its reading of today is there first, so that every radiator
    has a reading in this period and the costs are priced."""
    api, wait_until = home.api, home.wait_until
    radio_reading_of_today(home)
    # A reading of every radiator a few minutes ago, so that this period has a start for each.
    before = datetime.now(UTC) - timedelta(minutes=5)
    start = {radiator: newest(api, radiator) for radiator in COST_RADIATORS}
    for radiator in COST_RADIATORS:
        api.call_service(
            "cave_costs",
            "record_reading",
            {"radiator": radiator, "value": start[radiator], "time": before.isoformat()},
        )
    cost = "sensor.cave_costs_home_cost_this_period"
    units = "sensor.cave_costs_home_units_this_period"
    first_units = api.get_state(units)["state"]

    # Through the dashboard: the form's radiator, value and button.
    api.call_service(
        "select",
        "select_option",
        {"entity_id": "select.cave_costs_reading_radiator", "option": "Wohnzimmer Fenster"},
    )
    api.call_service(
        "number",
        "set_value",
        {"entity_id": "number.cave_costs_reading_value", "value": start["living_window"] + 50},
    )
    api.call_service("button", "press", {"entity_id": "button.cave_costs_record_reading"})
    wait_until(
        lambda: newest(api, "living_window") == start["living_window"] + 50,
        "the reading entered on the dashboard",
        30,
    )
    assert api.get_state("sensor.cave_costs_living_window_reading")["attributes"]["source"] == (
        "dashboard"
    )

    # An answer to a phone notification that was never sent, as the companion app would report it.
    # Recorded, it would be higher than the reading after it, which would then be refused.
    month = datetime.now(UTC).strftime("%Y-%m")
    api.request(
        "POST",
        "/api/events/mobile_app_notification_action",
        {
            "action": f"CAVE_COSTS_READING:bedroom_wall|{month}",
            "reply_text": str(int(start["bedroom_wall"] + 40)),
        },
    )
    api.call_service(
        "cave_costs",
        "record_reading",
        {"radiator": "bedroom_wall", "value": start["bedroom_wall"] + 30},
    )
    assert newest(api, "bedroom_wall") == start["bedroom_wall"] + 30
    api.call_service(
        "cave_costs",
        "record_reading",
        {"radiator": "bathroom_towel", "value": start["bathroom_towel"] + 10},
    )

    # The costs changed: units of this period with every radiator read twice, in rated units
    # (50 x 1.2 + 30 x 0.8 + 10 x 0.5), and euros priced at the bill of 2025, provisionally.
    def priced() -> bool:
        state = api.get_state(cost)
        return state is not None and state["state"] not in ("unknown", "unavailable")

    wait_until(priced, "the costs of this period", 30)
    shown = api.get_state(units)
    assert shown["state"] != first_units
    earlier = float(first_units) if first_units not in ("unknown", "unavailable") else 0.0
    assert float(shown["state"]) == pytest.approx(earlier + 89.0)
    assert shown["attributes"]["basis"] == "rated"
    assert api.get_state(cost)["attributes"]["kind"] == "provisional"
    assert float(api.get_state(cost)["state"]) > 0


def test_the_estimate_and_the_calculator_on_the_demo(home: Home) -> None:
    """Work package 28: the demo's costs count each room's degree-hours from the heating, show
    today as estimated, and the calculator, asked through its service as a script would, answers
    or says what is missing; the demo has not read its allocators for 90 days, so it says what is
    missing, per radiator, and the view's sensor shows the same."""
    api, wait_until = home.api, home.wait_until
    for room in ("living_room", "bedroom", "bathroom"):
        counter = api.get_state(f"sensor.cave_costs_{room}_degree_hours")
        assert counter is not None, room
        assert counter["attributes"]["state_class"] == "total_increasing"
    today = api.get_state("sensor.cave_costs_home_units_today")
    assert today is not None
    assert today["attributes"]["kind"] == "estimated"
    assert len(today["attributes"]["days"]) == 14

    answer = api.request(
        "POST",
        "/api/services/cave_costs/calculate?return_response",
        {"change": "comfort_temperature", "amount": -1},
    )
    response = answer["service_response"]
    if response["status"] == "refused":
        assert response["missing"]
        assert all("90 days" in line for line in response["missing"])
    else:
        assert response["units"] is not None
    wait_until(
        lambda: (
            (api.get_state("sensor.cave_costs_calculator") or {})
            .get("attributes", {})
            .get("status")
            == response["status"]
        ),
        "the calculator's answer on the view",
        30,
    )


# ------------------------------------------------------------------------- allocators by radio
# Work package 30 on the demo: the hall's allocator (sim/demo/costs.yaml and home.yaml) sends
# encrypted telegrams, which the demo's wmbusmeters reads from the simulator's control API
# (compose.sim.yaml) and publishes to cave_costs; the neighbours' telegrams in range are not
# ours. Serial numbers and the key are the demo's invented ones.
RADIO_RADIATOR, RADIO_SERIAL, RADIO_NAME = "hall_radiator", "90000004", "Flur"
DEMO_KEY = "0123456789ABCDEF0123456789ABCDEF"
DEMO_ZONE = ZoneInfo("Europe/Berlin")  # the demo's TZ (compose.yaml's default): its days
NEIGHBOUR_TRACES = ("91000001", "LSE")


def radio_reading_of_today(home: Home) -> None:
    """Wait until the hall's allocator has its reading by radio of today. A telegram sent before
    Home Assistant subscribed is lost, as at home, so one is asked for, and again every 15
    seconds: the costs subscribe as soon as MQTT's client connects, which the demo's first run
    sets up after the costs, and Home Assistant's MQTT sends a subscription a moment later."""
    sensor = f"sensor.cave_costs_{RADIO_RADIATOR}_reading"
    asked = 0.0

    def today() -> bool:
        nonlocal asked
        state = home.api.get_state(sensor) or {}
        attributes = state.get("attributes", {})
        time_ = attributes.get("time")
        if attributes.get("source") == "radio" and time_:
            local = datetime.fromisoformat(time_).astimezone(DEMO_ZONE)
            if local.date() == datetime.now(DEMO_ZONE).date():
                return True
        if time.monotonic() - asked >= 15:
            home.stack.control("POST", "/api/allocators/send", {"serial": RADIO_SERIAL})
            asked = time.monotonic()
        return False

    home.wait_until(today, "the hall's reading of today, received by radio", 60)


def costs_problems(home: Home) -> list[str]:
    return list(home.state("binary_sensor.cave_costs_problem")["attributes"]["messages"])


def wmbusmeters_log(home: Home) -> str:
    done = subprocess.run(
        [
            "docker",
            "compose",
            "--env-file",
            str(home.stack.env_file),
            "-p",
            PROJECT,
            "-f",
            "compose.yaml",
            "-f",
            OVERLAY,
            "logs",
            "--no-color",
            "--no-log-prefix",
            "wmbusmeters",
        ],
        cwd=home.stack.root,
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    return done.stdout + done.stderr


def test_the_allocator_received_by_radio_reaches_the_costs(home: Home) -> None:
    """Concept section 15.3: the hall's allocator is read by radio, today's reading has the
    source radio and is no more than its display shows; a key that no longer fits is named on
    the costs' problem sensor and goes away with the right one; the neighbours leave no trace in
    wmbusmeters' log."""
    api, wait_until = home.api, home.wait_until
    sensor = f"sensor.cave_costs_{RADIO_RADIATOR}_reading"
    # wmbusmeters gets one telegram of every device in range when it connects, then one each
    # interval (450 seconds in the demo); a telegram on request makes the wait short.
    radio_reading_of_today(home)
    shown = home.stack.control("GET", "/api/allocators")
    hall = next(a for a in shown["allocators"] if a["serial"] == RADIO_SERIAL)
    assert hall["encrypted"] is True
    assert 0 <= float(api.get_state(sensor)["state"]) <= hall["current"]

    # The allocator changes its key, as after a change of the metering company's keys.
    cannot = f"{RADIO_NAME}: the radio telegrams of the allocator {RADIO_SERIAL} cannot"
    home.stack.control("POST", f"/api/allocators/{RADIO_SERIAL}", {"key": "F" * 32})
    try:
        home.stack.control("POST", "/api/allocators/send", {"serial": RADIO_SERIAL})
        found = wait_until(
            lambda: [m for m in costs_problems(home) if m.startswith(cannot)],
            "the problem of the key that does not fit",
            60,
        )
        assert "the key in costs.yaml does not decrypt them" in found[0]
        assert DEMO_KEY not in found[0]
    finally:
        home.stack.control("POST", f"/api/allocators/{RADIO_SERIAL}", {"key": DEMO_KEY})
    home.stack.control("POST", "/api/allocators/send", {"serial": RADIO_SERIAL})
    wait_until(
        lambda: not any(m.startswith(cannot) for m in costs_problems(home)),
        "the problem gone with the right key",
        60,
    )

    log = wmbusmeters_log(home)
    assert "Started config rtlwmbus" in log
    for trace in NEIGHBOUR_TRACES:
        assert trace not in log, trace
    assert DEMO_KEY not in log


def test_the_cooling_costs_on_the_demo(home: Home) -> None:
    """Work package 29: ``sim/demo/costs.yaml`` costs the bedroom's PortaSplit from the total
    energy sensor the Midea integration creates for the simulated unit. The cooling's cost
    sensors exist in kWh, without euros because the demo configures no electricity price, the
    counter is a ``total_increasing`` sensor the costs can count, so the problem sensor says
    nothing of it, and the calculator refuses the cooling before 30 days of verified counter."""
    api, wait_until = home.api, home.wait_until
    counter = api.get_state("sensor.air_conditioner_total_energy_consumption")
    assert counter is not None, "the Midea integration has no energy sensor for the demo's unit"
    assert counter["attributes"]["state_class"] == "total_increasing"
    for scope in ("home", "bedroom"):
        shown = api.get_state(f"sensor.cave_costs_{scope}_cooling_today")
        assert shown is not None, scope
        assert shown["attributes"]["unit_of_measurement"] == "kWh"
        assert float(shown["state"]) >= 0
        assert "euros" not in shown["attributes"]
        assert "no electricity price" in shown["attributes"]["not_priced"]

    def no_cooling_problem() -> bool:
        problem = api.get_state("binary_sensor.cave_costs_problem") or {}
        messages = problem.get("attributes", {}).get("messages") or []
        return not any("Cooling" in message for message in messages)

    wait_until(no_cooling_problem, "no problem with the cooling's counter", 30)

    # Work package 77: the dryer is a measured device with a price of its own.
    price = api.get_state("sensor.cave_costs_electricity_price")
    assert price is not None
    assert float(price["state"]) == 0.3
    for scope in ("home", "dryer"):
        shown = api.get_state(f"sensor.cave_costs_{scope}_electricity_today")
        assert shown is not None, scope
        assert shown["attributes"]["unit_of_measurement"] == "kWh"

    answer = api.request(
        "POST",
        "/api/services/cave_costs/calculate?return_response",
        {"change": "cooling_target", "amount": 2, "room": "bedroom"},
    )
    response = answer["service_response"]
    assert response["status"] == "refused"
    assert any("cooling.verified" in line for line in response["missing"])
