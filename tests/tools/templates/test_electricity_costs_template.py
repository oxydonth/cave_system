"""The costs view's section "Electricity" (work package 77), rendered strictly by Home
Assistant's template engine against states as ``cave_costs`` shows them."""

from __future__ import annotations

from html.parser import HTMLParser
from typing import Any

import pytest
import yaml
from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import Template

from custom_components.cave_costs.cooling import COOLING_PERIODS
from tests.cave_costs.rig import HEATING, plain
from tests.cave_costs.synthetic import config_data
from tools.render_dashboard import Loaded, build_dashboard, parse_costs, parse_home, render

DEVICES = [
    {"id": "lamp", "name": "Leselampe", "energy": "sensor.lamp_energy", "max_power": 40},
    {"id": "dryer", "name": "Trockner", "energy": "sensor.dryer_energy", "max_power": 3000},
]


def _section(devices: list[dict[str, Any]] = DEVICES) -> dict[str, Any]:
    home = parse_home(HEATING)
    data = yaml.safe_load(yaml.safe_dump(plain(config_data(electricity={"devices": devices}))))
    dashboard = yaml.safe_load(render(build_dashboard(home, Loaded(costs=parse_costs(data, home)))))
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


def _render(hass: HomeAssistant, devices: list[dict[str, Any]] = DEVICES) -> str:
    card = _section(devices)["cards"][1]
    return str(Template(card["content"], hass).async_render(strict=True))


class _Tables(HTMLParser):
    """Each table's rows of cells, as the markdown card gets them; ``<br>`` kept in a cell."""

    def __init__(self) -> None:
        super().__init__()
        self.tables: list[list[list[str]]] = []
        self.inside = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "table":
            self.tables.append([])
        elif tag == "tr":
            self.tables[-1].append([])
        elif tag in ("th", "td"):
            self.tables[-1][-1].append("")
            self.inside = True
        elif tag == "br" and self.inside:
            self.tables[-1][-1][-1] += "<br>"

    def handle_endtag(self, tag: str) -> None:
        if tag in ("th", "td"):
            self.inside = False

    def handle_data(self, data: str) -> None:
        if self.inside:
            self.tables[-1][-1][-1] += data


def _tables(text: str) -> list[list[list[str]]]:
    parser = _Tables()
    parser.feed(text)
    return parser.tables


def _rows(text: str) -> list[list[str]]:
    """Each device's name with its cells of both tables."""
    first, second = (
        [[name, *cells] for [name], cells in zip(table[1::2], table[2::2], strict=True)]
        for table in _tables(text)
    )
    assert [row[0] for row in first] == [row[0] for row in second]
    return [[*early, *late[1:]] for early, late in zip(first, second, strict=True)]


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
    assert [row[0] for row in rows] == [*order, "Measured devices"]
    assert all(len(row) == 7 for row in rows)


async def test_the_cells_and_what_is_left_out_is_said(hass: HomeAssistant) -> None:
    # One device has an unpriced hour: it and the sum have no euros, the other has its own.
    why = "no electricity price covers 3 hour(s) with energy, 2026-03-15"
    _set(hass, "lamp", 0.5, None, not_priced=why)
    _set(hass, "dryer", 0.8, 0.29)
    _set(hass, "home", 1.3, None, not_priced=why)
    text = _render(hass)
    rows = {row[0]: row[1:] for row in _rows(text)}
    # number and unit stay together, kWh and euros each on a line of the cell
    assert rows["Trockner"] == ["0.8\u00a0kWh<br>0.29\u00a0€"] * 6
    assert rows["Leselampe"] == ["0.5\u00a0kWh"] * 6
    assert f"No euros: {why}." in text
    assert "basic charge of the electricity contract" in text
    assert "cooling, which is counted on its own" in text
    assert "not the flat's electricity" in text
    assert "*Read*" in text


async def test_three_periods_to_a_table_so_that_a_phone_shows_them(hass: HomeAssistant) -> None:
    _set(hass, "lamp", 0.5, None)
    _set(hass, "dryer", 0.8, 0.29)
    _set(hass, "home", 1.3, None)
    first, second = _tables(_render(hass))
    assert first[0] == ["Today", "Yesterday", "This month"]
    assert second[0] == ["Last month", "This year", "Last year"]


async def test_a_period_without_a_counted_hour_is_a_dash_and_keeps_the_order_by_euros(
    hass: HomeAssistant,
) -> None:
    _set(hass, "lamp", 9.0, 1.0)
    _set(hass, "dryer", 2.0, 3.0)
    _set(hass, "home", 11.0, 4.0)
    _set(hass, "new", 0.0, None)
    for period in COOLING_PERIODS:
        hass.states.async_set(f"sensor.cave_costs_new_electricity_{period}", "unknown")
    devices = [*DEVICES, {**DEVICES[0], "id": "new", "name": "Neu", "energy": "sensor.new"}]
    rows = _rows(_render(hass, devices))
    assert [row[0] for row in rows] == ["Trockner", "Leselampe", "Neu", "Measured devices"]
    assert rows[2][1:] == ["-"] * 6


async def test_a_held_hour_is_written_as_a_date(hass: HomeAssistant) -> None:
    held = ["2026-03-15 07:00", "2026-03-16 18:00"]
    _set(hass, "lamp", 0.5, None)
    _set(hass, "dryer", 0.8, None)
    _set(hass, "home", 1.3, None, held=held)
    assert "see the problem): 15 March 2026, 07:00; 16 March 2026, 18:00." in _render(hass)


async def test_a_name_is_shown_as_it_is_written_and_never_as_markup(hass: HomeAssistant) -> None:
    _set(hass, "lamp", 0.5, None)
    _set(hass, "dryer", 0.8, None)
    _set(hass, "home", 1.3, None)
    devices = [{**DEVICES[0], "name": "<b>A|B</b> *neu*"}, DEVICES[1]]
    text = _render(hass, devices)
    assert "<b>A|B</b>" not in text
    assert "<b>A|B</b> *neu*" in [row[0] for row in _rows(text)]


@pytest.mark.parametrize("name", ["LATERNE", "EARLIER DEVICES"])
async def test_a_name_that_holds_a_word_of_the_template_is_shown(
    hass: HomeAssistant, name: str
) -> None:
    devices = [{**DEVICES[0], "name": name}, DEVICES[1]]
    assert name in [row[0] for row in _rows(_render(hass, devices))]
