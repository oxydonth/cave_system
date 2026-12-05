"""The insights view's table of the last days (concept section 5.8), rendered by Home Assistant's
own template engine, strictly, as the markdown card does.

The sensors ``sensor.cave_<room>_heat_call_time`` and ``sensor.cave_<room>_window_open_time`` are
set by hand with the attributes concept section 5.2 gives them, their ``days`` made by the
integration's own ``DayFigure``, as the other templates' tests set the sensors they read. A figure
that is not known reads "not known", never 0 (rule I4); one with hours not known has a star.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import yaml
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import Template

from custom_components.cave_heating.insights import DayFigure
from tools.render_dashboard import render_file

GOLDEN = Path(__file__).parents[1] / "golden" / "insights"
HEADER = [
    "| Room | Today | Yesterday | Last 7 days | Windows, last 7 days |",
    "|---|---|---|---|---|",
]
HOUR = 3600.0
DAY = 24 * HOUR


def _card() -> dict[str, Any]:
    dashboard = yaml.safe_load(render_file(GOLDEN / "heating.yaml"))
    (view,) = (view for view in dashboard["views"] if view["path"] == "insights")
    for section in view["sections"]:
        for card in section["cards"]:
            if card["type"] == "markdown" and card.get("entity_id"):
                return dict(card)
    raise AssertionError("no table in the insights view")


def _render(hass: HomeAssistant) -> list[str]:
    text = Template(_card()["content"], hass).async_render(parse_result=False, strict=True)
    return [line for line in str(text).splitlines() if line.strip()]


def _days(*figures: tuple[float, float]) -> list[dict[str, Any]]:
    """Completed days, oldest first, each as (hours counted, hours known) of 24."""
    first = datetime(2026, 11, 23, tzinfo=UTC)
    return [
        DayFigure(
            start=first + timedelta(days=i),
            label=(first + timedelta(days=i)).date().isoformat(),
            on=on * HOUR,
            known=known * HOUR,
            length=DAY,
        ).shown()
        for i, (on, known) in enumerate(figures)
    ]


def _sensor(
    hass: HomeAssistant, entity: str, state: str, unknown: float, days: list[dict[str, Any]]
) -> None:
    hass.states.async_set(
        entity,
        state,
        {
            "unknown_hours": unknown,
            "days": days,
            "state_class": "total",
            "device_class": "duration",
            "unit_of_measurement": "h",
        },
    )


def test_the_card_lists_every_sensor_of_the_table() -> None:
    assert _card()["entity_id"] == [
        "sensor.cave_living_room_heat_call_time",
        "sensor.cave_bedroom_heat_call_time",
        "sensor.cave_bathroom_heat_call_time",
        "sensor.cave_living_room_window_open_time",
        "sensor.cave_bathroom_window_open_time",
    ]


async def test_before_the_integration_has_loaded_nothing_is_known(hass: HomeAssistant) -> None:
    assert _render(hass) == [
        *HEADER,
        "| Wohnzimmer | not known | not known | not known | not known |",
        "| Schlafzimmer | not known | not known | not known | no source |",
        "| Bad | not known | not known | not known | not known |",
    ]


async def test_a_full_week_with_every_hour_known(hass: HomeAssistant) -> None:
    week = _days((2, 24), (3, 24), (1.5, 24), (0, 24), (4, 24), (2.5, 24), (1, 24))
    _sensor(hass, "sensor.cave_living_room_heat_call_time", "1.3", 0.0, week)
    _sensor(hass, "sensor.cave_bedroom_heat_call_time", "0.0", 0.0, _days(*[(0, 24)] * 7))
    _sensor(hass, "sensor.cave_bathroom_heat_call_time", "0.5", 0.0, week)
    _sensor(hass, "sensor.cave_living_room_window_open_time", "0.0", 0.0, _days(*[(0.2, 24)] * 7))
    _sensor(hass, "sensor.cave_bathroom_window_open_time", "0.3", 0.0, _days(*[(0.5, 24)] * 7))

    assert _render(hass) == [
        *HEADER,
        "| Wohnzimmer | 1.3 h | 1.0 h | 14.0 h | 1.4 h |",
        "| Schlafzimmer | 0.0 h | 0.0 h | 0.0 h | no source |",
        "| Bad | 0.5 h | 1.0 h | 14.0 h | 3.5 h |",
    ]


async def test_hours_not_known_are_marked_and_never_counted_as_zero(hass: HomeAssistant) -> None:
    # Yesterday was known for 20 of its 24 hours; the day before, not at all.
    _sensor(
        hass,
        "sensor.cave_living_room_heat_call_time",
        "0.8",
        2.0,
        _days((2, 24), (3, 24), (1, 24), (1, 24), (1, 24), (0, 0), (1.5, 20)),
    )
    # Today and every day so far are not known: the thermostat has been unavailable.
    _sensor(hass, "sensor.cave_bedroom_heat_call_time", "unknown", 6.0, _days((0, 0), (0, 0)))
    # A new installation: two complete days only.
    _sensor(hass, "sensor.cave_bathroom_heat_call_time", "0.0", 0.0, _days((1, 24), (2, 24)))
    hass.states.async_set("sensor.cave_living_room_window_open_time", STATE_UNAVAILABLE)
    _sensor(hass, "sensor.cave_bathroom_window_open_time", "0.0", 0.0, [])

    assert _render(hass) == [
        *HEADER,
        "| Wohnzimmer | 0.8 h\\* | 1.5 h\\* | 9.5 h\\* | not known |",
        "| Schlafzimmer | not known | not known | not known | no source |",
        "| Bad | 0.0 h | 2.0 h | 3.0 h\\* | not known |",
    ]
