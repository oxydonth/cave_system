"""The cooling's costs in Home Assistant (work package 29): the entities, what is kept in the
storage when the database loses the statistics, the integration's own statistic, the price
entity and the calculator's service.

The counter's hourly statistics are planted with the recorder's own import, as Home Assistant
compiles them from a ``total_increasing`` sensor; the device tests
(``tests/devices/test_cooling_costs.py``) take them from the real Midea integration and the
simulated unit instead.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.recorder import Recorder, get_instance
from homeassistant.components.recorder.models import (
    StatisticData,
    StatisticMeanType,
    StatisticMetaData,
)
from homeassistant.components.recorder.statistics import (
    async_import_statistics,
    statistics_during_period,
)
from homeassistant.const import EVENT_CALL_SERVICE
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.setup import async_setup_component
from pytest_homeassistant.components.recorder.common import async_wait_recording_done

from custom_components.cave_costs.const import DOMAIN
from tests.cave_costs.rig import call, start_costs, write_applied
from tests.cave_costs.synthetic import at, config_data

ENERGY = "sensor.air_conditioner_total_energy_consumption"
OWN = "cave_costs:bedroom_cooling_energy"
COOLING_YAML: dict[str, Any] = {
    "version": 1,
    "rooms": [
        {"id": "bedroom", "name": "Schlafzimmer", "unit": "climate.air_conditioner"},
    ],
}


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(
    recorder_mock: Recorder, enable_custom_integrations: None
) -> None:
    """The recorder before Home Assistant starts, as its test fixture requires."""


@pytest.fixture(autouse=True)
async def clock(freezer: FrozenDateTimeFactory, hass: HomeAssistant) -> FrozenDateTimeFactory:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(at(2026, 8, 2, 12, 30))
    return freezer


def costs(**cooling: Any) -> dict[str, Any]:
    section: dict[str, Any] = {
        "rooms": [{"room": "bedroom", "energy": ENERGY, "rated_input": "1.5"}],
        **cooling,
    }
    return config_data(cooling=section)


def counter_state(hass: HomeAssistant, value: float = 100.0) -> None:
    hass.states.async_set(
        ENERGY,
        str(value),
        {"state_class": "total_increasing", "unit_of_measurement": "kWh", "device_class": "energy"},
    )


async def plant(hass: HomeAssistant, sums: list[tuple[datetime, float]]) -> None:
    """Hourly rows of the counter's statistic, as the recorder compiles them."""
    async_import_statistics(
        hass,
        StatisticMetaData(
            mean_type=StatisticMeanType.NONE,
            has_sum=True,
            name="Air Conditioner Total energy consumption",
            source="recorder",
            statistic_id=ENERGY,
            unit_class="energy",
            unit_of_measurement="kWh",
        ),
        [StatisticData(start=start, state=total, sum=total) for start, total in sums],
    )
    await async_wait_recording_done(hass)


TODAY = [
    (at(2026, 8, 2, 8), 100.0),
    (at(2026, 8, 2, 9), 100.9),
    (at(2026, 8, 2, 10), 101.8),
    (at(2026, 8, 2, 11), 102.7),
]


async def start(hass: HomeAssistant, data: dict[str, Any], cooling: dict[str, Any] | None) -> None:
    counter_state(hass)
    await hass.async_add_executor_job(write_applied, hass, "cooling.yaml", cooling)
    await start_costs(hass, data)
    await settle(hass)


async def settle(hass: HomeAssistant) -> None:
    await hass.async_block_till_done(wait_background_tasks=True)
    await async_wait_recording_done(hass)
    await hass.async_block_till_done(wait_background_tasks=True)


async def reload(hass: HomeAssistant) -> None:
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_reload(entry.entry_id)
    await settle(hass)


def cooling_entities(hass: HomeAssistant) -> list[str]:
    return sorted(e for e in hass.states.async_entity_ids("sensor") if "_cooling_" in e)


async def own_statistic(hass: HomeAssistant) -> list[tuple[float, float]]:
    await settle(hass)
    rows: dict[str, list[Any]] = await get_instance(hass).async_add_executor_job(
        statistics_during_period,
        hass,
        at(2026, 1, 1),
        None,
        {OWN},
        "hour",
        None,
        {"state", "sum"},
    )
    return [(row["state"], row["sum"]) for row in rows.get(OWN, [])]


async def test_the_cooled_rooms_energy_per_period_from_the_counters_statistics(
    hass: HomeAssistant,
) -> None:
    await plant(hass, TODAY)
    await start(hass, costs(), COOLING_YAML)
    periods = ("today", "yesterday", "this_month", "last_month", "this_year", "last_year")
    assert cooling_entities(hass) == sorted(
        f"sensor.cave_costs_{scope}_cooling_{period}"
        for scope in ("home", "bedroom")
        for period in periods
    )
    today = hass.states.get("sensor.cave_costs_bedroom_cooling_today")
    assert today is not None
    assert float(today.state) == pytest.approx(2.7)
    assert today.attributes["unit_of_measurement"] == "kWh"
    assert today.attributes["kind"] == "unverified"
    assert "euros" not in today.attributes  # no price: no euros, and it says why
    assert "no electricity price" in today.attributes["not_priced"]
    assert today.attributes["friendly_name"] == "Heating costs Schlafzimmer cooling energy today"
    home = hass.states.get("sensor.cave_costs_home_cooling_this_year")
    assert home is not None
    assert float(home.state) == pytest.approx(2.7)
    assert await own_statistic(hass) == [
        (pytest.approx(0.9), pytest.approx(0.9)),
        (pytest.approx(0.9), pytest.approx(1.8)),
        (pytest.approx(0.9), pytest.approx(2.7)),
    ]


async def test_a_home_without_cooling_shows_no_cooling_costs(hass: HomeAssistant) -> None:
    await plant(hass, TODAY)
    await start(hass, config_data(), COOLING_YAML)
    assert cooling_entities(hass) == []
    problem = hass.states.get("binary_sensor.cave_costs_problem")
    assert problem is not None
    assert problem.state == "off"
    response = await call(hass, "calculate", change="cooling_target", amount=1)
    assert response["status"] == "refused"
    assert response["missing"] == ["no cooling costs are configured (cooling in costs.yaml)"]


async def test_a_room_the_cooling_does_not_have_shows_nothing_and_says_why(
    hass: HomeAssistant,
) -> None:
    await plant(hass, TODAY)
    await start(hass, costs(), None)
    assert cooling_entities(hass) == []
    problem = hass.states.get("binary_sensor.cave_costs_problem")
    assert problem is not None
    assert problem.state == "on"
    assert problem.attributes["messages"] == [
        'Cooling costs: "bedroom" is not a cooled room of the applied cooling.yaml, so its '
        "electricity is not counted"
    ]


async def test_a_counter_without_statistics_turns_the_problem_on(hass: HomeAssistant) -> None:
    await start(hass, costs(), COOLING_YAML)
    hass.states.async_set(ENERGY, "100", {"unit_of_measurement": "kWh"})
    await reload(hass)
    problem = hass.states.get("binary_sensor.cave_costs_problem")
    assert problem is not None
    assert problem.state == "on"
    assert "has no state class total_increasing" in problem.attributes["messages"][0]


async def test_a_counter_that_appears_later_turns_the_problem_off_at_once(
    hass: HomeAssistant,
) -> None:
    await hass.async_add_executor_job(write_applied, hass, "cooling.yaml", COOLING_YAML)
    await start_costs(hass, costs())
    await settle(hass)
    problem = hass.states.get("binary_sensor.cave_costs_problem")
    assert problem is not None
    assert problem.attributes["messages"] == [
        f"Cooling Schlafzimmer: the energy counter {ENERGY} does not exist"
    ]
    # The Midea integration is added after the costs started, as on the demo's first run.
    counter_state(hass)
    await settle(hass)
    problem = hass.states.get("binary_sensor.cave_costs_problem")
    assert problem is not None
    assert problem.state == "off"


async def test_what_the_database_loses_is_kept_in_the_storage(hass: HomeAssistant) -> None:
    await plant(hass, TODAY)
    await start(hass, costs(), COOLING_YAML)
    # The database loses the counter's statistics and the integration's own statistic.
    get_instance(hass).async_clear_statistics([ENERGY, OWN])
    await settle(hass)
    assert await own_statistic(hass) == []
    await reload(hass)
    today = hass.states.get("sensor.cave_costs_bedroom_cooling_today")
    assert today is not None
    assert float(today.state) == pytest.approx(2.7)
    # The integration's own statistic is written anew from the storage.
    assert [row[1] for row in await own_statistic(hass)] == [
        pytest.approx(0.9),
        pytest.approx(1.8),
        pytest.approx(2.7),
    ]


async def test_a_held_hour_counts_once_its_sum_is_corrected_in_the_statistics(
    hass: HomeAssistant,
) -> None:
    await plant(hass, [*TODAY[:3], (at(2026, 8, 2, 11), 150.0)])
    await start(hass, costs(), COOLING_YAML)
    today = hass.states.get("sensor.cave_costs_bedroom_cooling_today")
    assert today is not None
    assert float(today.state) == pytest.approx(1.8)
    assert today.attributes["held"] == ["2026-08-02 11:00"]
    problem = hass.states.get("binary_sensor.cave_costs_problem")
    assert problem is not None
    assert problem.state == "on"
    assert "rose by 48.20 kWh" in problem.attributes["messages"][0]
    # The owner corrects the hour's sum (Developer tools, Statistics).
    await plant(hass, [(at(2026, 8, 2, 11), 102.7)])
    await reload(hass)
    today = hass.states.get("sensor.cave_costs_bedroom_cooling_today")
    assert today is not None
    assert float(today.state) == pytest.approx(2.7)
    problem = hass.states.get("binary_sensor.cave_costs_problem")
    assert problem is not None
    assert problem.state == "off"


async def test_the_price_entity_prices_each_hour_by_what_it_showed(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    freezer.move_to(at(2026, 8, 2, 7, 30))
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
    await start(hass, costs(price_entity="input_number.electricity_price"), COOLING_YAML)
    # The price changes at 10:30: the hour from 10 is priced half and half.
    freezer.move_to(at(2026, 8, 2, 10, 30))
    await hass.services.async_call(
        "input_number",
        "set_value",
        {"entity_id": "input_number.electricity_price", "value": 0.50},
        blocking=True,
    )
    freezer.move_to(at(2026, 8, 2, 12, 30))
    await plant(hass, TODAY)
    await reload(hass)
    today = hass.states.get("sensor.cave_costs_bedroom_cooling_today")
    assert today is not None
    # 0.9 kWh at 0.30 €, at 0.40 € (mean of the hour from 10) and at 0.50 €: 1.08 €.
    assert today.attributes["euros"] == 1.08
    assert today.attributes["euros_kind"] == "unverified"


async def test_the_costs_call_no_service_while_they_count(hass: HomeAssistant) -> None:
    calls: list[Event[Any]] = []

    @callback
    def record(event: Event[Any]) -> None:
        """Run in the event loop as the call is made, not later as a job of its own."""
        calls.append(event)

    hass.bus.async_listen(EVENT_CALL_SERVICE, record)
    await plant(hass, TODAY)
    await start(hass, costs(verified="2026-07-01"), COOLING_YAML)
    await reload(hass)
    await call(hass, "calculate", change="cooling_target", amount=1, room="bedroom")
    await settle(hass)
    assert [(c.data["domain"], c.data["service"]) for c in calls] == [("cave_costs", "calculate")]
    answer = hass.states.get("sensor.cave_costs_calculator")
    assert answer is not None
    assert answer.attributes["change"] == "cooling_target"
    assert answer.attributes["status"] == "refused"
    assert "1 day(s) of verified counter" in answer.attributes["missing"][0]
