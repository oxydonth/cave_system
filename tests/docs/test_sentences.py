"""The form of the concept (tests/docs/sentences.py, work package 61, D14 and D16).

The first test runs on the real concept. The others run on made-up lines: what is broken, what
must stay whole, where the script stops instead of guessing, and what a merge gone wrong leaves.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.docs import sentences

# Makes every line of an example longer than the limit, in a sentence of its own words.
PAD = "and it goes on " * 14
FIRST = f"The first sentence is long {PAD}to the end."


def test_the_concept_has_one_sentence_per_line() -> None:
    assert sentences.faults(sentences.CONCEPT.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize(
    "second",
    [
        "The second is short.",
        "`cave apply` reads it.",
        "**Never** twice.",
        "(See below.)",
        '"Quoted" words.',
    ],
)
def test_a_long_line_is_broken_after_each_sentence(second: str) -> None:
    text = f"{FIRST} {second} A third one.\n"

    assert sentences.long_lines(text) == [1]
    assert sentences.rewrite(text) == f"{FIRST}\n{second}\nA third one.\n"


@pytest.mark.parametrize(
    ("first", "indent"),
    [("- ", "  "), ("12. ", "    "), ("  - ", "    "), ("", "")],
)
def test_the_lines_of_a_list_item_stay_in_it(first: str, indent: str) -> None:
    text = f"{first}{FIRST} Another one.\n"

    assert sentences.rewrite(text) == f"{first}{FIRST}\n{indent}Another one.\n"


@pytest.mark.parametrize(
    "line",
    [
        f"It ends on 24. December {PAD}and stays one line.",
        f"Rooms, e.g. Kitchens {PAD}and more, i.e. All of them.",
        f"Zum Beispiel z.B. Küchen {PAD}etc. Then No. Seven of Mr. Smith.",
        f"#303 is one long sentence {PAD}here.",
        f"> A quote of one long sentence {PAD}here.",
        f"A span `is. Never` broken {PAD}even here.",
        f"A [link to this. And that](other.md) is whole {PAD}here.",
        f"A small letter follows. so this is one sentence {PAD}here.",
        f"- **Healthy.** Every container runs {PAD}here.",
        f"**The `.env` file.** It is written by init {PAD}here.",
        f"| A row. Of a table {PAD}| stays. Whole |",
        "Short lines. Stay as they are.",
    ],
)
def test_what_must_stay_whole(line: str) -> None:
    text = f"{line}\n"

    assert sentences.rewrite(text) == text
    assert sentences.faults(text) == []


@pytest.mark.parametrize(
    "block",
    [
        f"```sh\n{FIRST} In code.\n```\n",
        f"~~~\n```\n{FIRST} In code.\n~~~\n",
        f"A paragraph.\n\n    {FIRST} In code.\n",
        f"- An item.\n\n      {FIRST} In code.\n",
    ],
)
def test_code_is_left_alone(block: str) -> None:
    assert sentences.rewrite(block) == block


def test_the_second_paragraph_of_an_item_is_not_code() -> None:
    text = f"  - An item.\n\n    {FIRST} Another one.\n"

    assert sentences.rewrite(text) == f"  - An item.\n\n    {FIRST}\n    Another one.\n"


def test_a_second_run_changes_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "concept.md"
    path.write_text(f"# Title\n\n- {FIRST} Another one.\n", encoding="utf-8")

    assert sentences.main([], path=path) == 1
    assert "concept.md line 3 is longer than 200 characters" in capsys.readouterr().out
    assert sentences.main(["--write"], path=path) == 0
    once = path.read_bytes()
    assert once == f"# Title\n\n- {FIRST}\n  Another one.\n".encode()
    assert sentences.main(["--write"], path=path) == 0
    assert path.read_bytes() == once


def test_the_fault_names_the_command_that_repairs_it() -> None:
    [fault] = sentences.faults(f"{FIRST} Another one.\n")

    assert fault.endswith("repair: uv run python tests/docs/sentences.py --write")


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        (f"{FIRST} Another one.\n\n```sh\ncave up\n", "line 3: a code block that never ends"),
        (f"{FIRST} A `span that\ngoes on`.\n", "line 1: a backtick without its partner"),
        (f"{FIRST} <!-- A. Comment -->\n", "line 1: a comment"),
        (f"> {FIRST} Quoted.\n", "line 1: a long heading, quote or HTML line with more than one"),
        (f"#303 {FIRST} Another one.\n", "has to be broken by hand"),
        (f"| A | B |\n|---|---|\n{FIRST} A row.\n", "line 3: text directly below a table"),
        (f"{FIRST} Another one.\r\n", "carriage returns"),
    ],
)
def test_it_stops_and_writes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str, reason: str
) -> None:
    path = tmp_path / "concept.md"
    path.write_bytes(text.encode())

    assert sentences.main(["--write"], path=path) == 1
    assert reason in capsys.readouterr().out
    assert path.read_bytes() == text.encode()


TWICE = (
    "This sentence is what a merge leaves behind twice, once from each side of it, "
    "and it is long enough that nobody wrote it twice on purpose."
)


@pytest.mark.parametrize(
    ("text", "lines"),
    [
        (f"{TWICE}\n{TWICE}\n", "1 and 2"),
        (f"- {TWICE}\n\nElsewhere. {TWICE}\n", "1 and 3"),
        # Once over two lines, once on one.
        (f"{TWICE}\n\n" + TWICE.replace("of it, ", "of it,\n") + "\n", "1 and 3"),
        # Each begins in the middle of a paragraph, on its second line.
        (f"One.\nTwo. {TWICE}\n\nThree.\n{TWICE}\n", "2 and 5"),
    ],
)
def test_a_long_sentence_that_stands_twice_fails(text: str, lines: str) -> None:
    [fault] = sentences.faults(text)

    assert fault == (
        f"docs/concept.md has this sentence twice (lines {lines}), keep the one that holds "
        f"or word one of them differently: {TWICE}"
    )


@pytest.mark.parametrize(
    "text",
    [
        f"{TWICE}\n",
        "A short sentence may stand twice.\nA short sentence may stand twice.\n",
        f"| {TWICE} |\n| {TWICE} |\n",
        f"```\n{TWICE}\n{TWICE}\n```\n",
    ],
)
def test_what_may_stand_twice(text: str) -> None:
    assert sentences.faults(text) == []
