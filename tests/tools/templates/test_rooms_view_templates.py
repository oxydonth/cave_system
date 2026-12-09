"""The rooms view's banner and week plan, rendered by Home Assistant's own template engine.

The banner reads the rooms' problem sensors as the maintenance view does and the notification
package's attention sensors; the week plan reads the reason sensors' attribute ``week`` (concept
section 5.2). Both are rendered here as the markdown card renders them (``strict``).
"""

from pathlib import Path
from typing import Any

import yaml
from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import Template

from tools.render_dashboard import render_file

GOLDEN = Path(__file__).parents[1] / "golden"
WORKDAYS = ["06:00-08:00", "17:00-22:00"]
WEEK = {
    "monday": WORKDAYS,
    "tuesday": WORKDAYS,
    "wednesday": WORKDAYS,
    "thursday": WORKDAYS,
    "friday": WORKDAYS,
    "saturday": ["08:00-24:00"],
    "sunday": [],
}

#: The en dash between days and between times.
EN = "\u2013"


def _rooms_view(home: str) -> dict[str, Any]:
    dashboard = yaml.safe_load(render_file(GOLDEN / home / "heating.yaml"))
    view: dict[str, Any] = dashboard["views"][0]
    assert view["path"] == "rooms"
    return view


def _banner(home: str) -> dict[str, Any]:
    card: dict[str, Any] = _rooms_view(home)["sections"][0]["cards"][0]
    assert card["show_empty"] is False
    return card


def _week(home: str) -> dict[str, Any]:
    (card,) = (
        card
        for section in _rooms_view(home)["sections"]
        for card in section["cards"]
        if card["type"] == "markdown" and "'week'" in card["content"]
    )
    return card


def _render(hass: HomeAssistant, card: dict[str, Any]) -> list[str]:
    text = Template(card["content"], hass).async_render(parse_result=False, strict=True)
    return [line for line in str(text).splitlines() if line.strip()]


def _problems_off(hass: HomeAssistant) -> None:
    for room in ("living_room", "bedroom", "bathroom", "hall"):
        hass.states.async_set(f"binary_sensor.cave_{room}_problem", "off")


async def test_the_banner_is_empty_while_nothing_needs_attention(hass: HomeAssistant) -> None:
    """Empty content and `show_empty: false`: the card is not there at all."""
    _problems_off(hass)
    hass.states.async_set("sensor.cave_attention_battery", "0", {"entries": {}})
    hass.states.async_set("sensor.cave_attention_unavailable", "0", {"entries": {}})

    assert _render(hass, _banner("demo_home")) == []


async def test_the_banner_is_empty_without_the_notification_packages_sensors(
    hass: HomeAssistant,
) -> None:
    _problems_off(hass)

    assert _render(hass, _banner("demo_home")) == []


async def test_the_banner_lists_a_rooms_problem_a_low_battery_and_a_silent_device(
    hass: HomeAssistant,
) -> None:
    _problems_off(hass)
    hass.states.async_set(
        "binary_sensor.cave_living_room_problem",
        "on",
        {"messages": ["climate.wohnzimmer_heizung_tuer is unavailable"], "thermostats": {}},
    )
    hass.states.async_set("binary_sensor.cave_bathroom_problem", "unavailable")
    hass.states.async_set(
        "sensor.cave_attention_battery",
        "1",
        {"entries": {"sensor.bad_battery": "Bad Battery is at 12 %"}},
    )
    hass.states.async_set(
        "sensor.cave_attention_unavailable",
        "1",
        {"entries": {"abc": "Flur Heizung has been unavailable for more than 60 minutes"}},
    )

    lines = _render(hass, _banner("demo_home"))

    assert lines == [
        '<ha-alert alert-type="warning" title="Needs attention">',
        "- **Wohnzimmer**: climate.wohnzimmer_heizung_tuer is unavailable",
        "- **Bad**: unavailable",
        "- Bad Battery is at 12 %",
        "- Flur Heizung has been unavailable for more than 60 minutes",
        "Tap here for the maintenance view.",
        "</ha-alert>",
    ]


async def test_a_problem_without_messages_still_says_the_room_needs_attention(
    hass: HomeAssistant,
) -> None:
    _problems_off(hass)
    hass.states.async_set("binary_sensor.cave_bedroom_problem", "on")

    lines = _render(hass, _banner("demo_home"))

    assert "- **Schlafzimmer**: needs attention" in lines


async def test_the_week_plan_puts_days_with_the_same_times_on_one_line(
    hass: HomeAssistant,
) -> None:
    hass.states.async_set("sensor.cave_living_room_reason", "comfort", {"week": WEEK})
    hass.states.async_set(
        "sensor.cave_bedroom_reason",
        "eco",
        {"week": {**WEEK, "wednesday": [], "sunday": ["08:00-24:00"]}},
    )
    hass.states.async_set("sensor.cave_bathroom_reason", "eco", {"week": None})

    lines = _render(hass, _week("costs"))

    assert lines[: lines.index("**Bad**")] == [
        "**Wohnzimmer**",
        f"- Mon{EN}Fri: 06:00{EN}08:00, 17:00{EN}22:00",
        f"- Sat: 08:00{EN}24:00",
        "- Sun: eco all day",
        "**Schlafzimmer**",
        f"- Mon{EN}Tue: 06:00{EN}08:00, 17:00{EN}22:00",
        "- Wed: eco all day",
        f"- Thu{EN}Fri: 06:00{EN}08:00, 17:00{EN}22:00",
        f"- Sat{EN}Sun: 08:00{EN}24:00",
    ]
    assert lines[lines.index("**Bad**") + 1] == "Not known: the schedule helper cannot be read."


async def test_a_room_whose_sensor_does_not_exist_yet_is_not_known(hass: HomeAssistant) -> None:
    lines = _render(hass, _week("costs"))

    assert lines.count("Not known: the schedule helper cannot be read.") == 3


async def test_each_rooms_list_ends_before_the_next_rooms_name(hass: HomeAssistant) -> None:
    """A blank line after each list, or Markdown reads the next name as part of the last day."""
    hass.states.async_set("sensor.cave_living_room_reason", "comfort", {"week": WEEK})
    hass.states.async_set("sensor.cave_bedroom_reason", "comfort", {"week": WEEK})
    text = str(
        Template(_week("costs")["content"], hass).async_render(parse_result=False, strict=True)
    )

    assert "- Sun: eco all day\n\n**Schlafzimmer**" in text
    # The note is a paragraph of its own after the last room, with the link to the helpers.
    assert text.rstrip().endswith(
        "\n\nComfort in these times, eco outside them. Change them in the room's schedule "
        "helper\nunder [Settings → Devices & services → Helpers](/config/helpers)."
    )
