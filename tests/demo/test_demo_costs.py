"""``sim/demo/costs.yaml`` fits the demo home (concept section 15.10): it is valid against the
demo's heating.yaml, has three allocators, one per heated room with a thermostat, and one bill
whose figures add up as rule K5 rounds them."""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

from cave_ops.commands.demo import COSTS, HEATING
from custom_components.cave_costs.money import cents
from custom_components.cave_costs.schema import load_file, load_heating_rooms

REPO = Path(__file__).resolve().parents[2]


def test_the_demo_command_applies_this_file() -> None:
    assert REPO / COSTS == REPO / "sim" / "demo" / "costs.yaml"


def test_the_demo_costs_are_valid_with_three_allocators_and_one_bill() -> None:
    config = load_file(REPO / COSTS, load_heating_rooms(REPO / HEATING))
    assert [(r.id, r.room) for r in config.radiators] == [
        ("living_window", "living_room"),
        ("bedroom_wall", "bedroom"),
        ("bathroom_towel", "bathroom"),
    ]
    assert all(not config.room(r.room).own for r in config.radiators)  # type: ignore[union-attr]
    (bill,) = config.bills
    exact = sum((line.rated_units * bill.price_per_unit for line in bill.allocators), Fraction(0))
    assert cents(exact + bill.base_share) == cents(bill.heating_total)


def test_the_demo_costs_take_the_heatings_outdoor_temperature() -> None:
    """Work packages 28 and 32: the counters use ``sensor.cave_outdoor_temperature``."""
    config = load_file(REPO / COSTS, load_heating_rooms(REPO / HEATING))
    assert config.outdoor.entity == "sensor.cave_outdoor_temperature"
