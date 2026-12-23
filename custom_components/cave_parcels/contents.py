"""What is in a parcel and who sent it (concept section 19.3, P11).

Pure: no Home Assistant, no clock, no log. Only with ``details_for`` is anything taken out of a
message. What is taken out was written by whoever wrote the message, and a sender can be forged
(P3): ``clean`` is the one way a text gets into a ``Contents``, when a message is read and when
the store is loaded. A form that fits no pattern is unknown; no part of it is guessed.

A sender comes from exactly one line: the subject, or one line of the plain-text part, never from
text that was joined across lines, so that a changed wording of a carrier does not put the
recipient's name and address into it. ``_name`` is the second net: what reads like a sentence, a
greeting or an address is no sender at all.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

# The longest text, the ellipsis of a cut one included, and the most combining marks in a row.
MAX_TEXT: Final = 80
# The longest sender; a longer one is unknown, not cut: a sentence is more likely than a name.
MAX_SENDER: Final = 60
MAX_MARKS: Final = 2
_CUT: Final = "\N{HORIZONTAL ELLIPSIS}"
# The longest line that is looked at for a sender; a longer one is no line with a name, and a
# pattern would take long over it.
MAX_LINE: Final = 300
# The highest count in front of an item and of "and N more".
MAX_COUNT: Final = 999
# What "Amazon" says when a carrier's message names Amazon (P7): from the code, never a message.
AMAZON_SENDER: Final = "Amazon"


@dataclass(frozen=True, slots=True)
class Contents:
    """Amazon's item with its counts, or everybody else's sender."""

    item: str | None = None
    sender: str | None = None
    pieces: int | None = None
    more: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "item": self.item,
            "sender": self.sender,
            "pieces": self.pieces,
            "more": self.more,
        }


def clean(value: str) -> str | None:
    """A stranger's text as it may be shown: no control, format or direction character (Unicode
    category C), one blank for any white space, at most two combining marks in a row, at most
    ``MAX_TEXT`` characters. ``None`` when nothing is left, or when it holds an address."""
    joined = " ".join(value.split())
    kept: list[str] = []
    marks = 0
    for char in joined:
        category = unicodedata.category(char)[0]
        if category == "C":
            continue
        marks = marks + 1 if category == "M" else 0
        if marks <= MAX_MARKS:
            kept.append(char)
    text = " ".join("".join(kept).split())
    # NFKC: a full-width address is one as well.
    folded = unicodedata.normalize("NFKC", text).lower()
    if not text or "://" in folded or "www." in folded:
        return None
    if len(text) > MAX_TEXT:
        text = text[: MAX_TEXT - 1].rstrip() + _CUT
    return text


def _count(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 < value <= MAX_COUNT:
        return None
    return value


def from_stored(data: object) -> Contents | None:
    """What the store holds, cleaned again. Never raises: a field that cannot be read is no
    text, and neither a lost list nor a log line with its words."""
    if not isinstance(data, Mapping):
        return None

    def text(key: str) -> str | None:
        value = data.get(key)
        return clean(value) if isinstance(value, str) else None

    item = text("item")
    found = Contents(
        item=item,
        sender=text("sender"),
        pieces=None if item is None else _count(data.get("pieces")),
        more=None if item is None else _count(data.get("more")),
    )
    return None if found.item is None and found.sender is None else found


# --- The forms ---------------------------------------------------------------------------------

_AMAZON_SUBJECT: Final = re.compile(
    r"\s*(?:Dispatched|Versendet|Out for delivery|In Zustellung|Delivered|Geliefert|Zugestellt)"
    r" ?: ?(?:(\d{1,3}) )?(.*)",
    re.I,
)
# Each opening quote with what closes it: straight, curly, German and French ones.
_QUOTES: Final = {
    "'": "'",
    '"': '"',
    "\N{LEFT SINGLE QUOTATION MARK}": "\N{RIGHT SINGLE QUOTATION MARK}'",
    "\N{LEFT DOUBLE QUOTATION MARK}": '\N{RIGHT DOUBLE QUOTATION MARK}"',
    "\N{DOUBLE LOW-9 QUOTATION MARK}": (
        '\N{LEFT DOUBLE QUOTATION MARK}\N{RIGHT DOUBLE QUOTATION MARK}"'
    ),
    "\N{SINGLE LOW-9 QUOTATION MARK}": (
        "\N{LEFT SINGLE QUOTATION MARK}\N{RIGHT SINGLE QUOTATION MARK}'"
    ),
    "\N{LEFT-POINTING DOUBLE ANGLE QUOTATION MARK}": (
        "\N{RIGHT-POINTING DOUBLE ANGLE QUOTATION MARK}"
    ),
}
# A closing single quote is also the apostrophe. After one, only the end or the start of "and N
# more" may follow; else the quote was one inside the item and its end is missing.
_APOSTROPHES: Final = "'\N{RIGHT SINGLE QUOTATION MARK}"
_AFTER_APOSTROPHE: Final = re.compile(r"\s*(?:$|[.,…]|(?:and|und|sowie)\b|[&+])", re.I)
_MORE: Final = re.compile(r"\s*and (\d{1,3}) more items?\s*\.?\s*", re.I)
# A second quoted part between the outer quotes, such as who took the parcel: any double or angle
# quote, or a single one that opens, which is one after anything but a letter or a figure. An
# apostrophe inside a word or at its end is neither.
_DOUBLE: Final = (
    '"\N{LEFT DOUBLE QUOTATION MARK}\N{RIGHT DOUBLE QUOTATION MARK}'
    "\N{DOUBLE LOW-9 QUOTATION MARK}"
    "\N{LEFT-POINTING DOUBLE ANGLE QUOTATION MARK}\N{RIGHT-POINTING DOUBLE ANGLE QUOTATION MARK}"
    "\N{SINGLE LEFT-POINTING ANGLE QUOTATION MARK}"
    "\N{SINGLE RIGHT-POINTING ANGLE QUOTATION MARK}"
)
_SINGLE: Final = "'\N{LEFT SINGLE QUOTATION MARK}\N{SINGLE LOW-9 QUOTATION MARK}"
_SECOND_QUOTE: Final = re.compile(rf"[{_DOUBLE}]|\W[{_SINGLE}]")

# Hermes writes "Paket von" or "Sendung von", then the name, then what became of it.
_HERMES_VERB: Final = r"(?:ist|liegt|wurde|wird|dauert|kommt)\b"
_HERMES_FROM: Final = rf"\b(?:Paket|Sendung) von (?!{_HERMES_VERB})"
_HERMES_SUBJECT: Final = re.compile(rf"{_HERMES_FROM}(.+?)(?= {_HERMES_VERB}|\.?$)", re.I)
_HERMES_LINE: Final = re.compile(rf"{_HERMES_FROM}(.+?) {_HERMES_VERB}", re.I)
_DHL: Final = re.compile(r"\bIhre (?!Sendung\b)(.+?) Sendung\b")
# DPD: the label, the sender and the parcel's number, each a line of its own.
_DPD_LABEL: Final = re.compile(r"Versender & Paketnummer ?:?", re.I)
# UPS: a line of its own that says "From" and a name, and nothing else.
_UPS: Final = re.compile(r"From[ \t]+(\S.*)")
_UPS_WORDS: Final = 6
_UPS_JOINERS: Final = ("&", "+", "-", "and", "und")
_UPS_NOT_A_NAME: Final = frozenset(
    "the your our now today tomorrow next this last".split()  # noqa: SIM905
)
# A date or a time in a line "From" is no sender: a weekday or a month anywhere, "am", "pm" or
# "Uhr", and a first word that is a number of the calendar or the clock.
_UPS_DATE: Final = re.compile(
    r"\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|january|february|march|april"
    r"|may|june|july|august|september|october|november|december|am|pm|uhr)\b"
    r"|^\d+(?:[./:-]\d+)*(?:st|nd|rd|th|am|pm|h)?\b",
    re.I,
)

# The legal forms that may end a sender although they have dots and commas: a closed list, and
# what is shown of one is written here, not taken from the message.
_FORMS: Final = (
    "GmbH & Co. KG",
    "GmbH & Co. KGaA",
    "GmbH & Co. OHG",
    "mbH & Co. KG",
    "AG & Co. KG",
    "AG & Co. KGaA",
    "& Co. KG",
    "& Co. OHG",
    "& Co.",
    "e.K.",
    "e.V.",
    "e.G.",
    "Co., Ltd.",
    "Ltd.",
    "Inc.",
    "Corp.",
    "L.L.C.",
    "S.p.A.",
    "S.r.l.",
    "S.A.S.",
    "S.A.",
    "S.L.",
    "B.V.",
    "N.V.",
    "s.r.o.",
    "Sp. z o.o.",
)
_FORM_OF: Final = {form.removesuffix(".").lower(): form for form in _FORMS}
# One of them at the very end, after a blank or a comma, its last dot there or not (the subject's
# pattern drops a final one). For a text whose white space is joined: a pattern for any number of
# blanks would take a time that grows with their square. ASCII, or "I" would also match a letter
# that only looks like it and is no key of the list.
_FORM: Final = re.compile(
    rf"(?: ?, ?| )({'|'.join(re.escape(key) for key in _FORM_OF)})\.?$", re.I | re.A
)

# The second net: none of this is part of a sender's name.
_NOT_A_NAME: Final = re.compile(
    # the end of a sentence or of a part of one, and an e-mail address
    r"[.!?;:,@|]"
    # a greeting and a form of address
    r"|\b(?:hallo|hello|hi|hey|dear|liebe[rs]?|guten|sehr geehrte[rs]?|moin|servus"
    r"|herrn?|frau|mr|mrs|ms|familie|family)\b"
    # the recipient, and who took the parcel
    r"|empf(?:ä|ae)nger|recipient|address|adresse|\bc/o\b|nachbar"
    r"|\b(?:an|für|to|for|bei|zu|nach|du|dich|dir|dein(?:e[mnrs]?)?|you|we|wir)\b"
    # a street, a house number (a number that is not the first word, or a first word that is
    # nothing but one) and a postcode
    r"|(?:stra(?:ß|ss)e|gasse|allee)\b|\bstr\b|(?<=\s)\d|^\d+(?=\s|$)|\d{4}",
    re.I,
)


def _amazon(subject: str) -> Contents | None:
    found = _AMAZON_SUBJECT.fullmatch(subject)
    if found is None or not found[2] or found[2][0] not in _QUOTES:
        return None
    rest = found[2]
    closing = _QUOTES[rest[0]]
    # The last closing quote that ends a word, so that an apostrophe in the item does no harm.
    ends = [
        at
        for at in range(1, len(rest))
        if rest[at] in closing and (at + 1 == len(rest) or not rest[at + 1].isalnum())
    ]
    if not ends:
        return None
    if rest[ends[-1]] in _APOSTROPHES and not _AFTER_APOSTROPHE.match(rest, ends[-1] + 1):
        return None
    inner = rest[1 : ends[-1]]
    if _SECOND_QUOTE.search(unicodedata.normalize("NFKC", inner)):
        return None
    item = clean(inner)
    if item is None:
        return None
    more = _MORE.fullmatch(rest[ends[-1] + 1 :])
    return Contents(
        item=item,
        pieces=_count(int(found[1])) if found[1] else None,
        more=_count(int(more[1])) if more else None,
    )


def _split_form(text: str) -> tuple[str, str | None]:
    """``text``, its white space joined, without the legal form at its very end, and that form as
    the code writes it."""
    found = _FORM.search(text)
    # A form without a dot or a comma is part of the name as it is written ("EXAMPLE LTD").
    if found is None or not {".", ","} & set(found[0]):
        return text, None
    return text[: found.start()], _FORM_OF[found[1].lower()]


def _name(value: str | None) -> Contents | None:
    """``value`` as a sender, or ``None`` when in any doubt whether it is a name."""
    text = None if value is None else clean(value)
    if text is None or len(text) > MAX_SENDER:
        return None
    name, form = _split_form(text)
    if not name or _NOT_A_NAME.search(unicodedata.normalize("NFKC", name)):
        return None
    return Contents(sender=name if form is None else f"{name} {form}")


def _ups_name(line: str) -> str | None:
    found = _UPS.fullmatch(line)
    if found is None:
        return None
    sender = " ".join(found[1].split())
    name = _split_form(sender)[0]
    words = name.split()
    if not words or len(words) > _UPS_WORDS or words[0].lower() in _UPS_NOT_A_NAME:
        return None
    if _UPS_DATE.search(name):
        return None
    # Each word of a name has a capital or a figure; a sentence has words that have neither.
    if not all(
        word in _UPS_JOINERS or any(char.isupper() or char.isdigit() for char in word)
        for word in words
    ):
        return None
    return sender


def _dpd(lines: list[str], number: str) -> str | None:
    for label, sender, after in zip(lines, lines[1:], lines[2:], strict=False):
        if _DPD_LABEL.fullmatch(label) and after.upper() == number.upper():
            return sender
    return None


def extract(carrier: str, subject: str, number: str, plain: str) -> Contents | None:
    """The contents of one message of ``carrier``. ``subject`` is normalised; ``number`` is the
    parcel's, and ``plain`` the plain-text part with its lines, or nothing when there is none."""
    if carrier == "amazon":
        return _amazon(subject)
    lines = [line.strip() for line in plain.splitlines() if len(line) <= MAX_LINE and line.strip()]
    if carrier == "dpd":
        return _name(_dpd(lines, number))
    if carrier == "hermes":
        found = _HERMES_SUBJECT.search(subject) or next(
            (match for line in lines if (match := _HERMES_LINE.search(line))), None
        )
        return _name(found[1] if found else None)
    if carrier == "dhl":
        found = _DHL.search(subject)
        return _name(found[1] if found else None)
    if carrier == "ups":
        return _name(next((name for line in lines if (name := _ups_name(line))), None))
    return None
