"""What cave_garage says (concept section 13.3, G2, G7, G8 and 13.4), in both languages."""

from __future__ import annotations

from typing import Final

from .language import ENGLISH, Said, both, render

TEXTS: Final = {
    "title": both("Garage door", "Garagentor"),
    "seconds": both("{value} s", "{value} Sek."),
    "minutes": both("{value} min", "{value} Min."),
    # A problem that stands, with what follows from it.
    "standing": both(
        "{problems} Until a person has looked at the door and cleared the problem (the button "
        "“Clear problem” on the dashboard), no command is carried out and the door does not "
        "open on arrival.",
        "{problems} Sieh nach dem Tor und drücke dann „Problem quittieren“ im Dashboard. Bis "
        "dahin wird kein Befehl ausgeführt, und das Tor öffnet bei Ankunft nicht.",
    ),
    "unsolicited": both(
        "The Shelly's relay switched on without a command from this system, so it may have "
        "given the opener an impulse of its own. Check the Shelly's settings (rule G7): the "
        "input detached, the relay off when power returns, no automatic on, no schedule, script "
        "or action.",
        "Das Relais des Shelly hat ohne Befehl dieses Systems eingeschaltet und dem Antrieb "
        "vielleicht selbst einen Impuls gegeben. Prüfe die Einstellungen des Shelly (Regel G7): "
        "Eingang entkoppelt, Relais nach Stromausfall aus, kein automatisches Einschalten, kein "
        "Zeitplan, kein Skript, keine Aktion.",
    ),
    "no_auto_off": both(
        "The Shelly's relay was still on {seconds} s after it reported on, so it does not "
        "switch itself off after one second. Check its auto-off (rule G7): without it, the "
        "relay stays on whenever this system cannot send its own off.",
        "Das Relais des Shelly war {seconds} Sek. nach dem Einschalten noch an, es schaltet "
        "sich also nicht nach einer Sekunde selbst ab. Prüfe die Auto-Aus-Funktion (Regel G7): "
        "Ohne sie bleibt das Relais an, wenn dieses System es nicht ausschalten kann.",
    ),
    "relay_stuck": both(
        "The Shelly's relay stayed on for longer than {seconds} s, so it may hold the "
        "opener's input. Check that the Shelly switches off by itself after one second (rule "
        "G7).",
        "Das Relais des Shelly war länger als {seconds} Sek. an und hält vielleicht den Eingang "
        "des Antriebs fest. Prüfe, ob der Shelly nach einer Sekunde selbst abschaltet (Regel "
        "G7).",
    ),
    "not_stored": both(
        "The garage door's state cannot be stored, so a standing problem or the check of an "
        "impulse would not outlast a restart. Look at the disk of the server.",
        "Der Zustand des Garagentors kann nicht gespeichert werden. Ein offenes Problem oder "
        "die Prüfung eines Impulses ginge bei einem Neustart verloren. Prüfe den Datenträger "
        "des Servers.",
    ),
    "state_unreadable": both(
        "The garage door's stored state could not be read.",
        "Der gespeicherte Zustand des Garagentors konnte nicht gelesen werden.",
    ),
    "stored_unreadable": both(
        "a problem was stored that could not be read",
        "ein gespeichertes Problem konnte nicht gelesen werden",
    ),
    "stored_problem": both("a stored problem", "ein gespeichertes Problem"),
    "check_unreadable": both(
        "The check of an impulse was stored but could not be read, so it is not known what the "
        "door did after it (rule G2).",
        "Die Prüfung eines Impulses war gespeichert, konnte aber nicht gelesen werden. Es ist "
        "unbekannt, was das Tor danach getan hat (Regel G2).",
    ),
    "found_closed": both("said closed", "„geschlossen“ gemeldet"),
    "found_not_closed": both("said not closed", "„nicht geschlossen“ gemeldet"),
    "found_unknown": both("could not be read", "nichts Lesbares gemeldet"),
    "interrupted_open": both(
        "The check of the command to open the garage door at {sent} was interrupted by a stop "
        "of Home Assistant or of this integration, and after the start the contact {found}: it "
        "is not known what the door did after the impulse (rule G2).",
        "Home Assistant oder diese Integration wurde gestoppt, bevor der Befehl zum Öffnen des "
        "Garagentors von {sent} Uhr geprüft war. Nach dem Start hat der Kontakt {found}. Was "
        "das Tor nach dem Impuls getan hat, ist unbekannt (Regel G2).",
    ),
    "interrupted_close": both(
        "The check of the command to close the garage door at {sent} was interrupted by a stop "
        "of Home Assistant or of this integration, and after the start the contact {found}: it "
        "is not known what the door did after the impulse (rule G2).",
        "Home Assistant oder diese Integration wurde gestoppt, bevor der Befehl zum Schließen "
        "des Garagentors von {sent} Uhr geprüft war. Nach dem Start hat der Kontakt {found}. "
        "Was das Tor nach dem Impuls getan hat, ist unbekannt (Regel G2).",
    ),
    "failed_open": both(
        "The command to open the garage door at {sent} did not do what it should: the contact "
        "{what} (rule G2).",
        "Nach dem Befehl zum Öffnen des Garagentors um {sent} Uhr ist nicht bestätigt, dass er "
        "gewirkt hat: Der Kontakt {what} (Regel G2).",
    ),
    "failed_close": both(
        "The command to close the garage door at {sent} did not do what it should: the contact "
        "{what} (rule G2).",
        "Nach dem Befehl zum Schließen des Garagentors um {sent} Uhr ist nicht bestätigt, dass "
        "er gewirkt hat: Der Kontakt {what} (Regel G2).",
    ),
    "what_unreadable": both(
        "could not be read when the check was due, so it is not known what the door did",
        "war bei der Prüfung nicht lesbar, deshalb ist unbekannt, was das Tor getan hat",
    ),
    "what_open": both(
        "still said closed {seconds} s after the impulse to open: the door may be locked, or "
        "the contact may be wrong (stuck at closed) and the impulse may have moved an open door",
        "meldete {seconds} Sek. nach dem Impuls zum Öffnen noch „geschlossen“: Das Tor ist "
        "vielleicht verriegelt, oder der Kontakt ist defekt (hängt auf „geschlossen“) und der "
        "Impuls hat ein offenes Tor bewegt",
    ),
    "what_close": both(
        "did not say closed one travel time after the impulse to close: the door may have been "
        "moving and stopped, something may be in its way, or the contact may be wrong (wire "
        "broken, magnet shifted)",
        "meldete nach dem Impuls zum Schließen auch nach einer Fahrzeit nicht „geschlossen“: "
        "War das Tor gerade in Bewegung, hat der Impuls es vielleicht gestoppt; oder etwas "
        "steht im Weg, oder der Kontakt ist defekt (Kabelbruch, Magnet verrutscht)",
    ),
    "open_too_long": both(
        "The garage door has not been closed for more than {minutes} min (since {since}). This "
        "system never closes it by itself.",
        "Das Garagentor ist seit mehr als {minutes} Min. nicht geschlossen (seit {since} Uhr). "
        "Dieses System schließt es nie von selbst.",
    ),
    "unreachable": both(
        "The garage door's Shelly has not been reachable since {since}. While it is not, the "
        "door is not opened, neither by command nor on arrival.",
        "Der Shelly des Garagentors ist seit {since} Uhr nicht erreichbar. Solange wird das Tor "
        "weder per Befehl noch bei Ankunft geöffnet.",
    ),
    "arrival_refused": both(
        "An arrival did not open the garage door: {reason}.",
        "Das Garagentor wurde bei der Ankunft nicht geöffnet: {reason}.",
    ),
    "arrival_opened": both(
        "The garage door was opened because a phone arrived home ({time}). This system does "
        "not close it by itself.",
        "Das Garagentor wurde geöffnet, weil ein Handy zu Hause angekommen ist ({time} Uhr). "
        "Dieses System schließt es nicht von selbst.",
    ),
    "obstacle_problem": both(
        "the door has a problem that has not been cleared",
        "das Tor hat ein Problem, das noch nicht quittiert wurde",
    ),
    "obstacle_starting": both(
        "Home Assistant was still starting", "Home Assistant war noch beim Starten"
    ),
    "obstacle_unreadable": both(
        "the door's contact or the Shelly's relay cannot be read",
        "der Torkontakt oder das Relais des Shelly ist nicht lesbar",
    ),
    "obstacle_travel": both(
        "a travel time was running after an impulse", "nach einem Impuls lief noch die Fahrzeit"
    ),
    "obstacle_waiting": both(
        "the system was waiting one travel time after a start or a reconnection",
        "nach einem Start oder einer neuen Verbindung wartete das System noch eine Fahrzeit ab",
    ),
    "obstacle_not_closed": both(
        "the contact says the door is not closed",
        "der Kontakt meldet, dass das Tor nicht geschlossen ist",
    ),
    "obstacle_repeat": both(
        "the arrival rule opened the door less than {span} before (the repeat lock)",
        "die Ankunftsregel hat das Tor vor weniger als {span} geöffnet (Wiederholsperre)",
    ),
    # --- why the last command was refused (the card's sentence, work package 79) ---
    "refusal_problem": both(
        "The garage door has a problem that a person has to look at and clear first: {problems}",
        "Das Garagentor hat ein Problem, das sich zuerst jemand ansehen und quittieren muss: "
        "{problems}",
    ),
    "refusal_no_close": both(
        "Closing is not offered: the configuration names no light barrier (rule G9).",
        "Schließen wird nicht angeboten: In der Konfiguration steht keine Lichtschranke (Regel "
        "G9).",
    ),
    "refusal_starting": both(
        "Home Assistant is still starting (rule G6).",
        "Home Assistant startet noch (Regel G6).",
    ),
    "refusal_contact_unknown": both(
        "The Shelly cannot be reached or the door's contact has not reported, so the state of "
        "the door is not known (rule G5).",
        "Der Shelly ist nicht erreichbar oder der Torkontakt hat sich nicht gemeldet, deshalb "
        "ist der Zustand des Tors unbekannt (Regel G5).",
    ),
    "refusal_travel_time": both(
        "An impulse was sent less than one travel time ago; the next one is possible from "
        "{until} (rule G1).",
        "Der letzte Impuls ist weniger als eine Fahrzeit her. Der nächste ist ab {until} Uhr "
        "möglich (Regel G1).",
    ),
    "refusal_waiting": both(
        "After a start, or after the Shelly was unreachable, no impulse is sent for one travel "
        "time, until {until} (rule G6).",
        "Nach einem Start, oder nachdem der Shelly nicht erreichbar war, wird eine Fahrzeit lang "
        "kein Impuls gesendet, bis {until} Uhr (Regel G6).",
    ),
    "refusal_not_closed": both(
        "The contact says the door is not closed, so opening is not carried out (rule G2).",
        "Der Kontakt meldet, dass das Tor nicht geschlossen ist, deshalb wird nicht geöffnet "
        "(Regel G2).",
    ),
    "refusal_closed": both(
        "The contact says the door is closed, so closing is not carried out (rule G2).",
        "Der Kontakt meldet, dass das Tor geschlossen ist, deshalb wird nicht geschlossen "
        "(Regel G2).",
    ),
    "refusal_no_phone_home": both(
        "No phone named in the configuration is at home, so the door is not opened or closed by "
        "command (rule G9). A phone whose state is unknown or unavailable counts as not at home.",
        "Keines der Handys aus der Konfiguration ist zu Hause, deshalb wird das Tor nicht per "
        "Befehl geöffnet oder geschlossen (Regel G9). Ein Handy mit unbekanntem oder nicht "
        "erreichbarem Zustand gilt als nicht zu Hause.",
    ),
}


def text(key: str, language: str = ENGLISH, /, **values: object) -> str:
    """The sentence of ``key`` in ``language``; see ``language.render``."""
    return render(TEXTS, key, language, values)


def say(key: str, /, **values: object) -> Said:
    """The sentence of ``key``, to be written where it is shown."""
    return Said(TEXTS, key, values)
