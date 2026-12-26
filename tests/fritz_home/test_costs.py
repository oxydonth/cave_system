"""The heating's costs on the home of work package 18 (concept section 15.10).

The real ``cave_heating`` runs the three FRITZ!Smart Thermo 302 through the fake FRITZ!Box, and
``cave_costs`` sits beside it with three allocators, one per room, invented serial numbers and
invented figures (``tests/cave_costs/synthetic.py``). Home Assistant's recorder runs, so that
the long-term statistics are real.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pytest
from homeassistant.components.recorder import Recorder, get_instance
from homeassistant.components.recorder.statistics import statistics_during_period
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import async_fire_time_changed, async_mock_service
from pytest_homeassistant.components.recorder.common import async_wait_recording_done

from custom_components.cave_costs.const import DOMAIN
from tests.cave_costs.rig import call, write_applied
from tests.cave_costs.synthetic import BILL_2025, MONTHLY, REFERENCE, config_data, with_factors
from tests.devices.rig import MIN
from tests.fritz_home.rig import ROOMS, FritzHome

NOTHING: dict[str, list[tuple[str, object]]] = {room.id: [] for room in ROOMS}
RADIATORS = ("living_window", "bedroom_wall", "bathroom_towel")


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(
    recorder_mock: Recorder, enable_custom_integrations: None
) -> None:
    """The recorder before Home Assistant starts, as its test fixture requires."""


def local(year: int, month: int, day: int, hour: int = 10, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=dt_util.get_default_time_zone())


async def start(home: FritzHome, costs: dict[str, Any], *, at: datetime) -> None:
    """The FRITZ! home with its heating at ``at``, then the costs as ``./cave apply`` sets them,
    until their start-up work, a background task that asks the recorder, is over."""
    home.freezer.move_to(at - timedelta(hours=1))
    await home.start_home(at=(at.hour, at.minute))
    await home.settle()
    await home.hass.async_add_executor_job(write_applied, home.hass, "costs.yaml", costs)
    assert await async_setup_component(home.hass, DOMAIN, {DOMAIN: None})
    await home.hass.async_block_till_done(wait_background_tasks=True)


async def year_of_readings(hass: HomeAssistant) -> None:
    """The synthetic readings of December 2024 to January 2026, entered on the dashboard."""
    for radiator, values in MONTHLY.items():
        for (year, month), value in values:
            extra = {"reference_value": REFERENCE[year - 1][radiator]} if month == 1 else {}
            await call(
                hass,
                "record_reading",
                radiator=radiator,
                value=value,
                time=local(year, month, 1).isoformat(),
                **extra,
            )


def cost(hass: HomeAssistant, scope: str, period: str) -> tuple[str, str | None]:
    state = hass.states.get(f"sensor.cave_costs_{scope}_cost_{period}")
    assert state is not None
    return state.state, state.attributes.get("kind")


async def test_the_costs_beside_the_heating_change_nothing_in_it(home: FritzHome) -> None:
    """Rule K1: entering, correcting and reloading costs sends no thermostat anything, and
    every service called meanwhile is the costs' own."""
    await start(home, with_factors(config_data()), at=local(2026, 2, 3, 10))
    calls: list[str] = []
    home.hass.bus.async_listen(
        "call_service", callback(lambda event: calls.append(event.data["domain"]))
    )
    home.mark_sent()
    await year_of_readings(home.hass)
    await call(home.hass, "correct_reading", radiator="bedroom_wall", value=21)
    await call(home.hass, "reload")
    await home.advance(10 * MIN)
    assert home.sent_everywhere() == NOTHING
    assert set(calls) == {DOMAIN}
    for room in ROOMS:
        assert home.state(room.problem).state == "off"
    # The entities of concept section 15.9.
    reading = home.state("sensor.cave_costs_living_window_reading")
    assert float(reading.state) == 30
    assert reading.attributes["serial"] == "90000001"
    assert home.state("sensor.cave_costs_home_units_previous_period").state == "2820.0"


async def test_a_notification_answered_and_one_answered_late(home: FritzHome) -> None:
    sent: list[ServiceCall] = async_mock_service(home.hass, "notify", "mobile_app_phone")
    home.hass.states.async_set("input_text.cave_notify_service", "notify.mobile_app_phone")
    await start(home, with_factors(config_data()), at=local(2026, 1, 31, 10))
    for radiator, value in zip(RADIATORS, (1380, 800, 560), strict=True):
        await call(
            home.hass,
            "record_reading",
            radiator=radiator,
            value=value,
            time=local(2026, 1, 1).isoformat(),
        )
    sent.clear()
    home.freezer.move_to(local(2026, 2, 1, 8, 58))
    async_fire_time_changed(home.hass)
    await home.advance(10 * MIN)
    assert [c.data["data"]["tag"] for c in sent] == [f"cave_costs_{r}" for r in RADIATORS]

    home.hass.bus.async_fire(
        "mobile_app_notification_action",
        {"action": "CAVE_COSTS_READING:living_window|2026-02", "reply_text": "1450"},
    )
    await home.hass.async_block_till_done()
    living = home.state("sensor.cave_costs_living_window_reading")
    assert float(living.state) == 1450
    assert living.attributes["source"] == "phone"

    # The bathroom's February notification, answered on 2 March.
    home.freezer.move_to(local(2026, 3, 2, 19, 30))
    async_fire_time_changed(home.hass)
    await home.hass.async_block_till_done()
    home.hass.bus.async_fire(
        "mobile_app_notification_action",
        {"action": "CAVE_COSTS_READING:bathroom_towel|2026-02", "reply_text": "620"},
    )
    await home.hass.async_block_till_done()
    bathroom = home.state("sensor.cave_costs_bathroom_towel_reading")
    assert float(bathroom.state) == 620
    assert bathroom.attributes["time"] == local(2026, 3, 2, 19, 30).isoformat()


async def test_the_readings_across_a_restart_and_the_statistics_rewritten(
    home: FritzHome,
) -> None:
    await start(home, with_factors(config_data()), at=local(2026, 4, 2, 10))
    for when, value in ((local(2026, 2, 1), 330), (local(2026, 3, 1), 590)):
        await call(
            home.hass,
            "record_reading",
            radiator="living_window",
            value=value,
            time=when.isoformat(),
        )
    with pytest.raises(ServiceValidationError) as refused:
        await call(home.hass, "record_reading", radiator="living_window", value=500)
    assert "500 is lower than 590" in str(refused.value.translation_placeholders)

    # Home Assistant restarts: the integration starts again from its storage.
    entry = home.hass.config_entries.async_entries(DOMAIN)[0]
    assert await home.hass.config_entries.async_reload(entry.entry_id)
    await home.hass.async_block_till_done()
    assert float(home.state("sensor.cave_costs_living_window_reading").state) == 590

    entry = home.hass.config_entries.async_entries(DOMAIN)[0]
    february = entry.runtime_data.ledger.active("living_window")[0]
    await call(
        home.hass, "correct_reading", radiator="living_window", reading_id=february.id, value=300
    )
    await home.hass.async_block_till_done(wait_background_tasks=True)
    await async_wait_recording_done(home.hass)
    rows = await get_instance(home.hass).async_add_executor_job(
        statistics_during_period,
        home.hass,
        local(2026, 1, 1),
        None,
        {"cave_costs:living_window_units"},
        "hour",
        None,
        {"state", "sum"},
    )
    assert [(row["state"], row["sum"]) for row in rows["cave_costs:living_window_units"]] == [
        (300.0, 300.0),
        (590.0, 590.0),
    ]


async def test_a_bill_entered_later_prices_its_period_again_and_no_other(home: FritzHome) -> None:
    prices = [
        {"from": "2025-01-01", "to": "2025-12-31", "price_per_unit": "0.08", "source": "landlord"},
        {"from": "2026-01-01", "price_per_unit": "0.085", "source": "metering_company"},
    ]
    await start(home, with_factors(config_data(prices=prices)), at=local(2026, 2, 3, 10))
    await year_of_readings(home.hass)
    for radiator, value in zip(RADIATORS, (300, 150, 90), strict=True):
        await call(
            home.hass,
            "record_reading",
            radiator=radiator,
            value=value,
            time=local(2026, 2, 1).isoformat(),
        )
    before = {
        period: cost(home.hass, "home", period)
        for period in ("previous_period", "this_period", "last_month")
    }
    assert before["previous_period"] == (
        "225.6",
        "provisional",
    )  # 2820 rated units x 0.08, no base share
    write_applied(
        home.hass, "costs.yaml", with_factors(config_data(prices=prices, bills=[BILL_2025]))
    )
    await call(home.hass, "reload")
    # Their start-up work again: a test that ends before it leaves its question to the recorder's
    # database in memory, which is gone by then ("no such table").
    await home.hass.async_block_till_done(wait_background_tasks=True)
    assert cost(home.hass, "home", "previous_period") == ("354.96", "billed")
    # January 2026 stays at the metering company's price; only its base share, unknown before,
    # now comes from the bill of 2025, provisionally.
    january = home.state("sensor.cave_costs_home_cost_last_month")
    consumption = [
        p for p in january.attributes["parts"] if p["source"].startswith("the price from")
    ]
    assert consumption == [
        {
            "source": "the price from the metering company",
            "kind": "provisional",
            "euros": round((270 * 1.2 + 130 * 0.8 + 80 * 0.5) * 0.085, 2),
        }
    ]
    assert before["last_month"][1] == "provisional"
