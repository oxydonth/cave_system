"""How a text is made fit to be shown (``shown.py``, work package 119): the copies are the same,
and each rule gives for a difficult text what is written here."""

from __future__ import annotations

import ast
import random
import string
import subprocess
import sys
import unicodedata
from pathlib import Path

import pytest

from custom_components.cave_parcels import shown

COMPONENTS = Path(__file__).parents[1] / "custom_components"
# The packages with a copy. Work package 119 adds cave_update, cave_costs and ops/cave_ops (pull
# request 6).
HAVE_IT = {"cave_dwd", "cave_heating", "cave_parcels"}


def test_the_copies_of_shown_py_are_the_same_and_where_they_should_be() -> None:
    copies = {path.parent.name: path.read_bytes() for path in COMPONENTS.glob("*/shown.py")}
    assert set(copies) == HAVE_IT
    assert len(set(copies.values())) == 1, sorted(copies)


def test_it_imports_without_home_assistant() -> None:
    """Loaded from its file: the package around a copy imports Home Assistant."""
    code = (
        "import importlib.util, sys\n"
        "spec = importlib.util.spec_from_file_location('shown', sys.argv[1])\n"
        "spec.loader.exec_module(importlib.util.module_from_spec(spec))\n"
        "sys.exit('homeassistant' in sys.modules)\n"
    )
    file = COMPONENTS / "cave_parcels" / "shown.py"
    subprocess.run([sys.executable, "-I", "-c", code, str(file)], check=True)


def test_it_is_written_for_python_3_11() -> None:
    """``ops/cave_ops`` gets a copy, and ``cave`` runs on 3.11."""
    ast.parse((COMPONENTS / "cave_parcels" / "shown.py").read_text(), feature_version=(3, 11))


@pytest.mark.parametrize(
    ("text", "folded"),
    [
        ("", ""),
        ("  a \n\t b  ", "a b"),
        ("a\r\nb\vc\fd", "a b c d"),
        ("a\N{NO-BREAK SPACE}\N{IDEOGRAPHIC SPACE}b\N{LINE SEPARATOR}c", "a b c"),
        ("a\N{ZERO WIDTH SPACE}b", "a\N{ZERO WIDTH SPACE}b"),
    ],
)
def test_one_line(text: str, folded: str) -> None:
    assert shown.one_line(text) == folded


@pytest.mark.parametrize(
    ("text", "kept"),
    [
        # A line break and a tab become a blank and join no words.
        ("a\nb\tc", "a b c"),
        # What does not show vanishes: control, format, direction, private use, unassigned.
        ("a\x00b\x1b[0m", "ab[0m"),
        ("so\N{SOFT HYPHEN}ft\N{ZERO WIDTH SPACE}\N{ZERO WIDTH NO-BREAK SPACE}", "soft"),
        ("\N{RIGHT-TO-LEFT OVERRIDE}abc\N{POP DIRECTIONAL ISOLATE}", "abc"),
        ("a\ue000b\u0378c\ud800d", "abcd"),
        # What is left of two blanks is one.
        ("x \N{ZERO WIDTH SPACE} y \N{ZERO WIDTH SPACE} z", "x y z"),
        (" \N{RIGHT-TO-LEFT MARK} ", ""),
        # An emoji of several joined by a zero width joiner comes apart into its parts.
        ("\U0001f468\N{ZERO WIDTH JOINER}\U0001f469", "\U0001f468\U0001f469"),
        # A flag of tag characters becomes the plain flag.
        ("\U0001f3f4\U000e0067\U000e0062\U000e007f", "\U0001f3f4"),
        # A keycap has two marks and stays.
        ("1\ufe0f\u20e3", "1\ufe0f\u20e3"),
        ("e\u0301\u0301", "e\u0301\u0301"),
        ("e\u0301\u0301\u0301\u0308x\u0301", "e\u0301\u0301x\u0301"),
        # A character that does not show does not hold marks apart.
        ("e\u0301\u0301\N{ZERO WIDTH SPACE}\u0301", "e\u0301\u0301"),
        ("<b> &amp; *x*", "<b> &amp; *x*"),
    ],
)
def test_cleaned(text: str, kept: str) -> None:
    assert shown.cleaned(text) == kept


@pytest.mark.parametrize(
    ("text", "kept"),
    [
        ("<b>x</b>", "bx/b"),
        ("Anna < Ben phone", "Anna Ben phone"),
        ("< >", ""),
        ("Tom & Jerry 1&2", "Tom & Jerry 1&2"),
        ("&lt; &#60; &&amp; &<amp; a&b", "lt; #60; amp; amp; ab"),
        ("&_ &- & ", "&_ &- &"),
        # Marks that only a bracket held apart are still at most two.
        ("e\u0301\u0301<\u0301\u0301", "e\u0301\u0301"),
    ],
)
def test_for_phone(text: str, kept: str) -> None:
    assert shown.for_phone(text) == kept


@pytest.mark.parametrize(
    ("text", "kept"),
    [
        ("", ""),
        ("abcde", "abcde"),
        ("abcdef", "abcd\N{HORIZONTAL ELLIPSIS}"),
        ("abc  def", "abc\N{HORIZONTAL ELLIPSIS}"),
    ],
)
def test_cut(text: str, kept: str) -> None:
    assert shown.cut(text, 5) == kept


def test_the_owners_names_have_the_twelve_signs_escaped() -> None:
    assert shown.markdown_own(" a\n b ") == "a b"
    signs = "\\*_[]<>&`~#|"
    assert shown.markdown_own(string.punctuation) == "".join(
        f"\\{char}" if char in signs else char for char in string.punctuation
    )


def test_a_strangers_text_has_every_sign_escaped() -> None:
    assert shown.markdown_stranger(string.punctuation) == "".join(
        f"\\{char}" for char in string.punctuation
    )
    assert shown.markdown_stranger("www.a.b {{ x }}\N{HORIZONTAL ELLIPSIS}") == (
        "www\\.a\\.b \\{\\{ x \\}\\}\N{HORIZONTAL ELLIPSIS}"
    )


def test_the_rules_in_their_order_hold_for_any_text() -> None:
    rng = random.Random(119)
    alphabet = "ab1 \n\t<>&#;\\\x00\u200b\u200d\u202e\u0301\u20dd\ue000\u0378"
    for _ in range(5000):
        written = "".join(rng.choices(alphabet, k=rng.randrange(40)))
        text = shown.cut(shown.for_phone(shown.cleaned(written)), 10)
        assert len(text) <= 10, ascii(written)
        assert text == shown.one_line(text), ascii(written)
        assert not set(text) & set("<>"), ascii(written)
        assert "&#" not in text, ascii(written)
        marks = "".join("M" if unicodedata.category(c)[0] == "M" else " " for c in text)
        assert "M" * (shown.MAX_MARKS + 1) not in marks, ascii(written)
        assert all(unicodedata.category(c)[0] != "C" for c in text), ascii(written)
