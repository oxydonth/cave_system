"""The airing reminder's switch in the home's section (concept sections 5.14 and 6).

``switch.cave_airing_reminder`` is generated only while ``airing_reminder`` is in ``heating.yaml``
(a mapping, also an empty one), in the place and with the card of the window-open reminder's switch:
after the weather's tiles, the window reminder's switch first. Every other golden home is without
it and renders as before; ``test_render_dashboard.py`` compares all of them. No Home Assistant.
"""

import os
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.tools.parts import home_cards, other_sections
from tools.render_dashboard import (
    AIRING_REMINDER,
    OUTDOOR_TEMPERATURE,
    WINDOW_REMINDER,
    DashboardError,
    build_dashboard,
    check_dashboard,
    parse_home,
    render,
    render_file,
)

GOLDEN = Path(__file__).parent / "golden"
# The golden home of this feature stands beside the others, not among them: several tests of other
# features read every home of ``golden`` and assert that it is without their blocks.
AIRING = Path(__file__).parent / "golden_airing"
TILE = {"type": "tile", "entity": AIRING_REMINDER, "name": {"type": "entity"}}
WINDOW_TILE = {"type": "tile", "entity": WINDOW_REMINDER, "name": {"type": "entity"}}
WITHOUT = sorted(path.name for path in GOLDEN.iterdir() if (path / "dashboard.yaml").is_file())


def _data(home: str) -> dict[str, Any]:
    folder = AIRING if home == "airing" else GOLDEN / home
    data: dict[str, Any] = yaml.safe_load((folder / "heating.yaml").read_text())
    return data


def _cards(data: dict[str, Any]) -> list[dict[str, Any]]:
    return home_cards(build_dashboard(parse_home(data)))


@pytest.mark.parametrize("home", WITHOUT)
def test_no_other_golden_home_has_the_switch(home: str) -> None:
    assert "airing_reminder" not in _data(home)
    assert AIRING_REMINDER not in (GOLDEN / home / "dashboard.yaml").read_text(encoding="utf-8")


def test_the_golden_home_renders_as_reviewed_byte_for_byte() -> None:
    actual = render_file(AIRING / "heating.yaml")
    golden = AIRING / "dashboard.yaml"
    if os.environ.get("UPDATE_GOLDEN"):
        golden.write_text(actual, encoding="utf-8")
    assert actual == golden.read_text(encoding="utf-8")


def test_the_golden_home_has_it_once_after_the_window_reminders_switch() -> None:
    text = render_file(AIRING / "heating.yaml")
    assert text.count(AIRING_REMINDER) == 1
    cards = _cards(_data("airing"))
    window = cards.index(WINDOW_TILE)
    assert cards[window + 1] == TILE


@pytest.mark.parametrize("block", [{}, {"time": "07:30", "recipients": []}])
def test_the_block_adds_the_tile_after_the_weather_and_nothing_else(block: dict[str, Any]) -> None:
    data = {**_data("all_optional"), "outdoor_temperature": "weather.cave_outdoor"}
    before = build_dashboard(parse_home(data))
    dashboard = build_dashboard(parse_home({**data, "airing_reminder": block}))

    cards, base = home_cards(dashboard), home_cards(before)
    weather = [card.get("entity") for card in cards].index(OUTDOOR_TEMPERATURE)
    assert cards[weather + 1] == TILE
    assert cards[: weather + 1] == base[: weather + 1]
    assert cards[weather + 2 :] == base[weather + 1 :]
    assert other_sections(dashboard) == other_sections(before)
    assert [v for v in dashboard["views"] if v["path"] not in ("rooms", "more")] == [
        v for v in before["views"] if v["path"] not in ("rooms", "more")
    ]
    assert check_dashboard(dashboard) == []


def test_with_both_reminders_the_windows_comes_first_and_both_tiles_have_one_card_type() -> None:
    data = {**_data("all_optional"), "window_reminder": {}, "airing_reminder": {}}
    cards = _cards(data)
    window = cards.index(WINDOW_TILE)
    assert cards[window + 1] == TILE
    assert set(TILE) == set(WINDOW_TILE), "the same card"


def test_a_null_block_is_no_block() -> None:
    data = _data("one_room")
    assert render(build_dashboard(parse_home({**data, "airing_reminder": None}))) == render(
        build_dashboard(parse_home(data))
    )


def test_a_block_that_is_not_a_mapping_is_refused_with_one_line() -> None:
    with pytest.raises(DashboardError, match=r"^airing_reminder: expected a mapping"):
        parse_home({**_data("one_room"), "airing_reminder": True})
