"""A calendar that cannot be read for a day is told by one repair notice, and the heating goes on
with what it last read (concept section 5.4): the holiday calendar and the calendar of the public
holidays, in Home Assistant's real calendar integration. Every date is synthetic, in 2030, in
Europe/Berlin.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any, Final

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.calendar.const import DATA_COMPONENT
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util

from cave_ops import health
from custom_components.cave_heating import clock_watch
from custom_components.cave_heating.const import DOMAIN, ISSUE_CALENDAR_UNREAD, STORAGE_KEY
from custom_components.cave_heating.language import SETTING
from custom_components.cave_heating.unread import UNREAD_TOLD, Unread
from tests.cave_heating.fakes import FakeHome, config, room
from tests.cave_heating.test_clock_watch import Clocks
from tests.cave_heating.test_holiday_ha import (
    CALENDAR,
    END,
    LIVING,
    MIN,
    SENSOR,
    START,
    T0,
    FakeCalendar,
    Notes,
    add_calendar,
    event,
    restart,
    why,
)
from tests.cave_heating.test_holiday_ha import berlin as berlin
from tests.cave_heating.test_holiday_ha import (
    expected_lingering_timers as expected_lingering_timers,
)
from tests.cave_heating.test_holiday_ha import notes as notes

HOUR: Final = timedelta(hours=1)
DAY: Final = timedelta(days=1)
PUBLIC: Final = "calendar.public_holidays"
TOMORROW: Final = "switch.cave_day_off_tomorrow"
HOLIDAY_BLOCK: Final = {"holiday": {"calendar": CALENDAR, "title": "Holiday"}}
DAYS_OFF_BLOCK: Final = {"days_off": {"public_holidays": PUBLIC}}
# The block of the file, and which of ``calendars`` it names.
each_calendar = pytest.mark.parametrize(
    ("block", "part"), [(HOLIDAY_BLOCK, 0), (DAYS_OFF_BLOCK, 1)], ids=["holiday", "public"]
)


def heating(**blocks: Any) -> dict[str, Any]:
    return config(room("living_room", LIVING), timing={"debounce": 0}, **blocks)


async def calendars(hass: HomeAssistant) -> tuple[FakeCalendar, FakeCalendar]:
    """The holiday calendar with a holiday from tomorrow noon, and one of the public holidays
    whose only day is tomorrow."""
    holiday = await add_calendar(hass, event(START, END))
    public = FakeCalendar()
    public.entity_id = PUBLIC
    public.events = [event(START.date(), START.date() + DAY, "A public holiday")]
    await hass.data[DATA_COMPONENT].async_add_entities([public])
    await hass.async_block_till_done()
    return holiday, public


async def appears(hass: HomeAssistant, entity_id: str, *, fail: bool) -> None:
    """Home Assistant gets the calendar, a new one of that name."""
    calendar = FakeCalendar()
    calendar.entity_id = entity_id
    calendar.fail = fail
    await hass.data[DATA_COMPONENT].async_add_entities([calendar])
    await hass.async_block_till_done()


def notice(hass: HomeAssistant) -> str | None:
    """The calendars the repair notice names, None while there is none."""
    issue = ir.async_get(hass).async_get_issue(DOMAIN, ISSUE_CALENDAR_UNREAD)
    if issue is None:
        return None
    assert issue.translation_placeholders is not None
    assert set(issue.translation_placeholders) == {"calendars"}
    return issue.translation_placeholders["calendars"]


def raises(calendar: FakeCalendar) -> None:
    calendar.fail = True


def unavailable(calendar: FakeCalendar) -> None:
    calendar._attr_available = False
    calendar.async_write_ha_state()


# --- a day, and the next reading --------------------------------------------------------------


@pytest.mark.parametrize("fails", [raises, unavailable])
async def test_a_calendar_not_read_for_a_day_is_told_until_it_is_read(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    fails: Callable[[FakeCalendar], None],
) -> None:
    """By the heating's own timer, since nothing else happens in the home. The holiday goes on as
    last read although it was deleted, no phone gets a message, and the update's health check does
    not know the notice."""
    calendar, _ = await calendars(hass)
    await home.thermostat(LIVING, target=21.0)
    await home.start(heating(**HOLIDAY_BLOCK))
    await home.advance(freezer, 5 * MIN)
    calendar.events = []
    fails(calendar)
    await home.settle()
    await home.advance(freezer, DAY - MIN)
    assert notice(hass) is None
    await home.advance(freezer, 32 * MIN)
    told = notice(hass)
    assert told in {f"- {CALENDAR}, since about 2030-01-08 12:{minute}" for minute in ("05", "15")}
    assert why(home) == (8.0, "away", "holiday")
    assert dt_util.parse_datetime(home.state(SENSOR).attributes["end"]) == END
    await home.advance(freezer, 6 * HOUR)
    assert notice(hass) == told
    assert why(home) == (8.0, "away", "holiday")
    assert notes.calls == []
    assert ISSUE_CALENDAR_UNREAD not in health.refusals()[DOMAIN]
    assert health.MISSING[DOMAIN][0] != ISSUE_CALENDAR_UNREAD

    calendar.fail = False
    calendar._attr_available = True
    calendar.async_write_ha_state()
    await home.advance(freezer, 16 * MIN)
    assert notice(hass) is None
    assert why(home)[2] == "comfort"


async def test_the_public_holidays_stand_while_their_calendar_is_told(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """Its text names no day; its ID, which a diagnostics download holds, not even the calendar."""
    _, calendar = await calendars(hass)
    calendar.events = [event((START + DAY).date(), (START + 2 * DAY).date(), "A public holiday")]
    await home.thermostat(LIVING, target=21.0)
    await home.start(heating(**DAYS_OFF_BLOCK))
    raises(calendar)
    calendar.change()  # read at once
    await home.settle()
    await home.advance(freezer, DAY - 20 * MIN)
    assert notice(hass) is None
    await home.advance(freezer, 40 * MIN)
    said = f"- {PUBLIC}, since about 2030-01-08 12:00"
    assert notice(hass) == said
    assert home.state(TOMORROW).attributes["public_holiday"] is True, "as last read"
    issue = ir.async_get(hass).async_get_issue(DOMAIN, ISSUE_CALENDAR_UNREAD)
    assert issue is not None
    assert PUBLIC not in str(issue.to_json())
    assert notes.calls == []
    calendar.fail = False
    await home.advance(freezer, 16 * MIN)
    assert notice(hass) is None
    assert home.state(TOMORROW).attributes["public_holiday"] is False


async def test_a_calendar_read_now_and_then_is_not_told(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    calendar, _ = await calendars(hass)
    await home.thermostat(LIVING, target=21.0)
    await home.start(heating(**HOLIDAY_BLOCK))
    for _ in range(3):
        calendar.fail = True
        await home.advance(freezer, DAY - HOUR)
        calendar.fail = False
        await home.advance(freezer, 20 * MIN)
        assert notice(hass) is None


async def test_both_calendars_stand_in_one_notice_in_the_language_chosen(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """Each with its own time; the one that is read again leaves it."""
    holiday, public = await calendars(hass)
    await home.thermostat(LIVING, target=21.0)
    await home.start(heating(**HOLIDAY_BLOCK, **DAYS_OFF_BLOCK))
    raises(holiday)
    holiday.change()
    await home.advance(freezer, 2 * HOUR)
    raises(public)
    public.change()
    await home.settle()
    await home.advance(freezer, DAY - HOUR)
    holiday_line = f"- {CALENDAR}, since about 2030-01-08 12:00"
    assert notice(hass) == holiday_line, "the other one for an hour less than a day"
    await home.advance(freezer, 2 * HOUR)
    assert notice(hass) == (f"{holiday_line}\n- {PUBLIC}, since about 2030-01-08 14:00")
    hass.states.async_set(SETTING, "Deutsch")
    await home.settle()
    assert notice(hass) == (
        f"- {CALENDAR}, etwa seit 08.01.2030 12:00 Uhr\n- {PUBLIC}, etwa seit 08.01.2030 14:00 Uhr"
    )
    holiday.fail = False
    await home.advance(freezer, 16 * MIN)
    assert notice(hass) == f"- {PUBLIC}, etwa seit 08.01.2030 14:00 Uhr"


# --- a restart, the state file, the clock -----------------------------------------------------


@each_calendar
async def test_a_restart_does_not_begin_the_day_anew(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    block: dict[str, Any],
    part: int,
) -> None:
    """A nightly update restarts the server: without the kept moment nobody would ever be told."""
    calendar = (await calendars(hass))[part]
    await home.thermostat(LIVING, target=21.0)
    await home.start(heating(**block))
    raises(calendar)
    calendar.change()
    await home.settle()
    await home.advance(freezer, 15 * HOUR)
    await restart(hass, freezer, 5 * MIN)
    await home.advance(freezer, 8 * HOUR)
    assert notice(hass) is None
    await home.advance(freezer, 2 * HOUR)
    told = notice(hass)
    assert told is not None
    assert told.endswith("since about 2030-01-08 12:00")
    await restart(hass, freezer, 5 * MIN)
    await home.advance(freezer, MIN)
    assert notice(hass) == told

    calendar.fail = False
    await restart(hass, freezer, 5 * MIN)
    assert notice(hass) is None, "read at the start"


async def test_a_calendar_that_is_late_at_a_start_is_not_told(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """Its integration comes a few minutes after the heating, at every start of a week."""
    calendar, _ = await calendars(hass)
    unavailable(calendar)
    await home.thermostat(LIVING, target=21.0)
    await home.start(heating(**HOLIDAY_BLOCK))
    for _ in range(4):
        await home.advance(freezer, 20 * MIN)
        assert notice(hass) is None
        calendar._attr_available = True
        calendar.change()
        await home.advance(freezer, 2 * DAY)
        assert notice(hass) is None
        unavailable(calendar)
        await restart(hass, freezer, MIN)


def writes_of(home: FakeHome, monkeypatch: pytest.MonkeyPatch) -> list[None]:
    """Grows by one with every write of the state file that the heating asks for."""
    store = home.runtime()._store
    writes: list[None] = []
    saved = store.async_delay_save

    def save(*args: Any) -> None:
        writes.append(None)
        saved(*args)

    monkeypatch.setattr(store, "async_delay_save", save)
    return writes


async def test_the_state_file_is_written_once_it_lasts_an_hour_and_when_it_is_over(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    holiday, public = await calendars(hass)
    holiday.events = []
    await home.thermostat(LIVING, target=21.0)
    await home.start(heating(**HOLIDAY_BLOCK, **DAYS_OFF_BLOCK))
    await home.advance(freezer, 20 * MIN)
    writes = writes_of(home, monkeypatch)
    raises(holiday)
    raises(public)
    await home.advance(freezer, HOUR)
    assert len(writes) == 0
    await home.advance(freezer, 4 * HOUR)
    assert len(writes) == 2, "once for each calendar"
    data = hass_storage[STORAGE_KEY]["data"]
    since = dt_util.parse_datetime(data["holiday"]["unread_since"])
    assert since is not None
    assert timedelta(0) <= since - (T0 + 20 * MIN) <= 15 * MIN, "the first failed reading"
    assert data["days_off"]["unread_since"] == data["holiday"]["unread_since"]
    holiday.fail = public.fail = False
    await home.advance(freezer, 5 * HOUR)
    assert len(writes) == 4
    data = hass_storage[STORAGE_KEY]["data"]
    assert "unread_since" not in {**data["holiday"], **data["days_off"]}


async def test_calendars_that_come_and_go_do_not_write_the_state_file(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    both = await calendars(hass)
    both[0].events = []
    await home.thermostat(LIVING, target=21.0)
    await home.start(heating(**HOLIDAY_BLOCK, **DAYS_OFF_BLOCK))
    await home.advance(freezer, 20 * MIN)
    writes = writes_of(home, monkeypatch)
    holiday, days = home.runtime().holiday, home.runtime().days_off
    for _ in range(30):
        for calendar in both:
            unavailable(calendar)
        await home.advance(freezer, 5 * MIN)
        assert None not in (holiday.unread.since, days.unread.since), "read at once, and failed"
        for calendar in both:
            calendar._attr_available = True
            calendar.async_write_ha_state()
        await home.advance(freezer, 5 * MIN)
        assert (holiday.unread.since, days.unread.since) == (None, None)
    assert writes == []


@each_calendar
async def test_a_restart_in_the_first_hour_loses_no_more_than_that_hour(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    block: dict[str, Any],
    part: int,
) -> None:
    raises((await calendars(hass))[part])
    await home.thermostat(LIVING, target=21.0)
    await home.start(heating(**block))
    await home.advance(freezer, 50 * MIN)
    await restart(hass, freezer, 5 * MIN)
    await home.advance(freezer, DAY + 20 * MIN)
    told = notice(hass)
    assert told is not None
    assert told.endswith("since about 2030-01-08 12:55")


@each_calendar
async def test_what_was_kept_outlasts_starts_at_which_the_calendar_is_missing(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    block: dict[str, Any],
    part: int,
) -> None:
    """A calendar without an entry in the registry has no state until its integration runs. Two
    restarts, and no reading that failed between them."""
    calendar = (await calendars(hass))[part]
    raises(calendar)
    await home.thermostat(LIVING, target=21.0)
    await home.start(heating(**block))
    await home.advance(freezer, 2 * HOUR)
    await calendar.async_remove()
    for _ in range(2):
        await restart(hass, freezer, 5 * MIN)
        await home.advance(freezer, 20 * MIN)
    await appears(hass, calendar.entity_id, fail=True)
    await home.advance(freezer, 20 * HOUR)
    assert notice(hass) is None
    await home.advance(freezer, 2 * HOUR)
    told = notice(hass)
    assert told is not None
    assert told.endswith("since about 2030-01-08 12:00")


@each_calendar
async def test_what_was_kept_of_another_calendar_does_not_count_after_a_restart(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    block: dict[str, Any],
    part: int,
) -> None:
    """The file was changed while Home Assistant was stopped; the other calendar fails as well."""
    both = await calendars(hass)
    raises(both[0])
    raises(both[1])
    await home.thermostat(LIVING, target=21.0)
    entry = await home.start(heating(**block))
    await home.advance(freezer, 20 * HOUR)
    assert await hass.config_entries.async_unload(entry.entry_id)
    other = both[1 - part].entity_id
    changed = (
        {"days_off": {"public_holidays": other}}
        if part
        else {"holiday": {"calendar": other, "title": "Holiday"}}
    )
    await hass.async_add_executor_job(home.write_applied, heating(**changed))
    assert await hass.config_entries.async_setup(entry.entry_id)
    await home.settle()
    await home.advance(freezer, DAY - HOUR)
    assert notice(hass) is None
    await home.advance(freezer, 2 * HOUR)
    assert notice(hass) == f"- {other}, since about 2030-01-09 08:00"


@pytest.mark.parametrize("ahead", [timedelta(0), 13 * HOUR, 3 * DAY])
@each_calendar
async def test_a_clock_that_was_ahead_and_is_set_right_tells_neither_later_nor_a_wrong_time(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    monkeypatch: pytest.MonkeyPatch,
    ahead: timedelta,
    block: dict[str, Any],
    part: int,
) -> None:
    clocks = Clocks(hass, freezer)
    monkeypatch.setattr(clock_watch, "monotonic", lambda _hass: clocks.steady)
    freezer.move_to(T0 + ahead)
    calendar = (await calendars(hass))[part]
    raises(calendar)
    await home.thermostat(LIVING, target=21.0)
    await home.start(heating(**block))
    for _ in range(10):
        await clocks.pass_interval()
    await clocks.pass_interval(-ahead)
    await home.advance(freezer, DAY - 30 * MIN)
    assert notice(hass) is None
    await home.advance(freezer, 50 * MIN)
    told = notice(hass)
    assert told is not None
    assert told.endswith("since about 2030-01-08 12:00")


def test_a_kept_moment_that_lies_ahead_or_cannot_be_real_counts_as_none() -> None:
    now = datetime.fromisoformat("2030-01-08T12:00:00+01:00")
    for kept in ("2030-01-09T12:00:00+01:00", "0001-01-01T00:00:00+00:00", "2030-01-01", 5, None):
        unread = Unread()
        unread.restore(kept)
        assert unread.told() is None, "nothing has failed since the start"
        unread.failed(now)
        assert unread.since == now, kept
        unread.failed(now + UNREAD_TOLD)
        assert unread.told() == now


# --- the file, and the other notices about a calendar ------------------------------------------


@pytest.mark.parametrize(
    "without",
    [
        {},
        {"holiday": {}, "days_off": {}},
        {
            "holiday": {"calendar": "calendar.another", "title": "Holiday"},
            "days_off": {"public_holidays": "calendar.a_third"},
        },
    ],
    ids=["no block", "no calendar", "another calendar"],
)
async def test_a_calendar_the_file_no_longer_names_is_not_told(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    without: dict[str, Any],
) -> None:
    """Named again, it is given a day again; another title is the same calendar."""
    for calendar in await calendars(hass):
        raises(calendar)
    home.set("calendar.another", "off")  # they exist, but nobody can ask them
    home.set("calendar.a_third", "off")
    both = heating(**HOLIDAY_BLOCK, **DAYS_OFF_BLOCK)
    await home.thermostat(LIVING, target=21.0)
    await home.start(both)
    await home.advance(freezer, DAY + 20 * MIN)
    told = notice(hass)
    assert told is not None
    assert told.count("\n") == 1
    renamed = {**both, "holiday": {"calendar": CALENDAR, "title": "Trip"}}
    await home.reload(renamed)
    assert notice(hass) == told
    await home.reload(heating(**without))
    assert notice(hass) is None
    await home.advance(freezer, HOUR)
    assert notice(hass) is None
    await home.reload(both)
    await home.advance(freezer, DAY - HOUR)
    assert notice(hass) is None


async def test_a_calendar_that_does_not_exist_has_its_own_notice_only(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    await home.thermostat(LIVING, target=21.0)
    await home.start(heating(**HOLIDAY_BLOCK, **DAYS_OFF_BLOCK))
    await home.advance(freezer, DAY + HOUR)
    issues = ir.async_get(hass)
    assert issues.async_get_issue(DOMAIN, f"missing_calendar_{CALENDAR}") is not None
    assert issues.async_get_issue(DOMAIN, "missing_public_holidays") is not None
    assert notice(hass) is None


@each_calendar
@pytest.mark.parametrize("fail", [False, True])
async def test_the_time_a_calendar_was_missing_does_not_count(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    monkeypatch: pytest.MonkeyPatch,
    block: dict[str, Any],
    part: int,
    fail: bool,
) -> None:
    """Missing for two days, then there: the notice does not come up even for a moment, and one
    that cannot be read is given its day from then on."""
    raised: list[str] = []
    created = ir.async_create_issue

    def create(hass: HomeAssistant, domain: str, issue_id: str, **kwargs: Any) -> None:
        raised.append(issue_id)
        created(hass, domain, issue_id, **kwargs)

    monkeypatch.setattr(ir, "async_create_issue", create)
    calendar = (await calendars(hass))[part]
    await calendar.async_remove()
    await home.thermostat(LIVING, target=21.0)
    await home.start(heating(**block))
    await home.advance(freezer, 2 * DAY)
    assert raised, "it is told that it does not exist"
    await appears(hass, calendar.entity_id, fail=fail)
    await home.advance(freezer, DAY - 20 * MIN)
    assert ISSUE_CALENDAR_UNREAD not in raised
    await home.advance(freezer, 40 * MIN)
    said = f"- {calendar.entity_id}, since about 2030-01-10 12:00"
    assert notice(hass) == (said if fail else None)


@each_calendar
async def test_a_told_calendar_that_goes_missing_is_told_as_missing(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    block: dict[str, Any],
    part: int,
) -> None:
    calendar = (await calendars(hass))[part]
    raises(calendar)
    await home.thermostat(LIVING, target=21.0)
    await home.start(heating(**block))
    await home.advance(freezer, DAY + 20 * MIN)
    told = notice(hass)
    assert told is not None
    await calendar.async_remove()
    await home.settle()
    assert notice(hass) is None
    await appears(hass, calendar.entity_id, fail=True)
    assert notice(hass) == told


async def test_a_late_answer_of_the_calendar_before_counts_for_nothing(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """It was asked before the file named another one: neither its holiday nor its failure is the
    new one's."""
    old, _ = await calendars(hass)
    await home.thermostat(LIVING, target=21.0)
    await home.start(heating(holiday={"calendar": PUBLIC, "title": "Trip"}))
    old.events = [event(START, END, "Trip")]
    feature = home.runtime()._holiday
    asked = len(old.asked)
    await feature._read_calendar(CALENDAR, dt_util.utcnow())
    assert len(old.asked) == asked + 1, "it was asked and answered"
    assert home.state(SENSOR).state == "off"
    raises(old)
    await feature._read_calendar(CALENDAR, dt_util.utcnow())
    assert feature.instance.unread.since is None


async def test_a_calendar_of_the_working_days_is_not_told(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """It is not read on purpose, and has a notice that says so."""
    _, calendar = await calendars(hass)
    raises(calendar)
    await home.thermostat(LIVING, target=21.0)
    await home.start(heating(**DAYS_OFF_BLOCK))
    await home.advance(freezer, DAY + 20 * MIN)
    assert notice(hass) is not None
    await calendar.async_remove()
    er.async_get(hass).async_get_or_create(
        "calendar", "workday", "one", suggested_object_id="public_holidays"
    )
    home.set(PUBLIC, "on")
    await home.advance(freezer, 20 * MIN)
    assert ir.async_get(hass).async_get_issue(DOMAIN, "calendar_of_workdays") is not None
    assert notice(hass) is None
