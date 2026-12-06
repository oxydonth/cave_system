"""The simulated PortaSplit, driven by the real ``midea-local`` client (15.2.1, as Home Assistant).

As ``tests/sim/test_shelly.py`` drives the simulated Shelly with ``aioshelly``: the unit serves
its TCP port and, where a test discovers it, UDP port 6445 on 127.0.0.1, and ``midea-local``'s
``discover`` and its device class for air conditioners talk to it as Home Assistant's Midea
integration does. Nothing of the client is replaced. The unit runs on a manual clock, so its own
timers (compressor protection, refusal) move only when a test says so; the client's timeouts
are its own, in real time, and none of these tests waits for one. ``discover`` opens a plain
UDP socket, which the test library allows only with its ``socket_enabled`` fixture.
"""

import asyncio
import hashlib
from collections.abc import AsyncGenerator, Callable
from typing import Any

import pytest
from midealocal.const import ProtocolVersion
from midealocal.device import MideaDevice
from midealocal.devices import device_selector
from midealocal.devices.ac import DeviceHVACMode
from midealocal.discover import discover

from cave_sim.clock import ManualClock
from cave_sim.midea.probe import ProbeError, accept_reply, probe
from cave_sim.midea.server import Identity, MideaServer
from cave_sim.midea.unit import PortaSplit, UnitSettings, UnitState, settings_from_dict
from cave_sim.room import Room
from cave_sim.testing import midea_discovery

DEVICE_ID = 151_000_000_000_024  # invented
MAC = "02ca0e000024"  # invented, locally administered
MODEL = "00000Q16"
SUBTYPE = 44204
TOKEN = hashlib.sha512(b"wp24 test token").digest()  # an obviously fake token and key
KEY = hashlib.sha256(b"wp24 test key").digest()
IDENTITY = Identity(
    device_id=DEVICE_ID,
    serial_number=f"0000AC000{MODEL}{MAC.upper()}000",
    ssid="net_ac_0024",
    subtype=SUBTYPE,
    mac=bytes.fromhex(MAC),
    token=TOKEN,
    key=KEY,
)
COOL_ONLY = settings_from_dict({"variant": "portasplit_cool"})


async def until(condition: Callable[[], bool], what: str) -> None:
    """Wait, up to about three seconds of real time, for a message to have been handled."""
    for _ in range(600):
        if condition():
            return
        await asyncio.sleep(0.005)
    raise AssertionError(f"{what}: not within three seconds")


class Rig:
    """A simulated PortaSplit in a warm room, its server on 127.0.0.1, and clients for it."""

    def __init__(self) -> None:
        self.clock = ManualClock()
        self.room = Room("bedroom", "Schlafzimmer", 27.0, 50.0)
        self.outdoor = 30.0
        self.unit: PortaSplit
        self.server: MideaServer
        self.clients: list[MideaDevice] = []
        self.updates: list[dict[str, Any]] = []

    async def start(
        self, settings: UnitSettings | None = None, state: UnitState | None = None
    ) -> None:
        self.unit = PortaSplit(
            self.clock,
            self.room,
            outdoor_temperature=lambda: self.outdoor,
            settings=settings,
            state=state,
        )
        self.server = MideaServer(self.unit, IDENTITY)
        await self.server.start()

    def client(self, *, token: bytes = TOKEN, key: bytes = KEY, model: str = MODEL) -> MideaDevice:
        device = device_selector(
            "PortaSplit",
            DEVICE_ID,
            0xAC,
            "127.0.0.1",
            self.server.port,
            token.hex(),
            key.hex(),
            ProtocolVersion.V3,
            model,
            SUBTYPE,
            MAC,
        )
        assert device is not None
        device.register_update(self.updates.append)
        self.clients.append(device)
        return device

    async def connected(self, **kwargs: Any) -> MideaDevice:
        """A client that has connected, read the unit's capabilities and state, and listens."""
        device = self.client(**kwargs)
        assert await device.connect(check_protocol=True)
        await device.open()
        return device

    async def stop(self) -> None:
        for device in self.clients:
            await device.close()
        await self.server.stop()
        self.unit.stop()


@pytest.fixture
async def rig(socket_enabled: None) -> AsyncGenerator[Rig]:
    """The rig; sockets enabled, still only to 127.0.0.1, for ``discover``'s UDP socket."""
    rig = Rig()
    yield rig
    await rig.stop()


async def test_discovery_finds_the_unit_with_what_the_config_flow_needs(rig: Rig) -> None:
    await rig.start()
    async with midea_discovery(rig.server):
        found = await discover([0xAC], ip_address="127.0.0.1")

    assert found == {
        DEVICE_ID: {
            "device_id": DEVICE_ID,
            "type": 0xAC,
            "ip_address": "127.0.0.1",
            "port": rig.server.port,
            "model": MODEL,
            "subtype": SUBTYPE,
            "sn": IDENTITY.serial_number,
            "protocol": 3,
            "mac": MAC,
            "manufacturer_code": "0000",
        }
    }


async def test_an_unreachable_unit_does_not_answer_discovery(rig: Rig) -> None:
    await rig.start()
    rig.unit.set_network("silent")
    async with midea_discovery(rig.server):
        found = await discover([0xAC], ip_address="127.0.0.1")
    assert found == {}


async def test_connect_reads_capabilities_and_state(rig: Rig) -> None:
    await rig.start(state=UnitState(power=True, mode=2, target=23.5))
    device = await rig.connected()

    assert device.available
    assert device.hvac_modes == {
        DeviceHVACMode.OFF,
        DeviceHVACMode.AUTO,
        DeviceHVACMode.COOL,
        DeviceHVACMode.DRY,
        DeviceHVACMode.HEAT,
        DeviceHVACMode.FAN_ONLY,
    }
    assert (device.min_temperature(), device.max_temperature()) == (16.0, 30.0)
    assert device.temperature_step == 0.5
    attributes = device.attributes
    assert attributes["power"] is True
    assert attributes["mode"] == DeviceHVACMode.COOL
    assert attributes["target_temperature"] == 23.5
    # Its own reading, near the floor: a degree below the room's while it cools.
    assert rig.unit.compressor
    assert attributes["indoor_temperature"] == 26.0
    assert attributes["outdoor_temperature"] == 30.0
    assert attributes["out_silent"] is False
    assert len(rig.unit.connections) == 1


async def test_the_cool_variant_offers_no_heat(rig: Rig) -> None:
    await rig.start(COOL_ONLY)
    device = await rig.connected()
    assert DeviceHVACMode.HEAT not in device.hvac_modes
    assert DeviceHVACMode.COOL in device.hvac_modes


async def test_capabilities_that_omit_a_mode_hide_it_though_the_unit_has_it(rig: Rig) -> None:
    # Midea AC LAN issue 1008: the reply leaves out modes; the client offers only the rest.
    await rig.start(settings_from_dict({"capability_modes": ["cool", "dry", "auto"]}))
    device = await rig.connected()
    assert DeviceHVACMode.HEAT not in device.hvac_modes
    rig.unit.person(mode="heat")
    assert rig.unit.mode_name == "heat"


async def test_whole_degrees_when_the_capabilities_say_so(rig: Rig) -> None:
    await rig.start(settings_from_dict({"half_degree": False}))
    device = await rig.connected()
    assert device.temperature_step == 1.0


@pytest.mark.parametrize(
    ("token", "key"), [(b"\x00" * 64, KEY), (TOKEN, b"\x00" * 32)], ids=["token", "key"]
)
async def test_a_wrong_token_or_key_does_not_connect(rig: Rig, token: bytes, key: bytes) -> None:
    # A wrong token: the unit refuses the handshake. A wrong key: the client cannot read the
    # unit's handshake reply and gives up.
    await rig.start()
    device = rig.client(token=token, key=key)
    assert not await device.connect(check_protocol=True)
    assert not device.available
    await until(lambda: rig.unit.connections == [], "no connection left")
    assert rig.unit.commands == []
    assert rig.server.handshakes_refused == (1 if token != TOKEN else 0)


async def test_a_command_sets_the_unit_and_its_reply_reports_it(rig: Rig) -> None:
    await rig.start()
    device = await rig.connected()

    device.set_target_temperature(21.5, DeviceHVACMode.COOL)
    await until(lambda: rig.unit.state.power, "the unit switched on")

    assert rig.unit.mode_name == "cool"
    assert rig.unit.state.target == 21.5
    assert rig.unit.compressor  # 27 °C in the room: it cools at once
    assert rig.room.extra_inputs[0]() < 0
    await until(lambda: device.attributes["power"] is True, "the reply reached the client")
    assert device.attributes["target_temperature"] == 21.5
    assert [command.kind for command in rig.unit.commands] == ["set"]


async def test_outdoor_silent_mode_through_the_new_protocol(rig: Rig) -> None:
    await rig.start(state=UnitState(power=True))
    device = await rig.connected()

    device.set_attribute("out_silent", True)
    await until(lambda: rig.unit.state.out_silent, "the unit took the outdoor silent mode")
    assert rig.unit.commands[-1].kind == "new_protocol_set"
    device.set_attribute("out_silent", False)
    await until(lambda: not rig.unit.state.out_silent, "the unit left the outdoor silent mode")


async def test_a_change_at_the_remote_is_pushed_to_the_client(rig: Rig) -> None:
    await rig.start(state=UnitState(power=True, target=24.0))
    device = await rig.connected()
    rig.updates.clear()

    rig.unit.person(target=26, fan="silent")

    await until(
        lambda: device.attributes["target_temperature"] == 26.0, "the pushed report arrived"
    )
    assert device.attributes["fan_speed"] == 20
    assert rig.unit.commands == []  # nothing came from the client


async def test_without_pushes_a_remote_change_waits_for_the_next_query(rig: Rig) -> None:
    await rig.start(settings_from_dict({"pushes": False}), UnitState(power=True, target=24.0))
    device = await rig.connected()

    rig.unit.person(target=26)
    for _ in range(40):
        await asyncio.sleep(0.005)
    assert device.attributes["target_temperature"] == 24.0
    await device.refresh_status()
    await until(lambda: device.attributes["target_temperature"] == 26.0, "the query's reply")


@pytest.mark.parametrize("cut", ["power", "wifi"])
async def test_the_client_reconnects_after_the_unit_dropped_it(rig: Rig, cut: str) -> None:
    await rig.start(settings_from_dict({"after_power": "restore"}), UnitState(power=True))
    device = await rig.connected()
    first = rig.unit.connections[0]

    if cut == "power":
        rig.unit.set_powered(False)
        rig.unit.set_powered(True)
    else:
        rig.unit.set_network("silent")
        rig.unit.set_network("online")

    await until(
        lambda: len(rig.unit.connections) == 1 and rig.unit.connections[0] is not first,
        "the client connected again",
    )
    await until(lambda: device.available, "the client is available again")
    rig.unit.person(target=25)
    await until(lambda: device.attributes["target_temperature"] == 25.0, "a push on the new one")


async def test_a_refusing_unit_closes_the_connection_and_takes_none(rig: Rig) -> None:
    await rig.start()
    await rig.connected()

    rig.unit.refuse_for(600)
    await until(lambda: rig.unit.connections == [], "the connection was closed")
    assert not await rig.client().connect(check_protocol=True)

    rig.clock.advance(600)
    await rig.server.async_settle()
    assert rig.unit.network == "online"
    assert await rig.client().connect(check_protocol=True)


async def test_refused_online_and_refused_again_at_once_leaves_the_port_closed(rig: Rig) -> None:
    # Back online, the unit opens its port again a moment later; refused once more before that
    # moment, it must not open it: a client is refused, not left waiting on a silent unit.
    await rig.start()
    rig.unit.set_network("refused")
    rig.unit.set_network("online")
    rig.unit.set_network("refused")
    await rig.server.async_settle()
    await asyncio.sleep(0.05)
    with pytest.raises(ConnectionRefusedError):
        await asyncio.open_connection("127.0.0.1", rig.server.port)

    rig.unit.set_network("online")
    await rig.server.async_settle()
    assert await rig.client().connect(check_protocol=True)


async def test_the_target_is_rounded_up_when_set_so(rig: Rig) -> None:
    # Core issue 194444: a half degree sent is taken as the whole degree above.
    await rig.start(settings_from_dict({"target_handling": "round_up"}))
    device = await rig.connected()

    device.set_target_temperature(22.5, DeviceHVACMode.COOL)
    await until(lambda: rig.unit.state.power, "the command arrived")
    assert rig.unit.state.target == 23.0
    await until(lambda: device.attributes["target_temperature"] == 23.0, "the reply")


async def test_a_quick_second_command_is_lost_when_set_so(rig: Rig) -> None:
    # Core issue 195799: commands in quick succession, only the first is carried out.
    await rig.start(settings_from_dict({"lose_quick_commands": True}))
    device = await rig.connected()

    device.set_target_temperature(22.0, DeviceHVACMode.COOL)
    await until(lambda: len(rig.unit.commands) == 1, "the first command")
    device.set_target_temperature(20.0, DeviceHVACMode.COOL)
    await until(lambda: len(rig.unit.commands) == 2, "the second command")

    assert [command.lost for command in rig.unit.commands] == [False, True]
    assert rig.unit.state.target == 22.0
    rig.clock.advance(rig.unit.settings.quick_window)
    device.set_target_temperature(20.0, DeviceHVACMode.COOL)
    await until(lambda: rig.unit.state.target == 20.0, "a command after the window")


@pytest.mark.parametrize(("report", "power"), [("off", False), ("unchanged", True)])
async def test_a_full_tank_stops_the_unit_and_is_reported_as_set(
    rig: Rig, report: str, power: bool
) -> None:
    await rig.start(settings_from_dict({"tank_full_report": report}), UnitState(power=True))
    device = await rig.connected()
    assert rig.unit.compressor

    rig.unit.set_tank_full(True)
    await device.refresh_status()

    assert not rig.unit.compressor
    assert rig.unit.power_draw() == 0
    await until(lambda: device.attributes["power"] is power, "the report")


# What midea-local 15.2.1 decodes from 12.34 kWh and 930 W, for each format the unit encodes in
# and each format the client reads in: format 12 (binary) for the model 00000Q16, format 1 (BCD)
# for any other (``Unknown``). A format the client does not read the reply in gives wrong values:
# 0x1234 read as binary is 46.60 kWh; 1234 = 0x04D2 read as BCD is 5.32 kWh.
@pytest.mark.parametrize(
    ("power_format", "model", "energy", "power"),
    [
        ("binary", MODEL, 12.34, 930.0),
        ("binary", "Unknown", 5.32, 245.4),
        ("bcd", MODEL, 46.60, 3763.2),
        ("bcd", "Unknown", 12.34, 930.0),
        ("bcd_energy_binary_power", MODEL, 46.60, 930.0),
        ("bcd_energy_binary_power", "Unknown", 12.34, 245.4),
    ],
)
async def test_the_power_query_carries_energy_and_power_in_each_format(
    rig: Rig, power_format: str, model: str, energy: float, power: float
) -> None:
    await rig.start(settings_from_dict({"power_format": power_format}), UnitState(power=True))
    rig.unit.energy_kwh = 12.34
    device = await rig.connected(model=model)

    assert device.attributes["total_energy_consumption"] == pytest.approx(energy)
    assert device.attributes["realtime_power"] == pytest.approx(power)


@pytest.mark.parametrize(
    ("capability", "model", "energy"),
    [
        # Energy statistics in BCD win over the model 00000Q16's binary format ...
        (2, MODEL, 12.34),
        # ... and in binary over the BCD of any other model.
        (4, "Unknown", 46.60),
        # Without energy statistics the model decides, as without the capability.
        (0, MODEL, 46.60),
    ],
)
async def test_the_electricity_capability_picks_the_clients_format(
    rig: Rig, capability: int, model: str, energy: float
) -> None:
    settings = settings_from_dict({"power_format": "bcd", "electricity_capability": capability})
    await rig.start(settings, UnitState(power=True))
    rig.unit.energy_kwh = 12.34
    device = await rig.connected(model=model)

    assert device.attributes["total_energy_consumption"] == pytest.approx(energy)


async def test_a_silent_counter_keeps_the_clients_last_value_until_it_answers(rig: Rig) -> None:
    await rig.start(settings_from_dict({"power_format": "binary"}), UnitState(power=True))
    rig.unit.energy_kwh = 3.0
    device = await rig.connected()
    assert device.attributes["total_energy_consumption"] == pytest.approx(3.0)

    rig.unit.silence_counter(600)
    rig.unit.energy_kwh = 4.0
    await device.refresh_status()
    assert device.attributes["total_energy_consumption"] == pytest.approx(3.0)

    rig.clock.advance(600)  # ten minutes at 930 W: 0.155 kWh more
    await device.refresh_status()
    await until(
        lambda: device.attributes["total_energy_consumption"] == pytest.approx(4.16),
        "the counter's next answer",
    )


async def test_the_probe_finds_the_unit_as_the_client_does(rig: Rig) -> None:
    # cave_sim.midea.probe, which the pipeline runs against the container's published port.
    await rig.start()
    async with midea_discovery(rig.server):
        found = await asyncio.to_thread(probe, "127.0.0.1")
    assert found == {"device_id": DEVICE_ID, "port": rig.server.port}

    rig.unit.set_network("silent")
    async with midea_discovery(rig.server):
        with pytest.raises(ProbeError, match="no discovery reply"):
            await asyncio.to_thread(probe, "127.0.0.1", 0.5)


def test_the_probe_refuses_a_reply_from_another_address() -> None:
    # The integration looks for the unit at the reply's sender: a reply that Docker forwards from
    # another address (the container's, say) finds no unit at 127.0.0.1.
    room = Room("bedroom", "Schlafzimmer", 27.0, 50.0)
    unit = PortaSplit(ManualClock(), room, outdoor_temperature=lambda: 30.0)
    reply = MideaServer(unit, IDENTITY, port=6444).discovery_reply()
    assert accept_reply(reply, "127.0.0.1", "127.0.0.1") == {"device_id": DEVICE_ID, "port": 6444}
    with pytest.raises(ProbeError, match=r"came from 172\.17\.0\.2, not from 127\.0\.0\.1"):
        accept_reply(reply, "172.17.0.2", "127.0.0.1")
