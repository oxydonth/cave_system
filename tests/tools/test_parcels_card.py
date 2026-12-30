"""The parcels' cards on the generated dashboards (concept sections 6 and 19.4).

Golden files in ``tests/tools/golden_parcels/``, compared by ``test_golden.py``
(``golden_files.py`` says how to rewrite them). The templates are
rendered by Home Assistant's own engine.
"""

from datetime import timedelta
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
    parcels_page_template,
    parcels_summary_template,
    render_file,
    render_plan_file,
    render_wall_file,
    speaking,
)

HOME = Path(__file__).parent / "golden_parcels"
HEATING, PARCELS_FILE = HOME / "heating.yaml", HOME / "parcels.yaml"


def build() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(render_file(HEATING, parcels=PARCELS_FILE))
    return data


def view(dashboard: dict[str, Any], path: str) -> list[dict[str, Any]]:
    (found,) = (item for item in dashboard["views"] if item["path"] == path)
    return [card for section in found["sections"] for card in section["cards"]]


def test_the_cards_of_a_home_with_parcels() -> None:
    dashboard = build()
    assert check_dashboard(dashboard) == []
    (card,) = [c for c in view(dashboard, "rooms") if "sensor.cave_parcels" in str(c)]
    assert card["visibility"] == [
        {"condition": "numeric_state", "entity": PARCELS, "attribute": "listed", "above": 0}
    ]
    assert card["tap_action"] == {"action": "navigate", "navigation_path": "/cave-heating/parcels"}
    wall = yaml.safe_load(render_wall_file(HEATING, parcels=PARCELS_FILE))
    assert wall["views"][0]["cards"][0]["parcels"] == {
        "entity": PARCELS,
        "path": "/cave-heating/parcels",
    }


def test_the_page_is_a_subview_that_leads_back_where_it_was_opened() -> None:
    dashboard = build()
    (page,) = (item for item in dashboard["views"] if item["path"] == "parcels")
    assert page["subview"] is True
    assert "back_path" not in page  # the frontend then goes back in the history
    (card,) = view(dashboard, "parcels")
    assert card == {"type": "markdown", "content": parcels_page_template()}


def test_more_leads_to_the_page_and_holds_no_list_of_its_own() -> None:
    more = view(build(), "more")
    assert not any("sensor.cave_parcels" in str(card) for card in more)
    (link,) = [card for card in more if str(card.get("tap_action", "")).endswith("parcels'}")]
    assert link["content"].startswith("**Parcels**")


def test_a_home_without_parcels_has_none_of_it() -> None:
    for text in (render_file(HEATING), render_wall_file(HEATING)):
        assert "parcel" not in text.lower()


@pytest.mark.parametrize("language", ["en", "de"])
def test_the_card_of_the_contents_is_on_the_parcels_page_only_with_details_for(
    tmp_path: Path, language: str
) -> None:
    path = tmp_path / "parcels.yaml"
    path.write_text(
        PARCELS_FILE.read_text(encoding="utf-8") + "details_for: [person.alex]\n", encoding="utf-8"
    )
    dashboard: dict[str, Any] = yaml.safe_load(
        render_file(HEATING, parcels=path, language=language)
    )
    assert check_dashboard(dashboard) == []
    page = view(dashboard, "parcels")
    assert page[1:] == [{"type": "custom:cave-parcels-card", "language": language}]
    # The list above it is as without the key, and the card is nowhere else.
    assert page[0] == {"type": "markdown", "content": page[0]["content"]}
    assert yaml.safe_dump(dashboard).count("cave-parcels-card") == 1
    for text in (
        render_wall_file(HEATING, parcels=path, language=language),
        render_wall_file(HEATING, parcels=path, language=language, look=NEON),
        render_plan_file(HEATING, language=language),
    ):
        assert "cave-parcels-card" not in text
        assert "alex" not in text
    assert "alex" not in yaml.safe_dump(dashboard)
    assert "cave-parcels-card" not in render_file(HEATING, parcels=PARCELS_FILE, language=language)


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


def blocks(hass: HomeAssistant, lines: list[Any], **more: Any) -> list[str]:
    """The page as its blocks, one line each."""
    hass.states.async_set(PARCELS, "1", {"parcels": lines, "listed": len(lines)} | more)
    text = str(Template(parcels_page_template(), hass).async_render(parse_result=False))
    return [" ".join(part.split()) for part in text.split("\n---\n")]


@pytest.mark.usefixtures("clock")
async def test_the_page_says_every_parcel_what_comes_next_first(hass: HomeAssistant) -> None:
    today = dt_util.now().date()
    later = (today + timedelta(days=2)).isoformat()
    lines = [  # the entity's order: what waits in a shop first, delivered ones last
        line("hermes", "ready_for_pickup", None),
        line("dhl", days=-1, overdue=True),
        line("ups", "out_for_delivery", **{"from": "14:00", "until": "16:00"}),
        line("dpd", days=1, day_latest=later),
        line("amazon", "not_delivered", None),
        line("hermes", days=None),
        line("dhl", "delivered"),
    ]
    assert blocks(hass, lines) == [
        "### UPS **today 14:00\u201316:00** out for delivery",
        "### Hermes **ready for pickup**",
        "### DPD **by Wed 15.04.** announced",
        "### Hermes **no day known yet** announced",
        "### Amazon **could not be delivered**",
        "### DHL **overdue** expected Sun 12.04.",
        "### DHL **delivered today**",
    ]


@pytest.mark.usefixtures("clock")
async def test_a_day_that_has_passed_is_not_next(hass: HomeAssistant) -> None:
    """Just after midnight the list is not yet marked overdue."""
    lines = [line("dhl", days=-1), line("dpd", days=1), line("ups", days=0, until="12:00")]
    assert blocks(hass, lines) == [
        "### UPS **today by 12:00** announced",
        "### DPD **tomorrow** announced",
        "### DHL **Sun 12.04.** announced",
    ]


@pytest.mark.usefixtures("clock")
async def test_without_a_parcel_the_page_says_so(hass: HomeAssistant) -> None:
    assert blocks(hass, []) == ["No parcel is expected."]


UNKNOWN = "Nothing is known about the parcels at the moment."


@pytest.mark.usefixtures("clock")
@pytest.mark.parametrize(
    ("state", "attributes"),
    [
        (None, {}),
        ("unknown", {"parcels": []}),
        ("unavailable", {}),
        ("0", {}),
    ],
)
async def test_parcels_that_are_not_known_are_not_said_to_be_none(
    hass: HomeAssistant, state: str | None, attributes: dict[str, Any]
) -> None:
    if state is not None:
        hass.states.async_set(PARCELS, state, attributes)
    text = str(Template(parcels_page_template(), hass).async_render(parse_result=False))
    assert text.strip() == UNKNOWN


@pytest.mark.usefixtures("clock")
async def test_out_for_delivery_without_a_day_is_next_after_todays(hass: HomeAssistant) -> None:
    out = line("dpd", "out_for_delivery", None)
    far = line("dhl", days=5)
    # The entity's order: the unknown day after the known ones.
    assert blocks(hass, [far, out]) == [
        "### DPD **out for delivery**",
        "### DHL **Sat 18.04.** announced",
    ]
    assert rendered(hass, parcels_summary_template(), 2, [far, out]) == (
        "**2 parcels** \u203a DPD out for delivery"
    )
    shop = line("hermes", "ready_for_pickup", None)
    lines = [shop, line("ups", days=0), far, out]
    assert [block.split()[1] for block in blocks(hass, lines)] == ["UPS", "DPD", "Hermes", "DHL"]


@pytest.mark.usefixtures("clock")
async def test_today_with_a_window_stands_before_without_and_before_by(
    hass: HomeAssistant,
) -> None:
    today = dt_util.now().date()
    by = line(
        "dpd", days=-1, day_latest=(today + timedelta(days=1)).isoformat()
    )  # "by tomorrow", the first day has come
    lines = [by, line("dhl"), line("ups", until="12:00")]  # the page does not rely on the order
    assert blocks(hass, lines) == [
        "### UPS **today by 12:00** announced",
        "### DHL **today** announced",
        "### DPD **by tomorrow** announced",
    ]
    assert rendered(hass, parcels_summary_template(), 3, lines) == (
        "**3 parcels** \u203a UPS today by 12:00"
    )


@pytest.mark.usefixtures("clock")
async def test_an_overdue_range_names_its_last_day(hass: HomeAssistant) -> None:
    latest = (dt_util.now().date() - timedelta(days=1)).isoformat()
    lines = [line("dpd", days=-3, day_latest=latest, overdue=True)]
    assert blocks(hass, lines) == ["### DPD **overdue** expected Sun 12.04."]


@pytest.mark.usefixtures("clock")
@pytest.mark.parametrize("day", ["soon", "2026-13-45", 7, ""])
async def test_a_malformed_day_is_no_day(hass: HomeAssistant, day: Any) -> None:
    lines = [line("dhl", day=day), line("dpd", overdue=True, day=day)]
    assert blocks(hass, lines) == [
        "### DHL **no day known yet** announced",
        "### DPD **overdue**",
    ]
    assert rendered(hass, parcels_summary_template(), 2, lines) == "**2 parcels** \u203a On its way"


@pytest.mark.usefixtures("clock")
async def test_a_message_not_understood_is_said_at_its_parcel(hass: HomeAssistant) -> None:
    lines = [line("dhl", unread="amazon"), line("dpd", overdue=True, days=None, unread="dpd")]
    lines += [line("ups", unread=["ups"]), line("hermes", unread="<b>")]
    said = {part.split()[1]: part.partition("New message")[2] for part in blocks(hass, lines)}
    assert said == {
        "DHL": " from Amazon, please look at the mail.",
        "DPD": " from DPD, please look at the mail.",
        "UPS": "",
        "Hermes": "",
    }


@pytest.mark.usefixtures("clock")
async def test_the_new_message_is_a_paragraph_of_its_own(hass: HomeAssistant) -> None:
    lines = [line("dhl", unread="dhl"), line("dpd")]
    hass.states.async_set(PARCELS, "2", {"parcels": lines, "listed": 2})
    text = str(Template(parcels_page_template(), hass).async_render(parse_result=False))
    assert "\n\nNew message from DHL, please look at the mail.\n\n---\n" in text


@pytest.mark.usefixtures("clock")
async def test_the_page_in_german(hass: HomeAssistant) -> None:
    lines = [
        line("hermes", "ready_for_pickup", None),
        line("dhl", days=-1, overdue=True),
        line("ups", "out_for_delivery", **{"from": "14:00", "until": "16:00"}),
        line("dpd", "out_for_delivery", None),
        line("amazon", days=None, unread="amazon"),
        line("dhl", "not_delivered", None),
        line("dhl", "delivered"),
    ]
    hass.states.async_set(PARCELS, "6", {"parcels": lines, "listed": 7})
    with speaking("de"):
        template = parcels_page_template()
    text = str(Template(template, hass).async_render(parse_result=False))
    assert [" ".join(part.split()) for part in text.split("\n---\n")] == [
        "### UPS **heute 14:00\u201316:00 Uhr** in Zustellung",
        "### DPD **in Zustellung**",
        "### Hermes **abholbereit**",
        "### Amazon **noch kein Termin bekannt** angekündigt"
        " Neue Nachricht von Amazon, bitte in der Mail nachsehen.",
        "### DHL **nicht zugestellt**",
        "### DHL **überfällig** erwartet So 12.04.",
        "### DHL **heute zugestellt**",
    ]
    hass.states.async_set(PARCELS, "0", {"parcels": [], "listed": 0})
    assert str(Template(template, hass).async_render(parse_result=False)).strip() == (
        "Kein Paket erwartet."
    )
    hass.states.async_remove(PARCELS)
    assert str(Template(template, hass).async_render(parse_result=False)).strip() == (
        "Zu den Paketen ist gerade nichts bekannt."
    )


@pytest.mark.usefixtures("clock")
async def test_the_mailbox_unreachable_for_a_day_is_said_on_the_page(hass: HomeAssistant) -> None:
    def since(hours: int) -> str:
        return (dt_util.utcnow() - timedelta(hours=hours)).isoformat()

    said = "has not been reachable for more than a day"
    assert said not in str(blocks(hass, [], mailbox_since=since(23)))
    assert said in str(blocks(hass, [], mailbox_since=since(25)))
    assert said in str(blocks(hass, [line("dhl")], mailbox_since=since(25)))
