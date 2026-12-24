"""The note of what is open or on in Home Assistant (work package 90, concept section 5.18).

The rules of time are tested in ``test_leaving.py``; here the controller runs them on fake
thermostats, contacts, sensors and phones: what each source of a window gives, the machines and
``also``, the window reminder beside it, the recipients, the switch, restarts, reloads and a home
without the block.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import EVENT_CALL_SERVICE
from homeassistant.core import Event, HomeAssistant, ServiceCall, callback
from homeassistant.helpers import entity_registry as er

from custom_components.cave_heating.builtin_features import LeavingFeature
from custom_components.cave_heating.const import DOMAIN, STORAGE_KEY
from custom_components.cave_heating.diagnostics import async_get_config_entry_diagnostics
from custom_components.cave_heating.runtime import _logged
from tests.cave_heating.fakes import FakeHome, config, room

MIN = timedelta(minutes=1)
ZONE = ZoneInfo("Europe/Berlin")
START = datetime(2030, 1, 7, 12, 0, tzinfo=ZONE)
TRV_A, TRV_B = "climate.room_a_heater", "climate.room_b_heater"
CONTACT = "binary_sensor.room_a_window"
CONTACT_2 = "binary_sensor.room_a_window_2"
DETECTION = "binary_sensor.room_b_heater_open_window_detected"
TEMPERATURE, HUMIDITY = "sensor.room_b_temperature", "sensor.room_b_humidity"
OUTDOOR = "sensor.outdoor_temperature"
PHONE, PHONE_2 = "device_tracker.phone", "device_tracker.phone_2"
TV = "media_player.tv"
DRYER = "sensor.cave_laundry_dryer"
MODE = "select.cave_home_mode"
SWITCH = "switch.cave_leaving_note"
LANGUAGE = "input_select.cave_message_language"
ID = "cave_heating_leaving"
APP_A, APP_B = "notify.mobile_app_phone_a", "notify.mobile_app_phone_b"
ALSO = [{"entity": TV, "name": "TV"}]


@pytest.fixture(autouse=True)
async def berlin(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(START)


class Notes:
    """``script.cave_notify`` and ``script.cave_notify_clear``, recorded."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.fail: str | None = None

        async def notify(call: ServiceCall) -> None:
            if self.fail is not None and call.data.get("notify_service") == self.fail:
                raise ValueError("cannot send")
            self.calls.append(("notify", dict(call.data)))

        async def clear(call: ServiceCall) -> None:
            self.calls.append(("clear", dict(call.data)))

        hass.services.async_register("script", "cave_notify", notify)
        hass.services.async_register("script", "cave_notify_clear", clear)

    def of(self, kind: str, notification_id: str = ID) -> list[dict[str, Any]]:
        return [
            data
            for found, data in self.calls
            if found == kind and data["notification_id"] == notification_id
        ]

    def told(self) -> list[str]:
        return [data["message"] for data in self.of("notify")]

    def cleared(self) -> list[dict[str, Any]]:
        return self.of("clear")

    def reminders(self) -> list[str]:
        return [data["message"] for data in self.of("notify", "cave_heating_window_room_a")]


@pytest.fixture
def notes(hass: HomeAssistant) -> Notes:
    return Notes(hass)


def rooms(*, a: dict[str, Any] | None = None, b: dict[str, Any] | None = None) -> list[Any]:
    return [
        room("room_a", TRV_A, name="Room A", windows=[CONTACT], **(a or {})),
        room("room_b", TRV_B, name="Room B", **(b or {})),
    ]


def heating(
    note: dict[str, Any] | None = None,
    *,
    block: bool = True,
    made: list[Any] | None = None,
    **fields: Any,
) -> dict[str, Any]:
    fields.setdefault("presence", [PHONE])
    fields.setdefault("outdoor_temperature", OUTDOOR)
    if block:
        fields["leaving_note"] = note or {}
    return config(*(made or rooms()), timing={"debounce": 0}, **fields)


async def started(
    home: FakeHome, cfg: dict[str, Any] | None = None, *, outdoor: str = "2.0"
) -> None:
    home.set(PHONE, "home")
    home.set(PHONE_2, "home")
    home.set(CONTACT, "off")
    home.set(DETECTION, "off")
    home.set(OUTDOOR, outdoor, unit_of_measurement="°C")
    await home.thermostat(TRV_A, target=21.0, current=20.0)
    await home.thermostat(TRV_B, target=21.0, current=20.0)
    await home.start(cfg if cfg is not None else heating())


async def leave(home: FakeHome, freezer: FrozenDateTimeFactory, wait: int = 12) -> None:
    home.set(PHONE, "not_home")
    home.set(PHONE_2, "not_home")
    await home.settle()
    await home.advance(freezer, wait * MIN)


async def come_home(home: FakeHome) -> None:
    home.set(PHONE, "home")
    await home.settle()


async def mode(hass: HomeAssistant, option: str) -> None:
    await hass.services.async_call(
        "select", "select_option", {"entity_id": MODE, "option": option}, blocking=True
    )
    await hass.async_block_till_done()


def machine(hass: HomeAssistant, state: str) -> None:
    er.async_get(hass).async_get_or_create(
        "sensor", "cave_laundry", "dryer:state", suggested_object_id="cave_laundry_dryer"
    )
    hass.states.async_set(DRYER, state, {"friendly_name": "Dryer"})


def last(hass: HomeAssistant) -> str | None:
    found = hass.states.get(SWITCH)
    assert found is not None
    result: str | None = found.attributes["last"]
    return result


# --- without the block --------------------------------------------------------------------------


async def test_a_home_without_the_block_has_nothing_of_it_and_w6_as_before(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home, heating(block=False, window_reminder={}))
    home.set(CONTACT, "on")
    await leave(home, freezer, 31)
    assert hass.states.get(SWITCH) is None
    assert er.async_get(hass).async_get_entity_id("switch", DOMAIN, "home_leaving_note") is None
    assert notes.told() == []
    away = notes.of("notify", "cave_heating_windows_away")
    assert [data["message"] for data in away] == ["A window is still open: Room A since 12:00."]
    assert home.runtime().diagnostics()["leaving_note"] is None


@pytest.mark.parametrize("switched_on", [True, False])
async def test_with_the_block_w6_sends_nothing(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    switched_on: bool,
) -> None:
    await started(home, heating(window_reminder={}))
    if not switched_on:
        await hass.services.async_call("switch", "turn_off", {"entity_id": SWITCH}, blocking=True)
    home.set(CONTACT, "on")
    await leave(home, freezer, 40)
    assert notes.of("notify", "cave_heating_windows_away") == []
    assert len(notes.told()) == int(switched_on)
    assert last(hass) == ("sent" if switched_on else "switched_off")


# --- J6: windows --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("language", "title", "text"),
    [
        ("English", "Open or on", "Window open: Room A."),
        ("Deutsch", "Offen oder an", "Fenster offen: Room A."),
    ],
)
async def test_a_contact_says_window_open(
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    language: str,
    title: str,
    text: str,
) -> None:
    home.set(LANGUAGE, language)
    await started(home)
    home.set(CONTACT, "on")
    await leave(home, freezer)
    (sent,) = notes.of("notify")
    assert (sent["title"], sent["message"], sent["tag"]) == (title, text, ID)
    assert [action["uri"] for action in sent["actions"]] == ["/cave-heating/rooms"]
    assert "tv" not in sent
    assert "later" not in sent
    assert "notify_service" not in sent


async def test_a_contact_silent_while_open_says_maybe(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home, heating(window_reminder={}))
    home.set(CONTACT, "on")
    await home.advance(freezer, MIN)
    home.set(CONTACT, "unavailable")
    await leave(home, freezer)
    assert notes.told() == ["Maybe open: Room A."]


async def test_a_thermostats_detection_says_maybe_and_w4_sends_no_notice_of_it(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    cfg = heating(
        made=rooms(b={"window_detection": [DETECTION]}), window_reminder={"detection": True}
    )
    await started(home, cfg)
    home.set(PHONE, "not_home")
    home.set(PHONE_2, "not_home")
    await home.advance(freezer, MIN)
    home.set(DETECTION, "on")
    await home.advance(freezer, 60 * MIN)
    assert notes.told() == ["Maybe open: Room B."]
    assert notes.of("notify", "cave_heating_window_room_b") == []


async def guessed(home: FakeHome, freezer: FrozenDateTimeFactory) -> None:
    """Room B's sensors: steady, then a window's fall of the dew point."""
    for minute in range(30):
        home.set(TEMPERATURE, "20.0", unit_of_measurement="°C")
        home.set(HUMIDITY, "60" if minute < 20 else "35", unit_of_measurement="%")
        await home.advance(freezer, MIN)


def guess_heating(**reminder: Any) -> dict[str, Any]:
    made = rooms(b={"temperature_sensor": TEMPERATURE, "humidity_sensor": HUMIDITY})
    return heating(made=made, window_reminder={"guess": True} | reminder)


@pytest.mark.parametrize(
    ("outdoor", "text"), [("2.0", ["Maybe open: Room B."]), ("16.0", [])], ids=["cold", "mild"]
)
async def test_a_guess_says_maybe_and_only_while_w5_lets_it_through(
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    outdoor: str,
    text: list[str],
) -> None:
    await started(home, guess_heating(), outdoor=outdoor)
    await guessed(home, freezer)
    assert home.runtime().open_windows()[0] == [
        {"id": "room_b", "name": "Room B", "source": "guess"}
    ]
    notes.calls.clear()
    # Longer than 15 minutes after the guess's own notice, which the same phone got.
    home.set(TEMPERATURE, "20.0", unit_of_measurement="°C")
    await home.advance(freezer, 6 * MIN)
    await leave(home, freezer)
    assert notes.told() == text


@pytest.mark.parametrize(
    ("only_when_cold", "text"), [(False, ["Window open: Room A."]), (True, [])]
)
async def test_a_contact_counts_in_every_weather_unless_only_when_cold(
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    only_when_cold: bool,
    text: list[str],
) -> None:
    await started(home, heating({"only_when_cold": only_when_cold}), outdoor="16.0")
    home.set(CONTACT, "on")
    await leave(home, freezer)
    assert notes.told() == text


async def test_a_room_switched_off_counts_and_one_without_window_reminder_does_not(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    made = [
        room("room_a", TRV_A, name="Room A", windows=[CONTACT]),
        room("room_b", TRV_B, name="Room B", windows=[CONTACT_2], window_reminder=False),
    ]
    home.set(CONTACT_2, "off")
    await started(home, heating(made=made, window_reminder={}))
    await hass.services.async_call(
        "climate", "set_hvac_mode", {"entity_id": "climate.cave_room_a", "hvac_mode": "off"}
    )
    home.set(CONTACT, "on")
    home.set(CONTACT_2, "on")
    await leave(home, freezer)
    assert notes.told() == ["Window open: Room A."]


async def test_six_rooms_are_five_names_and_the_number_of_the_others(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    letters = "ABCDEF"
    contacts = [f"binary_sensor.window_{letter.lower()}" for letter in letters]
    made = []
    for letter, contact in zip(letters, contacts, strict=True):
        home.set(contact, "off")
        trv = f"climate.heater_{letter.lower()}"
        await home.thermostat(trv, target=21.0, current=20.0)
        made.append(room(f"room_{letter.lower()}", trv, name=letter, windows=[contact]))
    await started(home, heating(made=made))
    for contact in contacts:
        home.set(contact, "on")
    await leave(home, freezer)
    assert notes.told() == ["Window open: A, B, C, D, E and 1 more."]


# --- J7, J8: machines and also ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("state", "text"),
    [
        ("idle", []),
        ("running", ["Still running: Dryer."]),
        ("done", []),
        ("stopped", []),
        ("unavailable", []),
    ],
)
async def test_a_machine_is_named_while_it_runs(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    state: str,
    text: list[str],
) -> None:
    machine(hass, state)
    await started(home)
    await leave(home, freezer)
    assert notes.told() == text


async def test_machines_false_names_none_and_the_note_goes_once_the_machine_is_done(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    machine(hass, "running")
    await started(home, heating({"machines": False}))
    await leave(home, freezer)
    assert notes.told() == []
    await home.reload(heating())
    await come_home(home)
    await home.advance(freezer, 11 * MIN)
    await leave(home, freezer)
    assert notes.told() == ["Still running: Dryer."]
    machine(hass, "done")
    await home.settle()
    assert len(notes.cleared()) == 1


async def test_an_entry_of_also_is_named_and_the_note_goes_once_it_is_off(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    home.set(TV, "on", media_title="Something Private")
    await started(home, heating({"also": ALSO}))
    await leave(home, freezer)
    assert notes.told() == ["On: TV."]
    home.set(TV, "unavailable")
    await home.settle()
    assert notes.cleared() == []
    home.set(TV, "off")
    await home.settle()
    assert len(notes.cleared()) == 1


@pytest.mark.parametrize(("goes_off", "text"), [(True, []), (False, ["On: TV."])])
async def test_leaving_now_waits_for_the_tv(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    goes_off: bool,
    text: list[str],
) -> None:
    home.set(TV, "on")
    await started(home, heating({"also": ALSO}))
    await mode(hass, "away")
    await home.advance(freezer, timedelta(seconds=29))
    assert notes.told() == []
    if goes_off:
        home.set(TV, "off")
    await home.advance(freezer, timedelta(seconds=2))
    assert notes.told() == text


async def test_leaving_now_is_at_once_and_the_phones_still_here_remove_nothing(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    home.set(CONTACT, "off")
    await started(home)
    home.set(CONTACT, "on")
    await mode(hass, "away")
    assert notes.told() == ["Window open: Room A."]
    await home.advance(freezer, 5 * MIN)
    assert notes.cleared() == []
    await leave(home, freezer, 45)
    assert len(notes.told()) == 1
    assert notes.cleared() == []
    await come_home(home)
    assert len(notes.cleared()) == 1
    assert len(notes.told()) == 1


# --- J9: the window reminder beside it ------------------------------------------------------------


@pytest.mark.parametrize("delay", ["00:25:00", "00:22:00"], ids=["same minute", "3 min before"])
async def test_a_reminder_due_then_gives_one_message_and_the_next_one_later(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes, delay: str
) -> None:
    await started(home, heating(window_reminder={"delay": delay}))
    home.set(CONTACT, "on")
    await home.advance(freezer, 15 * MIN)
    await leave(home, freezer, 12)  # the note is due 25 minutes after the window opened
    assert len(notes.reminders()) + len(notes.told()) == 1
    if delay == "00:25:00":
        assert notes.told() == ["Window open: Room A."]
        await home.advance(freezer, 27 * MIN)
        assert notes.reminders() == [], "due 30 minutes after the note"
        await home.advance(freezer, 2 * MIN)
        assert len(notes.reminders()) == 1
    else:
        assert notes.told() == []


async def test_with_recipients_a_room_just_reminded_is_named_to_each(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    cfg = heating({"recipients": [APP_A, APP_B]}, window_reminder={"delay": "00:05:00"})
    await started(home, cfg)
    home.set(CONTACT, "on")
    await leave(home, freezer, 12)
    assert len(notes.reminders()) == 1
    assert [data["notify_service"] for data in notes.of("notify")] == [APP_A, APP_B]
    assert set(notes.told()) == {"Window open: Room A."}
    await come_home(home)
    assert [data["notify_service"] for data in notes.cleared()] == [APP_A, APP_B]


async def test_a_recipient_that_fails_does_not_keep_the_other_from_the_note(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    notes.fail = APP_A
    await started(home, heating({"recipients": [APP_A, APP_B]}))
    home.set(CONTACT, "on")
    await leave(home, freezer)
    assert [data["notify_service"] for data in notes.of("notify")] == [APP_B]
    await come_home(home)
    assert [data["notify_service"] for data in notes.cleared()] == [APP_A, APP_B]


# --- J5, J14, J15, J16 ---------------------------------------------------------------------------


@pytest.mark.parametrize("held", [True, False], ids=["running holiday", "begins in empty home"])
async def test_a_holiday_holds_nothing_back_and_is_no_departure(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    held: bool,
) -> None:
    await started(home, heating(holiday={}))
    now = home.now()
    begin = now if held else now + 40 * MIN
    for entity, value in (("start", begin), ("end", now + timedelta(days=3))):
        await hass.services.async_call(
            "datetime",
            "set_value",
            {"entity_id": f"datetime.cave_holiday_{entity}", "datetime": value},
            blocking=True,
        )
    await hass.services.async_call("switch", "turn_on", {"entity_id": "switch.cave_holiday"})
    await home.settle()
    if held:
        home.set(CONTACT, "on")
        await leave(home, freezer)
        assert len(notes.told()) == 1
    else:
        await leave(home, freezer)  # nothing open: the departure is over
        home.set(CONTACT, "on")
        await home.advance(freezer, 60 * MIN)
        assert home.state("sensor.cave_holiday").state == "holiday"
        assert notes.told() == []


async def restart(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    stopped: timedelta,
    meanwhile: Callable[[], None] | None = None,
) -> None:
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    freezer.tick(stopped)
    if meanwhile is not None:
        meanwhile()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


@pytest.mark.parametrize("waited", [5, 10, 12], ids=["before", "at", "after"])
async def test_a_restart_gives_one_note_in_all(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    waited: int,
) -> None:
    await started(home)
    home.set(CONTACT, "on")
    await leave(home, freezer, waited)
    await restart(hass, freezer, MIN)
    await home.advance(freezer, 30 * MIN)
    await restart(hass, freezer, MIN)
    await home.advance(freezer, 30 * MIN)
    assert len(notes.told()) == 1


async def test_a_departure_two_hours_old_at_the_start_gives_none(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    home.set(CONTACT, "on")
    await leave(home, freezer, 5)
    await restart(hass, freezer, 120 * MIN)
    await home.advance(freezer, 60 * MIN)
    assert notes.told() == []


async def test_the_judged_departure_is_in_the_state_file_before_the_message_goes(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    hass_storage: dict[str, Any],
) -> None:
    seen: list[bool] = []

    async def notify(_call: ServiceCall) -> None:
        seen.append(hass_storage[STORAGE_KEY]["data"]["leaving_note"]["judged"])

    hass.services.async_register("script", "cave_notify", notify)
    await started(home)
    home.set(CONTACT, "on")
    await leave(home, freezer)
    assert seen == [True]


async def test_the_switch_and_its_last_result(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    assert home.state(SWITCH).state == "on"
    assert last(hass) is None
    await leave(home, freezer, 5)
    await come_home(home)
    assert last(hass) == "came_back"
    await leave(home, freezer)
    assert last(hass) == "nothing"


async def test_the_diagnostics_hold_the_switch_and_nothing_of_a_departure(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    home.set(CONTACT, "on")
    await leave(home, freezer)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    download = await async_get_config_entry_diagnostics(hass, entry)
    assert download["leaving_note"] == {"switch": True}


async def test_the_note_sends_no_command_and_changes_no_mode(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    home.set(TV, "on")
    await started(home, heating({"also": ALSO}))
    called: list[str] = []

    @callback
    def record(event: Event) -> None:
        called.append(f"{event.data['domain']}.{event.data['service']}")

    hass.bus.async_listen(EVENT_CALL_SERVICE, record)
    await leave(home, freezer)
    assert notes.told()
    assert [name for name in called if name.split(".")[0] != "script"] == []
    assert home.state(MODE).state == "auto"
    assert home.state(TV).state == "on"


@pytest.mark.parametrize("over_a_restart", [False, True])
async def test_the_block_gone_removes_the_note(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    over_a_restart: bool,
) -> None:
    await started(home, heating({"recipients": [APP_A]}))
    home.set(CONTACT, "on")
    await leave(home, freezer)
    if over_a_restart:
        await hass.async_add_executor_job(home.write_applied, heating(block=False))
        await restart(hass, freezer, MIN)
    else:
        await home.reload(heating(block=False))
    assert [data["notify_service"] for data in notes.cleared()] == [APP_A]
    assert hass.states.get(SWITCH) is None


async def test_a_tracker_unavailable_past_its_grace_counts_as_home(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """Section 5.4: 29 minutes of silence keep the reading "not home", 31 do not."""
    for lost, expected in ((29, 1), (31, 0)):
        notes.calls.clear()
        if lost == 29:
            await started(home, heating({"after": "00:35:00"}, away_delay="00:40:00"))
            home.set(CONTACT, "on")
        else:
            await come_home(home)
            await home.advance(freezer, 15 * MIN)
        await leave(home, freezer, 1)
        home.set(PHONE, "unavailable")
        await home.advance(freezer, lost * MIN)
        home.set(PHONE, "not_home")
        await home.advance(freezer, 7 * MIN)
        assert len(notes.told()) == expected, lost


async def stop_reminding(hass: HomeAssistant, notes: Notes) -> None:
    """A press of the latest reminder's "Stop reminding" (W12)."""
    (button,) = [
        action["action"]
        for action in notes.of("notify", "cave_heating_window_room_a")[-1]["actions"]
        if action["action"].startswith("CAVE_HEATING_WINDOW_STOP")
    ]
    hass.bus.async_fire("mobile_app_notification_action", {"action": button})
    await hass.async_block_till_done()


async def test_a_room_whose_reminders_were_stopped_is_named_however_lately_it_was_reminded(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home, heating(window_reminder={}))
    home.set(CONTACT, "on")
    await home.advance(freezer, 21 * MIN)
    assert len(notes.reminders()) == 1
    await stop_reminding(hass, notes)
    await home.advance(freezer, 3 * MIN)
    await mode(hass, "away")
    assert notes.told() == ["Window open: Room A."]


async def test_a_window_opened_again_is_named_though_the_last_opening_was_reminded(
    home: FakeHome, hass: HomeAssistant, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home, heating(window_reminder={}))
    home.set(CONTACT, "on")
    await home.advance(freezer, 21 * MIN)
    assert len(notes.reminders()) == 1
    home.set(CONTACT, "off")
    await home.advance(freezer, 2 * MIN)
    home.set(CONTACT, "on")
    await home.advance(freezer, 2 * MIN)
    await mode(hass, "away")
    assert notes.told() == ["Window open: Room A."]


# --- what a note must not get wrong --------------------------------------------------------------


async def test_a_tracker_that_falls_silent_ends_no_departure_and_removes_no_note(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """Past its grace it counts as home (section 5.4), which is no return."""
    await started(home)
    home.set(CONTACT, "on")
    await leave(home, freezer)
    home.set(PHONE, "unavailable")
    await home.advance(freezer, 45 * MIN)
    assert notes.cleared() == []
    home.set(PHONE, "not_home")
    await home.advance(freezer, 45 * MIN)
    assert len(notes.told()) == 1


async def test_of_rooms_that_share_their_air_only_the_notified_one_is_named(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    sensor = "sensor.dining_room_temperature", "sensor.dining_room_humidity"
    watched = [
        {
            "id": "dining_room",
            "name": "Dining Room",
            "temperature_sensor": sensor[0],
            "humidity_sensor": sensor[1],
        }
    ]
    cfg = guess_heating(guess_shared=[["room_b", "dining_room"]])
    await started(home, {**cfg, "watched_rooms": watched})
    for minute in range(30):
        for temperature, humidity in ((TEMPERATURE, HUMIDITY), sensor):
            home.set(temperature, "20.0", unit_of_measurement="°C")
            home.set(humidity, "60" if minute < 20 else "35", unit_of_measurement="%")
        await home.advance(freezer, MIN)
    assert {found["id"] for found in home.runtime().open_windows()[0]} == {"room_b", "dining_room"}
    await home.advance(freezer, 6 * MIN)
    notes.calls.clear()
    await leave(home, freezer)
    assert notes.told() in (["Maybe open: Room B."], ["Maybe open: Dining Room."])


async def test_a_detection_is_not_named_in_mild_weather(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    cfg = heating(
        made=rooms(b={"window_detection": [DETECTION]}), window_reminder={"detection": True}
    )
    await started(home, cfg, outdoor="16.0")
    home.set(DETECTION, "on")
    await home.advance(freezer, MIN)
    assert home.runtime().open_windows()[0]
    await leave(home, freezer)
    assert notes.told() == []


async def test_a_contact_that_says_nothing_keeps_the_note(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    home.set(CONTACT, "on")
    await leave(home, freezer)
    home.set(CONTACT, "unavailable")
    await home.advance(freezer, 5 * MIN)
    assert notes.cleared() == []
    home.set(CONTACT, "off")
    await home.advance(freezer, MIN)
    assert len(notes.cleared()) == 1


async def test_a_note_taken_back_before_it_went_is_not_sent_and_delays_no_reminder(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await started(home, heating(window_reminder={}))
    home.set(CONTACT, "on")
    await home.advance(freezer, 10 * MIN)
    store = home.runtime()._store
    save, written = store.async_save, asyncio.Event()

    async def held(data: dict[str, Any]) -> None:
        await written.wait()
        await save(data)

    monkeypatch.setattr(store, "async_save", held)
    for option in ("away", "auto"):
        await hass.services.async_call(
            "select", "select_option", {"entity_id": MODE, "option": option}, blocking=True
        )
        for _ in range(5):
            await asyncio.sleep(0)
    written.set()
    await hass.async_block_till_done()
    assert notes.told() == []
    await home.advance(freezer, 11 * MIN)
    assert len(notes.reminders()) == 1, "due 20 minutes after the window opened"


async def test_a_return_during_a_stop_removes_the_note(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    home.set(CONTACT, "on")
    await leave(home, freezer)
    await restart(hass, freezer, 5 * MIN, lambda: home.set(PHONE, "home"))
    await home.settle()
    assert len(notes.cleared()) == 1


async def test_the_last_result_is_not_recorded(
    hass: HomeAssistant, home: FakeHome, notes: Notes
) -> None:
    await started(home)
    state = hass.states.get(SWITCH)
    assert state is not None
    assert state.state_info is not None
    assert "last" in state.state_info["unrecorded_attributes"]


def _warnings(caplog: pytest.LogCaptureFixture) -> str:
    return "\n".join(
        record.getMessage() for record in caplog.records if record.levelno >= logging.WARNING
    )


async def test_no_warning_about_a_message_that_fails_names_the_note(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def fail(*_: Any) -> None:
        raise ValueError("cannot")

    notes.fail = APP_A
    await started(home, heating({"recipients": [APP_A]}))
    monkeypatch.setattr(home.runtime()._store, "async_save", fail)
    home.set(CONTACT, "on")
    await leave(home, freezer)
    hass.services.async_remove("script", "cave_notify_clear")
    await come_home(home)
    await hass.async_block_till_done()
    found = _warnings(caplog)
    assert "could not be shown" in found
    assert "before the queued message" in found
    for word in (ID, "leaving", "open-or-on", "holiday"):
        assert word not in found


def test_the_holidays_id_is_not_written_either() -> None:
    assert "holiday" not in _logged("holiday")
    assert _logged("airing") == "cave_heating_airing"


@pytest.mark.parametrize(
    ("broken", "text", "result"),
    [
        ("_read_machines", ["Window open: Room A. On: TV."], "sent"),
        ("_read_also", ["Window open: Room A. Still running: Dryer."], "sent"),
        ("_read_windows", ["Still running: Dryer. On: TV."], "sent"),
        (None, [], "failed"),
    ],
)
async def test_a_part_that_cannot_be_read_costs_only_itself(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    broken: str | None,
    text: list[str],
    result: str,
) -> None:
    def fail(*_: Any) -> None:
        raise ValueError("cannot read")

    machine(hass, "running")
    home.set(TV, "on")
    await started(home, heating({"also": ALSO}))
    home.set(CONTACT, "on")
    for name in (broken,) if broken else ("_read_machines", "_read_also", "_read_windows"):
        monkeypatch.setattr(LeavingFeature, name, fail)
    await leave(home, freezer)
    assert notes.told() == text
    assert last(hass) == result
    found = _warnings(caplog)
    assert "an optional message" in found
    for word in ("leaving", "open-or-on", "tried again"):
        assert word not in found.split("Traceback")[0]
