"""Public holidays and days off in Home Assistant (work package 111, concept section 5.20), with
the real ``schedule`` integration, a fake thermostat and Home Assistant's calendar integration with
a calendar whose events a test sets. Every date is synthetic, in 2030, in Europe/Berlin; the
9th of January is a Wednesday.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.calendar import CalendarEvent
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant.typing import WebSocketGenerator

from custom_components.cave_heating.const import DOMAIN, STORAGE_KEY, STORAGE_VERSION
from custom_components.cave_heating.diagnostics import async_get_config_entry_diagnostics
from custom_components.cave_heating.preheat import Basis, RoomSetup
from custom_components.cave_heating.week import WEEKDAYS
from tests.cave_heating.fakes import FakeHome, config, room
from tests.cave_heating.preheat_helpers import Learnt, learnt_state
from tests.cave_heating.test_holiday_ha import CALENDAR, add_calendar, tick

ZONE = ZoneInfo("Europe/Berlin")
MIN, HOUR, DAY = timedelta(minutes=1), timedelta(hours=1), timedelta(days=1)
TRV, ROOM = "climate.living_room_trv", "climate.cave_living_room"
AIR = "sensor.living_room_temperature"
HELPER = "schedule.living_room"
TODAY, TOMORROW = "switch.cave_day_off_today", "switch.cave_day_off_tomorrow"
WEDNESDAY = date(2030, 1, 9)
WORK = [("06:00:00", "08:00:00"), ("17:00:00", "22:00:00")]
COMFORT, ECO = 21.0, 17.5


def at(day: int, clock: str) -> datetime:
    """A time of a day of January 2030."""
    hour, minute = clock.split(":")
    return datetime(2030, 1, day, int(hour), int(minute), tzinfo=ZONE)


def periods(*pairs: tuple[str, str]) -> list[dict[str, str]]:
    return [{"from": start, "to": end} for start, end in pairs]


def week(**days: list[tuple[str, str]]) -> dict[str, list[dict[str, str]]]:
    """06:00 to 08:00 and 17:00 to 22:00 on weekdays, 09:00 to 21:00 on Sundays."""
    made = {day: periods(*WORK) for day in WEEKDAYS}
    made |= {
        "saturday": periods(("08:00:00", "23:00:00")),
        "sunday": periods(("09:00:00", "21:00:00")),
    }
    return made | {day: periods(*pairs) for day, pairs in days.items()}


def public(day: date = WEDNESDAY, end: date | None = None) -> CalendarEvent:
    return CalendarEvent(start=day, end=end or day + DAY, summary="A public holiday")


@pytest.fixture
def expected_lingering_timers() -> bool:
    """A schedule helper and a calendar keep a timer for their next change."""
    return True


@pytest.fixture(autouse=True)
async def berlin(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Tuesday, noon, in Europe/Berlin."""
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(at(8, "12:00"))


class Flat:
    """One room with a real schedule helper."""

    def __init__(self, hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory) -> None:
        self.hass, self.home, self.freezer = hass, home, freezer

    async def helper(self, **days: list[tuple[str, str]]) -> None:
        assert await async_setup_component(
            self.hass, "schedule", {"schedule": {"living_room": {"name": "Room", **week(**days)}}}
        )
        await self.hass.async_block_till_done()

    def file(self, block: dict[str, Any] | None, **fields: Any) -> dict[str, Any]:
        extra = {} if block is None else {"days_off": block}
        more = fields.pop("room", {})
        return config(
            room("living_room", TRV, schedule=HELPER, temperature_sensor=AIR, **more),
            timing={"debounce": 0},
            **extra,
            **fields,
        )

    async def start(self, block: dict[str, Any] | None, **fields: Any) -> None:
        self.read()
        if self.hass.states.get(TRV) is None:
            await self.home.thermostat(TRV, target=ECO, current=19.0)
        await self.home.start(self.file(block, **fields))

    def read(self) -> None:
        """The room sensor reports, always 19 °C."""
        self.home.set(AIR, "19.0", unit_of_measurement="°C", device_class="temperature")

    async def to(self, day: int, clock: str) -> None:
        while dt_util.utcnow() < at(day, clock):
            self.read()  # a sensor that says nothing for hours counts as gone
            await self.home.advance(self.freezer, min(HOUR, at(day, clock) - dt_util.utcnow()))

    async def press(self, switch: str, on: bool = True) -> None:
        await self.hass.services.async_call(
            "switch", f"turn_{'on' if on else 'off'}", {"entity_id": switch}, blocking=True
        )
        await self.home.settle()

    @property
    def target(self) -> float:
        """What the thermostat holds."""
        target: float = self.home.state(TRV).attributes["temperature"]
        return target

    @property
    def why(self) -> str:
        reason: str = self.home.state(ROOM).attributes["reason"]
        return reason

    def switches(self) -> tuple[str, str]:
        return self.home.state(TODAY).state, self.home.state(TOMORROW).state

    async def changes(self, until: tuple[int, str]) -> list[tuple[str, float]]:
        """The thermostat's targets from now on, each with the time it came."""
        found: list[tuple[str, float]] = []
        held = self.target
        while dt_util.utcnow() < at(*until):
            self.read()
            await self.home.advance(self.freezer, 5 * MIN)
            if self.target != held:
                held = self.target
                found.append((f"{dt_util.now():%a %H:%M}", held))
        return found

    def issues(self) -> set[str]:
        return {
            issue.translation_key or ""
            for issue in ir.async_get(self.hass).issues.values()
            if issue.domain == DOMAIN and issue.active
        }


@pytest.fixture
def flat(hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory) -> Flat:
    return Flat(hass, home, freezer)


WORKDAY = [("06:00", COMFORT), ("08:00", ECO), ("17:00", COMFORT), ("22:00", ECO)]


def workday(name: str) -> list[tuple[str, float]]:
    return [(f"{name} {clock}", target) for clock, target in WORKDAY]


# --- the days -------------------------------------------------------------------------------------


async def test_a_public_holiday_on_a_wednesday(hass: HomeAssistant, flat: Flat) -> None:
    """The room follows its Sunday on it, and its own weekday on the days around it."""
    await flat.helper()
    await add_calendar(hass, public())
    await flat.start({"public_holidays": CALENDAR})
    assert flat.home.state(TOMORROW).attributes["public_holiday"] is True
    assert flat.home.state(TOMORROW).attributes["follows_sunday"] is True
    assert flat.home.state(TODAY).attributes["public_holiday"] is False
    assert flat.switches() == ("off", "off"), "the switches are the days chosen by hand"

    assert await flat.changes((11, "00:00")) == [
        ("Tue 17:00", COMFORT),
        ("Tue 22:00", ECO),
        ("Wed 09:00", COMFORT),
        ("Wed 21:00", ECO),
        *workday("Thu"),
    ]


async def test_day_off_tomorrow_holds_for_one_day(flat: Flat) -> None:
    """No calendar. Each switch moves at midnight, and nothing has to switch it off."""
    await flat.helper()
    await flat.start({})
    assert flat.switches() == ("off", "off")
    assert flat.home.state(TODAY).attributes["public_holiday"] is None
    await flat.press(TOMORROW)
    assert flat.switches() == ("off", "on")
    assert await flat.changes((9, "00:00")) == [("Tue 17:00", COMFORT), ("Tue 22:00", ECO)]
    assert flat.switches() == ("on", "off")
    assert await flat.changes((10, "00:00")) == [("Wed 09:00", COMFORT), ("Wed 21:00", ECO)]
    assert flat.switches() == ("off", "off")
    assert await flat.changes((11, "00:00")) == workday("Thu")


async def test_day_off_today_pressed_in_the_morning_and_taken_back(flat: Flat) -> None:
    await flat.helper()
    await flat.start({})
    await flat.to(9, "06:30")
    assert flat.target == COMFORT
    await flat.press(TODAY)
    assert (flat.target, flat.why) == (ECO, "eco"), "at once"
    await flat.to(9, "07:00")
    await flat.press(TODAY, on=False)
    assert (flat.target, flat.why) == (COMFORT, "comfort")
    assert await flat.changes((10, "00:00")) == [
        ("Wed 08:00", ECO),
        ("Wed 17:00", COMFORT),
        ("Wed 22:00", ECO),
    ]


async def test_an_evening_over_midnight_runs_into_the_day_off(
    hass: HomeAssistant, flat: Flat
) -> None:
    await flat.helper(
        tuesday=[("17:00:00", "24:00:00")], wednesday=[("00:00:00", "01:30:00"), WORK[0]]
    )
    await add_calendar(hass, public())
    await flat.start({"public_holidays": CALENDAR})
    assert await flat.changes((10, "00:00")) == [
        ("Tue 17:00", COMFORT),
        ("Wed 01:30", ECO),
        ("Wed 09:00", COMFORT),
        ("Wed 21:00", ECO),
    ]


async def test_a_room_whose_schedule_is_no_helper_stays_as_it_is(flat: Flat) -> None:
    flat.home.set("input_boolean.warm", "on")
    await flat.start({}, room={})
    await flat.home.reload(
        config(room("living_room", TRV, schedule="input_boolean.warm"), days_off={})
    )
    await flat.press(TODAY)
    assert flat.why == "comfort"
    flat.home.set("input_boolean.warm", "off")
    await flat.home.settle()
    assert flat.why == "eco"


# --- the override and the pre-heat ----------------------------------------------------------------


async def test_an_override_ends_with_the_sundays_change_and_not_the_weekdays(
    hass: HomeAssistant, flat: Flat
) -> None:
    await flat.helper()
    await add_calendar(hass, public())
    await flat.start({"public_holidays": CALENDAR}, room={"override_max": "23:00:00"})
    await flat.to(8, "23:00")
    await hass.services.async_call(
        "climate", "set_temperature", {"entity_id": ROOM, "temperature": 19.0}, blocking=True
    )
    await flat.home.settle()
    assert await flat.changes((9, "12:00")) == [("Wed 09:00", COMFORT)]


async def test_a_switch_that_changes_the_room_ends_its_override_and_one_that_does_not_keeps_it(
    hass: HomeAssistant, flat: Flat
) -> None:
    await flat.helper()
    await flat.start({})
    await flat.to(9, "06:30")
    await hass.services.async_call(
        "climate", "set_temperature", {"entity_id": ROOM, "temperature": 19.0}, blocking=True
    )
    await flat.press(TOMORROW)
    assert flat.target == 19.0, "today is as it was"
    await flat.press(TODAY)
    assert flat.target == ECO


def learnt(hass_storage: dict[str, Any], now: datetime) -> None:
    """A room that has learnt to need about 2.5 hours for the 3.3 K from 17.5 °C."""
    setup = RoomSetup("Living Room", Basis.ROOM_SENSOR, True, (AIR, TRV))
    hass_storage[STORAGE_KEY] = {
        "version": STORAGE_VERSION,
        "minor_version": 1,
        "key": STORAGE_KEY,
        "data": {"preheat": learnt_state({"living_room": Learnt(setup, [40.0] * 8)}, now, ZONE)},
    }


async def test_the_pre_heat_starts_for_the_sundays_start(
    hass: HomeAssistant, flat: Flat, hass_storage: dict[str, Any]
) -> None:
    learnt(hass_storage, dt_util.utcnow())
    await flat.helper()
    await add_calendar(hass, public())
    await flat.start({"public_holidays": CALENDAR}, preheat={})
    await flat.to(8, "23:00")
    sensor = "sensor.cave_living_room_preheat"
    assert (
        flat.home.state(sensor).attributes["next_comfort"]
        == at(9, "09:00").astimezone(dt_util.UTC).isoformat()
    )
    await flat.to(9, "06:05")
    assert flat.why == "eco", "nothing at the weekday's start"
    living = flat.home.runtime().preheat.rooms["living_room"]
    assert living.comfort_since is None
    await flat.to(9, "08:30")
    assert (flat.why, flat.target) == ("preheat", COMFORT)
    run = living.run
    assert run.comfort_start == at(9, "09:00")
    await flat.to(9, "09:10")
    assert living.comfort_since == at(9, "09:00")
    # The evening after, the pre-heat looks ahead to the weekday again.
    await flat.to(9, "22:00")
    assert living.next_comfort == at(10, "06:00")
    await flat.to(10, "05:45")
    assert flat.why == "preheat"


async def test_a_pre_heat_for_the_weekday_ends_when_the_day_is_switched_off(
    flat: Flat, hass_storage: dict[str, Any]
) -> None:
    learnt(hass_storage, dt_util.utcnow())
    await flat.helper(sunday=[("11:00:00", "21:00:00")])
    await flat.start({}, preheat={})
    await flat.to(9, "05:30")
    assert flat.why == "preheat"
    await flat.press(TODAY)
    assert (flat.why, flat.target) == ("eco", ECO)
    await flat.to(9, "06:30")
    assert flat.why == "eco"
    await flat.to(9, "10:45")
    assert flat.why == "preheat"


# --- a restart, and what does not answer ----------------------------------------------------------


async def stop(hass: HomeAssistant) -> None:
    (entry,) = hass.config_entries.async_entries(DOMAIN)
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


async def restart(hass: HomeAssistant) -> None:
    (entry,) = hass.config_entries.async_entries(DOMAIN)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_a_restart_on_a_day_off_keeps_the_sunday_from_the_first_moment(
    hass: HomeAssistant, flat: Flat
) -> None:
    """The helper says on at 07:00; the calendar and the action do not answer after the restart.
    The room must not heat for work, and an override must not end."""
    await flat.helper()
    calendar = await add_calendar(hass, public())
    await flat.start({"public_holidays": CALENDAR}, room={"override_max": "23:00:00"})
    await flat.press(TOMORROW)
    await flat.to(9, "07:00")
    await hass.services.async_call(
        "climate", "set_temperature", {"entity_id": ROOM, "temperature": 19.0}, blocking=True
    )
    await flat.home.settle()
    await stop(hass)
    calendar.fail = True
    hass.services.async_remove("schedule", "get_schedule")
    await restart(hass)
    assert flat.switches() == ("on", "off")
    assert (flat.why, flat.target) == ("override", 19.0)
    assert await flat.changes((10, "00:00")) == [("Wed 09:00", COMFORT), ("Wed 21:00", ECO)]


async def test_a_day_off_that_passed_while_the_server_was_off_is_over(
    hass: HomeAssistant, flat: Flat, freezer: FrozenDateTimeFactory
) -> None:
    await flat.helper()
    await flat.start({})
    await flat.press(TOMORROW)
    await stop(hass)
    freezer.move_to(at(10, "06:30"))
    await flat.home.settle()
    hass.states.async_set(HELPER, "on", {"next_event": at(10, "08:00")})
    await restart(hass)
    assert flat.switches() == ("off", "off")
    assert flat.why == "comfort"
    assert flat.home.runtime().days_off.chosen == {date(2030, 1, 9)}, "only for its night"


async def test_a_clock_that_was_ahead_leaves_no_day_off_behind(
    flat: Flat, freezer: FrozenDateTimeFactory
) -> None:
    await flat.helper()
    await flat.start({})
    freezer.move_to(at(20, "12:00"))
    await flat.press(TOMORROW)
    freezer.move_to(at(8, "13:00"))
    await flat.press(TODAY, on=False)
    assert flat.home.runtime().days_off.chosen == set()


async def test_a_day_off_outlasts_a_start_with_the_clock_behind(
    hass: HomeAssistant, flat: Flat, freezer: FrozenDateTimeFactory
) -> None:
    """A server without a clock of its own starts in the past and gets the time a moment later."""
    await flat.helper()
    await flat.start({})
    await flat.press(TOMORROW)
    await stop(hass)
    hass.set_state(CoreState.starting)
    freezer.move_to(at(2, "12:00"))
    await restart(hass)
    flat.home.runtime().evaluate()
    await flat.home.settle()
    freezer.move_to(at(9, "07:00"))
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await flat.home.settle()
    assert flat.switches() == ("on", "off")


@pytest.mark.parametrize("state", ["unavailable", "unknown", None])
async def test_a_helper_that_is_gone_means_comfort_on_a_day_off_too(
    hass: HomeAssistant, flat: Flat, state: str | None
) -> None:
    await flat.helper()
    await flat.start({})
    await flat.press(TODAY)
    await flat.to(8, "22:30")
    assert flat.why == "eco"
    if state is None:
        hass.states.async_remove(HELPER)
    else:
        hass.states.async_set(HELPER, state)
    await flat.home.settle()
    assert (flat.why, flat.target) == ("comfort", COMFORT)


@pytest.mark.parametrize("answer", ["fails", "nonsense"])
async def test_a_week_that_cannot_be_read_is_the_ordinary_weekday(
    hass: HomeAssistant, flat: Flat, answer: str
) -> None:
    async def get_schedule(_call: ServiceCall) -> dict[str, Any]:
        if answer == "fails":
            raise HomeAssistantError("no answer")
        return {HELPER: {"monday": "always"}}

    await flat.helper()
    hass.services.async_remove("schedule", "get_schedule")
    hass.services.async_register(
        "schedule", "get_schedule", get_schedule, supports_response=SupportsResponse.ONLY
    )
    await flat.start({})
    await flat.press(TOMORROW)
    assert await flat.changes((10, "00:00")) == [
        ("Tue 17:00", COMFORT),
        ("Tue 22:00", ECO),
        *workday("Wed"),
    ]


async def test_a_calendar_that_fails_or_is_empty_or_missing_is_the_ordinary_weekday(
    hass: HomeAssistant, flat: Flat
) -> None:
    await flat.helper()
    await flat.start({"public_holidays": CALENDAR})
    assert "missing_public_holidays" in flat.issues()
    assert "missing_calendar" not in flat.issues(), "its text speaks of holiday trips"
    assert flat.home.state(TOMORROW).attributes["public_holiday"] is None
    calendar = await add_calendar(hass)
    await flat.home.advance(flat.freezer, 16 * MIN)
    assert "missing_public_holidays" not in flat.issues()
    assert flat.home.state(TOMORROW).attributes["public_holiday"] is False
    calendar.change(public())  # read at once, when it writes its state
    await flat.home.settle()
    assert flat.home.state(TOMORROW).attributes["public_holiday"] is True
    calendar.fail = True
    asked = len(calendar.asked)
    await flat.home.advance(flat.freezer, HOUR)
    assert len(calendar.asked) >= asked + 3, "it is asked again every 15 minutes"
    assert flat.home.state(TOMORROW).attributes["public_holiday"] is True, "what was read stands"
    calendar.fail = False
    calendar.events = []
    await flat.home.advance(flat.freezer, 16 * MIN)
    assert flat.home.state(TOMORROW).attributes["public_holiday"] is False
    await flat.to(8, "15:00")
    assert await flat.changes((10, "00:00")) == [
        ("Tue 17:00", COMFORT),
        ("Tue 22:00", ECO),
        *workday("Wed"),
    ]


async def test_a_calendar_that_never_answers_is_given_up_and_asked_again(
    hass: HomeAssistant, flat: Flat, freezer: FrozenDateTimeFactory
) -> None:
    """What was last read stands."""
    await flat.helper()
    calendar = await add_calendar(hass, public())
    await flat.start({"public_holidays": CALENDAR})
    calendar.hang = True
    calendar.change()  # read at once; the answer never comes
    await tick(hass, freezer, timedelta(0))
    await tick(hass, freezer, timedelta(seconds=9))
    assert flat.home.runtime()._days_off._asking, "still waiting after nine seconds"
    await tick(hass, freezer, timedelta(seconds=2))
    assert not flat.home.runtime()._days_off._asking, "given up after ten"
    assert flat.home.state(TOMORROW).attributes["public_holiday"] is True
    calendar.hang = False
    await flat.home.advance(freezer, 16 * MIN)
    assert flat.home.state(TOMORROW).attributes["public_holiday"] is False


async def test_the_calendar_of_the_working_days_is_not_read(
    hass: HomeAssistant, flat: Flat
) -> None:
    """The Workday integration's calendar has an event on every day that is worked."""
    asked: list[ServiceCall] = []

    async def get_events(call: ServiceCall) -> dict[str, Any]:
        asked.append(call)
        return {CALENDAR: {"events": [{"start": "2030-01-07", "end": "2030-01-12"}]}}

    hass.services.async_register(
        "calendar", "get_events", get_events, supports_response=SupportsResponse.ONLY
    )
    er.async_get(hass).async_get_or_create(
        "calendar", "workday", "one", suggested_object_id="holidays"
    )
    flat.home.set(CALENDAR, "on")
    await flat.helper()
    await flat.start({"public_holidays": CALENDAR})
    assert "calendar_of_workdays" in flat.issues()
    await flat.to(9, "07:00")
    assert asked == []
    assert (flat.why, flat.switches()) == ("comfort", ("off", "off"))


# --- the helper's week, the file, the state file --------------------------------------------------


async def test_an_edit_of_the_sunday_counts_at_once(
    hass: HomeAssistant,
    flat: Flat,
    hass_ws_client: WebSocketGenerator,
) -> None:
    """The edit changes neither the helper's state nor its next event."""
    assert await async_setup_component(hass, "schedule", {})
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "schedule/create", "name": "Living room", **week()})
    reply = await client.receive_json()
    assert reply["success"], reply
    await flat.start({})
    await flat.press(TODAY)
    assert flat.why == "comfort"
    await client.send_json_auto_id(
        {
            "type": "schedule/update",
            "schedule_id": reply["result"]["id"],
            "name": "Living room",
            **week(sunday=[("15:00:00", "21:00:00")]),
        }
    )
    assert (await client.receive_json())["success"]
    await flat.home.settle()
    assert flat.why == "eco"
    assert await flat.changes((8, "16:00")) == [("Tue 15:00", COMFORT)]


async def test_taking_the_block_out_ends_everything(hass: HomeAssistant, flat: Flat) -> None:
    await flat.helper()
    calendar = await add_calendar(hass, public())
    await flat.start({"public_holidays": CALENDAR})
    await flat.press(TODAY)
    await flat.home.reload(flat.file(None))
    assert hass.states.get(TODAY) is None
    assert hass.states.get(TOMORROW) is None
    assert er.async_get(hass).async_get(TODAY) is None
    asked = len(calendar.asked)
    await flat.to(9, "06:30")
    assert flat.why == "comfort"
    assert len(calendar.asked) == asked
    assert "days_off" not in flat.home.runtime()._serialize()
    # And back in: the day chosen before is forgotten, as with every feature's part.
    await flat.home.reload(flat.file({}))
    assert flat.switches() == ("off", "off")


async def test_the_diagnostics_and_the_log_name_no_date(
    hass: HomeAssistant, flat: Flat, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG, logger="custom_components.cave_heating")
    await flat.helper()
    await add_calendar(hass, public(date(2030, 1, 23)))
    await flat.start({"public_holidays": CALENDAR})
    await flat.press(TOMORROW)
    stored = flat.home.runtime()._serialize()["days_off"]
    assert (stored["chosen"], stored["public"]) == (["2030-01-09"], ["2030-01-23"])
    (entry,) = hass.config_entries.async_entries(DOMAIN)
    shown = await async_get_config_entry_diagnostics(hass, entry)
    assert shown["days_off"] == {"weeks": [HELPER]}
    log = [
        record.getMessage()
        for record in caplog.records
        if record.name.startswith("custom_components.cave_heating")
    ]
    for text in (str(shown), "".join(log)):
        assert "2030-01-09" not in text
        assert "2030-01-23" not in text
    assert CALENDAR not in str(shown)


@pytest.mark.parametrize("notice", ["missing_public_holidays", "calendar_of_workdays"])
async def test_a_repair_notice_names_the_calendar_to_the_household_only(
    hass: HomeAssistant, flat: Flat, notice: str
) -> None:
    """Home Assistant adds every notice of the integration, as ``to_json`` gives it, to a
    diagnostics download, and the calendar's name usually holds the region."""
    if notice == "calendar_of_workdays":
        er.async_get(hass).async_get_or_create(
            "calendar", "workday", "one", suggested_object_id="holidays"
        )
        flat.home.set(CALENDAR, "on")
    await flat.helper()
    await flat.start({"public_holidays": CALENDAR})
    issue = ir.async_get(hass).async_get_issue(DOMAIN, notice)
    assert issue is not None
    assert issue.translation_placeholders == {"entity": CALENDAR}
    assert CALENDAR not in str(issue.to_json())


async def test_the_notice_names_the_calendar_of_the_file_applied_last(
    hass: HomeAssistant, flat: Flat
) -> None:
    """Its ID stays the same, so a second wrong name has to reach a notice that is shown already."""
    await flat.helper()
    await flat.start({"public_holidays": CALENDAR})
    await flat.home.reload(flat.file({"public_holidays": "calendar.another"}))
    issue = ir.async_get(hass).async_get_issue(DOMAIN, "missing_public_holidays")
    assert issue is not None
    assert issue.translation_placeholders == {"entity": "calendar.another"}


async def test_the_log_does_not_name_a_calendar_that_fails(
    hass: HomeAssistant, flat: Flat, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG, logger="custom_components.cave_heating")
    await flat.helper()
    calendar = await add_calendar(hass, public())
    calendar.fail = True
    await flat.start({"public_holidays": CALENDAR})
    said = [
        record.getMessage()
        for record in caplog.records
        if record.name.startswith("custom_components.cave_heating")
    ]
    assert any("public holidays could not be read" in text for text in said)
    assert not any(CALENDAR in text for text in said)


async def test_a_late_answer_of_a_calendar_that_is_no_longer_named_counts_for_nothing(
    hass: HomeAssistant, flat: Flat
) -> None:
    await flat.helper()
    calendar = await add_calendar(hass, public())
    await flat.start({})
    asked = len(calendar.asked)
    await flat.home.runtime()._days_off._read_calendar(CALENDAR, at(8, "13:00"))
    assert len(calendar.asked) == asked + 1, "it was asked and answered"
    assert flat.home.runtime().days_off.public is None


async def test_an_error_in_the_days_off_leaves_the_room_on_its_helper(
    flat: Flat, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_args: Any) -> None:
        raise RuntimeError("broken")

    await flat.helper()
    await flat.start({})
    await flat.press(TOMORROW)
    monkeypatch.setattr("custom_components.cave_heating.days_off.DaysOff.schedule", broken)
    assert (await flat.changes((10, "00:00")))[2:] == workday("Wed")


async def test_a_home_without_the_block_reads_its_helper_itself(
    hass: HomeAssistant, flat: Flat
) -> None:
    """Its entities and its state file are compared with the release before in
    ``test_guest_mode_without.py``."""
    await flat.helper()
    calendar = await add_calendar(hass, public())
    await flat.start(None)
    runtime = flat.home.runtime()
    living = runtime.rooms["living_room"]
    await flat.to(9, "06:30")
    assert runtime.schedule_state(living, dt_util.utcnow()) is hass.states.get(HELPER)
    assert flat.why == "comfort"
    assert calendar.asked == []
    assert "days_off" not in runtime._serialize()
    assert "days_off" not in runtime.diagnostics()
    assert (runtime.days_off, runtime._days_off._unsub) == (None, [])
    assert not flat.issues()
