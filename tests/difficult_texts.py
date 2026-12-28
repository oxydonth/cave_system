"""Texts that are hard to show as plain text: blanks and lines, the signs of Markdown and HTML,
templates, what does not show, combining marks and lengths around a cut. Whatever repeats a rule of
``shown.py`` in another language is held to the module by them (work package 119). It imports
nothing, so a test in a browser has them too."""

from __future__ import annotations

import string

ZWSP = "\N{ZERO WIDTH SPACE}"
CUT = "\N{HORIZONTAL ELLIPSIS}"
TEXTS = [
    "Kitchen",
    "",
    " \n\t ",
    "  a \n\t b\r\nc\vd\fe\x1cf\x85g  ",
    "a\N{NO-BREAK SPACE}\N{IDEOGRAPHIC SPACE}b\N{LINE SEPARATOR}c",
    string.punctuation,
    string.punctuation * 6,
    "a *b* _c_ | <b>d</b> `e` [f](http://x.invalid) \\h &amp; ~i~ #j",
    "<img src=x onerror=alert(1)> ![p](http://x.invalid/p.png)",
    "&lt;b&gt; &#60; &&amp; &<amp; a&b Tom & Jerry <",
    "{{ states('person.someone') }} {% for x in range(9) %} {# x #}",
    "\\1 \\\\ \\n \\g<0> $1",
    "# a\n- b\n1. c\n> d",
    "www.x.invalid someone@x.invalid",
    "1e3",
    "[1, 2]",
    "None",
    f"so\N{SOFT HYPHEN}ft {ZWSP} x\N{RIGHT-TO-LEFT OVERRIDE}cba\N{POP DIRECTIONAL FORMATTING}",
    "a\x00b\x1b[0m\ue000\u0378",
    "e" + "\u0301" * 5 + "<" + "\u0301" * 2,
    "Käse, größer \U0001f468\N{ZERO WIDTH JOINER}\U0001f469 1\ufe0f\u20e3 \u5bbf",
    # Around the lengths at which the TV's texts are cut: 40, 80 and 160.
    *("y" * length for length in (39, 40, 41, 79, 80, 81, 159, 160, 161, 5000)),
    *(f"{'y' * length} z{'y' * 200}" for length in (37, 38, 39, 40, 77, 78, 79, 80, 159, 160)),
    *("*" * length for length in (80, 81)),
    "abcdefghij " * 40,
    "a " * 200,
    "\U0001f600" * 81,
]
