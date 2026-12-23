"""The two counters, the estimate and the calculator on the home of work package 18 (work package
28, concept section 15.7): the real ``cave_heating`` drives the three FRITZ!Smart Thermo 302
through the fake FRITZ!Box, and ``cave_costs`` reads its contracts beside it. Every figure is
invented (concept section 15.10).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

import pytest
from homeassistant.core import Event, callback
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

from custom_components.cave_costs.const import DOMAIN
from custom_components.cave_costs.counters import hour_key
from custom_components.cave_costs.runtime import CostsRuntime
from tests.cave_costs import seasons
from tests.cave_costs.rig import call, write_applied
from tests.cave_costs.synthetic import config_data, with_factors
from tests.devices.rig import MIN
from tests.fritz_home.rig import BATHROOM, COMFORT, ECO, LIVING, ROOMS, FritzHome

NOTHING: dict[str, list[tuple[str, object]]] = {room.id: [] for room in ROOMS}
JANUARY_MEAN = 0.9  # the table's long-term mean of January (DWD 1991 to 2020)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Let the tests load the integrations in this repository."""


def local(year: int, month: int, day: int, hour: int = 10, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=dt_util.get_default_time_zone())


async def start(home: FritzHome, costs: dict[str, Any], *, at: datetime) -> None:
    home.freezer.move_to(at - timedelta(hours=1))
    await home.start_home(at=(at.hour, at.minute))
    await home.settle()
    await home.hass.async_add_executor_job(write_applied, home.hass, "costs.yaml", costs)
    assert await async_setup_component(home.hass, DOMAIN, {DOMAIN: None})
    await home.hass.async_block_till_done()


def runtime(home: FritzHome) -> CostsRuntime:
    found: CostsRuntime = home.hass.config_entries.async_entries(DOMAIN)[0].runtime_data
    return found


def record(home: FritzHome, room: str, hour: datetime) -> tuple[float, float]:
    found = runtime(home).counters.hours[room][hour_key(hour)]
    return found.degree_hours, found.on


async def test_the_counters_follow_the_heating_across_a_restart(home: FritzHome) -> None:
    """From 07:30 to 09:30 in January: the living room is at comfort from 08:00 to 09:00 (its
    schedule) and at eco otherwise, the bathroom at eco throughout. Each hour counts the target
    minus the table's January mean while the radiators are wanted on, and a restart at 08:30
    neither loses nor double-counts any of it."""
    await start(home, with_factors(config_data()), at=local(2026, 1, 12, 7, 30))
    await home.advance(60 * MIN)
    entry = home.hass.config_entries.async_entries(DOMAIN)[0]
    assert await home.hass.config_entries.async_reload(entry.entry_id)
    await home.hass.async_block_till_done()
    await home.advance(60 * MIN)
    eight = local(2026, 1, 12, 8)
    assert record(home, LIVING.id, eight) == (
        pytest.approx(COMFORT - JANUARY_MEAN, abs=0.05),
        pytest.approx(1.0, abs=0.01),
    )
    assert record(home, BATHROOM.id, eight) == (
        pytest.approx(ECO - JANUARY_MEAN, abs=0.05),
        pytest.approx(1.0, abs=0.01),
    )
    nine = local(2026, 1, 12, 9)
    until = runtime(home).counters.until
    assert until is not None
    since_nine = (until - nine) / timedelta(hours=1)
    assert 0 < since_nine < 1
    assert record(home, LIVING.id, nine)[0] == pytest.approx(
        (ECO - JANUARY_MEAN) * since_nine, abs=0.05
    )
    # The sensors show the totals at the last full hour (09:00), with long-term statistics.
    degree_hours = home.state(f"sensor.cave_costs_{LIVING.id}_degree_hours")
    assert degree_hours.attributes["state_class"] == "total_increasing"
    counters = runtime(home).counters
    before_nine = sum(
        found.degree_hours
        for key, found in counters.hours[LIVING.id].items()
        if key < hour_key(nine)
    )
    assert float(degree_hours.state) == pytest.approx(before_nine, abs=0.01)
    bathroom_on = sum(
        found.on for key, found in counters.hours[BATHROOM.id].items() if key < hour_key(nine)
    )
    assert 1.0 < bathroom_on <= 1.5
    assert float(home.state(f"sensor.cave_costs_{BATHROOM.id}_heating_hours").state) == (
        pytest.approx(bathroom_on, abs=0.01)
    )


async def test_the_calculator_answers_and_the_heating_receives_nothing(home: FritzHome) -> None:
    """Rule K1: a calculation, through the service and through the view's helpers and button,
    calls no service of the heating and sends no thermostat anything."""
    season = seasons.winter()
    costs = with_factors(config_data())
    costs["prices"] = [{"from": "2025-07-01", "price_per_unit": "0.09", "source": "landlord"}]
    await start(home, costs, at=local(2026, 5, 2, 10))
    for instant in seasons.monthly(season):
        await call(
            home.hass,
            "record_reading",
            radiator="living_window",
            value=season.display(instant, seasons.OFFSET),
            time=instant.isoformat(),
        )
    # The counters of the season, as if they had run all winter.
    found = runtime(home)
    found.counters = seasons.count(season, seasons.table_outdoor(found.config))  # type: ignore[arg-type]
    found.refresh()

    calls: list[Event[Any]] = []
    home.hass.bus.async_listen("call_service", callback(lambda event: calls.append(event)))
    home.mark_sent()
    answer = await call(
        home.hass,
        "calculate",
        change="comfort_temperature",
        amount=-1,
        room=LIVING.id,
        **{"from": "2025-10-01", "to": "2026-04-30"},
    )
    assert answer["status"] == "answered", answer["missing"]
    assert answer["units"] < 0
    assert answer["euros_kind"] == "provisional"
    shown = home.state("sensor.cave_costs_calculator")
    assert float(shown.state) == answer["percent"]
    assert shown.attributes["caveats"][0].startswith("The outdoor temperature is the table's")

    # The same through the view: room, change, amount, period, then the button.
    for domain, service, data in (
        (
            "select",
            "select_option",
            {"entity_id": "select.cave_costs_calculator_room", "option": "Wohnzimmer"},
        ),
        (
            "select",
            "select_option",
            {"entity_id": "select.cave_costs_calculator_change", "option": "eco_temperature"},
        ),
        ("number", "set_value", {"entity_id": "number.cave_costs_calculator_amount", "value": -2}),
        (
            "date",
            "set_value",
            {"entity_id": "date.cave_costs_calculator_from", "date": "2025-10-01"},
        ),
        ("date", "set_value", {"entity_id": "date.cave_costs_calculator_to", "date": "2026-04-30"}),
        ("button", "press", {"entity_id": "button.cave_costs_calculate"}),
    ):
        await home.hass.services.async_call(domain, service, data, blocking=True)
    await home.advance(5 * MIN)
    shown = home.state("sensor.cave_costs_calculator")
    assert shown.attributes["change"] == "eco_temperature"
    assert shown.attributes["amount"] == -2
    assert shown.attributes["status"] == "answered"

    assert home.sent_everywhere() == NOTHING
    # Every call is the costs' own service or one of their own helpers, none the heating's.
    for event in calls:
        targets = event.data.get("service_data", {}).get("entity_id", [])
        targets = [targets] if isinstance(targets, str) else list(targets)
        assert all(".cave_costs_" in target for target in targets), event.data
    assert {event.data["domain"] for event in calls} == {
        DOMAIN,
        "select",
        "number",
        "date",
        "button",
    }


async def test_the_days_and_weeks_are_estimated_and_say_so(home: FritzHome) -> None:
    season = seasons.winter()
    costs = with_factors(config_data())
    costs["prices"] = [{"from": "2025-07-01", "price_per_unit": "0.09", "source": "landlord"}]
    await start(home, costs, at=local(2026, 4, 20, 10))
    for instant in seasons.monthly(season):
        if instant < local(2026, 4, 20):
            await call(
                home.hass,
                "record_reading",
                radiator="living_window",
                value=season.display(instant, seasons.OFFSET),
                time=instant.isoformat(),
            )
    found = runtime(home)
    found.counters = seasons.count(
        season, seasons.table_outdoor(found.config), until=dt_util.utcnow()
    )  # type: ignore[arg-type]
    found.refresh()
    units = home.state("sensor.cave_costs_living_room_units_yesterday")
    assert units.attributes["kind"] == "estimated"
    assert units.attributes["how"] == [
        "after the last reading: the allocator's factor times the degree-hours"
    ]
    assert float(units.state) > 0
    cost = home.state("sensor.cave_costs_living_room_cost_yesterday")
    assert cost.attributes["kind"] == "estimated"
    assert units.attributes["basis"] == "rated"
    assert float(cost.state) == pytest.approx(float(units.state) * 0.09, abs=0.01)
    week = home.state("sensor.cave_costs_living_room_units_last_week")
    assert week.attributes["period"] == "2026-04-13 to 2026-04-19"
    days = home.state("sensor.cave_costs_living_room_units_today").attributes["days"]
    assert days[0]["day"] == "2026-04-20"
    assert date.fromisoformat(days[-1]["day"]) == date(2026, 4, 7)
    # The flat as a whole: the other two radiators have no readings, so no figure, and why.
    flat = home.state("sensor.cave_costs_home_units_yesterday")
    assert flat.state == "unknown"
    assert "Schlafzimmer has no readings yet" in flat.attributes["missing"]
