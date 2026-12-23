"""The bin days' cards on the generated dashboards (concept sections 6 and 21.3).

Golden files in ``tests/tools/golden_bins/``, beside the others as the parcels' are. Rewrite them
after a deliberate change with ``UPDATE_GOLDEN=1 uv run pytest tests/tools/test_bins_card.py``
and review the diff. The templates are rendered by Home Assistant's own engine.
"""

import os
from functools import partial
from pathlib import Path
from typing import Any

import pytest
import yaml
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import Template

from custom_components.cave_bins.renewal import PROBLEMS
from tools.render_dashboard import (
    BINS,
    NEON,
    DashboardError,
    bins_list_template,
    bins_summary_template,
    check_dashboard,
    main,
    render_file,
    render_wall_file,
)

HOME = Path(__file__).parent / "golden_bins"
HEATING, BINS_FILE = HOME / "heating.yaml", HOME / "bins.yaml"


def build() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(render_file(HEATING, bins=BINS_FILE))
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
    actual = render(HEATING, bins=BINS_FILE)
    golden = HOME / name
    if os.environ.get("UPDATE_GOLDEN"):
        golden.write_text(actual, encoding="utf-8")
    assert actual == golden.read_text(encoding="utf-8")


def test_the_cards_of_a_home_with_bins() -> None:
    dashboard = build()
    assert check_dashboard(dashboard) == []
    (card,) = [c for c in view(dashboard, "rooms") if BINS in str(c)]
    assert card["visibility"] == [
        {
            "condition": "or",
            "conditions": [
                {
                    "condition": "numeric_state",
                    "entity": BINS,
                    "attribute": "days_until",
                    "below": 2,
                },
                {"condition": "state", "entity": BINS, "state": "unknown"},
            ],
        }
    ]
    assert card["tap_action"] == {"action": "navigate", "navigation_path": "/cave-heating/more"}
    headings = {
        c["heading"]: c["visibility"]
        for c in view(dashboard, "more")
        if c.get("heading") in ("Bins", "Müll")
    }
    assert headings["Bins"][0]["state_not"] == "Deutsch"
    assert headings["Müll"][0]["state"] == "Deutsch"
    wall = yaml.safe_load(render_wall_file(HEATING, bins=BINS_FILE))
    assert wall["views"][0]["cards"][0]["bins"] == {"entity": BINS, "path": "/cave-heating/more"}


def test_a_home_without_bins_has_none_of_it() -> None:
    looks = render_wall_file(HEATING), render_wall_file(HEATING, look=NEON)
    for text in (render_file(HEATING), *looks):
        assert "cave_bins" not in text
        assert "bins" not in text.lower()


@pytest.mark.parametrize("text", ["version: 2\n", "- a\n", "version: [\n"])
def test_an_unreadable_file_is_refused(text: str, tmp_path: Path) -> None:
    path = tmp_path / "bins.yaml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(DashboardError):
        render_file(HEATING, bins=path)


def test_the_command_line_takes_the_file(tmp_path: Path) -> None:
    output = tmp_path / "heating.yaml"
    assert main([str(HEATING), str(output), "--bins", str(BINS_FILE)]) == 0
    assert output.read_text(encoding="utf-8") == render_file(HEATING, bins=BINS_FILE)
    for name in ("wall.yaml", "neon.yaml"):
        assert "bins:" in (tmp_path / name).read_text(encoding="utf-8")


def rendered(
    hass: HomeAssistant,
    template: str,
    next_date: str,
    bins: list[tuple[str, str | None]],
    last: str | None,
    *,
    german: bool = False,
) -> str:
    hass.states.async_set("input_select.cave_message_language", "Deutsch" if german else "English")
    listed = [{"name": name, "date": date} for name, date in bins]
    hass.states.async_set(BINS, next_date, {"bins": listed, "last_date": last})
    # Line by line: Home Assistant's markdown card shows every line break.
    return str(Template(template, hass).async_render(parse_result=False)).strip()


@pytest.fixture
async def clock(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")
    # A Friday, late in the evening: tomorrow is the next date, not 24 hours later.
    freezer.move_to("2030-03-01 22:30:00+00:00")


TWO = [("Paper", "2030-03-02"), ("Organic", "2030-03-02"), ("Residual waste", "2030-03-09")]


@pytest.mark.usefixtures("clock")
async def test_the_start_card_names_the_bins(hass: HomeAssistant) -> None:
    summary = bins_summary_template()
    # 22:30 UTC is 23:30 in Berlin, still Friday.
    assert rendered(hass, summary, "2030-03-02", TWO, "2030-11-30") == (
        "**Tomorrow: Paper, Organic** \u203a"
    )
    assert rendered(hass, summary, "2030-03-02", TWO, "2030-11-30", german=True) == (
        "**Morgen: Paper, Organic** \u203a"
    )
    today = [("Paper", "2030-03-01")]
    assert rendered(hass, summary, "2030-03-01", today, "2030-11-30") == "**Today: Paper** \u203a"
    assert rendered(hass, summary, "2030-03-01", today, None, german=True) == (
        "**Heute: Paper** \u203a"
    )
    gone = [("Paper", None)]
    assert rendered(hass, summary, "unknown", gone, None) == "**No bin dates left** \u203a"
    assert rendered(hass, summary, "unknown", gone, None, german=True) == (
        "**Keine Abholtermine mehr** \u203a"
    )


@pytest.mark.usefixtures("clock")
async def test_the_list_says_every_bin_and_until_when(hass: HomeAssistant) -> None:
    listing = bins_list_template()
    bins = [*TWO, ("Garden", None), ("Glass", "2030-03-01")]
    assert rendered(hass, listing, "2030-03-01", bins, "2030-11-30") == (
        "- **Paper**: Tomorrow\n- **Organic**: Tomorrow\n- **Residual waste**: Sat 9 Mar\n"
        "- **Garden**: no date\n- **Glass**: Today\n\nThe dates reach until 30 Nov 2030."
    )
    assert rendered(hass, listing, "2030-03-01", bins, "2030-11-30", german=True) == (
        "- **Paper**: Morgen\n- **Organic**: Morgen\n- **Residual waste**: Sa 09.03.\n"
        "- **Garden**: kein Termin\n- **Glass**: Heute\n\nDie Termine reichen bis 30.11.2030."
    )
    assert rendered(hass, listing, "unknown", [("Paper", None)], "2030-02-01") == (
        "- **Paper**: no date\n\nNo bin dates left."
    )
    assert rendered(hass, listing, "unknown", [("Paper", None)], None, german=True) == (
        "- **Paper**: kein Termin\n\nKeine Abholtermine mehr."
    )


@pytest.mark.usefixtures("clock")
async def test_the_list_says_how_asking_the_form_went(hass: HomeAssistant) -> None:
    def listed(german: bool, **attributes: object) -> str:
        hass.states.async_set(
            "input_select.cave_message_language", "Deutsch" if german else "English"
        )
        bins = [{"name": "Paper", "date": "2030-03-09"}]
        hass.states.async_set(
            BINS, "2030-03-09", {"bins": bins, "last_date": "2030-11-30", **attributes}
        )
        template = Template(bins_list_template(), hass)
        return str(template.async_render(parse_result=False)).strip()

    plain = "- **Paper**: Sat 9 Mar\n\nThe dates reach until 30 Nov 2030."
    assert listed(False) == plain
    # Nothing to show: nothing is said.
    assert listed(False, problem=None, unknown_entries=0) == plain
    assert listed(False, problem="street_unknown", unknown_entries=2) == (
        plain + "\n\nCity form: the street is not in its list.\n\nEntries ahead that fit no bin: 2."
    )
    assert listed(True, problem="ends_earlier").endswith(
        "Formular der Stadt: ein Kalender endet früher als die bisherigen Termine, "
        "nicht übernommen."
    )
    for word in PROBLEMS:
        assert f": {word}." not in listed(False, problem=word)
