"""The copies of ``shown.py`` (work package 119) are the same file, and where they should be. What
its rules do is tested in ``tests/ops/test_shown.py``, on Python 3.11 as well."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).parents[1]
# The packages with a copy.
HAVE_IT = {
    "custom_components/cave_batteries",
    "custom_components/cave_costs",
    "custom_components/cave_dwd",
    "custom_components/cave_heating",
    "custom_components/cave_parcels",
    "custom_components/cave_update",
    "ops/cave_ops",
}


def test_the_copies_of_shown_py_are_the_same_and_where_they_should_be() -> None:
    copies = {
        path.parent.relative_to(REPO).as_posix(): path.read_bytes()
        for place in ("custom_components", "ops")
        for path in (REPO / place).rglob("shown.py")
    }
    assert set(copies) == HAVE_IT
    assert len(set(copies.values())) == 1, sorted(copies)


def test_it_imports_without_home_assistant() -> None:
    """Loaded from its file: the package around a copy imports Home Assistant."""
    code = (
        "import importlib.util, sys\n"
        "spec = importlib.util.spec_from_file_location('shown', sys.argv[1])\n"
        "spec.loader.exec_module(importlib.util.module_from_spec(spec))\n"
        "sys.exit('homeassistant' in sys.modules)\n"
    )
    file = REPO / "custom_components" / "cave_parcels" / "shown.py"
    subprocess.run([sys.executable, "-I", "-c", code, str(file)], check=True)
