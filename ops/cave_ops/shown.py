"""How a text is made fit to be shown: rules with names (work package 119, concept section 6).

The same file in every package that has a copy (``tests/test_shown.py``). It needs only the
standard library, knows nothing of Home Assistant and runs on Python 3.11.

For what somebody outside wrote, the order is part of the rule: :func:`cleaned`, then
:func:`for_phone` where a phone shows it, then :func:`cut`, then the escaping,
:func:`markdown_stranger`, so that no escape is cut in half. Whether a text may be shown at all
(an address, a code) is asked by the caller before :func:`cut`.
"""

from __future__ import annotations

import re
import string
import unicodedata
from collections.abc import Iterable
from typing import Final

# The most combining marks in a row.
MAX_MARKS: Final = 2
_CUT: Final = "\N{HORIZONTAL ELLIPSIS}"
# What could begin an HTML entity, which the phone app of Android reads. The lookbehind changes no
# result; without it a long run of "&" would take quadratic time.
_ENTITY: Final = re.compile(r"(?<!&)&+(?=#|[^\W\d_])")
# The signs that format Markdown or HTML where the owner's own names are read.
_OWN: Final = "\\*_[]<>&`~#|"


def one_line(text: str) -> str:
    """Every run of white space folded into one blank, none at the ends."""
    return " ".join(text.split())


def _few_marks(chars: Iterable[str]) -> str:
    """Without every combining mark after the second in a row."""
    kept: list[str] = []
    marks = 0
    for char in chars:
        marks = marks + 1 if unicodedata.category(char)[0] == "M" else 0
        if marks <= MAX_MARKS:
            kept.append(char)
    return "".join(kept)


def cleaned(text: str) -> str:
    """One line without characters of the Unicode category C (control, format, direction,
    private use, unassigned) and without more than ``MAX_MARKS`` combining marks in a row.

    Folded first, because a line break and a tab are of category C and would otherwise join two
    words; folded again, because what is taken out can leave two blanks side by side."""
    kept = (char for char in one_line(text) if unicodedata.category(char)[0] != "C")
    return one_line(_few_marks(kept))


def for_phone(text: str) -> str:
    """For a message to a phone, which may read HTML: without angle brackets, and without any
    "&" that could begin an entity. Marks that only a bracket held apart are counted again."""
    kept = _few_marks(char for char in text if char not in "<>")
    return _ENTITY.sub("", one_line(kept))


def cut(text: str, longest: int) -> str:
    """At most ``longest`` characters, the last one "…" when something is missing."""
    if len(text) <= longest:
        return text
    return text[: longest - 1].rstrip() + _CUT


def _escaped(text: str, signs: str) -> str:
    return "".join(f"\\{char}" if char in signs else char for char in text)


def markdown_own(text: str) -> str:
    """One of the owner's names where Markdown is read."""
    return _escaped(one_line(text), _OWN)


def markdown_stranger(text: str) -> str:
    """A stranger's text where Markdown is read: every ASCII punctuation mark escaped, so that no
    formatting, link, address, HTML or template works."""
    return _escaped(text, string.punctuation)
