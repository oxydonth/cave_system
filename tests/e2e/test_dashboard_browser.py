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

import os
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
    # The demo home has a garage door, so the rooms view has its card (concept section 13),
    # which the check below renders with every other card and looks at for errors.
    (dashboard,) = stack.ws(("lovelace/config", {"url_path": "cave-heating"}))
    headings = [
        card.get("heading")
        for section in dashboard["views"][0]["sections"]
        for card in section["cards"]
    ]
    assert "Garage door" in headings
    # The demo configures the costs and the heating insights (concept sections 15.8 and 5.8);
    # after the tabs, each room has a page of its own.
    pages = [f"room-{room['id']}" for room in rooms]
    assert [view["path"] for view in dashboard["views"]] == [*check.VIEWS, *pages]
    assert all(view.get("subview") for view in dashboard["views"][len(check.VIEWS) :])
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
        for section in dashboard["views"][0]["sections"]
        for card in section["cards"]
        if card.get("type") == "tile"
    }
    assert {"sensor.cave_outdoor_temperature", "sensor.cave_season"} <= tiles
    out = Path(os.environ.get("CAVE_E2E_SCREENSHOTS", REPO / "screenshots"))
    url = os.environ.get("CAVE_E2E_URL", "http://127.0.0.1:8123")
    user, password = env["CAVE_HA_OWNER_USER"], env["CAVE_HA_OWNER_PASSWORD"]
    channel = os.environ.get("CAVE_E2E_BROWSER_CHANNEL") or None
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
    assert not report.problems, "the heating dashboard has problems:\n" + "\n".join(report.problems)
    names = sorted(path.name for path in report.screenshots)
    assert names == sorted(
        f"{width}-{view}.png" for width in check.VIEWPORTS for view in [*check.VIEWS, *pages]
    )

    # A thermostat that goes offline turns its room's problem sensor on, and the banner appears
    # on the rooms view; photographed at both widths, then the thermostat comes back.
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
        "desktop-rooms-problem.png",
        "phone-rooms-problem.png",
    ]
    shots = [*report.screenshots, *with_banner.screenshots]
    assert all(path.stat().st_size > 10_000 for path in shots)
    copies = [*report.log_copies, *with_banner.log_copies]
    assert all(path.stat().st_size <= check.LOG_COPY_LIMIT for path in copies)


#: The demo's Zigbee thermostat at the living room's door (sim/README.md).
OFFLINE = "wohnzimmer_heizung_tuer"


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
