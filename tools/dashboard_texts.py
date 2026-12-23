"""Every text that ``render_dashboard.py`` writes into the generated dashboards (work package 79),
as a table: per key one text per language, with named placeholders, ``{name}``, of the shape of
the integrations' ``texts.py``.

A key is a whole sentence or a complete label, never a scrap of one; singular and plural, and each
form of a sentence that depends on a state, are keys of their own. A new card brings its texts
here. The generator puts a text into the file with a helper that escapes it for its place (a plain
YAML value, a template's raw text or a string of a Jinja expression), never by hand. An owner's
name is a value of a placeholder: ``split`` cuts the text at its placeholders first, so that a
value is never read as one.

``en`` is the English text. A language that a key does not have yet (German, until step 2) is
written in English. This module imports nothing.

To add a text:
1. a key here with the whole sentence, ``_en("... {name} ...")``;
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


def _en(english: str) -> dict[str, str]:
    """One entry of the table."""
    return {ENGLISH: english}


def _both(english: str, german: str) -> dict[str, str]:
    """An entry of a card that shows both languages already."""
    return {ENGLISH: english, GERMAN: german}


TEXTS: Final[dict[str, dict[str, str]]] = {
    # --- the dashboards' and their views' titles ---
    "title_heating": _en("Heating"),
    "title_wall": _en("Wall"),
    "title_neon": _en("Neon"),
    "title_home": _en("Home"),
    "title_costs": _en("Costs"),
    "title_plan": _en("Plan"),
    "title_more": _en("More"),
    "title_maintenance": _en("Maintenance"),
    "title_insights": _en("Insights"),
    # --- lists ---
    "list_and": _en("{items} and {last}"),
    # --- a room's card ---
    "window_contact": _en("Window contact"),
    "window_contact_number": _en("Window contact {number}"),
    "humidity": _en("Humidity"),
    "warm_up_now": _en("Warm up now"),
    "warm_up_30_min": _en("30 min"),
    "warm_up_1_h": _en("1 h"),
    "warm_up_2_h": _en("2 h"),
    # --- the start view ---
    "who_is_home": _en("Who is home"),
    "home_mode": _en("Home mode"),
    "leaving_now": _en("Leaving now"),
    "back_home": _en("Back home"),
    "leaving_confirmation": _en(
        "Set the home to away? Every room heats to the away temperature until you choose Back home."
    ),
    "leaving_all_keep_one": _en(
        "Set the home to away? {names} keeps its schedule: no room heats to the away temperature."
    ),
    "leaving_all_keep_many": _en(
        "Set the home to away? {names} keep their schedule: no room heats to the away temperature."
    ),
    "leaving_some_keep_one": _en(
        "Set the home to away? Every room but {names} heats to the away temperature until you "
        "choose Back home; {names} keeps its schedule."
    ),
    "leaving_some_keep_many": _en(
        "Set the home to away? Every room but {names} heats to the away temperature until you "
        "choose Back home; {names} keep their schedule."
    ),
    "back_confirmation": _en("Set the home to auto? Every room follows its schedule again."),
    "rooms": _en("Rooms"),
    "no_rooms_start": _en(
        "No rooms are configured yet. Describe them in `cave/heating.yaml` and run\n"
        "`./cave apply`; this dashboard is generated again from that file.\n"
    ),
    "no_rooms_wall": _en(
        "No rooms yet. Describe them in `cave/heating.yaml` and run `./cave apply`."
    ),
    "lamps": _en("Lamps"),
    "cooling_room": _en("Cooling: {room}"),
    "garage_door": _en("Garage door"),
    # --- the entry to More and the views it opens ---
    "more_settings": _en("settings"),
    "more_mould_risk": _en("mould risk"),
    "more_week_plan": _en("week plan"),
    "more_garage_door": _en("garage door"),
    "more_cooling": _en("cooling"),
    "more_laundry": _en("laundry"),
    "more_parcels": _en("parcels"),
    "more_cameras": _en("cameras"),
    "more_bins": _en("bins"),
    "more_warnings": _en("weather warnings"),
    "more_temperatures": _en("temperatures"),
    "more_maintenance": _en("maintenance"),
    "more_insights": _en("insights"),
    "more_sentence": _en("{parts}."),
    "maintenance_link": _en(
        "Batteries, unavailable devices, the rooms that need attention and the thermostats' link "
        "losses."
    ),
    "insights_link": _en("The hours each room called for heat and had its windows open, per day."),
    "graph_title": _en("Temperatures, 24 hours"),
    # --- the season ---
    "season_since": _en("Since {since}."),
    "season_not_judged": _en("Not judged yet."),
    "season_changes_nothing": _en("Without a season the summer mode changes nothing."),
    "season_off_by_hand": _en(
        "**The home mode off was set by hand**: the summer mode never switches it to auto."
    ),
    "season_away": _en("**The home mode is away**: the summer mode never changes it."),
    "season_held": _en(
        "**A hand change holds**: the summer mode leaves the home mode as it is until the season "
        "changes."
    ),
    "season_nothing_held": _en("No hand change holds."),
    "season_not_available": _en("The season is not available."),
    # --- the holiday ---
    "holiday": _en("Holiday"),
    "holiday_time_on_day": _en("{time} on {day}"),
    "holiday_unknown_time": _en("an unknown time"),
    "holiday_none": _en("No holiday is set or planned."),
    "holiday_planned": _en("**Planned** from {start} to {end}."),
    "holiday_on": _en("**On holiday** until {end}."),
    "holiday_warming_presence": _en(
        "**Warming up for the return** until someone is home, at the latest until {until}."
    ),
    "holiday_warming": _en("**Warming up for the return** until {until}."),
    "holiday_warmup_from": _en("The warm-up for the return begins at {begins}."),
    "holiday_no_warmup": _en("No warm-up: the holiday temperature holds until the end."),
    "holiday_from_calendar": _en("From the calendar."),
    "holiday_from_dashboard": _en("Set on this dashboard."),
    "holiday_not_available": _en("The holiday is not available."),
    # --- the week plan ---
    "week_plan": _en("Week plan"),
    "day_monday": _en("Mon"),
    "day_tuesday": _en("Tue"),
    "day_wednesday": _en("Wed"),
    "day_thursday": _en("Thu"),
    "day_friday": _en("Fri"),
    "day_saturday": _en("Sat"),
    "day_sunday": _en("Sun"),
    "week_eco_all_day": _en("eco all day"),
    "week_not_known": _en("Not known: the schedule helper cannot be read."),
    "week_text": _en(
        "Comfort in these times, eco outside them.\n\n"
        "Change them in the room's schedule helper: [Settings → Devices & services → Helpers]"
        "(/config/helpers)."
    ),
    "week_preheat_text": _en("With pre-heat on, a room may start to warm up earlier."),
    # --- the mould guard ---
    "mould_risk": _en("Mould risk"),
    "mould_wall_humidity": _en("Humidity at the coldest wall"),
    "mould_dew_point": _en("Dew point"),
    # --- the banner and the maintenance view ---
    "needs_attention_title": _en("Needs attention"),
    "needs_attention": _en("needs attention"),
    "room_line": _en("**{room}**: {what}"),
    "banner_tap": _en("Tap here for the maintenance view."),
    "rooms_needing_attention": _en("Rooms needing attention"),
    "no_room_with_thermostat": _en("No room with a thermostat is configured yet.\n"),
    "no_rooms": _en("No rooms are configured yet.\n"),
    "problem_room": _en("**{room}**: needs attention"),
    "all_rooms_ok": _en("All rooms are ok."),
    "batteries": _en("Batteries"),
    "battery_low": _en("low"),
    "battery_ok": _en("ok"),
    "no_battery_sensors": _en("No battery sensors known to Home Assistant."),
    "unavailable_devices": _en("Unavailable devices"),
    "all_devices_available": _en("All devices are available."),
    "link_losses": _en("Thermostat link losses, 7 days"),
    # --- words of states and attributes (rule N5); an unknown one is shown as it comes ---
    "state_unknown": _en("unknown"),
    "state_unavailable": _en("unavailable"),
    "thermostat_ok": _en("ok"),
    "thermostat_pending": _en("pending"),
    "thermostat_unresponsive": _en("unresponsive"),
    "thermostat_blocked": _en("blocked"),
    "thermostat_held": _en("held"),
    "thermostat_unavailable": _en("unavailable"),
    "thermostat_missing": _en("missing"),
    # --- the garage door ---
    "garage_sight": _en(
        "Opening is for a person who sees the door: nothing but the opener's force limit stops it."
    ),
    "open_confirmation": _en("Open the garage door? Only if you see it and nothing is in its way."),
    "close_confirmation": _en(
        "Close the garage door? Only if you see it and nothing is in its way."
    ),
    "clear_confirmation": _en("Clear the problem? Only after you have looked at the door."),
    "switch_confirmation": _en(
        "Switch arrival opening? When on, the door opens by itself on arrival."
    ),
    "garage_open": _en("Open"),
    "garage_close": _en("Close"),
    "problem": _en("**Problem:**"),
    "garage_how_to_clear": _en("Look at the door, then press “Clear problem”."),
    "no_problem": _en("No problem."),
    "garage_refused": _en("**Last refused**: {why}"),
    # --- the laundry ---
    "laundry": _en("Laundry"),
    "laundry_idle": _en("idle"),
    "laundry_running": _en("running"),
    "laundry_done": _en("done"),
    "laundry_stopped": _en("stopped"),
    "laundry_not_loaded": _en("not loaded"),
    "laundry_line": _en("**{machine}**: {state}"),
    "laundry_since": _en("since {time}"),
    "laundry_minutes": _en("{minutes} min"),
    # --- the parcels ---
    "parcels": _en("Parcels"),
    "parcel_ready": _en("ready for pickup"),
    "parcel_not_delivered": _en("could not be delivered"),
    "parcel_delivered": _en("delivered"),
    "parcel_overdue": _en("overdue"),
    "parcel_on_its_way": _en("on its way"),
    "parcel_today": _en("today"),
    "parcel_tomorrow": _en("tomorrow"),
    "parcel_by_today": _en("by today"),
    "parcel_by_tomorrow": _en("by tomorrow"),
    "parcel_by_date": _en("by {date}"),
    "parcel_between": _en("{day} {start}–{end}"),  # noqa: RUF001 (a range of times)
    "parcel_until": _en("{day} by {end}"),
    "parcels_one": _en("{number} parcel"),
    "parcels_many": _en("{number} parcels"),
    "parcels_delivered_title": _en("Parcel delivered"),
    "parcels_none_next": _en("On its way"),
    "parcels_none": _en("No parcel is expected."),
    "parcels_mailbox": _en(
        "The mailbox has not been reachable for more than a day, so the list may be out of date."
    ),
    # --- the cameras ---
    "cameras": _en("Cameras"),
    "cameras_note": _en(
        "Not an alarm system: without power, internet or the camera maker's servers it sees "
        "nothing and says nothing."
    ),
    "camera_paused": _en("Camera paused"),
    # --- the remote ---
    "remote": _en("**Remote**"),
    "remote_button": _en("Button {number}"),
    "remote_line": _en("{button}: {lamp}"),
    "remote_line_press": _en("{button}, {press}: {lamp}"),
    "press_double_press": _en("double press"),
    "press_triple_press": _en("triple press"),
    "press_long_press": _en("long press"),
    "press_long_double_press": _en("long double press"),
    "press_long_triple_press": _en("long triple press"),
    "press_hold_press": _en("hold press"),
    # --- cooling ---
    "cooling_not_known": _en("Not known yet."),
    "cooling_temperature": _en("- **Deciding temperature**: {temperature}"),
    "cooling_no_temperature": _en("none"),
    "cooling_own_reading": _en("the air conditioner's own reading"),
    "cooling_cools": _en("- **The air conditioner cools**"),
    "cooling_cools_at": _en("- **The air conditioner cools** at {target} °C"),
    "cooling_cools_shows": _en("- **The air conditioner cools** (it shows {shown} °C)"),
    "cooling_cools_at_shows": _en(
        "- **The air conditioner cools** at {target} °C (it shows {shown} °C)"
    ),
    "cooling_does_not_cool": _en("- **The air conditioner does not cool**"),
    "cooling_holds": _en("- A change at the air conditioner holds until {time}"),
    "cooling_rests": _en("- The compressor rests until {time}"),
    # --- the plan ---
    "plan_missing": _en(
        "No floor plan yet. Describe it in `cave/plan.yaml` (version 2) and run `./cave apply`."
    ),
    "plan_outdated": _en(
        "**The floor plan is not shown.** `cave/plan.yaml` is version 1 (a picture with "
        "positions in percent), which this release does not draw any more. Rewrite it as version "
        '2 (the guide, "The plan view"), or move it away, and run `./cave apply`.'
    ),
    # --- costs: the form and the allocators ---
    "enter_reading": _en("Enter a reading"),
    "form_text": _en(
        "Stand at the radiator and note the allocator's **current value**: on the QUNDIS Q "
        "caloric 5.5 the number shown for two seconds without a letter before it, not the one "
        "after **MD** (the reference date) or **M** (its value), not the checksum (**c**) and not "
        "**k**. Choose the radiator, type the value, then *Record the reading*. The first reading "
        "after the reference date also needs the reference-date value, the one after **M**."
    ),
    "allocators": _en("Allocators"),
    "exchanges": _en("**Exchanges**"),
    "no_exchanges": _en("No allocator has been exchanged."),
    "exchange_line": _en("{radiator}: allocator {serial} since {day}"),
    "head_radiator": _en("Radiator"),
    "head_last_reading": _en("Last reading"),
    "head_read_on": _en("Read on"),
    "head_units_this_period": _en("Units this period"),
    "reading_held": _en(
        "- **{name}**: {value} is held as implausible: confirm or correct it above."
    ),
    "reading_reference": _en("- **{name}**: enter the reference-date value of {days}."),
    "reading_age": _en("- **{name}**: last read {days} days ago."),
    # --- costs: units and euros ---
    "units": _en("Units"),
    "units_per_month": _en("Units read per month"),
    "statistic_last_month": _en("{radiator}: units read last calendar month"),
    "units_intro": _en(
        "**{period}**, units between the readings that open the month and the next one."
    ),
    "units_intro_none": _en(
        "**No month read at both edges yet**, units between the readings that open the month and "
        "the next one."
    ),
    "flat": _en("Flat"),
    "head_room": _en("Room"),
    "head_units": _en("Units"),
    "head_share": _en("Share"),
    "head_month_before": _en("Month before"),
    "head_change": _en("Change"),
    "euros": _en("Euros"),
    "head_last_month": _en("Last month"),
    "head_this_period": _en("This period"),
    "head_previous_period": _en("Previous period"),
    "base_share_flat_only": _en("Base share, flat only"),
    "flat_last_month": _en("**Last month** for the flat:"),
    "flat_this_period": _en("**This period** for the flat:"),
    "flat_previous_period": _en("**Previous period** for the flat:"),
    "legend_billed_read": _en(
        "*Billed*: from the bill. *Read*: readings priced at the bill of their period."
    ),
    "legend_provisional": _en(
        "*Provisional*: readings priced at a price that is not their period's bill."
    ),
    "legend_rough": _en("*Rough*: spread from the advance payment."),
    "legend_not_priced": _en(
        "*Not priced*: no price, or a scale or rating factor is not known yet."
    ),
    "kind_billed": _en("billed"),
    "kind_read": _en("read"),
    "kind_provisional": _en("provisional"),
    "kind_estimated": _en("estimated"),
    "kind_rough": _en("rough"),
    "kind_unverified": _en("unverified"),
    "kind_not_priced": _en("not priced"),
    # --- costs: two weeks ---
    "two_weeks": _en("Two weeks"),
    "week_a": _en("Week A from {day}: **{units}** units."),
    "week_b": _en("Week B from {day}: **{units}** units."),
    "week_b_against_a": _en("Week B against week A: **{percent} %**."),
    "week_a_missing": _en("Missing a reading at an edge of week A: {names}."),
    "week_b_missing": _en("Missing a reading at an edge of week B: {names}."),
    "week_choose": _en(
        "Choose the first day of each week. The comparison uses the readings taken on that day "
        "and seven days later, entered with the form above."
    ),
    # --- costs: bills and the monthly information ---
    "bills": _en("Bills"),
    "no_bill": _en("No bill is entered yet."),
    "bill_line": _en("**{period}**: heating {total} €, from the readings {readings}."),
    "bill_line_difference": _en(
        "**{period}**: heating {total} €, from the readings {readings}, difference {difference} €."
    ),
    "not_known": _en("not known"),
    "allocator_line": _en("- {radiator} ({serial}): billed {billed}, read {read}"),
    "allocator_line_differs": _en(
        "- {radiator} ({serial}): billed {billed}, read {read} — differs"
    ),
    "monthly_information": _en("**Monthly information**"),
    "head_month": _en("Month"),
    "head_provider": _en("Provider"),
    "head_radiators_rated": _en("Radiators (rated)"),
    "head_difference": _en("Difference"),
    "number_of_units": _en("{number} units"),
    # --- costs: days and weeks ---
    "days_and_weeks": _en("Days and weeks"),
    "head_today": _en("Today"),
    "head_yesterday": _en("Yesterday"),
    "head_this_week": _en("This week"),
    "head_last_week": _en("Last week"),
    "flat_day_by_day": _en("**The flat, day by day:**"),
    "not_estimated": _en("Not estimated: {what}."),
    # --- costs: the calculator ---
    "calculator": _en("Calculator"),
    "calculator_text": _en(
        "**What if** the heating had been set differently over a past period? Choose the room "
        "(or all), what changes and by how much (kelvin, hours a day or days; negative is less), "
        "and the period (left empty: the last complete heating season with readings), then "
        "*Calculate*. It changes nothing in the heating."
    ),
    "calculator_cooling_text": _en(
        "For the cooling, choose *cooling target* and a cooled room (or all): +2 is cooling to "
        "two degrees warmer. It answers in kWh, coarser than for the heating, and only from 30 "
        "days of the counter compared with a meter (`cooling.verified`)."
    ),
    "change_comfort_temperature": _en("comfort temperature"),
    "change_eco_temperature": _en("eco temperature"),
    "change_away_temperature": _en("away temperature"),
    "change_comfort_hours": _en("comfort hours"),
    "change_away_days": _en("away days"),
    "change_cooling_target": _en("cooling target"),
    "unit_kelvin": _en("K"),
    "unit_hours_a_day": _en("h a day"),
    "unit_days": _en("days"),
    "calculator_all_rooms": _en("all rooms or room"),
    "calculator_one_room": _en("{room} rooms or room"),
    "calculator_period": _en("{start} to {end}"),
    "calculator_change": _en("**{change} {amount} {unit}**, {rooms}, {period}:"),
    "units_kwh": _en("kWh"),
    "units_raw": _en("raw units"),
    "units_rated": _en("rated units"),
    "calculator_result": _en("**{units}** {basis} (from {low} to {high}) against {read} read."),
    "calculator_result_percent": _en(
        "**{units}** {basis} (from {low} to {high}) against {read} read, **{percent} %** "
        "(from {low_percent} to {high_percent} %)."
    ),
    "calculator_euros": _en("In euros: **{euros} €** {kind} (from {low} to {high} €)."),
    "no_euros": _en("No euros: {why}."),
    "calculator_range": _en(
        "The range covers only the spread of the fit. What the model leaves out:"
    ),
    "calculator_no_answer_counter": _en(
        "**No answer yet**: not enough of the verified counter for this period."
    ),
    "calculator_no_answer_readings": _en("**No answer yet**: not enough readings for this period."),
    "calculator_none": _en("No calculation yet."),
    # --- costs: the cooling's and the devices' electricity ---
    "cooling_electricity": _en("Cooling electricity"),
    "cooling_per_day": _en("Cooling electricity per day (kWh)"),
    "head_this_month": _en("This month"),
    "head_this_year": _en("This year"),
    "head_last_year": _en("Last year"),
    "held_hours": _en("**Held** (not counted, see the problem): {hours}."),
    "held_hours_listed": _en("**Held** (not counted, see the problem): {hours}"),
    "electricity": _en("Electricity"),
    "measured_devices": _en("Measured devices"),
    "electricity_footer": _en(
        "*Read* from each plug's counter. Only the devices measured by a plug, dearest first this "
        "year. Left out: the basic charge of the electricity contract, and the cooling, which is "
        "counted on its own. So this is not the flat's electricity."
    ),
    # --- the insights ---
    "called_for_heat": _en("Called for heat"),
    "windows_open": _en("Windows open"),
    "last_days": _en("Last days"),
    "hours_per_day": _en("Hours per day and room"),
    "insights_text": _en(
        "These are **durations, not energy**: how much heat a radiator gave is not known.\n"
        "A room calls for heat while one of its thermostats says it heats, or, where none says\n"
        "what it does (a FRITZ! thermostat), while the room's temperature is below its target;\n"
        "a thermostat's own reading sits next to the radiator. Windows are open while a window\n"
        "contact, or a thermostat's own window detection, says so; a detection lasts as long as\n"
        "the thermostat's window mode, not as long as the window was open.\n\n"
        "\\* means that some hours of the day or week were not known.\n"
    ),
    "head_last_7_days": _en("Last 7 days"),
    "head_windows_7_days": _en("Windows, last 7 days"),
    "hours_value": _en("{hours} h"),
    "hours_not_known": _en("not known"),
    "no_source": _en("no source"),
    # --- the official weather warnings (concept section 22.6), by the message language ---
    "warnings_heading": _both("Weather warnings", "Wetterwarnungen"),
    "warnings_storm": _both("Storm", "Sturm"),
    "warnings_thunderstorm": _both("Thunderstorm", "Gewitter"),
    "warnings_rain": _both("Heavy rain", "Starkregen"),
    "warnings_ice": _both("Slippery ice", "Glatteis"),
    "warnings_frost": _both("Severe frost", "Strenger Frost"),
    "warnings_heat": _both("Heat", "Hitze"),
    "warnings_snow": _both("Snow", "Schneefall"),
    "warnings_thaw": _both("Thaw", "Tauwetter"),
    "warnings_other": _both("Weather", "Wetter"),
    "warnings_level": _both("level", "Stufe"),
    "warnings_advance": _both("advance information", "Vorabinformation"),
    "warnings_today": _both("today", "heute"),
    "warnings_tomorrow": _both("tomorrow", "morgen"),
    "warnings_to": _both("to", "bis"),
    "warnings_none": _both("No warnings.", "Keine Warnungen."),
    "warnings_none_at": _both("No warnings as of", "Keine Warnungen, Stand"),
    "warnings_since": _both(
        "No news from the weather service since",
        "Keine Nachricht vom Wetterdienst seit",
    ),
    "warnings_unknown": _both(
        "No news from the weather service yet.",
        "Noch keine Nachricht vom Wetterdienst.",
    ),
    "warnings_missing": _both(
        "Weather warnings are not set up: see Settings, Repairs.",
        "Wetterwarnungen sind nicht eingerichtet: siehe Einstellungen, Reparaturen.",
    ),
    "warnings_check": _both("Check the windows.", "Prüfe die Fenster."),
    "warnings_german": _both("From the weather service, in German", "Vom Wetterdienst"),
    "warnings_source": _both("Source: Deutscher Wetterdienst", "Quelle: Deutscher Wetterdienst"),
    # --- the wall card's chips and the TV card, by the browser's language ---
    "wall_parcel": _both("parcel", "Paket"),
    "wall_parcels": _both("parcels", "Pakete"),
    "wall_parcelDone": _both("Parcel delivered", "Paket zugestellt"),
    "wall_onWay": _both("on the way", "unterwegs"),
    "wall_today": _both("today", "heute"),
    "wall_tomorrow": _both("tomorrow", "morgen"),
    "wall_by": _both("by", "bis"),
    "wall_pickup": _both("ready for pickup", "abholbereit"),
    "wall_dhl": _both("DHL", "DHL"),
    "wall_hermes": _both("Hermes", "Hermes"),
    "wall_dpd": _both("DPD", "DPD"),
    "wall_ups": _both("UPS", "UPS"),
    "wall_amazon": _both("Amazon", "Amazon"),
    "wall_noBins": _both("No bin dates left", "Keine Abholtermine mehr"),
    "wall_storm": _both("Storm", "Sturm"),
    "wall_thunderstorm": _both("Thunderstorm", "Gewitter"),
    "wall_rain": _both("Heavy rain", "Starkregen"),
    "wall_ice": _both("Ice", "Glatteis"),
    "wall_frost": _both("Frost", "Frost"),
    "wall_heat": _both("Heat", "Hitze"),
    "wall_snow": _both("Snow", "Schnee"),
    "wall_thaw": _both("Thaw", "Tauwetter"),
    "wall_other": _both("Weather", "Wetter"),
    "wall_level": _both("level", "Stufe"),
    "wall_advance": _both("advance", "Vorabinfo"),
    "wall_stale": _both("No weather news", "Keine Wetterdaten"),
    "wall_checkWindows": _both("Check the windows", "Fenster prüfen"),
    "wall_tvOn": _both("On", "An"),
    "wall_tvOff": _both("Off", "Aus"),
    "wall_tvLost": _both(
        "Not reachable. Switch it on with its own remote control.",
        "Nicht erreichbar. Schalte ihn mit seiner eigenen Fernbedienung ein.",
    ),
    "wall_tvDown": _both("Quieter", "Leiser"),
    "wall_tvPlay": _both("Play", "Abspielen"),
    "wall_tvPause": _both("Pause", "Pause"),
    "wall_tvUp": _both("Louder", "Lauter"),
    "wall_tvStop": _both("Switch off", "Ausschalten"),
    "wall_tvFailed": _both("That did not work", "Hat nicht geklappt"),
    # --- the TV (concept section 23), by the message language ---
    "tv_on": _both("On", "An"),
    "tv_off": _both("Off", "Aus"),
    "tv_unreachable": _both(
        "Not reachable. Switch it on with its own remote control.",
        "Nicht erreichbar. Schalte ihn mit seiner eigenen Fernbedienung ein.",
    ),
    "tv_switch_off": _both("Switch off", "Ausschalten"),
}


def text(key: str, language: str) -> str:
    """The text of ``key`` in ``language``, English where the key does not have it."""
    entry = TEXTS[key]
    return entry.get(language, entry[ENGLISH])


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
