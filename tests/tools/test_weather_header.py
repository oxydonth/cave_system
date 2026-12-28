"""The outdoor temperature and the season in the home's section (concept sections 5.7 and 6).

Each is generated only while its key is in ``heating.yaml``: ``outdoor_temperature`` gives the tile
of ``sensor.cave_outdoor_temperature``, ``summer`` (a mapping, also an empty one) the tile of
``sensor.cave_season`` and a text with since when and whether a hand change holds. The golden home
``weather`` has both; its template is rendered in ``templates/test_season_template.py``.
These tests do not use Home Assistant.
"""

import copy
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.tools.golden_files import golden_dashboard
from tests.tools.parts import home_cards, other_sections
from tools import dashboard_texts
from tools.render_dashboard import (
    OUTDOOR_TEMPERATURE,
    SEASON,
    build_dashboard,
    check_dashboard,
    main,
    parse_home,
    render,
    render_file,
    season_template,
)

GOLDEN = Path(__file__).parent / "golden"
# Every golden home that has neither key: what each gets today.
WITHOUT = ["no_rooms", "one_room", "all_optional", "demo_home", "costs"]
OWN_NAME = {"type": "entity"}
BASE_HOME = ["number.cave_away_temperature"]

GRAPH_TITLE = dashboard_texts.text("graph_title", "en")


def _data(home: str) -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load((GOLDEN / home / "heating.yaml").read_text())
    return data


def _without_outdoor(sections: list[dict[str, Any]], *, outdoor: bool) -> list[dict[str, Any]]:
    """The sections without the outdoor temperature's line in the 24-hour graph on "More"
    (``test_glance.py``), the one other place it adds itself to: only its last entity, the
    outdoor one, which must be there exactly when ``outdoor`` is configured."""
    copied: list[dict[str, Any]] = copy.deepcopy(sections)
    found = 0
    for section in copied:
        for card in section["cards"]:
            if card.get("type") == "history-graph" and card.get("title") == GRAPH_TITLE:
                if outdoor:
                    assert card["entities"].pop() == OUTDOOR_TEMPERATURE
                found += 1
    assert found == 1
    return copied


def _home_cards(data: dict[str, Any]) -> list[dict[str, Any]]:
    return home_cards(build_dashboard(parse_home(data)))


@pytest.mark.parametrize("home", WITHOUT)
def test_a_home_without_either_key_gets_the_dashboard_it_got_before(
    home: str, tmp_path: Path
) -> None:
    """Byte for byte the reviewed golden file, also with both keys present but empty (null)."""
    data = _data(home)
    assert "outdoor_temperature" not in data
    assert "summer" not in data
    golden = golden_dashboard(home)
    costs = GOLDEN / home / "costs.yaml"
    source = tmp_path / "heating.yaml"
    source.write_text(
        yaml.safe_dump({**data, "outdoor_temperature": None, "summer": None}), encoding="utf-8"
    )

    without = render_file(GOLDEN / home / "heating.yaml", costs if costs.is_file() else None)
    with_nulls = render_file(source, costs if costs.is_file() else None)

    assert without == golden
    assert with_nulls == golden
    assert OUTDOOR_TEMPERATURE not in golden
    assert SEASON not in golden


@pytest.mark.parametrize(
    ("keys", "expected"),
    [
        ({}, []),
        ({"outdoor_temperature": "weather.cave_outdoor"}, [("tile", OUTDOOR_TEMPERATURE)]),
        ({"summer": {}}, [("tile", SEASON), ("markdown", None)]),
        (
            {"outdoor_temperature": "sensor.balkon_temperature", "summer": {"summer_days": 3}},
            [("tile", OUTDOOR_TEMPERATURE), ("tile", SEASON), ("markdown", None)],
        ),
    ],
    ids=["neither", "only_outdoor", "only_summer", "both"],
)
def test_each_key_adds_its_own_cards_and_nothing_else(
    keys: dict[str, Any], expected: list[tuple[str, str | None]]
) -> None:
    """After the away temperature; the rest of the dashboard unchanged."""
    data = {**_data("all_optional"), **keys}
    base = build_dashboard(parse_home(_data("all_optional")))
    dashboard = build_dashboard(parse_home(data))

    cards = home_cards(dashboard)
    assert cards[0]["heading"] == "Home"
    assert [card["entity"] for card in cards[1:2]] == BASE_HOME
    added = cards[2 : 2 + len(expected)]
    assert [(card["type"], card.get("entity")) for card in added] == expected
    assert cards[2 + len(expected) :] == home_cards(base)[2:]
    for card in added:
        if card["type"] == "tile":
            assert card == {"type": "tile", "entity": card["entity"], "name": OWN_NAME}
        else:
            assert card == {"type": "markdown", "content": season_template(), "entity_id": [SEASON]}
    outdoor = "outdoor_temperature" in keys
    assert _without_outdoor(other_sections(dashboard), outdoor=outdoor) == other_sections(base)
    assert _others(dashboard) == _others(base)
    assert check_dashboard(dashboard) == []
    text = render(dashboard)
    assert (OUTDOOR_TEMPERATURE in text) is ("outdoor_temperature" in keys)
    assert (SEASON in text) is ("summer" in keys)


def _others(dashboard: dict[str, Any]) -> list[dict[str, Any]]:
    """The views but the start view and "More"."""
    return [view for view in dashboard["views"] if view["path"] not in ("rooms", "more")]


def test_the_source_of_the_outdoor_temperature_is_not_shown() -> None:
    """The tile shows the heating's own sensor, whether the source is a weather entity or a
    sensor, so the dashboard does not change when Met.no is replaced by a sensor at home."""
    data = _data("one_room")
    weather = render(build_dashboard(parse_home({**data, "outdoor_temperature": "weather.x"})))
    sensor = render(build_dashboard(parse_home({**data, "outdoor_temperature": "sensor.y"})))

    assert weather == sensor
    assert "weather.x" not in weather


def test_the_golden_home_with_both_keys() -> None:
    dashboard = yaml.safe_load(render_file(GOLDEN / "weather" / "heating.yaml"))

    cards = home_cards(dashboard)
    assert [card.get("entity") for card in cards[1:]] == [
        *BASE_HOME,
        OUTDOOR_TEMPERATURE,
        SEASON,
        None,
    ]
    assert cards[4]["content"] == season_template()


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("outdoor_temperature: 5\n", "outdoor_temperature: 5 is not an entity ID"),
        (
            "outdoor_temperature: [weather.cave_outdoor]\n",
            r"outdoor_temperature: \['weather.cave_outdoor'\] is not an entity ID",
        ),
        ("outdoor_temperature: Weather.Outdoor\n", "outdoor_temperature: 'Weather.Outdoor'"),
        ("summer: true\n", "summer: expected a mapping"),
        ("summer: [16, 14]\n", "summer: expected a mapping"),
    ],
)
def test_a_wrong_type_is_refused_naming_the_key(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str, message: str
) -> None:
    path = tmp_path / "heating.yaml"
    path.write_text("version: 1\n" + text, encoding="utf-8")
    output = tmp_path / "dashboard.yaml"

    status = main([str(path), str(output)])

    error = capsys.readouterr().err
    assert status == 1
    assert error.startswith(f"render_dashboard: {path}: ")
    assert error.count("\n") == 1
    assert re.search(message, error)
    assert not output.exists()
