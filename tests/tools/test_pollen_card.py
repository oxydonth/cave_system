"""The pollen cards on the generated dashboards (concept sections 6 and 22.7). What their
templates say is tested in ``templates/test_pollen_template.py``."""

from pathlib import Path
from typing import Any

import pytest
import yaml

from tools.render_dashboard import (
    NEON,
    check_dashboard,
    render_file,
    render_wall_file,
)

HOME = Path(__file__).parent / "golden" / "every_feature"
HEATING = HOME / "heating.yaml"
BLOCK = "pollen:\n  region: 124\n  kinds: [ragweed, mugwort]\n  message: true\n"


def dwd(tmp_path: Path, block: str) -> Path:
    path = tmp_path / f"dwd{len(block)}.yaml"
    path.write_text(f"version: 1\n{block}", encoding="utf-8")
    return path


def view(dashboard: dict[str, Any], path: str) -> list[dict[str, Any]]:
    (found,) = (item for item in dashboard["views"] if item["path"] == path)
    return [card for section in found["sections"] for card in section["cards"]]


@pytest.mark.parametrize(("language", "title"), [("en", "Pollen"), ("de", "Pollen")])
def test_the_cards_of_a_home_with_pollen(tmp_path: Path, language: str, title: str) -> None:
    text = render_file(HEATING, dwd=dwd(tmp_path, BLOCK), language=language)
    dashboard = yaml.safe_load(text)
    assert check_dashboard(dashboard) == []

    (card,) = [c for c in view(dashboard, "rooms") if "cave_pollen" in str(c)]
    assert card["show_empty"] is False
    assert card["tap_action"] == {"action": "navigate", "navigation_path": "/cave-heating/more"}
    (heading,) = [c for c in view(dashboard, "more") if c.get("icon") == "mdi:flower-pollen"]
    assert heading == {"type": "heading", "heading": title, "icon": "mdi:flower-pollen"}
    (entry,) = [c for c in view(dashboard, "rooms") if str(c.get("content", "")).startswith("**M")]
    assert "pollen" in entry["content"].lower()
    assert max(map(len, text.splitlines())) <= 120


def test_neither_the_region_nor_a_kind_of_the_file_is_in_it(tmp_path: Path) -> None:
    given = render_file(HEATING, dwd=dwd(tmp_path, BLOCK))
    other = render_file(HEATING, dwd=dwd(tmp_path, "pollen:\n  region: 11\n  kinds: [hazel]\n"))
    assert given == other


def test_without_the_block_there_is_nothing_of_it(tmp_path: Path) -> None:
    without = render_file(HEATING, dwd=dwd(tmp_path, ""))
    assert "cave_pollen" not in without
    assert "pollen" not in without.lower()
    assert "cave_pollen" not in render_file(HEATING)


@pytest.mark.parametrize("language", ["en", "de"])
def test_the_wall_and_the_neon_look_are_the_same_with_the_block(
    tmp_path: Path, language: str
) -> None:
    with_block, without = dwd(tmp_path, BLOCK), dwd(tmp_path, "")
    assert render_wall_file(HEATING, dwd=with_block, language=language) == render_wall_file(
        HEATING, dwd=without, language=language
    )
    assert render_wall_file(
        HEATING, dwd=with_block, language=language, look=NEON
    ) == render_wall_file(HEATING, dwd=without, language=language, look=NEON)
