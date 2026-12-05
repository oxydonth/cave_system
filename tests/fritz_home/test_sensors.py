"""A home with FRITZ! devices only, now with a FRITZ!Smart Control 440 room sensor and FRITZ!Smart
Control 350 window contacts (work package 19).

The home of ``home_with_sensors.yaml`` and the heating of ``heating_with_sensors.yaml``, the
second example of the pairing guide: in the living room a 440, which the box also uses for the
thermostat's automatic offset, and a 350; in the bedroom a 350 alone; the bathroom as before. Home
Assistant's real FRITZ!SmartHome integration polls the fake box every 30 seconds, so a window's
change reaches the heating up to 30 seconds late. Every test starts at 10:00 local time, when all
three rooms are at eco.
"""

from __future__ import annotations

from typing import Final

import pytest

from tests.devices.rig import HOUR, MIN, SEC
from tests.fritz_home.rig import (
    BATHROOM,
    BEDROOM,
    ECO,
    HEATING_WITH_SENSORS,
    HOME_WITH_SENSORS,
    LIVING,
    ROOMS,
    FritzHome,
    attention,
    heating,
    with_package,
)

LIVING_SENSOR: Final = "wohnzimmer"  # the 440's control-API ID, also its object ID
LIVING_CONTACT: Final = "wohnzimmer_fenster"
BEDROOM_CONTACT: Final = "schlafzimmer_fenster"
POLL: Final = 30 * SEC

NOTHING: dict[str, list[tuple[str, object]]] = {room.id: [] for room in ROOMS}


def only(room_commands: dict[str, list[tuple[str, object]]]) -> dict[str, list[tuple[str, object]]]:
    """The commands every room got: those given, and none for the others."""
    return {**NOTHING, **room_commands}


async def start(home: FritzHome, **kwargs: object) -> None:
    await home.start_home(home=HOME_WITH_SENSORS, **kwargs)  # type: ignore[arg-type]
    await home.settle()
    home.mark_sent()


async def test_the_living_room_shows_the_440_and_the_box_corrects_its_thermostat(
    home: FritzHome,
) -> None:
    """The living room shows the 440's temperature and humidity; the bedroom and the bathroom
    their thermostats' own readings. The box's automatic offset makes the living room's
    thermostat, which reads 1.5 K high by itself, read what the 440 reads; the offset is not a
    command and not a change by hand, so a start sends one command per thermostat and then
    nothing for six hours. No room misses anything: no problem, no message."""
    await home.start_home(home=HOME_WITH_SENSORS)
    await home.settle()

    assert home.sent_everywhere() == {room.id: [("target", ECO)] for room in ROOMS}
    living = home.state(LIVING.climate).attributes
    assert living["current_temperature"] == float(home.state("sensor.wohnzimmer_temperature").state)
    assert living["current_humidity"] == 50.0
    thermostat = home.sim.home.device_state(LIVING.device)["state"]
    assert thermostat["external_sensor"] == LIVING_SENSOR
    assert thermostat["offset"] <= -1.5, "at least the cove's 1.5 K"
    own = home.state(LIVING.thermostat).attributes["current_temperature"]
    assert abs(own - living["current_temperature"]) <= 0.5, "the thermostat reads the 440"
    for room in (BEDROOM, BATHROOM):
        attributes = home.state(room.climate).attributes
        own = home.state(room.thermostat).attributes["current_temperature"]
        assert attributes["current_temperature"] == own
        assert "current_humidity" not in attributes
    for room in ROOMS:
        assert home.at(room) == (ECO, "eco", "eco")
        assert home.problem_of(room) == ("off", [])
        assert home.state(room.window_pause).state == "off"

    home.mark_sent()
    await home.advance(6 * HOUR)
    assert home.sent_everywhere() == only({})
    assert all(home.at(room) == (ECO, "eco", "eco") for room in ROOMS)


async def test_an_airing_pauses_its_room_and_no_other(home: FritzHome) -> None:
    """Concept 5.3: the bedroom's 350 starts the bedroom's window pause after the open delay
    (60 to 90 seconds, with the poll) and ends it after the close delay (120 to 150 seconds);
    the living room, with a 350 of its own, and the bathroom, with none, are left alone."""
    await start(home)

    home.sim.home.set_window(BEDROOM_CONTACT, True)
    await home.advance(59 * SEC)
    assert home.state(BEDROOM.window_pause).state == "off"
    await home.advance(POLL + 5 * SEC)
    assert home.state("binary_sensor.schlafzimmer_fenster_alarm").state == "on"
    assert home.state(BEDROOM.window_pause).state == "on"
    assert home.at(BEDROOM) == (ECO, "eco", "window")
    assert home.sent_everywhere() == only({BEDROOM.id: [("mode", "off")]})

    await home.advance(10 * MIN)
    home.sim.home.set_window(BEDROOM_CONTACT, False)
    await home.advance(2 * MIN + POLL + 5 * SEC)
    assert home.state(BEDROOM.window_pause).state == "off"
    assert home.at(BEDROOM) == (ECO, "eco", "eco")
    await home.advance(30 * MIN)
    assert home.sent_everywhere() == only({BEDROOM.id: [("mode", "off"), ("target", ECO)]})
    for room in ROOMS:
        assert home.state(room.window_pause).state == "off"
        assert home.problem_of(room)[0] == "off"
        assert home.thermostat_status(room) == "ok"


# What the bedroom's thermostat receives for one airing of ten minutes during which its own
# detection closes the valve for 15 minutes, by what the box shows for the target meanwhile.
# ``unchanged``: the pause's off and, after it, eco, as without the detection. ``off``: the box
# shows OFF from the detection on, before the pause has started; the controller puts eco back once
# (as in a room without a contact, tests/fritz_home/test_home.py), the pause then finds the
# thermostat off already and sends nothing, and its end sends eco again.
WITH_DETECTION: Final = {
    "unchanged": [("mode", "off"), ("target", ECO)],
    "off": [("target", ECO), ("target", ECO)],
}


@pytest.mark.parametrize("report", ["unchanged", "off"])
async def test_the_thermostats_own_detection_during_an_airing(home: FritzHome, report: str) -> None:
    """The own window detection of a FRITZ! thermostat cannot be switched off (knowledge base
    article 3391), so in a room with a 350 both act on one airing: the window pause switches the
    thermostat off, and the thermostat closes its valve by itself for 15 minutes. Whatever the
    box shows for the target meanwhile (concept section 12), it costs two commands, the room
    ends at eco without a problem, and the other rooms are left alone."""
    await start(home, fritzbox={"window_target": report})

    home.sim.home.set_window(BEDROOM_CONTACT, True)
    await home.advance(1 * MIN)
    await home.device(lambda: home.sim.home.detect_open_window(BEDROOM.device, 15))
    await home.advance(1 * MIN)
    assert home.state(BEDROOM.window_pause).state == "on"
    assert home.state(BEDROOM.open_window_detected).state == "on"
    await home.advance(8 * MIN)
    home.sim.home.set_window(BEDROOM_CONTACT, False)
    await home.advance(3 * MIN)
    assert home.state(BEDROOM.window_pause).state == "off"
    await home.advance(5 * MIN)
    assert home.state(BEDROOM.open_window_detected).state == "off"
    await home.advance(30 * MIN)
    assert home.sent_everywhere() == only({BEDROOM.id: WITH_DETECTION[report]})
    assert home.at(BEDROOM) == (ECO, "eco", "eco")
    assert home.device_target(BEDROOM) == ECO
    for room in ROOMS:
        assert home.problem_of(room)[0] == "off"
        assert home.thermostat_status(room) == "ok"


# --- the notification package -----------------------------------------------------------------


async def test_nothing_needs_attention_while_all_is_well(home: FritzHome) -> None:
    shown = await with_package(home, HOME_WITH_SENSORS)
    await home.advance(2 * HOUR)

    for what in ("battery", "unavailable", "windows", "humidity", "problems"):
        assert attention(home, what) == {}, what
    assert shown.titles == []


async def test_high_humidity_from_the_440(home: FritzHome) -> None:
    """The dashboard-and-notifications guide: a room whose humidity_sensor reads above 70 %
    raises "high humidity"; in a FRITZ! home that is a room with a 440."""
    shown = await with_package(home, HOME_WITH_SENSORS)

    home.sim.home.set_room_humidity(LIVING.id, 75)
    await home.advance(POLL + 2 * MIN)
    reported = attention(home, "humidity")
    assert reported == {LIVING.climate: "Wohnzimmer: humidity is 75 %, time to air the room"}
    assert any("humidity" in title.lower() for title in shown.titles), shown.titles
    home.sim.home.set_room_humidity(LIVING.id, 60)
    await home.advance(POLL + 2 * MIN)
    assert attention(home, "humidity") == {}


async def test_a_window_left_open_at_a_350(home: FritzHome) -> None:
    shown = await with_package(home, HOME_WITH_SENSORS)

    home.sim.home.set_window(LIVING_CONTACT, True)
    await home.advance(25 * MIN)
    assert attention(home, "windows") == {}, "not yet: after 30 minutes of pause"
    await home.advance(10 * MIN)
    (text,) = attention(home, "windows").values()
    assert text.startswith("Wohnzimmer")
    assert "more than 30 minutes because a window is open" in text
    assert shown.titles != []
    home.sim.home.set_window(LIVING_CONTACT, False)
    await home.advance(POLL + 3 * MIN)
    assert attention(home, "windows") == {}


async def test_a_low_battery_of_a_350(home: FritzHome) -> None:
    shown = await with_package(home, HOME_WITH_SENSORS)
    battery = f"sensor.{BEDROOM_CONTACT}_battery"

    await home.device(lambda: home.sim.home.set_battery(BEDROOM_CONTACT, 15, low=True))
    await home.advance(2 * MIN)
    assert attention(home, "battery") == {battery: "Schlafzimmer Fenster Battery is at 15 %"}
    assert any("battery" in title.lower() for title in shown.titles), shown.titles


async def test_a_350_that_stays_unavailable(home: FritzHome) -> None:
    """A 350 out of reach: its entities are unavailable from the next poll; after an hour the
    package reports the device, once. The room's problem sensor stays off: a contact that is
    unavailable matters to the heating only while it holds a window pause (concept 5.4,
    test_contact_silent_while_open in tests/devices)."""
    shown = await with_package(home, HOME_WITH_SENSORS)

    await home.device(lambda: home.sim.home.set_online(BEDROOM_CONTACT, False))
    assert home.state("binary_sensor.schlafzimmer_fenster_alarm").state == "unavailable"
    await home.advance(30 * MIN)
    assert attention(home, "unavailable") == {}
    await home.advance(35 * MIN)
    assert list(attention(home, "unavailable").values()) == [
        "Schlafzimmer Fenster has been unavailable for more than 60 minutes"
    ]
    assert home.problem_of(BEDROOM) == ("off", [])
    assert shown.titles != []


async def test_every_entity_the_example_names_exists(home: FritzHome) -> None:
    """heating_with_sensors.yaml, the pairing guide's second example, names the entity IDs Home
    Assistant gives the devices of home_with_sensors.yaml, named as the guide says."""
    await home.start_home(home=HOME_WITH_SENSORS)
    named = [
        entity
        for room in heating(HEATING_WITH_SENSORS)["rooms"]
        for entity in (
            *(trv["entity"] for trv in room["trvs"]),
            room.get("temperature_sensor"),
            room.get("humidity_sensor"),
            *room.get("windows", []),
        )
        if entity is not None
    ]
    assert len(named) == 7, "three thermostats, the 440 twice, two 350s"
    missing = [entity for entity in named if home.hass.states.get(entity) is None]
    assert missing == []
