"""The form of the concept: one sentence per line (work package 61, D14 and D16).

A line of ``docs/concept.md`` with more than 200 characters, outside tables and code, is broken
after each sentence. A single line break shows as a space, so the page reads as before, and two
pull requests rarely change the same line. Run it from the repository root:

    uv run python tests/docs/sentences.py            names the lines that break the form
    uv run python tests/docs/sentences.py --write    repairs them

``tests/docs/test_sentences.py`` runs the check in the pipeline. It also fails when a sentence of
more than 120 characters stands twice, which is what a merge gone wrong leaves behind; ``--write``
does not repair that, somebody has to choose.

**Where a sentence ends:** ``.``, ``?`` or ``!``, with what closes it (``)``, ``"``, ``**``),
before a space and something a sentence begins with: a capital, a code span, bold, or a bracket or
quote before one of these. Never after a digit (``24. December`` would begin a numbered list),
after an abbreviation (``e.g.``), inside a code span or a link, or after a bold label that opens a
line (``**Healthy.** Every container``).

**It stops** instead of guessing: at a code block that never ends, and at a long line it cannot
break safely (a code span that goes over the line's end, a comment, a quote or HTML).
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONCEPT = ROOT / "docs" / "concept.md"
REPAIR = "uv run python tests/docs/sentences.py --write"
# The longest line that may hold more than one sentence.
WIDTH = 200
# A longer sentence that stands twice was not written twice on purpose.
TWICE = 120

ABBREVIATIONS = (
    *("e.g.", "i.e.", "z.B.", "etc.", "vs.", "cf.", "ca.", "approx."),
    *("St.", "Dr.", "Mr.", "Nr.", "No."),
)
_BEGIN = r"(?:[A-ZÄÖÜ]|`|\*\*(?=[^\s*]))"
BREAK = re.compile(
    r"(?<![0-9])[.?!]"
    r"(?P<closing>(?:\*\*|__|[)\]\"'\u201d\u2019*_])*)"
    r"(?P<space> +)"
    rf"(?=[(\[\"“„]*{_BEGIN})"
)
FENCE = re.compile(r"^ *(```+|~~~+)")
MARKER = re.compile(r"^( *)([-*+]|\d{1,9}[.)])( +)")
LABEL = re.compile(r"\*\*(?:(?!\*\*).)+\*\*")
LINK = re.compile(r"!?\[(?:[^\[\]]|\[[^\]]*\])*\]\([^()\s]*(?:\([^()\s]*\))?[^()]*\)")
BACKTICKS = re.compile(r"`+")


class Unexpected(Exception):
    """The text is not what this script can break safely."""


@dataclass(frozen=True, slots=True)
class Line:
    """One line of prose: its number, its text, and whether it goes on the one before."""

    number: int
    text: str
    goes_on: bool


def code_spans(text: str) -> tuple[list[tuple[int, int]], bool]:
    """The code spans of a line, and whether a backtick is left without its partner."""
    runs = list(BACKTICKS.finditer(text))
    spans: list[tuple[int, int]] = []
    alone = False
    index = 0
    while index < len(runs):
        for other in range(index + 1, len(runs)):
            if len(runs[other][0]) == len(runs[index][0]):
                spans.append((runs[index].start(), runs[other].end()))
                index = other + 1
                break
        else:
            alone = True
            index += 1
    return spans, alone


def pieces(line: str) -> list[str]:
    """The sentences of one line, without the indentation of the lines they will be on."""
    spans, _ = code_spans(line)
    # A code span keeps its length, so that the positions stay, and loses what it holds.
    masked = line
    for start, end in spans:
        masked = masked[:start] + "`" + "x" * (end - start - 2) + "`" + masked[end:]
    closed = [match.span() for match in LINK.finditer(masked)]
    marker = MARKER.match(line)
    content = marker.end() if marker else len(line) - len(line.lstrip(" "))
    found: list[str] = []
    start = 0
    for match in BREAK.finditer(masked):
        end = match.end("closing")
        if any(first < match.start() < last for first, last in closed):
            continue
        if masked[: match.start() + 1].endswith(ABBREVIATIONS):
            continue
        if start == 0 and LABEL.fullmatch(masked[content:end]):
            continue
        found.append(line[start:end])
        start = match.end("space")
    found.append(line[start:])
    return found


def prose(text: str) -> Iterator[Line]:
    """The lines that are neither a table, code, a heading, HTML nor a quote."""
    if "\r" in text:
        raise Unexpected("the file has carriage returns")
    fence = ""
    opened = 0
    column = 0  # where the text of the latest list item begins
    before = ""  # what the line before was: "", "prose" or "table"
    for number, line in enumerate(text.split("\n"), start=1):
        marker = FENCE.match(line)
        if fence:
            if marker and marker[1].startswith(fence) and not line[marker.end() :].strip():
                fence = ""
            continue
        if marker:
            fence, opened, before = marker[1], number, ""
            continue
        stripped = line.lstrip(" ")
        indent = len(line) - len(stripped)
        if not stripped:
            before = ""
            continue
        item = MARKER.match(line)
        if stripped.startswith("|") or (before == "table" and not item):
            if not stripped.startswith("|") and len(line) > WIDTH:
                raise Unexpected(f"line {number}: text directly below a table is a row of it")
            before = "table"
            continue
        if not before and not item and indent >= column + 4:
            continue  # an indented code block
        if stripped.startswith(("#", "<", ">")):
            if len(line) > WIDTH and len(pieces(line)) > 1:
                raise Unexpected(
                    f"line {number}: a long heading, quote or HTML line with more than one "
                    "sentence has to be broken by hand"
                )
            before = ""
            continue
        if item:
            column = item.end()
        elif not indent and not before:
            column = 0
        yield Line(number, line, goes_on=before == "prose" and not item)
        before = "prose"
    if fence:
        raise Unexpected(f"line {opened}: a code block that never ends")


def split(line: Line) -> list[str]:
    """The lines that stand in the place of a long one."""
    if len(line.text) <= WIDTH:
        return [line.text]
    if code_spans(line.text)[1]:
        raise Unexpected(f"line {line.number}: a backtick without its partner")
    if "<!--" in line.text:
        raise Unexpected(f"line {line.number}: a comment in a long line")
    first, *rest = pieces(line.text)
    marker = MARKER.match(line.text)
    indent = " " * (marker.end() if marker else len(line.text) - len(line.text.lstrip(" ")))
    return [first, *(indent + piece for piece in rest)]


def rewrite(text: str) -> str:
    """The text in its form; the same words in the same order."""
    lines = text.split("\n")
    new = {line.number: split(line) for line in prose(text)}
    result = "\n".join(
        part for number, line in enumerate(lines, start=1) for part in new.get(number, [line])
    )
    if result.split() != text.split():
        raise Unexpected("the words would not be the same afterwards")
    return result


def long_lines(text: str) -> list[int]:
    """The numbers of the lines that break the form."""
    return [line.number for line in prose(text) if len(split(line)) > 1]


def sentences(text: str) -> Iterator[tuple[int, str]]:
    """Every sentence of the prose, however its paragraph is broken into lines, with the number
    of the line it begins on."""
    paragraph: list[tuple[int, str]] = []

    def cut() -> Iterator[tuple[int, str]]:
        joined = " ".join(part for _, part in paragraph)
        begins: list[tuple[int, int]] = []  # where each line begins in the joined text
        length = 0
        for number, part in paragraph:
            begins.append((length, number))
            length += len(part) + 1
        position = 0
        for sentence in pieces(joined):
            position = joined.index(sentence, position)
            yield max(begin for begin in begins if begin[0] <= position)[1], sentence
            position += len(sentence)

    for line in prose(text):
        if paragraph and not line.goes_on:
            yield from cut()
            paragraph = []
        marker = MARKER.match(line.text)
        part = line.text[marker.end() :] if marker else line.text.strip()
        paragraph.append((line.number, part))
    if paragraph:
        yield from cut()


def repeated(text: str) -> list[tuple[list[int], str]]:
    """The long sentences that stand more than once, each with the lines it stands on."""
    found: dict[str, list[int]] = {}
    for number, sentence in sentences(text):
        found.setdefault(sentence, []).append(number)
    return [
        (numbers, sentence)
        for sentence, numbers in found.items()
        if len(numbers) > 1 and len(sentence) > TWICE
    ]


def faults(text: str, name: str = "docs/concept.md") -> list[str]:
    found = [
        f"{name} line {number} is longer than {WIDTH} characters and has more than one sentence; "
        f"repair: {REPAIR}"
        for number in long_lines(text)
    ]
    found.extend(
        f"{name} has this sentence twice (lines {' and '.join(map(str, numbers))}), keep the one "
        f"that holds or word one of them differently: {sentence}"
        for numbers, sentence in repeated(text)
    )
    return found


def main(argv: list[str] | None = None, *, path: Path = CONCEPT) -> int:
    parser = argparse.ArgumentParser(description="One sentence per line in the concept.")
    parser.add_argument("--write", action="store_true", help="repair the form")
    arguments = parser.parse_args(argv)
    text = path.read_bytes().decode("utf-8")
    try:
        if arguments.write:
            new = rewrite(text)
            if new != text:
                path.write_bytes(new.encode("utf-8"))
            more = new.count("\n") - text.count("\n")
            sys.stdout.write(f"{path.name}: {more} lines more\n")
            text = new
        found = faults(text, path.name)
    except Unexpected as error:
        sys.stdout.write(f"{path.name}: stopped, nothing written: {error}\n")
        return 1
    sys.stdout.write("".join(f"{fault}\n" for fault in found))
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
