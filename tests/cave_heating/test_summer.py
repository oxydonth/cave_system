"""Rules S1 to S9 of concept section 5.7, in the pure module with simulated days.

``Home`` plays the controller: it feeds the outdoor temperature into the running day, evaluates
at every day boundary as the controller's timer does, applies the home mode the summer mode asks
for, and keeps the notifications. Days are local days in Europe/Berlin, so the clock changes of
2026 (29 March, 23 hours; 25 October, 25 hours) are real.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from custom_components.cave_heating.language import written
from custom_components.cave_heating.logic import HomeMode
from custom_components.cave_heating.summer import (
    DAYS_SHOWN,
    ONE_DAY,
    Day,
    DayClock,
    DayMeans,
    Gap,
    Notification,
    Outcome,
    Season,
    SetBy,
    SummerConfig,
    SummerMode,
)
from tests.empty_home import says_empty_home

ZONE = ZoneInfo("Europe/Berlin")
MAY = datetime(2026, 5, 4, 0, 0, tzinfo=ZONE)  # a Monday, local midnight
HOUR = timedelta(hours=1)
WARM, COLD, MILD = 18.0, 10.0, 15.0  # above summer_from, below heating_below, in the band
KEEP: Any = object()
AUTO, AWAY, OFF = HomeMode.AUTO, HomeMode.AWAY, HomeMode.OFF


class Home:
    """The controller's part, on simulated time."""

    def __init__(
        self,
        config: SummerConfig | None = None,
        *,
        start: datetime = MAY,
        length: timedelta = ONE_DAY,
        mode: HomeMode = AUTO,
    ) -> None:
        self.config = config or SummerConfig()
        self.now = start.astimezone(UTC)
        self.clock = DayClock(length, ZONE)
        self.days = DayMeans(self.clock, self.config.min_coverage, self.now)
        self.summer = SummerMode()
        self.mode = mode
        self.value: float | None = None
        self.changes: list[tuple[datetime, HomeMode]] = []
        self.notes: list[Notification] = []
        self.judged: list[Day | Gap] = []

    # --- time ---------------------------------------------------------------------------------
    def step(self) -> None:
        items = self.days.observe(self.now, self.value)
        self.judged.extend(items)
        if not items:
            return
        outcome = self.summer.judge(items, self.mode, self.config, self.now)
        if outcome.mode is not None:
            self.mode = outcome.mode
            self.changes.append((self.now, outcome.mode))
        self.notes.extend(outcome.notifications)

    def run(self, duration: timedelta, value: float | None = KEEP) -> None:
        """The outdoor temperature ``value`` from now on, for ``duration``."""
        if value is not KEEP:
            self.value = value
        self.step()
        end = self.now + duration
        while (boundary := self.days.next_boundary()) <= end:
            self.now = boundary
            self.step()
        self.now = end
        self.step()

    def to_boundary(self) -> timedelta:
        return self.days.next_boundary() - self.now

    def day(self, mean: float | None) -> None:
        """A whole day at ``mean`` (``None``: without a value), from its start."""
        assert self.clock.is_start(self.now), "a day starts at a day boundary"
        self.run(self.to_boundary(), mean)

    def spell(self, *means: float | None) -> None:
        for mean in means:
            self.day(mean)

    # --- people and restarts ------------------------------------------------------------------
    def hand(self, mode: HomeMode) -> None:
        self.summer.on_hand(mode)
        self.mode = mode

    def restart(self, stopped: timedelta, *, owner: dict[str, Any] | None = KEEP) -> None:
        """Home Assistant stops now and starts ``stopped`` later, restoring what it stored."""
        self.days.stop(self.now)
        stored_days = self.days.to_dict()
        stored_summer = self.summer.to_dict()
        stored_owner = self.summer.owner_to_dict() if owner is KEEP else owner
        self.now += stopped
        self.days = DayMeans(self.clock, self.config.min_coverage, self.now)
        self.days.restore(stored_days)
        self.summer = SummerMode()
        self.summer.restore(stored_summer)
        self.summer.restore_owner(self.mode, stored_owner or {})
        self.value = None  # nothing read yet; the next run gives it
        self.step()  # the judgement at a start, for the days completed meanwhile

    # --- what happened ------------------------------------------------------------------------
    @property
    def season(self) -> Season:
        return self.summer.season

    def notes_of(self, key: str) -> list[str]:
        return [note.message for note in self.notes if note.key == key]

    def means(self) -> list[float | None]:
        return [item.mean for item in self.judged if isinstance(item, Day)]


def heating_home(**kwargs: Any) -> Home:
    """A home in the heating season, its home mode auto, with no notification yet."""
    home = Home(**kwargs)
    home.spell(COLD, COLD)
    assert home.season is Season.HEATING
    home.notes.clear()
    return home


def summer_home(**kwargs: Any) -> Home:
    """A home in summer whose heating the summer mode switched off."""
    home = heating_home(**kwargs)
    home.spell(WARM, WARM, WARM)
    assert (home.season, home.mode, home.summer.set_by) == (Season.SUMMER, OFF, SetBy.SUMMER)
    home.notes.clear()
    home.changes.clear()
    return home


# --- S1: a day's mean ---------------------------------------------------------------------------


def test_a_days_mean_is_weighted_by_time() -> None:
    home = Home()
    home.run(6 * HOUR, 10.0)
    home.run(18 * HOUR, 20.0)
    assert home.means() == [pytest.approx(17.5)]


def test_the_mean_is_over_the_time_with_a_value_only() -> None:
    home = Home()
    home.run(4 * HOUR, None)
    home.run(10 * HOUR, 12.0)
    home.run(10 * HOUR, 20.0)
    (day,) = [item for item in home.judged if isinstance(item, Day)]
    assert day.mean == pytest.approx(16.0)
    assert day.hours == pytest.approx(20.0)


def test_eighteen_of_twenty_four_hours_is_enough_and_seventeen_is_missing() -> None:
    home = Home()
    home.run(6 * HOUR, None)
    home.run(18 * HOUR, 20.0)
    home.run(7 * HOUR, None)
    home.run(17 * HOUR, 20.0)
    assert home.means() == [20.0, None]


def test_only_completed_days_count_never_today() -> None:
    home = heating_home()
    home.run(23 * HOUR + 59 * timedelta(minutes=1), 30.0)
    home.run(timedelta(seconds=59))
    assert home.summer.warm == 0
    home.run(timedelta(seconds=1))
    assert home.summer.warm == 1


def test_the_day_the_clocks_go_forward_has_23_hours() -> None:
    spring = datetime(2026, 3, 29, 0, 0, tzinfo=ZONE)
    home = Home(start=spring)
    assert home.to_boundary() == 23 * HOUR
    # 17.5 of 23 hours is three quarters; of 24 it would not be.
    home.run(5.5 * HOUR, None)
    home.run(17.5 * HOUR, 20.0)
    (day,) = home.judged
    assert isinstance(day, Day)
    assert (day.length_hours, day.mean, day.label) == (23.0, 20.0, "2026-03-29")


def test_the_day_the_clocks_go_back_has_25_hours() -> None:
    autumn = datetime(2026, 10, 25, 0, 0, tzinfo=ZONE)
    home = Home(start=autumn)
    assert home.to_boundary() == 25 * HOUR
    # 18.5 of 25 hours is less than three quarters; of 24 it would be more.
    home.run(6.5 * HOUR, None)
    home.run(18.5 * HOUR, 20.0)
    (day,) = home.judged
    assert isinstance(day, Day)
    assert (day.length_hours, day.mean, day.label) == (25.0, None, "2026-10-25")
    assert home.clock.start_of(home.now) == home.now
    assert home.now.astimezone(ZONE).hour == 0


def test_a_shortened_day_counts_seconds_from_the_epoch() -> None:
    clock = DayClock(timedelta(seconds=40), ZONE)
    moment = datetime(2026, 5, 4, 10, 0, 17, tzinfo=UTC)
    start = clock.start_of(moment)
    assert start == datetime(2026, 5, 4, 10, 0, 0, tzinfo=UTC)
    assert clock.next_start(start) == datetime(2026, 5, 4, 10, 0, 40, tzinfo=UTC)
    home = Home(SummerConfig(summer_days=2), start=start, length=timedelta(seconds=40))
    home.spell(COLD, COLD, WARM, WARM)
    assert (home.season, home.mode) == (Season.SUMMER, OFF)


def test_the_time_home_assistant_was_stopped_counts_as_without_a_value() -> None:
    home = Home()
    home.run(12 * HOUR, 20.0)
    home.restart(7 * HOUR)  # 12 h with a value, 7 h stopped
    home.run(5 * HOUR, 20.0)  # 17 h of 24: missing
    home.run(18 * HOUR)
    home.restart(HOUR)
    home.run(5 * HOUR, 20.0)  # the next day: 18 h before, 1 h stopped, 5 h after: valid
    assert home.means() == [None, 20.0]


def test_a_reading_counts_only_until_it_is_stale_even_when_nobody_looks() -> None:
    """One reading, then no evaluation for three days (a suspended machine, a paused container, a
    jump of the clock): the reading counts until its report plus ``outdoor_stale``, and no
    longer, so the days after it are missing, not three valid days of one reading."""
    start = MAY.astimezone(UTC)
    days = DayMeans(DayClock(ONE_DAY, ZONE), 0.75, start)
    days.observe(start, WARM, start + 3 * HOUR)
    items = days.advance(start + 3 * ONE_DAY + HOUR)
    assert [(item.mean, item.hours) for item in items if isinstance(item, Day)] == [
        (None, 3.0),
        (None, 0.0),
        (None, 0.0),
    ]
    assert (days.value, days.covered) == (None, 0.0)


def test_a_reading_renewed_in_time_keeps_counting() -> None:
    start = MAY.astimezone(UTC)
    days = DayMeans(DayClock(ONE_DAY, ZONE), 0.75, start)
    for hour in range(24):
        moment = start + hour * HOUR
        days.observe(moment, WARM, moment + 3 * HOUR)  # a new report every hour
    (day,) = days.advance(start + ONE_DAY)
    assert isinstance(day, Day)
    assert (day.mean, day.hours) == (WARM, 24.0)


def test_a_reading_already_stale_when_observed_counts_nothing() -> None:
    start = MAY.astimezone(UTC)
    days = DayMeans(DayClock(ONE_DAY, ZONE), 0.75, start)
    days.observe(start + HOUR, WARM, start + HOUR)
    days.advance(start + 2 * HOUR)
    assert (days.value, days.covered) == (None, 0.0)


def test_a_clock_moved_back_counts_no_time_twice() -> None:
    start = MAY.astimezone(UTC)
    days = DayMeans(DayClock(ONE_DAY, ZONE), 0.75, start)
    days.observe(start, 20.0)
    days.observe(start + 2 * HOUR, 20.0)
    days.observe(start + HOUR, 20.0)  # the clock was moved back an hour
    days.advance(start + 3 * HOUR)
    assert days.covered == 3 * 3600


def test_a_stored_coverage_longer_than_the_day_so_far_is_cut_to_it() -> None:
    start = MAY.astimezone(UTC)
    days = DayMeans(DayClock(ONE_DAY, ZONE), 0.75, start + 5 * HOUR)
    days.restore(
        {
            "day_start": start.isoformat(),
            "weighted": 20.0 * 10 * 3600,
            "covered": 10 * 3600,  # ten hours, stored four hours into the day
            "at": (start + 4 * HOUR).isoformat(),
        }
    )
    assert days.covered == 4 * 3600
    assert days.weighted / days.covered == pytest.approx(20.0)


def test_a_restored_day_of_another_length_is_begun_anew() -> None:
    clock = DayClock(timedelta(minutes=10), ZONE)
    days = DayMeans(clock, 0.75, MAY.astimezone(UTC))
    stored = {
        "day_start": "2026-05-03T22:03:00+00:00",  # no ten-minute boundary
        "weighted": 1000.0,
        "covered": 100.0,
        "at": "2026-05-03T22:05:00+00:00",
    }
    days.restore(stored)
    assert (days.day_start, days.covered) == (MAY.astimezone(UTC), 0.0)


def test_weeks_without_any_value_are_counted_without_visiting_each_day() -> None:
    home = heating_home(length=timedelta(seconds=10))
    home.notes.clear()
    home.run(timedelta(days=30), None)  # 259,200 days of ten seconds
    gaps = [item for item in home.judged if isinstance(item, Gap)]
    assert (
        sum(gap.count for gap in gaps) + sum(1 for item in home.judged[2:] if isinstance(item, Day))
        == 30 * 24 * 360
    )
    assert home.summer.missing == 30 * 24 * 360
    assert len(home.summer.days) == DAYS_SHOWN
    assert home.season is Season.UNKNOWN


# --- S2 and S3: the thresholds and the streaks --------------------------------------------------


def test_a_mean_exactly_at_summer_from_counts_as_warm() -> None:
    home = heating_home()
    home.spell(16.0, 16.0, 16.0)
    assert (home.season, home.mode) == (Season.SUMMER, OFF)


def test_a_mean_just_below_summer_from_does_not() -> None:
    home = heating_home()
    home.spell(16.0, 15.99, 16.0, 16.0)
    assert (home.season, home.mode) == (Season.HEATING, AUTO)
    home.spell(16.0)
    assert (home.season, home.mode) == (Season.SUMMER, OFF)


def test_a_mean_just_below_heating_below_counts_as_cold_and_one_at_it_does_not() -> None:
    home = summer_home()
    home.spell(14.0, 13.99, 14.0)
    assert (home.season, home.mode) == (Season.SUMMER, OFF)
    home.spell(13.99, 13.99)
    assert (home.season, home.mode) == (Season.HEATING, AUTO)


def test_the_band_between_the_thresholds_changes_nothing() -> None:
    home = heating_home()
    home.spell(*[MILD] * 10)
    assert (home.season, home.mode, home.changes) == (Season.HEATING, AUTO, [])
    home = summer_home()
    home.spell(*[MILD] * 10)
    assert (home.season, home.mode, home.changes) == (Season.SUMMER, OFF, [])


def test_a_mild_day_ends_a_warm_streak() -> None:
    home = heating_home()
    home.spell(WARM, WARM, MILD, WARM, WARM)
    assert (home.season, home.mode) == (Season.HEATING, AUTO)
    assert home.summer.streak == 2


def test_heating_starts_after_two_cold_days_faster_than_it_stops() -> None:
    home = summer_home()
    home.spell(COLD)
    assert home.mode is OFF
    home.spell(COLD)
    assert (home.season, home.mode, home.summer.set_by) == (Season.HEATING, AUTO, SetBy.SUMMER)


def test_the_thresholds_and_days_are_configuration() -> None:
    config = SummerConfig(summer_from=12.0, summer_days=1, heating_below=8.0, heating_days=1)
    home = Home(config)
    home.spell(7.0)
    assert home.season is Season.HEATING
    home.spell(12.0)
    assert (home.season, home.mode) == (Season.SUMMER, OFF)
    home.spell(7.9)
    assert (home.season, home.mode) == (Season.HEATING, AUTO)


# --- S4: the season -----------------------------------------------------------------------------


def test_the_season_is_unknown_at_the_first_start() -> None:
    home = Home()
    assert (home.season, home.summer.since, home.summer.last_known) == (Season.UNKNOWN, None, None)


def test_the_first_summer_after_a_first_start_sets_off() -> None:
    home = Home()
    home.spell(WARM, WARM, WARM)
    assert (home.season, home.mode, home.summer.set_by) == (Season.SUMMER, OFF, SetBy.SUMMER)
    assert home.summer.since == home.now


def test_the_first_heating_season_after_a_first_start_changes_nothing() -> None:
    home = Home()
    home.spell(COLD, COLD)
    assert (home.season, home.mode, home.changes) == (Season.HEATING, AUTO, [])
    assert home.notes == []


def test_the_home_mode_changes_at_most_once_a_day() -> None:
    home = Home()
    home.spell(COLD, COLD, WARM, WARM, WARM, COLD, COLD, WARM, WARM, WARM)
    days = [moment.astimezone(ZONE).date() for moment, _ in home.changes]
    assert len(days) == len(set(days)) == 3
    assert [mode for _, mode in home.changes] == [OFF, AUTO, OFF]
    # Every change happened at a judgement, just after midnight.
    assert all(moment.astimezone(ZONE).time().hour == 0 for moment, _ in home.changes)


def test_one_judgement_of_many_days_changes_the_mode_once() -> None:
    home = heating_home()
    # Days completed while the controller did not look (as after a start): one judgement.
    home.value = WARM
    home.step()
    home.now += 3 * ONE_DAY
    home.step()
    assert home.changes == [(home.now, OFF)]
    assert len(home.notes_of("summer_mode")) == 1


# --- S5: what a change of the season does ---------------------------------------------------------


def test_summer_sets_off_over_auto_and_ends_boosts_by_the_runtime() -> None:
    home = heating_home()
    home.spell(WARM, WARM, WARM)
    assert home.changes == [(home.now, OFF)]
    assert home.summer.set_by is SetBy.SUMMER
    assert not home.summer.held


def test_heating_sets_auto_only_over_the_summer_modes_own_off() -> None:
    home = summer_home()
    home.spell(COLD, COLD)
    assert home.changes == [(home.now, AUTO)]
    assert home.summer.set_by is SetBy.SUMMER


def test_away_is_never_changed() -> None:
    home = heating_home()
    home.hand(AWAY)
    home.spell(WARM, WARM, WARM, COLD, COLD, None, None, None, WARM, WARM, WARM, COLD, COLD)
    assert (home.mode, home.changes) == (AWAY, [])
    home = summer_home()
    home.hand(AWAY)
    home.spell(COLD, COLD, None, None, None, COLD, COLD, WARM, WARM, WARM)
    assert (home.mode, home.changes) == (AWAY, [])


def test_a_hand_off_is_never_switched_to_auto() -> None:
    home = heating_home()
    home.hand(OFF)
    home.spell(WARM, WARM, WARM, COLD, COLD, None, None, None, COLD, COLD)
    assert (home.mode, home.changes) == (OFF, [])


def test_a_heating_season_that_begins_under_a_hand_off_is_notified_once_and_changes_nothing() -> (
    None
):
    home = summer_home()
    home.hand(AUTO)
    home.hand(OFF)
    home.spell(COLD, COLD, COLD, COLD)
    assert (home.mode, home.changes) == (OFF, [])
    (message,) = home.notes_of("heating_season")
    assert "set by hand" in message
    assert "10.0 °C, 10.0 °C" in message
    assert "Set the home mode to auto" in message
    # A later return to summer and to heating is a new heating season: told again, once.
    home.spell(WARM, WARM, WARM, COLD, COLD)
    assert len(home.notes_of("heating_season")) == 2
    assert home.changes == []


def test_an_outage_in_winter_under_a_hand_off_is_no_new_heating_season() -> None:
    home = heating_home()
    home.hand(OFF)
    home.spell(None, None, None, COLD, COLD)
    assert home.season is Season.HEATING
    assert home.notes_of("heating_season") == []


# --- S6: a hand change wins ---------------------------------------------------------------------


def test_a_hand_auto_in_summer_holds_until_the_season_changes() -> None:
    home = summer_home()
    home.hand(AUTO)
    home.spell(WARM, WARM, WARM, WARM, MILD, WARM, WARM, WARM)
    assert (home.mode, home.changes, home.summer.held) == (AUTO, [], True)
    home.spell(COLD, COLD)  # heating: the hold ends; auto stays auto
    assert (home.season, home.mode, home.summer.held) == (Season.HEATING, AUTO, False)
    home.spell(WARM, WARM, WARM)  # the next summer switches off again
    assert (home.mode, home.changes) == (OFF, [(home.now, OFF)])


def test_a_hand_auto_that_ends_a_holiday_in_summer_holds_as_well() -> None:
    home = summer_home()
    home.hand(AWAY)
    home.spell(WARM, WARM)
    home.hand(AUTO)
    home.spell(WARM, WARM, WARM, WARM)
    assert (home.mode, home.changes) == (AUTO, [])


def test_a_hand_auto_in_summer_survives_an_outage_back_to_summer() -> None:
    home = summer_home()
    home.hand(AUTO)
    home.spell(None, None, None)
    assert (home.season, home.mode) == (Season.UNKNOWN, AUTO)
    home.spell(WARM, WARM, WARM)
    assert (home.season, home.mode, home.changes) == (Season.SUMMER, AUTO, [])
    assert home.summer.held


def test_a_hand_auto_set_during_an_outage_in_summer_holds_against_that_summer() -> None:
    home = summer_home()
    home.spell(None, None, None)
    home.notes.clear()
    assert (home.season, home.mode) == (Season.UNKNOWN, AUTO)  # S7 returned the own off
    home.hand(OFF)
    home.hand(AUTO)
    home.spell(WARM, WARM, WARM)
    assert (home.mode, home.changes[-1][1]) == (AUTO, AUTO)
    assert home.summer.held


def test_heating_unknown_summer_sets_off_over_a_non_held_auto() -> None:
    home = heating_home()
    home.spell(None, None, None)
    assert home.season is Season.UNKNOWN
    home.spell(WARM, WARM, WARM)
    assert (home.season, home.mode, home.changes) == (Season.SUMMER, OFF, [(home.now, OFF)])


def test_heating_unknown_summer_sets_off_over_a_hand_auto_of_the_heating_season() -> None:
    home = heating_home()
    home.hand(AUTO)
    home.spell(None, None, None)
    home.spell(WARM, WARM, WARM)
    assert (home.season, home.mode) == (Season.SUMMER, OFF)
    assert not home.summer.held


def test_a_hand_auto_in_the_heating_season_ends_its_hold_when_summer_begins() -> None:
    home = heating_home()
    home.hand(AUTO)
    assert home.summer.held
    home.spell(WARM, WARM, WARM)
    assert (home.mode, home.summer.held, home.summer.set_by) == (OFF, False, SetBy.SUMMER)


def test_a_hand_change_is_not_notified() -> None:
    home = summer_home()
    home.hand(AUTO)
    home.hand(OFF)
    home.hand(AWAY)
    home.spell(WARM)
    assert home.notes == []


def test_a_restored_auto_without_set_by_holds_nothing() -> None:
    home = heating_home()
    home.restart(HOUR, owner={})  # stored by a release before this one
    assert (home.summer.set_by, home.summer.held) == (SetBy.HAND, False)
    home.run(home.to_boundary(), COLD)
    home.spell(WARM, WARM, WARM)
    assert home.mode is OFF


@pytest.mark.parametrize("mode", [OFF, AWAY])
def test_a_restored_off_or_away_without_set_by_counts_as_set_by_hand(mode: HomeMode) -> None:
    home = summer_home() if mode is OFF else heating_home()
    home.mode = mode
    home.restart(HOUR, owner={})
    assert (home.summer.set_by, home.summer.held) == (SetBy.HAND, True)
    home.run(home.to_boundary(), COLD)
    home.spell(COLD, COLD, WARM, WARM, WARM)
    assert (home.mode, home.changes) == (mode, [])


# --- S7: missing data never switches the heating off ----------------------------------------------


def test_three_warm_days_with_a_missing_one_among_them_switch_nothing_off() -> None:
    home = heating_home()
    home.spell(WARM, None, WARM, WARM)
    assert (home.season, home.mode) == (Season.HEATING, AUTO)
    home.spell(WARM)
    assert (home.season, home.mode) == (Season.SUMMER, OFF)


def stop_after_the_last_day(home: Home, mean: float, stopped: timedelta) -> None:
    """A day at ``mean`` that ends while the controller does not look, and Home Assistant
    stopping just after it for ``stopped``: the start judges that day and the missing ones after
    it at once."""
    home.run(home.to_boundary() - timedelta(seconds=1), mean)
    home.now += timedelta(seconds=2)  # the controller had not looked since midnight
    home.restart(stopped)


@pytest.mark.parametrize("stopped_days", [1, 2])
def test_a_stop_after_the_third_warm_day_switches_nothing_off(stopped_days: int) -> None:
    """The third warm day and the missing days of the stop are judged together at the start: the
    missing days end the streak, so ``off`` is not set (S7), and the season stays."""
    home = heating_home()
    home.spell(17.0, 17.0)
    stop_after_the_last_day(home, 17.0, stopped_days * ONE_DAY)
    assert home.means()[-stopped_days - 1 :] == [17.0] + [None] * stopped_days
    assert (home.season, home.mode, home.changes) == (Season.HEATING, AUTO, [])
    assert home.notes_of("summer_mode") == []
    assert home.summer.warm == 0
    # Three new warm days do switch it off, and the notification names them, not the old ones.
    home.run(home.to_boundary(), 19.0)
    home.spell(19.5, 20.0)
    assert (home.season, home.mode) == (Season.SUMMER, OFF)
    (message,) = home.notes_of("summer_mode")
    assert "on 3 days in a row (19.0 °C, 19.5 °C, 20.0 °C)" in message


def test_a_long_stop_after_the_third_warm_day_counted_as_a_gap_switches_nothing_off() -> None:
    """With days of ten seconds a stop of five minutes is a run of whole days without a value,
    counted as one gap (S1); it ends the streak as a missing day does."""
    home = heating_home(config=SummerConfig(missing_days=100), length=timedelta(seconds=10))
    home.spell(17.0, 17.0)
    stop_after_the_last_day(home, 17.0, timedelta(minutes=5))
    assert any(isinstance(item, Gap) for item in home.judged)
    assert (home.season, home.mode, home.changes) == (Season.HEATING, AUTO, [])


def test_a_gap_after_the_third_warm_day_ends_the_streak_as_a_missing_day_does() -> None:
    """``judge`` takes what ``DayMeans.advance`` returns; a gap is a run of missing days."""
    summer = SummerMode(season=Season.HEATING, last_known=Season.HEATING, warm=2)
    start = MAY.astimezone(UTC)
    warm = Day(start=start, label="2026-05-04", hours=24.0, length_hours=24.0, mean=WARM)
    outcome = summer.judge([warm, Gap(2)], AUTO, SummerConfig(missing_days=10), start + ONE_DAY)
    assert (summer.season, outcome.mode, summer.warm, summer.missing) == (
        Season.HEATING,
        None,
        0,
        2,
    )


def test_a_judgement_of_several_days_ending_warm_switches_off() -> None:
    """A missing day before the warm streak, all in one judgement, does not stop it."""
    home = heating_home()
    home.value = None
    home.step()
    home.now += ONE_DAY
    home.value = WARM
    home.step()
    home.now += 3 * ONE_DAY
    home.step()
    assert home.means()[-4:] == [None, WARM, WARM, WARM]
    assert (home.season, home.mode) == (Season.SUMMER, OFF)


def test_a_stop_after_the_second_cold_day_names_the_cold_days() -> None:
    """The heating season begins on the second cold day; the missing day of the stop after it
    does not stop the summer mode's own off from returning to auto (S5; missing data fails
    warm), and the notification names the two cold days, not the missing one."""
    home = summer_home()
    home.spell(12.0)
    stop_after_the_last_day(home, 11.0, ONE_DAY)
    assert (home.season, home.mode) == (Season.HEATING, AUTO)
    (message,) = home.notes_of("summer_mode")
    assert "below 14 °C on 2 days in a row (12.0 °C, 11.0 °C)" in message


@pytest.mark.parametrize(
    ("mode", "by_hand", "after"),
    [
        (OFF, False, AUTO),  # the summer mode's own off returns to auto
        (OFF, True, OFF),
        (AWAY, True, AWAY),
        (AUTO, True, AUTO),
        (AUTO, False, AUTO),
    ],
)
def test_missing_days_make_the_season_unknown_in_every_home_mode(
    mode: HomeMode, by_hand: bool, after: HomeMode
) -> None:
    home = summer_home()
    if by_hand:
        home.hand(mode)
    else:
        home.mode = mode
    home.spell(None, None)
    assert home.season is Season.SUMMER
    home.spell(None)
    assert (home.season, home.mode) == (Season.UNKNOWN, after)
    (message,) = home.notes_of("season_unknown")
    assert ("back in auto" in message) is (after is not mode)
    home.spell(None, None, None, None)
    assert len(home.notes_of("season_unknown")) == 1  # once


def test_on_an_unknown_season_nothing_sets_off() -> None:
    home = summer_home()
    home.spell(None, None, None)
    assert (home.season, home.mode) == (Season.UNKNOWN, AUTO)
    home.spell(WARM, WARM, None, WARM, WARM, MILD, WARM, WARM)
    assert (home.season, home.mode) == (Season.UNKNOWN, AUTO)


def test_a_warm_spell_after_the_outage_sets_off_again() -> None:
    home = summer_home()
    home.spell(None, None, None)
    home.spell(WARM, WARM, WARM)
    assert (home.season, home.mode, home.summer.set_by) == (Season.SUMMER, OFF, SetBy.SUMMER)


def test_a_missing_day_ends_every_streak() -> None:
    home = heating_home()
    home.spell(WARM, WARM, None)
    assert (home.summer.warm, home.summer.cold) == (0, 0)
    home = summer_home()
    home.spell(COLD, None, COLD)
    assert (home.season, home.mode) == (Season.SUMMER, OFF)


def test_the_missing_days_are_configuration() -> None:
    home = summer_home(config=SummerConfig(missing_days=1))
    home.spell(None)
    assert (home.season, home.mode) == (Season.UNKNOWN, AUTO)


# --- without a summer: block ---------------------------------------------------------------------


def test_without_a_summer_block_its_own_off_returns_to_auto_once() -> None:
    home = summer_home()
    outcome = home.summer.unconfigured(home.mode)
    assert outcome.mode is AUTO
    (note,) = outcome.notifications
    assert note.key == "summer_mode"
    assert "no longer configured" in note.message
    assert "set the home mode to off" in note.message
    assert home.summer.set_by is SetBy.SUMMER
    assert home.summer.unconfigured(AUTO) == Outcome()


@pytest.mark.parametrize("mode", [OFF, AWAY, AUTO])
def test_without_a_summer_block_a_hand_change_stays(mode: HomeMode) -> None:
    home = summer_home()
    home.hand(mode)
    assert home.summer.unconfigured(mode) == Outcome()


def test_a_summer_block_added_again_starts_as_at_the_first_start() -> None:
    """Days without a summer block are not counted, so the season and the streaks from before
    are forgotten: the season is unknown, and the next warm spell switches off again."""
    home = summer_home()
    home.spell(COLD)
    home.mode = home.summer.unconfigured(home.mode).mode or home.mode
    assert (
        home.season,
        home.summer.since,
        home.summer.last_known,
        home.summer.cold,
        home.mode,
    ) == (Season.UNKNOWN, None, None, 0, AUTO)
    home.spell(WARM, WARM)
    assert home.mode is AUTO
    home.spell(WARM)
    assert (home.season, home.mode) == (Season.SUMMER, OFF)


# --- S8: across a restart -----------------------------------------------------------------------


def test_a_restart_in_the_middle_of_a_streak_continues_it() -> None:
    home = heating_home()
    home.spell(WARM, WARM)
    home.run(20 * HOUR, WARM)
    home.restart(timedelta(minutes=30))
    home.run(home.to_boundary(), WARM)  # 20 h + 3.5 h of 24: valid
    assert (home.season, home.mode) == (Season.SUMMER, OFF)


def test_the_season_and_its_since_the_streaks_and_the_days_are_restored() -> None:
    home = summer_home()
    since = home.summer.since
    home.spell(MILD, COLD)
    before = (home.summer.cold, [day.shown() for day in home.summer.days])
    home.restart(timedelta(minutes=1))
    assert (home.season, home.summer.since) == (Season.SUMMER, since)
    assert (home.summer.cold, [day.shown() for day in home.summer.days]) == before
    assert home.summer.last_known is Season.SUMMER


def test_the_running_days_sum_and_coverage_are_restored() -> None:
    home = Home()
    home.run(10 * HOUR, 30.0)
    home.restart(timedelta(minutes=10))
    assert (home.days.covered, home.days.weighted) == (10 * 3600, 30.0 * 10 * 3600)
    home.run(home.to_boundary(), 10.0)
    (day,) = [item for item in home.judged if isinstance(item, Day)]
    assert day.mean == pytest.approx((30 * 10 + 10 * (14 - 1 / 6)) / (24 - 1 / 6))


def test_set_by_and_the_hold_are_restored() -> None:
    home = summer_home()
    home.hand(AUTO)
    home.restart(HOUR)
    assert (home.summer.set_by, home.summer.held, home.summer.held_season) == (
        SetBy.HAND,
        True,
        Season.SUMMER,
    )
    home.run(home.to_boundary(), WARM)
    home.spell(WARM, WARM, WARM)
    assert home.mode is AUTO


def test_days_completed_while_stopped_are_judged_at_the_start() -> None:
    home = summer_home()
    home.restart(4 * ONE_DAY)
    # Stopped four days: the day of the stop and the next three are missing.
    assert (home.season, home.mode) == (Season.UNKNOWN, AUTO)
    assert home.changes == [(home.now, AUTO)]


def test_a_stop_just_after_midnight_loses_no_day() -> None:
    home = heating_home()
    home.spell(WARM, WARM)
    home.run(home.to_boundary() - timedelta(seconds=1), WARM)
    home.now += timedelta(seconds=2)  # the controller had not looked since midnight
    home.restart(timedelta(minutes=5))
    # The third warm day ended just before the stop: it is judged at the start.
    assert (home.season, home.mode) == (Season.SUMMER, OFF)


def test_unreadable_stored_state_starts_afresh() -> None:
    summer = SummerMode()
    summer.restore({"season": "spring", "warm": -2, "cold": "3", "days": [{"start": 1}]})
    assert (summer.season, summer.warm, summer.cold, summer.days) == (Season.UNKNOWN, 0, 0, [])
    summer.restore_owner(OFF, {"set_by": "robot"})
    assert (summer.set_by, summer.held) == (SetBy.HAND, True)


# --- S9: it says what it did ----------------------------------------------------------------------


def test_switching_off_says_why_with_the_means_and_how_to_undo_it() -> None:
    home = heating_home()
    home.spell(16.5, 17.0, 18.0)
    (message,) = home.notes_of("summer_mode")
    assert "(16.5 °C, 17.0 °C, 18.0 °C)" in message
    assert "at or above 16 °C on 3 days in a row" in message
    assert "set the home mode to auto" in message


def test_switching_back_to_auto_says_why_and_how_to_keep_it_off() -> None:
    home = summer_home()
    home.spell(12.0, 11.0)
    (message,) = home.notes_of("summer_mode")
    assert "below 14 °C on 2 days in a row (12.0 °C, 11.0 °C)" in message
    assert "set the home mode to off" in message


def test_a_day_without_the_outdoor_temperature_is_told_once_and_its_return() -> None:
    home = heating_home()
    home.run(10 * HOUR, 12.0)
    home.run(14 * HOUR, None)
    home.spell(None)
    (missing,) = home.notes_of("outdoor_temperature")
    assert "10.0 of its 24 hours" in missing
    home.spell(12.0)
    assert len(home.notes_of("outdoor_temperature")) == 2
    assert "is back" in home.notes_of("outdoor_temperature")[1]
    home.spell(12.0, 12.0)
    assert len(home.notes_of("outdoor_temperature")) == 2


def test_nothing_is_told_while_the_days_are_valid() -> None:
    home = heating_home()
    home.spell(*[MILD] * 5, COLD, COLD)
    assert home.notes == []


def test_the_season_unknown_is_told_with_whether_the_heating_went_back_to_auto() -> None:
    home = summer_home()
    home.spell(None, None, None)
    (message,) = home.notes_of("season_unknown")
    assert "back in auto" in message
    home = heating_home()
    home.spell(None, None, None)
    (message,) = home.notes_of("season_unknown")
    assert "stays as it is" in message


@pytest.mark.parametrize("mode", list(HomeMode))
def test_the_unknown_season_is_told_without_naming_the_home_mode(mode: HomeMode) -> None:
    home = summer_home()
    home.hand(mode)
    home.spell(None, None, None)
    (note,) = [note for note in home.notes if note.key == "season_unknown"]
    for language in ("en", "de"):
        assert not says_empty_home(written(note.message, language))


# --- the attributes -------------------------------------------------------------------------------


def test_the_streak_counts_towards_the_next_change() -> None:
    home = heating_home()
    home.spell(WARM, WARM)
    assert home.summer.streak == 2
    home = summer_home()
    home.spell(COLD)
    assert home.summer.streak == 1


def test_daily_means_show_the_last_seven_days() -> None:
    home = Home()
    home.spell(*[float(n) for n in range(10)])
    shown = [day.shown() for day in home.summer.days]
    assert [item["mean"] for item in shown] == [3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0]
    assert shown[-1] == {"date": "2026-05-13", "mean": 9.0, "hours": 24.0}


def test_the_config_defaults_are_the_owners_decisions() -> None:
    assert SummerConfig() == SummerConfig(
        summer_from=16.0,
        summer_days=3,
        heating_below=14.0,
        heating_days=2,
        min_coverage=0.75,
        missing_days=3,
    )
    assert replace(SummerConfig(), summer_days=4).summer_days == 4


def test_the_first_day_after_a_first_start_is_not_told_as_missing_but_the_next_is() -> None:
    home = Home(start=MAY + 14 * HOUR)  # set up in the afternoon: the day has 10 hours left
    home.run(home.to_boundary(), 12.0)
    assert home.means() == [None]
    assert home.notes == []
    home.spell(None)
    assert len(home.notes_of("outdoor_temperature")) == 1
