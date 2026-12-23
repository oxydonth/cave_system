"""The window-open reminder in Home Assistant (concept section 5.10).

The rules themselves are tested in ``test_window_reminder.py``; here the controller runs them on
fake thermostats and contacts: ``switch.cave_window_reminder`` with its attribute ``rooms``, the
reminders through ``script.cave_notify`` and their removal, a room without a thermostat, what
holds a reminder back as Home Assistant shows it (the outdoor temperature, the home mode, a room
switched off, the switch), the leaving message from presence, the detection with the room sensor's
veto, a reload, a restart and an applied file that cannot be read. Every test starts at 07:12 in
Europe/Berlin, so that the texts show the times of the concept's examples.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, HomeAssistant, ServiceCall
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir

from custom_components.cave_heating.const import DOMAIN, STORAGE_KEY
from custom_components.cave_heating.diagnostics import async_get_config_entry_diagnostics
from tests.cave_heating.fakes import FakeHome, FakeThermostat, config, room

MIN = timedelta(minutes=1)
ZONE = ZoneInfo("Europe/Berlin")
START = datetime(2026, 12, 7, 7, 12, tzinfo=ZONE)
TRV = "climate.bad_heizung"
CONTACT = "binary_sensor.bad_fenster_window"
MAIN = "binary_sensor.badezimmer_fenster_window"
DETECTION = "binary_sensor.bad_heizung_open_window_detected"
SENSOR = "sensor.bad_temperature"
SWITCH = "switch.cave_window_reminder"
OUTDOOR = "sensor.outdoor_temperature"
PHONE = "device_tracker.phone"
FIRST = "Bad: a window has been open for 20 minutes, since 07:12. Close it once the room is aired."
MAIN_FIRST = (
    "Badezimmer: a window has been open for 20 minutes, since 07:12. Close it once the room is "
    "aired."
)
OTHER = {"id": "main_bathroom", "name": "Badezimmer", "windows": [MAIN]}
# The opening that begins at START, as its buttons name it (W12): seconds since the epoch.
OPENING = str(int(START.timestamp()))


def buttons(
    room_id: str = "bathroom", opening: str = OPENING, *, last: bool = False
) -> list[dict[str, str]]:
    """The buttons of a reminder from contacts, as cave_heating hands them to the script."""
    snooze = {
        "action": f"CAVE_HEATING_WINDOW_SNOOZE:{room_id}|{opening}",
        "title": "Remind me in 15 min",
    }
    stop = {"action": f"CAVE_HEATING_WINDOW_STOP:{room_id}|{opening}", "title": "Stop reminding"}
    return [snooze] if last else [snooze, stop]


TIMING = {"debounce": 0}


@pytest.fixture(autouse=True)
async def berlin(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """07:12 on a Monday in Europe/Berlin."""
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(START)


class Notes:
    """``script.cave_notify`` and the persistent notifications, recorded in order."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

        async def notify(call: ServiceCall) -> None:
            self.calls.append(("notify", dict(call.data)))

        async def create(call: ServiceCall) -> None:
            self.calls.append(("create", dict(call.data)))

        async def dismiss(call: ServiceCall) -> None:
            self.calls.append(("dismiss", dict(call.data)))

        hass.services.async_register("script", "cave_notify", notify)
        hass.services.async_register("persistent_notification", "create", create)
        hass.services.async_register("persistent_notification", "dismiss", dismiss)

    def sent(self, notification_id: str = "cave_heating_window_bathroom") -> list[dict[str, Any]]:
        return [
            data
            for kind, data in self.calls
            if kind == "notify" and data["notification_id"] == notification_id
        ]

    def pushed(self, notification_id: str = "cave_heating_window_bathroom") -> list[str]:
        return [data["message"] for data in self.sent(notification_id) if data.get("copy", True)]

    def dismissed(self) -> list[str]:
        return [data["notification_id"] for kind, data in self.calls if kind == "dismiss"]

    def cleared(self) -> list[dict[str, Any]]:
        return [data for kind, data in self.calls if kind == "clear"]


@pytest.fixture
def notes(hass: HomeAssistant) -> Notes:
    return Notes(hass)


@pytest.fixture
def clear_script(hass: HomeAssistant, notes: Notes) -> None:
    """``script.cave_notify_clear`` of the notification package, recorded with the others."""

    async def clear(call: ServiceCall) -> None:
        notes.calls.append(("clear", dict(call.data)))

    hass.services.async_register("script", "cave_notify_clear", clear)


def heating(
    *,
    reminder: dict[str, Any] | None = None,
    rooms: list[dict[str, Any]] | None = None,
    **fields: Any,
) -> dict[str, Any]:
    """The guest bathroom with its thermostat and contact, and the reminder."""
    return config(
        *(rooms if rooms is not None else [room("bathroom", TRV, name="Bad", windows=[CONTACT])]),
        window_reminder={} if reminder is None else reminder,
        timing=TIMING,
        **fields,
    )


async def started(
    home: FakeHome, cfg: dict[str, Any] | None = None, *, closed: tuple[str, ...] = (CONTACT,)
) -> FakeThermostat:
    """The heating on, the contacts closed, the thermostat at the room's comfort."""
    for contact in closed:
        home.set(contact, "off")
    trv = await home.thermostat(TRV, target=21.0, current=20.0)
    await home.start(cfg if cfg is not None else heating())
    trv.commands.clear()
    return trv


# --- the switch -----------------------------------------------------------------------------------


async def test_a_home_without_the_block_has_no_switch_and_no_reminder(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    home.set(CONTACT, "off")
    await home.thermostat(TRV, target=21.0)
    await home.start(config(room("bathroom", TRV, name="Bad", windows=[CONTACT]), timing=TIMING))
    assert hass.states.get(SWITCH) is None
    assert er.async_get(hass).async_get_entity_id("switch", DOMAIN, "home_window_reminder") is None
    home.set(CONTACT, "on")
    await home.advance(freezer, 120 * MIN)
    assert notes.calls == []


async def test_the_switch_is_on_the_first_time_and_names_the_covered_rooms(
    hass: HomeAssistant, home: FakeHome, notes: Notes
) -> None:
    home.set(DETECTION, "off")
    rooms = [
        room("bathroom", TRV, name="Bad", windows=[CONTACT]),
        room("living_room", "climate.living", window_detection=[DETECTION]),
        room(
            "kitchen", "climate.kitchen", windows=["binary_sensor.kitchen"], window_reminder=False
        ),
        room("bedroom", "climate.bedroom"),
    ]
    await started(home, heating(rooms=rooms, reminder={"detection": True, "other_rooms": [OTHER]}))
    state = home.state(SWITCH)
    assert state.state == "on"
    assert state.attributes["rooms"] == ["bathroom", "living_room"]
    assert state.attributes["friendly_name"] == "Home Window reminder"
    registry = er.async_get(hass)
    assert registry.async_get_entity_id("switch", DOMAIN, "home_window_reminder") == SWITCH


async def test_the_switch_off_sends_nothing_and_on_again_sends_what_waited(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    await hass.services.async_call("switch", "turn_off", {"entity_id": SWITCH}, blocking=True)
    assert home.state(SWITCH).state == "off"
    home.set(CONTACT, "on")
    await home.advance(freezer, 40 * MIN)
    assert notes.sent() == []
    await hass.services.async_call("switch", "turn_on", {"entity_id": SWITCH}, blocking=True)
    await home.settle()
    assert notes.pushed() == [FIRST.replace("20 minutes", "40 minutes")]


async def test_the_switch_is_kept_across_a_restart_and_removed_with_the_block(
    hass: HomeAssistant, home: FakeHome, notes: Notes, hass_storage: dict[str, Any]
) -> None:
    await started(home)
    await hass.services.async_call("switch", "turn_off", {"entity_id": SWITCH}, blocking=True)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert hass_storage[STORAGE_KEY]["data"]["window_reminder"]["switch"] is False
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert home.state(SWITCH).state == "off"

    await home.reload(config(room("bathroom", TRV, name="Bad", windows=[CONTACT]), timing=TIMING))
    assert hass.states.get(SWITCH) is None
    assert er.async_get(hass).async_get_entity_id("switch", DOMAIN, "home_window_reminder") is None
    await home.reload(heating())
    assert home.state(SWITCH).state == "on", "the block back: as the first time"


# --- the reminders --------------------------------------------------------------------------------


async def test_three_reminders_through_the_script_and_the_notification_removed_at_the_closing(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    home.set(CONTACT, "on")
    await home.advance(freezer, 19 * MIN)
    assert notes.calls == []
    await home.advance(freezer, 100 * MIN)
    sent = notes.sent()
    assert [data["title"] for data in sent] == ["Window open"] * 3
    assert [data["message"] for data in sent] == [
        FIRST,
        "Bad: a window has been open for 50 minutes, since 07:12. Close it once the room is aired.",
        "Bad: a window has been open for 1 hour and 20 minutes, since 07:12. Close it once the "
        "room is aired. This is the last reminder until it has been closed.",
    ]
    assert all("copy" not in data for data in sent), "pushed"
    home.set(CONTACT, "off")
    await home.settle()
    assert notes.dismissed() == ["cave_heating_window_bathroom"]
    assert len(notes.sent()) == 3, "the closing is not pushed"


async def test_the_contact_pauses_the_room_and_the_reminder_sends_no_command(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    trv = await started(home)
    home.set(CONTACT, "on")
    await home.advance(freezer, 90 * MIN)
    assert home.state("binary_sensor.cave_bathroom_window_open").state == "on"
    assert trv.sent == [("set_hvac_mode", {"hvac_mode": "off"})], "the pause's command only"
    assert len(notes.sent()) == 3
    home.set(CONTACT, "off")
    await home.advance(freezer, 3 * MIN)
    assert trv.sent == [
        ("set_hvac_mode", {"hvac_mode": "off"}),
        ("set_temperature", {"temperature": 21.0, "hvac_mode": "heat"}),
    ]


async def test_a_room_without_a_thermostat_gets_the_same_reminders_and_no_entity(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    before = set(hass.states.async_entity_ids())
    await started(home, heating(reminder={"other_rooms": [OTHER]}), closed=(CONTACT, MAIN))
    created = set(hass.states.async_entity_ids()) - before
    assert not [entity for entity in created if "main_bathroom" in entity]
    assert home.state(SWITCH).attributes["rooms"] == ["bathroom"]
    home.set(MAIN, "on")
    await home.advance(freezer, 100 * MIN)
    assert notes.pushed("cave_heating_window_main_bathroom")[0] == MAIN_FIRST
    assert len(notes.pushed("cave_heating_window_main_bathroom")) == 3
    assert notes.sent() == []
    home.set(MAIN, "off")
    await home.settle()
    assert notes.dismissed() == ["cave_heating_window_main_bathroom"]


async def test_a_contact_of_other_rooms_that_does_not_exist_gets_the_repair_notice(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """A typo, or a renamed device: the room has no problem sensor, so the notice of section 5.4
    tells of it, and goes once the contact exists."""
    await started(home, heating(reminder={"other_rooms": [OTHER]}))
    issue_id = f"missing_main_bathroom_{MAIN}"
    issue = ir.async_get(hass).async_get_issue(DOMAIN, issue_id)
    assert issue is not None
    assert issue.translation_key == "missing_entity"
    assert issue.translation_placeholders == {
        "room": "Badezimmer",
        "entity": MAIN,
        "field": "windows (window_reminder.other_rooms)",
    }
    home.set(MAIN, "off")
    await home.advance(freezer, 1 * MIN)
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is None
    hass.states.async_remove(MAIN)
    await home.advance(freezer, 1 * MIN)
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is not None


async def test_a_contact_unavailable_for_a_minute_keeps_one_opening(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    home.set(CONTACT, "on")
    await home.advance(freezer, 19 * MIN)
    home.set(CONTACT, "unavailable")
    await home.advance(freezer, 1 * MIN)
    home.set(CONTACT, "on")
    await home.advance(freezer, 40 * MIN)
    assert notes.pushed() == [
        FIRST,
        "Bad: a window has been open for 50 minutes, since 07:12. Close it once the room is aired.",
    ]
    assert notes.dismissed() == []


@pytest.mark.parametrize(
    "hold",
    ["mild", "summer", "room off"],
)
async def test_nothing_when_mild_in_summer_or_in_a_room_switched_off(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes, hold: str
) -> None:
    home.set(OUTDOOR, "20.0", unit_of_measurement="°C")
    await started(home, heating(outdoor_temperature=OUTDOOR))
    if hold != "mild":
        home.set(OUTDOOR, "3.0", unit_of_measurement="°C")
    if hold == "summer":
        await hass.services.async_call(
            "select",
            "select_option",
            {"entity_id": "select.cave_home_mode", "option": "off"},
            blocking=True,
        )
    if hold == "room off":
        await hass.services.async_call(
            "climate",
            "set_hvac_mode",
            {"entity_id": "climate.cave_bathroom", "hvac_mode": "off"},
            blocking=True,
        )
    home.set(CONTACT, "on")
    await home.advance(freezer, 120 * MIN)
    assert notes.sent() == []


async def test_the_outdoor_temperature_is_in_the_text_and_cold_sends_what_waited(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    home.set(OUTDOOR, "16.0", unit_of_measurement="°C")
    await started(home, heating(outdoor_temperature=OUTDOOR))
    home.set(CONTACT, "on")
    await home.advance(freezer, 30 * MIN)
    assert notes.sent() == []
    home.set(OUTDOOR, "3.0", unit_of_measurement="°C")
    await home.settle()
    assert notes.pushed() == [
        "Bad: a window has been open for 30 minutes, since 07:12, and it is 3 °C outside. Close "
        "it once the room is aired."
    ]


async def test_leaving_names_the_rooms_with_a_window_open(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    home.set(PHONE, "home")
    await started(
        home,
        heating(reminder={"other_rooms": [OTHER]}, presence=[PHONE], away_delay="00:10:00"),
        closed=(CONTACT, MAIN),
    )
    home.set(MAIN, "on")
    await home.advance(freezer, 148 * MIN)  # 09:40
    home.set(CONTACT, "on")
    home.set(PHONE, "not_home")
    await home.advance(freezer, 9 * MIN)
    assert notes.sent("cave_heating_windows_away") == []
    await home.advance(freezer, 2 * MIN)
    (sent,) = notes.sent("cave_heating_windows_away")
    assert sent["title"] == "Window open"
    assert sent["message"] == "A window is still open: Badezimmer since 07:12, Bad since 09:40."
    await home.advance(freezer, 60 * MIN)
    assert len(notes.sent("cave_heating_windows_away")) == 1


async def test_with_detection_one_reminder_asks_and_a_room_sensor_that_warms_vetoes_it(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    home.set(DETECTION, "off")
    home.set(SENSOR, "19.0", unit_of_measurement="°C")
    rooms = [
        room("bathroom", TRV, name="Bad", window_detection=[DETECTION], temperature_sensor=SENSOR)
    ]
    await started(home, heating(rooms=rooms, reminder={"detection": True}), closed=())
    home.set(DETECTION, "on")
    await home.advance(freezer, 10 * MIN)
    home.set(DETECTION, "off")
    await home.advance(freezer, 15 * MIN)
    assert notes.pushed() == [
        "Bad: the thermostat noticed an open window at 07:12, 20 minutes ago. It cannot tell "
        "whether the window has been closed since: if it is still open, close it."
    ]
    home.set(DETECTION, "on")  # 07:37
    await home.advance(freezer, 5 * MIN)
    home.set(SENSOR, "18.5", unit_of_measurement="°C")
    await home.advance(freezer, 5 * MIN)
    home.set(SENSOR, "19.0", unit_of_measurement="°C")
    await home.advance(freezer, 30 * MIN)
    assert len(notes.pushed()) == 1, "0.5 K above its lowest: the window is closed"


async def test_a_room_sensor_gone_stale_does_not_veto_the_detections_reminder(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """W4a with a sensor that rose 0.5 K and then stopped reporting: stale when the reminder is
    due, so it says nothing, and the reminder goes out (section 5.4 fails warm)."""
    home.set(DETECTION, "off")
    home.set(SENSOR, "18.5", unit_of_measurement="°C")
    rooms = [
        room("bathroom", TRV, name="Bad", window_detection=[DETECTION], temperature_sensor=SENSOR)
    ]
    cfg = heating(rooms=rooms, reminder={"detection": True})
    cfg["timing"] = {**TIMING, "sensor_stale": "00:10:00"}
    await started(home, cfg, closed=())
    home.set(DETECTION, "on")
    await home.advance(freezer, 5 * MIN)
    home.set(SENSOR, "19.0", unit_of_measurement="°C")
    await home.advance(freezer, 20 * MIN)
    assert len(notes.pushed()) == 1, "the sensor last reported 15 minutes before: stale"


# --- restarts, reloads and the file ---------------------------------------------------------------


async def test_the_diagnostics_redact_whether_the_leaving_message_was_sent(
    hass: HomeAssistant, home: FakeHome
) -> None:
    """Whether it was sent says whether anybody is home, as presence does."""
    await started(home)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert home.runtime().diagnostics()["window_reminder"]["away_noted"] is False
    data = await async_get_config_entry_diagnostics(hass, entry)
    assert data["window_reminder"]["away_noted"] == "**REDACTED**"
    assert data["window_reminder"]["switch"] is True


async def restart(hass: HomeAssistant, freezer: FrozenDateTimeFactory, stopped: timedelta) -> None:
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    freezer.tick(stopped)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_a_restart_in_an_opening_sends_no_reminder_twice_and_shows_the_last_again(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    home.set(CONTACT, "on")
    await home.advance(freezer, 25 * MIN)
    assert notes.pushed() == [FIRST]
    await restart(hass, freezer, 5 * MIN)
    assert notes.sent()[-1] == {
        "title": "Window open",
        "message": FIRST,
        "notification_id": "cave_heating_window_bathroom",
        "copy": False,
        "tag": "cave_heating_window_bathroom",
    }
    assert notes.pushed() == [FIRST], "nothing pushed again"
    await home.advance(freezer, 20 * MIN)
    assert len(notes.pushed()) == 2, "the second at 50 minutes, as before"


async def test_a_restart_with_reminders_due_meanwhile_sends_one_at_the_start(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    home.set(CONTACT, "on")
    await home.advance(freezer, 10 * MIN)
    await restart(hass, freezer, 50 * MIN)
    assert notes.pushed() == [
        "Bad: a window has been open for 1 hour, since 07:12. Close it once the room is aired."
    ]
    await home.advance(freezer, 60 * MIN)
    assert len(notes.pushed()) == 3


async def test_nothing_is_sent_before_home_assistant_has_finished_starting(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """A detected opening whose reminder fell due while stopped is dropped at the start (W9);
    before the start nothing is sent at all, not even that one."""
    home.set(DETECTION, "off")
    rooms = [room("bathroom", TRV, name="Bad", window_detection=[DETECTION])]
    await started(home, heating(rooms=rooms, reminder={"detection": True}), closed=())
    home.set(DETECTION, "on")
    await home.advance(freezer, 5 * MIN)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    freezer.tick(30 * MIN)
    hass.set_state(CoreState.not_running)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await home.advance(freezer, 1 * MIN)
    assert notes.calls == []
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()
    await home.advance(freezer, 30 * MIN)
    assert notes.calls == []


async def test_the_start_of_home_assistant_shows_the_last_again_and_sends_what_fell_due(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """The real start: the entry set up while Home Assistant starts, the sources read when it has
    started (W7, W9)."""
    await started(home)
    home.set(CONTACT, "on")
    await home.advance(freezer, 25 * MIN)
    assert notes.pushed() == [FIRST]
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    freezer.tick(40 * MIN)
    hass.set_state(CoreState.not_running)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await home.advance(freezer, 1 * MIN)
    assert len(notes.sent()) == 1, "nothing before the start"
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()
    assert notes.sent()[1:] == [
        {
            "title": "Window open",
            "message": FIRST,
            "notification_id": "cave_heating_window_bathroom",
            "copy": False,
            "tag": "cave_heating_window_bathroom",
        },
        {
            "title": "Window open",
            "message": "Bad: a window has been open for 1 hour and 6 minutes, since 07:12. Close "
            "it once the room is aired.",
            "notification_id": "cave_heating_window_bathroom",
            "actions": buttons(),
            "tag": "cave_heating_window_bathroom",
            "tv": True,
        },
    ]


async def test_a_contact_open_at_a_start_says_since_at_least_the_start(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    home.set(CONTACT, "on")
    await home.thermostat(TRV, target=21.0)
    await home.start(heating())
    await home.advance(freezer, 20 * MIN)
    assert notes.pushed() == [
        "Bad: a window has been open since at least 07:12, when Home Assistant started. Close it "
        "once the room is aired."
    ]


async def test_an_applied_file_that_cannot_be_read_at_a_start_forgets_nothing(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    hass_storage: dict[str, Any],
) -> None:
    await started(home)
    home.set(CONTACT, "on")
    await home.advance(freezer, 25 * MIN)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    kept = hass_storage[STORAGE_KEY]["data"]["window_reminder"]
    await hass.async_add_executor_job(home.write_applied, "version: [")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    switch = hass.states.get(SWITCH)
    assert switch is None or switch.state == "unavailable"
    await home.advance(freezer, 6 * timedelta(seconds=1))  # the state file's delayed write
    assert hass_storage[STORAGE_KEY]["data"]["window_reminder"] == kept
    await home.reload(heating())
    await home.advance(freezer, 30 * MIN)
    assert len(notes.pushed()) == 2, "the opening goes on, counted from before"


async def test_a_reload_without_the_block_removes_every_notification(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home, heating(reminder={"other_rooms": [OTHER]}), closed=(CONTACT, MAIN))
    home.set(CONTACT, "on")
    home.set(MAIN, "on")
    await home.advance(freezer, 25 * MIN)
    await home.reload(config(room("bathroom", TRV, name="Bad", windows=[CONTACT]), timing=TIMING))
    assert sorted(notes.dismissed()) == [
        "cave_heating_window_bathroom",
        "cave_heating_window_main_bathroom",
    ]
    assert home.runtime().window_reminder is None
    await home.advance(freezer, 60 * MIN)
    assert len(notes.pushed()) == 1


async def test_a_reload_keeps_a_staying_rooms_opening(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    home.set(CONTACT, "on")
    await home.advance(freezer, 25 * MIN)
    await home.reload(heating(reminder={"repeat_every": "00:10:00"}))
    assert notes.dismissed() == []
    await home.advance(freezer, 5 * MIN)
    assert len(notes.pushed()) == 1, "the next was due 30 minutes after the first"
    await home.advance(freezer, 30 * MIN)
    assert len(notes.pushed()) == 3


# --- W12: the buttons on the phone ----------------------------------------------------------------


def press(hass: HomeAssistant, action: str, **data: Any) -> None:
    """A button pressed on the Home Assistant phone app: the event it fires."""
    hass.bus.async_fire("mobile_app_notification_action", {"action": action, **data})


async def test_each_reminder_carries_its_buttons_to_the_script(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    home.set(CONTACT, "on")
    await home.advance(freezer, 100 * MIN)
    assert [data["actions"] for data in notes.sent()] == [
        buttons(),
        buttons(),
        buttons(last=True),
    ]


async def test_remind_me_in_15_min_pressed_on_the_phone(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    home.set(CONTACT, "on")
    await home.advance(freezer, 21 * MIN)
    press(hass, buttons()[0]["action"], tag="anything", message=FIRST)  # Android adds its data
    await home.settle()
    await home.advance(freezer, 14 * MIN)
    assert notes.pushed() == [FIRST]
    await home.advance(freezer, 1 * MIN)
    assert notes.pushed()[1:] == [
        "Bad: a window has been open for 36 minutes, since 07:12. Close it once the room is aired."
    ]


async def test_stop_reminding_pressed_on_the_phone(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    home.set(CONTACT, "on")
    await home.advance(freezer, 21 * MIN)
    press(hass, buttons()[1]["action"])
    await home.advance(freezer, 120 * MIN)
    assert notes.pushed() == [FIRST]
    home.set(CONTACT, "off")
    await home.settle()
    assert notes.dismissed() == ["cave_heating_window_bathroom"], "closing removes it as before"


@pytest.mark.parametrize(
    "action",
    [
        "CAVE_COSTS_LATER:bathroom|2026-12",
        "URI",
        f"CAVE_HEATING_WINDOW_STOP:bathroom|{int(START.timestamp()) - 60}",
        None,
    ],
)
async def test_another_action_changes_nothing(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    action: str | None,
) -> None:
    await started(home)
    home.set(CONTACT, "on")
    await home.advance(freezer, 21 * MIN)
    data = {} if action is None else {"action": action}
    hass.bus.async_fire("mobile_app_notification_action", data)
    await home.advance(freezer, 100 * MIN)
    assert len(notes.pushed()) == 3


async def test_a_press_after_the_closing_without_the_block_or_unloaded_does_no_harm(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    home.set(CONTACT, "on")
    await home.advance(freezer, 21 * MIN)
    home.set(CONTACT, "off")
    await home.settle()
    press(hass, buttons()[0]["action"])
    await home.settle()
    home.set(CONTACT, "on")
    await home.advance(freezer, 19 * MIN)
    assert len(notes.pushed()) == 1, "the next opening's first is not brought forward"
    await home.advance(freezer, 2 * MIN)
    assert len(notes.pushed()) == 2
    await home.reload(config(room("bathroom", TRV, name="Bad", windows=[CONTACT]), timing=TIMING))
    press(hass, buttons()[1]["action"])
    await home.settle()
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert hass.bus.async_listeners().get("mobile_app_notification_action") == 1
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert "mobile_app_notification_action" not in hass.bus.async_listeners(), "no listener left"
    press(hass, buttons()[1]["action"])
    await home.settle()
    assert len(notes.pushed()) == 2


async def test_remind_me_in_15_min_is_kept_across_a_restart(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    home.set(CONTACT, "on")
    await home.advance(freezer, 21 * MIN)
    press(hass, buttons()[0]["action"])
    await home.settle()
    await restart(hass, freezer, 5 * MIN)
    await home.advance(freezer, 9 * MIN)
    assert notes.pushed() == [FIRST]
    await home.advance(freezer, 1 * MIN)
    assert len(notes.pushed()) == 2, "15 minutes after the press, not 30 after the reminder"


async def test_stop_reminding_is_kept_across_a_restart(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    home.set(CONTACT, "on")
    await home.advance(freezer, 21 * MIN)
    press(hass, buttons()[1]["action"])
    await home.settle()
    await restart(hass, freezer, 5 * MIN)
    await home.advance(freezer, 120 * MIN)
    assert notes.pushed() == [FIRST]
    stored = home.runtime().diagnostics()["window_reminder"]["openings"]["bathroom"]
    assert stored["stopped"] is True


# --- issue #188: moments stored by a clock that was ahead --------------------------------------


async def test_an_opening_stored_days_ahead_reminds_at_the_delay_from_the_start(
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
    notes: Notes,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """W9, issue #188: an opening whose start and next reminder were stored three days ahead.
    The start counts as the start of Home Assistant, and its first reminder comes ``delay`` (20
    minutes) after it, not three days later, saying "since at least"."""
    ahead = home.now() + timedelta(days=3)
    hass_storage[STORAGE_KEY] = {
        "version": 1,
        "minor_version": 1,
        "key": STORAGE_KEY,
        "data": {
            "window_reminder": {
                "switch": True,
                "contacts": {CONTACT: True},
                "openings": {
                    "bathroom": {
                        "start": ahead.isoformat(),
                        "due": (ahead + 20 * MIN).isoformat(),
                        "at_start": False,
                        "sent": 0,
                        "text": None,
                        "snoozed": False,
                        "stopped": False,
                    }
                },
            }
        },
    }
    home.set(CONTACT, "on")
    await home.thermostat(TRV, target=21.0)
    await home.start(heating())
    assert "room bathroom: the start of the open window" in caplog.text
    await home.advance(freezer, 19 * MIN)
    assert notes.pushed() == []
    await home.advance(freezer, 2 * MIN)
    assert notes.pushed() == [
        "Bad: a window has been open since at least 07:12, when Home Assistant started. Close it "
        "once the room is aired."
    ]


# --- the copy on the phone (W8) -------------------------------------------------------------------

KEY = "cave_heating_window_bathroom"


@pytest.mark.usefixtures("clear_script")
async def test_each_reminder_carries_its_tag_and_the_closing_clears_it_on_the_phone(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """Every reminder of the room goes with the room's id as the phone app's tag, so a repeat
    replaces the last on the phone; the closing removes it from the UI and the phone."""
    await started(home)
    home.set(CONTACT, "on")
    await home.advance(freezer, 51 * MIN)
    assert [data["tag"] for data in notes.sent()] == [KEY, KEY]
    home.set(CONTACT, "off")
    await home.settle()
    assert notes.cleared() == [{"notification_id": KEY, "tag": KEY}]
    assert notes.dismissed() == []
    assert len(notes.sent()) == 2, "the closing is not a notification"


@pytest.mark.usefixtures("clear_script")
async def test_a_window_closed_before_its_first_reminder_sends_no_clear(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """Nothing reached the phone, so the closing removes it from the UI alone."""
    await started(home)
    home.set(CONTACT, "on")
    await home.advance(freezer, 10 * MIN)
    home.set(CONTACT, "off")
    await home.settle()
    assert notes.cleared() == []
    assert notes.dismissed() == [KEY]
    assert notes.sent() == []


@pytest.mark.usefixtures("clear_script")
async def test_a_reminder_held_back_by_the_switch_sends_no_clear_at_the_closing(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """W5: the switch off holds every reminder back; the closing has nothing on the phone."""
    await started(home)
    await hass.services.async_call("switch", "turn_off", {"entity_id": SWITCH}, blocking=True)
    home.set(CONTACT, "on")
    await home.advance(freezer, 40 * MIN)
    home.set(CONTACT, "off")
    await home.settle()
    assert notes.sent() == []
    assert notes.cleared() == []


@pytest.mark.usefixtures("clear_script")
async def test_after_a_restart_the_closing_clears_the_reminder_sent_before_it(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """W7 shows the last reminder again in the UI only; the phone has it from before the
    restart, so the closing after the restart clears it there too."""
    await started(home)
    home.set(CONTACT, "on")
    await home.advance(freezer, 25 * MIN)
    await restart(hass, freezer, 5 * MIN)
    assert notes.sent()[-1]["copy"] is False
    home.set(CONTACT, "off")
    await home.settle()
    assert notes.cleared() == [{"notification_id": KEY, "tag": KEY}]


@pytest.mark.usefixtures("clear_script")
async def test_a_window_closed_while_stopped_clears_the_reminder_sent_before(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """The opening ends with the first reading after the restart, before W7 shows anything."""
    await started(home)
    home.set(CONTACT, "on")
    await home.advance(freezer, 25 * MIN)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    home.set(CONTACT, "off")
    freezer.tick(5 * MIN)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await home.settle()
    assert notes.cleared() == [{"notification_id": KEY, "tag": KEY}]
