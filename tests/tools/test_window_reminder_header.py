"""The window-open reminder's switch in the home's section (concept sections 5.10 and 6).

``switch.cave_window_reminder`` is generated only while ``window_reminder`` is in ``heating.yaml``
(a mapping, also an empty one), after the home's tiles and the weather's.
Every golden home is without it and renders as before; ``test_golden.py`` compares all
of them. These tests do not use Home Assistant.
"""

from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.tools.golden_files import golden_dashboard
from tests.tools.parts import home_cards, other_sections
from tools.render_dashboard import (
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
# The golden homes rendered from heating.yaml and costs.yaml alone (the garage's and cooling's
# have their own tests, with their own files).
HOMES = sorted(
    path.name
    for path in GOLDEN.iterdir()
    if (path / "heating.yaml").is_file()
    and not (path / "garage.yaml").is_file()
    and not (path / "cooling.yaml").is_file()
    and not (path / "lamps.yaml").is_file()
    and not (path / "laundry.yaml").is_file()
    and not (path / "plan.yaml").is_file()
)
TILE = {"type": "tile", "entity": WINDOW_REMINDER, "name": {"type": "entity"}}


def _data(home: str) -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load((GOLDEN / home / "heating.yaml").read_text())
    return data


def _home_cards(data: dict[str, Any]) -> list[dict[str, Any]]:
    return home_cards(build_dashboard(parse_home(data)))


@pytest.mark.parametrize("home", HOMES)
def test_no_golden_home_has_the_switch_and_each_renders_as_before(home: str) -> None:
    data = _data(home)
    assert "window_reminder" not in data
    costs = GOLDEN / home / "costs.yaml"
    golden = golden_dashboard(home)
    rendered = render_file(GOLDEN / home / "heating.yaml", costs if costs.is_file() else None)
    assert rendered == golden
    assert WINDOW_REMINDER not in golden


@pytest.mark.parametrize("block", [{}, {"repeats": 1, "other_rooms": []}])
def test_the_block_adds_the_switch_after_the_weather_and_nothing_else(
    block: dict[str, Any],
) -> None:
    data = {**_data("all_optional"), "outdoor_temperature": "weather.cave_outdoor"}
    before = build_dashboard(parse_home(data))
    dashboard = build_dashboard(parse_home({**data, "window_reminder": block}))

    cards = home_cards(dashboard)
    base = home_cards(before)
    weather = [card.get("entity") for card in cards].index(OUTDOOR_TEMPERATURE)
    assert cards[weather + 1] == TILE
    assert cards[: weather + 1] == base[: weather + 1]
    assert cards[weather + 2 :] == base[weather + 1 :]
    assert other_sections(dashboard) == other_sections(before)
    others = [view for view in dashboard["views"] if view["path"] not in ("rooms", "more")]
    assert others == [view for view in before["views"] if view["path"] not in ("rooms", "more")]
    assert check_dashboard(dashboard) == []
    assert render(dashboard).count(WINDOW_REMINDER) == 1


def test_a_null_block_is_no_block() -> None:
    data = _data("one_room")
    assert render(build_dashboard(parse_home({**data, "window_reminder": None}))) == render(
        build_dashboard(parse_home(data))
    )


def test_a_block_that_is_not_a_mapping_is_refused_with_one_line() -> None:
    with pytest.raises(DashboardError, match=r"^window_reminder: expected a mapping"):
        parse_home({**_data("one_room"), "window_reminder": True})
