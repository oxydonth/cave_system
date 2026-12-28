"""A name the owner gives is printed with its Markdown and HTML signs escaped, a text from outside
the owner's files cleaned and with every punctuation mark escaped (concept section 6): each kind of
place that prints one, rendered by a real Home Assistant, in both languages. The limit of the
owner's names: one that starts like a list item (``1. ``, ``+ ``) or holds a bare web address is
still read as such, for ``markdown_text`` does not escape those characters."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.template import Template
from pytest_homeassistant.common import MockConfigEntry

from custom_components.cave_costs import shown
from tools import dashboard_texts as texts
from tools import render_dashboard as dashboard
from tools import tv as tv_file

HOSTILE = "a *b* _c_ | <b>d</b> `e` [f](http://x.invalid) \\h &amp; ~i~ #j\ng"
SHOWN = dashboard.markdown_text(HOSTILE)
# What only a device, an integration or an error could bring: an address, a list's start, and signs
# that do not show.
OUTSIDE = f"1. {HOSTILE} www.x.invalid so\N{SOFT HYPHEN}ft\N{RIGHT-TO-LEFT OVERRIDE}"
SHOWN_OUTSIDE = shown.markdown_stranger(shown.cleaned(OUTSIDE))
RAW_MARKS = ("*b*", "_c_", " | <b>", "`e`", "[f](", " \\h", " &amp;", "~i~", " #j", "\ng")

ROOM = dashboard.Room("den", HOSTILE)
ROWS = dashboard._jinja_rows([("den", HOSTILE)])


def _sensor(hass: HomeAssistant, entity: str, state: str = "1", **attributes: object) -> None:
    hass.states.async_set(entity, state, attributes)


def _costs(scope: str, figure: str, period: str) -> str:
    return f"sensor.cave_costs_{scope}_{figure}_{period}"


def _banner(hass: HomeAssistant) -> str:
    _sensor(hass, "binary_sensor.cave_den_problem", "on", messages=[f"climate.den: {OUTSIDE}"])
    _sensor(hass, "climate.den", "heat", friendly_name=OUTSIDE)
    _sensor(hass, "automation.cave_notify_about_what_needs_attention", "on")
    _sensor(hass, dashboard.ATTENTION_BATTERY, entries={"x": OUTSIDE})
    return dashboard.banner_template([ROOM])


def _problems(hass: HomeAssistant) -> str:
    _sensor(
        hass,
        "binary_sensor.cave_den_problem",
        "on",
        messages=[OUTSIDE],
        thermostats={HOSTILE: "ok"},
    )
    return dashboard.problem_template([ROOM])


def _week(hass: HomeAssistant) -> str:
    _sensor(hass, "sensor.cave_den_reason", week={"monday": []})
    return dashboard.week_template([ROOM])


def _insights(hass: HomeAssistant) -> str:
    return dashboard.insights_template([ROOM])


def _lamps(state: str) -> Callable[[HomeAssistant], str]:
    def make(hass: HomeAssistant) -> str:
        _sensor(hass, "light.den", state)
        lamp = dashboard.lamp_file.Lamp("den", HOSTILE, "light.den")
        lamps = dashboard.lamp_file.Lamps(1, (lamp,), dashboard.lamp_file.Heating({}))
        return dashboard._with_helpers(dashboard.lamps_line_template(lamps))

    return make


def _windows(hass: HomeAssistant) -> str:
    _sensor(
        hass,
        dashboard.OPEN_WINDOWS,
        rooms=[{"id": "den", "source": "contact"}],
        watched=["den"],
    )
    home = dashboard.Home(rooms=(ROOM,))
    return dashboard._with_helpers(dashboard.windows_line_template(home))


def _battery(hass: HomeAssistant) -> str:
    battery = {"device_class": "battery", "friendly_name": OUTSIDE}
    _sensor(hass, "sensor.den_battery", "50", **battery, unit_of_measurement=OUTSIDE)
    _sensor(hass, "sensor.shed_battery", OUTSIDE, **battery)
    _sensor(hass, "binary_sensor.den_battery", "on", **battery)
    return dashboard.battery_template()


def _outlook(hass: HomeAssistant) -> str:
    battery = {"name": OUTSIDE, "outlook": "low", "weeks": None, "type": HOSTILE, "count": 1}
    _sensor(hass, dashboard.BATTERIES, batteries=[battery], without_type=[OUTSIDE])
    return dashboard.battery_outlook_template()


def _unavailable(hass: HomeAssistant) -> str:
    entry = MockConfigEntry(domain="test")
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("test", "den")}, name=OUTSIDE
    )
    entity = er.async_get(hass).async_get_or_create("sensor", "test", "den", device_id=device.id)
    _sensor(hass, entity.entity_id, "unavailable")
    return dashboard.unavailable_template()


def _garage(hass: HomeAssistant) -> str:
    _sensor(hass, dashboard.GARAGE_PROBLEM, "on", messages=[HOSTILE])
    _sensor(hass, dashboard.GARAGE_COVER, "closed", last_refusal=HOSTILE)
    return dashboard.garage_template()


def _cooling(hass: HomeAssistant) -> str:
    entities = dashboard.cooling_entities("den")
    _sensor(hass, "sensor.den_temperature", "20", friendly_name=OUTSIDE)
    _sensor(
        hass,
        entities["climate"],
        "off",
        current_temperature=20.0,
        source="sensor.den_temperature",
    )
    _sensor(hass, entities["problem"], "on", messages=[OUTSIDE])
    return dashboard.cooling_template(dashboard.CooledRoom("den", HOSTILE, "climate.unit"))


def _bins(hass: HomeAssistant) -> str:
    _sensor(
        hass,
        dashboard.BINS,
        "2030-01-07",
        bins=[{"name": HOSTILE, "date": None}],
        last_date="2030-01-07",
    )
    return dashboard.bins_list_template()


def _readings(hass: HomeAssistant) -> str:
    _sensor(hass, "sensor.cave_costs_den_reading", held=5, age_days=40)
    return dashboard.readings_template(ROWS)


def _units(hass: HomeAssistant) -> str:
    _sensor(hass, "sensor.cave_costs_home_units_last_month", basis="raw", note=HOSTILE)
    return dashboard.units_template(ROWS)


def _euros(hass: HomeAssistant) -> str:
    _sensor(
        hass,
        _costs("home", "cost", "last_month"),
        note=HOSTILE,
        parts=[{"euros": 1, "kind": "rough", "source": HOSTILE}],
    )
    return dashboard.euros_template(ROWS)


def _estimate(hass: HomeAssistant) -> str:
    _sensor(hass, "sensor.cave_costs_home_units_yesterday", missing=[HOSTILE], note=HOSTILE)
    _sensor(hass, "sensor.cave_costs_home_units_this_week", how=[HOSTILE])
    return dashboard.estimate_template(ROWS)


def _weeks(hass: HomeAssistant) -> str:
    _sensor(
        hass,
        "sensor.cave_costs_week_comparison",
        week_a="2030-01-07",
        week_b="2030-01-14",
        units_a=1,
        units_b=2,
        missing_a=[HOSTILE],
        note=HOSTILE,
    )
    return dashboard.weeks_template()


def _bills(hass: HomeAssistant) -> str:
    line = {"radiator": HOSTILE, "serial": HOSTILE, "billed": 1, "read": None, "note": HOSTILE}
    bill = {"period": "2029", "heating_total": 1, "note": HOSTILE, "allocators": [line]}
    _sensor(hass, "sensor.cave_costs_bill_check", bills=[bill])
    return dashboard.bills_template()


def _calculator(hass: HomeAssistant) -> str:
    _sensor(
        hass,
        "sensor.cave_costs_calculator",
        status="answered",
        room="den",
        units_range=[1, 2],
        period=["2030-01-01", "2030-12-31"],
        caveats=[HOSTILE],
        not_priced=HOSTILE,
    )
    return dashboard.calculator_template([("den", HOSTILE)])


def _refused(hass: HomeAssistant) -> str:
    _sensor(hass, "sensor.cave_costs_calculator", status="refused", missing=[HOSTILE])
    return dashboard.calculator_template()


def _cooling_costs(hass: HomeAssistant) -> str:
    _sensor(hass, "sensor.cave_costs_home_cooling_this_year", not_priced=HOSTILE, note=HOSTILE)
    return dashboard.cooling_costs_template(ROWS)


# How often each place shows a text from outside. One with an own name beside it is in PLACES too.
OUTSIDE_PLACES: dict[str, tuple[Callable[[HomeAssistant], str], int]] = {
    "banner": (_banner, 3),
    "problem list": (_problems, 1),
    "batteries": (_battery, 5),
    "battery forecast": (_outlook, 2),
    "unavailable devices": (_unavailable, 1),
    "cooling": (_cooling, 2),
}

PLACES: dict[str, Callable[[HomeAssistant], str]] = {
    "banner": _banner,
    "problem list": _problems,
    "week plan": _week,
    "insights": _insights,
    "lamps on": _lamps("on"),
    "lamps unreachable": _lamps("unavailable"),
    "open windows": _windows,
    "battery forecast": _outlook,
    "garage door": _garage,
    "bin days": _bins,
    "readings": _readings,
    "units": _units,
    "euros": _euros,
    "estimate": _estimate,
    "week comparison": _weeks,
    "bill check": _bills,
    "calculator": _calculator,
    "calculator without an answer": _refused,
    "cooling costs": _cooling_costs,
}


def _render(hass: HomeAssistant, template: str) -> str:
    return str(Template(template, hass).async_render(parse_result=False))


@pytest.mark.parametrize("language", [texts.ENGLISH, texts.GERMAN])
@pytest.mark.parametrize("place", sorted(PLACES))
async def test_a_name_is_shown_as_text(hass: HomeAssistant, place: str, language: str) -> None:
    with dashboard.speaking(language):
        rendered = _render(hass, PLACES[place](hass))

    assert SHOWN in rendered
    assert [mark for mark in RAW_MARKS if mark in rendered] == []


@pytest.mark.parametrize("language", [texts.ENGLISH, texts.GERMAN])
@pytest.mark.parametrize("place", sorted(OUTSIDE_PLACES))
async def test_a_text_from_outside_is_shown_as_plain_text(
    hass: HomeAssistant, place: str, language: str
) -> None:
    make, times = OUTSIDE_PLACES[place]
    with dashboard.speaking(language):
        rendered = _render(hass, make(hass))

    assert rendered.count(SHOWN_OUTSIDE) == times
    assert [mark for mark in (*RAW_MARKS, "www.", "1. ") if mark in rendered] == []
    assert all(char.isprintable() for char in rendered.replace("\n", ""))


@pytest.mark.parametrize("value", [None, 5, ["a", 1]], ids=repr)
@pytest.mark.parametrize("place", ["banner", "problem list", "batteries", "cooling"])
async def test_a_value_that_is_no_text_leaves_the_card_there(
    hass: HomeAssistant, place: str, value: object
) -> None:
    """Rendered as the markdown card does it, where an error takes the whole card away."""
    template = OUTSIDE_PLACES[place][0](hass)
    for state in hass.states.async_all():
        for key in {"friendly_name", "messages", "entries"} & set(state.attributes):
            wrapped = {"messages": [value, "x"], "entries": {"a": value, "b": "x"}}
            changed = {**state.attributes, key: wrapped.get(key, value)}
            hass.states.async_set(state.entity_id, state.state, changed)

    rendered = Template(template, hass).async_render(parse_result=False, strict=True)

    # Without a name an entity is called by its ID.
    named = place != "batteries" or value is not None
    assert (shown.markdown_stranger(str(value)) if named else "den battery") in str(rendered)


async def test_the_electricity_table_escapes_for_html_alone(hass: HomeAssistant) -> None:
    """Markdown is not read inside an HTML block, so a backslash would show."""
    rows = dashboard._jinja_rows([("den", HOSTILE)])

    rendered = _render(hass, dashboard.electricity_template(rows))

    plain = "a *b* _c_ | &lt;b&gt;d&lt;/b&gt; `e` [f](http://x.invalid) \\h &amp;amp; ~i~ #j g"
    assert plain in rendered
    assert "<b>" not in rendered
    assert "\\*" not in rendered


async def test_the_weather_services_text_is_not_escaped_twice(hass: HomeAssistant) -> None:
    warning = {"kind": "storm", "level": 2, "advance": False, "text": SHOWN}
    warning |= {"start": "2999-01-01T10:00:00+00:00", "end": "2999-01-01T12:00:00+00:00"}
    _sensor(hass, dashboard.WARNINGS, warnings=[warning], service="ok")

    assert SHOWN in _render(hass, dashboard.warnings_list_template())


async def test_the_tvs_title_is_not_escaped_twice(hass: HomeAssistant) -> None:
    _sensor(hass, "media_player.tv", "on")
    _sensor(hass, "media_player.cast", "playing", media_title="a *b*")
    tv = tv_file.Tv("TV", "media_player.tv", cast="media_player.cast")

    assert "a \\*b\\*" in _render(hass, dashboard.tv_template(tv))
