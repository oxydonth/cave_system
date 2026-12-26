"""The holiday in words in the home's section, rendered by Home Assistant's own template engine,
strictly, as the markdown card does.

``sensor.cave_holiday`` is set by hand here with the attributes concept section 5.11 gives it
(H6): ``source``, and ``start``, ``end``, ``warmup_from`` and ``warmup_until`` as ISO 8601 times in
UTC, as the integration writes them, or none. Every date is synthetic.
"""

from pathlib import Path
from typing import Any

import pytest
import yaml
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import Template

from tests.tools.parts import home_cards
from tools.render_dashboard import HOLIDAY_SENSOR, build_dashboard, holiday_template, parse_home

GOLDEN = Path(__file__).parents[1] / "golden" / "all_optional" / "heating.yaml"
# 12:00 on 9 January and 15:00 on 11 January 2030 in Berlin, written in UTC.
TIMES = {
    "start": "2030-01-09T11:00:00+00:00",
    "end": "2030-01-11T14:00:00+00:00",
    "warmup_from": "2030-01-11T07:00:00+00:00",
    "warmup_until": "2030-01-11T16:00:00+00:00",
}


def _template(presence: bool = True, preheat: bool = False) -> str:
    data = yaml.safe_load(GOLDEN.read_text(encoding="utf-8"))
    if not presence:
        data.pop("presence")
    if preheat:
        data["preheat"] = {}
    for card in home_cards(build_dashboard(parse_home({**data, "holiday": {}}))):
        if card["type"] == "markdown" and card.get("entity_id") == [HOLIDAY_SENSOR]:
            return str(card["content"])
    raise AssertionError("no holiday text in the home's section")


def _render(hass: HomeAssistant, presence: bool = True, preheat: bool = False) -> list[str]:
    text = Template(_template(presence, preheat), hass).async_render(
        parse_result=False, strict=True
    )
    return [line for line in str(text).splitlines() if line.strip()]


@pytest.fixture(autouse=True)
async def berlin(hass: HomeAssistant) -> None:
    """The home's time zone, so that a time is shown as the clock on the wall reads it."""
    await hass.config.async_set_time_zone("Europe/Berlin")


def _holiday(hass: HomeAssistant, state: str, **attributes: Any) -> None:
    hass.states.async_set(
        HOLIDAY_SENSOR,
        state,
        {"source": "dashboard", **TIMES, "device_class": "enum", **attributes},
    )


async def test_before_the_integration_has_loaded(hass: HomeAssistant) -> None:
    assert _render(hass) == ["The holiday is not available."]
    hass.states.async_set(HOLIDAY_SENSOR, STATE_UNAVAILABLE)
    assert _render(hass) == ["The holiday is not available."]


async def test_no_holiday(hass: HomeAssistant) -> None:
    hass.states.async_set(
        HOLIDAY_SENSOR, "off", {"source": None, **dict.fromkeys(TIMES), "device_class": "enum"}
    )
    assert _render(hass) == ["No holiday is set or planned."]


async def test_planned_from_the_calendar_in_local_time(hass: HomeAssistant) -> None:
    _holiday(hass, "planned", source="calendar")
    assert _render(hass) == [
        "**Planned** from 12:00 on 9 January to 15:00 on 11 January.",
        "The warm-up for the return begins at 08:00 on 11 January.",
        "From the calendar.",
    ]


@pytest.mark.parametrize("state", ["planned", "holiday"])
async def test_with_the_pre_heat_the_warmup_may_begin_earlier(
    hass: HomeAssistant, state: str
) -> None:
    """H3: rooms that have cooled far begin it before the lead, so the time is the latest one."""
    _holiday(hass, state)
    assert _render(hass, preheat=True)[1] == (
        "The warm-up for the return begins at 08:00 on 11 January at the latest."
    )
    assert _render(hass)[1] == "The warm-up for the return begins at 08:00 on 11 January."


async def test_on_holiday_without_a_warmup(hass: HomeAssistant) -> None:
    _holiday(hass, "holiday", warmup_from=None, warmup_until=None)
    assert _render(hass) == [
        "**On holiday** until 15:00 on 11 January.",
        "No warm-up: the holiday temperature holds until the end.",
        "Set on this dashboard.",
    ]


async def test_the_warmup_with_and_without_presence(hass: HomeAssistant) -> None:
    _holiday(hass, "warmup")
    assert _render(hass) == [
        "**Warming up for the return** until someone is home, at the latest until 17:00 on "
        "11 January.",
        "Set on this dashboard.",
    ]
    assert _render(hass, presence=False)[0] == (
        "**Warming up for the return** until 17:00 on 11 January."
    )


@pytest.mark.parametrize(
    ("guest", "start", "said"),
    [
        ("on", "2020-01-09T11:00:00+00:00", True),
        ("off", "2020-01-09T11:00:00+00:00", False),
        ("on", "2099-01-09T11:00:00+00:00", False),
    ],
)
async def test_a_holiday_that_waits_for_guest_mode_says_so(
    hass: HomeAssistant, guest: str, start: str, said: bool
) -> None:
    """Work package 103, G6: only a holiday that has begun waits."""
    helper = "input_boolean.guest_mode"
    hass.states.async_set(helper, guest)
    _holiday(hass, "planned", start=start)
    text = Template(holiday_template(True, helper), hass).async_render(
        parse_result=False, strict=True
    )
    assert ("The holiday begins when guest mode is switched off." in str(text)) is said
