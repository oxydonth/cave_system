"""Rule N5 of work package 79: the generator has a word for every raw value that an integration
can give a card, so that a new one without a German word fails here and not on the wall."""

from __future__ import annotations

import re
from pathlib import Path

from custom_components.cave_bins.renewal import PROBLEMS
from custom_components.cave_costs.calculator import ALL_CHANGES, UNITS_OF_CHANGE
from custom_components.cave_costs.model import NOT_PRICED, Kind
from custom_components.cave_heating.driver import Status
from custom_components.cave_heating.logic import Reason
from custom_components.cave_laundry.logic import Phase
from tools import render_dashboard as generator

WWW = Path(__file__).parents[2] / "homeassistant" / "www"


def test_every_thermostat_status_has_a_word() -> None:
    assert set(generator._THERMOSTAT_WORDS) == {status.value for status in Status}


def test_every_phase_of_a_machine_has_a_word() -> None:
    phases = {phase.value for phase in Phase}
    assert set(generator._LAUNDRY_PHASES) == phases
    for card in ("cave-wall-card.js", "cave-plan-card.js"):
        [machine] = re.findall(r"const MACHINE = \[(.*?)\];", (WWW / card).read_text("utf-8"))
        assert set(re.findall(r'"(\w+)"', machine)) == phases, card


def test_every_problem_of_the_citys_form_has_a_word() -> None:
    assert set(generator._PROBLEMS) == set(PROBLEMS)


def test_every_kind_of_a_figure_has_a_word() -> None:
    assert set(generator._KINDS) == {kind.label for kind in Kind} | {NOT_PRICED}


def test_every_word_of_the_calculator_has_a_word() -> None:
    assert set(generator._CHANGES) == set(ALL_CHANGES)
    assert set(generator._UNITS_OF_CHANGE) == set(UNITS_OF_CHANGE.values()) | {"K"}
    assert set(generator._BASES) == {"kWh", "raw", "rated"}


def test_every_reason_of_the_heating_has_a_word_on_the_wall() -> None:
    text = (WWW / "cave-wall-card.js").read_text("utf-8")
    [reasons] = re.findall(r"const REASONS = \[(.*?)\];", text)
    assert {reason.value for reason in Reason} <= set(re.findall(r'"(\w+)"', reasons))
