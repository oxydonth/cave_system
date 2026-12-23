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


def test_the_two_weeks_say_their_weather_and_correct_nothing() -> None:
    config = load(config_data(outdoor_temperatures={"months": {"2025-02": {"mean": 2}}}))
    ledger = Ledger()
    for radiator in ("living_window", "bedroom_wall", "bathroom_towel"):
        for day, value in ((3, 100), (10, 170), (17, 220)):
            record(ledger, config, radiator, at(2025, 2, day, 8), value)
    chosen = (date(2025, 2, 3), date(2025, 2, 10))
    built = report.build(config, ledger, at(2025, 2, 18), TZ, weeks=chosen)
    attributes = built.week_comparison.attributes
    # Seven days of 20 - 2 each; the percentage is of the raw units all the same.
    assert (attributes["degree_days_a"], attributes["degree_days_b"]) == (126, 126)
    assert built.week_comparison.state == round((150 - 210) / 210 * 100, 1)
    assert "Nothing is corrected for the weather." in attributes["note"]
    # The table's long-term means are not this year's weather.
    plain = report.build(load(config_data()), ledger, at(2025, 2, 18), TZ, weeks=chosen)
    assert plain.week_comparison.attributes["degree_days_a"] is None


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


def _cents(value: float) -> int:
    return round(value * 100)


def _scenarios() -> list[tuple[str, report.Report]]:
    """Reports with every kind of euros: billed, read, provisional, rough."""
    built: list[tuple[str, report.Report]] = []
    billed = load(with_factors(config_data(bills=[BILL_2025])))
    built.append(("billed and read", report.build(billed, year_of_readings(billed), NOW, TZ)))
    later = _with_february(billed, year_of_readings(billed))
    built.append(("provisional", report.build(billed, later, at(2026, 2, 3, 12), TZ)))
    rough = load(config_data(advance_payment={"monthly": 85}))
    built.append(("rough", report.build(rough, year_of_readings(rough), NOW, TZ)))
    # The review's case: a landlord's price of 0.105 and a provisional base share from the 2025
    # bill; each part rounded on its own would make 32.45 + 8.50 = 40.95 against 40.94.
    bill = dict(BILL_2025, base_share="100.03", allocators=[])
    prices = [{"from": "2026-01-01", "price_per_unit": "0.105", "source": "landlord"}]
    data = config_data(bills=[bill], prices=prices)
    for radiator in data["radiators"]:
        radiator["ratings"] = [{"from": "2020-10-01", "scale": "product"}]
    review = load(data)
    ledger = Ledger()
    for radiator, value in (("living_window", 101), ("bedroom_wall", 103), ("bathroom_towel", 105)):
        record(ledger, review, radiator, at(2026, 1, 1, 1), 0)
        record(ledger, review, radiator, at(2026, 2, 1, 1), value)
    built.append(("review", report.build(review, ledger, at(2026, 2, 3, 12), TZ)))
    return built


def test_the_parts_of_every_figure_add_up_to_its_state_in_cents() -> None:
    """Rule K5: where parts are shown with a total, they add up to the total shown."""
    kinds: set[str] = set()
    checked = 0
    for name, built in _scenarios():
        for (scope, period), shown in built.costs.items():
            if shown.state is None:
                continue
            parts = shown.attributes["parts"]
            assert sum(_cents(part["euros"]) for part in parts) == _cents(shown.state), (
                name,
                scope,
                period,
                parts,
                shown.state,
            )
            if "read_parts" in shown.attributes and shown.attributes["read"] is not None:
                read_parts = shown.attributes["read_parts"]
                assert sum(_cents(p["euros"]) for p in read_parts) == _cents(
                    shown.attributes["read"]
                )
            kinds.update(part["kind"] for part in parts)
            checked += 1
    assert kinds >= {"billed", "read", "provisional", "rough"}
    assert checked > 20
    review = dict(_scenarios())["review"].costs[("home", "this_period")]
    assert review.state == 40.94
    # 309 x 0.105 = 32.445 and 100.03 x 31 / 365 = 8.4957: 4094 cents, the leftover cent to
    # the larger remainder.
    assert [part["euros"] for part in review.attributes["parts"]] == [32.44, 8.50]


def test_the_bill_check_says_not_compared_for_a_bill_before_the_readings() -> None:
    config = load(with_factors(config_data(bills=[BILL_2025])))
    ledger = Ledger()
    record(ledger, config, "living_window", at(2026, 2, 1), 300)
    built = report.build(config, ledger, at(2026, 2, 3), TZ)
    assert built.bill_check.state == "not_compared"
    assert built.bill_check.attributes["bills"][0]["compared"] is False


def test_a_billed_flat_figure_has_one_base_share() -> None:
    """A bill whose lines and base share do not make its total (the deliberate difference of
    rule K6): `parts` and `base_share_euros` show the same base share, and the parts add up."""
    bill = dict(BILL_2025, heating_total="360.00")
    config = load(with_factors(config_data(bills=[bill])))
    built = report.build(config, year_of_readings(config), NOW, TZ)
    home = built.costs[("home", "previous_period")]
    assert home.state == 360.0
    parts = home.attributes["parts"]
    assert parts[1]["source"].startswith("base share")
    assert parts[1]["euros"] == home.attributes["base_share_euros"]
    assert sum(_cents(part["euros"]) for part in parts) == 36000
    rooms = sum(
        _cents(built.costs[(room, "previous_period")].state)
        for room in ("living_room", "bedroom", "bathroom")
    )
    assert rooms + _cents(home.attributes["base_share_euros"]) == 36000
