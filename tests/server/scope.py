"""Which changed files the rehearsal's part "watch" tests (docs/operations.md, its rehearsal).

The part waits in real time for the watch's 15-minute alert and its all-clear, about 26 minutes, on
a machine of its own. On a pull request, server-rehearsal.yml starts that machine only when the
pull request changes a file the part tests; a push to main, the weekly run and a run on demand
always start it.

    python3 tests/server/scope.py < changed-files

reads the changed paths, one per line, relative to the repository's root, and prints those the part
tests: nothing, when the part may be skipped. What it tests is

- the code that runs when the watch's timer starts ``cave watch``, and when the part runs ``cave
  up``: the ``cave`` script, ``cave_ops.cli`` and every module that ``cave_ops.commands.watch`` and
  ``cave_ops.commands.up`` import, directly or through others, found by reading their imports, so
  that a new import is covered without a change here;
- the watch's systemd units and the provisioning that installs them as the service user's;
- the part itself and what it stands on: the rehearsal's helpers, the machine, the setup parts that
  run before it on its machine (the part ``install`` starts the alert receiver and sets
  ``CAVE_ALERT_URL``), the alert receiver, the known findings, and what decides and judges the run:
  this file, the summary, the verdict and the workflow.

The other commands are not here: the command line imports them all, but the pipeline's tests and
the rehearsal's other parts run each of them. Standard library only: the runner's own Python runs
it, before anything is installed.
"""

from __future__ import annotations

import ast
import sys
from collections.abc import Iterable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OPS = ROOT / "ops"
ENTRY_MODULES = ("cave_ops.cli", "cave_ops.commands.watch", "cave_ops.commands.up")
FILES = (
    "cave",
    "scripts/provision-host.sh",
    "scripts/systemd/cave-watch.service",
    "scripts/systemd/cave-watch.timer",
    "tests/server/00-runner.sh",
    "tests/server/01-machine.sh",
    "tests/server/02-provision.sh",
    "tests/server/03-install.sh",
    "tests/server/12-watch.sh",
    "tests/server/alert_receiver.py",
    "tests/server/known-findings.tsv",
    "tests/server/lib.sh",
    "tests/server/scope.py",
    "tests/server/summary.sh",
    "tests/server/verdict.py",
    "tests/server/vm.sh",
    ".github/workflows/server-rehearsal.yml",
)


def module_file(module: str, ops: Path = OPS) -> Path | None:
    """The file of a module under ``ops``, or ``None`` when it is not one of this repository's."""
    base = ops.joinpath(*module.split("."))
    for candidate in (base.with_suffix(".py"), base / "__init__.py"):
        if candidate.is_file():
            return candidate
    return None


def _imported(module: str, path: Path, ops: Path) -> Iterable[str]:
    package = module if path.name == "__init__.py" else module.rpartition(".")[0]
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), str(path))):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                parts = package.split(".")
                base = ".".join(parts[: len(parts) - node.level + 1])
                source = f"{base}.{node.module}" if node.module else base
            else:
                source = node.module or ""
            yield source
            # `from . import alert` imports a module, not a name.
            yield from (f"{source}.{alias.name}" for alias in node.names)


def imported_files(modules: Iterable[str], ops: Path = OPS) -> set[Path]:
    """The files of ``modules`` and of everything under ``ops`` they import, transitively; each
    module's parent packages included, which Python runs first."""
    todo = list(modules)
    seen: set[str] = set()
    files: set[Path] = set()
    while todo:
        module = todo.pop()
        if module in seen:
            continue
        seen.add(module)
        path = module_file(module, ops)
        if path is None:
            continue
        files.add(path)
        parents = module.split(".")
        todo += [".".join(parents[:end]) for end in range(1, len(parents))]
        todo += _imported(module, path, ops)
    return files


def watch_paths(root: Path = ROOT) -> set[str]:
    """Every path, relative to ``root``, that the part "watch" tests."""
    modules = imported_files(ENTRY_MODULES, root / "ops")
    return {path.relative_to(root).as_posix() for path in modules} | set(FILES)


def watched(changed: Iterable[str], root: Path = ROOT) -> list[str]:
    """The changed paths that the part "watch" tests, in the order given."""
    paths = watch_paths(root)
    return [line for line in (raw.strip() for raw in changed) if line in paths]


def main() -> int:
    for path in watched(sys.stdin):
        sys.stdout.write(f"{path}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
