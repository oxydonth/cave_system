"""The parcels' cards on the generated dashboards (concept sections 6 and 19.4).

Golden files in ``tests/tools/golden_parcels/``, beside the others as the airing reminder's are:
the other features' tests read every home of ``golden`` as one without their blocks. Rewrite them
after a deliberate change with ``UPDATE_GOLDEN=1 uv run pytest tests/tools/test_parcels_card.py``
and review the diff. The templates are rendered by Home Assistant's own engine.
"""

import os
from datetime import timedelta
from functools import partial
from pathlib import Path
from typing import Any

import pytest
import yaml
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import Template
from homeassistant.util import dt as dt_util

from tools.render_dashboard import (
    NEON,
    PARCELS,
    DashboardError,
    check_dashboard,
    main,
    parcels_list_template,
    parcels_summary_template,
    render_file,
    render_wall_file,
)

HOME = Path(__file__).parent / "golden_parcels"
HEATING, PARCELS_FILE = HOME / "heating.yaml", HOME / "parcels.yaml"


def build() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(render_file(HEATING, parcels=PARCELS_FILE))
    return data


def view(dashboard: dict[str, Any], path: str) -> list[dict[str, Any]]:
    (found,) = (item for item in dashboard["views"] if item["path"] == path)
    return [card for section in found["sections"] for card in section["cards"]]


@pytest.mark.parametrize(
    ("name", "render"),
    [
        ("dashboard.yaml", render_file),
        ("wall.yaml", render_wall_file),
        ("neon.yaml", partial(render_wall_file, look=NEON)),
    ],
)
def test_output_matches_the_golden_file(name: str, render: Any) -> None:
    actual = render(HEATING, parcels=PARCELS_FILE)
    golden = HOME / name
    if os.environ.get("UPDATE_GOLDEN"):
        golden.write_text(actual, encoding="utf-8")
    assert actual == golden.read_text(encoding="utf-8")


def test_the_cards_of_a_home_with_parcels() -> None:
    dashboard = build()
    assert check_dashboard(dashboard) == []
    (card,) = [c for c in view(dashboard, "rooms") if "sensor.cave_parcels" in str(c)]
    assert card["visibility"] == [
        {"condition": "numeric_state", "entity": PARCELS, "attribute": "listed", "above": 0}
    ]
    assert card["tap_action"] == {"action": "navigate", "navigation_path": "/cave-heating/more"}
    headings = [c.get("heading") for c in view(dashboard, "more")]
    assert "Parcels" in headings
    wall = yaml.safe_load(render_wall_file(HEATING, parcels=PARCELS_FILE))
    assert wall["views"][0]["cards"][0]["parcels"] == {
        "entity": PARCELS,
        "path": "/cave-heating/more",
    }


def test_a_home_without_parcels_has_none_of_it() -> None:
    for text in (render_file(HEATING), render_wall_file(HEATING)):
        assert "parcel" not in text.lower()


@pytest.mark.parametrize("text", ["version: 2\n", "- a\n", "version: [\n"])
def test_an_unreadable_file_is_refused(text: str, tmp_path: Path) -> None:
    path = tmp_path / "parcels.yaml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(DashboardError):
        render_file(HEATING, parcels=path)


def test_the_command_line_takes_the_file(tmp_path: Path) -> None:
    output = tmp_path / "heating.yaml"
    assert main([str(HEATING), str(output), "--parcels", str(PARCELS_FILE)]) == 0
    assert output.read_text(encoding="utf-8") == render_file(HEATING, parcels=PARCELS_FILE)
    assert "parcels:" in (tmp_path / "wall.yaml").read_text(encoding="utf-8")


def line(carrier: str, status: str = "announced", days: int | None = 0, **more: Any) -> Any:
    today = dt_util.now().date()
    day = None if days is None else (today + timedelta(days=days)).isoformat()
    base = {"carrier": carrier, "status": status, "day": day, "day_latest": None}
    return base | {"from": None, "until": None, "overdue": False} | more


def rendered(hass: HomeAssistant, template: str, count: int, lines: list[Any], **more: Any) -> str:
    hass.states.async_set(PARCELS, str(count), {"parcels": lines, "listed": len(lines)} | more)
    return " ".join(str(Template(template, hass).async_render(parse_result=False)).split())


@pytest.fixture
async def clock(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to("2026-04-13 08:00:00+00:00")


@pytest.mark.usefixtures("clock")
async def test_the_start_card_says_the_number_and_the_next_arrival(hass: HomeAssistant) -> None:
    summary = parcels_summary_template()
    hermes = line("hermes", "out_for_delivery", **{"from": "14:00", "until": "16:00"})
    assert rendered(hass, summary, 2, [hermes, line("dhl", days=1)]) == (
        "**2 parcels** \u203a Hermes today 14:00\u201316:00"
    )
    assert rendered(hass, summary, 1, [line("dhl", days=1)]) == "**1 parcel** \u203a DHL tomorrow"
    assert rendered(hass, summary, 1, [line("dpd", days=None)]) == "**1 parcel** \u203a On its way"
    overdue = line("dpd", days=-1, overdue=True)
    assert rendered(hass, summary, 2, [overdue, line("dhl", days=2)]) == (
        "**2 parcels** \u203a DHL Wed 15.04."
    )
    shop = line("hermes", "ready_for_pickup", None)
    assert rendered(hass, summary, 1, [shop]) == "**1 parcel** \u203a Hermes ready for pickup"
    failed = line("dhl", "not_delivered")
    assert rendered(hass, summary, 2, [failed, line("dpd", days=1)]) == (
        "**2 parcels** \u203a DPD tomorrow"
    )
    today = line("dhl", "out_for_delivery")
    assert rendered(hass, summary, 2, [shop, today]) == "**2 parcels** \u203a DHL today"
    assert rendered(hass, summary, 2, [shop, line("dhl", days=1)]) == (
        "**2 parcels** \u203a Hermes ready for pickup"
    )
    done = line("dhl", "delivered")
    assert rendered(hass, summary, 0, [done]) == "**Parcel delivered** \u203a"


@pytest.mark.usefixtures("clock")
async def test_the_list_says_every_parcel(hass: HomeAssistant) -> None:
    lines = [
        line("dpd", days=1, day_latest=(dt_util.now().date() + timedelta(days=2)).isoformat()),
        line("ups", days=0, until="12:00"),
        line("amazon", "not_delivered", None),
        line("dhl", days=-1, overdue=True),
    ]
    assert rendered(hass, parcels_list_template(), 4, lines) == (
        "- **DPD**: by Wed 15.04. - **UPS**: today by 12:00 - **Amazon**: could not be "
        "delivered - **DHL**: overdue"
    )
    assert rendered(hass, parcels_list_template(), 0, []) == "No parcel is expected."


@pytest.mark.usefixtures("clock")
async def test_the_mailbox_unreachable_for_a_day_is_said_in_the_list(hass: HomeAssistant) -> None:
    def since(hours: int) -> str:
        return (dt_util.utcnow() - timedelta(hours=hours)).isoformat()

    said = "has not been reachable for more than a day"
    assert said not in rendered(hass, parcels_list_template(), 0, [], mailbox_since=since(23))
    assert said in rendered(hass, parcels_list_template(), 0, [], mailbox_since=since(25))
