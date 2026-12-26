"""Public holidays and days off without Home Assistant (work package 111, concept section 5.20):
the block of ``heating.yaml``, which dates follow the Sunday (DO2), what such a date does (DO3,
DO4), the switches (DO5), what is not known (DO6) and the state file (DO7). Every date is
synthetic, in 2030, in Europe/Berlin.

``helper`` below works out what a schedule helper itself says, by its weekdays alone, so that the
answers can be compared with it at every minute.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from custom_components.cave_heating.days_off import (
    DAY_OFF_TODAY,
    DAY_OFF_TOMORROW,
    DaysOff,
    DaysOffConfig,
    Shown,
    day_plan,
    public_days,
    week_periods,
)
from custom_components.cave_heating.schema import ConfigError, parse
from custom_components.cave_heating.week import WEEKDAYS, Week

ZONE = ZoneInfo("Europe/Berlin")
MIN = timedelta(minutes=1)
DAY = timedelta(days=1)
HELPER, CALENDAR = "schedule.living_room", "calendar.public_holidays"
# 8 January 2030 is a Tuesday.
TUESDAY, WEDNESDAY, THURSDAY = date(2030, 1, 8), date(2030, 1, 9), date(2030, 1, 10)
WORK, SATURDAY, SUNDAY = ["06:00-08:00", "17:00-22:00"], ["08:00-23:00"], ["09:00-21:00"]


def week(**days: list[str]) -> Week:
    """Weekdays from 06:00 to 08:00 and 17:00 to 22:00, the weekend later, ``days`` replaced."""
    made: Week = {day: list(WORK) for day in WEEKDAYS}
    made |= {"saturday": list(SATURDAY), "sunday": list(SUNDAY)}
    return made | days


def at(day: date, clock: str) -> datetime:
    """A time of a date in Berlin, in UTC as the controller has it."""
    hour, minute = clock.split(":")
    return datetime(day.year, day.month, day.day, int(hour), int(minute), tzinfo=ZONE).astimezone(
        UTC
    )


def helper(plan: Week, now: datetime) -> tuple[str, datetime | None]:
    """The state and the next change of a schedule helper with this week."""
    own = DaysOff(DaysOffConfig(), ZONE)
    own.set_week(HELPER, plan)
    today = own.today(now)
    spans = own._spans(own._periods[HELPER], today)
    on = any(start <= now < end for start, end in spans)
    return ("on" if on else "off"), own._next(spans, now, on)


def days_off(
    plan: Week | None = None, public: set[date] | None = None, chosen: set[date] | None = None
) -> DaysOff:
    made = DaysOff(DaysOffConfig(CALENDAR), ZONE, chosen=set(chosen or ()))
    made.public = None if public is None else frozenset(public)
    made.set_week(HELPER, plan or week())
    return made


def shown(days: DaysOff, now: datetime) -> tuple[bool, datetime | None, bool]:
    """What counts at ``now``: on, the next change, and whether it is the helper's own word."""
    state, next_event = helper(days.weeks[HELPER], now)
    answer = days.schedule(HELPER, state, next_event, now)
    if answer is None:
        return state == "on", next_event, True
    return answer.on, answer.next_event, False


def on_between(days: DaysOff, day: date, until: date | None = None) -> list[str]:
    """When a date is on, minute by minute, as ``HH:MM-HH:MM``."""
    now, end = at(day, "00:00"), at((until or day) + DAY, "00:00")
    found: list[tuple[datetime, datetime]] = []
    while now < end:
        if shown(days, now)[0]:
            if found and found[-1][1] == now:
                found[-1] = (found[-1][0], now + MIN)
            else:
                found.append((now, now + MIN))
        now += MIN
    return [
        f"{start.astimezone(ZONE):%H:%M}-{stop.astimezone(ZONE):%H:%M}" for start, stop in found
    ]


# --- which days (DO2) ----------------------------------------------------------------------------


def test_a_public_holiday_on_a_wednesday_is_the_rooms_sunday_and_no_other_day_changes() -> None:
    days = days_off(public={WEDNESDAY})
    work = ["06:00-08:00", "17:00-22:00"]
    assert on_between(days, TUESDAY) == work
    assert on_between(days, WEDNESDAY) == ["09:00-21:00"]
    assert on_between(days, THURSDAY) == work
    assert on_between(days, THURSDAY + DAY) == work


@pytest.mark.parametrize("day", [date(2030, 1, 12), date(2030, 1, 13)])
def test_a_public_holiday_at_the_weekend_changes_nothing(day: date) -> None:
    days = days_off(public={day})
    assert not days.follows_sunday(day)
    for minute in range(0, 24 * 60, 30):
        assert shown(days, at(day, "00:00") + minute * MIN)[2], "the helper's own word"


def test_a_saturday_chosen_by_hand_is_the_sunday_and_a_sunday_stays_itself() -> None:
    saturday = date(2030, 1, 12)
    days = days_off(chosen={saturday, saturday + DAY})
    assert on_between(days, saturday) == ["09:00-21:00"]
    assert not days.follows_sunday(saturday + DAY)
    assert on_between(days, saturday + DAY) == ["09:00-21:00"]


def test_without_a_day_off_the_helper_is_always_right() -> None:
    days = days_off(public=set())
    now = at(TUESDAY, "00:00")
    for _ in range(8 * 48):
        assert shown(days, now)[2]
        now += 30 * MIN


# --- the next change (DO4), which the pre-heat starts for -----------------------------------------


def test_the_evening_before_the_next_change_is_the_sundays_first() -> None:
    days = days_off(public={WEDNESDAY})
    on, next_event, own = shown(days, at(TUESDAY, "22:30"))
    assert (on, next_event, own) == (False, at(WEDNESDAY, "09:00"), False)


def test_before_the_last_change_of_the_day_before_the_helper_stands() -> None:
    days = days_off(public={WEDNESDAY})
    assert shown(days, at(TUESDAY, "21:59")) == (True, at(TUESDAY, "22:00"), True)


def test_at_the_end_of_the_day_off_the_next_change_is_the_weekdays() -> None:
    days = days_off(public={WEDNESDAY})
    assert shown(days, at(WEDNESDAY, "21:30"))[:2] == (False, at(THURSDAY, "06:00"))


def test_a_change_days_ahead_is_not_taken_from_a_day_off() -> None:
    """A room heated on Thursdays only, a public holiday on Thursday, no Sunday."""
    days = days_off({day: [] for day in WEEKDAYS} | {"thursday": ["10:00-12:00"]}, {THURSDAY})
    assert shown(days, at(TUESDAY, "12:00"))[:2] == (False, at(THURSDAY + 7 * DAY, "10:00"))


def test_a_day_off_before_the_helpers_next_change_brings_it_forward() -> None:
    """A room heated on Fridays and Sundays only, a public holiday on Wednesday."""
    plan: Week = {day: [] for day in WEEKDAYS}
    plan |= {"friday": ["10:00-12:00"], "sunday": ["09:00-21:00"]}
    days = days_off(plan, {WEDNESDAY})
    assert shown(days, at(TUESDAY, "12:00"))[:2] == (False, at(WEDNESDAY, "09:00"))


# --- periods over midnight (DO3) ------------------------------------------------------------------


def test_what_runs_on_from_the_evening_before_runs_into_the_day_off() -> None:
    plan = week(tuesday=["17:00-24:00"], wednesday=["00:00-01:30", "06:00-08:00"])
    days = days_off(plan, {WEDNESDAY})
    assert on_between(days, TUESDAY, WEDNESDAY) == ["17:00-01:30", "09:00-21:00"]


def test_the_saturday_nights_tail_is_not_the_day_offs() -> None:
    plan = week(saturday=["08:00-24:00"], sunday=["00:00-02:00", "09:00-21:00"])
    assert on_between(days_off(plan, {WEDNESDAY}), WEDNESDAY) == ["09:00-21:00"]


def test_the_sunday_evenings_tail_runs_into_the_day_after_and_the_weekdays_does_not() -> None:
    plan = week(
        sunday=["09:00-24:00"],
        monday=["00:00-00:45", "06:00-08:00"],
        wednesday=["17:00-24:00"],
        thursday=["00:00-03:00", "06:00-08:00"],
    )
    days = days_off(plan, {WEDNESDAY})
    assert on_between(days, WEDNESDAY, THURSDAY) == ["09:00-00:45", "06:00-08:00"]


def test_a_period_that_begins_after_midnight_belongs_to_its_own_day() -> None:
    plan = week(sunday=["00:30-02:00", "09:00-21:00"], wednesday=["01:00-02:00"])
    assert on_between(days_off(plan, {WEDNESDAY}), WEDNESDAY) == ["00:30-02:00", "09:00-21:00"]


def test_a_period_from_midnight_without_an_evening_before_it_is_the_days_own() -> None:
    plan = week(sunday=["00:00-02:00"])  # the Saturday ends at 23:00
    assert on_between(days_off(plan, {WEDNESDAY}), WEDNESDAY) == ["00:00-02:00"]


def test_a_sunday_that_is_on_throughout_is_never_cold_by_day() -> None:
    plan = week(saturday=["08:00-24:00"], sunday=["00:00-24:00"], monday=["06:00-08:00"])
    days = days_off(plan, {WEDNESDAY})
    assert on_between(days, WEDNESDAY, THURSDAY) == ["04:00-00:00", "06:00-08:00", "17:00-22:00"]


def test_an_evening_that_runs_on_all_day_ends_at_four() -> None:
    """So does the Wednesday's own, which is no part of the Thursday after a day off."""
    plan = week(tuesday=["17:00-24:00"], wednesday=["00:00-24:00"], thursday=["00:00-08:00"])
    days = days_off(plan, {WEDNESDAY})
    assert on_between(days, TUESDAY, THURSDAY) == [*("17:00-04:00", "09:00-21:00", "04:00-08:00")]


def test_two_days_off_in_a_row() -> None:
    plan = week(sunday=["09:00-24:00"], monday=["00:00-01:00"])
    days = days_off(plan, {WEDNESDAY}, {THURSDAY})
    assert on_between(days, WEDNESDAY, THURSDAY) == ["09:00-01:00", "09:00-00:00"]
    assert on_between(days, THURSDAY + DAY)[0] == "00:00-01:00"


def test_a_monday_off_goes_on_from_the_sunday_itself() -> None:
    monday = date(2030, 1, 14)
    plan = week(sunday=["09:00-24:00"], monday=["00:00-01:00", "06:00-08:00"])
    days = days_off(plan, {monday})
    assert on_between(days, monday, monday + DAY) == [
        *("00:00-01:00", "09:00-01:00", "06:00-08:00", "17:00-22:00")
    ]


def test_every_ordinary_pair_of_days_is_the_week_as_it_stands() -> None:
    periods = week_periods(week(monday=["00:00-24:00"], tuesday=["00:00-06:00"]))
    for day in range(7):
        assert day_plan(periods, day, (day - 1) % 7) == periods[day]


@pytest.mark.parametrize(
    ("day", "hours"),
    [(date(2030, 4, 1), 23), (date(2030, 10, 28), 25)],  # the Mondays after the clocks change
)
def test_days_off_beside_the_days_of_23_and_25_hours(day: date, hours: int) -> None:
    sunday = day - DAY
    assert at(day, "00:00") - at(sunday, "00:00") == timedelta(hours=hours)
    saturday = sunday - DAY
    days = days_off(public={day}, chosen={saturday})
    assert on_between(days, saturday, day) == ["09:00-21:00"] * 3
    assert shown(days, at(saturday, "21:30"))[:2] == (False, at(sunday, "09:00"))
    assert at(sunday, "00:00") in days.moments(at(saturday, "21:30"))
    assert days.moments(at(sunday, "21:30"))[0] == at(day, "00:00"), "no hour early or late"


# --- the switches (DO5) ---------------------------------------------------------------------------


def switches(days: DaysOff, now: datetime) -> tuple[bool, bool]:
    return days.is_chosen(0, now), days.is_chosen(1, now)


def test_tomorrow_is_today_after_midnight_and_over_a_day_later() -> None:
    days = days_off()
    days.choose(1, True, at(TUESDAY, "23:59"))
    assert switches(days, at(TUESDAY, "23:59")) == (False, True)
    assert switches(days, at(WEDNESDAY, "00:00")) == (True, False)
    assert switches(days, at(WEDNESDAY, "23:59")) == (True, False)
    assert switches(days, at(THURSDAY, "00:00")) == (False, False)
    assert days.follows_sunday(WEDNESDAY)
    assert not days.follows_sunday(TUESDAY)
    assert not days.follows_sunday(THURSDAY)


def test_pressed_just_after_midnight_tomorrow_is_the_day_after() -> None:
    days = days_off()
    days.choose(1, True, at(WEDNESDAY, "00:01"))
    assert days.chosen == {THURSDAY}


def test_switched_off_the_day_is_ordinary_and_the_other_one_stays() -> None:
    days = days_off(chosen={TUESDAY, WEDNESDAY})
    days.choose(1, False, at(TUESDAY, "12:00"))
    assert days.chosen == {TUESDAY}
    days.choose(0, False, at(TUESDAY, "12:00"))
    assert days.chosen == set()


def test_a_public_holiday_cannot_be_switched_off() -> None:
    days = days_off(public={WEDNESDAY})
    days.choose(1, False, at(TUESDAY, "12:00"))
    assert days.follows_sunday(WEDNESDAY)
    assert not days.is_chosen(1, at(TUESDAY, "12:00")), "and it does not show as chosen"


def test_dates_that_are_over_or_far_ahead_are_dropped() -> None:
    days = days_off(
        public={TUESDAY - DAY, TUESDAY, WEDNESDAY, THURSDAY + 9 * DAY},
        chosen={TUESDAY - DAY, TUESDAY, WEDNESDAY, THURSDAY, date(2031, 1, 8)},
    )
    days.tidy(at(WEDNESDAY, "00:00"))
    assert days.chosen == {TUESDAY, WEDNESDAY, THURSDAY}
    assert days.public == {TUESDAY, WEDNESDAY, THURSDAY + 9 * DAY}


def test_the_controller_is_woken_at_midnight_and_at_a_day_offs_changes() -> None:
    days = days_off(public={WEDNESDAY})
    assert days.moments(at(TUESDAY, "12:00")) == [at(WEDNESDAY, "00:00")]
    assert days.moments(at(WEDNESDAY, "00:00")) == [at(THURSDAY, "00:00"), at(WEDNESDAY, "09:00")]
    assert at(WEDNESDAY, "21:00") in days.moments(at(WEDNESDAY, "09:00"))
    assert at(THURSDAY, "06:00") in days.moments(at(THURSDAY, "00:00"))
    assert days.moments(at(THURSDAY + DAY, "00:00")) == [at(THURSDAY + 2 * DAY, "00:00")]


# --- what is not known (DO6) ----------------------------------------------------------------------


@pytest.mark.parametrize("state", [None, "unavailable", "unknown", ""])
def test_a_helper_without_a_state_is_left_as_it_is(state: str | None) -> None:
    now = at(WEDNESDAY, "07:00")
    assert days_off(public={WEDNESDAY}).schedule(HELPER, state, None, now) is None


def test_a_helper_whose_week_was_never_read_is_left_as_it_is() -> None:
    now = at(WEDNESDAY, "07:00")
    assert days_off(public={WEDNESDAY}).schedule("schedule.new", "on", None, now) is None


def test_a_calendar_never_read_is_no_day_off_and_says_so() -> None:
    days = days_off()
    assert days.is_public(WEDNESDAY) is None
    assert not days.follows_sunday(WEDNESDAY)


def test_an_empty_week_is_off_without_a_next_change() -> None:
    days = days_off({day: [] for day in WEEKDAYS}, {WEDNESDAY})
    assert days.schedule(HELPER, "off", None, at(WEDNESDAY, "07:00")) == Shown(False, None)


def test_a_changed_or_removed_calendar_and_helper_are_forgotten() -> None:
    days = days_off(public={WEDNESDAY})
    days.configure(DaysOffConfig(CALENDAR), {HELPER})
    assert days.public == {WEDNESDAY}
    days.configure(DaysOffConfig("calendar.other"), set())
    assert days.public is None
    assert days.weeks == {}
    assert days.schedule(HELPER, "on", None, at(WEDNESDAY, "07:00")) is None


# --- the calendar's answer (DO1) ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("event", "found"),
    [
        ({"start": "2030-01-09", "end": "2030-01-10"}, {WEDNESDAY}),
        ({"start": "2030-01-09", "end": "2030-01-11"}, {WEDNESDAY, THURSDAY}),
        ({"start": "2030-01-09", "end": "2030-01-09"}, {WEDNESDAY}),
        ({"start": "2030-01-09"}, {WEDNESDAY}),
        ({"start": date(2030, 1, 9), "end": date(2030, 1, 10)}, {WEDNESDAY}),
        ({"start": "2030-01-09T00:00:00+01:00", "end": "2030-01-10T00:00:00+01:00"}, set()),
        ({"start": datetime(2030, 1, 9, tzinfo=UTC)}, set()),
        ({"start": "2030-13-45"}, set()),
        ({"start": 5}, set()),
        ({}, set()),
        ("nonsense", set()),
    ],
)
def test_the_all_day_events_are_the_public_holidays(event: Any, found: set[date]) -> None:
    assert public_days([event]) == found


@pytest.mark.parametrize("answer", [None, {}, "events"])
def test_an_answer_that_is_no_list_says_nothing(answer: object) -> None:
    assert public_days(answer) is None


def test_an_event_without_an_end_in_sight_is_bounded() -> None:
    found = public_days([{"start": "2030-01-09", "end": "2999-01-01"}])
    assert found is not None
    assert len(found) == 366


# --- the state file (DO7) -------------------------------------------------------------------------


def restored(data: dict[str, Any], calendar: str | None = CALENDAR) -> DaysOff:
    days = DaysOff(DaysOffConfig(calendar), ZONE)
    days.restore(data)
    return days


def test_what_is_stored_is_read_back() -> None:
    days = days_off(week(sunday=["00:00-24:00"]), {WEDNESDAY}, {THURSDAY})
    stored = json.loads(json.dumps(days.to_dict()))
    back = restored(stored)
    assert (back.chosen, back.public, back.weeks) == (days.chosen, days.public, days.weeks)
    assert on_between(back, WEDNESDAY) == on_between(days, WEDNESDAY)


def test_the_public_holidays_of_another_calendar_are_not_read_back() -> None:
    stored = days_off(public={WEDNESDAY}, chosen={THURSDAY}).to_dict()
    assert restored(stored, "calendar.other").public is None
    assert restored(stored, None).public is None
    assert restored(stored, None).chosen == {THURSDAY}


def test_damaged_parts_are_left_out_one_at_a_time() -> None:
    good = week()
    back = restored(
        {
            "chosen": ["2030-01-09", "yesterday", 7, None, "9999-99-99", "0001-01-01"],
            "calendar": CALENDAR,
            "public": ["2030-01-10", {}],
            "weeks": {
                HELPER: good,
                "schedule.short": {"monday": []},
                "schedule.odd": good | {"friday": ["06:00"]},
                "schedule.late": good | {"friday": ["06:00-25:00"]},
                "schedule.words": good | {"friday": ["six-eight"]},
                "schedule.turned": good | {"friday": ["08:00-06:00"]},
                "schedule.number": good | {"friday": [6]},
                "schedule.none": None,
            },
        }
    )
    assert back.chosen == {WEDNESDAY}
    assert back.public == {THURSDAY}
    assert back.weeks == {HELPER: good}


@pytest.mark.parametrize("part", ["chosen", "public", "weeks"])
@pytest.mark.parametrize("value", [None, 5, "text", [], {}])
def test_a_part_of_another_kind_is_as_if_it_were_not_there(part: str, value: Any) -> None:
    stored = days_off(public={WEDNESDAY}, chosen={THURSDAY}).to_dict() | {part: value}
    back = restored(stored)
    assert not getattr(back, part)


# --- the block of heating.yaml --------------------------------------------------------------------


def parsed(block: Any, **more: Any) -> DaysOffConfig | None:
    return parse({"version": 1, "days_off": block, **more}).days_off


def errors(block: Any, **more: Any) -> list[str]:
    with pytest.raises(ConfigError) as refused:
        parsed(block, **more)
    return refused.value.errors


def test_the_block_is_optional_and_may_be_empty() -> None:
    assert parse({"version": 1}).days_off is None
    assert parsed(None) is None
    assert parsed({}) == DaysOffConfig(None)
    assert parsed({"public_holidays": CALENDAR}) == DaysOffConfig(CALENDAR)
    assert parsed(
        {"public_holidays": CALENDAR}, holiday={"calendar": "calendar.trips", "title": "Trip"}
    )


@pytest.mark.parametrize(
    ("block", "more", "said"),
    [
        ([], {}, 'Field "days_off": must be a mapping'),
        ({"country": "XX"}, {}, 'Field "days_off.country": is not a known field'),
        ({"public_holidays": "binary_sensor.workday"}, {}, "domain calendar"),
        ({"public_holidays": 5}, {}, 'Field "days_off.public_holidays"'),
        (
            {"public_holidays": CALENDAR},
            {"holiday": {"calendar": CALENDAR, "title": "Trip"}},
            "holiday.calendar",
        ),
    ],
)
def test_what_the_block_refuses(block: Any, more: dict[str, Any], said: str) -> None:
    (error,) = errors(block, **more)
    assert said in error


def test_the_switches_names() -> None:
    assert (DAY_OFF_TODAY, DAY_OFF_TOMORROW) == ("day_off_today", "day_off_tomorrow")
