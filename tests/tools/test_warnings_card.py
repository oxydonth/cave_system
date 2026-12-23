"""The weather warnings' cards on the generated dashboards (concept sections 6 and 22.6). What
their templates say is tested in ``templates/test_warnings_template.py``."""

from pathlib import Path
from typing import Any

import pytest
import yaml

from tools.render_dashboard import (
    DashboardError,
    check_dashboard,
    main,
    render_file,
    render_wall_file,
)

HOME = Path(__file__).parent / "golden" / "every_feature"
HEATING = HOME / "heating.yaml"


@pytest.fixture
def dwd(tmp_path: Path) -> Path:
    path = tmp_path / "dwd.yaml"
    path.write_text("version: 1\n", encoding="utf-8")
    return path


def view(dashboard: dict[str, Any], path: str) -> list[dict[str, Any]]:
    (found,) = (item for item in dashboard["views"] if item["path"] == path)
    return [card for section in found["sections"] for card in section["cards"]]


def test_the_cards_of_a_home_with_warnings(dwd: Path) -> None:
    dashboard = yaml.safe_load(render_file(HEATING, dwd=dwd))
    assert check_dashboard(dashboard) == []

    (card,) = [c for c in view(dashboard, "rooms") if "cave_weather_warnings" in str(c)]
    assert card["show_empty"] is False
    assert card["tap_action"] == {"action": "navigate", "navigation_path": "/cave-heating/more"}
    (heading,) = [c for c in view(dashboard, "more") if c.get("icon") == "mdi:alert"]
    assert heading == {"type": "heading", "heading": "Weather warnings", "icon": "mdi:alert"}
    (entry,) = [
        c for c in view(dashboard, "rooms") if str(c.get("content", "")).startswith("**More")
    ]
    assert "weather warnings" in entry["content"].lower()

    (wall,) = yaml.safe_load(render_wall_file(HEATING, dwd=dwd))["views"][0]["cards"]
    assert wall["warnings"] == {
        "entity": "sensor.cave_weather_warnings",
        "path": "/cave-heating/more",
        "windows": "sensor.cave_open_windows",
    }
    assert {key.split(".")[0] for key, _ in wall["words"]} == {"en"}


def test_a_german_file_holds_german_only(dwd: Path) -> None:
    dashboard = yaml.safe_load(render_file(HEATING, dwd=dwd, language="de"))
    (heading,) = [c for c in view(dashboard, "more") if c.get("icon") == "mdi:alert"]
    assert heading["heading"] == "Wetterwarnungen"
    assert "Weather" not in yaml.safe_dump(view(dashboard, "more")[:4])

    (wall,) = yaml.safe_load(render_wall_file(HEATING, dwd=dwd, language="de"))["views"][0]["cards"]
    words = dict(wall["words"])
    assert wall["language"] == "de"
    assert words["de.storm"] == "Sturm"
    assert {key.split(".")[0] for key in words} == {"de"}


def test_a_home_without_dwd_yaml_has_no_card_and_no_chip() -> None:
    assert "cave_weather_warnings" not in render_file(HEATING)
    assert "weather warnings" not in render_file(HEATING).lower()
    assert "Wetterwarnungen" not in render_file(HEATING, language="de")
    assert "cave_weather_warnings" not in render_wall_file(HEATING)


def test_the_lines_stay_short(dwd: Path) -> None:
    for text in (render_file(HEATING, dwd=dwd), render_wall_file(HEATING, dwd=dwd)):
        assert max(map(len, text.splitlines())) <= 120


@pytest.mark.parametrize("content", ["version: 2\n", "- a\n", "{\n"])
def test_a_file_that_cannot_be_used_stops_the_generator(tmp_path: Path, content: str) -> None:
    path = tmp_path / "dwd.yaml"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(DashboardError):
        render_file(HEATING, dwd=path)


def test_the_command_takes_the_option(tmp_path: Path, dwd: Path) -> None:
    out = tmp_path / "heating.yaml.out"
    assert main([str(HEATING), str(out), "--dwd", str(dwd)]) == 0
    assert "cave_weather_warnings" in out.read_text()
    assert "cave_weather_warnings" in (tmp_path / "wall.yaml").read_text()
