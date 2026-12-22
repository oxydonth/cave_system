"""The costs view's section "Electricity" (work package 77), rendered strictly by Home
Assistant's template engine against states as ``cave_costs`` shows them."""

from __future__ import annotations

from typing import Any

import pytest
import yaml
from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import Template

from custom_components.cave_costs.cooling import COOLING_PERIODS
from tests.cave_costs.rig import HEATING, plain
from tests.cave_costs.synthetic import config_data
from tools.render_dashboard import build_dashboard, parse_costs, parse_home, render

DEVICES = [
    {"id": "lamp", "name": "Leselampe", "energy": "sensor.lamp_energy", "max_power": 40},
    {"id": "dryer", "name": "Trockner", "energy": "sensor.dryer_energy", "max_power": 3000},
]


def _section() -> dict[str, Any]:
    home = parse_home(HEATING)
    data = yaml.safe_load(yaml.safe_dump(plain(config_data(electricity={"devices": DEVICES}))))
    dashboard = yaml.safe_load(render(build_dashboard(home, parse_costs(data, home))))
    (view,) = (view for view in dashboard["views"] if view["path"] == "costs")
    (section,) = (s for s in view["sections"] if s["cards"][0]["heading"] == "Electricity")
    return section


def _set(hass: HomeAssistant, scope: str, kwh: float, euros: float | None, **extra: Any) -> None:
    for period in COOLING_PERIODS:
        attributes: dict[str, Any] = {"note": "Counted up to the last full hour.", **extra}
        if euros is not None:
            attributes["euros"] = euros
        hass.states.async_set(
            f"sensor.cave_costs_{scope}_electricity_{period}", str(kwh), attributes
        )


def _render(hass: HomeAssistant) -> str:
    card = _section()["cards"][1]
    return str(Template(card["content"], hass).async_render(strict=True))


def _rows(text: str) -> list[list[str]]:
    return [
        [cell.strip() for cell in line.strip("|").split("|")]
        for line in text.splitlines()
        if line.startswith("|") and not line.startswith("|:")
    ][1:]


@pytest.mark.parametrize(
    ("lamp", "dryer", "order"),
    [
        # by euros, the dearer first, also when it used less
        ((9.0, 1.0), (2.0, 3.0), ["Trockner", "Leselampe"]),
        ((2.0, 3.0), (9.0, 1.0), ["Leselampe", "Trockner"]),
        # without every euro, by kWh
        ((9.0, None), (2.0, 3.0), ["Leselampe", "Trockner"]),
    ],
)
async def test_a_line_per_device_dearest_first_and_their_sum(
    hass: HomeAssistant,
    lamp: tuple[float, float | None],
    dryer: tuple[float, float | None],
    order: list[str],
) -> None:
    _set(hass, "lamp", *lamp)
    _set(hass, "dryer", *dryer)
    _set(hass, "home", 11.0, 4.0 if lamp[1] is not None else None)
    rows = _rows(_render(hass))
    assert [row[0] for row in rows] == [*order, "**Measured devices**"]
    assert all(len(row) == 7 for row in rows)


async def test_the_cells_and_what_is_left_out_is_said(hass: HomeAssistant) -> None:
    _set(hass, "lamp", 0.5, None)
    _set(hass, "dryer", 0.8, 0.29)
    _set(hass, "home", 1.3, None, not_priced="no electricity price covers 3 hour(s)")
    text = _render(hass)
    rows = {row[0]: row[1:] for row in _rows(text)}
    assert rows["Trockner"] == ["0.8 kWh, 0.29 €"] * 6
    assert rows["Leselampe"] == ["0.5 kWh"] * 6
    assert "No euros: no electricity price covers 3 hour(s)." in text
    assert "basic charge of the electricity contract" in text
    assert "cooling, which is counted on its own" in text
    assert "not the flat's electricity" in text
    assert "*Read*" in text
