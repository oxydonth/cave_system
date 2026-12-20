"""The simulated Shelly Plug M Gen3, driven by the real ``aioshelly`` client (14.8.0, as Home
Assistant 2026.12.2 requires).

As ``tests/sim/test_shelly.py`` drives the Shelly 1 Gen4: the plug serves HTTP and its RPC
WebSocket on 127.0.0.1, and ``aioshelly``'s ``get_info`` and ``RpcDevice`` talk to it as Home
Assistant's Shelly integration does. The plug runs on a manual clock, so its meter and its timers
move only when a test says so.
"""

import asyncio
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
from cave_sim.shelly.plug import PlugSettings, ShellyPlugM

MAC = "02CA0E0000C1"  # invented, locally administered
PASSWORD = "not-a-real-password"  # an obviously fake device password
LOAD = 7.5  # W, an invented lamp
START = 1_767_225_600.0  # ManualClock's start, 2026-01-01T00:00:00Z, at a minute's start
RESTORE_LAST = PlugSettings(initial_state="restore_last")


async def until(condition: Callable[[], bool], what: str) -> None:
    """Wait, up to about three seconds of real time, for a notification to have been handled."""
    for _ in range(600):
        if condition():
            return
        await asyncio.sleep(0.005)
    raise AssertionError(f"{what}: not within three seconds")


class Rig:
    """A simulated plug on 127.0.0.1, and clients for it."""

    def __init__(self, session: aiohttp.ClientSession) -> None:
        self.session = session
        self.clock = ManualClock(START)
        self.port = 0
        self.plug: ShellyPlugM
        self.clients: list[RpcDevice] = []
        self.events: list[dict[str, Any]] = []
        self._runner: web.AppRunner | None = None

    async def start(
        self,
        settings: PlugSettings = RESTORE_LAST,
        password: str | None = None,
        on: bool = False,
    ) -> None:
        self.plug = ShellyPlugM(
            self.clock,
            mac=MAC,
            name="Wohnzimmer Lampe",
            password=password,
            load=LOAD,
            on=on,
            settings=settings,
        )
        self._runner = web.AppRunner(server.create_app(self.plug))
        await self._runner.setup()
        await web.TCPSite(self._runner, "127.0.0.1", 0).start()
        self.port = self._runner.addresses[0][1]

    async def client(self, password: str | None = None) -> RpcDevice:
        options = ConnectionOptions(
            "127.0.0.1", "admin" if password is not None else None, password, port=self.port
        )
        client = await RpcDevice.create(self.session, None, options)
        client.subscribe_updates(
            lambda device, kind: (
                self.events.extend(device.event["events"]) if kind is RpcUpdateType.EVENT else None
            )
        )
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


def meter(client: RpcDevice) -> dict[str, Any]:
    return dict(client.status["switch:0"])


# --- what the plug answers ---------------------------------------------------------------------


async def test_get_info_identifies_a_plug_m_gen3_without_authentication(rig: Rig) -> None:
    await rig.start(password=PASSWORD)
    info = await get_info(rig.session, "127.0.0.1", port=rig.port)

    assert info["model"] == "S3PL-30110EU"
    assert info["gen"] == 3
    assert info["mac"] == MAC
    assert info["id"] == f"shellyplugmg3-{MAC.lower()}"
    assert info["auth_en"] is True
    assert info["auth_domain"] == info["id"]


async def test_the_client_reads_a_switch_with_its_meter_and_no_input(rig: Rig) -> None:
    await rig.start()
    client = await rig.client()

    assert client.initialized
    assert (client.gen, client.model, client.name) == (3, "S3PL-30110EU", "Wohnzimmer Lampe")
    assert client.firmware_supported
    assert not client.requires_auth
    assert meter(client) == {
        "id": 0,
        "source": "init",
        "output": False,
        "apower": 0.0,
        "voltage": 230.0,
        "current": 0.0,
        "aenergy": {"total": 0.0, "by_minute": [0.0, 0.0, 0.0], "minute_ts": int(START)},
        "ret_aenergy": {"total": 0.0, "by_minute": [0.0, 0.0, 0.0], "minute_ts": int(START)},
        "temperature": {"tC": 28.5, "tF": 83.3},
    }
    assert client.config["switch:0"]["initial_state"] == "restore_last"
    assert client.config["plugs_ui"]["controls"]["switch:0"]["in_mode"] == "momentary"
    assert client.status["plugs_ui"] == {}
    assert not any(key.startswith("input") for key in (*client.config, *client.status))
    assert await client.supports_scripts()
    with pytest.raises(RpcCallError) as error:
        await client.call_rpc("Input.GetStatus", {"id": 0})
    assert error.value.code == 404


async def test_a_device_password_is_asked_for_and_checked(rig: Rig) -> None:
    await rig.start(password=PASSWORD)

    client = await rig.client(PASSWORD)
    assert client.requires_auth
    await client.switch_set(0, True)
    assert rig.plug.output

    for wrong in ("wrong", None):
        with pytest.raises(InvalidAuthError):
            await rig.client(wrong)


async def test_the_plug_starts_with_the_relay_its_description_gives(rig: Rig) -> None:
    await rig.start(on=True)
    client = await rig.client()
    assert meter(client)["output"] is True
    assert meter(client)["apower"] == LOAD
    assert rig.plug.relay_on_count == 0  # it was on already: nothing switched


# --- switching and the meter -------------------------------------------------------------------


async def test_switch_set_and_toggle_switch_the_lamp_and_are_reported(rig: Rig) -> None:
    await rig.start()
    client = await rig.client()

    await client.switch_set(0, True)
    await until(lambda: meter(client)["output"] is True, "the client saw it on")
    assert meter(client)["apower"] == LOAD
    assert meter(client)["current"] == round(LOAD / 230.0, 3)
    assert meter(client)["source"] == "WS_in"

    result = await client.call_rpc("Switch.Toggle", {"id": 0})
    assert result == {"was_on": True}
    await until(lambda: meter(client)["output"] is False, "the client saw it off")
    assert meter(client)["apower"] == 0.0
    assert meter(client)["current"] == 0.0
    assert rig.plug.set_commands == 2
    assert rig.plug.relay_on_count == 1


async def test_the_energy_grows_while_the_lamp_is_on_and_only_then(rig: Rig) -> None:
    await rig.start()
    client = await rig.client()
    rig.clock.advance(600)  # off: nothing counted
    assert rig.plug.energy == 0.0

    await client.switch_set(0, True)
    rig.clock.advance(3600)
    assert rig.plug.energy == pytest.approx(LOAD)  # Wh: 7.5 W for an hour
    # The device sends the energy at the start of every minute.
    await until(lambda: meter(client)["aenergy"]["total"] == round(LOAD, 3), "the energy sent")
    aenergy = meter(client)["aenergy"]
    assert aenergy["minute_ts"] == int(START) + 4200
    assert aenergy["by_minute"] == [125.0, 125.0, 125.0]  # mWh in each whole minute

    await client.switch_set(0, False)
    rig.clock.advance(3600)
    assert rig.plug.energy == pytest.approx(LOAD)
    status = await client.call_rpc("Switch.GetStatus", {"id": 0})
    assert status["aenergy"]["total"] == round(LOAD, 3)
    assert status["aenergy"]["by_minute"] == [0.0, 0.0, 0.0]


async def test_by_minute_counts_the_minutes_before_minute_ts(rig: Rig) -> None:
    await rig.start()
    client = await rig.client()
    rig.clock.advance(90)  # half a minute into the second minute
    await client.switch_set(0, True)
    rig.clock.advance(60)  # on from 90 s to 150 s
    await client.switch_set(0, False)
    rig.clock.advance(15)  # 165 s: the current minute began at 120 s
    aenergy = (await client.call_rpc("Switch.GetStatus", {"id": 0}))["aenergy"]
    assert aenergy["minute_ts"] == int(START) + 120
    # The minute from 60 s to 120 s had 30 s of the lamp, the one before none.
    assert aenergy["by_minute"] == [62.5, 0.0, 0.0]
    assert aenergy["total"] == round(LOAD / 60, 3)  # one minute of it


# --- the plug's own button ---------------------------------------------------------------------


async def test_the_button_toggles_the_relay_and_home_assistant_sees_it(rig: Rig) -> None:
    await rig.start()
    client = await rig.client()

    rig.plug.press_button()
    await until(lambda: meter(client)["output"] is True, "the client saw it on")
    assert meter(client)["source"] == "button"
    assert meter(client)["apower"] == LOAD
    rig.plug.press_button()
    await until(lambda: meter(client)["output"] is False, "the client saw it off")
    assert rig.plug.set_commands == 0  # nothing came over the network
    assert rig.plug.button_presses == 2


async def test_a_detached_button_switches_nothing(rig: Rig) -> None:
    await rig.start()
    client = await rig.client()
    await client.call_rpc(
        "PLUGS_UI.SetConfig", {"config": {"controls": {"switch:0": {"in_mode": "detached"}}}}
    )
    await until(lambda: bool(rig.events), "config_changed")
    assert rig.events[0]["component"] == "plugs_ui"
    assert rig.events[0]["event"] == "config_changed"
    assert (await client.call_rpc("PLUGS_UI.GetConfig"))["leds"]["mode"] == "power"

    rig.plug.press_button()
    assert not rig.plug.output


async def test_without_power_the_button_does_nothing(rig: Rig) -> None:
    await rig.start()
    rig.plug.set_power(False)
    rig.plug.press_button()
    assert not rig.plug.output
    assert rig.plug.button_presses == 0
    assert rig.plug.snapshot()["power"] == 0.0
    rig.plug.set_power(True)  # restore_last: off before, off after
    assert not rig.plug.output


async def test_the_led_mode_is_set_and_checked(rig: Rig) -> None:
    await rig.start()
    client = await rig.client()
    assert await client.call_rpc("PLUGS_UI.SetConfig", {"config": {"leds": {"mode": "off"}}}) == {
        "restart_required": False
    }
    assert rig.plug.config["plugs_ui"]["leds"]["mode"] == "off"
    for wrong in ({"leds": {"mode": "rainbow"}}, {"leds": {"blink": True}}, {"leds": "off"}):
        with pytest.raises(RpcCallError) as error:
            await client.call_rpc("PLUGS_UI.SetConfig", {"config": wrong})
        assert error.value.code == -103
    assert rig.plug.config["plugs_ui"]["leds"]["mode"] == "off"


# --- settings ----------------------------------------------------------------------------------


async def test_initial_state_is_set_announced_and_checked(rig: Rig) -> None:
    await rig.start()
    client = await rig.client()

    await client.call_rpc("Switch.SetConfig", {"id": 0, "config": {"initial_state": "on"}})
    await until(lambda: bool(rig.events), "config_changed")
    assert rig.events[0]["component"] == "switch:0"
    assert rig.events[0]["event"] == "config_changed"
    assert rig.events[0]["cfg_rev"] == 2
    assert client.config["switch:0"]["initial_state"] == "restore_last"  # until it reads again
    assert (await client.call_rpc("Switch.GetConfig", {"id": 0}))["initial_state"] == "on"

    for config in ({"initial_state": "match_input"}, {"in_mode": "follow"}):
        with pytest.raises(RpcCallError) as error:
            await client.call_rpc("Switch.SetConfig", {"id": 0, "config": config})
        assert error.value.code == -103
    assert rig.plug.config["switch:0"]["initial_state"] == "on"
    with pytest.raises(ValueError, match="match_input needs an input"):
        rig.plug.configure(PlugSettings(initial_state="match_input"))  # type: ignore[arg-type]


# --- Wi-Fi and power ---------------------------------------------------------------------------


async def test_without_wifi_the_client_is_cut_off_and_the_plug_works_on(rig: Rig) -> None:
    await rig.start()
    client = await rig.client()

    rig.plug.set_wifi(False)
    await until(lambda: not client.connected, "the client noticed")
    with pytest.raises(DeviceConnectionError):
        await get_info(rig.session, "127.0.0.1", port=rig.port)
    with pytest.raises(DeviceConnectionError):
        await rig.client()

    # Meanwhile a person switches the lamp on at the plug, and it burns for an hour.
    rig.plug.press_button()
    rig.clock.advance(3600)

    rig.plug.set_wifi(True)
    again = await rig.client()
    assert meter(again)["output"] is True
    assert meter(again)["apower"] == LOAD
    assert meter(again)["aenergy"]["total"] == round(LOAD, 3)


async def test_a_plug_as_it_comes_is_off_after_a_power_cut_and_returns_no_energy(
    rig: Rig,
) -> None:
    await rig.start(PlugSettings())  # no setting: what the plug has from the factory
    client = await rig.client()
    assert client.config["switch:0"]["initial_state"] == "off"
    await client.switch_set(0, True)
    rig.clock.advance(120)
    assert rig.plug.energy > 0  # the lamp's energy is counted, the returned energy is not
    assert meter(client)["ret_aenergy"]["total"] == 0.0

    rig.plug.set_power(False)
    rig.plug.set_power(True)

    assert not rig.plug.output


@pytest.mark.parametrize(
    ("initial_state", "on_before", "on_after"),
    [
        ("restore_last", True, True),
        ("restore_last", False, False),
        ("off", True, False),
        ("on", False, True),
    ],
)
async def test_after_a_power_cut_initial_state_decides_the_relay(
    rig: Rig, initial_state: str, on_before: bool, on_after: bool
) -> None:
    await rig.start(PlugSettings(initial_state=initial_state))  # type: ignore[arg-type]
    client = await rig.client()
    if on_before:
        await client.switch_set(0, True)
    rig.clock.advance(90)  # the cut comes half a minute after the last minute's report

    rig.plug.set_power(False)
    await until(lambda: not client.connected, "the client noticed")
    assert not rig.plug.output
    assert rig.plug.snapshot()["power"] == 0.0
    with pytest.raises(DeviceConnectionError):
        await rig.client()
    counted = rig.plug.energy
    assert counted == pytest.approx(LOAD * 90 / 3600 if on_before else 0.0)  # up to the cut
    rig.clock.advance(600)
    assert rig.plug.energy == counted  # no power, no lamp

    rig.plug.set_power(True)
    again = await rig.client()
    assert meter(again)["output"] is on_after
    assert meter(again)["source"] == "init"
    assert meter(again)["apower"] == (LOAD if on_after else 0.0)
    assert again.status["sys"]["uptime"] == 0
    # The energy counter survives the cut (assumed).
    assert meter(again)["aenergy"]["total"] == round(counted, 3)
