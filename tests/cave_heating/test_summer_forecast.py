"""Rule S10 of concept section 5.7 in the pure module: the forecast ends summer early, and does
nothing else.

The forecast is given as the hourly values a weather entity's ``weather.get_forecasts`` returns,
times and °C. ``Home`` of ``test_summer.py`` plays the controller on simulated local days in
Europe/Berlin; ``forecast`` here does what the controller does after the day's judgement: it
forms the running day's and the next day's means and lets the summer mode judge them.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

import pytest

from custom_components.cave_heating.logic import HomeMode
from custom_components.cave_heating.summer import (
    FORECAST_DAYS_MOST,
    Day,
    DayClock,
    Season,
    SetBy,
    SummerConfig,
    SummerMode,
    forecast_means,
)
from tests.cave_heating.test_summer import COLD, HOUR, MAY, WARM, ZONE, Home

AUTO, AWAY, OFF = HomeMode.AUTO, HomeMode.AWAY, HomeMode.OFF
CLOCK = DayClock(timedelta(days=1), ZONE)
CHILLY = 9.0  # a forecast day's mean below heating_below (14.0)


def hourly(start: datetime, *means: float, hours: int = 24) -> list[tuple[datetime, float]]:
    """Hourly values from ``start`` on: ``hours`` of each mean in turn."""
    values: list[tuple[datetime, float]] = []
    at = start.astimezone(UTC)
    for mean in means:
        for _ in range(hours):
            values.append((at, mean))
            at += HOUR
    return values


def summer_home(config: SummerConfig | None = None) -> Home:
    """A home in summer at the start of a day, its home mode the summer mode's own off, with no
    notification yet."""
    home = Home(config)
    home.spell(WARM, WARM, WARM)
    assert (home.season, home.mode) == (Season.SUMMER, OFF)
    home.notes.clear()
    home.changes.clear()
    return home


def forecast(home: Home, values: Sequence[tuple[datetime, float]]) -> None:
    """The controller after the day's judgement: the forecast's days from the running day on."""
    days = forecast_means(
        values,
        home.clock,
        home.days.day_start,
        home.config.forecast_days,
        home.config.min_coverage,
    )
    outcome = home.summer.forecast(days, home.mode, home.config, home.now)
    if outcome.mode is not None:
        home.mode = outcome.mode
        home.changes.append((home.now, outcome.mode))
    home.notes.extend(outcome.notifications)


# --- a forecast day's mean ------------------------------------------------------------------------


def test_a_forecast_days_mean_is_the_mean_of_its_hours() -> None:
    start = MAY.astimezone(UTC)
    values = [(start + k * HOUR, float(k)) for k in range(48)]
    today, tomorrow = forecast_means(values, CLOCK, start, 2, 0.75)
    assert (today.mean, today.hours, today.length_hours) == (pytest.approx(11.5), 24.0, 24.0)
    assert (tomorrow.mean, tomorrow.label) == (pytest.approx(35.5), "2026-05-05")


def test_hours_outside_the_days_count_in_none_of_them() -> None:
    start = MAY.astimezone(UTC)
    values = [(start - HOUR, -50.0), *hourly(start, 10.0), (start + 48 * HOUR, -50.0)]
    (today,) = forecast_means(values, CLOCK, start, 1, 0.75)
    assert today.mean == pytest.approx(10.0)


def test_a_forecast_day_needs_min_coverage_of_its_hours() -> None:
    """18 of 24 hours count, 17 do not: as a measured day in S1."""
    start = MAY.astimezone(UTC)
    (day,) = forecast_means(hourly(start, 5.0, hours=18), CLOCK, start, 1, 0.75)
    assert (day.mean, day.hours) == (pytest.approx(5.0), 18.0)
    (day,) = forecast_means(hourly(start, 5.0, hours=17), CLOCK, start, 1, 0.75)
    assert (day.mean, day.valid, day.hours) == (None, False, 17.0)
    (day,) = forecast_means([], CLOCK, start, 1, 0.75)
    assert (day.mean, day.hours) == (None, 0.0)


def test_the_days_of_the_clock_changes_have_23_and_25_hours() -> None:
    spring = datetime(2026, 3, 29, tzinfo=ZONE).astimezone(UTC)
    (day,) = forecast_means(hourly(spring, 6.0, hours=23), CLOCK, spring, 1, 1.0)
    assert (day.length_hours, day.hours, day.mean) == (23.0, 23.0, pytest.approx(6.0))
    autumn = datetime(2026, 10, 25, tzinfo=ZONE).astimezone(UTC)
    (day,) = forecast_means(hourly(autumn, 6.0, hours=24), CLOCK, autumn, 1, 1.0)
    assert (day.length_hours, day.hours, day.mean) == (25.0, 24.0, None)
    (day,) = forecast_means(hourly(autumn, 6.0, hours=25), CLOCK, autumn, 1, 1.0)
    assert (day.hours, day.mean) == (25.0, pytest.approx(6.0))


def test_values_of_the_same_hour_count_once_and_broken_ones_not_at_all() -> None:
    start = MAY.astimezone(UTC)
    values = [
        *hourly(start, 10.0, hours=18),
        (start + timedelta(minutes=30), 40.0),  # a second value in the first hour
        (start + 20 * HOUR, float("nan")),
        (datetime(2026, 5, 4, 21), -40.0),  # no time zone
    ]
    (day,) = forecast_means(values, CLOCK, start, 1, 0.75)
    assert (day.hours, day.mean) == (18.0, pytest.approx(10.0))


def test_met_nos_48_hours_from_the_last_fetch_cover_the_running_day_and_the_next() -> None:
    """Met.no asked at 23:20 the evening before: its hourly forecast starts at the next hour,
    midnight, and holds 48 hours (``range_stop=49``), so both days are whole and there is no
    third. Asked three hours earlier, the next day still has 21 of 24 hours."""
    midnight = MAY.astimezone(UTC)
    days = forecast_means(hourly(midnight, 8.0, hours=48), CLOCK, midnight, 3, 0.75)
    assert [day.hours for day in days] == [24.0, 24.0, 0.0]
    days = forecast_means(hourly(midnight - 3 * HOUR, 8.0, hours=48), CLOCK, midnight, 2, 0.75)
    assert [day.hours for day in days] == [24.0, 21.0]
    assert all(day.valid for day in days)
    assert FORECAST_DAYS_MOST == 2


# --- S10: the forecast ends summer early ----------------------------------------------------------


def test_a_cold_forecast_for_today_and_tomorrow_ends_summer_at_once() -> None:
    home = summer_home()
    home.day(WARM)  # the day just judged was still warm
    forecast(home, hourly(home.now, CHILLY, CHILLY - 1))
    assert home.season is Season.HEATING
    assert home.summer.since == home.now
    assert home.changes == [(home.now, AUTO)]
    assert home.summer.set_by is SetBy.SUMMER
    (message,) = home.notes_of("summer_mode")
    assert message.startswith("Heating season: the heating is on again (home mode auto).")
    assert "The forecast gives a daily mean outdoor temperature below 14 °C" in message
    assert "today and the next day (2026-05-08: 9.0 °C, 2026-05-09: 8.0 °C)" in message
    assert "without waiting for 2 measured cold days" in message


def test_the_measured_rule_would_have_waited_two_days() -> None:
    """The same cold days without a forecast: auto only after both have ended."""
    home = summer_home()
    start = home.now
    forecast(home, [])
    assert (home.season, home.mode) == (Season.SUMMER, OFF)
    home.spell(CHILLY, CHILLY - 1)
    assert home.changes == [(start + 2 * timedelta(days=1), AUTO)]


@pytest.mark.parametrize(
    ("today", "tomorrow"),
    [(CHILLY, 14.0), (14.0, CHILLY), (CHILLY, 15.0), (15.0, CHILLY)],
    ids=["tomorrow at the threshold", "today at the threshold", "tomorrow mild", "today mild"],
)
def test_every_forecast_day_must_be_below_heating_below(today: float, tomorrow: float) -> None:
    home = summer_home()
    forecast(home, hourly(home.now, today, tomorrow))
    assert (home.season, home.mode, home.notes) == (Season.SUMMER, OFF, [])


def test_a_forecast_day_with_too_few_hours_ends_nothing() -> None:
    """Met.no's hourly forecast has no third day; two days asked of a forecast with 40 hours
    leave the next day at 16 of 24 hours, too few."""
    home = summer_home()
    forecast(home, hourly(home.now, CHILLY, hours=40))
    assert (home.season, home.mode, home.notes) == (Season.SUMMER, OFF, [])


def test_forecast_days_1_needs_only_today() -> None:
    home = summer_home(SummerConfig(forecast_days=1))
    forecast(home, hourly(home.now, CHILLY, WARM))
    assert (home.season, home.mode) == (Season.HEATING, AUTO)
    (message,) = home.notes_of("summer_mode")
    assert f"below 14 °C for today ({home.clock.label(home.now)}: 9.0 °C)" in message


def test_forecast_days_0_uses_no_forecast() -> None:
    home = summer_home(SummerConfig(forecast_days=0))
    forecast(home, hourly(home.now, CHILLY, CHILLY))
    assert (home.season, home.mode, home.notes) == (Season.SUMMER, OFF, [])


def test_fewer_days_than_forecast_days_end_nothing() -> None:
    home = summer_home()
    days = forecast_means(hourly(home.now, CHILLY), home.clock, home.days.day_start, 1, 0.75)
    outcome = home.summer.forecast(days, home.mode, home.config, home.now)
    assert (outcome.mode, outcome.notifications, home.season) == (None, (), Season.SUMMER)


def test_the_forecast_never_begins_summer() -> None:
    """A warm forecast in the heating season changes nothing: summer begins on measured days."""
    home = Home()
    home.spell(COLD, COLD)
    assert home.season is Season.HEATING
    home.notes.clear()
    for value in (WARM, CHILLY):
        forecast(home, hourly(home.now, value, value))
        assert (home.season, home.mode, home.notes) == (Season.HEATING, AUTO, [])


def test_the_forecast_never_ends_an_unknown_season() -> None:
    home = summer_home()
    home.spell(None, None, None)
    assert (home.season, home.mode) == (Season.UNKNOWN, AUTO)
    home.notes.clear()
    forecast(home, hourly(home.now, CHILLY, CHILLY))
    assert (home.season, home.mode, home.notes) == (Season.UNKNOWN, AUTO, [])


def test_the_first_start_season_unknown_is_not_set_by_the_forecast() -> None:
    home = Home()
    forecast(home, hourly(home.now, CHILLY, CHILLY))
    assert (home.season, home.summer.since, home.notes) == (Season.UNKNOWN, None, [])


def test_summer_begins_again_only_after_summer_days_new_warm_days() -> None:
    """The forecast was wrong: the days stay warm. The warm streak began again at the forecast's
    change, so one or two warm days do not switch the heating off again; the third does."""
    home = summer_home()
    forecast(home, hourly(home.now, CHILLY, CHILLY))
    assert (home.season, home.summer.warm) == (Season.HEATING, 0)
    home.changes.clear()
    home.spell(WARM, WARM)
    assert (home.season, home.mode, home.changes) == (Season.HEATING, AUTO, [])
    home.day(WARM)
    assert (home.season, home.mode) == (Season.SUMMER, OFF)


def test_a_hand_off_in_summer_stays_off_and_the_season_is_told() -> None:
    home = summer_home()
    home.hand(OFF)
    forecast(home, hourly(home.now, CHILLY, CHILLY))
    assert (home.season, home.mode, home.changes) == (Season.HEATING, OFF, [])
    assert home.summer.set_by is SetBy.HAND
    (message,) = home.notes_of("heating_season")
    assert "the heating stays off: its home mode off was set by hand" in message
    assert "The forecast gives a daily mean outdoor temperature below 14 °C" in message


def test_a_hand_auto_in_summer_stays_auto_and_its_hold_ends() -> None:
    """S6: the season changed, so the hold ends; the home mode was auto and stays auto."""
    home = summer_home()
    home.hand(AUTO)
    assert home.summer.held
    forecast(home, hourly(home.now, CHILLY, CHILLY))
    assert (home.season, home.mode, home.changes, home.notes) == (Season.HEATING, AUTO, [], [])
    assert not home.summer.held


def test_away_is_never_changed() -> None:
    home = summer_home()
    home.hand(AWAY)
    forecast(home, hourly(home.now, CHILLY, CHILLY))
    assert (home.season, home.mode, home.changes, home.notes) == (Season.HEATING, AWAY, [], [])


def test_the_forecast_counts_in_no_streak_and_no_daily_mean() -> None:
    home = summer_home()
    cold, missing, kept = home.summer.cold, home.summer.missing, list(home.summer.days)
    forecast(home, hourly(home.now, CHILLY, CHILLY))
    assert (home.summer.cold, home.summer.missing, home.summer.days) == (cold, missing, kept)


def test_the_season_the_forecast_set_is_restored_after_a_restart() -> None:
    home = summer_home()
    forecast(home, hourly(home.now, CHILLY, CHILLY))
    stored = home.summer.to_dict()
    again = SummerMode()
    again.restore(stored)
    assert (again.season, again.since, again.last_known, again.warm) == (
        Season.HEATING,
        home.now,
        Season.HEATING,
        0,
    )


def test_a_day_object_is_what_the_notification_names() -> None:
    """Forecast days are ``Day`` values like measured ones, labelled by the clock."""
    start = MAY.astimezone(UTC)
    (day,) = forecast_means(hourly(start, 7.25), CLOCK, start, 1, 0.75)
    assert day == Day(start=start, label="2026-05-04", hours=24.0, length_hours=24.0, mean=7.25)
