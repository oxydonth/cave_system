"""What the entities show (concept section 15.9), from the pure report."""

from __future__ import annotations

from datetime import date
from fractions import Fraction

from custom_components.cave_costs import report
from custom_components.cave_costs.ledger import Ledger
from tests.cave_costs.synthetic import (
    BILL_2025,
    TZ,
    at,
    config_data,
    load,
    record,
    with_factors,
    year_of_readings,
)

NOW = at(2026, 1, 20, 12)


def _with_february(config: object, ledger: Ledger) -> Ledger:
    for radiator, value in (("living_window", 300), ("bedroom_wall", 150), ("bathroom_towel", 90)):
        record(ledger, config, radiator, at(2026, 2, 1), value)  # type: ignore[arg-type]
    return ledger


def test_the_previous_period_shows_the_bill_and_the_readings_beside_it() -> None:
    config = load(with_factors(config_data(bills=[BILL_2025])))
    built = report.build(config, year_of_readings(config), NOW, TZ)
    home = built.costs[("home", "previous_period")]
    assert home.state == 354.96
    assert home.attributes["kind"] == "billed"
    assert home.attributes["read"] == 354.96
    assert home.attributes["period"] == "2025-01-01 to 2025-12-31"
    rooms = {
        room: built.costs[(room, "previous_period")].state
        for room in ("living_room", "bedroom", "bathroom")
    }
    assert rooms == {"living_room": 157.14, "bedroom": 62.86, "bathroom": 26.19}
    assert home.attributes["base_share_euros"] == 108.77
    assert built.bill_check.state == "matches"
    assert built.units[("home", "previous_period")].state == 1800 + 720 + 300
    assert built.units[("home", "previous_period")].attributes["basis"] == "rated"


def test_last_month_with_its_share_and_the_month_before() -> None:
    config = load(with_factors(config_data(bills=[BILL_2025])))
    ledger = _with_february(config, year_of_readings(config))
    built = report.build(config, ledger, at(2026, 2, 3, 12), TZ)
    living = built.units[("living_room", "last_month")]
    assert living.attributes["period"] == "2026-01"
    assert living.state == round((300 - 30) * 1.2, 2)
    # December, the month before: (1500 - 1380 + 30) x 1.2 = 180.
    assert living.attributes["previous_month"] == 180.0
    assert living.attributes["change_percent"] == round((324 - 180) / 180 * 100, 1)
    rated = {"living_room": Fraction(324), "bedroom": Fraction(104), "bathroom": Fraction(40)}
    total = sum(rated.values())
    assert living.attributes["share_percent"] == round(float(rated["living_room"] / total * 100), 1)
    january = built.costs[("home", "last_month")]
    # Priced provisionally at the 2025 bill's price; the base share of the 2025 bill's days too.
    assert january.attributes["kind"] == "provisional"
    exact = 468 * Fraction("0.0873") + 31 * Fraction("108.77") / 365
    assert january.state == round(float(exact), 2)


def test_without_scale_factor_or_price_units_are_raw_and_euros_not_priced() -> None:
    config = load(config_data())
    built = report.build(config, year_of_readings(config), NOW, TZ)
    units = built.units[("home", "previous_period")]
    assert units.state == 1500 + 900 + 600
    assert units.attributes["basis"] == "raw"
    assert "raw units" in units.attributes["note"]
    cost = built.costs[("home", "previous_period")]
    assert cost.state is None
    assert cost.attributes["kind"] == "not priced"
    assert built.costs[("bedroom", "previous_period")].state is None


def test_rough_euros_carry_the_sentence_that_they_foretell_nothing() -> None:
    config = load(config_data(advance_payment={"monthly": 85}))
    built = report.build(config, year_of_readings(config), NOW, TZ)
    cost = built.costs[("home", "previous_period")]
    assert cost.attributes["kind"] == "rough"
    assert "cannot foretell a refund or a back payment" in cost.attributes["note"]
    rooms = sum(
        built.costs[(room, "previous_period")].state
        for room in ("living_room", "bedroom", "bathroom")
    )
    assert round(rooms + cost.attributes["base_share_euros"], 2) == cost.state


def test_the_two_chosen_weeks() -> None:
    config = load(config_data())
    ledger = Ledger()
    for radiator in ("living_window", "bedroom_wall", "bathroom_towel"):
        for day, value in ((3, 100), (10, 170), (17, 220)):
            record(ledger, config, radiator, at(2025, 2, day, 8), value)
    built = report.build(
        config, ledger, at(2025, 2, 18), TZ, weeks=(date(2025, 2, 3), date(2025, 2, 10))
    )
    weeks = built.week_comparison
    assert weeks.attributes["units_a"] == 210
    assert weeks.attributes["units_b"] == 150
    assert weeks.state == round((150 - 210) / 210 * 100, 1)
    built = report.build(
        config, ledger, at(2025, 2, 18), TZ, weeks=(date(2025, 2, 3), date(2025, 2, 11))
    )
    assert built.week_comparison.state is None
    assert built.week_comparison.attributes["missing_b"] == [
        "Wohnzimmer Fenster",
        "Schlafzimmer",
        "Bad",
    ]


def test_due_radiators_from_the_reminder_moment() -> None:
    config = load(config_data(reminder={"day": 3, "time": "18:30"}))
    ledger = Ledger()
    record(ledger, config, "living_window", at(2026, 2, 3, 7), 10)
    assert report.due_radiators(config, ledger, at(2026, 2, 3, 18, 29), TZ) == []
    assert report.due_radiators(config, ledger, at(2026, 2, 3, 18, 30), TZ) == [
        "bedroom_wall",
        "bathroom_towel",
    ]
    never = load(config_data(reminder=False))
    assert report.due_radiators(never, ledger, at(2026, 2, 20), TZ) == []


def test_a_price_without_bill_or_advance_says_the_base_share_is_not_known() -> None:
    prices = [{"from": "2025-01-01", "price_per_unit": "0.08", "source": "landlord"}]
    config = load(with_factors(config_data(prices=prices)))
    built = report.build(config, year_of_readings(config), NOW, TZ)
    cost = built.costs[("home", "previous_period")]
    assert cost.attributes["kind"] == "provisional"
    assert cost.state == round(2820 * 0.08, 2)
    assert cost.attributes["base_share"].startswith("not known")
