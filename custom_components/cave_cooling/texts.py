"""What cave_cooling says (concept section 14.3, C12, and the problem sensor), in both
languages."""

from __future__ import annotations

from typing import Final

from .language import ENGLISH, Said, both, render

TEXTS: Final = {
    "title": both("Cooling", "Kühlung"),
    # A thermostat's status and the heating's words, as pieces of the sentences below.
    "word_off": both("off", "aus"),
    "word_heating": both("heating", "heizt"),
    "word_unknown": both("unknown", "unbekannt"),
    "word_unavailable": both("unavailable", "nicht erreichbar"),
    "word_missing": both("missing", "nicht vorhanden"),
    "word_pending": both("pending", "wartet auf Bestätigung"),
    "word_unresponsive": both("unresponsive", "antwortet nicht"),
    "word_blocked": both("blocked", "lehnt Befehle ab"),
    "word_held": both("held", "angehalten (Geräteprüfung)"),
    "word_auto": both("auto", "Automatik"),
    "word_away": both("away", "Abwesend"),
    "word_window": both("window", "Fenster offen"),
    "word_boost": both("boost", "Boost"),
    "word_override": both("override", "Manuell"),
    "word_mould": both("mould", "Schimmelschutz"),
    "word_holiday": both("holiday", "Urlaub"),
    "word_warmup": both("warmup", "Aufheizen"),
    "word_preheat": both("preheat", "Vorheizen"),
    "word_comfort": both("comfort", "Komfort"),
    "word_eco": both("eco", "Absenkung"),
    # The heating's home mode, under the names the German Home Assistant shows.
    "mode_auto": both("auto", "Automatik"),
    "mode_away": both("away", "Abwesend"),
    "mode_off": both("off", "Aus (Sommer)"),
    # The state of a room sensor.
    "sensor_stale": both("stale", "veraltet"),
    "sensor_unavailable": both("unavailable", "nicht erreichbar"),
    "sensor_missing": both("missing", "nicht vorhanden"),
    # Why the radiators are not confirmed off (C1).
    "why_reason": both(
        "the heating room's reason is {reason}, not summer or room_off",
        "der Raum steht in der Heizung auf „{reason}“, nicht auf „Sommer“ oder „Raum aus“",
    ),
    "why_mode": both(
        "the heating's home mode is {mode}, not off",
        "der Modus der Heizung ist „{mode}“, nicht „Aus (Sommer)“",
    ),
    "why_radiators": both(
        "not every radiator is confirmed off: {radiators}",
        "nicht bestätigt aus: {radiators}",
    ),
    "radiator": both("{entity} is {status}", "{entity}: {status}"),
    "named": both("{entity} ({status})", "{entity} ({status})"),
    "hand_cooling": both(
        "{name}: the air conditioner cools by hand while the radiators are not confirmed off "
        "({why}). It and the heating may work against each other.",
        "{name}: Die Klimaanlage kühlt, von Hand eingeschaltet, obwohl nicht bestätigt ist, "
        "dass die Heizkörper aus sind ({why}). Sie und die Heizung arbeiten vielleicht "
        "gegeneinander.",
    ),
    "unresponsive": both(
        "{name}: the air conditioner ({unit}) did not confirm {commands} commands in a row. "
        "The system tries again every {minutes} minutes.",
        "{name}: Die Klimaanlage ({unit}) hat {commands} Befehle hintereinander nicht "
        "bestätigt. Neuer Versuch alle {minutes} Min.",
    ),
    "thermostats": both(
        "{name} does not cool because of {names}. Check the named thermostats: their "
        "batteries, whether they are paired, and whether the FRITZ!Box's own summer mode or "
        "the key lock refuses commands.",
        "{name} kühlt nicht wegen {names}. Prüfe diese Thermostate: die Batterien, die "
        "Verbindung und ob der Sommermodus der FRITZ!Box oder die Tastensperre Befehle ablehnt.",
    ),
    "heating": both(
        "{name} should cool but does not: the radiators are not confirmed off ({why}).",
        "{name} soll kühlen, tut es aber nicht: Es ist nicht bestätigt, dass die Heizkörper aus "
        "sind ({why}).",
    ),
    "sensor": both(
        "{name}: the room sensor {sensor} is {state}; the air conditioner's own reading "
        "decides meanwhile.",
        "{name}: Der Raumfühler {sensor} ist {state}. Solange zählt der Messwert der Klimaanlage.",
    ),
    "unreachable": both(
        "{name}: the air conditioner ({unit}) cannot be reached since {since}. Nothing is "
        "sent to it meanwhile.",
        "{name}: Die Klimaanlage ({unit}) ist seit {since} Uhr nicht erreichbar. Solange wird "
        "nichts an sie gesendet.",
    ),
    "reachable": both(
        "{name}: the air conditioner ({unit}) can be reached again. Cooling follows the rules "
        "again in a moment.",
        "{name}: Die Klimaanlage ({unit}) ist wieder erreichbar. Die Kühlung folgt gleich "
        "wieder den Regeln.",
    ),
    "stopped": both(
        "{name}: the air conditioner stopped while the system was cooling, by itself or by a "
        "person. If nobody switched it off, its water tank may be full (P1 or EH44 on its "
        "display). The system leaves it off until {until}, the next change of the schedule, "
        "or the resume button.",
        "{name}: Die Klimaanlage hat während der Kühlung gestoppt, von selbst oder von Hand. "
        "Falls niemand sie ausgeschaltet hat, sieh nach dem Wassertank: Er ist vielleicht voll "
        "(P1 oder EH44 auf dem Display). Sie bleibt aus bis {until} Uhr, bis zum nächsten "
        "Wechsel im Zeitplan oder bis du „Kühlregeln fortsetzen“ drückst, je nachdem, was "
        "zuerst kommt.",
    ),
    "problem_unreachable": both(
        "The air conditioner {unit} cannot be reached since {since}.",
        "Die Klimaanlage {unit} ist seit {since} Uhr nicht erreichbar.",
    ),
    "problem_no_cool": both(
        "The air conditioner {unit} does not offer the mode cool.",
        "Die Klimaanlage {unit} bietet den Modus Kühlen nicht an.",
    ),
    "problem_unresponsive": both(
        "The air conditioner {unit} does not confirm commands.",
        "Die Klimaanlage {unit} bestätigt keine Befehle.",
    ),
    "problem_refused": both(
        "Home Assistant refused a command: {error}",
        "Home Assistant hat einen Befehl abgelehnt: {error}",
    ),
    "problem_budget": both(
        "The command budget of the hour is used up; commands are held until it renews.",
        "Das Befehlslimit dieser Stunde ist erreicht. Befehle warten, bis es wieder frei ist.",
    ),
    "problem_sensor": both(
        "The room sensor {sensor} is {state}; the air conditioner's own reading decides.",
        "Der Raumfühler {sensor} ist {state}. Der Messwert der Klimaanlage zählt.",
    ),
    "problem_thermostat": both(
        "The thermostat {entity} is {status} and keeps the room from cooling.",
        "Thermostat {entity}: {status}. Der Raum kann deshalb nicht gekühlt werden.",
    ),
    "problem_missing": both(
        "The entity {entity} does not exist.", "Die Entität {entity} existiert nicht."
    ),
}


def text(key: str, language: str = ENGLISH, /, **values: object) -> str:
    """The sentence of ``key`` in ``language``; see ``language.render``."""
    return render(TEXTS, key, language, values)


def say(key: str, /, **values: object) -> Said:
    """The sentence of ``key``, to be written where it is shown."""
    return Said(TEXTS, key, values)


def mode(value: str) -> str:
    """The heating's home mode as a piece of a sentence; one without a name as ``word``."""
    key = f"mode_{value}"
    return say(key) if key in TEXTS else word(value)


def word(value: str) -> str:
    """A status, a reason or a mode as a piece of a sentence; one without a word as it is."""
    key = f"word_{value}"
    return say(key) if key in TEXTS else value
