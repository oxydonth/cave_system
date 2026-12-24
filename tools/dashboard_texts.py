"""Every text that ``render_dashboard.py`` writes into the generated dashboards (work package 79),
as a table: per key one text per language, with named placeholders, ``{name}``, of the shape of
the integrations' ``texts.py``.

A key is a whole sentence or a complete label, never a scrap of one; singular and plural, and each
form of a sentence that depends on a state, are keys of their own. A new card brings its texts
here, in both languages. The generator puts a text into the file with a helper that escapes it for
its place (a plain YAML value, a template's raw text or a string of a Jinja expression), never by
hand. An owner's name is a value of a placeholder: ``split`` cuts the text at its placeholders
first, so that a value is never read as one.

``en`` is the English text, ``de`` the German one, written to a household that says "du". This
module imports nothing.

To add a text:
1. a key here with the whole sentence, ``_("... {name} ...", "... {name} ...")``;
2. in the generator ``_t`` (plain value), ``_raw``, ``_expr``, ``@key@`` or ``@=key@`` (template),
   and every other printed value through a helper (``cave_word``, ``cave_number``, ``cave_date``);
3. its card's input in ``tests/tools/dashboard_inputs.py`` (a golden home counts by itself).
"""

from __future__ import annotations

import re
from typing import Final

ENGLISH: Final = "en"
GERMAN: Final = "de"
LANGUAGES: Final = (ENGLISH, GERMAN)

_PLACEHOLDER: Final = re.compile(r"\{([a-z_]+)\}")


def _(english: str, german: str) -> dict[str, str]:
    """One entry of the table."""
    return {ENGLISH: english, GERMAN: german}


TEXTS: Final[dict[str, dict[str, str]]] = {
    # --- the weak radiator check (work package 88) ---
    "radiators": _("Radiators", "Heizkörper"),
    "radiator_confirmation": _(
        "Take the way the room warms up now as the new normal?",
        "Das jetzige Aufwärmen als neuen Normalzustand nehmen?",
    ),
    # --- the dashboards' and their views' titles ---
    "title_heating": _("Heating", "Heizung"),
    "title_wall": _("Dashboard", "Dashboard"),
    "title_month": _("Trends", "Trends"),
    "title_neon": _("Neon", "Neon"),
    "title_home": _("Home", "Zuhause"),
    "title_costs": _("Costs", "Kosten"),
    "title_plan": _("Plan", "Grundriss"),
    "title_more": _("More", "Mehr"),
    "title_maintenance": _("Maintenance", "Wartung"),
    "title_insights": _("Insights", "Auswertung"),
    # --- the month in numbers (work package 84) ---
    "month_no_insights": _(
        "The month in numbers needs the heating insights. Add `insights: {}` to\n"
        "`cave/heating.yaml` and run `./cave apply`.",
        "Für den Monat in Zahlen braucht es die Auswertung der Heizung. Ergänze\n"
        "`insights: {}` in `cave/heating.yaml` und führe `./cave apply` aus.",
    ),
    # --- lists ---
    "list_and": _("{items} and {last}", "{items} und {last}"),
    # --- a room's card ---
    "window_contact": _("Window contact", "Fensterkontakt"),
    "window_contact_number": _("Window contact {number}", "Fensterkontakt {number}"),
    "humidity": _("Humidity", "Luftfeuchte"),
    "warm_up_now": _("Warm up now", "Jetzt aufheizen"),
    "warm_up_30_min": _("30 min", "30 Min."),
    "warm_up_1_h": _("1 h", "1 Std."),
    "warm_up_2_h": _("2 h", "2 Std."),
    # --- the start view ---
    "who_is_home": _("Who is home", "Wer ist zu Hause"),
    "home_mode": _("Home mode", "Modus"),
    "leaving_now": _("Leaving now", "Wir gehen"),
    "back_home": _("Back home", "Wieder da"),
    "leaving_confirmation": _(
        "Set the home to away? Every room heats to the away temperature until you choose Back "
        "home.",
        "Auf „Abwesend“ stellen? Alle Räume heizen auf Abwesenheitstemperatur, bis du "
        "„Wieder da“ wählst.",
    ),
    "leaving_all_keep_one": _(
        "Set the home to away? {names} keeps its schedule: no room heats to the away temperature.",
        "Auf „Abwesend“ stellen? {names} bleibt beim Zeitplan: Kein Raum wird abgesenkt.",
    ),
    "leaving_all_keep_many": _(
        "Set the home to away? {names} keep their schedule: no room heats to the away temperature.",
        "Auf „Abwesend“ stellen? {names} bleiben beim Zeitplan: Kein Raum wird abgesenkt.",
    ),
    "leaving_some_keep_one": _(
        "Set the home to away? Every room but {names} heats to the away temperature until you "
        "choose Back home; {names} keeps its schedule.",
        "Auf „Abwesend“ stellen? Alle Räume außer {names} heizen nur noch auf "
        "Abwesenheitstemperatur, bis du „Wieder da“ wählst; {names} bleibt beim Zeitplan.",
    ),
    "leaving_some_keep_many": _(
        "Set the home to away? Every room but {names} heats to the away temperature until you "
        "choose Back home; {names} keep their schedule.",
        "Auf „Abwesend“ stellen? Alle Räume außer {names} heizen nur noch auf "
        "Abwesenheitstemperatur, bis du „Wieder da“ wählst; {names} bleiben beim Zeitplan.",
    ),
    "back_confirmation": _(
        "Set the home to auto? Every room follows its schedule again.",
        "Auf „Automatik“ stellen? Alle Räume folgen wieder ihrem Zeitplan.",
    ),
    "rooms": _("Rooms", "Räume"),
    "no_rooms_start": _(
        "No rooms are configured yet. Describe them in `cave/heating.yaml` and run\n"
        "`./cave apply`; this dashboard is generated again from that file.\n",
        "Noch keine Räume eingerichtet. Beschreibe sie in `cave/heating.yaml` und führe\n"
        "`./cave apply` aus; aus dieser Datei wird das Dashboard neu erzeugt.\n",
    ),
    "no_rooms_wall": _(
        "No rooms yet. Describe them in `cave/heating.yaml` and run `./cave apply`.",
        "Noch keine Räume. Beschreibe sie in `cave/heating.yaml` und führe `./cave apply` aus.",
    ),
    "lamps": _("Lamps", "Lampen"),
    "cooling_room": _("Cooling: {room}", "Kühlung: {room}"),
    "garage_door": _("Garage door", "Garagentor"),
    # --- the entry to More and the views it opens ---
    "more_settings": _("settings", "Einstellungen"),
    "more_mould_risk": _(
        "mould risk",
        "Schimmelgefahr",
    ),
    "more_week_plan": _("week plan", "Wochenplan"),
    "more_garage_door": _("garage door", "Garagentor"),
    "more_cooling": _("cooling", "Kühlung"),
    "more_laundry": _("laundry", "Wäsche"),
    "more_parcels": _("parcels", "Pakete"),
    "more_cameras": _("cameras", "Kameras"),
    "more_bins": _("bins", "Müll"),
    "more_warnings": _("weather warnings", "Wetterwarnungen"),
    "more_pollen": _("pollen", "Pollen"),
    "more_temperatures": _("temperatures", "Temperaturen"),
    "more_maintenance": _("maintenance", "Wartung"),
    "more_insights": _("insights", "Auswertung"),
    "more_sentence": _("{parts}.", "{parts}."),
    "maintenance_link": _(
        "Batteries, unavailable devices, the rooms that need attention and the thermostats' "
        "link losses.",
        "Batterien, nicht erreichbare Geräte, Räume mit Problemen und Verbindungsabbrüche der "
        "Thermostate.",
    ),
    "insights_link": _(
        "The hours each room called for heat and had its windows open, per day.",
        "Pro Tag und Raum: Stunden mit Wärmeanforderung und Stunden mit offenem Fenster.",
    ),
    "graph_title": _("Temperatures, 24 hours", "Temperaturen, 24 Stunden"),
    # --- a marked room's sentence about airing ---
    "airing_damp_on": _("Airing brings damp in now", "Lüften bringt jetzt Feuchte hinein"),
    "airing_damp_off": _("Airing does no harm now", "Lüften schadet jetzt nicht"),
    "airing_damp_unknown": _(
        "Whether airing does harm is not known", "Ob Lüften schadet, ist nicht bekannt"
    ),
    # --- the season ---
    "season_since": _("Since {since}.", "Seit {since}."),
    "season_not_judged": _("Not judged yet.", "Noch nicht beurteilt."),
    "season_changes_nothing": _(
        "Without a season the summer mode changes nothing.",
        "Solange die Jahreszeit unbekannt ist, ändert der Sommermodus nichts.",
    ),
    "season_off_by_hand": _(
        "**The home mode off was set by hand**: the summer mode never switches it to auto.",
        "**Von Hand ausgeschaltet**: Der Sommermodus ändert das nie.",
    ),
    "season_away": _(
        "**The home mode is away**: the summer mode never changes it.",
        "**Der Modus ist „Abwesend“**: Der Sommermodus ändert ihn nie.",
    ),
    "season_held": _(
        "**A hand change holds**: the summer mode leaves the home mode as it is until the "
        "season changes.",
        "**Von Hand eingestellt**: Der Sommermodus ändert den Modus nicht, bis die Jahreszeit "
        "wechselt.",
    ),
    "season_nothing_held": _(
        "No hand change holds.",
        "Nichts von Hand eingestellt.",
    ),
    "season_not_available": _(
        "The season is not available.",
        "Keine Angabe zur Jahreszeit.",
    ),
    # --- the holiday ---
    "holiday": _("Holiday", "Urlaub"),
    "holiday_time_on_day": _(
        "{time} on {day}",
        "{day}, {time} Uhr",
    ),
    "holiday_unknown_time": _("an unknown time", "unbekannt"),
    "holiday_none": _("No holiday is set or planned.", "Kein Urlaub eingestellt oder geplant."),
    "holiday_planned": _("**Planned** from {start} to {end}.", "**Geplant**: {start} bis {end}."),
    "holiday_on": _("**On holiday** until {end}.", "**Im Urlaub** bis {end}."),
    "holiday_warming_presence": _(
        "**Warming up for the return** until someone is home, at the latest until {until}.",
        "**Aufheizen für die Rückkehr**, bis jemand zu Hause ist, spätestens bis {until}.",
    ),
    "holiday_warming": _(
        "**Warming up for the return** until {until}.",
        "**Aufheizen für die Rückkehr** bis {until}.",
    ),
    "holiday_warmup_from": _(
        "The warm-up for the return begins at {begins}.",
        "Beginn des Aufheizens für die Rückkehr: {begins}.",
    ),
    "holiday_no_warmup": _(
        "No warm-up: the holiday temperature holds until the end.",
        "Kein Aufheizen: Die Urlaubstemperatur gilt bis zum Ende.",
    ),
    "holiday_from_calendar": _("From the calendar.", "Aus dem Kalender."),
    "holiday_from_dashboard": _("Set on this dashboard.", "In diesem Dashboard eingestellt."),
    "holiday_not_available": _("The holiday is not available.", "Keine Angabe zum Urlaub."),
    # --- the week plan ---
    "week_plan": _("Week plan", "Wochenplan"),
    "day_monday": _("Mon", "Mo"),
    "day_tuesday": _("Tue", "Di"),
    "day_wednesday": _("Wed", "Mi"),
    "day_thursday": _("Thu", "Do"),
    "day_friday": _("Fri", "Fr"),
    "day_saturday": _("Sat", "Sa"),
    "day_sunday": _("Sun", "So"),
    "week_eco_all_day": _("eco all day", "ganztags Absenkung"),
    "week_not_known": _(
        "Not known: the schedule helper cannot be read.",
        "Unbekannt: Der Zeitplan lässt sich nicht lesen.",
    ),
    "week_text": _(
        "Comfort in these times, eco outside them.\n\n"
        "Change them in the room's schedule helper: [Settings → Devices & services → Helpers]"
        "(/config/helpers).",
        "Komfort zu diesen Zeiten, sonst Absenkung.\n\nÄndern kannst du sie im Zeitplan-Helfer "
        "des Raums: [Einstellungen → Geräte & Dienste → Helfer](/config/helpers).",
    ),
    "week_preheat_text": _(
        "With pre-heat on, a room may start to warm up earlier.",
        "Mit Vorheizen kann ein Raum früher anfangen aufzuheizen.",
    ),
    # --- the mould guard ---
    "mould_risk": _(
        "Mould risk",
        "Schimmelgefahr",
    ),
    "mould_wall_humidity": _(
        "Humidity at the coldest wall",
        "Luftfeuchte an der kältesten Wand",
    ),
    "mould_dew_point": _("Dew point", "Taupunkt"),
    # --- the banner and the maintenance view ---
    "needs_attention_title": _(
        "Needs attention",
        "Bitte nachsehen",
    ),
    "needs_attention": _("needs attention", "bitte nachsehen"),
    "room_line": _("**{room}**: {what}", "**{room}**: {what}"),
    "banner_tap": _("Tap here for the maintenance view.", "Tippe hier für die Wartung."),
    "rooms_needing_attention": _("Rooms needing attention", "Räume mit Problemen"),
    "no_room_with_thermostat": _(
        "No room with a thermostat is configured yet.\n",
        "Noch kein Raum mit Thermostat eingerichtet.\n",
    ),
    "no_rooms": _("No rooms are configured yet.\n", "Noch keine Räume eingerichtet.\n"),
    "problem_room": _("**{room}**: needs attention", "**{room}**: bitte nachsehen"),
    "all_rooms_ok": _("All rooms are ok.", "Alle Räume sind in Ordnung."),
    "batteries": _("Batteries", "Batterien"),
    "battery_low": _("low", "schwach"),
    "battery_ok": _("ok", "in Ordnung"),
    "battery_to_buy": _("To buy:", "Zu kaufen:"),
    "battery_piece": _("{count} x {type}", "{count} x {type}"),
    "battery_without_type": _("To change, no type written:", "Zu wechseln, ohne Typ:"),
    "battery_in_week": _("about 1 week", "etwa 1 Woche"),
    "battery_in_weeks": _("about {weeks} weeks", "etwa {weeks} Wochen"),
    "battery_months": _("more than 2 months", "mehr als 2 Monate"),
    "battery_not_known": _("not known yet", "noch nicht bekannt"),
    "battery_flag_only": _("ok (no forecast)", "in Ordnung (keine Vorhersage)"),
    "no_battery_sensors": _(
        "No battery sensors known to Home Assistant.",
        "Home Assistant kennt keine Batteriesensoren.",
    ),
    "unavailable_devices": _("Unavailable devices", "Nicht erreichbare Geräte"),
    "all_devices_available": _("All devices are available.", "Alle Geräte sind erreichbar."),
    "link_losses": _(
        "Thermostat link losses, 7 days", "Verbindungsabbrüche der Thermostate, 7 Tage"
    ),
    # --- words of states and attributes (rule N5); an unknown one is shown as it comes ---
    "state_unknown": _("unknown", "unbekannt"),
    "state_unavailable": _(
        "unavailable",
        "nicht erreichbar",
    ),
    "thermostat_ok": _("ok", "in Ordnung"),
    "thermostat_pending": _(
        "pending",
        "wartet auf Bestätigung",
    ),
    "thermostat_unresponsive": _("unresponsive", "antwortet nicht"),
    "thermostat_blocked": _(
        "blocked",
        "lehnt Befehle ab",
    ),
    "thermostat_held": _(
        "held",
        "angehalten (Geräteprüfung)",
    ),
    "thermostat_unavailable": _("unavailable", "nicht erreichbar"),
    "thermostat_missing": _("missing", "fehlt"),
    # --- the garage door ---
    "garage_sight": _(
        "Opening is for a person who sees the door: nothing but the opener's force limit stops it.",
        "Öffne das Tor nur, wenn du es siehst: Nur die Kraftbegrenzung des Antriebs kann es "
        "anhalten.",
    ),
    "open_confirmation": _(
        "Open the garage door? Only if you see it and nothing is in its way.",
        "Garagentor öffnen? Nur, wenn du es siehst und nichts im Weg ist.",
    ),
    "close_confirmation": _(
        "Close the garage door? Only if you see it and nothing is in its way.",
        "Garagentor schließen? Nur, wenn du es siehst und nichts im Weg ist.",
    ),
    "clear_confirmation": _(
        "Clear the problem? Only after you have looked at the door.",
        "Problem quittieren? Erst, wenn du nach dem Tor gesehen hast.",
    ),
    "switch_confirmation": _(
        "Switch arrival opening? When on, the door opens by itself on arrival.",
        "Öffnen bei Ankunft umschalten? Wenn es an ist, öffnet sich das Tor bei der Ankunft "
        "von selbst.",
    ),
    "garage_open": _("Open", "Öffnen"),
    "garage_close": _("Close", "Schließen"),
    "problem": _(
        "**Problem:**",
        "**Problem:**",
    ),
    "garage_how_to_clear": _(
        "Look at the door, then press “Clear problem”.",
        "Sieh nach dem Tor und drücke dann „Problem quittieren“.",
    ),
    "no_problem": _(
        "No problem.",
        "Keine Probleme.",
    ),
    "garage_refused": _("**Last refused**: {why}", "**Zuletzt abgelehnt**: {why}"),
    # --- the laundry ---
    "laundry": _("Laundry", "Wäsche"),
    "laundry_idle": _("idle", "bereit"),
    "laundry_running": _("running", "läuft"),
    "laundry_done": _("done", "fertig"),
    "laundry_stopped": _("stopped", "unterbrochen"),
    "laundry_not_loaded": _("not loaded", "nicht geladen"),
    "laundry_line": _("**{machine}**: {state}", "**{machine}**: {state}"),
    "laundry_since": _("since {time}", "seit {time} Uhr"),
    # --- care by use (work package 93) ---
    "care_runs": _(
        "{task}: {count} of {every} runs since {day}",
        "{task}: {count} von {every} Läufen seit {day}",
    ),
    "care_hours": _(
        "{task}: {count} of {every} hours since {day}",
        "{task}: {count} von {every} Stunden seit {day}",
    ),
    "care_due": _("due now", "jetzt fällig"),
    "care_confirmation": _(
        "Is it done? The count begins at zero again.",
        "Ist es erledigt? Die Zählung beginnt wieder bei null.",
    ),
    # --- the parcels ---
    "parcels": _("Parcels", "Pakete"),
    "parcel_ready": _("ready for pickup", "abholbereit"),
    "parcel_not_delivered": _("could not be delivered", "nicht zugestellt"),
    "parcel_delivered": _("delivered", "zugestellt"),
    "parcel_overdue": _("overdue", "überfällig"),
    "parcel_on_its_way": _("on its way", "unterwegs"),
    "parcel_today": _("today", "heute"),
    "parcel_tomorrow": _("tomorrow", "morgen"),
    "parcel_by_today": _("by today", "bis heute"),
    "parcel_by_tomorrow": _("by tomorrow", "bis morgen"),
    "parcel_by_date": _("by {date}", "bis {date}"),
    "parcel_between": _("{day} {start}–{end}", "{day} {start}–{end} Uhr"),  # noqa: RUF001 (a range of times)
    "parcel_until": _("{day} by {end}", "{day} bis {end} Uhr"),
    "parcels_one": _("{number} parcel", "{number} Paket"),
    "parcels_many": _("{number} parcels", "{number} Pakete"),
    "parcels_delivered_title": _("Parcel delivered", "Paket zugestellt"),
    "parcels_none_next": _("On its way", "Unterwegs"),
    "parcels_link": _(
        "What is on its way, and when it is expected.",
        "Was unterwegs ist und wann es erwartet wird.",
    ),
    "parcel_announced": _("announced", "angekündigt"),
    "parcel_out": _("out for delivery", "in Zustellung"),
    "parcel_delivered_today": _("delivered today", "heute zugestellt"),
    "parcel_no_day": _("no day known yet", "noch kein Termin bekannt"),
    "parcel_was_expected": _("expected {date}", "erwartet {date}"),
    "parcels_none": _("No parcel is expected.", "Kein Paket erwartet."),
    "parcels_unknown": _(
        "Nothing is known about the parcels at the moment.",
        "Zu den Paketen ist gerade nichts bekannt.",
    ),
    "parcels_mailbox": _(
        "The mailbox has not been reachable for more than a day, so the list may be out of date.",
        "Das Postfach ist seit über einem Tag nicht erreichbar, die Liste ist vielleicht veraltet.",
    ),
    # --- the cameras ---
    "cameras": _("Cameras", "Kameras"),
    "cameras_note": _(
        "Not an alarm system: without power, internet or the camera maker's servers it sees "
        "nothing and says nothing.",
        "Keine Alarmanlage: Ohne Strom, Internet oder die Server des Herstellers sieht und "
        "meldet die Kamera nichts.",
    ),
    "camera_paused": _("Camera paused", "Kamera pausiert"),
    # --- the remote ---
    "remote": _("**Remote**", "**Fernbedienung**"),
    "remote_button": _("Button {number}", "Taste {number}"),
    "remote_line": _("{button}: {lamp}", "{button}: {lamp}"),
    "remote_line_press": _("{button}, {press}: {lamp}", "{button}, {press}: {lamp}"),
    "press_double_press": _("double press", "doppelt drücken"),
    "press_triple_press": _("triple press", "dreimal drücken"),
    "press_long_press": _("long press", "lang drücken"),
    "press_long_double_press": _("long double press", "lang und doppelt drücken"),
    "press_long_triple_press": _("long triple press", "lang und dreimal drücken"),
    "press_hold_press": _("hold press", "gedrückt halten"),
    # --- cooling ---
    "cooling_not_known": _("Not known yet.", "Noch unbekannt."),
    "cooling_temperature": _(
        "- **Deciding temperature**: {temperature}", "- **Maßgebliche Temperatur**: {temperature}"
    ),
    "cooling_no_temperature": _("none", "keine"),
    "cooling_own_reading": _(
        "the air conditioner's own reading",
        "Messwert der Klimaanlage",
    ),
    "cooling_cools": _(
        "- **The air conditioner cools**",
        "- **Die Klimaanlage kühlt**",
    ),
    "cooling_cools_at": _(
        "- **The air conditioner cools** at {target} °C",
        "- **Die Klimaanlage kühlt** auf {target} °C",
    ),
    "cooling_cools_shows": _(
        "- **The air conditioner cools** (it shows {shown} °C)",
        "- **Die Klimaanlage kühlt** (sie zeigt {shown} °C)",
    ),
    "cooling_cools_at_shows": _(
        "- **The air conditioner cools** at {target} °C (it shows {shown} °C)",
        "- **Die Klimaanlage kühlt** auf {target} °C (sie zeigt {shown} °C)",
    ),
    "cooling_does_not_cool": _(
        "- **The air conditioner does not cool**",
        "- **Die Klimaanlage kühlt nicht**",
    ),
    "cooling_holds": _(
        "- A change at the air conditioner holds until {time}",
        "- Eine Änderung an der Klimaanlage gilt bis {time} Uhr",
    ),
    "cooling_rests": _(
        "- The compressor rests until {time}", "- Der Kompressor macht Pause bis {time} Uhr"
    ),
    # --- the plan ---
    "plan_missing": _(
        "No floor plan yet. Describe it in `cave/plan.yaml` (version 2) and run `./cave apply`.",
        "Noch kein Grundriss. Beschreibe ihn in `cave/plan.yaml` (Version 2) und führe "
        "`./cave apply` aus.",
    ),
    "plan_outdated": _(
        "**The floor plan is not shown.** `cave/plan.yaml` is version 1 (a picture with "
        "positions in percent), which this release does not draw any more. Rewrite it as "
        'version 2 (the guide, "The plan view"), or move it away, and run `./cave apply`.',
        "**Der Grundriss wird nicht angezeigt.** `cave/plan.yaml` hat Version 1 (ein Bild mit "
        "Positionen in Prozent), die diese Ausgabe nicht mehr zeichnet. Schreibe die Datei als "
        "Version 2 neu (Anleitung: „The plan view“) oder verschiebe sie und führe `./cave "
        "apply` aus.",
    ),
    # --- costs: the form and the allocators ---
    "enter_reading": _("Enter a reading", "Ablesung eintragen"),
    "form_text": _(
        "Stand at the radiator and note the allocator's **current value**: on the QUNDIS Q "
        "caloric 5.5 the number shown for two seconds without a letter before it, not the one "
        "after **MD** (the reference date) or **M** (its value), not the checksum (**c**) and not "
        "**k**. Choose the radiator, type the value, then *Record the reading*. The first reading "
        "after the reference date also needs the reference-date value, the one after **M**.",
        "Stell dich an den Heizkörper und notiere den **aktuellen Wert** des Verteilers: "
        "beim QUNDIS Q caloric 5.5 die Zahl, die zwei Sekunden lang ohne Buchstaben davor "
        "erscheint, nicht die nach **MD** (Stichtag) oder **M** (Stichtagswert), nicht die "
        "Prüfsumme (**c**) und nicht **k**. Wähle den Heizkörper, gib den Wert ein und tippe "
        "auf *Ablesung speichern*. Die erste Ablesung nach dem Stichtag braucht auch den "
        "Stichtagswert, die Zahl nach **M**.",
    ),
    "allocators": _("Allocators", "Heizkostenverteiler"),
    "exchanges": _("**Exchanges**", "**Gerätetausch**"),
    "no_exchanges": _("No allocator has been exchanged.", "Kein Verteiler wurde getauscht."),
    "exchange_line": _(
        "{radiator}: allocator {serial} since {day}", "{radiator}: Verteiler {serial} seit {day}"
    ),
    "head_radiator": _("Radiator", "Heizkörper"),
    "head_last_reading": _("Last reading", "Letzter Wert"),
    "head_read_on": _("Read on", "Abgelesen am"),
    "head_units_this_period": _(
        "Units this period",
        "Einheiten, laufender Zeitraum",
    ),
    "reading_held": _(
        "- **{name}**: {value} is held as implausible: confirm or correct it above.",
        "- **{name}**: Der Wert {value} ist unplausibel und wird zurückgehalten. Bestätige "
        "oder korrigiere ihn oben.",
    ),
    "reading_reference": _(
        "- **{name}**: enter the reference-date value of {days}.",
        "- **{name}**: Trage den Stichtagswert vom {days} ein.",
    ),
    "reading_age": _(
        "- **{name}**: last read {days} days ago.",
        "- **{name}**: zuletzt vor {days} Tagen abgelesen.",
    ),
    # --- costs: units and euros ---
    "units": _("Units", "Einheiten"),
    "units_per_month": _("Units read per month", "Abgelesene Einheiten pro Monat"),
    "statistic_last_month": _(
        "{radiator}: units read last calendar month",
        "{radiator}: abgelesene Einheiten im letzten Monat",
    ),
    "units_intro": _(
        "**{period}**, units between the readings that open the month and the next one.",
        "**{period}**: Einheiten von der Ablesung am Monatsanfang bis zur Ablesung am Anfang "
        "des nächsten Monats.",
    ),
    "units_intro_none": _(
        "**No month read at both edges yet**, units between the readings that open the month "
        "and the next one.",
        "**Noch kein Monat vollständig abgelesen.** Gezählt wird von der Ablesung am "
        "Monatsanfang bis zur Ablesung am Anfang des nächsten Monats.",
    ),
    "flat": _("Flat", "Wohnung"),
    "head_room": _("Room", "Raum"),
    "head_units": _("Units", "Einheiten"),
    "head_share": _("Share", "Anteil"),
    "head_month_before": _("Month before", "Vormonat"),
    "head_change": _("Change", "Änderung"),
    "euros": _("Euros", "Euro"),
    "head_last_month": _("Last month", "Letzter Monat"),
    "head_this_period": _("This period", "Laufender Zeitraum"),
    "head_previous_period": _("Previous period", "Voriger Zeitraum"),
    "base_share_flat_only": _("Base share, flat only", "Grundkosten, nur Wohnung"),
    "flat_last_month": _("**Last month** for the flat:", "**Letzter Monat** für die Wohnung:"),
    "flat_this_period": _(
        "**This period** for the flat:", "**Laufender Zeitraum** für die Wohnung:"
    ),
    "flat_previous_period": _(
        "**Previous period** for the flat:", "**Voriger Zeitraum** für die Wohnung:"
    ),
    "legend_billed_read": _(
        "*Billed*: from the bill. *Read*: readings priced at the bill of their period.",
        "*Abgerechnet*: steht so in der Abrechnung. *Abgelesen*: Ablesungen, berechnet mit dem "
        "Preis aus der Abrechnung desselben Zeitraums.",
    ),
    "legend_provisional": _(
        "*Provisional*: readings priced at a price that is not their period's bill.",
        "*Vorläufig*: Ablesungen, berechnet mit einem Preis, der nicht aus der Abrechnung "
        "ihres Zeitraums stammt.",
    ),
    "legend_rough": _(
        "*Rough*: spread from the advance payment.", "*Grob*: aus der Vorauszahlung verteilt."
    ),
    "legend_not_priced": _(
        "*Not priced*: no price, or a scale or rating factor is not known yet.",
        "*Ohne Preis*: Es fehlt ein Preis, oder ein Skalen- oder Bewertungsfaktor ist noch "
        "unbekannt.",
    ),
    "kind_billed": _("billed", "abgerechnet"),
    "kind_read": _("read", "abgelesen"),
    "kind_provisional": _("provisional", "vorläufig"),
    "kind_estimated": _("estimated", "geschätzt"),
    "kind_rough": _("rough", "grob"),
    "kind_unverified": _("unverified", "ungeprüft"),
    "kind_not_priced": _("not priced", "ohne Preis"),
    # --- costs: two weeks ---
    "two_weeks": _("Two weeks", "Zwei Wochen"),
    "week_a": _(
        "Week A from {day}: **{units}** units.",
        "Woche A ab {day}: **{units}** Einheiten.",
    ),
    "week_b": _(
        "Week B from {day}: **{units}** units.",
        "Woche B ab {day}: **{units}** Einheiten.",
    ),
    "week_b_against_a": _(
        "Week B against week A: **{percent} %**.", "Woche B gegenüber Woche A: **{percent} %**."
    ),
    "week_a_missing": _(
        "Missing a reading at an edge of week A: {names}.",
        "Für Woche A fehlt die Ablesung am Anfang oder am Ende: {names}.",
    ),
    "week_b_missing": _(
        "Missing a reading at an edge of week B: {names}.",
        "Für Woche B fehlt die Ablesung am Anfang oder am Ende: {names}.",
    ),
    "week_choose": _(
        "Choose the first day of each week. The comparison uses the readings taken on that day "
        "and seven days later, entered with the form above.",
        "Wähle den ersten Tag jeder Woche. Verglichen werden die Ablesungen an diesem Tag "
        "und sieben Tage später, eingetragen mit dem Formular oben.",
    ),
    "week_a_degree_days": _(
        "Week A had {degree_days} degree-days.", "Woche A hatte {degree_days} Gradtage."
    ),
    "week_b_degree_days": _(
        "Week B had {degree_days} degree-days.", "Woche B hatte {degree_days} Gradtage."
    ),
    # --- costs: what did it bring ---
    "changes": _("What did it bring?", "Was hat es gebracht?"),
    "no_changes": _("No change is entered.", "Keine Änderung eingetragen."),
    # --- costs: bills and the monthly information ---
    "bills": _("Bills", "Abrechnungen"),
    "no_bill": _("No bill is entered yet.", "Noch keine Abrechnung eingetragen."),
    "bill_line": _(
        "**{period}**: heating {total} €, from the readings {readings}.",
        "**{period}**: Heizung {total} €, nach den Ablesungen {readings}.",
    ),
    "bill_line_difference": _(
        "**{period}**: heating {total} €, from the readings {readings}, difference {difference} €.",
        "**{period}**: Heizung {total} €, nach den Ablesungen {readings}, Differenz "
        "{difference} €.",
    ),
    "not_known": _("not known", "unbekannt"),
    "allocator_line": _(
        "- {radiator} ({serial}): billed {billed}, read {read}",
        "- {radiator} ({serial}): abgerechnet {billed}, abgelesen {read}",
    ),
    "allocator_line_differs": _(
        "- {radiator} ({serial}): billed {billed}, read {read} — differs",
        "- {radiator} ({serial}): abgerechnet {billed}, abgelesen {read} — weicht ab",
    ),
    "monthly_information": _("**Monthly information**", "**Monatliche Verbrauchsinformation**"),
    "head_month": _("Month", "Monat"),
    "head_provider": _("Provider", "Anbieter"),
    "head_radiators_rated": _("Radiators (rated)", "Heizkörper (bewertet)"),
    "head_difference": _("Difference", "Differenz"),
    "number_of_units": _("{number} units", "{number} Einheiten"),
    # --- costs: days and weeks ---
    "days_and_weeks": _("Days and weeks", "Tage und Wochen"),
    "head_today": _("Today", "Heute"),
    "head_yesterday": _("Yesterday", "Gestern"),
    "head_this_week": _("This week", "Diese Woche"),
    "head_last_week": _("Last week", "Letzte Woche"),
    "flat_day_by_day": _("**The flat, day by day:**", "**Die Wohnung, Tag für Tag:**"),
    "not_estimated": _("Not estimated: {what}.", "Nicht geschätzt: {what}."),
    # --- costs: the calculator ---
    "calculator": _("Calculator", "Rechner"),
    "calculator_text": _(
        "**What if** the heating had been set differently over a past period? Choose the room "
        "(or all), what changes and by how much (kelvin, hours a day or days; negative is "
        "less), and the period (left empty: the last complete heating season with readings), "
        "then *Calculate*. It changes nothing in the heating.",
        "**Was wäre gewesen**, wenn du in einem vergangenen Zeitraum anders geheizt hättest? "
        "Wähle den Raum (oder alle), was sich ändert und um wie viel (Kelvin, Stunden am Tag "
        "oder Tage; negativ heißt weniger) und den Zeitraum (leer: die letzte vollständige "
        "Heizperiode mit Ablesungen). Tippe dann auf *Berechnen*. An der Heizung ändert sich "
        "dadurch nichts.",
    ),
    "calculator_cooling_text": _(
        "For the cooling, choose *cooling target* and a cooled room (or all): +2 is cooling to "
        "two degrees warmer. It answers in kWh, coarser than for the heating, and only from 30 "
        "days of the counter compared with a meter (`cooling.verified`).",
        "Für die Kühlung wählst du *Kühlziel* und einen gekühlten Raum (oder alle): +2 heißt "
        "zwei Grad wärmer kühlen. Die Antwort kommt in kWh, gröber als beim Heizen, und "
        "erst, wenn der Zähler 30 Tage lang mit einem Messgerät verglichen wurde "
        "(`cooling.verified`).",
    ),
    "change_comfort_temperature": _("comfort temperature", "Komforttemperatur"),
    "change_eco_temperature": _("eco temperature", "Absenktemperatur"),
    "change_away_temperature": _("away temperature", "Abwesenheitstemperatur"),
    "change_comfort_hours": _("comfort hours", "Komfortstunden"),
    "change_away_days": _("away days", "Tage abwesend"),
    "change_cooling_target": _("cooling target", "Kühlziel"),
    "unit_kelvin": _("K", "K"),
    "unit_hours_a_day": _("h a day", "Std. am Tag"),
    "unit_days": _("days", "Tage"),
    "calculator_all_rooms": _(
        "all rooms",
        "alle Räume",
    ),
    "calculator_one_room": _(
        "room {room}",
        "Raum {room}",
    ),
    "period_from_to": _("{start} to {end}", "{start} bis {end}"),
    "calculator_change": _(
        "**{change} {amount} {unit}**, {rooms}, {period}:",
        "**{change} {amount} {unit}**, {rooms}, {period}:",
    ),
    "units_kwh": _("kWh", "kWh"),
    "units_raw": _("raw units", "Roheinheiten"),
    "units_rated": _("rated units", "bewertete Einheiten"),
    "calculator_result": _(
        "**{units}** {basis} (from {low} to {high}) against {read} read.",
        "**{units}** {basis} (von {low} bis {high}), abgelesen: {read}.",
    ),
    "calculator_result_percent": _(
        "**{units}** {basis} (from {low} to {high}) against {read} read, **{percent} %** (from "
        "{low_percent} to {high_percent} %).",
        "**{units}** {basis} (von {low} bis {high}), abgelesen: {read}. Das sind **{percent} "
        "%** (von {low_percent} bis {high_percent} %).",
    ),
    "calculator_euros": _(
        "In euros: **{euros} €** {kind} (from {low} to {high} €).",
        "In Euro: **{euros} €** {kind} (von {low} bis {high} €).",
    ),
    "no_euros": _("No euros: {why}.", "Keine Euro-Beträge: {why}."),
    "calculator_range": _(
        "The range covers only the spread of the fit. What the model leaves out:",
        "Die Spanne zeigt nur die Streuung der Schätzung. Was das Modell außer Acht lässt:",
    ),
    "calculator_no_answer_counter": _(
        "**No answer yet**: not enough of the verified counter for this period.",
        "**Noch keine Antwort**: Für diesen Zeitraum gibt es zu wenige geprüfte Zählerwerte.",
    ),
    "calculator_no_answer_readings": _(
        "**No answer yet**: not enough readings for this period.",
        "**Noch keine Antwort**: Für diesen Zeitraum reichen die Ablesungen nicht.",
    ),
    "calculator_none": _("No calculation yet.", "Noch nichts berechnet."),
    # --- costs: the cooling's and the devices' electricity ---
    "cooling_electricity": _("Cooling electricity", "Kühlstrom"),
    "cooling_per_day": _("Cooling electricity per day (kWh)", "Kühlstrom pro Tag (kWh)"),
    "head_this_month": _("This month", "Dieser Monat"),
    "head_this_year": _("This year", "Dieses Jahr"),
    "head_last_year": _("Last year", "Letztes Jahr"),
    "held_hours": _(
        "**Held** (not counted, see the problem): {hours}.",
        "**Zurückgehalten** (nicht gezählt, siehe Problem): {hours}.",
    ),
    "held_hours_listed": _(
        "**Held** (not counted, see the problem): {hours}",
        "**Zurückgehalten** (nicht gezählt, siehe Problem): {hours}",
    ),
    "electricity": _("Electricity", "Strom"),
    "measured_devices": _("Measured devices", "Gemessene Geräte"),
    "electricity_footer": _(
        "*Read* from each plug's counter. Only the devices measured by a plug, dearest first "
        "this year. Left out: the basic charge of the electricity contract, and the cooling, "
        "which is counted on its own. So this is not the flat's electricity.",
        "*Abgelesen* vom Zähler jeder Steckdose. Nur die Geräte mit Messsteckdose, die "
        "teuersten dieses Jahres zuerst. Nicht enthalten: der Grundpreis des Stromvertrags und "
        "die Kühlung, die getrennt gezählt wird. Das ist also nicht der Strom der Wohnung.",
    ),
    # --- the insights ---
    "called_for_heat": _("Called for heat", "Wärme angefordert"),
    "windows_open": _("Windows open", "Fenster offen"),
    "last_days": _("Last days", "Letzte Tage"),
    "hours_per_day": _("Hours per day and room", "Stunden pro Tag und Raum"),
    "insights_text": _(
        "These are **durations, not energy**: how much heat a radiator gave is not known.\nA "
        "room calls for heat while one of its thermostats says it heats, or, where none "
        "says\nwhat it does (a FRITZ! thermostat), while the room's temperature is below its "
        "target;\na thermostat's own reading sits next to the radiator. Windows are open while "
        "a window\ncontact, or a thermostat's own window detection, says so; a detection lasts "
        "as long as\nthe thermostat's window mode, not as long as the window was open.\n\n\\* "
        "means that some hours of the day or week were not known.\n",
        "Das sind **Zeiten, kein Verbrauch**: Wie viel Wärme ein Heizkörper abgegeben hat, ist "
        "nicht bekannt.\nEin Raum fordert Wärme an, solange eines seiner Thermostate meldet, "
        "dass es heizt. Meldet keines,\nwas es tut (FRITZ!-Thermostate), zählt die Zeit, in der "
        "der Raum kälter ist als seine Zieltemperatur;\nder Wert eines Thermostats wird direkt "
        "am Heizkörper gemessen. Fenster sind offen, solange ein\nFensterkontakt oder die "
        "Fenstererkennung eines Thermostats es meldet; eine Erkennung dauert so lange\nwie der "
        "Fenstermodus des Thermostats, nicht so lange, wie das Fenster offen war.\n\n\\* heißt, "
        "dass einige Stunden des Tages oder der Woche unbekannt waren.\n",
    ),
    "head_last_7_days": _("Last 7 days", "Letzte 7 Tage"),
    "head_windows_7_days": _("Windows, last 7 days", "Fenster, letzte 7 Tage"),
    "hours_value": _("{hours} h", "{hours} Std."),
    "hours_not_known": _("not known", "unbekannt"),
    "no_source": _("no source", "keine Quelle"),
    # --- the cameras' cards ---
    "camera_watching": _("watching", "beobachtet"),
    "camera_paused_state": _("paused", "pausiert"),
    "camera_not_watching": _("not watching", "beobachtet nicht"),
    "camera_not_reachable": _("not reachable", "nicht erreichbar"),
    "camera_tap_line": _("Tap for the live picture.", "Tippe für das Live-Bild."),
    # --- "Everything off", "Good night" and the lines under them ---
    "everything_off": _("Everything off", "Alles aus"),
    "good_night": _("Good night", "Gute Nacht"),
    "lamp_stays_on": _("{name} (stays on)", "{name} (bleibt an)"),
    "lamps_on": _("On: {names}.", "An: {names}."),
    "lamps_none_reachable": _("No reachable lamp is on.", "Keine erreichbare Lampe ist an."),
    "lamps_none": _("No lamp is on.", "Keine Lampe ist an."),
    "lamps_lost": _("Not reachable: {names}.", "Nicht erreichbar: {names}."),
    "windows_open_line": _("Window open: {names}.", "Fenster offen: {names}."),
    "windows_maybe": _("Maybe open: {names}.", "Vielleicht offen: {names}."),
    "windows_none": _("No open window known.", "Kein offenes Fenster bekannt."),
    "windows_watched": _(
        "Watched: {watched} of {rooms} rooms.", "Überwacht: {watched} von {rooms} Räumen."
    ),
    # --- the lamps during a holiday ---
    "lived_title": _("**Lamps during a holiday**", "**Lampen im Urlaub**"),
    "lived_at_sunset": _(
        "from sunset, off by {off_at} at the latest",
        "ab Sonnenuntergang, spätestens um {off_at} Uhr aus",
    ),
    "lived_after_one": _(
        "from {number} minute after sunset, off by {off_at} at the latest",
        "ab {number} Minute nach Sonnenuntergang, spätestens um {off_at} Uhr aus",
    ),
    "lived_after_many": _(
        "from {number} minutes after sunset, off by {off_at} at the latest",
        "ab {number} Minuten nach Sonnenuntergang, spätestens um {off_at} Uhr aus",
    ),
    "lived_before_one": _(
        "from {number} minute before sunset, off by {off_at} at the latest",
        "ab {number} Minute vor Sonnenuntergang, spätestens um {off_at} Uhr aus",
    ),
    "lived_before_many": _(
        "from {number} minutes before sunset, off by {off_at} at the latest",
        "ab {number} Minuten vor Sonnenuntergang, spätestens um {off_at} Uhr aus",
    ),
    "lived_pause": _("Holiday lamps paused", "Urlaubslampen pausiert"),
    # --- the bin days ---
    "bins": _("Bins", "Müll"),
    "bins_today": _("Today", "Heute"),
    "bins_tomorrow": _("Tomorrow", "Morgen"),
    "bins_none_left": _("No bin dates left", "Keine Abholtermine mehr"),
    "bins_no_date": _("no date", "kein Termin"),
    "bins_until": _("The dates reach until {date}.", "Die Termine reichen bis {date}."),
    "bins_form": _("City form: {problem}.", "Formular der Stadt: {problem}."),
    "bins_problem_unreachable": _("it could not be reached", "nicht erreichbar"),
    "bins_problem_refused": _("it refused to answer", "Antwort verweigert"),
    "bins_problem_form_changed": _("it is not as expected", "anders als erwartet"),
    "bins_problem_street_unknown": _(
        "the street is not in its list", "die Straße steht nicht in seiner Liste"
    ),
    "bins_problem_not_a_calendar": _("it gave out no calendar", "es kam kein Kalender"),
    "bins_problem_bin_missing": _(
        "its calendar lacks a bin", "in seinem Kalender fehlt eine Tonne"
    ),
    "bins_problem_ends_earlier": _(
        "a calendar ends earlier than the dates before it, not taken",
        "ein Kalender endet früher als die bisherigen Termine, nicht übernommen",
    ),
    "bins_unknown_entries": _(
        "Entries ahead that fit no bin: {number}.",
        "Kommende Einträge ohne passende Tonne: {number}.",
    ),
    # --- dates and durations ---
    "month_1": _("January", "Januar"),
    "month_2": _("February", "Februar"),
    "month_3": _("March", "März"),
    "month_4": _("April", "April"),
    "month_5": _("May", "Mai"),
    "month_6": _("June", "Juni"),
    "month_7": _("July", "Juli"),
    "month_8": _("August", "August"),
    "month_9": _("September", "September"),
    "month_10": _("October", "Oktober"),
    "month_11": _("November", "November"),
    "month_12": _("December", "Dezember"),
    "duration_full_hours": _(
        "{hours} h",
        "{hours} Std.",
    ),
    "duration_minutes": _("{minutes} min", "{minutes} Min."),
    "duration_hours": _("{hours} h {minutes} min", "{hours} Std. {minutes} Min."),
    # --- the pollen forecast (concept section 22.7) ---
    "pollen_heading": _("Pollen", "Pollen"),
    "pollen_hazel": _("hazel", "Hasel"),
    "pollen_alder": _("alder", "Erle"),
    "pollen_ash": _("ash", "Esche"),
    "pollen_birch": _("birch", "Birke"),
    "pollen_grasses": _("grasses", "Gräser"),
    "pollen_rye": _("rye", "Roggen"),
    "pollen_mugwort": _("mugwort", "Beifuß"),
    "pollen_ragweed": _("ragweed", "Ambrosia"),
    "pollen_level_0": _("none", "keine"),
    "pollen_level_1": _("none to low", "keine bis gering"),
    "pollen_level_2": _("low", "gering"),
    "pollen_level_3": _("low to medium", "gering bis mittel"),
    "pollen_level_4": _("medium", "mittel"),
    "pollen_level_5": _("medium to high", "mittel bis hoch"),
    "pollen_level_6": _("high", "hoch"),
    "pollen_not_known_level": _("not known", "nicht bekannt"),
    "pollen_not_known": _("Pollen: not known.", "Pollen: nicht bekannt."),
    "pollen_last": _("The last forecast is of {date}.", "Die letzte Vorhersage ist vom {date}."),
    "pollen_summary": _(
        "Pollen today: {today}. Tomorrow: {tomorrow}.",
        "Pollen heute: {today}. Morgen: {tomorrow}.",
    ),
    "pollen_today": _("Today: {items}", "Heute: {items}"),
    "pollen_tomorrow": _("Tomorrow: {items}", "Morgen: {items}"),
    "pollen_date": _("Forecast of {date}.", "Vorhersage vom {date}."),
    "pollen_unreachable": _(
        "The DWD's pollen forecast cannot be reached.",
        "Die Pollenvorhersage des DWD ist nicht erreichbar.",
    ),
    "pollen_changed": _(
        "The DWD's pollen forecast cannot be read.",
        "Die Pollenvorhersage des DWD ist nicht lesbar.",
    ),
    # --- the official weather warnings (concept section 22.6), in the file's language ---
    "warnings_heading": _("Weather warnings", "Wetterwarnungen"),
    "warnings_storm": _("Storm", "Sturm"),
    "warnings_thunderstorm": _("Thunderstorm", "Gewitter"),
    "warnings_rain": _("Heavy rain", "Starkregen"),
    "warnings_ice": _("Slippery ice", "Glatteis"),
    "warnings_frost": _("Severe frost", "Strenger Frost"),
    "warnings_heat": _("Heat", "Hitze"),
    "warnings_snow": _("Snow", "Schneefall"),
    "warnings_thaw": _("Thaw", "Tauwetter"),
    "warnings_other": _("Weather", "Wetter"),
    "warnings_level": _("level {level}", "Stufe {level}"),
    "warnings_advance": _("advance information", "Vorabinformation"),
    "warnings_today": _("today", "heute"),
    "warnings_tomorrow": _("tomorrow", "morgen"),
    "warnings_same_day": _("{day} {start} to {end}", "{day} {start} bis {end} Uhr"),
    "warnings_over_days": _("{first} to {last}", "{first} bis {last}"),
    "warnings_moment": _("{day} {time}", "{day} {time} Uhr"),
    "warnings_none": _("No warnings.", "Keine Warnungen."),
    "warnings_none_at": _("No warnings as of {when}.", "Keine Warnungen, Stand {when}."),
    "warnings_since": _(
        "No news from the weather service since {when}.",
        "Keine Nachricht vom Wetterdienst seit {when}.",
    ),
    "warnings_unknown": _(
        "No news from the weather service yet.",
        "Noch keine Nachricht vom Wetterdienst.",
    ),
    "warnings_missing": _(
        "Weather warnings are not set up: see Settings, Repairs.",
        "Wetterwarnungen sind nicht eingerichtet: siehe Einstellungen, Reparaturen.",
    ),
    "warnings_check": _("Check the windows.", "Prüfe die Fenster."),
    "warnings_german": _("From the weather service, in German: {text}", "Vom Wetterdienst: {text}"),
    "warnings_source": _("Source: Deutscher Wetterdienst", "Quelle: Deutscher Wetterdienst"),
    # --- the wall card's chips of parcels, bins and warnings, by the card's language ---
    "wall_parcel": _("parcel", "Paket"),
    "wall_parcels": _("parcels", "Pakete"),
    "wall_parcelDone": _("Parcel delivered", "Paket zugestellt"),
    "wall_onWay": _("on the way", "unterwegs"),
    "wall_today": _("today", "heute"),
    "wall_tomorrow": _("tomorrow", "morgen"),
    "wall_by": _("by", "bis"),
    "wall_pickup": _("ready for pickup", "abholbereit"),
    "wall_dhl": _("DHL", "DHL"),
    "wall_hermes": _("Hermes", "Hermes"),
    "wall_dpd": _("DPD", "DPD"),
    "wall_ups": _("UPS", "UPS"),
    "wall_amazon": _("Amazon", "Amazon"),
    "wall_noBins": _("No bin dates left", "Keine Abholtermine mehr"),
    "wall_storm": _("Storm", "Sturm"),
    "wall_thunderstorm": _("Thunderstorm", "Gewitter"),
    "wall_rain": _("Heavy rain", "Starkregen"),
    "wall_ice": _("Ice", "Glatteis"),
    "wall_frost": _("Frost", "Frost"),
    "wall_heat": _("Heat", "Hitze"),
    "wall_snow": _("Snow", "Schnee"),
    "wall_thaw": _("Thaw", "Tauwetter"),
    "wall_other": _("Weather", "Wetter"),
    "wall_level": _("level", "Stufe"),
    "wall_advance": _("advance", "Vorabinfo"),
    "wall_stale": _("No weather news", "Keine Wetterdaten"),
    "wall_checkWindows": _("Check the windows", "Fenster prüfen"),
    "wall_tvOn": _("On", "An"),
    "wall_tvOff": _("Off", "Aus"),
    "wall_tvLost": _(
        "Not reachable. Switch it on with its own remote control.",
        "Nicht erreichbar. Schalte ihn mit seiner eigenen Fernbedienung ein.",
    ),
    "wall_tvDown": _("Quieter", "Leiser"),
    "wall_tvPlay": _("Play", "Abspielen"),
    "wall_tvPause": _("Pause", "Pause"),
    "wall_tvUp": _("Louder", "Lauter"),
    "wall_tvStop": _("Switch off", "Ausschalten"),
    "wall_tvFailed": _("That did not work", "Hat nicht geklappt"),
    # --- the TV (concept section 23), by the file's language ---
    "tv_on": _("On", "An"),
    "tv_off": _("Off", "Aus"),
    "tv_unreachable": _(
        "Not reachable. Switch it on with its own remote control.",
        "Nicht erreichbar. Schalte ihn mit seiner eigenen Fernbedienung ein.",
    ),
    "tv_switch_off": _("Switch off", "Ausschalten"),
    "tv_welcome": _("Music when coming home", "Musik beim Heimkommen"),
}


def text(key: str, language: str) -> str:
    """The text of ``key`` in ``language``."""
    return TEXTS[key][language]


def split(key: str, language: str, names: set[str]) -> list[tuple[bool, str]]:
    """The text of ``key`` cut at its placeholders: ``(False, literal)`` and ``(True, name)``.
    ``names`` are the values the caller has, which have to be the text's placeholders."""
    pieces = _PLACEHOLDER.split(text(key, language))
    wanted = set(pieces[1::2])
    if wanted != names:
        raise KeyError(f"{key}: the text has {sorted(wanted)}, the call {sorted(names)}")
    return [(index % 2 == 1, piece) for index, piece in enumerate(pieces) if piece or index % 2]


def fill(key: str, language: str, **values: str) -> str:
    """The text of ``key`` with its placeholders replaced, in one pass."""
    return "".join(
        values[piece] if is_name else piece for is_name, piece in split(key, language, set(values))
    )
