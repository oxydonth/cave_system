"""The cooling's costs (work package 29, rule K8) from the counter of the simulated PortaSplit,
read by Home Assistant's real Midea integration and compiled by Home Assistant's recorder.

Each test is a row of the device matrix (``tests/devices/capabilities.py``, section "Cooling
costs"), for the PortaSplit and the PortaSplit Cool alike. The unit cools without pause at 930 W
(900 W compressor, 30 W fan; the room does not cool down, ``cooling_per_hour`` 0), so its counter
rises by 0.93 kWh an hour. Home Assistant's own recorder compiles the counter sensor's statistics,
every five minutes as it does at ten seconds past (``CostsRig.compile``; the test harness turns
its timer off, so the rig starts the same compilation itself), and ``cave_costs`` reads the hourly
rows at five past each hour, as it does in a home.

Time moves in steps of 30 s, after each of which the sockets are served: the client's query of
the counter runs every 30 s, its heartbeat and read timeout run as on a real unit.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from fractions import Fraction
from typing import Any, Final

import pytest
from homeassistant.components.recorder import Recorder, get_instance
from homeassistant.components.recorder.statistics import statistics_during_period
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant.components.recorder.common import (
    async_wait_recording_done,
    do_adhoc_statistics,
)

from cave_sim.testing import async_advance
from custom_components.cave_costs.const import DOMAIN
from custom_components.cave_costs.cooling import CountedHour
from custom_components.cave_costs.runtime import CostsRuntime
from tests.cave_costs.rig import start_costs, write_applied
from tests.cave_costs.synthetic import config_data
from tests.devices.capabilities import devices
from tests.devices.midea_link import ConnectionAttempts
from tests.devices.test_portasplit import Rig

ENERGY: Final = "sensor.air_conditioner_total_energy_consumption"
POWER: Final = "sensor.air_conditioner_real_time_power"
OWN: Final = "cave_costs:bedroom_cooling_energy"
TODAY: Final = "sensor.cave_costs_bedroom_cooling_today"
PROBLEM: Final = "binary_sensor.cave_costs_problem"
PRICE: Final = "input_number.electricity_price"
START: Final = datetime(2026, 7, 14, 7, 50, tzinfo=UTC)
HOURLY: Final = 0.93
"""kWh an hour at 930 W."""
COOLING_YAML: Final[dict[str, Any]] = {
    "version": 1,
    "rooms": [{"id": "bedroom", "name": "Schlafzimmer", "unit": "climate.air_conditioner"}],
}
FIXED_PRICE: Final[dict[str, Any]] = {
    "prices": [{"from": "2026-01-01", "to": "2026-12-31", "price_per_kwh": "0.30"}]
}


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(
    recorder_mock: Recorder, enable_custom_integrations: None
) -> None:
    """The recorder before Home Assistant starts, as its test fixture requires."""


def at(hour: int, minute: int = 0) -> datetime:
    """A moment of the test's day, in UTC."""
    return START.replace(hour=hour, minute=minute)


class CostsRig(Rig):
    """The unit, the Midea integration, the recorder's statistics and cave_costs on top."""

    compiled: datetime

    async def start_costs(
        self,
        device: str,
        settings: dict[str, Any] | None = None,
        model: str | None = None,
        **cooling: Any,
    ) -> CostsRig:
        await self.hass.config.async_set_time_zone("Europe/Berlin")
        self.freezer.move_to(START)
        unit: dict[str, Any] = {"power": True} if model is None else {"power": True, "model": model}
        await self.start(device, {"cooling_per_hour": 0.0, **(settings or {})}, **unit)
        self.compiled = START
        section = {
            "rooms": [{"room": "bedroom", "energy": ENERGY, "rated_input": "1.5"}],
            **cooling,
        }
        await self.hass.async_add_executor_job(
            write_applied, self.hass, "cooling.yaml", COOLING_YAML
        )
        await start_costs(self.hass, config_data(cooling=section))
        await self.settle_recorder()
        return self

    async def settle_recorder(self) -> None:
        await self.hass.async_block_till_done(wait_background_tasks=True)
        await async_wait_recording_done(self.hass)
        await self.hass.async_block_till_done(wait_background_tasks=True)

    async def compile(self) -> None:
        """The recorder's statistics of every five minutes that has ended (ten seconds ago)."""
        now = dt_util.utcnow()
        compiled = False
        while self.compiled + timedelta(minutes=5, seconds=10) <= now:
            do_adhoc_statistics(self.hass, start=self.compiled)
            self.compiled += timedelta(minutes=5)
            compiled = True
        if compiled:
            await async_wait_recording_done(self.hass)

    async def run_until(self, until: datetime) -> None:
        """Move time to ``until`` in steps of 30 s, serving the sockets before the first and
        after each."""
        await self.serve()
        while dt_util.utcnow() < until:
            await async_advance(self.hass, self.freezer, 30, step=30)
            await self.serve()
            await self.compile()
        await self.settle_recorder()

    @property
    def runtime(self) -> CostsRuntime:
        runtime: CostsRuntime = self.hass.config_entries.async_entries(DOMAIN)[0].runtime_data
        return runtime

    def hours(self) -> dict[int, CountedHour]:
        """The counted hours, by their UTC hour of the test's day."""
        figure = self.runtime.cooling.figures["bedroom"]
        return {hour_start_utc(counted.hour).hour: counted for counted in figure.hours}

    def counted(self) -> float:
        return float(sum(counted.kwh for counted in self.hours().values()))

    def held(self) -> float:
        return float(sum(counted.held for counted in self.hours().values()))

    def sensor(self, entity_id: str) -> float:
        found = self.hass.states.get(entity_id)
        assert found is not None
        return float(found.state)

    def problem(self) -> list[str]:
        found = self.hass.states.get(PROBLEM)
        assert found is not None
        return list(found.attributes.get("messages", [])) if found.state == "on" else []

    async def own_statistic(self) -> list[float]:
        await self.settle_recorder()
        rows: dict[str, list[Any]] = await get_instance(self.hass).async_add_executor_job(
            statistics_during_period,
            self.hass,
            START - timedelta(days=1),
            None,
            {OWN},
            "hour",
            None,
            {"sum"},
        )
        return [round(row["sum"], 2) for row in rows.get(OWN, [])]

    async def reload_costs(self) -> None:
        entry = self.hass.config_entries.async_entries(DOMAIN)[0]
        assert await self.hass.config_entries.async_reload(entry.entry_id)
        await self.settle_recorder()


def hour_start_utc(key: int) -> datetime:
    return datetime.fromtimestamp(key * 3600, UTC)


@pytest.fixture
def costs_rig(
    hass: HomeAssistant, freezer: Any, simulated_home: Any, midea_attempts: ConnectionAttempts
) -> CostsRig:
    return CostsRig(hass, freezer, simulated_home, midea_attempts)


@pytest.mark.parametrize("device", devices("cooling_costs_outage_priced_on_return"))
async def test_cooling_costs_outage_priced_on_return(costs_rig: CostsRig, device: str) -> None:
    rig = await costs_rig.start_costs(device, **FIXED_PRICE)
    await rig.run_until(at(9))
    # The unit loses its Wi-Fi for three hours and cools on, its counter with it.
    rig.unit.set_network("silent")
    await rig.run_until(at(12))
    assert rig.state(ENERGY) == STATE_UNAVAILABLE
    rig.unit.set_network("online")
    await rig.run_until(at(13, 10))
    assert rig.sensor(ENERGY) == pytest.approx(rig.unit.counter_kwh, abs=0.01)

    hours = rig.hours()
    # No rows while the sensor was unavailable: the hours from 10 and 11 have none.
    assert sorted(hours) == [8, 9, 12]
    returned = hours[12]
    assert returned.gap == 3
    # The three hours' consumption, counted and priced in the hour the counter returns: within
    # the bound of 1.5 kW times three hours times the margin 1.5.
    assert float(returned.kwh) > 2.5
    assert returned.held == 0
    assert float(returned.bound) == pytest.approx(6.75)
    # The hours from 8 to 13 counted whole: nothing lost, nothing counted twice.
    assert float(hours[9].kwh + returned.kwh) == pytest.approx(4 * HOURLY, abs=0.03)
    assert rig.counted() == pytest.approx(5 * HOURLY, abs=0.03)
    assert rig.problem() == []
    today = rig.hass.states.get(TODAY)
    assert today is not None
    assert today.attributes["euros"] == pytest.approx(round(rig.counted() * 0.30, 2), abs=0.01)
    assert "not_priced" not in today.attributes


@pytest.mark.parametrize("device", devices("cooling_costs_dip_and_recovery"))
async def test_cooling_costs_dip_and_recovery(costs_rig: CostsRig, device: str) -> None:
    rig = await costs_rig.start_costs(device)
    rig.unit.reset_counter(100.0)
    await rig.run_until(at(8, 58))
    # The counter reads 5 kWh low (less than a tenth) across the full hour, then right again.
    rig.unit.glitch_counter(-5.0, 150)
    await rig.run_until(at(10, 10))

    hours = rig.hours()
    # The recorder lowers the sum by the dip: the hour from 8 falls, and the fall is carried.
    assert float(hours[8].kwh) == 0
    assert float(hours[8].carried) == pytest.approx(5.0 - HOURLY, abs=0.03)
    # The recovery pays the fall back first: the hour from 9 counts its own and 8's energy.
    assert float(hours[9].kwh) == pytest.approx(2 * HOURLY, abs=0.03)
    assert hours[9].held == 0
    assert float(hours[9].carried) == 0
    assert rig.counted() == pytest.approx(2 * HOURLY, abs=0.03)
    assert rig.problem() == []


@pytest.mark.parametrize("device", devices("cooling_costs_misdecoded_drop_held"))
async def test_cooling_costs_misdecoded_drop_held(costs_rig: CostsRig, device: str) -> None:
    rig = await costs_rig.start_costs(device)
    rig.unit.reset_counter(100.0)
    await rig.run_until(at(8, 30))
    # One misdecoded reading 60 kWh low: the recorder takes it for a reset of the counter and
    # counts the reading after it whole, a spike of about 100 kWh in its sum.
    rig.unit.glitch_counter(-60.0, 45)
    await rig.run_until(at(10, 10))

    hours = rig.hours()
    assert float(hours[8].kwh) == 0
    assert float(hours[8].held) > 90
    assert float(hours[8].bound) == pytest.approx(2.25)
    assert float(hours[9].kwh) == pytest.approx(HOURLY, abs=0.02)
    messages = rig.problem()
    assert len(messages) == 1
    assert messages[0].startswith("Cooling Schlafzimmer: the energy counter rose by")
    assert "the hour is held and counts nothing" in messages[0]
    today = rig.hass.states.get(TODAY)
    assert today is not None
    assert today.attributes["held"] == ["2026-07-14 10:00"]
    assert float(today.state) == pytest.approx(HOURLY, abs=0.02)


@pytest.mark.parametrize("device", devices("cooling_costs_counter_reset"))
async def test_cooling_costs_counter_reset(costs_rig: CostsRig, device: str) -> None:
    rig = await costs_rig.start_costs(device)
    rig.unit.reset_counter(100.0)
    await rig.run_until(at(8, 30))
    # The counter starts again from zero: the recorder's reset rule counts on from there.
    rig.unit.reset_counter(0.0)
    await rig.run_until(at(10, 10))

    assert rig.sensor(ENERGY) < 2
    hours = rig.hours()
    assert float(hours[8].kwh) == pytest.approx(HOURLY, abs=0.03)
    assert float(hours[9].kwh) == pytest.approx(HOURLY, abs=0.02)
    assert rig.held() == 0
    assert rig.problem() == []


@pytest.mark.parametrize("device", devices("cooling_costs_restart"))
async def test_cooling_costs_restart(costs_rig: CostsRig, device: str) -> None:
    rig = await costs_rig.start_costs(device)
    await rig.run_until(at(9, 10))
    shown = rig.sensor(TODAY)
    assert shown == pytest.approx(HOURLY, abs=0.02)
    assert await rig.own_statistic() == [pytest.approx(shown)]

    # Both integrations start again, as at a restart of Home Assistant.
    midea = rig.sim.midea_entry
    assert midea is not None
    assert await rig.hass.config_entries.async_reload(midea.entry_id)
    await rig.reload_costs()
    assert rig.sensor(TODAY) == shown  # from the storage, nothing counted twice

    await rig.run_until(at(10, 10))
    assert rig.sensor(TODAY) == pytest.approx(2 * HOURLY, abs=0.03)
    assert sorted(rig.hours()) == [8, 9]
    assert await rig.own_statistic() == [
        pytest.approx(shown),
        pytest.approx(rig.sensor(TODAY)),
    ]


@pytest.mark.parametrize("device", devices("cooling_costs_price_change_within_a_day"))
async def test_cooling_costs_price_change_within_a_day(
    hass: HomeAssistant, costs_rig: CostsRig, device: str
) -> None:
    assert await async_setup_component(
        hass,
        "input_number",
        {
            "input_number": {
                "electricity_price": {
                    "min": 0,
                    "max": 2,
                    "step": 0.01,
                    "initial": 0.30,
                    "unit_of_measurement": "EUR/kWh",
                }
            }
        },
    )
    rig = await costs_rig.start_costs(device, price_entity=PRICE)
    await rig.run_until(at(8, 30))
    # The tariff changes at half past: the hour from 8 is priced half at each price.
    await hass.services.async_call(
        "input_number", "set_value", {"entity_id": PRICE, "value": 0.50}, blocking=True
    )
    await rig.run_until(at(10, 10))

    hours = rig.hours()
    prices = rig.runtime.cooling.figures["bedroom"].prices
    assert prices[hours[8].hour] == Fraction("0.40")
    assert prices[hours[9].hour] == Fraction("0.50")
    expected = hours[8].kwh * Fraction("0.40") + hours[9].kwh * Fraction("0.50")
    today = hass.states.get(TODAY)
    assert today is not None
    assert today.attributes["euros"] == round(float(expected), 2)


# What the integration's sensors report (energy in kWh, power in W) when the unit's counter
# reads 100.00 kWh and it draws 930 W, for each format of the unit's reply and each format the
# client reads at midea-local 15.2.1 (format 12, binary, for the model 00000Q16; format 1, BCD,
# for any other, here 00000Q18), and what cave_costs makes of the hour from 8, in which the
# counter goes from 100.15 to 101.08 kWh. BCD read as binary: 100.00 is the bytes 00 01 00 00,
# read 65536, 655.36 kWh; 930.0 W the bytes 00 93 00, read 37632, 3763.2 W; the hour reads from
# 655.57 to 658.00 (past each nine a step of seven hundredths, past 99 one of 1.03 kWh), 2.43 kWh,
# more than the bound of 2.25 kWh, so it is held. Binary read as BCD: 10000 is 00 00 27 10, read
# 27.10 kWh; 9300 is 00 24 54, read 245.4 W, about a quarter of the truth; the hour reads from
# 27.25 to 27.82, 0.57 kWh, within the bound, and is counted: only the checklist's comparison
# with a meter shows it, and until then every figure is labelled unverified.
FORMATS: Final[dict[str, tuple[str, str, float, float, float, float]]] = {
    # variant: (the unit's format, its model, energy reported, power reported, counted, held)
    "binary-q16": ("binary", "00000Q16", 100.0, 930.0, 0.93, 0.0),
    "binary-other": ("binary", "00000Q18", 27.10, 245.4, 0.57, 0.0),
    "bcd-q16": ("bcd", "00000Q16", 655.36, 3763.2, 0.0, 2.43),
    "bcd-other": ("bcd", "00000Q18", 100.0, 930.0, 0.93, 0.0),
    "bcd-energy-binary-power-q16": (
        "bcd_energy_binary_power",
        "00000Q16",
        655.36,
        930.0,
        0.0,
        2.43,
    ),
    "bcd-energy-binary-power-other": (
        "bcd_energy_binary_power",
        "00000Q18",
        100.0,
        245.4,
        0.93,
        0.0,
    ),
}


@pytest.mark.parametrize(("device", "variant"), devices("cooling_costs_power_formats"))
async def test_cooling_costs_power_formats(costs_rig: CostsRig, device: str, variant: str) -> None:
    unit_format, model, energy, power, counted, held = FORMATS[variant]
    rig = await costs_rig.start_costs(device, {"power_format": unit_format}, model)
    rig.unit.reset_counter(100.0)
    await rig.run_until(START + timedelta(seconds=30))
    assert rig.sensor(ENERGY) == pytest.approx(energy, abs=0.011)
    assert rig.sensor(POWER) == pytest.approx(power, abs=0.1)
    await rig.run_until(at(9, 10))
    hours = rig.hours()
    assert float(hours[8].kwh) == pytest.approx(counted, abs=0.02)
    assert float(hours[8].held) == pytest.approx(held, abs=0.03)
    assert bool(rig.problem()) == bool(held)
    today = rig.hass.states.get(TODAY)
    assert today is not None
    assert today.attributes["kind"] == "unverified"


@pytest.mark.parametrize("device", devices("cooling_costs_statistics_rebuilt"))
async def test_cooling_costs_statistics_rebuilt(costs_rig: CostsRig, device: str) -> None:
    rig = await costs_rig.start_costs(device)
    await rig.run_until(at(10, 10))
    shown = rig.sensor(TODAY)
    assert shown == pytest.approx(2 * HOURLY, abs=0.03)
    written = await rig.own_statistic()
    assert len(written) == 2

    # The database loses the counter's statistics and cave_costs' own.
    get_instance(rig.hass).async_clear_statistics([ENERGY, OWN])
    await rig.settle_recorder()
    assert await rig.own_statistic() == []
    await rig.reload_costs()
    assert rig.sensor(TODAY) == shown
    assert await rig.own_statistic() == written  # written anew from the storage

    # The recorder starts the counter's statistic afresh; its first hour has no row before it.
    await rig.run_until(at(12, 10))
    assert sorted(rig.hours()) == [8, 9, 11]
    assert float(rig.hours()[11].kwh) == pytest.approx(HOURLY, abs=0.02)
