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
    "not_asked": both(
        "{name}: not recorded, because the value is there already or the phone was not asked for "
        "it. See the costs view.",
        "{name}: Nicht gespeichert, weil der Wert schon da ist oder das Handy nicht danach gefragt "
        "wurde. Siehe Kostenansicht.",
    ),
    "reference": both(
        "{name}: this reading needs the value of the reference date before it. Enter the "
        'reference-date value, the one the display shows after "M".',
        "{name}: Zu dieser Ablesung fehlt der Wert vom Stichtag davor. Gib den "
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
    "due_together": both(
        "The allocators' readings are due. Enter them on the costs view.",
        "Die Heizkostenverteiler sind abzulesen. Gib die Werte in der Kostenansicht ein.",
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
    "reference_higher": both(
        "the reference-date value {value} is higher than the current value {current}, but these "
        "displays keep counting after the reference date",
        "der Stichtagswert {value} ist größer als der aktuelle Wert {current}, aber diese "
        "Displays zählen nach dem Stichtag weiter",
    ),
    "reference_above_final": both(
        "the reference-date value {value} is higher than the final value {final} of the "
        "allocator {serial}",
        "der Stichtagswert {value} ist größer als der Endwert {final} des Verteilers {serial}",
    ),
    "against_reference": both(
        "{value} does not fit the reference-date value {known} of {day}: these displays only "
        "count up",
        "{value} passt nicht zum Stichtagswert {known} vom {day}: Diese Displays zählen nur hoch",
    ),
    "below_previous_ever": both(
        "{value} is lower than {previous}, read on {when}. These displays keep counting after the "
        "reference date (display_restarts: false in costs.yaml); a lower value is accepted only "
        "after an exchange of the allocator, entered in costs.yaml and applied",
        "{value} ist kleiner als {previous}, abgelesen am {when}. Diese Displays zählen auch nach "
        "dem Stichtag weiter (display_restarts: false in costs.yaml); ein kleinerer Wert geht nur "
        "nach einem in costs.yaml eingetragenen und angewendeten Gerätetausch",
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
    "radio_not_subscribed": both(
        "Subscribing to the allocators' telegrams through Home Assistant's MQTT failed, so not "
        "every telegram arrives; it is tried again, and the log says why",
        "Die Telegramme der Verteiler konnten nicht über die MQTT-Integration von Home "
        "Assistant abonniert werden, deshalb kommt nicht jedes an; es wird erneut versucht, das "
        "Protokoll nennt den Grund",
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
        "Roheinheiten: Ein Umrechnungsfaktor fehlt, sie lassen sich nicht mit bewerteten "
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
    "source_service": both("service", "Dienst"),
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
    # --- the sentences in attributes that a card prints (work package 79, step 3) ---
    # Several sentences in a row, and several reasons.
    "sentences": both("{parts}", "{parts}"),
    "reasons": both("{parts}", "nicht berechenbar ({parts})"),
    "span": both("{first} to {last}", "{first} bis {last}"),
    # What a figure was priced with (rule K2's parts).
    "source_bill": both("the bill {start} to {end}", "Abrechnung {start} bis {end}"),
    "source_older_bill": both(
        "the price of the bill {start} to {end}", "Preis der Abrechnung {start} bis {end}"
    ),
    "source_price_landlord": both("the price from the landlord", "Preis vom Vermieter"),
    "source_price_metering_company": both(
        "the price from the metering company", "Preis vom Messdienstleister"
    ),
    "source_advance": both("the advance payment", "Vorauszahlung"),
    "source_base_share": both("base share, {source}", "Grundkosten, {source}"),
    # The estimate (rule K7).
    "note_estimate": both(
        "Estimated: the units read between two readings spread over the days by the room's "
        "degree-hours, and after the last reading the allocator's factor times the degree-hours. "
        "The days add up to each reading exactly; a single day can be off by half or more when "
        "its weather differs from the month's mean.",
        "Geschätzt: Die Einheiten zwischen zwei Ablesungen sind nach den Gradstunden des Raums "
        "auf die Tage verteilt, nach der letzten Ablesung gilt der Faktor des Verteilers mal die "
        "Gradstunden. Die Tage ergeben zusammen genau jede Ablesung. Ein einzelner Tag kann um "
        "die Hälfte oder mehr danebenliegen, wenn sein Wetter vom Monatsmittel abweicht.",
    ),
    "how_distributed": both(
        "spread over the days by the room's degree-hours",
        "nach den Gradstunden des Raums auf die Tage verteilt",
    ),
    "how_evenly": both(
        "spread evenly: the radiators were off throughout and the allocator still counted",
        "gleichmäßig verteilt: Die Heizkörper waren durchgehend aus und der Verteiler hat "
        "trotzdem gezählt",
    ),
    "how_degree_days": both(
        "spread by the table's degree-days: the heating's hours are not known for it",
        "nach den Gradtagen der Tabelle verteilt: Die Heizstunden sind dafür nicht bekannt",
    ),
    "how_factor": both(
        "after the last reading: the allocator's factor times the degree-hours",
        "nach der letzten Ablesung: Faktor des Verteilers mal Gradstunden",
    ),
    # Why a figure is missing or not priced.
    "no_estimate_yet": both(
        "no estimate after the last reading yet: it needs an interval between two readings with "
        "known degree-hours",
        "nach der letzten Ablesung noch keine Schätzung, dafür braucht es einen Abschnitt "
        "zwischen zwei Ablesungen mit bekannten Gradstunden",
    ),
    "units_unknown": both(
        "the units of this interval are not known",
        "die Einheiten dieses Abschnitts sind nicht bekannt",
    ),
    "no_edges": both(
        "{name} has no readings at the edges of this period",
        "{name}: keine Ablesungen an Anfang und Ende dieses Zeitraums",
    ),
    "no_price_for": both(
        "{name}: no price for {first} to {last}", "{name}: kein Preis für {first} bis {last}"
    ),
    "no_price_day": both("{name}: no price for {day}", "{name}: kein Preis für den {day}"),
    "factor_unknown_short": both(
        "{name}: scale or factor unknown", "{name}: Skala oder Faktor unbekannt"
    ),
    "factor_unknown": both(
        "{name}: the scale or rating factor is unknown",
        "{name}: Die Skala oder der Bewertungsfaktor ist unbekannt",
    ),
    "no_estimate_for": both(
        "{name} has no estimate for {day}", "{name}: keine Schätzung für den {day}"
    ),
    "no_readings_yet": both("{name} has no readings yet", "{name}: noch keine Ablesungen"),
    "no_readings_before": both(
        "{name} has no readings before {day}", "{name}: keine Ablesungen vor dem {day}"
    ),
    "no_estimate_all": both(
        "{name} has no estimate for all of {day}",
        "{name}: keine Schätzung für den ganzen {day}",
    ),
    "no_estimate_all_why": both(
        "{name} has no estimate for all of {day}: {why}",
        "{name}: keine Schätzung für den ganzen {day}: {why}",
    ),
    # The notes of the rough scale, of raw units and of the two weeks.
    "note_rough": both(
        "Rough euros spread the advance payment over the months, rooms and radiators by their "
        "units; they add up to the advance payments and cannot foretell a refund or a back "
        "payment.",
        "Grobe Euro verteilen die Vorauszahlung nach den Einheiten auf Monate, Räume und "
        "Heizkörper. Sie ergeben zusammen die Vorauszahlungen und sagen keine Rückzahlung oder "
        "Nachzahlung voraus.",
    ),
    "note_hot_water": both(
        "The advance payment also covers hot water, so these rough euros are rougher still.",
        "Die Vorauszahlung enthält auch das Warmwasser, deshalb sind diese groben Euro noch "
        "gröber.",
    ),
    "note_rough_raw": both(
        "They spread euros over raw units, because a scale or factor is unknown.",
        "Sie verteilen die Euro nach Roheinheiten, weil eine Skala oder ein Faktor unbekannt ist.",
    ),
    "note_extrapolated": both(
        "Before a year of readings, the year is extrapolated by its degree-days.",
        "Solange noch kein Jahr abgelesen ist, wird das Jahr nach seinen Gradtagen hochgerechnet.",
    ),
    "note_raw": both(
        "Shares of raw units: while a scale or rating factor is unknown, they may differ from "
        "what will be billed.",
        "Anteile an Roheinheiten: Solange eine Skala oder ein Bewertungsfaktor unbekannt ist, "
        "können sie von der Abrechnung abweichen.",
    ),
    "note_week": both(
        "Raw units of the radiators are added up, which is no fair sum while their rating "
        "factors differ. Nothing is corrected for the weather.",
        "Addiert werden die Roheinheiten der Heizkörper, was bei verschiedenen "
        "Bewertungsfaktoren keine faire Summe ist. Das Wetter wird nicht herausgerechnet.",
    ),
    # What did it bring? (rules K17 to K29, concept section 15.6).
    "change_whole_flat": both("The whole flat.", "Die ganze Wohnung."),
    "change_rooms": both("Rooms: {rooms}.", "Räume: {rooms}."),
    "change_joined": both(
        "Changes less than 28 days apart are judged as one: {days}.",
        "Änderungen mit weniger als 28 Tagen Abstand werden als eine beurteilt: {days}.",
    ),
    "change_less": both(
        "{low} to {high} % fewer units at equal weather.",
        "{low} bis {high} % weniger Einheiten bei gleichem Wetter.",
    ),
    "change_more": both(
        "{low} to {high} % more units at equal weather.",
        "{low} bis {high} % mehr Einheiten bei gleichem Wetter.",
    ),
    "change_waiting": both("Waiting.", "Noch offen."),
    "change_cannot_tell": both("Cannot tell.", "Nicht zu erkennen."),
    "change_cannot_tell_yet": both("Cannot tell yet.", "Noch nicht zu erkennen."),
    "change_not_yet": both(
        "A reading on or after {day} helps.", "Eine Ablesung ab dem {day} hilft weiter."
    ),
    "change_reference_missing": both(
        'The reference-date value of {radiator} is missing, the one the display shows after "M".',
        "Für {radiator} fehlt der Stichtagswert (den das Display nach „M“ zeigt).",
    ),
    "change_units_unknown": both(
        "The units of {radiator} are not known: its readings go down.",
        "Die Einheiten von {radiator} sind unbekannt: Die Ablesungen werden kleiner.",
    ),
    "change_reading_missing": both(
        "{radiator} was not read when the other radiators were.",
        "{radiator} wurde nicht zusammen mit den anderen Heizkörpern abgelesen.",
    ),
    "change_too_small": both(
        "Too small to be seen here: a change of less than about {percent} % does not show. The "
        "calculator says what such a change should bring.",
        "Zu klein, um es hier zu sehen: Eine Änderung unter etwa {percent} % zeigt sich nicht. "
        "Der Rechner sagt, was so eine Änderung bringen müsste.",
    ),
    "change_other_rooms": both(
        "The other rooms changed the same way, so the building or the season may be the cause.",
        "Die anderen Räume haben sich genauso verändert. Das kann am Gebäude oder an der "
        "Jahreszeit liegen.",
    ),
    "change_factor_unknown": both(
        "The rating factor of {radiator} is not known.",
        "Der Bewertungsfaktor von {radiator} ist nicht bekannt.",
    ),
    "change_outdoor_unknown": both(
        "The outdoor temperature is not known for enough of the days. Enter the month's mean in "
        "costs.yaml or name an outdoor sensor.",
        "Die Außentemperatur ist nicht für genügend Tage bekannt. Trag das Monatsmittel in "
        "costs.yaml ein oder nenne einen Außenfühler.",
    ),
    "change_no_heating_before": both(
        "There was hardly any heating before the change, so there is nothing to compare with.",
        "Vor der Änderung wurde kaum geheizt, es gibt also nichts zum Vergleichen.",
    ),
    "change_little_before": both(
        "There are less than 14 days of readings before the change.",
        "Vor der Änderung liegen weniger als 14 Tage Ablesungen vor.",
    ),
    "change_little_after": both(
        "The next change, or 180 days, came before 14 days of readings after this one.",
        "Die nächste Änderung oder die Grenze von 180 Tagen kam, bevor 14 Tage Ablesungen "
        "danach vorlagen.",
    ),
    "change_away": both(
        "The heating was turned down on far more days of one side.",
        "Auf einer Seite war die Heizung an viel mehr Tagen heruntergeregelt.",
    ),
    "change_look": both(
        "Judged from the first {days} days of readings after the change.",
        "Beurteilt anhand der ersten {days} Tage mit Ablesungen nach der Änderung.",
    ),
    "change_next_look": both(
        "The next look is with a reading from {day}.",
        "Die nächste Prüfung folgt mit einer Ablesung ab dem {day}.",
    ),
    "change_before": both(
        "Before: {first} to {last}, {days} days, {units} units, {degree_days} degree-days.",
        "Vorher: {first} bis {last}, Tage: {days}, Einheiten: {units}, Gradtage: {degree_days}.",
    ),
    "change_after": both(
        "After: {first} to {last}, {days} days, {units} units, {degree_days} degree-days.",
        "Nachher: {first} bis {last}, Tage: {days}, Einheiten: {units}, Gradtage: {degree_days}.",
    ),
    "change_raw": both(
        "These are units as the displays show them, not rated ones.",
        "Das sind Einheiten wie auf dem Display, nicht bewertet.",
    ),
    "change_apart": both(
        "The two sides lie {days} days apart.", "Zwischen beiden Seiten liegen {days} Tage."
    ),
    "change_radiator": both(
        "{name}: {before} units before, {after} after",
        "{name}: vorher {before} Einheiten, nachher {after}",
    ),
    "change_radiator_less": both("{line}, {percent} % fewer.", "{line}, {percent} % weniger."),
    "change_radiator_more": both("{line}, {percent} % more.", "{line}, {percent} % mehr."),
    "change_radiator_only": both("{line}.", "{line}."),
    "change_witnesses": both(
        "The rooms without a change, over the same days: {rooms}.",
        "Die Räume ohne Änderung in denselben Tagen: {rooms}.",
    ),
    "change_witness_less": both(
        "In the middle they counted {percent} % fewer units.",
        "Im mittleren Wert haben sie {percent} % weniger Einheiten gezählt.",
    ),
    "change_witness_more": both(
        "In the middle they counted {percent} % more units.",
        "Im mittleren Wert haben sie {percent} % mehr Einheiten gezählt.",
    ),
    "change_few_rooms": both(
        "Fewer than three other rooms can serve as a witness, so the range is wider.",
        "Weniger als drei andere Räume taugen zum Vergleich, deshalb ist die Spanne breiter.",
    ),
    "change_no_witness_flat": both(
        "The change is of the whole flat, so no other room can be a witness and the range is "
        "wider.",
        "Die Änderung betrifft die ganze Wohnung. Deshalb kann kein anderer Raum zum Vergleich "
        "dienen, und die Spanne ist breiter.",
    ),
    "change_flat_less": both(
        "That is about {low} to {high} of 100 units of the flat less, if the other rooms stay as "
        "they are.",
        "Das sind etwa {low} bis {high} von 100 Einheiten der Wohnung weniger, wenn die anderen "
        "Räume so bleiben.",
    ),
    "change_flat_more": both(
        "That is about {low} to {high} of 100 units of the flat more, if the other rooms stay as "
        "they are.",
        "Das sind etwa {low} bis {high} von 100 Einheiten der Wohnung mehr, wenn die anderen "
        "Räume so bleiben.",
    ),
    "change_target": both(
        "{room}: mean target {before} °C before, {after} °C after.",
        "{room}: mittlere Zieltemperatur vorher {before} °C, nachher {after} °C.",
    ),
    "change_hours": both(
        "{room}: heating wanted on {before} hours a day before, {after} after.",
        "{room}: Heizung gewollt vorher {before} Stunden am Tag, nachher {after}.",
    ),
    "change_comfort_moved": both(
        "{room}: the comfort temperature was different after the change.",
        "{room}: Die Komforttemperatur war nach der Änderung anders.",
    ),
    "change_eco_moved": both(
        "{room}: the eco temperature was different after the change.",
        "{room}: Die Absenktemperatur war nach der Änderung anders.",
    ),
    "change_hours_moved": both(
        "{room}: the heating hours were different after the change.",
        "{room}: Die Heizzeiten waren nach der Änderung anders.",
    ),
    "change_away_before": both(
        "The heating was turned down on more days before the change.",
        "Vor der Änderung war die Heizung an mehr Tagen heruntergeregelt.",
    ),
    "change_away_after": both(
        "The heating was turned down on more days after the change.",
        "Nach der Änderung war die Heizung an mehr Tagen heruntergeregelt.",
    ),
    # The bill's comparison (rule K6).
    "bill_no_readings": both("no readings in this period", "nichts in diesem Zeitraum"),
    "bill_no_reading_after": both(
        "no reading after the reference date yet", "noch nichts nach dem Stichtag"
    ),
    "bill_no_reading_edge": both(
        "no reading at an edge of the period",
        "unbekannt (am Anfang oder Ende des Zeitraums fehlt eine Ablesung)",
    ),
    "bill_factor_unknown": both(
        "the scale or rating factor is unknown",
        "unbekannt (Skala oder Bewertungsfaktor fehlt)",
    ),
    "bill_line_problem": both("{why}", "nicht berechenbar ({why})"),
    "bill_nothing_read": both("no readings in the period", "nichts im Zeitraum"),
    "bill_price_only": both(
        "no readings in this period: the bill gives its price to the periods after it",
        "unbekannt (keine Ablesungen in diesem Zeitraum; die Abrechnung liefert ihren Preis "
        "für die Zeiträume danach)",
    ),
    # --- the calculator (rule K9): what is missing ---
    "calc_unknown_change": both(
        '"{change}" is not a change the calculator knows',
        "„{change}“ ist keine Änderung, die der Rechner kennt",
    ),
    "calc_unknown_room": both(
        '"{room}" is not a room of the cost configuration',
        "„{room}“ ist kein Raum der Kostenkonfiguration",
    ),
    "calc_no_first_day": both(
        "the period ends on {end} but has no first day: give the first day (from) too, or "
        "neither for the default period",
        "der Zeitraum endet am {end}, hat aber keinen ersten Tag: Gib auch den ersten Tag "
        "(ab) an, oder keinen der beiden für den Standardzeitraum",
    ),
    "calc_end_before_start": both(
        "the period's end {end} lies before its start {start}",
        "das Ende des Zeitraums {end} liegt vor seinem Anfang {start}",
    ),
    "calc_not_driven": both(
        "{room} ({radiators}): the system does not drive its radiators, so it has no degree-hours",
        "{room} ({radiators}): Das System steuert die Heizkörper dort nicht, deshalb gibt es "
        "keine Gradstunden",
    ),
    "calc_too_few": both(
        "{name}: {count} reading interval(s) with positive degree-hours covering {days} days "
        "from {start} to {end}; the calculator needs at least {least} covering {span} days",
        "{name}: zu wenige oder zu kurze Ableseabschnitte mit Gradstunden: {count} mit "
        "zusammen {days} Tagen ({start} bis {end}), der Rechner braucht mindestens {least} "
        "mit zusammen {span} Tagen",
    ),
    "calc_no_readings": both(
        "no radiator in the chosen rooms has readings",
        "kein Heizkörper in den gewählten Räumen hat Ablesungen",
    ),
    # --- the calculator: what the answer leaves out ---
    "calc_follows_away": both(
        "{name} keeps its schedule while the home is away (follows_away: false in "
        "heating.yaml), so days away change nothing in it.",
        "{name} behält bei Abwesenheit den Wochenplan (follows_away: false in heating.yaml), "
        "deshalb ändern Tage unterwegs dort nichts.",
    ),
    "caveat_outdoor": both(
        "The outdoor temperature is the table's long-term monthly mean for some of these "
        "months, not the real one: a month 2 K colder than its mean, at about 15 K between "
        "inside and outside, makes the factor and the stated saving about 13 % too large. "
        "Entering the real monthly values (outdoor_temperatures.months in costs.yaml) removes "
        "most of it.",
        "Als Außentemperatur gilt für einige dieser Monate das langjährige Monatsmittel der "
        "Tabelle, nicht der echte Wert: Ein Monat, der 2 K kälter als sein Mittel war, macht "
        "bei etwa 15 K zwischen innen und außen den Faktor und die genannte Ersparnis um etwa "
        "13 % zu groß. Mit den echten Monatswerten (outdoor_temperatures.months in costs.yaml) "
        "verschwindet das meiste davon.",
    ),
    "caveat_setback": both(
        "This is a longer or deeper setback: it saves less than its degree-hours say, because "
        "the room and its walls keep heat through the setback and are warmed again afterwards.",
        "Das ist eine längere oder tiefere Absenkung: Sie spart weniger, als ihre Gradstunden "
        "sagen, weil Raum und Wände während der Absenkung Wärme halten und danach wieder "
        "aufgeheizt werden.",
    ),
    "caveat_walls": both(
        "Heat stored in the walls is not modelled: the room follows a changed target with a delay.",
        "Die in den Wänden gespeicherte Wärme ist nicht berücksichtigt: Der Raum folgt einer "
        "geänderten Zieltemperatur mit Verzögerung.",
    ),
    "caveat_neighbours": both(
        "Heat from and to the neighbours' flats is not modelled.",
        "Wärme aus den Nachbarwohnungen und dorthin ist nicht berücksichtigt.",
    ),
    "caveat_sun": both(
        "The sun, cooking and people are not modelled.",
        "Sonne, Kochen und Personen sind nicht berücksichtigt.",
    ),
    "caveat_start": both(
        "The allocators' start temperature is not modelled: a lukewarm radiator may count nothing.",
        "Die Starttemperatur der Verteiler ist nicht berücksichtigt: An einem lauwarmen "
        "Heizkörper zählen sie womöglich nichts.",
    ),
    "caveat_flow": both(
        "The building's own regulation of the flow temperature is not modelled.",
        "Die Regelung der Vorlauftemperatur durch das Haus ist nicht berücksichtigt.",
    ),
    "caveat_building": both(
        "The price per unit depends on the whole building's consumption, so a saving of the "
        "flat changes the price only a little and the units a lot.",
        "Der Preis je Einheit hängt vom Verbrauch des ganzen Hauses ab. Sparst du in der "
        "Wohnung, ändert sich der Preis nur wenig, die Einheiten aber deutlich.",
    ),
    "caveat_base": both(
        "A saving reduces only the consumption share of the bill; the base share stays.",
        "Sparen senkt nur den Verbrauchsanteil der Abrechnung, die Grundkosten bleiben.",
    ),
    "caveat_rule_of_thumb": both(
        "A widely repeated rule of thumb says each kelvin less saves about 6 % of the heating "
        "energy (BUND Naturschutz); the Umweltbundesamt says only that every degree less saves "
        "energy. The figure above is this flat's own.",
        "Eine oft genannte Faustregel sagt, jedes Grad weniger spare etwa 6 % Heizenergie (BUND "
        "Naturschutz). Das Umweltbundesamt sagt nur, dass jedes Grad weniger Energie spart. Die "
        "Zahl oben ist die eigene dieser Wohnung.",
    ),
    # --- the calculator: why there are no euros ---
    "calc_factor_unknown": both(
        "the scale or rating factor of an allocator is unknown",
        "die Skala oder der Bewertungsfaktor eines Verteilers ist unbekannt",
    ),
    "calc_no_price_day": both("no price covers {day}", "für den {day} gilt kein Preis"),
    "calc_no_price_days": both(
        "no price covers {first} to {last} ({count} days with a change)",
        "für {first} bis {last} gilt kein Preis (Tage mit einer Änderung: {count})",
    ),
    # --- the cooling's and the devices' electricity (rules K8 and K13) ---
    "note_hourly": both(
        "Counted up to the last full hour, from Home Assistant's hourly statistics.",
        "Gezählt bis zur letzten vollen Stunde, aus den Stundenstatistiken von Home Assistant.",
    ),
    "note_unverified": both(
        "Unverified: the unit's own energy counter, not yet compared with a metering plug or "
        "the flat's meter (the hardware acceptance checklist; cooling.verified in costs.yaml).",
        "Ungeprüft: der eigene Energiezähler des Geräts, noch nicht mit einer Messsteckdose "
        "oder dem Wohnungszähler verglichen (Hardware-Abnahmeliste; cooling.verified in "
        "costs.yaml).",
    ),
    "no_price_configured": both(
        "no electricity price is configured ({section}.prices or {section}.price_entity)",
        "es ist kein Strompreis eingetragen ({section}.prices oder {section}.price_entity)",
    ),
    "no_price_hours": both(
        "no electricity price covers {count} hour(s) with energy, {span}",
        "für Stunden mit Verbrauch gilt kein Strompreis ({span}, Anzahl: {count})",
    ),
    "other_rooms_unpriced": both(
        "another room's hours have no price", "Stunden eines anderen Raums haben keinen Preis"
    ),
    "cool_coarse": both(
        "Coarser than the heating's answer: the PortaSplit regulates on its own sensor near the "
        "floor, and the sun on the room, the window kept ajar for the refrigerant line and the "
        "hours it runs decide more of its electricity than the outdoor temperature does.",
        "Gröber als die Antwort für die Heizung: Die PortaSplit regelt nach ihrem eigenen "
        "Fühler in Bodennähe, und die Sonne im Raum, das für die Kältemittelleitung gekippte "
        "Fenster und die Laufzeit bestimmen ihren Stromverbrauch stärker als die "
        "Außentemperatur.",
    ),
    "cool_table": both(
        "For some of the hours cooled the outdoor temperature is the table's long-term monthly "
        "mean, not a measured one: name the outdoor unit's temperature sensor "
        "(outdoor_temperature under cooling.rooms) for a better answer.",
        "Für einige der gekühlten Stunden gilt als Außentemperatur das langjährige Monatsmittel "
        "der Tabelle, kein gemessener Wert: Trage den Temperaturfühler des Außengeräts ein "
        "(outdoor_temperature unter cooling.rooms), dann wird die Antwort besser.",
    ),
    "cool_recomputed": both(
        "The same hours are recomputed with the changed target: a higher target would also "
        "have started the unit later and less often, which this does not model.",
        "Es werden dieselben Stunden mit der geänderten Zieltemperatur neu berechnet: Bei "
        "höherer Zieltemperatur wäre das Gerät auch später und seltener angelaufen, das ist "
        "nicht berücksichtigt.",
    ),
    "cool_own_counter": both(
        "The counter is the unit's own; it was compared with a meter on the checklist's day only.",
        "Der Zähler ist der des Geräts. Er wurde nur am Tag der Abnahme mit einem Messgerät "
        "verglichen.",
    ),
    "cool_not_configured": both(
        "no cooling costs are configured (cooling in costs.yaml)",
        "es sind keine Kühlkosten eingerichtet (cooling in costs.yaml)",
    ),
    "cool_unknown_room": both(
        '"{room}" is not a cooled room of the cost configuration',
        "„{room}“ ist kein gekühlter Raum der Kostenkonfiguration",
    ),
    "cool_not_verified": both(
        "the energy counter has not been compared with a meter yet (the hardware acceptance "
        "checklist; cooling.verified in costs.yaml): the calculator needs {days} days of "
        "verified counter",
        "der Energiezähler wurde noch nicht mit einem Messgerät verglichen "
        "(Hardware-Abnahmeliste; cooling.verified in costs.yaml): Der Rechner braucht {days} "
        "Tage mit geprüftem Zähler",
    ),
    "cool_too_few": both(
        "{name}: {count} day(s) of verified counter without a held hour from {first} to {end}; "
        "the calculator needs at least {least}",
        "{name}: Tage mit geprüftem Zähler ohne zurückgehaltene Stunde von {first} bis {end}: "
        "{count}, der Rechner braucht mindestens {least}",
    ),
    "cool_no_hour": both(
        "{name}: the unit cooled no hour with the outdoor temperature above the target from "
        "{first} to {end}, so the counter cannot be related to the weather",
        "{name}: Von {first} bis {end} hat das Gerät in keiner Stunde gekühlt, in der es "
        "draußen wärmer als die Zieltemperatur war. Der Zähler lässt sich so nicht mit dem "
        "Wetter vergleichen",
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
