"""The check over the parts' results (``results.py``): it is red when a test of the suite ran in no
part or in two, whatever the parts said themselves."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

import pytest

from tests.devices import matrix
from tests.pipeline import results

SUITE = {
    "tests/a/test_one.py": ["test_x", "test_y[1]", "test_y[2]"],
    "tests/b/test_two.py": ["test_x", "TestIt::test_z[a-b]"],
    "tests/b/test_three.py": ["test_x"],
}
NODEIDS = [f"{file}::{test}" for file, tests in SUITE.items() for test in tests]
COLLECTED = Counter(results.as_junit(nodeid) for nodeid in NODEIDS)


def write(directory: Path, number: int, nodeids: list[str], inside: str = "") -> None:
    """The JUnit XML of a part in which these tests ran."""
    root = ET.Element("testsuites")
    suite = ET.SubElement(root, "testsuite", name="pytest")
    for nodeid in nodeids:
        classname, name = results.as_junit(nodeid)
        case = ET.SubElement(suite, "testcase", classname=classname, name=name, time="4.2")
        if inside:
            ET.SubElement(case, inside, message="why")
    ET.ElementTree(root).write(directory / f"part-{number}.xml")


def judge(directory: Path, parts: int = 2) -> str:
    read = [results.read(directory, number) for number in range(1, parts + 1)]
    return "\n".join(results.problems(read, COLLECTED))


def test_parts_that_are_the_suite_are_good_skipped_tests_included(tmp_path):
    write(tmp_path, 1, NODEIDS[:3])
    write(tmp_path, 2, NODEIDS[3:], inside="skipped")

    assert judge(tmp_path) == ""


@pytest.mark.parametrize("lost", NODEIDS)
def test_a_test_in_no_part_is_named(tmp_path, lost):
    write(tmp_path, 1, [nodeid for nodeid in NODEIDS[:3] if nodeid != lost])
    write(tmp_path, 2, [nodeid for nodeid in NODEIDS[3:] if nodeid != lost])

    said = judge(tmp_path)
    assert said.startswith("- tests in no part's results: 1\n")
    assert "::".join(results.as_junit(lost)) in said


def test_a_test_in_two_parts_is_named(tmp_path):
    write(tmp_path, 1, NODEIDS[:4])
    write(tmp_path, 2, NODEIDS[3:])

    assert judge(tmp_path) == (
        "- tests in more results than the suite has such tests: 1\n  - `tests.b.test_two::test_x`"
    )


def test_a_part_without_results_or_without_a_test_is_bad(tmp_path):
    write(tmp_path, 1, NODEIDS)
    assert judge(tmp_path) == "- part 2 left no results"

    write(tmp_path, 2, [])
    assert judge(tmp_path) == "- part 2 ran no test"


def test_a_result_the_suite_does_not_know_is_bad(tmp_path):
    write(tmp_path, 1, NODEIDS)
    write(tmp_path, 2, ["tests/old/test_gone.py::test_x"])

    assert "in the results but not in the suite" in judge(tmp_path)


@pytest.mark.parametrize("outcome", ["failure", "error"])
def test_a_failed_test_is_bad(tmp_path, outcome):
    write(tmp_path, 1, NODEIDS[:3])
    write(tmp_path, 2, NODEIDS[3:], inside=outcome)

    assert judge(tmp_path) == "- part 2: 3 failed"


ODD = """
import pytest

@pytest.mark.parametrize("value", [
    "a::b", "a[b]", "]", "[", "a/b.py", "two words", "<&>\\"'", "\\x07", "line\\nbreak", "\\t",
    "ü€", "", "-", "1.5", b"\\xff", None,
])
def test_odd(value): pass

@pytest.mark.parametrize("value", [1, 1, 1])
def test_same(value): pass

class TestInside:
    @pytest.mark.parametrize("a", [1, 2])
    @pytest.mark.parametrize("b", ["x::y", "[z]"])
    def test_method(self, a, b): pass

@pytest.mark.skip(reason="no")
def test_skipped(): pass

@pytest.mark.xfail(strict=True)
def test_expected(): assert False
"""


def test_every_name_pytest_gives_a_test_is_found_in_its_results(tmp_path):
    """Real runs in two processes: ids with everything that means something in a node ID or in XML,
    ids given twice, methods, skipped tests and expected failures."""
    for directory in ("a", "b"):
        (tmp_path / directory).mkdir()
        (tmp_path / directory / "test_odd.py").write_text(ODD, encoding="utf-8")
    env = {key: value for key, value in os.environ.items() if key != "PYTEST_ADDOPTS"}
    pytest_here = [sys.executable, "-m", "pytest", "-c", os.devnull, f"--rootdir={tmp_path}"]
    pytest_here += ["-p", "no:cacheprovider", "--import-mode=importlib", "-o", "asyncio_mode=auto"]
    for number, directory in enumerate(("a", "b"), 1):
        subprocess.run(
            [*pytest_here, "-n", "2", f"--junitxml=part-{number}.xml", directory],
            cwd=tmp_path,
            env=env,
            check=True,
            capture_output=True,
        )
    listing = subprocess.run(
        [
            sys.executable,
            "-c",
            "import json, sys\n"
            f"sys.path.insert(0, {str(Path(__file__).resolve().parents[2])!r})\n"
            "from tests.pipeline import results\n"
            "nodeids, status = results.collect(*sys.argv[1:])\n"
            "open('nodeids', 'w').write(json.dumps([status, nodeids]))",
            *pytest_here[3:],
            "a",
            "b",
        ],
        cwd=tmp_path,
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )
    assert listing.returncode == 0, listing.stderr
    status, nodeids = json.loads((tmp_path / "nodeids").read_text())

    assert status == 0
    assert len(nodeids) == 2 * (16 + 3 + 4 + 2)
    collected = Counter(results.as_junit(nodeid) for nodeid in nodeids)
    assert results.problems([results.read(tmp_path, 1), results.read(tmp_path, 2)], collected) == []


@pytest.mark.parametrize("whole", [True, False])
def test_the_command_merges_the_parts_and_its_exit_status_is_the_verdict(
    tmp_path, monkeypatch, capsys, whole
):
    write(tmp_path, 1, NODEIDS[:3])
    write(tmp_path, 2, NODEIDS[3:] if whole else NODEIDS[4:])
    monkeypatch.setattr(results, "collect", lambda: (NODEIDS, 0))
    merged = tmp_path / "part-9.xml"

    assert results.main([str(tmp_path), "2", str(merged)]) == (0 if whole else 1)

    printed = capsys.readouterr()
    assert printed.out.startswith(f"## Tests: {'every test ran once' if whole else 'FAILED'}\n")
    assert f"| the suite | {len(NODEIDS)} |" in printed.out
    # The one file with three tests of 4.2 seconds; the others take less than ten.
    assert '    "tests/a/test_one.py": 13,\n' in printed.err
    assert '"tests/b/' not in printed.err
    assert results.read(tmp_path, 9).tests.total() == (6 if whole else 5)


def test_a_suite_that_cannot_be_collected_is_bad(tmp_path, monkeypatch, capsys):
    write(tmp_path, 1, NODEIDS)
    monkeypatch.setattr(results, "collect", lambda: (NODEIDS, 2))

    assert results.main([str(tmp_path), "1", str(tmp_path / "merged.xml")]) == 1
    assert "could not be collected" in capsys.readouterr().out


def test_the_device_matrix_reads_the_merged_file_as_it_reads_one_run(tmp_path):
    """A capability's cases may fall into any part."""
    devices = [
        f"tests/devices/test_models.py::test_{name}[{case}]"
        for name, capability in matrix.CAPABILITIES.items()
        for device in capability.applies
        for case in capability.test_ids(device)
    ]
    whole, split = tmp_path / "whole", tmp_path / "split"
    for directory, parts in ((whole, [devices]), (split, [devices[::2], devices[1::2]])):
        directory.mkdir()
        for number, tests in enumerate(parts, 1):
            write(directory, number, tests)
        read = [results.read(directory, number) for number in range(1, len(parts) + 1)]
        results.merge(read).write(directory / "merged.xml")

    built = matrix.build(split / "merged.xml")
    assert built.cells == matrix.build(whole / "part-1.xml").cells
    assert not built.gaps
    assert matrix.build(split / "part-1.xml").gaps
