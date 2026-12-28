"""The airing reminder in Home Assistant (concept section 5.14).

The rules themselves are tested in ``test_airing.py``; here the controller runs them on fake
thermostats and plain sensor states: the morning's message through ``script.cave_notify`` (with its
button, once for each recipient), a home that is away, a reading that is missing or stale, a room
whose mould notification is in force, the switch, a restart, a reload, a failing feature and the
days the clocks change, and a home without the block. Room A sits at 17.5 °C and 55 % (the coldest
spot of its walls at about 74 %, dew point 8.4 °C), room B at 17.5 °C and 60 % (about 81 %), with
2 °C outside; ``dew_point_gap`` is 8 K, so airing helps while the outdoor dew point is at most
0.4 °C for room A and 1.6 °C for room B: 80 % outside (-1.1 °C) helps, 100 % (2.0 °C) does not.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import entity_registry as er

from custom_components.cave_heating.const import DOMAIN, STORAGE_KEY
from custom_components.cave_heating.diagnostics import async_get_config_entry_diagnostics
from tests.cave_heating.fakes import FakeHome, FakeThermostat, config, room

MIN = timedelta(minutes=1)
HOUR = timedelta(hours=1)
ZONE = ZoneInfo("Europe/Berlin")
START = datetime(2026, 12, 7, 6, 0, tzinfo=ZONE)  # a Monday
TRV_A, TRV_B = "climate.room_a_heater", "climate.room_b_heater"
TEMPERATURE_A, HUMIDITY_A = "sensor.room_a_temperature", "sensor.room_a_humidity"
TEMPERATURE_B, HUMIDITY_B = "sensor.room_b_temperature", "sensor.room_b_humidity"
OUTDOOR_T, OUTDOOR_H = "sensor.outdoor_temperature", "sensor.outdoor_humidity"
PHONE = "device_tracker.phone"
PLAN_A, PLAN_B = "input_boolean.room_a_plan", "input_boolean.room_b_plan"
SWITCH = "switch.cave_airing_reminder"
ID = "cave_heating_airing"
APP_A, APP_B = "notify.mobile_app_phone_a", "notify.mobile_app_phone_b"
BUTTON = {"action": "URI", "title": "Open dashboard", "uri": "/cave-heating/room-room_b"}
TIMING = {"debounce": 0}
TEXT = (
    "Air the rooms this morning, the walls are damp: Room B about 81 %, Room A about 74 % on the "
    "coldest spot. Outside the air is drier (dew point -1.1 °C against 9.6 °C inside at most). "
    "Open the windows wide for a few minutes."
)


@pytest.fixture(autouse=True)
async def berlin(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """06:00 on a Monday in December, Europe/Berlin."""
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(START)


class Notes:
    """``script.cave_notify``'s calls, in order."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.calls: list[dict[str, Any]] = []

        async def notify(call: ServiceCall) -> None:
            self.calls.append(dict(call.data))

        hass.services.async_register("script", "cave_notify", notify)

    def airing(self) -> list[dict[str, Any]]:
        return [data for data in self.calls if data.get("notification_id") == ID]


@pytest.fixture
def notes(hass: HomeAssistant) -> Notes:
    return Notes(hass)


def heating(
    *, airing: dict[str, Any] | None = None, rooms: tuple[str, ...] = ("a", "b"), **fields: Any
) -> dict[str, Any]:
    """Rooms A and B, the guard (never notifying), the outdoor sensors and the reminder."""
    made = {
        "a": room(
            "room_a",
            TRV_A,
            name="Room A",
            temperature_sensor=TEMPERATURE_A,
            humidity_sensor=HUMIDITY_A,
            schedule=PLAN_A,
            eco_temperature=15.0,
        ),
        "b": room(
            "room_b",
            TRV_B,
            name="Room B",
            temperature_sensor=TEMPERATURE_B,
            humidity_sensor=HUMIDITY_B,
            schedule=PLAN_B,
            eco_temperature=15.0,
        ),
    }
    fields.setdefault("outdoor_temperature", OUTDOOR_T)
    fields.setdefault("outdoor_humidity", OUTDOOR_H)
    fields.setdefault("mould", {"high_for": "24:00:00"})
    fields.setdefault("presence", [PHONE])
    fields.setdefault("away_delay", "00:10:00")
    return config(
        *(made[key] for key in rooms),
        timing=TIMING,
        airing_reminder={"dew_point_gap": 8.0} | (airing or {}),
        **fields,
    )


def readings(
    home: FakeHome, outdoor_humidity: str | None = "80", outdoor: str | None = "2.0"
) -> None:
    """Every sensor reports; ``None`` leaves the outdoor humidity or temperature silent."""
    if outdoor is not None:
        home.set(OUTDOOR_T, outdoor, unit_of_measurement="°C")
    if outdoor_humidity is not None:
        home.set(OUTDOOR_H, outdoor_humidity, unit_of_measurement="%")
    home.set(TEMPERATURE_A, "17.5", unit_of_measurement="°C")
    home.set(HUMIDITY_A, "55", unit_of_measurement="%")
    home.set(TEMPERATURE_B, "17.5", unit_of_measurement="°C")
    home.set(HUMIDITY_B, "60", unit_of_measurement="%")


async def keep(
    home: FakeHome, freezer: FrozenDateTimeFactory, duration: timedelta, **values: Any
) -> None:
    """The sensors report every 10 minutes for ``duration``."""
    end = home.now() + duration
    while home.now() < end:
        readings(home, **values)
        await home.advance(freezer, min(10 * MIN, end - home.now()))


async def started(
    home: FakeHome, cfg: dict[str, Any] | None = None, *, at_home: bool = True, **values: Any
) -> tuple[FakeThermostat, FakeThermostat]:
    for plan in (PLAN_A, PLAN_B):
        home.set(plan, "off")
    home.set(PHONE, "home" if at_home else "not_home")
    readings(home, **values)
    a = await home.thermostat(TRV_A, target=15.0, current=17.0)
    b = await home.thermostat(TRV_B, target=15.0, current=17.0)
    await home.start(cfg if cfg is not None else heating())
    return a, b


async def restart(hass: HomeAssistant, freezer: FrozenDateTimeFactory, stopped: timedelta) -> None:
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    freezer.tick(stopped)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def to(
    home: FakeHome, freezer: FrozenDateTimeFactory, hour: int, minute: int = 0, **values: Any
) -> None:
    """Move on, the sensors reporting, to a local time of the same day."""
    target = home.now().astimezone(ZONE).replace(hour=hour, minute=minute, second=0, microsecond=0)
    await keep(home, freezer, target - home.now(), **values)


async def switch(hass: HomeAssistant, on: bool) -> None:
    await hass.services.async_call(
        "switch", "turn_on" if on else "turn_off", {"entity_id": SWITCH}, blocking=True
    )
    await hass.async_block_till_done()


def failing(home: FakeHome) -> dict[str, str]:
    result: dict[str, str] = home.runtime().diagnostics()["failing"]
    return result


# --- a home without the block ---------------------------------------------------------------


async def test_a_home_without_the_block_has_nothing_of_it(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    hass_storage: dict[str, Any],
) -> None:
    cfg = heating()
    del cfg["airing_reminder"]
    await started(home, cfg)
    assert hass.states.get(SWITCH) is None
    assert er.async_get(hass).async_get_entity_id("switch", DOMAIN, "home_airing_reminder") is None
    assert OUTDOOR_H not in home.runtime()._sensor_entities, "nothing reads it without the block"
    assert OUTDOOR_H not in home.runtime()._roles
    await to(home, freezer, 12)
    assert notes.calls == []
    assert home.runtime().diagnostics()["airing_reminder"] is None
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert "airing_reminder" not in hass_storage[STORAGE_KEY]["data"]


async def test_a_home_without_the_outdoor_humidity_does_not_watch_it(
    hass: HomeAssistant, home: FakeHome
) -> None:
    cfg = heating()
    del cfg["airing_reminder"]
    del cfg["outdoor_humidity"]
    await started(home, cfg)
    assert OUTDOOR_H not in home.runtime()._sensor_entities
    assert OUTDOOR_H not in home.runtime()._roles


# --- the entities ---------------------------------------------------------------------------


async def test_the_switch_is_on_the_first_time_and_names_the_rooms_that_take_part(
    hass: HomeAssistant, home: FakeHome
) -> None:
    extra = room(
        "hall", "climate.hall_heater", name="Hall", temperature_sensor="sensor.hall_t"
    )  # no humidity sensor: not guarded
    cfg = heating()
    cfg["rooms"].append(extra)
    cfg["rooms"].append(
        room(
            "room_c",
            "climate.room_c_heater",
            name="Room C",
            temperature_sensor="sensor.c_t",
            humidity_sensor="sensor.c_h",
            mould=False,
        )
    )
    cfg["watched_rooms"] = [
        {
            "id": "cellar",
            "name": "Cellar",
            "temperature_sensor": "sensor.cellar_t",
            "humidity_sensor": "sensor.cellar_h",
        }
    ]
    await started(home, cfg)
    state = home.state(SWITCH)
    assert state.state == "on"
    assert state.attributes["rooms"] == ["room_a", "room_b", "cellar"]
    assert state.attributes["last"] is None
    registry = er.async_get(hass)
    assert registry.async_get_entity_id("switch", DOMAIN, "home_airing_reminder") == SWITCH


# --- the morning --------------------------------------------------------------------------------


async def test_it_sends_once_at_time_through_the_script_with_its_button_and_tag(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    await to(home, freezer, 7, 55)
    assert notes.calls == []
    await to(home, freezer, 8, 1)
    assert notes.airing() == [
        {
            "title": "Airing",
            "message": TEXT,
            "notification_id": ID,
            "actions": [BUTTON],
            "tag": ID,
        }
    ]
    await to(home, freezer, 23, 0)
    assert len(notes.airing()) == 1
    last = home.state(SWITCH).attributes["last"]
    assert last["result"] == "sent"
    assert last["date"] == "2026-12-07"
    assert last["rooms"] == ["room_b", "room_a"]
    assert last["outdoor_dew_point"] == pytest.approx(-1.09, abs=0.01)
    assert last["inside_dew_point"] == pytest.approx(9.64, abs=0.01)


async def test_the_next_day_sends_again(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    await keep(home, freezer, 26 * HOUR)  # 08:00 the next day
    await keep(home, freezer, 10 * MIN)
    assert len(notes.airing()) == 2


async def test_without_recipients_the_script_is_called_once_as_every_notification_is(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    await to(home, freezer, 8, 1)
    (data,) = notes.airing()
    assert "notify_service" not in data


async def test_each_recipient_gets_one_call_with_its_service_and_the_same_text(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home, heating(airing={"recipients": [APP_A, APP_B, "notify.family_group"]}))
    await to(home, freezer, 8, 1)
    calls = notes.airing()
    assert [data["notify_service"] for data in calls] == [APP_A, APP_B, "notify.family_group"]
    assert {data["message"] for data in calls} == {TEXT}
    assert {data["notification_id"] for data in calls} == {ID}
    await to(home, freezer, 12)
    assert len(notes.airing()) == 3


async def test_a_gap_that_is_closed_sends_nothing_and_a_later_opening_does_not_either(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home, outdoor_humidity="100")
    await to(home, freezer, 8, 1, outdoor_humidity="100")
    assert notes.airing() == []
    assert home.state(SWITCH).attributes["last"]["result"] == "no_room"
    await keep(home, freezer, 3 * HOUR, outdoor_humidity="80")
    assert notes.airing() == []


async def test_a_room_below_surface_from_is_not_named(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home, heating(airing={"surface_from": 78.0}))
    await to(home, freezer, 8, 1)
    (data,) = notes.airing()
    assert "Room B about 81 %" in data["message"]
    assert "Room A" not in data["message"]


async def test_at_most_max_rooms_are_named_and_the_rest_counted(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home, heating(airing={"max_rooms": 1}))
    await to(home, freezer, 8, 1)
    (data,) = notes.airing()
    assert "Room B about 81 % on the coldest spot. 1 more room is damp too." in data["message"]


# --- nobody home ----------------------------------------------------------------------------------


async def test_somebody_arriving_before_catch_up_until_is_judged_once(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home, at_home=False)
    await to(home, freezer, 8, 30)
    assert notes.airing() == []
    assert home.state(SWITCH).attributes["last"]["result"] == "waiting_nobody_home"
    home.set(PHONE, "home")
    await home.settle()
    assert [data["message"] for data in notes.airing()] == [TEXT]
    home.set(PHONE, "not_home")
    await to(home, freezer, 10, 0)
    home.set(PHONE, "home")
    await to(home, freezer, 12, 0)
    assert len(notes.airing()) == 1, "a second arrival the same day sends nothing"


async def test_the_arrival_is_judged_with_the_readings_of_the_arrival(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home, at_home=False)
    await to(home, freezer, 8, 30)  # open at time
    readings(home, outdoor_humidity="100")  # closed at the arrival
    home.set(PHONE, "home")
    await home.settle()
    assert notes.airing() == []
    assert home.state(SWITCH).attributes["last"]["result"] == "no_room"
    await keep(home, freezer, HOUR, outdoor_humidity="80")
    assert notes.airing() == []


async def test_an_arrival_at_catch_up_until_sends_nothing(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home, at_home=False)
    await to(home, freezer, 10, 59)
    await keep(home, freezer, MIN)  # 11:00
    home.set(PHONE, "home")
    await to(home, freezer, 14, 0)
    assert notes.airing() == []
    assert home.state(SWITCH).attributes["last"]["result"] == "nobody_home"


async def test_the_home_mode_away_holds_it_back_until_it_is_left(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.cave_home_mode", "option": "away"},
        blocking=True,
    )
    await to(home, freezer, 8, 30)
    assert notes.airing() == []
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.cave_home_mode", "option": "auto"},
        blocking=True,
    )
    await home.settle()
    assert len(notes.airing()) == 1


async def test_a_holiday_sends_nothing_also_with_somebody_home(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home, heating(holiday={}))
    for entity, moment in (
        ("datetime.cave_holiday_start", START - HOUR),
        ("datetime.cave_holiday_end", START + 3 * 24 * HOUR),
    ):
        await hass.services.async_call(
            "datetime", "set_value", {"entity_id": entity, "datetime": moment}, blocking=True
        )
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": "switch.cave_holiday"}, blocking=True
    )
    await to(home, freezer, 11, 30)
    assert notes.airing() == []
    assert home.state(SWITCH).attributes["last"]["result"] == "holiday"


# --- a missing reading ------------------------------------------------------------------------


async def test_a_missing_outdoor_humidity_leaves_the_day_waiting_and_its_return_is_judged(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    home.set(OUTDOOR_H, "unavailable")
    await to(home, freezer, 8, 30, outdoor_humidity=None)
    assert notes.airing() == []
    assert home.state(SWITCH).attributes["last"]["result"] == "waiting_no_outdoor_reading"
    home.set(OUTDOOR_H, "80", unit_of_measurement="%")
    await home.settle()
    assert [data["message"] for data in notes.airing()] == [TEXT]


@pytest.mark.parametrize("bad", ["unknown", "unavailable", "0", "-3", "101", "wet"])
async def test_an_outdoor_humidity_that_is_no_reading_sends_nothing(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes, bad: str
) -> None:
    await started(home)
    await to(home, freezer, 8, 30, outdoor_humidity=bad)
    await to(home, freezer, 11, 30, outdoor_humidity=bad)
    assert notes.airing() == []
    assert home.state(SWITCH).attributes["last"]["result"] == "no_outdoor_reading"


async def test_a_stale_outdoor_humidity_is_no_reading_and_a_report_makes_it_one(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """Silent for more than ``sensor_stale`` (3 hours) at 08:00; a report at 08:40 is judged."""
    freezer.move_to(START - 4 * HOUR)
    home.set(OUTDOOR_H, "80", unit_of_measurement="%")
    freezer.move_to(START)
    await started(home, outdoor_humidity=None)
    await keep(home, freezer, 2 * HOUR - 10 * MIN, outdoor_humidity=None)
    assert notes.airing() == [], "07:50: not yet 08:00"
    await keep(home, freezer, 40 * MIN, outdoor_humidity=None)
    assert notes.airing() == []
    assert home.state(SWITCH).attributes["last"]["result"] == "waiting_no_outdoor_reading"
    home.set(OUTDOOR_H, "80", unit_of_measurement="%")
    await home.settle()
    assert len(notes.airing()) == 1


async def test_a_repeated_identical_report_of_a_stale_humidity_is_judged(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """A sensor that writes the same value again (Home Assistant reports it, and does not change
    the state) makes the reading fresh again: the waiting day is judged at that report."""
    freezer.move_to(START - 4 * HOUR)
    home.set(OUTDOOR_H, "80", unit_of_measurement="%")
    freezer.move_to(START)
    await started(home, outdoor_humidity=None)
    await keep(home, freezer, 2 * HOUR + 30 * MIN, outdoor_humidity=None)
    assert notes.airing() == []
    assert home.state(SWITCH).attributes["last"]["result"] == "waiting_no_outdoor_reading"
    hass.states.async_set(OUTDOOR_H, "80", {"unit_of_measurement": "%"})
    await home.settle()
    assert len(notes.airing()) == 1


async def test_a_missing_outdoor_temperature_is_no_reading_either(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    home.set(OUTDOOR_T, "unavailable")
    await to(home, freezer, 8, 30, outdoor=None)
    assert notes.airing() == []
    assert home.state(SWITCH).attributes["last"]["result"] == "waiting_no_outdoor_reading"


async def test_a_reading_that_returns_after_catch_up_until_sends_nothing(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    home.set(OUTDOOR_H, "unavailable")
    await to(home, freezer, 11, 5, outdoor_humidity=None)
    home.set(OUTDOOR_H, "80", unit_of_measurement="%")
    await to(home, freezer, 14, 0)
    assert notes.airing() == []


# --- a room whose mould notification is in force ------------------------------------------------


async def test_a_room_with_its_mould_notification_in_force_is_not_named_and_one_that_ended_is(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """Room B is high for 30 minutes from 06:00: its notification is in force at 08:00. When
    its humidity falls, the guard ends it, and the next morning names both rooms."""
    await started(home, heating(mould={"high_for": "00:30:00"}))
    await keep(home, freezer, 2 * HOUR + 10 * MIN)
    mould = [data for data in notes.calls if data["notification_id"] == "cave_heating_mould_room_b"]
    assert len(mould) == 1
    (airing,) = notes.airing()
    assert "Room A about 74 %" in airing["message"]
    assert "Room B" not in airing["message"]
    assert airing["actions"] == [{**BUTTON, "uri": "/cave-heating/room-room_a"}]
    # room B dries (the guard says "over"), and the next morning both are named
    home.set(HUMIDITY_B, "58", unit_of_measurement="%")
    await keep(home, freezer, 24 * HOUR)
    assert len(notes.airing()) == 2
    assert "Room A" in notes.airing()[1]["message"]


async def test_a_notification_the_guard_sends_in_the_same_evaluation_is_already_in_force(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """Room B is high from 06:00 and the guard tells of it at 08:00, in the evaluation that
    judges the morning: the guard is stepped first, so room B is left out."""
    await started(home, heating(mould={"high_for": "02:00:00"}))
    await to(home, freezer, 8, 1)
    assert [d for d in notes.calls if d["notification_id"] == "cave_heating_mould_room_b"]
    (airing,) = notes.airing()
    assert "Room B" not in airing["message"]
    assert "Room A about 74 %" in airing["message"]


async def test_when_every_qualifying_room_is_under_a_notification_nothing_is_sent(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home, heating(mould={"high_for": "00:30:00"}, rooms=("b",)))
    await keep(home, freezer, 2 * HOUR + 10 * MIN)
    assert [d for d in notes.calls if d["notification_id"] == "cave_heating_mould_room_b"]
    assert notes.airing() == []
    assert home.state(SWITCH).attributes["last"]["result"] == "no_room"


# --- the switch ---------------------------------------------------------------------------------


async def test_switched_off_nothing_is_sent_and_the_day_is_not_counted(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    await switch(hass, False)
    assert home.state(SWITCH).state == "off"
    await to(home, freezer, 11, 30)
    assert notes.airing() == []
    assert home.state(SWITCH).attributes["last"] is None
    await switch(hass, True)
    await to(home, freezer, 14, 0)
    assert notes.airing() == [], "the morning is not made up"
    await keep(home, freezer, 19 * HOUR)  # 09:00 the next day
    assert len(notes.airing()) == 1


async def test_the_switch_is_kept_across_a_restart(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    await started(home)
    await switch(hass, False)
    await restart(hass, freezer, 5 * MIN)
    assert home.state(SWITCH).state == "off"


# --- a restart and a reload ----------------------------------------------------------------------


async def test_a_restart_a_reload_and_a_second_look_after_the_judgement_send_nothing_again(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    await to(home, freezer, 8, 5)
    assert len(notes.airing()) == 1
    await restart(hass, freezer, 5 * MIN)
    await keep(home, freezer, 10 * MIN)
    await home.reload(heating())
    await keep(home, freezer, 2 * HOUR)
    await home.reload(heating(airing={"max_rooms": 5}))
    await keep(home, freezer, 2 * HOUR)
    assert len(notes.airing()) == 1
    await keep(home, freezer, 24 * HOUR)
    assert len(notes.airing()) == 2


async def test_a_restart_across_time_makes_the_morning_up_neither_then_nor_later(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    await to(home, freezer, 7, 50)
    await restart(hass, freezer, 20 * MIN)  # down across 08:00
    readings(home)
    await keep(home, freezer, 4 * HOUR)
    assert notes.airing() == []
    await keep(home, freezer, 24 * HOUR)
    assert len(notes.airing()) == 1, "the next morning is judged as always"


async def test_a_restart_before_time_still_judges_the_morning(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    await to(home, freezer, 6, 30)
    await restart(hass, freezer, 5 * MIN)
    readings(home)
    await to(home, freezer, 8, 10)
    assert len(notes.airing()) == 1


async def test_a_day_waiting_for_someone_stays_waiting_across_a_restart(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home, at_home=False)
    await to(home, freezer, 8, 30)
    await restart(hass, freezer, 30 * MIN)
    readings(home)
    assert home.state(SWITCH).attributes["last"]["result"] == "waiting_nobody_home"
    home.set(PHONE, "home")
    await home.settle()
    assert len(notes.airing()) == 1


async def test_a_day_waiting_for_a_reading_stays_waiting_across_a_restart(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    home.set(OUTDOOR_H, "unavailable")
    await to(home, freezer, 8, 30, outdoor_humidity=None)
    await restart(hass, freezer, 10 * MIN)
    assert notes.airing() == []
    readings(home)
    await home.settle()
    assert len(notes.airing()) == 1


async def test_a_restart_with_nobody_back_before_catch_up_until_sends_nothing(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home, at_home=False)
    await to(home, freezer, 8, 30)
    await restart(hass, freezer, 3 * HOUR)  # 11:30
    readings(home)
    home.set(PHONE, "home")
    await keep(home, freezer, 2 * HOUR)
    assert notes.airing() == []


# --- a failing feature ---------------------------------------------------------------------------


async def test_an_error_in_the_feature_leaves_the_day_waiting_and_stops_nothing_else(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    await started(home)
    broken = {"on": True}
    real = type(home.runtime()._airing)._read

    def read(self: Any, now: datetime) -> Any:
        if broken["on"]:
            raise RuntimeError("the humidity sensor misbehaved")
        return real(self, now)

    monkeypatch.setattr(type(home.runtime()._airing), "_read", read)
    await to(home, freezer, 8, 30)
    assert notes.airing() == []
    assert failing(home) == {"the airing reminder: its evaluation after the rooms": "RuntimeError"}
    assert home.state(SWITCH).attributes["last"]["result"] == "waiting_failed"
    # the rest of the controller works: a room's schedule turns on and its target follows
    home.set(PLAN_A, "on")
    await home.settle()
    assert home.state("climate.cave_room_a").attributes["temperature"] != 15.0
    assert home.state("sensor.cave_room_a_mould_risk").state in {"elevated", "high"}
    stored = home.runtime()._serialize()
    assert stored["airing_reminder"]["waiting"] == "2026-12-07"
    broken["on"] = False
    await keep(home, freezer, 15 * MIN)
    assert failing(home) == {}
    assert len(notes.airing()) == 1


# --- the rooms' readings, a retry, and the order of saving and sending ------------------------


async def test_the_outdoor_humidity_back_before_the_rooms_does_not_lose_the_day(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """One radio bridge down: every sensor unavailable at 08:00; the outdoor humidity returns
    first, the rooms' sensors a minute later."""
    await started(home)
    for entity in (OUTDOOR_H, TEMPERATURE_A, HUMIDITY_A, TEMPERATURE_B, HUMIDITY_B):
        home.set(entity, "unavailable")
    await home.advance(freezer, 2 * HOUR + 5 * MIN)
    assert notes.airing() == []
    assert home.state(SWITCH).attributes["last"]["result"] == "waiting_no_outdoor_reading"
    home.set(OUTDOOR_H, "80", unit_of_measurement="%")
    await home.advance(freezer, MIN)
    assert home.state(SWITCH).attributes["last"]["result"] == "waiting_no_room_reading"
    readings(home)
    await home.settle()
    assert len(notes.airing()) == 1


async def test_only_the_rooms_sensors_missing_at_time_leaves_the_day_waiting(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    for entity in (TEMPERATURE_A, HUMIDITY_A, TEMPERATURE_B, HUMIDITY_B):
        home.set(entity, "unavailable")
    await home.advance(freezer, 2 * HOUR + 30 * MIN)  # the outdoor sensors are fresh till 09:00
    assert notes.airing() == []
    assert home.state(SWITCH).attributes["last"]["result"] == "waiting_no_room_reading"
    readings(home)
    await home.settle()
    assert len(notes.airing()) == 1


async def test_a_failed_evaluation_is_tried_again_after_five_minutes_without_any_report(
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No sensor reports after 08:00: only the retry of ``step_failed`` brings the next try."""
    await started(home)
    await to(home, freezer, 7, 55)
    broken = {"on": True}
    real = type(home.runtime()._airing)._read

    def read(self: Any, now: datetime) -> Any:
        if broken["on"]:
            raise RuntimeError("misbehaved")
        return real(self, now)

    monkeypatch.setattr(type(home.runtime()._airing), "_read", read)
    await home.advance(freezer, 6 * MIN)  # 08:01, no report
    assert notes.airing() == []
    assert failing(home)
    broken["on"] = False
    await home.advance(freezer, 3 * MIN)
    assert notes.airing() == [], "not before the retry is due"
    await home.advance(freezer, 2 * MIN)
    assert len(notes.airing()) == 1


async def test_the_judged_day_is_in_the_state_file_before_the_message_is_sent(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    """A stop after the message cannot send it again, and one between the two loses it."""
    seen: list[Any] = []

    async def notify(call: ServiceCall) -> None:
        if call.data.get("notification_id") == ID:
            stored = hass_storage.get(STORAGE_KEY, {}).get("data", {})
            seen.append(stored.get("airing_reminder", {}).get("judged"))

    hass.services.async_register("script", "cave_notify", notify)
    await started(home)
    await to(home, freezer, 8, 1)
    assert seen == ["2026-12-07"]


# --- the clocks change ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("day", "time_of_day", "local_hour"),
    [
        (datetime(2026, 3, 29, 0, 30), "02:30", 3),  # spring: 02:00 becomes 03:00
        (datetime(2026, 10, 25, 0, 30), "02:30", 2),  # autumn: 03:00 becomes 02:00
    ],
)
async def test_on_the_days_the_clocks_change_it_sends_exactly_once(
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    day: datetime,
    time_of_day: str,
    local_hour: int,
) -> None:
    freezer.move_to(day.replace(tzinfo=ZONE))
    await started(home, heating(airing={"time": time_of_day, "catch_up_until": "23:59"}))
    await keep(home, freezer, 8 * HOUR)
    (data,) = notes.airing()
    assert data["message"] == TEXT
    await keep(home, freezer, 14 * HOUR)
    assert len(notes.airing()) == 1


# --- the diagnostics ------------------------------------------------------------------------------


async def test_the_diagnostics_leave_out_the_days(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home, at_home=False)
    await to(home, freezer, 8, 30)
    entry = home.hass.config_entries.async_entries(DOMAIN)[0]
    shown = (await async_get_config_entry_diagnostics(home.hass, entry))["airing_reminder"]
    assert shown == {
        "switch": True,
        "judged": "**REDACTED**",
        "waiting": "**REDACTED**",
        "last": "**REDACTED**",
        "sent_at": "**REDACTED**",
    }


async def test_the_saved_copy_is_what_was_written_not_a_second_look(
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``_saved`` (what the delayed save compares with) is the data written before the message,
    so a change made while the write ran is still saved afterwards."""
    await started(home)
    controller = home.runtime()
    real = type(controller)._serialize
    calls = {"n": 0}
    written: list[Any] = []

    def serialize(self: Any) -> dict[str, Any]:
        calls["n"] += 1
        return {**real(self), "call": calls["n"]}

    async def save(data: Any) -> None:
        written.append(data)

    monkeypatch.setattr(type(controller), "_serialize", serialize)
    monkeypatch.setattr(type(controller), "_save_if_changed", lambda self: None)
    monkeypatch.setattr(controller._store, "async_save", save)
    await to(home, freezer, 8, 1)
    assert len(written) == 1
    assert controller._saved is written[0]


# --- A10: a weather warning --------------------------------------------------------------------

WARNINGS = "sensor.cave_weather_warnings"


def storm(home: FakeHome, end: str, *, start: str = "07:00", kind: str = "storm") -> None:
    """A warning of the day of ``START``, as cave_dwd shows it."""
    day = "2026-12-07T"
    warning = {
        "kind": kind,
        "level": 1,  # A10 counts every level
        "start": f"{day}{start}+01:00",
        "end": f"{day}{end}+01:00",
    }
    home.set(WARNINGS, "2", warnings=[warning])


async def test_a_warning_that_ends_in_time_delays_the_message_to_its_end(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    storm(home, "09:30")
    await to(home, freezer, 9, 29)
    assert notes.airing() == []
    assert home.state(SWITCH).attributes["last"]["result"] == "waiting_warning"
    await to(home, freezer, 9, 31)
    assert [data["message"] for data in notes.airing()] == [TEXT]


async def test_a_warning_that_outlasts_the_window_leaves_the_day_out(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    storm(home, "12:00", kind="thunderstorm")
    await to(home, freezer, 23, 0)
    assert notes.airing() == []
    assert home.state(SWITCH).attributes["last"]["result"] == "warning"
    await keep(home, freezer, 9 * HOUR + 5 * MIN)  # 08:05 the next day
    assert len(notes.airing()) == 1


async def test_a_warning_taken_back_is_followed_at_once(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    storm(home, "12:00", kind="rain")
    await to(home, freezer, 8, 30)
    home.set(WARNINGS, "0", warnings=[])
    await home.settle()
    assert len(notes.airing()) == 1


@pytest.mark.parametrize(
    ("state", "kind", "start"),
    [("unavailable", "storm", "07:00"), ("2", "heat", "07:00"), ("2", "storm", "08:30")],
    ids=["unavailable", "another kind", "not yet in force"],
)
async def test_what_is_no_warning_in_force_holds_nothing_back(
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    state: str,
    kind: str,
    start: str,
) -> None:
    await started(home)
    warning = {
        "kind": kind,
        "start": f"2026-12-07T{start}+01:00",
        "end": "2026-12-07T12:00+01:00",
    }
    home.set(WARNINGS, state, warnings=[warning])
    await to(home, freezer, 8, 1)
    assert len(notes.airing()) == 1


@pytest.mark.parametrize("shown", ["unknown", "unavailable", "registered"])
@pytest.mark.parametrize("returns", [True, False])
async def test_after_a_restart_the_day_waits_up_to_5_minutes_for_the_warnings(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    shown: str,
    returns: bool,
) -> None:
    await started(home)
    storm(home, "12:00")
    await to(home, freezer, 8, 30)
    if shown == "registered":
        hass.states.async_remove(WARNINGS)
        er.async_get(hass).async_get_or_create(
            "sensor", "cave_dwd", "weather_warnings", suggested_object_id="cave_weather_warnings"
        )
    else:
        home.set(WARNINGS, shown)
    await restart(hass, freezer, MIN)
    await keep(home, freezer, 3 * MIN)  # the wait runs from when the sensor became unreadable
    assert notes.airing() == []
    if returns:
        storm(home, "12:00")
    await keep(home, freezer, 2 * MIN)
    assert len(notes.airing()) == (0 if returns else 1)


async def test_an_entry_that_cannot_be_read_holds_nothing_back_and_stops_nothing(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    end = "2026-12-07T09:00:00+01:00"
    home.set(
        WARNINGS,
        "2",
        warnings=[
            {"kind": ["storm"], "start": end, "end": end},
            {"kind": "storm", "start": "2026-13-45T00:00:00+01:00", "end": end},
            "storm",
            {"kind": "storm", "start": "2026-12-07T07:00:00+01:00", "end": end},
        ],
    )
    await to(home, freezer, 8, 59)
    assert notes.airing() == []
    await to(home, freezer, 9, 1)
    assert len(notes.airing()) == 1
    assert failing(home) == {}
