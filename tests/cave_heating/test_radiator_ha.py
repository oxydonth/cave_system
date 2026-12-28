"""The weak radiator check in Home Assistant (work package 88, concept section 5.16). The rules
are tested in ``test_radiator_check.py``. All names, readings and dates here are invented."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir

from custom_components.cave_heating.builtin_features import BOOK_KEY
from custom_components.cave_heating.const import DOMAIN, STORAGE_KEY
from custom_components.cave_heating.diagnostics import async_get_config_entry_diagnostics
from custom_components.cave_heating.insights import Insights
from custom_components.cave_heating.radiator_check import (
    BUILDING_KEY,
    NOHEAT_KEY,
    Line,
    Message,
    RadiatorCheck,
    Reading,
)
from custom_components.cave_heating.runtime import HeatingRuntime
from custom_components.cave_heating.texts import say
from tests.cave_heating.fakes import FakeHome, config, room

BERLIN = ZoneInfo("Europe/Berlin")
DEN, STUDY = "climate.den_trv", "climate.study_trv"
DEN_PLAN, STUDY_PLAN = "schedule.den", "schedule.study"
DEN_SENSOR = "sensor.den_temperature"
OUTDOOR = "sensor.outdoor_temperature"
RADIATOR = "sensor.cave_den_radiator"
BUTTON = "button.cave_den_radiator_reset"
NOW = datetime(2027, 1, 20, 8, 30, tzinfo=BERLIN)
ID = "cave_heating_radiator_den"


@pytest.fixture(autouse=True)
async def berlin(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(NOW)


@pytest.fixture
def calls(hass: HomeAssistant) -> list[dict[str, Any]]:
    made: list[dict[str, Any]] = []

    async def record(call: ServiceCall) -> None:
        made.append(dict(call.data))

    hass.services.async_register("script", "cave_notify", record)
    hass.services.async_register("script", "cave_notify_clear", record)
    return made


def heating(
    check: dict[str, Any] | None = None, *, den: dict[str, Any] | None = None, **fields: Any
) -> dict[str, Any]:
    fields.setdefault("insights", {"summary": False})
    fields.setdefault("preheat", {})
    fields.setdefault("outdoor_temperature", OUTDOOR)
    if check is not None:
        fields["radiator_check"] = check
    return config(
        room(
            "den",
            DEN,
            name="Den",
            schedule=DEN_PLAN,
            temperature_sensor=DEN_SENSOR,
            **(den or {}),
        ),
        room("study", STUDY, name="Study", schedule=STUDY_PLAN),
        timing={"debounce": 0},
        **fields,
    )


def line(days_ago: int, minutes: int, verdict: str = "") -> str:
    start = (NOW - timedelta(days=days_ago)).replace(hour=6, minute=30)
    return Line(
        int(start.timestamp()),
        "r",
        17.5,
        1.0,
        minutes,
        False,
        1.0,
        verdict=verdict,
        factor=None if not verdict else minutes / 30,
    ).pack()


def slow_book(hass_storage: dict[str, Any], identity: tuple[str, ...] = (DEN_SENSOR, DEN)) -> None:
    """Eight healthy mornings, one healthy and four slow ones judged: ``den`` is slow."""
    lines = [line(days, 30) for days in range(14, 6, -1)]
    lines += [line(6, 30, "n")] + [line(days, 70, "s") for days in range(5, 1, -1)]
    hass_storage[BOOK_KEY] = {
        "version": 1,
        "key": BOOK_KEY,
        "data": {
            "rooms": {},
            "days": {},
            "radiator": {
                "den": {"identity": list(identity), "number": 0, "since": None, "lines": lines}
            },
        },
    }


async def started(hass: HomeAssistant, home: FakeHome, cfg: dict[str, Any]) -> None:
    for trv in (DEN, STUDY):
        if hass.states.get(trv) is None:
            await home.thermostat(trv, target=17.0, current=17.5)
    home.set(DEN_SENSOR, "17.5", unit_of_measurement="°C")
    home.set(OUTDOOR, "1.0", unit_of_measurement="°C")
    for plan in (DEN_PLAN, STUDY_PLAN):
        home.set(plan, "off", next_event=(NOW + timedelta(days=1)).isoformat())
    await home.start(cfg)
    await home.settle()


def told(calls: list[dict[str, Any]], key: str = ID) -> list[dict[str, Any]]:
    return [data for data in calls if data.get("notification_id") == key]


async def test_a_home_without_the_block_has_nothing_of_it(
    hass: HomeAssistant,
    home: FakeHome,
    calls: list[dict[str, Any]],
    hass_storage: dict[str, Any],
) -> None:
    await started(hass, home, heating())
    assert hass.states.get(RADIATOR) is None
    assert hass.states.get(BUTTON) is None
    assert told(calls) == []
    assert "radiator_check" not in hass_storage.get(STORAGE_KEY, {}).get("data", {})


async def test_the_entities_show_a_slow_room_and_it_is_told_with_its_page(
    hass: HomeAssistant,
    home: FakeHome,
    calls: list[dict[str, Any]],
    hass_storage: dict[str, Any],
) -> None:
    slow_book(hass_storage)
    await started(hass, home, heating({}))
    state = home.state(RADIATOR)
    assert state.state == "slow"
    assert state.attributes["factor"] == 2.3
    assert state.attributes["judged"] == 5
    assert state.attributes["since"] == "2027-01-18"
    assert state.attributes["hint"] is None
    assert home.state("sensor.cave_study_radiator").state == "learning"
    assert home.state(BUTTON).state != "unavailable"
    (note,) = told(calls)
    assert note["message"].startswith("Den has taken about 2.3 times as long as usual")
    assert note["title"] == "Radiator"
    assert note["actions"] == [
        {"action": "URI", "title": "Open the room", "uri": "/cave-heating/room-den"}
    ]
    assert note["tag"] == ID
    assert note["later"] is True, "found over weeks: it can wait"


async def test_its_messages_go_out_without_a_write_of_the_state_file(
    hass: HomeAssistant,
    home: FakeHome,
    calls: list[dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No day of the check is in the state file, so there is nothing to write first."""
    await started(hass, home, heating({}))
    runtime = home.runtime()
    written: list[int] = []
    save = runtime._store.async_save

    async def saved(data: dict[str, Any]) -> None:
        await save(data)
        written.append(len(calls))

    monkeypatch.setattr(runtime._store, "async_save", saved)
    message = Message(NOHEAT_KEY, say("radiator_title"), say("radiator_building"))
    runtime._radiator._tell(message, ())
    await home.settle()
    assert len(calls) == 1
    assert written == []
    runtime.send(message)
    await home.settle()
    assert (len(calls), written) == (2, [1]), "a message of another feature is stored first"


async def test_no_heat_and_its_end_come_at_once_the_building_can_wait(
    hass: HomeAssistant, home: FakeHome, calls: list[dict[str, Any]]
) -> None:
    await started(hass, home, heating({}))
    runtime = home.runtime()
    for key in (NOHEAT_KEY, BUILDING_KEY):
        runtime._radiator._tell(Message(key, say("radiator_title"), say("radiator_building")), ())
    await home.settle()
    later = {call["notification_id"]: call.get("later") for call in calls}
    assert later == {f"cave_heating_{NOHEAT_KEY}": None, f"cave_heating_{BUILDING_KEY}": True}


async def test_it_is_said_in_german(
    hass: HomeAssistant,
    home: FakeHome,
    calls: list[dict[str, Any]],
    hass_storage: dict[str, Any],
) -> None:
    home.set("input_select.cave_message_language", "Deutsch")
    slow_book(hass_storage)
    await started(hass, home, heating({}))
    (note,) = told(calls)
    assert note["title"] == "Heizkörper"
    assert note["message"].startswith("Den braucht etwa 2,3-mal so lange wie sonst")
    assert note["actions"][0]["title"] == "Raum öffnen"


async def test_each_recipient_gets_the_message(
    hass: HomeAssistant,
    home: FakeHome,
    calls: list[dict[str, Any]],
    hass_storage: dict[str, Any],
) -> None:
    slow_book(hass_storage)
    await started(
        hass, home, heating({"recipients": ["notify.mobile_app_a", "notify.mobile_app_b"]})
    )
    assert [n["notify_service"] for n in told(calls)] == [
        "notify.mobile_app_a",
        "notify.mobile_app_b",
    ]


async def test_the_button_begins_anew_and_takes_the_message_away(
    hass: HomeAssistant,
    home: FakeHome,
    calls: list[dict[str, Any]],
    hass_storage: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> None:
    slow_book(hass_storage)
    await started(hass, home, heating({}))
    calls.clear()
    await hass.services.async_call("button", "press", {"entity_id": BUTTON}, blocking=True)
    await home.settle()
    assert home.state(RADIATOR).state == "learning"
    assert told(calls) == [{"notification_id": ID, "tag": ID}]  # the removal
    await home.advance(freezer, timedelta(seconds=10))
    assert hass_storage[BOOK_KEY]["data"]["radiator"]["den"]["number"] == 1


async def test_a_reload_without_the_block_removes_the_entities_and_keeps_the_lines(
    hass: HomeAssistant,
    home: FakeHome,
    calls: list[dict[str, Any]],
    hass_storage: dict[str, Any],
) -> None:
    slow_book(hass_storage)
    await started(hass, home, heating({}))
    calls.clear()
    await home.reload(heating())
    assert hass.states.get(RADIATOR) is None
    registry = er.async_get(hass)
    assert registry.async_get(RADIATOR) is None
    assert registry.async_get(BUTTON) is None
    assert told(calls) == [{"notification_id": ID, "tag": ID}]
    assert hass_storage[BOOK_KEY]["data"]["radiator"]["den"]["lines"]
    await home.reload(heating({}))
    assert home.state(RADIATOR).state == "slow"
    assert home.state(BUTTON).state != "unavailable"


async def test_a_restart_does_not_tell_it_again(
    hass: HomeAssistant,
    home: FakeHome,
    calls: list[dict[str, Any]],
    hass_storage: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> None:
    slow_book(hass_storage)
    await started(hass, home, heating({}))
    assert len(told(calls)) == 1
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    freezer.tick(timedelta(minutes=5))
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert home.state(RADIATOR).state == "slow"
    assert len(told(calls)) == 1


async def test_lines_that_cannot_be_read_are_set_aside_and_the_heating_goes_on(
    hass: HomeAssistant,
    home: FakeHome,
    calls: list[dict[str, Any]],
    hass_storage: dict[str, Any],
) -> None:
    slow_book(hass_storage)
    hass_storage[BOOK_KEY]["data"]["radiator"]["den"]["lines"] = ["nonsense"]
    await started(hass, home, heating({}))
    assert home.state(RADIATOR).state == "learning"
    assert ir.async_get(hass).async_get_issue(DOMAIN, "stored_state_unreadable") is not None
    assert home.state("climate.cave_den").attributes["temperature"] == 17.5
    assert told(calls) == []


async def test_a_failing_check_does_not_stop_the_heating(
    hass: HomeAssistant,
    home: FakeHome,
    hass_storage: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    freezer: FrozenDateTimeFactory,
) -> None:
    def fail(*_args: Any) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr(RadiatorCheck, "step", fail)
    monkeypatch.setattr(RadiatorCheck, "view", fail)
    slow_book(hass_storage)
    await started(hass, home, heating({}))
    home.set(DEN_PLAN, "on", next_event=(NOW + timedelta(hours=2)).isoformat())
    await home.advance(freezer, timedelta(minutes=2))
    assert home.state("climate.cave_den").attributes["temperature"] == 21.0
    assert home.state(RADIATOR).state == "unknown"
    assert "the radiator check: its evaluation after the rooms" in home.runtime()._failing.kinds
    assert home.runtime().radiator_quiet("den") is False


async def test_a_slow_room_holds_nothing_back_while_the_check_fails(
    hass: HomeAssistant,
    home: FakeHome,
    hass_storage: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail(*_args: Any) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr(RadiatorCheck, "step", fail)
    slow_book(hass_storage)
    await started(hass, home, heating({}))
    assert home.runtime().radiator_quiet("den") is False


async def test_it_sends_nothing_to_a_thermostat(
    hass: HomeAssistant,
    home: FakeHome,
    calls: list[dict[str, Any]],
    hass_storage: dict[str, Any],
) -> None:
    slow_book(hass_storage)
    thermostat = await home.thermostat(DEN, target=17.0, current=17.5)
    await started(hass, home, heating())
    without = list(thermostat.sent)
    await home.reload(heating({}))
    assert thermostat.sent == without
    assert told(calls)


async def test_diagnostics_leave_the_lines_and_the_notes_out(
    hass: HomeAssistant,
    home: FakeHome,
    hass_storage: dict[str, Any],
) -> None:
    slow_book(hass_storage)
    await started(hass, home, heating({}))
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    text = str(await async_get_config_entry_diagnostics(hass, entry))
    for stored in hass_storage[BOOK_KEY]["data"]["radiator"]["den"]["lines"]:
        assert stored not in text
    assert "lines" not in text
    assert "notes" not in text


async def test_a_warm_up_of_the_pre_heat_becomes_a_line_of_the_book(
    hass: HomeAssistant,
    home: FakeHome,
    hass_storage: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> None:
    freezer.move_to(datetime(2027, 1, 20, 6, 0, tzinfo=BERLIN))
    await started(hass, home, heating({}))
    await home.advance(freezer, timedelta(minutes=5))
    home.set(DEN_PLAN, "on", next_event=(NOW + timedelta(hours=8)).isoformat())
    await home.settle()
    began = home.now()
    for tenth in range(1, 36):
        await home.advance(freezer, timedelta(minutes=4))
        home.set(DEN_SENSOR, f"{17.5 + tenth / 10:.1f}", unit_of_measurement="°C")
        home.set(OUTDOOR, "1.0", unit_of_measurement="°C")
        await home.settle()
    await home.advance(freezer, timedelta(hours=2))
    (stored,) = hass_storage[BOOK_KEY]["data"]["radiator"]["den"]["lines"]
    kept = Line.unpack(stored)
    assert kept.start == int(began.timestamp())
    assert kept.basis == "r"
    assert kept.minutes == 40
    assert kept.outdoor == 1.0
    assert kept.verdict == ""  # nothing to compare with yet
    assert home.state(RADIATOR).state == "learning"


# --- the wiring ----------------------------------------------------------------------------------


def watched_step(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Reading]]:
    """What the check is given at every evaluation."""
    given: list[dict[str, Reading]] = []
    original = RadiatorCheck.step

    def step(
        self: RadiatorCheck, now: datetime, preheat: Any, readings: dict[str, Reading]
    ) -> list[Any]:
        given.append(dict(readings))
        return original(self, now, preheat, readings)

    monkeypatch.setattr(RadiatorCheck, "step", step)
    return given


async def test_the_pre_heat_asks_whether_a_room_is_slow(
    hass: HomeAssistant, home: FakeHome, hass_storage: dict[str, Any]
) -> None:
    slow_book(hass_storage)
    await started(hass, home, heating({}))
    quiet = home.runtime().preheat.quiet
    assert quiet("den") is True
    assert quiet("study") is False


async def test_the_check_is_given_what_each_room_shows(
    hass: HomeAssistant,
    home: FakeHome,
    monkeypatch: pytest.MonkeyPatch,
    freezer: FrozenDateTimeFactory,
) -> None:
    given = watched_step(monkeypatch)
    await home.thermostat(DEN, target=17.0, current=18.5)
    await started(hass, home, heating({}))
    home.set(DEN_SENSOR, "17.3", unit_of_measurement="°C")
    await home.advance(freezer, timedelta(minutes=2))
    den = given[-1]["den"]
    assert (den.temperature, den.thermostat, den.window_open) == (17.3, 18.5, False)
    assert den.heard is not None
    assert den.heard >= NOW
    assert given[-1]["study"].heard is None


@pytest.mark.parametrize("guessed", [True, False])
async def test_a_guessed_window_is_noted_as_open(
    hass: HomeAssistant,
    home: FakeHome,
    monkeypatch: pytest.MonkeyPatch,
    freezer: FrozenDateTimeFactory,
    guessed: bool,
) -> None:
    class Guess:
        def opened(self, _room_id: str) -> bool:
            return guessed

        def judges(self, _room_id: str) -> bool:
            return True

        def entities(self) -> set[str]:
            return set()

    given = watched_step(monkeypatch)
    home.set("sensor.den_humidity", "55", unit_of_measurement="%")
    humid = {"humidity_sensor": "sensor.den_humidity"}
    await started(hass, home, heating({}, den=humid, window_reminder={"guess": True}))
    monkeypatch.setattr(HeatingRuntime, "window_guess", property(lambda _self: Guess()))
    home.set(DEN_SENSOR, "17.6", unit_of_measurement="°C")
    await home.advance(freezer, timedelta(minutes=2))
    assert given[-1]["den"].window_open is guessed


async def test_the_controller_wakes_for_what_the_check_has_to_tell(
    hass: HomeAssistant, home: FakeHome, hass_storage: dict[str, Any]
) -> None:
    slow_book(hass_storage)
    await started(hass, home, heating({}))
    runtime = home.runtime()
    moments = [moment for moment in runtime._radiator.next_moments(home.now()) if moment]
    assert moments


async def test_nothing_is_noted_while_the_clock_is_behind(
    hass: HomeAssistant,
    home: FakeHome,
    monkeypatch: pytest.MonkeyPatch,
    freezer: FrozenDateTimeFactory,
) -> None:
    given = watched_step(monkeypatch)
    paused: list[bool] = []
    monkeypatch.setattr(RadiatorCheck, "pause", lambda _self: paused.append(True))
    await started(hass, home, heating({}))
    monkeypatch.setattr(Insights, "behind", lambda _self, _now: True)
    before = len(given)
    home.set(DEN_SENSOR, "17.8", unit_of_measurement="°C")
    await home.advance(freezer, timedelta(minutes=2))
    assert paused
    assert len(given) == before


async def test_lines_changed_by_a_step_that_then_failed_are_still_written(
    hass: HomeAssistant,
    home: FakeHome,
    monkeypatch: pytest.MonkeyPatch,
    hass_storage: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> None:
    def change_and_fail(self: RadiatorCheck, *_args: Any) -> None:
        self.rooms["den"].number = 7
        self.changed = True
        raise RuntimeError("boom")

    slow_book(hass_storage)
    await started(hass, home, heating({}))
    monkeypatch.setattr(RadiatorCheck, "step", change_and_fail)
    home.set(DEN_SENSOR, "17.9", unit_of_measurement="°C")
    await home.advance(freezer, timedelta(minutes=2))
    assert hass_storage[BOOK_KEY]["data"]["radiator"]["den"]["number"] == 7


async def test_a_room_taken_out_of_the_file_leaves_the_store(
    hass: HomeAssistant,
    home: FakeHome,
    calls: list[dict[str, Any]],
    hass_storage: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> None:
    slow_book(hass_storage)
    stored = hass_storage[BOOK_KEY]["data"]["radiator"]
    stored["cellar"] = dict(stored["den"])
    await started(hass, home, heating({}))
    await home.advance(freezer, timedelta(minutes=2))
    assert "cellar" not in hass_storage[BOOK_KEY]["data"]["radiator"]
    assert "den" in hass_storage[BOOK_KEY]["data"]["radiator"]


APPS = ["notify.mobile_app_a", "notify.mobile_app_b"]


def removals(recipients: list[str]) -> list[dict[str, Any]]:
    """The clear of the room's message for each phone."""
    clear = {"notification_id": ID, "tag": ID}
    if not recipients:
        return [clear]
    return [{**clear, "notify_service": service} for service in recipients]


@pytest.mark.parametrize("restarted", [False, True])
@pytest.mark.parametrize("recipients", [[], APPS], ids=["helper", "recipients"])
@pytest.mark.parametrize("removed_by", ["the button", "the block", "the room"])
async def test_the_message_is_removed_from_every_phone_that_got_it(
    hass: HomeAssistant,
    home: FakeHome,
    calls: list[dict[str, Any]],
    hass_storage: dict[str, Any],
    freezer: FrozenDateTimeFactory,
    removed_by: str,
    recipients: list[str],
    restarted: bool,
) -> None:
    """Also after an unload and reload, which forget what was sent in memory."""
    slow_book(hass_storage)
    block = {"recipients": recipients} if recipients else {}
    await started(hass, home, heating(block))
    assert len(told(calls)) == max(1, len(recipients))
    if restarted:
        entry = hass.config_entries.async_entries(DOMAIN)[0]
        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()
        freezer.tick(timedelta(minutes=5))
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    calls.clear()
    if removed_by == "the button":
        await hass.services.async_call("button", "press", {"entity_id": BUTTON}, blocking=True)
    elif removed_by == "the block":
        await home.reload(heating())
    else:
        without = heating(block)
        without["rooms"] = without["rooms"][1:]
        await home.reload(without)
    await home.settle()
    assert told(calls) == removals(recipients)


async def test_a_room_removed_while_stopped_loses_its_message_at_the_next_start(
    hass: HomeAssistant,
    home: FakeHome,
    calls: list[dict[str, Any]],
    hass_storage: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> None:
    slow_book(hass_storage)
    await started(hass, home, heating({"recipients": APPS}))
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    without = heating({"recipients": APPS})
    without["rooms"] = without["rooms"][1:]
    await hass.async_add_executor_job(home.write_applied, without)
    calls.clear()
    freezer.tick(timedelta(minutes=5))
    assert await hass.config_entries.async_setup(entry.entry_id)
    await home.settle()
    assert told(calls) == removals(APPS)


@pytest.mark.parametrize("room_id", ["building", "no_heat"])
async def test_a_room_named_like_a_message_of_the_home_has_an_id_of_its_own(
    hass: HomeAssistant,
    home: FakeHome,
    calls: list[dict[str, Any]],
    hass_storage: dict[str, Any],
    room_id: str,
) -> None:
    """Such a room id is valid; its message must not replace or remove the home's."""
    slow_book(hass_storage)
    stored = hass_storage[BOOK_KEY]["data"]["radiator"]
    stored[room_id] = stored.pop("den")
    cfg = heating({})
    cfg["rooms"][0]["id"] = room_id
    await started(hass, home, cfg)
    sent = [data["notification_id"] for data in calls]
    assert sent == [f"cave_heating_radiator__{room_id}"]
