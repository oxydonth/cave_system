"""The simulated Shelly 1 Gen4, driven by the real ``aioshelly`` client (14.0.1, as Home Assistant).

As ``tests/sim/test_fritzbox.py`` drives the fake FRITZ!Box with the real ``pyfritzhome``: the
device serves HTTP and its RPC WebSocket on 127.0.0.1, and ``aioshelly``'s ``get_info`` and
``RpcDevice`` talk to it as Home Assistant's Shelly integration does. The device and the door run
on a manual clock, so their timers move only when a test says so.
"""

import asyncio
import hashlib
from collections.abc import AsyncGenerator, Callable
from typing import Any

import aiohttp
import pytest
from aiohttp import web
from aioshelly.common import ConnectionOptions, get_info
from aioshelly.exceptions import DeviceConnectionError, InvalidAuthError, RpcCallError
from aioshelly.rpc_device import RpcDevice, RpcUpdateType

from cave_sim.clock import ManualClock
from cave_sim.shelly import server
from cave_sim.shelly.device import ShellyOne, ShellySettings, digest_response, ha1
from cave_sim.shelly.door import GarageDoor

MAC = "A0B1C2D3E4F5"  # invented
PASSWORD = "not-a-real-password"  # an obviously fake device password
TRAVEL = 12.0
SAFE = ShellySettings(
    input_type="switch",
    input_invert=False,
    in_mode="detached",
    initial_state="off",
    auto_off=True,
    auto_off_delay=1.0,
)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


async def until(condition: Callable[[], bool], what: str) -> None:
    """Wait, up to about three seconds of real time, for a notification to have been handled."""
    for _ in range(600):
        if condition():
            return
        await asyncio.sleep(0.005)
    raise AssertionError(f"{what}: not within three seconds")


class Rig:
    """A simulated Shelly with its door on 127.0.0.1, and clients for it."""

    def __init__(self, session: aiohttp.ClientSession) -> None:
        self.session = session
        self.clock = ManualClock()
        self.port = 0
        self.door = GarageDoor(self.clock, travel_time=TRAVEL)
        self.device: ShellyOne
        self.clients: list[RpcDevice] = []
        self.updates: list[RpcUpdateType] = []
        self._runner: web.AppRunner | None = None

    async def start(self, settings: ShellySettings = SAFE, password: str | None = None) -> None:
        self.device = ShellyOne(
            self.clock, self.door, mac=MAC, name="Garage", password=password, settings=settings
        )
        self._runner = web.AppRunner(server.create_app(self.device))
        await self._runner.setup()
        await web.TCPSite(self._runner, "127.0.0.1", 0).start()
        self.port = self._runner.addresses[0][1]

    async def client(self, password: str | None = None) -> RpcDevice:
        options = ConnectionOptions(
            "127.0.0.1", "admin" if password is not None else None, password, port=self.port
        )
        client = await RpcDevice.create(self.session, None, options)
        client.subscribe_updates(lambda _device, kind: self.updates.append(kind))
        self.clients.append(client)
        await client.initialize()
        return client

    async def stop(self) -> None:
        for client in self.clients:
            await client.shutdown()
        if self._runner is not None:
            await self._runner.cleanup()


@pytest.fixture
async def rig(socket_enabled: None) -> AsyncGenerator[Rig]:
    async with aiohttp.ClientSession() as session:
        rig = Rig(session)
        yield rig
        await rig.stop()


# --- what the device answers -------------------------------------------------------------------


async def test_get_info_identifies_a_shelly_1_gen4_without_authentication(rig: Rig) -> None:
    await rig.start(password=PASSWORD)
    info = await get_info(rig.session, "127.0.0.1", port=rig.port)

    assert info["model"] == "S4SW-001X16EU"
    assert info["gen"] == 4
    assert info["mac"] == MAC
    assert info["id"] == f"shelly1g4-{MAC.lower()}"
    assert info["auth_en"] is True
    assert info["auth_domain"] == info["id"]


async def test_the_client_initializes_and_reads_description_configuration_and_status(rig: Rig):
    await rig.start()
    client = await rig.client()

    assert client.initialized
    assert client.gen == 4
    assert client.model == "S4SW-001X16EU"
    assert client.name == "Garage"
    assert client.firmware_supported
    assert not client.requires_auth
    assert client.config["switch:0"]["in_mode"] == "detached"
    assert client.config["switch:0"]["auto_off_delay"] == 1.0
    assert client.config["input:0"]["type"] == "switch"
    assert client.status["switch:0"]["output"] is False
    assert client.status["input:0"]["state"] is True  # the door is closed, the contact too
    assert await client.supports_scripts()
    assert await client.script_list() == []


async def test_a_device_password_is_asked_for_and_checked(rig: Rig) -> None:
    await rig.start(password=PASSWORD)

    client = await rig.client(PASSWORD)
    assert client.requires_auth
    await client.switch_set(0, True)
    assert rig.device.output

    for wrong in ("wrong", None):
        with pytest.raises(InvalidAuthError):
            await rig.client(wrong)


def test_the_digest_is_the_one_shellys_documentation_describes() -> None:
    # Authentication: ha1 = SHA256(admin:realm:password); response =
    # SHA256(ha1:nonce:nc:cnonce:auth:SHA256("dummy_method:dummy_uri")).
    assert ha1("shelly1g4-a0b1c2d3e4f5", "pw") == sha256(b"admin:shelly1g4-a0b1c2d3e4f5:pw")
    ha2 = sha256(b"dummy_method:dummy_uri")
    assert digest_response("H1", 123, 1, "abc") == sha256(f"H1:123:1:abc:auth:{ha2}".encode())


async def test_an_unknown_method_is_answered_with_an_error(rig: Rig) -> None:
    await rig.start()
    client = await rig.client()
    with pytest.raises(RpcCallError) as error:
        await client.call_rpc("Cover.Open", {"id": 0})
    assert error.value.code == 404


# --- the relay and the door --------------------------------------------------------------------


async def test_switching_the_relay_on_is_one_impulse_and_auto_off_switches_it_off(rig: Rig):
    await rig.start()
    client = await rig.client()

    await client.switch_set(0, True)
    await until(lambda: client.status["switch:0"]["output"] is True, "the client saw it on")
    assert rig.door.state == "opening"
    assert rig.door.impulses == {"relay": 1, "remote": 0}
    assert client.status["switch:0"]["timer_duration"] == 1.0

    rig.clock.advance(1.0)
    await until(lambda: client.status["switch:0"]["output"] is False, "the client saw it off")
    assert client.status["switch:0"]["source"] == "timer"
    assert rig.device.relay_on_count == 1
    assert rig.door.impulses["relay"] == 1


async def test_a_relay_that_stays_on_is_one_impulse(rig: Rig) -> None:
    await rig.start(ShellySettings(in_mode="detached", initial_state="off", auto_off=False))
    client = await rig.client()

    await client.switch_set(0, True)
    await client.switch_set(0, True)
    rig.clock.advance(60)
    assert rig.device.output
    assert rig.door.impulses["relay"] == 1
    assert rig.device.set_commands == 2

    await client.switch_set(0, False)
    await client.switch_set(0, True)
    assert rig.door.impulses["relay"] == 2


async def test_the_contact_reaches_the_client_as_the_inputs_state(rig: Rig) -> None:
    await rig.start()
    client = await rig.client()

    rig.door.impulse("remote")
    await until(lambda: client.status["input:0"]["state"] is False, "the door left closed")
    rig.clock.advance(TRAVEL)
    rig.door.impulse("remote")
    rig.clock.advance(TRAVEL)
    await until(lambda: client.status["input:0"]["state"] is True, "the door is closed again")
    # The Shelly does not see the remote: its relay never moved.
    assert rig.device.relay_on_count == 0
    assert rig.door.impulses == {"relay": 0, "remote": 2}


async def test_an_inverted_input_reads_the_other_way(rig: Rig) -> None:
    await rig.start(ShellySettings(input_invert=True, in_mode="detached", initial_state="off"))
    client = await rig.client()
    assert client.status["input:0"]["state"] is False  # door closed, contact closed, inverted


async def test_a_button_input_has_no_state_and_reports_pushes(rig: Rig) -> None:
    await rig.start(ShellySettings(input_type="button", in_mode="detached", initial_state="off"))
    client = await rig.client()
    assert client.status["input:0"]["state"] is None

    events: list[str] = []
    client.subscribe_updates(
        lambda device, kind: (
            events.extend(e["event"] for e in device.event["events"])
            if kind is RpcUpdateType.EVENT
            else None
        )
    )
    rig.door.impulse("remote")  # contact opens: the button is released
    await until(lambda: "single_push" in events, "a push")
    assert events == ["btn_up", "single_push"]
    assert rig.device.relay_on_count == 0  # detached


@pytest.mark.parametrize(
    ("settings", "relay_on_count", "door_after"),
    [
        # follow: the relay has the input's state. The door closes, the contact closes, the
        # relay closes: one impulse, and the door opens again by itself.
        (ShellySettings(in_mode="follow", initial_state="off", auto_off=False), 1, "opening"),
        # flip: every change of the input toggles the relay. The door leaves closed, the relay
        # goes on: an impulse that stops the door as soon as it started (the remote's opening
        # is undone, and the contact closing again switches the relay off).
        (ShellySettings(in_mode="flip", initial_state="off", auto_off=False), 1, "closed"),
        # activate: the input switching on switches the relay on. Leaving closed switches the
        # input off, which does nothing; closing switches it on: one impulse, the door reopens.
        (ShellySettings(in_mode="activate", initial_state="off", auto_off=True), 1, "opening"),
        # detached: the input does not touch the relay.
        (SAFE, 0, "closed"),
    ],
    ids=["follow", "flip", "activate", "detached"],
)
async def test_an_input_that_is_not_detached_moves_the_door(
    rig: Rig, settings: ShellySettings, relay_on_count: int, door_after: str
) -> None:
    await rig.start(settings)
    await rig.client()
    rig.door.impulse("remote")  # opens with the remote
    rig.clock.advance(TRAVEL)
    if rig.door.state == "open":
        rig.door.impulse("remote")  # and closes with it
        rig.clock.advance(TRAVEL)

    assert rig.device.relay_on_count == relay_on_count
    assert rig.door.state == door_after


async def test_a_momentary_button_input_toggles_the_relay_on_each_press(rig: Rig) -> None:
    await rig.start(
        ShellySettings(
            input_type="button", in_mode="momentary", initial_state="off", auto_off=False
        )
    )
    rig.door.set_contact_fault("wire_broken")  # released
    rig.door.set_contact_fault("none")  # pressed: the door is closed
    assert rig.device.output
    assert rig.door.impulses["relay"] == 1


# --- power, Wi-Fi and a dropped connection -----------------------------------------------------


@pytest.mark.parametrize(
    ("initial_state", "relay_was_on", "relay_after", "impulses"),
    [
        ("off", True, False, 1),
        ("on", False, True, 1),
        ("restore_last", True, True, 2),
        ("restore_last", False, False, 0),
        ("match_input", False, True, 1),  # the door is closed: the input is on
    ],
)
async def test_what_the_relay_does_when_power_returns(
    rig: Rig, initial_state: str, relay_was_on: bool, relay_after: bool, impulses: int
) -> None:
    # Set after the first start, as the owner would, so that every case begins with the relay off.
    await rig.start(ShellySettings(in_mode="detached", initial_state="off", auto_off=False))
    rig.device.configure(ShellySettings(initial_state=initial_state))  # type: ignore[arg-type]
    before = rig.door.impulses["relay"]
    if relay_was_on:
        client = await rig.client()
        await client.switch_set(0, True)
    started = rig.door.impulses["relay"] - before

    rig.device.set_power(False)
    assert not rig.device.output  # the relay drops with the power: no impulse
    rig.device.set_power(True)

    assert rig.device.output is relay_after
    assert rig.door.impulses["relay"] - before == impulses
    assert started == (1 if relay_was_on else 0)


async def test_without_wifi_the_client_is_disconnected_and_cannot_connect(rig: Rig) -> None:
    await rig.start()
    client = await rig.client()

    rig.device.set_wifi(False)
    await until(lambda: not client.connected, "the client noticed")
    assert RpcUpdateType.DISCONNECTED in rig.updates
    with pytest.raises(DeviceConnectionError):
        await get_info(rig.session, "127.0.0.1", port=rig.port)
    with pytest.raises(DeviceConnectionError):
        await rig.client()

    # The device works on meanwhile: the remote opens the door, the input follows.
    rig.door.impulse("remote")
    assert rig.device.input_state() is False

    rig.device.set_wifi(True)
    again = await rig.client()
    assert again.status["input:0"]["state"] is False


async def test_without_power_the_client_is_disconnected(rig: Rig) -> None:
    await rig.start()
    client = await rig.client()
    rig.device.set_power(False)
    await until(lambda: not client.connected, "the client noticed")
    with pytest.raises(DeviceConnectionError):
        await rig.client()
    rig.device.set_power(True)
    assert (await rig.client()).status["sys"]["uptime"] == 0


@pytest.mark.parametrize(("mode", "impulses"), [("executed", 1), ("not_executed", 0)])
async def test_a_command_as_the_connection_drops(rig: Rig, mode: str, impulses: int) -> None:
    await rig.start()
    client = await rig.client()
    rig.device.drop_next_command(mode)  # type: ignore[arg-type]

    with pytest.raises(DeviceConnectionError):
        await client.switch_set(0, True)
    assert rig.door.impulses["relay"] == impulses
    assert rig.device.set_commands == 1
    assert rig.device.drop_armed is None

    # Only the next command: the one after goes through (once auto_off has switched it off).
    rig.clock.advance(1.0)
    assert not rig.device.output
    again = await rig.client()
    await again.switch_set(0, True)
    assert rig.door.impulses["relay"] == impulses + 1


async def test_a_reboot_closes_the_connection_and_applies_the_power_on_state(rig: Rig) -> None:
    await rig.start()
    client = await rig.client()
    await client.trigger_reboot(500)
    assert client.connected
    rig.clock.advance(0.5)
    await until(lambda: not client.connected, "the reboot closed the connection")
    assert not rig.device.output
    assert rig.door.impulses["relay"] == 0


# --- settings ----------------------------------------------------------------------------------


async def test_a_changed_setting_is_announced_as_config_changed(rig: Rig) -> None:
    await rig.start()
    client = await rig.client()
    seen: list[dict[str, Any]] = []
    client.subscribe_updates(
        lambda device, kind: (
            seen.extend(device.event["events"]) if kind is RpcUpdateType.EVENT else None
        )
    )

    rig.device.configure(ShellySettings(input_type="button"))
    await until(lambda: bool(seen), "an event")
    assert seen[0]["component"] == "input:0"
    assert seen[0]["event"] == "config_changed"
    assert seen[0]["cfg_rev"] == 2

    # The same through the device's own RPC, as its web page does it.
    await client.call_rpc("Switch.SetConfig", {"id": 0, "config": {"in_mode": "follow"}})
    await until(lambda: len(seen) == 2, "a second event")
    assert seen[1]["component"] == "switch:0"
    assert rig.device.config["switch:0"]["in_mode"] == "follow"

    with pytest.raises(RpcCallError) as error:
        await client.call_rpc("Switch.SetConfig", {"id": 0, "config": {"in_mode": "cycle"}})
    assert error.value.code == -103


async def test_switch_set_with_toggle_after_flips_back(rig: Rig) -> None:
    await rig.start(ShellySettings(in_mode="detached", initial_state="off", auto_off=False))
    client = await rig.client()
    await client.call_rpc("Switch.Set", {"id": 0, "on": True, "toggle_after": 2})
    assert rig.device.output
    rig.clock.advance(2)
    assert not rig.device.output
    assert rig.door.impulses["relay"] == 1
