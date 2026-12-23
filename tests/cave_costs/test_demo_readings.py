"""The demo's two changes and the past readings ``cave demo`` invents for them (work package 89):
``sim/demo/costs.yaml`` and ``ops/cave_ops/commands/demo.py`` have to agree, whatever day the demo
is started."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from cave_ops.commands.demo import demo_readings
from custom_components.cave_costs import report
from custom_components.cave_costs.effect import Outcome
from custom_components.cave_costs.ledger import Ledger
from custom_components.cave_costs.schema import load_file, load_heating_rooms
from tests.cave_costs.synthetic import TZ, at

DEMO = Path(__file__).resolve().parents[2] / "sim" / "demo"


@pytest.mark.parametrize(
    "today", [date(2026, 12, 23), date(2027, 1, 2), date(2027, 3, 1), date(2031, 6, 30)]
)
def test_the_demo_answers_one_less_and_one_cannot_tell(today: date) -> None:
    config = load_file(DEMO / "costs.yaml", load_heating_rooms(DEMO / "heating.yaml"))
    ledger = Ledger.from_json(demo_readings(today)["ledger"])
    built = report.build(config, ledger, at(today.year, today.month, today.day, 12), TZ)
    assert built.changes is not None
    newest, older = built.changes.attributes["changes"]
    assert (newest["rooms"], newest["result"]) == (["Schlafzimmer"], Outcome.CANNOT_TELL)
    assert newest["reason"].key == "change_too_small"
    assert (older["rooms"], older["result"]) == (["Wohnzimmer"], Outcome.LESS)
    low, high = older["range"]
    assert -75 < low < -50 < high < -25
    # The readings agree with the demo's bill, allocator by allocator (the hall's was installed
    # after it, so the flat's total is not compared), and nothing needs attention.
    (bill,) = built.bill_check.attributes["bills"]
    assert [(line["billed"], line["read"]) for line in bill["allocators"]] == [
        (1800.0, 1800.0),
        (720.0, 720.0),
        (300.0, 300.0),
    ]
    assert built.problems == []
    # No reference date is left without its value, so a reading entered today is counted.
    assert not built.changes.attributes["changes"][1].get("radiator")
    for radiator in ("living_window", "bedroom_wall", "bathroom_towel"):
        assert not built.radiators[radiator].attributes.get("reference_value_needed")
