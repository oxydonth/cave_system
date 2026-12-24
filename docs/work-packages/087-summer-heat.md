# WP87 — Summer heat

**State:** built (#275). Planned on 23 December 2026. No hurry: it is useful from about May. One pull request.

**Depends on:** 71, 73, 76; 25 and 83 taken into account

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, who asks of every sentence what happens to it when a reading is missing, old or taken in the sun. **Why this level:** Few rules, but each compares two readings of which one may be old or in the sun, beside a cooling unit, a window reminder and an airing reminder that must not say the opposite; and the guard's wall is wrong for a basement in summer

**Waits for:** work packages 71 (the pattern: one module and one entry in the list of features), 73 (the messages' language) and 76 (`sensor.cave_open_windows`). It takes account of the cooling (25) and the weather warnings (83) where a home has them, and needs neither.

**Goal.** On warm days two hints: in the evening "open the windows" once it is cooler outside than in the warm rooms, in the morning "close them" once it gets warmer outside than inside. And for a cool basement a warning when airing would bring damp in.

**Background, read in the code**

- `cave_heating` has the outdoor temperature and humidity (concept section 5.7), each room's sensors with their age (`fresh_reading`, `sensor_last_report`), who is home, and the days' measured means (S1): `DayMeans` in `summer.py` holds only the running day, and the completed days are in `SummerMode.days`, filled without a `summer:` block too (`record`). The dew point is `dew_point` in `mould.py`, the outdoor one `outdoor_dew_point` in `airing.py`; both are imported, not copied.
- **The guard's surface temperature is wrong for a basement in summer.** M4 puts the wall between the room's and the outdoor temperature, so on a hot day it makes it *warmer* than the room. A basement's walls take the ground's temperature and are colder. This package therefore has its own assumption (E9) and does not use the guard's surface. The guard is not changed here; that it may call a damp basement harmless in summer is worth an issue of its own.

**Deliverables**

- **A pure module** `summer_hints.py` and its feature in the controller's list.
- **The configuration,** an optional block `summer_hints:` in `heating.yaml`, which needs `outdoor_temperature`: `room_from` (25.0 °C), `cooler_by` (2.0 K), `day_from` (18.0 °C), `evening` (`"18:00-22:30"`), `morning` (`"06:30-12:00"`), `weather` (none: a second source, E5; the validator refuses one equal to `outdoor_temperature`), `wall_below` (2.0 K, from 0 to 6, E9), `recipients` (as the airing reminder's). And per room, also in `watched_rooms`, `damp_in_summer: true`, which needs both room sensors and `outdoor_humidity`.
- **The entities:** `switch.cave_summer_hints` (on at first; it governs messages only) with the attribute `last`, what each hint found, as the airing reminder's switch has it; and per marked room `binary_sensor.cave_<room>_airing_damp`, on while airing would bring damp in, unavailable while a reading is missing.
- **The dashboard:** the switch beside the other reminders on "More"; on a marked room's page and tile "Airing brings damp in now" or "Airing does no harm now", or that it is not known.
- **The documents:** concept sections 5.1, 5.2 (contracts), 6 and a new subsection at the end of 5; rules A6 and A8 in 5.14 (E7); one sentence in 14.4 (E6); the READMEs, the page of all messages, `docs/dashboard-and-notifications.md` with where to hang the outdoor sensor.

**Rules: the two hints**

- **E1 Which rooms.** Every room of `rooms` and `watched_rooms` with a `temperature_sensor`, but for those marked `damp_in_summer`. A thermostat's own reading is never used.
- **E2 Warm days** are told by what was measured, not by the calendar: the last completed day has a valid mean (S1) of at least `day_from`. Without a valid mean of yesterday there is no hint that day. So the first warm day of a spell has none; that is accepted.
- **E3 The evening hint** is due within `evening` when it is at least `cooler_by` cooler outside than in a room that is at `room_from` or above. It names those rooms, warmest first, at most five and the number of the others, without those where a contact says the window is open: "It is cooler outside (21.5 °C) than in Room A (26.4 °C) and Room B (25.2 °C). Open the windows to let the warmth out." Cooler only after 22:30, nothing is sent: no message at night.
- **E4 The morning hint.** Concerned are the rooms of `sensor.cave_open_windows`, and those named the evening before whose window no source watches, in both cases only rooms of E1 at 22 °C or above; below that the warmth is welcome. The hint is due within `morning` when it is warmer outside than in the coolest of these. None concerned, no hint. "It is now warmer outside (24.6 °C) than in Room A (24.1 °C). Close the windows: Room A. Perhaps still open: Room B." An open window is stated only from a contact; a guess, a detection and a room without a source are "perhaps".
- **E5 A sensor in the sun reads high,** by several kelvin. Three things are done:
  - the guide says where it belongs (north side, shade, free air) and how a sunny hour shows in its graph;
  - with `weather` set, such as `weather.cave_outdoor`, the hint to open needs *both* sources to be cooler, and the hint to close *both* to be warmer. So sun on the sensor can delay a hint but not cause a wrong one. If one of the two has no fresh value, the other decides alone. Where only the sensor decides, the text says what the outdoor sensor reads, not how warm it is;
  - the comparison must hold for 15 minutes without a break, which keeps a short gleam out.

  The dew point (E8) hardly suffers: temperature and humidity are measured in the same warmed air.
- **E6 When it stays silent.** The hint to open is not sent while a cooling unit cools or did in the last 30 minutes (`hvac_action` of `climate.cave_cooling_<room>`), for any room, since the cooled air would leave; while an official warning of storm, thunderstorm or rain holds or begins before 07:00 (`sensor.cave_weather_warnings`, if it exists); and while the window reminder would soon ask to close again (W5: below `colder_than` with the home mode not `off`). The morning hint leaves out a room whose unit cools, because its hose or line can keep the window ajar. A unit or a warning that is unavailable holds nothing back. No decision about heat depends on these states.
- **E7 Beside the airing reminder.** Once the morning hint was sent, the airing reminder no longer judges that day (its `last` says `warm_outside`, a new value in concept section 5.2 and in rule A6 of section 5.14). If "Airing" was sent first, the morning hint waits until an hour after it. The airing reminder also keeps the moment of its message in the state file.

**Rules: the basement**

- **E8 Airing brings damp in** while the outdoor dew point is at least 1.0 K above the room's dew point (the air outside holds more water) or at or above the assumed temperature of the coldest wall (water would settle on it). It ends when the outdoor dew point is at least 1.0 K below both limits. Between the limits the last state holds; with none stored it is on.
- **E9 The coldest wall is assumed** `wall_below` colder than the room's air. Nothing measures it: a message that rests on it says that water would "probably" settle on the walls.
- **E10 When it tells.** The system cannot know that somebody is about to air. So it tells
  - at the change to damp, between 07:00 and 21:00, at most once in 7 days: "Better not air the basement for now: the air outside is damper (dew point 17.2 °C) than the air in it (13.1 °C). The dashboard shows when airing does no harm again." Where only the assumed wall decides (E8), the message says instead that water would probably settle on the walls, and does not call the air outside damper.
  - when the room's window is open while it is damp, once a day, stated or as "perhaps" by its source as in E4;
  - nothing when it ends. The dashboard shows it.

  A change at night is told at 07:00 if it still holds. The second message keeps the same hours. Both share E15's id.

**Rules: for all three**

- **E11 At most one message of each kind a day, by the local date.** There are four kinds: the evening hint, the morning hint, and for each marked room the change to damp and the open window. If both of a room's are due at once, only the one about the open window is sent, and it counts as both.
- **E12 Fresh readings only.** For the two hints and the outdoor readings a reading counts while its sensor was heard from in the last 90 minutes, less than `sensor_stale` and `outdoor_stale` allow. For the marked rooms' own sensors `sensor_stale` applies (`fresh_reading`). A room without a fresh reading is not named, and no text says "all rooms" or "everywhere". Without a fresh outdoor temperature from the sensor or from `weather` nothing is sent; the basement uses the sensor only. Without the outdoor humidity nothing about damp is sent. Missing readings are no message of their own.
- **E13 Somebody is home,** by the airing reminder's test (A1). Otherwise a hint waits for the first arrival within its hours and is judged anew then. A holiday sends nothing.
- **E14 A restart sends nothing by itself.** The state file keeps the switch, the date of each kind's last message (for damp, of each room), the rooms of the last evening hint and the damp state. The date is stored before the message is sent. The 15 minutes of E5 begin anew. The diagnostics leave out this package's `last` and dates, as rule A9 of concept section 5.14 does for the airing reminder.
- **E15 It only tells.** Ids `cave_heating_summer_windows` for both hints, so the later one replaces the earlier, and `cave_heating_damp_<room id>`. None of them goes to the TV (F14 of work package 82). Nothing that heats, cools or switches changes. The evening hint, unless the morning hint has replaced it, is removed from interface and phone when it is warmer outside than in the rooms it named, at the latest at the end of `morning`. On the phone that is `script.cave_notify_clear`, once for each recipient with the field `notify_service` of work package 83. If work package 83 is not merged yet, this package adds that field as 83 describes it.
- **E16 One advice.** While `binary_sensor.cave_<room>_airing_damp` is on, "Mould risk" and "High humidity" for that room say "Do not air it now: airing would probably bring damp in." in place of the advice to air. The rest of the message stays, such as the advice to warm the room. This holds with `switch.cave_summer_hints` off too. Levels and limits do not change. A guarded room without the mark gets the same sentence in "Mould risk" while `outdoor_humidity` is configured and the outdoor dew point is at or above the room's (A4's two values), since airing dries nothing then; without the two values the message is as before.

**Decided in this plan: the forecast does not decide.** A room that is warm now is worth airing whatever tomorrow brings; a forecast could save one needless hint before a cold front, and S10 reads it only where `outdoor_temperature` is a `weather` entity, not a sensor.

**Acceptance**

- A simulated week with invented figures: a cool day, five hot ones, a cold front. The hints come on the evenings and mornings worked out by hand and on no other, and in a week of winter with one overheated room there is none.
- Each limit just below, at and above; a comparison that breaks after 14 minutes; an evening that cools only at 22:45.
- An outdoor sensor 8 K too high from 07:00 to 10:00: with `weather` no wrong hint, without it the hint comes and its text names the reading. Either source missing.
- A unit that cools, one that stopped 29 and 31 minutes ago, one unavailable, none configured. Each case of E6 and E7.
- Every source of an open window, and none, gives its sentence in both languages; nothing says "open" of a room without a contact that says so.
- The basement: the dew points against the guard's table; both limits of E8 and the way back; a dry hot day; a missing humidity on either side gives "not known" and no message. At 17 °C inside and 30 °C outside the wall is not taken as warmer than the room.
- The "Mould risk" and "High humidity" messages of a marked room give the one sentence of E16 (air briefly, but only while the dashboard shows that airing does no harm) in both languages, whether its sensor is on, off or unavailable, so no two messages of the room can advise the opposite; levels and limits are the same in all three. A guarded room without the mark, on a humid summer day (19 °C and 81 % inside, 28 °C and 60 % outside), gets its sentence of E16, and on a cold day the advice to air.
- Somebody home ten minutes later; a holiday; a restart before, during and after each hint; the days of the clock change: at most one message of each kind a day. A sensor silent for 91 minutes takes its room out.
- A home without the block has no entity, no text and unchanged golden files. `make check`, the pipeline and the server rehearsal are green.

**Paths:**
- **Own:** `summer_hints.py` in `custom_components/cave_heating/` and its tests.
- **Shared:** there `builtin_features.py`, `runtime.py` (the list), `schema.py`, `switch.py`, `binary_sensor.py`, `airing.py` (E7), `mould.py` (E16), `diagnostics.py`, `texts.py`, `translations/` and the README, with their tests; `homeassistant/packages/cave_notifications.yaml` (E16) with its tests; `tools/render_dashboard.py`, its table of texts and golden files; `docs/concept.md`, `docs/messages.md`, `docs/dashboard-and-notifications.md`, this file.

**Open questions for the owner**

1. From which room temperature is a room too warm? *Default: 25 °C, and 2 K cooler outside.*
2. How late may the evening hint come? *Default: until 22:30; on an evening that cools later there is none.*
3. Is a message at the change to damp wanted, or only the dashboard and the warning at an open window? *Default: the message, at most once a week.*
4. While the unit cools and it is cooler outside: silent, or "switch it off and open the windows"? *Decided: the second (work package 98).*
