"""The demo home's laundry (``sim/demo/laundry.yaml``), and cave_laundry with it on the demo home
in Home Assistant: both machines' demo cycles run to their notification, whose button empties
them; nothing switches a plug."""

from pathlib import Path
from typing import Any

import pytest
from homeassistant.components import persistent_notification as pn
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component

import custom_components.cave_laundry  # noqa: F401  (import-time side effect, see conftest)
from cave_ops.commands.demo import LAUNDRY
from cave_sim.home import load_home
from cave_sim.testing import DEMO_HOME, async_advance
from custom_components.cave_laundry.schema import load_file

REPO = Path(__file__).resolve().parents[2]
DEMO_LAUNDRY = REPO / LAUNDRY


def test_the_demo_laundry_is_valid_and_names_the_demo_homes_plugs() -> None:
    config = load_file(DEMO_LAUNDRY)
    home = load_home(DEMO_HOME)
    plugs = {plug.device_id for plug in home.fritz_plugs}
    assert plugs == {"waschmaschine", "trockner"}
    for machine, plug in zip(config.machines, ("waschmaschine", "trockner"), strict=True):
        assert machine.power == f"sensor.{plug}_power"
        assert machine.energy == f"sensor.{plug}_energy"
        assert machine.switch == f"switch.{plug}"
    # The demo's refresh is the simulated box's.
    assert config.refresh.total_seconds() == home.fritzbox.power_refresh
    assert "NOT AN EXAMPLE FOR A REAL HOME" in DEMO_LAUNDRY.read_text(encoding="utf-8")


@pytest.fixture
def hass_config_dir(tmp_path: Path) -> str:
    return str(tmp_path)


async def test_both_demo_cycles_are_told_and_emptied(
    hass: HomeAssistant, simulated_home: Any, freezer: Any, hass_config_dir: str
) -> None:
    assert await async_setup_component(hass, "persistent_notification", {})
    sim = await simulated_home(DEMO_HOME)
    applied = Path(hass_config_dir) / "cave" / ".applied" / "laundry.yaml"
    applied.parent.mkdir(parents=True)
    applied.write_bytes(DEMO_LAUNDRY.read_bytes())
    assert await async_setup_component(hass, "cave_laundry", {"cave_laundry": {}})
    await hass.async_block_till_done()
    assert hass.states.get("sensor.cave_laundry_washing_machine").state == "idle"

    sim.home.start_cycle("waschmaschine", "washing_machine_demo")
    sim.home.start_cycle("trockner", "dryer_demo")
    await async_advance(hass, freezer, 120, step=10)
    assert hass.states.get("sensor.cave_laundry_washing_machine").state == "running"
    assert hass.states.get("sensor.cave_laundry_dryer").state == "running"
    await async_advance(hass, freezer, 600, step=10)

    notes = pn._async_get_or_create_notifications(hass)  # noqa: SLF001
    assert notes["cave_laundry_washing_machine"]["message"].startswith("Waschmaschine is done: ")
    assert notes["cave_laundry_dryer"]["message"].startswith("Trockner is done: ")
    assert hass.states.get("sensor.cave_laundry_dryer").state == "done"
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.cave_laundry_dryer_emptied"}, blocking=True
    )
    await hass.async_block_till_done()
    assert hass.states.get("sensor.cave_laundry_dryer").state == "idle"
    assert "cave_laundry_dryer" not in pn._async_get_or_create_notifications(hass)  # noqa: SLF001
    plugs = sim.home.fritz_plugs_state()
    assert plugs["waschmaschine"]["switch_commands"] == plugs["trockner"]["switch_commands"] == 0
