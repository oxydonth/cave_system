"""The earlier beginning of a holiday's warm-up (work package 107; H3 and H10 of concept section
5.11), without Home Assistant: when a room asks for it by what the pre-heat has learnt of it
(``Preheat.begins_for``), and what the holiday makes of it (``Holiday.needs``). Every date is
synthetic.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from custom_components.cave_heating.holiday import (
    CLOCK_SLACK,
    DEFAULT_WARMUP_LEAD,
    EARLIEST,
    Holiday,
    HolidayConfig,
    Phase,
    Source,
    Span,
)
from custom_components.cave_heating.logic import HolidayTarget
from custom_components.cave_heating.preheat import (
    Basis,
    Doubt,
    NoHeat,
    Preheat,
    PreheatConfig,
    Result,
    RoomSetup,
)
from tests.cave_heating.preheat_helpers import made

ZONE = ZoneInfo("Europe/Berlin")
START = datetime(2030, 1, 10, 9, 0, tzinfo=ZONE)
END = datetime(2030, 1, 20, 15, 0, tzinfo=ZONE)
LEAD_FROM = END - DEFAULT_WARMUP_LEAD
OVER = END + timedelta(hours=2)
MIN, HOUR = timedelta(minutes=1), timedelta(hours=1)
HOLIDAY, WARMUP = HolidayTarget(8.0), HolidayTarget(None)
COMFORT = 21.0


# --- What a room asks for (P7, P2) ----------------------------------------------------------------


def learnt(rates: list[float] | None = None, **config: Any) -> Preheat:
    """One room that has learnt 20 minutes per kelvin from 8 warm-ups."""
    wanted = PreheatConfig(**config)
    preheat = Preheat(wanted, ZONE)
    preheat.configure(wanted, {"living": RoomSetup("Living", Basis.ROOM_SENSOR, True, ("s",))})
    room = preheat.rooms["living"]
    for index, rate in enumerate(rates or [20.0] * 8):
        room.samples.append(made(START - timedelta(days=20 - index), rate))
        room.history.append(Result.SAMPLE)
    room.revision += 1
    return preheat


def asked(
    preheat: Preheat,
    temperature: float | None = 12.0,
    *,
    until: datetime = END,
    basis: Basis | None = Basis.ROOM_SENSOR,
    comfort: float = COMFORT,
) -> timedelta | None:
    """How long before ``until`` the room must begin."""
    begins = preheat.begins_for(
        "living", until - 2 * HOUR, until, temperature, basis, comfort, EARLIEST
    )
    return None if begins is None else until - begins


def test_a_cold_room_asks_for_its_rate_times_the_kelvin_missing() -> None:
    """From 12 to 20.8 °C (the reach threshold): 8.8 K of 20 minutes, 15 of dead time and 10 of
    margin are 201 minutes, in whole steps of 5: 205. A warmer room asks for less."""
    preheat = learnt()
    assert asked(preheat) == timedelta(minutes=205)
    assert asked(preheat, 16.0) == timedelta(minutes=125)
    assert asked(preheat, comfort=18.0) == timedelta(minutes=145), "its own comfort temperature"


def test_the_switch_of_the_pre_heat_does_not_matter() -> None:
    preheat = learnt()
    preheat.set_switch(False)
    off = asked(preheat)
    preheat.set_switch(True)
    assert off == asked(preheat) == timedelta(minutes=205)


def test_a_room_asks_for_at_most_twelve_hours() -> None:
    assert asked(learnt([200.0] * 8)) == EARLIEST == timedelta(hours=12)


def test_a_room_that_has_learnt_nothing_usable_asks_for_nothing() -> None:
    assert asked(learnt([20.0] * 7)) is None, "seven warm-ups are too few"
    for doubt in Doubt:
        preheat = learnt()
        preheat.rooms["living"].doubt = doubt
        assert asked(preheat) is None, doubt
    preheat = learnt()
    assert (
        preheat.begins_for("attic", START, END, 12.0, Basis.ROOM_SENSOR, COMFORT, EARLIEST) is None
    )


def test_a_room_of_unknown_temperature_or_a_warm_one_asks_for_nothing() -> None:
    preheat = learnt()
    assert asked(preheat, None, basis=None) is None
    assert asked(preheat, basis=Basis.THERMOSTATS) is None, "not what it has learnt on"
    assert asked(preheat, 20.8) is None
    assert asked(preheat, 20.7) is not None


def test_the_no_heat_time_that_lies_in_between_is_added() -> None:
    """The room's radiators give no heat from 22:00 to 05:00. For a return at 07:00, 120 of its
    205 minutes fit after 05:00 and the other 85 lie before 22:00: it begins at 20:35. A return
    at 15:00 has no such time in between."""
    preheat = learnt()
    day = START.date()
    preheat.rooms["living"].own = NoHeat(22 * 60, 5 * 60, day, day)
    morning = END.replace(hour=7)
    begins = preheat.begins_for(
        "living", morning - 3 * HOUR, morning, 12.0, Basis.ROOM_SENSOR, COMFORT, EARLIEST
    )
    assert begins is not None
    assert begins.astimezone(ZONE) == (morning - timedelta(days=1)).replace(hour=20, minute=35)
    assert asked(preheat) == timedelta(minutes=205)


def test_the_time_outside_heat_hours_is_added() -> None:
    preheat = learnt(heat_hours=(5 * 60, 23 * 60))
    morning = END.replace(hour=7)
    assert asked(preheat, until=morning) == timedelta(minutes=205) + 6 * HOUR
    assert asked(preheat) == timedelta(minutes=205)


# --- What the holiday makes of it (H3) ------------------------------------------------------------


class Asked:
    """Stands in for the rooms: a lead they need now, or None."""

    def __init__(self, lead: timedelta | None) -> None:
        self.lead = lead
        self.ends: list[datetime] = []

    def __call__(self, end: datetime, now: datetime) -> datetime | None:
        self.ends.append(end)
        return None if self.lead is None else end - self.lead


def armed(lead: timedelta | None) -> tuple[Holiday, Asked]:
    """The dashboard's holiday from START to END, whose rooms need ``lead``."""
    holiday = Holiday(HolidayConfig(), ZONE)
    holiday.needs = asked = Asked(lead)
    holiday.set_start(START)
    holiday.set_end(END)
    holiday.arm(True, START - timedelta(days=3))
    holiday.step(START, home=False)
    return holiday, asked


def test_rooms_that_need_longer_begin_the_warmup_earlier_and_it_is_told_once() -> None:
    holiday, _asked = armed(9 * HOUR)
    begins = END - 9 * HOUR
    assert holiday.next_deadline(begins - HOUR) == begins
    assert holiday.step(begins - MIN, home=False) == []
    assert holiday.target(begins - MIN) == HOLIDAY
    assert len(holiday.step(begins, home=False)) == 1
    assert holiday.target(begins) == WARMUP
    shown = holiday.shown(begins)
    assert shown is not None
    assert shown.phase is Phase.WARMUP
    assert holiday.warmup_from(shown.span) == begins
    assert holiday.step(LEAD_FROM, home=False) == []
    assert holiday.step(OVER, home=False) == []
    assert holiday.target(OVER) is None


@pytest.mark.parametrize("lead", [None, 3 * HOUR, 7 * HOUR])
def test_rooms_that_need_no_longer_begin_exactly_at_the_lead(lead: timedelta | None) -> None:
    """H3: the lead is the latest beginning, and warm rooms never put it off."""
    holiday, _asked = armed(lead)
    holiday.step(LEAD_FROM - MIN, home=False)
    assert holiday.target(LEAD_FROM - MIN) == HOLIDAY
    assert holiday.next_deadline(LEAD_FROM - MIN) == LEAD_FROM
    holiday.step(LEAD_FROM, home=False)
    assert holiday.target(LEAD_FROM) == WARMUP


def test_the_rooms_begin_it_at_most_twelve_hours_before_the_end() -> None:
    """One wrong model does not heat for days: until then the rooms are not even asked."""
    holiday, asked = armed(timedelta(days=5))
    earliest = END - EARLIEST
    assert holiday.next_deadline(START + timedelta(days=1)) == earliest
    holiday.step(earliest - MIN, home=False)
    assert asked.ends == []
    assert holiday.target(earliest - MIN) == HOLIDAY
    holiday.step(earliest, home=False)
    assert holiday.target(earliest) == WARMUP
    assert set(asked.ends) == {END}


def test_a_longer_lead_set_by_hand_stays_as_set() -> None:
    holiday, _asked = armed(9 * HOUR)
    holiday.warmup_lead = 20 * HOUR
    holiday.step(END - 20 * HOUR - MIN, home=False)
    assert holiday.target(END - 20 * HOUR - MIN) == HOLIDAY
    holiday.step(END - 20 * HOUR, home=False)
    assert holiday.target(END - 20 * HOUR) == WARMUP


def test_never_before_the_holidays_start_nor_without_the_warmup() -> None:
    holiday, _asked = armed(9 * HOUR)
    holiday.set_start(END - 8 * HOUR)
    holiday.step(END - 8 * HOUR - MIN, home=False)
    assert holiday.target(END - 8 * HOUR - MIN) is None
    holiday.warmup = False
    holiday.step(END - 8 * HOUR, home=False)
    assert holiday.target(END - 8 * HOUR) == HOLIDAY
    holiday.warmup = True
    holiday.step(END - 8 * HOUR, home=False)
    assert holiday.target(END - 8 * HOUR) == WARMUP


def test_without_the_warmup_the_rooms_are_not_asked() -> None:
    """Nothing begins that its switch, turned on later, would find begun, and nothing wakes the
    controller before the holiday's end."""
    holiday, asked = armed(9 * HOUR)
    holiday.warmup = False
    asked.ends.clear()
    now = END - 8 * HOUR
    holiday.step(now, home=False)
    assert (holiday.next_deadline(now), asked.ends) == (END, [])
    asked.lead = None
    holiday.warmup = True
    holiday.step(now + MIN, home=False)
    assert holiday.target(now + MIN) == HOLIDAY


def test_a_holiday_taken_away_and_set_again_is_reckoned_anew() -> None:
    holiday, asked = armed(9 * HOUR)
    now = END - 9 * HOUR
    holiday.step(now, home=False)
    holiday.arm(False, now + MIN)
    holiday.step(now + MIN, home=False)
    asked.lead = None
    holiday.arm(True, now + 2 * MIN)
    holiday.step(now + 2 * MIN, home=False)
    assert holiday.target(now + 2 * MIN) == HOLIDAY


def test_rooms_found_too_cold_after_the_step_are_asked_again_a_second_later() -> None:
    """The step reads the temperatures of the evaluation before it. A room that has cooled since
    asks for a moment already past, which a timer would never fire for."""
    holiday, asked = armed(None)
    now = END - 9 * HOUR
    holiday.step(now, home=False)
    asked.lead = 10 * HOUR
    assert holiday.next_deadline(now) == now + timedelta(seconds=1)


# --- Once begun it stays begun (H3, H10) ----------------------------------------------------------


@pytest.mark.parametrize("restart", [False, True])
def test_once_begun_it_stays_begun_whatever_the_rooms_say(restart: bool) -> None:
    """Rising temperatures, a lost room sensor and a doubtful model all make the rooms ask for
    less or for nothing; so does the first evaluation after a restart."""
    holiday, asked = armed(9 * HOUR)
    begins = END - 9 * HOUR
    holiday.step(begins, home=False)
    for lead in (4 * HOUR, None):
        asked.lead = lead
        if restart:
            again = Holiday(HolidayConfig(), ZONE)
            again.restore(holiday.to_dict())
            again.needs = asked
            holiday = again
        assert holiday.target(begins + MIN) == WARMUP, "before the first step already"
        assert holiday.step(begins + MIN, home=False) == [], "told once"
        assert holiday.target(begins + HOUR) == WARMUP
    assert holiday.warmup_from(Span(START, END)) == begins


@pytest.mark.parametrize("lead", [9 * HOUR, 12 * HOUR, None])
@pytest.mark.parametrize("back", [timedelta(seconds=2), HOUR, CLOCK_SLACK])
def test_a_clock_set_back_a_little_does_not_undo_it(
    lead: timedelta | None, back: timedelta
) -> None:
    """Also at the earliest beginning, 12 hours before the end, and one begun by the lead."""
    holiday, asked = armed(lead)
    begins = END - (lead or DEFAULT_WARMUP_LEAD)
    holiday.step(begins, home=False)
    asked.lead = None
    assert holiday.step(begins - back, home=False) == []
    assert holiday.target(begins - back) == WARMUP


@pytest.mark.parametrize("lead", [20 * HOUR, 48 * HOUR])
@pytest.mark.parametrize("back", [timedelta(seconds=2), CLOCK_SLACK])
def test_a_clock_set_back_does_not_undo_one_begun_by_a_longer_lead(
    lead: timedelta, back: timedelta
) -> None:
    holiday, _asked = armed(None)
    holiday.warmup_lead = lead
    holiday.step(END - lead, home=False)
    assert holiday.step(END - lead - back, home=False) == []
    assert holiday.target(END - lead - back) == WARMUP


def test_a_clock_that_was_days_ahead_does_not_heat_for_days() -> None:
    """Set right, the holiday goes on, and its warm-up is reckoned anew when its time comes."""
    holiday, asked = armed(9 * HOUR)
    holiday.step(END - 9 * HOUR, home=False)
    now = START + timedelta(days=2)
    holiday.step(now, home=False)
    assert holiday.target(now) == HOLIDAY
    asked.lead = None
    holiday.step(LEAD_FROM - MIN, home=False)
    assert holiday.target(LEAD_FROM - MIN) == HOLIDAY


def test_an_end_moved_by_hand_is_reckoned_anew() -> None:
    holiday, asked = armed(9 * HOUR)
    now = END - 9 * HOUR
    holiday.step(now, home=False)
    holiday.set_end(END + timedelta(days=1))
    holiday.step(now + MIN, home=False)
    assert holiday.target(now + MIN) == HOLIDAY
    asked.lead = None
    holiday.set_end(END)
    holiday.step(now + 2 * MIN, home=False)
    assert holiday.target(now + 2 * MIN) == HOLIDAY, "moved back, and the rooms are warm by now"


def test_another_holiday_set_in_the_warmup_has_not_begun_with_it() -> None:
    """The dashboard's holiday is set while the calendar's is in its warm-up: it wins (H4), and is
    at the holiday temperature until its own warm-up, though its end is within the 12 hours."""
    holiday = Holiday(HolidayConfig(calendar="calendar.holidays", title="Holiday"), ZONE)
    holiday.read((Span(START, END),), START)
    now = END - HOUR
    holiday.step(now, home=False)
    assert holiday.target(now) == WARMUP
    holiday.set_start(START)
    holiday.set_end(END + 10 * HOUR)
    holiday.arm(True, now)
    holiday.step(now + MIN, home=False)
    assert holiday.target(now + MIN) == HOLIDAY


def test_a_calendar_holiday_stays_begun_when_its_first_event_drops_out() -> None:
    """It is known by its end, as for what was told (H5)."""
    holiday = Holiday(HolidayConfig(calendar="calendar.holidays", title="Holiday"), ZONE)
    holiday.needs = asked = Asked(9 * HOUR)
    holiday.read((Span(START, END),), START)
    now = END - 9 * HOUR
    assert len(holiday.step(now, home=False)) == 1
    asked.lead = None
    holiday.read((Span(START + timedelta(days=3), END),), now + MIN)
    assert holiday.step(now + MIN, home=False) == []
    assert holiday.target(now + MIN) == WARMUP


# --- With the rest of the holiday (H4, H5, G6) ----------------------------------------------------


def test_someone_home_at_the_earlier_beginning_ends_the_holiday() -> None:
    """H5 has one beginning, whatever brought it."""
    holiday, _asked = armed(9 * HOUR)
    now = END - 9 * HOUR
    assert holiday.step(now - MIN, home=True) == []
    assert holiday.target(now - MIN) == HOLIDAY
    (note,) = holiday.step(now, home=True)
    assert note.message == "The rooms follow their schedule again."
    assert holiday.target(now) is None
    holiday.step(now + MIN, home=False)
    assert holiday.target(now + MIN) is None
    assert holiday.to_dict()["begun"] == []


def test_the_rooms_are_asked_for_the_holiday_in_effect_only() -> None:
    """H4: the calendar's holiday ends a day before the dashboard's, which decides."""
    holiday, asked = armed(9 * HOUR)
    holiday.spans = (Span(START, END - timedelta(days=1)),)
    now = END - timedelta(days=1, hours=8)
    holiday.step(now, home=False)
    assert holiday.target(now) == HOLIDAY
    current = holiday.current(now)
    assert current is not None
    assert current.source is Source.DASHBOARD
    assert asked.ends == []


def test_a_holiday_that_waits_for_guest_mode_begins_no_warmup() -> None:
    """G6 of section 5.19: nothing begins or is told; once guest mode goes off, the rooms ask."""
    holiday, _asked = armed(9 * HOUR)
    now = END - 8 * HOUR
    holiday.waiting = True
    assert holiday.step(now, home=False) == []
    assert holiday.target(now) is None
    assert holiday.next_deadline(now) == LEAD_FROM
    holiday.waiting = False
    assert len(holiday.step(now, home=False)) == 1
    assert holiday.target(now) == WARMUP


def test_the_moments_are_real_hours_across_the_change_to_summer_time() -> None:
    """The clocks go from 02:00 to 03:00 on 31 March 2030: 9 hours before 09:00 is 23:00."""
    holiday = Holiday(HolidayConfig(), ZONE)
    holiday.needs = Asked(9 * HOUR)
    end = datetime(2030, 3, 31, 9, 0, tzinfo=ZONE)
    holiday.set_start(end - timedelta(days=5))
    holiday.set_end(end)
    holiday.arm(True, end - timedelta(days=6))
    begins = datetime(2030, 3, 30, 22, 0, tzinfo=UTC)
    assert holiday.next_deadline(begins - HOUR) == begins
    holiday.step(begins, home=False)
    assert holiday.target(begins) == WARMUP
