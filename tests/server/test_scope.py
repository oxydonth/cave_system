"""tests/server/scope.py: which changes make a pull request's rehearsal run its part "watch"."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from tests.server import scope

ROOT = Path(__file__).resolve().parents[2]


def test_the_watch_and_what_it_imports_are_tested() -> None:
    paths = scope.watch_paths()

    for path in (
        "ops/cave_ops/__init__.py",
        "ops/cave_ops/cli.py",
        "ops/cave_ops/commands/__init__.py",
        "ops/cave_ops/commands/watch.py",
        "ops/cave_ops/commands/up.py",
        "ops/cave_ops/alert.py",
        "ops/cave_ops/health.py",
        "ops/cave_ops/lock.py",
        "ops/cave_ops/records.py",
        "ops/cave_ops/commands/_update_state.py",
        "scripts/systemd/cave-watch.timer",
        "tests/server/12-watch.sh",
    ):
        assert path in paths, path


def test_commands_the_watch_does_not_run_are_not() -> None:
    paths = scope.watch_paths()

    for path in (
        "ops/cave_ops/commands/backup.py",
        "ops/cave_ops/commands/restore.py",
        "ops/cave_ops/commands/update.py",
        "ops/cave_ops/optional_file.py",
        "scripts/systemd/cave-backup.service",
        "tests/server/05-update.sh",
    ):
        assert path not in paths, path


def test_every_file_named_exists() -> None:
    """A renamed file would otherwise drop out of the set unnoticed."""
    missing = [name for name in scope.FILES if not (ROOT / name).is_file()]

    assert missing == []


def test_a_new_import_is_followed_without_a_change_to_the_list(tmp_path: Path) -> None:
    package = tmp_path / "ops" / "cave_ops"
    (package / "commands").mkdir(parents=True)
    (package / "__init__.py").write_text("")
    (package / "commands" / "__init__.py").write_text("")
    (package / "cli.py").write_text("")
    (package / "commands" / "up.py").write_text("")
    (package / "commands" / "watch.py").write_text(
        "from ..new import thing\nfrom . import _helper\n"
    )
    (package / "commands" / "_helper.py").write_text("import json\nfrom cave_ops import deep\n")
    (package / "new.py").write_text("thing = 1\n")
    (package / "deep.py").write_text("")
    (package / "unrelated.py").write_text("")

    paths = scope.watch_paths(tmp_path)

    assert {
        "ops/cave_ops/new.py",
        "ops/cave_ops/commands/_helper.py",
        "ops/cave_ops/deep.py",
    } <= paths
    assert "ops/cave_ops/unrelated.py" not in paths


def test_the_command_prints_only_the_tested_changes() -> None:
    changed = "\n".join(
        [
            "compose.yaml",
            "ops/cave_ops/commands/watch.py",
            "docs/operations.md",
            "homeassistant/configuration.yaml",
            "scripts/systemd/cave-watch.service",
        ]
    )

    done = subprocess.run(
        [sys.executable, str(ROOT / "tests" / "server" / "scope.py")],
        input=changed,
        capture_output=True,
        text=True,
        check=True,
    )

    assert done.stdout.splitlines() == [
        "ops/cave_ops/commands/watch.py",
        "scripts/systemd/cave-watch.service",
    ]


def test_a_change_the_watch_does_not_test_prints_nothing() -> None:
    assert (
        scope.watched(
            ["compose.yaml", "tools/render_dashboard.py", "ops/cave_ops/optional_file.py"]
        )
        == []
    )
