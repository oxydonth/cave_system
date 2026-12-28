"""Lower bounds of the suite's coverage: ``python -m tests.pipeline.floors``.

``make test`` runs it after the whole suite, and the pipeline's job ``test`` on the coverage of all
parts put together. It reads the data of coverage (``.coverage``) and fails for two things:

* a module of ``PLACES`` that no test ran: of a module with functions not one line inside a
  function ran (an import alone runs every ``def`` line), of any other not one statement. A module
  that cannot show in the data is named in ``NOT_RUN`` with its reason, and the name fails once it
  is no longer needed. It is no proof of a test: a module that calls a function of its own while
  it is imported counts as run by the import.
* a package below its floor in ``FLOORS``, in the number of ``coverage report``: covered lines and
  branches of all of them. A package is an integration of ``custom_components``, or one of the
  other directories of ``PLACES`` as a whole.

The modules are read from the checkout, not from the data, so that a file nothing imported counts
with nothing run. When to change a floor: ``docs/work-packages.md``, "Shared files".
"""

from __future__ import annotations

import ast
import json
import os
import sys
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import coverage

REPO: Final = Path(__file__).resolve().parents[2]
# What `make test` measures (COV_ARGS in the Makefile).
PLACES: Final = ("custom_components", "ops", "security", "sim", "tools")

# Whole percents, two to three points below the pipeline's run of 28 December 2026 on main, so that
# a line that one run reaches and another does not turns nothing red, and neither does a test that
# only a machine with Docker, age and rclone runs.
FLOORS: Final[Mapping[str, int]] = {
    "custom_components/cave_batteries": 85,
    "custom_components/cave_bins": 86,
    "custom_components/cave_cooling": 90,
    "custom_components/cave_costs": 92,
    "custom_components/cave_dwd": 87,
    "custom_components/cave_garage": 92,
    "custom_components/cave_heating": 96,
    "custom_components/cave_laundry": 90,
    "custom_components/cave_parcels": 93,
    "custom_components/cave_push": 86,
    "custom_components/cave_update": 93,
    "ops": 91,
    "security": 90,
    "sim": 85,
    "tools": 93,
}

# Modules whose tests run them where coverage does not look.
NOT_RUN: Final[Mapping[str, str]] = {
    "ops/cave_ops/commands/_database_child.py": (
        "a program of its own, which tests/ops/maintenance/test_databases.py starts with its text "
        "on standard input"
    ),
    "sim/cave_sim/smoke.py": (
        "runs against the simulator's image and a real broker, in the pipeline's e2e job "
        "(.github/actions/sim)"
    ),
}


@dataclass(frozen=True)
class Module:
    """What ran of one file with statements; ``covered`` and ``total`` count lines and
    branches."""

    path: str
    covered: int
    total: int
    ran: bool


def package(path: str) -> str:
    """The package of a module's path: an integration, or the directory of ``PLACES``."""
    parts = path.split("/")
    return "/".join(parts[:2]) if parts[0] == "custom_components" else parts[0]


def function_lines(source: str) -> set[int]:
    """The lines inside the functions of a module, without the ``def`` lines, which run when it
    is imported."""
    lines: set[int] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            for statement in node.body:
                if statement.lineno > node.lineno:
                    lines.update(range(statement.lineno, (statement.end_lineno or 0) + 1))
    return lines


def measure(root: Path, data_file: Path) -> list[Module]:
    """Every module of ``PLACES`` under ``root`` that has statements, against ``data_file``."""
    root = root.resolve()
    files = [
        str(path)
        for place in PLACES
        for path in sorted((root / place).rglob("*.py"))
        if "__pycache__" not in path.parts
    ]
    settings = root / "pyproject.toml"
    measured = coverage.Coverage(
        data_file=str(data_file), config_file=str(settings) if settings.is_file() else False
    )
    measured.load()
    if not measured.get_data().measured_files():
        raise ValueError(f"{data_file} holds no coverage data")
    with tempfile.TemporaryDirectory() as directory:
        report = Path(directory) / "coverage.json"
        measured.json_report(morfs=files, outfile=str(report))
        read = json.loads(report.read_text(encoding="utf-8"))["files"]
    modules = []
    for name, entry in read.items():
        path = Path(name).resolve()
        summary = entry["summary"]
        if not summary["num_statements"]:
            continue
        executed = set(entry["executed_lines"])
        inside = function_lines(path.read_text(encoding="utf-8"))
        inside &= executed | set(entry["missing_lines"])
        modules.append(
            Module(
                path=path.relative_to(root).as_posix(),
                covered=summary["covered_lines"] + summary.get("covered_branches", 0),
                total=summary["num_statements"] + summary.get("num_branches", 0),
                ran=bool(executed & inside if inside else executed),
            )
        )
    return sorted(modules, key=lambda module: module.path)


def percents(modules: Sequence[Module]) -> dict[str, float]:
    """The coverage of each package."""
    sums: dict[str, tuple[int, int]] = {}
    for module in modules:
        covered, total = sums.get(package(module.path), (0, 0))
        sums[package(module.path)] = (covered + module.covered, total + module.total)
    return {name: 100 * covered / total for name, (covered, total) in sorted(sums.items())}


def problems(
    modules: Sequence[Module], floors: Mapping[str, int], not_run: Mapping[str, str]
) -> list[str]:
    """What is wrong, one line each."""
    found = [
        f"{module.path}: no test ran it. Test what it does, or name it in NOT_RUN when its tests "
        "run it where coverage does not look"
        for module in modules
        if not module.ran and module.path not in not_run
    ]
    ran = {module.path: module.ran for module in modules}
    for path in not_run:
        if path not in ran:
            found.append(f"{path}: named in NOT_RUN, but there is no such module with statements")
        elif ran[path]:
            found.append(f"{path}: named in NOT_RUN, but the tests run it now: take the name out")
    values = percents(modules)
    for name, value in values.items():
        if name not in floors:
            found.append(f"{name}: {value:.2f} % and no floor: add one to FLOORS")
        elif value < floors[name]:
            found.append(f"{name}: {value:.2f} %, below its floor of {floors[name]} %")
    found += [
        f"{name}: has a floor in FLOORS, but no module" for name in floors if name not in values
    ]
    return found


def main(
    argv: Sequence[str],
    root: Path = REPO,
    floors: Mapping[str, int] = FLOORS,
    not_run: Mapping[str, str] = NOT_RUN,
) -> int:
    """Check the data file named in ``argv``, by default the one coverage writes: the variable
    ``COVERAGE_FILE``, or ``.coverage`` in ``root``."""
    data_file = Path(argv[0] if argv else os.environ.get("COVERAGE_FILE") or root / ".coverage")
    try:
        modules = measure(root, data_file)
    except ValueError as error:
        sys.stdout.write(f"coverage floors: {error}\n")
        return 1
    for name, value in percents(modules).items():
        sys.stdout.write(f"{name:35} {value:6.2f} %  (floor {floors.get(name, '-')})\n")
    found = problems(modules, floors, not_run)
    for line in found:
        sys.stdout.write(f"FAILED {line}\n")
    if found:
        sys.stdout.write(
            "What to do: docs/work-packages.md, the coverage floors under Shared files.\n"
        )
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
