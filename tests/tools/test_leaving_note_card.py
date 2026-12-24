"""The switch of the note at leaving on the generated dashboard (concept sections 5.18 and 6).

``switch.cave_leaving_note`` is generated only while ``leaving_note`` is in ``heating.yaml``, on
"More" beside the other reminders' switches, and nowhere on the wall."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from tools.render_dashboard import (
    LEAVING_NOTE,
    DashboardError,
    build_dashboard,
    parse_home,
    render,
    wall_dashboard,
)

HOME = Path(__file__).parent / "golden_dry_air"


def _data() -> dict[str, Any]:
    data = yaml.safe_load((HOME / "heating.yaml").read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    assert "leaving_note" not in data
    return data


def test_the_switch_comes_with_the_block_once_on_more_and_nothing_else_changes() -> None:
    without = build_dashboard(parse_home(_data()))
    with_it = build_dashboard(parse_home({**_data(), "leaving_note": {}}))

    assert LEAVING_NOTE not in render(without)
    assert render(with_it).count(LEAVING_NOTE) == 1
    changed = [
        (old.get("path"), old != new)
        for old, new in zip(without["views"], with_it["views"], strict=True)
    ]
    assert [path for path, differs in changed if differs] == ["more"]


def test_the_wall_has_none_of_it() -> None:
    home = parse_home({**_data(), "leaving_note": {}})
    assert LEAVING_NOTE not in render(wall_dashboard(home))


def test_a_block_that_is_no_mapping_is_refused() -> None:
    with pytest.raises(DashboardError, match=r"^leaving_note: expected a mapping"):
        parse_home({**_data(), "leaving_note": True})
