"""The demo home's PortaSplit: the unit ``cave demo`` sets up through the Midea integration.

The identity ``cave demo`` types into the integration's manual step (``MIDEA``) is the unit's in
``sim/demo/home.yaml``; the ports are the ones ``compose.sim.yaml`` publishes; the entity IDs are
the ones ``sim/README.md`` lists and the end-to-end scenario uses.
"""

from pathlib import Path
from typing import Any

import yaml
from homeassistant.core import HomeAssistant

from cave_ops.commands.demo import MIDEA
from cave_sim.__main__ import Config
from cave_sim.home import load_home
from cave_sim.midea.protocol import DISCOVERY_PORT
from cave_sim.testing import DEMO_HOME

REPO = Path(__file__).resolve().parents[2]


def test_cave_demo_types_in_the_demo_units_identity() -> None:
    unit = load_home(DEMO_HOME).portasplit
    assert unit is not None
    assert MIDEA["device_id"] == unit.appliance_id
    assert MIDEA["token"] == unit.token_hex
    assert MIDEA["key"] == unit.key_hex
    assert (MIDEA["model"], MIDEA["subtype"]) == (unit.model, unit.subtype)
    assert unit.mac_address.startswith("02")  # locally administered: no real device's address
    assert unit.room == "bedroom"


def test_the_ports_agree_between_compose_the_simulator_and_cave_demo() -> None:
    compose = yaml.safe_load((REPO / "compose.sim.yaml").read_text(encoding="utf-8"))
    published = compose["services"]["sim"]["ports"]
    assert f"127.0.0.1:{MIDEA['port']}:{MIDEA['port']}" in published
    assert f"127.0.0.1:{DISCOVERY_PORT}:{DISCOVERY_PORT}/udp" in published
    assert Config.from_env({"CAVE_FRITZ_PASSWORD": "x"}).midea_port == MIDEA["port"]
    assert MIDEA["host"] == "127.0.0.1"


async def test_the_demo_homes_portasplit_in_home_assistant(
    hass: HomeAssistant, simulated_home: Any
) -> None:
    sim = await simulated_home(DEMO_HOME, setup_midea=True)
    assert sim.midea_entry is not None
    assert sim.midea_entry.title == "Air Conditioner"
    climate = hass.states.get("climate.air_conditioner")
    assert climate is not None
    assert climate.state == "off"  # the unit starts off
    assert climate.attributes["current_temperature"] == 18.0  # the bedroom's
    assert "heat" in climate.attributes["hvac_modes"]
