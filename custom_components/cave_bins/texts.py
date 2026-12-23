"""What cave_bins says (concept section 21.2, T3, T6 and T11), in both languages."""

from __future__ import annotations

from typing import Final

from .language import ENGLISH, Said, both, render

_FETCH: Final = (
    "Fetch the new one from the city's page, put it on the server as cave/bins.ics and run "
    "./cave apply."
)
_HOLEN: Final = (
    "Lade den neuen von der Seite der Stadt, lege ihn auf dem Server als cave/bins.ics ab und "
    "führe ./cave apply aus."
)

TEXTS: Final = {
    "title": both("Bins", "Müll"),
    "tomorrow": both("Tomorrow: {names}.", "Morgen: {names}."),
    "running_out": both(
        f"The bin calendar reaches until {{date}}. {_FETCH}",
        f"Der Abfallkalender reicht bis zum {{date}}. {_HOLEN}",
    ),
    "unknown": both(
        "The city's calendar has entries that fit no bin, on {dates}. Add them to match or "
        "ignore in cave/bins.yaml and run ./cave apply.",
        "Der Kalender der Stadt hat Einträge, die zu keiner Tonne passen, am {dates}. Ergänze "
        "sie in cave/bins.yaml bei match oder ignore und führe ./cave apply aus.",
    ),
    "unknown_more": both("{count} more days", "{count} weiteren Tagen"),
    "and": both(" and ", " und "),
    "last_day": both(
        f"The bin calendar ends today. {_FETCH}",
        f"Der Abfallkalender endet heute. {_HOLEN}",
    ),
}


def text(key: str, language: str = ENGLISH, /, **values: object) -> str:
    """The sentence of ``key`` in ``language``; see ``language.render``."""
    return render(TEXTS, key, language, values)


def say(key: str, /, **values: object) -> Said:
    """The sentence of ``key``, to be written where it is shown."""
    return Said(TEXTS, key, values)
