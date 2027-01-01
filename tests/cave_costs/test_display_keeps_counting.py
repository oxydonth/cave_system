"""Displays that do not start again from zero after the reference date
(``display_restarts: false``, concept sections 15.2 and 15.9). Every value is invented."""

from __future__ import annotations

from fractions import Fraction
from typing import Any

import pytest

from custom_components.cave_costs import model, radio, report
from custom_components.cave_costs.ledger import Ledger, Outcome, day_start
from custom_components.cave_costs.schema import ConfigError
from tests.cave_costs.synthetic import LIVING, NOW, REPLACEMENT, TZ, at, config_data, load, record
from tests.cave_costs.test_radio import payload

KEEPS = load(config_data(display_restarts=False))
RESTARTS = load(config_data())
NEW_YEAR = at(2026, 1, 1, 0)


def _enter(ledger: Ledger, value: int, reference: int | None = None, **how: Any) -> Outcome:
    return ledger.record(
        how.get("config", KEEPS),
        "living_window",
        how.get("when", at(2026, 1, 1, 12)),
        Fraction(value),
        "dashboard",
        now=NOW,
        tz=TZ,
        reference_value=None if reference is None else Fraction(reference),
    )


def _december() -> Ledger:
    ledger = Ledger()
    record(ledger, KEEPS, "living_window", at(2025, 12, 1), 1380)
    return ledger


def test_the_new_period_counts_on_from_the_reference_date_value() -> None:
    ledger = _december()
    outcome = _enter(ledger, 1504, 1500)
    assert (outcome.status, outcome.needs_reference) == ("recorded", False)
    chain = model.chain(KEEPS, KEEPS.radiators[0], ledger, TZ)
    assert chain.units(at(2025, 12, 1), NEW_YEAR)[0] == 120
    assert chain.units(NEW_YEAR, at(2026, 1, 1, 12))[0] == 4
    assert model.period_start(KEEPS, at(2026, 1, 1, 12), TZ) == NEW_YEAR
    window = model.period_window(chain, NEW_YEAR, at(2026, 1, 2))
    assert window == (NEW_YEAR, at(2026, 1, 1, 12))
    # The same entries on displays that restart: the whole value belongs to the new period.
    chain = model.chain(RESTARTS, RESTARTS.radiators[0], ledger, TZ)
    assert chain.units(NEW_YEAR, at(2026, 1, 1, 12))[0] == 1504


def test_without_the_reference_date_value_neither_side_of_it_is_guessed() -> None:
    ledger = _december()
    assert _enter(ledger, 1504).needs_reference
    chain = model.chain(KEEPS, KEEPS.radiators[0], ledger, TZ)
    assert chain.units(at(2025, 12, 1), NEW_YEAR)[0] is None
    assert chain.units(NEW_YEAR, at(2026, 1, 1, 12))[0] is None
    outcome = ledger.correct(KEEPS, "living_window", now=NOW, tz=TZ, reference_value=Fraction(1500))
    assert outcome.status == "recorded"
    chain = model.chain(KEEPS, KEEPS.radiators[0], ledger, TZ)
    assert chain.units(at(2025, 12, 1), at(2026, 1, 1, 12))[0] == 124


def test_a_first_reading_counts_from_the_reference_date_value_entered_with_it() -> None:
    """The allocator was there before the last reference date: what it showed then is unknown
    until it is entered, and is not taken for zero."""
    ledger = Ledger()
    assert _enter(ledger, 1590, when=at(2025, 3, 1)).needs_reference
    chain = model.chain(KEEPS, KEEPS.radiators[0], ledger, TZ)
    assert [step.raw for step in chain.steps] == [None]
    assert "reference-date value of Wohnzimmer Fenster for 2024-12-31" in str(
        chain.steps[0].problem
    )
    ledger.correct(KEEPS, "living_window", now=NOW, tz=TZ, reference_value=Fraction(1000))
    chain = model.chain(KEEPS, KEEPS.radiators[0], ledger, TZ)
    assert [step.raw for step in chain.steps] == [590]
    assert chain.links[0].at == day_start(at(2025, 1, 1).date(), TZ)


def test_a_lower_value_after_the_reference_date_is_refused() -> None:
    ledger = _december()
    outcome = _enter(ledger, 30)
    assert outcome.status == "refused"
    assert outcome.reason.startswith("30 is lower than 1380")
    assert "display_restarts: false" in outcome.reason
    assert _enter(ledger, 30, config=RESTARTS).status == "recorded"


def test_a_reference_date_value_above_the_current_value_is_refused() -> None:
    ledger = _december()
    outcome = _enter(ledger, 1504, 1505)
    assert outcome.status == "refused"
    assert outcome.reason.startswith("the reference-date value 1505 is higher than")
    assert _enter(ledger, 1504, 1504).status == "recorded"


def test_too_many_units_a_day_are_held_across_the_reference_date_too() -> None:
    assert _enter(_december(), 99000, 1500).status == "held"


def test_an_earlier_reading_cannot_be_higher_than_one_after_the_reference_date() -> None:
    ledger = _december()
    _enter(ledger, 1504)
    outcome = _enter(ledger, 1600, when=at(2025, 12, 20))
    assert outcome.status == "refused"
    assert "1504" in outcome.reason


@pytest.mark.parametrize(
    ("value", "when", "status"),
    [
        (1490, at(2026, 1, 2), "refused"),
        (1501, at(2026, 1, 2), "recorded"),
        (1501, at(2025, 12, 20), "refused"),
        (1490, at(2025, 12, 20), "recorded"),
    ],
)
def test_a_backdated_reading_fits_the_reference_date_value_already_entered(
    value: int, when: Any, status: str
) -> None:
    ledger = _december()
    _enter(ledger, 1504, 1500, when=at(2026, 1, 5))
    outcome = _enter(ledger, value, when=when)
    assert outcome.status == status, outcome.reason
    if status == "refused":
        assert "does not fit the reference-date value 1500 of 2025-12-31" in outcome.reason


def test_a_reference_date_value_below_an_earlier_reading_is_refused_over_years_too() -> None:
    ledger = Ledger()
    _enter(ledger, 1380, when=at(2024, 12, 1))
    outcome = _enter(ledger, 1504, 150)
    assert outcome.status == "refused"
    assert outcome.reason.startswith("the reference-date value 150 is lower than 1380")
    assert _enter(ledger, 1504, 1450).status == "recorded"


def test_a_home_with_readings_is_asked_for_the_value_before_the_first_of_them() -> None:
    """Entered while the file still said that the displays restart; then the key is set."""
    ledger = Ledger()
    for month, value in ((11, 1300), (12, 1380)):
        _enter(ledger, value, config=RESTARTS, when=at(2025, month, 1))
    radiator = KEEPS.radiators[0]
    assert ledger.missing_reference_values(RESTARTS, RESTARTS.radiators[0], TZ) == []
    missing = ledger.missing_reference_values(KEEPS, radiator, TZ)
    assert [(instant, reading.value) for instant, reading in missing] == [(at(2025, 1, 1, 0), 1300)]
    now = at(2025, 12, 2)
    shown = report.build(KEEPS, ledger, now, TZ).radiators["living_window"]
    assert shown.attributes["reference_value_needed"] == ["2024-12-31"]
    assert shown.attributes["units_this_period"] is None
    outcome = ledger.correct(
        KEEPS,
        "living_window",
        now=NOW,
        tz=TZ,
        reading_id=missing[0][1].id,
        reference_value=Fraction(980),
    )
    assert outcome.status == "recorded", outcome.reason
    assert ledger.missing_reference_values(KEEPS, radiator, TZ) == []
    shown = report.build(KEEPS, ledger, now, TZ).radiators["living_window"]
    assert shown.attributes["reference_value_needed"] == []
    assert shown.attributes["units_this_period"] == 400


def test_an_allocator_installed_since_the_reference_date_is_asked_for_nothing() -> None:
    data = config_data(display_restarts=False)
    data["radiators"][0]["allocator"] |= {"from": "2025-06-01", "start_value": 500}
    for rating in data["radiators"][0].get("ratings", []):
        rating["from"] = "2025-06-01"
    config = load(data)
    ledger = Ledger()
    assert _enter(ledger, 499, config=config, when=at(2025, 12, 1)).status == "refused"
    outcome = _enter(ledger, 600, config=config, when=at(2025, 12, 1))
    assert (outcome.status, outcome.needs_reference) == ("recorded", False)
    assert ledger.missing_reference_values(config, config.radiators[0], TZ) == []
    # A first reading after the reference date: below the start value neither is possible.
    ledger = Ledger()
    assert _enter(ledger, 499, config=config).status == "refused"
    assert _enter(ledger, 600, 100, config=config).status == "refused"
    assert _enter(ledger, 600, 590, config=config).status == "recorded"


def test_an_exchange_before_the_first_reading_takes_the_old_allocators_value() -> None:
    data = config_data(display_restarts=False)
    data["radiators"][0]["exchanges"] = [
        {"date": "2026-02-10", "final_value": 1520, "serial": REPLACEMENT, "start_value": 7}
    ]
    config = load(data)
    ledger = Ledger()
    when = at(2026, 3, 1)
    assert _enter(Ledger(), 30, config=config, when=when).needs_reference
    outcome = _enter(ledger, 30, 1500, config=config, when=when)
    assert outcome.status == "recorded", outcome.reason
    chain = model.chain(config, config.radiators[0], ledger, TZ)
    assert chain.units(NEW_YEAR, when)[0] == (1520 - 1500) + (30 - 7)


def test_the_radio_brings_the_reference_date_value_with_the_new_periods_telegram() -> None:
    ledger = _december()
    telegram = radio.Telegram(
        serial=KEEPS.radiators[0].serial,
        current=Fraction(1504),
        reference_date=at(2025, 12, 31).date(),
        reference_value=Fraction(1500),
    )
    now = at(2026, 1, 1, 12)
    found = radio.reference_value_for(KEEPS, ledger, KEEPS.radiators[0], telegram, now, TZ)
    assert found == 1500
    assert _enter(ledger, 1504, int(found)).status == "recorded"


def test_an_exchange_after_the_reference_date_starts_from_the_new_start_value() -> None:
    data = config_data(display_restarts=False)
    data["radiators"][0]["exchanges"] = [
        {"date": "2026-01-10", "final_value": 1520, "serial": REPLACEMENT, "start_value": 7}
    ]
    config = load(data)
    ledger = _december()
    assert _enter(ledger, 5, config=config, when=at(2026, 1, 12)).status == "refused"
    # The old allocator's reference-date value may be above the new one's current value.
    outcome = _enter(ledger, 10, 1500, config=config, when=at(2026, 1, 12))
    assert outcome.status == "recorded", outcome.reason
    chain = model.chain(config, config.radiators[0], ledger, TZ)
    assert chain.units(NEW_YEAR, at(2026, 1, 12))[0] == (1520 - 1500) + (10 - 7)


@pytest.mark.parametrize("value", ["no", 0, None])
def test_the_key_takes_only_true_or_false(value: object) -> None:
    with pytest.raises(ConfigError, match=r'"display_restarts": must be true or false'):
        load(config_data(display_restarts=value))


def test_displays_restart_unless_the_file_says_otherwise() -> None:
    assert RESTARTS.display_restarts
    assert not KEEPS.display_restarts


def _exchanged_in_february() -> Any:
    data = config_data(display_restarts=False, radio={"driver": "qcaloric"})
    data["radiators"][0]["exchanges"] = [
        {"date": "2026-02-10", "final_value": 1520, "serial": REPLACEMENT}
    ]
    return load(data)


@pytest.mark.parametrize("first", [at(2026, 1, 5), at(2026, 3, 1)])
def test_a_new_allocators_telegram_does_not_answer_for_the_old_one(first: Any) -> None:
    config = _exchanged_in_february()
    ledger = Ledger()
    value = 1504 if first.month == 1 else 30
    assert _enter(ledger, value, config=config, when=first).needs_reference
    receiver = radio.RadioReceiver(config)
    message = payload(REPLACEMENT, 31, set_date="2025-12-31", consumption_at_set_date_hca=0)
    decision = receiver.on_telegram(REPLACEMENT, message, ledger, at(2026, 3, 2), TZ)
    assert decision is not None
    assert decision.complete is None
    assert len(ledger.missing_reference_values(config, config.radiators[0], TZ)) == 1


def test_the_allocators_own_later_telegram_completes_the_first_reading() -> None:
    config = load(config_data(display_restarts=False, radio={"driver": "qcaloric"}))
    ledger = Ledger()
    _enter(ledger, 1504, config=config)
    message = payload(LIVING, 1506, set_date="2025-12-31", consumption_at_set_date_hca=1500)
    decision = radio.RadioReceiver(config).on_telegram(LIVING, message, ledger, at(2026, 1, 2), TZ)
    assert decision is not None
    assert decision.complete is not None
    assert decision.complete.value == 1504


def test_a_reference_date_value_above_the_old_allocators_final_value_is_refused() -> None:
    config = _exchanged_in_february()
    outcome = _enter(Ledger(), 30, 1600, config=config, when=at(2026, 3, 1))
    assert outcome.status == "refused"
    assert "higher than the final value 1520" in outcome.reason


def test_a_reading_before_the_first_asks_for_no_value_that_is_known() -> None:
    ledger = Ledger()
    _enter(ledger, 1504, 1500, when=at(2026, 1, 5))
    outcome = _enter(ledger, 1502, when=at(2026, 1, 2))
    assert (outcome.status, outcome.needs_reference) == ("recorded", False)
    assert ledger.missing_reference_values(KEEPS, KEEPS.radiators[0], TZ) == []
