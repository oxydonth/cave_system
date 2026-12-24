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
    "cost": both(", {euros} €", ", {euros} €"),
    "done": both(
        "{name} is done: {ran}, {energy}{cost}.", "{name} ist fertig: {ran}, {energy}{cost}."
    ),
    "reminder": both(
        "Reminder: {done} Press “Emptied” once it is emptied.",
        "Erinnerung: {done} Tippe nach dem Ausräumen auf „Ausgeräumt“.",
    ),
    "stopped_switched_off": both(
        "{name} may have stopped before its program ended: its plug was switched off during "
        "the run. It ran {ran}, {energy}{cost}.",
        "{name} wurde vielleicht vor Programmende unterbrochen: Die Steckdose war während des "
        "Laufs ausgeschaltet. Laufzeit {ran}, {energy}{cost}.",
    ),
    "stopped_unreachable": both(
        "{name} may have stopped before its program ended: its plug could not be reached from "
        "{start} to {end}, and a power cut cannot be told from a lost connection. It ran {ran}, "
        "{energy}{cost}.",
        "{name} wurde vielleicht vor Programmende unterbrochen: Die Steckdose war von {start} "
        "bis {end} Uhr nicht erreichbar. Ob der Strom weg war oder nur die Verbindung, lässt "
        "sich nicht erkennen. Laufzeit {ran}, {energy}{cost}.",
    ),
    "short_dry": both(
        "{name} ended after {ran}: the laundry is probably dry already.",
        "{name} war nach {ran} zu Ende: Die Wäsche ist wahrscheinlich schon trocken.",
    ),
    "short_check": both(
        "{name} ended after {ran}. Either the laundry is dry already, or it stopped: check the "
        "door, the water container and the lint filter.",
        "{name} war nach {ran} zu Ende. Entweder ist die Wäsche schon trocken, oder das Programm "
        "hat aufgehört: Prüfe die Tür, den Wasserbehälter und das Flusensieb.",
    ),
    "overload": both(
        "The plug of {name} carries more than its limit of {limit} W{reading} for longer than "
        "two refreshes. Replace it by a plug that carries the machine; the system does not "
        "switch it off.",
        "Über die Steckdose von {name} läuft seit mehr als zwei Messungen mehr als die "
        "erlaubten {limit} W{reading}. Ersetze sie durch eine, die für das Gerät ausreicht; das "
        "System schaltet sie nicht ab.",
    ),
    "overload_reading": both(" ({watts} W)", " ({watts} W)"),
    "care": both(
        "{name} has run {count} times since this count began. {task}.",
        "{name} ist seit Beginn der Zählung {count}-mal gelaufen. {task}.",
    ),
    "care_done": both("Done", "Erledigt"),
}


def text(key: str, language: str = ENGLISH, /, **values: object) -> str:
    """The sentence of ``key`` in ``language``; see ``language.render``."""
    return render(TEXTS, key, language, values)


def say(key: str, /, **values: object) -> Said:
    """The sentence of ``key``, to be written where it is shown."""
    return Said(TEXTS, key, values)
