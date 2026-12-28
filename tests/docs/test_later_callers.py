"""Which messages can wait for the daily summary (concept section 6, work package 100): the list
is closed, so a new ``later`` is seen here, and none of them is also for the TV.
"""

from __future__ import annotations

import importlib
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]

# The Python files that mark a message, and how often: batteries soon, the bins' dates, care
# (the cooling's and the laundry's: the field and its one caller, and the runtime that passes it
# on), the heating's pre-heat, weekly summary, dry air and radiator check, and the costs' one
# request for the readings. telling.py passes the mark on to the script.
SETS = {
    "custom_components/cave_batteries/runtime.py": 1,
    "custom_components/cave_batteries/telling.py": 1,
    "custom_components/cave_bins/runtime.py": 1,
    "custom_components/cave_bins/telling.py": 1,
    "custom_components/cave_cooling/runtime.py": 2,
    "custom_components/cave_cooling/telling.py": 1,
    "custom_components/cave_costs/runtime.py": 1,
    "custom_components/cave_dwd/telling.py": 1,
    "custom_components/cave_heating/builtin_features.py": 3,
    "custom_components/cave_heating/room_features.py": 1,
    "custom_components/cave_heating/runtime.py": 1,
    "custom_components/cave_laundry/runtime.py": 2,
    "custom_components/cave_laundry/telling.py": 1,
    # `cave backup` and an installed `cave update`, and the one place that puts the field on.
    "ops/cave_ops/commands/backup.py": 1,
    "ops/cave_ops/commands/update.py": 1,
    "ops/cave_ops/notify.py": 1,
}
SET = re.compile(r"""\blater=(?!False\b|later\b)\w|\["later"\] = True|"later": True\b""")
# The YAML places with a `later`, by file and the action or event whose data holds it: the
# package's "Low battery" (and the rest of its automation's one call), and the copy's automation
# handing it on to cave_push. The script's own event, which passes its field on, is not one.
YAML_SETS = [
    ("homeassistant/packages/cave_notifications.yaml", "cave_push.send"),
    ("homeassistant/packages/cave_notifications.yaml", "script.cave_notify"),
]
PASSES_ON = "{{ later is defined and later is sameas true }}"


class Loader(yaml.SafeLoader):
    """Home Assistant's tags read as empty: only the structure matters here."""


Loader.add_multi_constructor("!", lambda loader, suffix, node: None)


def marks(node: Any) -> Iterator[str]:
    """The actions and events whose data names `later`, as a key or inside a template."""
    if isinstance(node, dict):
        name = node.get("action") or node.get("service") or node.get("event")
        for key in ("data", "event_data", "data_template"):
            data = node.get(key)
            if isinstance(data, dict) and "later" in data:
                if data["later"] != PASSES_ON:
                    yield str(name)
            elif isinstance(data, str) and re.search(r"\blater\b", data):
                yield "cave_push.send" if "cave_push.send" in str(name) else str(name)
        for value in node.values():
            yield from marks(value)
    elif isinstance(node, list):
        for value in node:
            yield from marks(value)


def yaml_marks(source: str) -> list[str]:
    return list(marks(yaml.load(source, Loader=Loader)))  # noqa: S506


# The tables with a sentence of a message that can wait, and its keys.
TEXTS = {
    "cave_batteries": ("title", "soon", "message", "item_*", "buy", "piece"),
    "cave_bins": ("title", "running_out", "unknown", "unknown_more", "and"),
    "cave_cooling": ("care",),
    "cave_costs": ("title_due", "due_together", "enter_value"),
    "cave_laundry": ("care",),
    "cave_heating": (
        "preheat_*",
        "no_heat*",
        "summary_*",
        "week_before",
        "dry_*",
        "radiator_message",
        "radiator_slow*",
        "radiator_stuck",
        "radiator_feel",
        "radiator_covered",
        "radiator_cold",
        "radiator_or_building",
        "radiator_building",
    ),
}
# A word that would be wrong a day later. "Morgen" alone is also the morning.
A_DAY = re.compile(r"\b(today|tomorrow|tonight|heute)\b|\b(bis|ab|für) morgen\b|^morgen\b", re.I)


def _sources(suffix: str = ".py") -> dict[str, str]:
    return {
        path.relative_to(ROOT).as_posix(): path.read_text(encoding="utf-8")
        for folder in ("custom_components", "homeassistant", "tools", "ops/cave_ops")
        for path in (ROOT / folder).rglob(f"*{suffix}")
        if "golden" not in str(path) and "cave_push" not in str(path)
    }


def test_only_the_known_places_mark_a_message_as_one_that_can_wait() -> None:
    found = {name: len(SET.findall(text)) for name, text in _sources().items() if SET.search(text)}
    assert found == SETS
    in_yaml = [
        (name, mark) for name, text in _sources(".yaml").items() for mark in yaml_marks(text)
    ]
    assert sorted(in_yaml) == YAML_SETS


@pytest.mark.parametrize(
    "added",
    [
        "- event: cave_notify_copy\n  event_data:\n    message: m\n    later: true",
        '- action: script.cave_notify\n  data:\n    later: "{{ true }}"',
        '- action: script.cave_notify\n  data: "{{ dict(message=1, later=true) }}"',
        "- choose:\n    - sequence:\n        - service: script.x\n          data: {later: false}",
    ],
)
def test_such_a_mark_in_yaml_is_seen(added: str) -> None:
    assert yaml_marks(added)


def test_no_marked_call_is_also_for_the_tv() -> None:
    """Within the marked statements: ``later`` and ``tv`` never stand in one call or one data."""
    both = re.compile(r"later[^\n]*\btv\b|\btv\b[^\n]*later=True|\"tv\": True[^}]*\"later\"")
    assert both.search("x(later=True, tv=True)")
    assert not [name for name, text in _sources().items() if both.search(text)]
    package = _sources(".yaml")["homeassistant/packages/cave_notifications.yaml"]
    marked = package.split("later: >-", 1)[1].split("\n          - if:", 1)[0]
    assert "tv" not in marked


@pytest.mark.parametrize("name", TEXTS)
def test_no_text_of_a_message_that_can_wait_says_today_or_tomorrow(name: str) -> None:
    table = importlib.import_module(f"custom_components.{name}.texts").TEXTS
    keys = [
        key
        for key in table
        if any(
            key.startswith(wanted[:-1]) if wanted.endswith("*") else key == wanted
            for wanted in TEXTS[name]
        )
    ]
    assert keys
    said = {(key, text) for key in keys for text in table[key].values() if A_DAY.search(text)}
    assert not said


def test_such_a_word_is_seen() -> None:
    for text in ("The bins today.", "Morgen: Papier.", "Heute kommt sie.", "bis morgen"):
        assert A_DAY.search(text)
