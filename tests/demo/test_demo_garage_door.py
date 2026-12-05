"""The demo home's garage door: the Shelly that ``cave demo`` sets up, with rule G7's settings.

The entity IDs are the ones ``sim/README.md`` lists for the demo home and the end-to-end scenario
uses; the port is the one ``compose.sim.yaml`` publishes and ``cave demo`` passes to the first-run
tool.
"""

from pathlib import Path
from typing import Any

import yaml
from homeassistant.core import HomeAssistant

from cave_ops.commands.demo import SHELLY
from cave_sim.__main__ import Config
from cave_sim.home import load_home
from cave_sim.shelly.device import ShellySettings
from cave_sim.testing import DEMO_HOME

REPO = Path(__file__).resolve().parents[2]

# Concept section 13.3, rule G7: a switch input, not inverted, detached from the relay; the relay
# off when power returns and off by itself after one second.
G7 = ShellySettings(
    input_type="switch",
    input_invert=False,
    in_mode="detached",
    initial_state="off",
    auto_off=True,
    auto_off_delay=1.0,
)


def test_the_demo_homes_shelly_has_every_setting_of_rule_g7() -> None:
    garage = load_home(DEMO_HOME).garage_door
    assert garage is not None
    assert garage.shelly == G7
    assert garage.password is None  # cave demo passes none (SHELLY)
    assert garage.mac_address.startswith("02")  # locally administered: no real device's address


class ComposeLoader(yaml.SafeLoader):
    """SafeLoader that reads Compose's merge tags ``!reset`` and ``!override`` as plain values
    (compose.sim.yaml uses ``!reset`` since work package 30)."""


def _untagged(loader: yaml.SafeLoader, node: yaml.Node) -> Any:
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node)
    if isinstance(node, yaml.MappingNode):
        return loader.construct_mapping(node)
    return loader.construct_scalar(node)  # type: ignore[arg-type]


for _tag in ("!reset", "!override"):
    ComposeLoader.add_constructor(_tag, _untagged)


def test_the_port_agrees_between_compose_the_simulator_and_cave_demo() -> None:
    text = (REPO / "compose.sim.yaml").read_text(encoding="utf-8")
    compose = yaml.load(text, Loader=ComposeLoader)  # noqa: S506 - a SafeLoader with two tags
    published = compose["services"]["sim"]["ports"]
    assert f"127.0.0.1:{SHELLY['port']}:{SHELLY['port']}" in published
    assert Config.from_env({"CAVE_FRITZ_PASSWORD": "x"}).shelly_port == SHELLY["port"]
    assert SHELLY["host"] == "127.0.0.1"


async def test_the_demo_homes_garage_door_in_home_assistant(
    hass: HomeAssistant, simulated_home: Any
) -> None:
    sim = await simulated_home(DEMO_HOME)
    assert sim.shelly_entry is not None
    assert sim.shelly_entry.title == "Garage"
    relay = hass.states.get("switch.garage")
    contact = hass.states.get("binary_sensor.garage_input_0")
    assert relay is not None
    assert relay.state == "off"
    assert contact is not None
    assert contact.state == "on"  # the door starts closed
