"""The cooling card on the generated dashboard (concept sections 6 and 14.5).

Golden files in ``tests/tools/golden/cooling/``: ``heating.yaml`` and ``cooling.yaml`` are the
input, ``dashboard.yaml`` the expected output. Rewrite it after a deliberate change with
``UPDATE_GOLDEN=1 uv run pytest tests/tools/test_cooling_card.py`` and review the diff.
These tests do not use Home Assistant; ``tests/tools/templates/test_cooling_template.py``
renders the card's template in it.
"""

import os
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.tools.parts import home_section_index, more_view, room_sections, rooms_view
from tools.render_dashboard import (
    DashboardError,
    check_dashboard,
    main,
    render_file,
)

GOLDEN = Path(__file__).parent / "golden"
HOME = GOLDEN / "cooling"


def build(cooling: Path = HOME / "cooling.yaml", **files: Path) -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(
        render_file(HOME / "heating.yaml", cooling=cooling, **files)
    )
    return data


def headings(dashboard: dict[str, Any]) -> list[str]:
    """The headings of "More" from the home's section on (not the graph, which has none), then
    those of the rooms' pages."""
    sections = more_view(dashboard)["sections"][home_section_index(dashboard) :]
    return [
        section["cards"][0]["heading"]
        for section in [*sections, *room_sections(dashboard)]
        if "heading" in section["cards"][0]
    ]


def cooling_cards(dashboard: dict[str, Any], name: str) -> list[dict[str, Any]]:
    for section in more_view(dashboard)["sections"]:
        if section["cards"][0].get("heading") == f"Cooling: {name}":
            cards: list[dict[str, Any]] = section["cards"]
            return cards
    raise AssertionError(f"no cooling card for {name}")


def test_output_matches_the_golden_file() -> None:
    actual = render_file(HOME / "heating.yaml", cooling=HOME / "cooling.yaml")
    golden = HOME / "dashboard.yaml"
    if os.environ.get("UPDATE_GOLDEN"):
        golden.write_text(actual, encoding="utf-8")
    assert actual == golden.read_text(encoding="utf-8")


def test_the_card_passes_the_allow_list() -> None:
    assert check_dashboard(build()) == []


def test_no_card_without_a_cooled_room(tmp_path: Path) -> None:
    without = render_file(HOME / "heating.yaml")
    assert "cave_cooling" not in without
    empty = tmp_path / "cooling.yaml"
    empty.write_text("version: 1\nrooms: []\n")
    # A file without rooms gives exactly the heating's dashboard.
    assert render_file(HOME / "heating.yaml", cooling=empty) == without


def test_a_card_per_cooled_room_in_the_files_order_after_the_homes_controls() -> None:
    assert headings(build()) == [
        "Home",
        "Cooling: Schlafzimmer",
        "Cooling: Dachboden",
        "Office",
        "Schlafzimmer",
    ]


def test_the_cards_come_after_the_garage_door() -> None:
    garage = GOLDEN / "garage_no_barrier" / "garage.yaml"
    assert headings(build(garage=garage))[:3] == ["Home", "Garage door", "Cooling: Schlafzimmer"]


def test_the_card_shows_what_concept_section_14_5_names() -> None:
    cards = cooling_cards(build(), "Schlafzimmer")
    heading, thermostat, template, rows = cards
    # The problem sensor, on the heading as the heating's rooms have theirs.
    assert heading["badges"] == [
        {
            "type": "entity",
            "entity": "binary_sensor.cave_cooling_bedroom_problem",
            "show_state": True,
        }
    ]
    # The cooling target, the deciding temperature and the switch that turns the room off.
    assert thermostat["type"] == "thermostat"
    assert thermostat["entity"] == "climate.cave_cooling_bedroom"
    assert {"type": "climate-hvac-modes", "style": "icons"} in thermostat["features"]
    # The deciding temperature's source, whether the unit cools, and the problem's messages.
    content = template["content"]
    assert template["type"] == "markdown"
    for attribute in ("source", "cooling", "unit_target", "override_until", "messages"):
        assert f"'{attribute}'" in content
    # The room's own unit: the template tells its reading from a sensor's.
    assert '"climate.air_conditioner"' in content
    assert '"climate.attic_air_conditioner"' not in content
    # The reason and the resume button, each under its own name.
    assert rows["entities"] == [
        {"entity": "sensor.cave_cooling_bedroom_reason", "name": {"type": "entity"}},
        {"entity": "button.cave_cooling_bedroom_resume", "name": {"type": "entity"}},
    ]


def test_the_heatings_card_of_the_same_room_is_unchanged() -> None:
    heating = yaml.safe_load(render_file(HOME / "heating.yaml"))
    with_cooling = build()
    # The rooms' pages and the other views are the same; "More" only gains the cards, and the
    # start view a line per cooled room, shown while it cools or has a problem, and their words
    # in the entry to "More".
    assert with_cooling["views"][2:] == heating["views"][2:]
    others = [
        section
        for section in more_view(with_cooling)["sections"]
        if not section["cards"][0].get("heading", "").startswith("Cooling: ")
    ]
    assert others == more_view(heating)["sections"]
    start, before = rooms_view(with_cooling)["sections"], rooms_view(heating)["sections"]
    assert start[:-1] == before[:-1]
    lines = [card.get("name") for card in start[-1]["cards"][:-1]]
    assert lines == ["Cooling: Schlafzimmer", "Cooling: Dachboden"]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("version: 2\n", "cooling.yaml version 2 is not supported"),
        ("- a\n", "must be a mapping"),
        ("version: 1\nrooms: {}\n", "`rooms` must be a list"),
        ("version: 1\nrooms:\n  - id: Bad\n    name: x\n    unit: climate.a\n", "slug"),
        ("version: 1\nrooms:\n  - id: a\n    unit: climate.a\n", "name must be"),
        ("version: 1\nrooms:\n  - id: a\n    name: A\n", "unit: None is not an entity ID"),
        (
            "version: 1\nrooms:\n"
            "  - id: a\n    name: A\n    unit: climate.a\n"
            "  - id: a\n    name: B\n    unit: climate.b\n",
            "cooled room id a is used twice",
        ),
        ("version: 1\nrooms: [\n", "not valid YAML"),
    ],
)
def test_a_cooling_file_the_generator_cannot_use_is_refused_in_one_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str, message: str
) -> None:
    cooling = tmp_path / "cooling.yaml"
    cooling.write_text(text)
    output = tmp_path / "dashboard.yaml"
    status = main([str(HOME / "heating.yaml"), str(output), "--cooling", str(cooling)])
    assert status == 1
    err = capsys.readouterr().err
    assert message in err
    assert err.count("\n") == 1
    assert not output.exists()


def test_a_missing_cooling_file_is_refused() -> None:
    with pytest.raises(DashboardError, match="no such file"):
        render_file(HOME / "heating.yaml", cooling=HOME / "missing.yaml")


def test_the_command_line_takes_the_cooling_file(tmp_path: Path) -> None:
    output = tmp_path / "dashboard.yaml"
    arguments = [str(HOME / "heating.yaml"), str(output), "--cooling", str(HOME / "cooling.yaml")]
    assert main(arguments) == 0
    assert output.read_text() == (HOME / "dashboard.yaml").read_text()
