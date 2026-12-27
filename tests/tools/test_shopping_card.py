"""The shopping list on the generated dashboards (concept sections 6 and 24).

Golden files in ``tests/tools/golden_household/``. Rewrite them after a deliberate change with
``UPDATE_GOLDEN=1 uv run pytest tests/tools/test_shopping_card.py`` and review the diff. The
templates are rendered by Home Assistant's own engine. Invented home.
"""

import os
from functools import partial
from pathlib import Path
from typing import Any

import pytest
import yaml
from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import Template

from tools import household as household_file
from tools.render_dashboard import (
    NEON,
    DashboardError,
    check_dashboard,
    main,
    render_file,
    render_wall_file,
    shopping_template,
    speaking,
)

HOME = Path(__file__).parent / "golden_household"
HEATING, HOUSEHOLD = HOME / "heating.yaml", HOME / "household.yaml"
LIST = "todo.shopping_list"


def view(dashboard: dict[str, Any], path: str) -> list[dict[str, Any]]:
    (found,) = (item for item in dashboard["views"] if item["path"] == path)
    return [card for section in found["sections"] for card in section["cards"]]


def wall(household: Path | None) -> dict[str, Any]:
    text = render_wall_file(HEATING, household=household)
    found: dict[str, Any] = yaml.safe_load(text)["views"][0]["cards"][0]
    return found


def written(folder: Path, text: str) -> Path:
    path = folder / "household.yaml"
    path.write_text(text, encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("name", "render"),
    [
        ("dashboard.yaml", render_file),
        ("wall.yaml", render_wall_file),
        ("neon.yaml", partial(render_wall_file, look=NEON)),
    ],
)
def test_output_matches_the_golden_file(name: str, render: Any) -> None:
    actual = render(HEATING, household=HOUSEHOLD)
    golden = HOME / name
    if os.environ.get("UPDATE_GOLDEN"):
        golden.write_text(actual, encoding="utf-8")
    assert actual == golden.read_text(encoding="utf-8")


def test_the_cards_of_a_home_with_a_list() -> None:
    dashboard = yaml.safe_load(render_file(HEATING, household=HOUSEHOLD))
    assert check_dashboard(dashboard) == []
    (tile,) = [c for c in view(dashboard, "rooms") if LIST in str(c)]
    assert tile["tap_action"] == {
        "action": "navigate",
        "navigation_path": "/cave-heating/shopping",
    }
    assert view(dashboard, "shopping") == [
        {"type": "todo-list", "entity": LIST, "grid_options": {"columns": "full"}}
    ]
    (page,) = (item for item in dashboard["views"] if item["path"] == "shopping")
    # A subview without a back_path: back leads to where the tap came from, the wall too.
    assert page["subview"] is True
    assert "back_path" not in page


def test_the_wall_has_a_number_and_a_way_and_nothing_to_call() -> None:
    card = wall(HOUSEHOLD)
    assert card["shopping"] == {"entity": LIST, "path": "/cave-heating/shopping"}
    words = dict(card["words"])
    assert words["en.shopBuy"] == "to buy"
    assert LIST not in str({k: v for k, v in card.items() if k != "shopping"})


def test_the_wall_without_the_number(tmp_path: Path) -> None:
    off = written(tmp_path, f"version: 1\nshopping: {LIST}\nshopping_on_wall: false\n")
    assert wall(off) == wall(None)
    # The dashboard keeps the tile and the page.
    assert "/cave-heating/shopping" not in render_wall_file(HEATING, household=off)
    assert LIST in render_file(HEATING, household=off)


def test_a_home_without_the_file_has_none_of_it() -> None:
    looks = render_wall_file(HEATING), render_wall_file(HEATING, look=NEON)
    for text in (render_file(HEATING), *looks):
        assert "todo" not in text
        assert "shopping" not in text.lower()


@pytest.mark.parametrize(
    ("state", "english", "german"),
    [
        ("0", "Nothing to buy", "Nichts offen"),
        ("1", "1 to buy", "1 offen"),
        ("5", "5 to buy", "5 offen"),
        ("unavailable", "List not reachable.", "Liste nicht erreichbar."),
        ("unknown", "List not reachable.", "Liste nicht erreichbar."),
        (None, "List not reachable.", "Liste nicht erreichbar."),
    ],
)
async def test_the_tile_says_the_number(
    hass: HomeAssistant, state: str | None, english: str, german: str
) -> None:
    for language, expected in (("en", english), ("de", german)):
        with speaking(language):
            source = shopping_template(LIST)
        if state is not None:
            # Only the ticked entries: the state counts the open ones, so it is 0.
            hass.states.async_set(LIST, state)
        said = str(Template(source, hass).async_render(parse_result=False))
        assert expected in said
        assert "Shopping list" in said or "Einkaufsliste" in said


def test_the_tile_reads_the_number_and_never_an_entry() -> None:
    source = shopping_template(LIST)
    assert "state_attr" not in source
    assert "attributes" not in source
    assert source.count(LIST) == 1


@pytest.mark.parametrize(
    ("text", "field"),
    [
        ("version: 1\n", "shopping"),
        ("version: 1\nshopping: sensor.list\n", "shopping"),
        ("version: 1\nshopping: todo.big list\n", "shopping"),
        (f"version: 1\nshopping: {LIST}\nshopping_on_wall: 'yes'\n", "shopping_on_wall"),
        (f"version: 1\nshopping: {LIST}\nshopping_on_dashboard: true\n", "shopping_on_dashboard"),
        (f"version: 2\nshopping: {LIST}\n", "version"),
        (f"shopping: {LIST}\n", "version"),
    ],
)
def test_the_validator_names_the_field(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str, field: str
) -> None:
    path = written(tmp_path, text)
    assert household_file.main([str(path), "--heating", str(HEATING)]) == 1
    error = capsys.readouterr().err
    assert f'"{field}"' in error
    with pytest.raises(DashboardError):
        render_file(HEATING, household=path)


@pytest.mark.parametrize("text", ["", "- a\n", "version: [\n"])
def test_an_unreadable_file_is_refused(tmp_path: Path, text: str) -> None:
    assert household_file.main([str(written(tmp_path, text)), "--heating", str(HEATING)]) == 1


def test_the_validator_accepts_the_file(capsys: pytest.CaptureFixture[str]) -> None:
    assert household_file.main([str(HOUSEHOLD), "--heating", str(HEATING)]) == 0
    assert "is valid" in capsys.readouterr().out
    assert household_file.main([]) == 2


def test_the_command_line_takes_the_file(tmp_path: Path) -> None:
    output = tmp_path / "heating.yaml"
    assert main([str(HEATING), str(output), "--household", str(HOUSEHOLD)]) == 0
    assert output.read_text(encoding="utf-8") == render_file(HEATING, household=HOUSEHOLD)
    for name in ("wall.yaml", "neon.yaml"):
        assert "shopping:" in (tmp_path / name).read_text(encoding="utf-8")
