"""The month card in a browser, with answers made by the integrations' own pure functions from an
invented home (work package 84), so that card and answers are tested together."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

import yaml
from playwright.sync_api import Browser

from custom_components.cave_costs import electricity, report
from custom_components.cave_costs import month as costs_month
from custom_components.cave_costs.cooling import PriceTimeline
from custom_components.cave_costs.month_days import ranges
from custom_components.cave_heating import month as heating_month
from custom_components.cave_heating.book import Book, RoomDay
from custom_components.cave_heating.month_days import day_seconds, midnight
from custom_components.cave_laundry import month as laundry_month
from custom_components.cave_laundry.runs import Run
from tests.cave_costs.synthetic import TZ, at, config_data, load, record, year_of_readings
from tests.cave_costs.test_electricity import DRYER, LAMP, changes
from tests.cave_costs.test_month import ALL, LANDLORD
from tests.e2e import cards_browser as cards
from tools.render_dashboard import month_dashboard, parse_home, speaking

TODAY = date(2026, 3, 10)
MONTH = "2026-02"
HEATING_ROOMS = [
    heating_month.Room(
        "living_room",
        "Living room",
        True,
        temperature="sensor.living",
        humidity="sensor.living_humidity",
        mould=True,
        windows=True,
    ),
    heating_month.Room(
        "bedroom",
        "Bedroom",
        True,
        temperature="sensor.bedroom",
        thermostat=True,
        windows=True,
    ),
]


def _days(first: date, last: date) -> list[date]:
    return [first + timedelta(days=n) for n in range((last - first).days + 1)]


SEASONS = [(date(2025, 2, 1), date(2025, 2, 28)), (date(2026, 1, 1), date(2026, 3, 9))]


def _outdoor(day: date) -> float:
    base = {2025: 0.5, 2026: 2.0}[day.year]
    return round(base + (day.day % 7) * 1.3 - (day.month == 1) * 3.0, 1)


def _book() -> Book:
    book = Book()
    book.names = {"living_room": "Living room", "bedroom": "Bedroom"}
    for first, last in SEASONS:
        for day in _days(first, last):
            seconds = int(day_seconds(day, TZ))
            lines = {}
            for index, room in enumerate(("living_room", "bedroom")):
                heat = int((15 - _outdoor(day)) * (1100 - 300 * index)) + day.day * 40
                lines[room] = RoomDay(
                    heat=max(0, heat),
                    heat_known=seconds,
                    openings_known=seconds,
                    contact=2 if index == 0 else None,
                    guess=None if index == 0 else 1,
                    contact_open=900 if index == 0 else None,
                    contact_known=seconds if index == 0 else None,
                    mould_known=seconds,
                    mould_alarm=1 if index == 0 and day.day in (4, 5) else 0,
                ).line()
            gap = day.year == 2026 and day.month == 2 and day.day in (17, 18)
            book.days[day.isoformat()] = {"run": 3600 if gap else seconds, "rooms": lines}
            if gap:
                for room in lines:
                    lines[room] = RoomDay().line()
    return book


def _rows(first: date, last: date, value: Any) -> list[dict[str, Any]]:
    found = []
    for day in _days(first, last):
        start = midnight(day, TZ)
        mean = value(day)
        for hour in range(int(day_seconds(day, TZ) // 3600)):
            found.append(
                {
                    "start": (start + timedelta(hours=hour)).timestamp(),
                    "mean": mean,
                    "min": mean - 1.5,
                    "max": mean + 2,
                }
            )
    return found


def heating_answer() -> dict[str, Any]:
    spans = ranges(MONTH, TODAY)
    values = {
        "sensor.cave_outdoor_temperature": _outdoor,
        "sensor.living": lambda day: 20.1 + (day.year == 2026) * 0.6,
        "sensor.living_humidity": lambda day: 52.0 - (day.year == 2026) * 4,
        "sensor.bedroom": lambda day: 17.8,
    }
    statistics = {
        key: {
            statistic: [
                row
                for row in _rows(span.first, span.last, value)
                if any(
                    a <= datetime.fromtimestamp(row["start"], TZ).date() <= b for a, b in SEASONS
                )
            ]
            for statistic, value in values.items()
        }
        for key, span in spans.items()
    }
    return heating_month.answer(
        _book(),
        spans,
        TZ,
        today=TODAY,
        rooms=HEATING_ROOMS,
        groups=(),
        outdoor="sensor.cave_outdoor_temperature",
        statistics=statistics,
    )


def costs_answer(language: str = "en") -> dict[str, Any]:
    data = config_data(
        prices=LANDLORD,
        electricity={
            "devices": [DRYER, LAMP],
            "prices": [{"from": "2025-01-01", "price_per_kwh": "0.34"}],
        },
    )
    for radiator in data["radiators"]:
        radiator["ratings"] = [
            {"from": radiator["allocator"]["from"], "scale": "unit", "factor": "1.1"}
        ]
    config = load(data)
    ledger = year_of_readings(config)
    for when, values in ((at(2026, 2, 1), (300, 150, 90)), (at(2026, 3, 1), (540, 270, 160))):
        for radiator, value in zip(ALL, values, strict=True):
            record(ledger, config, radiator, when, value)
    now = at(2026, 3, 10, 12)
    built = report.build(config, ledger, now, TZ)
    settings = config.electricity
    assert settings is not None
    hours = [
        (when, 1.4 if when.month == 2 else 1.1)
        for when in (at(2025, 1, 1, 12) + timedelta(days=n) for n in range(432))
    ]
    lamp = [(when, 0.03) for when, _ in hours]
    measured = electricity.figures(
        settings,
        PriceTimeline([]),
        {
            "dryer": {"sensor.dryer_energy": changes(*hours)},
            "lamp": {"sensor.lamp_energy": changes(*lamp)},
        },
        {},
        TZ,
    )
    found = costs_month.answer(
        config,
        built.chains,
        built.days,
        built.rough,
        measured,
        {},
        ranges(MONTH, TODAY),
        TODAY,
        TZ,
        language,
    )
    found["cooling"] = found["devices_total"]
    return found


def _run(machine: str, day: date, kwh: float | None) -> Run:
    finished = int((midnight(day, TZ) + timedelta(hours=12)).timestamp())
    return Run(machine, finished, 90, kwh, None if kwh is None else round(kwh * 0.34, 2))


def laundry_answer() -> dict[str, Any]:
    runs = [
        _run("washing_machine", day, 0.9)
        for first, last in SEASONS
        for day in _days(first, last)
        if day.day % 3 == 0
    ]
    runs += [
        _run("dryer", day, None if day == date(2026, 2, 8) else 1.8)
        for first, last in SEASONS
        for day in _days(first, last)
        if day.day % 4 == 0
    ]
    return laundry_month.answer(
        {"washing_machine": "Washer", "dryer": "Dryer"},
        runs,
        "2025-01-01",
        ranges(MONTH, TODAY),
        TZ,
    )


HEATING = """
insights: {}
rooms:
  - id: living_room
    name: Living room
    trvs: [{entity: climate.living_radiator}]
  - id: bedroom
    name: Bedroom
    trvs: [{entity: climate.bedroom_radiator}]
"""


def config(language: str = "en", **more: Any) -> dict[str, Any]:
    """The card's configuration as the generator makes it, some keys changed."""
    with speaking(language):
        made = month_dashboard(parse_home(yaml.safe_load(HEATING)), costs=True, laundry=True)
    (card,) = made["views"][0]["cards"]
    return {**card, **more}


def answers(language: str = "en") -> dict[str, Any]:
    return {
        "cave_heating": {"ok": heating_answer()},
        "cave_costs": {"ok": costs_answer(language)},
        "cave_laundry": {"ok": laundry_answer()},
    }


# The stub's service: what each domain answers is in ``window.replies``: {"ok": answer},
# {"error": translation key}, or "never".
REPLIES = """
(() => { const base = window.hass; window.hass = () => ({...base(),
  callService: (d, s, x) => { calls.push([d, s, x]); const r = replies[d];
    return new Promise((ok, no) => { if (r === "never") return;
      setTimeout(() => r.ok ? ok({response: r.ok}) : no({translation_key: r.error}), delay); }); }}); })();
"""  # noqa: E501


def open_month(
    browser: Browser,
    replies: dict[str, Any],
    card_config: dict[str, Any],
    *,
    size: tuple[int, int] = (360, 780),
    language: str = "en",
    clock: bool = False,
) -> cards.Card:
    card = cards.open_card(browser, "month", None, size=size, touch=size[0] < 500)
    if clock:
        card.page.clock.install()
    card.js("r => { window.replies = r; }", replies)
    card.js("l => { window.language = l; }", language)
    card.page.add_script_tag(content=REPLIES)
    card.js("c => mount('cave-month-card', c)", card_config)
    card.page.clock.run_for(100) if clock else card.wait(150)
    return card
