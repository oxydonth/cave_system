"""Which parts of the system send a message to the TV (concept section 23.2, rule F14): the list
is closed, so a new caller of ``script.cave_notify`` or a new ``tv`` is seen here. An integration
with a ``telling.py`` (work package 119) calls the script through that module alone: the module
names the script, and the integration counts as a caller by its use of the module.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

# Every file that names script.cave_notify or uses the module that does.
CALLERS = {
    "custom_components/cave_batteries/runtime.py",
    "custom_components/cave_batteries/telling.py",
    "custom_components/cave_bins/runtime.py",
    "custom_components/cave_bins/telling.py",
    "custom_components/cave_cooling/logic.py",
    "custom_components/cave_cooling/runtime.py",
    "custom_components/cave_cooling/telling.py",
    "custom_components/cave_costs/runtime.py",
    "custom_components/cave_dwd/runtime.py",
    "custom_components/cave_dwd/telling.py",
    "custom_components/cave_garage/const.py",
    "custom_components/cave_garage/logic.py",
    "custom_components/cave_garage/runtime.py",
    "custom_components/cave_heating/airing.py",
    "custom_components/cave_heating/holiday.py",
    "custom_components/cave_heating/mould.py",
    "custom_components/cave_heating/runtime.py",
    "custom_components/cave_heating/summer.py",
    "custom_components/cave_heating/telling.py",
    "custom_components/cave_heating/window_guess.py",
    "custom_components/cave_heating/window_reminder.py",
    "custom_components/cave_laundry/runtime.py",
    "custom_components/cave_laundry/telling.py",
    "homeassistant/packages/cave_notifications.yaml",
    "tools/cameras.py",
    "tools/tv.py",
}
# The files that set it, and how often: the laundry (done or stopped, or a short run, once per
# message), the bins of the next day, a window (W3, W4, W16), the heating's two places that pass it
# on and each telling.py's one, and a weather warning of level 3 or 4 (U8).
SETS = {
    "custom_components/cave_batteries/telling.py": 1,
    "custom_components/cave_bins/runtime.py": 1,
    "custom_components/cave_bins/telling.py": 1,
    "custom_components/cave_cooling/telling.py": 1,
    "custom_components/cave_dwd/runtime.py": 1,
    "custom_components/cave_dwd/telling.py": 1,
    "custom_components/cave_heating/runtime.py": 2,
    "custom_components/cave_heating/telling.py": 1,
    "custom_components/cave_heating/window_guess.py": 1,
    "custom_components/cave_heating/window_reminder.py": 2,
    "custom_components/cave_laundry/logic.py": 2,
    "custom_components/cave_laundry/runtime.py": 1,
    "custom_components/cave_laundry/telling.py": 1,
    # Not a caller: the generator's `Loaded(tv=...)`, the applied tv.yaml.
    "tools/render_dashboard.py": 1,
}
NAMES = re.compile(
    r"cave_notify\b|NOTIFY_SCRIPT|script\.cave_notify(?!_)"
    r"|from \.telling import|from \. import (?:\([^)]*|[^(\n]*)\btelling\b"
)
SET = re.compile(r"""\btv=(?!False)\w|\["tv"\] = True|"tv": True\}|\btv: true$""", re.MULTILINE)


def _sources() -> dict[str, str]:
    paths = [
        path
        for folder in ("custom_components", "homeassistant", "tools")
        for path in (ROOT / folder).rglob("*")
        if path.suffix in (".py", ".yaml") and "golden" not in str(path)
    ]
    return {path.relative_to(ROOT).as_posix(): path.read_text(encoding="utf-8") for path in paths}


def test_the_callers_of_the_script_are_the_known_ones() -> None:
    assert {name for name, text in _sources().items() if NAMES.search(text)} == CALLERS


def test_only_the_known_places_ask_for_the_tv() -> None:
    # tools/tv.py names `tv: true` as the event's filter, not as a caller.
    found = {
        name: len(SET.findall(text))
        for name, text in _sources().items()
        if name != "tools/tv.py" and SET.search(text)
    }

    assert found == SETS


@pytest.mark.parametrize(
    "line",
    [
        "from .telling import Note, send",
        "from . import telling",
        "from . import language, telling",
        "from . import (\n    language,\n    telling,\n)",
    ],
)
def test_each_way_to_import_the_module_is_seen(line: str) -> None:
    assert NAMES.search(line)
