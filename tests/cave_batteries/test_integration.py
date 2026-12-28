"""The battery forecast in Home Assistant: the entity, the message, what survives a restart.
Invented names and levels."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components import persistent_notification as pn
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, HomeAssistant, ServiceCall
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers import label_registry as lr
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.cave_batteries.runtime import Battery
from custom_components.cave_batteries.schema import BatteryType
from tests.packages.helpers import read_as

ZONE = ZoneInfo("Europe/Berlin")
START = datetime(2030, 1, 1, 12, 0, tzinfo=ZONE)
SUMMARY = "sensor.cave_batteries"
HALL = "sensor.hall_motion_battery"
SHED = "sensor.shed_door_battery"
BATTERY = {"device_class": "battery", "unit_of_measurement": "%"}
CONFIG = (
    "version: 1\ntypes:\n  - sensor: sensor.hall_motion_battery\n    type: CR2032\n    count: 2\n"
)


class Home:
    def __init__(self, hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
        self.hass = hass
        self.freezer = freezer
        self.sent: list[ServiceCall] = []
        self.day = 0
        # After each firing: the hour and how many messages had gone out by then.
        self.log: list[tuple[int, int]] = []

    def write(self, text: str | None) -> None:
        path = Path(self.hass.config.path("cave", ".applied", "batteries.yaml"))
        path.parent.mkdir(parents=True, exist_ok=True)
        if text is None:
            path.unlink(missing_ok=True)
        else:
            path.write_text(text, encoding="utf-8")

    async def start(self, config: str | None = CONFIG) -> None:
        await self.hass.config.async_set_time_zone("Europe/Berlin")
        self.freezer.move_to(START)
        self.sent = async_mock_service(self.hass, "script", "cave_notify")
        self.write(config)
        assert await async_setup_component(self.hass, "cave_batteries", {"cave_batteries": {}})
        await self.hass.async_block_till_done()

    def level(self, entity: str, value: object, name: str | None = None, unit: str = "%") -> None:
        attributes = dict(
            BATTERY, friendly_name=name or entity.split(".")[1], unit_of_measurement=unit
        )
        self.hass.states.async_set(entity, str(value), attributes)

    async def move(self, when: datetime) -> None:
        self.freezer.move_to(when)
        async_fire_time_changed(self.hass, when)
        await self.hass.async_block_till_done()

    async def live(self, days: int, levels: dict[str, Any], hours: tuple[int, ...] = (10,)) -> None:
        """``days`` days on: each day the level of ``levels[entity](day)``, then ``hours``."""
        for _ in range(days):
            self.day += 1
            date = (START + timedelta(days=self.day)).date()
            morning = datetime(date.year, date.month, date.day, 9, 0, tzinfo=ZONE)
            self.freezer.move_to(morning)
            for entity, level in levels.items():
                self.level(entity, level(self.day) if callable(level) else level)
            await self.hass.async_block_till_done()
            for hour in hours:
                await self.move(morning.replace(hour=hour))
                self.log.append((hour, len(self.sent)))

    def shown(self) -> dict[str, dict[str, Any]]:
        state = self.hass.states.get(SUMMARY)
        assert state is not None
        return {item["name"]: item for item in state.attributes["batteries"]}

    @property
    def count(self) -> str:
        state = self.hass.states.get(SUMMARY)
        assert state is not None
        return state.state


@pytest.fixture
def home(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> Home:
    return Home(hass, freezer)


def later(day: int) -> int:
    return max(0, round(100 - 0.75 * day))  # about 27 days behind ``falling``


def async_get_persistent(hass: HomeAssistant) -> dict[str, Any]:
    return pn._async_get_or_create_notifications(hass)


def falling(day: int) -> int:
    return max(0, round(80 - 0.75 * day))


async def test_without_the_file_there_is_nothing(home: Home) -> None:
    await home.start(None)
    await home.live(3, {HALL: 80})

    assert home.hass.states.get(SUMMARY) is None
    assert home.sent == []


async def test_an_invalid_file_is_a_repair_notice(home: Home) -> None:
    await home.start("version: 9\n")

    assert home.hass.states.get(SUMMARY) is None
    assert ir.async_get(home.hass).async_get_issue("cave_batteries", "applied_file_invalid")


async def test_one_message_three_weeks_ahead_and_only_once(home: Home) -> None:
    await home.start()
    await home.live(35, {HALL: falling})
    assert home.sent == []
    assert home.shown()["hall_motion_battery"]["outlook"] in ("months", "weeks")

    await home.live(42, {HALL: falling})  # to about 22 %

    assert len(home.sent) == 1
    data = home.sent[0].data
    assert data["later"] is True, "it can wait for the daily summary"
    assert data["title"] == "Batteries soon"
    assert data["message"] == (
        "To change soon: hall_motion_battery in about 3 weeks (2 x CR2032). To buy: 2 x CR2032."
    )
    assert data["tag"] == "cave_batteries_soon"
    await home.live(5, {HALL: 21})
    assert len(home.sent) == 1


async def test_several_due_together_make_one_message_in_german(home: Home) -> None:
    home.hass.states.async_set("input_select.cave_message_language", "Deutsch")
    await home.start()

    await home.live(77, {HALL: falling, SHED: falling})

    assert len(home.sent) == 1
    message = home.sent[0].data["message"]
    assert message.startswith("Bald zu wechseln: ")
    assert "hall_motion_battery in etwa 3 Wochen (2 x CR2032); " in message
    assert "shed_door_battery in etwa 3 Wochen" in message
    assert message.endswith("Zu kaufen: 2 x CR2032.")
    state = home.hass.states.get(SUMMARY)
    assert state is not None
    assert state.state == "2"
    assert state.attributes["to_buy"] == [{"type": "CR2032", "count": 2}]
    assert state.attributes["without_type"] == ["shed_door_battery"]


async def test_a_name_is_shown_as_plain_text(home: Home) -> None:
    """Escaped in the UI, which reads Markdown, and without the signs of HTML on a phone."""
    await home.start(CONFIG.replace("CR2032", "CR_2032"))
    name = "*Hall* [x](y)\n<b>one</b> \N{RIGHT-TO-LEFT OVERRIDE}two"
    battery = Battery(HALL, name, "low", 9, of=BatteryType("CR_2032", 2))
    runtime = home.hass.config_entries.async_entries("cave_batteries")[0].runtime_data

    await runtime._notify([battery])

    (call,) = home.sent
    assert call.data["message"] == (
        "To change soon: *Hall* [x](y) bone/b two is low now (2 x CR_2032). To buy: 2 x CR_2032."
    )
    assert call.data["ui_message"] == (
        r"To change soon: \*Hall\* \[x\]\(y\) \<b\>one\<\/b\> two is low now "
        r"(2 x CR\_2032). To buy: 2 x CR\_2032."
    )


async def test_an_ordinary_name_reads_as_it_is(home: Home) -> None:
    """Without a sign that Markdown could read there is one text for both."""
    await home.start()
    runtime = home.hass.config_entries.async_entries("cave_batteries")[0].runtime_data

    await runtime._notify([Battery(HALL, "Käse & Tür (Flur-1)", "low", 9)])
    await runtime._notify([Battery(HALL, "Küche 2", "low", 9)])

    signs, plain = home.sent
    assert signs.data["message"] == "To change soon: Käse & Tür (Flur-1) is low now."
    assert read_as(signs.data["ui_message"]) == signs.data["message"]
    assert plain.data["message"] == "To change soon: Küche 2 is low now."
    assert "ui_message" not in plain.data


async def test_the_message_goes_out_at_the_files_time_only(home: Home) -> None:
    await home.start(CONFIG + "time: '18:00'\n")

    await home.live(77, {HALL: falling}, hours=(10, 18))

    assert len(home.sent) == 1
    assert next(hour for hour, sent in home.log if sent) == 18


async def test_unavailable_is_no_reading(home: Home) -> None:
    await home.start()
    await home.live(50, {HALL: falling})

    await home.live(3, {HALL: "unavailable"})

    shown = home.shown()["hall_motion_battery"]
    assert (shown["outlook"], shown["level"]) == ("unknown", None)
    assert home.count == "0"
    assert home.sent == []
    await home.live(1, {HALL: "unknown"})
    await home.live(1, {HALL: falling})
    assert home.shown()["hall_motion_battery"]["outlook"] in ("months", "weeks")


async def test_a_new_battery_begins_again(home: Home) -> None:
    await home.start()
    await home.live(77, {HALL: falling})
    assert len(home.sent) == 1

    await home.live(3, {HALL: 100})

    assert home.shown()["hall_motion_battery"]["outlook"] == "unknown"
    await home.live(30, {HALL: 100})
    assert len(home.sent) == 1


async def test_a_restart_keeps_the_history_and_sends_nothing(home: Home) -> None:
    await home.start()
    await home.live(77, {HALL: falling})
    assert len(home.sent) == 1
    before = home.shown()
    (entry,) = home.hass.config_entries.async_entries("cave_batteries")

    assert await home.hass.config_entries.async_reload(entry.entry_id)
    await home.hass.async_block_till_done()

    assert home.shown() == before
    await home.live(3, {HALL: 20})
    assert len(home.sent) == 1


async def test_a_restart_before_the_message_sends_nothing_by_itself(home: Home) -> None:
    await home.start()
    (entry,) = home.hass.config_entries.async_entries("cave_batteries")
    for _ in range(80):
        await home.live(1, {HALL: falling})
        track = entry.runtime_data.tracks[HALL]
        if track.soon is not None:
            break
    assert track.soon is not None
    assert not track.told

    assert await home.hass.config_entries.async_reload(entry.entry_id)
    await home.hass.async_block_till_done()

    assert home.sent == []
    await home.live(2, {HALL: falling})
    assert len(home.sent) == 1


async def test_a_timer_that_fires_at_night_sends_nothing(home: Home) -> None:
    await home.start()
    (entry,) = home.hass.config_entries.async_entries("cave_batteries")
    for _ in range(80):
        await home.live(1, {HALL: falling})
        if entry.runtime_data.tracks[HALL].soon is not None:
            break
    await home.live(1, {HALL: falling})  # the second day of "soon"
    await home.live(1, {HALL: falling}, hours=())
    date = (START + timedelta(days=home.day)).date()

    await home.move(datetime(date.year, date.month, date.day, 23, 30, tzinfo=ZONE))

    assert home.sent == []
    await home.live(2, {HALL: falling})
    assert len(home.sent) == 1


async def test_a_flag_gets_no_forecast_and_a_set_one_is_to_buy(home: Home) -> None:
    await home.start()
    flag = {"device_class": "battery", "friendly_name": "leak"}
    home.hass.states.async_set("binary_sensor.leak_battery", "off", flag)
    await home.live(1, {})
    assert home.shown()["leak"]["outlook"] == "flag"

    home.hass.states.async_set("binary_sensor.leak_battery", "on", flag)
    await home.hass.async_block_till_done()

    assert home.shown()["leak"]["outlook"] == "low"
    assert home.count == "1"
    assert home.sent == []


async def test_the_limit_of_low_battery_is_the_helpers(home: Home) -> None:
    await home.start()
    home.hass.states.async_set("input_text.cave_notify_battery_below", "40")
    home.level(HALL, 35)
    await home.hass.async_block_till_done()

    assert home.shown()["hall_motion_battery"]["outlook"] == "low"


async def test_phones_and_ignored_devices_are_left_out(home: Home) -> None:
    await home.start()
    entities = er.async_get(home.hass)
    devices = dr.async_get(home.hass)
    owner = MockConfigEntry(domain="test")
    owner.add_to_hass(home.hass)
    label = lr.async_get(home.hass).async_create("Cave ignore")
    watch = lr.async_get(home.hass).async_create("Cave watch")

    def add(name: str, platform: str, labels: set[str]) -> str:
        device = devices.async_get_or_create(
            config_entry_id=owner.entry_id, identifiers={(platform, name)}
        )
        devices.async_update_device(device.id, labels=labels)
        entry = entities.async_get_or_create(
            "sensor", platform, name, device_id=device.id, suggested_object_id=name
        )
        return entry.entity_id

    for entity, name in (
        (add("phone", "mobile_app", set()), "phone"),
        (add("hidden", "test", {label.label_id}), "hidden"),
        (add("kept", "test", {label.label_id, watch.label_id}), "kept"),
    ):
        home.level(entity, 50, name)
    await home.hass.async_block_till_done()

    assert set(home.shown()) == {"kept"}


async def test_reload_keeps_the_running_file_when_the_new_one_is_wrong(home: Home) -> None:
    await home.start()
    home.write("version: 9\n")

    with pytest.raises(Exception, match=r"not valid|reload_failed|version"):
        await home.hass.services.async_call("cave_batteries", "reload", blocking=True)

    assert home.hass.states.get(SUMMARY) is not None
    home.write(None)
    await home.hass.services.async_call("cave_batteries", "reload", blocking=True)
    await home.hass.async_block_till_done()
    assert home.hass.states.get(SUMMARY) is None


async def test_an_unreadable_store_starts_empty(home: Home, hass_storage: dict[str, Any]) -> None:
    hass_storage["cave_batteries"] = {
        "version": 1,
        "key": "cave_batteries",
        "data": {"batteries": {HALL: {"days": "no"}}},
    }
    home.level(HALL, 80)

    await home.start()

    assert home.shown()["hall_motion_battery"]["outlook"] == "unknown"
    assert ir.async_get(home.hass).async_get_issue("cave_batteries", "stored_state_unreadable")


# --- what the message holds --------------------------------------------------------------------


async def test_a_later_message_still_holds_the_earlier_battery(home: Home) -> None:
    await home.start()

    await home.live(110, {HALL: falling, SHED: later})

    assert len(home.sent) == 2
    assert "shed_door_battery" not in home.sent[0].data["message"]
    second = home.sent[1].data["message"]
    assert "shed_door_battery in about 3 weeks" in second
    assert "hall_motion_battery is low now (2 x CR2032)" in second
    assert second.endswith("To buy: 2 x CR2032.")


async def test_a_named_battery_stays_in_the_message_while_it_is_not_changed(home: Home) -> None:
    await home.start()
    await home.live(77, {HALL: falling, SHED: later})
    assert len(home.sent) == 1

    # The first sensor says nothing any more; it was named and was not changed.
    await home.live(33, {HALL: "unavailable", SHED: later})

    assert "hall_motion_battery soon (2 x CR2032)" in home.sent[1].data["message"]


async def test_a_battery_changed_today_is_not_named_again(home: Home) -> None:
    await home.start()
    (entry,) = home.hass.config_entries.async_entries("cave_batteries")
    await home.live(77, {HALL: falling, SHED: later})
    for _ in range(60):
        await home.live(1, {HALL: falling, SHED: later})
        if entry.runtime_data.tracks[SHED].soon is not None:
            break
    await home.live(1, {HALL: falling, SHED: later})

    await home.live(1, {HALL: 100, SHED: later})

    assert len(home.sent) == 2
    assert "hall_motion_battery" not in home.sent[1].data["message"]


async def test_a_change_without_a_jump_is_not_listed_again(home: Home) -> None:
    await home.start()

    def slow(day: int) -> int:
        return max(0, round(100 - 0.55 * day))  # announced some 7 weeks after ``falling``

    await home.live(77, {HALL: falling, SHED: slow})
    assert len(home.sent) == 1

    # From 22 to 46 %: under the 25 points that are seen as a new battery.
    await home.live(60, {HALL: 46, SHED: slow})

    assert home.shown()["hall_motion_battery"]["outlook"] == "months"
    assert len(home.sent) == 2
    assert "hall_motion_battery" not in home.sent[1].data["message"]


async def test_no_reading_now_starts_soon_over(home: Home) -> None:
    await home.start()
    (entry,) = home.hass.config_entries.async_entries("cave_batteries")
    for _ in range(80):
        await home.live(1, {HALL: falling})
        if entry.runtime_data.tracks[HALL].soon is not None:
            break

    await home.live(1, {HALL: "unavailable"})

    assert entry.runtime_data.tracks[HALL].soon is None
    assert home.sent == []
    await home.live(2, {HALL: falling})
    assert home.sent == []
    await home.live(1, {HALL: falling})
    assert len(home.sent) == 1


async def test_what_was_told_is_stored_before_the_script_is_called(
    home: Home, hass_storage: dict[str, Any]
) -> None:
    assert await async_setup_component(home.hass, "persistent_notification", {})
    await home.start()
    seen: list[bool] = []

    async def script(call: ServiceCall) -> None:
        seen.append(hass_storage["cave_batteries"]["data"]["batteries"][HALL]["told"])
        raise ValueError("the script fails")

    home.hass.services.async_register("script", "cave_notify", script)

    await home.live(77, {HALL: falling})

    assert seen == [True]
    assert "cave_batteries_soon" in async_get_persistent(home.hass)


async def test_without_the_script_it_is_a_persistent_notification(home: Home) -> None:
    assert await async_setup_component(home.hass, "persistent_notification", {})
    await home.start()
    home.hass.services.async_remove("script", "cave_notify")

    await home.live(77, {HALL: falling})

    note = async_get_persistent(home.hass)["cave_batteries_soon"]
    assert note["title"] == "Batteries soon"
    assert "hall_motion_battery" in read_as(note["message"])


# --- which sensors, and their devices ------------------------------------------------------------


def device_with(home: Home, *sensors: tuple[str, str]) -> list[str]:
    """One device with these (domain, object ID) entities."""
    owner = MockConfigEntry(domain="test")
    owner.add_to_hass(home.hass)
    device = dr.async_get(home.hass).async_get_or_create(
        config_entry_id=owner.entry_id, identifiers={("test", sensors[0][1])}
    )
    entities = er.async_get(home.hass)
    return [
        entities.async_get_or_create(
            domain, "test", name, device_id=device.id, suggested_object_id=name
        ).entity_id
        for domain, name in sensors
    ]


async def test_a_percentage_and_a_flag_of_one_device_are_listed_once(home: Home) -> None:
    percent, flag = device_with(home, ("sensor", "door"), ("binary_sensor", "door_low"))
    await home.start(
        "version: 1\ntypes:\n  - sensor: binary_sensor.door_low\n    type: AA\n    count: 2\n"
    )
    home.level(percent, 60, "door")
    attributes = {"device_class": "battery", "friendly_name": "door low"}
    home.hass.states.async_set(flag, "off", attributes)
    await home.hass.async_block_till_done()

    shown = home.shown()
    assert set(shown) == {"door"}
    # The type written for the flag is the device's.
    assert (shown["door"]["type"], shown["door"]["count"]) == ("AA", 2)

    home.hass.states.async_set(flag, "on", attributes)
    await home.hass.async_block_till_done()

    assert home.shown()["door"]["outlook"] == "low"


async def test_a_type_counts_once_per_device(home: Home) -> None:
    one, two = device_with(home, ("sensor", "left"), ("sensor", "right"))
    await home.start("version: 1\ntypes:\n  - sensor: sensor.left\n    type: AA\n    count: 2\n")
    home.level(one, 10, "left")
    home.level(two, 10, "right")
    await home.hass.async_block_till_done()

    state = home.hass.states.get(SUMMARY)
    assert state is not None
    assert state.attributes["to_buy"] == [{"type": "AA", "count": 2}]


async def test_another_unit_is_no_reading(home: Home) -> None:
    await home.start()
    home.level(HALL, 3, unit="V")
    await home.hass.async_block_till_done()

    shown = home.shown()["hall_motion_battery"]
    assert (shown["level"], shown["outlook"]) == (None, "unknown")


async def test_a_battery_that_is_gone_for_half_a_year_is_forgotten(home: Home) -> None:
    await home.start()
    (entry,) = home.hass.config_entries.async_entries("cave_batteries")
    await home.live(2, {HALL: 80, SHED: 80})
    home.hass.states.async_remove(HALL)
    await home.live(1, {SHED: 80})
    assert HALL in entry.runtime_data.tracks

    home.day += 200
    await home.live(2, {SHED: 80})

    assert set(entry.runtime_data.tracks) == {SHED}


async def test_one_reading_with_a_wrong_clock_forgets_nothing(home: Home) -> None:
    await home.start()
    (entry,) = home.hass.config_entries.async_entries("cave_batteries")
    await home.live(60, {HALL: 80, SHED: 80})
    home.hass.states.async_remove(SHED)

    home.day += 400
    await home.live(1, {HALL: 80})
    home.day -= 400
    await home.live(1, {HALL: 80})

    assert set(entry.runtime_data.tracks) == {HALL, SHED}
    assert len(entry.runtime_data.tracks[HALL].days) >= 60


# --- silent sensors (a limit) ------------------------------------------------------------------


async def test_a_sensor_marked_unavailable_is_read_no_more(home: Home) -> None:
    """The one sign of a silent device that is honest: Home Assistant's availability."""
    await home.start()
    (entry,) = home.hass.config_entries.async_entries("cave_batteries")
    await home.live(40, {HALL: falling})
    kept = entry.runtime_data.tracks[HALL].days

    await home.live(8, {HALL: "unavailable"})

    assert entry.runtime_data.tracks[HALL].days == kept
    assert home.shown()["hall_motion_battery"]["outlook"] == "unknown"


async def test_a_sensor_that_keeps_its_value_is_read_as_a_level_that_holds(home: Home) -> None:
    """The limit of the guide: a silent sensor that stays available looks like a steady one."""
    await home.start()
    (entry,) = home.hass.config_entries.async_entries("cave_batteries")
    home.level(HALL, 80)
    for _ in range(30):
        await home.live(1, {})

    assert len(entry.runtime_data.tracks[HALL].days) == 31


# --- renamed sensors -----------------------------------------------------------------------------


async def test_a_renamed_sensor_keeps_its_history_and_is_named_in_the_log(
    home: Home, caplog: pytest.LogCaptureFixture
) -> None:
    (percent,) = device_with(home, ("sensor", "hall_motion_battery"))
    assert percent == HALL
    await home.start()
    (entry,) = home.hass.config_entries.async_entries("cave_batteries")
    await home.live(40, {HALL: falling})
    days = entry.runtime_data.tracks[HALL].days

    er.async_get(home.hass).async_update_entity(HALL, new_entity_id="sensor.porch_battery")
    home.hass.states.async_remove(HALL)
    home.level("sensor.porch_battery", falling(home.day))
    await home.hass.async_block_till_done()

    runtime = entry.runtime_data
    assert HALL not in runtime.tracks
    assert runtime.tracks["sensor.porch_battery"].days[: len(days)] == days
    assert home.shown()["porch_battery"]["type"] == "CR2032"
    assert "sensor.hall_motion_battery, which is now sensor.porch_battery" in caplog.text


async def test_a_sensor_of_the_file_that_is_unknown_is_named_in_the_log(
    home: Home, caplog: pytest.LogCaptureFixture
) -> None:
    await home.start()

    assert "sensor.hall_motion_battery, which is unknown" in caplog.text


async def test_nothing_is_read_before_home_assistant_has_started(
    home: Home, caplog: pytest.LogCaptureFixture
) -> None:
    """The core's state says whether it has, not the event."""
    home.hass.set_state(CoreState.starting)
    await home.start()
    home.hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await home.hass.async_block_till_done()
    assert "which is unknown" not in caplog.text
    home.hass.set_state(CoreState.running)
    home.hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await home.hass.async_block_till_done()
    assert "sensor.hall_motion_battery, which is unknown" in caplog.text
