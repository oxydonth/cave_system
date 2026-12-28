"""The holiday's card in the home's section (concept sections 5.11 and 6).

Generated only while ``holiday`` is in ``heating.yaml`` (a mapping, also an empty one), at the end
of the home's section: its heading, the tile of ``sensor.cave_holiday``, the holiday in words and
the rows that set it. Every golden home is without it and renders as before;
``test_golden.py`` compares all of them. These tests do not use Home Assistant; the
text's template is rendered in one in ``templates/test_holiday_template.py``.
"""

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.tools.golden_files import golden_dashboard
from tests.tools.parts import home_cards, other_sections, start_cards
from tools.render_dashboard import (
    HOLIDAY_ROWS,
    HOLIDAY_SENSOR,
    ROOMS_PATH,
    DashboardError,
    build_dashboard,
    check_dashboard,
    parse_home,
    render,
    render_file,
)

GOLDEN = Path(__file__).parent / "golden"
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
ENTITIES = (HOLIDAY_SENSOR, *HOLIDAY_ROWS)


def _data(home: str) -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load((GOLDEN / home / "heating.yaml").read_text())
    return data


@pytest.mark.parametrize("home", HOMES)
def test_no_golden_home_has_the_card_and_each_renders_as_before(home: str) -> None:
    data = _data(home)
    assert "holiday" not in data
    costs = GOLDEN / home / "costs.yaml"
    golden = golden_dashboard(home)
    rendered = render_file(GOLDEN / home / "heating.yaml", costs if costs.is_file() else None)
    assert rendered == golden
    assert not [entity for entity in ENTITIES if entity in golden]


@pytest.mark.parametrize("block", [{}, {"calendar": "calendar.holidays", "title": "Holiday"}])
def test_the_block_adds_the_card_at_the_end_of_the_home_section_and_nothing_else(
    block: dict[str, Any],
) -> None:
    data = _data("all_optional")
    before = build_dashboard(parse_home(data))
    dashboard = build_dashboard(parse_home({**data, "holiday": block}))

    cards = home_cards(dashboard)
    base = home_cards(before)
    assert cards[: len(base)] == base
    heading, tile, text, rows = cards[len(base) :]
    assert heading == {"type": "heading", "heading": "Holiday", "icon": "mdi:bag-suitcase"}
    assert tile == {"type": "tile", "entity": HOLIDAY_SENSOR, "name": {"type": "entity"}}
    assert text["type"] == "markdown"
    assert text["entity_id"] == [HOLIDAY_SENSOR]
    assert rows == {
        "type": "entities",
        "show_header_toggle": False,
        "entities": [{"entity": entity, "name": {"type": "entity"}} for entity in HOLIDAY_ROWS],
    }
    assert HOLIDAY_ROWS == (
        "switch.cave_holiday",
        "datetime.cave_holiday_start",
        "datetime.cave_holiday_end",
        "number.cave_holiday_temperature",
        "switch.cave_holiday_warmup",
        "number.cave_holiday_warmup_lead",
        "button.cave_end_holiday",
    )
    # On our way (work package 109) is also offered in a holiday with somebody home: one condition.
    (way,) = [card for card in start_cards(dashboard) if card.get("name") == "On our way"]
    set_back = way["visibility"][-1]["conditions"]
    assert set_back.pop() == {"condition": "state", "entity": HOLIDAY_SENSOR, "state": "holiday"}
    assert other_sections(dashboard) == other_sections(before)
    # The holiday notification's button opens the start view (concept section 5.11, H7), whose
    # entry to "More" leads to the card.
    assert dashboard["views"][0]["path"] == ROOMS_PATH
    assert dashboard["views"][0] == before["views"][0]
    assert dashboard["views"][2:] == before["views"][2:]
    assert check_dashboard(dashboard) == []
    assert render(dashboard).count("switch.cave_holiday_warmup") == 1


def test_the_text_says_how_a_warmup_ends_with_and_without_presence() -> None:
    """H5: only presence can tell that someone came home."""
    data = _data("all_optional")
    assert data.get("presence")
    with_presence = home_cards(build_dashboard(parse_home({**data, "holiday": {}})))[-2]
    alone = {key: value for key, value in data.items() if key != "presence"}
    without = home_cards(build_dashboard(parse_home({**alone, "holiday": {}})))[-2]
    # A long sentence stands in the template as pieces joined by ``~``.
    said = [re.sub(r"' ~\s+'", "", card["content"]) for card in (with_presence, without)]
    assert "until someone is home, at the latest until " in said[0]
    assert "@" not in with_presence["content"]
    assert "someone is home" not in said[1]
    assert "**Warming up for the return** until ' ~" in said[1]


def test_a_null_block_is_no_block() -> None:
    data = _data("one_room")
    assert render(build_dashboard(parse_home({**data, "holiday": None}))) == render(
        build_dashboard(parse_home(data))
    )


def test_a_block_that_is_not_a_mapping_is_refused_with_one_line() -> None:
    with pytest.raises(DashboardError, match=r"^holiday: expected a mapping"):
        parse_home({**_data("one_room"), "holiday": True})
