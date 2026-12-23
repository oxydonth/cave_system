"""What the weather warnings' cards say (concept section 22.6), rendered by a real Home Assistant
in both languages."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest
import yaml
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import Template
from markdown_it import MarkdownIt

from custom_components.cave_dwd import events
from custom_components.cave_dwd.reader import Warn, plain_text
from tools import render_dashboard

HOME = render_dashboard.parse_home(
    {
        "version": 1,
        "rooms": [
            {"id": "a", "name": "Room A", "trvs": ["climate.a"]},
            {"id": "b", "name": "Room B", "trvs": ["climate.b"]},
        ],
    }
)
ZONE = ZoneInfo("Europe/Berlin")
ENTITY = "sensor.cave_weather_warnings"
# The last answer of the service, an hour before the tests' now.
NOON_BEFORE = datetime(2030, 7, 1, 11, tzinfo=ZONE)


def at(day: int, hour: int) -> datetime:
    return datetime(2030, 7, day, hour, tzinfo=ZONE)


def item(kind: str, level: int, start: datetime, end: datetime, **more: Any) -> dict[str, Any]:
    return {
        "kind": kind,
        "level": level,
        "advance": False,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "text": "",
    } | more


async def setup(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    warnings: list[dict[str, Any]],
    *,
    state: str = "3",
    service: str = "ok",
    as_of: datetime | None = NOON_BEFORE,
) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(at(1, 12))
    hass.states.async_set(
        ENTITY,
        state,
        {
            "warnings": warnings,
            "lines": lines_of(warnings, at(1, 12)),
            "service": service,
            "as_of": None if as_of is None else as_of.isoformat(),
        },
    )


@contextmanager
def file_in(german: bool) -> Iterator[None]:
    """The templates of a file in one language, as the generator makes them."""
    with render_dashboard.speaking("de" if german else "en"):
        yield


def lines_of(warnings: list[dict[str, Any]], now: datetime) -> list[dict[str, Any]]:
    """The ``lines`` the integration makes of these warnings."""
    found = [
        Warn(
            w["kind"],
            w["level"],
            w["advance"],
            datetime.fromisoformat(w["start"]),
            datetime.fromisoformat(w["end"]),
        )
        for w in warnings
    ]
    return [
        {
            "kind": line.kind,
            "level": line.level,
            "advance": line.advance,
            "start": line.start.isoformat(),
            "end": line.end.isoformat(),
            "windows": line.windows,
        }
        for line in events.lines(found, now)
    ]


def windows(hass: HomeAssistant, *rooms: tuple[str, str]) -> None:
    hass.states.async_set(
        "sensor.cave_open_windows",
        str(len(rooms)),
        {
            "rooms": [{"id": i, "name": "from the sensor", "source": s} for i, s in rooms],
            "watched": [{"id": "a"}, {"id": "b"}],
        },
    )


def render(hass: HomeAssistant, content: str) -> list[str]:
    # Through the YAML that the generator writes, as Home Assistant reads it.
    content = yaml.safe_load(yaml.safe_dump({"content": content}))["content"]
    rendered = Template(content, hass).async_render(parse_result=False)
    return [line for line in rendered.split("\n") if line.strip()]


def summary(hass: HomeAssistant, german: bool = False) -> list[str]:
    with file_in(german):
        return render(hass, render_dashboard.warnings_summary_template(HOME))


def listed(hass: HomeAssistant, german: bool = False) -> list[str]:
    with file_in(german):
        return render(hass, render_dashboard.warnings_list_template())


@pytest.mark.parametrize(
    ("german", "expected"),
    [
        (
            False,
            [
                "**Storm**, level 3, today 18:00 to 23:00",
                "**Heat**, advance information, tomorrow 11:00 to 19:00",
                "Window open: Room A. Maybe open: Room B.",
            ],
        ),
        (
            True,
            [
                "**Sturm**, Stufe 3, heute 18:00 bis 23:00 Uhr",
                "**Hitze**, Vorabinformation, morgen 11:00 bis 19:00 Uhr",
                "Fenster offen: Room A. Vielleicht offen: Room B.",
            ],
        ),
    ],
)
async def test_one_line_per_kind_with_the_open_windows(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, german: bool, expected: list[str]
) -> None:
    await setup(
        hass,
        freezer,
        [
            item("storm", 2, at(1, 18), at(1, 20)),
            item("storm", 3, at(1, 20), at(1, 23)),
            item("heat", 2, at(2, 11), at(2, 19), advance=True),
        ],
    )
    windows(hass, ("a", "contact"), ("b", "guess"))
    assert summary(hass, german) == expected


@pytest.mark.parametrize(
    ("kind", "level", "shown"),
    [
        ("storm", 1, False),
        ("frost", 1, False),
        ("snow", 1, False),
        ("ice", 1, True),
        ("heat", 1, True),
        ("snow", 2, True),
        ("other", 2, True),
    ],
)
async def test_which_levels_have_a_line(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    kind: str,
    level: int,
    shown: bool,
) -> None:
    await setup(hass, freezer, [item(kind, level, at(1, 13), at(1, 20))])
    lines = summary(hass)
    assert bool(lines) is shown
    if not shown:
        # Nothing at all: the card is hidden.
        assert (
            Template(render_dashboard.warnings_summary_template(HOME), hass)
            .async_render(parse_result=False)
            .strip()
            == ""
        )
    assert f"level {level}" in listed(hass)[0]


async def test_windows_only_under_storm_thunderstorm_and_rain(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    await setup(hass, freezer, [item("heat", 3, at(1, 13), at(1, 20))])
    windows(hass, ("a", "contact"))
    assert len(summary(hass)) == 1


async def test_windows_that_cannot_be_told(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    await setup(hass, freezer, [item("rain", 2, at(1, 13), at(1, 20))])
    assert summary(hass)[-1] == "Check the windows."


async def test_no_open_window_is_said_and_never_that_all_are_closed(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    await setup(hass, freezer, [item("rain", 2, at(1, 13), at(1, 20))])
    windows(hass)
    assert summary(hass)[-1] == "No open window known."


async def test_what_ended_is_not_shown(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    await setup(hass, freezer, [item("storm", 3, at(1, 9), at(1, 12))], state="0")
    assert summary(hass) == []
    assert listed(hass) == ["No warnings.", "Source: Deutscher Wetterdienst"]


@pytest.mark.parametrize(
    ("state", "service", "as_of", "said"),
    [
        ("unknown", "unreachable", at(1, 8), "No news from the weather service since today 08:00."),
        ("2", "unreachable", at(1, 8), "No news from the weather service since today 08:00."),
        ("unknown", "unreachable", None, "No news from the weather service yet."),
        ("unavailable", "ok", None, "No news from the weather service yet."),
        ("unknown", "missing", None, "Weather warnings are not set up: see Settings, Repairs."),
    ],
)
async def test_what_is_not_known_is_never_no_warnings(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    state: str,
    service: str,
    as_of: datetime | None,
    said: str,
) -> None:
    await setup(hass, freezer, [], state=state, service=service, as_of=as_of)
    for lines in (summary(hass), listed(hass)):
        assert said in lines
        assert "No warnings." not in lines


async def test_a_short_gap_is_not_said(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    await setup(hass, freezer, [], state="0", service="unreachable", as_of=at(1, 10))
    assert summary(hass) == []
    assert listed(hass)[0] == "No warnings as of today 10:00."


async def test_without_the_service_it_is_never_said_that_there_are_none(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    await setup(hass, freezer, [], state="0", service="unreachable", as_of=at(1, 10))
    assert listed(hass, german=True)[0] == "Keine Warnungen, Stand heute 10:00 Uhr."


@pytest.mark.parametrize(
    ("german", "expected"),
    [
        (False, "**Storm**, level 3, today 18:00 to tomorrow 07:00"),
        (True, "**Sturm**, Stufe 3, heute 18:00 Uhr bis morgen 07:00 Uhr"),
    ],
)
async def test_a_warning_over_two_days(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, german: bool, expected: str
) -> None:
    await setup(hass, freezer, [item("storm", 3, at(1, 18), at(2, 7))])
    assert listed(hass, german)[0] == expected


async def test_a_day_further_off_has_its_weekday_and_date(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    await setup(hass, freezer, [item("storm", 3, at(4, 18), at(4, 20))])
    assert listed(hass)[0] == "**Storm**, level 3, Thu 04.07. 18:00 to 20:00"
    assert listed(hass, german=True)[0] == "**Sturm**, Stufe 3, Do 04.07. 18:00 bis 20:00 Uhr"


async def test_the_services_text_is_marked_and_stays_plain(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    hostile = (
        "# Kopf <img src=x onerror=alert(1)> <script>x()</script> [a](https://example.org) "
        "www.example.org **b** `c` {{ states('sensor.x') }} {% if %} " + "z" * 10_000
    )
    await setup(hass, freezer, [item("storm", 3, at(1, 13), at(1, 20), text=plain_text(hostile))])
    windows(hass)
    rendered = Template(render_dashboard.warnings_list_template(), hass).async_render(
        parse_result=False
    )
    assert "From the weather service, in German: " in rendered
    assert "Source: Deutscher Wetterdienst" in rendered

    html = MarkdownIt("commonmark", {"html": True}).render(rendered)
    assert {part.split(">")[0].split()[0] for part in html.split("<")[1:]} <= {
        "p",
        "/p",
        "strong",
        "/strong",
        "br",
    }
    assert "{{ states(&#x27;sensor.x&#x27;) }}" in html or "{{ states('sensor.x') }}" in html
    assert len(rendered) < 1500
