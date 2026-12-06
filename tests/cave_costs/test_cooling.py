"""The cooling's costs without Home Assistant (rules K2, K4, K5, K8 and K9; ``cooling.py``).

Counter histories are synthetic: hourly rows of a statistic's ``sum`` as Home Assistant keeps
them, with the outages, dips, resets and spikes concept section 15.10 names, and invented prices.
"""

from __future__ import annotations

import time
from datetime import date, datetime, timedelta
from fractions import Fraction
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from custom_components.cave_costs import cooling
from custom_components.cave_costs.cooling import (
    Change,
    CoolingHour,
    CoolingHours,
    CoolingQuestion,
    CoolingState,
    CountedHour,
    PriceTimeline,
    RoomFigures,
    changes_from_rows,
    count,
    count_counters,
    hour_kind,
    hour_price,
    room_figures,
    split_cents,
)
from custom_components.cave_costs.counters import hour_key, hour_start
from custom_components.cave_costs.model import Kind
from custom_components.cave_costs.schema import ConfigError
from tests.cave_costs.synthetic import TZ, config_data, load

RATED = Fraction(3, 2)  # kW, the PortaSplit's rated input (its manual)
MARGIN = Fraction(3, 2)
NAMES = {"bedroom": "Schlafzimmer", "office": "Büro"}
NO_PRICES = PriceTimeline(())


def at(year: int, month: int, day: int, hour: int = 0, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=TZ)


def h(year: int, month: int, day: int, hour: int) -> int:
    return hour_key(at(year, month, day, hour))


def cooling_data(**changes: Any) -> dict[str, Any]:
    section: dict[str, Any] = {
        "rooms": [
            {
                "room": "bedroom",
                "energy": "sensor.air_conditioner_total_energy_consumption",
                "rated_input": "1.5",
            }
        ]
    }
    section.update(changes)
    return config_data(cooling=section)


def kwh(*values: str) -> list[Fraction]:
    return [Fraction(value) for value in values]


def counted(changes: dict[int, Change]) -> list[CountedHour]:
    return count(changes, RATED, MARGIN)


# --- the counter's hours (rule K8) -------------------------------------------------------------


def test_the_change_of_a_row_is_its_sum_less_the_row_before() -> None:
    start = h(2026, 7, 1, 10)
    rows = [(start, 100.0), (start + 1, 100.9), (start + 2, 101.8)]
    assert changes_from_rows(rows) == {
        start + 1: Change(Fraction("0.9"), 1),
        start + 2: Change(Fraction("0.9"), 1),
    }


def test_rows_missing_for_an_outage_give_the_hours_since_the_row_before() -> None:
    start = h(2026, 7, 1, 10)
    # The counter was unavailable from 11 to 13: Home Assistant kept no rows for those hours.
    rows = [(start, 100.0), (start + 4, 103.6)]
    assert changes_from_rows(rows) == {start + 4: Change(Fraction("3.6"), 4)}


def test_an_outage_of_three_hours_is_counted_in_the_hour_the_counter_returns() -> None:
    start = h(2026, 7, 1, 10)
    hours = counted({start: Change(Fraction("0.9")), start + 4: Change(Fraction("3.6"), 4)})
    assert [(x.hour, x.kwh, x.held) for x in hours] == [
        (start, Fraction("0.9"), 0),
        (start + 4, Fraction("3.6"), 0),
    ]
    # The bound grows with the hours since the counter last had a value: 1.5 kW x 4 h x 1.5.
    assert hours[1].bound == 9


def test_a_rise_above_the_bound_is_held_and_counts_nothing() -> None:
    start = h(2026, 7, 1, 10)
    hours = counted({start: Change(Fraction("2.26")), start + 1: Change(Fraction("2.25"))})
    assert [(x.kwh, x.held) for x in hours] == [(0, Fraction("2.26")), (Fraction("2.25"), 0)]


def test_a_dip_and_its_recovery_count_nothing() -> None:
    start = h(2026, 7, 1, 10)
    hours = counted(
        {
            start: Change(Fraction("0.9")),
            start + 1: Change(Fraction("-5")),  # a dip of 5 kWh at 500 kWh (1 %)
            start + 2: Change(Fraction("3")),  # recovers in part
            start + 3: Change(Fraction("2.9")),  # the rest of the recovery and 0.9 kWh used
        }
    )
    assert [x.kwh for x in hours] == kwh("0.9", "0", "0", "0.9")
    assert [x.carried for x in hours] == kwh("0", "5", "2", "0")
    assert all(x.held == 0 for x in hours)


def test_a_recovery_far_above_the_bound_is_not_held_while_it_only_repays_a_dip() -> None:
    start = h(2026, 7, 1, 10)
    hours = counted({start: Change(Fraction("-40")), start + 1: Change(Fraction("40.5"))})
    assert [(x.kwh, x.held) for x in hours] == [(0, 0), (Fraction("0.5"), 0)]


def test_a_misdecoded_drop_the_recorder_counts_as_a_reset_is_held_both_ways() -> None:
    # 500 kWh read as 46 for an hour: below 90 %, so Home Assistant starts a new cycle and counts
    # the whole 46 kWh; back at 500.9 it counts the rise of 454.9 kWh.
    start = h(2026, 7, 1, 10)
    rows = [(start, 1000.0), (start + 1, 1046.0), (start + 2, 1500.9)]
    hours = counted(changes_from_rows(rows))
    assert [(x.kwh, x.held) for x in hours] == [(0, Fraction(46)), (0, Fraction("454.9"))]


def test_a_real_reset_to_zero_counts_only_what_the_new_cycle_shows() -> None:
    start = h(2026, 7, 1, 10)
    # 812.3 kWh, reset to 0, then 0.4 kWh: the recorder counts 0.4 as the hour's change.
    hours = counted({start: Change(Fraction("0.9")), start + 1: Change(Fraction("0.4"))})
    assert [x.kwh for x in hours] == kwh("0.9", "0.4")


def test_a_replaced_counter_counts_until_the_hour_the_new_one_was_named() -> None:
    swap = h(2026, 7, 1, 12)
    unit = {swap - 2: Change(Fraction("0.9")), swap - 1: Change(Fraction("-2")), swap: Change(1)}
    # The metering plug measured a fridge before: 0.1 kWh an hour, then the unit's 0.8.
    plug = {swap - 2: Change(Fraction("0.1")), swap - 1: Change(Fraction("0.1"))}
    plug |= {swap: Change(Fraction("0.8")), swap + 1: Change(Fraction("0.8"))}
    hours = count_counters(
        {"sensor.unit": unit, "sensor.plug": plug},
        [("sensor.unit", None), ("sensor.plug", swap)],
        RATED,
        MARGIN,
    )
    assert [(x.hour, x.kwh) for x in hours] == [
        (swap - 2, Fraction("0.9")),
        (swap - 1, 0),
        (swap, Fraction("0.8")),  # the unit's dip is not paid back by the plug's hours
        (swap + 1, Fraction("0.8")),
    ]
    # Named back: the unit counts again from then, the plug's hours before stay counted.
    back = count_counters(
        {"sensor.unit": unit | {swap + 1: Change(Fraction("0.7"))}, "sensor.plug": plug},
        [("sensor.unit", None), ("sensor.plug", swap), ("sensor.unit", swap + 1)],
        RATED,
        MARGIN,
    )
    assert [(x.hour, x.kwh) for x in back][-2:] == [
        (swap, Fraction("0.8")),
        (swap + 1, Fraction("0.7")),
    ]


def test_float_noise_of_the_statistics_is_rounded_to_micro_kwh() -> None:
    start = h(2026, 7, 1, 10)
    rows = [(start, 0.1), (start + 1, 0.30000000000000004)]
    assert changes_from_rows(rows)[start + 1].change == Fraction("0.2")


# --- the price (rule K4) ------------------------------------------------------------------------


def test_the_price_applies_by_date_and_never_outside_its_range() -> None:
    config = load(
        cooling_data(
            prices=[
                {"from": "2026-07-01", "to": "2026-07-14", "price_per_kwh": "0.30"},
                {"from": "2026-07-15", "price_per_kwh": "0.35"},
            ]
        )
    )
    assert config.cooling is not None
    settings = config.cooling
    assert hour_price(settings, NO_PRICES, h(2026, 6, 30, 23), TZ) is None
    assert hour_price(settings, NO_PRICES, h(2026, 7, 1, 0), TZ) == Fraction("0.30")
    assert hour_price(settings, NO_PRICES, h(2026, 7, 14, 23), TZ) == Fraction("0.30")
    assert hour_price(settings, NO_PRICES, h(2026, 7, 15, 0), TZ) == Fraction("0.35")


def test_an_hour_across_midnight_is_priced_by_its_parts() -> None:
    # India's half-hour offset puts a local midnight inside a UTC hour.
    kolkata = ZoneInfo("Asia/Kolkata")
    config = load(
        cooling_data(
            prices=[
                {"from": "2026-07-01", "to": "2026-07-14", "price_per_kwh": "0.30"},
                {"from": "2026-07-15", "price_per_kwh": "0.40"},
            ]
        )
    )
    assert config.cooling is not None
    hour = hour_key(datetime(2026, 7, 14, 23, 30, tzinfo=kolkata))
    assert hour_price(config.cooling, NO_PRICES, hour, kolkata) == Fraction("0.35")
    first = hour_key(datetime(2026, 6, 30, 23, 30, tzinfo=kolkata))
    assert hour_price(config.cooling, NO_PRICES, first, kolkata) is None


def test_the_price_entity_prices_each_hour_by_the_minutes_each_value_held() -> None:
    config = load(cooling_data(price_entity="sensor.electricity_price"))
    assert config.cooling is not None
    hour = h(2026, 7, 1, 14)
    log = [
        (at(2026, 7, 1, 9).timestamp(), Fraction("0.30")),
        (at(2026, 7, 1, 14, 15).timestamp(), Fraction("0.50")),
    ]
    assert hour_price(config.cooling, PriceTimeline(log), hour, TZ) == Fraction("0.45")
    assert hour_price(config.cooling, PriceTimeline(log), hour - 1, TZ) == Fraction("0.30")
    assert hour_price(config.cooling, PriceTimeline(log), h(2026, 7, 1, 8), TZ) is None
    # The entity unavailable for part of an hour: that hour has no price.
    gone = [*log, (at(2026, 7, 1, 16, 30).timestamp(), None)]
    assert hour_price(config.cooling, PriceTimeline(gone), h(2026, 7, 1, 16), TZ) is None
    assert hour_price(config.cooling, PriceTimeline(gone), h(2026, 7, 1, 15), TZ) == Fraction(
        "0.50"
    )


def test_an_hour_is_weighted_exactly_by_the_fractions_of_a_second_each_price_held() -> None:
    config = load(cooling_data(price_entity="sensor.electricity_price"))
    assert config.cooling is not None
    changed = at(2026, 7, 1, 14, 15).timestamp() + 0.5
    log = [(at(2026, 7, 1, 9).timestamp(), Fraction("0.30")), (changed, Fraction("0.50"))]
    expected = Fraction("0.30") * Fraction(9005, 36000) + Fraction("0.50") * Fraction(26995, 36000)
    assert hour_price(config.cooling, PriceTimeline(log), h(2026, 7, 1, 14), TZ) == expected
    # A price that held the whole hour is that price, not 3599/3600 of it.
    log = [(at(2026, 7, 1, 13, 59).timestamp() + 0.25, Fraction("0.30"))]
    assert hour_price(config.cooling, PriceTimeline(log), h(2026, 7, 1, 14), TZ) == Fraction("0.3")


def test_a_year_of_hourly_prices_prices_a_year_of_hours_without_scanning_the_log_each_hour() -> (
    None
):
    """With a dynamic tariff the price changes every hour. Each hour is found by bisection, so a
    year of hours against a year of prices takes a fraction of a second; scanning the log for
    every hour, as before, took seconds and grew with its square."""
    config = load(cooling_data(price_entity="sensor.electricity_price"))
    assert config.cooling is not None
    first = h(2026, 1, 1, 0)
    hours = range(first, first + 400 * 24)
    log = [
        (hour_start(hour).timestamp() + 1800, Fraction(25 + index % 10, 100))
        for index, hour in enumerate(hours)
    ]
    started = time.process_time()
    timeline = PriceTimeline(log)
    prices = [hour_price(config.cooling, timeline, hour, TZ) for hour in hours]
    assert time.process_time() - started < 2.0
    assert prices[0] is None  # the first half hour has no price yet
    assert prices[1] == Fraction(25, 100) / 2 + Fraction(26, 100) / 2


def test_an_hour_cooled_at_0_kwh_is_priced_for_the_calculator() -> None:
    """The calculator's euros need the price of every hour the unit cooled, also one in which its
    counter did not move; an hour neither with energy nor cooled needs none."""
    config = load(
        cooling_data(
            prices=[{"from": "2026-07-01", "price_per_kwh": "0.30"}], verified="2026-07-01"
        )
    )
    assert config.cooling is not None
    start = h(2026, 7, 1, 10)
    hours = [
        CountedHour(start, Fraction("0.9")),
        CountedHour(start + 1, Fraction(0)),  # cooled, the counter did not move
        CountedHour(start + 2, Fraction(0)),  # off
    ]
    cooled = {start + 1: CoolingHour(1.0, 25.0, 30.0, 1.0)}
    figure = room_figures(config.cooling, NO_PRICES, hours, cooled, TZ)
    assert figure.hours == hours
    assert figure.prices == {start: Fraction("0.30"), start + 1: Fraction("0.30")}
    assert figure.kinds == dict.fromkeys((start, start + 1, start + 2), Kind.READ)


def test_without_a_price_no_hour_is_priced() -> None:
    config = load(cooling_data())
    assert config.cooling is not None
    assert hour_price(config.cooling, NO_PRICES, h(2026, 7, 1, 14), TZ) is None


def test_hours_are_unverified_before_the_checklists_day_and_read_from_it() -> None:
    config = load(cooling_data(verified="2026-07-10"))
    assert config.cooling is not None
    assert hour_kind(config.cooling, h(2026, 7, 9, 23), TZ) == Kind.UNVERIFIED
    assert hour_kind(config.cooling, h(2026, 7, 10, 0), TZ) == Kind.READ
    unverified = load(cooling_data())
    assert unverified.cooling is not None
    assert hour_kind(unverified.cooling, h(2027, 1, 1, 0), TZ) == Kind.UNVERIFIED


# --- what the entities show ---------------------------------------------------------------------


def figures_for(
    config_changes: dict[str, Any], rooms: dict[str, dict[int, Change]]
) -> tuple[Any, dict[str, RoomFigures]]:
    config = load(cooling_data(**config_changes))
    assert config.cooling is not None
    found: dict[str, RoomFigures] = {}
    for room, changes in rooms.items():
        hours = counted(changes)
        figure = RoomFigures(hours)
        for hour in hours:
            figure.prices[hour.hour] = hour_price(config.cooling, NO_PRICES, hour.hour, TZ)
            figure.kinds[hour.hour] = hour_kind(config.cooling, hour.hour, TZ)
        found[room] = figure
    return config, found


TWO_ROOMS = [
    {"room": "bedroom", "energy": "sensor.bedroom_unit_energy", "rated_input": "1.5"},
    {"room": "office", "energy": "sensor.office_unit_energy", "rated_input": "1.5"},
]


def test_days_months_and_years_add_up_and_the_flats_cents_go_to_the_rooms() -> None:
    now = at(2026, 8, 2, 12)
    # A third of a kWh an hour in each room at 0.30 €: 0.10 € an hour, exact.
    bedroom = {h(2026, 8, 2, hour): Change(Fraction(1, 3)) for hour in range(8, 11)}
    bedroom |= {h(2026, 8, 1, 15): Change(Fraction(1, 3))}
    bedroom |= {h(2026, 7, 20, 15): Change(Fraction(1))}
    office = {h(2026, 8, 2, 9): Change(Fraction(1, 3)), h(2025, 7, 1, 12): Change(Fraction(2))}
    config, figures = figures_for(
        {"rooms": TWO_ROOMS, "prices": [{"from": "2025-01-01", "price_per_kwh": "0.30"}]},
        {"bedroom": bedroom, "office": office},
    )
    shown = cooling.build(config, figures, NAMES, now, TZ)
    states = {key: value.state for key, value in shown.items()}
    assert states[("bedroom", "today")] == 1.0
    assert states[("office", "today")] == 0.33
    assert states[("home", "today")] == 1.33
    assert states[("bedroom", "yesterday")] == 0.33
    assert states[("bedroom", "this_month")] == 1.33
    assert states[("bedroom", "last_month")] == 1.0
    assert states[("home", "this_year")] == 2.67
    assert states[("office", "last_year")] == 2.0
    today = {scope: shown[(scope, "today")].attributes for scope in ("home", "bedroom", "office")}
    # 4/3 kWh at 0.30 € is 0.40 € exactly; the rooms get 0.30 € and 0.10 €.
    assert [today[scope]["euros"] for scope in ("home", "bedroom", "office")] == [0.4, 0.3, 0.1]
    assert today["home"]["kind"] == "unverified"
    assert today["home"]["euros_kind"] == "unverified"
    assert cooling.UNVERIFIED_NOTE in today["home"]["note"]
    assert today["home"]["rooms"] == ["Schlafzimmer", "Büro"]
    assert today["bedroom"]["period"] == "2026-08-02"


def test_rooms_always_add_up_to_the_flats_rounded_euros() -> None:
    now = at(2026, 8, 2, 12)
    # Three rooms' worth of a third of a cent each: 0.00333... € three times is 0.01 €.
    rooms = [
        {"room": room, "energy": f"sensor.{room}_energy", "rated_input": "1.5"}
        for room in ("bedroom", "office", "kitchen")
    ]
    changes = {
        room: {h(2026, 8, 2, 9): Change(Fraction(1, 90))}
        for room in ("bedroom", "office", "kitchen")
    }
    config, figures = figures_for(
        {"rooms": rooms, "prices": [{"from": "2025-01-01", "price_per_kwh": "0.30"}]}, changes
    )
    shown = cooling.build(config, figures, NAMES, now, TZ)
    parts = [
        shown[(room, "today")].attributes["euros"] for room in ("bedroom", "office", "kitchen")
    ]
    assert shown[("home", "today")].attributes["euros"] == 0.01
    assert sum(parts) == pytest.approx(0.01)
    assert sorted(parts) == [0.0, 0.0, 0.01]


def test_without_a_price_the_energy_is_shown_and_the_euros_say_why_not() -> None:
    now = at(2026, 8, 2, 12)
    config, figures = figures_for({}, {"bedroom": {h(2026, 8, 2, 9): Change(Fraction("0.9"))}})
    shown = cooling.build(config, figures, NAMES, now, TZ)[("bedroom", "today")]
    assert shown.state == 0.9
    assert shown.attributes["euros"] is None
    assert shown.attributes["euros_kind"] is None
    assert "no electricity price is configured" in shown.attributes["not_priced"]


def test_a_period_with_an_hour_outside_every_price_range_has_no_euros() -> None:
    now = at(2026, 8, 2, 12)
    config, figures = figures_for(
        {"prices": [{"from": "2026-08-02", "price_per_kwh": "0.30"}]},
        {
            "bedroom": {
                h(2026, 8, 1, 9): Change(Fraction("0.9")),
                h(2026, 8, 2, 9): Change(Fraction("0.9")),
            }
        },
    )
    shown = cooling.build(config, figures, NAMES, now, TZ)
    assert shown[("bedroom", "today")].attributes["euros"] == 0.27
    month = shown[("bedroom", "this_month")].attributes
    assert month["euros"] is None
    assert month["not_priced"] == ("no electricity price covers 1 hour(s) with energy, 2026-08-01")


def test_figures_from_the_checklists_day_on_are_read_and_a_mix_is_unverified() -> None:
    now = at(2026, 8, 2, 12)
    config, figures = figures_for(
        {"verified": "2026-08-02"},
        {
            "bedroom": {
                h(2026, 8, 1, 9): Change(Fraction("0.9")),
                h(2026, 8, 2, 9): Change(Fraction("0.9")),
            }
        },
    )
    shown = cooling.build(config, figures, NAMES, now, TZ)
    assert shown[("bedroom", "today")].attributes["kind"] == "read"
    assert cooling.UNVERIFIED_NOTE not in shown[("bedroom", "today")].attributes["note"]
    assert shown[("bedroom", "this_month")].attributes["kind"] == "unverified"


def test_a_held_hour_is_listed_and_turns_the_problem_on_for_a_month() -> None:
    now = at(2026, 8, 2, 12)
    config, figures = figures_for(
        {},
        {
            "bedroom": {
                h(2026, 8, 2, 9): Change(Fraction("40")),
                h(2026, 6, 20, 9): Change(Fraction("50")),
            }
        },
    )
    shown = cooling.build(config, figures, NAMES, now, TZ)
    today = shown[("bedroom", "today")]
    assert today.state == 0.0
    assert today.attributes["held"] == ["2026-08-02 09:00"]
    assert today.attributes["held_kwh"] == 40.0
    problems = cooling.problems(config, figures, NAMES, now, TZ)
    assert len(problems) == 1
    assert "Cooling Schlafzimmer: the energy counter rose by 40.00 kWh" in problems[0]
    assert "2026-08-02 09:00" in problems[0]
    assert "at most 2.25 kWh" in problems[0]


# --- the hours the unit cooled ------------------------------------------------------------------


def table(_instant: datetime) -> tuple[float, bool]:
    return 18.0, False


def test_the_cooling_hours_count_while_the_unit_cools_and_hold_across_a_restart() -> None:
    hours = CoolingHours()
    hours.start(["bedroom"], at(2026, 7, 1, 13), table)
    hours.observe("bedroom", CoolingState(True, 25.0, 31.0), at(2026, 7, 1, 13, 30), table)
    hours.advance(at(2026, 7, 1, 14, 30), table)
    first, second = h(2026, 7, 1, 13), h(2026, 7, 1, 14)
    assert hours.hours["bedroom"][first].cooled == pytest.approx(0.5)
    assert hours.hours["bedroom"][first].degree_hours() == pytest.approx(3.0)
    assert hours.hours["bedroom"][first].degree_hours(2.0) == pytest.approx(2.0)
    # Stored and read again after a stop: the time since is counted with the state last seen.
    again = CoolingHours.from_json(hours.to_json())
    again.start(["bedroom"], at(2026, 7, 1, 15), table)
    assert again.hours["bedroom"][second].cooled == pytest.approx(1.0)
    assert again.hours["bedroom"][second].real == pytest.approx(1.0)
    # Off: nothing more counts; without the outdoor unit's sensor the table's value is used.
    again.observe("bedroom", CoolingState(False, 25.0, 31.0), at(2026, 7, 1, 15), table)
    again.observe("bedroom", CoolingState(True, 25.0, None), at(2026, 7, 1, 16), table)
    again.advance(at(2026, 7, 1, 17), table)
    assert h(2026, 7, 1, 15) not in again.hours["bedroom"]
    record = again.hours["bedroom"][h(2026, 7, 1, 16)]
    assert (record.cooled, record.real, record.degree_hours()) == (1.0, 0.0, 0.0)


def test_a_cooling_hour_encodes_and_decodes_unchanged() -> None:
    record = CoolingHour(0.75, 18.75, 23.25, 0.5)
    assert CoolingHour.decode(record.encode()) == record


# --- the calculator for cooling (rule K9) -------------------------------------------------------


def summer(
    days: int, *, first: date = date(2026, 7, 1), held_day: int | None = None
) -> tuple[dict[int, Change], dict[int, CoolingHour]]:
    """``days`` days, each cooling from 12 to 18 h at 25 °C with the outdoor temperature at
    30 °C on even days and 33 °C on odd ones; 0.2 kWh per K·h."""
    changes: dict[int, Change] = {}
    records: dict[int, CoolingHour] = {}
    for offset in range(days):
        day = first + timedelta(days=offset)
        outdoor = 30.0 if offset % 2 == 0 else 33.0
        for hour in range(12, 18):
            key = h(day.year, day.month, day.day, hour)
            records[key] = CoolingHour(1.0, 25.0, outdoor, 1.0)
            energy = Fraction(2, 10) * Fraction(int(outdoor) - 25)
            changes[key] = Change(Fraction(40) if offset == held_day else energy)
    return changes, records


def ask(
    days: int,
    amount: float = 1.0,
    *,
    verified: str | None = "2026-07-01",
    prices: list[dict[str, Any]] | None = None,
    held_day: int | None = None,
    **question: Any,
) -> dict[str, Any]:
    changes: dict[str, Any] = {}
    if verified:
        changes["verified"] = verified
    if prices:
        changes["prices"] = prices
    counter, records = summer(days, held_day=held_day)
    config, figures = figures_for(changes, {"bedroom": counter})
    return cooling.calculate_cooling(
        config,
        figures,
        {"bedroom": records},
        NAMES,
        CoolingQuestion(amount, **question),
        at(2026, 9, 15, 12),
        TZ,
    )


def test_a_higher_target_saves_the_factor_times_the_degree_hours_it_removes() -> None:
    answer = ask(30, 1.0, start=date(2026, 7, 1), end=date(2026, 8, 31))
    assert answer["status"] == "answered"
    # 15 days at 5 K and 15 at 8 K, six hours each: 1170 K·h, one K less is 180 K·h less.
    assert answer["degree_hours"] == 1170.0
    assert answer["degree_hours_changed"] == 990.0
    assert answer["read_units"] == 234.0
    assert answer["units"] == -36.0
    assert answer["percent"] == -15.4
    # Every day has the same ratio, so the fit has no spread.
    assert answer["units_range"] == [-36.0, -36.0]
    assert answer["coarse"] is True
    assert answer["caveats"][0] == cooling.CAVEAT_COARSE
    assert "no electricity price is configured" in answer["not_priced"]


def test_the_calculator_prices_the_change_hour_by_hour() -> None:
    answer = ask(
        30,
        -1.0,
        start=date(2026, 7, 1),
        end=date(2026, 8, 31),
        prices=[{"from": "2026-01-01", "price_per_kwh": "0.30"}],
    )
    assert answer["units"] == 36.0
    assert answer["euros"] == 10.8
    assert answer["euros_kind"] == "read"


def test_the_calculator_refuses_before_thirty_days_of_verified_counter() -> None:
    answer = ask(29, start=date(2026, 7, 1), end=date(2026, 8, 31))
    assert answer["status"] == "refused"
    assert answer["missing"] == [
        "Schlafzimmer: 29 day(s) of verified counter without a held hour from 2026-07-01 to "
        "2026-08-31; the calculator needs at least 30"
    ]
    assert ask(30, start=date(2026, 7, 1), end=date(2026, 8, 31))["status"] == "answered"


def test_a_day_with_a_held_hour_does_not_count_towards_the_thirty() -> None:
    answer = ask(30, held_day=3, start=date(2026, 7, 1), end=date(2026, 8, 31))
    assert answer["status"] == "refused"
    assert "29 day(s)" in answer["missing"][0]


def test_days_before_the_checklist_do_not_count() -> None:
    answer = ask(30, verified="2026-07-02", start=date(2026, 7, 1), end=date(2026, 8, 31))
    assert answer["status"] == "refused"
    assert "29 day(s) of verified counter" in answer["missing"][0]
    unverified = ask(40, verified=None)
    assert unverified["status"] == "refused"
    assert "has not been compared with a meter" in unverified["missing"][0]


def test_the_calculator_refuses_a_period_with_an_end_and_no_start() -> None:
    answer = ask(30, end=date(2026, 8, 31))
    assert answer["status"] == "refused"
    assert "has no first day" in answer["missing"][0]


def test_the_default_period_runs_from_the_checklist_to_today() -> None:
    answer = ask(30)
    assert answer["period"] == ["2026-07-01", "2026-09-15"]
    assert answer["status"] == "answered"


def test_the_default_period_is_the_last_calendar_year_once_it_was_verified_whole() -> None:
    config, figures = figures_for({"verified": "2025-01-01"}, {"bedroom": {}})
    assert cooling.default_cooling_period(config, figures, at(2026, 9, 15, 12), TZ) == (
        date(2025, 1, 1),
        date(2025, 12, 31),
    )
    config, figures = figures_for({"verified": "2025-01-02"}, {"bedroom": {}})
    assert cooling.default_cooling_period(config, figures, at(2026, 9, 15, 12), TZ) == (
        date(2025, 1, 2),
        date(2026, 9, 15),
    )


def test_the_table_instead_of_the_outdoor_units_sensor_is_named() -> None:
    counter, records = summer(30)
    for record in records.values():
        record.real = 0.0
    config, figures = figures_for({"verified": "2026-07-01"}, {"bedroom": counter})
    answer = cooling.calculate_cooling(
        config, figures, {"bedroom": records}, NAMES, CoolingQuestion(1.0), at(2026, 9, 1), TZ
    )
    assert cooling.CAVEAT_TABLE in answer["caveats"]


# --- the configuration --------------------------------------------------------------------------


def test_the_cooling_section_is_read() -> None:
    config = load(
        cooling_data(
            rooms=[
                {
                    "room": "bedroom",
                    "energy": "sensor.air_conditioner_total_energy_consumption",
                    "rated_input": "1.5",
                    "outdoor_temperature": "sensor.air_conditioner_outdoor_temperature",
                }
            ],
            prices=[{"from": "2026-01-01", "price_per_kwh": "0.3412"}],
            verified="2026-07-10",
            margin="2",
        )
    )
    assert config.cooling is not None
    room = config.cooling.rooms[0]
    assert (room.room, room.rated_input, room.outdoor) == (
        "bedroom",
        Fraction("1.5"),
        "sensor.air_conditioner_outdoor_temperature",
    )
    assert config.cooling.prices[0].price_per_kwh == Fraction("0.3412")
    assert config.cooling.verified == date(2026, 7, 10)
    assert config.cooling.margin == 2
    assert load(config_data()).cooling is None


@pytest.mark.parametrize(
    ("section", "message"),
    [
        ({"rooms": []}, 'field "cooling.rooms": must list at least one cooled room'),
        (
            {"rooms": [{"room": "bedroom", "energy": "switch.x", "rated_input": 1.5}]},
            'field "energy": must be the entity ID of the unit\'s energy counter',
        ),
        (
            {"rooms": [{"room": "bedroom", "energy": "sensor.x", "rated_input": 1500}]},
            'field "rated_input": must be in kW, at most 20',
        ),
        (
            {"rooms": [{"room": "Bed Room", "energy": "sensor.x", "rated_input": 1.5}]},
            'field "room": must be lower-case ASCII letters',
        ),
        (
            {"rooms": [{"room": "bedroom", "energy": "sensor.x"}]},
            'field "rated_input": is required',
        ),
        (
            {
                "rooms": [
                    {"room": "bedroom", "energy": "sensor.x", "rated_input": 1.5},
                    {"room": "bedroom", "energy": "sensor.y", "rated_input": 1.5},
                ]
            },
            'field "cooling.rooms[1].room": "bedroom" is named twice',
        ),
        (
            {
                "rooms": [
                    {"room": "bedroom", "energy": "sensor.x", "rated_input": 1.5},
                    {"room": "office", "energy": "sensor.x", "rated_input": 1.5},
                ]
            },
            "sensor.x is already another room's energy counter",
        ),
        (
            {
                "rooms": [{"room": "bedroom", "energy": "sensor.x", "rated_input": 1.5}],
                "prices": [
                    {"from": "2026-01-01", "to": "2026-06-30", "price_per_kwh": 0.3},
                    {"from": "2026-07-02", "price_per_kwh": 0.3},
                ],
            },
            "leaves a gap after cooling.prices[0]",
        ),
        (
            {
                "rooms": [{"room": "bedroom", "energy": "sensor.x", "rated_input": 1.5}],
                "prices": [
                    {"from": "2026-01-01", "price_per_kwh": 0.3},
                    {"from": "2026-07-01", "price_per_kwh": 0.3},
                ],
            },
            "its range overlaps cooling.prices[0], which runs without end",
        ),
        (
            {
                "rooms": [{"room": "bedroom", "energy": "sensor.x", "rated_input": 1.5}],
                "prices": [{"from": "2026-01-01", "price_per_kwh": 0.3}],
                "price_entity": "sensor.price",
            },
            "cannot both be given",
        ),
        (
            {
                "rooms": [{"room": "bedroom", "energy": "sensor.x", "rated_input": 1.5}],
                "margin": 0.5,
            },
            'field "cooling.margin": must be a number from 1 to 5',
        ),
        (
            {
                "rooms": [{"room": "bedroom", "energy": "sensor.x", "rated_input": 1.5}],
                "verified": "summer",
            },
            'field "cooling.verified": must be a date',
        ),
        (
            {
                "rooms": [{"room": "bedroom", "energy": "sensor.x", "rated_input": 1.5}],
                "verified": "",
            },
            'field "cooling.verified": must be a date',
        ),
        (
            {
                "rooms": [{"room": "bedroom", "energy": "sensor.x", "rated_input": 1.5}],
                "colour": "blue",
            },
            'field "cooling.colour": is not a known field',
        ),
    ],
)
def test_a_wrong_cooling_section_is_refused_with_its_field(
    section: dict[str, Any], message: str
) -> None:
    with pytest.raises(ConfigError) as caught:
        load(config_data(cooling=section))
    assert any(message.lower() in error.lower() for error in caught.value.errors), (
        caught.value.errors
    )


def test_rooms_of_opposite_euros_keep_their_own_cents_even_where_the_flat_has_none() -> None:
    """A price below zero can make one room's euros negative beside another's positive ones: the
    rooms keep their own cents and still add up to the flat's (rule K5)."""
    assert split_cents(0, [Fraction(1), Fraction(-1)]) == [100, -100]
    assert split_cents(1, [Fraction(10), Fraction("-9.99")]) == [1000, -999]
    assert split_cents(1, [Fraction("0.004"), Fraction("0.004"), Fraction("-0.001")]) == [1, 0, 0]
    assert split_cents(300, [Fraction(1), Fraction(2)]) == [100, 200]
    assert split_cents(-300, [Fraction(-1), Fraction(-2)]) == [-100, -200]


def test_a_room_cooled_at_a_price_below_zero_keeps_its_own_euros_beside_another() -> None:
    """The view gives each room its own euros when one hour's price was below zero (the price
    entity's) and the other room's euros cancel the flat's out exactly."""
    now = at(2026, 8, 2, 12)
    hour = h(2026, 8, 2, 9)
    config, figures = figures_for(
        {"rooms": TWO_ROOMS, "prices": [{"from": "2025-01-01", "price_per_kwh": "0.30"}]},
        {"bedroom": {hour: Change(Fraction(1))}, "office": {hour: Change(Fraction(1))}},
    )
    figures["office"].prices[hour] = Fraction("-0.30")
    shown = cooling.build(config, figures, NAMES, now, TZ)
    assert shown[("home", "today")].attributes["euros"] == 0.0
    assert shown[("bedroom", "today")].attributes["euros"] == 0.3
    assert shown[("office", "today")].attributes["euros"] == -0.3
