"""The PortaSplit through Home Assistant's real Midea integration (work package 24).

Home Assistant's ``midea`` integration, with its real client ``midea-local``, is set up with its
manual config flow (appliance ID, address, port, token and key) against the simulated PortaSplit
on 127.0.0.1 (``cave_sim.testing``); nothing of the integration or its client is replaced by a
mock. The flow discovers the unit first on UDP port 6445, which the parallel test processes
share by taking turns; the integration's search of the whole network is pointed at 127.0.0.1, so
nothing goes beyond the simulator. Each test is a row of the device matrix
(``tests/devices/capabilities.py``), for the PortaSplit and the PortaSplit Cool alike.

Time is frozen (the ``freezer`` fixture freezes the event loop's clock too) and moves in steps of
one second, after each of which the sockets are served (:meth:`Rig.advance`). ``midea-local``'s
own timers, its heartbeat every 10 s, its query every 30 s and its read timeout of 12 times 10 s,
therefore run as on a real unit, and the times this file records are what a real installation
would see from the same unit behaviour.

The entity IDs asserted in ``test_portasplit_entities`` are the ones the cooling work packages
(WP25 ``cave_cooling``, WP29 its costs) rely on; they follow the config entry's title, which the
manual flow sets to "Air Conditioner" whatever the unit is called.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any
from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er

from cave_sim.home import HomeSpec, PortaSplitSpec, RoomSpec
from cave_sim.midea.unit import PortaSplit, settings_from_dict
from cave_sim.testing import SimulatedHomeHandle, async_advance
from tests.devices.capabilities import PORTASPLIT_COOL, devices
from tests.devices.test_garage_door import wait_for

CLIMATE = "climate.air_conditioner"
OUT_SILENT = "switch.air_conditioner_outdoor_silent_mode"
INDOOR = "sensor.air_conditioner_indoor_temperature"
POWER = "sensor.air_conditioner_real_time_power"
# Every entity the integration creates for the unit, disabled ones included.
ENTITIES = [
    "binary_sensor.air_conditioner_full_dust",
    "binary_sensor.air_conditioner_water_pump_running",
    "button.air_conditioner_reset_filter_counters",
    CLIMATE,
    "sensor.air_conditioner_compressor_current",
    "sensor.air_conditioner_compressor_frequency",
    "sensor.air_conditioner_compressor_power",
    "sensor.air_conditioner_compressor_voltage",
    "sensor.air_conditioner_current_energy_consumption",
    "sensor.air_conditioner_discharge_pipe_temperature",
    "sensor.air_conditioner_indoor_coil_temperature",
    "sensor.air_conditioner_indoor_fan_speed",
    INDOOR,
    "sensor.air_conditioner_outdoor_temperature",
    "sensor.air_conditioner_outdoor_temperature_2",
    "sensor.air_conditioner_predicted_mean_vote",
    POWER,
    "sensor.air_conditioner_target_compressor_frequency",
    "sensor.air_conditioner_target_indoor_fan_speed",
    "sensor.air_conditioner_total_energy_consumption",
    "switch.air_conditioner_auxiliary_heating",
    OUT_SILENT,
    "switch.air_conditioner_prompt_tone",
    "switch.air_conditioner_screen_display",
    "switch.air_conditioner_self_clean",
    "switch.air_conditioner_smart_eye",
]


def portasplit_home(device: str, settings: dict[str, Any] | None = None, **unit: Any) -> HomeSpec:
    """A warm bedroom with the unit in it, on a hot day."""
    variant = "portasplit_cool" if device == PORTASPLIT_COOL else "portasplit"
    return HomeSpec(
        rooms=(RoomSpec("bedroom", "Schlafzimmer", temperature=27.0),),
        outdoor_temperature=30.0,
        portasplit=PortaSplitSpec(
            room="bedroom",
            settings=settings_from_dict({"variant": variant, **(settings or {})}),
            **unit,
        ),
    )


class Rig:
    """The simulated unit with Home Assistant's Midea integration set up against it."""

    def __init__(self, hass: HomeAssistant, freezer: Any, simulated_home: Any) -> None:
        self.hass = hass
        self.freezer = freezer
        self._simulated_home = simulated_home
        self.sim: SimulatedHomeHandle

    async def start(self, device: str, settings: dict[str, Any] | None = None, **unit: Any) -> Rig:
        self.sim = await self._simulated_home(
            portasplit_home(device, settings, **unit), setup_midea=True
        )
        entry = self.sim.midea_entry
        assert entry is not None
        assert entry.state is ConfigEntryState.LOADED
        return self

    @property
    def unit(self) -> PortaSplit:
        unit = self.sim.home.portasplit
        assert unit is not None
        return unit

    def state(self, entity_id: str = CLIMATE) -> str | None:
        found = self.hass.states.get(entity_id)
        return None if found is None else found.state

    def attribute(self, name: str, entity_id: str = CLIMATE) -> Any:
        found = self.hass.states.get(entity_id)
        return None if found is None else found.attributes.get(name)

    async def serve(self) -> None:
        """Let the sockets be served: the unit's replies and pushes reach Home Assistant."""
        for _ in range(20):
            await asyncio.sleep(0)
        await self.hass.async_block_till_done()

    async def advance(self, seconds: float) -> None:
        """Move time a second at a time, serving the sockets after each."""
        for _ in range(round(seconds)):
            await async_advance(self.hass, self.freezer, 1, step=1)
            await self.serve()

    async def until(self, condition: Any, what: str, limit: float = 900) -> float:
        """Advance until ``condition`` holds; how many seconds that took."""
        waited = 0.0
        await self.serve()
        while not condition():
            if waited >= limit:
                raise AssertionError(f"{what}: not within {limit} s")
            await self.advance(1)
            waited += 1
        return waited

    async def settle(self, condition: Any, what: str) -> None:
        """Wait for a reply without moving time."""
        await wait_for(self.hass, condition, what)

    async def without_time(self, condition: Any, what: str, rounds: int = 1000) -> None:
        """Serve the sockets until ``condition`` holds, Home Assistant's clock standing still;
        between rounds the operating system gets 2 ms of real time.

        What one end of a connection on 127.0.0.1 does (a refusal, a close, a reply) reaches the
        other end once the kernel has delivered it. Linux delivers on the loopback interface
        before the sender's call returns, so the event loop's next round sees it; macOS queues the
        packet for the loopback interface's own input thread, so it can come after any number of
        rounds that take no real time, and :meth:`until` counts the seconds it moves on meanwhile.
        Here no time passes in ``rounds`` rounds (2 s of real time at least): what needs one of
        midea-local's timeouts never shows.
        """
        for _ in range(rounds):
            await self.serve()
            if condition():
                return
            # Blocks the event loop on purpose: with the clock frozen nothing falls due meanwhile,
            # and an await cannot wait in real time (asyncio.sleep runs on the frozen clock).
            time.sleep(0.002)  # noqa: ASYNC251 - real time for the kernel, see above
        raise AssertionError(f"{what}: not without time passing")

    async def call(self, domain: str, service: str, data: dict[str, Any]) -> None:
        await self.hass.services.async_call(domain, service, data, blocking=True)


@pytest.fixture
def rig(hass: HomeAssistant, freezer: Any, simulated_home: Any) -> Rig:
    return Rig(hass, freezer, simulated_home)


@pytest.mark.parametrize("device", devices("portasplit_entities"))
async def test_portasplit_entities(hass: HomeAssistant, rig: Rig, device: str) -> None:
    await rig.start(device)
    entry = rig.sim.midea_entry
    assert entry is not None
    spec = rig.sim.home.spec.portasplit
    assert spec is not None
    registry = er.async_get(hass)
    midea = {
        found.entity_id: found
        for found in registry.entities.values()
        if found.config_entry_id == entry.entry_id
    }

    assert sorted(midea) == ENTITIES
    assert entry.title == "Air Conditioner"
    assert entry.unique_id == str(spec.appliance_id)
    assert midea[CLIMATE].unique_id == f"{spec.appliance_id}_climate"
    assert midea[OUT_SILENT].unique_id == f"{spec.appliance_id}_out_silent"
    assert midea[POWER].unique_id == f"{spec.appliance_id}_realtime_power"
    # Disabled by default: the comfort index the unit does not report.
    assert midea["sensor.air_conditioner_predicted_mean_vote"].disabled_by is not None
    assert rig.state() == "off"
    assert rig.state(INDOOR) == "27.0"
    assert rig.state("sensor.air_conditioner_outdoor_temperature") == "30.0"


@pytest.mark.parametrize("device", devices("portasplit_climate_modes"))
async def test_portasplit_climate_modes(rig: Rig, device: str) -> None:
    await rig.start(device)

    modes = ["off", "auto", "cool", "dry", "heat", "fan_only"]
    if device == PORTASPLIT_COOL:
        modes.remove("heat")
    assert rig.attribute("hvac_modes") == modes
    assert (rig.attribute("min_temp"), rig.attribute("max_temp")) == (16.0, 30.0)
    assert rig.attribute("target_temp_step") == 0.5
    assert rig.attribute("fan_modes") == ["silent", "low", "medium", "high", "full", "auto"]
    assert rig.attribute("swing_modes") == ["off", "vertical", "horizontal", "both"]
    assert rig.attribute("preset_modes") == ["none", "comfort", "eco", "boost", "sleep", "away"]


@pytest.mark.parametrize("device", devices("portasplit_command_and_report"))
async def test_portasplit_command_and_report(rig: Rig, device: str) -> None:
    await rig.start(device)
    room = rig.sim.home.rooms["bedroom"]

    await rig.call(
        "climate", "set_temperature", {"entity_id": CLIMATE, "temperature": 22, "hvac_mode": "cool"}
    )
    await rig.settle(lambda: rig.state() == "cool", "the reply reached Home Assistant")

    assert rig.unit.state.power
    assert rig.unit.mode_name == "cool"
    assert rig.unit.state.target == 22.0
    assert rig.attribute("temperature") == 22.0
    assert rig.unit.compressor
    assert [command.kind for command in rig.unit.commands] == ["set"]
    # The room follows, and the power query shows the compressor.
    before = room.temperature
    await rig.advance(600)
    assert room.temperature < before - 0.3
    assert float(rig.state(POWER) or 0) == 930.0

    await rig.call("climate", "set_hvac_mode", {"entity_id": CLIMATE, "hvac_mode": "off"})
    await rig.settle(lambda: rig.state() == "off", "off reached Home Assistant")
    assert not rig.unit.state.power
    assert not rig.unit.compressor


@pytest.mark.parametrize("device", devices("portasplit_outdoor_silent_mode"))
async def test_portasplit_outdoor_silent_mode(rig: Rig, device: str) -> None:
    await rig.start(device, power=True)

    await rig.call("switch", "turn_on", {"entity_id": OUT_SILENT})
    await rig.settle(lambda: rig.state(OUT_SILENT) == "on", "the unit's reply")
    assert rig.unit.state.out_silent
    assert rig.unit.commands[-1].kind == "new_protocol_set"

    # The unit's push (A0) does not carry the outdoor silent mode, a new-protocol property: a
    # change at the remote shows at midea-local's next query, within 30 s.
    rig.unit.person(out_silent=False)
    seconds = await rig.until(lambda: rig.state(OUT_SILENT) == "off", "the change", limit=30)
    assert seconds > 0


@pytest.mark.parametrize(("device", "variant"), devices("portasplit_remote_change"))
async def test_portasplit_remote_change(rig: Rig, device: str, variant: str) -> None:
    await rig.start(device, {"pushes": variant == "pushed"}, power=True, target=24.0)
    await rig.advance(5)  # off the query's beat

    rig.unit.person(target=26, mode="dry")
    seconds = await rig.until(
        lambda: rig.attribute("temperature") == 26.0, "the remote's change reached Home Assistant"
    )

    assert rig.state() == "dry"
    assert rig.unit.commands == []
    if variant == "pushed":
        assert seconds == 0
    else:
        # At midea-local's next query: every 30 s.
        assert 0 < seconds <= 30


@pytest.mark.parametrize(("device", "variant"), devices("portasplit_unavailable_and_back"))
async def test_portasplit_unavailable_and_back(rig: Rig, device: str, variant: str) -> None:
    await rig.start(device, {"after_power": "restore"}, power=True, target=22.0)
    await rig.advance(3)

    cut, outage = {
        "wifi-short": ("wifi", 60),
        "wifi-long": ("wifi", 1800),
        "power-long": ("power", 1800),
    }[variant]
    if cut == "wifi":
        rig.unit.set_network("silent")
    else:
        rig.unit.set_powered(False)

    if outage < 120:
        # Shorter than midea-local's read timeout: it never notices.
        await rig.advance(outage)
        assert rig.state() == "cool"
        rig.unit.set_network("online")
        await rig.until(lambda: len(rig.unit.connections) == 1, "connected again")
        assert rig.state() == "cool"
        return

    noticed = await rig.until(lambda: rig.state() == STATE_UNAVAILABLE, "unavailable")
    # Twelve read timeouts of 10 s, then one connection attempt without an answer (10 s).
    assert 120 <= noticed <= 135
    await rig.advance(outage - noticed)
    assert rig.state() == STATE_UNAVAILABLE
    if cut == "wifi":
        rig.unit.set_network("online")
    else:
        rig.unit.set_powered(True)
    back = await rig.until(lambda: rig.state() != STATE_UNAVAILABLE, "back")
    # midea-local retries after 5, 10, 20 ... and at most 600 s.
    assert back <= 610
    assert rig.state() == "cool"
    assert rig.unit.compressor


@pytest.mark.parametrize("device", devices("portasplit_restart_while_cooling"))
async def test_portasplit_restart_while_cooling(hass: HomeAssistant, rig: Rig, device: str) -> None:
    await rig.start(device, power=True, target=22.0)
    assert rig.unit.compressor
    entry = rig.sim.midea_entry
    assert entry is not None

    assert await hass.config_entries.async_reload(entry.entry_id)
    await rig.serve()

    assert entry.state is ConfigEntryState.LOADED
    assert rig.state() == "cool"
    assert rig.attribute("temperature") == 22.0
    assert rig.unit.compressor
    assert rig.unit.commands == []  # a restart sends nothing
    assert len(rig.unit.connections) == 1


@pytest.mark.parametrize(("device", "variant"), devices("portasplit_target_handling"))
async def test_portasplit_target_handling(rig: Rig, device: str, variant: str) -> None:
    handling, sent, kept = {
        "keep": ("keep", 22.5, 22.5),
        "round-up": ("round_up", 22.5, 23.0),
    }[variant]
    await rig.start(device, {"target_handling": handling})

    await rig.call(
        "climate",
        "set_temperature",
        {"entity_id": CLIMATE, "temperature": sent, "hvac_mode": "cool"},
    )
    await rig.settle(lambda: rig.state() == "cool", "the reply")

    assert rig.unit.state.target == kept
    assert rig.attribute("temperature") == kept


@pytest.mark.parametrize("device", devices("portasplit_target_range"))
async def test_portasplit_target_range(rig: Rig, device: str) -> None:
    # The range the capabilities give is the range Home Assistant takes; nothing outside it
    # reaches the unit, so the unit's own clamping never comes into play through it.
    await rig.start(device, {"target_range": [17.0, 30.0], "target_handling": "clamp"})
    assert (rig.attribute("min_temp"), rig.attribute("max_temp")) == (17.0, 30.0)
    with pytest.raises(ServiceValidationError, match=r"17\.0 to 30\.0"):
        await rig.call("climate", "set_temperature", {"entity_id": CLIMATE, "temperature": 16})
    assert rig.unit.commands == []


@pytest.mark.parametrize("device", devices("portasplit_quick_commands"))
async def test_portasplit_quick_commands(rig: Rig, device: str) -> None:
    await rig.start(device, {"lose_quick_commands": True}, power=True, target=24.0)

    await rig.call("climate", "set_temperature", {"entity_id": CLIMATE, "temperature": 22})
    await rig.settle(lambda: len(rig.unit.commands) == 1, "the first command")
    await rig.call("climate", "set_fan_mode", {"entity_id": CLIMATE, "fan_mode": "silent"})
    await rig.settle(lambda: len(rig.unit.commands) == 2, "the second command")

    assert [command.lost for command in rig.unit.commands] == [False, True]
    assert rig.unit.state.target == 22.0
    # No reply, no error: Home Assistant keeps showing what the unit last reported, so the lost
    # command shows only as a change that did not happen.
    await rig.advance(60)
    assert rig.attribute("fan_mode") == "auto"
    assert rig.attribute("temperature") == 22.0


@pytest.mark.parametrize(("device", "variant"), devices("portasplit_tank_full"))
async def test_portasplit_tank_full(rig: Rig, device: str, variant: str) -> None:
    await rig.start(device, {"tank_full_report": variant}, power=True, target=22.0)
    assert rig.unit.compressor

    rig.unit.set_tank_full(True)
    seconds = await rig.until(
        lambda: float(rig.state(POWER) or 0) == 0.0, "the power query shows it stopped", limit=30
    )

    assert not rig.unit.compressor
    assert seconds <= 30
    if variant == "off":
        assert rig.state() == "off"
    else:
        # It reports itself cooling while it does nothing: only the power shows it.
        assert rig.state() == "cool"


@pytest.mark.parametrize("device", devices("portasplit_capabilities_omit_modes"))
async def test_portasplit_capabilities_omit_modes(rig: Rig, device: str) -> None:
    # Midea AC LAN issue 1008: the capabilities leave modes out; Home Assistant offers only the
    # rest, though the unit has them.
    await rig.start(device, {"capability_modes": ["cool"]})

    assert rig.attribute("hvac_modes") == ["off", "cool", "fan_only"]
    rig.unit.person(mode="dry")
    await rig.settle(lambda: rig.unit.mode_name == "dry", "the remote's change")
    await rig.serve()
    # A mode Home Assistant does not offer shows as it is all the same.
    assert rig.state() == "dry"


@pytest.mark.parametrize("device", devices("portasplit_connection_refused"))
async def test_portasplit_connection_refused(rig: Rig, device: str) -> None:
    await rig.start(device, power=True)

    rig.unit.refuse_for(300)
    # The connection closed at once, and a new one was refused: unavailable without a second
    # passing (a unit that only went silent takes midea-local's timeouts, two minutes).
    await rig.without_time(lambda: rig.state() == STATE_UNAVAILABLE, "unavailable")
    back = await rig.until(lambda: rig.state() != STATE_UNAVAILABLE, "back", limit=1200)
    assert 300 <= back <= 610


@pytest.mark.parametrize("device", devices("portasplit_contacts_only_the_unit"))
async def test_portasplit_contacts_only_the_unit(
    hass: HomeAssistant, rig: Rig, device: str
) -> None:
    """Every discovery message ``midea-local`` sends, in the config flow and in a setup with the
    unit unreachable (which searches the whole network for a unit that moved), goes to 127.0.0.1.
    A message to any other address is recorded and not sent."""
    sent: list[tuple[str, int]] = []
    send = hass.loop.sock_sendto

    async def sock_sendto(sock: Any, data: bytes, address: tuple[str, int]) -> int:
        sent.append(address)
        if address[0] != "127.0.0.1":
            return len(data)
        return await send(sock, data, address)

    with patch.object(hass.loop, "sock_sendto", sock_sendto):
        await rig.start(device)
        # The flow discovered the unit on its address.
        assert ("127.0.0.1", 6445) in sent
        flow = len(sent)

        entry = rig.sim.midea_entry
        assert entry is not None
        server = rig.sim.midea_server
        assert server is not None
        rig.unit.set_network("refused")
        await server.async_settle()
        # Not one of Home Assistant's tasks: serving the sockets waits for those, and this one
        # waits for time to pass (midea-local's discovery listens five seconds).
        reload = asyncio.ensure_future(hass.config_entries.async_reload(entry.entry_id))
        await rig.until(reload.done, "the setup to give up", limit=60)
        assert entry.state is ConfigEntryState.SETUP_RETRY
        # The setup searched the network for the unit: only 127.0.0.1.
        assert len(sent) > flow

    assert {host for host, _ in sent} == {"127.0.0.1"}
    assert {port for _, port in sent} == {6445, 20086}
