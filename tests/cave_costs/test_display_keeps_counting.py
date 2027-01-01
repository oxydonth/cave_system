"""Displays that do not start again from zero after the reference date
(``display_restarts: false``, concept sections 15.2 and 15.9). Every value is invented."""

from __future__ import annotations

from fractions import Fraction
from typing import Any

import pytest

from custom_components.cave_costs import model
from custom_components.cave_costs.ledger import Ledger, Outcome, day_start
from custom_components.cave_costs.schema import ConfigError
from tests.cave_costs.synthetic import NOW, REPLACEMENT, TZ, at, config_data, load, record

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
    _enter(ledger, 1590, when=at(2025, 3, 1))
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
    _enter(ledger, 1504, 1500)
    outcome = _enter(ledger, 1600, when=at(2025, 12, 20))
    assert outcome.status == "refused"
    assert "1504" in outcome.reason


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
