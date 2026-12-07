"""The demo home's garage door configuration (``sim/demo/garage.yaml``), and cave_garage with it
on the demo home in Home Assistant: a command through Home Assistant moves the simulated door."""

from pathlib import Path
from typing import Any

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component

import custom_components.cave_garage  # noqa: F401  (import-time side effect, see conftest)
from cave_ops.commands.demo import ARRIVAL_SWITCHES, GARAGE
from cave_sim.testing import DEMO_HOME, async_advance
from custom_components.cave_garage.schema import load_file

REPO = Path(__file__).resolve().parents[2]
DEMO_GARAGE = REPO / GARAGE


def test_the_demo_garage_door_is_valid_and_names_the_demo_homes_entities() -> None:
    config = load_file(DEMO_GARAGE)
    # The entity IDs of the simulated Shelly "Garage" (sim/README.md, tests/devices).
    assert config.relay == "switch.garage"
    assert config.contact == "binary_sensor.garage_input_0"
    assert config.arrival is not None
    created = {entity for entity, _name in ARRIVAL_SWITCHES}
    assert {config.arrival.entity, *config.arrival.conditions} == created
    # Longer than the simulated door's travel (sim/demo/home.yaml: 10 s).
    assert config.travel_time.total_seconds() > 10


def test_the_light_barrier_is_marked_as_the_simulated_doors_and_no_example() -> None:
    text = DEMO_GARAGE.read_text(encoding="utf-8")
    assert load_file(DEMO_GARAGE).light_barrier is True
    assert "NOT AN EXAMPLE FOR A REAL HOME" in text
    assert "belongs to the simulated door" in text


@pytest.fixture
def hass_config_dir(tmp_path: Path) -> str:
    return str(tmp_path)


async def test_cave_garage_on_the_demo_home(
    hass: HomeAssistant, simulated_home: Any, freezer: Any, hass_config_dir: str
) -> None:
    """The persistent notifications are set up as Home Assistant always has them (a core
    integration): on a loaded machine the simulated Shelly's report of its own off can reach Home
    Assistant only after the fake time has passed the garage's grace for it. The garage then
    notifies a problem, as it would for a real Shelly that reported its off that late; without
    the persistent notifications that failed the test with ``ServiceNotFound``."""
    assert await async_setup_component(hass, "persistent_notification", {})
    sim = await simulated_home(DEMO_HOME)
    door = sim.home.garage_door
    assert door is not None
    for entity, _name in ARRIVAL_SWITCHES:
        hass.states.async_set(entity, "on")
    applied = Path(hass_config_dir) / "cave" / ".applied" / "garage.yaml"
    applied.parent.mkdir(parents=True)
    applied.write_bytes(DEMO_GARAGE.read_bytes())
    assert await async_setup_component(hass, "cave_garage", {"cave_garage": {}})
    await hass.async_block_till_done()
    await async_advance(hass, freezer, 13, step=1)
    assert hass.states.get("cover.cave_garage_door").state == "closed"  # type: ignore[union-attr]

    await hass.services.async_call(
        "cover", "open_cover", {"entity_id": "cover.cave_garage_door"}, blocking=True
    )
    await async_advance(hass, freezer, 12, step=1)
    assert door.impulses == {"relay": 1, "remote": 0}
    assert door.state == "open"
    assert hass.states.get("cover.cave_garage_door").state == "open"  # type: ignore[union-attr]
