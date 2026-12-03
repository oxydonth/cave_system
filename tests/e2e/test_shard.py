"""The scenarios in parts (``shard.py``): together the parts are every scenario, each once."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.e2e import shard

REPO = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("count", [1, 2, 5, 12, 13])
@pytest.mark.parametrize("parts", [1, 2, 3])
def test_the_parts_are_every_item_once_in_order(count, parts):
    items = list(range(count))

    chosen = [shard.select(items, f"{part}/{parts}")[0] for part in range(1, parts + 1)]

    assert sorted(item for kept in chosen for item in kept) == items
    assert all(kept == sorted(kept) for kept in chosen)
    for part, kept in enumerate(chosen, start=1):
        assert shard.select(items, f"{part}/{parts}")[1] == [i for i in items if i not in kept]


@pytest.mark.parametrize("spec", ["", "2", "0/2", "3/2", "1/0", "a/b", "1/2/3"])
def test_anything_but_k_of_n_is_refused(spec):
    with pytest.raises(ValueError, match="CAVE_E2E_SHARD"):
        shard.parse(spec)


def collected(spec: str | None) -> list[str]:
    """The scenarios pytest collects with ``CAVE_E2E_SHARD`` set to ``spec``."""
    env = {key: value for key, value in os.environ.items() if key != shard.VARIABLE}
    if spec is not None:
        env[shard.VARIABLE] = spec
    done = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "--collect-only",
            "-q",
            "-p",
            "no:cacheprovider",
            "-p",
            "no:xdist",
            "--no-cov",
            "tests/e2e/test_scenarios.py",
        ],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    return [line for line in done.stdout.splitlines() if "::test_" in line]


def test_the_pipelines_two_parts_collect_every_scenario_once():
    everything = collected(None)
    first, second = collected("1/2"), collected("2/2")

    assert len(everything) > 2
    assert first
    assert second
    assert sorted(first + second) == sorted(everything)
    assert not set(first) & set(second)
    assert first == [test for test in everything if test in first]
