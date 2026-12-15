"""The calculator for the heating (rule K9, concept section 15.7) on synthetic seasons of the room
model with a known truth (work package 28)."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from fractions import Fraction
from functools import cache
from typing import Any

import pytest

from cave_sim.room import RoomParameters
from cave_sim.season import Schedule, Season, Weather
from custom_components.cave_costs import calculator as calc
from custom_components.cave_costs import counters, estimate, model
from custom_components.cave_costs.calculator import Question
from custom_components.cave_costs.ledger import Ledger
from custom_components.cave_costs.schema import with_follows_away

from .seasons import OFFSET, ROOM, TZ, Run, config, count, monthly, read, table_outdoor, winter

NOW = datetime(2026, 5, 1, 12, tzinfo=TZ)
DEC_1 = datetime(2025, 12, 1, 10, tzinfo=TZ)
WINTER = (date(2025, 10, 1), date(2026, 4, 30))
COLD = Weather(seed=4, anomalies={(y, m): -2.0 for y in (2025, 2026) for m in range(1, 13)})
HEAVY = RoomParameters(heating_per_hour=3.0, loss_per_hour=0.03)


@cache
def ordinary() -> Season:
    return winter()


def ask(run: Run, change: str, amount: float, **extra: Any) -> calc.Answer:
    extra.setdefault("start", WINTER[0])
    extra.setdefault("end", WINTER[1])
    return calc.calculate(
        run.config, run.chains, run.hours, Question(change, amount, **extra), NOW, TZ
    )


def at_days(*days: float) -> list[datetime]:
    return [DEC_1 + timedelta(days=d) for d in days]


# --- the boundary of K9 ------------------------------------------------------------------------


def test_it_answers_at_90_days_with_three_intervals() -> None:
    run = read(ordinary(), times=at_days(0, 30, 60, 90))
    answer = ask(run, calc.COMFORT_TEMPERATURE, -1)
    assert answer.answered, answer.missing
    assert answer.units is not None
    assert answer.units < 0


def test_it_refuses_at_89_days_and_says_what_is_missing() -> None:
    run = read(ordinary(), times=at_days(0, 30, 60, 89))
    answer = ask(run, calc.COMFORT_TEMPERATURE, -1)
    assert not answer.answered
    assert answer.units is None
    (missing,) = answer.missing
    assert "3 reading interval(s)" in missing
    assert "89.0 days" in missing
    assert "at least 3 covering 90 days" in missing


def test_it_refuses_with_two_intervals_however_long() -> None:
    run = read(ordinary(), times=at_days(0, 60, 120))
    answer = ask(run, calc.COMFORT_TEMPERATURE, -1)
    assert not answer.answered
    assert "2 reading interval(s)" in answer.missing[0]


def test_intervals_without_degree_hours_do_not_count_towards_the_boundary() -> None:
    """Three intervals over 90 days, but one has no weight (the home ``off``): refused."""
    quiet = winter(schedule=Schedule(off=[(date(2025, 12, 31), date(2026, 1, 31))]))
    run = read(quiet, times=at_days(0, 30, 61, 91, 121))
    answer = ask(run, calc.COMFORT_TEMPERATURE, -1, start=date(2025, 12, 1), end=date(2026, 3, 2))
    assert not answer.answered
    assert "2 reading interval(s)" in answer.missing[0]


def test_only_intervals_inside_the_period_count() -> None:
    run = read(ordinary(), times=at_days(0, 30, 60, 90))
    answer = ask(run, calc.COMFORT_TEMPERATURE, -1, start=date(2025, 12, 2), end=date(2026, 3, 1))
    assert not answer.answered


# --- the answer ------------------------------------------------------------------------------


def test_the_answer_is_the_factor_times_the_changed_degree_hours_with_the_fits_range() -> None:
    run = read(ordinary())
    answer = ask(run, calc.ECO_TEMPERATURE, -2)
    assert answer.answered
    found = estimate.intervals(run.chain, run.records, run.config.outdoor, TZ)
    fitted = estimate.fit(found)
    assert fitted is not None
    assert answer.degree_hours is not None
    assert answer.degree_hours_changed is not None
    difference = answer.degree_hours_changed - answer.degree_hours
    # Eco 2 K lower over the eco hours: about 2 K times the eco hours of the period.
    assert difference < 0
    assert answer.units == pytest.approx(fitted.raw * difference, abs=0.5)
    low, high = answer.units_range or (0.0, 0.0)
    assert low == pytest.approx((fitted.raw + fitted.raw_spread) * difference, abs=0.5)
    assert high == pytest.approx((fitted.raw - fitted.raw_spread) * difference, abs=0.5)
    assert low < answer.units < high
    read_units = sum(float(i.raw or 0) for i in found)
    assert answer.read_units == pytest.approx(read_units)
    assert answer.percent == pytest.approx(answer.units / read_units * 100, abs=0.05)
    assert answer.basis == "raw"
    # Without a price, no euros, and it says why.
    assert answer.euros is None
    assert answer.not_priced is not None
    assert answer.not_priced.startswith(f"no price covers {WINTER[0]} to 2026-04-")


def test_no_change_changes_nothing() -> None:
    run = read(ordinary())
    for change in calc.CHANGES:
        answer = ask(run, change, 0)
        assert answer.answered
        assert answer.units == 0
        assert answer.units_range == (0, 0)


def test_a_warmer_comfort_costs_more_and_a_cooler_one_saves() -> None:
    run = read(ordinary())
    warmer = ask(run, calc.COMFORT_TEMPERATURE, 1)
    cooler = ask(run, calc.COMFORT_TEMPERATURE, -1)
    assert warmer.units is not None
    assert cooler.units is not None
    assert warmer.units > 0 > cooler.units


def test_away_for_days_saves_in_proportion_to_the_days() -> None:
    run = read(ordinary())
    one = ask(run, calc.AWAY_DAYS, 7)
    two = ask(run, calc.AWAY_DAYS, 14)
    assert one.units is not None
    assert two.units is not None
    assert one.units < 0
    assert two.units == pytest.approx(2 * one.units, abs=0.02)


def test_days_away_change_nothing_in_a_room_that_keeps_its_schedule_while_away() -> None:
    """A room with ``follows_away: false`` (concept section 5.3, row 5) is never at the away
    temperature, so days away change nothing in it, and the answer says why; the other
    changes are answered as for any room."""
    run = read(ordinary())
    heating = {"rooms": [{"id": ROOM, "follows_away": False}]}
    kept = replace(run, config=with_follows_away(run.config, heating))
    assert kept.config.rooms[0].follows_away is False
    answer = ask(kept, calc.AWAY_DAYS, 7)
    assert answer.answered, answer.missing
    assert (answer.units, answer.units_range, answer.percent) == (0, (0, 0), 0)
    assert answer.degree_hours == answer.degree_hours_changed
    assert answer.caveats[0] == (
        "Wohnzimmer keeps its schedule while the home is away (follows_away: false in "
        "heating.yaml), so days away change nothing in it."
    )
    assert calc.CAVEAT_SETBACK not in answer.caveats
    assert (
        ask(run, calc.AWAY_DAYS, 7).units
        == ask(
            replace(run, config=with_follows_away(run.config, {"rooms": [{"id": ROOM}]})),
            calc.AWAY_DAYS,
            7,
        ).units
    ), "without the key, as before"
    eco = ask(kept, calc.ECO_TEMPERATURE, -2)
    assert eco.units == ask(run, calc.ECO_TEMPERATURE, -2).units
    assert not any("follows_away" in caveat for caveat in eco.caveats)


def test_it_answers_with_the_true_saving_of_a_cooler_comfort_within_its_model() -> None:
    """The room model run again at comfort 20 instead of 21: the calculator's figure, with the
    real outdoor temperatures entered, lies within 10 % of the model's true saving."""
    season = ordinary()
    run = read(season, config(outdoor_temperatures={"months": real_means(season)}))
    answer = ask(run, calc.COMFORT_TEMPERATURE, -1)
    cooler = winter(schedule=Schedule(comfort=20.0))
    true = true_change(season, cooler, run)
    assert answer.units is not None
    assert answer.units == pytest.approx(true, rel=0.10)


def real_means(season: Season) -> dict[str, dict[str, float]]:
    """The season's real monthly means, as the owner enters them from DWD."""
    found: dict[str, list[float]] = {}
    for hour in season.hours:
        local = hour.start.astimezone(TZ)
        found.setdefault(f"{local.year:04d}-{local.month:02d}", []).append(hour.outdoor)
    return {month: {"mean": round(sum(v) / len(v), 1)} for month, v in found.items()}


def true_change(before: Season, after: Season, run: Run) -> float:
    first, last = run.times[0], run.times[-1]
    return (after.units_until(last) - after.units_until(first)) - (
        before.units_until(last) - before.units_until(first)
    )


def test_a_colder_winter_on_the_table_overstates_the_saving_and_its_real_values_do_not() -> None:
    """Concept section 15.7: a month 2 K colder than the table's mean, at about 15 K between
    inside and outside, makes the stated saving about 13 % too large; entering the real monthly
    values removes most of it. December to February, every month 2 K colder."""
    cold = winter(weather=COLD)
    period = {"start": date(2025, 12, 1), "end": date(2026, 3, 1)}
    on_table = ask(read(cold), calc.COMFORT_TEMPERATURE, -1, **period)
    entered = ask(
        read(cold, config(outdoor_temperatures={"months": real_means(cold)})),
        calc.COMFORT_TEMPERATURE,
        -1,
        **period,
    )
    # The same weather without the anomaly, on the table, which is then right on average.
    usual = ask(read(winter(weather=Weather(seed=4))), calc.COMFORT_TEMPERATURE, -1, **period)
    assert on_table.units is not None
    assert entered.units is not None
    assert usual.units is not None
    assert 1.08 <= on_table.units / entered.units <= 1.18
    assert entered.units / usual.units == pytest.approx(1.0, abs=0.03)
    assert on_table.caveats[0] == calc.CAVEAT_OUTDOOR
    assert calc.CAVEAT_OUTDOOR not in entered.caveats


@pytest.mark.parametrize("parameters", [None, HEAVY], ids=["ordinary room", "heavy room"])
def test_a_longer_setback_saves_less_than_its_degree_hours_say_and_it_says_so(
    parameters: RoomParameters | None,
) -> None:
    """Two comfort hours less a day (from 07:00 to 21:00 instead of 06:00 to 22:00), run again
    in the room model: the room keeps heat into the setback, so the true saving is smaller than
    the calculator's, and the calculator names that first among what it leaves out."""
    extra = {"parameters": parameters} if parameters else {}
    season = winter(**extra)
    run = read(season, config(outdoor_temperatures={"months": real_means(season)}))
    answer = ask(run, calc.COMFORT_HOURS, -2)
    shorter = winter(schedule=Schedule(comfort_start=7.0, comfort_end=21.0), **extra)
    true = true_change(season, shorter, run)
    assert answer.units is not None
    assert true < 0
    assert answer.units < true  # a larger saving than the model's
    assert answer.caveats[0] == calc.CAVEAT_SETBACK
    assert calc.CAVEAT_WALLS not in answer.caveats


def test_a_warmer_comfort_names_the_walls_but_not_a_setback() -> None:
    run = read(ordinary())
    answer = ask(run, calc.COMFORT_TEMPERATURE, 1)
    assert calc.CAVEAT_SETBACK not in answer.caveats
    assert calc.CAVEAT_WALLS in answer.caveats
    assert answer.caveats[-1].startswith("A widely repeated rule of thumb")


# --- euros of the price's kind ------------------------------------------------------------------

RATED = [
    {
        "id": "living_window",
        "name": "Wohnzimmer Fenster",
        "room": ROOM,
        "allocator": {"serial": "90000001", "from": "2020-10-01"},
        "ratings": [{"from": "2020-10-01", "scale": "unit", "factor": "1.5"}],
    }
]


def test_with_a_price_it_answers_in_euros_of_the_prices_kind() -> None:
    cfg = config(
        radiators=RATED,
        prices=[{"from": "2025-07-01", "price_per_unit": "0.09", "source": "landlord"}],
    )
    answer = ask(read(ordinary(), cfg), calc.COMFORT_TEMPERATURE, -1)
    assert answer.basis == "rated"
    assert answer.units is not None
    assert answer.euros == pytest.approx(answer.units * 0.09, abs=0.01)
    assert answer.euros_kind == "provisional"
    low, high = answer.euros_range or (0.0, 0.0)
    assert low < answer.euros < high


def test_without_a_known_factor_a_price_gives_no_euros() -> None:
    cfg = config(prices=[{"from": "2025-07-01", "price_per_unit": "0.09", "source": "landlord"}])
    answer = ask(read(ordinary(), cfg), calc.COMFORT_TEMPERATURE, -1)
    assert answer.answered
    assert answer.euros is None
    assert answer.not_priced == "the scale or rating factor of an allocator is unknown"


def test_the_rough_scale_prices_raw_units_as_rough() -> None:
    run = read(ordinary())
    rough = model.Rough(
        price=Fraction("0.1"),
        base_per_day=Fraction(1),
        rated=False,
        yearly_units=Fraction(1000),
        extrapolated=True,
        note="",
    )
    answer = calc.calculate(
        run.config,
        run.chains,
        run.hours,
        Question(calc.COMFORT_TEMPERATURE, -1, None, *WINTER),
        NOW,
        TZ,
        rough,
    )
    assert answer.euros_kind == "rough"
    assert answer.units is not None
    assert answer.euros == pytest.approx(answer.units * 0.1, abs=0.01)


# --- the period and the rooms -------------------------------------------------------------------


def test_the_default_period_is_the_last_complete_heating_season_with_readings() -> None:
    run = read(ordinary())
    # Before the season is complete (May 2026): everything since readings began.
    assert calc.default_period(run.chains, NOW, TZ) == (run.times[0].date(), NOW.date())
    # Once it is (August 2026): the season from 1 July 2025 to 30 June 2026.
    later = datetime(2026, 8, 1, tzinfo=TZ)
    assert calc.default_period(run.chains, later, TZ) == (date(2025, 7, 1), date(2026, 6, 30))
    answer = calc.calculate(
        run.config, run.chains, run.hours, Question(calc.COMFORT_TEMPERATURE, -1), later, TZ
    )
    assert answer.answered
    assert answer.period == (date(2025, 7, 1), date(2026, 6, 30))


def test_a_room_of_its_own_has_no_degree_hours_and_is_named() -> None:
    cfg = config(
        rooms=[{"id": "hall", "name": "Flur"}],
        radiators=[
            *RATED,
            {
                "id": "hall_radiator",
                "name": "Flur",
                "room": "hall",
                "allocator": {"serial": "90000002", "from": "2020-10-01"},
            },
        ],
    )
    run = read(ordinary(), cfg)
    every = ask(run, calc.COMFORT_TEMPERATURE, -1)
    assert every.answered
    assert every.excluded == [
        "Flur (Flur): the system does not drive its radiators, so it has no degree-hours"
    ]
    hall = ask(run, calc.COMFORT_TEMPERATURE, -1, room="hall")
    assert not hall.answered
    assert hall.missing == every.excluded
    unknown = ask(run, calc.COMFORT_TEMPERATURE, -1, room="cellar")
    assert unknown.missing == ['"cellar" is not a room of the cost configuration']


def test_the_answer_as_a_dict_is_what_the_service_returns() -> None:
    run = read(ordinary())
    shown = ask(run, calc.COMFORT_TEMPERATURE, -1).as_dict()
    assert shown["status"] == "answered"
    assert shown["room"] == "all"
    assert shown["unit_of_change"] == "K"
    assert shown["period"] == ["2025-10-01", "2026-04-30"]
    refused = ask(read(ordinary(), times=at_days(0, 30)), calc.COMFORT_TEMPERATURE, -1).as_dict()
    assert refused["status"] == "refused"
    assert refused["units"] is None
    assert refused["missing"]


def test_a_temperature_change_shifts_only_its_reasons_hours_by_the_kelvin() -> None:
    """Eco 2 K lower, with the same outdoor temperatures: the degree-hours fall by 2 K times the
    eco hours of the period's intervals, as long as eco stays above the outdoor temperature."""
    run = read(ordinary())
    answer = ask(run, calc.ECO_TEMPERATURE, -2)
    found = estimate.intervals(run.chain, run.records, run.config.outdoor, TZ)
    keys = {
        key
        for interval in found
        for key in range(counters.hour_key(interval.start), counters.hour_key(interval.end))
    }
    eco_hours = sum(run.records[key].reason_hours("eco")[0] for key in keys)
    assert answer.degree_hours is not None
    assert answer.degree_hours_changed is not None
    assert answer.degree_hours_changed - answer.degree_hours == pytest.approx(
        -2 * eco_hours, rel=0.001
    )


def _hour(outdoor: float, **reasons: tuple[float, float]) -> counters.Hour:
    """An hour's record: per reason its hours and target, the outdoor temperature over it."""
    return counters.Hour(
        seen=1.0,
        outdoor_sum=outdoor,
        reasons={reason: [hours, hours * target] for reason, (hours, target) in reasons.items()},
        setpoints={"comfort": [1.0, 21.0], "eco": [1.0, 17.0], "away": [1.0, 15.0]},
    )


def test_pre_heat_hours_change_with_the_comfort_temperature_and_go_away_with_days_away() -> None:
    """Concept section 5.9: a pre-heat runs at the comfort target, so the calculator treats its
    hours as the comfort setpoint's: a comfort temperature 1 K lower lowers them too, and a day
    in away spends them at the away temperature; eco 1 K lower leaves them as they are."""
    records = {
        0: _hour(1.0, eco=(0.5, 17.0), preheat=(0.5, 21.0)),
        1: _hour(1.0, comfort=(1.0, 21.0)),
    }
    keys = [0, 1]
    base, cooler = calc._changed(Question(calc.COMFORT_TEMPERATURE, -1), records, keys, TZ)
    assert base == pytest.approx(0.5 * 16 + 0.5 * 20 + 20)
    assert cooler - base == pytest.approx(-1.5)
    _base, eco = calc._changed(Question(calc.ECO_TEMPERATURE, -1), records, keys, TZ)
    assert eco - base == pytest.approx(-0.5)
    _base, away = calc._changed(Question(calc.AWAY_DAYS, 1), records, keys, TZ)
    # Every hour at 15 °C: eco 0.5 h x 2 K, pre-heat 0.5 h x 6 K, comfort 1 h x 6 K less.
    assert away - base == pytest.approx(-(0.5 * 2 + 0.5 * 6 + 6))


def test_shorter_comfort_hours_are_taken_at_the_edges_of_the_comfort_time() -> None:
    """One day, comfort from 06:00 to 22:00 at 21, eco at 17 otherwise, 19 °C outdoors from 10:00
    to 18:00 and 0 °C otherwise (an outdoor entity): two comfort hours less take the hours next
    to eco, 06:00 and 21:00, which save 4 degree-hours each; one at noon would save 2."""
    day = datetime(2026, 1, 12, tzinfo=TZ)
    records: dict[int, counters.Hour] = {}
    for hour in range(24):
        record = counters.Hour()
        comfort = 6 <= hour < 22
        state = counters.Observed(
            "comfort" if comfort else "eco", 21.0 if comfort else 17.0, 21.0, 17.0, 15.0
        )
        record.add(state, 1.0, 19.0 if 10 <= hour < 18 else 0.0, True)
        records[counters.hour_key(day + timedelta(hours=hour))] = record
    keys = sorted(records)
    shorter = calc._comfort_hours_change(records, keys, -2, TZ)
    assert shorter == pytest.approx(-8.0)
    longer = calc._comfort_hours_change(records, keys, 1.5, TZ)
    # 05:00 (next to 06:00) whole, then half of 22:00.
    assert longer == pytest.approx(4.0 + 0.5 * 4.0)


# --- round 1 of the review -----------------------------------------------------------------------


def local_readings(*days: tuple[int, int, int]) -> list[datetime]:
    return [datetime(y, m, d, 10, tzinfo=TZ) for y, m, d in days]


def test_90_calendar_days_across_the_spring_clock_change_are_90_days() -> None:
    """1 January to 1 April at 10:00 is 90 calendar days, though only 89 days and 23 hours pass
    (the clock goes forward on 29 March 2026); the readings are stored in UTC as at home."""
    run = read(
        ordinary(), times=local_readings((2026, 1, 1), (2026, 2, 1), (2026, 3, 1), (2026, 4, 1))
    )
    assert run.ledger.readings[0].time.tzinfo is not None
    assert run.ledger.readings[0].time.utcoffset() == timedelta(0)
    answer = ask(run, calc.COMFORT_TEMPERATURE, -1, start=date(2026, 1, 1), end=date(2026, 4, 1))
    assert answer.answered, answer.missing
    assert answer.radiators["living_window"]["days"] == 90.0


def test_89_calendar_days_across_the_autumn_clock_change_are_89_days() -> None:
    """1 October to 29 December is 89 calendar days, though 89 days and an hour pass (the clock
    goes back on 25 October 2025): refused; to 30 December, 90 days, answered."""
    short = read(
        ordinary(),
        times=local_readings((2025, 10, 1), (2025, 10, 31), (2025, 11, 30), (2025, 12, 29)),
    )
    answer = ask(
        short, calc.COMFORT_TEMPERATURE, -1, start=date(2025, 10, 1), end=date(2025, 12, 31)
    )
    assert not answer.answered
    assert "covering 89.0 days" in answer.missing[0]
    full = read(
        ordinary(),
        times=local_readings((2025, 10, 1), (2025, 10, 31), (2025, 11, 30), (2025, 12, 30)),
    )
    answer = ask(
        full, calc.COMFORT_TEMPERATURE, -1, start=date(2025, 10, 1), end=date(2025, 12, 31)
    )
    assert answer.answered, answer.missing


def test_an_end_without_a_start_is_refused_with_its_reason() -> None:
    run = read(ordinary())
    answer = calc.calculate(
        run.config,
        run.chains,
        run.hours,
        Question(calc.COMFORT_TEMPERATURE, -1, None, None, date(2026, 1, 31)),
        NOW,
        TZ,
    )
    assert not answer.answered
    assert answer.missing == [
        "the period ends on 2026-01-31 but has no first day: give the first day (from) too, "
        "or neither for the default period"
    ]


def test_a_season_across_two_billing_periods_is_priced_day_by_day() -> None:
    """Reference date 31 December, a bill for 2025, and the default season from 1 July 2025 to
    30 June 2026: October to December priced at the bill as read, January to April at it
    provisionally (rule K4), so euros of the weaker kind, provisional."""
    season = ordinary()
    cfg = config(
        reference_date="12-31",
        radiators=RATED,
        bills=[
            {
                "from": "2025-01-01",
                "to": "2025-12-31",
                "price_per_unit": "0.09",
                "base_share": "100",
                "heating_total": "500",
            }
        ],
    )
    turn = datetime(2026, 1, 1, tzinfo=TZ)
    at_turn = season.display(turn, OFFSET)
    ledger = Ledger()
    for instant in monthly(season):
        after = instant > turn
        value = season.display(instant, OFFSET) - (at_turn if after else 0)
        extra = {"reference_value": Fraction(at_turn)} if instant.month == 1 else {}
        stored = instant.astimezone(UTC)
        outcome = ledger.record(
            cfg, "living_window", stored, Fraction(value), "dashboard", now=stored, tz=TZ, **extra
        )
        assert outcome.status == "recorded", outcome.reason
    chains = model.chains(cfg, ledger, TZ)
    hours = {ROOM: count(season, table_outdoor(cfg)).hours[ROOM]}
    later = datetime(2026, 8, 1, tzinfo=TZ)
    answer = calc.calculate(cfg, chains, hours, Question(calc.COMFORT_TEMPERATURE, -1), later, TZ)
    assert answer.answered, answer.missing
    assert answer.period == (date(2025, 7, 1), date(2026, 6, 30))
    assert answer.not_priced is None
    assert answer.euros_kind == "provisional"
    assert answer.units is not None
    assert answer.euros == pytest.approx(answer.units * 0.09, abs=0.02)
