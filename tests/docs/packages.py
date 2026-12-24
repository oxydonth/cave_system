"""The work packages' files in docs/work-packages/ (work package 61, D1 to D3 and D6).

Run by hand it prints the overview made from the files' heads, with ``--open`` only the packages
that are not built::

    uv run python tests/docs/packages.py --open

What is wrong with a file goes to standard error, and the exit code is then 1. The same check runs
as a test (``test_packages.py``). docs/work-packages.md says what a file's head holds.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DIRECTORY = ROOT / "docs" / "work-packages"
CONCEPT = ROOT / "docs" / "concept.md"

OPEN = ("outline", "planned", "partly built")
MARK = re.compile(r"\*\*Planned \(([^)]*)\)")
STATE = re.compile(r"(outline|planned|partly built|built|dropped)\b")
FILE_NAME = re.compile(r"(\d{3})-[a-z0-9]+(?:-[a-z0-9]+)*\.md")
TITLE = re.compile(r"# WP(\d+) — (.+)")
DEPENDS = re.compile(r"(—|\d+(?:, \d+)*)(?:;\s.+)?")
READS = re.compile(r"(\d+(?:\.\d+)?(?:, \d+(?:\.\d+)?)*)(?:;\s.+)?")
MODEL = r"(?:Sonnet|Opus|Fable) \d\.\d, (?:extra-high|high|medium|low)(?: effort)?"
CELL = re.compile(rf"{MODEL}(?: \(step \d\)(?:; {MODEL} \(step \d\))?)?")
SECTION = re.compile(r"#{2,3} (\d+(?:\.\d+)?)\.? ")
FENCE = re.compile(r"\s*(```|~~~)")


@dataclass(frozen=True)
class Package:
    number: int
    title: str
    state: str
    depends: str
    reads: str | None
    implementer: str
    reviewer: str
    why: str


def headings(text: str) -> list[str]:
    """The heading lines of a Markdown text, without those of code blocks."""
    found: list[str] = []
    fence: str | None = None
    for line in text.splitlines():
        marker = FENCE.match(line)
        if marker:
            fence = marker[1] if fence is None else None if marker[1] == fence else fence
        elif fence is None and re.match(r"#{1,6} ", line):
            found.append(line)
    return found


def head_of(text: str) -> dict[str, str]:
    """The lines of the head below the heading, by their label, in the order they stand in."""
    head: dict[str, str] = {}
    lines = text.split("\n")[1:]
    for empty, line in zip(lines[::2], lines[1::2], strict=False):
        match = re.fullmatch(r"\*\*(State|Depends on|Reads|Implementer):\*\* (.+)", line)
        if empty or not match or match[1] in head:
            break
        head[match[1]] = match[2]
        if match[1] == "Implementer":
            break
    return head


def cell(value: str) -> str:
    """The model and effort of an implementer or reviewer, without what is said about them."""
    value = re.sub(r"\((step \d), [^)]*\)", r"(\1)", value)
    match = CELL.match(value)
    return match[0] if match else value.rstrip(".")


def parse(number: int, text: str) -> Package:
    head = head_of(text)
    who, _, why = head.get("Implementer", "").partition(" **Why this level:** ")
    implementer, _, reviewer = who.partition(" **Reviewer:** ")
    title = TITLE.fullmatch(text.split("\n", 1)[0])
    return Package(
        number=number,
        title=title[2] if title else "",
        state=head.get("State", ""),
        depends=head.get("Depends on", ""),
        reads=head.get("Reads"),
        implementer=cell(implementer),
        reviewer=cell(reviewer),
        why=why,
    )


def read(directory: Path = DIRECTORY) -> list[Package]:
    return [
        parse(int(match[1]), path.read_text(encoding="utf-8"))
        for path in sorted(directory.glob("*.md"))
        if (match := FILE_NAME.fullmatch(path.name))
    ]


def check(directory: Path = DIRECTORY, concept: Path = CONCEPT) -> list[str]:
    """What is wrong with the files, one message per problem."""
    problems: list[str] = []
    paths = sorted(directory.glob("*.md"))
    sections = {
        match[1]
        for line in headings(concept.read_text(encoding="utf-8"))
        if (match := SECTION.match(line))
    }
    numbers: dict[int, str] = {}
    for path in paths:
        name = FILE_NAME.fullmatch(path.name)
        if not name:
            problems.append(f"{path.name}: the name is not like 061-planning-documents.md")
        elif int(name[1]) in numbers:
            problems.append(f"{path.name}: {numbers[int(name[1])]} has the same number")
        else:
            numbers[int(name[1])] = path.name

    for path in paths:
        if not (name := FILE_NAME.fullmatch(path.name)):
            continue
        text = path.read_text(encoding="utf-8")

        def wrong(message: str, where: str = path.name) -> None:
            problems.append(f"{where}: {message}")

        title = TITLE.fullmatch(text.split("\n", 1)[0])
        if not title:
            wrong("the first line is not a heading like `# WP61 — Title`")
        elif int(title[1]) != int(name[1]):
            wrong(f"the heading says WP{title[1]}, the name {int(name[1])}")
        levels = [len(line) - len(line.lstrip("#")) for line in headings(text)]
        if levels.count(1) != 1:
            wrong("not exactly one heading of the first level")
        if any(after > before + 1 for before, after in pairwise(levels)):
            wrong("a heading level is skipped")

        head = head_of(text)
        state = head.get("State", "")
        required = ["State", "Depends on", "Implementer"]
        if state.startswith(OPEN):
            required.insert(2, "Reads")
        for label in required:
            if label not in head:
                wrong(f"the head has no line **{label}:** in its place")
        order = ["State", "Depends on", "Reads", "Implementer"]
        if list(head) != sorted(head, key=order.index):
            wrong(f"the head's lines are not in the order {order}")
        implementer = head.get("Implementer", "")
        if state.startswith(OPEN) and implementer and "**Reviewer:** " not in implementer:
            wrong("the line **Implementer:** names no **Reviewer:**")
        if "State" in head and not STATE.match(state):
            wrong("the state does not begin with outline, planned, partly built, built or dropped")
        if re.search(r"\bin review\b", state, re.IGNORECASE):
            wrong('the state says "in review": write it as it is after the merge')

        if "Depends on" in head:
            depends = DEPENDS.fullmatch(head["Depends on"])
            if not depends:
                wrong("Depends on is not numbers and commas (then `; words`), or —")
            else:
                for other in re.findall(r"\d+", depends[1]):
                    if int(other) not in numbers:
                        wrong(f"depends on work package {other}, which there is not")
        if "Reads" in head:
            reads = READS.fullmatch(head["Reads"])
            if not reads:
                wrong("Reads is not section numbers and commas (then `; words`)")
            else:
                for section in reads[1].split(", "):
                    if section not in sections:
                        wrong(f"reads concept section {section}, which there is not")
    states = {
        number: head_of((directory / name).read_text(encoding="utf-8")).get("State", "")
        for number, name in numbers.items()
    }
    return problems + check_marks(concept.read_text(encoding="utf-8"), states)


def check_marks(concept: str, states: dict[int, str]) -> list[str]:
    """The concept's marks of what is not built (D17, D18): each names a work package that there
    is and whose state is neither built nor dropped."""
    problems: list[str] = []
    head = concept.split("\n## ", 1)[0]
    explained = MARK.search(head)
    for mark in MARK.finditer(concept):
        # The head of the concept says once what a mark looks like.
        if explained and mark.start() == explained.start() and mark[1] == "work package N":
            continue
        number = re.fullmatch(r"work package (\d+)", mark[1])
        if number is None:
            problems.append(
                f"concept.md: a mark says ({mark[1]}) instead of (work package <number>)"
            )
            continue
        named = number[1]
        if int(named) not in states:
            problems.append(f"concept.md: a mark names work package {named}, which there is not")
        elif states[int(named)].startswith(("built", "dropped")):
            state = states[int(named)].split()[0].rstrip(".,:;")
            problems.append(
                f"concept.md: work package {named} is {state}, and is still marked as planned"
            )
    return problems


def overview(packages: list[Package], open_only: bool = False) -> str:
    rows = [
        "| # | Work package | State | Depends on | Implementer | Reviewer |",
        "|---|---|---|---|---|---|",
    ]
    rows += [
        f"| {p.number} | {p.title} | {p.state} | {p.depends} | {p.implementer} | {p.reviewer} |"
        for p in packages
        if not open_only or p.state.startswith(OPEN)
    ]
    return "\n".join(rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="The overview of the work packages.")
    parser.add_argument("--open", action="store_true", help="only what is not built")
    args = parser.parse_args(argv)
    sys.stdout.write(overview(read(), open_only=args.open) + "\n")
    problems = check()
    sys.stderr.write("".join(f"{problem}\n" for problem in problems))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
