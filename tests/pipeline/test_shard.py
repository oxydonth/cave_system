"""The suite in parts (``shard.py``): together the parts are every test, each once, and they take
about equally long."""

from __future__ import annotations

import os
import random
import subprocess
import sys
from pathlib import Path

import pytest

from tests.pipeline import shard

REPO = Path(__file__).resolve().parents[2]


def suite(seed: int) -> list[tuple[str, int]]:
    """Made-up tests as (file, number): some of files that SECONDS names, some of new files."""
    rng = random.Random(seed)
    measured = rng.sample(sorted(shard.SECONDS), 20)
    files = measured + [f"tests/new/test_{n}.py" for n in range(rng.randint(1, 20))]
    return [(file, number) for file in files for number in range(rng.randint(1, 30))]


@pytest.mark.parametrize("seed", range(5))
@pytest.mark.parametrize("parts", [1, 2, 3, 4])
def test_the_parts_are_every_test_once_in_order_and_whole_files(parts, seed):
    items = suite(seed)
    files = [file for file, _ in items]

    chosen = [shard.select(items, files, f"{part}/{parts}") for part in range(1, parts + 1)]

    assert sorted(item for kept, _ in chosen for item in kept) == sorted(items)
    for kept, others in chosen:
        assert kept == [item for item in items if item in kept]
        assert others == [item for item in items if item not in kept]
    of_parts = [{file for file, _ in kept} for kept, _ in chosen]
    assert sum(map(len, of_parts)) == len(set(files))


def test_the_order_of_the_collection_does_not_change_the_parts():
    files = [file for file, _ in suite(1)]
    shuffled = random.Random(2).sample(files, len(files))

    assert shard.files_of_parts(files, 3) == shard.files_of_parts(shuffled, 3)


def test_a_file_without_a_measured_time_counts_its_tests():
    file, took = next(iter(shard.SECONDS.items()))

    assert shard.seconds(file, 10_000) == took
    assert shard.seconds("tests/new/test_it.py", 50) == 50 * shard.DEFAULT_SECONDS_A_TEST


def test_the_last_part_is_lighter_by_its_head_start():
    files = [f"tests/new/test_{n}.py" for n in range(12_000)]

    first, last = shard.files_of_parts(files, 2)

    lead = (len(first) - len(last)) * shard.DEFAULT_SECONDS_A_TEST
    assert lead == pytest.approx(shard.LAST_PART_HEAD_START, abs=1)


@pytest.mark.parametrize("parts", [2, 3, 4])
def test_the_measured_files_make_parts_of_about_equal_length(parts):
    loads = [
        sum(shard.SECONDS[file] for file in chosen)
        for chosen in shard.files_of_parts(shard.SECONDS, parts)
    ]
    loads[-1] += shard.LAST_PART_HEAD_START

    assert max(loads) <= 1.05 * sum(loads) / parts


def test_every_measured_time_names_a_file_of_the_suite():
    """A file renamed or removed leaves no stale time behind."""
    assert [file for file in shard.SECONDS if not (REPO / file).is_file()] == []


@pytest.mark.parametrize("spec", ["2", "0/2", "3/2", "1/0", "a/b", "1/2/3", " "])
def test_anything_but_k_of_n_is_refused(spec):
    with pytest.raises(ValueError, match="--part must be K/N"):
        shard.parse(spec)


# Directories that load quickly, with enough measured time that the last part gets some of it too.
QUICK = ("tests/ops", "tests/security", "tests/server", "tests/tools")


def run_pytest(*arguments: str) -> subprocess.CompletedProcess[str]:
    env = {key: value for key, value in os.environ.items() if key != "PYTEST_ADDOPTS"}
    options = ["--collect-only", "-q", "-p", "no:cacheprovider", "-p", "no:xdist", "--no-cov"]
    return subprocess.run(
        [sys.executable, "-m", "pytest", *options, *arguments],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def collected(*arguments: str) -> list[str]:
    done = run_pytest(*arguments, *QUICK)
    assert done.returncode == 0, done.stdout + done.stderr
    return [line for line in done.stdout.splitlines() if "::test_" in line]


def test_pytests_option_runs_the_parts_shard_plans():
    """``--part`` through the root conftest.py: every test once, split by the measured times. (One
    test: each collection is a run of pytest.)"""
    everything = collected()
    files = [nodeid.split("::", 1)[0] for nodeid in everything]
    chosen = [collected(f"--part={part}/2") for part in (1, 2)]

    assert all(chosen)
    assert sorted(test for kept in chosen for test in kept) == sorted(everything)
    assert chosen == [shard.select(everything, files, f"{part}/2")[0] for part in (1, 2)]


def test_a_part_with_no_test_fails_and_so_does_a_wrong_option():
    """More parts than files: pytest's own exit status 5, "no tests collected", not a green part."""
    one_file = "tests/security/test_scanners.py"

    statuses = {run_pytest(f"--part={part}/2", one_file).returncode for part in (1, 2)}
    assert statuses == {0, 5}
    wrong = run_pytest("--part=3/2", one_file)
    assert wrong.returncode == 4
    assert "--part must be K/N" in wrong.stderr
