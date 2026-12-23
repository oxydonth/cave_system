"""``sensor.cave_open_windows`` in Home Assistant (concept section 5.2, rule B14).

The controller runs on a fake thermostat and stand-in sensors. Each source (contact,
``window_detection``, the guess) is opened, held back and silenced in turn. Every test starts at
07:12 in Europe/Berlin.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.sensor import DATA_COMPONENT
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import entity_registry as er

from tests.cave_heating.fakes import FakeHome, config, room

MIN = timedelta(minutes=1)
START = datetime(2026, 12, 7, 7, 12, tzinfo=ZoneInfo("Europe/Berlin"))
SENSOR = "sensor.cave_open_windows"
TRV = "climate.bad_heizung"
CONTACT = "binary_sensor.bad_fenster"
DETECTION = "binary_sensor.kitchen_detected"
CELLAR = "binary_sensor.cellar_window"


@pytest.fixture(autouse=True)
async def berlin(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(START)

    async def nothing(call: ServiceCall) -> None:
        pass

    hass.services.async_register("script", "cave_notify", nothing)
    hass.services.async_register("persistent_notification", "create", nothing)
    hass.services.async_register("persistent_notification", "dismiss", nothing)


def bathroom(**fields: Any) -> dict[str, Any]:
    return room("bathroom", TRV, name="Bad", windows=CONTACT, **fields)


def kitchen(**fields: Any) -> dict[str, Any]:
    return room(
        "kitchen", "climate.kitchen_heizung", name="Kitchen", window_detection=DETECTION, **fields
    )


def heating(*rooms: dict[str, Any], **fields: Any) -> dict[str, Any]:
    return config(*rooms, timing={"debounce": 0}, **fields)


async def started(home: FakeHome, cfg: dict[str, Any]) -> None:
    await home.thermostat(TRV, target=21.0, current=20.0)
    await home.thermostat("climate.kitchen_heizung", target=21.0, current=20.0)
    await home.start(cfg)


def shown(home: FakeHome) -> tuple[str, list[tuple[str, str]], list[str]]:
    """The state, the open rooms with their sources and the watched rooms."""
    state = home.state(SENSOR)
    return (
        state.state,
        [(item["name"], item["source"]) for item in state.attributes["rooms"]],
        [item["name"] for item in state.attributes["watched"]],
    )


async def test_without_a_source_there_is_no_entity(home: FakeHome) -> None:
    await started(home, heating(room("bathroom", TRV), window_reminder={}))

    assert home.hass.states.get(SENSOR) is None


async def test_a_contact_counts_without_the_reminder_and_a_silent_one_is_not_watched(
    home: FakeHome,
) -> None:
    home.set(CONTACT, "off", device_class="window")
    await started(home, heating(bathroom()))
    assert shown(home) == ("0", [], ["Bad"])

    home.set(CONTACT, "on", device_class="window")
    await home.settle()
    assert shown(home) == ("1", [("Bad", "contact")], ["Bad"])

    home.set(CONTACT, "unavailable")
    await home.settle()
    assert shown(home) == ("0", [], [])


async def test_a_contact_counts_with_the_room_left_out_of_the_reminder_and_detection_does_not(
    home: FakeHome,
) -> None:
    home.set(CONTACT, "on", device_class="window")
    home.set(DETECTION, "on")
    await started(
        home,
        heating(
            bathroom(window_reminder=False),
            kitchen(window_reminder=False),
            window_reminder={"detection": True},
        ),
    )

    assert shown(home) == ("1", [("Bad", "contact")], ["Bad"])


async def test_window_detection_counts_only_with_detection_on(home: FakeHome) -> None:
    home.set(DETECTION, "on")
    home.set(CONTACT, "off")
    await started(home, heating(bathroom(), kitchen(), window_reminder={}))
    assert shown(home) == ("0", [], ["Bad"])

    await home.reload(heating(bathroom(), kitchen(), window_reminder={"detection": True}))
    assert shown(home) == ("1", [("Kitchen", "detection")], ["Bad", "Kitchen"])

    home.set(DETECTION, "off")
    await home.settle()
    assert shown(home) == ("0", [], ["Bad", "Kitchen"])


async def test_an_opening_the_switched_off_reminder_holds_back_is_shown(home: FakeHome) -> None:
    home.set(CONTACT, "off")
    await started(home, heating(bathroom(), window_reminder={}))
    await home.hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.cave_window_reminder"}, blocking=True
    )

    home.set(CONTACT, "on")
    await home.settle()

    assert shown(home)[:2] == ("1", [("Bad", "contact")])


async def test_other_rooms_and_watched_rooms_of_one_id_are_one_room(home: FakeHome) -> None:
    home.set(CELLAR, "on")
    home.set("sensor.cellar_temperature", "12.0", unit_of_measurement="°C")
    await started(
        home,
        heating(
            room("bathroom", TRV),
            window_reminder={
                "other_rooms": [{"id": "cellar", "name": "Cellar", "windows": [CELLAR]}]
            },
            watched_rooms=[
                {
                    "id": "cellar",
                    "name": "Cellar",
                    "temperature_sensor": "sensor.cellar_temperature",
                }
            ],
        ),
    )

    assert shown(home) == ("1", [("Cellar", "contact")], ["Cellar"])


# --- The guess --------------------------------------------------------------------------------


def air(home: FakeHome, name: str, humidity: float) -> None:
    home.set(f"sensor.{name}_temperature", "20.0", unit_of_measurement="°C")
    home.set(f"sensor.{name}_humidity", str(humidity), unit_of_measurement="%")


def guessing(**fields: Any) -> dict[str, Any]:
    return heating(
        room(
            "bathroom",
            TRV,
            name="Bad",
            temperature_sensor="sensor.bad_temperature",
            humidity_sensor="sensor.bad_humidity",
        ),
        watched_rooms=[
            {
                "id": "dining_room",
                "name": "Dining Room",
                "temperature_sensor": "sensor.dining_temperature",
                "humidity_sensor": "sensor.dining_humidity",
            }
        ],
        **fields,
    )


async def steady(
    home: FakeHome, freezer: FrozenDateTimeFactory, minutes: int, bad: float, dining: float
) -> None:
    for _ in range(minutes // 10):
        air(home, "bad", bad)
        air(home, "dining", dining)
        await home.advance(freezer, 10 * MIN)


async def test_the_guess_counts_also_while_w16a_holds_it_back_and_a_stale_sensor_is_not_watched(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    cfg = guessing(window_reminder={"guess": True, "guess_shared": [["bathroom", "dining_room"]]})
    air(home, "bad", 50.0)
    air(home, "dining", 50.0)
    await started(home, cfg)
    # Fewer than five minutes of readings: the guess cannot judge yet, but it has a value.
    await steady(home, freezer, 30, 50.0, 50.0)
    assert shown(home) == ("0", [], ["Bad", "Dining Room"])

    air(home, "bad", 44.0)
    await home.advance(freezer, 5 * MIN)
    assert shown(home) == ("1", [("Bad", "guess")], ["Bad", "Dining Room"])
    # The dining room's opening begins while the bathroom's holds its notification back (W16a).
    air(home, "dining", 44.0)
    await home.advance(freezer, 5 * MIN)
    assert shown(home)[:2] == ("2", [("Bad", "guess"), ("Dining Room", "guess")])

    # No report of the dining room's sensors for as long as sensor_stale: not watched.
    for _ in range(30):
        air(home, "bad", 44.0)
        await home.advance(freezer, 10 * MIN)
    assert "Dining Room" not in shown(home)[2]
    assert "Bad" in shown(home)[2]


async def test_a_guessed_opening_counts_while_its_sensor_is_silent_until_it_is_dropped(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    air(home, "bad", 50.0)
    air(home, "dining", 50.0)
    await started(home, guessing(window_reminder={"guess": True}))
    await steady(home, freezer, 30, 50.0, 50.0)
    air(home, "bad", 44.0)
    await home.advance(freezer, 5 * MIN)
    assert shown(home)[:2] == ("1", [("Bad", "guess")])

    home.set("sensor.bad_humidity", "unavailable")
    await home.advance(freezer, MIN)
    assert shown(home) == ("1", [("Bad", "guess")], ["Bad", "Dining Room"])

    # A break (W17): the opening goes on through it.
    for _ in range(3):
        air(home, "dining", 50.0)
        await home.advance(freezer, 10 * MIN)
    assert shown(home) == ("1", [("Bad", "guess")], ["Bad", "Dining Room"])

    # No report for as long as sensor_stale: the guess drops it, and the room is not watched.
    for _ in range(30):
        air(home, "dining", 50.0)
        await home.advance(freezer, 10 * MIN)
    assert shown(home) == ("0", [], ["Dining Room"])


async def test_without_guess_true_there_is_no_guess(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    air(home, "bad", 50.0)
    air(home, "dining", 50.0)
    await started(home, guessing(window_reminder={}))

    assert home.hass.states.get(SENSOR) is None


# --- One source decides (W1, W13) ----------------------------------------------------------------


async def test_a_closed_contact_outweighs_the_detection_and_a_silent_one_falls_through(
    home: FakeHome,
) -> None:
    home.set(CONTACT, "off", device_class="window")
    home.set(DETECTION, "on")
    cfg = heating(bathroom(window_detection=DETECTION), window_reminder={"detection": True})
    await started(home, cfg)
    assert shown(home) == ("0", [], ["Bad"])

    home.set(CONTACT, "unavailable")
    await home.settle()
    assert shown(home) == ("1", [("Bad", "detection")], ["Bad"])


async def test_an_open_contact_outweighs_a_detection_that_says_closed(home: FakeHome) -> None:
    home.set(CONTACT, "on", device_class="window")
    home.set(DETECTION, "off")
    cfg = heating(bathroom(window_detection=DETECTION), window_reminder={"detection": True})
    await started(home, cfg)

    assert shown(home) == ("1", [("Bad", "contact")], ["Bad"])


async def test_the_guess_decides_before_the_detection_in_both_directions(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    cfg = heating(
        room(
            "bathroom",
            TRV,
            name="Bad",
            temperature_sensor="sensor.bad_temperature",
            humidity_sensor="sensor.bad_humidity",
            window_detection=DETECTION,
        ),
        window_reminder={"guess": True, "detection": True},
    )
    home.set(DETECTION, "on")
    air(home, "bad", 50.0)
    await started(home, cfg)
    for _ in range(3):
        air(home, "bad", 50.0)
        await home.advance(freezer, 10 * MIN)
    assert shown(home) == ("0", [], ["Bad"])  # the guess says closed, the detection open

    # Without the humidity the guess has no value: the detection decides.
    home.set("sensor.bad_humidity", "unavailable")
    await home.advance(freezer, MIN)
    assert shown(home) == ("1", [("Bad", "detection")], ["Bad"])

    home.set(DETECTION, "off")
    for _ in range(3):
        air(home, "bad", 50.0)
        await home.advance(freezer, 10 * MIN)
    air(home, "bad", 44.0)
    await home.advance(freezer, 5 * MIN)
    assert shown(home) == ("1", [("Bad", "guess")], ["Bad"])  # open, the detection closed


async def test_a_guess_with_one_reading_unknown_is_not_watched(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """Within the ten minutes before a gap breaks the history (W17): begun, and not to judge."""
    air(home, "bad", 50.0)
    air(home, "dining", 50.0)
    await started(home, guessing(window_reminder={"guess": True}))
    await steady(home, freezer, 30, 50.0, 50.0)

    home.set("sensor.bad_humidity", "unavailable")
    await home.advance(freezer, MIN)

    assert shown(home)[2] == ["Dining Room"]


# --- The entity ----------------------------------------------------------------------------------


async def test_a_reload_that_takes_the_last_source_away_removes_the_entity(
    home: FakeHome,
) -> None:
    home.set(CONTACT, "off")
    await started(home, heating(bathroom()))
    registry = er.async_get(home.hass)
    assert registry.async_get(SENSOR) is not None

    await home.reload(heating(room("bathroom", TRV, name="Bad")))

    assert registry.async_get(SENSOR) is None
    assert home.hass.states.get(SENSOR) is None


async def test_the_lists_are_not_recorded(home: FakeHome) -> None:
    home.set(CONTACT, "off")
    await started(home, heating(bathroom()))

    entity = home.hass.data[DATA_COMPONENT].get_entity(SENSOR)

    assert {"rooms", "watched"} <= entity._Entity__combined_unrecorded_attributes
