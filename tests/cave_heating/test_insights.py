"""Rules I1 to I7 of concept section 5.8, in the pure module with simulated time.

``Home`` plays the controller: it holds what each figure's value is, tells the insights after
every step as the controller does after every evaluation, and keeps the notifications. Days are
local days in Europe/Berlin, so the clock changes of 2026 (29 March, 23 hours; 25 October, 25
hours) are real. In Home Assistant the same module runs in ``test_insights_ha.py``.
"""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from custom_components.cave_heating.insights import (
    DAYS_KEPT,
    DAYS_SHOWN,
    HEAT_CALL,
    HOME,
    NOT_ENERGY,
    OFF,
    SUMMARY_KEY,
    WINDOW_OPEN,
    DayFigure,
    Insights,
    InsightsConfig,
    Track,
    heat_call,
    key_of,
    weekday,
    windows_open,
)
from custom_components.cave_heating.preheat import GAP_MAX
from custom_components.cave_heating.summer import ONE_DAY, DayClock, Notification

ZONE = ZoneInfo("Europe/Berlin")
MONDAY = datetime(2026, 11, 30, 0, 0, tzinfo=ZONE)  # a Monday, local midnight
HOUR = timedelta(hours=1)
MINUTE = timedelta(minutes=1)
LIVING = key_of("living_room", HEAT_CALL)
LIVING_WINDOW = key_of("living_room", WINDOW_OPEN)
BATH = key_of("bathroom", HEAT_CALL)
HOME_OFF = key_of(HOME, OFF)
ROOMS = [("living_room", "Wohnzimmer"), ("bathroom", "Bad")]


class Home:
    """The controller's part, on simulated time."""

    def __init__(
        self,
        *,
        start: datetime = MONDAY,
        length: timedelta = ONE_DAY,
        keys: tuple[str, ...] = (LIVING, LIVING_WINDOW, BATH, HOME_OFF),
        config: InsightsConfig | None = None,
    ) -> None:
        self.now = start.astimezone(UTC)
        self.clock = DayClock(length, ZONE)
        self.insights = Insights(self.clock, self.now)
        self.insights.configure(keys)
        self.config = config or InsightsConfig()
        self.values: dict[str, bool | None] = dict.fromkeys(keys, False)
        self.notes: list[Notification] = []
        self.running = True

    def step(self) -> None:
        self.insights.observe(self.now, self.values)
        note = self.insights.summarise(self.now, self.config, ROOMS)
        if note is not None:
            self.notes.append(note)

    def run(self, duration: timedelta, step: timedelta = HOUR, **values: bool | None) -> None:
        """The values given from now on, for ``duration``, stepping as the controller's timer
        would (at every hour, day boundary and due summary at the latest)."""
        for name, value in values.items():
            self.values[_key(name)] = value
        self.step()
        end = self.now + duration
        while self.now < end:
            due = [end, self.now + step, self.insights.next_boundary()]
            moment = self.insights.summary_due(self.now, self.config.summary_time)
            if moment is not None and moment > self.now:
                due.append(moment)
            self.now = min(due)
            self.step()

    def stop(self) -> dict[str, Any]:
        """Home Assistant stops cleanly: what the state file then holds."""
        self.insights.stop(self.now)
        return self.insights.to_dict()

    def restart(self, stored: dict[str, Any], after: timedelta) -> None:
        """Home Assistant starts again ``after`` later, from ``stored``."""
        self.now += after
        keys = tuple(self.insights.tracks)
        self.insights = Insights(self.clock, self.now)
        self.insights.configure(keys)
        self.insights.restore(stored)
        self.step()

    def day(self, key: str, index: int = -1) -> DayFigure:
        return self.insights.days(key)[index]


def _key(name: str) -> str:
    return {
        "living": LIVING,
        "window": LIVING_WINDOW,
        "bath": BATH,
        "off": HOME_OFF,
    }[name]


def hours(day: DayFigure) -> float | None:
    value = day.hours
    return None if value is None else round(value, 6)


# --- I1: calling for heat -----------------------------------------------------------------------


def call(**fields: Any) -> bool | None:
    values: dict[str, Any] = {
        "heating": True,
        "available": True,
        "action": None,
        "temperature": 20.0,
        "target": 21.0,
        **fields,
    }
    return heat_call(**values)


def test_a_thermostat_that_reports_heating_calls_also_above_the_target() -> None:
    assert call(action=True, temperature=23.0) is True


def test_thermostats_that_all_report_something_else_do_not_call_also_below_the_target() -> None:
    assert call(action=False, temperature=15.0) is False


def test_without_an_action_the_temperature_decides_below_the_target_only() -> None:
    assert call(temperature=20.5) is True
    assert call(temperature=21.0) is False
    assert call(temperature=21.5) is False


@pytest.mark.parametrize("action", [True, None])
def test_radiators_wanted_off_never_call(action: bool | None) -> None:
    """Rows 1 to 3 of section 5.3 (summer, room_off, window): not calling, and known."""
    assert call(heating=False, action=action, temperature=15.0) is False


@pytest.mark.parametrize(
    "fields",
    [
        {"available": False},
        {"heating": None},
        {"temperature": None},
        {"target": None},
        {"temperature": float("nan")},
    ],
    ids=["no thermostat available", "no decision or failed", "no temperature", "no target", "nan"],
)
def test_calling_is_not_known_without_what_it_is_judged_by(fields: dict[str, Any]) -> None:
    assert call(**fields) is None


def test_no_thermostat_available_is_not_known_even_with_radiators_wanted_off() -> None:
    assert call(available=False, heating=False) is None


# --- I2: windows open ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("states", "expected"),
    [
        (["on"], True),
        (["off", "on"], True),
        (["unavailable", "on", None], True),
        (["off"], False),
        (["off", "off"], False),
        (["off", "unavailable"], None),
        (["off", "unknown"], None),
        (["off", None], None),
        ([], None),
    ],
)
def test_windows_are_open_while_one_source_is_on(
    states: list[str | None], expected: bool | None
) -> None:
    assert windows_open(states) is expected


# --- I3 and I4: days and their figures ----------------------------------------------------------


def test_a_day_counts_the_hours_called_within_the_time_known() -> None:
    home = Home()
    home.run(6 * HOUR, living=True)
    home.run(18 * HOUR, living=False)
    day = home.day(LIVING)
    assert hours(day) == 6.0
    assert day.unknown_hours == 0.0
    assert day.label == "2026-11-30"
    assert day.shown() == {"date": "2026-11-30", "hours": 6.0, "unknown_hours": 0.0}


def test_hours_not_known_are_shown_beside_the_figure_not_counted_in_it() -> None:
    home = Home()
    home.run(12 * HOUR, living=None)
    home.run(3 * HOUR, living=True)
    home.run(9 * HOUR, living=False)
    day = home.day(LIVING)
    assert hours(day) == 3.0
    assert round(day.unknown_hours, 6) == 12.0


def test_a_day_of_which_nothing_is_known_has_no_figure_never_zero() -> None:
    home = Home()
    home.run(ONE_DAY, living=None)
    day = home.day(LIVING)
    assert day.hours is None
    assert day.shown()["hours"] is None
    assert day.unknown_hours == 24.0


def test_a_known_day_without_calling_is_zero() -> None:
    home = Home()
    home.run(ONE_DAY, living=False)
    assert home.day(LIVING).hours == 0.0


def test_the_figures_are_independent_of_each_other() -> None:
    home = Home()
    home.run(2 * HOUR, living=True, window=None, bath=False)
    home.run(22 * HOUR, living=False, window=False)
    assert hours(home.day(LIVING)) == 2.0
    assert hours(home.day(LIVING_WINDOW)) == 0.0
    assert round(home.day(LIVING_WINDOW).unknown_hours, 6) == 2.0
    assert hours(home.day(BATH)) == 0.0


def test_the_day_the_clocks_go_forward_has_23_hours() -> None:
    home = Home(start=datetime(2026, 3, 29, 0, 0, tzinfo=ZONE))
    home.run(ONE_DAY, living=True)
    day = home.day(LIVING, 0)
    assert day.label == "2026-03-29"
    assert day.length == 23 * 3600
    assert hours(day) == 23.0
    assert day.unknown_hours == 0.0


def test_the_day_the_clocks_go_back_has_25_hours() -> None:
    home = Home(start=datetime(2026, 10, 25, 0, 0, tzinfo=ZONE))
    home.run(25 * HOUR, living=True)
    day = home.day(LIVING, 0)
    assert day.label == "2026-10-25"
    assert day.length == 25 * 3600
    assert hours(day) == 25.0


def test_a_shortened_day_counts_seconds_from_the_epoch() -> None:
    length = timedelta(seconds=90)
    start = datetime(2026, 11, 30, 10, 0, 45, tzinfo=UTC)  # 45 s into a day of 90 s
    home = Home(start=start, length=length)
    assert home.insights.day_start == datetime(2026, 11, 30, 10, 0, tzinfo=UTC)
    home.run(timedelta(seconds=45), step=timedelta(seconds=5), living=True)
    day = home.day(LIVING)
    assert hours(day) == round(45 / 3600, 6)
    assert round(day.unknown_hours * 3600) == 45


def test_today_shows_the_running_day_up_to_now_without_counting_it() -> None:
    home = Home()
    home.run(2 * HOUR, living=None)
    home.run(HOUR, living=True)
    later = home.now + 30 * MINUTE
    assert home.insights.today(LIVING, later) == (1.5, 2.0)
    assert home.insights.today(LIVING, later) == (1.5, 2.0)  # nothing was counted
    assert home.insights.counted == home.now
    assert home.insights.today(BATH, home.now) == (0.0, 0.0), "known and not calling"


def test_today_is_none_while_nothing_of_the_day_is_known() -> None:
    home = Home()
    home.run(HOUR, living=None)
    assert home.insights.today(LIVING, home.now) == (None, 1.0)
    assert home.insights.today("nothing.heat_call", home.now) == (None, 1.0)


def test_home_assistant_stopped_over_midnight_is_not_known_on_either_day() -> None:
    home = Home()
    home.run(22 * HOUR, living=True)
    stored = home.stop()
    home.restart(stored, after=4 * HOUR)  # 02:00 on Tuesday
    home.run(22 * HOUR, living=True)
    monday, tuesday = home.day(LIVING, 0), home.day(LIVING, 1)
    assert (hours(monday), round(monday.unknown_hours, 6)) == (22.0, 2.0)
    assert (hours(tuesday), round(tuesday.unknown_hours, 6)) == (22.0, 2.0)


def test_nothing_is_counted_after_a_stop() -> None:
    """Home Assistant stopping: the sensors may still be read while it shuts down, and the time
    from the stop on is not known."""
    home = Home()
    home.run(2 * HOUR, living=True)
    home.insights.stop(home.now)
    later = home.now + HOUR
    assert home.insights.today(LIVING, later) == (2.0, 1.0)
    home.insights.advance(later)
    assert home.insights.today(LIVING, later) == (2.0, 1.0)


def test_a_stop_that_was_not_clean_loses_the_time_since_the_last_checkpoint() -> None:
    """The controller stores at its checkpoints (I7); after a power cut the time since the last
    one is not known, and not counted as calling."""
    home = Home()
    home.run(5 * HOUR, living=True)
    stored = home.insights.to_dict()  # the checkpoint at 05:00
    home.run(3 * HOUR, living=True)  # counted, then lost with the power
    home.restart(stored, after=0 * HOUR)  # back at 08:00 from the checkpoint at 05:00
    home.run(16 * HOUR, living=False)
    day = home.day(LIVING)
    assert (hours(day), round(day.unknown_hours, 6)) == (5.0, 3.0)


@pytest.mark.parametrize(
    ("gap", "known"),
    [(HOUR, True), (GAP_MAX, True), (GAP_MAX + timedelta(seconds=1), False), (9 * HOUR, False)],
)
def test_a_gap_between_two_counts_longer_than_the_preheat_bound_is_not_known(
    gap: timedelta, known: bool
) -> None:
    """F4.2 of the architecture review (issue #169): the controller counts at least hourly, so
    a longer gap is a host that slept or a clock that jumped. Up to the pre-heat's bound it holds
    the last value; beyond it, it is not known, in the running day and in today's figure."""
    home = Home()
    home.run(2 * HOUR, living=True)
    later = home.now + gap
    gap_hours = gap.total_seconds() / 3600
    expected = (2.0 + gap_hours, 0.0) if known else (2.0, gap_hours)
    assert home.insights.today(LIVING, later) == pytest.approx(expected)
    home.now = later
    home.step()
    home.run(home.insights.next_boundary() - home.now, living=False)
    day = home.day(LIVING)
    assert (hours(day), round(day.unknown_hours, 6)) == pytest.approx(expected)


def test_a_jump_of_days_between_two_counts_completes_its_days_as_not_known(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A clock that jumped weeks ahead while Home Assistant ran is not visited day by day, as
    an outage (I3)."""
    home = Home()
    home.run(10 * HOUR, living=True)
    completed: list[DayFigure] = []
    complete = Track.complete

    def counted(track: Track, day: DayFigure) -> None:
        completed.append(day)
        complete(track, day)

    monkeypatch.setattr(Track, "complete", counted)
    home.now += timedelta(days=60)
    home.step()
    assert len(completed) == len(home.insights.tracks) * DAYS_KEPT, "the first day and 20"
    days = home.insights.days(LIVING)
    assert len(days) == DAYS_KEPT
    assert hours(days[0]) == 10.0, "the day before the jump stays"
    assert all(day.hours is None for day in days[1:]), "nothing of the jump is known"
    assert home.insights.day_start == home.clock.start_of(home.now)


def test_weeks_of_nothing_known_keep_the_last_days_and_do_not_visit_every_day() -> None:
    home = Home()
    home.run(10 * HOUR, living=True)
    stored = home.stop()
    home.restart(stored, after=timedelta(days=60))
    days = home.insights.days(LIVING)
    assert len(days) == DAYS_KEPT == 21
    assert (days[0].label, hours(days[0])) == ("2026-11-30", 10.0), "the day before stays"
    assert all(day.hours is None for day in days[1:])
    assert (days[1].label, days[-1].label) == ("2027-01-09", "2027-01-28")
    assert home.insights.shown_days(LIVING, home.now)[0].label == "2027-01-15"


def test_the_day_before_an_outage_of_exactly_22_days_stays() -> None:
    home = Home()
    home.run(10 * HOUR, living=True)
    home.restart(home.stop(), after=timedelta(days=22))
    days = home.insights.days(LIVING)
    assert (len(days), days[0].label, hours(days[0])) == (DAYS_KEPT, "2026-11-30", 10.0)


def test_an_outage_of_weeks_completes_only_the_days_kept() -> None:
    home = Home()
    home.run(10 * HOUR, living=True)
    stored = home.stop()
    later = home.now + timedelta(days=60)
    insights = Insights(home.clock, later)
    insights.configure(home.insights.tracks)
    insights.restore(stored)

    completed = insights.advance(later)

    labels = [home.clock.label(start) for start in completed]
    assert len(labels) == DAYS_KEPT, "the stored day, then only the days that are kept"
    assert labels[:2] == ["2026-11-30", "2027-01-09"]
    assert labels[-1] == "2027-01-28"


def test_no_more_than_the_kept_days_are_kept_and_the_last_14_are_shown() -> None:
    home = Home()
    home.run(30 * ONE_DAY, living=True)
    days = home.insights.days(LIVING)
    assert len(days) == DAYS_KEPT
    assert days[-1].label == "2026-12-29"
    shown = home.insights.shown_days(LIVING, home.now)
    assert len(shown) == DAYS_SHOWN == 14
    assert [day.label for day in shown] == [day.label for day in days[-14:]]


def test_a_clock_moved_back_counts_no_time_twice() -> None:
    home = Home()
    home.run(4 * HOUR, living=True)
    home.now -= 2 * HOUR
    home.step()
    home.now += 2 * HOUR
    home.run(20 * HOUR, living=False)
    assert hours(home.day(LIVING)) == 4.0


# --- I6: the weekly summary ---------------------------------------------------------------------


def two_weeks(home: Home) -> None:
    """A week with the living room calling 3 h a day and its window open 1 h a day, then a
    week calling 4 h a day and the window 30 minutes, the bathroom 1 h a day throughout."""
    for living, window in ((3, 60), (4, 30)):
        for _ in range(7):
            home.run(timedelta(minutes=window), step=HOUR, living=True, window=True, bath=True)
            home.run(HOUR - timedelta(minutes=window), window=False)
            home.run((living - 1) * HOUR, bath=False)
            home.run((24 - living) * HOUR, living=False)


def test_the_summary_comes_on_monday_at_its_time_for_monday_to_sunday() -> None:
    home = Home(start=MONDAY - timedelta(days=14))
    two_weeks(home)
    assert len(home.notes) == 1, "the first week's, on the Monday after it"
    home.run(8 * HOUR - MINUTE)
    assert len(home.notes) == 1, "not before 08:00"
    home.run(MINUTE)
    assert len(home.notes) == 2
    note = home.notes[1]
    assert note.key == SUMMARY_KEY
    assert note.title == "Heating last week"
    assert note.message.splitlines() == [
        "From 2026-11-23 to 2026-11-29.",
        "Wohnzimmer: called for heat 28.0 h (the week before 21.0 h); windows open 3.5 h.",
        "Bad: called for heat 7.0 h (the week before 7.0 h).",
        NOT_ENERGY,
    ]
    assert home.insights.summary_due(home.now, home.config.summary_time) is None


def test_a_week_with_the_clocks_going_back_has_all_its_seven_days() -> None:
    home = Home(start=datetime(2026, 10, 19, 0, 0, tzinfo=ZONE))
    for _ in range(7):  # Sunday the 25th has 25 hours
        home.run(2 * HOUR, living=True, bath=False, window=False)
        home.run(home.insights.next_boundary() - home.now, living=False)
    assert home.insights.days(LIVING)[-1].length == 25 * 3600
    home.run(8 * HOUR)
    (note,) = home.notes
    assert note.message.splitlines()[:3] == [
        "From 2026-10-19 to 2026-10-25.",
        "Wohnzimmer: called for heat 14.0 h; windows open 0.0 h.",
        "Bad: called for heat 0.0 h.",
    ]


def test_the_summary_is_sent_once_a_week() -> None:
    home = Home(start=MONDAY - timedelta(days=14))
    two_weeks(home)
    home.run(ONE_DAY * 7)
    assert len(home.notes) == 2
    assert home.notes[0].message.startswith("From 2026-11-16 to 2026-11-22.")
    assert home.notes[1].message.startswith("From 2026-11-23 to 2026-11-29.")
    home.run(9 * HOUR)
    assert len(home.notes) == 3
    assert home.notes[2].message.startswith("From 2026-11-30 to 2026-12-06.")


def test_a_summary_due_while_stopped_is_sent_at_the_next_start_in_that_week() -> None:
    home = Home(start=MONDAY - timedelta(days=7))
    home.run(ONE_DAY * 7, living=True)
    home.run(7 * HOUR)
    stored = home.stop()
    home.restart(stored, after=timedelta(days=2))  # Wednesday 07:00
    assert len(home.notes) == 1
    assert "Wohnzimmer: called for heat 168.0 h;" in home.notes[0].message


@pytest.mark.parametrize("weekday", range(1, 7), ids=lambda d: f"day {d} of the week")
def test_a_summary_sent_late_in_its_week_still_has_the_week_before_whole(weekday: int) -> None:
    """Home Assistant stopped on Monday before the summary's time and started again on a later
    day of that week: the two weeks it compares are still kept, every hour of them known."""
    home = Home(start=MONDAY - timedelta(days=14))
    home.run(14 * ONE_DAY + 7 * HOUR, living=True)
    assert len(home.notes) == 1, "the first week's, of which nothing was known before the start"
    stored = home.stop()
    home.restart(stored, after=timedelta(days=weekday, hours=2))
    assert len(home.notes) == 2
    assert home.notes[1].message.splitlines()[:3] == [
        "From 2026-11-23 to 2026-11-29.",
        "Wohnzimmer: called for heat 168.0 h (the week before 168.0 h); windows open 0.0 h.",
        "Bad: called for heat 0.0 h (the week before 0.0 h).",
    ]


def test_a_clock_moved_back_across_a_monday_sends_no_summary_again() -> None:
    home = Home(start=MONDAY - timedelta(days=14))
    two_weeks(home)
    home.run(9 * HOUR)
    assert len(home.notes) == 2
    home.now -= 2 * ONE_DAY  # to Saturday, the week before
    home.step()
    home.now += 2 * ONE_DAY
    home.run(ONE_DAY)
    assert len(home.notes) == 2


def test_after_a_start_across_midnight_today_is_not_yesterday() -> None:
    """A stored running day of the day before, restored after midnight: until the next count,
    today shows what is known of today (nothing), not yesterday's hours."""
    home = Home()
    home.run(20 * HOUR, living=True)
    stored = home.stop()
    later = home.now + 6 * HOUR  # 02:00 on Tuesday
    insights = Insights(home.clock, later)
    insights.configure(home.insights.tracks)
    insights.restore(stored)
    assert insights.today_start(later) == (MONDAY + ONE_DAY).astimezone(UTC)
    assert insights.today(LIVING, later) == (None, 2.0)
    insights.observe(later, {LIVING: True})
    assert insights.today(LIVING, later + HOUR) == (1.0, 2.0)


@pytest.mark.parametrize(
    ("summarised", "sent"),
    [
        (MONDAY, False),  # this week's, handled before the stop: not sent again
        (MONDAY + 7 * ONE_DAY, True),  # stored by a clock a week ahead
        (MONDAY + 28 * ONE_DAY, True),
    ],
    ids=["this week", "a week ahead", "four weeks ahead"],
)
def test_a_week_last_summarised_that_has_not_begun_is_forgotten(
    summarised: datetime, sent: bool, caplog: pytest.LogCaptureFixture
) -> None:
    """Issue #169: a week summarised that lies ahead would hold every summary back until then;
    it is forgotten at the start, with a warning."""
    home = Home(start=MONDAY - timedelta(days=7))
    home.run(ONE_DAY * 7 + 7 * HOUR, living=True)
    stored = home.stop()
    stored["summarised"] = summarised.astimezone(UTC).isoformat()
    home.restart(stored, after=2 * HOUR)  # Monday 09:00, the summary is due
    assert len(home.notes) == (1 if sent else 0)
    assert ("the week last summarised" in caplog.text) is sent


def test_a_summary_missed_for_a_whole_week_is_not_sent_later() -> None:
    home = Home(start=MONDAY - timedelta(days=7))
    home.run(ONE_DAY * 7, living=True)
    stored = home.stop()
    home.restart(stored, after=timedelta(days=8, hours=7))  # Tuesday of the week after, 07:00
    assert home.notes == [], "the week it was due in has passed, and its own week is unknown"


def test_no_summary_for_a_week_of_which_nothing_is_known() -> None:
    home = Home(start=MONDAY - timedelta(days=7))
    home.run(ONE_DAY * 7, living=None, window=None, bath=None, off=None)
    home.run(9 * HOUR, off=False)
    assert home.notes == []
    assert home.insights.summarised is not None, "the week counts as handled"


def test_no_summary_on_the_first_monday_after_a_first_start() -> None:
    home = Home(start=MONDAY - timedelta(days=2))  # Saturday
    home.run(2 * ONE_DAY + 9 * HOUR, living=True)
    assert len(home.notes) == 1, "two days known are a week partly known"
    assert "Wohnzimmer: called for heat 48.0 h, 120.0 h not known;" in home.notes[0].message
    started_monday = Home(start=MONDAY + 7 * HOUR)
    started_monday.run(2 * HOUR, living=True)
    assert started_monday.notes == []


def test_no_summary_for_a_week_spent_in_the_home_mode_off() -> None:
    home = Home(start=MONDAY - timedelta(days=7))
    home.run(ONE_DAY * 7, living=False, window=True, off=True)
    home.run(9 * HOUR, off=False)
    assert home.notes == []


def test_a_week_partly_in_the_home_mode_off_names_its_hours() -> None:
    home = Home(start=MONDAY - timedelta(days=7))
    home.run(ONE_DAY * 5, living=True)
    home.run(ONE_DAY * 2, living=False, off=True)
    home.run(9 * HOUR, off=False)
    assert len(home.notes) == 1
    assert "The home mode was off for 48.0 h." in home.notes[0].message.splitlines()


def test_no_summary_with_summary_false_and_the_week_still_handled() -> None:
    home = Home(start=MONDAY - timedelta(days=7), config=InsightsConfig(summary=False))
    home.run(ONE_DAY * 7 + 9 * HOUR, living=True)
    assert home.notes == []
    assert home.insights.summary_due(home.now, time(8, 0)) is None


def test_the_summary_time_is_configured() -> None:
    home = Home(start=MONDAY - timedelta(days=7), config=InsightsConfig(summary_time=time(18, 30)))
    home.run(ONE_DAY * 7 + 18 * HOUR, living=True)
    assert home.notes == []
    home.run(31 * MINUTE)
    assert len(home.notes) == 1


def test_a_room_without_a_window_source_has_no_window_figure_in_the_summary() -> None:
    home = Home(start=MONDAY - timedelta(days=7))
    home.run(ONE_DAY * 7 + 9 * HOUR, living=True, window=None)
    lines = home.notes[0].message.splitlines()
    assert lines[1] == "Wohnzimmer: called for heat 168.0 h; windows open not known."
    assert lines[2] == "Bad: called for heat 0.0 h."


def test_with_shortened_days_monday_counts_from_the_epoch_and_the_time_is_a_share() -> None:
    length = timedelta(seconds=60)
    clock = DayClock(length, ZONE)
    epoch = datetime(1970, 1, 1, tzinfo=UTC)
    assert weekday(clock, epoch) == 3, "the epoch's first day was a Thursday"
    assert weekday(clock, epoch + 4 * length) == 0
    first_monday = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)
    first_monday -= (first_monday - epoch) % length
    while weekday(clock, first_monday) != 0:
        first_monday += length
    home = Home(start=first_monday, length=length)
    home.run(7 * length, step=timedelta(seconds=5), living=True)
    home.run(timedelta(seconds=19), step=timedelta(seconds=1))
    assert home.notes == [], "08:00 is a third of a day of 60 s: 20 s"
    home.run(timedelta(seconds=1), step=timedelta(seconds=1))
    assert len(home.notes) == 1
    assert "Wohnzimmer: called for heat 0.1 h;" in home.notes[0].message


# --- I7: across a restart and a reload ----------------------------------------------------------


def test_a_restart_continues_the_running_day() -> None:
    home = Home()
    home.run(5 * HOUR, living=True)
    stored = home.stop()
    home.restart(stored, after=HOUR)
    assert home.insights.today(LIVING, home.now) == (5.0, 1.0)
    home.run(18 * HOUR, living=False)
    assert (hours(home.day(LIVING)), round(home.day(LIVING).unknown_hours, 6)) == (5.0, 1.0)


def test_a_restart_keeps_the_completed_days_and_the_summary_handled() -> None:
    home = Home(start=MONDAY - timedelta(days=7))
    home.run(ONE_DAY * 7 + 9 * HOUR, living=True)
    assert len(home.notes) == 1
    stored = home.stop()
    home.restart(stored, after=HOUR)
    assert [day.label for day in home.insights.days(LIVING)][-1] == "2026-11-29"
    assert len(home.notes) == 1, "not sent again"


def test_a_stored_day_of_another_length_is_begun_anew() -> None:
    home = Home()
    home.run(5 * HOUR, living=True)
    stored = home.stop()
    other = Home(start=MONDAY + 6 * HOUR, length=timedelta(seconds=7))
    other.insights.restore(stored)
    assert other.insights.today(LIVING, other.now)[0] is None
    assert other.insights.days(LIVING) == []


def test_a_clock_behind_pauses_the_figures_and_keeps_what_was_stored() -> None:
    home = Home()
    home.run(ONE_DAY + 5 * HOUR, living=True)
    home.insights.count_up(LIVING, "contact")
    stored = home.stop()
    before = home.insights.to_dict()
    now = home.now
    home.restart(stored, after=-ONE_DAY)
    assert home.insights.paused
    home.run(12 * HOUR, living=False)  # a midnight of the wrong time
    home.insights.count_up(LIVING, "contact")
    home.insights.mark(LIVING, "alarm")
    home.insights.stop(home.now)
    assert home.insights.to_dict() == before, "nothing counted, marked or completed"
    assert home.notes == []
    home.step()  # the last count before the sync is a paused one
    home.now = now + HOUR  # the sync, an hour after the figures were stored
    home.run(2 * HOUR, living=True)
    assert not home.insights.paused
    assert home.insights.today(LIVING, home.now) == (7.0, 1.0), "resumed; that hour not known"
    assert home.insights.tracks[LIVING].tally == {"contact": 1}


def test_a_clock_a_few_minutes_behind_is_not_a_wrong_clock() -> None:
    home = Home()
    home.run(5 * HOUR, living=True)
    home.insights.observe(home.now - 4 * MINUTE, home.values)
    assert not home.insights.paused
    home.insights.observe(home.now - 6 * MINUTE, home.values)
    assert home.insights.paused


def test_a_paused_clock_sends_no_summary() -> None:
    home = Home()
    home.run(5 * HOUR, living=True)
    stored = home.stop()
    stored["summarised"] = None
    home.restart(stored, after=-timedelta(days=3))
    home.run(HOUR)
    assert home.notes == []
    assert home.insights.summarised is None


def test_a_reload_keeps_the_figures_that_stay_and_starts_new_ones_empty() -> None:
    home = Home(keys=(LIVING, HOME_OFF))
    home.run(3 * HOUR, living=True)
    home.insights.configure((LIVING, BATH, HOME_OFF))
    home.values[BATH] = False
    home.run(HOUR, living=True, bath=True)
    assert home.insights.today(LIVING, home.now) == (4.0, 0.0)
    assert home.insights.today(BATH, home.now) == (1.0, 3.0)
    home.insights.configure((BATH, HOME_OFF))
    assert LIVING not in home.insights.tracks
    home.insights.configure((LIVING, BATH, HOME_OFF))
    assert home.insights.today(LIVING, home.now) == (None, 4.0), "forgotten when taken out"


def test_stored_values_that_cannot_be_read_are_ignored() -> None:
    home = Home()
    for stored in (None, [], {"day_start": "x"}, {"tracks": {}}):
        home.insights.restore(stored)
    assert DayFigure.from_dict({"start": "2026-11-30T00:00:00", "on": 1}) is None
    assert DayFigure.from_dict([]) is None
    start = MONDAY.astimezone(UTC).isoformat()
    bad = {"start": start, "label": "x", "on": -1, "known": 0, "length": 1}
    assert DayFigure.from_dict(bad) is None
