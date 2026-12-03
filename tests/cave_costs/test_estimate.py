"""The estimate between readings (rule K7, concept section 15.7) on synthetic seasons of the room
model, whose true heat is known (work package 28).

**The stated bound.** With the outdoor temperature from the table of long-term monthly means
(the default), each full day's estimate lies within 80 % of its month's mean true day of the
model's truth, and the season's absolute daily errors add up to at most 18 % of its true units.
With an outdoor temperature entity that shows the real hourly value, within 12 % and 3 %.

Why: the allocator counts the heat, which follows the room's temperature minus the real outdoor
temperature; the weight is the target minus the table's monthly mean. So a day's error is about
its weather's departure from the month's mean divided by the difference between inside and
outside: with departures of one standard deviation of 3 to 4 K (the seasons below; German winter
days depart from their month's mean by about that much) and about 17 K between inside and outside,
a typical day is 15 to 25 % off and the worst day of a season, about three standard deviations
of a weather that changes slowly, about 50 to 70 % (the seasons below: 44 to 69 %, and 10 to
16 % for the season's sum). With the real outdoor temperature what remains is
the room's lag behind its target (heat kept in the room through a setback), a few percent.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from fractions import Fraction
from functools import cache

import pytest

from cave_sim.room import RoomParameters
from cave_sim.season import Schedule, Season, Weather
from custom_components.cave_costs import estimate, model
from custom_components.cave_costs.counters import Hour
from custom_components.cave_costs.ledger import Ledger
from custom_components.cave_costs.money import cents
from custom_components.cave_costs.schema import Outdoor

from .seasons import (
    OFFSET,
    RADIATOR,
    ROOM,
    TZ,
    Run,
    config,
    count,
    read,
    reading_weights,
    real_outdoor,
    table_outdoor,
    winter,
)

TABLE_DAY_BOUND = 0.80
TABLE_SEASON_BOUND = 0.18
REAL_DAY_BOUND = 0.12
REAL_SEASON_BOUND = 0.03

SEASONS = {
    "ordinary": {},
    "another winter": {"weather": Weather(seed=2)},
    "a restless winter": {"weather": Weather(seed=3, day_sigma=4.0)},
    "a heavy room": {"parameters": RoomParameters(heating_per_hour=3.0, loss_per_hour=0.03)},
    "away and a window": {
        "schedule": Schedule(away=[(date(2025, 12, 20), date(2026, 1, 3))], window_minutes=15)
    },
    "2 K colder": {
        "weather": Weather(
            seed=4, anomalies={(y, m): -2.0 for y in (2025, 2026) for m in range(1, 13)}
        )
    },
}


@cache
def season(name: str) -> Season:
    return winter(**SEASONS[name])


def daily_errors(run: Run, days: estimate.Days) -> tuple[float, float]:
    """The worst full day's error as a share of its month's mean true day, and the season's
    absolute errors as a share of its true units."""
    truth = run.truth()
    first = run.times[0].astimezone(TZ).date() + timedelta(days=1)
    last = run.times[-1].astimezone(TZ).date() - timedelta(days=1)
    month_mean: dict[tuple[int, int], list[float]] = {}
    for day, units in truth.items():
        month_mean.setdefault((day.year, day.month), []).append(units)
    worst = absolute = total = 0.0
    day = first
    while day <= last:
        values = month_mean[(day.year, day.month)]
        mean = sum(values) / len(values)
        error = abs(days.raw[day] / 100 - truth[day])
        worst = max(worst, error / mean)
        absolute += error
        total += truth[day]
        day += timedelta(days=1)
    return worst, absolute / total


@pytest.mark.parametrize("name", list(SEASONS))
def test_the_estimate_of_each_day_is_within_the_stated_bound(name: str) -> None:
    run = read(season(name))
    days = estimate.radiator_days(run.chain, run.records, run.config.outdoor, run.times[-1], TZ)
    worst, share = daily_errors(run, days)
    assert worst <= TABLE_DAY_BOUND, (name, worst)
    assert share <= TABLE_SEASON_BOUND, (name, share)

    real = read(season(name), source=lambda s, c: real_outdoor(s))
    days = estimate.radiator_days(real.chain, real.records, real.config.outdoor, real.times[-1], TZ)
    worst, share = daily_errors(real, days)
    assert worst <= REAL_DAY_BOUND, (name, worst)
    assert share <= REAL_SEASON_BOUND, (name, share)


@pytest.mark.parametrize("name", list(SEASONS))
def test_the_days_add_up_to_each_reading_exactly(name: str) -> None:
    run = read(season(name))
    found = estimate.intervals(run.chain, run.records, run.config.outdoor, TZ)
    assert len(found) == len(run.times) - 1
    for interval in found:
        assert interval.how == estimate.DISTRIBUTED
        assert interval.raw is not None
        assert sum(interval.days_raw.values()) == cents(interval.raw)
    # And the radiator's days, where an interval ends within a day and the next begins in it.
    days = estimate.radiator_days(run.chain, run.records, run.config.outdoor, run.times[-1], TZ)
    read_units = Fraction(run.season.display(run.times[-1], OFFSET)) - run.season.display(
        run.times[0], OFFSET
    )
    assert sum(days.raw.values()) == cents(read_units)


@pytest.mark.parametrize("name", list(SEASONS))
def test_the_target_tracks_the_heat_better_than_the_thermostats_reading(name: str) -> None:
    """Concept section 15.7: the weight uses the room's target. The thermostat's own reading
    sits next to the radiator and reads high while it heats; as a weight it tracks the model's
    true heat no better, on every season."""
    by_target = read(season(name))
    days = estimate.radiator_days(
        by_target.chain, by_target.records, by_target.config.outdoor, by_target.times[-1], TZ
    )
    target_worst, target_share = daily_errors(by_target, days)
    by_reading = read(season(name))
    reading_weights(by_reading.season, by_reading.config, by_reading.records)
    days = estimate.radiator_days(
        by_reading.chain,
        by_reading.records,
        by_reading.config.outdoor,
        by_reading.times[-1],
        TZ,
    )
    reading_worst, reading_share = daily_errors(by_reading, days)
    assert target_share <= reading_share, (name, target_share, reading_share)
    assert target_worst <= reading_worst + 0.02, (name, target_worst, reading_worst)


def test_an_interval_without_weight_is_spread_evenly_and_changes_no_factor() -> None:
    """The home mode ``off`` from 1 March to 1 April, and the allocator still counted 60 units
    from the pipes: spread evenly over March, labelled so, and left out of the fit."""
    off = [(date(2026, 3, 1), date(2026, 4, 1))]
    quiet = winter(schedule=Schedule(off=off))
    without = read(quiet)
    pipes = read(
        quiet,
        extra=lambda instant: 60 if instant >= datetime(2026, 4, 1, tzinfo=TZ) else 0,
    )
    found = estimate.intervals(pipes.chain, pipes.records, pipes.config.outdoor, TZ)
    march = next(i for i in found if i.start.astimezone(TZ).date() == date(2026, 3, 1))
    assert march.how == estimate.EVENLY
    assert march.degree_hours == 0
    assert not march.fitted
    full_days = [
        units
        for day, units in march.days_raw.items()
        if date(2026, 3, 2) <= day <= date(2026, 3, 31) and day != date(2026, 3, 29)
    ]
    assert max(full_days) - min(full_days) <= 1  # hundredths: even up to the rounding
    assert sum(march.days_raw.values()) == cents(march.raw or Fraction(0))
    now = pipes.times[-1]
    with_pipes = estimate.season_fit(found, now, TZ)
    plain = estimate.season_fit(
        estimate.intervals(without.chain, without.records, without.config.outdoor, TZ), now, TZ
    )
    assert with_pipes is not None
    assert plain is not None
    assert with_pipes.raw == plain.raw
    assert march not in with_pipes.intervals


def test_the_factor_is_a_ratio_of_sums_over_the_seasons_intervals() -> None:
    run = read(season("ordinary"))
    found = estimate.intervals(run.chain, run.records, run.config.outdoor, TZ)
    fitted = estimate.fit(found)
    assert fitted is not None
    units = sum(float(i.raw or 0) for i in found)
    weight = sum(i.degree_hours for i in found)
    assert fitted.raw == pytest.approx(units / weight)
    ratios = [float(i.raw or 0) / i.degree_hours for i in found]
    assert fitted.raw != pytest.approx(sum(ratios) / len(ratios), rel=1e-6)
    spread = (
        sum(i.degree_hours * (float(i.raw or 0) / i.degree_hours - fitted.raw) ** 2 for i in found)
        / weight
    ) ** 0.5
    assert fitted.raw_spread == pytest.approx(spread)


def test_the_factor_uses_the_current_season_once_it_has_three_intervals() -> None:
    """Two winters; after the second winter's third interval only its intervals count, before
    it every interval so far does."""
    long = winter(start=date(2025, 10, 1), days=365 + 90)
    run = read(long)
    found = estimate.intervals(run.chain, run.records, run.config.outdoor, TZ)
    second = [i for i in found if i.start.astimezone(TZ).date() >= date(2026, 7, 1)]
    early = datetime(2026, 9, 15, tzinfo=TZ)  # two intervals of the new season
    late = datetime(2026, 12, 15, tzinfo=TZ)
    before = estimate.season_fit([i for i in found if i.end <= early], early, TZ)
    assert before == estimate.fit([i for i in found if i.end <= early])
    after = estimate.season_fit([i for i in found if i.end <= late], late, TZ)
    assert after == estimate.fit([i for i in second if i.end <= late])
    assert after != estimate.fit([i for i in found if i.end <= late])


def test_after_the_last_reading_the_factor_estimates_and_a_reading_replaces_it() -> None:
    full = season("ordinary")
    cut = datetime(2026, 2, 1, 10, tzinfo=TZ)
    times = [t for t in read(full).times if t <= cut]
    run = read(full, times=times)
    now = datetime(2026, 2, 20, 15, tzinfo=TZ)
    days = estimate.radiator_days(run.chain, run.records, run.config.outdoor, now, TZ)
    assert days.fit is not None
    day = date(2026, 2, 10)
    assert days.how[day] == {estimate.FACTOR}
    assert days.raw[day] == cents(Fraction(days.fit.raw * estimate_day_weight(run.records, day)))
    assert days.how[now.date()] == {estimate.FACTOR}
    assert date(2026, 2, 21) not in days.raw  # nothing after now
    # The next reading on 1 March replaces the estimate by distribution, exact to the reading.
    later = read(full, times=[*times, datetime(2026, 3, 1, 10, tzinfo=TZ)])
    after = estimate.radiator_days(
        later.chain, later.records, later.config.outdoor, datetime(2026, 3, 1, 10, tzinfo=TZ), TZ
    )
    assert after.how[day] == {estimate.DISTRIBUTED}
    found = estimate.intervals(later.chain, later.records, later.config.outdoor, TZ)
    february = next(i for i in found if i.start == cut)
    read_units = full.display(datetime(2026, 3, 1, 10, tzinfo=TZ)) - full.display(cut)
    assert february.raw == read_units
    assert sum(february.days_raw.values()) == cents(Fraction(read_units))


def estimate_day_weight(records: dict[int, Hour], day: date) -> float:
    start = datetime.combine(day, datetime.min.time(), tzinfo=TZ)
    return estimate.weights(start, start + timedelta(days=1), records, Outdoor(), TZ).total


def test_an_interval_across_an_exchange_is_distributed_as_one() -> None:
    """The allocator is exchanged on 15 January: the old one's final value and the new one's
    start value make the interval's units (rule K5), and they are spread as one."""
    full = season("ordinary")
    exchange_day = date(2026, 1, 15)
    exchange_at = datetime.combine(exchange_day, datetime.min.time(), tzinfo=TZ)
    final = full.display(exchange_at, OFFSET)
    cfg = config(
        radiators=[
            {
                "id": RADIATOR,
                "name": "Wohnzimmer Fenster",
                "room": ROOM,
                "allocator": {"serial": "90000001", "from": "2020-10-01"},
                "exchanges": [
                    {
                        "date": exchange_day.isoformat(),
                        "final_value": final,
                        "serial": "90000009",
                        "start_value": 0,
                    }
                ],
            }
        ]
    )
    ledger = Ledger()
    times = [datetime(2025, 12, 1, 10, tzinfo=TZ), datetime(2026, 2, 1, 10, tzinfo=TZ)]
    values = [full.display(times[0], OFFSET), full.display(times[1]) - full.display(exchange_at)]
    for instant, value in zip(times, values, strict=True):
        assert (
            ledger.record(
                cfg, RADIATOR, instant, Fraction(value), "dashboard", now=instant, tz=TZ
            ).status
            == "recorded"
        )
    chain = model.chain(cfg, cfg.radiators[0], ledger, TZ)
    records = count(full, table_outdoor(cfg)).hours[ROOM]
    (interval,) = estimate.intervals(chain, records, cfg.outdoor, TZ)
    expected = (final - values[0]) + values[1]
    assert interval.raw == expected
    assert interval.how == estimate.DISTRIBUTED
    assert sum(interval.days_raw.values()) == cents(Fraction(expected))
    assert date(2026, 1, 14) in interval.days_raw
    assert date(2026, 1, 16) in interval.days_raw


def test_a_radiator_without_readings_shows_no_estimate() -> None:
    cfg = config()
    chain = model.chain(cfg, cfg.radiators[0], Ledger(), TZ)
    days = estimate.radiator_days(chain, {}, cfg.outdoor, datetime(2026, 1, 1, tzinfo=TZ), TZ)
    assert days.raw == {}
    assert days.first is None


def test_without_the_heatings_hours_the_table_spreads_and_nothing_is_fitted() -> None:
    """Readings from before the counters began: spread by the table's degree-days, labelled so,
    and not fitted; the days still add up to the reading."""
    full = season("ordinary")
    run = read(full)
    late = count(full, table_outdoor(run.config))
    # Counters that began on 15 January know nothing of the hours before.
    begin = datetime(2026, 1, 15, tzinfo=TZ)
    records = {
        key: record for key, record in late.hours[ROOM].items() if key * 3600 >= begin.timestamp()
    }
    found = estimate.intervals(run.chain, records, run.config.outdoor, TZ)
    early = [i for i in found if i.end <= begin]
    later = [i for i in found if i.start >= begin]
    assert early
    assert later
    assert all(i.how == estimate.DEGREE_DAYS and not i.fitted for i in early)
    assert all(i.how == estimate.DISTRIBUTED and i.fitted for i in later)
    for interval in early:
        assert sum(interval.days_raw.values()) == cents(interval.raw or Fraction(0))
    # A room without a thermostat (no hours at all) is spread by the table too.
    (first, *_rest) = estimate.intervals(run.chain, None, run.config.outdoor, TZ)
    assert first.how == estimate.DEGREE_DAYS


def test_a_missing_reference_date_value_leaves_its_days_unknown() -> None:
    """An interval across the reference date without its value is not guessed (rule K3/K5)."""
    full = season("ordinary")
    cfg = config(reference_date="12-31")
    ledger = Ledger()
    times = [datetime(2025, 12, 1, 10, tzinfo=TZ), datetime(2026, 1, 1, 10, tzinfo=TZ)]
    ledger.record(cfg, RADIATOR, times[0], Fraction(500), "dashboard", now=times[0], tz=TZ)
    ledger.record(cfg, RADIATOR, times[1], Fraction(20), "dashboard", now=times[1], tz=TZ)
    chain = model.chain(cfg, cfg.radiators[0], ledger, TZ)
    records = count(full, table_outdoor(cfg)).hours[ROOM]
    days = estimate.radiator_days(chain, records, cfg.outdoor, times[1], TZ)
    assert date(2025, 12, 15) in days.unknown
    assert date(2025, 12, 15) not in days.raw
    assert days.problems


def test_settled_intervals_are_computed_once_and_give_the_same_days() -> None:
    """Intervals that end before the counters' running hour never change again; they are kept,
    and the days come out the same as computed afresh."""
    run = read(season("ordinary"))
    now = run.times[-1] + timedelta(days=3)
    settled = run.times[-2]
    cache: estimate.IntervalCache = {}
    first = estimate.radiator_days(
        run.chain, run.records, run.config.outdoor, now, TZ, cache=cache, settled=settled
    )
    assert len(cache) == len(run.times) - 2  # not the last interval, which ends after settled
    again = estimate.radiator_days(
        run.chain, run.records, run.config.outdoor, now, TZ, cache=cache, settled=settled
    )
    plain = estimate.radiator_days(run.chain, run.records, run.config.outdoor, now, TZ)
    assert first.raw == again.raw == plain.raw
    assert first.how == plain.how
    cached = next(iter(cache.values()))
    found = estimate.intervals(
        run.chain, run.records, run.config.outdoor, TZ, cache=cache, settled=settled
    )
    assert found[0] is cached
