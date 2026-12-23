"""The measured devices in Home Assistant (work package 77): the entities, the price of this
moment, what is stored, and what a release before this one finds."""

from __future__ import annotations

from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.recorder import Recorder
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant.common import async_fire_time_changed

from custom_components.cave_costs.const import DOMAIN
from custom_components.cave_costs.cooling_runtime import COOLING_STORAGE_KEY
from custom_components.cave_costs.electricity_runtime import ELECTRICITY_STORAGE_KEY
from custom_components.cave_costs.metering import SAVE_DELAY_SECONDS
from tests.cave_costs.rig import call, start_costs, write_applied
from tests.cave_costs.synthetic import at, config_data
from tests.cave_costs.test_cooling_integration import (
    COOLING_YAML,
    ENERGY,
    TODAY,
    counter_state,
    plant,
    settle,
)

DRYER = "sensor.dryer_energy"
PRICE = "sensor.cave_costs_electricity_price"
OWN_PRICE = "input_number.electricity_price"
RANGES = [
    {"from": "2026-01-01", "to": "2026-08-02", "price_per_kwh": "0.30"},
    {"from": "2026-08-03", "price_per_kwh": "0.40"},
]
COOLING = {"rooms": [{"room": "bedroom", "energy": ENERGY, "rated_input": "1.5"}]}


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


def costs(cooling: bool = False, **electricity: Any) -> dict[str, Any]:
    device = {"id": "dryer", "name": "Trockner", "energy": DRYER, "max_power": 2000}
    top: dict[str, Any] = {"electricity": {"devices": [device], **electricity}}
    if cooling:
        top["cooling"] = COOLING
    return config_data(**top)


def price_state(hass: HomeAssistant, value: str, unit: str | None = "EUR/kWh") -> None:
    attributes = {} if unit is None else {"unit_of_measurement": unit}
    hass.states.async_set(OWN_PRICE, value, attributes)


def state(hass: HomeAssistant, entity: str) -> str:
    found = hass.states.get(entity)
    assert found is not None, entity
    return found.state


def attribute(hass: HomeAssistant, entity: str, name: str) -> Any:
    found = hass.states.get(entity)
    assert found is not None, entity
    return found.attributes.get(name)


async def start(hass: HomeAssistant, data: dict[str, Any]) -> None:
    counter_state(hass, energy=DRYER)
    counter_state(hass)
    await hass.async_add_executor_job(write_applied, hass, "cooling.yaml", COOLING_YAML)
    await plant(hass, TODAY, DRYER)
    await start_costs(hass, data)
    await settle(hass)


async def test_the_entities_of_a_device_and_of_all(hass: HomeAssistant) -> None:
    await start(hass, costs(prices=RANGES))
    for scope in ("home", "dryer"):
        for period in (
            "today",
            "yesterday",
            "this_month",
            "last_month",
            "this_year",
            "last_year",
        ):
            found = hass.states.get(f"sensor.cave_costs_{scope}_electricity_{period}")
            assert found is not None, (scope, period)
            assert found.attributes["unit_of_measurement"] == "kWh"
    today = "sensor.cave_costs_dryer_electricity_today"
    assert state(hass, today) == "2.7"
    assert attribute(hass, today, "euros") == 0.81
    assert attribute(hass, today, "kind") == "read"
    assert attribute(hass, today, "friendly_name") == "Heating costs Trockner electricity today"
    home = "sensor.cave_costs_home_electricity_today"
    assert attribute(hass, home, "friendly_name") == (
        "Heating costs Measured devices electricity today"
    )
    assert attribute(hass, PRICE, "unit_of_measurement") == "EUR/kWh"
    assert state(hass, PRICE) == "0.3"


async def test_a_home_without_electricity_has_no_entity_and_no_file(
    hass: HomeAssistant, hass_storage: dict[str, Any]
) -> None:
    await start(hass, config_data(cooling=COOLING))
    registry = er.async_get(hass)
    assert not [e for e in registry.entities if "electricity" in e and "cave_costs" in e]
    await hass.async_stop()
    assert ELECTRICITY_STORAGE_KEY not in hass_storage


async def test_the_price_of_this_moment_follows_the_ranges_from_midnight(
    hass: HomeAssistant, clock: FrozenDateTimeFactory
) -> None:
    # The costs show their figures anew at every full hour, so also when a range begins.
    clock.move_to(at(2026, 8, 2, 23, 58))
    await start(hass, costs(prices=RANGES))
    assert state(hass, PRICE) == "0.3"
    clock.move_to(at(2026, 8, 3, 0, 0))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert state(hass, PRICE) == "0.4"


async def test_without_a_price_the_price_is_unavailable(hass: HomeAssistant) -> None:
    await start(hass, costs())
    assert state(hass, PRICE) == "unavailable"
    today = "sensor.cave_costs_dryer_electricity_today"
    assert state(hass, today) == "2.7"
    assert attribute(hass, today, "euros") is None
    assert "no electricity price is configured" in attribute(hass, today, "not_priced")


async def test_the_owners_price_is_shown_and_holds_in_the_hourly_figures_when_it_is_gone(
    hass: HomeAssistant, clock: FrozenDateTimeFactory
) -> None:
    clock.move_to(at(2026, 8, 2, 7, 30))
    price_state(hass, "0.25")
    counter_state(hass, energy=DRYER)
    await start_costs(hass, costs(price_entity=OWN_PRICE))
    await settle(hass)
    assert state(hass, PRICE) == "0.25"
    price_state(hass, "0.35")
    await hass.async_block_till_done()
    assert state(hass, PRICE) == "0.35"
    for gone in ("unavailable", "unknown", "abc"):
        price_state(hass, gone)
        await hass.async_block_till_done()
        assert state(hass, PRICE) == "unavailable", gone
    # K12: the hours after it went are still priced at its last price.
    clock.move_to(at(2026, 8, 2, 12, 30))
    await plant(hass, TODAY, DRYER)
    await call(hass, "reload")
    await settle(hass)
    today = "sensor.cave_costs_dryer_electricity_today"
    assert attribute(hass, today, "euros") == 0.95  # 2.7 kWh at 0.35


async def test_a_price_in_another_unit_is_no_price_and_is_told_once(
    hass: HomeAssistant,
) -> None:
    price_state(hass, "25", "ct/kWh")
    both = costs(cooling=True, price_entity=OWN_PRICE)
    both["cooling"] = {**COOLING, "price_entity": OWN_PRICE}
    await start(hass, both)
    assert state(hass, PRICE) == "unavailable"
    messages = attribute(hass, "binary_sensor.cave_costs_problem", "messages")
    assert len([m for m in messages if OWN_PRICE in m]) == 1


async def test_a_counter_that_cannot_be_counted_is_a_problem(hass: HomeAssistant) -> None:
    hass.states.async_set(DRYER, "1", {"unit_of_measurement": "W", "state_class": "measurement"})
    await start_costs(hass, costs())
    await settle(hass)
    messages = attribute(hass, "binary_sensor.cave_costs_problem", "messages")
    assert any("Electricity Trockner: " in message for message in messages)


async def test_the_devices_have_a_file_of_their_own_and_the_coolings_stays_as_it_was(
    hass: HomeAssistant, hass_storage: dict[str, Any]
) -> None:
    """A release before this one reads ``cave_costs.cooling`` only: its version and layout are
    what they were, so it finds the cooling's history."""
    await plant(hass, TODAY, ENERGY)
    await start(hass, costs(cooling=True, prices=RANGES))
    await call(hass, "reload")
    await settle(hass)
    cooled = hass_storage[COOLING_STORAGE_KEY]
    assert cooled["version"] == 2
    assert set(cooled["data"]) == {"changes", "counters", "price_log", "hours"}
    assert set(cooled["data"]["changes"]) == {"bedroom"}
    assert set(cooled["data"]["changes"]["bedroom"]) == {ENERGY}
    assert len(cooled["data"]["changes"]["bedroom"][ENERGY]) == 3
    measured = hass_storage[ELECTRICITY_STORAGE_KEY]
    assert measured["version"] == 1
    assert set(measured["data"]["changes"]) == {"dryer"}


async def test_the_stored_hours_outlive_the_statistics(hass: HomeAssistant) -> None:
    """Rule K10: what the database no longer has is kept."""
    await start(hass, costs(prices=RANGES))
    await call(hass, "reload")
    await settle(hass)
    from homeassistant.components.recorder import get_instance

    get_instance(hass).async_clear_statistics([DRYER])
    await settle(hass)
    await call(hass, "reload")
    await settle(hass)
    assert state(hass, "sensor.cave_costs_dryer_electricity_today") == "2.7"


async def test_taking_the_devices_out_removes_their_entities(hass: HomeAssistant) -> None:
    await start(hass, costs())
    registry = er.async_get(hass)
    assert registry.async_get(PRICE) is not None
    await hass.async_add_executor_job(write_applied, hass, "costs.yaml", config_data())
    await hass.services.async_call(DOMAIN, "reload", {}, blocking=True)
    await settle(hass)
    assert registry.async_get(PRICE) is None
    assert registry.async_get("sensor.cave_costs_dryer_electricity_today") is None


@pytest.mark.parametrize("value", ["inf", "-inf", "1e400"])
async def test_an_infinite_price_at_the_start_stops_nothing(
    hass: HomeAssistant, value: str
) -> None:
    price_state(hass, value)
    both = costs(cooling=True, price_entity=OWN_PRICE)
    both["cooling"] = {**COOLING, "price_entity": OWN_PRICE}
    await plant(hass, TODAY, ENERGY)
    await start(hass, both)
    assert hass.config_entries.async_entries(DOMAIN)[0].state is ConfigEntryState.LOADED
    assert state(hass, PRICE) == "unavailable"
    assert state(hass, "sensor.cave_costs_dryer_electricity_today") == "2.7"
    assert state(hass, "sensor.cave_costs_bedroom_cooling_today") == "2.7"


@pytest.mark.parametrize("cooled", [False, True])
async def test_an_infinite_price_while_running_holds_the_last_price(
    hass: HomeAssistant, clock: FrozenDateTimeFactory, cooled: bool
) -> None:
    clock.move_to(at(2026, 8, 2, 7, 30))
    price_state(hass, "0.25")
    data = costs(cooled, price_entity=OWN_PRICE)
    if cooled:  # the devices have no price entity here: only the cooling listens
        data = costs(cooled)
        data["cooling"] = {**COOLING, "price_entity": OWN_PRICE}
    await start(hass, data)
    for value in ("inf", "-inf", "1e400"):
        price_state(hass, value)
        await hass.async_block_till_done()
        if not cooled:
            assert state(hass, PRICE) == "unavailable", value
    clock.move_to(at(2026, 8, 2, 12, 30))
    await plant(hass, TODAY, ENERGY if cooled else DRYER)
    await call(hass, "reload")
    await settle(hass)
    scope = "bedroom_cooling" if cooled else "dryer_electricity"
    assert attribute(hass, f"sensor.cave_costs_{scope}_today", "euros") == 0.68  # 2.7 at 0.25


LATER = [*TODAY, (at(2026, 8, 2, 12), 104.0)]


async def full_hour(hass: HomeAssistant, clock: FrozenDateTimeFactory) -> None:
    clock.move_to(at(2026, 8, 2, 13, 5))
    async_fire_time_changed(hass)
    await settle(hass)


async def test_each_hour_reads_the_counters_anew_and_saves_what_it_read(
    hass: HomeAssistant, clock: FrozenDateTimeFactory, hass_storage: dict[str, Any]
) -> None:
    await start(hass, costs(prices=RANGES))

    async def flush() -> int:
        clock.tick(SAVE_DELAY_SECONDS + 1)
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
        stored = hass_storage[ELECTRICITY_STORAGE_KEY]["data"]
        return len(stored["changes"]["dryer"][DRYER])

    assert await flush() == 3
    await plant(hass, LATER, DRYER)
    await full_hour(hass, clock)
    assert state(hass, "sensor.cave_costs_dryer_electricity_today") == "4.0"
    assert await flush() == 4


async def test_stored_figures_that_cannot_be_read_start_anew(
    hass: HomeAssistant, hass_storage: dict[str, Any]
) -> None:
    hass_storage[ELECTRICITY_STORAGE_KEY] = {
        "version": 1,
        "minor_version": 1,
        "key": ELECTRICITY_STORAGE_KEY,
        "data": {"changes": 5},
    }
    await start(hass, costs(prices=RANGES))
    assert hass.config_entries.async_entries(DOMAIN)[0].state is ConfigEntryState.LOADED
    assert state(hass, "sensor.cave_costs_dryer_electricity_today") == "2.7"
    assert ir.async_get(hass).async_get_issue(DOMAIN, "stored_state_unreadable") is not None


async def test_a_counter_that_appears_or_changes_its_unit_is_seen_at_once(
    hass: HomeAssistant,
) -> None:
    await start_costs(hass, costs())
    await settle(hass)

    def told() -> str:
        return " ".join(attribute(hass, "binary_sensor.cave_costs_problem", "messages"))

    assert f"{DRYER} does not exist" in told()
    counter_state(hass, energy=DRYER)
    await hass.async_block_till_done()
    assert DRYER not in told()
    counter_state(hass, energy=DRYER, unit="m³")
    await hass.async_block_till_done()
    assert "m³" in told()


async def test_the_figures_follow_a_clock_put_back_over_a_day(
    hass: HomeAssistant, clock: FrozenDateTimeFactory
) -> None:
    """A day ahead at the start: "today" has nothing. The pass at five past waits after the
    correction (issue #255), so the check every five minutes computes the day that it is."""
    clock.move_to(at(2026, 8, 3, 12, 30))
    await plant(hass, TODAY)
    await start(hass, costs(cooling=True, prices=RANGES))
    devices = "sensor.cave_costs_dryer_electricity_today"
    cooled = "sensor.cave_costs_bedroom_cooling_today"
    assert state(hass, devices) != "2.7"
    assert state(hass, cooled) != "2.7"

    clock.move_to(at(2026, 8, 2, 12, 30))
    async_fire_time_changed(hass, fire_all=True)
    await settle(hass)
    assert float(state(hass, devices)) == pytest.approx(2.7)
    assert float(state(hass, cooled)) == pytest.approx(2.7)
