"""The words of the daily summary (concept section 6), in both languages.

The lines of a summary are the waiting messages' own titles and texts; only what is around them
is here.
"""

from __future__ import annotations

from typing import Final

from .language import Said, both

TEXTS: Final = {
    "title": both("Daily summary, {date}", "Tagesübersicht, {date}"),
    "more_one": both("and 1 more to come", "und 1 weitere folgt"),
    "more": both("and {count} more to come", "und {count} weitere folgen"),
    "open_dashboard": both("Open dashboard", "Dashboard öffnen"),
}


def say(key: str, /, **values: object) -> Said:
    """The sentence of ``key`` with ``values``."""
    return Said(TEXTS, key, values)
