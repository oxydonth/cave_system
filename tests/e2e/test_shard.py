"""The scenarios in parts (``shard.py``): together the parts are every scenario, each once, and
the parts take about equally long."""

from __future__ import annotations

import os
import random
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from tests.e2e import shard

REPO = Path(__file__).resolve().parents[2]


def parts_of(items, parts, weight=lambda _: 1.0, head_start=0.0):
    return [
        shard.select(items, f"{part}/{parts}", weight, head_start)[0]
        for part in range(1, parts + 1)
    ]


@pytest.mark.parametrize("head_start", [0.0, 60.0])
@pytest.mark.parametrize("weighted", [False, True])
@pytest.mark.parametrize("count", [1, 2, 5, 12, 13])
@pytest.mark.parametrize("parts", [1, 2, 3, 4])
def test_the_parts_are_every_item_once_in_order(count, parts, weighted, head_start):
    items = list(range(count))
    rng = random.Random(count)
    times = [rng.randint(1, 900) if weighted else 1 for _ in items]

    chosen = parts_of(items, parts, times.__getitem__, head_start)

    assert sorted(item for kept in chosen for item in kept) == items
    assert all(kept == sorted(kept) for kept in chosen)
    for part, kept in enumerate(chosen, start=1):
        dropped = shard.select(items, f"{part}/{parts}", times.__getitem__, head_start)[1]
        assert dropped == [i for i in items if i not in kept]


@pytest.mark.parametrize("parts", [2, 3])
def test_equal_times_make_every_nth_item_a_part(parts):
    items = list(range(11))

    assert parts_of(items, parts) == [items[k::parts] for k in range(parts)]


def test_a_long_item_gets_a_part_to_itself():
    items = ["long", "a", "b", "c", "d", "e"]
    times = {"long": 100, "a": 20, "b": 20, "c": 20, "d": 20, "e": 20}

    assert parts_of(items, 2, times.__getitem__) == [["long"], ["a", "b", "c", "d", "e"]]
    # Every other item would have put "long" with two others: 140 against 60.
    assert parts_of(items, 2) == [["long", "b", "d"], ["a", "c", "e"]]


@pytest.mark.parametrize("seed", range(20))
def test_no_part_takes_much_longer_than_an_even_share(seed):
    """The longest part is at most the even share plus the longest item (in fact far less)."""
    rng = random.Random(seed)
    times = [rng.randint(1, 900) for _ in range(rng.randint(10, 40))]
    items = list(range(len(times)))
    for parts in (2, 3, 4):
        loads = [sum(times[i] for i in kept) for kept in parts_of(items, parts, times.__getitem__)]
        assert max(loads) <= sum(times) / parts + max(times)


def test_the_head_start_makes_the_last_part_lighter():
    items = list(range(8))

    without, with_head_start = parts_of(items, 2), parts_of(items, 2, head_start=2.5)

    assert [len(kept) for kept in without] == [4, 4]
    assert [len(kept) for kept in with_head_start] == [5, 3]


def test_a_scenario_without_a_measured_time_counts_the_default():
    assert shard.seconds("test_nobody_wrote_yet") == shard.DEFAULT_SECONDS
    name, measured = next(iter(shard.SECONDS.items()))
    assert shard.seconds(name) == measured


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


def test_a_stack_that_does_not_exist_is_refused_and_not_skipped() -> None:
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
        env={**os.environ, "CAVE_E2E": "demos"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode != 0
    assert "CAVE_E2E=demos" in done.stdout + done.stderr


def pipeline_stacks() -> list[str]:
    """Every value the workflows and actions give CAVE_E2E."""
    files = [*(REPO / ".github").glob("*/*.yml"), *(REPO / ".github").glob("actions/*/*.yml")]
    found = {
        value
        for path in files
        for value in re.findall(r"\bCAVE_E2E(?::\s*|=)[\"']?([\w-]+)", path.read_text("utf-8"))
    }
    assert {"home", "demo", "broker", "cards"} <= found
    return sorted(found)


@pytest.mark.parametrize("value", pipeline_stacks())
def test_every_stack_the_pipeline_names_is_accepted(value: str) -> None:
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
        env={**os.environ, "CAVE_E2E": value},
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stdout + done.stderr


def pipeline_parts() -> int:
    """How many parts e2e.yml's job `demo` runs, and that its CAVE_E2E_SHARD says so."""
    workflow = yaml.safe_load((REPO / ".github" / "workflows" / "e2e.yml").read_text())
    demo = workflow["jobs"]["demo"]
    parts = [entry["part"] for entry in demo["strategy"]["matrix"]["include"]]
    assert parts == list(range(1, len(parts) + 1))
    shard_step = next(step for step in demo["steps"] if shard.VARIABLE in step.get("env", {}))
    assert shard_step["env"][shard.VARIABLE] == "${{ matrix.part }}/${{ strategy.job-total }}"
    # The head start is the dashboard's, which runs in the last part only.
    assert [entry["dashboard"] for entry in demo["strategy"]["matrix"]["include"]] == [
        part == len(parts) for part in parts
    ]
    return len(parts)


def test_the_pipelines_parts_are_every_scenario_once_split_by_measured_time():
    """Together every scenario once; and conftest.py splits by ``SECONDS`` with the dashboard's
    head start, not into every N-th scenario. (One test: each collection is a run of pytest.)"""
    everything = collected(None)
    parts = pipeline_parts()
    chosen = [collected(f"{part}/{parts}") for part in range(1, parts + 1)]

    assert len(everything) > parts
    assert all(chosen)
    assert sorted(test for kept in chosen for test in kept) == sorted(everything)
    for kept in chosen:
        assert kept == [test for test in everything if test in kept]

    def split(weight, head_start):
        return [
            shard.select(everything, f"{part}/{parts}", weight, head_start)[0]
            for part in range(1, parts + 1)
        ]

    def measured(test):
        return shard.seconds(test.split("::", 1)[1])

    assert chosen == split(measured, shard.LAST_PART_HEAD_START)
    # Both make a difference with today's scenarios, so the assertion above sees either dropped.
    assert chosen != split(lambda _: 1.0, shard.LAST_PART_HEAD_START)
    assert chosen != split(measured, 0.0)


def test_the_pipelines_parts_take_about_equally_long():
    """By the measured times, the dashboard included: no part, and no measured scenario that outgrew
    the others, holds the pipeline up alone. A scenario without a measured time is not seen here."""
    parts = pipeline_parts()
    names = list(shard.SECONDS)
    loads = [
        sum(shard.seconds(name) for name in kept)
        for kept in parts_of(names, parts, shard.seconds, shard.LAST_PART_HEAD_START)
    ]
    loads[-1] += shard.LAST_PART_HEAD_START

    assert max(loads) <= 1.05 * sum(loads) / parts


def test_every_measured_time_names_a_scenario():
    """A scenario renamed or removed leaves no stale time behind."""
    names = {test.split("::", 1)[1] for test in collected(None)}

    assert set(shard.SECONDS) <= names
