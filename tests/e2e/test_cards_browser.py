"""The units of the system's own cards (work package 70; ``cards_browser.py`` is the stub).

They need a browser (``uv run playwright install chromium``) and are skipped without one, but not
where ``CAVE_E2E`` is set: the end-to-end job runs them and must not pass by skipping.
"""

from __future__ import annotations

import math
import os
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from typing import Any

import pytest
from playwright.sync_api import Browser, sync_playwright
from playwright.sync_api import Error as PlaywrightError

from tests.e2e import cards_browser as cards

PHONE, TABLET, DESKTOP = (390, 844), (820, 1180), (1440, 900)
SIZES = [PHONE, TABLET, DESKTOP, (360, 640), (915, 412), (1280, 800), (1024, 640)]
MARKUP = '"><img src=x onerror="window.pwned=1"><b>&\''


@pytest.fixture
def browser() -> Iterator[Browser]:
    with sync_playwright() as playwright:
        try:
            found = playwright.chromium.launch(
                channel=os.environ.get("CAVE_E2E_BROWSER_CHANNEL") or None
            )
        except PlaywrightError:
            if os.environ.get("CAVE_E2E"):
                raise
            pytest.skip("no browser installed: uv run playwright install chromium")
        yield found
        found.close()


def wall(browser: Browser, lamps: int = 3, **options: Any) -> cards.Card:
    return cards.open_card(browser, "wall", cards.wall_config(lamps), **options)


def plan(browser: Browser, **options: Any) -> cards.Card:
    return cards.open_card(browser, "plan", cards.plan_config(), **options)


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
    top, bottom, left, right, height, width = card.js(
        "(() => { const b = sr('.ask div').getBoundingClientRect();"
        " return [b.top, b.bottom, b.left, b.right, innerHeight, innerWidth]; })()"
    )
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


@pytest.mark.parametrize("name", ["wall", "plan"])
def test_every_call_is_on_an_entity_of_the_configuration(browser: Browser, name: str) -> None:
    """Every button and every switch is pressed; what arrives is on the configuration's own."""
    card = wall(browser) if name == "wall" else plan(browser)
    card.js(
        """(() => { for (const b of all('button:not(.yes):not(.no):not([data-room])')) { b.click();
          if (card.shadowRoot.querySelector('.ask.open')) sr('.yes').click(); } })()"""
    )
    card.wait(1300)
    config = cards.wall_config() if name == "wall" else cards.plan_config()
    allowed = set()
    for room in config.get("rooms", []):
        allowed |= {room.get("climate"), room.get("resume")}
    for floor in config.get("floors", []):
        allowed |= {lamp["entity"] for lamp in floor.get("lamps", [])}
        allowed |= {r["switch"]["entity"] for r in floor["rooms"] if "switch" in r}
    allowed |= {lamp["entity"] for lamp in config.get("lamps", [])} | {config.get("home_mode")}
    allowed.add(config.get("everything_off"))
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
        ("wall", "input_button", "press", "input_button.cave_good_night"),  # no good_night key
        ("plan", "homeassistant", "toggle", "input_boolean.other"),
        ("plan", "climate", "set_temperature", "climate.cave_living_room"),
    ],
)
def test_a_call_outside_the_list_never_reaches_home_assistant(
    browser: Browser, name: str, domain: str, service: str, entity: str
) -> None:
    card = wall(browser) if name == "wall" else plan(browser)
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
        ("wall", "c.good_night = {button: 'input_button.other'}"),
        ("plan", "c.floors[0].lamps[0].entity = 'lock.front_door'"),
        ("plan", "c.floors[1].rooms[0].switch.entity = 'switch.guest'"),
        ("plan", "delete c.floors"),
    ],
)
def test_a_configuration_with_a_foreign_entity_is_refused(
    browser: Browser, name: str, change: str
) -> None:
    config = cards.wall_config() if name == "wall" else cards.plan_config()
    card = cards.open_card(browser, name, None)
    refused = card.js(
        f"""c => {{ {change}; const card = document.createElement('cave-{name}-card');
          try {{ card.setConfig(c); return false; }} catch (e) {{ return true; }} }}""",
        config,
    )
    assert refused


@pytest.mark.parametrize("name", ["wall", "plan"])
def test_text_with_markup_is_shown_as_text(browser: Browser, name: str) -> None:
    config = cards.wall_config() if name == "wall" else cards.plan_config()
    if name == "wall":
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


@pytest.mark.parametrize("name", ["wall", "plan"])
def test_no_timer_or_listener_is_left_over_however_often_the_card_returns(
    browser: Browser, name: str
) -> None:
    card = wall(browser) if name == "wall" else plan(browser)
    once = card.js("[live.timers.size, live.listeners]")
    card.js(
        "(() => { for (let i = 0; i < 30; i++) { const p = card.parentNode; card.remove(); p.append(card); } })()"  # noqa: E501
    )
    card.js(
        "c => card.setConfig(c)", cards.wall_config() if name == "wall" else cards.plan_config()
    )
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


@pytest.mark.parametrize("name", ["wall", "plan"])
def test_the_language_follows_home_assistants(browser: Browser, name: str) -> None:
    for language, outside, six in (
        ("en", "Outside", "6.4"),
        ("de", "Außen", "6,4"),
        ("fr", "Outside", "6.4"),
    ):
        card = cards.open_card(
            browser,
            name,
            cards.wall_config() if name == "wall" else cards.plan_config(),
            before=f"language = '{language}'",
        )
        assert f"{outside} {six} °C · 80 %" in card.text(".chip.out")


@pytest.mark.parametrize("name", ["wall", "plan"])
@pytest.mark.parametrize("state", ["unknown", "unavailable", "", "abc", None])
def test_a_value_that_is_none_is_a_dash(browser: Browser, name: str, state: str | None) -> None:
    card = wall(browser) if name == "wall" else plan(browser)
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
@pytest.mark.parametrize("name", ["wall", "plan"])
def test_a_machine_shows_its_state_and_a_tap_only_opens_it(
    browser: Browser, name: str, state: str, attributes: dict[str, int], words: str
) -> None:
    card = wall(browser) if name == "wall" else plan(browser)
    card.js(
        """([s, a]) => { S('sensor.cave_laundry_dryer', s, a.ago ?
          {started: new Date(Date.now() - a.ago * 60000).toISOString()} : {}); push(); }""",
        [state, attributes],
    )
    selector = "[data-more='sensor.cave_laundry_dryer']"
    assert words in card.text(selector)
    card.js("q => sr(q).click()", selector)
    assert card.js("events") == ["sensor.cave_laundry_dryer"]
    assert card.calls() == []


# ----------------------------------------------------------------- expected parcels (WP72)


def _parcel(carrier: str, status: str = "announced", days: int | None = 0, **more: Any) -> Any:
    """One line of sensor.cave_parcels, ``days`` from today."""
    day = None if days is None else (date.today() + timedelta(days=days)).isoformat()
    base = {"carrier": carrier, "status": status, "day": day, "day_latest": None}
    return base | {"from": None, "until": None, "overdue": False} | more


def _show(card: cards.Card, waiting: int, lines: list[Any]) -> None:
    card.js(
        "([n, l]) => { S('sensor.cave_parcels', n, {parcels: l, listed: l.length}); push(); }",
        [str(waiting), lines],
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


def test_the_parcel_chip_in_german_and_it_opens_the_list(browser: Browser) -> None:
    card = wall(browser)
    card.js("language = 'de'")
    _show(card, 2, FIVE[:2])
    assert card.text(".chip.pk") == "2 Pakete · Hermes heute 14:00–16:00"  # noqa: RUF001
    card.js("sr('.chip.pk').click()")
    assert card.js("location.pathname") == "/cave-heating/more"
    assert card.calls() == []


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
    assert card.js("document.documentElement.scrollWidth <= innerWidth")
    quiet(card)


def test_a_parcels_text_with_markup_is_shown_as_text(browser: Browser) -> None:
    card = wall(browser)
    _show(card, 1, [_parcel(MARKUP, days=0, **{"from": MARKUP, "until": MARKUP})])
    assert card.js("all('img, b img, script').length") == 0
    assert card.js("window.pwned === undefined")
    assert MARKUP in card.text(".chip.pk")
    quiet(card)


# ----------------------------------------------------------------- the indoor camera (WP74)


def camera_config(**camera: str) -> dict[str, Any]:
    """The wall's configuration with one made-up camera, as the generator writes it."""
    return cards.wall_config() | {
        "occupied": "binary_sensor.cave_home_occupied",
        "camera_pause": "input_boolean.cave_camera_pause",
        "cameras": [
            {"name": MARKUP, "detection": "switch.hall_detection", "live": "camera.hall"} | camera
        ],
    }


def test_the_camera_is_on_the_wall_while_nobody_is_home_or_it_still_watches(
    browser: Browser,
) -> None:
    card = cards.open_card(browser, "wall", camera_config())
    selector = "[data-more='camera.hall']"
    for occupied, detection, shown in [
        ("on", "off", 0),
        ("unknown", "off", 0),
        ("unavailable", "unavailable", 0),
        ("off", "off", 1),
        ("off", "unavailable", 1),
        ("on", "unavailable", 0),
        ("on", "on", 1),  # it could not be switched off: not hidden
    ]:
        card.js(
            "([o, d]) => { S('binary_sensor.cave_home_occupied', o); "
            "S('switch.hall_detection', d); push(); }",
            [occupied, detection],
        )
        card.wait(100)
        assert card.js("q => all(q).length", selector) == shown, (occupied, detection)
    card.js("S('binary_sensor.cave_home_occupied', 'off'); push();")
    card.wait(100)
    assert "watching" in card.text(selector)
    assert MARKUP in card.text(selector)
    assert card.js("all('img, video, iframe').length") == 0
    card.js("q => sr(q).click()", selector)
    assert card.js("events") == ["camera.hall"]
    assert card.calls() == []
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
        return None if count is None else (date.today() + timedelta(days=count)).isoformat()

    listed = [{"name": name, "date": day(count)} for name, count in bins]
    card.js(
        "([s, b]) => { S('sensor.cave_bins', s, {bins: b}); push(); }",
        [day(days) or "unknown", listed],
    )
    card.wait(100)


TWO = [("Paper", 1), ("Organic", 1), ("Residual waste", 8)]


@pytest.mark.parametrize(
    ("days", "bins", "english", "german"),
    [
        (1, TWO, "Tomorrow: Paper, Organic", "Morgen: Paper, Organic"),
        (0, [("Paper", 0)], "Today: Paper", "Heute: Paper"),
        (None, [("Paper", None)], "No bin dates left", "Keine Abholtermine mehr"),
    ],
)
def test_the_bins_chip(
    browser: Browser,
    days: int | None,
    bins: list[tuple[str, int | None]],
    english: str,
    german: str,
) -> None:
    card = wall(browser)
    _bins(card, days, *bins)
    assert card.text(".chip.bins") == english
    card.js("language = 'de'")
    _bins(card, days, *bins)
    assert card.text(".chip.bins") == german
    card.js("sr('.chip.bins').click()")
    assert card.js("location.pathname") == "/cave-heating/more"
    assert card.calls() == []
    quiet(card)


def test_no_collection_today_or_tomorrow_no_chip(browser: Browser) -> None:
    card = wall(browser)
    assert card.js("all('.chip.bins').length") == 0
    _bins(card, 2, ("Paper", 2))
    assert card.js("all('.chip.bins').length") == 0
    card.js("S('sensor.cave_bins', 'unavailable'); push()")
    assert card.js("all('.chip.bins').length") == 0


@pytest.mark.parametrize("size", SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
def test_the_bins_chip_fits_every_screen_and_shows_markup_as_text(
    browser: Browser, size: tuple[int, int]
) -> None:
    card = wall(browser, size=size, touch=size[0] < 1000)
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
    assert card.js("document.documentElement.scrollWidth <= innerWidth")
    quiet(card)


# ----------------------------------------------------------------- the plan


def test_a_tap_on_a_room_of_the_plan_opens_its_page(browser: Browser) -> None:
    card = plan(browser)
    card.js("sr('button.r[data-go=\"/cave-heating/room-bedroom\"]').click()")
    assert card.js("location.pathname") == "/cave-heating/room-bedroom"
    card.js("sr('button.r[data-more=\"sensor.hall_temperature\"]').click()")
    assert card.js("events") == ["sensor.hall_temperature"]
    assert card.calls() == []


def test_the_guest_switch_and_a_lamp_toggle_only_themselves(browser: Browser) -> None:
    card = plan(browser)
    assert card.text("[data-switch='input_boolean.guest_mode']") == "Guest mode off"
    card.js("sr(\"[data-switch='input_boolean.guest_mode']\").click()")
    card.js("sr(\"[data-switch='switch.lamp_1']\").click()")
    assert card.calls() == [
        ("homeassistant", "toggle", {"entity_id": "input_boolean.guest_mode"}),
        ("homeassistant", "toggle", {"entity_id": "switch.lamp_1"}),
    ]


def test_holding_a_lamp_shows_it_and_does_not_switch_it(browser: Browser) -> None:
    card = plan(browser)
    x, y = card.js("centre(\"[data-switch='switch.lamp_1']\")")[:2]
    card.page.mouse.move(x, y)
    card.page.mouse.down()
    card.wait(650)
    card.page.mouse.up()
    card.wait(150)
    assert card.js("events") == ["switch.lamp_1"]
    assert card.calls() == []


def test_the_plan_draws_what_it_is_given(browser: Browser) -> None:
    card = plan(browser)
    assert card.js("all('.x').length") == 1
    assert card.js("all('path.mk').length") == 1
    assert card.js("all('path.cur').length") == 1
    assert card.texts(".lab") == ["Entrance"]
    assert card.texts(".r.other .n") == ["Neighbour"]
    assert card.js("all('.r.other .v').length") == 0
    assert "20.6" in card.text("button.r[data-go='/cave-heating/room-living_room']")
    quiet(card)


@pytest.mark.parametrize("name", ["wall", "plan"])
@pytest.mark.parametrize("size", SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
def test_nothing_is_cut_off_and_every_target_is_large_enough(
    browser: Browser, name: str, size: tuple[int, int]
) -> None:
    card = (wall if name == "wall" else plan)(browser, size=size, touch=size[0] < 1000)
    assert card.js("document.documentElement.scrollWidth <= innerWidth")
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
    assert card.js("document.documentElement.scrollWidth <= innerWidth")
    assert card.js(
        """all('[data-press], .lines').every(e => { const r = e.getBoundingClientRect();
          return r.width && r.height >= 12 && e.scrollWidth <= e.clientWidth + 1 && r.left >= 0
          && r.right <= innerWidth; })"""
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
    card = by_hand(browser, 12, size=size, touch=True)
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


def _warning(kind: str, level: int, hours: tuple[int, int] = (1, 3), **more: Any) -> Any:
    """One warning of sensor.cave_weather_warnings, in ``hours`` from now."""
    start, end = (datetime.now().astimezone() + timedelta(hours=h) for h in hours)
    base = {"kind": kind, "level": level, "advance": False, "text": ""}
    return base | {"start": start.isoformat(), "end": end.isoformat()} | more


def _warned(
    card: cards.Card, warnings: list[Any], state: str = "3", age: float = 0, rooms: Any = None
) -> None:
    as_of = (datetime.now().astimezone() - timedelta(hours=age)).isoformat()
    card.js(
        "([s, a, r]) => { S('sensor.cave_weather_warnings', s, a);"
        " if (r) S('sensor.cave_open_windows', '1', {rooms: r}); push(); }",
        [state, {"warnings": warnings, "service": "ok", "as_of": as_of}, rooms],
    )
    card.wait(100)


def _clock(warning: Any, key: str) -> str:
    return datetime.fromisoformat(warning[key]).strftime("%H:%M")


def test_one_chip_per_kind_with_the_open_windows(browser: Browser) -> None:
    card = wall(browser)
    rooms = [
        {"id": "a", "name": "Room A", "source": "contact"},
        {"id": "b", "name": MARKUP, "source": "guess"},
    ]
    warnings = [
        _warning("storm", 2),
        _warning("storm", 3, (2, 3)),
        _warning("heat", 1),
        _warning("snow", 1),
        _warning("ice", 2, (-3, -1)),  # ended
    ]
    _warned(card, warnings, rooms=rooms)

    storm, heat = card.texts(".chip.dwd")
    assert storm.startswith("Storm, level 3, ")
    assert _clock(warnings[0], "start") in storm
    assert _clock(warnings[1], "end") in storm
    assert storm.endswith(f" · Open: Room A · Maybe open: {MARKUP}")
    assert heat.startswith("Heat, level 1, ")
    assert "Open" not in heat
    assert card.js("window.pwned") is None
    quiet(card)


def test_windows_that_cannot_be_told_and_none_open(browser: Browser) -> None:
    card = wall(browser)
    _warned(card, [_warning("rain", 2)])
    assert card.texts(".chip.dwd")[0].endswith(" · Check the windows")
    _warned(card, [_warning("rain", 2)], rooms=[])
    assert card.texts(".chip.dwd")[0].endswith(" · No open window known")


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
    _warned(card, [_warning("thunderstorm", 2, advance=True)], rooms=[])
    assert card.text(".chip.dwd").startswith("Gewitter, Vorabinfo, ")
    assert card.js("all('.chip.dwd')[0].dataset.go") == "/cave-heating/more"
