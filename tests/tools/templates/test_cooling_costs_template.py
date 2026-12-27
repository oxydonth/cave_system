"""The costs view's cooling section and the calculator's card for the cooling (work package 29),
rendered strictly by Home Assistant's template engine against the real ``cave_costs``, with the
counter's hourly statistics planted as the recorder compiles them."""

from __future__ import annotations

from typing import Any

import pytest
import yaml
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.recorder import Recorder
from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import Template

from tests.cave_costs.rig import HEATING, call, plain, start_costs, write_applied
from tests.cave_costs.synthetic import at, config_data
from tests.cave_costs.test_cooling_integration import (
    COOLING_YAML,
    ENERGY,
    counter_state,
    plant,
    settle,
)
from tools.render_dashboard import (
    Loaded,
    build_dashboard,
    parse_cooling,
    parse_costs,
    parse_home,
    render,
)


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


def _costs(**cooling: Any) -> dict[str, Any]:
    return config_data(
        cooling={"rooms": [{"room": "bedroom", "energy": ENERGY, "rated_input": "1.5"}], **cooling}
    )


def _cards(costs: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    home = parse_home(HEATING)
    data = yaml.safe_load(yaml.safe_dump(plain(costs)))
    dashboard = yaml.safe_load(
        render(
            build_dashboard(
                home, Loaded(costs=parse_costs(data, home), cooling=parse_cooling(COOLING_YAML))
            )
        )
    )
    (view,) = (view for view in dashboard["views"] if view["path"] == "costs")
    return {
        section["cards"][0]["heading"]: [c for c in section["cards"] if c["type"] == "markdown"]
        for section in view["sections"]
    }


def _render(hass: HomeAssistant, card: dict[str, Any]) -> list[str]:
    text = Template(card["content"], hass).async_render(parse_result=False, strict=True)
    return [line for line in str(text).splitlines() if line.strip()]


async def _start(hass: HomeAssistant, costs: dict[str, Any]) -> None:
    counter_state(hass)
    await hass.async_add_executor_job(write_applied, hass, "cooling.yaml", COOLING_YAML)
    await start_costs(hass, costs)
    await settle(hass)


async def test_the_cooling_section_shows_kwh_and_euros_only_where_priced(
    hass: HomeAssistant,
) -> None:
    await plant(hass, [(at(2026, 8, 2, hour), 100.0 + 0.9 * (hour - 8)) for hour in range(8, 12)])
    await _start(hass, _costs())
    (card,) = _cards(_costs())["Cooling electricity"]
    lines = _render(hass, card)
    assert lines[2] == "| Flat | 2.7 kWh | 0.0 kWh | 2.7 kWh | 0.0 kWh | 2.7 kWh | 0.0 kWh |"
    assert lines[3] == (
        "| Schlafzimmer | 2.7 kWh | 0.0 kWh | 2.7 kWh | 0.0 kWh | 2.7 kWh | 0.0 kWh |"
    )
    assert "No euros: no electricity price is configured" in lines[4]
    assert lines[-1].startswith("*Counted up to the last full hour")
    assert "Unverified: the unit's own energy counter" in lines[-1]


async def test_a_price_adds_the_euros_and_a_held_hour_is_named(hass: HomeAssistant) -> None:
    prices = {"prices": [{"from": "2026-01-01", "price_per_kwh": "0.50"}]}
    sums = [(at(2026, 8, 2, 8), 100.0), (at(2026, 8, 2, 9), 100.9), (at(2026, 8, 2, 10), 150.0)]
    await plant(hass, [*sums, (at(2026, 8, 2, 11), 150.9)])
    await _start(hass, _costs(**prices))
    (card,) = _cards(_costs(**prices))["Cooling electricity"]
    lines = _render(hass, card)
    # Euros with two decimals: 0.90 €, not 0.9 €.
    assert lines[3] == (
        "| Schlafzimmer | 1.8 kWh, 0.90 € | 0.0 kWh, 0.00 € | 1.8 kWh, 0.90 € | 0.0 kWh, 0.00 € |"
        " 1.8 kWh, 0.90 € | 0.0 kWh, 0.00 € |"
    )
    assert lines[4] == "**Held** (not counted, see the problem): 2026-08-02 10:00."
    assert not any(line.startswith("No euros") for line in lines)


async def test_the_calculator_card_says_what_the_cooling_needs(hass: HomeAssistant) -> None:
    await plant(hass, [(at(2026, 8, 2, hour), 100.0 + 0.9 * (hour - 8)) for hour in range(8, 12)])
    await _start(hass, _costs(verified="2026-07-01"))
    await call(hass, "calculate", change="cooling_target", amount=2, room="bedroom")
    calculator = _cards(_costs())["Calculator"]
    assert "For the cooling, choose *cooling target*" in calculator[0]["content"]
    lines = _render(hass, calculator[1])
    assert lines[0] == "**No answer yet**: not enough of the verified counter for this period."
    assert "of verified counter" in lines[1]
