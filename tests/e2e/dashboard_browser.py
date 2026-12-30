"""The heating dashboard in a real browser (concept section 8, level "Browser").

Opens Home Assistant in headless Chromium, logs in through the login form, opens the heating
dashboard at ``/cave-heating`` (the start view, the costs view of the demo's cost configuration,
concept section 15.8, the plan view and "More" of work package 68, then the subviews: maintenance,
the insights view of section 5.8, the shopping list and the appointments of section 24 and each
room's page), waits until it has rendered and fails if
any card shows an error or a configuration problem. Each view is checked at a desktop width
(1280) and at a phone width (390 x 844), and each is photographed; the start view's pictures are
named ``start`` (``phone-start.png``), the others by their path. The start view's banner is
checked to be absent, or, with ``banner=True`` while something needs attention, to be shown.
Cards with a ``visibility`` are not waited for: they are on the page only in some states.

At the phone width the start view is also measured, before the window is made as tall as the
dashboard for its picture (``phone_layout``): nothing is wider than the window, the banner (while
shown) and the first room's line begin inside the first 844 pixels, no card shows a cost, the view
is no higher than three screens, and every card shown is at least 44 pixels high, so that each tap
target is; the home mode has a tile of its own, as a heading's badge is lower than that.
``window_mark`` finds a room's line in the form its window contacts call for.

What counts as a failed card was read from the frontend this project pins
(``home-assistant-frontend`` 20261028.8, the one Home Assistant 2026.11.3 required, and
again 20261125.7, the one Home Assistant 2026.12.4 requires, which has the same elements):

* ``hui-error-card``: a card whose type is unknown, whose configuration is rejected (``setConfig``
  threw) or that could not be created. It shows "Configuration error" or the reason.
* ``hui-warning``: a card or row that names an entity Home Assistant does not have ("Entity not
  available"), which is how the tile, entities and thermostat cards report a missing entity.
* ``hui-warning-element``: the same for a picture-elements element.
* ``hui-error-badge``, ``hui-error-heading-badge``, ``hui-error-section``: the same for a badge,
  a badge of a heading card and a whole section.
* ``ha-alert`` of the type ``error``, which the markdown card shows when its template fails, and
  of the type ``warning`` inside a markdown card, which it shows for a template that only warns
  (``hui-markdown-card`` renders ``<ha-alert .alertType=${level || "error"}>``).

The elements live in shadow roots, so they are found by walking the shadow DOM. Searching the page
for the word "error" would find nothing (the texts are translated, and the page is mostly shadow
DOM) and would pass on a page that has not finished loading. So the check waits first, for what
only a rendered dashboard has: every card the dashboard configuration lists, and in each room
the thermostat card showing the live state of its room thermostat. Only then does it look for
errors, and again before it takes the screenshot.

Run by hand against a running demo (``CAVE_E2E_DEMO_DATA`` as in docs/demo.md)::

    uv run python tests/e2e/dashboard_browser.py --url http://127.0.0.1:8123 \\
        --user owner --password "$CAVE_HA_OWNER_PASSWORD" --out screenshots
"""

from __future__ import annotations

import argparse
import re
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from playwright.sync_api import Browser, BrowserContext, Page, sync_playwright
from playwright.sync_api import Error as PlaywrightError

DASHBOARD = "cave-heating"
#: The tabs of the demo's dashboard, then its subviews but the rooms' pages. Each room's page, a
#: subview after them, is found in the dashboard's configuration and checked as well.
TABS = ("rooms", "costs", "plan", "more")
VIEWS = (*TABS, "maintenance", "insights", "shopping", "appointments")
#: The start view keeps the rooms view's path; its pictures are named after what it is.
SHOT_NAMES = {"rooms": "start"}
#: The phone's screen, and how many of them the start view may take on the demo.
SCREEN_HEIGHT = 844
SCREENS = 3
#: The least height of a tap target, as the frontend renders it.
TAP_HEIGHT = 44
#: The home mode's selector: on the start view a tile (a heading's badge is lower than
#: TAP_HEIGHT), the only way there to set auto, away or off.
HOME_MODE = "select.cave_home_mode"
#: The icon of a room's line while one of its windows is open (tools/render_dashboard.py).
WINDOW_OPEN_ICON = "mdi:window-open-variant"

#: The two widths: a desktop window and a phone. The heights are only the first guess: the
#: window is made as tall as the dashboard before the screenshot, so that every room is on it.
VIEWPORTS: dict[str, dict[str, Any]] = {
    "desktop": {"viewport": {"width": 1280, "height": 900}},
    "phone": {"viewport": {"width": 390, "height": 844}, "is_mobile": True, "has_touch": True},
}

#: Elements the frontend uses to say that something on the dashboard failed (module docstring).
ERROR_TAGS = (
    "hui-error-card",
    "hui-warning",
    "hui-warning-element",
    "hui-error-badge",
    "hui-error-heading-badge",
    "hui-error-section",
)

#: The element that renders a card of a type: `hui-<type>-card`, and the heading card, whose
#: element is `hui-heading-card`. A type that has no entry here is not counted.
CARD_ELEMENTS = {
    "thermostat": "hui-thermostat-card",
    "tile": "hui-tile-card",
    "entities": "hui-entities-card",
    "history-graph": "hui-history-graph-card",
    "markdown": "hui-markdown-card",
    "heading": "hui-heading-card",
    "statistics-graph": "hui-statistics-graph-card",
    "statistic": "hui-statistic-card",
    "custom:cave-plan-card": "cave-plan-card",
    "map": "hui-map-card",
    "todo-list": "hui-todo-list-card",
    "calendar": "hui-calendar-card",
}

#: How long to wait for the page to render. The demo is idle when this runs, so a dashboard
#: that takes longer than this is a problem, not a slow runner.
RENDER_TIMEOUT = 60.0
#: How long to wait for the sensors on the dashboard to have a value.
SENSOR_TIMEOUT = 120.0
#: How long a card with its first values may take until every text expected of it is there.
TEXTS_TIMEOUT = 20.0
#: How long the screenshots may be, in bytes, for the copy printed into the job log.
LOG_COPY_LIMIT = 100_000

# Deep search of the shadow DOM, from `root` (a document or a shadow root).
JS_DEEP = """
const deep = (root, visit) => {
  for (const el of root.querySelectorAll('*')) {
    visit(el);
    if (el.shadowRoot) deep(el.shadowRoot, visit);
  }
};
"""

JS_ERRORS = (
    "(tags) => {"
    + JS_DEEP
    + """
  const found = [];
  const text = (el) => {
    const parts = [];
    deep(el.shadowRoot || el, (n) => {
      if (n.shadowRoot === null && n.children.length === 0 && n.textContent) {
        parts.push(n.textContent.trim());
      }
    });
    return (parts.join(' ') || el.textContent || '').replace(/\\s+/g, ' ').trim().slice(0, 200);
  };
  const alertType = (el) => el.alertType || el.getAttribute('alert-type');
  const root = document.querySelector('home-assistant');
  if (!root) return found;
  const visit = (el) => {
    const tag = el.localName;
    if (tags.includes(tag)) {
      found.push({tag, text: text(el), config: JSON.stringify(el._config || null).slice(0, 300)});
    } else if (tag === 'ha-alert' && alertType(el) === 'error') {
      found.push({tag: 'ha-alert (error)', text: el.textContent.trim().slice(0, 200), config: ''});
    } else if (tag === 'hui-markdown-card' && el.shadowRoot) {
      // A template that only warns shows a yellow alert, whose level is `warning`.
      for (const alert of el.shadowRoot.querySelectorAll('ha-alert')) {
        if (alertType(alert) === 'warning') {
          found.push({
            tag: 'ha-alert (warning) in a markdown card',
            text: alert.textContent.trim().slice(0, 200),
            config: '',
          });
        }
      }
    }
  };
  if (root.shadowRoot) deep(root.shadowRoot, visit);
  return found;
}"""
)

# The cards on the page: for each, its element name, its configuration and its state.
JS_CARDS = (
    "(tags) => {"
    + JS_DEEP
    + """
  const out = [];
  const root = document.querySelector('home-assistant');
  if (!root || !root.shadowRoot) return out;
  deep(root.shadowRoot, (el) => {
    if (!tags.includes(el.localName)) return;
    const config = el._config || {};
    const state = config.entity && el.hass ? el.hass.states[config.entity] : null;
    const rect = el.getBoundingClientRect();
    out.push({
      tag: el.localName,
      entity: config.entity || null,
      state: state ? state.state : null,
      current: state && state.attributes ? state.attributes.current_temperature : null,
      text: (function () {
        const parts = [];
        deep(el.shadowRoot || el, (n) => {
          if (n.children.length === 0 && n.shadowRoot === null && n.textContent) {
            parts.push(n.textContent.trim());
          }
        });
        return parts.join(' ').replace(/\\s+/g, ' ').trim();
      })(),
      visible: rect.width > 0 && rect.height > 0,
      icon: config.icon || null,
      top: rect.top,
      right: rect.right,
      height: rect.height,
    });
  });
  return out;
}"""
)

# Whether the rooms view's banner is on the page: a markdown card with the warning box, shown.
JS_BANNER = (
    "() => {"
    + JS_DEEP
    + """
  let shown = false;
  const root = document.querySelector('home-assistant');
  if (!root || !root.shadowRoot) return false;
  deep(root.shadowRoot, (el) => {
    if (el.localName !== 'hui-markdown-card') return;
    const config = el._config || {};
    if (!(config.content || '').includes('ha-alert')) return;
    const rect = el.getBoundingClientRect();
    const text = (el.shadowRoot ? el.shadowRoot.textContent : '') || '';
    let inner = '';
    deep(el.shadowRoot || el, (n) => {
      if (n.children.length === 0 && n.shadowRoot === null && n.textContent) {
        inner += ' ' + n.textContent;
      }
    });
    if (rect.width > 0 && rect.height > 0 && (text + inner).includes('maintenance view')) {
      shown = true;
    }
  });
  return shown;
}"""
)

JS_DASHBOARD_CONFIG = """async (path) => {
  const hass = document.querySelector('home-assistant').hass;
  return await hass.callWS({type: 'lovelace/config', url_path: path});
}"""

JS_STATES = """(entities) => {
  const states = document.querySelector('home-assistant').hass.states;
  return Object.fromEntries(entities.map((e) => [e, states[e] ? states[e].state : null]));
}"""

# The tallest scrolling area of the dashboard: what the window must hold to show every card.
JS_CONTENT_HEIGHT = (
    "() => {"
    + JS_DEEP
    + """
  let tallest = 0;
  const root = document.querySelector('home-assistant');
  if (!root || !root.shadowRoot) return 0;
  deep(root.shadowRoot, (el) => {
    if (el.scrollHeight > el.clientHeight + 4 && el.clientHeight > 100) {
      tallest = Math.max(tallest, el.scrollHeight + el.getBoundingClientRect().top);
    }
  });
  return Math.ceil(tallest);
}"""
)


# The home mode's selector: any text inside a select-options feature that is wider than its box
# is cut off (the "Off (summer)" label was, as a button, at phone width).
JS_CUT_LABELS = (
    "() => {"
    + JS_DEEP
    + """
  const cut = [];
  const root = document.querySelector('home-assistant');
  if (!root || !root.shadowRoot) return cut;
  deep(root.shadowRoot, (el) => {
    if (el.localName !== 'hui-select-options-card-feature') return;
    deep(el.shadowRoot || el, (n) => {
      if (n.nodeType !== 1 || !n.textContent || !n.textContent.trim()) return;
      const style = getComputedStyle(n);
      if (n.clientWidth > 0 && n.scrollWidth > n.clientWidth + 1 && style.overflowX !== 'visible'
          && style.visibility !== 'hidden' && Number(style.opacity) > 0
          && !n.classList.contains('visually-hidden')) {
        cut.push(`${n.localName}.${n.className} '${n.textContent.trim().slice(0, 40)}' `
          + `${n.scrollWidth}>${n.clientWidth}`);
      }
    });
  });
  return cut;
}"""
)


# How wide the page is, against the window: wider means a horizontal scroll.
JS_WIDTHS = """() => ({
  window: window.innerWidth,
  page: Math.max(
    document.documentElement.scrollWidth, document.body ? document.body.scrollWidth : 0),
})"""


class DashboardProblem(AssertionError):
    """The dashboard did not render, or shows an error."""


@dataclass
class Report:
    """What the check found, per view and width; ``problems`` is empty when everything passed."""

    problems: list[str] = field(default_factory=list)
    screenshots: list[Path] = field(default_factory=list)
    log_copies: list[Path] = field(default_factory=list)

    def add(self, where: str, message: str) -> None:
        self.problems.append(f"{where}: {message}")


def _wait(condition: Callable[[], Any], what: str, timeout: float = RENDER_TIMEOUT) -> Any:
    """Poll ``condition`` until it returns something truthy; raise naming ``what`` otherwise."""
    deadline = time.monotonic() + timeout
    last: object = None
    while True:
        try:
            result = condition()
            if result:
                return result
            last = result
        except PlaywrightError as error:  # a page that is navigating: try again
            last = error
        if time.monotonic() >= deadline:
            raise DashboardProblem(
                f"gave up after {timeout:.0f} s waiting for {what} (last: {last!r})"
            )
        time.sleep(0.4)


def login(browser: Browser, base_url: str, user: str, password: str) -> dict[str, Any]:
    """Log in through Home Assistant's login form; return the browser's storage for reuse.

    Home Assistant keeps its tokens in the browser's local storage, so another window with this
    storage is logged in as well. The form is used once, here.
    """
    context = browser.new_context(viewport={"width": 1280, "height": 800})
    page = context.new_page()
    try:
        page.goto(f"{base_url}/{DASHBOARD}/rooms", wait_until="domcontentloaded")
        # A visitor without tokens is sent to /auth/authorize; its form is in shadow DOM.
        username = page.locator("input[name=username]")
        username.wait_for(state="visible", timeout=RENDER_TIMEOUT * 1000)
        username.fill(user)
        page.locator("input[name=password]").fill(password)
        page.get_by_role("button", name=re.compile("^(log in|anmelden)$", re.I)).click()
        # Logged in: the dashboard's own page, with Home Assistant's connection up.
        page.wait_for_function(
            "() => { const h = document.querySelector('home-assistant');"
            " return !!(h && h.hass && h.hass.connected && h.hass.states"
            " && Object.keys(h.hass.states).length > 0); }",
            timeout=RENDER_TIMEOUT * 1000,
        )
        return context.storage_state()  # type: ignore[return-value]
    finally:
        context.close()


def dashboard_cards(config: dict[str, Any], view_path: str) -> list[dict[str, Any]]:
    """Every card of a view in the dashboard configuration, sections and nested stacks included."""
    cards: list[dict[str, Any]] = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if node.get("type") in CARD_ELEMENTS:
                cards.append(node)
            for key in ("cards", "sections"):
                for child in node.get(key) or []:
                    walk(child)
        elif isinstance(node, list):
            for child in node:
                walk(child)

    for view in config.get("views", []):
        if view.get("path") == view_path:
            walk(view)
    return cards


def _expected_counts(cards: list[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for card in cards:
        element = CARD_ELEMENTS[card["type"]]
        counts[element] = counts.get(element, 0) + 1
    return counts


def _sensor_entities(cards: list[dict[str, Any]]) -> list[str]:
    """The sensors and contacts that the history graphs and entities cards of a view show."""
    found: list[str] = []
    for card in cards:
        if card["type"] not in ("history-graph", "entities"):
            continue
        for item in card.get("entities") or []:
            entity = item.get("entity") if isinstance(item, dict) else item
            if (
                isinstance(entity, str)
                and entity.startswith(("sensor.", "binary_sensor."))
                and entity not in found
            ):
                found.append(entity)
    return found


def _rendered(page: Page) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = page.evaluate(JS_CARDS, list(CARD_ELEMENTS.values()))
    return result


def always_shown(cards: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The cards that are on the page whatever the states: not those with a ``visibility`` (the
    banner, Leaving now and Back home), nor a markdown card hidden while its text is empty."""
    return [
        card
        for card in cards
        if "visibility" not in card and card.get("show_empty", True) is not False
    ]


def wait_until_rendered(page: Page, cards: list[dict[str, Any]], view: str) -> None:
    """Wait for every card of the view, and for the room thermostats to show live values."""
    cards = always_shown(cards)
    expected = _expected_counts(cards)
    thermostats = [card["entity"] for card in cards if card["type"] == "thermostat"]
    markdown = [card for card in cards if card["type"] == "markdown"]

    def all_cards_present() -> bool:
        shown: dict[str, int] = {}
        for card in _rendered(page):
            if card["visible"]:
                shown[card["tag"]] = shown.get(card["tag"], 0) + 1
        return all(shown.get(tag, 0) >= count for tag, count in expected.items())

    _wait(all_cards_present, f"all {sum(expected.values())} cards of the {view} view {expected}")

    if thermostats:

        def thermostats_live() -> bool:
            rendered = {
                c["entity"]: c for c in _rendered(page) if c["tag"] == "hui-thermostat-card"
            }
            for entity in thermostats:
                card = rendered.get(entity)
                if card is None or card["state"] in (None, "unavailable", "unknown"):
                    return False
                if not isinstance(card["current"], int | float):
                    return False
                # The card shows it: a temperature with its unit, not a placeholder.
                if not re.search(r"\d\s*°", card["text"]):
                    return False
            return True

        _wait(thermostats_live, f"the thermostat cards of {thermostats} to show live values")

    readings = _sensor_entities(cards)
    if readings:

        def sensors_have_values() -> bool:
            states: dict[str, Any] = page.evaluate(JS_STATES, readings)
            return all(
                states.get(entity) not in (None, "unknown", "unavailable") for entity in readings
            )

        # The room sensors of the demo report a little after the stack is up; the screenshot
        # should show what they say, not "Unknown".
        _wait(sensors_have_values, f"{readings} to have a value", timeout=SENSOR_TIMEOUT)

    if markdown:

        def markdown_rendered() -> bool:
            texts = [
                c["text"]
                for c in _rendered(page)
                if c["tag"] == "hui-markdown-card" and c["visible"]
            ]
            return len(texts) >= len(markdown) and all(len(text) > 3 for text in texts)

        _wait(markdown_rendered, "the markdown cards to show their templates' results")


def phone_layout(page: Page, cards: list[dict[str, Any]], *, banner: bool) -> list[str]:
    """What is wrong with the start view at the phone width, measured at the top of the page in
    a window of 390 x 844 (the module docstring); nothing when all is well."""
    problems: list[str] = []
    widths = page.evaluate(JS_WIDTHS)
    # The window as the phone has it: a mobile browser zooms out to fit what is wider, and then
    # reports the wider width as its own.
    widths["window"] = page.viewport_size["width"] if page.viewport_size else widths["window"]
    shown = [card for card in _rendered(page) if card["visible"]]
    wide = [card for card in shown if card["right"] > widths["window"] + 1]
    if widths["page"] > widths["window"] + 1 or wide:
        problems.append(
            f"it scrolls sideways: the page is {widths['page']} px wide in a window of "
            f"{widths['window']} px; too wide: {[card['tag'] for card in wide]}"
        )
    rooms = [card["entity"] for card in cards if str(card.get("entity", "")).startswith("climate.")]
    first = next((c for c in shown if rooms and c["entity"] == rooms[0]), None)
    if first is None or first["top"] >= SCREEN_HEIGHT:
        problems.append(f"the first room's line does not begin on the first screen: {first}")
    if banner:
        alert = [c for c in shown if c["tag"] == "hui-markdown-card" and "maintenance" in c["text"]]
        if not alert or alert[0]["top"] >= SCREEN_HEIGHT:
            problems.append("the banner does not begin on the first screen")
    costly = [c for c in shown if "statistic" in c["tag"] or "cave_costs" in str(c["entity"])]
    if costly:
        problems.append(f"the start view shows costs: {costly}")
    height = page.evaluate(JS_CONTENT_HEIGHT)
    if height > SCREENS * SCREEN_HEIGHT:
        problems.append(f"it is {height} px high, more than {SCREENS} screens of {SCREEN_HEIGHT}")
    if not any(c["tag"] == "hui-tile-card" and c["entity"] == HOME_MODE for c in shown):
        problems.append(f"the home mode has no tile of {TAP_HEIGHT} px or more: {HOME_MODE}")
    low = [
        f"{c['tag']} {c['entity'] or c['text'][:30]!r} {c['height']:.0f} px"
        for c in shown
        if c["tag"] in ("hui-tile-card", "hui-markdown-card") and c["height"] < TAP_HEIGHT
    ]
    if low:
        problems.append(f"a tap target is lower than {TAP_HEIGHT} px: {low}")
    return problems


def window_mark(
    base_url: str,
    user: str,
    password: str,
    climate: str,
    browser_channel: str | None = None,
) -> str | None:
    """The icon of the room's line as the start view shows it at the phone width: the open
    window's icon while one of its contacts is open, ``None`` (the climate's own) otherwise.
    Raises ``DashboardProblem`` when the line is not shown exactly once."""
    with sync_playwright() as playwright:
        browser = (
            playwright.chromium.launch(channel=browser_channel)
            if browser_channel
            else playwright.chromium.launch()
        )
        try:
            storage = login(browser, base_url, user, password)
            context = browser.new_context(storage_state=storage, **VIEWPORTS["phone"])
            page = context.new_page()
            page.goto(f"{base_url}/{DASHBOARD}/rooms", wait_until="domcontentloaded")

            def line() -> list[dict[str, Any]]:
                return [
                    card
                    for card in _rendered(page)
                    if card["tag"] == "hui-tile-card"
                    and card["entity"] == climate
                    and card["visible"]
                ]

            found = _wait(lambda: len(line()) == 1 and line(), f"the line of {climate}")
            icon: str | None = found[0]["icon"]
            context.close()
            return icon
        finally:
            browser.close()


def find_errors(page: Page) -> list[dict[str, str]]:
    """The elements on the page that mean a card or badge failed (see the module docstring)."""
    result: list[dict[str, str]] = page.evaluate(JS_ERRORS, list(ERROR_TAGS))
    return result


def _describe(errors: list[dict[str, str]]) -> str:
    return "; ".join(
        f"<{e['tag']}> {e['text']!r}"
        + (f" for {e['config']}" if e["config"] not in ("", "null") else "")
        for e in errors
    )


def _screenshots(page: Page, name: str, out: Path, report: Report) -> None:
    """The window as tall as the dashboard, as PNG, and a small JPEG for the job log."""
    height = page.evaluate(JS_CONTENT_HEIGHT)
    width = page.viewport_size["width"] if page.viewport_size else 1280
    if height:
        page.set_viewport_size({"width": width, "height": min(max(height + 24, 600), 6000)})
        page.wait_for_timeout(1500)  # the layout and the history graphs settle
    png = out / f"{name}.png"
    page.screenshot(path=png)
    report.screenshots.append(png)
    small = out / "log" / f"{name}.jpg"
    small.parent.mkdir(parents=True, exist_ok=True)
    log_copy(page, small)
    report.log_copies.append(small)


def log_copy(page: Page, path: Path) -> None:
    """The window as a JPEG of at most ``LOG_COPY_LIMIT`` bytes: at the best quality that fits, and
    of a page too long for the lowest one the upper half, quarter and so on. The PNG has it all."""
    for quality in (50, 35, 25, 18, 12, 6):
        page.screenshot(path=path, type="jpeg", quality=quality)
        if path.stat().st_size <= LOG_COPY_LIMIT:
            return
    size = page.viewport_size or {"width": 1280, "height": 6000}
    for part in (2, 4, 8, 16):
        clip = {"x": 0, "y": 0, "width": size["width"], "height": size["height"] // part}
        page.screenshot(path=path, type="jpeg", quality=12, clip=clip)  # type: ignore[arg-type]
        if path.stat().st_size <= LOG_COPY_LIMIT:
            return


def check_view(
    context: BrowserContext,
    base_url: str,
    width_name: str,
    view: str,
    out: Path,
    report: Report,
    banner: bool | None = None,
    suffix: str = "",
) -> None:
    """Render one view at one width, look for errors, and photograph it as
    ``<width>-<view><suffix>``. With ``banner`` the rooms view's banner must be shown (``True``)
    or absent (``False``)."""
    where = f"{width_name} {view}{suffix}"
    page = context.new_page()
    try:
        page.goto(f"{base_url}/{DASHBOARD}/{view}", wait_until="domcontentloaded")
        try:
            _wait(
                lambda: page.evaluate(
                    "() => !!document.querySelector('home-assistant')?.hass?.states"
                ),
                "Home Assistant's frontend to connect",
            )
            config = page.evaluate(JS_DASHBOARD_CONFIG, DASHBOARD)
            cards = dashboard_cards(config, view)
            if not cards:
                raise DashboardProblem(f"the dashboard configuration has no cards in view '{view}'")
            wait_until_rendered(page, cards, view)
            if banner:
                _wait(lambda: page.evaluate(JS_BANNER), "the banner to show what needs attention")
            page.wait_for_timeout(1000)  # a late failure of a card must still be caught
            if banner is False and page.evaluate(JS_BANNER):
                report.add(where, "the banner is shown although nothing needs attention")
            if width_name == "phone" and view == "rooms":
                for problem in phone_layout(page, cards, banner=bool(banner)):
                    report.add(where, problem)
        except DashboardProblem as problem:
            report.add(where, f"did not finish rendering: {problem}")
        except PlaywrightError as error:
            report.add(where, f"browser error: {error}")
        errors = find_errors(page)
        if errors:
            report.add(where, f"{len(errors)} card(s) show an error: {_describe(errors)}")
        cut = page.evaluate(JS_CUT_LABELS)
        if cut:
            report.add(where, f"a selector's text is cut off: {cut}")
        _screenshots(page, f"{width_name}-{SHOT_NAMES.get(view, view)}{suffix}", out, report)
        errors_after = find_errors(page)
        if len(errors_after) > len(errors):
            report.add(where, f"more errors after the layout settled: {_describe(errors_after)}")
    finally:
        page.close()


def run(
    base_url: str,
    user: str,
    password: str,
    out: Path,
    browser_channel: str | None = None,
    required_thermostats: tuple[str, ...] = (),
    views: tuple[str, ...] | None = None,
    banner: bool | None = None,
    suffix: str = "",
) -> Report:
    """Check the views at both widths; return what was found and the screenshots taken.

    Without ``views``, every view of the dashboard: its tabs and each room's page. Each
    thermostat of ``required_thermostats`` must have its thermostat card on some view. ``banner``
    and ``suffix`` are passed on for the rooms view (``check_view``).
    """
    out.mkdir(parents=True, exist_ok=True)
    report = Report()
    with sync_playwright() as playwright:
        browser = (
            playwright.chromium.launch(channel=browser_channel)
            if browser_channel
            else (playwright.chromium.launch())
        )
        try:
            storage = login(browser, base_url, user, password)
            config = _configuration(browser, storage, base_url)
            listed = {
                card.get("entity")
                for view in config.get("views", [])
                for card in dashboard_cards(config, view.get("path"))
                if card["type"] == "thermostat"
            }
            for entity in required_thermostats:
                if entity not in listed:
                    report.add("dashboard", f"it has no thermostat card for {entity}")
            paths = views or tuple(view["path"] for view in config.get("views", []))
            for width_name, options in VIEWPORTS.items():
                context = browser.new_context(storage_state=storage, **options)
                try:
                    for view in paths:
                        check_view(
                            context,
                            base_url,
                            width_name,
                            view,
                            out,
                            report,
                            banner if view == "rooms" else None,
                            suffix,
                        )
                finally:
                    context.close()
        finally:
            browser.close()
    return report


# ---------------------------------------------------------------------------------------------
# The system's own cards (work package 70): the wall dashboard and the Plan tab
# ---------------------------------------------------------------------------------------------

#: The pages with a card of the system's own, as name: (path, the card's element).
CARD_PAGES = {
    "wall": ("cave-wall/wall", "cave-wall-card"),
    "neon": ("cave-neon/neon", "cave-neon-card"),
    "neonplan": ("cave-neon/plan", "cave-neon-plan-card"),
    "plan": (f"{DASHBOARD}/plan", "cave-plan-card"),
    "floor": ("cave-plan/plan", "cave-plan-card"),
    "month": ("cave-month/month", "cave-month-card"),
}
CARD_VIEWPORTS: dict[str, dict[str, Any]] = {
    "phone": VIEWPORTS["phone"],
    "tablet": {"viewport": {"width": 820, "height": 1180}, "is_mobile": True, "has_touch": True},
    "desktop": VIEWPORTS["desktop"],
}

JS_FIND = """const find = (root, tag) => {
  for (const el of root.querySelectorAll('*')) {
    if (el.localName === tag) return el;
    const inner = el.shadowRoot && find(el.shadowRoot, tag);
    if (inner) return inner;
  }
  return null;
};
"""
#: What the card shows and how it is laid out; ``null`` while it has no value yet.
JS_CARD = (
    "(tag) => {"
    + JS_FIND
    + """
  const card = find(document, tag);
  if (!card || !card.shadowRoot) return null;
  const all = (q) => [...card.shadowRoot.querySelectorAll(q)];
  if (!all('.tv, .r .t, section .v b').some((e) => /[0-9]/.test(e.textContent))) return null;
  const box = card.getBoundingClientRect();
  const shown = (e) => e.getBoundingClientRect().width > 0 && getComputedStyle(e).visibility !== 'hidden';
  return {
    text: all('.room, .r, .chip, .act, .sw, .dev, .in').map((e) => e.textContent).join(' '),
    lamps: all('[data-lamp], [data-switch]').map((e) => e.dataset.lamp || e.dataset.switch),
    overlaps: all('.sw, .dev i').filter(shown).flatMap((a, i, list) => list.slice(i + 1).filter((b) => {
      const p = a.getBoundingClientRect(), q = b.getBoundingClientRect();
      return Math.min(p.right, q.right) - Math.max(p.left, q.left) > 4
        && Math.min(p.bottom, q.bottom) - Math.max(p.top, q.top) > 4;
    }).map((b) => a.textContent.trim() + ' / ' + b.textContent.trim())),
    small: all('button').filter(shown).filter((b) => { const r = b.getBoundingClientRect();
      return r.width < 43.5 || r.height < 43.5; }).map((b) => b.className + ' ' + b.textContent.trim()),
    outside: all('button, .chip, .fl, .r').filter(shown).filter((e) => { const r = e.getBoundingClientRect();
      return r.left < box.left - 1 || r.right > box.right + 1; }).map((e) => e.className),
    scrolls: document.documentElement.scrollWidth > innerWidth,
  };
}"""  # noqa: E501
)


def _missing(found: dict[str, Any], expected: tuple[str, ...]) -> list[str]:
    return [text for text in expected if text not in found["text"] and text not in found["lamps"]]


def _read_card(page: Page, element: str, expected: tuple[str, ...]) -> dict[str, Any]:
    """What the card shows once it has values and every expected text, or at the latest after
    ``TEXTS_TIMEOUT``. The month asks the heating, the costs and the laundry, and draws each
    answer as it comes: with the first values the other parts may still be loading."""

    def read() -> Any:
        return page.evaluate(JS_CARD, element)

    found: dict[str, Any] = _wait(read, f"{element} with values", SENSOR_TIMEOUT)
    deadline = time.monotonic() + TEXTS_TIMEOUT
    while _missing(found, expected) and time.monotonic() < deadline:
        time.sleep(0.4)
        found = read() or found
    return found


def check_card_page(
    context: BrowserContext,
    base_url: str,
    width_name: str,
    name: str,
    expected: tuple[str, ...],
    out: Path,
    report: Report,
    suffix: str = "",
) -> None:
    """Render a page with one of the system's cards, look at what it shows, and photograph it."""
    path, element = CARD_PAGES[name]
    where = f"{width_name} {name}{suffix}"
    page = context.new_page()
    failures: list[str] = []
    page.on("pageerror", lambda error: failures.append(str(error)))
    page.on(
        "console",
        lambda m: failures.append(m.text) if m.type == "error" and "cave" in m.text else None,
    )
    try:
        page.goto(f"{base_url}/{path}", wait_until="domcontentloaded")
        found = _read_card(page, element, expected)
        for text in _missing(found, expected):
            report.add(where, f"the card does not show {text!r}")
        if found["small"]:
            report.add(where, f"tap targets under 44 px: {found['small']}")
        if found["outside"]:
            report.add(where, f"elements wider than the card: {found['outside']}")
        if found["overlaps"]:
            report.add(where, f"symbols lie on each other: {found['overlaps']}")
        if found["scrolls"]:
            report.add(where, "the page scrolls sideways")
        errors = find_errors(page)
        if errors:
            report.add(where, f"{len(errors)} card(s) show an error: {_describe(errors)}")
        if failures:
            report.add(where, f"errors in the browser: {failures}")
        _screenshots(page, f"{width_name}-{name}{suffix}", out, report)
    except DashboardProblem as problem:
        report.add(where, f"did not finish rendering: {problem}; browser errors: {failures}")
    finally:
        page.close()


def card_pages(
    base_url: str,
    user: str,
    password: str,
    out: Path,
    expected: dict[str, tuple[str, ...]],
    browser_channel: str | None = None,
    suffix: str = "",
) -> Report:
    """The wall dashboard, its neon look, the Plan tab and the month in numbers at a phone's, a
    tablet's and a desktop's size, with every request to anything but Home Assistant itself refused
    and reported: the pages have to work with the internet unplugged. ``expected`` names, per page,
    texts and switched entities that must be there."""
    out.mkdir(parents=True, exist_ok=True)
    report = Report()
    origin = base_url.rstrip("/") + "/"
    elsewhere: set[str] = set()

    def only_home_assistant(route: Any) -> None:
        url = route.request.url
        if url.startswith((origin, "data:", "blob:")):
            route.continue_()
        else:
            elsewhere.add(url)
            route.abort()

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=browser_channel or None)
        try:
            storage = login(browser, base_url, user, password)
            for width_name, options in CARD_VIEWPORTS.items():
                context = browser.new_context(
                    storage_state=storage, service_workers="block", **options
                )
                context.route("**/*", only_home_assistant)
                try:
                    for name, texts in expected.items():
                        check_card_page(
                            context, base_url, width_name, name, texts, out, report, suffix
                        )
                finally:
                    context.close()
        finally:
            browser.close()
    if elsewhere:
        report.add("cards", f"requests that left Home Assistant: {sorted(elsewhere)}")
    return report


def _configuration(browser: Browser, storage: dict[str, Any], base_url: str) -> dict[str, Any]:
    """The dashboard's configuration as the frontend gets it."""
    context = browser.new_context(storage_state=storage)
    try:
        page = context.new_page()
        page.goto(f"{base_url}/{DASHBOARD}/rooms", wait_until="domcontentloaded")
        _wait(
            lambda: page.evaluate("() => !!document.querySelector('home-assistant')?.hass?.states"),
            "Home Assistant's frontend to connect",
        )
        config: dict[str, Any] = page.evaluate(JS_DASHBOARD_CONFIG, DASHBOARD)
        return config
    finally:
        context.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0] if __doc__ else None)
    parser.add_argument("--url", default="http://127.0.0.1:8123")
    parser.add_argument("--user", required=True)
    parser.add_argument("--password", required=True)
    parser.add_argument("--out", type=Path, default=Path("screenshots"))
    parser.add_argument("--channel", help="a browser installed on the machine, such as 'chrome'")
    parser.add_argument(
        "--thermostat",
        action="append",
        default=[],
        help="a room thermostat (climate.cave_<room>) the rooms view must show; repeatable",
    )
    args = parser.parse_args(argv)
    report = run(args.url, args.user, args.password, args.out, args.channel, tuple(args.thermostat))
    for path in report.screenshots:
        print(f"screenshot {path} ({path.stat().st_size} bytes)")  # noqa: T201
    for problem in report.problems:
        print(f"PROBLEM {problem}")  # noqa: T201
    return 1 if report.problems else 0


if __name__ == "__main__":
    sys.exit(main())
