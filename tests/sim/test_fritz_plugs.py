"""The fake FRITZ!Box's smart plugs (FRITZ!Smart Energy 200 and 201) with their scripted cycles,
read and switched by the real ``pyfritzhome`` client (work package 55).

What a real box shows is in ``cave_sim/fritz/box.py``'s docstring with its sources; these tests
pin what the client library at the pinned version makes of the fake one's answers, which is what
Home Assistant's integration builds its entities from.
"""

import asyncio
import itertools
from collections.abc import AsyncGenerator, Callable
from typing import Any

import pytest
from aiohttp import web
from pyfritzhome import Fritzhome
from pyfritzhome.devicetypes.fritzhomedevicefeatures import FritzhomeDeviceFeatures as Feature

from cave_sim.clock import ManualClock
from cave_sim.fritz import server
from cave_sim.fritz.box import FakeFritzBox
from cave_sim.fritz.cycles import (
    CYCLES,
    DRYER,
    DRYER_CREASE_END,
    DRYER_PROGRAM_END,
    WASHING_MACHINE,
    WASHING_MACHINE_END,
    Cycle,
)
from cave_sim.home import FRITZ_ENERGY_201, FritzPlugSpec, HomeError, parse_home

USER = "cave-test"
PASSWORD = "not-a-real-password"  # an obviously fake login for the fake box
WASHER = "11657 0000001"
DRYER_AIN = "11657 0000002"


class Box:
    """A fake box on 127.0.0.1 with a 200 and a 201, and a client."""

    def __init__(self, box: FakeFritzBox, clock: ManualClock, url: str) -> None:
        self.box = box
        self.clock = clock
        self.client = Fritzhome(host=url, user=USER, password=PASSWORD, timeout=5)

    async def devices(self) -> dict[str, Any]:
        def read() -> dict[str, Any]:
            # A new session each time: the clock moves past a session's 20 minutes.
            self.client.login()
            self.client.update_devices(ignore_removed=False)
            return dict(self.client.get_devices_as_dict())

        return await asyncio.to_thread(read)

    async def run(self, function: Callable[..., Any], *args: Any) -> Any:
        def call() -> Any:
            self.client.login()
            return function(*args)

        return await asyncio.to_thread(call)


@pytest.fixture
async def fritz(socket_enabled: None) -> AsyncGenerator[Box]:
    clock = ManualClock()
    box = FakeFritzBox(clock, USER, PASSWORD)
    box.add_plug(FritzPlugSpec(name="Waschmaschine", ain=WASHER, standby=0.8))
    box.add_plug(FritzPlugSpec(name="Trockner", model=FRITZ_ENERGY_201, ain=DRYER_AIN))
    box.start_refreshing()
    runner = web.AppRunner(server.create_app(box))
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", 0).start()
    yield Box(box, clock, f"http://127.0.0.1:{runner.addresses[0][1]}")
    box.stop_refreshing()
    await runner.cleanup()


async def test_the_200_is_a_switch_with_a_power_meter_and_a_temperature(fritz: Box) -> None:
    """As pyfritzhome's test data for a FRITZ!DECT 200: functionbitmask 896, power in mW,
    energy in Wh, voltage in mV; the 201 the same without the temperature."""
    devices = await fritz.devices()
    washer, dryer = devices[WASHER], devices[DRYER_AIN]
    assert washer.productname == "FRITZ!Smart Energy 200"
    assert set(washer.supported_features) == {
        Feature.POWER_METER,
        Feature.TEMPERATURE,
        Feature.SWITCH,
    }
    assert washer.has_switch
    assert washer.has_powermeter
    assert washer.switch_state is True
    assert washer.lock is False
    assert washer.power == 800, "mW: the standby of 0.8 W"
    assert washer.voltage == 230_400
    assert washer.energy == 0
    assert washer.temperature == 22.5
    assert dryer.productname == "FRITZ!Smart Energy 201"
    assert set(dryer.supported_features) == {Feature.POWER_METER, Feature.SWITCH}
    assert not dryer.has_temperature_sensor
    assert await fritz.run(fritz.client._aha_request, "getswitchlist") == f"{WASHER},{DRYER_AIN}"


async def test_the_power_is_held_for_a_refresh_and_the_energy_counts_the_cycle(
    fritz: Box,
) -> None:
    plug = fritz.box.plugs[WASHER]
    fritz.box.start_cycle(plug, WASHING_MACHINE)
    fritz.clock.advance(119)
    assert (await fritz.devices())[WASHER].power == 800, "still the last refresh's reading"
    assert await fritz.run(fritz.client.get_switch_power, WASHER) == 800
    fritz.clock.advance(1)
    assert (await fritz.devices())[WASHER].power == 2_000_000, "heating, read at the refresh"
    assert await fritz.run(fritz.client.get_switch_power, WASHER) == 2_000_000
    fritz.clock.advance(WASHING_MACHINE_END + 120)
    energy = (await fritz.devices())[WASHER].energy
    exact = WASHING_MACHINE.energy_wh(0, WASHING_MACHINE_END + 120)
    assert energy == int(exact)
    assert (await fritz.devices())[WASHER].power == 800


async def test_switching_off_ends_the_cycle_and_a_locked_box_refuses(fritz: Box) -> None:
    plug = fritz.box.plugs[WASHER]
    fritz.box.start_cycle(plug, WASHING_MACHINE)
    fritz.clock.advance(600)
    assert await fritz.run(fritz.client.set_switch_state_off, WASHER, False) is False
    assert plug.cycle is None
    assert (await fritz.devices())[WASHER].switch_state is False
    fritz.clock.advance(120)
    assert (await fritz.devices())[WASHER].power == 0
    assert await fritz.run(fritz.client.set_switch_state_on, WASHER, False) is True
    fritz.clock.advance(120)
    assert (await fritz.devices())[WASHER].power == 800, "standby: the program was lost"
    assert plug.switch_commands == 2
    plug.lock = True
    with pytest.raises(Exception, match="400"):
        await fritz.run(fritz.client.set_switch_state_off, WASHER, False)
    assert plug.switch_on is True


async def test_a_plug_out_of_reach_is_not_present_and_its_machine_runs_on(fritz: Box) -> None:
    plug = fritz.box.plugs[DRYER_AIN]
    fritz.box.start_cycle(plug, DRYER)
    fritz.box.set_present(plug, False)
    element = await fritz.run(fritz.client.get_device_element, DRYER_AIN)
    assert element.findtext("present") == "0"
    assert element.findtext("powermeter/power") == ""
    assert (await fritz.devices())[DRYER_AIN].present is False
    fritz.clock.advance(600)
    fritz.box.set_present(plug, True)
    fritz.clock.advance(120)
    assert (await fritz.devices())[DRYER_AIN].power == 2_100_000


def test_the_cycles_are_what_the_plan_says() -> None:
    """The washing machine heats at about 2 kW, washes at 100 to 300 W with pauses near 2 W of
    up to four minutes, spins and ends below 1 W; the dryer's crease protection turns at 150 W
    for 20 s every five minutes for two hours."""
    powers = [watts for _, watts in WASHING_MACHINE.steps]
    assert max(powers) == 2000.0
    assert WASHING_MACHINE.power(WASHING_MACHINE_END + 1) < 1.0
    pauses = [
        following - moment
        for (moment, watts), (following, _) in zip(
            WASHING_MACHINE.steps, WASHING_MACHINE.steps[1:], strict=False
        )
        if watts == 2.0
    ]
    assert pauses
    assert max(pauses) == 240
    turns = [
        moment
        for moment, watts in DRYER.steps
        if watts == 150.0 and DRYER_PROGRAM_END <= moment < DRYER_CREASE_END
    ]
    assert len(turns) == 24
    assert {b - a for a, b in itertools.pairwise(turns)} == {300.0}
    assert DRYER.power(turns[0] + 19) == 150.0
    assert DRYER.power(turns[0] + 20) == 1.0
    assert DRYER.power(DRYER_CREASE_END + 1) == 0.5
    assert CYCLES["washing_machine_delayed"].power(1799) == 1.5
    assert CYCLES["washing_machine_delayed"].power(1800) == 150.0
    with pytest.raises(ValueError, match="start at 0"):
        Cycle("bad", ((10.0, 1.0),))


def test_the_home_description_takes_the_plugs_and_the_refresh() -> None:
    home = parse_home(
        {
            "fritzbox": {"power_refresh": 30},
            "fritz_plugs": [
                {"name": "Waschmaschine"},
                {"name": "Trockner", "model": "FRITZ!Smart Energy 201", "standby": 0.3},
            ],
        }
    )
    assert home.fritzbox.power_refresh == 30
    washer, dryer = home.fritz_plugs
    assert washer.model == "FRITZ!Smart Energy 200"
    assert washer.device_id == "waschmaschine"
    assert dryer.standby == 0.3
    with pytest.raises(HomeError, match="model"):
        parse_home({"fritz_plugs": [{"name": "X", "model": "FRITZ!DECT 100"}]})
    with pytest.raises(HomeError, match="power_refresh"):
        parse_home({"fritzbox": {"power_refresh": 0}})
    with pytest.raises(HomeError, match="unique"):
        parse_home({"fritz_plugs": [{"name": "X"}, {"name": "X"}]})
