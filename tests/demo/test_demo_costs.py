"""``sim/demo/costs.yaml`` fits the demo home (concept section 15.10): it is valid against the
demo's heating.yaml, has four allocators, one per heated room with a thermostat, and one bill
whose figures add up as rule K5 rounds them. The hall's allocator is received by radio (work
package 30), with the key and number of the simulated allocator of ``sim/demo/home.yaml``."""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

from cave_ops.commands.demo import COSTS, HEATING, LAUNDRY
from cave_sim.home import load_home
from cave_sim.testing import DEMO_HOME
from custom_components.cave_costs.money import cents
from custom_components.cave_costs.schema import load_file, load_heating_rooms
from custom_components.cave_laundry.schema import load_file as load_laundry

REPO = Path(__file__).resolve().parents[2]


def test_the_demo_command_applies_this_file() -> None:
    assert REPO / COSTS == REPO / "sim" / "demo" / "costs.yaml"


def test_the_demo_costs_are_valid_with_four_allocators_and_one_bill() -> None:
    config = load_file(REPO / COSTS, load_heating_rooms(REPO / HEATING))
    assert [(r.id, r.room) for r in config.radiators] == [
        ("living_window", "living_room"),
        ("bedroom_wall", "bedroom"),
        ("bathroom_towel", "bathroom"),
        ("hall_radiator", "hall"),
    ]
    assert all(not config.room(r.room).own for r in config.radiators)  # type: ignore[union-attr]
    (bill,) = config.bills
    exact = sum((line.rated_units * bill.price_per_unit for line in bill.allocators), Fraction(0))
    assert cents(exact + bill.base_share) == cents(bill.heating_total)


def test_the_demo_costs_take_the_heatings_outdoor_temperature() -> None:
    """Work packages 28 and 32: the counters use ``sensor.cave_outdoor_temperature``."""
    config = load_file(REPO / COSTS, load_heating_rooms(REPO / HEATING))
    assert config.outdoor.entity == "sensor.cave_outdoor_temperature"


def test_the_demo_hall_allocator_is_the_simulated_one_received_by_radio() -> None:
    config = load_file(REPO / COSTS, load_heating_rooms(REPO / HEATING))
    assert config.radio is not None
    assert config.radio.driver == "qcaloric"
    hall = config.radiator("hall_radiator")
    assert hall is not None
    allocators = load_home(DEMO_HOME).allocators
    assert allocators is not None
    (simulated,) = allocators.devices
    (device,) = hall.devices
    assert (device.serial, device.start) == (simulated.serial, simulated.installed)
    assert simulated.key is not None
    assert device.key == simulated.key.hex().upper()
    assert config.reference_date == simulated.reference_date


def test_the_demo_measures_its_dryer_and_the_laundry_names_that_price() -> None:
    """Work package 77: the dryer of the demo's home, with a price the laundry names."""
    config = load_file(REPO / COSTS, load_heating_rooms(REPO / HEATING))
    assert config.electricity is not None
    (dryer,) = config.electricity.devices
    assert (dryer.id, dryer.energy) == ("dryer", "sensor.trockner_energy")
    assert config.electricity.priced
    laundry = load_laundry(REPO / LAUNDRY)
    assert laundry.price_entity == "sensor.cave_costs_electricity_price"
