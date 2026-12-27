"""The system's own cards in a headless browser against a stub ``hass`` (work package 70).

The configurations are the generator's, for the invented home below, so that the card and the
generator are tested together. The page is served from nowhere: every request but the page itself
is refused and recorded, so a card that fetches anything fails its test.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml
from playwright.sync_api import Browser, Page

from tools import cameras as camera_file
from tools import lamps as lamp_file
from tools import plan as plan_file
from tools import tv as tv_file
from tools.render_dashboard import (
    NEON,
    Loaded,
    parse_home,
    parse_laundry,
    plan_card,
    speaking,
    wall_card,
    wall_dashboard,
)

REPO = Path(__file__).resolve().parents[2]
WWW = REPO / "homeassistant" / "www"

HEATING = """
presence: [device_tracker.one, device_tracker.two]
outdoor_temperature: sensor.garden_temperature
outdoor_humidity: sensor.garden_humidity
mould: {}
rooms:
  - id: living_room
    name: Living room
    trvs: [{entity: climate.living_radiator}]
    temperature_sensor: sensor.living_temperature
    humidity_sensor: sensor.living_humidity
    windows: [binary_sensor.living_window]
  - id: bedroom
    name: Bedroom
    trvs: [{entity: climate.bedroom_radiator}]
  - id: guest_room
    name: Guest room
    schedule: input_boolean.guest_mode
    trvs: [{entity: climate.guest_radiator}]
watched_rooms:
  - id: hall
    name: Hall
    temperature_sensor: sensor.hall_temperature
    humidity_sensor: sensor.hall_humidity
"""
LAUNDRY = """
machines:
  - {id: washing_machine, name: Washer}
  - {id: dryer, name: Dryer}
"""
PLAN = """
version: 2
floors:
  - id: ground
    name: Ground floor
    view_box: [0, 0, 1000, 800]
    rooms:
      - id: living_room
        shape: {rect: [20, 20, 500, 420]}
        label_box: [20, 20, 500, 260]
      - id: bedroom
        shape: {rect: [520, 20, 460, 420]}
      - id: hall
        shape: {polygon: [[20, 440], [700, 440], [700, 780], [240, 780], [240, 620], [20, 620]]}
        label_box: [240, 460, 440, 300]
    outside:
      - {shape: {rect: [700, 440, 280, 340]}, label: Neighbour}
    lamps:
      - {id: lamp_1, at: [120, 370]}
    machines:
      - {id: dryer, at: [820, 370]}
    labels: [{at: [30, 700], text: Entrance}]
    arrows: [{points: [[60, 760], [200, 760]]}]
    walls_open: [[[520, 300], [520, 420]]]
    curtains: [[[60, 440], [200, 440]]]
  - id: cellar
    name: Cellar
    view_box: [0, 0, 600, 400]
    rooms:
      - id: guest_room
        shape: {rect: [20, 20, 560, 360]}
        label_box: [20, 20, 300, 360]
        guest_switch_at: [450, 200]
"""


def home() -> Any:
    return parse_home(yaml.safe_load(HEATING))


def lamps(count: int = 3, good_night: bool = False) -> lamp_file.Lamps:
    entries = [
        {"id": f"lamp_{n}", "name": f"Lamp {n}", "entity": f"switch.lamp_{n}"}
        for n in range(1, count + 1)
    ]
    heating = lamp_file.heating_of(yaml.safe_load(HEATING))
    data: dict[str, Any] = {"version": 1, "lamps": entries}
    if good_night:  # the last lamp stays on
        data["good_night"] = {"stays_on": [f"lamp_{count}"]}
    return lamp_file.parse(data, heating)


def wall_config(count: int = 3, good_night: bool = False) -> dict[str, Any]:
    machines = parse_laundry(yaml.safe_load(LAUNDRY))
    files = Loaded(
        lamps=lamps(count, good_night), laundry=machines, parcels=True, bins=True, warnings=True
    )
    card = wall_card(home(), files)
    with speaking("de"):
        german = wall_card(home(), Loaded(parcels=True, bins=True, warnings=True))["words"]
    return without_language(card | {"words": card["words"] + german})


def without_language(card: dict[str, Any]) -> dict[str, Any]:
    """The configuration without its ``language``, as written by hand or by the release before:
    the card then follows the profile, which the tests set (``window.language``). The key itself
    has tests of its own."""
    assert card.pop("language") == "en", "the generator always writes it"
    return card


def floor_plan(floors: int = 2) -> plan_file.Plan:
    """The invented plan, with the first floor alone, both, or more copies of the second."""
    data = yaml.safe_load(PLAN)
    first, second = data["floors"]
    names = ["Cellar", "Upper floor", "Attic", "Loft", "Garden house"]
    data["floors"] = [first]
    for number in range(floors - 1):  # a room is on one floor only: the copies name theirs
        rooms = second["rooms"]
        if number:
            rooms = [{"name": f"Store room {number}", "shape": r["shape"]} for r in rooms]
        data["floors"].append(
            {**second, "id": f"floor_{number}", "name": names[number], "rooms": rooms}
        )
    heating = lamp_file.heating_of(yaml.safe_load(HEATING))
    return plan_file.parse(data, heating, ["lamp_1"], ["dryer"])


def plan_config(floors: int = 2) -> dict[str, Any]:
    files = Loaded(lamps=lamps(1), laundry=parse_laundry(yaml.safe_load(LAUNDRY)))
    card = plan_card(floor_plan(floors), home(), files)
    return without_language(card)


TV = tv_file.Tv(name="Living room TV", tv="media_player.living_room_tv", placed=True)
TV_AT = [430, 370]


def tv_plan_config(floors: int = 2, at: list[int] | None = None) -> dict[str, Any]:
    """The plan card with the TV in the living room (concept section 23, F16)."""
    plan = floor_plan(floors)
    ground = replace(plan.floors[0], tv=tuple(at or TV_AT))
    plan = replace(plan, floors=(ground, *plan.floors[1:]))
    machines = parse_laundry(yaml.safe_load(LAUNDRY))
    files = Loaded(lamps=lamps(1), laundry=machines, tv=TV)
    return without_language(plan_card(plan, home(), files))


CAMERAS = camera_file.Cameras(
    (
        camera_file.Camera(
            id="hall",
            name="Hall camera",
            motion="event.hall_motion",
            detection="switch.hall_detection",
            live="camera.hall_live_view",
            network="device_tracker.hall_camera",
        ),
        camera_file.Camera(  # without a live picture and without the router's tracker
            id="cellar", name="Cellar camera", motion="event.cellar", detection="switch.cellar"
        ),
    )
)
CAMERA_PLACES = {0: plan_file.Placed("hall", (640, 640)), 1: plan_file.Placed("cellar", (450, 90))}


def with_cameras(floors: int = 2) -> plan_file.Plan:
    """The invented plan with a camera on each of its first two floors."""
    plan = floor_plan(floors)
    placed = (
        replace(floor, cameras=(CAMERA_PLACES[n],) if n in CAMERA_PLACES else ())
        for n, floor in enumerate(plan.floors)
    )
    return replace(plan, floors=tuple(placed))


def camera_plan_config(name: str = "plan", language: str = "en") -> dict[str, Any]:
    """The plan card with two cameras (concept section 20.4), on the Plan tab or, for
    ``neon-plan``, on the neon look; the words are the generator's, in ``language``."""
    machines = parse_laundry(yaml.safe_load(LAUNDRY))
    with speaking(language):
        if name == "neon-plan":
            return neon_dashboard(with_cameras(), CAMERAS)["views"][1]["cards"][0]
        return plan_card(
            with_cameras(), home(), Loaded(lamps=lamps(1), laundry=machines, cameras=CAMERAS)
        )


def camera_wall_config() -> dict[str, Any]:
    """The wall card of the same home."""
    return wall_card(home(), Loaded(lamps=lamps(1), cameras=CAMERAS))


def full_config(name: str, language: str = "en") -> dict[str, Any]:
    """The card ``name`` of a home with everything a floor plan can show: cameras, a lamp, the
    machines, the TV and the guest mode's switch; its words are the generator's, in
    ``language``."""
    plan = with_cameras()
    ground = replace(plan.floors[0], tv=tuple(TV_AT))
    plan = replace(plan, floors=(ground, *plan.floors[1:]))
    machines = parse_laundry(yaml.safe_load(LAUNDRY))
    files = Loaded(lamps=lamps(1), laundry=machines, cameras=CAMERAS, tv=TV)
    with speaking(language):
        if name == "plan":
            return plan_card(plan, home(), files)
        if name == "wall":
            return wall_card(home(), files)
        views = neon_dashboard(plan, CAMERAS, tv=TV)["views"]
        return views[1 if name == "neon-plan" else 0]["cards"][0]


def neon_dashboard(
    plan: plan_file.Plan,
    cameras: camera_file.Cameras | None = None,
    tv: tv_file.Tv | None = None,
) -> dict[str, Any]:
    machines = parse_laundry(yaml.safe_load(LAUNDRY))
    files = Loaded(lamps=lamps(1), laundry=machines, cameras=cameras, plan=plan, tv=tv)
    return wall_dashboard(home(), files, NEON)


def neon_views(floors: int = 2) -> dict[str, dict[str, Any]]:
    """The cards of the neon dashboard of a home with a plan, by their views' addresses, as the
    generator writes them."""
    dashboard = neon_dashboard(floor_plan(floors))
    return {
        f"/cave-neon/{view['path']}": without_language(view["cards"][0])
        for view in dashboard["views"]
    }


# A stub of what a card uses of Home Assistant: states, callService, callWS, the locale.
STUB = """
customElements.define("ha-icon", class extends HTMLElement {
  connectedCallback() { this.style.cssText = "display:inline-block;width:var(--mdc-icon-size,24px);"
    + "height:var(--mdc-icon-size,24px);background:currentColor;border-radius:30%"; } });
window.calls = []; window.wsCalls = []; window.events = []; window.locations = [];
window.language = "en"; window.delay = 10; window.refuse = false; window.states = {};
window.addEventListener("hass-more-info", e => events.push(e.detail.entityId));
window.addEventListener("location-changed", () => locations.push(location.pathname));
window.S = (e, s, a = {}) => { states = {...states, [e]: {entity_id: e, state: s, attributes: a}}; };
window.hass = () => ({states, locale: {language},
  callService: (d, s, x) => { calls.push([d, s, x]); return new Promise((r, no) => setTimeout(refuse ? no : r, delay, refuse ? new Error("refused") : undefined)); },
  callWS: async m => { wsCalls.push(m.type); const o = {}, now = Date.now() / 1000;
    for (const i of m.entity_ids) o[i] = [...Array(40)].map((_, k) => ({s: String(20 + Math.sin(k / 5)), lu: now - 86400 + k * 2160}));
    return o; }});
window.push = () => { card.hass = hass(); };
window.mount = (tag, config) => { window.card = document.createElement(tag); card.setConfig(config);
  push(); document.getElementById("host").append(card); };
window.sr = q => card.shadowRoot.querySelector(q);
window.all = q => [...card.shadowRoot.querySelectorAll(q)];
window.centre = q => { const b = sr(q).getBoundingClientRect(); return [b.x + b.width / 2, b.y + b.height / 2, b.width, b.height]; };
window.live = {timers: new Set(), listeners: 0};
(() => { const si = window.setInterval, ci = window.clearInterval, add = window.addEventListener, del = window.removeEventListener;
  const seen = new Map();
  window.setInterval = (f, t) => { const id = si(f, t); live.timers.add(id); return id; };
  window.clearInterval = id => { live.timers.delete(id); ci(id); };
  window.addEventListener = function (n, f, o) { if (!seen.has(n)) seen.set(n, new Set()); if (f && !seen.get(n).has(f)) { seen.get(n).add(f); live.listeners++; } return add.call(window, n, f, o); };
  window.removeEventListener = function (n, f, o) { if (seen.get(n)?.delete(f)) live.listeners--; return del.call(window, n, f, o); };
})();
"""  # noqa: E501

STATES = """([config, extra]) => {
  const rooms = config.rooms || config.floors.flatMap(f => f.rooms);
  for (const r of rooms) {
    if (r.temperature) S(r.temperature, "20.6");
    if (r.humidity) S(r.humidity, "54");
    if (r.climate) S(r.climate, "heat", {temperature: 18, current_temperature: 21, min_temp: 8, max_temp: 28, reason: "eco"});
    if (r.switch) S(r.switch.entity, "off");
  }
  for (const p of config.people) S(p.entity, "home", {friendly_name: p.entity.endsWith("one") ? "Alex" : "Robin"});
  for (const l of config.lamps || (config.floors || []).flatMap(f => f.lamps || [])) S(l.entity, "off");
  S("sensor.cave_outdoor_temperature", "6.4"); S("sensor.garden_humidity", "80");
  S("weather.cave_outdoor", "cloudy", {temperature: 3.5}); S("select.cave_home_mode", "auto");
  for (const m of config.machines || config.floors.flatMap(f => f.machines || [])) S(m.entity, "idle");
  for (const f of config.floors || []) if (f.tv) S(f.tv.entity, "off");
}"""  # noqa: E501


class Card:
    """One card mounted in a page of its own."""

    def __init__(
        self, page: Page, requests: list[str], errors: list[str], fonts: list[str]
    ) -> None:
        self.page = page
        self.requests = requests
        self.errors = errors
        self.fonts = fonts  # the font files that were asked for

    def js(self, expression: str, arg: Any = None) -> Any:
        return self.page.evaluate(expression, arg)

    def calls(self) -> list[tuple[str, str, dict[str, Any]]]:
        """The service calls since the last look."""
        return [tuple(call) for call in self.js("calls.splice(0)")]

    def text(self, selector: str) -> str:
        return " ".join(str(self.js("q => sr(q).textContent", selector)).split())

    def texts(self, selector: str) -> list[str]:
        found = self.js("q => all(q).map(e => e.textContent)", selector)
        return [" ".join(text.split()) for text in found]

    def wait(self, milliseconds: int) -> None:
        self.page.wait_for_timeout(milliseconds)

    def settled(self) -> None:
        """Until no animation of the card runs. An animation goes on only with the frames a page
        draws, and a loaded machine draws them late: no fixed wait proves that one is over. It
        times out on a card whose animation never ends."""
        self.page.wait_for_function("!card.shadowRoot.getAnimations().length")


#: The neon cards' base cards.
BASES = {"neon": "wall", "neon-plan": "plan"}
CARD_FILES = ("wall", "plan", "neon", "neon-plan")
#: A dashboard as Home Assistant runs it, in the small: a change of the address shows the view.
VIEWS = """([views, start]) => {
  window.show = () => { const config = views[location.pathname]; if (!config) return;
    window.card?.remove(); mount(config.type.slice(7), config); };
  window.addEventListener("location-changed", () => show());
  history.pushState(null, "", start); show(); }"""


def open_card(
    browser: Browser,
    name: str,
    config: dict[str, Any] | None,
    *,
    size: tuple[int, int] = (1280, 800),
    touch: bool = False,
    before: str = "",
    fonts: bool = True,
    base_first: bool = True,
    tv_script: str | None = None,
    now: datetime | None = None,
) -> Card:
    """The card ``name`` (``wall``, ``plan``, ``neon`` or ``neon-plan``) with ``config``; ``None``
    loads the file only. A neon card stands on its base card (the wall's or the plan's), which is
    loaded before it unless ``base_first`` is off. Its font is served from the release's files,
    or with ``fonts`` off is not there. The wall card's screens get the TV card's file too, or
    ``tv_script`` in its place; ``""`` stands for a file that did not arrive.
    ``now`` stops the page's date and time there, its timers run on."""
    context = browser.new_context(
        viewport={"width": size[0], "height": size[1]}, has_touch=touch, is_mobile=touch
    )
    page = context.new_page()
    if now is not None:
        page.clock.set_fixed_time(now)
    errors: list[str] = []
    requests: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    served: list[str] = []
    # A font that is not there is the browser's own line in the console, not an error of the card.
    page.on(
        "console",
        lambda m: (
            errors.append(m.text)
            if m.type == "error" and (fonts or "Failed to load resource" not in m.text)
            else None
        ),
    )
    body = (
        '<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width">'
        '<link rel=icon href="data:,">'
        '<body style="margin:0;background:#111;font-family:Arial">'
        '<div style="height:56px"></div><div id=host></div>'
    )

    def serve(route: Any) -> None:
        url = route.request.url
        font = url.removeprefix("http://cards.invalid/local/cave/fonts/")
        if url == "http://cards.invalid/":
            route.fulfill(body=body, content_type="text/html")
        elif font != url:
            served.append(font)
            if fonts and (WWW / "fonts" / font).is_file():
                route.fulfill(path=WWW / "fonts" / font, content_type="font/woff2")
            else:
                route.fulfill(status=404)
        else:
            requests.append(url)
            route.abort()

    context.route("**/*", serve)
    page.goto("http://cards.invalid/")
    page.add_script_tag(content=STUB)
    # As a classic script, so that the tests can read the card's tables.
    base = BASES.get(name)
    if base and base_first:
        page.add_script_tag(content=(WWW / f"cave-{base}-card.js").read_text(encoding="utf-8"))
    page.add_script_tag(content=(WWW / f"cave-{name}-card.js").read_text(encoding="utf-8"))
    if not base or base_first:
        page.wait_for_function(f"!!customElements.get('cave-{name}-card')")
    if name in ("wall", "neon"):
        if tv_script is None:
            tv_script = (WWW / "cave-tv-card.js").read_text(encoding="utf-8")
        if tv_script:
            page.add_script_tag(content=tv_script)
    card = Card(page, requests, errors, served)
    if config is not None:
        card.js(STATES, [config, None])
        if before:
            card.js(before)
        card.js("window.before = live.listeners")
        card.js(f"c => mount('cave-{name}-card', c)", config)
        card.wait(150)
    return card


def open_views(
    browser: Browser,
    views: dict[str, dict[str, Any]],
    *,
    size: tuple[int, int] = (1280, 800),
    touch: bool = False,
    start: str = "/cave-neon/neon",
    before: str = "",
) -> Card:
    """The views of a dashboard, with every card of the system loaded as Home Assistant loads its
    resources: as modules, all of them on one page."""
    card = open_card(browser, "wall", None, size=size, touch=touch)
    for name in CARD_FILES[1:]:
        source = (WWW / f"cave-{name}-card.js").read_text(encoding="utf-8")
        card.page.add_script_tag(content=source, type="module")
    for name in CARD_FILES:
        card.page.wait_for_function(f"!!customElements.get('cave-{name}-card')")
    card.js(STATES, [{**views[start], "rooms": views["/cave-neon/neon"]["rooms"]}, None])
    if "/cave-neon/plan" in views:
        card.js(STATES, [views["/cave-neon/plan"], None])
    if before:
        card.js(before)
    card.js(VIEWS, [views, start])
    card.wait(250)
    return card
