"""The "Dry air" hint's switch in the home's section (concept sections 5.17 and 6).

``switch.cave_dry_air`` is generated only while ``dry_air`` is in ``heating.yaml``, after the
other reminders' switches and with their card. No Home Assistant.
"""

from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.tools.golden_files import DASHBOARD_HOMES, folder, golden_dashboard
from tests.tools.parts import home_cards, other_sections
from tools.render_dashboard import (
    DRY_AIR,
    DashboardError,
    build_dashboard,
    parse_home,
    render,
)

TOOLS = Path(__file__).parent
HOME = TOOLS / "golden_dry_air"
TILE = {"type": "tile", "entity": "switch.cave_dry_air", "name": {"type": "entity"}}
OTHERS = [home for home in DASHBOARD_HOMES if home != "golden_dry_air"]


def _data() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load((HOME / "heating.yaml").read_text())
    return data


def _cards(data: dict[str, Any]) -> list[dict[str, Any]]:
    return home_cards(build_dashboard(parse_home(data)))


def test_the_block_adds_the_tile_after_the_other_reminders_and_nothing_else() -> None:
    data = {**_data(), "airing_reminder": {}, "outdoor_humidity": "sensor.outdoor_humidity"}
    without = {key: value for key, value in data.items() if key != "dry_air"}
    cards, base = _cards(data), _cards(without)
    at = cards.index(TILE)
    assert cards[at - 1]["entity"] == "switch.cave_airing_reminder"
    assert cards[:at] + cards[at + 1 :] == base
    assert set(TILE) == set(cards[at - 1]), "the same card"
    assert other_sections(build_dashboard(parse_home(data))) == other_sections(
        build_dashboard(parse_home(without))
    )


def test_a_null_block_is_no_block() -> None:
    data = _data()
    without = {key: value for key, value in data.items() if key != "dry_air"}
    assert render(build_dashboard(parse_home({**data, "dry_air": None}))) == render(
        build_dashboard(parse_home(without))
    )


@pytest.mark.parametrize("home", OTHERS)
def test_no_other_golden_home_has_the_switch(home: str) -> None:
    assert "dry_air" not in yaml.safe_load((folder(home) / "heating.yaml").read_text())
    assert DRY_AIR not in golden_dashboard(home)


def test_a_block_that_is_not_a_mapping_is_refused_with_one_line() -> None:
    with pytest.raises(DashboardError, match=r"^dry_air: expected a mapping"):
        parse_home({**_data(), "dry_air": True})
