"""The costs view's templates (concept section 15.8), rendered by Home Assistant's own template
engine against the real ``cave_costs`` with synthetic readings, the way the markdown card
renders them: strictly, so that an attribute the template expects and the entity lacks fails
here instead of showing the template's source in the browser."""

from __future__ import annotations

from typing import Any

import pytest
import yaml
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import Template

from tests.cave_costs import seasons
from tests.cave_costs.rig import HEATING, call, plain, start_costs
from tests.cave_costs.synthetic import BILL_2025, MONTHLY, REFERENCE, at, config_data, with_factors
from tools.render_dashboard import (
    Loaded,
    build_dashboard,
    parse_costs,
    parse_home,
    render,
    speaking,
)


def _cards(costs: dict[str, Any], language: str = "en") -> dict[str, list[dict[str, Any]]]:
    """The markdown cards of the costs view, by the heading of their section."""
    home = parse_home(HEATING)
    data = yaml.safe_load(yaml.safe_dump(plain(costs)))
    with speaking(language):
        dashboard = yaml.safe_load(
            render(build_dashboard(home, Loaded(costs=parse_costs(data, home))))
        )
    (view,) = (view for view in dashboard["views"] if view["path"] == "costs")
    return {
        section["cards"][0]["heading"]: [c for c in section["cards"] if c["type"] == "markdown"]
        for section in view["sections"]
    }


def _render(hass: HomeAssistant, card: dict[str, Any]) -> list[str]:
    text = Template(card["content"], hass).async_render(parse_result=False, strict=True)
    return [line for line in str(text).splitlines() if line.strip()]


@pytest.fixture(autouse=True)
async def clock(freezer: FrozenDateTimeFactory, hass: HomeAssistant) -> FrozenDateTimeFactory:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(at(2026, 2, 3, 12))
    return freezer


async def _readings(hass: HomeAssistant) -> None:
    for radiator, values in MONTHLY.items():
        for (year, month), value in values:
            extra = {"reference_value": REFERENCE[year - 1][radiator]} if month == 1 else {}
            when = at(year, month, 1).isoformat()
            await call(hass, "record_reading", radiator=radiator, value=value, time=when, **extra)
    for radiator, value in (("living_window", 300), ("bedroom_wall", 150), ("bathroom_towel", 90)):
        await call(
            hass, "record_reading", radiator=radiator, value=value, time=at(2026, 2, 1).isoformat()
        )


async def test_every_card_renders_before_the_first_reading(hass: HomeAssistant) -> None:
    costs = config_data()
    await start_costs(hass, costs)
    cards = _cards(costs)
    for heading, markdowns in cards.items():
        for card in markdowns:
            assert _render(hass, card), heading
    assert _render(hass, cards["Bills"][0]) == ["No bill is entered yet."]
    (form,) = _render(hass, cards["Enter a reading"][0])  # one paragraph, one line
    assert form.startswith("Stand at the radiator and note the allocator's **current value**")


async def test_the_cards_show_the_readings_units_euros_and_the_bill(hass: HomeAssistant) -> None:
    costs = with_factors(config_data(bills=[BILL_2025]))
    await start_costs(hass, costs)
    await _readings(hass)
    cards = _cards(costs)

    allocators = _render(hass, cards["Allocators"][0])
    # Units this period count from the end of the reference date, where the display started at 0.
    assert allocators[2] == "| Wohnzimmer Fenster | 300.0 | 2026-02-01 10:00 | 300.0 |"

    units = _render(hass, cards["Units"][0])
    # One line per paragraph: the markdown card turns every line break into one (`breaks`).
    assert units[0] == (
        "**2026-01**, units between the readings that open the month and the next one."
    )
    assert units[3] == "| Flat | 468.0 | - | 301.0 | 55.5 % |"
    assert units[4].startswith("| Wohnzimmer | 324.0 | 69.2 % | 180.0 |")

    euros = _render(hass, cards["Euros"][0])
    assert euros[2].startswith("| Flat |")
    assert "| 354.96 € billed |" in euros[2]
    # While rooms have no areas the base share is a row of its own, so every column adds up.
    table = [line for line in euros if line.startswith("| ") and "€" in line]
    columns = [[float(cell.split(" €")[0]) for cell in row.split("|")[2:5]] for row in table]
    flat, rooms = columns[0], columns[1:]
    for index in range(3):
        assert round(sum(row[index] for row in rooms), 2) == flat[index]
    assert table[-1].startswith("| Base share, flat only |")
    # Each part with its own kind (rule K2).
    assert (
        "**Previous period** for the flat: 246.19 € billed (the bill 2025-01-01 to 2025-12-31); "
        "108.77 € billed (base share, the bill 2025-01-01 to 2025-12-31)."
    ) in euros
    assert euros[-4].startswith("*Billed*: from the bill.")
    assert euros[-1].startswith("*Not priced*: no price")

    bills = _render(hass, cards["Bills"][0])
    assert bills[:2] == [
        "**2025-01-01 to 2025-12-31**: heating 354.96 €, from the readings 354.96 €.",
        "- Wohnzimmer Fenster (90000001): billed 1800.0, read 1800.0",
    ]
    text = " ".join(bills)
    assert "differs" not in text


@pytest.mark.parametrize(
    ("language", "heading", "point"), [("en", "Euros", "."), ("de", "Euro", ",")]
)
async def test_every_amount_of_money_has_two_decimals(
    hass: HomeAssistant, language: str, heading: str, point: str
) -> None:
    costs = config_data()
    for period in ("last_month", "this_period", "previous_period"):
        hass.states.async_set(
            f"sensor.cave_costs_home_cost_{period}",
            "0.0",
            {
                "kind": "billed",
                "base_share_euros": 12.5,
                "parts": [{"euros": 7, "kind": "billed", "source": "the bill"}],
            },
        )

    lines = _render(hass, _cards(costs, language)[heading][0])
    text = "\n".join(lines)

    zero, share, part = (f"{amount} €".replace(".", point) for amount in ("0.00", "12.50", "7.00"))
    assert sum(line.count(zero) for line in lines if line.startswith("|")) == 3
    assert sum(line.count(share) for line in lines if line.startswith("|")) == 3
    assert text.count(part) == 3


@pytest.mark.parametrize(
    ("language", "heading", "point"),
    [("en", "Days and weeks", "."), ("de", "Tage und Wochen", ",")],
)
async def test_the_estimate_prints_money_with_two_decimals(
    hass: HomeAssistant, language: str, heading: str, point: str
) -> None:
    for period in ("today", "yesterday"):
        hass.states.async_set(f"sensor.cave_costs_home_units_{period}", "1.0")
    hass.states.async_set("sensor.cave_costs_home_cost_today", "0.0", {"kind": "rough"})
    hass.states.async_set("sensor.cave_costs_home_cost_yesterday", "12.5", {"kind": "rough"})

    lines = _render(hass, _cards(config_data(), language)[heading][0])

    (flat,) = (line for line in lines if "€" in line and line.startswith("|"))
    assert f", 0{point}00 € " in flat
    assert f", 12{point}50 € " in flat


@pytest.mark.parametrize(
    ("language", "heading", "point"), [("en", "Calculator", "."), ("de", "Rechner", ",")]
)
async def test_the_calculator_prints_money_with_two_decimals(
    hass: HomeAssistant, language: str, heading: str, point: str
) -> None:
    hass.states.async_set(
        "sensor.cave_costs_calculator",
        "unknown",
        {
            "status": "answered",
            "change": "comfort_temperature",
            "amount": -1,
            "unit_of_change": "K",
            "room": "all",
            "period": ["2025-10-01", "2026-01-31"],
            "basis": "kWh",
            "units": 3,
            "units_range": [2, 4],
            "read_units": 100,
            "percent": None,
            "percent_range": None,
            "euros": 7.0,
            "euros_range": [0.0, 12.5],
            "euros_kind": "rough",
            "caveats": [],
        },
    )

    text = " ".join(_render(hass, _cards(config_data(), language)[heading][1]))

    for amount in ("7.00", "0.00", "12.50"):
        assert amount.replace(".", point) in text, amount


async def test_the_weeks_card_explains_itself_and_then_compares(hass: HomeAssistant) -> None:
    costs = config_data()
    await start_costs(hass, costs)
    week = _cards(costs)["Two weeks"][0]
    assert _render(hass, week) == [
        "Choose the first day of each week. The comparison uses the readings taken on that day "
        "and seven days later, entered with the form above."
    ]
    for radiator in ("living_window", "bedroom_wall", "bathroom_towel"):
        for day, value in ((5, 100), (12, 170), (19, 220)):
            await call(
                hass,
                "record_reading",
                radiator=radiator,
                value=value,
                time=at(2026, 1, day, 8).isoformat(),
            )
    for entity, day in (
        ("date.cave_costs_week_a", "2026-01-05"),
        ("date.cave_costs_week_b", "2026-01-12"),
    ):
        await hass.services.async_call(
            "date", "set_value", {"entity_id": entity, "date": day}, blocking=True
        )
    lines = _render(hass, week)
    assert lines[:3] == [
        "Week A from 2026-01-05: **210.0** units.",
        "Week B from 2026-01-12: **150.0** units.",
        "Week B against week A: **-28.6 %**.",
    ]


async def test_the_days_and_the_calculator_render_before_and_after(
    hass: HomeAssistant, clock: FrozenDateTimeFactory
) -> None:
    """Work package 28: the estimate's days and weeks, and the calculator's answer, its refusal
    and its state before the first calculation."""
    clock.move_to(at(2026, 5, 2, 12))
    costs = with_factors(config_data())
    await start_costs(hass, costs)
    cards = _cards(costs)
    days = _render(hass, cards["Days and weeks"][0])
    assert days[2] == "| Flat | - | - | - | - |"
    assert any(
        line.startswith("Not estimated: Wohnzimmer Fenster has no readings yet") for line in days
    )
    calculator = _render(hass, cards["Calculator"][1])
    assert calculator == ["No calculation yet."]
    intro = _render(hass, cards["Calculator"][0])
    assert intro[0].startswith("**What if** the heating had been set differently")

    # A season of the room model for the living room, read monthly, with its counters.
    season = seasons.winter()
    for instant in seasons.monthly(season):
        await call(
            hass,
            "record_reading",
            radiator="living_window",
            value=season.display(instant, seasons.OFFSET),
            time=instant.isoformat(),
        )
    (entry,) = hass.config_entries.async_entries("cave_costs")
    runtime = entry.runtime_data
    runtime.counters = seasons.count(season, seasons.table_outdoor(runtime.config))
    runtime.refresh()
    days = _render(hass, cards["Days and weeks"][0])
    assert days[3].startswith("| Wohnzimmer |")
    assert "units" in days[3]

    await call(hass, "calculate", change="comfort_temperature", amount=-1, room="bedroom")
    refused = _render(hass, cards["Calculator"][1])
    assert refused[0] == "**No answer yet**: not enough readings for this period."
    assert refused[1].startswith("- Schlafzimmer: 0 reading interval(s)")

    await call(
        hass,
        "calculate",
        change="comfort_temperature",
        amount=-1,
        room="living_room",
        **{"from": "2025-10-01", "to": "2026-04-30"},
    )
    answered = _render(hass, cards["Calculator"][1])
    assert answered[0] == (
        "**comfort temperature -1.0 K**, room Wohnzimmer, 2025-10-01 to 2026-04-30:"
    )
    assert " rated units (from " in answered[1]
    assert answered[2].startswith("No euros: no price covers 2025-10-01 to 2026-04-01 (")
    assert answered[3] == "The range covers only the spread of the fit. What the model leaves out:"
    assert answered[4].startswith("- The outdoor temperature is the table's long-term")
