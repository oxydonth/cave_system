"""The lower bounds of coverage (``floors.py``), on data that coverage really wrote."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from tests.pipeline import floors

# A made-up checkout: what `drive.py` imports and calls of it.
SOURCES = {
    "custom_components/cave_a/__init__.py": "",
    "custom_components/cave_a/called.py": (
        "def one(x):\n    if x:\n        return 1\n    return 2\n"
    ),
    "custom_components/cave_a/imported.py": "VALUE = 1\n\n\ndef never():\n    return VALUE\n",
    "custom_components/cave_a/untouched.py": "VALUE = 1\n",
    "tools/constants.py": "VALUE = 1\n",
}
DRIVE = """\
import custom_components.cave_a.imported
import tools.constants
from custom_components.cave_a.called import one

one(True)
"""


@pytest.fixture(autouse=True)
def _own_data_file(monkeypatch: pytest.MonkeyPatch) -> None:
    """The pipeline names the file of the part that runs these tests; it is not theirs."""
    monkeypatch.delenv("COVERAGE_FILE", raising=False)


@pytest.fixture(scope="module")
def checkout(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("floors")
    for name, text in {**SOURCES, "drive.py": DRIVE}.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    (root / "pyproject.toml").write_text("[tool.coverage.run]\nbranch = true\n", encoding="utf-8")
    # A process of its own, without what pytest-cov says to the one it measures.
    env = {k: v for k, v in os.environ.items() if not k.startswith(("COV_", "COVERAGE_"))}
    subprocess.run(
        [sys.executable, "-m", "coverage", "run", "--rcfile=pyproject.toml", "drive.py"],
        cwd=root,
        env=env,
        check=True,
    )
    return root


def modules(checkout: Path) -> dict[str, floors.Module]:
    return {module.path: module for module in floors.measure(checkout, checkout / ".coverage")}


def test_a_module_no_test_runs_shows_also_when_it_is_imported(checkout):
    ran = {path: module.ran for path, module in modules(checkout).items()}

    assert ran == {
        "custom_components/cave_a/called.py": True,
        # Its `def` line ran and nothing of the function: imported, and not tested.
        "custom_components/cave_a/imported.py": False,
        "custom_components/cave_a/untouched.py": False,
        # No function: the import is all there is to run. The empty __init__.py is no module.
        "tools/constants.py": True,
    }


def test_a_package_counts_lines_and_branches_of_all_its_modules(checkout):
    found = modules(checkout)
    called = found["custom_components/cave_a/called.py"]

    # def, if, return 1 of four statements, and one of the two branches.
    assert (called.covered, called.total) == (4, 6)
    values = floors.percents(list(found.values()))
    assert values == {"custom_components/cave_a": pytest.approx(100 * 6 / 10), "tools": 100}


def test_the_check_names_the_module_and_the_package_with_value_and_bound(checkout, capsys):
    bounds = {"custom_components/cave_a": 61, "tools": 100}

    assert floors.main([], root=checkout, floors=bounds, not_run={}) == 1

    failed = [line for line in capsys.readouterr().out.splitlines() if line.startswith("FAILED")]
    assert [line.split()[1] for line in failed] == [
        "custom_components/cave_a/imported.py:",
        "custom_components/cave_a/untouched.py:",
        "custom_components/cave_a:",
    ]
    assert failed[-1].endswith("60.00 %, below its floor of 61 %")


def test_the_check_passes_at_the_floor_with_the_exceptions_named(checkout):
    reasons = {
        "custom_components/cave_a/imported.py": "made up",
        "custom_components/cave_a/untouched.py": "made up",
    }
    bounds = {"custom_components/cave_a": 60, "tools": 100}

    assert floors.main([], root=checkout, floors=bounds, not_run=reasons) == 0


@pytest.mark.parametrize(
    ("path", "words"),
    [
        ("custom_components/cave_a/called.py", "the tests run it now"),
        ("custom_components/cave_a/gone.py", "no such module"),
        ("custom_components/cave_a/__init__.py", "no such module"),
    ],
)
def test_an_exception_that_is_no_longer_one_fails(checkout, path, words):
    found = floors.problems(list(modules(checkout).values()), {}, {path: "made up"})

    assert [line for line in found if line.startswith(f"{path}: named") and words in line]


def test_every_package_has_a_floor_and_every_floor_a_package():
    one = [floors.Module("tools/x.py", 1, 1, True)]

    assert floors.problems(one, {"tools": 1, "sim": 1}, {}) == [
        "sim: has a floor in FLOORS, but no module"
    ]
    assert floors.problems(one, {}, {}) == ["tools: 100.00 % and no floor: add one to FLOORS"]


def test_no_data_is_a_failure(checkout, capsys):
    assert floors.main([str(checkout / "none")], root=checkout) == 1
    assert "holds no coverage data" in capsys.readouterr().out


def test_the_floors_and_exceptions_name_what_the_checkout_has():
    """A renamed package or module shows here, before the whole suite has run."""
    for name in [*floors.FLOORS, *floors.NOT_RUN]:
        assert (floors.REPO / name).exists(), name
    measured = (floors.REPO / "Makefile").read_text(encoding="utf-8")
    assert "COV_ARGS := $(addprefix --cov=,$(TYPED_DIRS)) --cov=cave_ops" in measured
    typed = re.search(r"^TYPED_DIRS := (\w+) \$\(foreach dir,([\w ]+),", measured, re.MULTILINE)
    assert typed
    assert {typed[1], *typed[2].split(), "ops"} == set(floors.PLACES)


def test_it_reads_the_file_that_coverage_was_told_to_write(checkout, capsys, monkeypatch):
    """An old ``.coverage`` beside it must not answer for the run."""
    monkeypatch.setenv("COVERAGE_FILE", str(checkout / "elsewhere"))

    assert floors.main([], root=checkout) == 1
    assert "elsewhere holds no coverage data" in capsys.readouterr().out
