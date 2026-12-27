"""What cave_heating says (concept sections 5.7 to 5.14 and the problem sensor), in both
languages."""

from __future__ import annotations

from datetime import date, datetime
from typing import Final

from .language import ENGLISH, Date, Num, Said, Stamp, both, render

TEXTS: Final = {
    "open_dashboard": both("Open dashboard", "Dashboard öffnen"),
    "celsius": both("{value} °C", "{value} °C"),
    "percent": both("{value} %", "{value} %"),
    # Durations.
    "minute_one": both("{n} minute", "{n} Min."),
    "minute_many": both("{n} minutes", "{n} Min."),
    "hour_one": both("{n} hour", "{n} Std."),
    "hour_many": both("{n} hours", "{n} Std."),
    "day_one": both("{n} day", "{n} Tag"),
    "day_many": both("{n} days", "{n} Tagen"),
    "no_minutes": both("0 minutes", "0 Min."),
    "and": both(" and ", " "),
    # --- a step of the server's clock (issue #259) ---
    "clock_title": both("Server clock changed", "Uhr des Servers verstellt"),
    "clock_step": both(
        "The server's clock was changed, or the server slept. Weekly schedules and timers may "
        "now switch at the wrong time. Check that the server's clock is right, then restart Home "
        "Assistant.",
        "Die Uhr des Servers wurde verstellt, oder der Server war im Ruhezustand. Wochenpläne "
        "und Zeitsteuerungen schalten jetzt vielleicht zur falschen Zeit. Prüfe, ob die Uhr des "
        "Servers richtig geht, und starte dann Home Assistant neu.",
    ),
    # --- the window-open reminder (5.10, W8) ---
    "window_title": both("Window open", "Fenster offen"),
    "window_ask": both(
        "It cannot tell whether the window has been closed since: if it is still open, close it.",
        "Ob es inzwischen zu ist, weiß das System nicht. Schließe es, falls es noch offen ist.",
    ),
    "window_close": both(
        "Close it once the room is aired.", "Schließe es, wenn du fertig gelüftet hast."
    ),
    "window_last": both(
        "This is the last reminder until it has been closed.",
        "Das ist die letzte Erinnerung, bis es geschlossen wurde.",
    ),
    "snooze": both("Remind me in 15 min", "In 15 Min. erinnern"),
    "stop_reminding": both("Stop reminding", "Nicht mehr erinnern"),
    "outside": both(", and it is {temperature} outside", ", draußen sind es {temperature}"),
    "since_start": both(
        "since at least {time}, when Home Assistant started",
        "mindestens seit {time} Uhr offen (seit dem Start von Home Assistant)",
    ),
    "since": both("for {duration}, since {time}", "seit {duration} offen (ab {time} Uhr)"),
    "window_open": both(
        "{name}: a window has been open {since}{outside}. {close}",
        "{name}: Ein Fenster ist {since}{outside}. {close}",
    ),
    "window_open_last": both("{text} {last}", "{text} {last}"),
    "window_asked": both(
        "{name}: the thermostat noticed an open window at {time}, {ago} ago{outside}. {ask}",
        "{name}: Das Thermostat hat um {time} Uhr (vor {ago}) ein offenes Fenster "
        "bemerkt{outside}. {ask}",
    ),
    "leaving_room": both("{name} since {time}", "{name} seit {time} Uhr"),
    "leaving_room_at_least": both(
        "{name} since at least {time}", "{name} mindestens seit {time} Uhr"
    ),
    "leaving": both(
        "A window is still open: {rooms}.",
        "Ein Fenster ist noch offen: {rooms}.",
    ),
    # --- the note of what is open or on (5.18, J13): it never says why it comes ---
    "leaving_note_title": both("Open or on", "Offen oder an"),
    "leaving_note_window": both("Window open: {names}.", "Fenster offen: {names}."),
    "leaving_note_maybe": both("Maybe open: {names}.", "Vielleicht offen: {names}."),
    "leaving_note_machine": both("Still running: {names}.", "Läuft noch: {names}."),
    "leaving_note_also": both("On: {names}.", "An: {names}."),
    "leaving_note_parts": both("{parts}", "{parts}"),
    "leaving_note_more": both("{names} and {n} more", "{names} und {n} weitere"),
    # --- the guess from the room sensor (5.10, W16) ---
    "guess_title": both("Window may be open", "Fenster vielleicht offen"),
    "guess_ask": both(
        "This is a guess from the room sensor: if a window is open, close it once the room is "
        "aired.",
        "Das ist nur eine Vermutung aus den Werten des Raumfühlers. Falls ein Fenster offen "
        "ist, schließe es nach dem Lüften.",
    ),
    "guess_ask_shared": both(
        "This is a guess from the room sensor: if a window is open here or in {others}, close "
        "it once the room is aired.",
        "Das ist nur eine Vermutung aus den Werten des Raumfühlers. Falls hier oder in {others} "
        "ein Fenster offen ist, schließe es nach dem Lüften.",
    ),
    "guess": both(
        "{name}: the air in the room has become drier, its dew point {fall} K lower than {ago} "
        "ago, as when a window is open{outside}. {ask}",
        "{name}: Die Luft im Raum ist trockener geworden, wie bei einem offenen Fenster "
        "(Taupunkt {fall} K tiefer als vor {ago}){outside}. {ask}",
    ),
    # --- the mould guard (5.12, M7) ---
    "mould_title": both("Mould risk", "Schimmelgefahr"),
    "mould_advice": both(
        "Air the room briefly with the window wide open",
        "Lüfte kurz mit weit geöffnetem Fenster",
    ),
    "outside_assumed": both("an assumed {temperature} outside", "draußen angenommen {temperature}"),
    "outside_read": both("{temperature} outside", "draußen {temperature}"),
    "mould_unheated": both(
        "{advice}, and warm it to at least {warmth} by other means: the heating has no "
        "thermostat in it.",
        "{advice} und wärme den Raum auf andere Weise auf mindestens {warmth}: Die Heizung hat "
        "dort kein Thermostat.",
    ),
    "mould_protecting": both(
        "{advice}; the mould protection heats it to at least {warmth} until the risk is low.",
        "{advice}. Der Schimmelschutz heizt auf mindestens {warmth}, bis die Gefahr gering ist.",
    ),
    "mould_heat": both(
        "{advice}, and heat it to at least {warmth}.",
        "{advice} und heize auf mindestens {warmth}.",
    ),
    # E16: in place of the advice to air, for a marked room (damp) or a damp day (moist).
    "mould_unheated_damp": both(
        "Air it briefly with the window wide open, but only while the dashboard shows that "
        "airing does no harm. "
        "Warm it to at least {warmth} by other means: the heating has no thermostat in it.",
        "Lüfte kurz mit weit geöffnetem Fenster, aber nur, solange das Dashboard zeigt, dass "
        "Lüften nicht schadet. "
        "Wärme den Raum auf andere Weise auf mindestens {warmth}: Die Heizung hat dort "
        "kein Thermostat.",
    ),
    "mould_unheated_moist": both(
        "Air it when it is cooler and drier outside, such as early in the morning. "
        "Warm it to at least {warmth} by other means: the heating has no thermostat in it.",
        "Lüfte, wenn es draußen kühler und trockener ist, etwa früh am Morgen. "
        "Wärme den Raum auf andere Weise auf mindestens {warmth}: Die Heizung hat dort "
        "kein Thermostat.",
    ),
    "mould_protecting_damp": both(
        "Air it briefly with the window wide open, but only while the dashboard shows that "
        "airing does no harm. "
        "The mould protection heats it to at least {warmth} until the risk is low.",
        "Lüfte kurz mit weit geöffnetem Fenster, aber nur, solange das Dashboard zeigt, dass "
        "Lüften nicht schadet. "
        "Der Schimmelschutz heizt auf mindestens {warmth}, bis die Gefahr gering ist.",
    ),
    "mould_protecting_moist": both(
        "Air it when it is cooler and drier outside, such as early in the morning. "
        "The mould protection heats it to at least {warmth} until the risk is low.",
        "Lüfte, wenn es draußen kühler und trockener ist, etwa früh am Morgen. "
        "Der Schimmelschutz heizt auf mindestens {warmth}, bis die Gefahr gering ist.",
    ),
    "mould_heat_damp": both(
        "Air it briefly with the window wide open, but only while the dashboard shows that "
        "airing does no harm. "
        "Heat it to at least {warmth}.",
        "Lüfte kurz mit weit geöffnetem Fenster, aber nur, solange das Dashboard zeigt, dass "
        "Lüften nicht schadet. "
        "Heize auf mindestens {warmth}.",
    ),
    "mould_heat_moist": both(
        "Air it when it is cooler and drier outside, such as early in the morning. "
        "Heat it to at least {warmth}.",
        "Lüfte, wenn es draußen kühler und trockener ist, etwa früh am Morgen. "
        "Heize auf mindestens {warmth}.",
    ),
    "mould_high": both(
        "{name}: risk of mould for {duration}. On the coldest spot of its outer walls the "
        "humidity is about {surface} ({temperature} and {humidity} in the room, dew point "
        "{dew_point}, {outside}). {what}",
        "{name}: Seit {duration} besteht Schimmelgefahr. An der kältesten Stelle der Außenwände "
        "beträgt die Luftfeuchte etwa {surface} (im Raum {temperature} und {humidity}, Taupunkt "
        "{dew_point}, {outside}). {what}",
    ),
    "mould_over": both(
        "{name}: the risk of mould is over. On the coldest spot of its outer walls the "
        "humidity is about {surface} now.",
        "{name}: Die Schimmelgefahr ist vorbei. An der kältesten Stelle der Außenwände beträgt "
        "die Luftfeuchte jetzt etwa {surface}.",
    ),
    # --- the summer hints (5.15) ---
    "summer_title": both("Summer heat", "Sommerhitze"),
    "summer_room": both("{name} ({temperature})", "{name} ({temperature})"),
    "summer_and": both(" and ", " und "),
    "summer_more_one": both("{more} more room", "{more} weiteren Raum"),
    "summer_more_many": both("{more} more rooms", "{more} weiteren Räumen"),
    "summer_evening": both(
        "It is cooler outside ({outside}) than in {rooms}. Open the windows to let the warmth out.",
        "Draußen ist es kühler ({outside}) als in {rooms}. Öffne die Fenster, damit die Wärme "
        "hinauszieht.",
    ),
    "summer_evening_sensor": both(
        "The outdoor sensor reads {outside}, cooler than in {rooms}. Open the windows to let the "
        "warmth out.",
        "Der Außenfühler zeigt {outside}, das ist kühler als in {rooms}. Öffne die Fenster, damit "
        "die Wärme hinauszieht.",
    ),
    "summer_night_air": both(
        "It is cooler outside ({outside}) than in {rooms}. Switch the cooling off on the dashboard "
        "first, then open the windows. That saves electricity.{humidity}",
        "Draußen ist es kühler ({outside}) als in {rooms}. Schalte zuerst die Kühlung im "
        "Dashboard aus und öffne dann die Fenster. Das spart Strom.{humidity}",
    ),
    "summer_night_air_sensor": both(
        "The outdoor sensor reads {outside}, cooler than in {rooms}. Switch the cooling off on the "
        "dashboard first, then open the windows. That saves electricity.{humidity}",
        "Der Außenfühler zeigt {outside}, das ist kühler als in {rooms}. Schalte zuerst die "
        "Kühlung im Dashboard aus und öffne dann die Fenster. Das spart Strom.{humidity}",
    ),
    "summer_humidity_unknown": both(
        " How humid it is outside is not known.",
        " Wie feucht es draußen ist, ist nicht bekannt.",
    ),
    "summer_morning": both(
        "It is now warmer outside ({outside}) than in {room}.{close}{perhaps}{stay}",
        "Draußen ist es jetzt wärmer ({outside}) als in {room}.{close}{perhaps}{stay}",
    ),
    "summer_morning_sensor": both(
        "The outdoor sensor reads {outside}, now warmer than in {room}.{close}{perhaps}{stay}",
        "Der Außenfühler zeigt {outside}, das ist jetzt wärmer als in "
        "{room}.{close}{perhaps}{stay}",
    ),
    "summer_close": both(" Close the windows: {rooms}.", " Schließe die Fenster: {rooms}."),
    "summer_perhaps": both(" Perhaps still open: {rooms}.", " Vielleicht noch offen: {rooms}."),
    "summer_stay": both(
        " Open windows in {rooms} can stay open until it is warmer outside than inside there.",
        " Offene Fenster in {rooms} können offen bleiben, bis es draußen wärmer ist als dort "
        "drinnen.",
    ),
    "damp_title": both("Airing brings damp in", "Lüften bringt Feuchte"),
    "damp_change_damper": both(
        "Better not air {name} for now: the air outside is damper (dew point {outdoor}) than the "
        "air in it ({inside}). The dashboard shows when airing does no harm again.",
        "{name}: Jetzt lieber nicht lüften. Die Luft draußen ist feuchter (Taupunkt {outdoor}) als "
        "drinnen ({inside}). Das Dashboard zeigt, wann Lüften nicht mehr schadet.",
    ),
    "damp_change_wall": both(
        "Better not air {name} for now: water would probably settle on its walls (dew point "
        "outside {outdoor}). The dashboard shows when airing does no harm again.",
        "{name}: Jetzt lieber nicht lüften. An den Wänden würde sich wahrscheinlich Wasser "
        "niederschlagen (Taupunkt draußen {outdoor}). Das Dashboard zeigt, wann Lüften nicht mehr "
        "schadet.",
    ),
    "damp_open_damper": both(
        "A window in {name} is open and airing brings damp in: the air outside is damper (dew "
        "point {outdoor}) than the air in it ({inside}). Close the window.",
        "{name}: Ein Fenster ist offen, und Lüften bringt Feuchte hinein: Die Luft draußen ist "
        "feuchter (Taupunkt {outdoor}) als drinnen ({inside}). Schließe das Fenster.",
    ),
    "damp_open_wall": both(
        "A window in {name} is open: water would probably settle on the walls (dew point outside "
        "{outdoor}). Close the window.",
        "{name}: Ein Fenster ist offen. An den Wänden würde sich wahrscheinlich Wasser "
        "niederschlagen (Taupunkt draußen {outdoor}). Schließe das Fenster.",
    ),
    "damp_maybe_damper": both(
        "A window in {name} may be open, and airing brings damp in: the air outside is damper "
        "(dew point {outdoor}) than the air in it ({inside}). Close it if it is open.",
        "{name}: Vielleicht ist ein Fenster offen, und Lüften bringt Feuchte hinein: Die Luft "
        "draußen ist feuchter (Taupunkt {outdoor}) als drinnen ({inside}). Schließe es, falls es "
        "offen ist.",
    ),
    "damp_maybe_wall": both(
        "A window in {name} may be open: water would probably settle on the walls (dew point "
        "outside {outdoor}). Close it if it is open.",
        "{name}: Vielleicht ist ein Fenster offen. An den Wänden würde sich wahrscheinlich "
        "Wasser niederschlagen (Taupunkt draußen {outdoor}). Schließe es, falls es offen ist.",
    ),
    # --- the airing reminder (5.14, A7) ---
    "airing_title": both("Airing", "Lüften"),
    "airing_advice": both(
        "Open the windows wide for a few minutes.", "Öffne die Fenster für ein paar Minuten weit."
    ),
    "airing_room": both("{name} about {surface}", "{name} etwa {surface}"),
    "airing_more_one": both(
        " {more} more room is damp too.", " Auch {more} weiterer Raum ist feucht."
    ),
    "airing_more_many": both(
        " {more} more rooms are damp too.", " Auch {more} weitere Räume sind feucht."
    ),
    "airing": both(
        "Air the rooms this morning, the walls are damp: {rooms} on the coldest spot.{more} "
        "Outside the air is drier (dew point {outdoor} against {inside} inside at most). "
        "{advice}",
        "Lüfte heute Morgen, die Wände sind feucht: {rooms} an der kältesten Stelle.{more} "
        "Draußen ist die Luft trockener (Taupunkt {outdoor}, drinnen bis zu {inside}). {advice}",
    ),
    # --- the "Dry air" hint (5.17, DA7) ---
    "dry_title": both("Dry air", "Trockene Luft"),
    "dry_room": both("{name} about {humidity}", "{name} etwa {humidity}"),
    "dry_more_one": both(
        " {more} more room is dry too.", " Auch {more} weiterer Raum ist trocken."
    ),
    "dry_more_many": both(
        " {more} more rooms are dry too.", " Auch {more} weitere Räume sind trocken."
    ),
    "dry": both(
        "The air has been dry for days: {rooms}.{more} When it is cold outside, air only "
        "briefly, with the window wide open: long airing makes the rooms drier. A degree cooler, "
        "or laundry drying in the room, raises the humidity a little.",
        "Seit Tagen ist die Luft trocken: {rooms}.{more} Lüfte bei Kälte nur kurz und mit weit "
        "geöffnetem Fenster: Langes Lüften macht die Räume trockener. Ein Grad weniger oder "
        "Wäsche, die im Raum trocknet, erhöht die Feuchte etwas.",
    ),
    # --- the holiday (5.11, H7): a locked phone shows it to anybody, so it names neither a holiday
    # nor a time (WP90, question 8) ---
    "holiday_begun": both(
        "Somebody is home, but the rooms are being kept cooler. If you do not want that, end it "
        'on the heating dashboard under "More".',
        "Es ist jemand zu Hause, aber die Räume werden kühler gehalten. Möchtest du das nicht, "
        "beende es im Heizungs-Dashboard unter „Mehr“.",
    ),
    "holiday_home": both(
        "The rooms follow their schedule again.",
        "Die Räume folgen wieder ihrem Zeitplan.",
    ),
    "holiday_warmup": both(
        "The warm-up has begun.",
        "Das Aufheizen hat begonnen.",
    ),
    # --- guest mode (5.19): it names no person or device and never says who is where ---
    "guest_title": both("Guest mode", "Gastmodus"),
    "guest_left": both(
        "Guest mode is on: the home keeps running.",
        "Der Gastmodus ist an: Zu Hause läuft alles weiter.",
    ),
    "guest_reminder_day": both(
        "Guest mode has been on for a day. Switch it off when it is no longer needed.",
        "Der Gastmodus ist seit einem Tag an. Schalte ihn aus, wenn er nicht mehr gebraucht wird.",
    ),
    "guest_reminder_days": both(
        "Guest mode has been on for {days} days. Switch it off when it is no longer needed.",
        "Der Gastmodus ist seit {days} Tagen an. Schalte ihn aus, wenn er nicht mehr gebraucht "
        "wird.",
    ),
    "guest_question": both(
        "A new phone is on the Wi-Fi. Is a guest staying?",
        "Ein neues Handy ist im WLAN. Bleibt ein Gast?",
    ),
    "guest_question_one": both(
        "A new phone ({name}) is on the Wi-Fi. Is a guest staying?",
        "Ein neues Handy ({name}) ist im WLAN. Bleibt ein Gast?",
    ),
    "guest_question_many": both(
        "New phones ({names}) are on the Wi-Fi. Is a guest staying?",
        "Neue Handys ({names}) sind im WLAN. Bleibt ein Gast?",
    ),
    "guest_question_more": both("{names} and {n} more", "{names} und {n} weitere"),
    # --- the summer mode (5.7, S9) ---
    "heating_title": both("Heating", "Heizung"),
    "mean": both("{value} °C", "{value} °C"),
    "dated_mean": both("{day}: {value} °C", "{day}: {value} °C"),
    # Days counted in a sentence; English stays "1 days", as it always read.
    "row_one": both("{n} days", "{n} Tag"),
    "row_many": both("{n} days", "{n} Tage"),
    "cold_one": both("{n} measured cold days", "{n} gemessenen kalten Tag"),
    "cold_many": both("{n} measured cold days", "{n} gemessene kalte Tage"),
    "past_one": both("{n} days", "{n} Tag"),
    "past_many": both("{n} days", "{n} Tagen"),
    "warm_one": both("{n} warm days", "{n} warmen Tag"),
    "warm_many": both("{n} warm days", "{n} warmen Tagen"),
    # A day given as the clock's label of its start (shortened days).
    "day_time": both("{label}", "{stamp}"),
    "summer_unconfigured": both(
        "The summer mode is no longer configured: the heating is on again (home mode auto), "
        "because its off was the summer mode's and nothing else would switch it back. To keep "
        "the heating off, set the home mode to off.",
        "Der Sommermodus ist nicht mehr eingerichtet: Die Heizung ist wieder an (Modus "
        "„Automatik“), weil der Sommermodus sie ausgeschaltet hatte und sonst nichts sie wieder "
        "einschaltet. Soll sie aus bleiben, stelle den Modus auf „Aus (Sommer)“.",
    ),
    "back": both(
        "The outdoor temperature is back: the day {day} had a mean of {mean} °C. The summer "
        "mode counts days again.",
        "Die Außentemperatur ist wieder da: Am {day} lag das Mittel bei {mean} °C. Der "
        "Sommermodus zählt wieder Tage.",
    ),
    "summer_off": both(
        "Summer: the heating is switched off (home mode off). The daily mean outdoor "
        "temperature was at or above {from_} on {days} in a row ({means}). To heat "
        "again, set the home mode to auto: it then stays in auto until the season changes.",
        "Sommer: Die Heizung ist ausgeschaltet (Modus „Aus (Sommer)“). Das Tagesmittel draußen "
        "lag {days} in Folge bei mindestens {from_} ({means}). Wenn du wieder heizen willst, "
        "stelle den Modus auf „Automatik“: Er bleibt dann so, bis die Jahreszeit wechselt.",
    ),
    "forecast_today": both(
        "The forecast gives a daily mean outdoor temperature below {below} for today ({means}), "
        "so the heating season begins without waiting for {days}.",
        "Laut Vorhersage liegt das Tagesmittel draußen heute unter {below} ({means}). Die "
        "Heizperiode beginnt, ohne auf {days} zu warten.",
    ),
    "forecast_two": both(
        "The forecast gives a daily mean outdoor temperature below {below} for today and the "
        "next day ({means}), so the heating season begins without waiting for {days}.",
        "Laut Vorhersage liegt das Tagesmittel draußen heute und morgen unter {below} "
        "({means}). Die Heizperiode beginnt, ohne auf {days} zu warten.",
    ),
    "measured_cold": both(
        "The daily mean outdoor temperature was below {below} on {days} in a row ({means}).",
        "Das Tagesmittel draußen lag {days} in Folge unter {below} ({means}).",
    ),
    "season_on": both(
        "Heating season: the heating is on again (home mode auto). {reason} To keep it off, "
        "set the home mode to off: the summer mode never switches an off set by hand to auto.",
        "Heizperiode: Die Heizung ist wieder an (Modus „Automatik“). {reason} Soll sie aus "
        "bleiben, stelle den Modus auf „Aus (Sommer)“: Wenn du selbst ausschaltest, ändert der "
        "Sommermodus das nie.",
    ),
    "season_stays_off": both(
        "The heating season begins, but the heating stays off: its home mode off was set by "
        "hand, and the summer mode leaves it. {reason} Set the home mode to auto to heat.",
        "Die Heizperiode beginnt, die Heizung bleibt aber aus: Sie wurde von Hand "
        "ausgeschaltet, und der Sommermodus ändert das nicht. {reason} Stelle den Modus auf "
        "„Automatik“, um zu heizen.",
    ),
    "unknown_back": both(
        "No outdoor temperature for {missing}: the season is unknown, and the heating is "
        "back in auto, as it is whenever an input is missing. The summer mode switches nothing "
        "off until the outdoor temperature is back for {days}.",
        "Seit {missing} keine Außentemperatur: Die Jahreszeit ist unbekannt und die Heizung "
        "wieder im Modus „Automatik“, wie immer, wenn ein Wert fehlt. Der Sommermodus schaltet "
        "erst wieder ab, wenn an {days} Werte da waren.",
    ),
    "unknown_stays": both(
        "No outdoor temperature for {missing}: the season is unknown. The home mode stays as "
        "it is; the summer mode sets nothing until the outdoor temperature is back.",
        "Seit {missing} keine Außentemperatur: Die Jahreszeit ist unbekannt. Der Modus bleibt, "
        "wie er ist; der Sommermodus stellt nichts um, bis die Außentemperatur wieder da ist.",
    ),
    "gap": both(
        "Whole days passed without an outdoor temperature",
        "Ganze Tage sind ohne Außentemperatur vergangen",
    ),
    "short_day": both(
        "The day {day} had an outdoor temperature for {hours} of its {length} hours, too "
        "little for a daily mean",
        "Am {day} gab es nur {hours} von {length} Std. lang eine Außentemperatur, zu wenig "
        "für ein Tagesmittel",
    ),
    "missing_day": both(
        "{what} (the source was unavailable, or Home Assistant was stopped). A missing day "
        "never switches the heating off; it ends the counting of warm and cold days.",
        "{what} (die Quelle war nicht erreichbar oder Home Assistant war gestoppt). Ein "
        "fehlender Tag schaltet die Heizung nie aus; er beendet das Zählen warmer und kalter "
        "Tage.",
    ),
    # --- the heating insights (5.8, I6) ---
    "summary_title": both("Heating last week", "Heizung letzte Woche"),
    "not_energy": both(
        "These are durations, not energy: how much heat a radiator gave while its room called "
        "for heat is not known.",
        "Das sind Zeiten, kein Verbrauch: Wie viel Wärme ein Heizkörper dabei abgegeben hat, "
        "ist nicht bekannt.",
    ),
    "summary_from": both("From {start} to {end}.", "Vom {start} bis {end}."),
    "called": both("called for heat {hours}", "Wärme angefordert {hours}"),
    "week_before": both("{called} (the week before {hours})", "{called} (Vorwoche {hours})"),
    "windows_open": both("windows open {hours}", "Fenster offen {hours}"),
    "summary_room": both("{name}: {parts}.", "{name}: {parts}."),
    "home_off": both(
        "The home mode was off for {hours} h.",
        "Der Modus stand {hours} Std. lang auf „Aus (Sommer)“.",
    ),
    "not_known": both("not known", "unbekannt"),
    "hours_value": both("{hours} h", "{hours} Std."),
    "hours_unknown": both(
        "{hours} h, {unknown} h not known", "{hours} Std., {unknown} Std. unbekannt"
    ),
    "summary_lines": both("{lines}", "{lines}"),
    # --- pre-heat (5.9, P9) ---
    "preheat_title": both("Heating pre-heat", "Vorheizen"),
    "preheat_again": both(
        "{name}: pre-heat is ready again; its warm-ups predict it once more.",
        "{name}: Das Vorheizen ist wieder bereit. Die Aufheizzeiten lassen sich wieder "
        "vorhersagen.",
    ),
    "preheat_off": both(
        " Pre-heat is switched off, so it only shows when it would start; switch.cave_preheat "
        "switches it on.",
        " Das Vorheizen ist ausgeschaltet und zeigt nur, wann es starten würde. Schalte es mit "
        "switch.cave_preheat ein.",
    ),
    "preheat_ready": both(
        "{name}: pre-heat has learnt the room from {samples} warm-ups, about {rate} minutes "
        "per kelvin. For its usual rise of {rise} K it starts {lead} minutes before the "
        "comfort period.{switch}",
        "{name}: Das Vorheizen hat aus {samples} Aufheizvorgängen gelernt: Der Raum braucht "
        "etwa {rate} Min. pro Grad. Für die üblichen {rise} Grad startet es {lead} Min. vor der "
        "Komfortzeit.{switch}",
    ),
    "doubt_scatter": both("scatter", "Streuung"),
    "doubt_not_reached": both("not_reached", "nicht erreicht"),
    "doubt_late": both("late", "zu spät"),
    "doubt_low_level": both("low_level", "zu kühl"),
    "why_scatter": both(
        "its warm-ups scatter too much to predict",
        "die Aufheizzeiten schwanken zu stark für eine Vorhersage",
    ),
    "why_not_reached": both(
        "more than a third of its recent warm-ups did not reach the comfort temperature",
        "mehr als ein Drittel der letzten Aufheizvorgänge hat die Komforttemperatur nicht erreicht",
    ),
    "why_late": both(
        "its last three pre-heats each came more than 30 minutes late",
        "die letzten drei Vorheizvorgänge kamen jeweils mehr als 30 Min. zu spät",
    ),
    "why_low_level": both(
        "it settles {shortfall} K below its comfort temperature, so its radiators cannot bring "
        "it near it; a FRITZ! thermostat with a room sensor may need its offset set",
        "der Raum bleibt {shortfall} K unter der Komforttemperatur, die Heizkörper schaffen sie "
        "nicht; stelle bei einem FRITZ!-Thermostat mit Raumfühler eventuell den "
        "Temperatur-Offset ein",
    ),
    "preheat_doubtful": both(
        "{name}: pre-heat is doubtful ({doubt}): {why}. The room runs its plain schedule "
        "meanwhile and goes on learning.",
        "{name}: Das Vorheizen ist gerade nicht zuverlässig ({doubt}): {why}. Bis auf Weiteres "
        "gilt der normale Zeitplan; der Raum lernt weiter.",
    ),
    "from_time": both("{name}: from {time}", "{name}: ab {time} Uhr"),
    "from_time_moved": both(
        "{name}: now from {time} (was {before})", "{name}: jetzt ab {time} Uhr (vorher {before})"
    ),
    "no_heat": both(
        "The radiators give no heat early in the morning, as the pre-heat learnt from the "
        "warm-ups; it starts no earlier than the time from which they heat. {rooms}.",
        "Frühmorgens geben die Heizkörper keine Wärme ab, das zeigen die Aufheizvorgänge. Das "
        "Vorheizen startet deshalb erst ab der Zeit, ab der sie heizen. {rooms}.",
    ),
    # --- the weak radiator check (5.16, Q9, Q10) ---
    "radiator_title": both("Radiator", "Heizkörper"),
    "radiator_message": both("{text}", "{text}"),
    "radiator_slow": both(
        "{name} has taken about {factor} times as long as usual to warm up, in {count} of its "
        "last {of} warm-ups.",
        "{name} braucht etwa {factor}-mal so lange wie sonst zum Aufheizen, bei {count} der "
        "letzten {of} Aufheizvorgänge.",
    ),
    "radiator_slow_least": both(
        "{name} has taken at least {factor} times as long as usual to warm up, in {count} of its "
        "last {of} warm-ups.",
        "{name} braucht mindestens {factor}-mal so lange wie sonst zum Aufheizen, bei {count} der "
        "letzten {of} Aufheizvorgänge.",
    ),
    "radiator_stuck": both(
        "{name} has warmed up far more slowly than usual, in {count} of its last {of} warm-ups.",
        "{name} heizt viel langsamer auf als sonst, bei {count} der letzten {of} Aufheizvorgänge.",
    ),
    "radiator_feel": both(
        "Feel the radiator while it heats: cold at the top means air in it; cold all over means "
        "a stuck valve or one that is turned off; hot means that something covers it or that "
        "cold air gets in.",
        "Fühle am Heizkörper, während er heizt: Ist er oben kalt, ist Luft darin. Ist er ganz "
        "kalt, klemmt das Ventil oder es ist zugedreht. Ist er heiß, verdeckt ihn etwas oder es "
        "zieht kalte Luft herein.",
    ),
    "radiator_covered": both(
        "The thermostat at the radiator warms as it used to: perhaps something covers it, or "
        "cold air gets in.",
        "Das Thermostat am Heizkörper erwärmt sich wie sonst: Vielleicht verdeckt etwas den "
        "Heizkörper oder es zieht kalte Luft herein.",
    ),
    "radiator_cold": both(
        "The thermostat at the radiator hardly warms: the radiator seems to stay cold.",
        "Das Thermostat am Heizkörper erwärmt sich kaum: Der Heizkörper bleibt anscheinend kalt.",
    ),
    "radiator_or_building": both(
        "No other room tells whether the building's heating is weaker, so it may be that too.",
        "Kein anderer Raum zeigt, ob die Heizung des Hauses schwächer ist. Es kann also auch an "
        "ihr liegen.",
    ),
    "radiator_building": both(
        "All rooms warm up more slowly than they used to. That points to the building's "
        "heating, not to your radiators.",
        "Alle Räume heizen langsamer auf als früher. Das spricht für die Heizung des Hauses, "
        "nicht für deine Heizkörper.",
    ),
    "radiator_no_heat": both(
        "Nothing has warmed up since {time}: {rooms}. The building's heating may be off. Feel a "
        "radiator; if it is cold, tell the building's management.",
        "Seit {time} Uhr ist nichts warm geworden: {rooms}. Vielleicht ist die Heizung des "
        "Hauses aus. Fühle an einem Heizkörper; ist er kalt, sag der Hausverwaltung Bescheid.",
    ),
    "radiator_heat_back": both("It is warming again: {rooms}.", "Es wird wieder warm: {rooms}."),
    "open_room": both("Open the room", "Raum öffnen"),
    # --- the problem sensor ---
    "room_failed": both(
        "the controller failed on this room: {error}",
        "die Steuerung ist in diesem Raum ausgefallen: {error}",
    ),
    "disagreeing": both(
        "{entity} kept differing from what is wanted for {hours} hours; it is only tried again "
        "from time to time",
        "{entity} weicht seit {hours} Std. vom gewünschten Wert ab; das System versucht es nur "
        "noch ab und zu",
    ),
    "status_unresponsive": both(
        "{entity} does not confirm commands", "{entity} bestätigt keine Befehle"
    ),
    "status_blocked": both("{entity} refuses commands", "{entity} lehnt Befehle ab"),
    "status_unavailable": both("{entity} is unavailable", "{entity} ist nicht erreichbar"),
    "status_missing": both("{entity} does not exist", "{entity} existiert nicht"),
    "with_error": both("{message} ({error})", "{message} ({error})"),
    "budget": both(
        "{entity} reached the limit of {limit} commands per hour; further commands wait until "
        "the hour has passed",
        "{entity} hat das Limit von {limit} Befehlen pro Stunde erreicht; weitere Befehle "
        "warten, bis die Stunde um ist",
    ),
    "field_missing": both(
        "{entity} ({field}) does not exist", "{entity} ({field}) existiert nicht"
    ),
    "silent_window": both(
        "window contact {entity} stopped reporting while open; the window pause has ended",
        "Fensterkontakt {entity} meldet seit dem Öffnen nichts mehr; die Fensterpause ist beendet",
    ),
    "setting_refused": both(
        "setting {entity} was refused: {error}",
        "die Einstellung {entity} wurde abgelehnt: {error}",
    ),
    # --- the repair notice about what keeps failing (section 11, ``failing.py``) ---
    "failing_outdoor": both("Outdoor temperature", "Außentemperatur"),
    "failing_summer": both("Summer mode", "Sommermodus"),
    "failing_guests": both("Guest mode", "Gastmodus"),
    "failing_presence": both("Presence", "Anwesenheit"),
    "failing_on_our_way": both("On our way", "Wir sind unterwegs"),
    "failing_days_off": both("Day off", "Freier Tag"),
    "failing_radiator_check": both("Radiator check", "Heizkörper-Prüfung"),
    "failing_preheat": both("Pre-heat", "Vorheizen"),
    "failing_insights": both("Insights", "Auswertung"),
    "failing_optional": both("An optional message", "Eine optionale Nachricht"),
    "failing_window_reminder": both("Window reminder", "Fenster-Erinnerung"),
    "failing_window_guess": both(
        "Window guess from a room sensor", "Fenstervermutung per Raumsensor"
    ),
    "failing_holiday": both("Holiday", "Urlaub"),
    "failing_mould": both("Mould protection", "Schimmelschutz"),
    "failing_new_phone": both("Question about a new phone", "Frage bei einem neuen Handy"),
    "failing_summer_hints": both("Summer hints", "Sommerhinweise"),
    "failing_airing": both("Airing reminder", "Lüftungs-Erinnerung"),
    "failing_dry_air": both("Dry air", "Hinweis bei trockener Luft"),
    "failing_book": both("Book of days", "Tagebuch"),
    "failing_correction": both("Room sensor correction", "Fühler-Korrektur"),
    "failing_ranges": both("The thermostats' ranges", "Die Bereiche der Thermostate"),
    "failing_display": both("What {entity} shows", "Anzeige von {entity}"),
    "failing_room": both("Room {room}", "Raum {room}"),
    "failing_other": both("Something else: {name}", "Etwas anderes: {name}"),
    # --- the repair notice about a calendar that cannot be read (section 5.4, ``unread.py``) ---
    "calendar_unread": both("{entity}, since about {since}", "{entity}, etwa seit {since} Uhr"),
    # --- the line about pollen (concept section 22.7, U18) ---
    "with_pollen": both("{text} {pollen}", "{text} {pollen}"),
    "pollen_airing": both(
        "Pollen load today: {level}. Shut the windows fully afterwards.",
        "Pollenbelastung heute: {level}. Schließe die Fenster danach ganz.",
    ),
    "pollen_evening": both("Pollen load today: {level}.", "Pollenbelastung heute: {level}."),
    "pollen_low": both("low", "gering"),
    "pollen_low_to_medium": both("low to medium", "gering bis mittel"),
    "pollen_medium": both("medium", "mittel"),
    "pollen_medium_to_high": both("medium to high", "mittel bis hoch"),
    "pollen_high": both("high", "hoch"),
}


def text(key: str, language: str = ENGLISH, /, **values: object) -> str:
    """The sentence of ``key`` in ``language``; see ``language.render``."""
    return render(TEXTS, key, language, values)


def say(key: str, /, **values: object) -> Said:
    """The sentence of ``key``, to be written where it is shown."""
    return Said(TEXTS, key, values)


def celsius(value: float) -> Said:
    """A temperature to a tenth, without a trailing zero."""
    return say("celsius", value=Num(round(value, 1) + 0.0, "g"))


def percent(value: float) -> Said:
    """A percentage as a whole number."""
    return say("percent", value=Num(round(value), "d"))


def count(unit: str, n: int) -> Said:
    """``1 minute``, ``2 hours``: ``unit`` is ``minute``, ``hour`` or ``day``."""
    return say(f"{unit}_{'one' if n == 1 else 'many'}", n=n)


def days(kind: str, n: int) -> Said:
    """``n`` days as a part of a sentence: ``kind`` is ``row``, ``cold``, ``past`` or ``warm``."""
    return say(f"{kind}_{'one' if n == 1 else 'many'}", n=n)


def day_label(label: str) -> object:
    """A day as a clock names it (its date, or its local start time), written by the language."""
    try:
        if len(label) == len("2030-01-07"):
            return Date(date.fromisoformat(label))
        return say("day_time", label=label, stamp=Stamp(datetime.fromisoformat(label)))
    except ValueError:
        return label
