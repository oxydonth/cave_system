"""The heating dashboard in a real browser, on the demo (concept section 8, level "Browser").

* ``test_dashboard_in_a_browser`` (``CAVE_E2E=demo``) is the check itself; see
  ``dashboard_browser.py`` for what it asserts. It writes the screenshots to the directory
  ``CAVE_E2E_SCREENSHOTS`` (default ``screenshots/`` in the repository), where the ``e2e`` job
  picks them up.
* ``test_detector_*`` run without a stack: they give the detector pages that a frontend with
  a broken dashboard would produce, and one that it would not, and show that it tells them apart.
  They need a browser (``uv run playwright install chromium``) and are skipped without one.
"""

from __future__ import annotations

import base64
import os
import subprocess
import time
from pathlib import Path
from typing import Any

import pytest
import yaml
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

from tests.e2e import dashboard_browser as check

REPO = Path(__file__).resolve().parents[2]


def test_dashboard_in_a_browser(stack, e2e_stack: str) -> None:  # type: ignore[no-untyped-def]
    if e2e_stack != "demo":
        pytest.skip("the dashboard of the demo home is checked: CAVE_E2E=demo")
    env = stack.env
    rooms = yaml.safe_load((REPO / "sim" / "demo" / "heating.yaml").read_text())["rooms"]
    # The demo home has a garage door, so "More" has its card (concept section 13), which the
    # check below renders with every other card and looks at for errors.
    (dashboard,) = stack.ws(("lovelace/config", {"url_path": "cave-heating"}))
    more = next(view for view in dashboard["views"] if view["path"] == "more")
    headings = [card.get("heading") for section in more["sections"] for card in section["cards"]]
    assert "Garage door" in headings
    # The demo configures the costs, the floor plan and the heating insights (concept sections
    # 15.8, 6 and 5.8) and the household's lists (section 24): the tabs are Home, Costs, Plan and
    # More; maintenance, the insights, the shopping list, the appointments and each room's page are
    # subviews after them.
    pages = [f"room-{room['id']}" for room in rooms]
    assert [view["path"] for view in dashboard["views"]] == [*check.VIEWS, *pages]
    subviews = [view["path"] for view in dashboard["views"] if view.get("subview")]
    assert subviews == [*check.VIEWS[len(check.TABS) :], *pages]
    # The week plan reads the week of each room's schedule helper from its reason sensor
    # (concept section 5.2); `cave bootstrap` gave the demo's helpers their default week. The
    # hall has no schedule and no week.
    api = stack.api()
    for room in rooms:
        attributes = api.get_state(f"sensor.cave_{room['id']}_reason")["attributes"]
        if room.get("schedule"):
            assert attributes["week"]["monday"] == ["06:00-08:00", "17:00-22:00"]
            assert attributes["week"]["sunday"] == ["08:00-22:00"]
        else:
            assert "week" not in attributes
    # The demo configures the outdoor temperature and the summer mode (concept section 5.7), so
    # the header shows both, and the check below renders them with every other card.
    tiles = {
        card.get("entity")
        for section in more["sections"]
        for card in section["cards"]
        if card.get("type") == "tile"
    }
    assert {"sensor.cave_outdoor_temperature", "sensor.cave_season"} <= tiles
    out = Path(os.environ.get("CAVE_E2E_SCREENSHOTS", REPO / "screenshots"))
    url = os.environ.get("CAVE_E2E_URL", "http://127.0.0.1:8123")
    user, password = env["CAVE_HA_OWNER_USER"], env["CAVE_HA_OWNER_PASSWORD"]
    channel = os.environ.get("CAVE_E2E_BROWSER_CHANNEL") or None
    # Something on the shopping list, so that its page is more than a line on white paper.
    entries = {"entity_id": SHOPPING_LIST, "item": list(SHOPPING)}
    for item in SHOPPING:
        api.call_service("todo", "add_item", entries | {"item": item})
    try:
        # Nothing needs attention on a demo that has just started: the banner is not there.
        report = check.run(
            url,
            user,
            password,
            out,
            channel,
            tuple(f"climate.cave_{room['id']}" for room in rooms),
            banner=False,
        )
    finally:
        api.call_service("todo", "remove_item", entries)
    assert not report.problems, "the heating dashboard has problems:\n" + "\n".join(report.problems)
    names = sorted(path.name for path in report.screenshots)
    expected = [check.SHOT_NAMES.get(view, view) for view in [*check.VIEWS, *pages]]
    assert names == sorted(f"{width}-{shot}.png" for width in check.VIEWPORTS for shot in expected)
    assert {"phone-start.png", "phone-more.png", "phone-plan.png"} <= set(names)

    check_the_cards(stack, api, url, user, password, out, channel)

    # The open-window mark on the living room's line on the start view while its simulated window
    # is open, and gone once it is closed (work package 68).
    climate = "climate.cave_living_room"
    stack.control("POST", f"/api/devices/{WINDOW}/window", {"open": True})
    try:
        _wait_for_state(api, CONTACT, "on")
        opened = check.window_mark(url, user, password, climate, channel)
    finally:
        stack.control("POST", f"/api/devices/{WINDOW}/window", {"open": False})
    _wait_for_state(api, CONTACT, "off")
    closed = check.window_mark(url, user, password, climate, channel)
    assert (opened, closed) == (check.WINDOW_OPEN_ICON, None)

    # A thermostat that goes offline turns its room's problem sensor on, and the banner appears
    # on the start view; photographed at both widths, then the thermostat comes back.
    problem = "binary_sensor.cave_living_room_problem"
    stack.control("POST", f"/api/devices/{OFFLINE}/availability", {"online": False})
    try:
        _wait_for_state(api, problem, "on")
        with_banner = check.run(
            url, user, password, out, channel, views=("rooms",), banner=True, suffix="-problem"
        )
    finally:
        stack.control("POST", f"/api/devices/{OFFLINE}/availability", {"online": True})
    _wait_for_state(api, problem, "off")
    assert not with_banner.problems, "the banner did not show:\n" + "\n".join(with_banner.problems)
    assert sorted(path.name for path in with_banner.screenshots) == [
        "desktop-start-problem.png",
        "phone-start-problem.png",
    ]
    shots = [*report.screenshots, *with_banner.screenshots]
    sizes = {path.name: path.stat().st_size for path in shots}
    assert not {name: size for name, size in sizes.items() if size <= 10_000}, "nearly empty"
    copies = [*report.log_copies, *with_banner.log_copies]
    assert all(path.stat().st_size <= check.LOG_COPY_LIMIT for path in copies)


SHOPPING_LIST = "todo.demo_shopping"
SHOPPING = ("Milk", "Wholemeal bread", "Potatoes", "Washing powder", "Coffee beans", "Tomatoes")

#: What the wall dashboard and the Plan tab have to show of the demo home (work package 70).
CARD_TEXTS = {
    "wall": ("Wohnzimmer", "Schlafzimmer", "switch.wohnzimmer_lampe", "Waschmaschine"),
    "neon": ("Wohnzimmer", "Schlafzimmer", "switch.wohnzimmer_lampe", "Waschmaschine"),
    "neonplan": ("Wohnzimmer", "Schlafzimmer", "switch.wohnzimmer_lampe", "Waschmaschine"),
    "plan": ("Wohnzimmer", "Schlafzimmer", "switch.wohnzimmer_lampe", "Waschmaschine"),
    "floor": ("Wohnzimmer", "Schlafzimmer", "switch.wohnzimmer_lampe", "Waschmaschine"),
    "month": ("Heat demand, all rooms", "Runs"),
}
LAMP = "switch.wohnzimmer_lampe"
LIVING_ROOM = "climate.cave_living_room"


def check_the_cards(  # type: ignore[no-untyped-def]
    stack, api, url: str, user: str, password: str, out: Path, channel: str | None
) -> None:
    """The wall dashboard and the Plan tab in the real frontend, at three sizes and with every
    request to another host refused; what they switch and where their taps lead; and both again
    after the container was made anew."""
    report = check.card_pages(url, user, password, out, CARD_TEXTS, channel)
    assert not report.problems, "the cards have problems:\n" + "\n".join(report.problems)
    assert len(report.screenshots) == len(check.CARD_VIEWPORTS) * len(CARD_TEXTS)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=channel)
        try:
            storage = check.login(browser, url, user, password)
            context = browser.new_context(storage_state=storage, **check.VIEWPORTS["desktop"])
            _use_the_wall(context.new_page(), api, url)
            _use_the_plan(context.new_page(), api, url)
            _see_a_window_on_the_wall(stack, context.new_page(), api, url)
            _read_the_extras(context.new_page(), url)
        finally:
            browser.close()
    # Nothing was registered by hand: a container made anew from the same release serves the
    # same cards. The browser refuses every other host, as with the internet unplugged.
    _recreate_home_assistant(stack)
    again = check.card_pages(url, user, password, out, CARD_TEXTS, channel, suffix="-recreated")
    assert not again.problems, "after recreation:\n" + "\n".join(again.problems)


def _read_the_extras(page: Any, url: str) -> None:
    """The page "Extras" (work package 102) renders its texts and templates for an
    administrator."""
    page.goto(f"{url}/cave-extras/extras", wait_until="domcontentloaded")
    page.get_by_text("What is on and where it is set").wait_for()
    page.get_by_text("Mould protection").first.wait_for()
    assert page.get_by_text("could not be made").count() == 0


def _attribute(api: Any, entity: str, name: str) -> Any:
    return api.get_state(entity)["attributes"].get(name)


def _until(condition: Any, what: str, timeout: float = 90) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError(f"gave up after {timeout:.0f} s waiting for {what}")
        time.sleep(1)


def _use_the_wall(page: Any, api: Any, url: str) -> None:
    page.goto(f"{url}/cave-wall/wall", wait_until="domcontentloaded")
    card = page.locator("cave-wall-card")
    lamp = card.locator(f'[data-lamp="{LAMP}"]')
    before = api.get_state(LAMP)["state"]
    other = "off" if before == "on" else "on"
    lamp.click()
    _wait_for_state(api, LAMP, other)
    lamp.click()
    _wait_for_state(api, LAMP, before)
    # The dial's set point reaches the thermostat, and the schedule comes back with its button.
    target = float(_attribute(api, LIVING_ROOM, "temperature"))
    card.locator('[data-step="1"]').click()
    _until(
        lambda: _attribute(api, LIVING_ROOM, "temperature") == target + 0.5,
        f"the living room's target {target + 0.5}",
    )
    card.locator("[data-resume]").click()
    _until(
        lambda: _attribute(api, LIVING_ROOM, "temperature") == target,
        f"the living room's target {target} again",
    )


def _use_the_plan(page: Any, api: Any, url: str) -> None:
    page.goto(f"{url}/{check.DASHBOARD}/plan", wait_until="domcontentloaded")
    card = page.locator("cave-plan-card")
    lamp = card.locator(f'[data-switch="{LAMP}"]')
    before = api.get_state(LAMP)["state"]
    lamp.click()
    _wait_for_state(api, LAMP, "off" if before == "on" else "on")
    lamp.click()
    _wait_for_state(api, LAMP, before)
    card.locator(f'button.r[data-go="/{check.DASHBOARD}/room-living_room"]').click()
    page.wait_for_url(f"**/{check.DASHBOARD}/room-living_room")


def _see_a_window_on_the_wall(stack, page: Any, api: Any, url: str) -> None:  # type: ignore[no-untyped-def]
    page.goto(f"{url}/cave-wall/wall", wait_until="domcontentloaded")
    line = page.locator('cave-wall-card [data-room="0"] .sub')
    stack.control("POST", f"/api/devices/{WINDOW}/window", {"open": True})
    try:
        _wait_for_state(api, CONTACT, "on")
        _until(lambda: "Window open" in line.text_content(), "the open window on the wall")
    finally:
        stack.control("POST", f"/api/devices/{WINDOW}/window", {"open": False})
    _wait_for_state(api, CONTACT, "off")
    _until(lambda: "Window open" not in line.text_content(), "the closed window on the wall")


def _recreate_home_assistant(stack) -> None:  # type: ignore[no-untyped-def]
    compose = [
        *("--env-file", str(stack.env_file), "-p", "cave-demo"),
        *("-f", "compose.yaml", "-f", "compose.sim.yaml"),
    ]
    # The new container starts with an empty log: what this one logged is looked at now, since
    # the job's check of the log at its end no longer sees it.
    subprocess.run(["tests/e2e/check-ha-log.sh", *compose], cwd=stack.root, check=True, timeout=120)
    subprocess.run(
        [
            *("docker", "compose", *compose),
            *("up", "-d", "--force-recreate", "--no-deps", "--wait", "homeassistant"),
        ],
        cwd=stack.root,
        check=True,
        timeout=600,
    )
    api = stack.api()

    def running() -> bool:
        try:
            return bool(api.config().get("state") == "RUNNING")
        except OSError:
            return False

    _until(running, "Home Assistant to run again", 300)
    _wait_for_state(api, CONTACT, "off", 300)


#: The demo's Zigbee thermostat at the living room's door (sim/README.md).
OFFLINE = "wohnzimmer_heizung_tuer"
#: The demo's window contact in the living room, and its entity (sim/README.md).
WINDOW = "wohnzimmer_fenster"
CONTACT = "binary_sensor.wohnzimmer_fenster_contact"


def _wait_for_state(api: Any, entity: str, state: str, timeout: float = 90) -> None:
    deadline = time.monotonic() + timeout
    while (found := (api.get_state(entity) or {}).get("state")) != state:
        if time.monotonic() > deadline:
            raise AssertionError(f"{entity} is {found!r}, not {state!r}, after {timeout:.0f} s")
        time.sleep(1)


# A page like the frontend's: the dashboard's elements are in shadow roots.
PAGE = """
<home-assistant></home-assistant>
<script>
  const make = (parent, html) => {
    const host = document.createElement('div');
    parent.appendChild(host);
    host.attachShadow({mode: 'open'}).innerHTML = html;
    return host;
  };
  const root = document.querySelector('home-assistant');
  root.attachShadow({mode: 'open'});
  const view = make(root.shadowRoot, '');
  %s
</script>
"""


def _errors(body: str) -> list[dict[str, str]]:
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            try:
                page = browser.new_page()
                page.set_content(PAGE % body)
                return check.find_errors(page)
            finally:
                browser.close()
    except PlaywrightError as error:
        if "Executable doesn't exist" in str(error):
            pytest.skip("no browser installed: uv run playwright install chromium")
        raise


@pytest.mark.parametrize(
    ("snippet", "tag"),
    [
        ("view.shadowRoot.innerHTML = '<hui-error-card></hui-error-card>';", "hui-error-card"),
        (
            "view.shadowRoot.innerHTML = '<hui-warning>Entity not available</hui-warning>';",
            "hui-warning",
        ),
        (
            "const card = make(view.shadowRoot, '<div>nested</div>');"
            "card.shadowRoot.innerHTML = '<hui-error-badge></hui-error-badge>';",
            "hui-error-badge",
        ),
        (
            "view.shadowRoot.innerHTML = "
            "'<ha-alert alert-type=\"error\">Template error</ha-alert>';",
            "ha-alert (error)",
        ),
        (
            "const markdown = document.createElement('hui-markdown-card');"
            "view.shadowRoot.appendChild(markdown);"
            "markdown.attachShadow({mode: 'open'}).innerHTML = "
            "'<ha-alert alert-type=\"warning\">Template warning</ha-alert>';",
            "ha-alert (warning) in a markdown card",
        ),
    ],
)
def test_detector_finds_what_the_frontend_shows_for_a_failed_card(snippet: str, tag: str) -> None:
    errors = _errors(snippet)
    assert [error["tag"] for error in errors] == [tag]


def test_detector_leaves_a_healthy_dashboard_alone() -> None:
    snippet = (
        "view.shadowRoot.innerHTML = '<hui-thermostat-card></hui-thermostat-card>"
        '<ha-alert alert-type="info">Nothing to show</ha-alert>'
        '<ha-alert alert-type="warning">A warning outside a markdown card</ha-alert>'
        "<p>An error is something the page says, not an element</p>';"
    )
    assert _errors(snippet) == []


# The start view at the phone width, without a stack: cards placed by hand on a page like the
# frontend's, measured by the check (work package 68).
LAYOUT = """
<meta name="viewport" content="width=device-width, initial-scale=1">
<home-assistant></home-assistant>
<script>
  const root = document.querySelector('home-assistant');
  root.attachShadow({mode: 'open'});
  const cards = %s;
  for (const [tag, config, style] of cards) {
    const el = document.createElement(tag);
    el._config = config;
    el.setAttribute('style', 'display: block; position: absolute; ' + style);
    el.textContent = config.text || 'x';
    root.shadowRoot.appendChild(el);
  }
</script>
"""
FIRST_ROOM = {"type": "tile", "entity": "climate.cave_living_room"}
HOME_MODE_TILE = {"type": "tile", "entity": "select.cave_home_mode"}


def _layout(cards: list[tuple[str, dict[str, Any], str]], banner: bool = False) -> list[str]:
    import json

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            try:
                page = browser.new_page(**check.VIEWPORTS["phone"])
                page.set_content(LAYOUT % json.dumps(cards))
                return check.phone_layout(page, [FIRST_ROOM], banner=banner)
            finally:
                browser.close()
    except PlaywrightError as error:
        if "Executable doesn't exist" in str(error):
            pytest.skip("no browser installed: uv run playwright install chromium")
        raise


GOOD = [
    ("hui-tile-card", FIRST_ROOM, "top: 120px; left: 5px; width: 380px; height: 56px"),
    ("hui-markdown-card", {"text": "More"}, "top: 200px; left: 5px; width: 380px; height: 80px"),
    ("hui-tile-card", HOME_MODE_TILE, "top: 300px; left: 5px; width: 380px; height: 56px"),
]


def test_the_phone_layout_passes_a_start_view_that_fits() -> None:
    assert _layout(GOOD) == []


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ((0, "top: 120px; left: 5px; width: 500px; height: 56px"), "it scrolls sideways"),
        ((0, "top: 900px; left: 5px; width: 380px; height: 56px"), "the first room's line"),
        ((1, "top: 200px; left: 5px; width: 380px; height: 30px"), "a tap target is lower"),
    ],
    ids=["too wide", "room below the first screen", "too low"],
)
def test_the_phone_layout_finds_what_does_not_fit(change: tuple[int, str], problem: str) -> None:
    index, style = change
    cards = [*GOOD]
    cards[index] = (cards[index][0], cards[index][1], style)
    (found,) = _layout(cards)
    assert found.startswith(problem)


def test_the_phone_layout_finds_a_home_mode_without_a_tile_of_its_own() -> None:
    (found,) = _layout(GOOD[:2])
    assert found.startswith("the home mode has no tile")


def test_the_phone_layout_finds_costs_and_a_missing_banner() -> None:
    costs = ("hui-statistic-card", {"entity": "sensor.x"}, "top: 300px; width: 100px; height: 60px")
    assert [p.split(":")[0] for p in _layout([*GOOD, costs])] == ["the start view shows costs"]
    assert _layout(GOOD, banner=True) == ["the banner does not begin on the first screen"]


# Squares of random colours, `step` pixels wide: the smaller, the less a JPEG can do.
NOISE = """<body style="margin:0"><canvas id="c" width="390" height="6000"></canvas><script>
  const draw = document.getElementById('c').getContext('2d');
  let seed = 1;
  for (let y = 0; y < 6000; y += %d) for (let x = 0; x < 390; x += %d) {
    seed = seed * 48271 %% 2147483647;
    draw.fillStyle = '#' + (seed %% 0xffffff).toString(16).padStart(6, '0');
    draw.fillRect(x, y, %d, %d);
  }
</script>"""


class _Answers:
    """A page whose card draws one answer after the other, the last one for good."""

    def __init__(self, *texts: str | None) -> None:
        self.texts = list(texts)

    def evaluate(self, _script: str, _tag: str) -> dict[str, Any] | None:
        text = self.texts.pop(0) if len(self.texts) > 1 else self.texts[0]
        return None if text is None else {"text": text, "lamps": ["switch.lamp"]}


def test_a_card_is_read_when_all_its_parts_are_there(monkeypatch: pytest.MonkeyPatch) -> None:
    """The month's laundry may answer before the heating does."""
    monkeypatch.setattr(check.time, "sleep", lambda _seconds: None)
    page: Any = _Answers(None, "Runs 3", None, "Heat 5 h Runs 3")
    found = check._read_card(page, "a-card", ("Heat", "Runs", "switch.lamp"))
    assert found["text"] == "Heat 5 h Runs 3"


def test_a_part_that_never_comes_is_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(check, "TEXTS_TIMEOUT", 0.0)
    page: Any = _Answers("Runs 3")
    found = check._read_card(page, "a-card", ("Heat", "Runs"))
    assert check._missing(found, ("Heat", "Runs")) == ["Heat"]


@pytest.mark.parametrize(("step", "whole"), [(60, True), (3, False)])
def test_the_copy_for_the_log_keeps_to_its_limit(tmp_path: Path, step: int, whole: bool) -> None:
    path = tmp_path / "copy.jpg"
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            try:
                page = browser.new_page(viewport={"width": 390, "height": 6000})
                page.set_content(NOISE % ((step,) * 4))
                check.log_copy(page, path)
                page.set_content(f'<img src="data:image/jpeg;base64,{_base64(path)}">')
                height = page.evaluate(
                    "document.images[0].decode().then(() => document.images[0].naturalHeight)"
                )
            finally:
                browser.close()
    except PlaywrightError as error:
        if "Executable doesn't exist" in str(error):
            pytest.skip("no browser: uv run playwright install chromium")
        raise
    assert path.stat().st_size <= check.LOG_COPY_LIMIT
    assert (height == 6000) is whole
    assert height >= 6000 // 16


def _base64(path: Path) -> str:
    return base64.b64encode(path.read_bytes()).decode()
