"""The results of the test suite's parts, put together and held against the suite itself.

The pipeline's job `test` runs it once every part has ended::

    uv run --locked python -m tests.pipeline.results <directory> <parts> <merged.xml>

The directory holds ``part-<K>.xml``, the JUnit XML pytest wrote in part K of ``<parts>``
(``shard.py``). This collects the whole suite once more, on its own and without ``--part``, and
compares: every test collected has a result in exactly one part. A test that ran in none (a file
the split lost, a part that ended early, a part that ran nothing), one that ran in two and a
result of a test the suite does not have each fail it, whatever the parts' own jobs said.

It writes the results of all parts into ``<merged.xml>``, as one run of the suite would have
written them, for what reads them (``tests/devices/matrix.py``), and prints a table for the job
summary, then, to standard error, the slowest tests and the time of each long file, from
which ``SECONDS`` in ``shard.py`` is taken.
"""

from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from _pytest.junitxml import bin_xml_escape, mangle_test_address

from tests.pipeline import shard

SHOWN = 50
"""How many tests a problem names; the count is always given."""

type Test = tuple[str, str]
"""A test as JUnit XML names it: its class (the file, dotted) and its name with the parameters."""


def as_junit(nodeid: str) -> Test:
    """The test ``nodeid`` as pytest writes it into JUnit XML."""
    names = mangle_test_address(nodeid)
    return bin_xml_escape(".".join(names[:-1])), bin_xml_escape(names[-1])


@dataclass
class Part:
    """What one part ran."""

    number: int
    suites: list[ET.Element] = field(default_factory=list)
    tests: Counter[Test] = field(default_factory=Counter)
    seconds: dict[Test, float] = field(default_factory=dict)
    failed: int = 0
    skipped: int = 0
    missing: bool = False


def read(directory: Path, number: int) -> Part:
    part = Part(number)
    path = directory / f"part-{number}.xml"
    if not path.is_file():
        part.missing = True
        return part
    root = ET.parse(path).getroot()  # noqa: S314  (our own pytest output)
    part.suites = list(root.iter("testsuite"))
    for case in root.iter("testcase"):
        test = (case.get("classname", ""), case.get("name", ""))
        part.tests[test] += 1
        part.seconds[test] = part.seconds.get(test, 0.0) + float(case.get("time", "0"))
        part.failed += case.find("failure") is not None or case.find("error") is not None
        part.skipped += case.find("skipped") is not None
    return part


def merge(parts: Iterable[Part]) -> ET.ElementTree:
    """The results of every part in one document."""
    root = ET.Element("testsuites")
    for part in parts:
        root.extend(part.suites)
    return ET.ElementTree(root)


def _named(tests: Iterable[Test]) -> list[str]:
    names = sorted(f"{classname}::{name}" for classname, name in tests)
    shown = [f"  - `{name}`" for name in names[:SHOWN]]
    return shown + ([f"  - and {len(names) - SHOWN} more"] if len(names) > SHOWN else [])


def problems(parts: Sequence[Part], collected: Counter[Test]) -> list[str]:
    """Every way in which the parts are not the suite, each test once, as lines of Markdown."""
    found: list[str] = []
    for part in parts:
        if part.missing:
            found.append(f"- part {part.number} left no results")
        elif not part.tests:
            found.append(f"- part {part.number} ran no test")
        if part.failed:
            found.append(f"- part {part.number}: {part.failed} failed")
    if not collected:
        found.append("- the suite has no test")
    ran: Counter[Test] = Counter()
    for part in parts:
        ran += part.tests
    for text, tests in (
        ("in no part's results", [test for test in collected if not ran[test]]),
        (
            "in more results than the suite has such tests",
            [test for test in collected if ran[test] > collected[test]],
        ),
        (
            "in fewer results than the suite has such tests",
            [test for test in collected if 0 < ran[test] < collected[test]],
        ),
        ("in the results but not in the suite", [test for test in ran if test not in collected]),
    ):
        if tests:
            found.append(f"- tests {text}: {len(tests)}")
            found += _named(tests)
    return found


def summary(parts: Sequence[Part], collected: Counter[Test], found: Sequence[str]) -> str:
    lines = [
        f"## Tests: {'FAILED' if found else 'every test ran once'}",
        "",
        "| Part | Tests | Failed | Skipped | Seconds of tests |",
        "|---|---|---|---|---|",
    ]
    lines += [
        f"| {part.number} | {part.tests.total()} | {part.failed} | {part.skipped} "
        f"| {sum(part.seconds.values()):.0f} |"
        for part in parts
    ]
    lines += [f"| the suite | {collected.total()} | | | |", ""]
    if found:
        lines += [*found, ""]
    return "\n".join(lines) + "\n"


def times(parts: Sequence[Part], files: dict[Test, str], slowest: int = 30) -> str:
    """The slowest tests, and the long files' seconds as ``SECONDS`` lists them."""
    by_test = {test: took for part in parts for test, took in part.seconds.items()}
    by_file: defaultdict[str, float] = defaultdict(float)
    for test, took in by_test.items():
        by_file[files.get(test, test[0])] += took
    lines = [f"The slowest {slowest} tests, in seconds:"]
    ranked = sorted(by_test.items(), key=lambda item: -item[1])[:slowest]
    lines += [f"{took:8.2f} {classname}::{name}" for (classname, name), took in ranked]
    lines += ["", "The seconds of each file that takes ten or more (SECONDS in shard.py):"]
    lines += [
        f'    "{file}": {took:.0f},'
        for file, took in sorted(by_file.items())
        if took >= shard.LISTED_FROM
    ]
    return "\n".join(lines) + "\n"


class Collected:
    """A pytest plugin that keeps the tests a collection finds, and the file of each."""

    def __init__(self) -> None:
        self.nodeids: list[str] = []

    def pytest_collection_finish(self, session: pytest.Session) -> None:
        self.nodeids = [item.nodeid for item in session.items]


def collect(*arguments: str) -> tuple[list[str], int]:
    """Every test of the suite as pytest names it, and the exit status of the collection."""
    plugin = Collected()
    options = ["--collect-only", "-qq", "--disable-warnings", "-p", "no:cacheprovider"]
    status = pytest.main([*options, *arguments], plugins=[plugin])
    return plugin.nodeids, int(status)


def main(argv: Sequence[str]) -> int:
    if len(argv) != 3 or not argv[1].isdigit():
        sys.stderr.write("usage: python -m tests.pipeline.results DIRECTORY PARTS MERGED.XML\n")
        return 2
    directory, count, merged = Path(argv[0]), int(argv[1]), Path(argv[2])
    shard.parse(f"{count}/{count}")
    parts = [read(directory, number) for number in range(1, count + 1)]
    merge(parts).write(merged, encoding="utf-8", xml_declaration=True)

    standard_output, sys.stdout = sys.stdout, sys.stderr
    try:
        nodeids, status = collect()
    finally:
        sys.stdout = standard_output
    files = {as_junit(nodeid): nodeid.split("::", 1)[0] for nodeid in nodeids}
    collected = Counter(as_junit(nodeid) for nodeid in nodeids)
    found = problems(parts, collected)
    if status != 0:
        found.insert(0, f"- the suite could not be collected: pytest's exit status {status}")
    sys.stdout.write(summary(parts, collected, found))
    sys.stderr.write(times(parts, files))
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
