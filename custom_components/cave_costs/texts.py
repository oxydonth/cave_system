"""What cave_costs says (concept section 15: the reminders of K11, the phone's answers and the
problem sensor), in both languages."""

from __future__ import annotations

from typing import Final

from .language import ENGLISH, Said, both, render

TEXTS: Final = {
    # --- the requests for a reading ---
    "title_reading": both("Heating costs: reading", "Heizkosten: Ablesung"),
    "title_held": both("Heating costs: reading held", "Heizkosten: Wert zurückgehalten"),
    "title_reference": both("Heating costs: reference-date value", "Heizkosten: Stichtagswert"),
    "title_due": both("Heating costs: readings due", "Heizkosten: Ablesung fällig"),
    "enter_value": both("Enter the value", "Wert eingeben"),
    "save": both("Save", "Speichern"),
    "current_value": both("Current value", "Aktueller Wert"),
    "reference_value": both("Reference-date value", "Stichtagswert"),
    "later": both("Later", "Später"),
    "request": both(
        "{name}: note the current value of the allocator {serial}, the value without a letter.",
        "{name}: Lies den aktuellen Wert des Heizkostenverteilers {serial} ab (den Wert ohne "
        "Buchstaben).",
    ),
    "request_last": both(
        "{request} Its last reading is from {day}.",
        "{request} Letzte Ablesung am {day}.",
    ),
    "not_recorded": both("Not recorded: {why}. {message}", "Nicht gespeichert: {why}. {message}"),
    "held": both(
        "{name}: {reason}. Confirm or correct it on the costs view.",
        "{name}: {reason}. Bestätige oder korrigiere den Wert in der Kostenansicht.",
    ),
    "reference": both(
        "{name}: a reference date lies between this reading and the one before. Enter the "
        'reference-date value, the one the display shows after "M".',
        "{name}: Zwischen dieser und der letzten Ablesung liegt ein Stichtag. Gib den "
        "Stichtagswert ein (den das Display nach „M“ zeigt).",
    ),
    "reference_persistent": both(
        "{name}: the reading after the reference date ({days}) needs the reference-date value, "
        'the one the display shows after "M". Enter it with the form on the costs view: '
        "[Enter it]({path}).",
        "{name}: Für die Ablesung nach dem Stichtag ({days}) fehlt der Stichtagswert (den das "
        "Display nach „M“ zeigt). Gib ihn im Formular der Kostenansicht ein: "
        "[Eingeben]({path}).",
    ),
    "due": both(
        "Note the current value of each allocator (the value without a letter, shown for two "
        "seconds) and enter it on the costs view: [Enter the readings]({path}).\n\n{lines}",
        "Lies den aktuellen Wert jedes Heizkostenverteilers ab (den Wert ohne Buchstaben, zwei "
        "Sekunden sichtbar) und gib ihn in der Kostenansicht ein: [Werte "
        "eingeben]({path}).\n\n{lines}",
    ),
    "due_line": both("- {name}", "- {name}"),
    "due_line_last": both("- {name} (last read on {day})", "- {name} (zuletzt am {day})"),
    "not_a_number": both('"{reply}" is not a number', "„{reply}“ ist keine Zahl"),
    # --- why a value was refused or held ---
    "future": both("{when} lies in the future", "{when} liegt in der Zukunft"),
    "below_zero": both(
        "a display never shows a value below 0", "ein Display zeigt nie einen Wert unter 0"
    ),
    "reference_below_zero": both(
        "a reference-date value is never below 0", "ein Stichtagswert ist nie kleiner als 0"
    ),
    "before_first": both(
        "{when} is before {name}'s first allocator started on {start}",
        "{when} liegt vor dem Start des ersten Verteilers von {name} am {start}",
    ),
    "no_boundary": both(
        "no reference date lies between this reading and the one before it, so there is no "
        "reference-date value to enter with it",
        "zwischen dieser und der letzten Ablesung liegt kein Stichtag, deshalb gibt es keinen "
        "Stichtagswert dazu",
    ),
    "reference_lower": both(
        "the reference-date value {value} is lower than {previous}, read on {when} before the "
        "reference date",
        "der Stichtagswert {value} ist kleiner als {previous}, abgelesen am {when} vor dem "
        "Stichtag",
    ),
    "below_start": both(
        "{value} is lower than the start value {start} of the allocator {serial}",
        "{value} ist kleiner als der Startwert {start} des Verteilers {serial}",
    ),
    "below_start_replaced": both(
        "{value} is lower than the start value {start} of the allocator {serial}, which "
        "replaced the one read before",
        "{value} ist kleiner als der Startwert {start} des Verteilers {serial}, der den zuvor "
        "abgelesenen ersetzt hat",
    ),
    "below_previous": both(
        "{value} is lower than {previous}, read on {when}. Within a billing period the display "
        "only counts up; a lower value is accepted only when a reference date lies between the "
        "two readings, or an exchange of the allocator, entered in costs.yaml and applied, does",
        "{value} ist kleiner als {previous}, abgelesen am {when}. Innerhalb eines "
        "Abrechnungszeitraums zählt das Display nur hoch; ein kleinerer Wert geht nur, wenn "
        "ein Stichtag dazwischen liegt oder ein in costs.yaml eingetragener und angewendeter "
        "Gerätetausch",
    ),
    "too_fast": both(
        "{value} would mean {per_day} units a day since {when}, more than the {limit} the "
        "configuration allows; it is kept, and counts once it is confirmed",
        "{value} wären {per_day} Einheiten am Tag seit {when}, mehr als die erlaubten {limit}; "
        "der Wert bleibt gespeichert und zählt, sobald er bestätigt ist",
    ),
    "higher_later": both(
        "{value} is higher than {following}, read later on {when}",
        "{value} ist größer als {following}, später abgelesen am {when}",
    ),
    "no_radiator": both(
        'there is no radiator "{radiator}" in costs.yaml',
        "in costs.yaml gibt es keinen Heizkörper „{radiator}“",
    ),
    "no_reading_id": both(
        "reading {reading} of {name} does not exist or has already been corrected",
        "Ablesung {reading} von {name} gibt es nicht oder sie wurde schon korrigiert",
    ),
    "nothing_to_correct": both(
        "{name} has no reading to correct yet", "{name} hat noch keine Ablesung zum Korrigieren"
    ),
    # --- why the radio telegrams cannot be read ---
    "reason_key_missing": both(
        "they are encrypted and costs.yaml has no key for it; only the metering company has "
        "the key (ask it, or keep entering the readings on the phone or the dashboard)",
        "sie sind verschlüsselt und in costs.yaml steht kein Schlüssel; den hat nur der "
        "Messdienstleister (frag dort nach oder trage die Werte weiter am Handy oder im "
        "Dashboard ein)",
    ),
    "reason_key_wrong": both(
        "the key in costs.yaml does not decrypt them; check it with the metering company",
        "der Schlüssel in costs.yaml passt nicht; frag beim Messdienstleister nach",
    ),
    "reason_not_encrypted": both(
        "costs.yaml has a key for it, but they are not encrypted; remove the key",
        "in costs.yaml steht ein Schlüssel, die Telegramme sind aber unverschlüsselt; entferne "
        "den Schlüssel",
    ),
    "reason_not_decoded": both(
        "wmbusmeters received them but could not read the values (a version of the device "
        "that its driver does not know?)",
        "wmbusmeters empfängt sie, kann die Werte aber nicht lesen (eine Geräteversion, die "
        "der Treiber nicht kennt?)",
    ),
    # --- the problem sensor ---
    "answer_refused": both(
        "{name}: a value answered on the phone could not be recorded: {reason}",
        "{name}: Ein am Handy eingegebener Wert wurde nicht gespeichert: {reason}",
    ),
    "outdoor_class": both(
        "The outdoor temperature entity {entity} is not a temperature (device class "
        "{device_class}); the table of monthly means is used instead",
        "Die Außentemperatur-Entität {entity} ist keine Temperatur (Geräteklasse "
        "{device_class}); stattdessen gelten die Monatsmittel",
    ),
    "outdoor_unit": both(
        "The outdoor temperature entity {entity} has the unit {unit}, not °C or °F; the table "
        "of monthly means is used instead",
        "Die Außentemperatur-Entität {entity} hat die Einheit {unit}, nicht °C oder °F; "
        "stattdessen gelten die Monatsmittel",
    ),
    "unit_none": both("none", "keine"),
    "mqtt_missing": both(
        "The allocators are configured to be received by radio, but Home Assistant's MQTT "
        "integration is not set up, so no telegram arrives",
        "Die Verteiler sollen per Funk empfangen werden, aber die MQTT-Integration von Home "
        "Assistant ist nicht eingerichtet, deshalb kommt kein Telegramm an",
    ),
    "price_missing": both(
        "The electricity price entity {entity} does not exist; the last price it showed holds "
        "until it does",
        "Die Strompreis-Entität {entity} existiert nicht; bis dahin gilt der letzte Preis",
    ),
    "price_unit": both(
        "The electricity price entity {entity} has the unit {unit}, not EUR/kWh; its value is "
        "not used, and the hours from now on have no price until it is",
        "Die Strompreis-Entität {entity} hat die Einheit {unit}, nicht EUR/kWh; ihr Wert wird "
        "nicht genutzt, die Stunden ab jetzt haben keinen Preis",
    ),
    "not_cooled": both(
        'Cooling costs: "{room}" is not a cooled room of the applied cooling.yaml, so its '
        "electricity is not counted",
        "Kühlkosten: „{room}“ ist kein gekühlter Raum in der angewendeten cooling.yaml, der "
        "Strom wird nicht gezählt",
    ),
    "cooling_reason": both("Cooling {name}: {reason}", "Kühlung {name}: {reason}"),
    "device_reason": both("Electricity {name}: {reason}", "Strom {name}: {reason}"),
    "device_counter_rose": both(
        "Electricity {name}: the energy counter rose by {kwh} kWh in the hour from {hour}, more "
        "than the device can draw in {gap} hour(s) (at most {bound} kWh); the hour is held and "
        "counts nothing. If the counter was misread, correct that hour's sum in Developer "
        "tools, Statistics (see docs/costs.md); it is then counted at the next full hour",
        "Strom {name}: Der Energiezähler ist in der Stunde ab {hour} um {kwh} kWh gestiegen, "
        "mehr als das Gerät in {gap} Std. ziehen kann (höchstens {bound} kWh). Die Stunde ist "
        "zurückgehalten und zählt nichts. Falls falsch abgelesen wurde, korrigiere die Summe "
        "dieser Stunde unter Entwicklerwerkzeuge, Statistiken (siehe docs/costs.md). Sie zählt "
        "dann ab der nächsten vollen Stunde",
    ),
    "counter_missing": both(
        "the energy counter {entity} does not exist",
        "der Energiezähler {entity} existiert nicht",
    ),
    "counter_class": both(
        "the energy counter {entity} has no state class total_increasing, so Home Assistant "
        "keeps no long-term statistics of it",
        "der Energiezähler {entity} hat nicht die Zustandsklasse total_increasing, Home "
        "Assistant führt keine Langzeitstatistik",
    ),
    "counter_unit": both(
        "the energy counter {entity} is in {unit}, not in kWh or Wh",
        "der Energiezähler {entity} zählt in {unit}, nicht in kWh oder Wh",
    ),
    "counter_rose": both(
        "Cooling {name}: the energy counter rose by {kwh} kWh in the hour from {hour}, more "
        "than the unit can draw in {gap} hour(s) (at most {bound} kWh); the hour is held and "
        "counts nothing. If the counter was misread, correct that hour's sum in Developer "
        "tools, Statistics (see docs/costs.md); it is then counted at the next full hour",
        "Kühlung {name}: Der Energiezähler ist in der Stunde ab {hour} um {kwh} kWh gestiegen, "
        "mehr als das Gerät in {gap} Std. ziehen kann (höchstens {bound} kWh). Die Stunde ist "
        "zurückgehalten und zählt nicht. War der Zähler falsch, korrigiere die Summe dieser "
        "Stunde unter Entwicklerwerkzeuge, Statistiken (siehe docs/costs.md); sie zählt dann ab "
        "der nächsten vollen Stunde",
    ),
    "no_reference": both(
        "the reference-date value of {name} for {day} has not been entered",
        "der Stichtagswert von {name} für den {day} fehlt",
    ),
    "readings_down": both(
        "the readings of {name} go down from {before} to {after} between {first} and {last}; "
        "check the readings and exchanges",
        "die Werte von {name} sinken zwischen {first} und {last} von {before} auf {after}; "
        "prüfe die Ablesungen und den Gerätetausch",
    ),
    "reading_held": both(
        "{name}: the reading {value} of {day} is held as implausible until it is confirmed or "
        "corrected",
        "{name}: Der Wert {value} vom {day} ist unplausibel und zurückgehalten, bis er "
        "bestätigt oder korrigiert ist",
    ),
    "bill_units": both(
        "bill {start} to {end}: allocator {serial} of {radiator} has {read} rated units by the "
        "readings and {billed} on the bill",
        "Abrechnung {start} bis {end}: Verteiler {serial} von {radiator} hat nach den "
        "Ablesungen {read} bewertete Einheiten, laut Abrechnung {billed}",
    ),
    "bill_total": both(
        "bill {start} to {end}: the readings make the heating {read} €, the bill {billed} €",
        "Abrechnung {start} bis {end}: nach den Ablesungen kostet die Heizung {read} €, laut "
        "Abrechnung {billed} €",
    ),
    # --- the reservations of the month in numbers (rule K2, work package 84) ---
    "month_estimated": both(
        "Estimated: a month without a reading at each end, and the running one, are spread over "
        "the days by the heating's hours.",
        "Geschätzt: Monate ohne Ablesung an beiden Enden und der laufende Monat werden nach den "
        "Heizstunden auf die Tage verteilt.",
    ),
    "month_rough": both(
        "Rough euros: scaled from the advance payment, which also covers hot water. They cannot "
        "tell a refund or a back payment.",
        "Grobe Euro: aus der Vorauszahlung hochgerechnet, die auch das Warmwasser enthält. Eine "
        "Rückzahlung oder Nachzahlung lässt sich daraus nicht ablesen.",
    ),
    "month_provisional": both(
        "Provisional euros: priced with a price that is not the bill of their period.",
        "Vorläufige Euro: mit einem Preis gerechnet, der nicht aus der Abrechnung dieses "
        "Zeitraums stammt.",
    ),
    "month_unverified": both(
        "The cooling's energy is unverified until it has been compared with a meter.",
        "Der Kühlstrom ist ungeprüft, bis er mit einem Zähler verglichen wurde.",
    ),
    "month_raw": both(
        "Raw units: a scale or rating factor is unknown, so they cannot be added to rated ones.",
        "Rohe Einheiten: Ein Umrechnungsfaktor fehlt, sie lassen sich nicht mit bewerteten "
        "vergleichen.",
    ),
    "month_base": both(
        "The base share is not known for every day, so these euros leave part of it out.",
        "Der Grundkostenanteil ist nicht für jeden Tag bekannt, diese Euro enthalten ihn nur "
        "teilweise.",
    ),
    "month_unpriced": both(
        "Some euros are missing: not every day or hour with consumption has a price.",
        "Manche Euro fehlen: Nicht jeder Tag und jede Stunde mit Verbrauch hat einen Preis.",
    ),
    "month_held": both(
        "Some hours of a counter are held as implausible and are not in the figures.",
        "Einige Stunden eines Zählers sind als unplausibel zurückgehalten und fehlen in den "
        "Zahlen.",
    ),
    "unknown": both("unknown", "unbekannt"),
    # Where a reading came from, and a day of the year (the reference date).
    "source_phone": both("phone", "Handy"),
    "source_dashboard": both("dashboard", "Dashboard"),
    "source_radio": both("radio", "Funk"),
    "month_day": both("{month}-{day}", "{day}.{month}."),
    "month_higher": both(
        "{name}: the reading {value} of {day} ({source}) is higher than {month_value}, the "
        "value the allocator sends for the end of {month}; check the reading and correct it",
        "{name}: Der Wert {value} vom {day} ({source}) ist größer als {month_value}, den der "
        "Verteiler als Monatsendwert zum {month} sendet. Prüfe und korrigiere die Ablesung",
    ),
    "reference_date_differs": both(
        "{name}: the allocator {serial} sends {sent} as its reference date, but costs.yaml says "
        "{day}; its reference-date values are not used until they agree",
        "{name}: Verteiler {serial} sendet als Stichtag {sent}, in costs.yaml steht {day}. "
        "Seine Stichtagswerte werden erst genutzt, wenn beides übereinstimmt",
    ),
    "stale_no_reference": both(
        "{name}: the allocator {serial} sends no reference date, since {since}, so its "
        "telegrams do not show that its period ended {ended}; its radio readings wait for the "
        "new period. Enter a reading on the phone or the dashboard meanwhile",
        "{name}: Verteiler {serial} sendet seit {since} keinen Stichtag, seine Telegramme "
        "zeigen nicht, dass der Zeitraum am {ended} endete. Die Funkwerte warten auf den neuen "
        "Zeitraum. Trage die Werte solange am Handy oder im Dashboard ein",
    ),
    "stale_behind": both(
        "{name}: the allocator {serial} still sends the period that ended {ended}, since "
        "{since} (its clock is behind?); its radio readings wait for the new period. Enter a "
        "reading on the phone or the dashboard meanwhile",
        "{name}: Verteiler {serial} sendet seit {since} noch den Zeitraum, der am {ended} "
        "endete (Uhr nachgehend?). Die Funkwerte warten auf den neuen Zeitraum. Trage die Werte "
        "solange am Handy oder im Dashboard ein",
    ),
    "silent": both(
        "{name}: no telegram of the allocator {serial} has arrived since {since}: out of the "
        "receiver's range, a version of the device that wmbusmeters' driver does not handle, "
        "or a serial number in costs.yaml that is not this allocator's? Enter the readings on "
        "the phone or the dashboard meanwhile",
        "{name}: Seit {since} kein Telegramm von Verteiler {serial}: außer Reichweite, eine "
        "Geräteversion, die wmbusmeters nicht kennt, oder eine falsche Seriennummer in "
        "costs.yaml? Trage die Werte solange am Handy oder im Dashboard ein",
    ),
    "cannot_decrypt": both(
        "{name}: the radio telegrams of the allocator {serial} cannot be decrypted: {reason}",
        "{name}: Die Funktelegramme von Verteiler {serial} lassen sich nicht entschlüsseln: "
        "{reason}",
    ),
    "cannot_decode": both(
        "{name}: the radio telegrams of the allocator {serial} cannot be decoded: {reason}",
        "{name}: Die Funktelegramme von Verteiler {serial} lassen sich nicht auslesen: {reason}",
    ),
    "radio_refused": both(
        "{name}: a value received by radio could not be recorded: {reason}",
        "{name}: Ein per Funk empfangener Wert wurde nicht gespeichert: {reason}",
    ),
}


def text(key: str, language: str = ENGLISH, /, **values: object) -> str:
    """The sentence of ``key`` in ``language``; see ``language.render``."""
    return render(TEXTS, key, language, values)


def say(key: str, /, **values: object) -> Said:
    """The sentence of ``key``, to be written where it is shown."""
    return Said(TEXTS, key, values)


def source(value: str) -> str:
    """Where a reading came from, as a piece of a sentence; one without a name as it is."""
    key = f"source_{value}"
    return say(key) if key in TEXTS else value
