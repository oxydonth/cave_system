"""What cave_laundry says (concept section 17.3, L4, L6, L8), in both languages."""

from __future__ import annotations

from typing import Final

from .language import ENGLISH, Said, both, render

TEXTS: Final = {
    "title": both("Laundry", "Wäsche"),
    "emptied": both("Emptied", "Ausgeräumt"),
    "minutes": both("{minutes} min", "{minutes} Min."),
    "hours": both("{hours} h", "{hours} Std."),
    "hours_minutes": both("{hours} h {minutes} min", "{hours} Std. {minutes} Min."),
    "energy": both("{kwh} kWh", "{kwh} kWh"),
    "energy_unknown": both("energy not known", "Verbrauch unbekannt"),
    "done": both("{name} is done: {ran}, {energy}.", "{name} ist fertig: {ran}, {energy}."),
    "reminder": both(
        "Reminder: {done} Press “Emptied” once it is emptied.",
        "Erinnerung: {done} Nach dem Ausräumen bitte „Ausgeräumt“ antippen.",
    ),
    "stopped_switched_off": both(
        "{name} may have stopped before its program ended: its plug was switched off during "
        "the run. It ran {ran}, {energy}.",
        "{name} wurde vielleicht vor Programmende unterbrochen: Die Steckdose war während des "
        "Laufs ausgeschaltet. Laufzeit {ran}, {energy}.",
    ),
    "stopped_unreachable": both(
        "{name} may have stopped before its program ended: its plug could not be reached from "
        "{start} to {end}, and a power cut cannot be told from a lost connection. It ran {ran}, "
        "{energy}.",
        "{name} wurde vielleicht vor Programmende unterbrochen: Die Steckdose war von {start} "
        "bis {end} nicht erreichbar, ein Stromausfall lässt sich nicht von einem "
        "Verbindungsverlust unterscheiden. Laufzeit {ran}, {energy}.",
    ),
    "overload": both(
        "The plug of {name} carries more than its limit of {limit} W{reading} for longer than "
        "two refreshes. Replace it by a plug that carries the machine; the system does not "
        "switch it off.",
        "Die Steckdose von {name} liegt länger als zwei Messungen über ihrer Grenze von "
        "{limit} W{reading}. Bitte durch eine Steckdose ersetzen, die für das Gerät ausreicht; "
        "das System schaltet sie nicht ab.",
    ),
    "overload_reading": both(" ({watts} W)", " ({watts} W)"),
}


def text(key: str, language: str = ENGLISH, /, **values: object) -> str:
    """The sentence of ``key`` in ``language``; see ``language.render``."""
    return render(TEXTS, key, language, values)


def say(key: str, /, **values: object) -> Said:
    """The sentence of ``key``, to be written where it is shown."""
    return Said(TEXTS, key, values)
