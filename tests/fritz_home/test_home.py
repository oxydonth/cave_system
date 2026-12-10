"""A home with three FRITZ!Smart Thermo 302 and nothing else (work package 18).

The home of ``home.yaml`` and the heating of ``heating.yaml`` (the pairing guide's example), with
Home Assistant's real FRITZ!SmartHome integration and no Zigbee device. The rig is in ``rig.py``.
Every test starts at 10:00 local time, when all three schedules are off until the next morning, so
every room is at eco; the schedule test starts at 07:50, before 08:00 switches the living room's
and the bedroom's schedule on.
"""

from __future__ import annotations

import pytest
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from tests.devices.rig import HOUR, MIN, SEC
from tests.fritz_home.rig import (
    AWAY,
    BATHROOM,
    BEDROOM,
    BOOST,
    COMFORT,
    ECO,
    LIVING,
    ROOMS,
    FritzHome,
    heating,
)

NOTHING: dict[str, list[tuple[str, object]]] = {room.id: [] for room in ROOMS}


def only(room_commands: dict[str, list[tuple[str, object]]]) -> dict[str, list[tuple[str, object]]]:
    """The commands every room got: those given, and none for the others."""
    return {**NOTHING, **room_commands}


async def test_it_starts_with_one_command_per_thermostat_and_no_problem(home: FritzHome) -> None:
    await home.start_home()
    await home.settle()

    # The box starts with every thermostat at 20 °C; each is brought to eco with one request.
    assert home.sent_everywhere() == {room.id: [("target", ECO)] for room in ROOMS}
    for room in ROOMS:
        assert home.at(room) == (ECO, "eco", "eco")
        assert home.device_target(room) == ECO
        assert home.thermostat_status(room) == "ok"
        assert home.problem_of(room) == ("off", [])
        assert home.state(room.window_pause).state == "off"
    # Nothing more once everything is confirmed: a start sends no more than it must.
    home.mark_sent()
    await home.advance(6 * HOUR)
    assert home.sent_everywhere() == only({})


async def test_each_room_shows_its_thermostats_own_reading_and_misses_nothing(
    home: FritzHome,
) -> None:
    await home.start_home()
    await home.settle()

    for room in ROOMS:
        own = home.state(room.thermostat).attributes["current_temperature"]
        assert home.state(room.climate).attributes["current_temperature"] == own
        assert "current_humidity" not in home.state(room.climate).attributes
        state, messages = home.problem_of(room)
        assert state == "off"
        # Nothing is missing: no message at all, so none about a sensor or a window contact.
        assert messages == []
    # A changed measurement (as from the box's own offset) is not a hand change: it moves the
    # room's temperature and sends nothing (concept section 5.5 adopts a changed target only).
    home.mark_sent()
    before = home.state(BEDROOM.climate).attributes["current_temperature"]
    home.sim.home.set_room_temperature(BEDROOM.id, 15.0)
    await home.refresh_fritzbox()
    await home.advance(5 * MIN)
    assert (
        home.state(BEDROOM.climate).attributes["current_temperature"]
        == (home.state(BEDROOM.thermostat).attributes["current_temperature"])
    )
    assert home.state(BEDROOM.climate).attributes["current_temperature"] != before
    assert home.at(BEDROOM) == (ECO, "eco", "eco")
    assert home.sent_everywhere() == only({})


async def test_the_schedule_changes_the_rooms_it_names(home: FritzHome) -> None:
    await home.start_home(at=(7, 50))
    await home.settle()
    home.mark_sent()

    await home.advance(6 * MIN)  # past 08:00

    assert home.at(LIVING) == (COMFORT, "comfort", "comfort")
    assert home.at(BEDROOM) == (COMFORT, "comfort", "comfort")
    assert home.at(BATHROOM) == (ECO, "eco", "eco")
    assert home.sent_everywhere() == only(
        {LIVING.id: [("target", COMFORT)], BEDROOM.id: [("target", COMFORT)]}
    )
    await home.advance(1 * HOUR)  # past 09:00
    assert home.sent_everywhere() == only(
        {
            LIVING.id: [("target", COMFORT), ("target", ECO)],
            BEDROOM.id: [("target", COMFORT), ("target", ECO)],
        }
    )
    assert all(home.problem_of(room)[0] == "off" for room in ROOMS)


async def test_away_and_coming_home(home: FritzHome) -> None:
    await home.start_home()
    await home.settle()
    home.mark_sent()

    await home.set_presence("not_home")
    await home.advance(29 * MIN)
    assert home.sent_everywhere() == only({})
    await home.advance(2 * MIN)  # the away delay of 30 minutes has passed

    for room in ROOMS:
        assert home.at(room) == (AWAY, "away", "away")
        assert home.sent(room)[-1] == ("target", AWAY)
    home.mark_sent()
    await home.set_presence("home")
    await home.advance(1 * MIN)
    for room in ROOMS:
        assert home.at(room) == (ECO, "eco", "eco")
    assert home.sent_everywhere() == {room.id: [("target", ECO)] for room in ROOMS}


async def test_a_boost_is_for_its_room_only(home: FritzHome) -> None:
    await home.start_home()
    await home.settle()
    home.mark_sent()

    await home.call("cave_heating", "boost", entity_id=BATHROOM.climate)
    await home.advance(5 * SEC)

    assert home.at(BATHROOM) == (BOOST, "boost", "boost")
    assert home.sent_everywhere() == only({BATHROOM.id: [("target", BOOST)]})
    home.mark_sent()
    await home.advance(30 * MIN)
    assert home.at(BATHROOM) == (ECO, "eco", "eco")
    assert home.sent(BATHROOM) == [("target", ECO)]


async def test_each_room_shows_once_and_its_hidden_thermostat_is_still_driven(
    home: FritzHome,
) -> None:
    """Work package 46: the FRITZ! thermostats leave Home Assistant's own dashboards, where the
    rooms stand in for them; the devices' other entities and their areas stay as they are."""
    await home.start_home()
    await home.settle()

    entities = er.async_get(home.hass)
    hidden = {e.entity_id: e.hidden_by for e in entities.entities.values() if e.hidden_by}
    assert hidden == {room.thermostat: er.RegistryEntryHider.INTEGRATION for room in ROOMS}
    devices = dr.async_get(home.hass)
    for room in ROOMS:
        thermostat = entities.async_get(room.thermostat)
        assert thermostat is not None
        assert thermostat.platform == "fritzbox"
        assert thermostat.device_id is not None
        device = devices.async_get(thermostat.device_id)
        assert device is not None
        assert device.area_id is None
        # Its battery, window and other entities are there, and none of them is hidden.
        assert len(er.async_entries_for_device(entities, thermostat.device_id)) > 1
        assert room.climate not in hidden

    home.mark_sent()
    await home.call("cave_heating", "boost", entity_id=BATHROOM.climate)
    await home.advance(5 * SEC)
    assert home.sent_everywhere() == only({BATHROOM.id: [("target", BOOST)]})


async def test_a_room_switched_off_and_on_again(home: FritzHome) -> None:
    await home.start_home()
    await home.settle()
    home.mark_sent()

    await home.call("climate", "turn_off", entity_id=BEDROOM.climate)
    await home.advance(5 * SEC)
    assert home.state(BEDROOM.climate).state == "off"
    assert home.device_target(BEDROOM) == "off"
    assert home.sent_everywhere() == only({BEDROOM.id: [("mode", "off")]})

    await home.call("climate", "turn_on", entity_id=BEDROOM.climate)
    await home.advance(5 * SEC)
    assert home.device_target(BEDROOM) == ECO
    assert home.sent_everywhere() == only({BEDROOM.id: [("mode", "off"), ("target", ECO)]})
    await home.advance(30 * MIN)
    assert home.thermostat_status(BEDROOM) == "ok"


async def test_the_home_mode_off_and_back(home: FritzHome) -> None:
    await home.start_home()
    await home.settle()
    home.mark_sent()

    await home.home_mode("off")
    await home.advance(5 * SEC)
    for room in ROOMS:
        assert home.at(room)[2] == "summer"
        assert home.device_target(room) == "off"
    assert home.sent_everywhere() == {room.id: [("mode", "off")] for room in ROOMS}

    await home.home_mode("auto")
    await home.advance(5 * SEC)
    assert home.sent_everywhere() == {room.id: [("mode", "off"), ("target", ECO)] for room in ROOMS}
    await home.advance(30 * MIN)
    assert all(home.thermostat_status(room) == "ok" for room in ROOMS)


async def test_no_room_claims_to_be_idle_since_no_thermostat_says_what_its_valve_does(
    home: FritzHome,
) -> None:
    # The FRITZ!Box does not report whether a valve is open, so Home Assistant's FRITZ!
    # thermostats have no action, and a room that heats shows none instead of "idle".
    await home.start_home()
    await home.settle()
    for room in ROOMS:
        assert "hvac_action" not in home.state(room.thermostat).attributes
        assert "hvac_action" not in home.state(room.climate).attributes
    # With the radiators off the room does know: it switched them off.
    await home.home_mode("off")
    await home.advance(5 * SEC)
    for room in ROOMS:
        assert home.state(room.climate).attributes["hvac_action"] == "off"


async def test_a_dial_changes_its_room_and_no_other(home: FritzHome) -> None:
    await home.start_home()
    await home.settle()
    home.mark_sent()

    await home.turn_dial(LIVING, 23.0)
    await home.advance(2 * MIN)

    assert home.at(LIVING) == (23.0, "none", "override")
    assert home.at(BEDROOM) == (ECO, "eco", "eco")
    assert home.at(BATHROOM) == (ECO, "eco", "eco")
    # The dial is the room's only thermostat: nothing is sent to it or to any other.
    assert home.sent_everywhere() == only({})
    await home.advance(30 * MIN)
    assert all(home.problem_of(room)[0] == "off" for room in ROOMS)


@pytest.mark.parametrize("report", ["unchanged", "off"])
async def test_one_thermostats_own_window_detection_leaves_the_others_alone(
    home: FritzHome, report: str
) -> None:
    """The commands are those of the single-room test (tests/devices/test_models.py,
    test_fritz_window_detection): none when the box shows the target unchanged; one heat command
    when it shows OFF, which the controller puts back."""
    await home.start_home(fritzbox={"window_target": report})
    await home.settle()
    home.mark_sent()

    await home.device(lambda: home.sim.home.detect_open_window(BATHROOM.device, 15))
    await home.advance(5 * SEC)

    assert home.state(BATHROOM.open_window_detected).state == "on"
    assert home.state(BATHROOM.window_pause).state == "off"  # the pause comes from contacts only
    expected = [] if report == "unchanged" else [("target", ECO)]
    assert home.sent_everywhere() == only({BATHROOM.id: expected})
    await home.advance(16 * MIN)
    assert home.state(BATHROOM.open_window_detected).state == "off"
    await home.advance(30 * MIN)
    assert home.sent_everywhere() == only({BATHROOM.id: expected})
    for room in ROOMS:
        assert home.at(room) == (ECO, "eco", "eco")
        assert home.problem_of(room)[0] == "off"
        assert home.thermostat_status(room) == "ok"


async def test_the_example_file_is_this_homes_description() -> None:
    config = heating()
    assert [room["trvs"] for room in config["rooms"]] == [
        [{"entity": room.thermostat}] for room in ROOMS
    ]
    assert [room["schedule"] for room in config["rooms"]] == [
        f"schedule.{room.schedule_id}" for room in ROOMS
    ]
    assert all(set(room) == {"id", "name", "trvs", "schedule"} for room in config["rooms"])
