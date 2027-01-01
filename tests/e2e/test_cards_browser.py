"""The units of the system's own cards (work package 70; ``cards_browser.py`` is the stub).

They need a browser (``uv run playwright install chromium``) and are skipped without one, but not
where ``CAVE_E2E`` is set: the end-to-end job runs them and must not pass by skipping.
"""

from __future__ import annotations

import base64
import itertools
import math
import os
from collections.abc import Iterator
from datetime import datetime, timedelta
from typing import Any

import pytest
from playwright.sync_api import Browser, sync_playwright
from playwright.sync_api import Error as PlaywrightError

from cave_ops import shown as rules
from tests.difficult_texts import TEXTS
from tests.e2e import cards_browser as cards
from tools import household as household_file
from tools import render_dashboard
from tools.render_dashboard import NEON, Loaded, speaking, wall_card

PHONE, TABLET, DESKTOP = (390, 844), (820, 1180), (1440, 900)
SIZES = [PHONE, TABLET, DESKTOP, (360, 640), (915, 412), (1280, 800), (1024, 640)]
MARKUP = '"><img src=x onerror="window.pwned=1"><b>&\''


NO_BROWSER = "no browser installed: uv run playwright install chromium"
#: Whether a launch in this process found no browser. Playwright alone takes about half a second
#: of the processor to start and say so, and `make test` in the pipeline, which has no browser,
#: would ask again for each of some six hundred tests.
_absent: list[bool] = []


@pytest.fixture
def browser() -> Iterator[Browser]:
    if _absent and not os.environ.get("CAVE_E2E"):
        pytest.skip(NO_BROWSER)
    with sync_playwright() as playwright:
        try:
            found = playwright.chromium.launch(
                channel=os.environ.get("CAVE_E2E_BROWSER_CHANNEL") or None
            )
        except PlaywrightError as error:
            if os.environ.get("CAVE_E2E"):
                raise
            if "Executable doesn't exist" in str(error):
                _absent.append(True)
            pytest.skip(NO_BROWSER)
        yield found
        found.close()


def wall(browser: Browser, lamps: int = 3, **options: Any) -> cards.Card:
    return cards.open_card(browser, "wall", cards.wall_config(lamps), **options)


def plan(browser: Browser, **options: Any) -> cards.Card:
    return cards.open_card(browser, "plan", cards.plan_config(), **options)


def neon(browser: Browser, lamps: int = 3, **options: Any) -> cards.Card:
    return cards.open_card(browser, "neon", cards.wall_config(lamps), **options)


def neon_plan(browser: Browser, floors: int = 2, **options: Any) -> cards.Card:
    config = cards.neon_views(floors)["/cave-neon/plan"]
    return cards.open_card(browser, "neon-plan", config, **options)


def config_of(name: str) -> dict[str, Any]:
    """The usual configuration of the card ``name``."""
    if name == "neon-plan":
        return cards.neon_views()["/cave-neon/plan"]
    return cards.plan_config() if name == "plan" else cards.wall_config()


def made(browser: Browser, name: str, **options: Any) -> cards.Card:
    """The card ``name`` with its usual configuration."""
    makers = {"wall": wall, "plan": plan, "neon": neon, "neon-plan": neon_plan}
    return makers[name](browser, **options)


def quiet(card: cards.Card) -> None:
    assert card.errors == []
    assert card.requests == []  # nothing fetched: no resource, no connection of its own


def ring(card: cards.Card, degrees: float) -> tuple[float, float]:
    """A point on the dial's ring, at ``degrees`` clockwise from the right."""
    x, y, width, _ = card.js("centre('.disc')")
    radius = width * 174 / 400
    angle = math.radians(degrees)
    return x + radius * math.cos(angle), y + radius * math.sin(angle)


def knob(card: cards.Card) -> tuple[float, float]:
    x, y = card.js("centre('.knob')")[:2]
    return x, y


def swipe(card: cards.Card, points: list[tuple[float, float]]) -> None:
    """A real touch: the browser scrolls unless the element under it forbids that."""
    session = card.page.context.new_cdp_session(card.page)

    def at(point: tuple[float, float]) -> list[dict[str, float]]:
        return [{"x": point[0], "y": point[1]}]

    session.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": at(points[0])})
    for point in points[1:]:
        session.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": at(point)})
        card.wait(25)
    session.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
    card.wait(1300)


def temperatures(card: cards.Card) -> list[tuple[str, float]]:
    return [
        (data["entity_id"], data["temperature"])
        for domain, service, data in card.calls()
        if (domain, service) == ("climate", "set_temperature")
    ]


def drag(card: cards.Card, *degrees: int) -> None:
    x, y = knob(card)
    card.page.mouse.move(x, y)
    card.page.mouse.down()
    for angle in degrees:
        card.page.mouse.move(*ring(card, angle), steps=3)


# ----------------------------------------------------------------- the dial (wall)


@pytest.mark.parametrize("degrees", [180, 225, 300, 20])
def test_a_swipe_over_the_ring_scrolls_and_sends_nothing(browser: Browser, degrees: int) -> None:
    card = wall(browser, size=(412, 915), touch=True)
    x, y = ring(card, degrees)
    swipe(card, [(x, y - step * 12) for step in range(15)])
    assert temperatures(card) == []
    assert card.js("scrollY") > 20
    quiet(card)


def test_a_drag_that_starts_on_the_ring_sends_nothing(browser: Browser) -> None:
    """A mouse, or a finger moving sideways, does not scroll the page: only the knob may drag."""
    card = wall(browser)
    card.page.mouse.move(*ring(card, 350))
    card.page.mouse.down()
    for angle in (320, 290, 260):
        card.page.mouse.move(*ring(card, angle), steps=3)
    card.page.mouse.up()
    card.wait(1300)
    assert temperatures(card) == []


def test_a_tap_on_the_ring_sends_nothing(browser: Browser) -> None:
    card = wall(browser, size=(412, 915), touch=True)
    card.page.touchscreen.tap(*ring(card, 350))
    card.wait(1300)
    assert temperatures(card) == []


def test_a_drag_of_the_knob_sets_that_rooms_target_once(browser: Browser) -> None:
    card = wall(browser, size=(412, 915), touch=True)
    swipe(card, [knob(card)] + [ring(card, angle) for angle in range(272, 302, 3)])
    [(entity, value)] = temperatures(card)
    assert entity == "climate.cave_living_room"
    assert 19.5 <= value <= 21
    quiet(card)


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (range(268, 40, -8), 8),
        ([*range(270, 410, 9), *range(50, 130, 9)], 28),
    ],
)
def test_the_knob_stops_at_the_ends(browser: Browser, path: list[int], value: int) -> None:
    card = wall(browser, size=(412, 915), touch=True)
    swipe(card, [knob(card)] + [ring(card, angle) for angle in path])
    assert temperatures(card) == [("climate.cave_living_room", value)]


def test_leaving_the_card_sends_a_tapped_value_once_and_never_later(browser: Browser) -> None:
    card = wall(browser)
    card.js("sr('[data-step=\"1\"]').click(); sr('[data-step=\"1\"]').click()")
    card.js("window.host = card.parentNode; card.remove()")
    card.wait(1300)
    assert temperatures(card) == [("climate.cave_living_room", 19)]
    card.js("host.append(card); sr('[data-room=\"1\"]').click()")
    card.wait(1300)
    assert temperatures(card) == []


def test_another_room_takes_no_pending_value(browser: Browser) -> None:
    card = wall(browser)
    card.js("sr('[data-step=\"1\"]').click(); sr('[data-room=\"1\"]').click()")
    card.wait(1300)
    assert temperatures(card) == [("climate.cave_living_room", 18.5)]
    assert "18" in card.text(".disc .big")


@pytest.mark.parametrize(
    "end",
    [
        "window.host = card.parentNode; card.remove()",
        "window.dispatchEvent(new PointerEvent('pointercancel', {pointerId: 1}))",
        "card._select(1)",
    ],
    ids=["leaving", "cancelled", "another-room"],
)
def test_a_cut_off_drag_sends_nothing(browser: Browser, end: str) -> None:
    card = wall(browser)
    drag(card, 290)
    card.js(end)
    card.page.mouse.up()
    card.wait(1300)
    assert temperatures(card) == []
    quiet(card)


def test_a_second_finger_does_not_move_the_knob(browser: Browser) -> None:
    card = wall(browser)
    drag(card, 290)
    value = card.js("card._local")
    card.js(
        "window.dispatchEvent(new PointerEvent('pointermove', {pointerId: 77, clientX: 9, clientY: 9}))"  # noqa: E501
    )
    assert card.js("card._local") == value
    card.page.mouse.up()
    card.wait(1300)
    assert temperatures(card) == [("climate.cave_living_room", value)]


def test_a_press_survives_an_update_and_is_redrawn_after(browser: Browser) -> None:
    """Nothing is redrawn under a finger, also when the history arrives meanwhile."""
    card = wall(browser)
    x, y = card.js("centre('[data-step=\"1\"]')")[:2]
    card.page.mouse.move(x, y)
    card.page.mouse.down()
    before = card.text("[data-room='0'] .tv")
    card.js("S('sensor.living_temperature', '23.3'); push(); card._load()")
    card.wait(100)
    assert card.text("[data-room='0'] .tv") == before
    card.page.mouse.up()
    card.wait(1300)
    assert len(temperatures(card)) == 1
    assert "23.3" in card.text("[data-room='0'] .tv")


def test_values_keep_rising_while_the_server_is_slow(browser: Browser) -> None:
    card = wall(browser, before="delay = 1200")
    for _ in range(3):
        card.js("sr('[data-step=\"1\"]').click()")
        card.wait(1100)
    card.wait(1500)
    assert [value for _, value in temperatures(card)] == [18.5, 19, 19.5]


# ----------------------------------------------------------------- the home mode, lamps, rooms


@pytest.mark.parametrize("size", SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
def test_the_home_mode_changes_only_after_a_confirmation_on_the_screen(
    browser: Browser, size: tuple[int, int]
) -> None:
    card = wall(browser, size=size, touch=size[0] < 1000)
    card.js("sr('[data-mode]').scrollIntoView(); sr('[data-mode]').click()")
    assert card.calls() == []
    top, bottom, left, right = card.js(
        "(() => { const b = sr('.ask div').getBoundingClientRect();"
        " return [b.top, b.bottom, b.left, b.right]; })()"
    )
    width, height = size
    assert top >= 0
    assert bottom <= height
    assert left >= 0
    assert right <= width
    card.page.keyboard.press("Escape")
    assert not card.js("sr('.ask').classList.contains('open')")
    card.js("sr('[data-mode]').click(); sr('.no').click()")
    assert card.calls() == []
    card.js("sr('[data-mode]').click(); sr('.yes').click()")
    assert card.calls() == [
        ("select", "select_option", {"entity_id": "select.cave_home_mode", "option": "away"})
    ]


def test_an_outdated_confirmation_sends_nothing(browser: Browser) -> None:
    card = wall(browser)
    card.js("sr('[data-mode]').click(); S('select.cave_home_mode', 'off'); push()")
    card.js("sr('.yes').click()")
    assert card.calls() == []


def test_an_unknown_mode_offers_no_change(browser: Browser) -> None:
    card = wall(browser, before="S('select.cave_home_mode', 'unavailable')")
    assert card.js("sr('[data-mode]') === null")
    assert "Not reachable" in card.text(".acts")


WAY = "switch.cave_on_our_way"
SET_BACK = f"S('{WAY}', 'off'); S('binary_sensor.cave_home_occupied', 'off')"


def on_the_way(config: dict[str, Any]) -> dict[str, Any]:
    """The wall's configuration in a home with a holiday and a guest mode as well."""
    extra = {"holiday": "sensor.cave_holiday", "guest": "input_boolean.guests"}
    return config | {"on_our_way": config["on_our_way"] | extra}


@pytest.mark.parametrize("name", ["wall", "neon"])
@pytest.mark.parametrize(
    ("states", "shown"),
    [
        ({}, None),
        ({"binary_sensor.cave_home_occupied": "off"}, "on"),
        ({"select.cave_home_mode": "away"}, "on"),
        ({"sensor.cave_holiday": "holiday"}, "on"),
        ({"sensor.cave_holiday": "planned"}, None),
        ({"binary_sensor.cave_home_occupied": "off", "select.cave_home_mode": "off"}, None),
        ({"binary_sensor.cave_home_occupied": "off", "input_boolean.guests": "on"}, None),
        ({"binary_sensor.cave_home_occupied": "off", WAY: "on"}, "off"),
        ({"binary_sensor.cave_home_occupied": "off", WAY: "unavailable"}, None),
    ],
)
def test_on_our_way_is_there_while_the_home_is_set_back(
    browser: Browser, name: str, states: dict[str, str], shown: str | None
) -> None:
    """As on the start view (tests/tools/test_on_our_way_card.py)."""
    lived_in = {
        WAY: "off",
        "binary_sensor.cave_home_occupied": "on",
        "sensor.cave_holiday": "off",
        "input_boolean.guests": "off",
    }
    card = cards.open_card(browser, name, on_the_way(cards.wall_config()))
    card.js(
        "all => { for (const [e, s] of Object.entries(all)) S(e, s,"
        " {until: '2026-01-01T18:40:00'}); push(); }",
        lived_in | states,
    )
    assert card.js("sr('[data-way]')?.dataset.way ?? null") == shown
    quiet(card)


@pytest.mark.parametrize("name", ["wall", "neon"])
@pytest.mark.parametrize("size", SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
def test_on_our_way_is_pressed_at_once_and_taken_back_there(
    browser: Browser, name: str, size: tuple[int, int]
) -> None:
    options = {"size": size, "touch": size[0] < 1000, "before": SET_BACK}
    card = made(browser, name, **options)
    assert card.text("[data-way]") == "On our wayWarm the rooms"
    wide, all_wide, high = card.js(
        "(() => { const b = sr('[data-way]'); return [b.getBoundingClientRect().width,"
        " sr('.acts').clientWidth, b.getBoundingClientRect().height]; })()"
    )
    assert wide > all_wide * 0.85
    assert high >= 43.5
    card.js("sr('[data-way]').click()")
    assert card.calls() == [("switch", "turn_on", {"entity_id": WAY})]

    card.js(f"S('{WAY}', 'on', {{until: '2026-01-01T18:40:00'}}); push()")
    assert "until 18:40" in card.text("[data-way]")
    card.js("sr('[data-way]').click()")
    assert card.calls() == [("switch", "turn_off", {"entity_id": WAY})]


def test_a_tap_on_a_lamp_toggles_exactly_that_lamp(browser: Browser) -> None:
    card = wall(browser)
    card.js("sr(\"[data-lamp='switch.lamp_2']\").click()")
    assert card.calls() == [("homeassistant", "toggle", {"entity_id": "switch.lamp_2"})]


@pytest.mark.parametrize(
    ("count", "rows"),
    [(1, [1]), (2, [2]), (3, [3]), (4, [2, 2]), (5, [3, 2]), (6, [3, 3]), (7, [3, 2, 2])],
)
@pytest.mark.parametrize("size", [PHONE, (1280, 800)], ids=["phone", "desktop"])
def test_the_lamps_stand_in_rows_of_their_own(
    browser: Browser, count: int, rows: list[int], size: tuple[int, int]
) -> None:
    card = wall(browser, lamps=count, size=size, touch=size[0] < 1000)
    found = card.js(
        """(() => { const tops = new Map();
          for (const b of all('.acts .act')) { const top = Math.round(b.getBoundingClientRect().top);
            tops.set(top, [...(tops.get(top) || []), b.hasAttribute('data-lamp')]); }
          return [...tops.values()]; })()"""  # noqa: E501
    )
    assert [len(row) for row in found if all(row)] == rows
    assert all(all(row) or not any(row) for row in found)  # no other button beside a lamp
    outside = card.js(
        """all('.acts .act').filter(b => b.scrollWidth > b.clientWidth + 1).map(b => b.textContent)"""  # noqa: E501
    )
    assert outside == []


def test_a_tap_on_a_room_selects_it_and_its_title_opens_its_page(browser: Browser) -> None:
    card = wall(browser)
    card.js("sr('[data-room=\"1\"]').click()")
    assert card.text(".disc .t") == "Bedroom"
    card.js("sr('.disc button.t').click()")
    assert card.js("location.pathname") == "/cave-heating/room-bedroom"
    assert card.js("locations") == ["/cave-heating/room-bedroom"]


def test_a_tap_on_the_banner_opens_maintenance(browser: Browser) -> None:
    card = wall(browser, before="S('sensor.cave_attention_battery', '2')")
    assert card.texts(".info .warn") == ["Battery low"]
    card.js("sr('.info .warn').click()")
    assert card.js("location.pathname") == "/cave-heating/maintenance"


@pytest.mark.parametrize("path", ["/config", "/cave-heating/../config", "https://example.org"])
def test_navigation_stays_on_the_heating_dashboard(browser: Browser, path: str) -> None:
    card = wall(browser)
    card.js("p => card._go(p)", path)
    assert card.js("locations") == []


def test_presets_and_resume_go_to_the_selected_room(browser: Browser) -> None:
    card = wall(browser)
    for preset in ("comfort", "eco", "boost"):
        card.js("p => sr(`[data-preset=${p}]`).click()", preset)
    card.js(
        "S('climate.cave_living_room', 'heat', {temperature: 22, min_temp: 8, max_temp: 28, reason: 'override'});"  # noqa: E501
        " push(); sr('[data-resume]').click()"
    )
    assert [(s, d["entity_id"]) for _, s, d in card.calls()] == [
        ("set_preset_mode", "climate.cave_living_room"),
        ("set_preset_mode", "climate.cave_living_room"),
        ("set_preset_mode", "climate.cave_living_room"),
        ("press", "button.cave_living_room_resume_schedule"),
    ]


def test_a_room_shows_its_open_window(browser: Browser) -> None:
    card = wall(browser, before="S('binary_sensor.living_window', 'on')")
    assert "Window open" in card.text("[data-room='0'] .sub")


# ----------------------------------------------------------------- what a card may do


@pytest.mark.parametrize("name", ["wall", "plan", "neon", "neon-plan"])
def test_every_call_is_on_an_entity_of_the_configuration(browser: Browser, name: str) -> None:
    """Every button and every switch is pressed; what arrives is on the configuration's own."""
    card = made(browser, name)
    card.js(
        """(() => { for (const b of all('button:not(.yes):not(.no):not([data-room])')) { b.click();
          if (card.shadowRoot.querySelector('.ask.open')) sr('.yes').click(); } })()"""
    )
    card.wait(1300)
    config = config_of(name)
    allowed = set()
    for room in config.get("rooms", []):
        allowed |= {room.get("climate"), room.get("resume")}
    for floor in config.get("floors", []):
        allowed |= {lamp["entity"] for lamp in floor.get("lamps", [])}
        allowed |= {r["switch"]["entity"] for r in floor["rooms"] if "switch" in r}
        allowed |= {machine["emptied"] for machine in floor.get("machines", [])}
    allowed |= {lamp["entity"] for lamp in config.get("lamps", [])} | {config.get("home_mode")}
    allowed |= {config.get("everything_off"), config.get("on_our_way", {}).get("entity")}
    calls = card.calls()
    assert calls
    assert {data["entity_id"] for _, _, data in calls} <= allowed


@pytest.mark.parametrize(
    ("name", "domain", "service", "entity"),
    [
        ("wall", "lock", "unlock", "lock.front_door"),
        ("wall", "homeassistant", "toggle", "lock.front_door"),
        ("wall", "homeassistant", "toggle", "switch.washer_plug"),
        ("wall", "climate", "set_temperature", "climate.other"),
        ("wall", "input_button", "press", "input_button.other"),
        ("wall", "switch", "turn_on", "switch.lamp_1"),
        ("wall", "switch", "turn_off", "switch.washer_plug"),
        ("wall", "input_button", "press", "input_button.cave_good_night"),  # no good_night key
        ("plan", "homeassistant", "toggle", "input_boolean.other"),
        ("plan", "climate", "set_temperature", "climate.cave_living_room"),
        ("plan", "button", "press", "button.cave_laundry_other_emptied"),
        ("plan", "homeassistant", "toggle", "button.cave_laundry_dryer_emptied"),
        ("neon", "lock", "unlock", "lock.front_door"),
        ("neon", "homeassistant", "toggle", "switch.washer_plug"),
        ("neon", "switch", "turn_off", "switch.washer_plug"),
        ("neon", "climate", "set_temperature", "climate.other"),
        ("neon-plan", "lock", "unlock", "lock.front_door"),
        ("neon-plan", "homeassistant", "toggle", "input_boolean.other"),
        ("neon-plan", "climate", "set_temperature", "climate.cave_living_room"),
        ("neon-plan", "button", "press", "button.cave_laundry_other_emptied"),
    ],
)
def test_a_call_outside_the_list_never_reaches_home_assistant(
    browser: Browser, name: str, domain: str, service: str, entity: str
) -> None:
    card = made(browser, name)
    card.js(
        "([d, s, e]) => card._call(d, s, {entity_id: e}).catch(() => 0)", [domain, service, entity]
    )
    assert card.calls() == []


@pytest.mark.parametrize(
    ("name", "change"),
    [
        ("wall", "c.lamps[0].entity = 'lock.front_door'"),
        ("wall", "c.rooms[0].climate = 'climate.other'"),
        ("wall", "c.rooms[0].resume = 'button.restart'"),
        ("wall", "c.home_mode = 'select.other'"),
        ("wall", "c.everything_off = 'input_button.other'"),
        ("wall", "c.on_our_way.entity = 'switch.washer_plug'"),
        ("neon", "c.on_our_way.entity = 'switch.lamp_1'"),
        ("wall", "c.good_night = {button: 'input_button.other'}"),
        ("plan", "c.floors[0].lamps[0].entity = 'lock.front_door'"),
        ("plan", "c.floors[1].rooms[0].switch.entity = 'switch.guest'"),
        ("plan", "delete c.floors"),
        ("plan", "c.floors[0].machines[0].emptied = 'button.restart'"),
        ("plan", "c.floors[0].machines[0].emptied = 'button.cave_laundry_other_emptied'"),
        ("plan", "c.floors[0].machines[0].entity = 'sensor.other'"),
        ("neon-plan", "c.floors[0].machines[0].emptied = 'switch.dryer_plug'"),
        ("neon", "c.lamps[0].entity = 'lock.front_door'"),
        ("neon", "c.rooms[0].climate = 'climate.other'"),
        ("neon-plan", "c.floors[0].lamps[0].entity = 'lock.front_door'"),
        ("neon-plan", "c.floors[1].rooms[0].switch.entity = 'switch.guest'"),
    ],
)
def test_a_configuration_with_a_foreign_entity_is_refused(
    browser: Browser, name: str, change: str
) -> None:
    config = config_of(name)
    card = cards.open_card(browser, name, None)
    refused = card.js(
        f"""c => {{ {change}; const card = document.createElement('cave-{name}-card');
          try {{ card.setConfig(c); return false; }} catch (e) {{ return true; }} }}""",
        config,
    )
    assert refused


@pytest.mark.parametrize("name", ["wall", "plan", "neon", "neon-plan"])
def test_text_with_markup_is_shown_as_text(browser: Browser, name: str) -> None:
    config = config_of(name)
    if name == "neon-plan":
        config["tabs"][0]["path"] = MARKUP
    if name == "neon":  # what stands in an attribute
        config["rooms"][0]["page"] = config["settings_path"] = config["maintenance_path"] = MARKUP
    if name not in ("plan", "neon-plan"):
        for item in [*config["rooms"], *config["lamps"], *config["machines"]]:
            item["name"] = MARKUP
            item["icon"] = MARKUP
        config["rooms"][0]["color"] = "red;background:url(x)"
    else:
        for floor in config["floors"]:
            floor["name"] = MARKUP
            for item in [*floor["rooms"], *floor.get("lamps", []), *floor.get("machines", [])]:
                item["name"] = MARKUP
                item["icon"] = MARKUP
            for item in [*floor.get("labels", []), *floor.get("outside", [])]:
                item["text"] = item["label"] = MARKUP
    card = cards.open_card(browser, name, config)
    card.js(
        """m => { for (const [id, s] of Object.entries(states)) {
          if (id.startsWith('device_tracker.')) S(id, m, {friendly_name: m});
          else if (id.startsWith('climate.')) S(id, s.state, {...s.attributes, reason: m});
          else if (!id.startsWith('select.')) S(id, m, s.attributes); } push(); }""",
        MARKUP,
    )
    card.wait(200)
    assert card.js("all('img, b img, script').length") == 0
    assert card.js("window.pwned === undefined")
    assert MARKUP in card.js("card.shadowRoot.textContent")
    quiet(card)


@pytest.mark.parametrize("name", ["wall", "plan", "neon", "neon-plan"])
def test_no_timer_or_listener_is_left_over_however_often_the_card_returns(
    browser: Browser, name: str
) -> None:
    card = made(browser, name)
    once = card.js("[live.timers.size, live.listeners]")
    card.js(
        "(() => { for (let i = 0; i < 30; i++) { const p = card.parentNode; card.remove(); p.append(card); } })()"  # noqa: E501
    )
    card.js("c => card.setConfig(c)", config_of(name))
    assert card.js("[live.timers.size, live.listeners]") == once
    card.js("card.remove()")
    card.wait(200)
    assert card.js("live.timers.size") == 0
    assert card.js("live.listeners") == card.js("window.before")
    quiet(card)


# ----------------------------------------------------------------- words and states


@pytest.mark.parametrize("name", ["wall", "plan"])
def test_every_word_is_in_both_languages(browser: Browser, name: str) -> None:
    card = cards.open_card(browser, name, None)
    english, german = card.js("[TEXT.en, TEXT.de]")
    assert set(english) == set(german)
    assert all(str(word).strip() for word in [*english.values(), *german.values()])
    assert set(card.js("Object.keys(WEATHER)")) <= set(english)
    if name == "wall":
        assert set(card.js("REASONS")) <= set(english)


@pytest.mark.parametrize("name", ["wall", "plan", "neon", "neon-plan"])
def test_the_language_follows_home_assistants(browser: Browser, name: str) -> None:
    for language, outside, six in (
        ("en", "Outside", "6.4"),
        ("de", "Außen", "6,4"),
        ("fr", "Outside", "6.4"),
    ):
        card = cards.open_card(
            browser,
            name,
            config_of(name),
            before=f"language = '{language}'",
        )
        assert f"{outside} {six} °C · 80 %" in card.text(".chip.out")


@pytest.mark.parametrize("name", ["wall", "plan", "neon", "neon-plan"])
@pytest.mark.parametrize("profile", ["en", "de", "fr"])
@pytest.mark.parametrize(
    ("key", "outside", "six"), [("en", "Outside", "6.4"), ("de", "Außen", "6,4")]
)
def test_the_cards_language_key_wins_over_the_profile(
    browser: Browser, name: str, profile: str, key: str, outside: str, six: str
) -> None:
    """Work package 79: the generator writes the file's language into the card."""
    config = cards.plan_config() if name.endswith("plan") else cards.wall_config()
    card = cards.open_card(
        browser, name, config | {"language": key}, before=f"language = '{profile}'"
    )
    assert f"{outside} {six} °C · 80 %" in card.text(".chip.out")


@pytest.mark.parametrize("name", ["wall", "plan", "neon", "neon-plan"])
@pytest.mark.parametrize("state", ["unknown", "unavailable", "", "abc", None])
def test_a_value_that_is_none_is_a_dash(browser: Browser, name: str, state: str | None) -> None:
    card = made(browser, name)
    card.js(
        """s => { for (const id of Object.keys(states)) { if (s === null) delete states[id];
          else S(id, s); } push(); }""",
        state,
    )
    shown = card.js(
        "card.shadowRoot.textContent.replace(card.shadowRoot.querySelector('style').textContent, '')"  # noqa: E501
    )
    assert "NaN" not in shown
    assert "undefined" not in shown
    assert "–" in shown  # noqa: RUF001
    quiet(card)


@pytest.mark.parametrize(
    ("state", "attributes", "words"),
    [
        ("idle", {}, "off"),
        ("running", {"ago": 35}, "running · 35 min"),
        ("running", {"ago": 95}, "running · 1:35 h"),
        ("running", {}, "running"),
        ("done", {}, "done"),
        ("stopped", {}, "interrupted"),
        ("unavailable", {}, "Not reachable"),
    ],
)
@pytest.mark.parametrize("name", ["wall", "plan", "neon", "neon-plan"])
def test_a_machine_shows_its_state_and_a_tap_switches_nothing(
    browser: Browser, name: str, state: str, attributes: dict[str, int], words: str
) -> None:
    card = made(browser, name)
    card.js(
        """([s, a]) => { S('sensor.cave_laundry_dryer', s, a.ago ?
          {started: new Date(Date.now() - a.ago * 60000).toISOString()} : {}); push(); }""",
        [state, attributes],
    )
    selector = "[data-more='sensor.cave_laundry_dryer']"
    assert words in card.text(selector)
    card.js("q => sr(q).click()", selector)
    # On a plan the tap on a machine that is done or interrupted opens the window below instead.
    asks = name.endswith("plan") and state in ("done", "stopped")
    assert card.js("events") == ([] if asks else ["sensor.cave_laundry_dryer"])
    assert card.calls() == []


# ----------------------------------------------- "Emptied" on the plan, in both looks

MACHINE = "[data-machine='sensor.cave_laundry_dryer']"
#: Longer than the window takes the second tap of a double tap for one.
SETTLED = 500


def ended(browser: Browser, name: str, state: str = "done", **options: Any) -> cards.Card:
    """The plan ``name`` with a dryer that ended, tapped with a real pointer."""
    card = made(browser, name, **options)
    card.js("s => { S('sensor.cave_laundry_dryer', s); push(); }", state)
    card.page.mouse.click(*card.js("q => centre(q)", MACHINE)[:2])
    return card


def window_shown(card: cards.Card) -> bool:
    return bool(card.js("sr('.ask').matches(':modal') && sr('.ask').offsetHeight > 0"))


def choose(card: cards.Card, selector: str) -> None:
    card.page.mouse.click(*card.js("q => centre(q)", f".ask {selector}")[:2])


@pytest.mark.parametrize(("state", "word"), [("done", "done"), ("stopped", "interrupted")])
@pytest.mark.parametrize("name", ["plan", "neon-plan"])
def test_emptied_presses_the_button_of_that_machine_once(
    browser: Browser, name: str, state: str, word: str
) -> None:
    card = ended(browser, name, state)
    assert window_shown(card)
    assert card.text(".ask p").endswith(word)
    assert card.texts(".ask button") == ["Emptied", "Details", "Close"]
    assert card.calls() == []
    card.wait(SETTLED)
    choose(card, ".yes")
    assert card.calls() == [("button", "press", {"entity_id": "button.cave_laundry_dryer_emptied"})]
    assert not window_shown(card)
    assert card.js("events") == []
    quiet(card)


@pytest.mark.parametrize("name", ["plan", "neon-plan"])
def test_the_windows_other_ways_out_press_nothing(browser: Browser, name: str) -> None:
    card = ended(browser, name)
    card.wait(SETTLED)
    choose(card, "[data-shut]")
    assert not window_shown(card)
    assert card.js("events") == []
    for leave in (
        lambda: card.page.keyboard.press("Escape"),
        lambda: card.page.mouse.click(3, 3),  # beside it
        lambda: choose(card, "[data-details]"),
    ):
        card.js("q => sr(q).click()", MACHINE)
        assert window_shown(card)
        card.wait(SETTLED)
        leave()
        assert not window_shown(card)
    assert card.js("events") == ["sensor.cave_laundry_dryer"]
    assert card.calls() == []
    quiet(card)


@pytest.mark.parametrize("name", ["plan", "neon-plan"])
def test_the_second_tap_of_a_double_tap_empties_nothing(browser: Browser, name: str) -> None:
    card = made(browser, name)
    card.js("() => { S('sensor.cave_laundry_dryer', 'done'); push(); }")
    card.js("q => { sr(q).click(); sr('.ask .yes').click(); }", MACHINE)
    assert card.calls() == []
    assert window_shown(card)


@pytest.mark.parametrize("at", [[60, 60], [820, 370]], ids=["beside the window", "under it"])
@pytest.mark.parametrize("name", ["plan", "neon-plan"])
def test_a_double_tap_leaves_the_window_there(browser: Browser, name: str, at: list[int]) -> None:
    config = config_of(name)
    config["floors"][0]["machines"][0]["at"] = at
    card = cards.open_card(browser, name, config, before="S('sensor.cave_laundry_dryer', 'done')")
    x, y = card.js("q => centre(q)", MACHINE)[:2]
    card.page.mouse.dblclick(x, y)
    assert window_shown(card)
    assert card.calls() == []


@pytest.mark.parametrize("name", ["plan", "neon-plan"])
def test_a_held_enter_key_opens_the_window_and_presses_nothing(browser: Browser, name: str) -> None:
    card = made(browser, name)
    card.js("() => { S('sensor.cave_laundry_dryer', 'done'); push(); }")
    card.js("q => sr(q).focus()", MACHINE)
    card.page.keyboard.down("Enter")
    assert window_shown(card)
    card.wait(SETTLED)
    for _ in range(3):  # each is the key's repeat: it was not let go
        card.page.keyboard.down("Enter")
    card.page.keyboard.up("Enter")
    assert card.calls() == []
    assert window_shown(card)
    card.page.keyboard.press("Enter")  # a press of its own is a decision
    assert card.calls() == [("button", "press", {"entity_id": "button.cave_laundry_dryer_emptied"})]


@pytest.mark.parametrize("name", ["plan", "neon-plan"])
def test_the_open_window_follows_the_state(browser: Browser, name: str) -> None:
    card = ended(browser, name)
    card.wait(SETTLED)
    card.js("() => { S('sensor.cave_laundry_dryer', 'stopped'); push(); }")
    assert window_shown(card)
    assert card.text(".ask p") == "Dryer interrupted"


@pytest.mark.parametrize("name", ["plan", "neon-plan"])
@pytest.mark.parametrize("state", ["idle", "running", "unavailable"])
def test_the_window_closes_when_the_machine_is_no_longer_done(
    browser: Browser, name: str, state: str
) -> None:
    card = ended(browser, name)
    card.wait(SETTLED)
    card.js("s => { S('sensor.cave_laundry_dryer', s); push(); }", state)
    assert not window_shown(card)
    card.js("sr('.ask .yes').click()")
    assert card.calls() == []


@pytest.mark.parametrize("name", ["plan", "neon-plan"])
def test_a_card_that_comes_back_shows_no_old_window(browser: Browser, name: str) -> None:
    card = ended(browser, name)
    card.js("() => { const at = card.parentNode; card.remove(); at.append(card); }")
    assert card.js("sr('.ask').offsetHeight") == 0
    card.js("q => sr(q).click()", MACHINE)
    assert window_shown(card)
    quiet(card)


@pytest.mark.parametrize("name", ["plan", "neon-plan"])
def test_a_failed_emptied_is_said(browser: Browser, name: str) -> None:
    card = ended(browser, name)
    card.js(
        """() => { refuse = true; window.said = [];
          window.addEventListener('hass-notification', e => said.push(e.detail.message)); }"""
    )
    card.wait(SETTLED)
    choose(card, ".yes")
    card.wait(200)
    assert card.js("said") == ["That did not work: refused"]


@pytest.mark.parametrize("name", ["plan", "neon-plan"])
def test_a_machine_without_its_button_still_opens_its_details(browser: Browser, name: str) -> None:
    """A configuration written by the release before."""
    config = config_of(name)
    del config["floors"][0]["machines"][0]["emptied"]
    card = cards.open_card(browser, name, config)
    card.js("() => { S('sensor.cave_laundry_dryer', 'done'); push(); }")
    card.js("q => sr(q).click()", MACHINE)
    assert card.js("events") == ["sensor.cave_laundry_dryer"]


@pytest.mark.parametrize("name", ["plan", "neon-plan"])
@pytest.mark.parametrize("size", SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
def test_the_window_fits_every_screen_in_german(
    browser: Browser, name: str, size: tuple[int, int]
) -> None:
    config = config_of(name)
    config["floors"][0]["machines"][0]["name"] = "Waschmaschine"
    card = cards.open_card(
        browser, name, config, size=size, touch=size[0] < 1000, before="language = 'de'"
    )
    card.js("() => { S('sensor.cave_laundry_dryer', 'done'); push(); }")
    card.js("q => sr(q).click()", MACHINE)
    assert card.texts(".ask button") == ["Ausgeräumt", "Details", "Schließen"]
    assert card.texts(".ask p") == ["Waschmaschine fertig"]
    assert window_shown(card)
    for left, top, right, bottom in card.js(BOXES, ".ask, .ask button"):
        assert left >= 0
        assert top >= 0
        assert right <= size[0]
        assert bottom <= size[1]
        assert bottom - top >= 44
    quiet(card)


@pytest.mark.parametrize("name", ["plan", "neon-plan"])
def test_the_windows_name_with_markup_is_shown_as_text(browser: Browser, name: str) -> None:
    config = config_of(name)
    config["floors"][0]["machines"][0]["name"] = MARKUP
    card = cards.open_card(browser, name, config)
    card.js("() => { S('sensor.cave_laundry_dryer', 'done'); push(); }")
    card.js("q => sr(q).click()", MACHINE)
    assert MARKUP in card.text(".ask p")
    assert card.js("all('.ask img, .ask b img').length") == 0
    assert card.js("window.pwned === undefined")
    quiet(card)


# ----------------------------------------------------------------- expected parcels (WP72)


def _parcel(carrier: str, status: str = "announced", days: int | None = 0, **more: Any) -> Any:
    """One line of sensor.cave_parcels, ``days`` from today: `_show` makes the date of it."""
    base = {"carrier": carrier, "status": status, "day": days, "day_latest": None}
    return base | {"from": None, "until": None, "overdue": False} | more


#: The moment of the tests whose words depend on the date: a minute before midnight, so that a
#: page or a test that took the day from the real clock would disagree with the other, and the
#: last of a year, so that "tomorrow" is in another month and year.
LATE = datetime(2027, 12, 31, 23, 59)


def _day(days: int) -> str:
    return (LATE.date() + timedelta(days=days)).isoformat()


def _dated(line: Any) -> Any:
    """The line with its days, counted from the day of ``LATE``, as dates."""
    days = {key: line[key] for key in ("day", "day_latest") if isinstance(line[key], int)}
    return line | {key: _day(n) for key, n in days.items()}


def _show(card: cards.Card, waiting: int, lines: list[Any]) -> None:
    card.page.clock.set_fixed_time(LATE)
    card.js(
        "([n, l]) => { S('sensor.cave_parcels', n, {parcels: l, listed: l.length}); push(); }",
        [str(waiting), [_dated(line) for line in lines]],
    )
    card.wait(100)


FIVE = [
    _parcel("hermes", "out_for_delivery", **{"from": "14:00", "until": "16:00"}),
    _parcel("dhl", days=1),
    _parcel("dpd", days=2, day_latest="2099-01-01"),
    _parcel("ups", days=None),
    _parcel("amazon", "delivered"),
]


@pytest.mark.parametrize(
    ("waiting", "lines", "words"),
    [
        (2, FIVE[:2], "2 parcels · Hermes today 14:00–16:00"),  # noqa: RUF001
        (1, [_parcel("dhl", days=1)], "1 parcel · DHL tomorrow"),
        (1, [_parcel("ups", days=0, until="12:00")], "1 parcel · UPS today by 12:00"),
        (1, [_parcel("hermes", "ready_for_pickup", None)], "1 parcel · Hermes ready for pickup"),
        (1, [_parcel("dpd", days=None)], "1 parcel · on the way"),
        (1, [_parcel("dpd", days=-1, overdue=True)], "1 parcel · on the way"),
        (
            2,
            [_parcel("dpd", days=-1, overdue=True), _parcel("dhl", days=1)],
            "2 parcels · DHL tomorrow",
        ),
        (0, [_parcel("dhl", "delivered")], "Parcel delivered"),
        (
            2,
            [_parcel("dhl", "not_delivered"), _parcel("dpd", days=1)],
            "2 parcels · DPD tomorrow",
        ),
        (
            2,
            [_parcel("hermes", "ready_for_pickup", None), _parcel("dhl", "out_for_delivery")],
            "2 parcels · DHL today",
        ),
        (
            2,
            [_parcel("hermes", "ready_for_pickup", None), _parcel("dhl", days=1)],
            "2 parcels · Hermes ready for pickup",
        ),
        (  # out for delivery without a day: before a shop and a later day, as on the page
            3,
            [
                _parcel("hermes", "ready_for_pickup", None),
                _parcel("dhl", days=5),
                _parcel("dpd", "out_for_delivery", None),
            ],
            "3 parcels · DPD on the way",
        ),
        (  # a window of today before "by" a day whose first day has come
            2,
            [
                _parcel("dpd", days=-1, day_latest=0),
                _parcel("ups", days=0, until="12:00"),
            ],
            "2 parcels · UPS today by 12:00",
        ),
    ],
)
def test_the_parcel_chip(browser: Browser, waiting: int, lines: list[Any], words: str) -> None:
    card = wall(browser)
    _show(card, waiting, lines)
    assert card.text(".chip.pk") == words
    quiet(card)


def test_no_parcel_no_chip(browser: Browser) -> None:
    card = wall(browser)
    assert card.js("all('.chip.pk').length") == 0
    _show(card, 0, [])
    assert card.js("all('.chip.pk').length") == 0


def test_the_parcel_chip_in_german_and_it_opens_the_page(browser: Browser) -> None:
    card = wall(browser)
    card.js("language = 'de'")
    _show(card, 2, FIVE[:2])
    assert card.text(".chip.pk") == "2 Pakete · Hermes heute 14:00–16:00"  # noqa: RUF001
    card.js("sr('.chip.pk').click()")
    assert card.js("location.pathname") == "/cave-heating/parcels"
    # What the frontend's back arrow looks at: without a `from` it leads to the start view.
    assert card.js("history.state?.from !== undefined")
    assert card.calls() == []


@pytest.mark.parametrize("look", ["wall", "neon"])
def test_a_tap_on_the_parcel_chip_and_back(browser: Browser, look: str) -> None:
    card = wall(browser) if look == "wall" else looked(browser, look, every(browser))
    _show(card, 2, FIVE[:2])
    before = card.js("location.pathname")
    card.page.click(".chip.pk")
    assert card.js("locations.at(-1)") == "/cave-heating/parcels"
    card.js("history.back()")
    card.wait(100)
    assert card.js("location.pathname") == before
    quiet(card)


@pytest.mark.parametrize("size", SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
@pytest.mark.parametrize("count", [0, 1, 5])
def test_the_parcel_chip_fits_every_screen(
    browser: Browser, size: tuple[int, int], count: int
) -> None:
    card = wall(browser, size=size, touch=size[0] < 1000)
    card.js("language = 'de'")
    _show(card, count, FIVE[:count])
    assert card.js("all('.chip.pk').length") == (1 if count else 0)
    outside = card.js(
        """(() => { const c = card.getBoundingClientRect(); return all('.chip.pk, .chip.pk span')
          .filter(e => { const r = e.getBoundingClientRect(); return r.left < c.left - 1
            || r.right > c.right + 1 || e.scrollWidth > e.clientWidth + 1 && e.clientWidth; })
          .map(e => e.textContent); })()"""
    )
    assert outside == []
    assert card.js("w => document.documentElement.scrollWidth <= w", size[0])
    quiet(card)


def test_a_parcels_text_with_markup_is_shown_as_text(browser: Browser) -> None:
    card = wall(browser)
    _show(card, 1, [_parcel(MARKUP, days=0, **{"from": MARKUP, "until": MARKUP})])
    assert card.js("all('img, b img, script').length") == 0
    assert card.js("window.pwned === undefined")
    assert MARKUP in card.text(".chip.pk")
    quiet(card)


# ----------------------------------------------------------------- the indoor camera (WP74)


def words_of(*parts: str) -> list[list[str]]:
    """The generator's ``words`` of these parts of the wall, in both languages."""
    english = render_dashboard._wall_words(parts)
    with speaking("de"):
        return english + render_dashboard._wall_words(parts)


def camera_config(**camera: str) -> dict[str, Any]:
    """The wall's configuration with one made-up camera, as the generator writes it."""
    config = cards.wall_config()
    return config | {
        "words": config["words"] + words_of("cameras"),
        "camera_pause": "input_boolean.cave_camera_pause",
        "cameras": [
            {
                "name": MARKUP,
                "detection": "switch.hall_detection",
                "motion": "event.hall_motion",
                "live": "camera.hall",
            }
            | camera
        ],
    }


def test_the_camera_is_always_on_the_wall_and_says_what_it_does(browser: Browser) -> None:
    card = cards.open_card(browser, "wall", camera_config())
    selector = "[data-more='camera.hall']"
    for occupied, detection, motion, words in [
        ("on", "off", "unknown", "not watching"),
        ("unknown", "off", "unknown", "not watching"),
        ("on", "unavailable", "unknown", "Not reachable"),
        ("off", "off", "unavailable", "not watching"),
        ("off", "unavailable", "unavailable", "Not reachable"),
        ("off", "on", "unavailable", "reports nothing"),
        ("on", "on", "unavailable", "reports nothing"),
        ("on", "on", "unknown", "watching"),
    ]:
        card.js(
            "([o, d, m]) => { S('binary_sensor.cave_home_occupied', o); "
            "S('switch.hall_detection', d); S('event.hall_motion', m); push(); }",
            [occupied, detection, motion],
        )
        card.wait(100)
        assert card.js("q => all(q).length", selector) == 1, (occupied, detection)
        assert card.js("q => sr(q + ' small').textContent", selector) == words
    assert MARKUP in card.text(selector)
    assert card.js("all('img, video, iframe').length") == 0
    card.js("q => sr(q).click()", selector)
    assert card.js("events") == ["camera.hall"]
    assert card.calls() == []
    quiet(card)


#: Where the tiles under the record stand, in the order of the document.
TILES = """all('.acts .act, .acts .lines').filter(e => e.checkVisibility())
  .map(e => { const b = e.getBoundingClientRect();
    return [Math.round(b.top), Math.round(b.left)]; })"""


@pytest.mark.parametrize("lamps", range(7))
@pytest.mark.parametrize("tv", [False, True], ids=["no TV", "TV"])
@pytest.mark.parametrize("name", ["wall", "neon"])
def test_an_odd_camera_costs_the_neon_look_no_row(
    browser: Browser, name: str, tv: bool, lamps: int
) -> None:
    """In the neon look, whose settings are a tab, it goes beside the mode tile. The order of the
    document stays the order on the screen."""
    rows = []
    for count in (0, 1, 2):
        config = cards.full_config(name)
        lamp, camera = config["lamps"][0], config["cameras"][0]
        config["lamps"] = [lamp | {"entity": f"switch.lamp_{n}"} for n in range(lamps)]
        config["cameras"] = [camera] * count
        if not tv:
            del config["tv"]
        card = cards.open_card(browser, name, config)
        found = []
        for mode in ("auto", "off"):  # the heating's tile is another button while it is off
            card.js("m => { S('select.cave_home_mode', m); push(); }", mode)
            places = card.js(TILES)
            assert places == sorted(places), (count, mode)
            found.append(len({top for top, _ in places}))
        assert found[0] == found[1], count
        rows.append(found[0])
    more = [n // 2 for n in (0, 1, 2)] if name == "neon" else [0, 1, 1]
    assert rows == [rows[0] + extra for extra in more]


def crowded_wall() -> dict[str, Any]:
    """The wall with the most tiles these tests know: twelve lamps, the TV, "Everything off" and
    "Good night", the heating's and the settings' buttons and two cameras."""
    cameras = cards.camera_wall_config()
    config = cards.wall_config(12, good_night=True)
    config |= {key: cameras[key] for key in ("camera_pause", "cameras")}
    config["tv"] = {"entity": "media_player.tv", "name": "Living room TV",
                    "off": "input_button.cave_tv_off", "apps": []}  # fmt: skip
    config["words"] = config["words"] + words_of("tv", "cameras")
    return config


@pytest.mark.parametrize("size", [*SIZES, (1280, 752), (1024, 600), (960, 540)], ids=str)
def test_the_crowded_wall_holds_its_cameras_while_somebody_is_home(
    browser: Browser, size: tuple[int, int]
) -> None:
    """Somebody home and no camera watching: the tiles are there, every button can be reached,
    nothing lies over minus and plus, nothing scrolls sideways, and the card is laid out as while
    nobody is home."""
    config = crowded_wall()
    card = cards.open_card(browser, "wall", config, size=size, touch=size[0] < 1300)
    card.js(
        """e => { S(e, 'heat', {temperature: 18, current_temperature: 21, min_temp: 8,
          max_temp: 28, reason: 'override'}); S('switch.hall_detection', 'off');
          S('switch.cellar', 'off'); S('media_player.tv', 'on');
          S('binary_sensor.cave_home_occupied', 'on'); push(); }""",
        config["rooms"][0]["climate"],
    )
    card.wait(300)
    tiles = ".acts .act:has([icon='mdi:cctv']) small"
    assert card.texts(tiles) == ["not watching", "not watching"]
    at_home = card.js(BOXES, ".disc, .act, .room")

    assert card.js(UNDER_MINUS_AND_PLUS) == []
    unreached = card.js(
        """all('[data-lamp], [data-press], .acts .act').filter(b => {
          b.scrollIntoView({block: 'center'}); const r = b.getBoundingClientRect();
          const x = r.x + r.width / 2, y = r.y + r.height / 2;
          return !b.contains(card.shadowRoot.elementFromPoint(x, y)) || r.height < 43.5;
        }).map(b => b.textContent.trim())"""
    )
    assert unreached == []
    assert card.js("w => document.documentElement.scrollWidth <= w", size[0])

    card.js("sr('.w').scrollTop = 0; window.scrollTo(0, 0)")
    card.js("S('binary_sensor.cave_home_occupied', 'off'); push();")
    card.wait(300)
    assert card.js(BOXES, ".disc, .act, .room") == at_home
    quiet(card)


def test_a_camera_off_the_network_is_not_reachable_on_the_wall(browser: Browser) -> None:
    card = cards.open_card(browser, "wall", camera_config(network="device_tracker.hall"))
    selector = "[data-more='camera.hall']"
    for network, words in [("not_home", "Not reachable"), ("home", "reports nothing")]:
        card.js(
            "n => { S('binary_sensor.cave_home_occupied', 'off'); S('event.hall_motion', "
            "'unavailable'); S('switch.hall_detection', 'on'); S('device_tracker.hall', n); "
            "push(); }",
            network,
        )
        card.wait(100)
        assert words in card.text(selector)
    quiet(card)


def test_a_live_picture_that_is_no_camera_is_refused(browser: Browser) -> None:
    card = cards.open_card(browser, "wall", None)
    refused = card.js(
        """c => { try { document.createElement('cave-wall-card').setConfig(c); return false; }
          catch (e) { return true; } }""",
        camera_config(live="lock.front_door"),
    )
    assert refused


# ----------------------------------------------------------------- the bin days (WP81)


def _bins(card: cards.Card, days: int | None, *bins: tuple[str, int | None]) -> None:
    """``sensor.cave_bins`` with the next collection ``days`` from today."""

    def day(count: int | None) -> str | None:
        return None if count is None else _day(count)

    card.page.clock.set_fixed_time(LATE)
    listed = [{"name": name, "date": day(count)} for name, count in bins]
    card.js(
        "([s, b]) => { S('sensor.cave_bins', s, {bins: b}); push(); }",
        [day(days) or "unknown", listed],
    )
    card.wait(100)


TWO = [("Paper", 1), ("Organic", 1), ("Residual waste", 8)]
LOOKS = pytest.mark.parametrize("look", ["wall", "neon"])


def looked(
    browser: Browser, look: str, config: dict[str, Any] | None = None, **options: Any
) -> cards.Card:
    return cards.open_card(browser, look, config or cards.wall_config(), **options)


@pytest.mark.parametrize(
    ("days", "bins", "english", "german"),
    [
        (1, TWO, "Tomorrow: Paper, Organic", "Morgen: Paper, Organic"),
        (0, [("Paper", 0)], "Today: Paper", "Heute: Paper"),
        (None, [("Paper", None)], "No bin dates left", "Keine Abholtermine mehr"),
    ],
)
@LOOKS
def test_the_bins_chip(
    browser: Browser,
    look: str,
    days: int | None,
    bins: list[tuple[str, int | None]],
    english: str,
    german: str,
) -> None:
    card = looked(browser, look)
    _bins(card, days, *bins)
    assert card.text(".chip.bins") == english
    card.js("language = 'de'")
    _bins(card, days, *bins)
    assert card.text(".chip.bins") == german
    card.js("sr('.chip.bins').click()")
    assert card.js("location.pathname") == "/cave-heating/more"
    assert card.calls() == []
    quiet(card)


@LOOKS
def test_no_collection_today_or_tomorrow_no_chip(browser: Browser, look: str) -> None:
    card = looked(browser, look)
    assert card.js("all('.chip.bins').length") == 0
    _bins(card, 2, ("Paper", 2))
    assert card.js("all('.chip.bins').length") == 0
    card.js("S('sensor.cave_bins', 'unavailable'); push()")
    assert card.js("all('.chip.bins').length") == 0


@pytest.mark.parametrize("size", SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
@LOOKS
def test_the_bins_chip_fits_every_screen_and_shows_markup_as_text(
    browser: Browser, look: str, size: tuple[int, int]
) -> None:
    card = looked(browser, look, size=size, touch=size[0] < 1000)
    _bins(card, 1, (MARKUP, 1), ("Residual waste with a long name", 1))
    assert MARKUP in card.text(".chip.bins")
    assert card.js("all('img, b img, script').length") == 0
    outside = card.js(
        """(() => { const c = card.getBoundingClientRect();
          return all('.chip.bins, .chip.bins span').filter(e => {
            const r = e.getBoundingClientRect(); return r.left < c.left - 1
            || r.right > c.right + 1 || e.scrollWidth > e.clientWidth + 1 && e.clientWidth; })
          .map(e => e.textContent); })()"""
    )
    assert outside == []
    assert card.js("w => document.documentElement.scrollWidth <= w", size[0])
    quiet(card)


@pytest.mark.parametrize("language", ["en", "de"])
@pytest.mark.parametrize("size", SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
def test_bins_parcels_and_a_camera_share_the_neon_card(
    browser: Browser, size: tuple[int, int], language: str
) -> None:
    card = looked(browser, "neon", every(browser), size=size, touch=size[0] < 1000)
    card.js("l => { language = l; S('binary_sensor.cave_home_occupied', 'off'); }", language)
    card.js("push()")
    _bins(card, 1, ("Residual waste with a long name", 1), ("Organic", 1))
    _show(card, 5, FIVE)
    parts = [".chip.bins", ".chip.pk", ".acts [data-more='camera.hall']"]
    card.wait(300)
    boxes = card.js(
        """q => q.map(s => { const e = sr(s), r = e.getBoundingClientRect();
          return {left: r.left, right: r.right, top: r.top, bottom: r.bottom,
                  cut: e.scrollWidth > e.clientWidth + 1}; })""",
        parts,
    )
    width = card.js("card.getBoundingClientRect().right")
    for part, box in zip(parts, boxes, strict=True):
        assert box["bottom"] - box["top"] >= 43.5, (part, box)
        assert box["left"] >= -1, (part, box)
        assert box["right"] <= width + 1, (part, box)
        assert not box["cut"], (part, box)
    for i, one in enumerate(boxes):
        for other in boxes[i + 1 :]:
            assert (
                one["right"] <= other["left"] + 1
                or other["right"] <= one["left"] + 1
                or one["bottom"] <= other["top"] + 1
                or other["bottom"] <= one["top"] + 1
            ), (one, other)
    small = card.js(
        """all('.stat button').map(e => [e.textContent, e.getBoundingClientRect().height])
          .filter(([_, height]) => height < 43.5)"""
    )
    assert small == []
    assert faint(card, least=10) == []  # a low screen shows fewer texts
    quiet(card)


@pytest.mark.parametrize("language", ["en", "de"])
def test_the_chips_do_not_make_the_neon_card_scroll_on_a_small_tablet(
    browser: Browser, language: str
) -> None:
    """1280 x 800, where the wall card fits too."""
    card = looked(
        browser,
        "neon",
        cards.wall_config(3, True),
        size=(1280, 800),
        before=f"language='{language}'",
    )
    _bins(card, 1, ("Paper", 1), ("Organic", 1))
    _show(card, 5, FIVE)
    card.wait(300)
    assert card.js("sr('.w').scrollHeight <= sr('.w').clientHeight + 1")


#: The buttons that are shown and have no name: neither a label nor text of their own.
JS_UNNAMED = """all('button').filter(b => b.checkVisibility()
    && !(b.getAttribute('aria-label') || b.innerText).trim()).map(b => b.outerHTML.slice(0, 90))"""


@pytest.mark.parametrize("language", ["en", "de"])
@pytest.mark.parametrize("size", SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
def test_every_button_of_the_neon_card_has_a_name(
    browser: Browser, size: tuple[int, int], language: str
) -> None:
    """On a narrow screen only the present tab shows its word."""
    card = three(
        browser, every(browser), size=size, touch=size[0] < 1000, before=f"language='{language}'"
    )
    card.js("S('binary_sensor.cave_home_occupied', 'off'); push()")
    card.wait(300)
    assert card.js(JS_UNNAMED) == []
    names = card.js("all('.tab').map(e => e.getAttribute('aria-label'))")
    words = {
        "en": ["Rooms", "Settings", "Maintenance"],
        "de": ["Räume", "Einstellungen", "Wartung"],
    }
    assert names == words[language]


@pytest.mark.parametrize("size", [(1280, 800), (1024, 640), (1920, 1080), PHONE, (360, 740)])
@LOOKS
def test_every_chip_that_opens_something_is_high_enough_for_a_finger(
    browser: Browser, look: str, size: tuple[int, int]
) -> None:
    card = looked(browser, look, size=size, touch=size[0] < 1000)
    _show(card, 1, FIVE[:1])
    _bins(card, 1, ("Paper", 1))
    _warned(card, [_line("storm", 3)], rooms=[])
    chips = "all('button.chip.pk, button.chip.bins, button.chip.dwd').length"
    assert card.js(chips) >= 3
    assert card.js("all('button.chip.dwd').length") >= 1
    low = card.js("""all('button.chip').filter(e => e.getBoundingClientRect().height < 43.5)
      .map(e => `${e.textContent}: ${e.getBoundingClientRect().height}`)""")
    assert low == []
    quiet(card)


# ----------------------------------------------------------------- the plan


# What a machine's symbol and words cover of a room's temperature and target.
HIDDEN_BY_A_MACHINE = """() => all('.r:not(.other) .v span').flatMap(t => all('.dev i, .dev span')
  .filter(x => { const a = t.getBoundingClientRect(), b = x.getBoundingClientRect();
    return a.width && Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1
      && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 1; }).map(() => t.textContent))"""


@pytest.mark.parametrize("height", [370, 90], ids=["low in the room", "high in the room"])
@pytest.mark.parametrize("name", ["plan", "neon-plan"])
def test_a_machine_covers_no_rooms_target_on_a_narrow_phone(
    browser: Browser, name: str, height: int
) -> None:
    config = config_of(name)
    config["floors"][0]["machines"][0]["at"] = [820, height]
    card = cards.open_card(
        browser,
        name,
        config,
        size=(360, 640),
        before="S('sensor.cave_laundry_dryer', 'running', {started: new Date().toISOString()})",
    )
    assert "Target 18°" in card.texts(".r .v .s span")
    assert card.js(HIDDEN_BY_A_MACHINE) == []


# The temperature, target and humidity that a symbol or a switch covers, as the card draws them,
# and then with every room's values back in the middle.
HIDDEN_AND_CENTRED = """() => { const covered = () => all('.r:not(.other)').flatMap((room, n) =>
    [...room.querySelectorAll('.t, .s span')].filter(t => all('.dev i, .dev span, .sw').some(x => {
      const a = t.getBoundingClientRect(), b = x.getBoundingClientRect();
      return Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1
        && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 1; }))
      .map(t => n + ' ' + t.textContent));
  const now = covered(); all('.r').forEach(r => r.classList.remove('up', 'down'));
  return [now, covered()]; }"""
# The invented bedroom is [520, 20, 460, 420]: what stands in it.
BEDROOMS = {
    "a machine high, the guest switch at its default place": {
        "machines": [[820, 90]],
        "switch": True,
    },
    "a machine low, the guest switch at its default place": {
        "machines": [[820, 370]],
        "switch": True,
    },
    "a machine high, a lamp low": {"machines": [[820, 90]], "lamp": [640, 360]},
    "a machine low, a lamp high": {"machines": [[820, 370]], "lamp": [640, 80]},
    "two machines, high and low": {"machines": [[820, 90], [640, 370]]},
}


@pytest.mark.parametrize("size", [(360, 640), (412, 915), (1024, 640), (1280, 800)])
@pytest.mark.parametrize("room", BEDROOMS)
@pytest.mark.parametrize("name", ["plan", "neon-plan"])
def test_moving_a_rooms_values_covers_nothing_more(
    browser: Browser, name: str, room: str, size: tuple[int, int]
) -> None:
    config = config_of(name)
    floor, there = config["floors"][0], BEDROOMS[room]
    machine = floor["machines"][0]
    floor["machines"] = [
        {
            **machine,
            "at": at,
            "entity": f"sensor.cave_laundry_dryer{'_2' * number}",
            "emptied": f"button.cave_laundry_dryer{'_2' * number}_emptied",
        }
        for number, at in enumerate(there["machines"])
    ]
    if "lamp" in there:
        floor["lamps"][0]["at"] = there["lamp"]
    if "switch" in there:
        floor["rooms"][1]["switch"] = {"entity": "input_boolean.made_up_guest"}
    card = cards.open_card(browser, name, config, size=size)
    now, centred = card.js(HIDDEN_AND_CENTRED)
    assert set(now) <= set(centred)


@pytest.mark.parametrize("name", ["plan", "neon-plan"])
def test_a_tap_on_a_room_of_the_plan_opens_its_page(browser: Browser, name: str) -> None:
    card = made(browser, name)
    card.js("sr('button.r[data-go=\"/cave-heating/room-bedroom\"]').click()")
    assert card.js("location.pathname") == "/cave-heating/room-bedroom"
    card.js("sr('button.r[data-more=\"sensor.hall_temperature\"]').click()")
    assert card.js("events") == ["sensor.hall_temperature"]
    assert card.calls() == []


@pytest.mark.parametrize("name", ["plan", "neon-plan"])
def test_the_guest_switch_and_a_lamp_toggle_only_themselves(browser: Browser, name: str) -> None:
    card = made(browser, name)
    assert card.text("[data-switch='input_boolean.guest_mode']") == "Guest mode off"
    card.js("sr(\"[data-switch='input_boolean.guest_mode']\").click()")
    card.js("sr(\"[data-switch='switch.lamp_1']\").click()")
    assert card.calls() == [
        ("homeassistant", "toggle", {"entity_id": "input_boolean.guest_mode"}),
        ("homeassistant", "toggle", {"entity_id": "switch.lamp_1"}),
    ]


@pytest.mark.parametrize("name", ["plan", "neon-plan"])
def test_holding_a_lamp_shows_it_and_does_not_switch_it(browser: Browser, name: str) -> None:
    card = made(browser, name)
    x, y = card.js("centre(\"[data-switch='switch.lamp_1']\")")[:2]
    card.page.mouse.move(x, y)
    card.page.mouse.down()
    card.wait(650)
    card.page.mouse.up()
    card.wait(150)
    assert card.js("events") == ["switch.lamp_1"]
    assert card.calls() == []


@pytest.mark.parametrize("name", ["plan", "neon-plan"])
def test_the_plan_draws_what_it_is_given(browser: Browser, name: str) -> None:
    card = made(browser, name)
    assert card.js("all('.x').length") == 1
    assert card.js("all('path.mk').length") == 1
    assert card.js("all('path.cur').length") == 1
    assert card.texts(".lab") == ["Entrance"]
    assert card.texts(".r.other .n") == ["Neighbour"]
    assert card.js("all('.r.other .v').length") == 0
    assert "20.6" in card.text("button.r[data-go='/cave-heating/room-living_room']")
    quiet(card)


@pytest.mark.parametrize("name", ["wall", "plan", "neon", "neon-plan"])
@pytest.mark.parametrize("size", SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
def test_nothing_is_cut_off_and_every_target_is_large_enough(
    browser: Browser, name: str, size: tuple[int, int]
) -> None:
    card = made(browser, name, size=size, touch=size[0] < 1000)
    assert card.js("w => document.documentElement.scrollWidth <= w", size[0])
    small = card.js(
        """all('button').filter(b => { const r = b.getBoundingClientRect(), s = getComputedStyle(b);
          return s.visibility !== 'hidden' && r.width && (r.width < 43.5 || r.height < 43.5); })
          .map(b => [b.className, b.textContent.trim(), Math.round(b.getBoundingClientRect().width),
            Math.round(b.getBoundingClientRect().height)])"""
    )
    assert small == []
    outside = card.js(
        """(() => { const c = card.getBoundingClientRect(); return all('button, .chip, .fl, .r')
          .filter(e => { const r = e.getBoundingClientRect(); return r.width && (r.left < c.left - 1 || r.right > c.right + 1); })
          .map(e => e.className); })()"""  # noqa: E501
    )
    assert outside == []
    quiet(card)


def graphs(card: cards.Card) -> list[bool]:
    """Whether each of the dial's two graphs has a line."""
    drawn: list[bool] = card.js("all('.g1, .g2').map(e => e.innerHTML.includes('<path'))")
    return drawn


@pytest.mark.parametrize("watched", ["one watched room", "a thermostat that goes away"])
def test_the_dials_graphs_are_drawn_again_in_a_home_of_one_or_two_rooms(
    browser: Browser, watched: str
) -> None:
    """The dial's frame is built anew each time; its graphs are to be filled each time."""
    config = cards.wall_config()
    heated, other = config["rooms"][0], config["rooms"][-1]
    two = watched == "one watched room"
    config["rooms"] = [heated, other] if two else [heated]
    card = cards.open_card(browser, "wall", config)
    card.wait(300)
    for _ in range(2):
        if two:
            card.page.locator("cave-wall-card [data-room='1']").click()
        else:
            card.js("e => { S(e, 'unavailable'); push(); }", heated["climate"])
        card.wait(200)
        assert graphs(card) == [True, True]
        if two:
            card.page.locator("cave-wall-card [data-room='0']").click()
        else:
            card.js("e => { S(e, 'heat', {temperature: 18}); push(); }", heated["climate"])
        card.wait(200)
    quiet(card)


# ------------------------------------------------ the two buttons of work package 76


def night(browser: Browser, **options: Any) -> cards.Card:
    return cards.open_card(browser, "wall", cards.wall_config(3, good_night=True), **options)


def lines(card: cards.Card) -> list[str]:
    return card.texts(".lines")


def test_each_button_presses_its_own_helper_and_nothing_else(browser: Browser) -> None:
    card = night(browser)
    assert card.texts("[data-press]") == ["Everything off", "Good night"]
    for button in ("cave_everything_off", "cave_good_night"):
        card.js("q => sr(q).click()", f"[data-press='input_button.{button}']")
        assert card.calls() == [("input_button", "press", {"entity_id": f"input_button.{button}"})]
    quiet(card)


def test_without_good_night_there_is_one_button_and_no_word_of_windows(browser: Browser) -> None:
    card = wall(browser)
    assert card.texts("[data-press]") == ["Everything off"]
    assert lines(card) == ["No lamp is on."]


def test_the_lines_name_lamps_on_and_unreachable_and_open_windows(browser: Browser) -> None:
    card = night(browser)
    card.js(
        """() => { S('switch.lamp_1', 'on'); S('switch.lamp_2', 'unavailable');
          S('switch.lamp_3', 'on');
          S('sensor.cave_open_windows', '2', {watched: [{id: 'a'}, {id: 'b'}], rooms: [
            {id: 'a', name: 'Study', source: 'contact'},
            {id: 'b', name: 'Loft', source: 'guess'}]}); push(); }"""
    )
    lamps_line, windows_line = lines(card)
    assert lamps_line == "On: Lamp 1, Lamp 3 (stays on). Not reachable: Lamp 2."
    assert windows_line.startswith("Window open: Study. Maybe open: Loft.")
    assert "No open window known" not in windows_line
    assert "Watched: 2 of " in windows_line


def test_no_open_window_is_never_all_windows_closed(browser: Browser) -> None:
    card = night(browser)
    total = cards.wall_config(3, good_night=True)["good_night"]["rooms"]
    assert lines(card)[1] == f"No open window known. Watched: 0 of {total} rooms."
    card.js(
        """n => { S('sensor.cave_open_windows', '0',
          {rooms: [], watched: [...Array(n).keys()].map(id => ({id}))}); push(); }""",
        total,
    )
    assert lines(card)[1] == "No open window known."
    assert "closed" not in " ".join(lines(card)).lower()


def test_a_name_with_markup_in_the_lines_is_shown_as_text(browser: Browser) -> None:
    config = cards.wall_config(3, good_night=True)
    config["lamps"][0]["name"] = MARKUP
    card = cards.open_card(browser, "wall", config)
    card.js(
        """m => { S('switch.lamp_1', 'on'); S('sensor.cave_open_windows', '1',
          {watched: [], rooms: [{id: 'a', name: m, source: 'contact'}]}); push(); }""",
        MARKUP,
    )
    assert all(MARKUP in line for line in lines(card))
    assert card.js("all('.lines *, img').length") == 0
    assert card.js("window.pwned === undefined")
    quiet(card)


@pytest.mark.parametrize("size", SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
def test_the_buttons_and_lines_fit_at_every_size(browser: Browser, size: tuple[int, int]) -> None:
    card = night(browser, size=size, touch=size[0] < 1000)
    card.js(
        """() => { for (const n of [1, 2, 3]) S(`switch.lamp_${n}`, 'on');
          S('sensor.cave_open_windows', '1', {watched: [],
            rooms: [{id: 'a', name: 'Living room', source: 'contact'}]}); push(); }"""
    )
    assert card.js("w => document.documentElement.scrollWidth <= w", size[0])
    assert card.js(
        """width => all('[data-press], .lines').every(e => { const r = e.getBoundingClientRect();
          return r.width && r.height >= 12 && e.scrollWidth <= e.clientWidth + 1 && r.left >= 0
          && r.right <= width; })""",
        size[0],
    )


BOXES = """q => all(q).map(e => { const r = e.getBoundingClientRect();
  return [r.left, r.top, r.right, r.bottom].map(Math.round); })"""


@pytest.mark.parametrize("size", SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
def test_the_buttons_and_lines_cover_nothing(browser: Browser, size: tuple[int, int]) -> None:
    """The dial and what stands under it are where they are without the two buttons, or the page
    scrolls; the buttons and lines lie over no other part of the card."""
    card = night(browser, size=size, touch=size[0] < 1000)
    card.js("() => { for (const n of [1, 2, 3]) S(`switch.lamp_${n}`, 'on'); push(); }")
    others = card.js(BOXES, ".disc, .act:not([data-press]), .room, .chip, .clock")
    for left, top, right, bottom in card.js(BOXES, "[data-press], .lines"):
        for other in others:
            assert right <= other[0] or left >= other[2] or bottom <= other[1] or top >= other[3]
    plain = cards.wall_config(3)
    del plain["everything_off"]
    before = cards.open_card(browser, "wall", plain, size=size, touch=size[0] < 1000)
    assert card.js(BOXES, ".disc") == before.js(BOXES, ".disc")


# A tap on the middle and near each edge of a button lands on it: nothing lies over it.
COVERED = """q => all(q).filter(b => getComputedStyle(b).visibility !== 'hidden'
    && b.getClientRects().length).flatMap(b => {
  const r = b.getBoundingClientRect(), x = r.x + r.width / 2, y = r.y + r.height / 2;
  return [[x, y], [r.left + 3, y], [r.right - 3, y], [x, r.top + 3], [x, r.bottom - 3]]
    .filter(p => !b.contains(card.shadowRoot.elementFromPoint(...p)))
    .map(p => [b.textContent.trim() || b.dataset.step, Math.round(r.width), Math.round(r.height),
      ...p.map(Math.round)]); })"""


@pytest.mark.parametrize("count", [3, 4, 6])
@pytest.mark.parametrize("size", [(1280, 800), (1280, 752), (1024, 640)], ids=str)
def test_every_lamp_and_every_button_of_the_dial_can_be_tapped(
    browser: Browser, size: tuple[int, int], count: int
) -> None:
    config = cards.wall_config(count, good_night=True)
    card = cards.open_card(browser, "wall", config, size=size, touch=True)
    climate = config["rooms"][0]["climate"]
    card.js(
        """e => { S(e, 'heat', {temperature: 18, current_temperature: 21, min_temp: 8,
          max_temp: 28, reason: 'override'}); push(); }""",
        climate,
    )
    assert card.js("all('[data-lamp]').length") == count
    assert card.js("all('.disc button').length") >= 7  # title, minus, plus, presets, resume
    assert card.js(COVERED, "[data-lamp], .disc button") == []


# ------------------------------------------------------- the dial on a small screen (issue 249)

# Screens whose dial is too small for all it holds, with the number of lamps that makes it so; a
# phone; and two so low that the dial stops shrinking and the card scrolls.
SMALL = [
    ((960, 540), 3),
    ((1024, 600), 4),
    ((1024, 640), 8),
    (PHONE, 3),
    ((960, 540), 12),
    ((960, 501), 12),
]

# For minus and plus: what else lies where they are, and what a tap on them lands on, at their
# middle and near each edge, once they are scrolled to.
UNDER_MINUS_AND_PLUS = """(() => {
  const box = e => e.getBoundingClientRect();
  const others = all('.pre, .res, [data-preset], [data-resume], [data-lamp], [data-press], '
    + '.act, .lines').filter(e => box(e).width && getComputedStyle(e).visibility !== 'hidden');
  return all('[data-step]').flatMap(b => {
    b.scrollIntoView({block: 'center'});
    const r = box(b), x = r.x + r.width / 2, y = r.y + r.height / 2;
    const over = others.filter(e => { const o = box(e);
      return o.left < r.right && o.right > r.left && o.top < r.bottom && o.bottom > r.top; })
      .map(e => [b.dataset.step, 'under', e.className || e.textContent]);
    const hit = [[x, y], [r.left + 8, y], [r.right - 8, y], [x, r.top + 3], [x, r.bottom - 3]]
      .filter(p => !b.contains(card.shadowRoot.elementFromPoint(...p)))
      .map(p => [b.dataset.step, 'not hit', ...p.map(Math.round)]);
    return over.concat(hit);
  });
})()"""


def by_hand(browser: Browser, count: int, **options: Any) -> cards.Card:
    """The wall card with a room set by hand, so that "Back to the schedule" shows too."""
    config = cards.wall_config(count, good_night=True)
    card = cards.open_card(browser, "wall", config, **options)
    card.js(
        """e => { S(e, 'heat', {temperature: 18, current_temperature: 21, min_temp: 8,
          max_temp: 28, reason: 'override'}); push(); }""",
        config["rooms"][0]["climate"],
    )
    card.wait(100)
    return card


@pytest.mark.parametrize("line_height", ["normal", "1.6"])  # 1.6: what Home Assistant sets
@pytest.mark.parametrize(
    ("size", "count"), SMALL, ids=[f"{w}x{h}-{n}-lamps" for (w, h), n in SMALL]
)
def test_nothing_lies_over_minus_and_plus(
    browser: Browser, size: tuple[int, int], count: int, line_height: str
) -> None:
    card = by_hand(
        browser,
        count,
        size=size,
        touch=True,
        before=f"document.getElementById('host').style.lineHeight = '{line_height}'",
    )
    assert card.js("all('[data-step]').length") == 2
    assert card.js(UNDER_MINUS_AND_PLUS) == []
    before = card.js("card._target(card._st(card._c.rooms[0].climate))")
    card.js("sr('[data-step=\"1\"]').scrollIntoView({block: 'center'})")
    card.page.touchscreen.tap(*card.js("centre('[data-step=\"1\"]')")[:2])
    card.wait(1300)
    assert [(s, d.get("temperature")) for _, s, d in card.calls()] == [
        ("set_temperature", before + 0.5)
    ]
    quiet(card)


def shown_at_the_foot(card: cards.Card) -> list[bool]:
    """Whether the presets and "Back to the schedule" are on the screen."""
    found: list[bool] = card.js(
        "['[data-preset]', '[data-resume]'].map(q => sr(q).getClientRects().length > 0)"
    )
    return found


@pytest.mark.parametrize(
    ("size", "count", "shown"),
    [
        ((1280, 800), 8, [True, True]),
        (PHONE, 3, [True, True]),
        ((960, 540), 3, [False, True]),
        ((960, 501), 12, [False, False]),
    ],
)
def test_the_foot_of_the_dial_is_left_out_only_where_it_would_reach_minus_and_plus(
    browser: Browser, size: tuple[int, int], count: int, shown: list[bool]
) -> None:
    card = by_hand(browser, count, size=size, touch=True)
    assert shown_at_the_foot(card) == shown


def test_the_presets_come_back_when_the_dial_grows(browser: Browser) -> None:
    card = by_hand(browser, 3, size=(960, 540))
    assert shown_at_the_foot(card) == [False, True]
    card.page.set_viewport_size({"width": 1280, "height": 800})
    card.wait(200)
    assert shown_at_the_foot(card) == [True, True]
    card.page.set_viewport_size({"width": 960, "height": 540})
    card.wait(200)
    assert shown_at_the_foot(card) == [False, True]
    quiet(card)


@pytest.mark.parametrize("size", [(960, 540), (960, 501)], ids=str)
def test_where_the_smallest_dial_does_not_fit_a_swipe_reaches_every_lamp_and_button(
    browser: Browser, size: tuple[int, int]
) -> None:
    # A short date takes one line less, and at 501 pixels everything fits: the longest there is.
    longest = datetime(2026, 9, 23, 9)
    card = by_hand(browser, 12, size=size, touch=True, now=longest)
    assert card.text(".clock").endswith("Wednesday 23 September")
    assert card.js("sr('.w').scrollHeight > sr('.w').clientHeight")
    swipe(card, [(100, 450 - step * 25) for step in range(15)])  # over the rooms
    assert card.js("sr('.w').scrollTop") > 0
    unreached = card.js(
        """all('[data-lamp], [data-press], [data-mode]').filter(b => {
          b.scrollIntoView({block: 'nearest'}); const r = b.getBoundingClientRect();
          const x = r.x + r.width / 2, y = r.y + r.height / 2;
          return !b.contains(card.shadowRoot.elementFromPoint(x, y));
        }).map(b => b.textContent.trim())"""
    )
    assert unreached == []
    assert card.calls() == []
    quiet(card)


def test_the_card_does_not_scroll_where_everything_fits(browser: Browser) -> None:
    card = by_hand(browser, 8, size=(1280, 800), touch=True)
    assert card.js("getComputedStyle(sr('.w')).overflowY") == "hidden"


# ----------------------------------------------------------------- weather warnings (WP83)


def _line(kind: str, level: int, hours: tuple[int, int] = (1, 3), advance: bool = False) -> Any:
    """One line of sensor.cave_weather_warnings' ``lines``, in ``hours`` from ``LATE``."""
    start, end = (LATE.astimezone() + timedelta(hours=h) for h in hours)
    base = {"kind": kind, "level": level, "advance": advance}
    windows = kind in ("storm", "thunderstorm", "rain")
    return base | {"start": start.isoformat(), "end": end.isoformat(), "windows": windows}


def _warned(
    card: cards.Card, lines: list[Any], state: str = "3", age: float = 0, rooms: Any = None
) -> None:
    as_of = (LATE.astimezone() - timedelta(hours=age)).isoformat()
    card.page.clock.set_fixed_time(LATE)
    card.js(
        "([s, a, r]) => { S('sensor.cave_weather_warnings', s, a);"
        " if (r) S('sensor.cave_open_windows', '1', {rooms: r}); push(); }",
        [state, {"lines": lines, "service": "ok", "as_of": as_of}, rooms],
    )
    card.wait(100)


def _clock(line: Any, key: str) -> str:
    return datetime.fromisoformat(line[key]).strftime("%H:%M")


def test_one_chip_per_line_and_the_open_windows_once(browser: Browser) -> None:
    card = wall(browser)
    rooms = [
        {"id": "a", "name": "Room A", "source": "contact"},
        {"id": "b", "name": MARKUP, "source": "guess"},
    ]
    lines = [_line("storm", 3), _line("rain", 2), _line("heat", 1)]
    _warned(card, lines, rooms=rooms)

    storm, rain, heat, windows = card.texts(".chip.dwd")
    assert storm.startswith("Storm, level 3, ")
    assert _clock(lines[0], "start") in storm
    assert _clock(lines[0], "end") in storm
    assert rain.startswith("Heavy rain, level 2, ")
    assert heat.startswith("Heat, level 1, ")
    assert windows == f"Window open: Room A. Maybe open: {MARKUP}."
    assert card.js("window.pwned") is None
    quiet(card)


def test_windows_that_cannot_be_told_and_none_open(browser: Browser) -> None:
    card = wall(browser)
    _warned(card, [_line("rain", 2)])
    assert card.texts(".chip.dwd")[1] == "Check the windows"
    _warned(card, [_line("rain", 2)], rooms=[])
    assert card.texts(".chip.dwd")[1] == "No open window known."


@pytest.mark.parametrize(
    ("state", "age", "chips"), [("0", 0, 0), ("0", 2.9, 0), ("unknown", 4, 1), ("3", 4, 1)]
)
def test_old_news_is_said(browser: Browser, state: str, age: float, chips: int) -> None:
    card = wall(browser)
    _warned(card, [], state=state, age=age)
    assert card.js("all('.chip.dwd').length") == chips
    if chips:
        assert card.text(".chip.dwd").startswith("No weather news: ")


def test_the_warning_chip_in_german_opens_more(browser: Browser) -> None:
    card = wall(browser, before="language = 'de'")
    _warned(card, [_line("thunderstorm", 2, advance=True)], rooms=[])
    assert card.text(".chip.dwd").startswith("Gewitter, Vorabinfo, ")
    assert card.js("all('.chip.dwd')[0].dataset.go") == "/cave-heating/more"


# ------------------------------------------------ the neon look (work package 85)

#: Everything the wall card does with a service or a tap: the look takes none of it over.
ACTING = ("_call", "_click", "_set", "_flush", "_ask", "_go", "setConfig", "_later", "_drag")


def fonts_loaded(card: cards.Card) -> list[str]:
    weights: list[str] = card.js(
        """async () => { await document.fonts.ready;
          return [...document.fonts].filter(f => f.family.includes('Rajdhani')
            && f.status === 'loaded').map(f => f.weight).sort(); }"""
    )
    return weights


def test_the_neon_card_registers_its_font_from_the_files_beside_it(browser: Browser) -> None:
    card = neon(browser)
    card.wait(300)
    assert fonts_loaded(card) == ["500", "600", "700"]
    assert sorted(card.fonts) == [
        "rajdhani-Bold.woff2",
        "rajdhani-Medium.woff2",
        "rajdhani-SemiBold.woff2",
    ]
    assert card.js("getComputedStyle(sr('.w')).fontFamily").startswith("Rajdhani")
    quiet(card)


def test_without_its_font_the_neon_card_works_in_the_usual_one(browser: Browser) -> None:
    card = neon(browser, fonts=False)
    card.wait(300)
    assert len(card.fonts) == 3
    assert fonts_loaded(card) == []
    assert "20.6" in card.text(".w")
    quiet(card)


def test_the_neon_card_waits_for_the_wall_card(browser: Browser) -> None:
    """Its resource may be read first, or the wall card's never: nothing breaks."""
    card = cards.open_card(browser, "neon", None, base_first=False)
    card.wait(200)
    assert card.js("customElements.get('cave-neon-card') === undefined")
    card.page.add_script_tag(content=(cards.WWW / "cave-wall-card.js").read_text("utf-8"))
    card.page.wait_for_function("!!customElements.get('cave-neon-card')")
    quiet(card)


def test_the_neon_card_takes_over_nothing_that_acts(browser: Browser) -> None:
    card = neon(browser)
    own = card.js("Object.getOwnPropertyNames(customElements.get('cave-neon-card').prototype)")
    assert "_build" in own
    assert not set(own) & {*ACTING, "hass", "_may"}
    assert card.js("card instanceof customElements.get('cave-wall-card')")


#: Every visible text of the card with its colour and box.
JS_TEXTS = r"""root => { const out = [], walk = document.createTreeWalker(sr(root), NodeFilter.SHOW_TEXT);
  while (walk.nextNode()) { const node = walk.currentNode, el = node.parentElement;
    if (!node.textContent.trim() || el.closest('style, :disabled')) continue;
    const s = getComputedStyle(el); if (s.visibility === 'hidden') continue;
    const range = document.createRange(); range.selectNodeContents(node);
    for (const r of range.getClientRects()) if (r.width > 2 && r.height > 2
        && r.right <= innerWidth && r.bottom <= innerHeight && r.left >= 0 && r.top >= 0)
      out.push({text: node.textContent.trim(), colour: s.color.match(/[\d.]+/g).slice(0, 3).map(Number),
        box: [r.left, r.top, r.width, r.height]}); }
  return out; }"""  # noqa: E501
#: The background under each box, from a picture taken without any text: the colour of the worst
#: tenth of its points, so that a hairline of a grid or a graph does not decide.
JS_CONTRAST = """async ([png, texts]) => {
  const image = await createImageBitmap(await (await fetch('data:image/png;base64,' + png)).blob());
  const canvas = new OffscreenCanvas(image.width, image.height), c = canvas.getContext('2d');
  c.drawImage(image, 0, 0);
  const lum = rgb => { const [r, g, b] = rgb.map(v => { v /= 255; return v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; });
    return .2126 * r + .7152 * g + .0722 * b; };
  return texts.map(t => { const [x, y, w, h] = t.box.map(Math.round), d = c.getImageData(x, y, w, h).data, found = [];
    const own = lum(t.colour);
    for (let i = 0; i < d.length; i += 4) { const under = lum([d[i], d[i + 1], d[i + 2]]);
      found.push((Math.max(own, under) + .05) / (Math.min(own, under) + .05)); }
    found.sort((a, b) => a - b);
    return [t.text, found[Math.floor(found.length / 10)]]; }); }"""  # noqa: E501


def faint(card: cards.Card, root: str = ".w", least: int = 20) -> list[tuple[str, float]]:
    """The texts below 4.5:1 against what is drawn behind them."""
    texts = card.js(JS_TEXTS, root)
    assert len(texts) > least
    hide = card.page.evaluate_handle(
        """() => { const s = document.createElement('style');
          s.textContent = '*{color:transparent!important;text-shadow:none!important;'
            + 'transition:none!important;animation:none!important}';
          card.shadowRoot.append(s); return s; }"""
    )
    png = base64.b64encode(card.page.screenshot()).decode()
    hide.evaluate("s => s.remove()")
    other = card.page.context.browser.new_page()  # the card's page refuses every request
    found = other.evaluate(JS_CONTRAST, [png, texts])
    other.close()
    return [(text, round(ratio, 2)) for text, ratio in found if ratio < 4.5]


NEON_STATES = """() => { S('switch.lamp_1', 'on'); S('switch.lamp_2', 'unavailable');
  S('sensor.cave_attention_problems', '1'); S('binary_sensor.living_window', 'on');
  S('sensor.cave_washing_machine_state', 'running'); push(); }"""


@pytest.mark.parametrize("size", [PHONE, TABLET, DESKTOP], ids=lambda s: f"{s[0]}x{s[1]}")
def test_every_text_of_the_neon_card_is_readable(browser: Browser, size: tuple[int, int]) -> None:
    card = neon(browser, size=size, touch=size[0] < 1000)
    card.js(NEON_STATES)
    card.wait(500)
    assert faint(card) == []
    for room in ("1", "3"):  # another heated room, and a watched one with its graphs
        card.js("r => sr(`[data-room='${r}']`).click()", room)
        card.wait(500)
        assert faint(card) == []
    card.js("sr('[data-mode]').click()")  # the question before the heating is lowered
    card.wait(200)
    assert faint(card, ".ask", 2) == []


def three(browser: Browser, config: dict[str, Any] | None = None, **options: Any) -> cards.Card:
    return cards.open_card(browser, "neon", config or cards.wall_config(3, True), **options)


def every(browser: Browser) -> dict[str, Any]:
    config = cards.wall_config(3, True)
    return (
        config
        | {key: camera_config()[key] for key in ("camera_pause", "cameras")}
        | {"words": config["words"] + words_of("cameras")}
    )


def tap(card: cards.Card, selector: str) -> None:
    """A real press on the middle of the element, as a finger makes it."""
    card.page.locator(f"cave-neon-card {selector}").click()
    card.wait(150)  # nothing is redrawn under a finger: the card draws shortly after it left


AT_THE_WALLS_SIZES = pytest.mark.parametrize(
    "size", [PHONE, TABLET, DESKTOP], ids=lambda s: f"{s[0]}x{s[1]}"
)


@AT_THE_WALLS_SIZES
def test_minus_and_plus_send_the_target_once_after_the_pause(
    browser: Browser, size: tuple[int, int]
) -> None:
    card = three(browser, size=size, touch=size[0] < 1000)
    for step in ("1", "1", "1", "-1"):
        tap(card, f"[data-step='{step}']")
    assert card.calls() == []
    assert card.text(".b1") + card.text(".b2") == "19.0 °C"
    assert card.text(".f1") == "setting"
    card.wait(1300)
    assert card.calls() == [
        ("climate", "set_temperature", {"entity_id": "climate.cave_living_room", "temperature": 19})
    ]
    quiet(card)


@AT_THE_WALLS_SIZES
def test_every_control_of_the_neon_card_does_what_the_walls_does(
    browser: Browser, size: tuple[int, int]
) -> None:
    card = three(browser, every(browser), size=size, touch=size[0] < 1000)
    card.js(
        "S('binary_sensor.cave_home_occupied', 'off'); S('sensor.cave_attention_battery', '2');"
        " S('sensor.cave_parcels', '1', {parcels: [{carrier: 'dhl', status: 'in_transit'}]});"
        " push()"
    )
    living = "climate.cave_living_room"
    tap(card, "[data-room='1']")
    assert card.text(".rec button.t") == "Bedroom"
    assert card.text(".addr") == "home://rooms/Bedroom"
    tap(card, "[data-room='0']")
    for preset in ("comfort", "eco", "boost"):
        tap(card, f"[data-preset='{preset}']")
        assert card.calls() == [
            ("climate", "set_preset_mode", {"entity_id": living, "preset_mode": preset})
        ]
    # The schedule button works only where there is something to go back from.
    for reason, open_ in [("eco", False), ("override", True), ("away", False), ("boost", True)]:
        card.js(
            "([e, r]) => { S(e, 'heat', {temperature: 18, reason: r}); push(); }", [living, reason]
        )
        assert card.js("!sr('[data-resume]').disabled") is open_, reason
    tap(card, "[data-resume]")
    assert card.calls() == [
        ("button", "press", {"entity_id": "button.cave_living_room_resume_schedule"})
    ]
    tap(card, "[data-lamp='switch.lamp_2']")
    assert card.calls() == [("homeassistant", "toggle", {"entity_id": "switch.lamp_2"})]
    tap(card, "[data-mode]")
    assert card.calls() == []
    tap(card, ".ask .no")
    assert card.calls() == []
    tap(card, "[data-mode]")
    tap(card, ".ask .yes")
    assert card.calls() == [
        ("select", "select_option", {"entity_id": "select.cave_home_mode", "option": "away"})
    ]
    for button in ("cave_everything_off", "cave_good_night"):
        tap(card, f"[data-press='input_button.{button}']")
        assert card.calls() == [("input_button", "press", {"entity_id": f"input_button.{button}"})]
    for selector, opened in [
        (".acts [data-more='camera.hall']", "camera.hall"),
        (".people [data-more='sensor.cave_laundry_dryer']", "sensor.cave_laundry_dryer"),
        (".info [data-more='weather.cave_outdoor']", "weather.cave_outdoor"),
        (".info .out", "sensor.cave_outdoor_temperature"),
    ]:
        card.js("events.length = 0")
        tap(card, selector)
        assert card.js("events") == [opened], selector
    for selector, path in [
        (".tab[data-go$='/more']", "/cave-heating/more"),
        (".info .warn", "/cave-heating/maintenance"),
        (".tab[data-go$='/maintenance']", "/cave-heating/maintenance"),
        (".rec button.t", "/cave-heating/room-living_room"),
        (".pk", "/cave-heating/parcels"),
    ]:
        card.js("locations.length = 0")
        config = card.js("card._c.settings_path")
        if selector == ".tab[data-go$='/more']":
            selector, path = f".tab[data-go='{config}']", config
        tap(card, selector)
        assert card.js("locations") == [path], selector
    assert card.calls() == []
    quiet(card)


@pytest.mark.parametrize(
    "case", ["usual", "no lamps", "cameras", "mode off", "mode unknown", "no settings path"]
)
def test_the_settings_button_is_the_only_one_the_tabs_replace(browser: Browser, case: str) -> None:
    config = every(browser) if case == "cameras" else cards.wall_config(3, True)
    if case == "no lamps":
        config = cards.wall_config(0)
    if case == "no settings path":
        del config["settings_path"]
    card = three(browser, config)
    card.js("S('binary_sensor.cave_home_occupied', 'off'); push()")
    if case.startswith("mode"):
        state = "off" if case == "mode off" else "unavailable"
        card.js("s => { S('select.cave_home_mode', s); push(); }", state)
    hidden = card.js(
        """all('.acts .act, .night .act').filter(b => !b.getBoundingClientRect().width)
          .map(b => [b.querySelector('ha-icon').getAttribute('icon'), b.parentElement.className])"""
    )
    assert hidden == [["mdi:cog", "acts"]]
    assert card.js("all('.tab[data-go]').length") == (1 if case == "no settings path" else 2)


def test_without_its_paths_the_neon_card_has_no_tab_to_them(browser: Browser) -> None:
    config = cards.wall_config()
    del config["settings_path"], config["maintenance_path"]
    card = three(browser, config)
    assert card.texts(".tab") == ["Rooms"]
    card.js("S('sensor.cave_attention_battery', '2'); push()")
    tap(card, ".info .warn")
    assert card.js("locations") == []
    quiet(card)


@pytest.mark.parametrize(
    ("state", "status", "note"),
    [("off", "Off", "Room is switched off"), ("unavailable", "Not reachable", "Thermostat not")],
)
def test_a_room_that_cannot_be_set_offers_nothing_to_set(
    browser: Browser, state: str, status: str, note: str
) -> None:
    card = three(browser)
    card.js("s => { S('climate.cave_living_room', s); push(); }", state)
    assert card.text(".f1") == ("Not reachable" if state == "unavailable" else status)
    assert note in card.text(".pre")
    assert card.js("all('[data-step], [data-preset], [data-resume], .knob').length") == 0
    assert card.js("sr('.pre button').disabled")
    assert card.js("sr('.gauge').hidden")
    assert card.text(".why") == "Room"
    assert faint(card) == []
    quiet(card)


@pytest.mark.parametrize(
    ("temperature", "humidity", "status"),
    [
        ("20.6", "54", "OK"),
        ("unavailable", "54", "Not reachable"),
        ("20.6", "unavailable", "Not reachable"),
    ],
)
def test_a_watched_room_is_ok_only_with_its_values(
    browser: Browser, temperature: str, humidity: str, status: str
) -> None:
    card = three(browser)
    tap(card, "[data-room='3']")
    card.js(
        "([t, h]) => { S('sensor.hall_temperature', t); S('sensor.hall_humidity', h); push(); }",
        [temperature, humidity],
    )
    assert card.text(".f1") == status
    assert card.text(".pre") == "Display only"
    assert card.js("all('.f2, [data-step]').length") == 0
    quiet(card)


@pytest.mark.parametrize("rooms", [4, 10])
@pytest.mark.parametrize("size", [(1280, 800), (1024, 640)], ids=lambda s: f"{s[0]}x{s[1]}")
def test_no_line_of_the_neon_room_list_is_cut(
    browser: Browser, size: tuple[int, int], rooms: int
) -> None:
    config = cards.wall_config()
    made_up = config["rooms"]
    config["rooms"] = [made_up[i % len(made_up)] for i in range(rooms)]
    mould = "\n".join(
        f"S('{r['climate']}', 'heat', {{temperature: 21.5, reason: 'mould'}});"
        for r in made_up
        if r.get("climate")
    )
    card = cards.open_card(browser, "neon", config, size=size, before=f"language = 'de';\n{mould}")
    assert "Ziel 21,5 · Schimmelschutz" in card.texts(".list .sub")
    cut = card.js(
        """() => all('.list .room').filter(room => { const s = room.querySelector('.sub'),
          a = s.getBoundingClientRect(), b = room.getBoundingClientRect();
          return s.scrollWidth > s.clientWidth + 1 || a.top < b.top || a.bottom > b.bottom; })
          .map(room => room.textContent)"""
    )
    assert cut == []


def test_before_there_is_a_history_the_neon_card_shows_none(browser: Browser) -> None:
    card = three(
        browser,
        before="window.hass = (make => () => ({...make(), callWS: async () => ({})}))(hass)",
    )
    assert card.js("all('.g1 rect, .g2 path, .room svg path').length") == 0
    assert card.text(".f4") == "–"  # noqa: RUF001
    card.js("window.hass = () => null")
    quiet(card)


def test_the_neon_cards_day_is_drawn_as_bars(browser: Browser) -> None:
    card = three(browser)
    card.wait(300)
    assert card.js("all('.g1 rect').length") > 30
    assert card.js("all('.g2 path').length") == 2


def test_the_neon_card_keeps_focus_and_a_press_through_updates(browser: Browser) -> None:
    card = three(browser)
    for selector in ("[data-preset='eco']", "[data-step='1']", ".rec button.t", ".tab.now"):
        card.js("q => { window.held = sr(q); held.focus(); }", selector)
        card.js("S('sensor.living_temperature', '22.1'); push(); card._load()")
        card.wait(100)
        assert card.js("card.shadowRoot.activeElement === held && held.isConnected"), selector
    x, y = card.js("centre('[data-step=\"1\"]')")[:2]
    card.page.mouse.move(x, y)
    card.page.mouse.down()
    card.js("S('sensor.living_temperature', '23.3'); push()")
    card.page.mouse.up()
    card.wait(1300)
    assert len(temperatures(card)) == 1


@pytest.mark.parametrize("count", [1, 2, 3])
@pytest.mark.parametrize("name", ["wall", "neon"])
def test_a_camera_keeps_the_focus_through_updates(browser: Browser, name: str, count: int) -> None:
    """Also the odd one that the neon look moves: it is moved once, not with every update."""
    config = cards.full_config(name)
    config["cameras"] = [config["cameras"][0] | {"name": f"Camera {n}"} for n in range(count)]
    card = cards.open_card(browser, name, config)
    card.js("() => { window.held = all('.acts [data-cam]').at(-1); held.focus(); }")
    for degrees in ("22.1", "22.2"):
        card.js("t => { S('sensor.living_temperature', t); push(); }", degrees)
        card.wait(100)
        assert card.js("card.shadowRoot.activeElement === held && held.isConnected")


def test_nothing_watches_an_element_the_neon_frame_replaced(browser: Browser) -> None:
    card = three(
        browser,
        before="""(() => { window.watched = []; const real = ResizeObserver.prototype.observe;
          ResizeObserver.prototype.observe = function (element) {
            watched.push(element); return real.call(this, element); }; })()""",
    )
    assert card.js("watched.length") >= 3
    assert card.js("watched.every(e => e.isConnected)")
    assert card.js("watched.includes(sr('.disc'))")
    # A drag over the record moves nothing: there is no knob.
    x, y = card.js("centre('.gauge')")[:2]
    card.page.mouse.move(x, y)
    card.page.mouse.down()
    card.page.mouse.move(x + 100, y, steps=5)
    card.page.mouse.up()
    card.wait(1300)
    assert card.calls() == []


def many(count: int) -> dict[str, Any]:
    config = cards.wall_config(3, True)
    one = config["rooms"][0]
    config["rooms"] = [{**one, "name": f"Room {n}"} if n else dict(one) for n in range(count)]
    return config


def long_names() -> dict[str, Any]:
    config = cards.wall_config(3, True)
    long = "Conservatory above the garden door with the long name"
    for item in [*config["rooms"], *config["lamps"], *config["machines"]]:
        item["name"] = f"{long} {item['name']}"
    return config


#: Buttons that cannot be hit in their middle once scrolled to, or are smaller than a finger.
JS_UNREACHABLE = """width => all('button').filter(b => b.getBoundingClientRect().width && !b.disabled).filter(b => {
    b.scrollIntoView({block: 'center', inline: 'nearest'}); const r = b.getBoundingClientRect();
    const at = card.shadowRoot.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
    return !(at && (at === b || b.contains(at))) || r.width < 43.5 || r.height < 43.5
      || r.left < -1 || r.right > width + 1; }).map(b => b.className + ' ' + b.textContent.trim())"""  # noqa: E501
#: What is cut off: the record and the pane do not show more than they hold.
JS_CUT = """all('.rec, .pane, .list').filter(e => [...e.querySelectorAll('dd, h4, .ax, .room, .gauge, .pm')]
    .some(c => c.getBoundingClientRect().bottom > e.getBoundingClientRect().bottom + 1))
    .map(e => e.className)"""  # noqa: E501


@pytest.mark.parametrize("size", SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
@pytest.mark.parametrize("home", ["usual", "one room", "15 rooms", "long names", "German"])
def test_everything_on_the_neon_card_can_be_reached(
    browser: Browser, home: str, size: tuple[int, int]
) -> None:
    config = {"one room": many(1), "15 rooms": many(15), "long names": long_names()}.get(home)
    card = three(
        browser,
        config,
        size=size,
        touch=size[0] < 1000,
        before="language = 'de'" if home == "German" else "",
    )
    card.js("S('sensor.cave_attention_battery', '2'); push()")
    card.wait(300)
    card.settled()  # the record wipes in: until it has, its title is not there to be hit
    assert card.js(JS_UNREACHABLE, size[0]) == []
    assert card.js(JS_CUT) == []
    assert card.js("w => document.documentElement.scrollWidth <= w", size[0])
    left, right = card.js(
        "(() => { const r = sr('.edge').getBoundingClientRect(); return [r.left, r.right]; })()"
    )
    assert left >= 0
    assert right <= size[0]
    heights = card.js("all('.list .room').map(e => e.getBoundingClientRect().height)")
    assert min(heights) >= 43.5
    assert max(heights) <= 110
    quiet(card)


def test_where_the_neon_card_does_not_fit_it_scrolls_and_elsewhere_not(browser: Browser) -> None:
    card = three(browser, many(15), size=(1280, 800))
    card.wait(300)
    assert card.js("sr('.w').classList.contains('low')")
    assert card.js("getComputedStyle(sr('.w')).overflowY") == "auto"
    # The monitor's frame is as tall as what scrolls.
    assert card.js(
        "sr('.edge').getBoundingClientRect().height >= sr('.win').getBoundingClientRect().height"
    )
    for config, size in [(None, (1280, 800)), (many(10), (1280, 800)), (many(10), (1920, 1200))]:
        card = three(browser, config, size=size)
        card.wait(300)
        assert not card.js("sr('.w').classList.contains('low')"), size


@AT_THE_WALLS_SIZES
@pytest.mark.parametrize("name", ["neon", "neon-plan"])
def test_every_button_of_the_neon_card_shows_its_focus(
    browser: Browser, size: tuple[int, int], name: str
) -> None:
    card = three(browser, size=size) if name == "neon" else neon_plan(browser, size=size)
    count = card.js(
        "all('button').filter(b => !b.disabled && b.getBoundingClientRect().width).length"
    )
    seen = []
    for _ in range(count):
        card.page.keyboard.press("Tab")
        seen.append(
            card.js(
                """(() => { const b = card.shadowRoot.activeElement; if (!b) return null;
                  const s = getComputedStyle(b);
                  return s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) >= 2; })()"""
            )
        )
    assert seen == [True] * count


def test_the_neon_cards_words_are_in_both_languages(browser: Browser) -> None:
    card = cards.open_card(browser, "neon", None)
    english, german = card.js("[WORDS.en, WORDS.de]")
    assert set(english) == set(german)
    card = three(browser, before="language = 'de'")
    assert card.texts(".tab") == ["Räume", "Einstellungen", "Wartung"]
    assert card.text(".addr") == "home://räume/Living room"
    assert "Zeitplan" in card.text(".pre")
    assert card.text(".why") == "Ziel"


# --- the TV (concept section 23) -----------------------------------------------------------------

TV = "media_player.living_room_tv"
CAST = "media_player.living_room_cast"
TV_KEYS = ["volume_down", "media_play", "media_pause", "volume_up"]
TITLES = (
    '"><img src="http://example.invalid/x.png" onerror="window.pwned=1"><a href=x>' + "y" * 5000
)


def with_tv(browser: Browser, **options: Any) -> cards.Card:
    config = cards.wall_config()
    config["tv"] = {
        "entity": TV,
        "name": "Living room TV",
        "off": "input_button.cave_tv_off",
        "cast": CAST,
        "apps": [["com.netflix.ninja", "Netflix"]],
    }
    with render_dashboard.speaking("de"):
        german = render_dashboard._wall_words(["tv"])
    config["words"] = config["words"] + render_dashboard._wall_words(["tv"]) + german
    config.update(options.pop("config", {}))
    return cards.open_card(browser, options.pop("name", "wall"), config, **options)


def tv_is(card: cards.Card, state: str, cast: str = "off", **attributes: Any) -> None:
    card.js(
        "([a, b, c, d, attrs]) => { S(a, b, {app_id: 'com.netflix.ninja'}); "
        "S(c, d, attrs); push(); }",
        [TV, state, CAST, cast, attributes],
    )
    card.wait(150)


@pytest.mark.parametrize("size", [PHONE, TABLET])
def test_the_tv_says_what_it_does_and_has_keys_only_while_on(
    browser: Browser, size: tuple[int, int]
) -> None:
    card = with_tv(browser, size=size)
    tv_is(card, "unavailable")
    assert "Not reachable" in card.text(".tvline")
    assert card.texts(".tvkey") == []

    tv_is(card, "off")
    assert "Off" in card.text(".tvline")
    assert "Not reachable" not in card.text(".tvline")

    tv_is(card, "on")
    assert "Netflix" in card.text(".tvline")
    assert len(card.texts(".tvkey")) == 5
    card.calls()
    card.js("() => { for (const b of all('.tvkey')) b.click(); }")
    card.wait(100)

    assert [(domain, service, data["entity_id"]) for domain, service, data in card.calls()] == [
        *(("media_player", key, TV) for key in TV_KEYS),
        ("input_button", "press", "input_button.cave_tv_off"),
    ]


def test_the_tvs_title_is_shown_as_text_cut_and_loads_nothing(browser: Browser) -> None:
    card = with_tv(browser)
    tv_is(card, "on", "playing", media_title=TITLES, app_name="<b>app</b>")

    said = card.text(".tvline")

    assert '"><img src="http://example.invalid/x.png"' in said
    assert "y" * 80 not in said
    assert "<b>app</b>" in said
    assert card.js("() => sr('.tvline').querySelectorAll('img, a').length") == 0
    assert card.js("() => window.pwned || null") is None
    assert not [url for url in card.requests if "example.invalid" in url]
    assert card.errors == []


def test_the_tvs_title_and_app_are_cleaned_and_cut_as_the_module_does(browser: Browser) -> None:
    """The card cannot call ``shown.py``: the list of difficult texts goes through both."""
    card = with_tv(browser)
    for text in TEXTS:
        said = rules.cut(rules.cleaned(text), 80)
        tv_is(card, "on", "playing", media_title=text)
        line = card.js("() => sr('.tvline').textContent")
        assert line.partition(" \N{MIDDLE DOT} ")[2] == (said or "Netflix"), ascii(text)
        tv_is(card, "on", "playing", media_title="x", app_name=text)
        line = card.js("() => sr('.tvline').textContent")
        both = f"x \N{MIDDLE DOT} {said}" if said else "x"
        assert line.partition(" \N{MIDDLE DOT} ")[2] == both, ascii(text)


@pytest.mark.parametrize(
    "script",
    [
        "",
        "customElements.define('cave-tv-card', class extends HTMLElement {"
        " show() { throw new Error('the TV file'); } });",
    ],
    ids=["missing", "failing"],
)
@pytest.mark.parametrize("name", ["wall", "neon"])
def test_without_the_tv_file_the_wall_card_draws_everything_else(
    browser: Browser, name: str, script: str
) -> None:
    card = with_tv(browser, name=name, tv_script=script)
    tv_is(card, "on")
    _warned(card, [_line("storm", 3)], rooms=[])

    assert len(card.texts("[data-room]")) == 4
    assert card.text("[data-room='0'] .tv")
    assert card.text(".b1")
    assert card.texts(".chip.dwd")
    assert card.texts(".night .act")
    assert card.texts(".tvkey") == []
    card.js("() => { sr('[data-room=\\'1\\']').click(); sr('[data-step=\\'1\\']').click(); }")
    card.wait(1500)
    assert [service for _, service, _ in card.calls()] == ["set_temperature"]
    assert card.errors == []


def test_the_neon_card_shows_the_tv_too_and_speaks_german(browser: Browser) -> None:
    card = with_tv(browser, name="neon", before="language = 'de'")
    tv_is(card, "on")

    assert "Netflix" in card.text(".tvline")
    labels = card.js("() => all('.tvkey').map(b => b.getAttribute('aria-label'))")
    assert labels == ["Leiser", "Abspielen", "Pause", "Lauter", "Ausschalten"]


def test_the_tv_card_speaks_the_files_language_before_the_browsers(browser: Browser) -> None:
    card = with_tv(browser, config={"language": "de"})
    tv_is(card, "on")

    labels = card.js("() => all('.tvkey').map(b => b.getAttribute('aria-label'))")
    assert labels == ["Leiser", "Abspielen", "Pause", "Lauter", "Ausschalten"]


@pytest.mark.parametrize(
    "wrong",
    [{"entity": "switch.heater"}, {"off": "input_button.cave_everything_off"}],
    ids=["entity", "button"],
)
def test_the_tv_card_takes_no_other_entity_and_button(
    browser: Browser, wrong: dict[str, str]
) -> None:
    config = cards.wall_config()
    config["tv"] = {
        "entity": TV,
        "name": "Living room TV",
        "off": "input_button.cave_tv_off",
        "apps": [],
    } | wrong
    card = cards.open_card(browser, "wall", config)
    card.js("([e]) => { S(e, 'on'); push(); }", [config["tv"]["entity"]])
    card.wait(150)

    assert card.texts(".tvline") == []
    assert card.texts(".tvkey") == []
    assert card.texts("[data-room]")


@pytest.mark.parametrize("name", ["wall", "neon"])
def test_only_the_tvs_entity_may_be_played_and_nothing_is_called_by_itself(
    browser: Browser, name: str
) -> None:
    card = with_tv(browser, name=name)
    for state in ("on", "off", "unavailable", "on"):
        tv_is(card, state, "playing", media_title=state)

    held = card.js("() => ({...card._may, ...sr('cave-tv-card')._may})")
    assert {service: held[service] for service in held if service.startswith("media_player.")} == {
        f"media_player.{key}": [TV] for key in TV_KEYS
    }
    assert not [s for s in card.js("() => Object.keys(card._may)") if s.startswith("media_player")]
    assert held["input_button.press"] == ["input_button.cave_tv_off"]
    assert card.calls() == []


# --- the TV in its room (concept section 23, F16) ------------------------------------------------

LOOKS = ("plan", "neon-plan")
STARTING = "The TV is being switched on. If it stays off, tap again in half a minute."


def tv_on_plan(browser: Browser, name: str, **options: Any) -> cards.Card:
    return cards.open_card(browser, name, cards.tv_plan_config(), **options)


def the_tv(card: cards.Card, state: str | None) -> None:
    card.js(
        "([e, s]) => { if (s === null) { const rest = {...states}; delete rest[e]; "
        "states = rest; } "
        "else S(e, s); push(); }",
        [TV, state],
    )
    card.wait(150)


def seen(card: cards.Card) -> tuple[str, str, bool, str | None]:
    """The TV's symbol: its icon, its words, whether it is lit, and the word under it."""
    return tuple(  # type: ignore[return-value]
        card.js(
            "() => { const b = sr('[data-tv]'), w = sr('[data-tvl]'); return ["
            "b.querySelector('ha-icon').getAttribute('icon'), b.getAttribute('aria-label'), "
            "b.classList.contains('on'), w.hidden ? null : w.textContent]; }"
        )
    )


def tap_tv(card: cards.Card) -> list[tuple[str, str, str]]:
    card.calls()
    card.js("() => sr('[data-tv]').click()")
    card.wait(100)
    return [(domain, service, data["entity_id"]) for domain, service, data in card.calls()]


@pytest.mark.parametrize("name", LOOKS)
def test_the_tv_on_the_plan_says_on_off_or_lost_and_a_tap_presses_the_right_button(
    browser: Browser, name: str
) -> None:
    card = tv_on_plan(browser, name)
    notices = "() => (window.notices ||= [])"
    card.js(
        "() => { window.notices = []; "
        "card.addEventListener('hass-notification', e => notices.push(e.detail.message)); }"
    )

    the_tv(card, "on")
    assert seen(card) == ("mdi:television-play", "Living room TV: on", True, None)
    assert tap_tv(card) == [("input_button", "press", "input_button.cave_tv_off")]

    the_tv(card, "off")
    assert seen(card) == ("mdi:television", "Living room TV: off", False, None)
    assert tap_tv(card) == [("input_button", "press", "input_button.cave_tv_on")]
    assert card.js(notices) == [STARTING]
    the_tv(card, "on")
    assert tap_tv(card) == [], "a second tap just after the press switches nothing off"
    card.wait(5000)
    assert tap_tv(card) == [("input_button", "press", "input_button.cave_tv_off")]
    card.js("() => { notices.length = 0; }")

    for state in ("unavailable", "unknown", None):
        the_tv(card, state)
        assert seen(card) == (
            "mdi:television-off",
            "Living room TV: off, Not reachable",
            False,
            "Not reachable",
        )
        assert tap_tv(card) == [], state
    assert card.js(notices) == ["The TV cannot be reached. Switch it on with its remote."] * 3
    assert card.errors == []
    assert card.requests == []


@pytest.mark.parametrize("name", LOOKS)
def test_a_long_press_on_the_tv_opens_no_dialog_with_a_power_key(
    browser: Browser, name: str
) -> None:
    card = tv_on_plan(browser, name)
    x, y, *_ = card.js("centre('[data-tv]')")

    card.page.mouse.move(x, y)
    card.page.mouse.down()
    card.wait(800)
    card.page.mouse.up()
    card.wait(200)

    assert card.js("events") == []


@pytest.mark.parametrize(
    "wrong",
    [
        {"entity": "switch.heater"},
        {"on": "input_button.cave_everything_off"},
        {"off": "input_button.cave_tv_on"},
    ],
    ids=["entity", "on", "off"],
)
def test_the_plan_card_takes_no_other_tv_and_buttons(
    browser: Browser, wrong: dict[str, str]
) -> None:
    config = cards.tv_plan_config()
    config["floors"][0]["tv"] |= wrong
    card = cards.open_card(browser, "plan", None)

    refused = card.js(
        "c => { try { document.createElement('cave-plan-card').setConfig(c); return false; } "
        "catch { return true; } }",
        config,
    )

    assert refused


def _boxes(card: cards.Card, selector: str) -> list[list[float]]:
    return card.js(
        "q => all(q).filter(e => e.getClientRects().length).map(e => { "
        "const b = e.getBoundingClientRect(); return [b.left, b.top, b.right, b.bottom]; })",
        selector,
    )


@pytest.mark.parametrize("name", LOOKS)
@pytest.mark.parametrize("size", [PHONE, TABLET, (1280, 800)])
def test_the_tv_overlaps_no_lamp_no_value_and_no_name(
    browser: Browser, name: str, size: tuple[int, int]
) -> None:
    card = tv_on_plan(browser, name, size=size)

    for state in ("off", "unavailable"):
        the_tv(card, state)
        mine = _boxes(card, "[data-tv], [data-tvl]")
        others = _boxes(card, "[data-switch], [data-machine] i, .r .n, .r .t, .r .s, .lab")
        assert mine
        for a in mine:
            for b in others:
                apart = a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]
                assert apart, (state, a, b)


@pytest.mark.parametrize("name", ["wall", "neon"])
def test_the_wall_has_switch_on_only_while_the_tv_is_off_and_only_with_the_button(
    browser: Browser, name: str
) -> None:
    card = tv_switch(browser, name)
    for state in ("on", "unavailable"):
        tv_is(card, state)
        assert card.js("() => all('.tvkey[data-k=on]').length") == 0

    tv_is(card, "off")
    assert card.js("() => all('.tvkey').map(b => b.getAttribute('aria-label'))") == ["Switch on"]
    card.calls()
    card.js("() => sr('.tvkey').click()")
    card.wait(100)

    assert [(d, s, x["entity_id"]) for d, s, x in card.calls()] == [
        ("input_button", "press", "input_button.cave_tv_on")
    ]
    tv_is(card, "on")
    card.js("() => sr('.tvkey[data-k=off]').click()")
    card.wait(100)
    assert card.calls() == [], "a second tap just after the press switches nothing off"
    card.wait(5000)
    card.js("() => sr('.tvkey[data-k=off]').click()")
    card.wait(100)
    assert [(d, s, x["entity_id"]) for d, s, x in card.calls()] == [
        ("input_button", "press", "input_button.cave_tv_off")
    ]


@pytest.mark.parametrize("name", LOOKS)
def test_after_a_failed_press_on_the_plan_the_tv_can_be_tapped_again_at_once(
    browser: Browser, name: str
) -> None:
    card = tv_on_plan(browser, name)
    the_tv(card, "off")
    card.js("() => { refuse = true; }")
    assert tap_tv(card) == [("input_button", "press", "input_button.cave_tv_on")]

    card.js("() => { refuse = false; }")

    assert tap_tv(card) == [("input_button", "press", "input_button.cave_tv_on")]
    assert tap_tv(card) == [], "this press worked, so the pause holds"


def tv_switch(browser: Browser, name: str) -> cards.Card:
    """The wall with the button "Switch on" beside "Switch off"."""
    config = {
        "entity": TV,
        "name": "Living room TV",
        "off": "input_button.cave_tv_off",
        "on": "input_button.cave_tv_on",
        "apps": [],
    }
    words = cards.wall_config()["words"] + render_dashboard._wall_words(["tv", "tv_switch"])
    return with_tv(browser, name=name, config={"tv": config, "words": words})


def tap_key(card: cards.Card, key: str) -> list[str]:
    """The entities of the calls that a tap on this key of the TV makes."""
    card.calls()
    card.js("k => sr(`.tvkey[data-k=${k}]`).click()", key)
    card.wait(100)
    return [data["entity_id"] for _, _, data in card.calls()]


@pytest.mark.parametrize("name", ["wall", "neon"])
def test_the_walls_pause_after_switch_on_outlives_a_redrawn_row(
    browser: Browser, name: str
) -> None:
    card = tv_switch(browser, name)
    tv_is(card, "off")
    assert tap_key(card, "on") == ["input_button.cave_tv_on"]
    card.js("() => { sr('cave-tv-card').old = true; }")

    card.js("e => { S(e, 'on'); push(); }", cards.wall_config()["lamps"][0]["entity"])
    tv_is(card, "on")

    assert not card.js("() => !!sr('cave-tv-card').old"), "the row was not redrawn"
    assert tap_key(card, "off") == []


@pytest.mark.parametrize("name", ["wall", "neon"])
def test_after_a_failed_switch_on_the_walls_switch_off_works_at_once(
    browser: Browser, name: str
) -> None:
    card = tv_switch(browser, name)
    tv_is(card, "off")
    card.js("() => { refuse = true; }")
    assert tap_key(card, "on") == ["input_button.cave_tv_on"]
    card.js("() => { refuse = false; }")

    tv_is(card, "on")

    assert tap_key(card, "off") == ["input_button.cave_tv_off"]


# --- a camera on the floor plan (concept sections 6 and 20.4, work package 114) -------------------

HALL, CELLAR = "[data-cam='0-0']", "[data-cam='1-0']"
LIVE = "camera.hall_live_view"
TRACKER, DETECTION = "device_tracker.hall_camera", "switch.hall_detection"
MOTION = "event.hall_motion"
OCCUPIED, CAMERA_PAUSE = "binary_sensor.cave_home_occupied", "input_boolean.cave_camera_pause"
WATCHING = {TRACKER: "home", DETECTION: "on", CAMERA_PAUSE: "off", OCCUPIED: "off"}
NOT_WATCHING = WATCHING | {DETECTION: "off"}
PAUSED = NOT_WATCHING | {CAMERA_PAUSE: "on"}
LOST = WATCHING | {TRACKER: "not_home"}
SILENT = WATCHING | {MOTION: "unavailable"}


def with_camera(
    browser: Browser, name: str = "plan", language: str = "en", **options: Any
) -> cards.Card:
    return cards.open_card(browser, name, cards.camera_plan_config(name, language), **options)


def cameras_are(card: cards.Card, states: dict[str, Any]) -> None:
    """These states and nothing else of the cameras: ``None`` for an entity that is not there,
    a list for a state with its attributes."""
    card.js(
        "given => { states = {...states}; for (const [e, s] of Object.entries(given)) "
        "{ delete states[e]; if (s !== null) S(e, ...[s].flat()); } push(); }",
        states,
    )


def camera(card: cards.Card, selector: str = HALL) -> dict[str, Any]:
    """What a camera's button looks like and says."""
    found: dict[str, Any] = card.js(
        """q => { const b = sr(q), w = sr(q.replace('data-cam', 'data-caml'));
          return {icons: [...b.querySelectorAll('ha-icon')].map(i => i.getAttribute('icon')),
            said: b.getAttribute('aria-label'), lit: b.classList.contains('on'),
            word: w.hidden ? null : w.textContent, shown: b.getClientRects().length > 0}; }""",
        selector,
    )
    return found


@pytest.mark.parametrize("name", LOOKS)
@pytest.mark.parametrize(
    ("language", "words"),
    [
        ("en", ["watching", "not watching", "paused", "not reachable", "reports nothing"]),
        (
            "de",
            ["beobachtet", "beobachtet nicht", "pausiert", "nicht erreichbar", "meldet nichts"],
        ),
    ],
)
def test_a_camera_on_the_plan_says_what_it_does_by_icon_and_word(
    browser: Browser, name: str, language: str, words: list[str]
) -> None:
    card = with_camera(browser, name, language)
    states = [WATCHING, NOT_WATCHING, PAUSED, LOST, SILENT]
    icons = [
        ["mdi:cctv", "mdi:eye"],
        ["mdi:cctv"],
        ["mdi:cctv", "mdi:pause"],
        ["mdi:cctv-off"],
        ["mdi:cctv", "mdi:exclamation"],
    ]

    badges = set()
    for state, icon, word in zip(states, icons, words, strict=True):
        cameras_are(card, state)
        assert camera(card) == {
            "icons": icon,  # another picture for each, so not by colour alone
            "said": f"Hall camera: {word}",
            "lit": state is WATCHING,
            "word": word if state in (LOST, SILENT) else None,
            "shown": True,
        }
        edge = card.js("q => getComputedStyle(sr(q)).borderTopStyle", HALL)
        assert (edge == "dashed") == (state in (LOST, SILENT)), word
        badges.update(
            card.js(
                "q => [...sr(q).querySelectorAll('i ha-icon')].map(i => getComputedStyle(i).color)",
                HALL,
            )
        )
    assert len(badges) == 1, "a badge is as dark on its light ground when the camera is dashed"
    quiet(card)


def test_the_plan_the_wall_and_the_cameras_card_say_the_same_of_every_state(
    browser: Browser,
) -> None:
    """The wall card has the rule in its own code, the plan has the one of the camera's card
    (``CAMERA_STATES``): whatever the entities say, all call it the same."""
    on_plan = with_camera(browser)
    on_wall = cards.open_card(browser, "wall", cards.camera_wall_config())
    hall = cards.CAMERAS.cameras[0]
    said = set()
    lost = (None, "unknown", "unavailable")
    for tracker, detection, paused, motion in itertools.product(
        ("home", "not_home", *lost),
        ("on", "off", *lost),
        ("on", "off", *lost),
        ("unknown", "unavailable", None),
    ):
        states = {TRACKER: tracker, DETECTION: detection, CAMERA_PAUSE: paused, MOTION: motion}
        cameras_are(on_plan, states)
        cameras_are(on_wall, states)
        wall = on_wall.text(f"[data-more='{LIVE}'] small").lower()
        plan = camera(on_plan)["said"].removeprefix("Hall camera: ")
        rule = next(
            kind
            for kind, when in render_dashboard.camera_states(hall)
            if all(states[entity] == state for entity, state in when)
        )
        assert plan == wall == rule.replace("_", " "), states
        said.add(plan)
    assert said == {"watching", "not watching", "paused", "not reachable", "reports nothing"}


@pytest.mark.parametrize("name", LOOKS)
@pytest.mark.parametrize("way", ["tap", "hold", "Enter", "Space"])
def test_a_camera_on_the_plan_opens_its_live_view_and_switches_nothing(
    browser: Browser, name: str, way: str
) -> None:
    """In every state, also while it is not reachable, as its card does; and nothing asks for a
    picture: the browser is asked for no resource and the card holds no picture or player."""
    card = with_camera(browser, name)
    for state in (WATCHING, NOT_WATCHING, PAUSED, LOST, SILENT):
        cameras_are(card, state)
        x, y, *_ = card.js("q => centre(q)", HALL)
        assert card.js("events.splice(0)") == [], "nothing opens by itself"
        if way in ("tap", "hold"):
            card.page.mouse.move(x, y)
            card.page.mouse.down()
            card.wait(700 if way == "hold" else 0)
            card.page.mouse.up()
        else:
            card.js("q => sr(q).focus()", HALL)
            card.page.keyboard.press(way)
        card.wait(150)
        assert card.js("events.splice(0)") == [LIVE], state
    assert card.calls() == []
    assert card.js("wsCalls") == []
    assert card.js("locations") == []
    assert card.js("all('img, video, iframe, picture, ha-camera-stream').length") == 0
    quiet(card)


@pytest.mark.parametrize("name", LOOKS)
def test_a_finger_held_on_a_camera_switches_nothing(browser: Browser, name: str) -> None:
    card = with_camera(browser, name, size=PHONE, touch=True)
    cameras_are(card, WATCHING)
    card.js("q => sr(q).scrollIntoView({block: 'center'})", HALL)
    x, y, *_ = card.js("q => centre(q)", HALL)
    session = card.page.context.new_cdp_session(card.page)
    touch = "Input.dispatchTouchEvent"
    session.send(touch, {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]})
    card.wait(900)
    session.send(touch, {"type": "touchEnd", "touchPoints": []})
    card.wait(400)

    assert card.calls() == []
    assert card.js("events") == [LIVE]


@pytest.mark.parametrize("name", LOOKS)
def test_a_camera_without_a_live_picture_is_no_button_and_a_tap_does_nothing(
    browser: Browser, name: str
) -> None:
    card = with_camera(browser, name)
    cameras_are(card, {"switch.cellar": "on", CAMERA_PAUSE: "off", OCCUPIED: "off"})
    assert camera(card, CELLAR)["said"] == "Cellar camera: watching"
    assert card.js("q => [sr(q).tagName, sr(q).getAttribute('role')]", CELLAR) == ["DIV", "img"]

    x, y, *_ = card.js("q => centre(q)", CELLAR)
    card.page.mouse.click(x, y)
    card.wait(150)

    assert card.js("events") == []
    assert card.js("locations") == [], "nor does the room under it open"
    assert card.calls() == []


@pytest.mark.parametrize("name", LOOKS)
def test_a_camera_whose_entities_are_missing_hides_nothing_else(
    browser: Browser, name: str
) -> None:
    card = with_camera(browser, name)
    everything = dict.fromkeys([TRACKER, DETECTION, CAMERA_PAUSE, LIVE, "switch.cellar"])
    cameras_are(card, {**everything, OCCUPIED: "off"})

    for selector, called in ((HALL, "Hall camera"), (CELLAR, "Cellar camera")):
        assert camera(card, selector) == {
            "icons": ["mdi:cctv-off"],
            "said": f"{called}: not reachable",
            "lit": False,
            "word": "not reachable",
            "shown": True,
        }
    assert "20.6" in card.text("button.r[data-go='/cave-heating/room-living_room']")
    assert "Dryer" in card.text("[data-machine]")
    assert card.js("all('[data-switch]').length") == 2
    quiet(card)


@pytest.mark.parametrize("name", ["plan", "neon-plan"])
def test_a_camera_stays_on_the_plan_while_somebody_is_home(browser: Browser, name: str) -> None:
    """The neon look, made for a wall, too."""
    card = with_camera(browser, name)
    for occupied in ("on", "unknown", None):
        cameras_are(card, NOT_WATCHING | {OCCUPIED: occupied})

        assert camera(card)["shown"], occupied
        card.js("q => sr(q).focus()", HALL)
        assert card.js("card.shadowRoot.activeElement !== null")


@pytest.mark.parametrize("name", LOOKS)
@pytest.mark.parametrize("live", ["switch.hall_detection", "lock.front_door", "camera.x' onx='"])
def test_the_plan_card_opens_nothing_but_a_camera_from_a_cameras_button(
    browser: Browser, name: str, live: str
) -> None:
    config = cards.camera_plan_config(name)
    config["floors"][0]["cameras"][0]["live"] = live
    card = cards.open_card(browser, name, None)

    assert card.js(
        "([n, c]) => { try { document.createElement(`cave-${n}-card`).setConfig(c); return false; }"
        " catch { return true; } }",
        [name, config],
    )


@pytest.mark.parametrize("name", LOOKS)
def test_a_cameras_name_with_markup_is_shown_as_text(browser: Browser, name: str) -> None:
    config = cards.camera_plan_config(name)
    for floor in config["floors"]:
        for one in floor["cameras"]:
            one["name"] = MARKUP
            for state in one["states"]:
                state["word"] = MARKUP
    card = cards.open_card(browser, name, config)
    cameras_are(card, LOST)

    assert camera(card)["said"] == f"{MARKUP}: {MARKUP}"
    assert camera(card)["word"] == MARKUP
    assert card.js("all('img, script').length") == 0
    assert card.js("window.pwned === undefined")
    quiet(card)


@pytest.mark.parametrize("name", LOOKS)
@pytest.mark.parametrize("size", SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
def test_a_camera_overlaps_nothing_and_is_large_enough_for_a_finger(
    browser: Browser, name: str, size: tuple[int, int]
) -> None:
    card = with_camera(browser, name, size=size, touch=size[0] < 1000)
    for state in (WATCHING, PAUSED, LOST, SILENT):
        cameras_are(card, {**state, "switch.cellar": state[DETECTION]})
        card.wait(100)
        mine = _boxes(card, "[data-cam], [data-caml], [data-cam] i")
        others = _boxes(card, "[data-switch], [data-machine] i, .r .n, .r .t, .r .s, .lab")
        assert len(mine) >= 2
        for a in mine:
            for b in others:
                apart = a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]
                assert apart, (state, a, b)
        for left, top, right, bottom in _boxes(card, "[data-cam]"):
            assert min(right - left, bottom - top) >= 43.5
    assert card.js("w => document.documentElement.scrollWidth <= w", size[0])


# ------------------------------- the floor plan and the neon look show the same (work package 116)

#: What a thing on a card looks like and says: its text and name, and every drawn property of it
#: and of what stands in it, the crossing-out included.
LOOK = """qs => { const drawn = e => [e.tagName, e.getAttribute('icon'), ...[null, '::after']
    .map(p => { const c = getComputedStyle(e, p); return [c.display, c.content, c.borderTopStyle,
      c.borderTopWidth, c.borderTopColor, c.backgroundColor, c.backgroundImage, c.color, c.opacity,
      c.boxShadow].join('|'); }), e.getAttribute('opacity')];
  const shown = qs.map(q => sr(q)).filter(e => e && !e.hidden);
  const seen = e => [e, ...e.querySelectorAll('*')]
    // display: contents has no box of its own: its children are asked for themselves
    .filter(x => getComputedStyle(x).display === 'contents'
      || x.checkVisibility({visibilityProperty: true})).map(x => x.tagName);
  return {words: shown.map(e => e.textContent.replace(/\\s+/g, ' ').trim()),
    visible: shown.map(seen),
    named: shown.map(e => e.getAttribute('aria-label')),
    looks: JSON.stringify(shown.flatMap(e => [e, ...e.querySelectorAll('*')].map(drawn)))}; }"""

#: Between a thing's drawing and its words.
WORDS = " words: "
CAMERA_THING = (
    [HALL, "[data-caml='0-0']"],
    {
        "watching": WATCHING,
        "not watching": NOT_WATCHING,
        "paused": PAUSED,
        "not reachable": LOST,
        "reports nothing": SILENT,
    },
)
LAMP, GUEST = "switch.lamp_1", "input_boolean.guest_mode"
DRYER = "sensor.cave_laundry_dryer"
PERSON = "device_tracker.one"


def room(temperature: str, climate: str, goal: int | None = 21) -> dict[str, Any]:
    """The living room with all a tile says of it: temperature, target or off, and humidity."""
    heating = [climate, {} if goal is None else {"temperature": goal}]
    return {
        "sensor.living_temperature": temperature,
        "sensor.living_humidity": "54",
        "climate.cave_living_room": heating,
    }


ROOM = {
    "warm": room("25", "heat"),
    "cold": room("15", "heat"),
    "off": room("25", "off", None),  # as warm as "warm": it differs by being off
    "unknown": room("unavailable", "heat"),
}


def one(entity: str, *states: str | None) -> dict[str, dict[str, str | None]]:
    return {str(state): {entity: state} for state in states}


#: Every state of every thing the plan card draws: selectors, and what the entities say.
PLAN_THINGS: dict[str, tuple[list[str], dict[str, dict[str, Any]]]] = {
    "camera": CAMERA_THING,
    "lamp": ([f"[data-switch='{LAMP}']"], one(LAMP, "on", "off", "unavailable")),
    "guest mode": ([f"[data-switch='{GUEST}']"], one(GUEST, "on", "off", "unavailable")),
    "tv": (["[data-tv]", "[data-tvl]"], one(TV, "on", "off", "unavailable")),
    "machine": (["[data-machine]"], one(DRYER, "running", "done", "stopped", "idle", "x")),
    "room": (["button.r[data-go='/cave-heating/room-living_room']", "[data-tint='0-0']"], ROOM),
    "glow": ([f"[data-glow='{LAMP}']"], one(LAMP, "on", "off")),
    "chips": ([".chips"], one(PERSON, "home", "not_home")),
}


@pytest.mark.parametrize("thing", PLAN_THINGS)
def test_the_neon_plan_shows_every_state_the_plan_shows(browser: Browser, thing: str) -> None:
    """The same words and names in both, and in both each state is drawn unlike every other also
    without its words, which a phone leaves out."""
    selectors, states = PLAN_THINGS[thing]
    both = [
        cards.open_card(browser, name, cards.full_config(name)) for name in ("plan", "neon-plan")
    ]
    seen: list[list[str]] = [[], []]
    for state, entities in states.items():
        found = []
        for card, looks in zip(both, seen, strict=True):
            cameras_are(card, dict.fromkeys((LAMP, GUEST, TV, DRYER)))
            cameras_are(card, entities)
            card.wait(100)
            said = card.js(LOOK, selectors)
            looks.append(said.pop("looks") + WORDS + "".join(said["words"]))
            found.append(said)
        assert found[0] == found[1], state
        assert found[0]["words"], state
        assert all(found[0]["visible"]), state
    for looks in seen:
        # A room says "Off" in words only, and its words are on every screen.
        drawings = {drawn if thing == "room" else drawn.split(WORDS)[0] for drawn in looks}
        assert len(drawings) == len(states), thing


#: A thing's edge and whether a line crosses it out.
SIGN = """q => { const e = sr(q), c = getComputedStyle(e), line = getComputedStyle(e, '::after');
  return [c.borderTopStyle, line.content !== 'none' && line.display !== 'none',
    e.getAttribute('aria-label')]; }"""


@pytest.mark.parametrize("language", ["en", "de"])
@pytest.mark.parametrize("name", LOOKS)
def test_what_is_not_reachable_has_one_sign_on_both_plans(
    browser: Browser, name: str, language: str
) -> None:
    """Dashed and struck through, and said in the name; a camera that only reports nothing is
    dashed and not struck through."""
    card = cards.open_card(browser, name, cards.full_config(name, language))
    cameras_are(card, {LAMP: "unavailable", GUEST: "unavailable", TV: "unavailable"} | LOST)
    lost = "Not reachable" if language == "en" else "nicht erreichbar"
    guest = "Guest mode" if language == "en" else "Gastmodus"
    for thing, said in [
        (f"[data-switch='{LAMP}']", f"Lamp 1, {lost}"),
        (f"[data-switch='{GUEST}']", f"{guest}, {lost}"),
        ("[data-tv]", None),
        (HALL, None),
    ]:
        edge, struck, label = card.js(SIGN, thing)
        assert (edge, struck) == ("dashed", True), thing
        assert said is None or label == said, thing

    cameras_are(card, {LAMP: "on", GUEST: "off"} | SILENT)
    assert card.js(SIGN, HALL)[:2] == ["dashed", False]
    for thing, said in [(f"[data-switch='{LAMP}']", "Lamp 1"), (f"[data-switch='{GUEST}']", guest)]:
        assert card.js(SIGN, thing) == ["solid", False, said]


WALL_THINGS: dict[str, tuple[list[str], dict[str, dict[str, Any]]]] = {
    "camera": ([f".acts [data-more='{LIVE}']"], CAMERA_THING[1]),
    "lamp": ([f"[data-lamp='{LAMP}']"], one(LAMP, "on", "off", "unavailable")),
    "machine": (
        [f".people [data-more='{DRYER}']"],
        one(DRYER, "running", "done", "stopped", "idle"),
    ),
    "home mode": (
        [".acts [data-mode], .acts [data-go]"],
        one("select.cave_home_mode", "auto", "away", "off", "unavailable"),
    ),
    "tv": (["cave-tv-card"], one(TV, "on", "off", "unavailable")),
    "people": ([".people"], one(PERSON, "home", "not_home")),
    # A room's name, temperature, target or off, and humidity.
    "room": ([f"[data-room='0'] {part}" for part in (".nm b", ".tv", ".sub", ".hv")], ROOM),
}


@pytest.mark.parametrize("thing", WALL_THINGS)
def test_the_neon_card_shows_every_state_the_wall_shows(browser: Browser, thing: str) -> None:
    selectors, states = WALL_THINGS[thing]
    both = [cards.open_card(browser, name, cards.full_config(name)) for name in ("wall", "neon")]
    seen: list[list[str]] = [[], []]
    for state, entities in states.items():
        found = []
        for card, looks in zip(both, seen, strict=True):
            cameras_are(card, entities)
            card.wait(100)
            said = card.js(LOOK, selectors)
            looks.append(said.pop("looks") + "".join(said["words"]))
            found.append(said)
        assert found[0] == found[1], state
        assert found[0]["words"], state
        assert all(found[0]["visible"]), state
    for looks in seen:
        assert len(set(looks)) == len(states), thing


# ------------------------------------------- the floor plan in the neon look (work package 86)

PLAN_TAB, ROOMS_TAB = "/cave-neon/plan", "/cave-neon/neon"


def shown(card: cards.Card) -> str:
    """The element of the card on the screen."""
    return str(card.js("card.tagName.toLowerCase()"))


def press(card: cards.Card, words: str) -> None:
    """A real click, or tap, on the tab of these words."""
    card.page.locator(f"#host > * button.tab:has-text('{words}')").click()
    card.wait(250)


@pytest.mark.parametrize(
    ("size", "touch"), [((1280, 800), True), ((1440, 900), False), (PHONE, True)]
)
@pytest.mark.parametrize(
    ("language", "rooms", "rest"),
    [("en", "Rooms", ["Settings", "Maintenance"]), ("de", "Räume", ["Einstellungen", "Wartung"])],
)
def test_the_tabs_lead_from_the_rooms_to_the_plan_and_back(
    browser: Browser,
    size: tuple[int, int],
    touch: bool,
    language: str,
    rooms: str,
    rest: list[str],
) -> None:
    card = cards.open_views(
        browser,
        cards.neon_views(),
        size=size,
        touch=touch,
        before=f"language = '{language}'",
    )
    assert card.texts(".tab") == [rooms, "Plan", *rest]
    for path, now, names in [
        (ROOMS_TAB, rooms, [rooms, "Plan", *rest]),
        (PLAN_TAB, "Plan", [rooms, "Plan"]),
        (ROOMS_TAB, rooms, [rooms, "Plan", *rest]),
    ]:
        if card.js("location.pathname") != path:
            press(card, now)
        assert card.js("location.pathname") == path
        assert shown(card) == ("cave-neon-plan-card" if path == PLAN_TAB else "cave-neon-card")
        assert card.texts(".tab") == names
        assert card.texts(".tab.now") == [now]
        assert card.js(
            "all('.tab').map(b => [b.getAttribute('aria-current'), b.hasAttribute('data-go')])"
        ) == [["page", False] if name == now else [None, True] for name in names]
    assert card.calls() == []
    quiet(card)


def test_the_present_tab_differs_by_more_than_colour(browser: Browser) -> None:
    """A solid edge around it, and none around the others (D4)."""
    card = cards.open_views(browser, cards.neon_views(), start=PLAN_TAB)
    edges = card.js("all('.tab').map(b => getComputedStyle(b).borderTopColor.endsWith(', 0)'))")
    assert edges == [True, False]  # the present tab's edge is drawn, the other's is clear


#: Addresses a changed configuration might name. None may be reached from a tab.
ELSEWHERE = [
    "/config/dashboard",
    "/cave-neon",
    "/cave-neon/other",
    "/cave-neon/neon/x",
    "/cave-neon/plan/..",
    "/cave-neon/plan?x=1",
    "/cave-neon/plan#x",
    "/cave-neonx/plan",
    "/cave-neon/Plan",
    "/cave-wall/wall",
    "//example.org/cave-neon/plan",
    "https://example.org/cave-neon/plan",
    "javascript:alert(1)",
]


@pytest.mark.parametrize("view", [ROOMS_TAB, PLAN_TAB])
def test_a_tab_with_another_address_goes_nowhere(browser: Browser, view: str) -> None:
    other = "plan" if view == ROOMS_TAB else "rooms"
    for path in ELSEWHERE:
        views = cards.neon_views()
        for config in views.values():
            for tab in config["tabs"]:
                if tab["kind"] == other:
                    tab["path"] = path
        card = cards.open_views(browser, views, start=view)
        press(card, "Plan" if other == "plan" else "Rooms")
        assert card.js("location.pathname") == view, path
        assert card.js("locations") == [], path
        card.page.context.close()


@pytest.mark.parametrize("name", ["wall", "plan", "neon", "neon-plan"])
def test_a_card_goes_to_the_heatings_pages_and_the_neon_two_and_nowhere_else(
    browser: Browser, name: str
) -> None:
    card = made(browser, name)
    for path in ELSEWHERE:
        card.js("p => card._go(p)", path)
    assert card.js("locations") == []
    for path in ["/cave-heating", "/cave-heating/room-bedroom", ROOMS_TAB, PLAN_TAB]:
        card.js("p => card._go(p)", path)
        assert card.js("location.pathname") == path
    assert len(card.js("locations")) == 4


def test_without_tabs_the_plain_plan_card_does_nothing_new(browser: Browser) -> None:
    """No place for tabs, no whole screen on a touch device, and no listener or observer more."""
    for make, listeners in [(plan, 2), (neon_plan, 3)]:
        card = make(browser, size=(1280, 800), touch=True)
        assert card.js("live.listeners - window.before") == listeners
        assert card.js("!!sr('.nav')") == (make is neon_plan)
        assert card.js("sr('.p').classList.contains('full')") == (make is neon_plan)
        assert card.js("!!card._ro") == (make is neon_plan)


def box(card: cards.Card, selector: str) -> dict[str, float]:
    found: dict[str, float] = card.js("q => sr(q).getBoundingClientRect().toJSON()", selector)
    return found


@pytest.mark.parametrize("view", [ROOMS_TAB, PLAN_TAB])
def test_on_a_touch_device_the_view_covers_the_header_and_with_a_mouse_it_stays(
    browser: Browser, view: str
) -> None:
    root = ".w" if view == ROOMS_TAB else ".p"
    touched = cards.open_views(browser, cards.neon_views(), touch=True, start=view)
    assert box(touched, root)["top"] == 0
    assert box(touched, root)["height"] == 800
    moused = cards.open_views(browser, cards.neon_views(), start=view)
    assert box(moused, root)["top"] == 56


def test_the_plan_stands_beside_a_docked_sidebar_and_follows_it(browser: Browser) -> None:
    card = cards.open_views(browser, cards.neon_views(), touch=True, start=PLAN_TAB)
    assert box(card, ".p")["left"] == 0
    for width in (256, 0, 100):
        card.js("w => document.getElementById('host').style.marginLeft = w + 'px'", width)
        card.wait(150)
        assert box(card, ".p")["left"] == width


def test_a_dashboard_in_edit_mode_keeps_the_header(browser: Browser) -> None:
    card = cards.open_views(browser, cards.neon_views(), touch=True, start=PLAN_TAB)
    card.js("history.pushState(null, '', location.pathname + '?edit=1'); card._full()")
    assert box(card, ".p")["top"] == 56


@pytest.mark.parametrize("size", [PHONE, (915, 412)], ids=["portrait", "low"])
def test_the_plan_on_a_phone_is_part_of_the_page(browser: Browser, size: tuple[int, int]) -> None:
    card = cards.open_views(browser, cards.neon_views(), size=size, touch=True, start=PLAN_TAB)
    assert card.js("getComputedStyle(sr('.p')).position") == "relative"


def test_a_plan_higher_than_the_screen_scrolls_inside(browser: Browser) -> None:
    card = cards.open_views(browser, cards.neon_views(6), touch=True, start=PLAN_TAB)
    assert card.js("sr('.p').scrollHeight > sr('.p').clientHeight + 200")
    assert card.js("getComputedStyle(sr('.p')).overflowY") == "auto"
    card.page.mouse.move(600, 500)
    for _ in range(30):
        card.page.mouse.wheel(0, 500)
    card.wait(300)
    assert card.js("all('.fl').at(-1).getBoundingClientRect().bottom") <= 800
    # The monitor's frame is as tall as what scrolls.
    assert card.js(
        "sr('.edge').getBoundingClientRect().height >= sr('.grid').getBoundingClientRect().height"
    )


@pytest.mark.parametrize(
    ("floors", "size"), [(1, (1280, 800)), (1, (1024, 640)), (1, (1920, 1080)), (2, (1280, 800))]
)
def test_a_plan_of_one_or_two_floors_fits_a_landscape_screen(
    browser: Browser, floors: int, size: tuple[int, int]
) -> None:
    card = cards.open_views(
        browser, cards.neon_views(floors), size=size, touch=True, start=PLAN_TAB
    )
    assert card.js("sr('.p').scrollHeight <= sr('.p').clientHeight + 1")


def test_the_neon_plan_card_takes_over_nothing_that_acts(browser: Browser) -> None:
    card = neon_plan(browser)
    own = card.js("Object.getOwnPropertyNames(customElements.get('cave-neon-plan-card').prototype)")
    assert "_build" in own
    assert not set(own) & {*ACTING, "hass", "_may", "_listen", "_more", "_full", "_size"}
    assert card.js("card instanceof customElements.get('cave-plan-card')")


def test_the_neon_plan_card_waits_for_the_plan_card(browser: Browser) -> None:
    card = cards.open_card(browser, "neon-plan", None, base_first=False)
    card.wait(200)
    assert card.js("customElements.get('cave-neon-plan-card') === undefined")
    card.page.add_script_tag(content=(cards.WWW / "cave-plan-card.js").read_text("utf-8"))
    card.page.wait_for_function("!!customElements.get('cave-neon-plan-card')")
    quiet(card)


def test_the_neon_plan_cards_words_are_in_both_languages(browser: Browser) -> None:
    card = cards.open_card(browser, "neon-plan", None)
    english, german = card.js("[PLAN_WORDS.en, PLAN_WORDS.de]")
    assert set(english) == set(german)
    assert all(str(word).strip() for word in [*english.values(), *german.values()])
    card = neon_plan(browser, before="language = 'de'")
    assert card.texts(".tab") == ["Räume", "Plan"]
    assert card.text(".addr") == "home://plan"
    assert "Außen" in card.text(".chips")


#: A lamp on and one not reachable, a hot room, a person out, a machine running.
PLAN_STATES = """() => { S('switch.lamp_1', 'on'); S('sensor.living_temperature', '27');
  S('sensor.cave_laundry_dryer', 'running',
    {started: new Date(Date.now() - 2700000).toISOString()});
  S('device_tracker.two', 'not_home', {friendly_name: 'Robin'});
  S('sensor.hall_temperature', 'unavailable'); push(); }"""


@pytest.mark.parametrize("size", [PHONE, TABLET, DESKTOP], ids=lambda s: f"{s[0]}x{s[1]}")
@pytest.mark.parametrize("floors", [1, 2])
def test_every_text_of_the_neon_plan_is_readable(
    browser: Browser, size: tuple[int, int], floors: int
) -> None:
    card = neon_plan(browser, floors, size=size, touch=size[0] < 1000)
    card.js(PLAN_STATES)
    card.wait(500)
    assert faint(card, ".p", 10) == []
    card.js("S('switch.lamp_1', 'unavailable'); S('input_boolean.guest_mode', 'on'); push()")
    card.wait(400)
    assert faint(card, ".p", 10) == []


#: Words that are broken apart, or reach out of what clips them, or out of their floor or screen.
JS_CUT_WORDS = r"""() => { const out = [], walk = document.createTreeWalker(card.shadowRoot, NodeFilter.SHOW_TEXT);
  while (walk.nextNode()) { const node = walk.currentNode, el = node.parentElement;
    if (el.closest('style')) continue;
    const seen = getComputedStyle(el); if (seen.visibility === 'hidden') continue;
    for (const word of node.textContent.matchAll(/\S+/g)) {
      const range = document.createRange(); range.setStart(node, word.index); range.setEnd(node, word.index + word[0].length);
      const rects = [...range.getClientRects()].filter(r => r.width > .5); if (!rects.length) continue;
      if (rects.length > 1) out.push(['broken', word[0]]);
      for (const r of rects) {
        if (r.left < -1 || r.right > innerWidth + 1) out.push(['off the screen', word[0]]);
        const floor = el.closest('.fl')?.getBoundingClientRect();
        if (floor && (r.left < floor.left - 1 || r.right > floor.right + 1)) out.push(['out of its floor', word[0]]);
        for (let a = el; a; a = a.parentElement) { const s = getComputedStyle(a), b = a.getBoundingClientRect();
          const x = ['hidden', 'clip', 'auto'].includes(s.overflowX), y = ['hidden', 'clip'].includes(s.overflowY);
          if (x && (r.left < b.left - 1 || r.right > b.right + 1)) out.push(['cut', word[0], a.className]);
          if (y && (r.top < b.top - 1 || r.bottom > b.bottom + 1)) out.push(['cut', word[0], a.className]); } } } }
  return out; }"""  # noqa: E501


@pytest.mark.parametrize("language", ["en", "de"])
@pytest.mark.parametrize(
    "size", [(360, 640), PHONE, (1280, 800), (1920, 1080)], ids=lambda s: f"{s[0]}x{s[1]}"
)
@pytest.mark.parametrize("floors", [1, 2, 6])
def test_no_word_of_the_neon_plan_is_cut_and_nothing_scrolls_sideways(
    browser: Browser, floors: int, size: tuple[int, int], language: str
) -> None:
    card = neon_plan(
        browser, floors, size=size, touch=size[0] < 1000, before=f"language = '{language}'"
    )
    card.js(PLAN_STATES)
    card.wait(500)
    assert card.js("all('.fl').length") == floors
    assert card.js(JS_CUT_WORDS) == []
    assert card.js("w => document.documentElement.scrollWidth <= w", size[0])
    assert card.js("sr('.p').scrollWidth <= sr('.p').clientWidth")
    quiet(card)


#: What shows a control's state without its colours: the edge, a ring, a stroke through it, and
#: whether it is filled light or dark.
JS_SHAPE = r"""q => { const e = sr(q), s = getComputedStyle(e), after = getComputedStyle(e, '::after');
  const [r, g, b, a = 1] = s.backgroundColor.match(/[\d.]+/g).map(Number);
  return [s.borderTopStyle, s.borderTopWidth, s.boxShadow === 'none' ? 'flat' : 'ringed',
    after.content === 'none' ? 'whole' : 'struck', (r + g + b) / 3 * a > 90 ? 'filled' : 'dark']; }"""  # noqa: E501


def test_a_lamp_that_is_on_off_or_not_reachable_differs_by_more_than_colour(
    browser: Browser,
) -> None:
    card = neon_plan(browser)
    shapes = []
    for state in ("on", "off", "unavailable"):
        card.js("s => { S('switch.lamp_1', s); push(); }", state)
        card.wait(100)
        shapes.append(tuple(card.js(JS_SHAPE, "[data-switch='switch.lamp_1']")))
    assert len(set(shapes)) == 3, shapes


def test_a_machines_states_differ_by_more_than_colour(browser: Browser) -> None:
    card = neon_plan(browser)
    shapes = []
    for state in ("idle", "running", "done", "stopped", "unavailable"):
        card.js("s => { S('sensor.cave_laundry_dryer', s); push(); }", state)
        card.wait(100)
        shapes.append(tuple(card.js(JS_SHAPE, "[data-machine] i")))
    assert len(set(shapes)) == 5, shapes


def test_nothing_on_the_neon_plan_moves_for_good(browser: Browser) -> None:
    card = neon_plan(browser)
    card.js("S('sensor.cave_laundry_dryer', 'running'); push()")
    card.wait(700)
    assert card.js("card.shadowRoot.getAnimations().length") == 0
    card.page.emulate_media(reduced_motion="reduce")
    card.js("c => card.setConfig(c)", config_of("neon-plan"))
    assert card.js("card.shadowRoot.getAnimations().length") == 0


@pytest.mark.parametrize("view", [ROOMS_TAB, PLAN_TAB])
@pytest.mark.parametrize("size", [*SIZES, (1920, 1080)], ids=lambda s: f"{s[0]}x{s[1]}")
def test_every_tab_is_a_fingers_size_on_the_screen(
    browser: Browser, size: tuple[int, int], view: str
) -> None:
    card = cards.open_views(
        browser, cards.neon_views(), size=size, touch=size[0] < 1000, start=view
    )
    assert (
        card.js(
            """width => all('.tab').filter(b => { const r = b.getBoundingClientRect();
              return r.width < 43.5 || r.height < 43.5 || r.left < 0 || r.right > width; })
              .map(b => b.textContent)""",
            size[0],
        )
        == []
    )


#: The colour in the middle of small patches of a picture: the median of each channel.
JS_COLOURS = """async ([png, patches]) => {
  const image = await createImageBitmap(await (await fetch('data:image/png;base64,' + png)).blob());
  const canvas = new OffscreenCanvas(image.width, image.height), c = canvas.getContext('2d');
  c.drawImage(image, 0, 0);
  return patches.map(([x, y, w, h]) => { const d = c.getImageData(x, y, w, h).data;
    return [0, 1, 2].map(k => { const v = []; for (let i = k; i < d.length; i += 4) v.push(d[i]);
      return v.sort((a, b) => a - b)[Math.floor(v.length / 2)]; }); }); }"""

#: Every room of the plan at the same temperature, no lamp on.
AT = """t => { for (const id of Object.keys(states)) if (id.startsWith('sensor.')
  && id.endsWith('_temperature') && !id.includes('outdoor')) S(id, t); push(); }"""


def colours(card: cards.Card, patches: list[list[int]]) -> list[list[int]]:
    png = base64.b64encode(card.page.screenshot()).decode()
    other = card.page.context.browser.new_page()
    found: list[list[int]] = other.evaluate(JS_COLOURS, [png, patches])
    other.close()
    return found


@pytest.mark.parametrize("size", [TABLET, (1280, 800)], ids=lambda s: f"{s[0]}x{s[1]}")
@pytest.mark.parametrize(("temperature", "end"), [("12", 0), ("24", 1)])
def test_a_rooms_colour_is_the_legends_colour_for_its_temperature(
    browser: Browser, temperature: str, end: int, size: tuple[int, int]
) -> None:
    """The key from 12 to 24 degrees can be read against the rooms (D11)."""
    card = neon_plan(browser, size=size)
    card.js(AT, temperature)
    card.wait(500)
    key, room = card.js(
        """(() => [sr('.scale i'), sr('[data-tint="0-1"]')].map(e => {
          const r = e.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }))()"""
    )
    ends = [
        [round(key[0]) + 2, round(key[1]) + 2, 3, round(key[3]) - 4],
        [round(key[0] + key[2]) - 4, round(key[1]) + 2, 3, round(key[3]) - 4],
    ]
    inside = [round(room[0] + room[2] * 0.85), round(room[1] + room[3] * 0.2), 9, 9]
    *legend, drawn = colours(card, [*ends, inside])
    assert max(abs(a - b) for a, b in zip(drawn, legend[end], strict=True)) <= 8, (drawn, legend)
    assert max(abs(a - b) for a, b in zip(legend[0], legend[1], strict=True)) > 50


@pytest.mark.parametrize("size", [PHONE, TABLET, DESKTOP], ids=lambda s: f"{s[0]}x{s[1]}")
@pytest.mark.parametrize("temperature", ["12", "16", "20", "24"])
def test_every_text_in_a_room_of_every_warmth_is_readable(
    browser: Browser, temperature: str, size: tuple[int, int]
) -> None:
    card = neon_plan(browser, size=size, touch=size[0] < 1000)
    for lamp in ("off", "on"):
        card.js("s => { S('switch.lamp_1', s); push(); }", lamp)
        card.js(AT, temperature)
        card.wait(400)
        assert faint(card, ".p", 10) == []


# --- The shopping list's chip (concept section 24, rule X3) ------------------------------------

SHOPPING_LIST = "todo.shopping_list"


def shopping_wall_config(language: str = "en") -> dict[str, Any]:
    with speaking(language):
        household = household_file.Household(shopping=SHOPPING_LIST)
        return wall_card(cards.home(), Loaded(household=household))


def open_shopping_wall(
    browser: Browser, state: str | None, language: str = "en", **options: Any
) -> Any:
    card = cards.open_card(browser, "wall", shopping_wall_config(language), **options)
    if state is not None:
        card.js(
            "([e, s, n]) => { S(e, s, {friendly_name: n}); push(); }",
            [SHOPPING_LIST, state, MARKUP],
        )
    return card


@pytest.mark.parametrize("size", [PHONE, TABLET])
@pytest.mark.parametrize(
    ("state", "said"),
    [
        ("0", "Nothing to buy"),
        ("1", "1 to buy"),
        ("5", "5 to buy"),
        ("unavailable", "List not reachable."),
        ("unknown", "List not reachable."),
        (None, "List not reachable."),
    ],
)
def test_the_shopping_chip_says_the_number(
    browser: Browser, size: tuple[int, int], state: str | None, said: str
) -> None:
    card = open_shopping_wall(browser, state, size=size)

    chip = card.page.locator("cave-wall-card .chip.shop")

    assert chip.inner_text().startswith(said)
    box = chip.bounding_box()
    assert box is not None
    assert box["height"] >= 43.5  # a finger's size
    assert card.js("window.pwned") is None


def test_a_tap_on_the_shopping_chip_opens_the_page_and_calls_nothing(browser: Browser) -> None:
    card = open_shopping_wall(browser, "3")

    card.page.locator("cave-wall-card .chip.shop").click()

    assert card.js("location.pathname") == "/cave-heating/shopping"
    assert card.calls() == []


def test_the_shopping_chip_in_german_and_in_the_neon_look(browser: Browser) -> None:
    with speaking("de"):
        neon = shopping_wall_config("de") | {"type": NEON.card}
    card = cards.open_card(browser, "neon", neon, size=(1280, 800))
    card.js("e => { S(e, '5'); push(); }", SHOPPING_LIST)

    chip = card.page.locator("cave-neon-card .chip.shop")

    assert chip.inner_text() == "5 offen"
    box = chip.bounding_box()
    assert box is not None
    assert box["height"] >= 43.5


# --- The day's appointments on the wall (concept section 24, rules X11 and X14) ----------------

CALENDARS = ("calendar.home", "calendar.visitors")
TODAY = datetime(2027, 3, 10, 9, 0)  # a Wednesday, invented


def appointment(
    start: str, end: str, title: str = "Dentist", *, all_day: bool = False, state: str = "off"
) -> tuple[str, dict[str, Any]]:
    """A calendar's state and attributes, as Home Assistant writes them."""
    return state, {
        "message": title,
        "all_day": all_day,
        "start_time": start,
        "end_time": end,
        "location": "Zz Street",
        "description": "Zz notes",
    }


def open_appointments_wall(
    browser: Browser,
    states: list[tuple[str, dict[str, Any]] | None],
    show: str = "title",
    language: str = "en",
    name: str = "wall",
    now: datetime = TODAY,
) -> Any:
    household = household_file.Household(
        shopping=None, calendars=CALENDARS, appointments_on_wall=show
    )
    with speaking(language):
        config = wall_card(cards.home(), Loaded(household=household))
    if name == "neon":
        config["type"] = NEON.card
    card = cards.open_card(browser, name, config, now=now)
    for entity, found in zip(CALENDARS, states, strict=False):
        if found is not None:
            card.js("([e, s, a]) => { S(e, s, a); push(); }", [entity, *found])
    return card


def appointment_chips(card: Any) -> list[str]:
    return [text.strip() for text in card.texts(".chip.appt")]


LATER = appointment("2027-03-10 15:00:00", "2027-03-10 16:00:00")
SOON = appointment("2027-03-10 11:30:00", "2027-03-10 12:00:00", "Plumber")
WHOLE_DAY = appointment("2027-03-10 00:00:00", "2027-03-11 00:00:00", "Fair", all_day=True)


@pytest.mark.parametrize(
    ("states", "said"),
    [
        ([LATER], ["Next at 15:00 · Dentist"]),
        ([LATER, SOON], ["Next at 11:30 · Plumber"]),
        ([SOON, LATER], ["Next at 11:30 · Plumber"]),
        ([WHOLE_DAY], ["Next today, all day · Fair"]),
        # A time of today is said before the whole day.
        ([WHOLE_DAY, LATER], ["Next at 15:00 · Dentist"]),
        # Runs over several days, today among them.
        (
            [appointment("2027-03-08 00:00:00", "2027-03-12 00:00:00", "Fair", all_day=True)],
            ["Next today, all day · Fair"],
        ),
        # Ends today at midnight: yesterday's.
        ([appointment("2027-03-09 00:00:00", "2027-03-10 00:00:00", all_day=True)], []),
        ([appointment("2027-03-11 00:00:00", "2027-03-12 00:00:00", all_day=True)], []),
        # Running, tomorrow, nothing, not reachable.
        ([appointment("2027-03-10 08:30:00", "2027-03-10 10:00:00", state="on")], []),
        ([appointment("2027-03-09 23:00:00", "2027-03-10 10:00:00", state="on")], []),
        ([appointment("2027-03-11 11:00:00", "2027-03-11 12:00:00")], []),
        ([("off", {})], []),
        ([("unavailable", LATER[1])], []),
        ([("unknown", LATER[1])], []),
        ([None], []),
    ],
)
def test_the_appointment_chip_says_the_next_of_today(
    browser: Browser, states: list[tuple[str, dict[str, Any]] | None], said: list[str]
) -> None:
    card = open_appointments_wall(browser, states)

    assert appointment_chips(card) == said
    assert "Zz" not in card.text(".w")  # never a place or notes


def test_with_time_the_appointment_chip_says_no_title(browser: Browser) -> None:
    card = open_appointments_wall(browser, [LATER], show="time")

    assert appointment_chips(card) == ["Next at 15:00"]
    assert "Dentist" not in str(card.js("card.shadowRoot.innerHTML"))


@pytest.mark.parametrize(("name", "tag"), [("wall", "cave-wall-card"), ("neon", "cave-neon-card")])
def test_a_tap_on_the_appointment_chip_opens_the_page_in_german(
    browser: Browser, name: str, tag: str
) -> None:
    card = open_appointments_wall(browser, [LATER], language="de", name=name)
    assert appointment_chips(card) == ["Nächster um 15:00 Uhr · Dentist"]
    chip = card.page.locator(f"{tag} .chip.appt")
    box = chip.bounding_box()
    assert box is not None
    assert box["height"] >= 43.5

    chip.click()

    assert card.js("location.pathname") == "/cave-heating/appointments"
    assert card.calls() == []


@pytest.mark.parametrize("name", ["wall", "neon"])
def test_an_appointments_title_is_cleaned_and_cut_as_the_module_does(
    browser: Browser, name: str
) -> None:
    """The card cannot call ``shown.py``: the list of difficult texts goes through both. Of a title
    of which nothing is left the time stays."""
    card = open_appointments_wall(browser, [LATER], name=name)
    _, attributes = LATER
    ordinary = "Zahnärztin (Kontrolle) & Prophylaxe - 1. Stock"
    at_the_limit = ["x" * 60, "x" * 61, "x" * 58 + " yyy"]
    for text in [*TEXTS, ordinary, *at_the_limit, "\N{ZERO WIDTH SPACE}"]:
        said = rules.cut(rules.cleaned(text), 60)
        changed = [CALENDARS[0], "off", attributes | {"message": text}]
        card.js("([e, s, a]) => { S(e, s, a); push(); }", changed)
        chip = card.js("() => sr('.chip.appt').textContent")
        assert chip == ("Next at 15:00" + (f" · {said}" if said else "")), ascii(text)
    assert card.errors == []


def test_a_whole_day_without_a_title_that_shows_is_still_said(browser: Browser) -> None:
    day = ("2027-03-10 00:00:00", "2027-03-11 00:00:00", "\N{ZERO WIDTH SPACE} \N{SOFT HYPHEN}")
    card = open_appointments_wall(browser, [appointment(*day, all_day=True)])

    assert appointment_chips(card) == ["Next today, all day"]


def test_a_hostile_appointment_title_stays_text_and_is_cut(browser: Browser) -> None:
    title = f'{MARKUP} {{{{ states("sensor.x") }}}}\n\n' + "x" * 5000
    card = open_appointments_wall(
        browser, [appointment("2027-03-10 15:00:00", "2027-03-10 16:00:00", title)]
    )

    (said,) = appointment_chips(card)

    shown = said.removeprefix("Next at 15:00 · ")
    assert len(shown) == 60
    assert shown.endswith("…")
    assert shown.startswith(" ".join(MARKUP.split())[:20])
    assert card.js("window.pwned") is None
    assert card.js("all('.chip.appt img, .chip.appt script').length") == 0
