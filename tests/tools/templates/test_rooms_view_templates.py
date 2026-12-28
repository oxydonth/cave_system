"""The rooms view's banner and week plan, rendered by Home Assistant's own template engine.

The banner reads the rooms' problem sensors as the maintenance view does and the notification
package's attention sensors; the week plan reads the reason sensors' attribute ``week`` (concept
section 5.2). Both are rendered here as the markdown card renders them (``strict``).
"""

from pathlib import Path
from typing import Any

import pytest
import yaml
from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import Template

from tools.render_dashboard import (
    ATTENTION_AUTOMATION,
    build_dashboard,
    parse_home,
    render_file,
)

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
    """The week plan, on "More" (work package 68)."""
    dashboard = yaml.safe_load(render_file(GOLDEN / home / "heating.yaml"))
    (more,) = (view for view in dashboard["views"] if view["path"] == "more")
    (card,) = (
        card
        for section in more["sections"]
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


def _attention(hass: HomeAssistant, automation: str) -> None:
    """A low battery and a silent device in the attention sensors, their automation as given."""
    hass.states.async_set(ATTENTION_AUTOMATION, automation)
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


async def test_the_banner_lists_a_rooms_problem_a_low_battery_and_a_silent_device(
    hass: HomeAssistant,
) -> None:
    _problems_off(hass)
    hass.states.async_set(
        "climate.wohnzimmer_heizung_tuer", "unavailable", {"friendly_name": "Heizung Tür"}
    )
    hass.states.async_set(
        "binary_sensor.cave_living_room_problem",
        "on",
        {"messages": ["climate.wohnzimmer_heizung_tuer is unavailable"], "thermostats": {}},
    )
    hass.states.async_set("binary_sensor.cave_bathroom_problem", "unavailable")
    _attention(hass, "on")

    lines = _render(hass, _banner("demo_home"))

    assert lines == [
        '<ha-alert alert-type="warning" title="Needs attention">',
        "- **Wohnzimmer**: Heizung Tür is unavailable",
        "- **Bad**: unavailable",
        "- Bad Battery is at 12 \\%",
        "- Flur Heizung has been unavailable for more than 60 minutes",
        "Tap here for the maintenance view.",
        "</ha-alert>",
    ]


async def test_the_banner_leaves_out_the_attention_sensors_while_their_automation_is_off(
    hass: HomeAssistant,
) -> None:
    """Off, the automation no longer updates them: their entries may be long out of date."""
    _problems_off(hass)
    _attention(hass, "off")
    assert _render(hass, _banner("demo_home")) == []

    # The rooms' problems are the integration's own, and are shown all the same.
    hass.states.async_set("binary_sensor.cave_bedroom_problem", "on")
    lines = _render(hass, _banner("demo_home"))
    assert lines[1:-2] == ["- **Schlafzimmer**: needs attention"]


async def test_each_entity_in_a_message_is_shown_by_its_name(hass: HomeAssistant) -> None:
    """The longer ID first, so that `climate.trv_2` does not become "Heizung_2"; an entity
    without a name, or one Home Assistant does not know, keeps its ID."""
    _problems_off(hass)
    hass.states.async_set("climate.trv", "unavailable", {"friendly_name": "Heizung"})
    hass.states.async_set("climate.trv_2", "unavailable", {"friendly_name": "Heizung Fenster"})
    hass.states.async_set("sensor.no_name", "1")
    message = (
        "climate.trv is unavailable; climate.trv_2 is unavailable; "
        "sensor.no_name and switch.gone are late; climate.trv again; 18.5 °C stays"
    )
    hass.states.async_set("binary_sensor.cave_living_room_problem", "on", {"messages": [message]})

    lines = _render(hass, _banner("demo_home"))

    assert lines[1] == (
        "- **Wohnzimmer**: Heizung is unavailable\\; Heizung Fenster is unavailable\\; "
        "sensor\\.no\\_name and switch\\.gone are late\\; Heizung again\\; 18\\.5 °C stays"
    )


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
    # The note is paragraphs of their own after the last room, with the link to the helpers.
    assert text.rstrip().endswith(
        "\n\nComfort in these times, eco outside them.\n\nChange them in the room's schedule "
        "helper: [Settings → Devices & services → Helpers](/config/helpers)."
    )


TODAY, TOMORROW = "switch.cave_day_off_today", "switch.cave_day_off_tomorrow"


@pytest.mark.parametrize(
    ("today", "tomorrow", "said"),
    [
        ((False, False), (False, False), []),
        ((None, False), (None, False), []),
        # A public holiday at the weekend, on which nothing changes.
        ((True, False), (True, False), []),
        ((True, True), (False, False), ["**Today** is a public holiday: "]),
        ((False, True), (None, True), ["**Today** is a day off: ", "**Tomorrow** is a day off: "]),
        ((False, False), (True, True), ["**Tomorrow** is a public holiday: "]),
    ],
)
async def test_the_week_plan_says_first_which_day_follows_the_sunday(
    hass: HomeAssistant,
    today: tuple[bool | None, bool],
    tomorrow: tuple[bool | None, bool],
    said: list[str],
) -> None:
    """Concept section 5.20; each day off is a paragraph of its own above the first room."""
    data = yaml.safe_load((GOLDEN / "costs" / "heating.yaml").read_text(encoding="utf-8"))
    more = next(
        view
        for view in build_dashboard(parse_home({**data, "days_off": {}}))["views"]
        if view["path"] == "more"
    )
    (card,) = (
        card
        for section in more["sections"]
        for card in section["cards"]
        if card["type"] == "markdown" and "'week'" in card["content"]
    )
    for entity, (public, follows) in ((TODAY, today), (TOMORROW, tomorrow)):
        hass.states.async_set(entity, "off", {"public_holiday": public, "follows_sunday": follows})
    text = str(Template(card["content"], hass).async_render(parse_result=False, strict=True))
    paragraphs = text.strip().split("\n\n")
    expected = [f"{start}the rooms follow their Sunday." for start in said]
    assert paragraphs[: len(expected)] == expected
    assert paragraphs[len(expected)].startswith("**Wohnzimmer**")


async def test_the_week_plan_without_the_switches_says_nothing_of_a_day_off(
    hass: HomeAssistant,
) -> None:
    """The two switches are missing or unavailable: Home Assistant starts."""
    data = yaml.safe_load((GOLDEN / "costs" / "heating.yaml").read_text(encoding="utf-8"))
    views = build_dashboard(parse_home({**data, "days_off": {}}))["views"]
    more = next(view for view in views if view["path"] == "more")
    cards = [card for section in more["sections"] for card in section["cards"]]
    (card,) = (card for card in cards if "'week'" in str(card.get("content")))
    assert _render(hass, card)[0] == "**Wohnzimmer**"
