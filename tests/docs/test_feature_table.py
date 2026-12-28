"""The table "What each feature touches" of concept section 5.3 against the controller's list of
features (work package 118): each feature has its row, each row is a feature, both in the order in
which the controller asks them, and every rule a cell names is one of section 5.
"""

from __future__ import annotations

import re
from typing import Final
from unittest.mock import MagicMock

import pytest

from custom_components.cave_heating.runtime import HeatingRuntime
from tests.docs import contracts

#: The feature's name in the code (``Feature.name``) and its row.
TITLES: Final = {
    "the outdoor temperature": "Outdoor temperature",
    "the summer mode": "Summer mode",
    "guest mode": "Guest mode",
    "the presence": "Presence",
    "the warm-up on request": "On our way",
    "the days off": "Days off",
    "the radiator check": "Weak radiator check",
    "the pre-heat": "Pre-heat",
    "the insights": "Insights",
    "an optional message": "Note at leaving",
    "the window-open reminder": "Window reminder",
    "the window guess": "Window guess",
    "the holiday mode": "Holiday",
    "the mould guard": "Mould guard",
    "the question about a new phone": "New phone question",
    "the summer hints": "Summer hints",
    "the airing reminder": "Airing reminder",
    "the dry-air hint": "Dry air",
    "the book of days": "Book of days",
    "the sensor correction": "Sensor correction",
}
START: Final = "**What each feature touches.**"
RULE: Final = r"[A-Z]{1,2}\d+[a-z]?"


def concept_text() -> str:
    return (contracts.ROOT / "docs" / "concept.md").read_text(encoding="utf-8")


def features() -> list[str]:
    """The names of the controller's features, in its order."""
    runtime = HeatingRuntime(MagicMock(), MagicMock(), MagicMock(), None, MagicMock())
    return [feature.name for feature in runtime._features]


def table(lines: list[str]) -> list[str]:
    """The rows after ``START``, without the two of the head."""
    start = next(index for index, line in enumerate(lines) if line.startswith(START))
    rows: list[str] = []
    for line in lines[start:]:
        if line.startswith("|"):
            rows.append(line)
        elif rows:
            break
    return rows[2:]


def faults(concept: str, names: list[str]) -> list[str]:
    """What is wrong with the table for a controller with the features ``names``."""
    sections = contracts.sections(concept)
    rows = table(sections["5.3"])
    titles = []
    for row in rows:
        bold = re.match(r"\| \*\*(.+?)\*\* \(5\.\d+\)", row)
        titles.append(bold[1] if bold else row[:40])
    found = [f"{name!r} is not in TITLES" for name in names if name not in TITLES]
    found += [f"{name!r} of TITLES is no feature" for name in TITLES if name not in names]
    expected = [TITLES[name] for name in names if name in TITLES]
    found += [f"no row for {title!r}" for title in expected if title not in titles]
    found += [f"the row {title!r} is no feature" for title in titles if title not in expected]
    if not found and titles != expected:
        found.append(f"the rows are not in the controller's order: {titles}")
    of_heating = [line for key, lines in sections.items() if key.startswith("5.") for line in lines]
    rules = {match[1] for line in of_heating if (match := re.match(rf"\| ({RULE}) \|", line))}
    for title, row in zip(titles, rows, strict=True):
        unknown = sorted(set(re.findall(rf"\b{RULE}\b", row)) - rules)
        found += [f"{title!r} names {rule}, no rule of section 5" for rule in unknown]
    return found


def test_the_table_is_the_controllers_list() -> None:
    assert faults(concept_text(), features()) == []


@pytest.mark.parametrize(
    ("old", "new", "fault"),
    [
        ("| **Dry air** (5.17)", "| **Damp air** (5.17)", "no row for 'Dry air'"),
        ("| **Dry air** (5.17)", "| **Damp air** (5.17)", "the row 'Damp air' is no feature"),
        ("| **Dry air** (5.17)", "| Dry air", "the row '| Dry air |"),
        ("(DA1); can wait", "(DA99); can wait", "'Dry air' names DA99"),
    ],
)
def test_a_wrong_row_is_named(old: str, new: str, fault: str) -> None:
    text = concept_text()
    assert text.count(old) == 1

    assert any(found.startswith(fault) for found in faults(text.replace(old, new), features()))


def test_a_feature_without_a_row_is_named() -> None:
    assert faults(concept_text(), [*features(), "the new one"]) == [
        "'the new one' is not in TITLES"
    ]


def test_a_row_whose_feature_is_gone_is_named() -> None:
    assert faults(concept_text(), features()[:-1]) == [
        "'the sensor correction' of TITLES is no feature",
        "the row 'Sensor correction' is no feature",
    ]


def test_two_rows_in_another_order_are_named() -> None:
    first, second, *rest = features()

    (fault,) = faults(concept_text(), [second, first, *rest])

    assert fault.startswith("the rows are not in the controller's order")


def test_a_rule_of_the_garage_is_none_of_the_heating() -> None:
    """The garage door has rules G1 to G9 as the guest mode has."""
    text = concept_text().replace("| G9 | ", "| G9x | ", 1)
    assert "| G9 | " in text

    assert "'Guest mode' names G9, no rule of section 5" in faults(text, features())
