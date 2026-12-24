"""Every work package's file has its head, its number and what it names (work package 61, D6).

The rules are shown on made-up files, each test breaking one thing; the last tests run them on the
repository's own files.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.docs import packages

CONCEPT = """\
# A made-up concept

## 4. Architecture

### 4.5 Contracts

## 10. Security
"""

FIRST = """\
# WP1 — The first one

**State:** built (#2).

**Depends on:** —

**Implementer:** Sonnet 5.5, high. **Reviewer:** Opus 5.5, high. **Why this level:** Plain work.

## Deliverables
"""

SECOND = """\
# WP2 — The second one

**State:** planned.

**Depends on:** 1; step 1 of 84

**Reads:** 4.5, 10

**Implementer:** Opus 5.5, high (the owner asked). **Reviewer:** Fable 5.2, high, who reads it all.

```
# a comment in code, not a heading
```

## Deliverables

### Part one
"""


def files(tmp_path: Path, *, concept: str = CONCEPT, **texts: str) -> list[str]:
    """What the check says of a directory with these files (default: two that are right)."""
    directory = tmp_path / "work-packages"
    directory.mkdir(parents=True)
    path = tmp_path / "concept.md"
    path.write_text(concept, encoding="utf-8")
    written = {"001-first.md": FIRST, "002-second.md": SECOND}
    written |= {name.replace("_", "-") + ".md": text for name, text in texts.items()}
    for name, text in written.items():
        if text:
            (directory / name).write_text(text, encoding="utf-8")
    return packages.check(directory, path)


def test_right_files_have_no_problem(tmp_path: Path) -> None:
    assert files(tmp_path) == []


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("**State:** planned.\n\n", "", "no line **State:**"),
        ("**Depends on:** 1; step 1 of 84\n\n", "", "no line **Depends on:**"),
        ("**Reads:** 4.5, 10\n\n", "", "no line **Reads:**"),
        ("**Implementer:**", "**Builder:**", "no line **Implementer:**"),
        (
            "**State:** planned.\n\n**Depends on:** 1; step 1 of 84",
            "**Depends on:** 1\n\n**State:** planned.",
            "not in the order",
        ),
        ("planned.", "waiting.", "does not begin with"),
        ("planned.", "built, in review.", '"in review"'),
        ("planned.", "built; In Review", '"in review"'),
        (" **Reviewer:** Fable 5.2, high, who reads it all.", "", "names no **Reviewer:**"),
        ("1; step 1 of 84", "1 and 3", "Depends on is not"),
        ("1; step 1 of 84", "1, 9", "work package 9, which there is not"),
        ("4.5, 10", "the contracts", "Reads is not"),
        ("4.5, 10", "4.5, 4.9", "section 4.9, which there is not"),
        ("# WP2 —", "# WP3 —", "the heading says WP3, the name 2"),
        ("# WP2 — The", "## WP2 — The", "the first line is not"),
        ("## Deliverables", "# Deliverables", "not exactly one heading of the first level"),
        ("## Deliverables\n\n### Part one", "### Deliverables", "a heading level is skipped"),
    ],
)
def test_each_fault_is_named(tmp_path: Path, old: str, new: str, message: str) -> None:
    assert SECOND.count(old) == 1
    problems = files(tmp_path, **{"002_second": SECOND.replace(old, new)})
    assert any(message in problem and "002-second.md" in problem for problem in problems), problems


@pytest.mark.parametrize("state", ["built (#3).", "dropped."])
def test_what_is_not_open_needs_no_reads(tmp_path: Path, state: str) -> None:
    text = SECOND.replace("planned.", state).replace("**Reads:** 4.5, 10\n\n", "")
    assert files(tmp_path, **{"002_second": text}) == []


@pytest.mark.parametrize("state", ["outline: waits.", "partly built: step 1."])
def test_every_open_state_needs_reads(tmp_path: Path, state: str) -> None:
    text = SECOND.replace("planned.", state).replace("**Reads:** 4.5, 10\n\n", "")
    assert any("**Reads:**" in problem for problem in files(tmp_path, **{"002_second": text}))


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("planned.", "partly built: what came in reviews is done."),
        ("4.5, 10", "4.5, 10; step 3 the whole concept"),
    ],
)
def test_what_only_looks_like_a_fault_passes(tmp_path: Path, old: str, new: str) -> None:
    assert files(tmp_path, **{"002_second": SECOND.replace(old, new)}) == []


def test_a_built_package_needs_no_reviewer(tmp_path: Path) -> None:
    text = SECOND.replace("planned.", "built (#3).").replace(
        " **Reviewer:** Fable 5.2, high, who reads it all.", ""
    )
    assert files(tmp_path, **{"002_second": text}) == []


def test_a_number_taken_twice_is_named(tmp_path: Path) -> None:
    problems = files(tmp_path, **{"002_another": SECOND})
    assert problems == ["002-second.md: 002-another.md has the same number"]


def test_a_name_without_three_digits_is_named(tmp_path: Path) -> None:
    problems = files(tmp_path, **{"3_third": SECOND})
    assert problems == ["3-third.md: the name is not like 061-planning-documents.md"]


def test_the_overview_has_the_cells_and_open_only_what_is_not_built(tmp_path: Path) -> None:
    assert files(tmp_path) == []
    found = packages.read(tmp_path / "work-packages")

    assert packages.overview(found).splitlines()[2:] == [
        "| 1 | The first one | built (#2). | — | Sonnet 5.5, high | Opus 5.5, high |",
        "| 2 | The second one | planned. | 1; step 1 of 84 | Opus 5.5, high | Fable 5.2, high |",
    ]
    assert packages.overview(found, open_only=True).splitlines()[2:] == [
        "| 2 | The second one | planned. | 1; step 1 of 84 | Opus 5.5, high | Fable 5.2, high |"
    ]
    assert [p.why for p in found] == ["Plain work.", ""]


def test_the_repositorys_files_are_right() -> None:
    assert packages.check() == []
    assert {1, 33, 61} <= {p.number for p in packages.read()}


def test_by_hand_it_prints_the_overview(capsys: pytest.CaptureFixture[str]) -> None:
    is_open = re.compile(r"^\*\*State:\*\* (outline|planned|partly built)", re.MULTILINE)
    expected = [
        int(path.name[:3])
        for path in sorted(packages.DIRECTORY.glob("*.md"))
        if is_open.search(path.read_text(encoding="utf-8"))
    ]

    assert packages.main(["--open"]) == 0

    rows = capsys.readouterr().out.splitlines()[2:]
    assert [int(row.split("|")[1]) for row in rows] == expected


@pytest.mark.parametrize(
    ("state", "mark", "message"),
    [
        ("planned.", "2", None),
        ("partly built: step 1.", "2", None),
        ("outline: waits.", "N", "a mark says (work package N) instead of"),
        ("built (#3).", "2", "work package 2 is built, and is still marked"),
        ("dropped.", "2", "work package 2 is dropped, and is still marked"),
        ("planned.", "9", "names work package 9, which there is not"),
        ("planned.", "2 and 3", "a mark says (work package 2 and 3) instead of"),
    ],
)
def test_a_mark_of_the_concept_names_a_package_that_is_not_built(
    tmp_path: Path, state: str, mark: str, message: str | None
) -> None:
    marked = f"{CONCEPT}\n**Planned (work package {mark}).** Something.\n"
    problems = files(tmp_path, concept=marked, **{"002_second": SECOND.replace("planned.", state)})

    assert [problem for problem in problems if "concept.md" in problem] == (
        [] if message is None else [problem for problem in problems if message in problem]
    )
    assert message is None or any(message in problem for problem in problems)


@pytest.mark.parametrize("form", ["work packages 2 and 3", "WP2", "work package"])
def test_a_mark_in_another_form_is_a_fault(tmp_path: Path, form: str) -> None:
    problems = files(tmp_path, concept=f"{CONCEPT}\n**Planned ({form}).** Something.\n")

    assert any(f"a mark says ({form}) instead of" in problem for problem in problems), problems


def test_the_concepts_head_may_say_once_what_a_mark_looks_like(tmp_path: Path) -> None:
    example = "What is not built begins with **Planned (work package N).**\n"
    title, rest = CONCEPT.split("\n", 1)

    once = files(tmp_path / "once", concept=f"{title}\n{example}{rest}")
    twice = files(tmp_path / "twice", concept=f"{title}\n{example}{example}{rest}")

    assert not [problem for problem in once if "concept.md" in problem]
    assert [problem for problem in twice if "concept.md" in problem]


def test_a_marks_fault_is_named_beside_a_files(tmp_path: Path) -> None:
    marked = f"{CONCEPT}\n**Planned (work package 9).** Something.\n"
    broken = SECOND.replace("planned.", "waiting.")

    problems = files(tmp_path, concept=marked, **{"002_second": broken})

    assert any("does not begin with" in problem for problem in problems), problems
    assert any("concept.md: a mark names work package 9" in problem for problem in problems)
