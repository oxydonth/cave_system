"""Units and euros from readings (rules K2, K4, K5 and K6), on synthetic histories.

Every sum is compared exactly, as a fraction or in whole cents.
"""

from __future__ import annotations

from datetime import date, timedelta
from fractions import Fraction
from typing import Any

import pytest

from custom_components.cave_costs import model, report
from custom_components.cave_costs.ledger import Ledger, day_start
from custom_components.cave_costs.model import Kind
from custom_components.cave_costs.money import cents, distribute
from custom_components.cave_costs.outdoor import degree_days
from custom_components.cave_costs.schema import CostsConfig
from tests.cave_costs.synthetic import (
    BATHROOM,
    BEDROOM,
    BILL_2025,
    LIVING,
    MONTHLY,
    REFERENCE,
    REPLACEMENT,
    TZ,
    at,
    config_data,
    load,
    record,
    with_factors,
    year_of_readings,
)


def month_figure(
    config: CostsConfig,
    ledger: Ledger,
    year: int,
    month: int,
    rough: model.Rough | None = None,
    only: str | None = None,
) -> model.Figure:
    chains = model.chains(config, ledger, TZ)
    windows = model.month_windows(config, chains, year, month, TZ)
    if only is not None:
        windows = {only: windows[only]}
    following = model.next_month(year, month)
    days = (date(year, month, 1), date(*following, 1))
    return model.figure(config, chains, windows, days, rough, TZ)


# --- Rule K5: units -------------------------------------------------------------------------


def _exchanged(new_factor: str = "0.9") -> CostsConfig:
    data = config_data()
    data["radiators"][0]["exchanges"] = [
        {"date": "2025-03-10", "final_value": 650, "serial": REPLACEMENT, "start_value": 0}
    ]
    data["radiators"][0]["ratings"] = [
        {"from": "2020-10-01", "to": "2025-03-09", "scale": "unit", "factor": "1.2"},
        {"from": "2025-03-10", "scale": "unit", "factor": new_factor},
    ]
    return load(data)


def test_an_exchange_in_the_middle_of_a_period_is_summed_per_device() -> None:
    """590 on the old device, its final value 650 at the exchange, then 150 on the new one
    that started at 0: (650 - 590) + (150 - 0) = 210 units."""
    config = _exchanged()
    ledger = Ledger()
    record(ledger, config, "living_window", at(2025, 3, 1), 590)
    record(ledger, config, "living_window", at(2025, 4, 1), 150)
    chain = model.chain(config, config.radiators[0], ledger, TZ)
    raw, _rated = chain.units(at(2025, 3, 1), at(2025, 4, 1))
    assert raw == 210


def test_a_factor_that_changes_with_an_exchange_splits_the_interval_there() -> None:
    """The old device's 60 units at 1.2 and the new one's 150 at 0.9: 72 + 135 = 207."""
    config = _exchanged()
    ledger = Ledger()
    record(ledger, config, "living_window", at(2025, 3, 1), 590)
    record(ledger, config, "living_window", at(2025, 4, 1), 150)
    chain = model.chain(config, config.radiators[0], ledger, TZ)
    assert chain.units(at(2025, 3, 1), at(2025, 4, 1)) == (210, 207)
    # From the end of the last reference date, where the display started from zero, to the
    # first reading; then across the exchange.
    assert [(step.device.serial, step.raw, step.rated) for step in chain.steps] == [
        (LIVING, 590, 708),
        (LIVING, 60, 72),
        (REPLACEMENT, 150, 135),
    ]
    unknown_new = _exchanged_unknown()
    chain = model.chain(unknown_new, unknown_new.radiators[0], ledger, TZ)
    assert chain.units(at(2025, 3, 1), at(2025, 4, 1)) == (210, None)


def _exchanged_unknown() -> CostsConfig:
    data = config_data()
    data["radiators"][0]["exchanges"] = [
        {"date": "2025-03-10", "final_value": 650, "serial": REPLACEMENT}
    ]
    data["radiators"][0]["ratings"] = [
        {"from": "2020-10-01", "to": "2025-03-09", "scale": "unit", "factor": "1.2"},
        {"from": "2025-03-10"},
    ]
    return load(data)


def test_across_the_reference_date_the_reference_date_value_joins_the_two_periods() -> None:
    config = load(config_data())
    ledger = Ledger()
    record(ledger, config, "living_window", at(2025, 12, 1), 1380)
    record(ledger, config, "living_window", at(2026, 1, 1), 30)
    chain = model.chain(config, config.radiators[0], ledger, TZ)
    raw, _rated = chain.units(at(2025, 12, 1), at(2026, 1, 1))
    assert raw is None  # the reference-date value is missing: nothing is guessed
    assert chain.steps[1].problem == (
        "the reference-date value of Wohnzimmer Fenster for 2025-12-31 has not been entered"
    )
    ledger.correct(
        config, "living_window", now=at(2026, 1, 2), tz=TZ, reference_value=Fraction(1500)
    )
    chain = model.chain(config, config.radiators[0], ledger, TZ)
    assert chain.units(at(2025, 12, 1), at(2026, 1, 1))[0] == (1500 - 1380) + 30


def test_without_scale_factor_or_price_units_are_raw_and_nothing_is_priced() -> None:
    config = load(config_data())
    ledger = year_of_readings(config)
    february = month_figure(config, ledger, 2025, 2)
    assert february.units_raw == (590 - 330) + (300 - 160) + (200 - 110)
    assert february.units_rated is None
    assert february.raw
    assert february.total() is None
    assert february.not_priced == [
        "Wohnzimmer Fenster: no price for 2025-02-01 to 2025-03-01",
        "Schlafzimmer: no price for 2025-02-01 to 2025-03-01",
        "Bad: no price for 2025-02-01 to 2025-03-01",
    ]
    shares, raw = model.shares(config, february.by_radiator)
    assert raw is True
    assert shares == {
        "living_room": Fraction(260, 490),
        "bedroom": Fraction(140, 490),
        "bathroom": Fraction(90, 490),
    }


def test_shares_are_of_rated_units_once_every_factor_is_known() -> None:
    config = load(with_factors(config_data()))
    ledger = year_of_readings(config)
    february = month_figure(config, ledger, 2025, 2)
    shares, raw = model.shares(config, february.by_radiator)
    assert raw is False
    rated = {"living_room": 260 * Fraction("1.2"), "bedroom": 140 * Fraction("0.8"), "bathroom": 45}
    total = sum(rated.values())
    assert shares == {room: value / total for room, value in rated.items()}


# --- Rules K4 and K2: prices and kinds ------------------------------------------------------


def test_a_bill_entered_later_prices_its_period_again_and_no_other() -> None:
    prices = [
        {"from": "2025-01-01", "to": "2025-12-31", "price_per_unit": "0.08", "source": "landlord"},
        {"from": "2026-01-01", "price_per_unit": "0.085", "source": "metering_company"},
    ]
    before = load(with_factors(config_data(prices=prices)))
    after = load(with_factors(config_data(prices=prices, bills=[BILL_2025])))
    ledger = year_of_readings(before)
    for month, expected_before, expected_after in (
        ((2025, 3), ("0.08", Kind.PROVISIONAL), ("0.0873", Kind.READ)),
        ((2025, 11), ("0.08", Kind.PROVISIONAL), ("0.0873", Kind.READ)),
    ):
        old = month_figure(before, ledger, *month)
        new = month_figure(after, ledger, *month)
        assert old.units_rated == new.units_rated
        assert old.consumption_euros() == old.units_rated * Fraction(expected_before[0])  # type: ignore[operator]
        assert new.consumption_euros() == new.units_rated * Fraction(expected_after[0])  # type: ignore[operator]
        assert {p.kind for p in old.consumption} == {expected_before[1]}
        assert {p.kind for p in new.consumption} == {expected_after[1]}
    # December runs from the reading of 1 December to that of 1 January: its last ten hours
    # lie in 2026, whose price is the metering company's, before and after the bill alike.
    living = month_figure(after, ledger, 2025, 12, only="living_window")
    assert [(p.kind, p.euros) for p in living.consumption] == [
        (Kind.READ, (1500 - 1380) * Fraction("1.2") * Fraction("0.0873")),
        (Kind.PROVISIONAL, 30 * Fraction("1.2") * Fraction("0.085")),
    ]
    record(ledger, after, "living_window", at(2026, 2, 1), 300)
    record(ledger, after, "bedroom_wall", at(2026, 2, 1), 150)
    record(ledger, after, "bathroom_towel", at(2026, 2, 1), 90)
    january_before = month_figure(before, ledger, 2026, 1)
    january_after = month_figure(after, ledger, 2026, 1)
    assert january_before.consumption == january_after.consumption
    assert {p.kind for p in january_after.consumption} == {Kind.PROVISIONAL}


def test_a_price_is_never_applied_outside_its_range() -> None:
    prices = [
        {"from": "2025-01-01", "to": "2025-06-30", "price_per_unit": "0.08", "source": "landlord"}
    ]
    config = load(with_factors(config_data(prices=prices)))
    ledger = year_of_readings(config)
    june = month_figure(config, ledger, 2025, 6)  # 1 June to 1 July: one day past the range
    assert june.total() is None
    assert june.not_priced[0] == "Wohnzimmer Fenster: no price for 2025-06-01 to 2025-07-01"
    may = month_figure(config, ledger, 2025, 5)
    assert may.total() == may.units_rated * Fraction("0.08")  # type: ignore[operator]
    assert may.base_known is False  # no bill and no advance: the base share is not known


def test_a_factor_entered_later_prices_the_devices_figures_again_and_leaves_the_billed_alone() -> (
    None
):
    """Without a factor the months after the bill have no provisional euros; the factor, valid
    from the device's start, prices them, and the billed figures of the bill stay as billed."""
    without = load(config_data(bills=[BILL_2025]))
    with_factor = load(with_factors(config_data(bills=[BILL_2025])))
    ledger = year_of_readings(without)
    record(ledger, without, "living_window", at(2026, 2, 1), 300)
    record(ledger, without, "bedroom_wall", at(2026, 2, 1), 150)
    record(ledger, without, "bathroom_towel", at(2026, 2, 1), 90)
    january_without = month_figure(without, ledger, 2026, 1)
    january_with = month_figure(with_factor, ledger, 2026, 1)
    assert january_without.total() is None
    assert "Wohnzimmer Fenster: the scale or rating factor is unknown" in january_without.not_priced
    rated = (
        (300 - 30) * Fraction("1.2") + (150 - 20) * Fraction("0.8") + (90 - 10) * Fraction("0.5")
    )
    assert january_with.consumption_euros() == rated * Fraction("0.0873")
    assert {p.kind for p in january_with.consumption} == {Kind.PROVISIONAL}
    # March 2025, inside the billed period, was not priced without the factor and is read now.
    assert month_figure(without, ledger, 2025, 3).total() is None
    assert {p.kind for p in month_figure(with_factor, ledger, 2025, 3).consumption} == {Kind.READ}
    # The billed figures come from the bill's own table and do not move.
    bill_without = model.billed_parts(without, without.bills[0])
    bill_with = model.billed_parts(with_factor, with_factor.bills[0])
    assert (
        bill_without
        == bill_with
        == {
            "living_room": 15714,
            "bedroom": 6286,
            "bathroom": 2619,
            "base": 10877,
        }
    )


def test_a_figure_that_combines_kinds_is_labelled_with_the_weakest() -> None:
    prices = [{"from": "2025-01-01", "price_per_unit": "0.08", "source": "landlord"}]
    config = load(with_factors(config_data(prices=prices, advance_payment={"monthly": 85})))
    ledger = year_of_readings(config)
    chains = model.chains(config, ledger, TZ)
    rough = model.rough_scale(config, chains, TZ)
    assert isinstance(rough, model.Rough)
    march = month_figure(config, ledger, 2025, 3, rough)
    assert {p.kind for p in march.consumption} == {Kind.PROVISIONAL}
    assert {p.kind for p in march.base} == {Kind.ROUGH}
    assert march.kind is Kind.ROUGH
    assert model.weakest([Kind.BILLED, Kind.READ, Kind.ESTIMATED]) is Kind.ESTIMATED
    assert model.weakest([Kind.UNVERIFIED, Kind.ROUGH]) is Kind.UNVERIFIED
    assert [kind.label for kind in Kind] == [
        "billed",
        "read",
        "provisional",
        "estimated",
        "rough",
        "unverified",
    ]


# --- Rule K5: the rough scale ---------------------------------------------------------------


def test_the_degree_days_of_a_year_of_the_table() -> None:
    """2025 with DWD's means: 31 x 19.1 + 28 x 18.5 + 31 x 15.4 + 30 x 11 + 31 x 6.9 + 0 + 0
    + 0 + 30 x 6.2 + 31 x 10.6 + 30 x 15.2 + 31 x 18.2."""
    outdoor = load(config_data()).outdoor
    assert degree_days(outdoor, date(2025, 1, 1), date(2026, 1, 1)) == Fraction("3666.2")


def test_a_month_whose_mean_is_15_degrees_has_no_degree_days() -> None:
    at_limit = load(config_data(outdoor_temperatures={"means": {9: 15}})).outdoor
    just_below = load(config_data(outdoor_temperatures={"means": {9: "14.9"}})).outdoor
    assert degree_days(at_limit, date(2025, 9, 1), date(2025, 10, 1)) == 0
    assert degree_days(just_below, date(2025, 9, 1), date(2025, 10, 1)) == 30 * Fraction("5.1")


def test_a_month_entered_as_dwd_degree_days_is_used_as_it_is() -> None:
    outdoor = load(
        config_data(outdoor_temperatures={"months": {"2025-01": {"degree_days": 600}}})
    ).outdoor
    assert degree_days(outdoor, date(2025, 1, 1), date(2025, 2, 1)) == 600
    # Only that year's January: 2026's keeps the table's mean.
    assert degree_days(outdoor, date(2026, 1, 1), date(2026, 2, 1)) == 31 * Fraction("19.1")
    real_mean = load(
        config_data(outdoor_temperatures={"months": {"2025-01": {"mean": "-2.5"}}})
    ).outdoor
    assert degree_days(real_mean, date(2025, 1, 1), date(2025, 2, 1)) == 31 * Fraction("22.5")


def test_a_part_month_counts_its_share_of_the_months_degree_days() -> None:
    outdoor = load(config_data()).outdoor
    assert degree_days(outdoor, date(2025, 1, 10), date(2025, 1, 20)) == Fraction(
        "592.1"
    ) * Fraction(10, 31)
    assert degree_days(outdoor, date(2025, 1, 25), date(2025, 2, 3)) == Fraction(
        "592.1"
    ) * Fraction(7, 31) + 518 * Fraction(2, 28)


def test_before_twelve_months_the_year_is_extrapolated_by_its_degree_days() -> None:
    config = load(config_data(advance_payment={"monthly": 85}))
    ledger = Ledger()
    for radiator, values in MONTHLY.items():
        for (year, month), value in values:
            if (year, 1) <= (year, month) and year == 2025 and month <= 4:
                record(ledger, config, radiator, at(year, month, 1), value)
    rough = model.rough_scale(config, model.chains(config, ledger, TZ), TZ)
    assert isinstance(rough, model.Rough)
    units = (800 - 40) + (420 - 20) + (280 - 15)
    yearly = units * Fraction("3666.2") / (Fraction("592.1") + 518 + Fraction("477.4"))
    assert rough.extrapolated
    assert not rough.rated
    assert rough.yearly_units == yearly
    assert rough.price == 85 * 12 * Fraction("0.7") / yearly
    assert "extrapolated" in rough.note
    assert "raw units" in rough.note


def _one_year(config: CostsConfig) -> Ledger:
    """The readings of 1 January 2025 to 1 January 2026, without the one of December 2024."""
    ledger = Ledger()
    for radiator, values in MONTHLY.items():
        for (year, month), value in values:
            if year == 2024:
                continue
            extra: dict[str, Any] = {}
            if (year, month) == (2026, 1):
                extra["reference_value"] = Fraction(REFERENCE[2025][radiator])
            record(ledger, config, radiator, at(year, month, 1), value, **extra)
    return ledger


def test_the_rough_euros_of_a_year_add_up_to_the_advance_payments() -> None:
    config = load(config_data(advance_payment={"monthly": 85}))
    ledger = _one_year(config)
    chains = model.chains(config, ledger, TZ)
    rough = model.rough_scale(config, chains, TZ)
    assert isinstance(rough, model.Rough)
    assert not rough.extrapolated
    assert rough.yearly_units == (1500 - 40 + 30) + (900 - 20 + 20) + (600 - 15 + 10)
    months = [month_figure(config, ledger, 2025, month, rough) for month in range(1, 13)]
    totals = [figure.total() for figure in months]
    assert all(total is not None for total in totals)
    assert sum(totals) == 85 * 12  # type: ignore[arg-type]
    assert {part.kind for figure in months for part in [*figure.consumption, *figure.base]} == {
        Kind.ROUGH
    }
    # Shown in cents, the months still add up to the advance payments.
    shown = distribute(cents(Fraction(1020)), totals)  # type: ignore[arg-type]
    assert sum(shown) == 102000
    assert months[0].kind is Kind.ROUGH
    assert "cannot foretell a refund or a back payment" in rough.note


def test_the_rough_scale_needs_an_advance_and_two_readings_of_every_radiator() -> None:
    config = load(config_data())
    assert model.rough_scale(config, model.chains(config, Ledger(), TZ), TZ) == (
        "no advance payment is configured"
    )
    config = load(config_data(advance_payment={"monthly": 85, "includes_hot_water": True}))
    ledger = Ledger()
    record(ledger, config, "living_window", at(2025, 2, 1), 330)
    assert model.rough_scale(config, model.chains(config, ledger, TZ), TZ) == (
        "Wohnzimmer Fenster needs at least two readings"
    )
    rough = model.rough_scale(config, model.chains(config, year_of_readings(config), TZ), TZ)
    assert isinstance(rough, model.Rough)
    assert "rougher still" in rough.note


# --- Rule K6: the bill ----------------------------------------------------------------------


def test_a_billed_period_whose_readings_match_adds_up_to_the_heating_total_in_cents() -> None:
    config = load(with_factors(config_data(bills=[BILL_2025])))
    ledger = year_of_readings(config)
    chains = model.chains(config, ledger, TZ)
    check = model.check_bill(config, config.bills[0], chains, TZ)
    assert [(line.serial, line.read, line.counts) for line in check.lines] == [
        (LIVING, 1800, False),
        (BEDROOM, 720, False),
        (BATHROOM, 300, False),
    ]
    assert check.read_total_cents == check.billed_total_cents == 35496
    assert check.differences == []
    parts = model.billed_parts(config, config.bills[0])
    assert parts is not None
    assert sum(parts.values()) == 35496
    # The same period from the readings, room by room: consumption and base share in cents.
    start = day_start(date(2025, 1, 1), TZ)
    end = day_start(date(2026, 1, 1), TZ)
    windows = {r: model.period_window(c, start, end) for r, c in chains.items()}
    whole = model.figure(config, chains, windows, (date(2025, 1, 1), date(2026, 1, 1)), None, TZ)
    alone = [
        model.figure(config, chains, {radiator: windows[radiator]}, None, None, TZ)
        for radiator in ("living_window", "bedroom_wall", "bathroom_towel")
    ]
    exact = [figure.consumption_euros() for figure in alone] + [whole.base_euros()]
    total = whole.total()
    assert total is not None
    assert cents(total) == 35496
    shown = distribute(cents(total), exact)  # type: ignore[arg-type]
    assert shown == [15714, 6286, 2619, 10877]
    assert sum(shown) == 35496


def test_differences_beyond_the_tolerance_are_shown_and_one_within_it_is_not() -> None:
    bill = dict(
        BILL_2025,
        heating_total="360.00",
        allocators=[
            {"serial": LIVING, "rated_units": "1802.4"},  # 2.4 more than read: shown
            {"serial": BEDROOM, "rated_units": "720.0"},  # the same
            {"serial": BATHROOM, "rated_units": "300"},  # 0.36 less than read, within 0.5
        ],
    )
    factors = {"living_window": "1.2", "bedroom_wall": "0.8", "bathroom_towel": "0.5006"}
    config = load(with_factors(config_data(bills=[bill]), factors))
    ledger = year_of_readings(config)
    chains = model.chains(config, ledger, TZ)
    check = model.check_bill(config, config.bills[0], chains, TZ)
    assert [(line.difference, line.counts) for line in check.lines] == [
        (Fraction("-2.4"), True),
        (Fraction(0), False),
        (Fraction("0.36"), False),
    ]
    # (1800 + 720 + 300.36) x 0.0873 + 108.77 = 354.987428: 354.99 against 360.00.
    assert check.read_total_cents == 35499
    assert check.total_difference_cents == -501
    assert check.differences == [
        "bill 2025-01-01 to 2025-12-31: allocator 90000001 of Wohnzimmer Fenster has 1800 rated "
        "units by the readings and 1802.4 on the bill",
        "bill 2025-01-01 to 2025-12-31: the readings make the heating 354.99 €, the bill 360.00 €",
    ]
    assert model.problems(config, ledger, chains, TZ) == check.differences


def test_a_bill_line_without_a_reading_at_the_reference_date_is_not_compared() -> None:
    config = load(with_factors(config_data(bills=[BILL_2025])))
    ledger = year_of_readings(config)
    # The bathroom was last read on 1 December: its units up to the reference date are not known.
    short = Ledger(
        [r for r in ledger.readings if not (r.radiator == "bathroom_towel" and r.time.year == 2026)]
    )
    check = model.check_bill(config, config.bills[0], model.chains(config, short, TZ), TZ)
    bathroom = check.lines[2]
    assert (bathroom.read, bathroom.counts) == (None, False)
    assert bathroom.note == "no reading after the reference date yet"
    assert check.read_total_cents is None
    assert check.differences == []


# --- Months, weeks and the monthly information ----------------------------------------------


def test_a_month_runs_from_the_reading_that_opens_it_to_the_one_that_opens_the_next() -> None:
    config = load(config_data())
    ledger = Ledger()
    record(ledger, config, "living_window", at(2025, 3, 4), 600)  # taken late, within ten days
    record(ledger, config, "living_window", at(2025, 4, 1), 800)
    record(ledger, config, "living_window", at(2025, 4, 20), 900)  # not an edge
    chains = model.chains(config, ledger, TZ)
    windows = model.month_windows(config, chains, 2025, 3, TZ)
    assert windows["living_window"] == (at(2025, 3, 4), at(2025, 4, 1))
    assert windows["bedroom_wall"] is None
    assert model.last_complete_month(config, chains, TZ) == (2025, 3)
    april = model.month_windows(config, chains, 2025, 4, TZ)
    assert april["living_window"] is None


def test_two_chosen_weeks_are_compared_from_readings_at_their_edges() -> None:
    config = load(config_data())
    ledger = Ledger()
    for day, value in ((3, 100), (10, 170), (17, 220), (24, 300)):
        record(ledger, config, "living_window", at(2025, 2, day, 8), value)
    chains = model.chains(config, ledger, TZ)
    ordinary = model.week_windows(chains, date(2025, 2, 3), TZ)
    setback = model.week_windows(chains, date(2025, 2, 10), TZ)
    assert chains["living_window"].units(*ordinary["living_window"])[0] == 70  # type: ignore[misc]
    assert chains["living_window"].units(*setback["living_window"])[0] == 50  # type: ignore[misc]
    assert model.week_windows(chains, date(2025, 2, 4), TZ)["living_window"] is None


def test_the_monthly_information_is_compared_in_units_and_kwh_only_as_a_ratio() -> None:
    config = load(with_factors(config_data()))
    ledger = year_of_readings(config)
    ledger.record_monthly("2025-02", Fraction(450), Fraction(700), now=at(2025, 3, 6))
    ledger.record_monthly("2025-03", None, Fraction(560), now=at(2025, 4, 6))
    checks = model.check_monthly(config, ledger, model.chains(config, ledger, TZ), TZ)
    february_rated = 260 * Fraction("1.2") + 140 * Fraction("0.8") + 90 * Fraction("0.5")
    march_rated = 210 * Fraction("1.2") + 120 * Fraction("0.8") + 80 * Fraction("0.5")
    assert [(c.month, c.radiators, c.difference) for c in checks] == [
        ("2025-02", february_rated, february_rated - 450),
        ("2025-03", march_rated, None),
    ]
    assert checks[1].kwh_change == Fraction(560, 700)
    assert checks[1].radiators_change == march_rated / february_rated


def test_the_statistics_of_a_radiator_are_its_readings_and_the_units_counted_so_far() -> None:
    config = load(config_data())
    ledger = Ledger()
    record(ledger, config, "living_window", at(2025, 12, 1, 10, 15), 1380)
    record(ledger, config, "living_window", at(2025, 12, 1, 10, 45), 1381)
    record(ledger, config, "living_window", at(2026, 1, 1, 9), 30, reference_value=Fraction(1500))
    points = model.statistic_points(model.chain(config, config.radiators[0], ledger, TZ))
    assert [(p.hour, p.state, p.total) for p in points] == [
        # Counted from the end of the last reference date, where the display started at zero.
        (at(2025, 12, 1, 10), 1381, 1381),
        (at(2026, 1, 1, 9), 30, 1500 + 30),
    ]


@pytest.mark.parametrize(
    ("parts", "total", "expected"),
    [
        ([Fraction("0.333"), Fraction("0.333"), Fraction("0.334")], 100, [33, 33, 34]),
        ([Fraction(1, 3)] * 3, 100, [34, 33, 33]),
        ([Fraction(0), Fraction(0)], 0, [0, 0]),
    ],
)
def test_the_largest_remainder_method_always_adds_up(
    parts: list[Fraction], total: int, expected: list[int]
) -> None:
    assert distribute(total, parts) == expected
    assert sum(distribute(total, parts)) == total


def test_cents_are_rounded_once_half_up() -> None:
    assert cents(Fraction("354.955")) == 35496
    assert cents(Fraction("354.9549")) == 35495
    assert cents(Fraction("-0.005")) == -1


def test_the_first_bill_counts_from_the_period_start_not_from_the_first_reading() -> None:
    """The owner's case: readings begin in the middle of a billed period. The display's current
    value counts from the end of the last reference date, so the first reading of 950 is 950
    units of the period, and the bill that prints the reference-date values matches."""
    data = config_data(
        bills=[
            {
                "from": "2026-01-01",
                "to": "2026-12-31",
                "price_per_unit": "0.1",
                "base_share": "100.00",
                "heating_total": "340.00",
                "allocators": [
                    {"serial": LIVING, "rated_units": "1000"},
                    {"serial": BEDROOM, "rated_units": "800"},
                    {"serial": BATHROOM, "rated_units": "600"},
                ],
            }
        ]
    )
    for radiator in data["radiators"]:
        radiator["ratings"] = [{"from": "2020-10-01", "scale": "product"}]
    config = load(data)
    ledger = Ledger()
    for radiator, first, reference in (
        ("living_window", 950, 1000),
        ("bedroom_wall", 760, 800),
        ("bathroom_towel", 570, 600),
    ):
        record(ledger, config, radiator, at(2026, 12, 1), first)
        record(ledger, config, radiator, at(2027, 1, 2), 5, reference_value=Fraction(reference))
    chains = model.chains(config, ledger, TZ)
    check = model.check_bill(config, config.bills[0], chains, TZ)
    assert [(line.read, line.counts) for line in check.lines] == [
        (1000, False),
        (800, False),
        (600, False),
    ]
    assert check.read_total_cents == check.billed_total_cents == 34000
    assert model.problems(config, ledger, chains, TZ) == []


def test_an_allocator_installed_after_the_reference_date_counts_from_its_start_value() -> None:
    data = config_data()
    data["radiators"][0]["allocator"] = {"serial": LIVING, "from": "2026-03-01", "start_value": 4}
    config = load(data)
    ledger = Ledger()
    record(ledger, config, "living_window", at(2026, 4, 1), 104)
    chain = model.chain(config, config.radiators[0], ledger, TZ)
    assert (chain.links[0].what, chain.links[0].at) == ("start", at(2026, 3, 1, 0))
    assert chain.units(at(2026, 3, 1, 0), at(2026, 4, 1))[0] == 100


def test_a_bill_entered_for_its_price_before_the_first_reading_is_not_compared() -> None:
    """The demo's and the guide's way to a provisional price: the 2025 bill, readings from
    2026 only. The bill gives its price; it is not a difference and not incomplete."""
    config = load(with_factors(config_data(bills=[BILL_2025])))
    ledger = Ledger()
    record(ledger, config, "living_window", at(2026, 2, 1), 300)
    record(ledger, config, "living_window", at(2026, 3, 1), 600)
    chains = model.chains(config, ledger, TZ)
    check = model.check_bill(config, config.bills[0], chains, TZ)
    assert check.compared is False
    assert {line.note for line in check.lines} == {"no readings in this period"}
    assert check.differences == []
    assert model.problems(config, ledger, chains, TZ) == []


def _exchange_case(
    exchanges: list[dict[str, Any]], lines: list[tuple[str, str]], total: str
) -> tuple[CostsConfig, Ledger]:
    """Product scale, a 2026 bill, first readings in December 2026 after the exchanges."""
    data = config_data(
        bills=[
            {
                "from": "2026-01-01",
                "to": "2026-12-31",
                "price_per_unit": "0.1",
                "base_share": "140.00",
                "heating_total": total,
                "allocators": [{"serial": serial, "rated_units": units} for serial, units in lines],
            }
        ]
    )
    data["radiators"][0]["exchanges"] = exchanges
    for radiator in data["radiators"]:
        radiator["ratings"] = [{"from": "2020-10-01", "scale": "product"}]
    return load(data), Ledger()


def _read_december(config: CostsConfig, ledger: Ledger, living: tuple[int, int]) -> None:
    for radiator, first, reference in (
        ("living_window", *living),
        ("bedroom_wall", 760, 800),
        ("bathroom_towel", 570, 600),
    ):
        record(ledger, config, radiator, at(2026, 12, 1), first)
        record(ledger, config, radiator, at(2027, 1, 2), 5, reference_value=Fraction(reference))


def test_an_exchange_between_the_reference_date_and_the_first_reading_is_counted() -> None:
    """The review's case: the living room's allocator was exchanged on 15 June (final value
    400), readings begin in December. The old allocator's 400 units since the reference date
    are known (0 at the reset, 400 at the exchange) and belong to the bill: 2400 units x 0.1 +
    140 = 380.00 EUR."""
    config, ledger = _exchange_case(
        [{"date": "2026-06-15", "final_value": 400, "serial": REPLACEMENT}],
        [(LIVING, "400"), (REPLACEMENT, "600"), (BEDROOM, "800"), (BATHROOM, "600")],
        "380.00",
    )
    _read_december(config, ledger, (550, 600))
    chains = model.chains(config, ledger, TZ)
    check = model.check_bill(config, config.bills[0], chains, TZ)
    assert [(line.serial, line.read, line.counts) for line in check.lines] == [
        (LIVING, 400, False),
        (REPLACEMENT, 600, False),
        (BEDROOM, 800, False),
        (BATHROOM, 600, False),
    ]
    assert check.read_total_cents == check.billed_total_cents == 38000
    assert model.problems(config, ledger, chains, TZ) == []


def test_two_exchanges_between_the_reference_date_and_the_first_reading_are_counted() -> None:
    config, ledger = _exchange_case(
        [
            {"date": "2026-03-01", "final_value": 150, "serial": REPLACEMENT},
            {"date": "2026-09-01", "final_value": 200, "serial": "90000010", "start_value": 3},
        ],
        [
            (LIVING, "150"),
            (REPLACEMENT, "200"),
            ("90000010", "250"),
            (BEDROOM, "800"),
            (BATHROOM, "600"),
        ],
        "340.00",  # 2000 units x 0.1 + 140
    )
    _read_december(config, ledger, (203, 253))
    chains = model.chains(config, ledger, TZ)
    check = model.check_bill(config, config.bills[0], chains, TZ)
    assert [line.read for line in check.lines] == [150, 200, 250, 800, 600]
    assert check.differences == []
    assert check.read_total_cents == 34000


def test_an_exchange_on_the_reference_date_or_the_day_after_belongs_where_it_happened() -> None:
    """Exchanged on the reference date itself, the new allocator was in service at its end and
    counts the whole next period. Exchanged on the day after, the old one started that period
    at zero and was taken off at its final value."""
    on_the_date, ledger = _exchange_case(
        [{"date": "2025-12-31", "final_value": 1400, "serial": REPLACEMENT}],
        [(REPLACEMENT, "1000"), (BEDROOM, "800"), (BATHROOM, "600")],
        "380.00",
    )
    _read_december(on_the_date, ledger, (950, 1000))
    chain = model.chain(on_the_date, on_the_date.radiators[0], ledger, TZ)
    assert (chain.links[0].what, chain.links[0].device.serial) == ("reset", REPLACEMENT)
    check = model.check_bill(
        on_the_date, on_the_date.bills[0], model.chains(on_the_date, ledger, TZ), TZ
    )
    assert check.differences == []
    assert check.read_total_cents == 38000

    day_after, ledger = _exchange_case(
        [{"date": "2026-01-01", "final_value": 0, "serial": REPLACEMENT}],
        [(LIVING, "0"), (REPLACEMENT, "1000"), (BEDROOM, "800"), (BATHROOM, "600")],
        "380.00",
    )
    _read_december(day_after, ledger, (950, 1000))
    chain = model.chain(day_after, day_after.radiators[0], ledger, TZ)
    assert [(link.what, link.device.serial) for link in chain.links[:3]] == [
        ("reset", LIVING),
        ("final", LIVING),
        ("start", REPLACEMENT),
    ]
    check = model.check_bill(day_after, day_after.bills[0], model.chains(day_after, ledger, TZ), TZ)
    assert check.differences == []
    assert check.read_total_cents == 38000


def parts_shown(figure: model.Figure) -> list[tuple[str, str, float]]:
    """The rows of the attribute ``parts``: source, kind and euros."""
    return [(str(r["source"]), r["kind"], r["euros"]) for r in report._parts(figure, None)]


def priced_steps(config: CostsConfig, *months: tuple[str, int, int, int]) -> model.Figure:
    """A figure of one step each: ``units`` rated units of a radiator within one month."""
    figure = model.Figure()
    device = model.chains(config, year_of_readings(config), TZ)["living_window"].steps[0].device
    radiators = {radiator.id: radiator for radiator in config.radiators}
    for radiator_id, year, month, units in months:
        step = model.Step(
            at(year, month, 2), at(year, month, 20), device, Fraction(1), Fraction(units)
        )
        model._price_steps(config, radiators[radiator_id], [step], None, figure, TZ)
    return figure


def yearly_bill(year: int, price: str, base_share: str) -> dict[str, Any]:
    return dict(
        BILL_2025,
        **{"from": f"{year}-01-01", "to": f"{year}-12-31"},
        price_per_unit=price,
        base_share=base_share,
    )


def test_the_parts_of_two_price_sources_stay_apart_whatever_a_radiator_is_called() -> None:
    data = config_data(
        prices=[
            {
                "from": "2025-01-01",
                "to": "2025-06-30",
                "price_per_unit": "0.10",
                "source": "landlord",
            },
            {"from": "2025-07-01", "price_per_unit": "0.20", "source": "metering_company"},
        ]
    )
    data["radiators"][0]["name"] = "Wohnzimmer, links"
    config = load(with_factors(data))
    figure = priced_steps(
        config,
        ("living_window", 2025, 3, 100),
        ("living_window", 2025, 9, 100),
        ("bedroom_wall", 2025, 4, 50),
        ("bedroom_wall", 2025, 10, 50),
    )
    assert parts_shown(figure) == [
        ("the price from the landlord", "provisional", 15.0),
        ("the price from the metering company", "provisional", 30.0),
    ]


def test_the_consumption_of_two_bills_stays_apart() -> None:
    config = load(
        with_factors(
            config_data(
                bills=[yearly_bill(2023, "0.10", "36.50"), yearly_bill(2025, "0.20", "73.00")]
            )
        )
    )
    # 2024 is priced by the older bill of 2023, 2025 by its own, 2026 by the older one of 2025.
    figure = priced_steps(
        config,
        ("living_window", 2023, 3, 10),
        ("living_window", 2024, 3, 20),
        ("living_window", 2025, 3, 30),
        ("living_window", 2026, 3, 40),
    )
    assert parts_shown(figure) == [
        ("the bill 2023-01-01 to 2023-12-31", "read", 1.0),
        ("the price of the bill 2023-01-01 to 2023-12-31", "provisional", 2.0),
        ("the bill 2025-01-01 to 2025-12-31", "read", 6.0),
        ("the price of the bill 2025-01-01 to 2025-12-31", "provisional", 8.0),
    ]


def test_the_base_share_of_two_bills_stays_apart() -> None:
    config = load(
        with_factors(
            config_data(
                bills=[yearly_bill(2023, "0.10", "36.50"), yearly_bill(2024, "0.20", "73.20")]
            )
        )
    )
    figure = model.Figure()
    model.add_base(config, date(2023, 12, 1), date(2024, 2, 1), None, figure, Fraction(1))
    assert parts_shown(figure) == [
        ("base share, the bill 2023-01-01 to 2023-12-31", "read", 3.1),
        ("base share, the bill 2024-01-01 to 2024-12-31", "read", 6.2),
    ]


def test_the_base_share_of_two_older_bills_stays_apart() -> None:
    config = load(
        with_factors(
            config_data(
                bills=[yearly_bill(2023, "0.10", "36.50"), yearly_bill(2025, "0.20", "73.00")]
            )
        )
    )
    figure = model.Figure()
    for day in (date(2024, 3, 1), date(2026, 3, 1)):
        model.add_base(config, day, day + timedelta(days=10), None, figure, Fraction(1))
    assert parts_shown(figure) == [
        ("base share, the bill 2023-01-01 to 2023-12-31", "provisional", 1.0),
        ("base share, the bill 2025-01-01 to 2025-12-31", "provisional", 2.0),
    ]
