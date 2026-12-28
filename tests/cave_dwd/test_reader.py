"""What is read of the DWD's attributes (rules U1, U2, U9), without Home Assistant."""

from __future__ import annotations

import string
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from custom_components.cave_dwd.reader import KIND_OF_CODE, last_update, plain_text, read

START = datetime(2030, 7, 1, 12, tzinfo=UTC)

# Rule U1's table, written out.
TABLE = {
    "storm": [51, 52, 53, 54, 55, 56],
    "thunderstorm": [*range(31, 50), 90, 91, 92, 93, 94, 95, 96],
    "rain": [61, 62, 63, 64, 65, 66],
    "ice": [84, 85, 86, 87],
    "frost": [22, 82],
    "heat": [247, 248],
    "snow": [70, 71, 72, 73, 74, 75, 76],
    "thaw": [88, 89],
}


def attributes(**changed: Any) -> dict[str, Any]:
    fields = {
        "type": 51,
        "level": 2,
        "start": START,
        "end": START + timedelta(hours=2),
        "headline": "Amtliche WARNUNG vor STURM",
        "description": "Boeen.",
    } | changed
    return {"warning_count": 1} | {f"warning_1_{key}": value for key, value in fields.items()}


@pytest.mark.parametrize(("kind", "code"), [(k, c) for k, codes in TABLE.items() for c in codes])
def test_every_code_of_the_table_has_its_kind(kind: str, code: int) -> None:
    ((found),) = read(attributes(type=code), advance=False)
    assert found.kind == kind


def test_the_table_has_no_code_beyond_the_rules() -> None:
    assert sorted(KIND_OF_CODE) == sorted(c for codes in TABLE.values() for c in codes)


@pytest.mark.parametrize("code", [0, 1, 21, 23, 57, 59, 97, 100, 246, 249, "51", None, True])
def test_every_other_code_is_other(code: object) -> None:
    ((found),) = read(attributes(type=code), advance=False)
    assert found.kind == "other"


@pytest.mark.parametrize(
    "changed",
    [
        {"type": 98},
        {"type": 99},
        {"start": None},
        {"start": "soon"},
        {"start": datetime(2030, 7, 1, 12)},  # no zone
        {"end": None},
        {"end": 5},
        {"end": START},  # a cancellation: ends when it starts
        {"end": START - timedelta(hours=1)},
        {"headline": "AUFHEBUNG der WARNUNG vor STURM"},
        {"headline": "  Aufhebung der Vorabinformation"},
        {"level": 0},
        {"level": 5},
        {"level": "2"},
        {"level": True},
        {"level": None},
    ],
)
def test_what_is_no_warning(changed: dict[str, Any]) -> None:
    assert read(attributes(**changed), advance=False) == ()


@pytest.mark.parametrize("count", [None, "1", True, -1, 0])
def test_a_strange_count_reads_nothing(count: object) -> None:
    assert read(attributes() | {"warning_count": count}, advance=False) == ()


def test_a_huge_count_is_bounded() -> None:
    assert len(read(attributes() | {"warning_count": 10**9}, advance=False)) == 1


def test_the_advance_sensors_warnings_are_advance_information() -> None:
    ((found),) = read(attributes(), advance=True)
    assert found.advance
    assert found.start == START


def test_times_given_as_text_are_read() -> None:
    ((found),) = read(
        attributes(start="2030-07-01T14:00:00+02:00", end="2030-07-01T16:00:00+02:00"),
        advance=False,
    )
    assert (found.start, found.end) == (START, START + timedelta(hours=2))


def test_the_text_is_folded_cut_and_made_plain() -> None:
    hostile = (
        "**bold** <b>x</b> [link](https://example.org) www.example.org a@example.org "
        "{{ 7*7 }} {% if %}\n\n# head\u202e\x00"
    )
    text = plain_text("Kopf", hostile + "y" * 10_000)

    assert "\n" not in text
    assert "\u202e" not in text
    assert "\x00" not in text
    # Every punctuation mark is escaped, so nothing is Markdown, HTML, a link or an address.
    for index, char in enumerate(text):
        if char in string.punctuation and char != "\\":
            assert text[index - 1] == "\\", (index, char)
    assert len(text.replace("\\", "")) <= 500
    assert text.startswith("Kopf \\*\\*bold\\*\\*")
    assert "https://" not in text
    assert "www." not in text


def test_a_cut_text_ends_in_a_sign_that_says_so() -> None:
    assert plain_text("y" * 500) == "y" * 500
    assert plain_text("y" * 501) == "y" * 499 + "\N{HORIZONTAL ELLIPSIS}"
    assert plain_text("y" * 498, "zz") == "y" * 498 + "\N{HORIZONTAL ELLIPSIS}"


def test_characters_that_do_not_show_vanish() -> None:
    assert plain_text("Ge\N{SOFT HYPHEN}wit\N{ZERO WIDTH SPACE}ter") == "Gewitter"
    assert plain_text("Ge\N{ZERO WIDTH SPACE} \N{RIGHT-TO-LEFT OVERRIDE} \nwitter") == "Ge witter"
    assert plain_text("e" + "\u0301" * 5) == "e\u0301\u0301"


def test_the_words_are_cleaned_then_cut_then_escaped() -> None:
    # Cut after the escaping, a text would be shorter and could end in half an escape.
    assert plain_text("*" * 501) == "\\*" * 499 + "\N{HORIZONTAL ELLIPSIS}"
    # Cut before it is cleaned, what does not show would use up the room.
    assert plain_text("\N{ZERO WIDTH SPACE}" * 600 + "Sturm") == "Sturm"


def test_no_text_is_an_empty_text() -> None:
    assert plain_text(None, 5, "") == ""


def test_the_time_of_the_answer() -> None:
    assert last_update({"last_update": START}) == START
    assert last_update({}) is None
