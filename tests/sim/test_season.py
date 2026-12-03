"""Synthetic heating seasons from the room model (``cave_sim.season``, work package 28)."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from cave_sim.season import BERLIN, LONG_TERM_MEANS, Schedule, SeasonSpec, Weather, simulate

START = date(2025, 12, 1)


def month_mean(hours: list[float]) -> float:
    return sum(hours) / len(hours)


def test_a_season_is_the_same_for_the_same_specification() -> None:
    spec = SeasonSpec(START, 10)
    assert simulate(spec) == simulate(spec)
    other = simulate(SeasonSpec(START, 10, weather=Weather(seed=9)))
    assert other.hours != simulate(spec).hours


def test_each_months_real_mean_is_its_mean_plus_its_anomaly() -> None:
    season = simulate(SeasonSpec(START, 31 + 31, weather=Weather(anomalies={(2026, 1): -2.0})))
    by_month: dict[int, list[float]] = {}
    for hour in season.hours:
        by_month.setdefault(hour.start.astimezone(BERLIN).month, []).append(hour.outdoor)
    assert month_mean(by_month[12]) == pytest.approx(LONG_TERM_MEANS[12], abs=0.05)
    assert month_mean(by_month[1]) == pytest.approx(LONG_TERM_MEANS[1] - 2.0, abs=0.05)
    # The days do depart from the mean.
    assert max(by_month[1]) - min(by_month[1]) > 8


def test_the_schedule_shows_as_the_heatings_reasons_and_targets() -> None:
    season = simulate(SeasonSpec(START, 2, schedule=Schedule(window_minutes=15)))
    day = [c for c in season.changes if c.at.astimezone(BERLIN).date() == START]
    assert [(c.at.astimezone(BERLIN).strftime("%H:%M"), c.reason, c.target) for c in day] == [
        ("00:00", "eco", 17.0),
        ("06:00", "comfort", 21.0),
        ("07:30", "window", 21.0),
        ("07:50", "comfort", 21.0),
        ("22:00", "eco", 17.0),
    ]


def test_no_heat_while_the_radiators_are_off_and_more_when_it_is_colder() -> None:
    off = Schedule(off=[(START, START + timedelta(days=1))])
    season = simulate(SeasonSpec(START, 4, schedule=off))
    days = season.true_units_by_day()
    assert days[START] == 0
    assert days[START + timedelta(days=3)] > 0
    warm = simulate(SeasonSpec(START, 10, weather=Weather(anomalies={(2025, 12): 4.0})))
    cold = simulate(SeasonSpec(START, 10, weather=Weather(anomalies={(2025, 12): -4.0})))
    assert sum(cold.true_units_by_day().values()) > 1.2 * sum(warm.true_units_by_day().values())


def test_the_display_counts_whole_units_and_only_up() -> None:
    season = simulate(SeasonSpec(START, 5))
    instants = [season.start + timedelta(hours=h) for h in range(0, 5 * 24, 7)]
    values = [season.display(instant, 100) for instant in instants]
    assert values == sorted(values)
    assert all(isinstance(value, int) for value in values)
    assert values[0] == 100
    end = datetime(2025, 12, 6, tzinfo=BERLIN)
    assert season.units_until(end) == pytest.approx(sum(season.true_units_by_day().values()))
