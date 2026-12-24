"""What cave_dwd says (concept section 22.4, rule U8), in both languages. No place is in any."""

from __future__ import annotations

from typing import Final

from .language import ENGLISH, Said, both, render

TEXTS: Final = {
    "title": both("Weather warning", "Wetterwarnung"),
    "test_title": both("Test: weather warning", "Test: Wetterwarnung"),
    "message": both("{kind}, {level}, {when}. {hint}", "{kind}, {level}, {when}. {hint}"),
    "message_from": both(
        "{kind}, {level}, {when}, {level} from {since}. {hint}",
        "{kind}, {level}, {when}, {level} ab {since}. {hint}",
    ),
    "kind_storm": both("Storm", "Sturm"),
    "kind_thunderstorm": both("Thunderstorm", "Gewitter"),
    "kind_rain": both("Heavy rain", "Starkregen"),
    "kind_ice": both("Slippery ice", "Glatteis"),
    "kind_frost": both("Severe frost", "Strenger Frost"),
    "kind_heat": both("Heat", "Hitze"),
    "kind_snow": both("Snow", "Schneefall"),
    "kind_thaw": both("Thaw", "Tauwetter"),
    "kind_other": both("Weather", "Wetter"),
    "level_advance": both("advance information", "Vorabinformation"),
    "level_1": both("weather warning", "Wetterwarnung"),
    "level_2": both("marked weather", "markantes Wetter"),
    "level_3": both("severe weather", "Unwetter"),
    "level_4": both("extreme weather", "extremes Unwetter"),
    "today": both("today", "heute"),
    "tomorrow": both("tomorrow", "morgen"),
    "weekday_0": both("Monday", "Montag"),
    "weekday_1": both("Tuesday", "Dienstag"),
    "weekday_2": both("Wednesday", "Mittwoch"),
    "weekday_3": both("Thursday", "Donnerstag"),
    "weekday_4": both("Friday", "Freitag"),
    "weekday_5": both("Saturday", "Samstag"),
    "weekday_6": both("Sunday", "Sonntag"),
    "time": both("{time}", "{time} Uhr"),
    "moment": both("{day} {time}", "{day} {time} Uhr"),
    "same_day": both("{day} {start} to {end}", "{day} {start} bis {end} Uhr"),
    "over_days": both("{first} to {last}", "{first} bis {last}"),
    "and": both(" and ", " und "),
    "close_one": both("Close the window in {names}.", "Schließe das Fenster: {names}."),
    "close_many": both("Close the windows in {names}.", "Schließe die Fenster: {names}."),
    "maybe_one": both(
        "A window in {names} may be open.", "Vielleicht ist ein Fenster offen: {names}."
    ),
    "maybe_many": both(
        "Windows in {names} may be open.", "Vielleicht sind Fenster offen: {names}."
    ),
    "none_known": both("No open window is known.", "Es ist kein offenes Fenster bekannt."),
    "check_windows": both("Check the windows.", "Prüfe die Fenster."),
    "hint_ice": both(
        "Paths and roads can be slippery: allow more time.",
        "Wege und Straßen können glatt sein: plane mehr Zeit ein.",
    ),
    "hint_frost": both(
        "Protect outdoor water pipes and plants.",
        "Schütze Wasserleitungen und Pflanzen draußen.",
    ),
    "hint_heat": both(
        "Keep windows and blinds shut by day.",
        "Halte Fenster und Rollläden tagsüber geschlossen.",
    ),
    "hint_snow": both("Allow more time on the way.", "Plane unterwegs mehr Zeit ein."),
    "hint_thaw": both(
        "Water can stand: look at drains and the cellar.",
        "Wasser kann stehen: sieh nach Abflüssen und Keller.",
    ),
    "hint_other": both("See the dashboard.", "Sieh ins Dashboard."),
    # --- the pollen forecast (concept section 22.7); no kind is named (U21) ---
    "pollen_title": both("Pollen", "Pollen"),
    "pollen_test_title": both("Test: pollen", "Test: Pollen"),
    "pollen_message": both(
        "Pollen load today: {level}. The dashboard shows which kinds.",
        "Pollenbelastung heute: {level}. Welche Arten, zeigt das Dashboard.",
    ),
    # A high day starts at level 1 at the lowest; the keys are twice the level.
    "pollen_level_2": both("low", "gering"),
    "pollen_level_3": both("low to medium", "gering bis mittel"),
    "pollen_level_4": both("medium", "mittel"),
    "pollen_level_5": both("medium to high", "mittel bis hoch"),
    "pollen_level_6": both("high", "hoch"),
}


def text(key: str, language: str = ENGLISH, /, **values: object) -> str:
    """The sentence of ``key`` in ``language``; see ``language.render``."""
    return render(TEXTS, key, language, values)


def say(key: str, /, **values: object) -> Said:
    """The sentence of ``key``, to be written where it is shown."""
    return Said(TEXTS, key, values)
