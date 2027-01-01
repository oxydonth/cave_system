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
    # --- the page "Extras" (work package 102) ---
    "extras_insights_name": _("Insights", "Auswertung"),
    "extras_insights_what": _(
        "How long each room heats, with a summary on Mondays.",
        "Wie lange jeder Raum heizt, montags mit einer Zusammenfassung.",
    ),
    "extras_insights_summary_name": _("Weekly summary", "Wochenzusammenfassung"),
    "extras_insights_summary_what": _(
        "A message on Mondays with last week's heating, room by room.",
        "Eine Meldung montags über das Heizen der letzten Woche, Raum für Raum.",
    ),
    "extras_preheat_name": _("Pre-heat", "Vorheizen"),
    "extras_preheat_what": _(
        "Learns how long a room takes to warm up, and starts early.",
        "Lernt, wie lange ein Raum zum Aufheizen braucht, und beginnt früher.",
    ),
    "extras_holiday_name": _("Holiday", "Urlaub"),
    "extras_holiday_what": _(
        "Keeps every room low until shortly before you return.",
        "Hält alle Räume niedrig, bis kurz vor der Rückkehr.",
    ),
    "extras_days_off_name": _("Day off", "Freier Tag"),
    "extras_days_off_what": _(
        "On a day you choose, rooms with a schedule helper follow their Sunday.",
        "An einem gewählten Tag folgen Räume mit einem Zeitplan-Helfer ihrem Sonntag.",
    ),
    "extras_public_holidays_name": _("Public holidays", "Feiertage"),
    "extras_public_holidays_what": _(
        "Does the same on the public holidays of a calendar.",
        "Macht dasselbe an den Feiertagen eines Kalenders.",
    ),
    "extras_guest_mode_name": _("Guest mode", "Gastmodus"),
    "extras_guest_mode_what": _(
        "While a guest stays, the home keeps running when you leave.",
        "Solange ein Gast da ist, läuft zu Hause alles weiter, wenn ihr geht.",
    ),
    "extras_guest_new_device_name": _("Question about a new phone", "Frage bei einem neuen Handy"),
    "extras_guest_new_device_what": _(
        "Asks once whether a guest is staying when a new phone joins the Wi-Fi.",
        "Fragt einmal, ob ein Gast bleibt, wenn ein neues Handy ins WLAN kommt.",
    ),
    "extras_holiday_calendar_name": _("Holiday from a calendar", "Urlaub aus einem Kalender"),
    "extras_holiday_calendar_what": _(
        "Takes holidays from the events of a calendar.",
        "Übernimmt Urlaube aus den Terminen eines Kalenders.",
    ),
    "extras_mould_name": _("Mould protection", "Schimmelschutz"),
    "extras_mould_what": _(
        "Warns when a room stays too damp for its coldest wall.",
        "Warnt, wenn ein Raum für seine kälteste Wand zu lange zu feucht ist.",
    ),
    "extras_window_reminder_name": _("Window reminder", "Fenster-Erinnerung"),
    "extras_window_reminder_what": _(
        "Tells you when a window stays open in the cold.",
        "Meldet, wenn bei Kälte ein Fenster offen bleibt.",
    ),
    "extras_window_on_leaving_name": _("Window message on leaving", "Fenstermeldung beim Gehen"),
    "extras_window_on_leaving_what": _(
        "Says at once, on leaving, that a window is open.",
        "Sagt beim Gehen sofort, dass ein Fenster offen ist.",
    ),
    "extras_window_detection_reminder_name": _(
        "Window reminder by the thermostats",
        "Fenster-Erinnerung über die Thermostate",
    ),
    "extras_window_detection_reminder_what": _(
        "Also takes a thermostat's own window detection, in rooms without a contact.",
        "Nutzt in Räumen ohne Kontakt auch die Fensterkennung der Thermostate.",
    ),
    "extras_window_guess_name": _(
        "Window guess from a room sensor",
        "Fenstervermutung per Raumsensor",
    ),
    "extras_window_guess_what": _(
        "Guesses an open window from a sudden fall of the dew point.",
        "Vermutet ein offenes Fenster, wenn der Taupunkt plötzlich fällt.",
    ),
    "extras_window_guess_shared_name": _(
        "Rooms that share their air",
        "Räume mit gemeinsamer Luft",
    ),
    "extras_window_guess_shared_what": _(
        "One guess for rooms that open into each other.",
        "Eine Vermutung für Räume, die ineinander übergehen.",
    ),
    "extras_window_other_rooms_name": _(
        "Windows of rooms without a thermostat",
        "Fenster in Räumen ohne Thermostat",
    ),
    "extras_window_other_rooms_what": _(
        "Reminds of windows in rooms that are not heated.",
        "Erinnert an Fenster in Räumen, die nicht beheizt werden.",
    ),
    "extras_summer_name": _("Summer mode", "Sommermodus"),
    "extras_summer_what": _(
        "Turns the heating off when it is warm for days, and on again.",
        "Schaltet die Heizung nach warmen Tagen aus und später wieder ein.",
    ),
    "extras_summer_hints_name": _("Summer hints", "Sommerhinweise"),
    "extras_summer_hints_what": _(
        "When to open the windows and close them; with cooling, when night air can replace it.",
        "Wann die Fenster auf und wieder zu sollten; mit Kühlung, wann Nachtluft sie ersetzt.",
    ),
    "extras_summer_hints_weather_name": _(
        "Summer hints with a forecast",
        "Sommerhinweise mit Vorhersage",
    ),
    "extras_summer_hints_weather_what": _(
        "Reads a forecast to judge the coming night and day.",
        "Liest eine Vorhersage, um die kommende Nacht und den Tag einzuschätzen.",
    ),
    "extras_dry_air_name": _("Dry air", "Hinweis bei trockener Luft"),
    "extras_dry_air_what": _(
        "Tells you when a room's air has been too dry for days.",
        "Meldet, wenn die Luft in einem Raum seit Tagen zu trocken ist.",
    ),
    "extras_airing_reminder_name": _("Airing reminder", "Lüftungs-Erinnerung"),
    "extras_airing_reminder_what": _(
        "Says in the morning which rooms to air, if it helps.",
        "Sagt morgens, welche Räume gelüftet werden sollten, wenn es hilft.",
    ),
    "extras_radiator_check_name": _("Radiator check", "Heizkörper-Prüfung"),
    "extras_radiator_check_what": _(
        "Tells you when a room takes much longer to warm up than it used to.",
        "Meldet, wenn ein Raum viel länger zum Aufheizen braucht als früher.",
    ),
    "extras_leaving_note_name": _("Note: open or on", "Hinweis: offen oder an"),
    "extras_leaving_note_what": _(
        "Says on leaving what was left open or on.",
        "Sagt beim Gehen, was offen oder an geblieben ist.",
    ),
    "extras_leaving_machines_name": _("Machines in that note", "Geräte im Hinweis"),
    "extras_leaving_machines_what": _(
        "Names a washing machine or dryer that is still running.",
        "Nennt eine Waschmaschine oder einen Trockner, die noch laufen.",
    ),
    "extras_leaving_also_name": _("Further things in that note", "Weitere Dinge im Hinweis"),
    "extras_leaving_also_what": _(
        "Also names other things of your choice that are on or open.",
        "Nennt auch andere gewählte Dinge, die an oder offen sind.",
    ),
    "extras_presence_name": _("Presence", "Anwesenheit"),
    "extras_presence_what": _(
        "Lowers the heating by itself on leaving.",
        "Senkt die Heizung beim Gehen von selbst.",
    ),
    "extras_outdoor_temperature_name": _("Outdoor temperature", "Außentemperatur"),
    "extras_outdoor_temperature_what": _(
        "The source the summer mode and others judge the weather by.",
        "Die Quelle, nach der Sommermodus und anderes das Wetter beurteilen.",
    ),
    "extras_outdoor_humidity_name": _("Outdoor humidity", "Außenfeuchte"),
    "extras_outdoor_humidity_what": _(
        "Lets the airing reminder compare the outdoor air with the rooms.",
        "Damit vergleicht die Lüftungs-Erinnerung die Außenluft mit den Räumen.",
    ),
    "extras_watched_rooms_name": _("Rooms without a thermostat", "Räume ohne Thermostat"),
    "extras_watched_rooms_what": _(
        "Shows rooms that are measured but never heated.",
        "Zeigt Räume, die gemessen, aber nie beheizt werden.",
    ),
    "extras_window_detection_name": _(
        "Thermostat window detection counted",
        "Fensterkennung der Thermostate mitzählen",
    ),
    "extras_window_detection_what": _(
        "Counts a thermostat's window detection for a room.",
        "Zählt die Fensterkennung eines Thermostats für einen Raum.",
    ),
    "extras_sensor_correction_name": _("Room sensor correction", "Fühler-Korrektur"),
    "extras_sensor_correction_what": _(
        "Heats by the room sensor, not by the thermostat's own.",
        "Heizt nach dem Raumsensor statt nach dem Fühler am Thermostat.",
    ),
    "extras_full_warmup_name": _("Warm up at full power", "Mit voller Kraft aufheizen"),
    "extras_full_warmup_what": _(
        "Opens the radiators of a cold room at once instead of step by step.",
        "Öffnet die Heizkörper eines kalten Raums sofort statt in Schritten.",
    ),
    "extras_damp_in_summer_name": _(
        "Rooms where airing brings damp",
        "Räume, in die Lüften Feuchte bringt",
    ),
    "extras_damp_in_summer_what": _(
        "Warns against airing them when the summer air would dampen them.",
        "Warnt vor dem Lüften, wenn die Sommerluft sie feuchter machen würde.",
    ),
    "extras_follows_away_name": _(
        "Rooms that keep their schedule on leaving",
        "Räume, die beim Gehen beim Zeitplan bleiben",
    ),
    "extras_follows_away_what": _(
        "Leaving the home does not lower them.",
        "Beim Gehen werden sie nicht abgesenkt.",
    ),
    "extras_guest_rooms_name": _(
        "Rooms a guest does not use",
        "Räume, die ein Gast nicht nutzt",
    ),
    "extras_guest_rooms_what": _(
        "With guest mode on, they are still lowered when you leave.",
        "Im Gastmodus werden sie beim Gehen trotzdem abgesenkt.",
    ),
    "extras_costs_name": _("Costs", "Kosten"),
    "extras_costs_what": _(
        "Estimates the heating bill from the allocators' readings.",
        "Schätzt die Heizkostenabrechnung aus den Ablesungen der Verteiler.",
    ),
    "extras_costs_cooling_name": _("Cooling costs", "Kühlkosten"),
    "extras_costs_cooling_what": _(
        "What the cooling has cost, from its energy readings.",
        "Was die Kühlung gekostet hat, aus ihren Verbrauchswerten.",
    ),
    "extras_costs_electricity_name": _("Electricity costs", "Stromkosten"),
    "extras_costs_electricity_what": _(
        "What chosen devices have cost in electricity.",
        "Was ausgewählte Geräte an Strom gekostet haben.",
    ),
    "extras_costs_radio_name": _("Allocator readings by radio", "Verteiler per Funk ablesen"),
    "extras_costs_radio_what": _(
        "Reads the allocators' radio telegrams, with a receiver on the server.",
        "Liest die Funktelegramme der Verteiler, mit einem Empfänger am Server.",
    ),
    "extras_costs_changes_name": _("Changes and what they did", "Änderungen und ihre Wirkung"),
    "extras_costs_changes_what": _(
        "Compares the time before and after a change you wrote down.",
        "Vergleicht die Zeit vor und nach einer notierten Änderung.",
    ),
    "extras_garage_name": _("Garage door", "Garagentor"),
    "extras_garage_what": _(
        "Opens and closes the door and tells when it stays open.",
        "Öffnet und schließt das Tor und meldet, wenn es offen bleibt.",
    ),
    "extras_garage_arrival_name": _("Opening on arrival", "Öffnen bei der Ankunft"),
    "extras_garage_arrival_what": _(
        "Opens the door when you arrive by car.",
        "Öffnet das Tor, wenn du mit dem Auto ankommst.",
    ),
    "extras_cooling_name": _("Cooling", "Kühlung"),
    "extras_cooling_what": _(
        "Cools rooms with an air conditioner by temperature and schedule.",
        "Kühlt Räume mit einem Klimagerät nach Temperatur und Zeitplan.",
    ),
    "extras_cooling_care_name": _("Care of the air conditioner", "Pflege des Klimageräts"),
    "extras_cooling_care_what": _(
        "Reminds of cleaning after so many hours of use.",
        "Erinnert nach so vielen Betriebsstunden an die Reinigung.",
    ),
    "extras_lamps_name": _("Lamps", "Lampen"),
    "extras_lamps_what": _(
        "Switches lamps from the dashboards and when you leave.",
        "Schaltet Lampen über die Dashboards und beim Gehen.",
    ),
    "extras_good_night_name": _("Good night", "Gute Nacht"),
    "extras_good_night_what": _(
        "One button that puts the home to bed.",
        "Ein Knopf, der die Wohnung schlafen legt.",
    ),
    "extras_stays_on_name": _("Lamps that stay on at night", "Lampen, die nachts anbleiben"),
    "extras_stays_on_what": _(
        "Lamps that Good night leaves on.",
        "Lampen, die „Gute Nacht“ anlässt.",
    ),
    "extras_remote_name": _("Remote", "Fernbedienung"),
    "extras_remote_what": _(
        "A remote's buttons switch lamps.",
        "Die Tasten einer Fernbedienung schalten Lampen.",
    ),
    "extras_dusk_name": _("Lamps at dusk", "Lampen in der Dämmerung"),
    "extras_dusk_what": _(
        "Switches a lamp on at dusk and off later.",
        "Schaltet eine Lampe zur Dämmerung ein und später aus.",
    ),
    "extras_lived_in_name": _("Lived-in look", "Bewohnt wirken"),
    "extras_lived_in_what": _(
        "Switches lamps in the evening as if somebody were home.",
        "Schaltet abends Lampen, als wäre jemand zu Hause.",
    ),
    "extras_off_when_away_name": _(
        "Lamps off on leaving",
        "Lampen aus beim Gehen",
    ),
    "extras_off_when_away_what": _(
        "Switches lamps off on leaving.",
        "Schaltet Lampen beim Gehen aus.",
    ),
    "extras_laundry_name": _("Laundry", "Wäsche"),
    "extras_laundry_what": _(
        "Says when the washing machine or dryer is done.",
        "Sagt, wann Waschmaschine oder Trockner fertig sind.",
    ),
    "extras_laundry_care_name": _("Care of the machines", "Pflege der Geräte"),
    "extras_laundry_care_what": _(
        "Reminds of cleaning after so many runs.",
        "Erinnert nach so vielen Läufen an die Reinigung.",
    ),
    "extras_short_run_name": _("A dryer's short run", "Kurzer Trocknerlauf"),
    "extras_short_run_what": _(
        "Says when the dryer stops long before its usual time.",
        "Meldet, wenn der Trockner lange vor der üblichen Zeit aufhört.",
    ),
    "extras_remind_after_name": _("Second reminder", "Zweite Erinnerung"),
    "extras_remind_after_what": _(
        "Reminds again while the laundry has not been taken out.",
        "Erinnert noch einmal, solange die Wäsche nicht ausgeräumt ist.",
    ),
    "extras_run_cost_name": _("Cost of a run", "Kosten eines Laufs"),
    "extras_run_cost_what": _(
        "Says what a run has cost, from a price per kWh.",
        "Nennt, was ein Lauf gekostet hat, aus einem Preis je kWh.",
    ),
    "extras_parcels_name": _("Parcels", "Pakete"),
    "extras_parcels_what": _(
        "Shows the parcels expected today, from the mail.",
        "Zeigt die heute erwarteten Pakete aus den E-Mails.",
    ),
    "extras_cameras_name": _("Camera", "Kamera"),
    "extras_cameras_what": _(
        "An indoor camera that watches only after leaving.",
        "Eine Innenkamera, die erst nach dem Gehen wacht.",
    ),
    "extras_camera_live_name": _("Live picture", "Live-Bild"),
    "extras_camera_live_what": _(
        "Shows the camera's live picture on the dashboard.",
        "Zeigt das Live-Bild der Kamera auf dem Dashboard.",
    ),
    "extras_camera_offline_name": _("Camera not reachable", "Kamera nicht erreichbar"),
    "extras_camera_offline_what": _(
        "After leaving, tells when the camera has no power or Wi-Fi.",
        "Meldet nach dem Gehen, wenn die Kamera ohne Strom oder WLAN ist.",
    ),
    "extras_bins_name": _("Bin days", "Müllabfuhr"),
    "extras_bins_what": _(
        "Says which bin goes out, from the city's calendar.",
        "Sagt aus dem Kalender der Stadt, welche Tonne raus muss.",
    ),
    "extras_bins_form_name": _("Fetching the calendar", "Kalender abholen"),
    "extras_bins_form_what": _(
        "Fetches the calendar again from the city's form.",
        "Holt den Kalender erneut über das Formular der Stadt.",
    ),
    "extras_dwd_name": _("Weather warnings", "Wetterwarnungen"),
    "extras_dwd_what": _(
        "Tells of official storm, frost and heat warnings.",
        "Meldet amtliche Warnungen vor Sturm, Frost und Hitze.",
    ),
    "extras_batteries_name": _("Battery forecast", "Batterie-Vorschau"),
    "extras_batteries_what": _(
        "Says weeks ahead which battery to buy.",
        "Sagt Wochen vorher, welche Batterie zu kaufen ist.",
    ),
    "extras_battery_types_name": _("Battery types", "Batterietypen"),
    "extras_battery_types_what": _(
        "Names each battery's type, so the forecast says what to buy.",
        "Nennt den Typ jeder Batterie, damit die Vorschau sagt, was zu kaufen ist.",
    ),
    "extras_household_name": _("Shopping list and appointments", "Einkaufsliste und Termine"),
    "extras_household_what": _(
        "The file for the shopping list and the appointments.",
        "Die Datei für die Einkaufsliste und die Termine.",
    ),
    "extras_appointments_name": _("Appointments", "Termine"),
    "extras_appointments_what": _(
        "Shows the next 7 days of named calendars, on a page of their own.",
        "Zeigt die nächsten 7 Tage benannter Kalender auf einer eigenen Seite.",
    ),
    "extras_appointments_wall_name": _("Appointments on the wall", "Termine an der Wand"),
    "extras_appointments_wall_what": _(
        "The next one of today on the wall: its time, or time and title.",
        "Der nächste von heute an der Wand: die Uhrzeit, oder Uhrzeit und Titel.",
    ),
    "extras_shopping_name": _("Shopping list", "Einkaufsliste"),
    "extras_shopping_what": _(
        "Shows how much is on the list, with a page that opens it.",
        "Zeigt, wie viel auf der Liste steht, mit einer Seite, die sie öffnet.",
    ),
    "extras_shopping_wall_name": _("Shopping list on the wall", "Einkaufsliste an der Wand"),
    "extras_shopping_wall_what": _(
        "The number on the wall dashboard. A tap opens the list.",
        "Die Anzahl auf der Wandübersicht. Ein Tipp öffnet die Liste.",
    ),
    "extras_tv_name": _("TV", "Fernseher"),
    "extras_tv_what": _(
        "Shows the TV's state and lets you switch it off.",
        "Zeigt den Zustand des Fernsehers und lässt ihn ausschalten.",
    ),
    "extras_tv_messages_name": _("Messages on the TV", "Meldungen am Fernseher"),
    "extras_tv_messages_what": _(
        "Shows some messages on the TV while it is on.",
        "Zeigt manche Meldungen am Fernseher, solange er läuft.",
    ),
    "extras_tv_welcome_name": _("Music when coming home", "Musik beim Heimkommen"),
    "extras_tv_welcome_what": _(
        "Plays music on the TV when somebody comes home.",
        "Spielt Musik am Fernseher, wenn jemand heimkommt.",
    ),
    "extras_tv_playlist_name": _("A playlist instead of one video", "Playlist statt eines Videos"),
    "extras_tv_playlist_what": _(
        "Starts a different song of a playlist each time.",
        "Beginnt jedes Mal mit einem anderen Lied einer Playlist.",
    ),
    "extras_tv_film_lamp_name": _("A lamp follows the film", "Lampe folgt dem Film"),
    "extras_tv_film_lamp_what": _(
        "A lamp goes off when a film starts and on again at a pause.",
        "Eine Lampe geht beim Start eines Films aus und bei einer Pause wieder an.",
    ),
    "extras_tv_off_leaving_name": _("TV off on leaving", "Fernseher aus beim Gehen"),
    "extras_tv_off_leaving_what": _(
        "Switches the TV off on leaving.",
        "Schaltet den Fernseher beim Gehen aus.",
    ),
    "extras_tv_room_name": _("TV in its room", "Fernseher im Zimmer"),
    "extras_tv_room_what": _(
        "On or off and a switch for both, on the room's page or on the floor plan.",
        "An oder aus und beides schaltbar, auf der Seite des Zimmers oder im Grundriss.",
    ),
    "extras_tv_receiver_name": _("Sound through a receiver", "Ton über einen Receiver"),
    "extras_tv_receiver_what": _(
        "The TV's sound comes from a receiver.",
        "Der Ton des Fernsehers kommt aus einem Receiver.",
    ),
    "extras_plan_name": _("Floor plan", "Grundriss"),
    "extras_plan_what": _(
        "Draws the home's rooms, lamps and machines.",
        "Zeichnet Räume, Lampen und Geräte der Wohnung.",
    ),
    "extras_recipients_name": _("Who gets a message", "Wer eine Meldung bekommt"),
    "extras_recipients_what": _(
        "Some messages can go to named phones instead of the usual one.",
        "Manche Meldungen können an benannte Handys statt an das übliche gehen.",
    ),
    "extras_pollen_name": _("Pollen forecast", "Pollenflug"),
    "extras_pollen_what": _(
        "A forecast of chosen pollen for the home's region.",
        "Eine Vorhersage ausgewählter Pollen für die Region.",
    ),
    "extras_details_for_name": _("What is in a parcel", "Was im Paket ist"),
    "extras_details_for_what": _(
        "Named people can see what a parcel holds and who sent it.",
        "Benannte Personen sehen, was im Paket ist und von wem.",
    ),
    "extras_phone_messages_name": _("Messages to the phone", "Meldungen aufs Handy"),
    "extras_phone_messages_what": _(
        "Sends a copy of each message to a phone.",
        "Schickt von jeder Meldung eine Kopie an ein Handy.",
    ),
    "extras_daily_summary_name": _("Daily summary", "Tagesübersicht"),
    "extras_daily_summary_what": _(
        "What can wait comes as one message at a time you choose.",
        "Was warten kann, kommt gesammelt zu einer Uhrzeit deiner Wahl.",
    ),
    "extras_alerts_name": _("Alerts without Home Assistant", "Alarme ohne Home Assistant"),
    "extras_alerts_what": _(
        "The server says itself when the stack is down.",
        "Der Server meldet selbst, wenn das System ausfällt.",
    ),
    "extras_silence_name": _("Alarm when the server is silent", "Alarm, wenn der Server schweigt"),
    "extras_silence_what": _(
        "A service outside the home tells of a power or internet cut.",
        "Ein Dienst außerhalb meldet Strom- oder Internetausfall.",
    ),
    "extras_plug_name": _("A plug that watches the server", "Steckdose, die den Server prüft"),
    "extras_plug_what": _(
        "A Shelly plug at home says when the server does not answer.",
        "Eine Shelly-Steckdose meldet, wenn der Server nicht antwortet.",
    ),
    "extras_auto_update_name": _("Automatic updates", "Automatische Updates"),
    "extras_auto_update_what": _(
        "The server installs new releases at night.",
        "Der Server installiert neue Versionen nachts.",
    ),
    "extras_backup_copy_name": _("A second backup copy", "Zweite Kopie der Sicherung"),
    "extras_backup_copy_what": _(
        "Backups are also copied to a second place.",
        "Sicherungen werden zusätzlich an einen zweiten Ort kopiert.",
    ),
    "extras_offsite_name": _("Backup outside the home", "Sicherung außer Haus"),
    "extras_offsite_what": _(
        "An encrypted copy leaves the home every night.",
        "Eine verschlüsselte Kopie verlässt jede Nacht das Haus.",
    ),
    "extras_weather_location_name": _("Weather location", "Ort für das Wetter"),
    "extras_weather_location_what": _(
        "Where the outdoor temperature is asked for.",
        "Der Ort, für den die Außentemperatur abgefragt wird.",
    ),
    "extras_fritz_name": _("FRITZ!Box", "FRITZ!Box"),
    "extras_fritz_what": _(
        "Thermostats and presence from the router.",
        "Thermostate und Anwesenheit aus dem Router.",
    ),
    "extras_zigbee_name": _("Zigbee devices", "Zigbee-Geräte"),
    "extras_zigbee_what": _(
        "Sensors and valves over a Zigbee coordinator.",
        "Sensoren und Ventile über einen Zigbee-Koordinator.",
    ),
    "extras_radio_receiver_name": _("Receiver for the allocators", "Empfänger für die Verteiler"),
    "extras_radio_receiver_what": _(
        "A radio stick that receives the allocators' telegrams.",
        "Ein Funkstick, der die Telegramme der Verteiler empfängt.",
    ),
    "extras_bluetooth_name": _("Bluetooth sensors", "Bluetooth-Sensoren"),
    "extras_bluetooth_what": _(
        "Room sensors over the server's Bluetooth.",
        "Raumsensoren über das Bluetooth des Servers.",
    ),
    "title_extras": _("Extras", "Extras"),
    "extras_heading": _("What is on and where it is set", "Was an ist und wo man es einstellt"),
    "extras_as_of": _(
        "As of the last `./cave apply`. Changes made in the files since then are not shown yet.",
        "Stand des letzten `./cave apply`. "
        "Spätere Änderungen in den Dateien stehen hier noch nicht.",
    ),
    "extras_how": _(
        "Change a file on the server, then run `sudo -u cave ./cave apply` in `/opt/cave`. "
        "It checks the file first.",
        "Ändere die Datei auf dem Server und führe in `/opt/cave` "
        "`sudo -u cave ./cave apply` aus. Es prüft sie zuerst.",
    ),
    "extras_overview": _(
        "This page only shows. Nothing on it switches anything.",
        "Diese Seite zeigt nur. Sie schaltet nichts.",
    ),
    "extras_switches": _("The switches", "Die Schalter"),
    "extras_switches_text": _(
        "They are on “More” of the heating dashboard.",
        "Sie stehen unter „Mehr“ im Heizungs-Dashboard.",
    ),
    "extras_group_heating": _("Heating", "Heizung"),
    "extras_group_files": _("Other parts", "Weitere Teile"),
    "extras_group_people": _("About people", "Zu Personen"),
    "extras_group_ha": _("Set in Home Assistant", "In Home Assistant eingestellt"),
    "extras_group_elsewhere": _(
        "Set up on the server or on a device",
        "Auf dem Server oder an einem Gerät eingerichtet",
    ),
    "extras_people_note": _(
        "This page never says whether these are used.",
        "Ob sie genutzt werden, zeigt diese Seite nie.",
    ),
    "extras_ha_note": _(
        "The helpers are under Settings → Devices & services → Helpers.",
        "Die Helfer stehen unter Einstellungen → Geräte & Dienste → Helfer.",
    ),
    "extras_elsewhere_note": _(
        "This page cannot see whether these are on.",
        "Ob sie an sind, sieht diese Seite nicht.",
    ),
    "extras_set_up": _("Set up", "Eingerichtet"),
    "extras_not_set_up": _("Not set up", "Nicht eingerichtet"),
    "extras_acts": _("acts", "ist aktiv"),
    "extras_switched_off": _("switched off", "ausgeschaltet"),
    "extras_learns_only": _("learns only", "lernt nur"),
    "extras_warns_only": _("warns only", "warnt nur"),
    "extras_not_running": _(
        "Set up, but not running: see Settings → Repairs.",
        "Eingerichtet, läuft aber nicht: siehe Einstellungen → Reparaturen.",
    ),
    "extras_nothing_to_do": _("No room can take part yet.", "Noch kein Raum kann mitmachen."),
    "extras_needs": _("Needs first: {what}", "Braucht zuerst: {what}"),
    "extras_need_correctable_room": _(
        "a room with a temperature sensor whose thermostat takes no outside temperature",
        "ein Raum mit Temperatursensor, dessen Thermostat keine Außenmessung nimmt",
    ),
    "extras_need_room_sensors": _(
        "a room with a temperature and a humidity sensor",
        "ein Raum mit Temperatur- und Feuchtesensor",
    ),
    "extras_need_lamp": _("a lamp", "eine Lampe"),
    "extras_line": _("To set it up: {line} in {file}.", "Zum Einrichten: {line} in {file}."),
    "extras_empty_key": _(
        "{key} is in the file already, without a value. Write {line} there.",
        "{key} steht schon ohne Wert in der Datei. Schreibe dort {line}.",
    ),
    "extras_guide": _("Guide: {guide}", "Anleitung: {guide}"),
    "extras_takes_part": _("Takes part: {rooms}.", "Dabei: {rooms}."),
    "extras_not_taking_part": _("Not: {rooms}.", "Nicht dabei: {rooms}."),
    "extras_rooms_in": _("In: {rooms}.", "In: {rooms}."),
    "extras_room_reason": _("{room} ({reason})", "{room} ({reason})"),
    "extras_reason_left_out": _("left out in the file", "in der Datei ausgenommen"),
    "extras_reason_no_temperature": _("no temperature sensor", "kein Temperatursensor"),
    "extras_reason_no_humidity": _("no humidity sensor", "kein Feuchtesensor"),
    "extras_reason_no_schedule": _("no schedule", "kein Zeitplan"),
    "extras_reason_other_schedule": _(
        "its schedule is not a schedule helper",
        "sein Zeitplan ist kein Zeitplan-Helfer",
    ),
    "extras_replaced_by_note": _(
        "Replaced by the note “open or on”.",
        "Der Hinweis „offen oder an“ ersetzt sie.",
    ),
    "extras_window_off": _(
        'With the switch off, "Window left open" does not come for the rooms it covers either.',
        "Ist der Schalter aus, kommt für die Räume, die sie abdeckt, "
        "auch „Fenster noch offen“ nicht.",
    ),
    "extras_leaving_off": _(
        "While set up, the window reminder's message on leaving is not sent, switch on or off.",
        "Solange dieser Hinweis eingerichtet ist, schickt die Fenster-Erinnerung beim Gehen "
        "keine Meldung, auch wenn sein Schalter aus ist.",
    ),
    "extras_failed": _(
        "This page could not be made. The other pages are not affected.",
        "Diese Seite konnte nicht erzeugt werden. Die anderen Seiten sind nicht betroffen.",
    ),
    "cards_failed": _(
        "The cards for {file} could not be made. Everything else is not affected.",
        "Die Karten zu {file} konnten nicht erzeugt werden. Alles andere ist nicht betroffen.",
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
    "guest_mode": _("Guest mode", "Gastmodus"),
    "guest_mode_on": _(
        "The home stays as it is when you leave: heating, lamps and cooling go on.",
        "Wenn ihr geht, bleibt alles an: Heizung, Lampen und Kühlung laufen weiter.",
    ),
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
    # Concept section 5.21: whoever is on the way presses it, on any phone.
    "on_our_way": _("On our way", "Wir sind unterwegs"),
    "on_our_way_runs": _(
        "The rooms are warming up until you arrive, until {time} at the latest. Tap here to stop.",
        "Die Räume heizen auf, bis ihr da seid, längstens bis {time}. Zum Abbrechen hier tippen.",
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
    "holiday_warmup_latest": _(
        "The warm-up for the return begins at {begins} at the latest.",
        "Spätester Beginn des Aufheizens für die Rückkehr: {begins}.",
    ),
    "holiday_no_warmup": _(
        "No warm-up: the holiday temperature holds until the end.",
        "Kein Aufheizen: Die Urlaubstemperatur gilt bis zum Ende.",
    ),
    "holiday_from_calendar": _("From the calendar.", "Aus dem Kalender."),
    "holiday_waits": _(
        "The holiday begins when guest mode is switched off.",
        "Der Urlaub beginnt, wenn der Gastmodus ausgeschaltet wird.",
    ),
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
    # --- public holidays and days off, above the week ---
    "day_off_today_public": _(
        "**Today** is a public holiday: the rooms follow their Sunday.",
        "**Heute** ist Feiertag: Die Räume folgen ihrem Sonntag.",
    ),
    "day_off_today_chosen": _(
        "**Today** is a day off: the rooms follow their Sunday.",
        "**Heute** ist ein freier Tag: Die Räume folgen ihrem Sonntag.",
    ),
    "day_off_tomorrow_public": _(
        "**Tomorrow** is a public holiday: the rooms follow their Sunday.",
        "**Morgen** ist Feiertag: Die Räume folgen ihrem Sonntag.",
    ),
    "day_off_tomorrow_chosen": _(
        "**Tomorrow** is a day off: the rooms follow their Sunday.",
        "**Morgen** ist ein freier Tag: Die Räume folgen ihrem Sonntag.",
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
    # --- the shopping list ---
    "shopping_list": _("Shopping list", "Einkaufsliste"),
    "shopping_to_buy": _("{count} to buy", "{count} offen"),
    "shopping_nothing": _("Nothing to buy", "Nichts offen"),
    "shopping_unreachable": _(
        "List not reachable. Look under Settings, Devices & services.",
        "Liste nicht erreichbar. Sieh unter Einstellungen, Geräte & Dienste nach.",
    ),
    # --- the appointments ---
    "appointments": _("Appointments", "Termine"),
    "appointments_unreachable": _(
        "Calendar not reachable. Look under Settings, Devices & services.",
        "Kalender nicht erreichbar. Sieh unter Einstellungen, Geräte & Dienste nach.",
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
    "parcel_unread": _(
        "New message from {carrier}, please look at the mail.",
        "Neue Nachricht von {carrier}, bitte in der Mail nachsehen.",
    ),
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
    "camera_reports_nothing": _("reports nothing", "meldet nichts"),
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
    "wall_shopBuy": _("to buy", "offen"),
    "wall_shopNone": _("Nothing to buy", "Nichts offen"),
    "wall_shopLost": _(
        "List not reachable. Look under Settings, Devices & services.",
        "Liste nicht erreichbar. Sieh unter Einstellungen, Geräte & Dienste nach.",
    ),
    "wall_apptAt": _("Next at %s", "Nächster um %s Uhr"),
    "wall_apptAllDay": _("Next today, all day", "Heute, ganztägig"),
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
    "wall_watching": _("watching", "beobachtet"),
    "wall_reportsNothing": _("reports nothing", "meldet nichts"),
    "wall_notWatching": _("not watching", "beobachtet nicht"),
    "wall_paused": _("paused", "pausiert"),
    "wall_allOff": _("Everything off", "Alles aus"),
    "wall_goodNight": _("Good night", "Gute Nacht"),
    "wall_lampsOn": _("On", "An"),
    "wall_noLamp": _("No lamp is on.", "Keine Lampe ist an."),
    "wall_noneReached": _("No reachable lamp is on.", "Keine erreichbare Lampe ist an."),
    "wall_stays": _("stays on", "bleibt an"),
    "wall_lampsLost": _("Not reachable", "Nicht erreichbar"),
    "wall_winOpen": _("Window open", "Fenster offen"),
    "wall_winMaybe": _("Maybe open", "Vielleicht offen"),
    "wall_winNone": _("No open window known.", "Kein offenes Fenster bekannt."),
    "wall_winSeen": _("Watched: %s of %s rooms.", "Überwacht: %s von %s Räumen."),
    "wall_way": _("On our way", "Wir sind unterwegs"),
    "wall_wayWarm": _("Warm the rooms", "Räume aufheizen"),
    "wall_wayRuns": _("Warming up, until %s. Tap to stop", "Heizt auf, bis %s. Tippen beendet"),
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
    "wall_tvStart": _("Switch on", "Einschalten"),
    "wall_tvStarting": _(
        "The TV is being switched on. If it stays off, tap again in half a minute.",
        "Der Fernseher wird eingeschaltet. "
        "Bleibt er aus, tippe in einer halben Minute noch einmal.",
    ),
    "wall_tvFailed": _("That did not work", "Hat nicht geklappt"),
    # --- the TV (concept section 23), by the file's language ---
    "tv_on": _("On", "An"),
    "tv_off": _("Off", "Aus"),
    "tv_unreachable": _(
        "Not reachable. Switch it on with its own remote control.",
        "Nicht erreichbar. Schalte ihn mit seiner eigenen Fernbedienung ein.",
    ),
    "tv_switch_off": _("Switch off", "Ausschalten"),
    "tv_switch_on": _("Switch on", "Einschalten"),
    "tv_room_on": _("{name}: on", "{name}: an"),
    "tv_room_off": _("{name}: off", "{name}: aus"),
    "tv_cannot": _(
        "The TV cannot be reached. Switch it on with its remote.",
        "Der Fernseher ist nicht erreichbar. Schalte ihn mit seiner Fernbedienung ein.",
    ),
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
