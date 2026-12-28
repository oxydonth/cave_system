"""The "Dry air" hint in Home Assistant (concept section 5.17).

The rules themselves are tested in ``test_dry_air.py``; here the controller runs them on fake
thermostats and plain sensor states. Rooms A and B sit at 21 °C and 30 % with 2 °C outside (the
coldest spot of their walls at about 43 %, level ``low``), so both are dry after three days and
the message goes on day 3, Thursday 10 December, at 08:00. All figures are invented.
"""

from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import entity_registry as er

from custom_components.cave_heating.builtin_features import DryAirFeature
from custom_components.cave_heating.const import DOMAIN, STORAGE_KEY
from custom_components.cave_heating.diagnostics import async_get_config_entry_diagnostics
from custom_components.cave_heating.dry_air import KEY, DryAir
from tests.cave_heating.fakes import FakeHome, config, room

MIN = timedelta(minutes=1)
HOUR = timedelta(hours=1)
DAY = timedelta(days=1)
ZONE = ZoneInfo("Europe/Berlin")
START = datetime(2026, 12, 7, 0, 0, tzinfo=ZONE)  # a Monday
ROOMS = ("a", "b")
OUTDOOR_T, OUTDOOR_H = "sensor.outdoor_temperature", "sensor.outdoor_humidity"
PHONE = "device_tracker.phone"
SWITCH = "switch.cave_dry_air"
ID = "cave_heating_dry_air"
APP_A, APP_B = "notify.mobile_app_phone_a", "notify.mobile_app_phone_b"
TEXT = (
    "The air has been dry for days: Room A about 30 %, Room B about 30 %. When it is cold "
    "outside, air only briefly, with the window wide open: long airing makes the rooms drier. A "
    "degree cooler, or laundry drying in the room, raises the humidity a little."
)


def feature(runtime: Any) -> DryAirFeature:
    """The hint's feature, which nothing but the list has."""
    [found] = [item for item in runtime._features if isinstance(item, DryAirFeature)]
    return found


@pytest.fixture(autouse=True)
async def berlin(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(START)


class Notes:
    """The calls of ``script.cave_notify`` and ``script.cave_notify_clear``, with their times."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.sent: list[tuple[datetime, dict[str, Any]]] = []
        self.cleared: list[tuple[datetime, dict[str, Any]]] = []

        async def notify(call: ServiceCall) -> None:
            self.sent.append((FakeHome.now(), dict(call.data)))

        async def clear(call: ServiceCall) -> None:
            self.cleared.append((FakeHome.now(), dict(call.data)))

        hass.services.async_register("script", "cave_notify", notify)
        hass.services.async_register("script", "cave_notify_clear", clear)

    def dry(self) -> list[dict[str, Any]]:
        return [data for _, data in self.sent if data.get("notification_id") == ID]

    def removed(self) -> list[dict[str, Any]]:
        return [data for _, data in self.cleared if data.get("notification_id") == ID]


@pytest.fixture
def notes(hass: HomeAssistant) -> Notes:
    return Notes(hass)


class House:
    """What the sensors say; ``report`` writes it, ``keep`` reports every hour."""

    def __init__(self, home: FakeHome, freezer: FrozenDateTimeFactory) -> None:
        self.home = home
        self.freezer = freezer
        self.humidity: dict[str, float | None] = dict.fromkeys((*ROOMS, "cellar"), 30.0)
        self.temperature: dict[str, float] = dict.fromkeys((*ROOMS, "cellar"), 21.0)
        self.outdoor = 2.0

    def report(self) -> None:
        home = self.home
        home.set(OUTDOOR_T, str(self.outdoor), unit_of_measurement="°C")
        home.set(OUTDOOR_H, "80", unit_of_measurement="%")
        for name, humidity in self.humidity.items():
            home.set(
                f"sensor.room_{name}_temperature",
                str(self.temperature[name]),
                unit_of_measurement="°C",
            )
            home.set(
                f"sensor.room_{name}_humidity",
                "unavailable" if humidity is None else str(humidity),
                unit_of_measurement="%",
            )

    async def keep(self, duration: timedelta) -> None:
        end = self.home.now() + duration
        while self.home.now() < end:
            self.report()
            await self.home.settle()
            await self.home.advance(self.freezer, min(HOUR, end - self.home.now()))

    async def to(self, day: int, hour: int = 0, minute: int = 0) -> None:
        """Move on to a local time of day ``day`` of the test."""
        target = (START + day * DAY).replace(hour=hour, minute=minute)
        await self.keep(target - self.home.now())


def heating(
    *,
    dry: dict[str, Any] | None = None,
    rooms: tuple[str, ...] = ROOMS,
    **fields: Any,
) -> dict[str, Any]:
    made = {
        name: room(
            f"room_{name}",
            f"climate.room_{name}_heater",
            name=f"Room {name.upper()}",
            temperature_sensor=f"sensor.room_{name}_temperature",
            humidity_sensor=f"sensor.room_{name}_humidity",
        )
        for name in ROOMS
    }
    fields.setdefault("outdoor_temperature", OUTDOOR_T)
    fields.setdefault("mould", {"high_for": "02:00:00"})
    fields.setdefault("presence", [PHONE])
    fields.setdefault("away_delay", "00:10:00")
    return config(
        *(made[name] for name in rooms), timing={"debounce": 0}, dry_air=dry or {}, **fields
    )


@pytest.fixture
def house(home: FakeHome, freezer: FrozenDateTimeFactory) -> House:
    return House(home, freezer)


async def started(house: House, cfg: dict[str, Any] | None = None, *, at_home: bool = True) -> None:
    house.home.set(PHONE, "home" if at_home else "not_home")
    house.report()
    for name in ROOMS:
        await house.home.thermostat(f"climate.room_{name}_heater", target=20.0, current=21.0)
    await house.home.start(cfg if cfg is not None else heating())


async def told(house: House, cfg: dict[str, Any] | None = None) -> None:
    """The message for rooms A and B is sent on day 3 at 08:00."""
    await started(house, cfg)
    await house.to(3, 8, 30)


async def restart(hass: HomeAssistant, freezer: FrozenDateTimeFactory, stopped: timedelta) -> None:
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    freezer.tick(stopped)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def switch(hass: HomeAssistant, on: bool) -> None:
    await hass.services.async_call(
        "switch", "turn_on" if on else "turn_off", {"entity_id": SWITCH}, blocking=True
    )
    await hass.async_block_till_done()


def attributes(home: FakeHome) -> dict[str, Any]:
    return dict(home.state(SWITCH).attributes)


# --- the block and the entity -----------------------------------------------------------------


async def test_a_home_without_the_block_has_nothing_of_it(
    hass: HomeAssistant, house: House, notes: Notes, hass_storage: dict[str, Any]
) -> None:
    cfg = heating()
    del cfg["dry_air"]
    await told(house, cfg)
    assert hass.states.get(SWITCH) is None
    assert er.async_get(hass).async_get_entity_id("switch", DOMAIN, "home_dry_air") is None
    assert notes.dry() == []
    assert house.home.runtime().diagnostics()["dry_air"] is None
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert "dry_air" not in hass_storage[STORAGE_KEY]["data"]


async def test_the_switch_names_the_rooms_that_take_part(hass: HomeAssistant, house: House) -> None:
    cfg = heating(summer_hints={}, outdoor_humidity=OUTDOOR_H)
    cfg["rooms"].append(
        room(
            "kitchen",
            "climate.kitchen_heater",
            temperature_sensor="sensor.k_t",
            humidity_sensor="sensor.k_h",
            mould=False,
        )
    )
    cfg["rooms"].append(
        room(
            "basement",
            "climate.basement_heater",
            temperature_sensor="sensor.b_t",
            humidity_sensor="sensor.b_h",
            damp_in_summer=True,
        )
    )
    cfg["rooms"].append(room("hall", "climate.hall_heater", temperature_sensor="sensor.h_t"))
    cfg["watched_rooms"] = [
        {
            "id": "cellar",
            "name": "Cellar",
            "temperature_sensor": "sensor.room_cellar_temperature",
            "humidity_sensor": "sensor.room_cellar_humidity",
        }
    ]
    await started(house, cfg)
    state = house.home.state(SWITCH)
    assert state.state == "on"
    assert state.attributes["rooms"] == ["room_a", "room_b", "cellar"]
    assert state.attributes["dry"] == []
    assert state.attributes["last"] is None
    guarded = house.home.state("switch.cave_mould_protection").attributes["rooms"]
    assert set(state.attributes["rooms"]) <= set(guarded)
    assert er.async_get(hass).async_get_entity_id("switch", DOMAIN, "home_dry_air") == SWITCH


async def test_a_day_ends_at_midnight_without_a_report(
    house: House, freezer: FrozenDateTimeFactory
) -> None:
    await started(house)
    await house.to(2, 22, 30)
    assert attributes(house.home)["dry"] == []
    house.report()
    await house.home.advance(freezer, 90 * MIN)  # 00:00, no report
    assert attributes(house.home)["dry"] == ["room_a", "room_b"]


# --- the message ------------------------------------------------------------------------------


async def test_it_is_sent_once_at_eight_through_the_script_with_its_button_and_tag(
    house: House, notes: Notes, freezer: FrozenDateTimeFactory
) -> None:
    await started(house)
    await house.to(3, 7)
    assert notes.dry() == []
    house.report()
    await house.home.advance(freezer, 90 * MIN)  # no report at 08:00: the timer sends
    ((at, data),) = [item for item in notes.sent if item[1].get("notification_id") == ID]
    assert at == (START + 3 * DAY).replace(hour=8)
    assert data == {
        "title": "Dry air",
        "message": TEXT,
        "notification_id": ID,
        "actions": [
            {"action": "URI", "title": "Open dashboard", "uri": "/cave-heating/room-room_a"}
        ],
        "tag": ID,
        "later": True,
    }
    await house.to(9, 12)
    assert len(notes.dry()) == 1
    assert attributes(house.home)["last"] == {"date": "2026-12-10", "rooms": ["room_a", "room_b"]}


async def test_each_recipient_gets_one_call(house: House, notes: Notes) -> None:
    await told(house, heating(dry={"recipients": [APP_A, APP_B]}))
    assert [data["notify_service"] for data in notes.dry()] == [APP_A, APP_B]
    assert {data["message"] for data in notes.dry()} == {TEXT}


async def test_it_is_written_in_the_settings_language(house: House, notes: Notes) -> None:
    house.home.set("input_select.cave_message_language", "Deutsch")
    await told(house)
    (data,) = notes.dry()
    assert data["title"] == "Trockene Luft"
    assert data["message"].startswith("Seit Tagen ist die Luft trocken: Room A etwa 30 %")


async def test_the_state_file_says_told_before_the_message_goes(
    hass: HomeAssistant,
    house: House,
    notes: Notes,
    hass_storage: dict[str, Any],
) -> None:
    seen: list[dict[str, Any]] = []

    async def notify(call: ServiceCall) -> None:
        if call.data.get("notification_id") == ID:
            seen.append(dict(hass_storage[STORAGE_KEY]["data"]["dry_air"]))

    hass.services.async_register("script", "cave_notify", notify)
    await told(house)
    (stored,) = seen
    assert stored["told"] is True
    assert stored["stands"] is True
    assert stored["last"] == {"date": "2026-12-10", "rooms": ["room_a", "room_b"]}


async def test_a_message_removed_between_storing_and_sending_does_not_go(
    house: House, notes: Notes, monkeypatch: pytest.MonkeyPatch
) -> None:
    await started(house)
    await house.to(3, 7)
    runtime = house.home.runtime()
    save = runtime._store.async_save
    done: list[bool] = []

    async def removed_meanwhile(data: dict[str, Any]) -> None:
        await save(data)
        if data.get("dry_air", {}).get("stands") and not done:
            done.append(True)
            runtime.turn(feature(runtime), KEY, False)

    monkeypatch.setattr(runtime._store, "async_save", removed_meanwhile)
    await house.to(3, 9)
    assert done, "the save came between"
    assert notes.dry() == []
    assert len(notes.removed()) == 1
    await switch(house.home.hass, True)
    await house.to(4, 12)
    assert notes.dry() == []


# --- DA4 ----------------------------------------------------------------------------------------


async def test_a_mild_day_or_the_summer_hints_day_sends_nothing(house: House, notes: Notes) -> None:
    house.outdoor = 6.0
    await told(house, heating(summer_hints={"day_from": 5.0}))
    assert notes.dry() == []


async def test_without_the_summer_hints_six_degrees_are_cold(house: House, notes: Notes) -> None:
    house.outdoor = 6.0
    await told(house)
    assert len(notes.dry()) == 1


async def test_it_waits_for_somebody_to_come_home(house: House, notes: Notes) -> None:
    await started(house, at_home=False)
    await house.to(3, 10)
    assert notes.dry() == []
    house.home.set(PHONE, "home")
    await house.home.settle()
    assert len(notes.dry()) == 1


async def test_a_holiday_holds_it_back(hass: HomeAssistant, house: House, notes: Notes) -> None:
    await started(house, heating(holiday={}))
    for entity, when in (("start", START), ("end", START + 10 * DAY)):
        await hass.services.async_call(
            "datetime",
            "set_value",
            {"entity_id": f"datetime.cave_holiday_{entity}", "datetime": when.isoformat()},
            blocking=True,
        )
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": "switch.cave_holiday"}, blocking=True
    )
    await house.to(5, 12)
    assert attributes(house.home)["dry"] == ["room_a", "room_b"]
    assert notes.dry() == []


# --- DA5 ----------------------------------------------------------------------------------------


def only_b(notes: Notes) -> None:
    (data,) = notes.dry()
    assert "Room B about 30 %" in data["message"]
    assert "Room A" not in data["message"]


@pytest.mark.parametrize(
    ("humidity", "level", "since"),
    [
        (50.0, "elevated", 7),  # surface about 72 %
        (75.0, "high", 7),  # high for less than ``high_for`` at 08:00
        (75.0, "high", 4),  # "Mould risk" in force
    ],
)
async def test_a_room_that_is_damp_is_held(
    house: House, notes: Notes, humidity: float, level: str, since: int
) -> None:
    await started(house)
    await house.to(3, since)
    house.humidity["a"] = humidity
    await house.to(3, 8, 30)
    assert house.home.state("sensor.cave_room_a_mould_risk").state == level
    only_b(notes)


async def test_a_level_kept_without_a_reading_holds_the_room(
    hass: HomeAssistant, house: House, notes: Notes
) -> None:
    await started(house)
    await house.to(3, 7)
    house.humidity["a"] = None
    await house.to(3, 8, 30)
    guarded = house.home.runtime().mould.rooms["room_a"]
    assert (guarded.level, guarded.risk) == ("low", None), "kept, but not known now"
    only_b(notes)


async def test_a_room_todays_airing_named_is_held(house: House, notes: Notes) -> None:
    cfg = heating(outdoor_humidity=OUTDOOR_H, airing_reminder={"surface_from": 50.0})
    await started(house, cfg)
    await house.to(3, 7)
    house.humidity["a"] = 45.0  # surface about 64 %: level low, but Airing names it
    await house.to(3, 8, 30)
    assert house.home.state("sensor.cave_room_a_mould_risk").state == "low"
    assert house.home.state("switch.cave_airing_reminder").attributes["last"]["rooms"] == ["room_a"]
    only_b(notes)


async def test_dry_air_and_a_damp_wall_at_minus_twenty(house: House, notes: Notes) -> None:
    house.outdoor = -20.0
    house.humidity["a"] = 34.0
    await told(house, heating(outdoor_humidity=OUTDOOR_H, airing_reminder={}))
    assert house.home.state("switch.cave_airing_reminder").attributes["last"]["rooms"] == ["room_a"]
    only_b(notes)


async def test_when_every_dry_room_is_held_it_comes_once_one_is_free(
    house: House, notes: Notes
) -> None:
    await started(house)
    await house.to(3, 7)
    house.humidity.update(a=50.0, b=50.0)
    await house.to(3, 12)
    assert notes.dry() == []
    house.humidity["b"] = 30.0
    await house.to(3, 13)
    (data,) = notes.dry()
    assert "Room B" in data["message"]
    assert "Room A" not in data["message"]


# --- DA8 ----------------------------------------------------------------------------------------


def removed_once(notes: Notes, recipients: tuple[str, ...] = ()) -> None:
    expected = [
        {"notification_id": ID, "tag": ID} | ({"notify_service": r} if r else {})
        for r in recipients or (None,)
    ]
    assert notes.removed() == expected


async def test_a_shower_leaves_it_and_mould_risk_removes_it_in_the_same_evaluation(
    house: House, notes: Notes, freezer: FrozenDateTimeFactory
) -> None:
    await told(house)
    house.humidity["a"] = 80.0
    await house.keep(HOUR)
    assert house.home.state("sensor.cave_room_a_mould_risk").state == "high"
    assert notes.removed() == []
    house.humidity["a"] = 30.0
    await house.keep(HOUR)
    assert notes.removed() == []
    house.humidity["a"] = 80.0
    await house.keep(3 * HOUR)
    removed = [at for at, data in notes.cleared if data["notification_id"] == ID]
    mould = [
        at for at, data in notes.sent if data["notification_id"] == "cave_heating_mould_room_a"
    ]
    assert removed == mould[:1]
    removed_once(notes)
    house.humidity["a"] = 30.0
    await house.to(8, 12)
    assert len(notes.dry()) == 1, "not sent again in the spell"


async def test_todays_airing_removes_it(house: House, notes: Notes) -> None:
    cfg = heating(
        outdoor_humidity=OUTDOOR_H, airing_reminder={"surface_from": 50.0, "time": "10:00"}
    )
    await told(house, cfg)
    house.humidity["a"] = 45.0
    await house.to(3, 10, 30)
    removed_once(notes)


@pytest.mark.parametrize("way", ["switch", "off", "recipients", "block"])
async def test_what_removes_it_once_for_each_recipient(
    hass: HomeAssistant, house: House, notes: Notes, way: str
) -> None:
    cfg = heating(dry={"recipients": [APP_A, APP_B]})
    await told(house, cfg)
    assert notes.removed() == []
    if way == "switch":
        await switch(hass, False)
    elif way == "off":
        await hass.services.async_call(
            "select",
            "select_option",
            {"entity_id": "select.cave_home_mode", "option": "off"},
            blocking=True,
        )
    elif way == "recipients":
        await house.home.reload(heating(dry={"recipients": [APP_B]}))
    else:
        cfg = heating()
        del cfg["dry_air"]
        await house.home.reload(cfg)
        assert hass.states.get(SWITCH) is None or hass.states.get(SWITCH).state == "unavailable"
    await house.home.settle()
    removed_once(notes, (APP_A, APP_B))
    await house.to(5, 12)
    removed_once(notes, (APP_A, APP_B))
    assert len(notes.dry()) == 2, "not sent again in the spell"


async def test_a_warm_yesterday_removes_it(house: House, notes: Notes) -> None:
    await told(house)
    house.outdoor = 15.0  # day 3 comes to a mean of about 10.4 °C
    await house.to(5, 1)
    removed_once(notes)
    assert notes.cleared[-1][0] == START + 4 * DAY, "at the midnight that ends a warm day"


async def test_a_named_room_no_longer_dry_removes_it(house: House, notes: Notes) -> None:
    await told(house)
    house.humidity["b"] = 45.0
    await house.to(4, 0, 30)
    removed_once(notes)


async def test_after_seven_days_it_is_removed_at_that_moment(
    house: House, notes: Notes, freezer: FrozenDateTimeFactory
) -> None:
    await told(house)
    await house.to(10, 7)
    assert notes.removed() == []
    house.report()
    await house.home.advance(freezer, 90 * MIN)
    removed_once(notes)
    assert notes.cleared[-1][0] == (START + 10 * DAY).replace(hour=8)


# --- DA9, DA10 ----------------------------------------------------------------------------------


async def test_after_a_restart_nothing_is_shown_or_sent_anew_and_it_is_still_removed(
    hass: HomeAssistant, house: House, notes: Notes, freezer: FrozenDateTimeFactory
) -> None:
    await told(house, heating(dry={"recipients": [APP_A]}))
    shown = len(notes.sent)
    await restart(hass, freezer, 5 * MIN)
    await house.to(5, 12)
    assert notes.dry() == [data for _, data in notes.sent[:shown] if data["notification_id"] == ID]
    assert notes.removed() == []
    await switch(hass, False)
    removed_once(notes, (APP_A,))


async def test_a_block_removed_while_stopped_removes_it_after_the_start(
    hass: HomeAssistant, house: House, notes: Notes, freezer: FrozenDateTimeFactory
) -> None:
    await told(house, heating(dry={"recipients": [APP_A]}))
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    cfg = heating()
    del cfg["dry_air"]
    await hass.async_add_executor_job(house.home.write_applied, cfg)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    removed_once(notes, (APP_A,))


async def test_a_block_that_goes_after_a_start_with_a_broken_file_removes_it(
    hass: HomeAssistant, house: House, notes: Notes
) -> None:
    await told(house, heating(dry={"recipients": [APP_A]}))
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_add_executor_job(house.home.write_applied, {"version": 1, "rooms": "none"})
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert notes.removed() == [], "nobody took the block out yet"
    cfg = heating()
    del cfg["dry_air"]
    await house.home.reload(cfg)
    removed_once(notes, (APP_A,))


async def test_a_sensor_without_a_reading_is_not_counted(
    hass: HomeAssistant, house: House, hass_storage: dict[str, Any]
) -> None:
    await started(house)
    await house.to(0, 2)
    house.humidity["a"] = None
    await house.to(0, 5)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    rooms = hass_storage[STORAGE_KEY]["data"]["dry_air"]["rooms"]
    assert rooms["room_a"]["day"]["covered"] == 2 * 3600
    assert rooms["room_b"]["day"]["covered"] == 5 * 3600


async def test_the_running_day_is_counted_up_to_the_stop(
    hass: HomeAssistant,
    house: House,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    await started(house)
    await house.to(0, 2)
    house.report()
    await house.home.settle()
    freezer.tick(HOUR)  # no timer runs
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    rooms = hass_storage[STORAGE_KEY]["data"]["dry_air"]["rooms"]
    assert rooms["room_a"]["day"]["covered"] == 3 * 3600


async def test_the_running_days_are_stored_every_hour_not_at_every_report(
    house: House, freezer: FrozenDateTimeFactory
) -> None:
    """The state file is written when what it holds changes: a report a minute for three hours is
    no change. What a power cut loses of a room's day is less than an hour, and nothing of the
    days that ended."""
    await started(house)
    await house.to(0, 12)
    controller = house.home.runtime()
    stored: list[dict[str, Any]] = [controller._saved]
    for minute in range(180):
        house.humidity["a"] = 30.0 + minute % 2
        house.report()
        await house.home.settle()
        await house.home.advance(freezer, MIN)
        if controller._saved["dry_air"] != stored[-1]["dry_air"]:
            stored.append(controller._saved)
        for name in ROOMS:
            day = stored[-1]["dry_air"]["rooms"][f"room_{name}"]["day"]
            kept = datetime.fromisoformat(day["at"])
            assert FakeHome.now() - kept <= HOUR
            assert day["covered"] == (kept - START).total_seconds()
    assert len(stored) == 1 + 3, "after each hour"
    await house.to(2, 23, 30)
    house.report()
    await house.home.settle()
    await house.home.advance(freezer, 30 * MIN)  # 00:00, no report
    room_b = controller._saved["dry_air"]["rooms"]["room_b"]
    assert list(room_b["days"].values()) == [30.0, 30.0, 30.0]
    assert room_b["dry"] is True
    begun = {"day_start": (START + 3 * DAY).astimezone(UTC).isoformat(), "covered": 0.0}
    assert begun.items() <= room_b["day"].items()


async def test_a_readings_turning_stale_is_a_moment_to_evaluate(house: House) -> None:
    await started(house)
    await house.to(0, 2)
    house.report()
    await house.home.settle()
    runtime = house.home.runtime()
    moments = list(feature(runtime).next_moments(house.home.now()))
    assert house.home.now() + 3 * HOUR in moments


async def test_diagnostics_say_nothing_of_the_message(
    house: House, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nor of a key that is new, of the hint or of a room."""
    await told(house)
    kept = DryAir.to_dict

    def with_new_keys(self: DryAir) -> dict[str, Any]:
        found = kept(self)
        found["rooms"]["room_a"]["new"] = found["new"] = "somebody is home"
        return found

    monkeypatch.setattr(DryAir, "to_dict", with_new_keys)
    entry = house.home.hass.config_entries.async_entries(DOMAIN)[0]
    stored = house.home.runtime().diagnostics()
    assert stored["dry_air"]["told"] is True
    shown = (await async_get_config_entry_diagnostics(house.home.hass, entry))["dry_air"]
    for key in ("last", "stands", "told", "sent_at", "sent_to", "new"):
        assert shown[key] == "**REDACTED**", key
    assert shown["switch"] is True
    assert shown["rooms"]["room_a"]["dry"] is True
    assert shown["rooms"]["room_a"].keys() == stored["dry_air"]["rooms"]["room_a"].keys()
    assert shown["rooms"]["room_a"]["new"] == "**REDACTED**"
    assert "new" not in shown["rooms"]["room_b"]


@pytest.mark.parametrize("damaged", ["30 %", ["room_a"], {"room_a": "30 %"}])
async def test_a_stored_part_of_another_form_is_left_out(
    hass: HomeAssistant,
    house: House,
    hass_storage: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    damaged: Any,
) -> None:
    """What the state file holds while the hint cannot be made is nobody's named key."""

    def broken(*_args: Any) -> None:
        raise RuntimeError("invented")

    monkeypatch.setattr(DryAirFeature, "create", broken)
    hass_storage[STORAGE_KEY] = {
        "version": 1,
        "minor_version": 1,
        "key": STORAGE_KEY,
        "data": {"home": {}, "rooms": {}, "dry_air": {"switch": False, "rooms": damaged}},
    }
    await started(house)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    shown = (await async_get_config_entry_diagnostics(hass, entry))["dry_air"]
    left_out = {"room_a": "**REDACTED**"} if isinstance(damaged, dict) else "**REDACTED**"
    assert shown == {"switch": False, "rooms": left_out}


async def test_a_block_that_cannot_be_read_on_a_reload_keeps_the_switch(
    hass: HomeAssistant, house: House, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The reload goes on for the rest, and the next good one has it right."""

    def broken(*_args: Any) -> None:
        raise RuntimeError("invented")

    await started(house)
    with monkeypatch.context() as patch:
        patch.setattr(DryAirFeature, "block", broken)
        await house.home.reload(heating(outdoor_humidity=OUTDOOR_H))
        assert er.async_get(hass).async_get_entity_id("switch", DOMAIN, "home_dry_air") == SWITCH
        assert house.home.state(SWITCH).state == "on"
        assert house.home.runtime().config.outdoor_humidity == OUTDOOR_H, "the rest is in effect"
        failing = house.home.runtime().diagnostics()["failing"]
        assert set(failing) == {
            "the dry-air hint: its configuration",
            "the dry-air hint: whether the file asks for it",
        }
    await house.home.reload(heating())
    assert house.home.runtime().diagnostics()["failing"] == {}


async def test_an_error_is_shown_and_tried_again_after_five_minutes(
    house: House, freezer: FrozenDateTimeFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    await started(house)
    original = DryAir.step
    calls: list[datetime] = []

    def broken(*args: Any) -> Any:
        calls.append(house.home.now())
        if len(calls) == 1:
            raise RuntimeError("invented")
        return original(*args)

    monkeypatch.setattr(DryAir, "step", broken)
    house.report()
    await house.home.settle()
    assert any("dry-air" in name for name in house.home.runtime().diagnostics()["failing"])
    first = calls[0]
    calls[1:] = []
    moments = feature(house.home.runtime()).next_moments(house.home.now())
    assert min(moment for moment in moments if moment is not None) == first + 5 * MIN
    await house.home.advance(freezer, 5 * MIN)
    assert first + 5 * MIN in calls
    assert not house.home.runtime().diagnostics()["failing"]


# --- a winter: never "air" and "air less" at once ----------------------------------------------


async def test_in_a_winter_no_room_is_named_by_this_and_told_to_air(
    house: House, notes: Notes
) -> None:
    """Cold and mild spells, showers, airings and drop-outs, an hour at a time for ten weeks:
    after every hour no room of a message that stands has "Mould risk" in force or was named by
    an "Airing" of the same day."""
    pick = random.Random(94)
    cfg = heating(
        outdoor_humidity=OUTDOOR_H,
        airing_reminder={"surface_from": 50.0},
        mould={"high_for": "02:00:00"},
    )
    await started(house, cfg)
    home = house.home
    conflicts = {"airing": 0, "mould": 0}
    named_ever: set[str] = set()
    base = dict.fromkeys(ROOMS, 30.0)
    for hour in range(24 * 70):
        day, of_day = divmod(hour, 24)
        if of_day == 0:
            house.outdoor = 2.0 if pick.random() < 0.9 else 12.0
            base = {
                name: pick.choice((28.0, 30.0, 32.0, 33.0, 33.0, 45.0 if day % 23 > 19 else 31.0))
                for name in ROOMS
            }
            if day % 23 > 19:
                base = dict.fromkeys(ROOMS, 45.0)
        for name in ROOMS:
            humidity: float | None = base[name]
            if of_day in (6, 7) and pick.random() < 0.12:
                humidity = 46.0  # a morning's damp: Airing names the room
            if 12 <= of_day <= 15 and day % 5 == 3 and name == ROOMS[day % 2]:
                humidity = 80.0  # a long shower: "Mould risk"
            if pick.random() < 0.02:
                humidity = None
            house.humidity[name] = humidity
        house.report()
        await home.advance(house.freezer, HOUR)

        runtime = home.runtime()
        dry = feature(runtime).instance
        assert dry is not None
        airing = runtime.airing.last
        today = home.now().astimezone(ZONE).date()
        aired = (
            set(airing.rooms)
            if airing and airing.day == today and airing.result == "sent"
            else set()
        )
        in_force = {room_id for room_id in dry.rooms if runtime.mould.in_force(room_id)}
        if dry.stands:
            named = set(dry.last[1])
            named_ever |= named
            assert not named & in_force, home.now()
            assert not named & aired, home.now()
        if dry.last is not None and (today - dry.last[0]).days < 7:
            conflicts["airing"] += bool(set(dry.last[1]) & aired)
            conflicts["mould"] += bool(set(dry.last[1]) & in_force)
    assert named_ever == {"room_a", "room_b"}
    assert conflicts["airing"] > 0, "the winter has no conflict with Airing"
    assert conflicts["mould"] > 0, "the winter has no conflict with Mould risk"
    assert len(notes.dry()) >= 3
