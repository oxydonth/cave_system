"""What the DWD's two sensors say, as warnings (concept section 22.2, rules U1, U2 and U9; 22.4).

Pure: no Home Assistant. Every value comes from the weather service through Home Assistant's own
integration and is untrusted: bounded, checked and, for the text, made plain.
"""

from __future__ import annotations

import string
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Final

# The most warnings read from one sensor; a region has a handful.
MAX_WARNINGS: Final = 100
# The most characters of the DWD's text that are shown (U9), before the escapes are added.
MAX_TEXT: Final = 500

TEST_CODES: Final = frozenset({98, 99})
CANCELLATION: Final = "AUFHEBUNG"

STORM: Final = "storm"
THUNDERSTORM: Final = "thunderstorm"
RAIN: Final = "rain"
ICE: Final = "ice"
FROST: Final = "frost"
HEAT: Final = "heat"
SNOW: Final = "snow"
THAW: Final = "thaw"
OTHER: Final = "other"

# U1: the event codes of each kind; every code that is not listed is "other".
_CODES: Final = {
    STORM: (*range(51, 57),),
    THUNDERSTORM: (*range(31, 50), *range(90, 97)),
    RAIN: (*range(61, 67),),
    ICE: (*range(84, 88),),
    FROST: (22, 82),
    HEAT: (247, 248),
    SNOW: (*range(70, 77),),
    THAW: (88, 89),
}
KIND_OF_CODE: Final = {code: kind for kind, codes in _CODES.items() for code in codes}
KINDS: Final = (*_CODES, OTHER)


@dataclass(frozen=True, slots=True)
class Warn:
    """One warning. ``start`` and ``end`` are in UTC; ``text`` is plain Markdown."""

    kind: str
    level: int
    advance: bool
    start: datetime
    end: datetime
    text: str = ""


def _moment(value: object) -> datetime | None:
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return None
    if not isinstance(value, datetime) or value.tzinfo is None:
        return None
    try:
        return value.astimezone(UTC)
    except OverflowError, ValueError:
        return None


def plain_text(*parts: object) -> str:
    """The DWD's words as one line of plain text: folded, cut at ``MAX_TEXT`` characters, and
    with every punctuation mark escaped, so that no Markdown, HTML, link or address works (U9).
    """
    words = " ".join(part[: 4 * MAX_TEXT] for part in parts if isinstance(part, str) and part)
    # Control, format and unassigned characters, which could reorder or hide text.
    words = "".join(" " if unicodedata.category(char)[0] == "C" else char for char in words)
    words = " ".join(words.split())[:MAX_TEXT].strip()
    return "".join(f"\\{char}" if char in string.punctuation else char for char in words)


def read(attributes: Mapping[str, Any], *, advance: bool) -> tuple[Warn, ...]:
    """The warnings of one sensor's attributes; what is no warning is left out (U2)."""
    count = attributes.get("warning_count")
    if not isinstance(count, int) or isinstance(count, bool):
        return ()
    found: list[Warn] = []
    for number in range(1, min(count, MAX_WARNINGS) + 1):
        prefix = f"warning_{number}_"
        code = attributes.get(f"{prefix}type")
        level = attributes.get(f"{prefix}level")
        start = _moment(attributes.get(f"{prefix}start"))
        end = _moment(attributes.get(f"{prefix}end"))
        headline = attributes.get(f"{prefix}headline")
        if not isinstance(code, int) or isinstance(code, bool):
            code = 0
        if (
            code in TEST_CODES
            or not isinstance(level, int)
            or isinstance(level, bool)
            or not 1 <= level <= 4
            or start is None
            or end is None
            or end <= start
            or (isinstance(headline, str) and headline.lstrip().upper().startswith(CANCELLATION))
        ):
            continue
        text = plain_text(headline, attributes.get(f"{prefix}description"))
        found.append(Warn(KIND_OF_CODE.get(code, OTHER), level, advance, start, end, text))
    return tuple(found)


def last_update(attributes: Mapping[str, Any]) -> datetime | None:
    """When the service's answer was made, in UTC."""
    return _moment(attributes.get("last_update"))
