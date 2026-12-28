"""Holiday mode in Home Assistant (concept section 5.11).

The rules themselves are tested in ``test_holiday.py``; here the controller runs them on fake
thermostats, a phone as presence and Home Assistant's real calendar integration with a calendar
of the test's own: the entities and their defaults, the whole timeline from the dashboard's
dates (planned, the holiday, the warm-up, someone coming home or nobody coming), the calendar as
the second source and the dashboard winning over it, the refusals, the end button, a boost, the
home mode off and a window pause during a holiday, restarts at every phase and while Home
Assistant starts, a reload that removes the block, the costs-free inertness without it, and the
diagnostics. Every date is synthetic, in 2030, in Europe/Berlin.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta
from typing import Any
from unittest.mock import MagicMock
from zoneinfo import ZoneInfo

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import (
    MockModule,
    MockPlatform,
    async_fire_time_changed_exact,
    mock_integration,
    mock_platform,
)

from custom_components.cave_heating import runtime as runtime_module
from custom_components.cave_heating.const import DOMAIN, STORAGE_KEY
from custom_components.cave_heating.diagnostics import async_get_config_entry_diagnostics
from custom_components.cave_heating.holiday import Holiday
from tests.cave_heating.fakes import FakeHome, FakeThermostat, config, room
from tools.render_dashboard import DASHBOARD_URL, ROOMS_PATH

MIN = timedelta(minutes=1)
ZONE = ZoneInfo("Europe/Berlin")
T0 = datetime(2030, 1, 8, 12, 0, tzinfo=ZONE)
START = datetime(2030, 1, 9, 12, 0, tzinfo=ZONE)
END = datetime(2030, 1, 11, 15, 0, tzinfo=ZONE)
WARMUP_FROM = END - timedelta(hours=7)
OVER = END + timedelta(hours=2)
LIVING, BEDROOM = "climate.living_room_trv", "climate.bedroom_trv"
PHONE = "device_tracker.phone"
TIMING = {"debounce": 0}  # commands at once, so that a target can be read right after a change
CALENDAR = "calendar.holidays"
SWITCH, WARMUP = "switch.cave_holiday", "switch.cave_holiday_warmup"
FROM, TO = "datetime.cave_holiday_start", "datetime.cave_holiday_end"
SENSOR, BUTTON = "sensor.cave_holiday", "button.cave_end_holiday"
HOLIDAY_ENTITIES = (
    *(("switch", "holiday"), ("switch", "holiday_warmup"), ("sensor", "holiday")),
    *(("datetime", "holiday_start"), ("datetime", "holiday_end"), ("button", "end_holiday")),
    *(("number", "holiday_temperature"), ("number", "holiday_warmup_lead")),
)
TOLD = "The warm-up has begun."
BEGUN = (
    "Somebody is home, but the rooms are being kept cooler. If you do not want that, "
    'end it on the heating dashboard under "More".'
)


@pytest.fixture(autouse=True)
async def berlin(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Noon in Europe/Berlin, a day before the holiday."""
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(T0)


class Notes:
    """``script.cave_notify``, recorded in order."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.calls: list[dict[str, Any]] = []

        async def notify(call: ServiceCall) -> None:
            self.calls.append(dict(call.data))

        hass.services.async_register("script", "cave_notify", notify)

    def told(self) -> list[str]:
        return [
            data["message"]
            for data in self.calls
            if data["notification_id"] == "cave_heating_holiday" and data.get("copy", True)
        ]


@pytest.fixture
def notes(hass: HomeAssistant) -> Notes:
    return Notes(hass)


@pytest.fixture
def expected_lingering_timers() -> bool:
    """A calendar entity keeps a timer for its next event's start or end, which may outlive the
    test."""
    return True


class FakeCalendar(CalendarEntity):
    """A calendar whose events a test sets; it can fail to answer."""

    _attr_should_poll = False
    _attr_name = "Holidays"

    def __init__(self) -> None:
        self.entity_id = CALENDAR
        self.events: list[CalendarEvent] = []
        self.fail = False
        self.hang = False  # the answer never comes
        self.asked: list[tuple[datetime, datetime]] = []

    @property
    def event(self) -> CalendarEvent | None:
        """The event in progress or the next one."""
        now = dt_util.now()
        upcoming = [event for event in self.events if event.end_datetime_local > now]
        return min(upcoming, key=lambda event: event.start_datetime_local) if upcoming else None

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        self.asked.append((start_date, end_date))
        if self.fail:
            raise HomeAssistantError("the calendar's server does not answer")
        if self.hang:
            await asyncio.Event().wait()
        return [
            event
            for event in self.events
            if event.start_datetime_local < end_date and event.end_datetime_local > start_date
        ]

    def change(self, *events: CalendarEvent) -> None:
        """The owner edits the calendar; its state is written as the integration would."""
        self.events = list(events)
        self.async_write_ha_state()


async def add_calendar(hass: HomeAssistant, *events: CalendarEvent) -> FakeCalendar:
    """Home Assistant's real calendar integration with one calendar. Its HTTP views are not
    served: the test has no web server."""
    hass.config.components.add("http")
    hass.http = MagicMock()
    calendar = FakeCalendar()
    calendar.events = list(events)
    mock_integration(hass, MockModule("fake_calendar"))

    async def setup(hass: HomeAssistant, _config: Any, add: Any, _info: Any = None) -> None:
        add([calendar])

    mock_platform(hass, "fake_calendar.calendar", MockPlatform(async_setup_platform=setup))
    assert await async_setup_component(
        hass, "calendar", {"calendar": [{"platform": "fake_calendar"}]}
    )
    await hass.async_block_till_done()
    return calendar


def event(
    start: datetime, end: datetime, summary: str = "Holiday in the mountains"
) -> CalendarEvent:
    return CalendarEvent(start=start, end=end, summary=summary)


def heating(holiday: dict[str, Any] | None = None, **fields: Any) -> dict[str, Any]:
    """Two rooms, the bedroom's thermostat only up to 24 °C, and the phone as presence."""
    return config(
        room("living_room", LIVING),
        room("bedroom", BEDROOM),
        presence=PHONE,
        away_delay="00:10:00",
        holiday={} if holiday is None else holiday,
        timing=TIMING,
        **fields,
    )


async def started(
    home: FakeHome, cfg: dict[str, Any] | None = None
) -> tuple[FakeThermostat, FakeThermostat]:
    home.set(PHONE, "home")
    living = await home.thermostat(LIVING, target=21.0, current=20.0)
    bedroom = await home.thermostat(BEDROOM, target=21.0, current=20.0)
    await home.start(cfg if cfg is not None else heating())
    return living, bedroom


def targets(home: FakeHome) -> tuple[float, float]:
    return (
        home.state(LIVING).attributes["temperature"],
        home.state(BEDROOM).attributes["temperature"],
    )


def why(home: FakeHome, room_id: str = "living_room") -> tuple[Any, Any, Any]:
    attributes = home.state(f"climate.cave_{room_id}").attributes
    return attributes["temperature"], attributes["preset_mode"], attributes["reason"]


async def call(hass: HomeAssistant, domain: str, service: str, entity: str, **data: Any) -> None:
    await hass.services.async_call(domain, service, {"entity_id": entity, **data}, blocking=True)
    await hass.async_block_till_done()


async def set_holiday(hass: HomeAssistant, start: datetime = START, end: datetime = END) -> None:
    """On the dashboard: the two dates, then the switch."""
    await call(hass, "datetime", "set_value", FROM, datetime=start)
    await call(hass, "datetime", "set_value", TO, datetime=end)
    await call(hass, "switch", "turn_on", SWITCH)


async def advance_to(home: FakeHome, freezer: FrozenDateTimeFactory, moment: datetime) -> None:
    await home.advance(freezer, moment - dt_util.utcnow())


async def restart(hass: HomeAssistant, freezer: FrozenDateTimeFactory, stopped: timedelta) -> None:
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    freezer.tick(stopped)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


# --- Without the block, and with it but nothing set (H8) ---------------------------------------


async def test_without_the_block_nothing_of_it_exists(hass: HomeAssistant, home: FakeHome) -> None:
    await started(home, config(room("living_room", LIVING), presence=PHONE, timing=TIMING))
    for domain, key in HOLIDAY_ENTITIES:
        assert hass.states.get(f"{domain}.cave_{key}") is None
    assert home.runtime().diagnostics()["holiday"] is None


async def test_the_block_alone_adds_the_entities_at_their_defaults_and_changes_no_room(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """With ``holiday: {}`` and nothing set every room heats as without it: no command is sent,
    and the climate entities show what they showed."""
    plain = config(
        room("living_room", LIVING),
        room("bedroom", BEDROOM),
        presence=PHONE,
        away_delay="00:10:00",
        timing=TIMING,
    )
    living, bedroom = await started(home, plain)
    before = (why(home), why(home, "bedroom"), targets(home))
    living.commands.clear()
    bedroom.commands.clear()
    await home.reload(heating())
    # Without a calendar and without a holiday nothing is due: no timer is armed for the holiday.
    assert home.runtime()._holiday.next_moments(dt_util.utcnow()) == []
    await home.advance(freezer, timedelta(hours=2))
    assert (why(home), why(home, "bedroom"), targets(home)) == before
    assert living.commands == bedroom.commands == []
    assert {entity: home.state(entity).state for entity in (SWITCH, WARMUP, SENSOR)} == {
        SWITCH: "off",
        WARMUP: "on",
        SENSOR: "off",
    }
    assert home.state(FROM).state == home.state(TO).state == "unknown"
    numbers = {
        key: float(home.state(f"number.cave_{key}").state)
        for key in ("holiday_temperature", "holiday_warmup_lead")
    }
    assert numbers == {
        "holiday_temperature": 8.0,
        "holiday_warmup_lead": 7.0,
    }
    lead = home.state("number.cave_holiday_warmup_lead").attributes
    assert (lead["min"], lead["max"], lead["step"], lead["unit_of_measurement"]) == (
        0,
        48,
        0.5,
        "h",
    )
    assert home.state(SENSOR).attributes["options"] == ["off", "planned", "holiday", "warmup"]
    assert notes.calls == []
    assert home.runtime()._holiday.next_moments(dt_util.utcnow()) == []


# --- The whole timeline from the dashboard (H1 to H7) -----------------------------------------


async def test_the_whole_holiday_from_the_dashboard_until_someone_comes_home(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    await set_holiday(hass)
    sensor = home.state(SENSOR)
    assert sensor.state == "planned"
    assert sensor.attributes["source"] == "dashboard"
    assert dt_util.parse_datetime(sensor.attributes["start"]) == START
    assert dt_util.parse_datetime(sensor.attributes["warmup_from"]) == WARMUP_FROM
    assert dt_util.parse_datetime(sensor.attributes["warmup_until"]) == OVER
    assert why(home)[2] == "comfort", "planned: nothing changes yet"

    home.set(PHONE, "not_home")
    await advance_to(home, freezer, START - MIN)
    assert why(home)[2] == "away"
    await advance_to(home, freezer, START)
    assert why(home) == (8.0, "away", "holiday")
    assert why(home, "bedroom") == (8.0, "away", "holiday")
    assert targets(home) == (8.0, 8.0)
    assert home.state(SENSOR).state == "holiday"

    home.set(PHONE, "home")  # someone home during the holiday: it holds (H2)
    await home.advance(freezer, timedelta(hours=1))
    assert targets(home) == (8.0, 8.0)
    home.set(PHONE, "not_home")

    await advance_to(home, freezer, WARMUP_FROM - MIN)
    assert targets(home) == (8.0, 8.0)
    assert notes.told() == []
    await advance_to(home, freezer, WARMUP_FROM)
    assert why(home) == (21.0, "comfort", "warmup")
    assert targets(home) == (21.0, 21.0)
    assert home.state(SENSOR).state == "warmup"
    assert notes.told() == [TOLD]
    assert notes.calls[-1]["title"] == "Heating"
    # Its one button on the phone links to the view with the holiday's card (section 6).
    assert notes.calls[-1]["actions"] == [
        {"action": "URI", "title": "Open dashboard", "uri": f"{DASHBOARD_URL}/{ROOMS_PATH}"}
    ]
    await home.advance(freezer, timedelta(hours=2))
    assert notes.told() == [TOLD], "once"

    home.set(PHONE, "home")
    await home.settle()
    assert why(home) == (21.0, "comfort", "comfort")
    assert targets(home) == (21.0, 21.0)
    assert home.state(SWITCH).state == "off"
    assert home.state(SENSOR).state == "off"
    home.set(PHONE, "not_home")
    await home.advance(freezer, timedelta(minutes=30))
    assert why(home)[2] == "away", "over for good: nobody home is away again"


async def test_the_warmup_takes_each_room_to_its_own_comfort_temperature(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """H3: the living room to 21 °C and the bedroom to 18 °C, though their schedules are off, and
    neither thermostat is ever sent more."""
    schedules = ("schedule.living_room", "schedule.bedroom")
    for schedule in schedules:
        home.set(schedule, "off")
    cfg = config(
        room("living_room", LIVING, schedule=schedules[0]),
        room("bedroom", BEDROOM, schedule=schedules[1], comfort_temperature=18.0),
        presence=PHONE,
        holiday={},
        timing=TIMING,
    )
    living, bedroom = await started(home, cfg)
    await set_holiday(hass)
    home.set(PHONE, "not_home")
    living.commands.clear()
    bedroom.commands.clear()
    await advance_to(home, freezer, WARMUP_FROM)
    assert why(home) == (21.0, "comfort", "warmup")
    assert why(home, "bedroom") == (18.0, "comfort", "warmup")
    await advance_to(home, freezer, OVER - MIN)
    assert targets(home) == (21.0, 18.0)
    assert max(data["temperature"] for _name, data in living.commands) == 21.0
    assert max(data["temperature"] for _name, data in bedroom.commands) == 18.0


async def test_nobody_coming_home_ends_the_warmup_the_wait_after_the_end(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    await set_holiday(hass)
    home.set(PHONE, "not_home")
    await advance_to(home, freezer, OVER - MIN)
    assert targets(home) == (21.0, 21.0)
    await advance_to(home, freezer, OVER)
    assert why(home) == (16.0, "away", "away")
    assert home.state(SWITCH).state == "off"
    assert notes.told() == [TOLD]


async def test_without_the_warmup_the_holiday_holds_until_the_end(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    await call(hass, "switch", "turn_off", WARMUP)
    await call(hass, "number", "set_value", "number.cave_holiday_temperature", value=10.5)
    await set_holiday(hass)
    assert home.state(SENSOR).attributes["warmup_from"] is None
    home.set(PHONE, "not_home")
    await advance_to(home, freezer, END - MIN)
    assert why(home) == (10.5, "away", "holiday")
    await advance_to(home, freezer, END)
    assert why(home) == (16.0, "away", "away")
    assert notes.told() == []


async def test_the_numbers_set_the_warmup(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home, heating({"wait_after_end": "00:30:00"}))
    await call(hass, "number", "set_value", "number.cave_holiday_warmup_lead", value=2.5)
    await set_holiday(hass)
    home.set(PHONE, "not_home")
    await advance_to(home, freezer, END - timedelta(hours=2, minutes=30) - MIN)
    assert targets(home) == (8.0, 8.0)
    await advance_to(home, freezer, END - timedelta(hours=2, minutes=30))
    assert targets(home) == (21.0, 21.0)
    assert notes.told() == [TOLD]
    await advance_to(home, freezer, END + timedelta(minutes=30))
    assert why(home)[2] == "away"


async def test_without_presence_the_warmup_holds_until_the_wait_is_over(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """H5: without presence nobody is ever known to come home."""
    cfg = config(room("living_room", LIVING), holiday={}, timing=TIMING)
    await home.thermostat(LIVING, target=21.0, current=20.0)
    await home.start(cfg)
    await set_holiday(hass)
    await advance_to(home, freezer, WARMUP_FROM)
    assert notes.told() == [TOLD]
    await advance_to(home, freezer, OVER - MIN)
    assert why(home)[2] == "warmup"
    await advance_to(home, freezer, OVER)
    assert why(home) == (21.0, "comfort", "comfort")


# --- What keeps its meaning during a holiday (H2) ---------------------------------------------


async def test_the_home_mode_off_a_window_and_a_boost_during_the_holiday(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    contact = "binary_sensor.living_room_window"
    home.set(contact, "off")
    cfg = config(
        room("living_room", LIVING, windows=[contact]),
        room("bedroom", BEDROOM),
        presence=PHONE,
        holiday={},
        timing=TIMING,
    )
    await started(home, cfg)
    await set_holiday(hass)
    await advance_to(home, freezer, START + timedelta(hours=1))
    await call(hass, "select", "select_option", "select.cave_home_mode", option="off")
    assert home.state("climate.cave_living_room").attributes["reason"] == "summer"
    assert home.state(LIVING).state == "off"
    await call(hass, "select", "select_option", "select.cave_home_mode", option="auto")
    assert why(home) == (8.0, "away", "holiday")

    home.set(contact, "on")
    await home.advance(freezer, MIN)
    assert why(home)[2] == "window"
    assert home.state(LIVING).state == "off"
    home.set(contact, "off")
    await home.advance(freezer, 3 * MIN)  # the close delay, 2 minutes
    assert why(home)[2] == "holiday"

    await call(hass, "climate", "set_preset_mode", "climate.cave_bedroom", preset_mode="boost")
    assert why(home, "bedroom")[1:] == ("boost", "boost")
    await home.advance(freezer, timedelta(hours=2))
    assert why(home, "bedroom") == (8.0, "away", "holiday"), "after the boost: the holiday again"


# --- Refusals and the end button (H5, H9) -----------------------------------------------------


async def refused(hass: HomeAssistant, domain: str, service: str, entity: str, **data: Any) -> str:
    with pytest.raises(ServiceValidationError) as raised:
        await call(hass, domain, service, entity, **data)
    assert raised.value.translation_domain == DOMAIN
    return str(raised.value.translation_key)


async def test_what_cannot_be_a_holiday_is_refused_with_a_message(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    await started(home)
    assert await refused(hass, "switch", "turn_on", SWITCH) == "holiday_dates_missing"
    assert await refused(hass, "button", "press", BUTTON) == "holiday_none_in_effect"
    await call(hass, "datetime", "set_value", FROM, datetime=END)
    await call(hass, "datetime", "set_value", TO, datetime=START)
    assert await refused(hass, "switch", "turn_on", SWITCH) == "holiday_end_before_start"
    assert home.state(SWITCH).state == "off"

    await set_holiday(hass)
    assert await refused(hass, "datetime", "set_value", TO, datetime=START) == (
        "holiday_end_before_start"
    )
    assert dt_util.parse_datetime(home.state(TO).state) == END
    await call(hass, "switch", "turn_off", SWITCH)
    await call(hass, "datetime", "set_value", FROM, datetime=T0 - timedelta(days=3))
    await call(hass, "datetime", "set_value", TO, datetime=T0 - MIN)
    assert await refused(hass, "switch", "turn_on", SWITCH) == "holiday_over"
    assert why(home)[2] == "comfort"


async def test_a_naive_date_from_the_dashboard_is_the_homes_local_time(
    hass: HomeAssistant, home: FakeHome
) -> None:
    await started(home)
    await call(hass, "datetime", "set_value", FROM, datetime="2030-01-09 12:00:00")
    assert dt_util.parse_datetime(home.state(FROM).state) == START


async def test_the_end_button_ends_the_holiday_at_once(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    await set_holiday(hass)
    await advance_to(home, freezer, START + timedelta(hours=1))
    assert why(home)[2] == "holiday"
    await call(hass, "button", "press", BUTTON)
    assert why(home) == (21.0, "comfort", "comfort")
    assert home.state(SWITCH).state == "off"
    await advance_to(home, freezer, OVER)
    assert notes.told() == []


# --- The calendar (H1, H4, H10) -----------------------------------------------------------------


async def test_a_holiday_from_the_calendar(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    calendar = await add_calendar(
        hass,
        event(START, END),
        event(START - timedelta(hours=3), START, "Dentist"),
    )
    await started(home, heating({"calendar": CALENDAR, "title": "HOLIDAY"}))
    sensor = home.state(SENSOR)
    assert (sensor.state, sensor.attributes["source"]) == ("planned", "calendar")
    assert dt_util.parse_datetime(sensor.attributes["start"]) == START
    assert calendar.asked, "read at the start"
    first = calendar.asked[0]
    assert (first[0], first[1] - first[0]) == (T0 - timedelta(hours=2), timedelta(days=60, hours=2))
    assert home.state(SWITCH).state == "off", "the calendar's holiday is not the dashboard's"

    home.set(PHONE, "not_home")
    await advance_to(home, freezer, START - MIN)
    assert why(home)[2] == "away", "the dentist is no holiday"
    await advance_to(home, freezer, START)
    assert why(home) == (8.0, "away", "holiday")
    await advance_to(home, freezer, WARMUP_FROM)
    assert targets(home) == (21.0, 21.0)
    assert notes.told() == [TOLD]
    home.set(PHONE, "home")
    await home.settle()
    assert why(home)[2] == "comfort"
    home.set(PHONE, "not_home")
    await home.advance(freezer, timedelta(hours=1))
    assert why(home)[2] == "away", "ended by someone home: not back at the next read"


async def test_a_calendar_holiday_that_begins_with_someone_home_says_where_to_end_it(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """H7: one message with the way to the dashboard, once, also across a restart. The end button
    ends it, and the rooms follow their schedule."""
    await add_calendar(hass, event(START, END))
    await started(home, heating({"calendar": CALENDAR, "title": "Holiday"}))
    await advance_to(home, freezer, START - MIN)
    assert notes.told() == []
    await advance_to(home, freezer, START)
    assert why(home) == (8.0, "away", "holiday")
    assert notes.told() == [BEGUN]
    sent = next(data for data in notes.calls if data["notification_id"] == "cave_heating_holiday")
    assert sent["title"] == "Heating"
    assert [action["uri"] for action in sent["actions"]] == [f"{DASHBOARD_URL}/{ROOMS_PATH}"]

    await restart(hass, freezer, timedelta(minutes=5))
    home.set(PHONE, "not_home")
    await home.advance(freezer, timedelta(hours=1))
    home.set(PHONE, "home")
    await home.advance(freezer, timedelta(hours=1))
    assert why(home)[2] == "holiday"
    assert notes.told() == [BEGUN], "once"
    await call(hass, "button", "press", BUTTON)
    assert why(home)[2] == "comfort"
    await home.advance(freezer, timedelta(hours=1))
    assert (why(home)[2], notes.told()) == ("comfort", [BEGUN])


@pytest.mark.parametrize("leaves", [False, True])
async def test_an_all_day_holiday_is_told_in_the_morning_with_a_restart_in_between(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    leaves: bool,
) -> None:
    """H7: it begins at midnight and is told at 08:00, if somebody is home then."""
    night = START.replace(hour=0)
    whole_days = CalendarEvent(start=START.date(), end=END.date(), summary="Holiday")
    await add_calendar(hass, whole_days)
    await started(home, heating({"calendar": CALENDAR, "title": "Holiday"}))
    await advance_to(home, freezer, night)
    await home.advance(freezer, MIN)
    assert why(home) == (8.0, "away", "holiday")
    assert notes.told() == []
    await advance_to(home, freezer, night + timedelta(hours=3))
    await restart(hass, freezer, 2 * MIN)
    await home.advance(freezer, MIN)
    assert why(home) == (8.0, "away", "holiday")
    if leaves:
        home.set(PHONE, "not_home")
    await advance_to(home, freezer, night + timedelta(hours=8) - MIN)
    assert notes.told() == []
    await advance_to(home, freezer, night + timedelta(hours=8))
    assert notes.told() == ([] if leaves else [BEGUN])
    home.set(PHONE, "home")
    await home.advance(freezer, timedelta(hours=2))
    assert notes.told() == ([] if leaves else [BEGUN])


async def test_an_all_day_event_runs_from_midnight_to_midnight(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """H1: an all-day event runs from the first day's midnight to the one after its last."""
    await add_calendar(hass, event(START.date(), END.date() + timedelta(days=1)))
    await started(home, heating({"calendar": CALENDAR, "title": "Holiday"}))
    attributes = home.state(SENSOR).attributes
    assert dt_util.parse_datetime(attributes["start"]) == datetime(2030, 1, 9, tzinfo=ZONE)
    assert dt_util.parse_datetime(attributes["end"]) == datetime(2030, 1, 12, tzinfo=ZONE)
    home.set(PHONE, "not_home")
    await advance_to(home, freezer, datetime(2030, 1, 11, 17, 0, tzinfo=ZONE))
    assert notes.told() == [TOLD]


async def test_a_changed_calendar_is_read_again_and_a_failing_one_changes_nothing(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    calendar = await add_calendar(hass, event(START, END))
    await started(home, heating({"calendar": CALENDAR, "title": "Holiday"}))
    home.set(PHONE, "not_home")
    await advance_to(home, freezer, START + timedelta(hours=1))
    assert why(home)[2] == "holiday"

    earlier = END - timedelta(days=1)
    calendar.change(event(START, earlier))  # its state is written: read at once
    await home.settle()
    assert dt_util.parse_datetime(home.state(SENSOR).attributes["end"]) == earlier

    calendar.events = [event(START, END)]  # changed on its server: seen at the next read
    await home.advance(freezer, timedelta(minutes=16))
    assert dt_util.parse_datetime(home.state(SENSOR).attributes["end"]) == END

    calendar.fail = True
    asked = len(calendar.asked)
    await home.advance(freezer, timedelta(hours=1))
    assert len(calendar.asked) >= asked + 4, "every 15 minutes, also after a failing read"
    assert why(home)[2] == "holiday", "what was last read stands"
    assert dt_util.parse_datetime(home.state(SENSOR).attributes["end"]) == END

    calendar.fail = False
    calendar.events = [event(START, earlier)]
    await home.advance(freezer, timedelta(minutes=16))
    assert dt_util.parse_datetime(home.state(SENSOR).attributes["end"]) == earlier, "read again"


def calendar_reads() -> list[asyncio.Task[Any]]:
    """The controller's reads of the holiday calendar, still running."""
    return [
        task
        for task in asyncio.all_tasks()
        if task.get_name().startswith(f"{DOMAIN} holiday calendar") and not task.done()
    ]


async def tick(hass: HomeAssistant, freezer: FrozenDateTimeFactory, delta: timedelta) -> None:
    """Move the clock by hand: ``home.advance`` would wait for every task, an unanswered read
    too, so that without the timeout the test would hang instead of failing."""
    freezer.tick(delta)
    async_fire_time_changed_exact(hass)
    for _ in range(50):
        await asyncio.sleep(0)


async def test_a_calendar_that_does_not_answer_in_time_changes_nothing_and_is_read_again(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """H1: an answer that takes longer than 10 seconds is not waited for, what was last read
    stands, and the reads go on."""
    calendar = await add_calendar(hass, event(START, END))
    await started(home, heating({"calendar": CALENDAR, "title": "Holiday"}))
    home.set(PHONE, "not_home")
    await advance_to(home, freezer, START + timedelta(hours=1))
    earlier = END - timedelta(days=1)
    calendar.hang = True
    calendar.change(event(START, earlier))  # read at once; the answer never comes
    await tick(hass, freezer, timedelta(0))
    assert calendar_reads(), "the calendar is being read"
    assert runtime_module.CALENDAR_TIMEOUT == 10.0
    await tick(hass, freezer, timedelta(seconds=9))
    assert calendar_reads(), "still waiting after nine seconds"
    await tick(hass, freezer, timedelta(seconds=2))
    assert not calendar_reads(), "given up after ten seconds"
    assert dt_util.parse_datetime(home.state(SENSOR).attributes["end"]) == END
    assert why(home)[2] == "holiday"
    calendar.hang = False
    await home.advance(freezer, timedelta(minutes=16))
    assert dt_util.parse_datetime(home.state(SENSOR).attributes["end"]) == earlier


async def test_the_dashboards_holiday_wins_over_the_calendars(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """H4: both in effect, the dashboard's end decides when the warm-up begins."""
    await add_calendar(hass, event(START, END))
    await started(home, heating({"calendar": CALENDAR, "title": "Holiday"}))
    later = END + timedelta(days=1)
    await set_holiday(hass, START, later)
    home.set(PHONE, "not_home")
    await advance_to(home, freezer, WARMUP_FROM + timedelta(hours=1))
    assert why(home)[2] == "holiday", "the calendar's warm-up would have begun"
    assert home.state(SENSOR).attributes["source"] == "dashboard"
    await advance_to(home, freezer, later - timedelta(hours=7))
    assert why(home)[2] == "warmup"


async def test_someone_home_in_the_dashboards_warmup_ends_a_longer_calendar_holiday_too(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """H5: the calendar's holiday lasts two days longer than the dashboard's. Someone home in
    the dashboard's warm-up ends both: the rooms follow their schedule, also 3 hours later."""
    await add_calendar(hass, event(START, END + timedelta(days=2)))
    await started(home, heating({"calendar": CALENDAR, "title": "Holiday"}))
    await set_holiday(hass)
    home.set(PHONE, "not_home")
    await advance_to(home, freezer, WARMUP_FROM + timedelta(minutes=30))
    assert why(home) == (21.0, "comfort", "warmup")
    assert home.state(SENSOR).attributes["source"] == "dashboard"
    home.set(PHONE, "home")
    await home.settle()
    assert why(home) == (21.0, "comfort", "comfort")
    assert home.state(SWITCH).state == "off"
    await home.advance(freezer, timedelta(hours=3))
    assert why(home) == (21.0, "comfort", "comfort"), "the calendar's holiday did not take over"
    assert targets(home) == (21.0, 21.0)
    assert home.state(SENSOR).state == "off"
    assert notes.told() == [TOLD]


async def test_a_missing_calendar_is_a_repair_issue_and_the_dashboard_still_works(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    await started(home, heating({"calendar": CALENDAR, "title": "Holiday"}))
    issue = ir.async_get(hass).async_get_issue(DOMAIN, f"missing_calendar_{CALENDAR}")
    assert issue is not None
    assert issue.translation_key == "missing_calendar"
    assert issue.translation_placeholders == {"entity": CALENDAR}
    await set_holiday(hass)
    await advance_to(home, freezer, START)
    assert why(home)[2] == "holiday"
    await add_calendar(hass)
    await home.advance(freezer, MIN)
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"missing_calendar_{CALENDAR}") is None


# --- Restarts (H8, H10) ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("before", "stopped", "reason", "told"),
    [
        (START - timedelta(hours=1), timedelta(minutes=10), "away", 0),
        (START - timedelta(minutes=5), timedelta(minutes=10), "holiday", 0),
        (START + timedelta(hours=1), timedelta(hours=1), "holiday", 0),
        (WARMUP_FROM - timedelta(minutes=30), timedelta(hours=1), "warmup", 1),
        (WARMUP_FROM + timedelta(minutes=30), timedelta(hours=1), "warmup", 1),
        (OVER - timedelta(minutes=30), timedelta(hours=1), "away", 1),
    ],
)
async def test_a_restart_at_any_point_continues_the_holiday(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    before: datetime,
    stopped: timedelta,
    reason: str,
    told: int,
) -> None:
    """Whatever phase it stops in or starts in again: the right target, and the warm-up told
    once, also when it began while Home Assistant was stopped."""
    await started(home)
    await set_holiday(hass)
    home.set(PHONE, "not_home")
    await advance_to(home, freezer, before)
    await restart(hass, freezer, stopped)
    await home.advance(freezer, MIN)
    assert why(home)[2] == reason
    assert len(notes.told()) == told
    await advance_to(home, freezer, OVER + timedelta(hours=1))
    assert why(home)[2] == "away"
    assert len(notes.told()) == 1
    assert home.state(SWITCH).state == "off"


async def test_nothing_is_told_before_home_assistant_has_finished_starting(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    await set_holiday(hass)
    home.set(PHONE, "not_home")
    await advance_to(home, freezer, WARMUP_FROM - timedelta(minutes=30))
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    freezer.tick(timedelta(hours=1))
    hass.set_state(CoreState.not_running)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await home.advance(freezer, MIN)
    assert notes.told() == []
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()
    assert notes.told() == [TOLD]


async def test_what_is_set_is_kept_across_a_restart_and_forgotten_with_the_block(
    hass: HomeAssistant, home: FakeHome, hass_storage: dict[str, Any]
) -> None:
    await started(home)
    await call(hass, "switch", "turn_off", WARMUP)
    await call(hass, "number", "set_value", "number.cave_holiday_temperature", value=12)
    await set_holiday(hass)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    stored = hass_storage[STORAGE_KEY]["data"]["holiday"]
    assert (stored["armed"], stored["warmup"], stored["temperature"]) == (True, False, 12)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert (home.state(SWITCH).state, home.state(WARMUP).state) == ("on", "off")
    assert float(home.state("number.cave_holiday_temperature").state) == 12
    assert dt_util.parse_datetime(home.state(TO).state) == END

    plain = config(room("living_room", LIVING), room("bedroom", BEDROOM), presence=PHONE)
    await home.reload({**plain, "timing": TIMING})
    registry = er.async_get(hass)
    for domain, key in HOLIDAY_ENTITIES:
        assert hass.states.get(f"{domain}.cave_{key}") is None
        assert registry.async_get_entity_id(domain, DOMAIN, f"home_{key}") is None
    assert why(home)[2] == "comfort"
    await home.reload(heating())
    assert (home.state(SWITCH).state, home.state(WARMUP).state) == ("off", "on")
    assert float(home.state("number.cave_holiday_temperature").state) == 8


async def test_an_applied_file_that_cannot_be_read_at_a_start_forgets_no_holiday(
    hass: HomeAssistant, home: FakeHome, hass_storage: dict[str, Any]
) -> None:
    """H8: what the state file holds of the holiday waits, also across a further restart, until a
    valid file says whether it is wanted."""
    await started(home)
    await set_holiday(hass)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_add_executor_job(home.write_applied, "not: [valid")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert (state := hass.states.get(SWITCH)) is None or state.state == "unavailable"
    assert await hass.config_entries.async_unload(entry.entry_id)
    stored = hass_storage[STORAGE_KEY]["data"]["holiday"]
    assert stored["armed"] is True

    await hass.async_add_executor_job(home.write_applied, heating())
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert home.state(SWITCH).state == "on"
    assert dt_util.parse_datetime(home.state(TO).state) == END


async def test_a_failing_holiday_is_tried_again_after_5_minutes_not_every_second(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A holiday that fails holds its moments back, the calendar's read among them, as the
    insights do; the rooms go on."""
    calendar = await add_calendar(hass, event(START, END))
    await started(home, heating({"calendar": CALENDAR, "title": "Holiday"}))
    tried: list[datetime] = []

    def failing(_self: Holiday, now: datetime, _home: bool | None) -> list[Any]:
        tried.append(now)
        raise RuntimeError("the holiday is broken")

    monkeypatch.setattr(Holiday, "step", failing)
    calendar.change(event(START, END - timedelta(days=1)))  # a read is due now
    await home.settle()
    await home.advance(freezer, timedelta(minutes=10))
    assert 1 <= len(tried) <= 6
    assert why(home)[2] == "comfort"


async def test_the_diagnostics_redact_the_holidays_moments(
    hass: HomeAssistant, home: FakeHome
) -> None:
    """They say when the home is empty."""
    await started(home)
    await set_holiday(hass)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    data = await async_get_config_entry_diagnostics(hass, entry)
    holiday = data["holiday"]
    for key in ("armed", "start", "end", "spans", "done", "told", "entered", "begun"):
        assert holiday[key] == "**REDACTED**", key
    assert holiday["temperature"] == 8.0
    assert home.runtime().diagnostics()["holiday"]["armed"] is True


# What a download may show differently from one home mode to the next: the commands counted in the
# last hour, the pre-heat's daily shortfalls (one more once a day with comfort has ended), and of
# the sensor correction its state, its offset and its moments; and every moment and day in the
# file.
ACCEPTED = frozenset({"commands_last_hour", "shortfalls"})
CORRECTION_ACCEPTED = frozenset({"state", "offset", "checked", "due", "last_report", "keep_until"})


def is_moment(value: Any) -> bool:
    """A moment or a day, as the file writes them."""
    if not isinstance(value, str) or not value[:4].isdigit():
        return False
    try:
        datetime.fromisoformat(value)
    except ValueError:
        return False
    return True


def places(data: Any, value: float, path: str = "") -> list[str]:
    """Where in a download the temperature ``value`` stands."""
    if isinstance(data, dict):
        return [p for key, item in data.items() for p in places(item, value, f"{path}.{key}")]
    if isinstance(data, list):
        return [p for item in data for p in places(item, value, path)]
    return [path] if isinstance(data, float) and data == value else []


def comparable(data: Any, accepted: frozenset[str] = ACCEPTED) -> Any:
    """The whole download with each accepted difference replaced by one placeholder."""
    if isinstance(data, dict):
        return {
            key: "<accepted>"
            if key in accepted or is_moment(value)
            else comparable(
                value, ACCEPTED | CORRECTION_ACCEPTED if key == "sensor_correction" else ACCEPTED
            )
            for key, value in data.items()
        }
    if isinstance(data, list):
        return [comparable(item, accepted) for item in data]
    return "<accepted>" if is_moment(data) else data


@pytest.mark.parametrize("full_warmup", [False, True])
async def test_the_diagnostics_leave_out_the_homes_mode_and_the_rooms_reasons(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, full_warmup: bool
) -> None:
    """Someone home, nobody home, the holiday, its warm-up and the home mode away set by hand
    give the same download, but for the correction's state and offset, the
    commands counted and the moments (``ACCEPTED``): a new value that differs fails this. The
    living room has a schedule and the pre-heat learns from it: each download holds a warm-up
    the schedule began and one that coming home began, and the two read the same."""
    sensor, schedule = "sensor.living_room_temperature", "schedule.living_room"
    home.set(sensor, "19.0", unit_of_measurement="°C")
    home.set(schedule, "off")
    cfg = config(
        room(
            "living_room",
            LIVING,
            temperature_sensor=sensor,
            sensor_correction=True,
            full_warmup=full_warmup,
            schedule=schedule,
        ),
        room("bedroom", BEDROOM),
        presence=PHONE,
        away_delay="00:10:00",
        holiday={},
        preheat={},
        timing=TIMING,
    )
    await started(home, cfg)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    downloads: dict[str, dict[str, Any]] = {}
    reasons: dict[str, str] = {}
    full_target: dict[str, bool] = {}

    async def wait(period: timedelta) -> None:
        """``period`` in steps of 10 minutes, the room sensor reporting at each."""
        for _ in range(int(period / timedelta(minutes=10))):
            home.set(sensor, "19.0", unit_of_measurement="°C", step=dt_util.utcnow().isoformat())
            await home.advance(freezer, timedelta(minutes=10))

    async def download(name: str) -> None:
        await wait(timedelta(minutes=10))
        downloads[name] = await async_get_config_entry_diagnostics(hass, entry)
        reasons[name] = why(home)[2]
        full_target[name] = home.runtime().rooms["living_room"].correction.full_target

    await wait(timedelta(minutes=30))
    home.set(schedule, "on")  # eco to comfort: a warm-up of the schedule
    await wait(timedelta(hours=4, minutes=30))
    home.set(PHONE, "not_home")
    await wait(timedelta(minutes=30))
    home.set(PHONE, "home")  # away to comfort: a warm-up of coming home
    await wait(timedelta(hours=4, minutes=30))
    kept = home.runtime().diagnostics()["preheat"]["rooms"]["living_room"]["warmups"]
    assert [warmup["came_home"] for warmup in kept] == [False, True]
    assert [warmup["result"] for warmup in kept] == ["not_reached", "not_reached"]
    assert [warmup["comfort_start"] is None for warmup in kept] == [False, True]
    await download("home")
    home.set(PHONE, "not_home")
    await home.advance(freezer, timedelta(minutes=30))
    await download("away")
    await set_holiday(hass)
    await advance_to(home, freezer, START)
    await download("holiday")
    await advance_to(home, freezer, WARMUP_FROM)
    await download("warmup")
    home.set(PHONE, "home")
    await home.advance(freezer, timedelta(minutes=30))
    await call(hass, "select", "select_option", "select.cave_home_mode", option="away")
    await home.advance(freezer, timedelta(minutes=30))
    await download("away_by_hand")

    # The five are what they are meant to be, and the controller's own state tells them apart.
    assert reasons == {
        "home": "comfort",
        "away": "away",
        "holiday": "holiday",
        "warmup": "warmup",
        "away_by_hand": "away",
    }
    assert home.runtime().diagnostics()["home"]["mode"] == "away"
    # The full target ran at home and in the warm-up, so that the comparison sees it.
    assert full_target == dict.fromkeys(reasons, False) | (
        {"home": full_warmup, "warmup": full_warmup}
    )
    shown = {name: json.dumps(comparable(data), sort_keys=True) for name, data in downloads.items()}
    assert shown["away"] == shown["home"]
    assert shown["holiday"] == shown["home"]
    assert shown["warmup"] == shown["home"]
    assert shown["away_by_hand"] == shown["home"]
    # The away and the holiday temperature stand as settings, and nowhere as a room's or a
    # thermostat's target.
    for name, data in downloads.items():
        assert places(data, 16.0) == [".home.away_temperature"], name
        assert places(data, 8.0) == [".holiday.temperature"], name
    for data in downloads.values():
        schedule_warmup, came_home = data["preheat"]["rooms"]["living_room"]["warmups"]
        assert comparable(came_home) == comparable(schedule_warmup)
    living = downloads["home"]["rooms"]["living_room"]
    assert living["decision"]["preset"] == living["decision"]["reason"] == "**REDACTED**"
    for key in ("holding", "applied"):
        assert living["sensor_correction"][key] == "**REDACTED**", key
    assert downloads["home"]["home"]["mode"] == "**REDACTED**"
    assert downloads["home"]["home"]["nobody_home_since"] == "**REDACTED**"
    assert downloads["home"]["holiday"]["start"] == "**REDACTED**"
    # What diagnostics are for stays: the settings and the thermostats.
    assert downloads["home"]["home"]["away_temperature"] == 16.0
    assert downloads["holiday"]["holiday"]["temperature"] == 8.0
    assert living["thermostats"][LIVING]["status"] == "ok"
    assert isinstance(living["sensor_correction"]["offset"], float)
