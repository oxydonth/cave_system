"""Care by use, the module both integrations share (concept sections 14.3, C13, and 17.3, L9 to
L14): its checks of the file, its stored state, L11 and the phone's action, without Home
Assistant. The copies of ``care.py`` are held identical."""

from __future__ import annotations

import ast
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from custom_components.cave_laundry import care
from custom_components.cave_laundry.schema import ConfigError, parse

ROOT = Path(__file__).resolve().parents[2] / "custom_components"
NOON = datetime(2026, 3, 2, 12, tzinfo=UTC)


def test_both_integrations_have_the_same_module() -> None:
    mine = (ROOT / "cave_laundry" / "care.py").read_bytes()
    assert (ROOT / "cave_cooling" / "care.py").read_bytes() == mine


def test_the_module_imports_nothing_that_only_one_integration_has() -> None:
    tree = ast.parse((ROOT / "cave_laundry" / "care.py").read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            assert node.level == 0
            assert node.module
            assert node.module.split(".")[0] in sys.stdlib_module_names
        elif isinstance(node, ast.Import):
            assert all(a.name.split(".")[0] in sys.stdlib_module_names for a in node.names)


def parsed(raw: object) -> tuple[tuple[care.CareEntry, ...], list[str]]:
    errors: list[str] = []
    found = care.parse_care(
        raw,
        "care",
        ("id", "task", "every_runs"),
        2,
        1000,
        lambda path, text: errors.append(f"{path}: {text}"),
    )
    return found, errors


def entry(**changes: Any) -> dict[str, Any]:
    return {"id": "lint", "task": "Clean it", "every_runs": 30, **changes}


@pytest.mark.parametrize(
    ("raw", "field"),
    [
        ([], "care:"),
        ([entry(id=f"a{i}") for i in range(6)], "care:"),
        (entry(), "care:"),
        (None, "care:"),
        (["lint"], "care[0]:"),
        ([entry(id="Lint")], "care[0].id:"),
        ([entry(id="a__b")], "care[0].id:"),
        ([entry(id="a_")], "care[0].id:"),
        ([entry(id="1a")], "care[0].id:"),
        ([entry(id="a" * 31)], "care[0].id:"),
        ([{"task": "x", "every_runs": 2}], "care[0].id:"),
        ([entry(), entry()], "care[1].id:"),
        ([{"id": "a", "every_runs": 2}], "care[0].task:"),
        ([entry(task="")], "care[0].task:"),
        ([entry(task=" . ")], "care[0].task:"),
        ([entry(task="a\nb")], "care[0].task:"),
        ([entry(task="x" * 61)], "care[0].task:"),
        ([entry(task=3)], "care[0].task:"),
        ([entry(every_runs=1)], "care[0].every_runs:"),
        ([entry(every_runs=1001)], "care[0].every_runs:"),
        ([entry(every_runs=True)], "care[0].every_runs:"),
        ([entry(every_runs=2.5)], "care[0].every_runs:"),
        ([{"id": "a", "task": "x"}], "care[0].every_runs:"),
        ([entry(every_hours=10)], "care[0].every_hours:"),
        ([entry(note="x")], "care[0].note:"),
    ],
)
def test_every_refusal_names_its_field(raw: object, field: str) -> None:
    _found, errors = parsed(raw)
    assert any(error.startswith(field) for error in errors), errors


def test_the_edges_are_accepted_and_a_full_stop_is_dropped() -> None:
    found, errors = parsed(
        [
            entry(id="a_1_b", task="  Clean it.  ", every_runs=2),
            entry(id="b" * 30, task="x" * 60 + ".", every_runs=1000),
        ]
    )
    assert errors == []
    assert [(item.task, item.every) for item in found] == [("Clean it", 2), ("x" * 60, 1000)]


# --- L11 ----------------------------------------------------------------------------------------


def told_counts(every: int, counts: range, hour: int = 12) -> list[int]:
    state = care.State(0.0)
    found = []
    for count in counts:
        local = NOON.replace(hour=hour)
        for _ in range(3):  # days that go by say nothing
            if care.check(state, count, every, local)[0]:
                found.append(count)
    return found


def test_with_30_over_95_runs_exactly_three_messages() -> None:
    assert told_counts(30, range(96)) == [30, 60, 90]


@pytest.mark.parametrize(
    ("clock", "tells", "wake"),
    [
        ((20, 59), True, None),
        ((21, 0), False, datetime(2026, 3, 3, 8, tzinfo=UTC)),
        ((7, 59), False, datetime(2026, 3, 2, 8, tzinfo=UTC)),
        ((8, 0), True, None),
    ],
)
def test_only_from_8_until_before_21(
    clock: tuple[int, int], tells: bool, wake: datetime | None
) -> None:
    state = care.State(0.0)
    local = NOON.replace(hour=clock[0], minute=clock[1])
    assert care.check(state, 30, 30, local) == (tells, wake)
    assert state.told == (30 if tells else None)


def test_one_told_at_31_after_waiting_comes_next_at_61() -> None:
    state = care.State(0.0)
    assert not care.check(state, 30, 30, NOON.replace(hour=22))[0]
    assert care.check(state, 31, 30, NOON.replace(hour=8) + timedelta(days=1))[0]
    later = [n for n in range(31, 95) if care.check(state, n, 30, NOON)[0]]
    assert later == [61, 91]


@pytest.mark.parametrize(
    ("told", "count", "every", "now", "following"),
    [
        (30, 35, 50, False, 50),
        (30, 35, 10, False, 40),
        (None, 25, 10, True, 35),
        (30, 25, 30, False, 30),  # a told above the count is forgotten
    ],
)
def test_a_changed_number(
    told: int | None, count: int, every: int, now: bool, following: int
) -> None:
    state = care.State(0.0, told)
    assert care.check(state, count, every, NOON)[0] is now
    assert next(n for n in range(count + 1, 200) if care.check(state, n, every, NOON)[0]) == (
        following
    )


@pytest.mark.parametrize(
    ("evening", "morning_utc"),
    [
        (datetime(2027, 3, 27, 22), datetime(2027, 3, 28, 6, tzinfo=UTC)),
        (datetime(2026, 10, 24, 22), datetime(2026, 10, 25, 7, tzinfo=UTC)),
    ],
)
def test_the_morning_after_a_clock_change_is_8_local(
    evening: datetime, morning_utc: datetime
) -> None:
    local = evening.replace(tzinfo=ZoneInfo("Europe/Berlin"))
    _, wake = care.check(care.State(0.0), 30, 30, local)
    assert wake is not None
    assert wake.astimezone(UTC) == morning_utc


def test_the_phones_action_carries_the_whole_second() -> None:
    assert care.phone_action("P", "dryer", "lint", 12.9) == "P:dryer|lint|12"


# --- L14 ----------------------------------------------------------------------------------------


def book(stored: object, entries: list[tuple[str, str]], now: float = 1000.0) -> care.Book:
    def read(_part: str, parse: Any, first: Any) -> Any:
        try:
            return parse()
        except KeyError, ValueError, TypeError:
            return first()

    return care.Book(stored, entries, now, read)


def test_a_new_entry_begins_at_zero_and_others_are_written_back_unchanged() -> None:
    stored = {"care": {"gone": {"x": {"anything": 1}}, "dryer": {"other": "kept as it is"}}}
    found = book(stored, [("dryer", "lint")])
    assert found.changed
    assert found.states["dryer", "lint"] == care.State(1000.0)
    written = found.to_dict()["care"]
    assert written["gone"] == {"x": {"anything": 1}}
    assert written["dryer"]["other"] == "kept as it is"
    assert written["dryer"]["lint"] == {"since": 1000.0, "told": None, "seconds": 0.0}


def test_a_stored_entry_is_read_and_nothing_changes() -> None:
    stored = {"care": {"dryer": {"lint": {"since": 5, "told": 30, "seconds": 7}}}}
    found = book(stored, [("dryer", "lint")])
    assert not found.changed
    assert found.states["dryer", "lint"] == care.State(5.0, 30, 7.0)


def test_a_since_ahead_of_the_clock_counts_as_now() -> None:
    stored = {"care": {"dryer": {"lint": {"since": 5000.0, "told": None}}}}
    found = book(stored, [("dryer", "lint")])
    assert found.changed
    assert found.states["dryer", "lint"].since == 1000.0


@pytest.mark.parametrize(
    "raw",
    [
        "x",
        {"since": "a"},
        {"since": 1, "told": True},
        {"since": 1, "told": -1},
        {"since": float("nan")},
        {"since": 1, "seconds": -1},
    ],
)
def test_a_part_that_cannot_be_read_begins_anew_alone(raw: object) -> None:
    stored = {"care": {"dryer": {"lint": raw, "belt": {"since": 5, "told": 2}}}}
    found = book(stored, [("dryer", "lint"), ("dryer", "belt")])
    assert found.states["dryer", "lint"] == care.State(1000.0)
    assert found.states["dryer", "belt"] == care.State(5.0, 2)


@pytest.mark.parametrize("stored", [None, "x", {"care": []}])
def test_a_store_that_cannot_be_read_begins_every_count(stored: object) -> None:
    found = book(stored, [("dryer", "lint")])
    assert found.states["dryer", "lint"] == care.State(1000.0)


def test_the_laundrys_refusal_names_the_machine_and_the_field() -> None:
    data = {
        "version": 1,
        "machines": [
            {
                "id": "dryer",
                "name": "Dryer",
                "power": "sensor.dryer_power",
                "max_power": 3680,
                "care": [entry(), entry(id="belt", every_runs=1)],
            }
        ],
    }
    with pytest.raises(ConfigError) as error:
        parse(data)
    assert error.value.errors == [
        'Field "machines[0].care[1].every_runs": is required: a whole number from 2 to 1000, '
        "but is 1."
    ]
