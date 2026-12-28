"""Every golden file of the generator, byte for byte (``golden_files.py`` says which there are
and how a dashboard is stored). After changing the generator on purpose::

    UPDATE_GOLDEN=1 uv run pytest tests/tools/test_golden.py

which rewrites them and removes those no longer used; review the diff in Git. These tests do not
use Home Assistant.
"""

import difflib
import os
from pathlib import Path

import pytest
import yaml

from tests.tools import golden_files
from tests.tools.dashboard_inputs import FILES
from tests.tools.golden_files import (
    BASES,
    DASHBOARD_HOMES,
    DIFF_FILE,
    GOLDEN,
    TOOLS,
    WHOLE,
    folder,
    golden_dashboard,
    render_golden,
)
from tools.render_dashboard import check_dashboard

UPDATE = "UPDATE_GOLDEN"
INPUTS = {f"{name}.yaml" for name in ("heating", *FILES)}
# Read by test_start_view.py; the generator does not write it.
FIXED = {"golden/before_wp68.yaml"}
# The names a golden file can have: what UPDATE_GOLDEN may remove when no test reads it.
EXPECTED_NAMES = {name for files in GOLDEN.values() for name in files} | {
    golden_files.WHOLE_FILE,
    DIFF_FILE,
}
CASES = [(home, file) for home, files in GOLDEN.items() for file in files]


def _diff(expected: str, actual: str, name: str) -> str:
    return "".join(
        difflib.unified_diff(
            expected.splitlines(keepends=True),
            actual.splitlines(keepends=True),
            fromfile=name,
            tofile="generated",
        )
    )


def _update(home: str, file: str, actual: str) -> None:
    path = folder(home) / file
    if file != DIFF_FILE:
        path.write_text(actual, encoding="utf-8")
        return
    # Against what the other home gets today, so that the order of the tests does not matter.
    base = render_golden(BASES[home], golden_files.WHOLE_FILE)
    if path.is_file():
        try:
            if golden_files.apply(base, path.read_text(encoding="utf-8")) == actual:
                return  # still right: no rewriting for another alignment
        except golden_files.OutOfDate:
            pass
    changes = golden_files.diff(BASES[home], base, actual)
    assert golden_files.apply(base, changes) == actual
    path.write_text(changes, encoding="utf-8")


@pytest.mark.parametrize(("home", "file"), CASES, ids=[f"{home}-{file}" for home, file in CASES])
def test_the_generator_makes_the_golden_file(home: str, file: str) -> None:
    """What the generator makes of the home is the reviewed text, byte for byte."""
    actual = render_golden(home, file)
    if os.environ.get(UPDATE):
        _update(home, file, actual)  # the next run compares what is then on disk
        return

    dashboard = file in (golden_files.WHOLE_FILE, DIFF_FILE)
    try:
        expected = (
            golden_dashboard(home)
            if dashboard
            else (folder(home) / file).read_text(encoding="utf-8")
        )
    except golden_files.OutOfDate as error:
        pytest.fail(f"{home}/{file}: {error}; run {UPDATE}=1 and review the diff")

    assert actual == expected, "\n" + _diff(expected, actual, f"{home}/{file}")


@pytest.mark.parametrize("home", DASHBOARD_HOMES)
def test_the_dashboard_of_every_golden_home_passes_the_check(home: str) -> None:
    """The check of cards and options that the generator runs before it writes."""
    dashboard = yaml.safe_load(render_golden(home, golden_files.WHOLE_FILE))
    assert check_dashboard(dashboard) == []


def _on_disk(root: Path) -> set[str]:
    return {
        path.relative_to(root).as_posix()
        for top in root.glob("golden*")
        for path in top.rglob("*")
        if path.is_file()
    }


def _unread(root: Path) -> list[str]:
    """The golden files under ``root`` that are neither a home's input nor expected."""
    expected = {
        (folder(home).relative_to(TOOLS) / name).as_posix()
        for home, names in GOLDEN.items()
        for name in names
    }
    homes = {folder(home).relative_to(TOOLS).as_posix() for home in GOLDEN}
    return sorted(
        name
        for name in _on_disk(root) - expected - FIXED
        if not (Path(name).name in INPUTS and Path(name).parent.as_posix() in homes)
    )


def _remove_unread(root: Path) -> None:
    for name in _unread(root):
        if Path(name).name in EXPECTED_NAMES:
            (root / name).unlink()


def test_every_golden_file_is_read() -> None:
    """A file under ``golden*/`` is an input of a home with expected files, or one of those."""
    if os.environ.get(UPDATE):
        _remove_unread(TOOLS)

    assert _unread(TOOLS) == [], "no test reads these golden files: name or remove them"


def test_the_update_removes_what_no_test_reads_and_keeps_the_rest(tmp_path: Path) -> None:
    kept = [
        "golden/one_room/heating.yaml",
        "golden/one_room/dashboard.yaml",
        "golden/before_wp68.yaml",
    ]
    stale = ["golden/care/dashboard.yaml", "golden/gone/dashboard.diff.yaml"]
    by_hand = ["golden/one_room/lamp.yaml", "golden_gone/heating.yaml"]
    for name in (*kept, *stale, *by_hand):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("x\n", encoding="utf-8")

    assert _unread(tmp_path) == sorted([*stale, *by_hand])
    _remove_unread(tmp_path)

    assert _on_disk(tmp_path) == {*kept, *by_hand}


def test_the_whole_dashboards_are_these_homes_and_the_others_lead_to_one() -> None:
    assert WHOLE == ("every_feature", "demo_home", "one_room")
    assert not set(WHOLE) & set(BASES)
    for home in BASES:
        seen = [home]
        while seen[-1] not in WHOLE:
            seen.append(BASES[seen[-1]])
            assert len(seen) <= 4, f"a chain too long to review: {seen}"


DASHBOARD = """\
# Generated.
title: T
views:
- title: One
  path: one
  sections:
  - type: grid
    cards:
    - type: heading
      heading: A
    - type: tile
      entity: sensor.a
"""


@pytest.mark.parametrize(
    "changed",
    [
        DASHBOARD.replace("sensor.a", "sensor.b"),
        DASHBOARD.replace("    - type: heading\n      heading: A\n", ""),
        DASHBOARD + "    - type: tile\n      entity: sensor.a\n",
        DASHBOARD.replace("title: T", "title: U"),
        DASHBOARD.replace("# Generated.", "# Generated.\n# Language: de"),
    ],
    ids=["a card changed", "a card gone", "a card again", "the title", "the header"],
)
def test_a_diff_gives_back_the_dashboard_it_was_made_of(changed: str) -> None:
    changes = golden_files.diff("one_room", DASHBOARD, changed)

    assert golden_files.apply(DASHBOARD, changes) == changed
    assert golden_files.apply(DASHBOARD, golden_files.diff("x", DASHBOARD, DASHBOARD)) == DASHBOARD


@pytest.mark.parametrize(
    ("lost", "instead"),
    [("heading: A", "heading: B"), ("sensor.a", "sensor.c")],
    ids=["what it follows", "what it leaves out"],
)
def test_a_diff_whose_base_lost_what_it_stands_on_says_so(lost: str, instead: str) -> None:
    changes = golden_files.diff("one_room", DASHBOARD, DASHBOARD.replace("sensor.a", "sensor.b"))

    with pytest.raises(golden_files.OutOfDate):
        golden_files.apply(DASHBOARD.replace(lost, instead), changes)
