"""The laundry's card on the generated dashboard (concept sections 6 and 17).

Golden files in ``tests/tools/golden/laundry/``: ``heating.yaml`` and ``laundry.yaml`` are the
input, ``dashboard.yaml`` the expected output. Rewrite them after a deliberate change with
``UPDATE_GOLDEN=1 uv run pytest tests/tools/test_laundry_card.py`` and review the diff.
These tests do not use Home Assistant.
"""

import os
from pathlib import Path
from typing import Any

import pytest
import yaml

from tools.render_dashboard import DashboardError, check_dashboard, main, render_file

GOLDEN = Path(__file__).parent / "golden"
HOME = GOLDEN / "laundry"


def build() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(
        render_file(HOME / "heating.yaml", laundry=HOME / "laundry.yaml")
    )
    return data


def laundry_cards(dashboard: dict[str, Any]) -> list[dict[str, Any]]:
    (more,) = (view for view in dashboard["views"] if view["path"] == "more")
    for section in more["sections"]:
        if section["cards"][0].get("heading") == "Laundry":
            cards: list[dict[str, Any]] = section["cards"]
            return cards
    return []


def test_output_matches_the_golden_file() -> None:
    actual = render_file(HOME / "heating.yaml", laundry=HOME / "laundry.yaml")
    golden = HOME / "dashboard.yaml"
    if os.environ.get("UPDATE_GOLDEN"):
        golden.write_text(actual, encoding="utf-8")
    assert actual == golden.read_text(encoding="utf-8")


def test_without_laundry_there_is_no_card() -> None:
    """A home without laundry.yaml, as the owner's is, gets exactly the dashboard it had."""
    without = render_file(HOME / "heating.yaml")
    assert laundry_cards(yaml.safe_load(without)) == []
    assert "cave_laundry" not in without
    assert without == render_file(GOLDEN / "garage_barrier" / "heating.yaml")


def test_the_card_shows_each_machine_its_state_since_when_and_emptied() -> None:
    dashboard = build()
    assert check_dashboard(dashboard) == []
    cards = laundry_cards(dashboard)
    heading, *rest, text = cards
    assert heading["badges"] == [
        {"type": "entity", "entity": f"binary_sensor.cave_laundry_{m}_problem", "show_state": True}
        for m in ("washing_machine", "keller")
    ]
    tiles = [card for card in rest if card["type"] == "tile"]
    assert [tile["entity"] for tile in tiles] == [
        "sensor.cave_laundry_washing_machine",
        "button.cave_laundry_washing_machine_emptied",
        "sensor.cave_laundry_keller",
        "button.cave_laundry_keller_emptied",
    ]
    assert tiles[0]["name"] == "Waschmaschine"
    assert tiles[2]["icon"] == "mdi:tumble-dryer"
    assert tiles[1]["tap_action"] == {
        "action": "perform-action",
        "perform_action": "button.press",
        "target": {"entity_id": "button.cave_laundry_washing_machine_emptied"},
    }
    assert "- **Waschmaschine**:" in text["content"]
    assert "timestamp_custom('%H:%M')" in text["content"]
    # On "More" after the home's controls, the last before the 24-hour graph.
    (more,) = (view for view in dashboard["views"] if view["path"] == "more")
    sections = more["sections"]
    assert sections.index(next(s for s in sections if s["cards"] == cards)) == len(sections) - 2


def test_a_file_the_generator_cannot_use_fails_cleanly(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bad = tmp_path / "laundry.yaml"
    bad.write_text("version: 1\nmachines:\n  - id: Bad\n", encoding="utf-8")
    with pytest.raises(DashboardError, match="lower-case ASCII slug"):
        render_file(HOME / "heating.yaml", laundry=bad)
    out = tmp_path / "dashboard.yaml"
    code = main([str(HOME / "heating.yaml"), str(out), "--laundry", str(bad)])
    assert code == 1
    assert not out.exists()
    assert "render_dashboard:" in capsys.readouterr().err
    assert (
        main([str(HOME / "heating.yaml"), str(out), "--laundry", str(HOME / "laundry.yaml")]) == 0
    )
    assert "sensor.cave_laundry_keller" in out.read_text(encoding="utf-8")
