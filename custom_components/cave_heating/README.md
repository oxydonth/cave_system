# cave_heating

Per-room heating control for Home Assistant: one thermostat entity per room on top of the
radiator thermostats, schedules, window pause, away setback and boost. The design is in
[concept section 5](../../docs/concept.md#5-heating-logic-cave_heating); this page is the reference
for the file, the validator, the entities and the services.

## Setting it up

`configuration.yaml` contains only an empty entry:

```yaml
cave_heating:
```

On the first start the integration creates its config entry by itself. Adding it from the UI ends
with a message saying it is configured through the file.

The home is described in `cave/heating.yaml` in Home Assistant's configuration directory and
applied with `./cave apply`, which validates it and stores the **applied copy**
`cave/.applied/heating.yaml`. The integration reads only the applied copy: at start-up and on
`cave_heating.reload`. A missing or invalid applied copy at start-up means no rooms and a repair
notice; an invalid one on reload leaves the running configuration in effect, raises a repair
notice, and makes the service call fail with the problems in its message. Neither ever keeps Home
Assistant from starting.

## The file

```yaml
version: 1                      # required; the format of the file
presence:                       # optional; one entity or a list
  - device_tracker.max_phone
away_delay: "00:30:00"
heat_while_away: "17:00-22:00"   # optional; an empty home keeps its schedule then
away_temperature: 16.0
defaults:                       # for every room unless the room sets its own
  comfort_temperature: 21.0
  eco_temperature: 17.5
  boost_temperature: 25.0
  boost_duration: "00:30:00"
  override_max: "06:00:00"
  window_open_delay: "00:01:00"
  window_close_delay: "00:02:00"
rooms:
  - id: living_room             # required; lower-case letters, digits, single underscores; not outdoor or home_outdoor
    name: Wohnzimmer            # required; the device name and the Home Assistant area
    trvs:                       # required; at least one
      - entity: climate.wohnzimmer_heizung
        external_temperature: number.wohnzimmer_heizung_external_temperature_input
        settings:
          select.wohnzimmer_heizung_temperature_sensor_select: external
          switch.wohnzimmer_heizung_open_window: "off"
        slow: false
    temperature_sensor: sensor.wohnzimmer_temperature
    humidity_sensor: sensor.wohnzimmer_humidity
    windows: [binary_sensor.wohnzimmer_fenster]
    schedule: schedule.living_room_heating
  - id: bathroom
    name: Bad
    trvs:
      - entity: climate.bad_heizung
    window_detection: [binary_sensor.bad_heizung_open_window_detected]  # needs insights, preheat or window_reminder
    window_reminder: true       # optional; false leaves the room out of the window reminder
  - id: bedroom
    name: Schlafzimmer
    trvs:
      - entity: climate.schlafzimmer_heizung
    schedule: schedule.bedroom_heating
    preheat: false              # optional; this room takes no part in the pre-heat
    mould: false                # optional; this room takes no part in the mould guard
  - id: study
    name: Arbeitszimmer
    trvs:
      - entity: climate.arbeitszimmer_heizung   # a FRITZ!Smart Thermo 302
    temperature_sensor: sensor.arbeitszimmer_temperature   # a Bluetooth thermometer
    sensor_correction: true     # optional; see "The room-sensor correction" below
    full_warmup: true           # optional; warmed up at full power, see there
  - id: guest_room
    name: Gästezimmer
    trvs:
      - entity: climate.gaestezimmer_heizung
    schedule: input_boolean.guest_mode   # on while guests stay
    follows_away: false         # optional; keeps its schedule while away and on holiday
outdoor_temperature: sensor.balcony_temperature   # optional; see "The outdoor temperature" below
summer: {}                      # optional, needs outdoor_temperature; {} takes every default
insights: {}                    # optional; see "The heating insights" below
preheat: {}                     # optional; see "The learning pre-heat" below
window_reminder: {}             # optional; see "The window-open reminder" below
holiday: {}                     # optional; see "Holiday mode" below
mould: {}                       # optional; see "The mould guard" below
outdoor_humidity: sensor.balcony_humidity   # optional, the same place as the temperature; see "The airing reminder"
airing_reminder: {}             # optional, needs outdoor_humidity and mould; see "The airing reminder"
summer_hints: {}                # optional, needs outdoor_temperature; see "The summer hints"
dry_air: {}                     # optional, needs outdoor_temperature and mould; see "The Dry air hint"
leaving_note: {}                # optional, needs presence; see "The note of what is open or on"
days_off:                       # optional; see "Public holidays and days off"
  public_holidays: calendar.public_holidays
timing: {}                      # optional; see below
```

| Key | Default | Meaning |
|---|---|---|
| `version` | — | Format of the file. Every earlier version stays accepted and is converted on load. |
| `presence` | none | Someone is home if any says so: a zone with a count above zero, a person or device tracker `home`, anything else `on`. An entity that becomes unavailable keeps its last reading for `presence_unavailable_grace`, then counts as home; one never heard from counts as home at once. |
| `away_delay` | `00:30:00` | How long presence must report nobody home before the home is away. |
| `heat_while_away` | none | `"HH:MM-HH:MM"`, local time: the hours in which a room that is away by presence follows its schedule, so that it is warm before the building's boiler rests for the night. Only for an absence that began less than 24 hours before them; not with the home mode `away` nor during a holiday. Needs `presence`. |
| `away_temperature` | 16.0 | First value of `number.cave_away_temperature`; afterwards the UI value wins. |
| `comfort_temperature`, `eco_temperature` | 21.0, 17.5 | First values of the room's two numbers; afterwards the UI values win. A differing file value is logged on load. |
| `boost_temperature`, `boost_duration` | 25.0, `00:30:00` | The preset `boost` and the default of `cave_heating.boost`. |
| `override_max` | `06:00:00` | An override ends at the latest after this long. |
| `window_open_delay`, `window_close_delay` | `00:01:00`, `00:02:00` | The window pause starts when a contact has been open this long, and ends when all have been closed this long. |
| `trvs[].entity` | — | The thermostat's `climate` entity. A thermostat belongs to one room. |
| `trvs[].external_temperature` | none | A `number` or `input_number` the room sensor's reading is written to. |
| `trvs[].settings` | none | Device settings (`select`, `switch`, `number` entities and the value each should have), written when the file is loaded, when the thermostat returns from being unavailable, and `confirm_timeout` after the temperature feed starts again; never watched in between. |
| `trvs[].slow` | `true` for the FRITZ!Box integration, else `false` | Slow thermostats get `confirm_timeout_slow`. |
| `temperature_sensor`, `humidity_sensor` | none | Without a fresh room sensor (see `sensor_stale`) the room shows the average of its thermostats' readings and the feed stops. `temperature_sensor` may not be a room's `sensor.cave_<room>_temperature` (below), the room's own or another's of the file: it would read its own reading back. |
| `windows` | none | Window contacts (`binary_sensor` or `input_boolean`), one entity or a list. |
| `window_detection` | none | Needs `insights`, `preheat` or `window_reminder`. Entities (`binary_sensor` or `input_boolean`), one or a list, that are `on` while a window is open and that the insights count as windows open, the pre-heat as a window open in a warm-up, and the window reminder reads with `detection: true` in a room without `windows`, but that pause nothing: a FRITZ! thermostat's "Open window detected" sensor, which must not go under `windows` (`docs/pairing.md`). An entity is under `windows` or here, not both. |
| `schedule` | none | A `schedule` (or `input_boolean`, `binary_sensor`); on means comfort, off means eco. Without one the room is at comfort. |
| `follows_away` | `true` | `false` keeps the room on its own schedule while the home is away (by presence or by the home mode `away`) and during a holiday and its warm-up: it is never at the away or holiday temperature nor in the warm-up, is pre-heated as with someone home, and an override set in it while away ends at its next schedule change, and switching the home mode to `away` by hand ends no boost or override in it. For a guest room at eco all the time and at comfort while a guest switch (its `schedule`, an `input_boolean`) is on, also while the owners are away or on holiday. Only `true` or `false`. Summer, the room switched off, the window pause, a boost or an override, the mould guard and the sensor correction still apply; switching the home mode to `off` by hand still ends its boost or override. |
| `guest_mode` (of a room) | `true` | `false` marks a room a guest does not use: once everybody listed under `presence` has been gone for `away_delay`, it is at the away temperature although [guest mode](#guest-mode) keeps the home as it is, and it follows its schedule again when one of them is back. Needs the block `guest_mode` and `presence`; not together with `follows_away: false`. |
| `outdoor_temperature` | none | A `weather` entity (its attribute `temperature`) or a `sensor` in °C or °F: the outdoor temperature. At home `weather.cave_outdoor`, which `cave bootstrap` sets up from `CAVE_WEATHER_LOCATION`. It never changes a room's target. |
| `summer` | none | The automatic summer mode (below); needs `outdoor_temperature`. Its keys: |
| `summer.summer_from` | 16.0 | Summer begins after `summer_days` valid days in a row whose mean is at or above this, in °C (-30 to 40). |
| `summer.summer_days` | 3 | A whole number from 1 to 7 (the notification names the days, from the last seven kept). |
| `summer.heating_below` | 14.0 | The heating season begins after `heating_days` valid days in a row whose mean is below this; lower than `summer_from`. |
| `summer.heating_days` | 2 | A whole number from 1 to 7, as `summer_days`. |
| `summer.min_coverage` | 0.75 | The share of a day (0.5 to 1) that must have a value for the day to count. |
| `summer.missing_days` | 3 | Missing days in a row after which the season is `unknown`; a whole number of at least 1. |
| `summer.forecast_days` | 2 | How many days of the forecast may end summer early (below): 0, 1 or 2; 0 uses no forecast. 2 is today and tomorrow, 1 today only. Needs a `weather` entity with an hourly forecast as `outdoor_temperature`, such as Met.no's; with a sensor, or with a shortened `summer_day`, it does nothing. |
| `insights` | none | The heating insights (below): per room and day the hours it called for heat and had its windows open, and a weekly summary. Without it none of their entities, view or notification exists. Its keys: |
| `insights.summary` | `true` | Whether the weekly summary is sent. |
| `insights.summary_time` | `"08:00"` | When on Monday the summary of the week before is sent, local time, `"HH:MM"` in quotes. |
| `preheat` | none | The learning pre-heat (below): each room learns how long it takes to warm up and starts that much before its comfort period. Without it none of its entities, recording or notifications exists, and what was stored of it is forgotten. Its keys: |
| `preheat.max_lead` | `02:00:00` | The earliest a pre-heat starts before the comfort start; from 15 minutes to 4 hours. |
| `preheat.dead_time` | `00:15:00` | The minutes every warm-up loses before the room's temperature moves (the radio, the valve, the hot water reaching the radiator); up to 1 hour. The same for every room, not learnt. |
| `preheat.margin` | `00:10:00` | Added to every lead; up to 1 hour. |
| `preheat.min_rise` | 1.0 | The kelvin a room must be below its reach threshold for a warm-up to count (0.5 to 5); 0.5 K more on the thermostats' reading, which comes in steps of 0.5 K. |
| `preheat.min_samples` | 8 | Warm-ups a room needs before it is pre-heated; a whole number from 3 to 30. |
| `preheat.heat_hours` | none | Only when the building's boiler heats at known hours: `"HH:MM-HH:MM"` in quotes, local time, the start before the end, such as `"05:00-23:00"`. No pre-heat starts outside them and a warm-up that begins outside them is not learnt from. Without it the pre-heat learns the boiler's night itself (below), which is what the owner's home does. |
| `rooms[].preheat` | none | Needs `preheat`. `false` leaves the room out. Unset, a room whose `schedule` is a `schedule` entity takes part and is pre-heated once it has a `temperature_sensor`; one without a room sensor learns and shows, and is pre-heated only with `true`. `true` needs a `schedule` entity. |
| `window_reminder` | none | The window-open reminder (below): a notification when a window stays open while it is cold. Without it neither its switch nor any reminder exists, and the notification package's "Window left open" is as before. `{}` takes every default. Its keys: |
| `window_reminder.delay` | `"00:20:00"` | The first reminder comes this long after the window was opened; 10 seconds to 4 hours. |
| `window_reminder.repeat_every` | `"00:30:00"` | Each next reminder this long after the last one sent; 10 seconds to 4 hours. |
| `window_reminder.repeats` | 2 | Reminders after the first, so at most 1 + `repeats` for one opening; a whole number from 0 to 5. |
| `window_reminder.colder_than` | 15.0 | Reminders only while `sensor.cave_outdoor_temperature` is below this, in °C (-30 to 40), or has no value, or `outdoor_temperature` is not configured. |
| `window_reminder.detection` | `false` | `true`: a room without `windows` is reminded, once, from its `window_detection`. |
| `window_reminder.on_leaving` | `true` | One message when the home becomes away while a window is open. |
| `window_reminder.other_rooms` | none | Rooms without a thermostat that get reminders and nothing else, each with `id` (as a room's, distinct from every room's and from each other's), `name` (for the messages) and `windows` (one entity or a list of `binary_sensor` or `input_boolean` entities named nowhere else in the file). |
| `window_reminder.guess` | `false` | `true`: a room with a `temperature_sensor` and a `humidity_sensor` and no contact, a heated or a watched one, gets one notification when its air becomes drier as with a window open, removed when it turns up again ("The window guessed from the room sensor" below). |
| `window_reminder.guess_fall` | 1.1 | Only with `guess: true`: how far, in K, the room's dew point must fall below its highest within `guess_within` before an opening is guessed; 0.3 to 5.0. |
| `window_reminder.guess_within` | `"01:30:00"` | Only with `guess: true`: how far back the highest dew point is looked for; 10 minutes to 4 hours. |
| `window_reminder.guess_baseline` | `"02:00:00"` | Only with `guess: true`: after a rise (a shower, a hood's exhaust), how far before the highest dew point the room's level before the rise is looked for; 10 minutes to 4 hours. |
| `window_reminder.guess_below` | 0.3 | Only with `guess: true`: how far, in K, the dew point must be below that level for a fall to count as a window's and not a door's; 0.1 to 3.0. |
| `window_reminder.guess_deep` | 2.5 | Only with `guess: true`: a fall of this many K from the highest counts as a window's whatever the level before; 1.0 to 10.0. |
| `window_reminder.guess_shared` | none | Only with `guess: true`: groups of rooms that share their air, such as two rooms joined by an open passage: a list of lists of at least two room ids of `rooms` or `watched_rooms` (an id once, in one group only), such as `[[kitchen, dining_room]]`. While one room of a group has a notification of the guess, and for `guess_shared_hold` after it ended, a guess beginning in another room of the group waits instead of notifying, and is told then only if its window is still open. The notification names the group's other rooms. |
| `window_reminder.guess_shared_hold` | `"00:20:00"` | Only with `guess_shared`: how long after a notified opening ended the group's other rooms are still held; 1 minute to 2 hours. |
| `window_reminder.guess_recover` | 0.3 | Only with `guess: true`: how far, in K, the dew point must rise above its lowest since the guess began before the window counts as closed; 0.1 to 3.0. |
| `rooms[].window_reminder` | `true` | Only with the block. `false` leaves the room out of the reminder and the guess. |
| `watched_rooms[].window_reminder` | `true` | Only with the block. `false` leaves the watched room out of the guess, as a room without a window, such as a hallway. |
| `holiday` | none | Holiday mode (below): a holiday set on the dashboard or in a calendar holds every room low, and warms every room high before its end. Without it none of its entities exists, and every room does what it did before. `{}` takes every default. Its keys: |
| `holiday.calendar` | none | A `calendar` entity whose events are holidays. Needs `title`. |
| `holiday.title` | none | Required with `calendar`, not allowed without it: a text an event's title must contain, case ignored, to be a holiday, so that not every event of the calendar is one. |
| `holiday.wait_after_end` | `"02:00:00"` | How long after a holiday's end its warm-up waits for someone to come home; 0 to 24 hours. |
| `mould` | none | The mould guard (below): per room with a `temperature_sensor` and a `humidity_sensor`, the risk of mould on the coldest spot of its outer walls, a notification when it stays high, and, while its switch is on, a protection temperature the room is not set back below. Without it none of its entities exists, nothing is stored and the notification package's "High humidity" is as before. `{}` takes every default. Its keys: |
| `mould.surface_factor` | 0.70 | The temperature factor f_Rsi of the room's coldest wall: how far its surface is from the outdoor temperature towards the room's, 0.3 to 0.95. 0.70 is DIN 4108-2's minimum; lower it for a home with colder corners. |
| `mould.high_for` | `"02:00:00"` | How long a room's risk must stay high before it is told; 10 seconds to 24 hours. Keeps a shower's or a meal's humidity out. |
| `outdoor_humidity` | none | A `sensor` in %, beside `outdoor_temperature` and refused without it, since a dew point needs both: the outdoor humidity the airing reminder reads (below, "The airing reminder"). A value not above 0 or above 100, or unavailable, unknown or older than `timing.sensor_stale`, is no reading. Nothing else reads it. It must be measured at the same place as `outdoor_temperature`, best by one device (below). |
| `airing_reminder` | none | The airing reminder (below): once each morning, when someone is home and the outdoor air is drier than the rooms', one notification names the rooms whose walls are dampest. Needs `outdoor_humidity` and `mould`. Without it none of its entity exists, nothing is stored and no message is sent. `{}` takes every default. Its keys: |
| `airing_reminder.time` | `"08:00"` | When the morning is judged, `"HH:MM"` in local time. |
| `airing_reminder.dew_point_gap` | 3.0 | How far, in K, the outdoor dew point must lie below a room's for the room to be named; 0.5 to 15.0. |
| `airing_reminder.catch_up_until` | `"11:00"` | The latest moment a judgement held back, because nobody was home or a reading was missing at `time`, can still be made; `"HH:MM"`, not before `time`. Equal to `time`: no catch-up. |
| `airing_reminder.surface_from` | 70.0 | A room is named only when the estimated humidity on the coldest spot of its outer walls (the mould guard's) is at least this, in %; 50.0 to 95.0. 70 is where the guard's level `elevated` begins. |
| `airing_reminder.max_rooms` | 3 | The most rooms the message names; the others are counted. A whole number from 1 to 10. |
| `airing_reminder.recipients` | none | A list of Home Assistant notify actions such as `notify.mobile_app_pixel_8` that each get the message. Empty: the one action of `input_text.cave_notify_service`, as every notification goes. A list replaces that default, so name every phone, the first one included. Each action once. |
| `summer_hints` | none | The summer hints (below). Needs `outdoor_temperature`. Without it no entity exists, nothing is stored and no message is sent. `{}` takes every default. Its keys: |
| `summer_hints.room_from` | 25.0 | The room temperature from which the evening hint names a room, in °C; 15 to 35. |
| `summer_hints.cooler_by` | 2.0 | How much cooler than that room it must be outside, in K; 0.5 to 10. |
| `summer_hints.day_from` | 18.0 | Yesterday's mean outdoor temperature from which a day counts as warm, in °C; 5 to 30. |
| `summer_hints.evening` | `"18:00-22:30"` | The hours of the hint to open, local time. |
| `summer_hints.morning` | `"06:30-12:00"` | The hours of the hint to close, local time. |
| `summer_hints.weather` | none | A second outdoor source (`weather` or `sensor`), not `outdoor_temperature`: with it both must agree. |
| `summer_hints.wall_below` | 2.0 | How much colder than a marked room's air its coldest wall is assumed, in K; 0 to 6. |
| `summer_hints.recipients` | none | As `airing_reminder.recipients`. |
| `dry_air` | none | The "Dry air" hint (below): in cold weather, one message when rooms have been dry for days. Needs `outdoor_temperature` and `mould`. Without it none of its entity exists, nothing is stored and no message is sent. `{}` takes every default. |
| `dry_air.below` | 35 | A day whose mean humidity is below this, in %, is a dry day; 20 to 40. |
| `dry_air.days` | 3 | How many dry days make a room dry; a whole number from 2 to 7. |
| `dry_air.recipients` | none | As `airing_reminder.recipients`. |
| `leaving_note` | none | The note of what is open or on (below). It needs `presence`. `leaving_note: {}` takes every default. |
| `guest_mode` | none | Guest mode (below): while it is on, the home is not set back. `entity` is required. |
| `guest_mode.ask_new_devices` | `false` | `true`: a new phone on the Wi-Fi asks whether a guest is staying (below). |
| `days_off` | none | Public holidays and days off (below): on them the rooms follow the Sunday of their schedule helper. `days_off: {}` gives the two switches alone. |
| `days_off.public_holidays` | none | A `calendar` entity whose all-day events are the public holidays, such as the Holiday integration's. Not the calendar of `holiday.calendar`. |
| `leaving_note.after` | `"00:10:00"`, or `away_delay` where shorter | How long all phones have been gone before the note; 10 seconds to `away_delay`. From 22:00 to 06:00 `away_delay` counts. |
| `leaving_note.only_when_cold` | `false` | `true`: windows only while it is cold enough for the window reminder. |
| `leaving_note.machines` | `true` | Name the machines of the laundry that are running. |
| `leaving_note.also` | none | At most 10 things that count as left on while `on`, each with `entity` (`switch`, `binary_sensor`, `input_boolean` or `media_player`, not one of the system's own) and `name` (up to 40 characters). For a TV only the name is said. |
| `leaving_note.recipients` | none | As `airing_reminder.recipients`. |
| `damp_in_summer` (a room of `rooms` or `watched_rooms`) | false | A room where airing in summer can bring damp in, such as a basement. Needs `temperature_sensor`, `humidity_sensor`, `outdoor_humidity` and `summer_hints`. |
| `rooms[].sensor_correction` | `false` | `true`: the target sent to the room's thermostats is corrected from its `temperature_sensor`, so that the room reaches its target where the sensor is (below). Needs `temperature_sensor`; refused where a thermostat of the room has an `external_temperature`. |
| `rooms[].sensor_correction_max` | 3.0 | Only with `sensor_correction: true`: the most the correction adds or takes away, in K, from 0.5 to 6. It is sent in whole steps of the room's thermostats, so a maximum below their step, such as 0.5 for thermostats that take whole degrees, sends nothing; the correction reaches the maximum and holds there (`holding`). |
| `rooms[].full_warmup` | `false` | `true`, only with `sensor_correction: true`: a room clearly below its target is sent the target plus its whole `sensor_correction_max` at once, instead of in steps ("Warm up at full power" below). |
| `watched_rooms` | none | Rooms without a thermostat, watched and never heated (below, "Rooms without a thermostat"), each with `id` (as a room's, distinct from every room's and each other's; an entry of `window_reminder.other_rooms` with the same id holds the same room's window contacts), `name`, `temperature_sensor` (required; not a heated room's `sensor.cave_<room>_temperature`) and `humidity_sensor` (optional; not the `temperature_sensor` and not another watched room's), both `sensor` entities, and `mould` (optional, only with the `mould` block: `false` leaves the room out of the guard, `true` needs its `humidity_sensor`). Without it nothing of it exists. |
| `rooms[].mould` | `true` with both sensors | Only with the block. `false` leaves the room out; `true` needs `temperature_sensor` and `humidity_sensor`. |

Temperatures are in °C, from 5 to 30 in steps of 0.5. Durations are `"HH:MM:SS"` or `"HH:MM"`
in quotes, or a number of seconds. The file's check runs before any thermostat is known; in Home
Assistant every temperature is further kept to what the room's thermostats accept ("What the
thermostats accept" below), so a first-start value outside, such as an `away_temperature` of 6 in
a home of FRITZ! thermostats (8 to 28 °C), is used as the nearest they accept.

### `timing`

| Key | Default | Meaning |
|---|---|---|
| `debounce` | 2 s | Changes within this time are sent once. |
| `confirm_timeout` | 5 min | How long a command may take to be confirmed by the thermostat's report. |
| `confirm_timeout_slow` | 20 min | The same for slow thermostats. A command whose call got no connection or no answer in time is resent after `confirm_timeout` for them too. |
| `resend_attempts` | 3 | Resends before the thermostat is `unresponsive`. |
| `retry_interval` | 30 min | How often an `unresponsive` or `blocked` thermostat is tried again. |
| `manual_settle` | 45 s | Dial turns are collected this long before the last one becomes the room's override. |
| `command_budget_per_hour` | 20 | Mode and target commands per thermostat per hour; more wait. |
| `budget_exhausted_hours` | 3 | A thermostat whose budget is used up this many hours in a row is `unresponsive`: tried again only every `retry_interval`, with a repair notice, until it has matched for a whole `retry_interval`. |
| `feed_threshold` | 0.2 K | Change of the room temperature that is written to the thermostat... |
| `feed_min_interval` | 10 min | ...once this long has passed since the last write. |
| `feed_max_interval` | 25 min | The temperature is written at least this often. |
| `sensor_stale` | 3 h | A room sensor counts as unavailable when its device has not been heard from for this long: by the value of its Zigbee2MQTT `last_seen` sensor where it has one, otherwise by the newest report of any entity of its device (its humidity or battery reading, say). Home Assistant does not record a repeated identical value, so in a steady room every reading can look silent; `last_seen` changes with every message. See "The room sensor's `last_seen`" below. |
| `window_unavailable_grace` | 30 min | A window contact that goes silent while open keeps the pause this long. |
| `presence_unavailable_grace` | 30 min | A presence entity that becomes unavailable keeps its last reading this long. |
| `summer_day` | 24 h | The summer mode's day. 24 hours: a local calendar day, midnight to midnight (23 or 25 hours when the clocks change). Anything else: days of exactly that length, counted from the Unix epoch, at least 30 seconds; the demo uses 90 seconds. |
| `outdoor_stale` | 3 h | The outdoor temperature's source counts as missing when its newest report is this old: a weather entity's report is renewed at every poll, a Zigbee2MQTT sensor's by its `last_seen`, as for a room sensor. |
| `preheat_check` | 5 min | While a comfort start lies within `max_lead`, the pre-heat looks at the room at least this often, because the room's temperature moves its start; and a pre-heat ends at the latest this long after the comfort start it served. At least 10 seconds. |
| `sensor_correction_interval` | 15 min | How often a room's sensor correction moves, by at most 0.5 K; at least 10 seconds. A room sensor that has not reported for two of these intervals holds the correction. |
| `insights_day` | 24 h | The insights' day, as `summer_day`: 24 hours is a local calendar day; anything else, at least 30 seconds, days of exactly that length from the Unix epoch. The demo uses an hour. |

## Turning a dial

A dial turned on a radiator thermostat becomes the room's override `manual_settle` after the last
turn, and the room's other thermostats follow. In a room with a sensor correction the turn counts
from what the thermostat showed ([Room sensor correction](#the-room-sensor-correction)).

For `confirm_timeout` (5 minutes) after Home Assistant or the integration starts, after a
thermostat returns from being unavailable, and after a hold ends, a dial turn is not taken over:
the controller puts the thermostat back to the room's target with one command, because a report in
that time can still be the late answer to a command sent before. Turn the dial again once the five
minutes are over, or set the temperature in the app. A short radio outage starts the five minutes
again for that thermostat.

The window is the same five minutes for slow thermostats (FRITZ!), although their commands may
take up to `confirm_timeout_slow` to arrive. The cost: a late report of a command from before the
restart or the outage that arrives after the five minutes on a slow thermostat can be taken for a
dial turn, and the room then takes that target as its override.

## The validator

Run in Home Assistant's configuration directory, also while Home Assistant is down:

```
python -m custom_components.cave_heating.validate cave/heating.yaml
```

| Exit status | Output |
|---|---|
| 0 | The file is valid. One line on standard output: `cave/heating.yaml is valid: version 1, 2 rooms, 3 thermostats.` |
| 1 | The file is not valid, missing, or not YAML. On standard error: `cave/heating.yaml is not valid (2 problems):`, then one complete sentence per problem, each naming the room and the field, for example `Room "bathroom" (rooms[1]), field "window_open_delay": must be a duration such as "00:05:00" (hours:minutes:seconds) or a number of seconds, but is "5 min".` |
| 2 | Called wrongly; the usage on standard error. |

## Entities

Entity IDs are fixed by the room `id`; unique IDs are `<room id>_<key>` (`home_<key>` for the
home). Each room is a device in the area named like the room.

| Entity | Purpose |
|---|---|
| `climate.cave_<room>` | The room thermostat: modes `heat` and `off`; its range and step (`min_temp`, `max_temp`, `target_temp_step`) are what the room's thermostats accept (below), 5 to 30 °C in 0.5 K steps until they have reported; presets `comfort`, `eco`, `away`, `boost`, `none`; attributes `reason`, `override_until`, `boost_until` (ISO time or null), and for a room with `sensor_correction: true` also `sensor_correction` and `sensor_correction_state` ("The room-sensor correction" below). Its action is `off` while the radiators are off; otherwise `heating` while one of its available thermostats reports heating, `idle` only while every available thermostat reports an action and none of them heating, and no action at all otherwise. A FRITZ! thermostat never reports an action, so a room with one shows no action instead of a wrong "idle", unless another thermostat of the room reports heating. Unavailable while none of its thermostats is available. |
| `number.cave_<room>_comfort_temperature`, `number.cave_<room>_eco_temperature` | The schedule temperatures, within what the room's thermostats accept. |
| `button.cave_<room>_resume_schedule` | Ends a boost or override. |
| `binary_sensor.cave_<room>_window_open` | On exactly while the window pause is in effect. Named "Window pause", with the states "Paused" and "Not paused" (German: "Fensterpause", "Pausiert", "Nicht pausiert"); it has no device class, because it is not a window. |
| `binary_sensor.cave_<room>_problem` | On when something needs attention. Attribute `thermostats`: thermostat entity ID → `ok`, `pending`, `unresponsive`, `blocked`, `held`, `unavailable` or `missing`. Attribute `messages`: a list of sentences. `held` and `pending` are not problems by themselves; a thermostat that refused a command, or left two calls in a row without an answer, keeps the sensor on while it is `pending`, until it confirms. |
| `sensor.cave_<room>_link_losses` | How often the room's thermostats lost their link in the last 7 days ("Link losses", German "Verbindungsabbrüche"; diagnostic, state class `measurement`): the thermostats' own losses, not the hub's (below, [Thermostat link losses](#thermostat-link-losses)). Attributes `losses_30_days`, `hub_losses` (the hub's losses of the last 7 days), `minutes_7_days` (the minutes of the own losses of the last 7 days that have ended), `last_start` and `last_minutes` (the last own loss; `last_minutes` is none while it lasts); a room with several thermostats adds `thermostats`: each thermostat's entity ID → the same figures, with `losses_7_days`. The room's figures are the sums of its thermostats', its last loss their latest. |
| `sensor.cave_<room>_temperature` | The room's temperature: the number `climate.cave_<room>` shows as its current temperature (the room sensor while it is fresh, otherwise the average of the thermostats' own readings), to a tenth, in °C (device class `temperature`, state class `measurement`); unknown while the room has no temperature, unavailable while `climate.cave_<room>` is. It may be up to 5 minutes old, like the current temperature and humidity of `climate.cave_<room>` and the measured and computed numbers of `sensor.cave_<room>_mould_risk` (also a watched room's): a change under 0.2 °C or 2 % of humidity waits for 5 minutes to have passed since the last write, anything else that changes is written at once (concept section 5.2). The control reads none of these held values. The dashboard's graph "At a glance" draws one line per room from it. A room's `id` may therefore not be `outdoor` (its sensor would be `sensor.cave_outdoor_temperature`) or `home_outdoor` (its unique ID would be that sensor's, `home_outdoor_temperature`). Named "Temperature" ("Temperatur"). |
| `sensor.cave_<room>_reason` | `summer`, `room_off`, `window`, `boost`, `override`, `mould`, `holiday`, `warmup`, `away`, `preheat`, `comfort` or `eco`. `preheat` (shown "Pre-heat") while the room is warmed before its comfort period; the room's preset is then `comfort`. `mould` (shown "Mould protection") while the mould protection raises the room to its temperature; the preset stays the one of the schedule, away or the holiday. `holiday` and `warmup` (shown "Holiday" and "Warm-up") during a holiday and its warm-up for the return; the preset is then `away` and `boost`. For a room whose `schedule` is a schedule helper (`schedule.…`), the attribute `week`: the helper's periods per weekday, `monday` to `sunday`, each a list of `"HH:MM-HH:MM"` in the order of their start (`24:00` is the end of the day; a day without periods is an empty list), read with `schedule.get_schedule` when the sensor starts, when a reload gives the room another helper, and whenever the helper writes its state (after every edit, also one that leaves its state as it was); none while the helper cannot be read (it does not exist yet, or was deleted). Home Assistant's templates cannot read a helper's week, so the dashboard's week plan reads this attribute. It changes nothing the controller does, and the recorder does not keep it. A room without a schedule, or with an `input_boolean` or binary sensor as its schedule, has no such attribute. |
| `select.cave_home_mode` | `auto`, `away` (forced setback), `off` (summer). |
| `number.cave_away_temperature` | The setback temperature of every room that follows away (`follows_away`, above), within what every room's thermostats accept. |
| `binary_sensor.cave_home_occupied` | Presence after the away delay. Attribute `presence`: the entities listed under `presence`, empty without any; the notification package reads it to keep reporting these phones when they go silent, and the recorder leaves it out. |
| `select.cave_home_mode`, attribute `set_by` | `hand` or `summer`: who set the home mode. |
| `sensor.cave_outdoor_temperature` | Only while `outdoor_temperature` is configured. The outdoor temperature in °C (device class `temperature`, state class `measurement`), unavailable while the source is missing, unavailable, not a number, in another unit or older than `outdoor_stale`. Attributes `source` and `daily_means` (the last seven completed days: `date`, `mean` or null, `hours` with a value). This is the sensor the costs name as `outdoor_temperatures.entity`. |
| `sensor.cave_<room>_heat_call_time` | Only while `insights` is configured. Today's hours during which the room called for heat (device class `duration`, unit `h`, state class `total`, `last_reset` the start of today), to a tenth of an hour; unknown while nothing of today is known. Attributes `unknown_hours` (today's hours not known), `basis` (`thermostat` while a thermostat of the room reports what it does, else `temperature`) and `days` (the last 14 completed days, oldest first: `date`, `hours` or null when nothing of the day is known, `unknown_hours`). Named "Called for heat today" ("Wärme angefordert heute"). |
| `sensor.cave_<room>_window_open_time` | Only while `insights` is configured and the room has `windows` or `window_detection`. Today's hours with a window open, as above; attribute `sources` (the entities counted) instead of `basis`. Named "Windows open today" ("Fenster offen heute"). |
| `switch.cave_preheat` | Only while `preheat` is configured. On: a room that has learnt is warmed before its comfort period. Off: the rooms go on learning and their pre-heat sensors show when it would have started, and nothing starts early. Kept across restarts; off the first time it appears. Named "Pre-heat" ("Vorheizen"). |
| `sensor.cave_<room>_preheat` | Only while `preheat` is configured, for a room that takes part. `learning`, `doubtful`, `waiting`, `planned`, `preheating` or `off`, with the attributes listed below under "The learning pre-heat". Named "Pre-heat" ("Vorheizen"). |
| `switch.cave_window_reminder` | Only while `window_reminder` is configured. Off: no reminder, no leaving message and no guess's notification. On when it first appears; kept across restarts. Attribute `rooms`: the ids of the rooms of `heating.yaml` the reminder covers (not those of `other_rooms`), which the notification package's "Window left open" leaves out while the switch is on or off. Named "Window reminder" ("Fenster-Erinnerung"). |
| `switch.cave_holiday` | Only while `holiday` is configured, as the seven below. On: the holiday set by the two dates below acts. Off the first time it appears; it turns itself off when its holiday is over. Switching it on is refused without both dates, with the end not after the start, or with an end already past. Named "Holiday" ("Urlaub"). |
| `datetime.cave_holiday_start`, `datetime.cave_holiday_end` | The dashboard's holiday, in local time; unknown until set. While `switch.cave_holiday` is on, a date that puts the end before the start is refused. Named "Holiday start" and "Holiday end" ("Urlaubsbeginn", "Urlaubsende"). |
| `number.cave_holiday_temperature` | Every room's target during a holiday, within what every room's thermostats accept; 8 °C at first. Named "Holiday temperature" ("Urlaubstemperatur"). |
| `switch.cave_holiday_warmup` | On: a holiday ends with the warm-up for the return. On the first time it appears. Named "Warm-up before the return" ("Aufheizen vor der Rückkehr"). |
| `number.cave_holiday_warmup_lead` | How long before a holiday's end the warm-up begins at the latest, 0 to 48 hours in half hours; 7 at first. Named "Warm-up lead" ("Aufheizvorlauf"). |
| `button.cave_end_holiday` | Ends every holiday in effect now, from the dashboard or the calendar; refused while none is. Named "End holiday" ("Urlaub beenden"). |
| `sensor.cave_holiday` | `off`, `planned`, `holiday` or `warmup`: the holiday in effect, or else the next one planned. Attributes `source` (`dashboard` or `calendar`), `start`, `end`, `warmup_from` and `warmup_until` (ISO times, or null without the warm-up); `warmup_from` is when the warm-up began, and until then its latest beginning. Named "Holiday" ("Urlaub"). |
| `sensor.cave_<room>_mould_risk` | Only while `mould` is configured, for a room that takes part, one of `watched_rooms` too. `low`, `elevated` or `high` (shown "Low", "Elevated", "High"; German "Gering", "Erhöht", "Hoch"), with the attributes listed below under "The mould guard"; unavailable while the room's temperature or humidity has no fresh reading. Named "Mould risk" ("Schimmelrisiko"). |
| `switch.cave_mould_protection` | Only while `mould` is configured. On: a room whose risk has been high for `high_for` is not set back below `number.cave_mould_protection_temperature` until its risk is low (reason `mould`), also during a holiday. Off: the guard only shows and notifies. Off the first time it appears; kept across restarts. Attribute `rooms`: the ids of the rooms the guard covers, which the notification package's "High humidity" leaves out while the switch is on or off. Named "Mould protection" ("Schimmelschutz"). |
| `switch.cave_leaving_note` | Only while `leaving_note` is configured. On: the note is sent when the home is left. Off: nothing is sent. On the first time it appears, kept across restarts. Attribute `last`, not recorded: `sent`, `nothing`, `came_back`, `switched_off` or `failed`. Named "Note: open or on" ("Hinweis: offen oder an"). |
| `switch.cave_day_off_today`, `switch.cave_day_off_tomorrow` | Only while `days_off` is configured. On: the day was chosen as a day off, and the rooms follow their Sunday on it. The date is kept across restarts, so at midnight "tomorrow" goes off and "today" on, and a day later "today" goes off. Attributes, not recorded: `public_holiday` (whether the calendar names the day; none while it was never read) and `follows_sunday` (whether the rooms follow their Sunday on it). Named "Day off today", "Day off tomorrow" ("Heute frei", "Morgen frei"). |
| `switch.cave_on_our_way` | Only with `presence` and at least one room that follows away. On: somebody is coming home, and every such room is at its own comfort temperature until they are there, for six hours at most ("On our way" below). Off takes it back. Attribute `until`: when it ends if nobody comes. Named "On our way" ("Wir sind unterwegs"). |
| `switch.cave_airing_reminder` | Only while `airing_reminder` is configured. On: the reminder judges each morning and notifies. Off: nothing is sent and no day is counted. On the first time it appears (it only governs messages); kept across restarts. Attributes `rooms`, the ids of the rooms that take part (those the mould guard covers), and `last`, what it judged last: `date`, `result` (`sent`, `no_room`, `holiday`, `nobody_home`, `no_outdoor_reading`, `no_room_reading`, `failed`, or one of the last four behind `waiting_` while the day waits for someone to come home or for a reading), `rooms`, `outdoor_dew_point` and `inside_dew_point`. Named "Airing reminder" ("Lüftungs-Erinnerung"). |
| `switch.cave_summer_hints` | Only while `summer_hints` is configured. On: the summer hints and the messages about a damp room are sent. It governs messages only; on the first time it appears, kept across restarts. Attribute `last`: what each hint found. Named "Summer hints" ("Sommerhinweise"). |
| `binary_sensor.cave_<room>_airing_damp` | Only for a room with `damp_in_summer: true`. On while airing would bring damp in; unavailable while a reading is missing. Named "Airing brings damp in" ("Lüften bringt Feuchte"). |
| `switch.cave_dry_air` | Only while `dry_air` is configured. On: the "Dry air" message is sent. It governs messages only: off removes one that stands, and the days are still counted. On the first time it appears; kept across restarts. Attributes `rooms` (the rooms that take part), `dry` (those dry now) and `last` (`date` and `rooms` of the last message). Named "Dry air" ("Hinweis bei trockener Luft"). |
| `number.cave_mould_protection_temperature` | Only while `mould` is configured. The protection temperature, within what the thermostats of the rooms the guard covers accept; 16 °C the first time it appears, kept across restarts. Named "Mould protection temperature" ("Schimmelschutz-Temperatur"). |
| `sensor.cave_watched_rooms` | Only while `watched_rooms` lists a room: how many it lists. Attribute `rooms` (not recorded): each one's `id`, `name`, `temperature_sensor` and `humidity_sensor` (null without one), in the order of the file, for the notification package's "High humidity". Named "Rooms without a thermostat" ("Räume ohne Thermostat"). |
| `sensor.cave_season` | Only while `summer` is configured. `heating`, `summer` or `unknown`; attributes `since`, `streak` (the days counted towards the next change), `held` (a hand change of the home mode holds) and `weather` (`ok`, or `missing` after a day without a valid mean). |

**The radiator thermostats are hidden in Home Assistant's own dashboards** (concept section 5.2,
work package 46). Each thermostat named under `trvs` gets `hidden_by` "integration" in Home
Assistant's entity registry, so that the Climate page, the area views and the other dashboards
Home Assistant generates show each room once, as `climate.cave_<room>`, and not also the
thermostat under "Other devices" with a target of its own; a change made there would be taken
for a turned dial. A hidden thermostat still works: the controller's commands reach it,
`cave device-check`, `cave_heating.hold` and `cave_heating.release` take it, and a card that
names it shows it. It is listed on its device's page and under **Settings**, **Devices &
services**, **Entities** (with no filter that leaves hidden entities out).

- Only a thermostat that is not hidden is hidden. One you hid yourself, or that its own
  integration hid, is left as it is.
- To see a thermostat there again, open it, its settings (the cog), and switch **Visible** on.
  `cave_heating` remembers per registry entry what it decided, in `.storage/cave_heating.hidden`,
  and never hides that thermostat again: yours stays shown, also after a restart, `./cave apply`,
  and a time in which the file did not name it. There is no key in the file to turn the hiding
  off; this is the switch, per thermostat.
- A thermostat a valid file no longer names (a room removed, a thermostat moved out, or its
  entity ID renamed) is shown again if `cave_heating` hid it and it is still hidden by an
  integration, and that record is dropped, so that naming it again hides it again. Removing the
  integration's entry under **Settings**, **Devices & services** shows every one it hid and
  forgets every record, yours included, so that an entry added again starts afresh; disabling
  the entry does neither. An invalid file changes nothing.
- A thermostat removed from Home Assistant for now (a Zigbee thermostat paired again, the
  FRITZ! integration removed and added again) keeps its record: Home Assistant brings it back
  with the same registry entry and the visibility it had, and `cave_heating` still knows whether
  it hid it.
- A thermostat without a unique ID is not in the entity registry and cannot be hidden; it is
  left alone, with a line in the debug log. A thermostat named before it was paired is hidden
  when its integration adds it, and one renamed to an entity ID the file names when it is
  renamed.
- If `.storage/cave_heating.hidden` cannot be read, the log says so with a warning and
  `cave_heating` starts as without it: it hides what is visible and leaves the rest.
- Its device gets no area, which would show it in the room's area beside the room, and the
  device's other entities (battery, window detection) are not touched.

**What the thermostats accept** (concept section 5.2, work package 48). Every temperature you can
set offers only what the thermostats it reaches accept, as they report it in Home Assistant, not
fixed per brand:

- A thermostat accepts its `min_temp` to `max_temp` in its `target_temp_step`. One without a step,
  as a FRITZ! thermostat, accepts half degrees (or its precision, where that is coarser). A
  FRITZ!Smart Thermo 302 accepts 8 to 28 °C.
- A room accepts what all its thermostats accept: the range they have in common, in the coarsest
  of their steps. The room's target, comfort, eco and boost use it. The away temperature and the
  holiday's two temperatures use the range every room has in common, and the mould protection
  temperature the range of the rooms the guard covers.
- Where a room's thermostats have no temperature in common (one goes to 10 °C, the other starts at
  20), the widest single range is used, the log says so once with a warning, and the room's
  diagnostics show `limits_conflict: true`; each thermostat is still sent the nearest it accepts.
- Until a thermostat has reported (just after a start, or while it is unavailable), the range it
  reported last counts; it is kept in `.storage/cave_heating.state` under `thermostat_ranges`, and
  shown in the diagnostics under `limits`. A thermostat never seen is left out: the room offers
  what its other thermostats accept, and only a room none of whose thermostats was ever seen
  offers 5 to 30 °C in 0.5 K steps. A range reported later changes the entities at once, without
  a restart. A thermostat the file names anew is read when the file is applied.
- A range's ends lie on its step: a thermostat of 4.5 to 30 °C in whole degrees accepts 5 to 30.
- A value outside is refused with a message that names the range: by Home Assistant itself for
  the climate and number entities, and by `cave_heating.boost`. A value within is rounded to the
  step, half up.
- A temperature kept from before, or a first-start value of the file, that lies outside becomes
  the nearest accepted one once every thermostat it reaches has reported its range (5 to 30 °C
  never changes it). Where all the thermostats a value reaches accept the same range, as in a home
  of FRITZ! thermostats only, that is what they already did with it, and nothing heats
  differently. Where they differ, a home-wide value (away, holiday, mould protection) becomes
  what every room accepts, so a room whose thermostats accept more is sent less than before, on
  purpose. The new value is stored, and the log says once, at info level, what it was and
  what it is now. Nothing here switches a thermostat off; a room is switched off with its mode.

## Services

| Service | Fields | Does |
|---|---|---|
| `cave_heating.boost` | target: room thermostats (entity, device or area); `duration`, `temperature` optional | Boosts the rooms; a `temperature` outside what a room's thermostats accept is refused for every room with the accepted range in the message, and one within is rounded to their step, half up. A target that is not a room thermostat, or that reaches none, is refused with a message. |
| `cave_heating.resume_schedule` | target: room thermostats, refused like `boost` | Ends a boost or override. |
| `cave_heating.reload` | none | Reads the applied copy again. Fails with the problems in its message (HTTP 400 over the REST API) if the file is not valid; the running configuration stays. |
| `cave_heating.month` | `month` (`"2026-11"`, optional: the month of yesterday) | Answers the month in numbers and changes nothing; every user may call it. Needs `insights`. A month before the first day of the book or after the running one is refused. Calls take turns; while one is answered at most 8 wait, and one more is refused. The rules and what each figure means are in section 5.8 of the concept. |
| `cave_heating.hold` | `entity_id`: a thermostat named in the file; `duration` optional, 15 minutes by default, more than zero and at most 4 hours | The controller sends the thermostat nothing and adopts nothing from it. Not kept across a restart. |
| `cave_heating.release` | `entity_id` | Ends a hold (also one that has already ended); the thermostat is brought in line with its room. |

Setting a temperature or preset, or boosting, is refused with a message while the home mode is
`off` or the room is switched off.

`cave_heating.reload` changes the applied configuration and requires an administrator (Home
Assistant enforces it); a call that carries no user, such as `./cave apply` with the script token
or an internal call, is allowed, as it is for Home Assistant's own administrator-only services.
The comfort controls (`boost`, `resume_schedule`, `hold`, `release`) stay open to any logged-in
user, so a non-admin household account keeps everyday heating control.

## Repair notices

`applied_file_missing`, `applied_file_invalid` (at start-up), `reload_invalid` (on reload),
`missing_<room>_<entity>` for an entity named in the file that Home Assistant does not have
(for a contact of an entry of the window reminder's `other_rooms`, `<room>` is that entry's id), and
`unresponsive_<entity>` for a thermostat that does not confirm its commands, or that kept differing
from what is wanted for `budget_exhausted_hours`, `book_waits` while the clock is earlier than what the insights counted
([The book of days](#the-book-of-days)), and `missing_calendar_<entity>` for a holiday
calendar (`holiday.calendar`) that Home Assistant does not have: holidays already read from it stay
in effect, and the dashboard's holiday works as before. `missing_guest_helper_<entity>` says that
Home Assistant does not have the helper of `guest_mode`; `missing_guest_helper_on_<entity>` that its
last reading was `on`, so that guest mode is still on. `missing_public_holidays` says that
Home Assistant does not have the calendar of `days_off.public_holidays`: what was read from it still
counts, later public holidays are ordinary weekdays. `calendar_of_workdays` says that this
calendar is the Workday integration's, which lists the days that are worked and is not read. Neither ID
names the calendar, because Home Assistant adds the IDs to a diagnostics download. `calendar_unread`
is below. `stored_state_unreadable` names every part of what the integration keeps in `.storage`
that it could not read at a start (the state file
`cave_heating.state` as a whole, or one part of it such as a room, the insights or the pre-heat,
the book of days or one of its days,
the records of hidden thermostats, the link losses): each starts from its first-start value, the
rest as stored, and the file is kept unchanged beside it as `<file>.unreadable-<UTC time>` (at most
three per file), which the notice names (concept section 11, "Stored state the code cannot
read"; how to bring a copy back: [docs/operations.md](../../docs/operations.md#a-part-of-the-stored-state-could-not-be-read)). It goes away at the next
start of Home Assistant that reads everything, is no contract, and leaves the stack healthy. The
diagnostics show the same parts under `stored_state_unreadable`, and under `failing` a feature
whose next moment or part of the state file fails while the controller runs: it is logged once,
asked again five minutes later or kept as written last (before the first write of a run, as the
file held it; never written as null), and the timer runs for everything else.

`feature_failing` names what has been failing for ten minutes (`failing.py`, concept section 11):
one notice, whatever fails, with a feature by the name the dashboard has for it, an entity whose
display fails, a room, or the thermostats' ranges. A hook that is asked only when something happens
counts once its tries have failed for that long, from the first to the last. It changes with what
fails and goes once all of it works again; a reload forgets what the file no longer has. While the
presence is in it, somebody counts as home. It leaves the stack healthy. What to do:
[docs/operations.md](../../docs/operations.md#a-part-of-the-heating-keeps-failing).

`calendar_unread` names the holiday calendar, the calendar of the public holidays or both, when one
could not be read for a day (`unread.py`, concept section 5.4), and since about when. The heating goes
on with what it last read: a holiday changed or deleted there since acts as it was. The day counts
from the first failed reading to the last; the state file keeps the first across a restart, once the
readings have failed for an hour. While Home Assistant does not have the calendar, nothing counts. The
notice goes with the next successful reading, sends no message and leaves the stack healthy. What to do:
[docs/operations.md](../../docs/operations.md#a-calendar-of-the-heating-cannot-be-read).

`clock_step` says that the server's clock was changed, or that the server slept, since the check a
minute before (by more than five minutes): timers, the weekly schedules among them, may switch at
the wrong time. One notification (`cave_heating_clock_step`) goes with it, once until Home
Assistant starts again. Check that the server's clock is right, then restart Home Assistant; the
restart removes the notice (`clock_watch.py`, concept section 5.4). Not seen: two steps that cancel
out within a minute, and a change made of parts of at most five minutes each.

`applied_file_missing`, `applied_file_invalid` and `reload_invalid` are a contract (concept
section 4.5, "Healthy"): `cave` reads them over the REST API, and while one of them is open the
stack is not healthy. `applied_file_missing` (the applied copy, which `cave init` already writes,
is gone, and the heating runs no room) counts too, by the owner's decision of 14 December 2026,
with its own message: `sudo -u cave ./cave apply` stores the copy again and reloads, which removes
the notice.

## The room sensor's `last_seen`

A Zigbee2MQTT room sensor is judged by its device's `sensor.<name>_last_seen` (concept section
5.4): the time Zigbee2MQTT last heard it, which moves with every message, also when all its
readings repeat. Its value counts, not the time Home Assistant wrote it, so a sensor that died
before a restart of Home Assistant or Zigbee2MQTT is stale at once afterwards instead of
`sensor_stale` later; a value later than its arrival counts from its arrival. Without a value
(before Zigbee2MQTT's first message, or with `last_seen` disabled) the newest report of any entity
of the device counts, as before. The entity is recognised by Zigbee2MQTT's unique ID
(`<IEEE address>_last_seen_<base topic>`, the base topic being that of the room sensor's own
unique ID), so renaming it changes nothing. Only its current value is read: Home Assistant does
not restore it after a restart (an MQTT sensor without `expire_after`), so it comes from
Zigbee2MQTT's republish after the birth message, and the recorder leaves it out
(`homeassistant/configuration.yaml`).

`compose.yaml` makes Zigbee2MQTT enable it for every device it discovers. One that Home Assistant
registered disabled before that is enabled by the integration when Home Assistant has started,
on each reload (`./cave apply`), and when the sensor's device gains it later; only one disabled by
its integration, never one the owner disabled. Home Assistant then reloads its MQTT integration
about 30 seconds later, once for all of them: every MQTT entity is unavailable for a moment and
unknown until Zigbee2MQTT sends the states again, 30 seconds after Home Assistant's birth message.
The controller treats that like any short outage: a window pause in effect continues (the grace
for a contact that goes silent while open is 30 minutes), a thermostat that comes back is not
sent a command if it matches, and its device settings are written once more where their entities
were still unknown when it came back.

Thermostats and FRITZ! devices are not judged by age at all: a thermostat's reading is used while
the thermostat is available, and the FRITZ! integration polls the box every 30 seconds.

## The outdoor temperature and the summer mode

Concept section 5.7 has the rules S1 to S10 and the reasons; in short:

- **The outdoor temperature** comes from the entity `outdoor_temperature` names. At home that is
  Met.no's `weather.cave_outdoor`, which `./cave bootstrap` sets up from `CAVE_WEATHER_LOCATION`
  in `.env`, rounded to two decimals and 10 m (`docs/install.md`, "The weather location"); a
  temperature sensor on the balcony can replace it. While the source has no fresh number,
  `sensor.cave_outdoor_temperature` is unavailable. Nothing a room does depends on it.
- **A source without a temperature is asked again.** While the source is unavailable, unknown,
  not a number or without a unit of temperature, `cave_heating` asks Home Assistant to update it
  (`homeassistant.update_entity`) five minutes after it was first found without one and every
  five minutes after that, and stops as soon as it has a temperature: at most one request per
  five minutes, none while it is fine. For Met.no a request is a refresh of the integration,
  which on its own would refresh only about an hour after a failure; `PyMetno` still sends
  nothing before its own wait after a failure is over (a minute, doubling up to about an hour)
  or before the time in Met.no's `Expires`. A source that is not an entity of Home Assistant (no
  state, or one written by hand or kept for an integration that is not loaded) is not asked, nor
  one that is only older than `outdoor_stale`. A request gives up after a minute, and one that
  fails is logged once until the source has a temperature again; Home Assistant itself also logs
  `Update of <entity> is taking over 10 seconds` for each request that takes that long, as one
  to Met.no can while it is unreachable. When Home Assistant stops, a request under way is
  cancelled and nothing more is asked (concept section 5.7).
- **A day's mean** (S1) is the time-weighted mean of the outdoor temperature over the time it had
  a value. A day counts when that time covers `min_coverage` of it, and is missing otherwise. The
  time Home Assistant was stopped counts as without a value. A value counts until its source's
  newest report plus `outdoor_stale` at the latest, also when the machine slept, the container
  was paused or the clock jumped meanwhile. Only completed days count.
- **The season** (S2 to S4) becomes `summer` after `summer_days` valid days in a row at or above
  `summer_from`, `heating` after `heating_days` valid days in a row below `heating_below`, and
  `unknown` after `missing_days` missing days in a row (S7). It is judged just after the end of
  each day, and once at a start for the days that ended while Home Assistant was stopped. In that
  judgement a warm spell followed by a missing day does not make it `summer`: the missing day
  ended the streak, and `off` is set only when the last `summer_days` days were all valid and
  warm (S7).
- **The forecast ends summer early** (S10), and does nothing else. At a judgement that finds the
  season `summer` and leaves it `summer`, while `outdoor_temperature` is a `weather` entity with a
  fresh value, `cave_heating` asks it for its hourly forecast (`weather.get_forecasts`, type
  `hourly`). When the forecast mean of today, and with `forecast_days: 2` of tomorrow, is below
  `heating_below` (each day's mean of its hourly values, which must cover `min_coverage` of it),
  the season becomes `heating` at once, as after `heating_days` cold days, and the warm streak
  starts again: summer returns only after `summer_days` new measured warm days. The forecast
  never begins summer and never sets or ends `unknown`, because heating switched on a day early
  costs almost nothing while heating off too early leaves the flat cold. Without a usable
  forecast (a sensor as the source, no hourly forecast, an answer that fails or takes more than
  10 seconds, too few hours, days shorter than 24 hours as in the demo) nothing happens and
  nothing is told; the measured days decide alone. Met.no's hourly forecast reaches 48 hours
  ahead, which is why `forecast_days` is at most 2. With Met.no it comes with the answer Met.no
  already sends, about every three to four hours: nothing more is asked or sent (R1). That is
  shown for Met.no only; another weather integration named as `outdoor_temperature` may fetch
  from the internet when it is asked for its forecast.
- **What it changes** (S5): when the season becomes `summer`, a home mode `auto` that no hand
  change holds becomes `off`, with the effects of a change by hand (boosts and overrides end).
  When it becomes `heating`, the summer mode's own `off` becomes `auto`. When it becomes `unknown`,
  the summer mode's own `off` becomes `auto` (S7). Nothing else: never `away`, never an `off` set
  by hand. The home mode changes at most once a day. When `summer` is removed from the file while
  the summer mode's own `off` is in effect, that `off` becomes `auto` and the owner is told, since
  nothing else would switch it back; an `off` set by hand stays. The season and the streaks are
  forgotten then, as the days without `summer` are not counted: `summer` added again starts as at
  the first start, with the season `unknown`. An applied file that cannot be read at a start
  (missing or invalid) is no file without `summer`: it changes nothing of the summer mode.
- **A hand change wins** (S6): every change of `select.cave_home_mode` in the UI, the app or by a
  service holds until the season becomes different from the last season that was not `unknown`.
  A home mode stored by a release before this one counts as set by hand, except `auto`. The
  season's attribute `held` is that hold; an `off` set by hand and `away` are never changed,
  held or not, and the dashboard says so.
- **Notifications** (S9) go through `script.cave_notify`, or as a persistent notification while
  that script does not exist, all titled "Heating": `cave_heating_summer_mode` for each change of
  the home mode it makes, with the days' means that caused it (after S10 the forecast's, dated,
  and saying it was the forecast) and how to undo it;
  `cave_heating_season_unknown` when the season becomes unknown, saying whether the heating went
  back to `auto`; `cave_heating_outdoor_temperature` for a missing day and for the valid day after
  it (not for the first day after the first start); `cave_heating_heating_season` once when a
  heating season begins under an `off` set by hand. A hand change is not notified.

## The heating insights

Concept section 5.8 has the rules I1 to I7 and the reasons; in short:

- **Calling for heat** (I1): while the room's radiators are wanted on and a thermostat of the room
  reports `heating`, or, where none of its thermostats reports what it does (a FRITZ!
  thermostat), while the room's temperature is below its target. While the radiators are off
  (`summer`, `room_off`, `window`) it does not call. Not known while no thermostat of the room is
  available or its temperature is unknown.
- **Windows open** (I2): while any entity of `windows` or `window_detection` is `on`; closed while
  all are `off`; not known otherwise. A room with neither has no window figure at all.
- **Days** (I3): local calendar days, 23 or 25 hours when the clocks change. The time Home
  Assistant is stopped or starting is not known, and neither is a gap of more than 2 hours between
  two counts (the controller counts at least hourly, so such a gap is a host that slept or a clock
  that jumped forward). Both are shown as such: the hours not known
  (`unknown_hours`) stand beside every figure, and a day of which nothing is known has no figure
  (`hours: null`), never zero (I4).
- **They change nothing** (I5): no command is sent for them, and `window_detection` pauses
  nothing.
- **The weekly summary** (I6), titled "Heating last week", goes through `script.cave_notify` (or as
  a persistent notification while that script does not exist) with the id
  `cave_heating_insights_week`, on Monday at `summary_time` for Monday to Sunday: per room the
  hours it called for heat, beside the week before, and the hours its windows were open; the hours
  the home mode was `off`. Not for a week of which nothing is known or which the home mode spent
  entirely `off` (the summer), and once only; one missed while Home Assistant was stopped comes at
  the next start in the same week.
- **Long-term statistics**: the sensors have the state class `total` with `last_reset`, so Home
  Assistant keeps hourly statistics of them past the recorder's purge. The insights view of the
  dashboard shows a day's hours as the day's change in them.

**How far the durations can be trusted.** They are durations, not energy: how much heat a radiator
gave while its room called for heat is not known, and nothing here is in kWh. A FRITZ! thermostat
is judged by its own reading next to the radiator, in steps of 0.5 K, as Home Assistant polls the
FRITZ!Box (every 30 seconds): it is the time the thermostat would open its valve, not a
measurement of it, and a thermostat that reads high, in a cove or behind a curtain, calls for
less time than the room needs. Its window detection guesses an open window from a falling
temperature and stays on for the window mode's minutes set in the FRITZ!Box: it tells when and how
often, not how long. The state is rounded to a tenth of an hour and updated every minute, so a
day's change in the statistics can differ from its figure in `days` by a few minutes; `days` is
the figure.

## The book of days

While `insights` is configured, every completed local day is also written into
`.storage/cave_heating.days`, for good (concept section 5.8, rules Y1 to Y5 and Y7): the time the
system was running and, per room (the watched rooms and `other_rooms` too), the time it called for
heat, how often a window was opened and by which source, how long by its contacts, and how long the
mould risk was high. What is not known is left out, never written as zero. Days from before the book
began hold the heat demand and the time running only. A day is never changed or deleted, also when
its room leaves the file; a start adds the days that the insights still keep and the book lacks. A
day in which the system did not run at all has no entry.
With a shortened `insights_day` nothing is written. There is no entity and no message, and the
diagnostics download leaves it out, since the openings tell when somebody was home. It is in every
backup. Nothing shows it yet (work package 84, step 2).

While the clock is earlier than what was already counted (before a time sync, or after it was
ahead), the insights and the book are paused: nothing is counted or written, today's hours show as
not known and no earlier day is shown, and a repair notice `book_waits` names the moment the clock
has to pass. It goes on by itself then. If the clock is **behind** now, nothing is lost. If the
clock is **right** now (it was ahead), the days until that moment are not counted and are missing
for good, so end the wait:

1. take the `insights:` block out of `cave/heating.yaml` and run `./cave apply` (if it then refuses
   a room's `window_detection`, take those lines out too for this step);
2. put it back and run `./cave apply` again.

That loses the insights' last 21 days and the running day; the days in the book stay. If the clock
stayed ahead over a midnight, the book also holds days dated after today, and the notice goes on
naming the newest. To remove them, stop Home Assistant, **make a copy of
`.storage/cave_heating.days`**, delete the entries dated after today under `data.days`, and start
it. Without this the book waits until that date, and those entries are never replaced.

## The learning pre-heat

Concept section 5.9 has the rules P1 to P12, the reasons and the owner's decisions; in short:

- **What it does** (P1, P2): a room whose schedule is a `schedule` entity is warmed before its
  comfort period, so that it is warm when the period begins instead of some time after. While it
  runs, the room's target is its comfort temperature, its preset `comfort` and its reason
  `preheat`; it sends the same commands the schedule would, only earlier, and nothing more. The
  lead is `dead_time` plus the room's learnt minutes per kelvin times the kelvin still to go,
  plus `margin`, and at most `max_lead`; a room already warm gets none. It starts at the first
  evaluation at or after the comfort start less the lead, and runs until the schedule turns on,
  or until `preheat_check` after the comfort start at the latest.
- **What wins over it** (P3): summer, the home mode `away` or `off`, nobody home past the away
  delay (but not in the hours of `heat_while_away`), the room switched off, a boost while it lasts,
  and an override; one in effect within `max_lead` before a comfort start holds the pre-heat off
  until that comfort start has passed
  (choosing `eco` by hand stops one pre-heat), one that ended before then holds nothing. The
  home mode `away` and nobody home hold nothing off in a room with `follows_away: false`, nor
  does a holiday.
  A window pause switches the radiators off as always and ends nothing. A schedule edited so that
  its next start lies more than `max_lead` ahead ends a pre-heat that runs.
- **What it learns from** (P4, P5): every warm-up of a room that takes part, from the moment the
  reason changes from `eco` or `away` to `comfort` or `preheat` until the room's temperature, as
  `climate.cave_<room>` shows it, reaches its reach threshold, also while
  `switch.cave_preheat` is off. The reach threshold is 0.2 K below the level the room really
  settles at in its comfort periods (its reach level, at most 1 K below the comfort
  temperature), so that a room whose thermostat regulates on its own reading next to the
  radiator is not judged against a temperature its air never reaches. A warm-up is not learnt
  from when a window was open in it or in the 30 minutes before, the reason changed, the comfort
  temperature changed, a thermostat could not follow, the room's temperature was unknown or
  changed its basis, Home Assistant was stopped or its clock jumped meanwhile (back, or forward
  by more than 2 hours), the home mode was not `auto`, or the boiler gave no heat (below); the
  attribute `warmups` names the cause. A room is ready after `min_samples`
  usable warm-ups, about two weeks with one comfort start a day, and its rate is the median of
  them, an odd one left out (P7). It learns live only: the recorder is not read.
- **What it cannot know.** How a room warms on a cold day against a mild one: the building's
  boiler sends hotter water when it is cold outside, so the model is one rate per room at every
  outdoor temperature. Each warm-up records the outdoor mean where `outdoor_temperature` is
  configured, for a later judgement; nothing uses it. Nor how warm the room's air is in a room
  without a room sensor: there the thermostats' own reading next to the radiator counts, in
  steps of 0.5 K, which reaches the comfort temperature before the air does. So such a room
  learns and shows, and is pre-heated only with `preheat: true` in its entry; without it, it
  shows `waiting` with `no_room_sensor` when a pre-heat would be due. Adding a
  `temperature_sensor` forgets its warm-ups, and it learns again on the sensor (P11).
- **The boiler's night, found by itself** (P6). A boiler with a night setback gives an open
  valve no heat for a time; nobody has to know when. A warm-up that a pre-heat began early and
  whose first rise came more than 20 minutes later than the room's usual first rise shows a time
  without heat: from `max_lead` before the comfort start to when the heat arrived, rounded to 5
  minutes, is the room's no-heat time, and later pre-heats start at its end instead of in it. A
  room has one: a late warm-up at another time of day leaves it alone, and it grows no longer
  than `max_lead` and 4 hours together. A late warm-up's time that does not overlap it is kept
  as the room's other time, and when a second one shows that time within 14 days, it takes the
  room's time's place if that time applies to nothing yet (found once with its end after the
  comfort start) or was forgotten, or if no late warm-up has shown it for 28 days (its probes
  rose in time, or the room is no longer pre-heated at that time of day); so one odd evening
  cannot keep a room from learning the boiler's night. One room's no-heat time is that room's (a stuck valve pin, say); once two
  rooms have times that overlap, the home has one, which applies to every room, also one that
  found none. Any room's warm-up that rose in time inside a no-heat time ends it there. Every 14
  days a pre-heat starts up to 30 minutes before the end to see whether the boiler now starts
  earlier (a probe; anywhere in a time shorter than that), and while it rises in time it does so
  again the next morning. The sensor's attributes `no_heat` and `earliest_start` show what it
  found, and the owner is told when a no-heat time first applies and when the time from which
  the radiators heat moves by 15 minutes or more. Since pre-heats find it, nothing is found
  while `switch.cave_preheat` is off. `heat_hours` is only an override for a home that knows its
  boiler's hours; the owner's does without.
- **A radiator that is always slow.** A room whose radiator always gets its heat late, at the
  end of a long pipe, say, learns its usual first rise only from warm-ups begun at the comfort
  start (or at the end of a no-heat time), never from one begun early in the night. So its slow
  first rise is its usual one and is not taken for the boiler's night; it needs only a few
  comfort starts that the schedule began, which the plain schedule brings every day while the
  room is learning. Once learnt, the usual first rise is kept while too few of the warm-ups the
  room keeps count for it, so a room pre-heated every morning for months keeps it too.
- **A test morning, if you want to know the boiler's day.** Not needed, the pre-heat finds it;
  but to see it at once: set the living room's thermostat to comfort by hand at about 03:00
  (`climate.cave_living_room`, the override ends by itself after `override_max`), and the next
  morning find in Home Assistant's history of the room's temperature when it first rose
  clearly. In the simulator the radiators give heat 12 to 22 minutes before that on a FRITZ!
  thermostat's reading, as the owner's home showed about 15, and 30 to 43 minutes before on a
  room sensor's; a real room may differ.
- **Doubtful** (P8): a room is not pre-heated, and runs its plain schedule while it goes on
  learning, while its warm-ups scatter too much (`scatter`), more than a third of its last 12
  did not get warm within 4 hours (`not_reached`), its last three pre-heats each came more than
  30 minutes late (`late`, cleared after three new usable warm-ups), or it settles more than
  1 K below its comfort temperature (`low_level`; a FRITZ! thermostat with a room sensor may
  need its offset set, `docs/bluetooth-sensors.md`, part 6). Each is checked every day.
- **The sensor** `sensor.cave_<room>_preheat` shows `learning`, `doubtful`, `waiting`
  (ready, and nothing to do now, or held back, with the cause), `planned` (a comfort start within
  `max_lead`, with the start the room's temperature now gives), `preheating`, or `off` while the
  switch is off, with the start it would have taken. Attributes: `basis` (`room_sensor` or
  `thermostats`), `samples`, `minutes_per_kelvin`, `reach_level`, `no_heat` (each
  `"HH:MM-HH:MM"`), `earliest_start`, `next_comfort`, `start`, `lead` (minutes), `because`, and
  `warmups`, the last 14 warm-ups (`start`, `comfort_start`, `reached`, `minutes`, `late` in
  minutes, negative when early, `outdoor`, `basis`, `result`: `sample`, `outlier`,
  `not_reached` or the cause it was not learnt from). The recorder keeps neither `lead`,
  `minutes_per_kelvin` nor `warmups`; the sensor writes a state only when what it shows changes,
  `lead` aside, and a `start` that alone moves at most once every 5 minutes, so that one comfort
  start leaves at most 30 states in the recorder.
- **Notifications** (P9) go through `script.cave_notify`, or as a persistent notification while
  that script does not exist, titled "Heating pre-heat", with the id `cave_heating_preheat`: once
  when a room has learnt, with the lead it would take for its usual rise; once when it becomes
  doubtful, with the cause, also when it is doubtful as soon as it has learnt (then that it has
  learnt follows once the doubt has gone); once when it is ready again; and the no-heat times above, one message
  for every room they concern. A single pre-heat and a probe are not notified.
- **Switching it off** (P10): `switch.cave_preheat` off in the dashboard's header or the app
  ends a pre-heat that runs and starts none, while the rooms go on learning and showing. It is
  off the first time it appears, so that what it would do can be watched first. One room is left
  out with `preheat: false` in its entry: it has no sensor and forgets what it recorded. Without
  the `preheat` block nothing of it exists, and what it stored is forgotten.
- **Nothing new leaves the home** (P12): it reads only states Home Assistant holds, asks no
  forecast and works without the internet and without an outdoor temperature. The warm-ups are in
  the state file, in every backup and in the integration's diagnostics, there without whether
  someone came home, the comfort start each served and the cause a discarded one was discarded
  for ([Diagnostics](#diagnostics)).
- **Costs and insights**: an hour of pre-heat counts as wanted on, at its target, in the costs'
  counters, and as the comfort temperature's hours in the calculator (`docs/costs.md`); the
  insights count it as calling for heat by the same rule as comfort.

## The window-open reminder

Concept section 5.10 has the rules W1 to W12 and the reasons; in short:

- **Which rooms** (W1): each room with `windows` reads them. A room without `windows` reads its
  `window_detection` only with `detection: true`. A room with `window_reminder: false`, or with
  neither, gets no reminder. Each entry of `other_rooms`, a room without a thermostat, reads its
  `windows` and gets reminders and nothing else: no entity, no window pause, no card. A contact
  named there that Home Assistant does not have, a typo or a renamed device, gets the repair
  notice "Badezimmer: binary_sensor.… does not exist" under **Settings**, **Repairs**, as a
  room's entity does (see "Repair notices"), because such a room has no problem sensor to tell
  of it.
- **An opening** (W2) begins when a contact of the room turns `on` while none was, and ends when
  all are `off`. While none is `on` and one is unavailable, unknown or missing, the window is not
  known and the opening goes on, so a contact that drops out for a minute is still one opening;
  a reminder that falls due meanwhile waits for a contact to be `on` again. The times count from
  the contact, not from the window pause. With several contacts in a room, one that stays
  unavailable or missing keeps the opening going after the others are closed: when one is opened
  again, even hours later, it is the same opening, so the reminder that was due comes at once,
  with the time since the first opening ("open for 9 hours and 59 minutes, since 07:13"), and
  counts towards the same three. A contact that does not exist is reported as below.
- **Reminders** (W3): the first `delay` after the opening began, each next one `repeat_every`
  after the last one sent, at most 1 + `repeats` (with the defaults at 20, 50 and 80 minutes);
  the last says so. Then nothing until the window has been closed and opened again. Closing it
  removes the notification from the UI and, when one was sent, from the phone app (W8, below);
  it pushes no message of its own.
- **From the thermostat's detection** (W4, W4a), only with `detection: true`: one reminder,
  `delay` after the detection began, which asks rather than states, because the detection cannot
  tell whether the window is still open. It is not sent when the room's fresh
  `temperature_sensor` reads at least 0.5 K above its lowest since the detection began (the room
  warms again, so its window is closed). It stays in the UI until it is dismissed.
- **Only when it matters** (W5): not while the outdoor temperature is `colder_than` or warmer
  (without `outdoor_temperature`, or while it has no value, every day counts as cold), not while
  the home mode is `off`, not while the room is switched `off`, not while
  `switch.cave_window_reminder` is off. A reminder from contacts that falls due meanwhile waits
  and goes out at once when nothing holds it any more and the window is still open; it is not
  counted until it is sent. One from the detection is dropped.
- **Leaving** (W6): presence changes no reminder. When the home becomes away, one message names
  every room with a contact `on` now whose reminders W5 lets through (`on_leaving`).
- **Restarts** (W7, W9): the openings, the reminders sent and when the next is due are kept in
  the state file. At the start a kept opening goes on while a contact is `on`; a contact `on`
  without one begins an opening at the start, whose text says "since at least". The last reminder
  of each opening is shown again in the UI, without a push. A reminder that fell due while Home
  Assistant was stopped goes out once at the start, if the window is open and W5 lets it through.
  A kept start of an opening more than a minute ahead (stored by a clock that was ahead) counts
  as the start, as an opening begun then ("since at least", its first reminder `delay` after it
  if none was sent), and a next reminder due further ahead than the longest of `delay`,
  `repeat_every` and the 15 minutes of "Remind me in 15 min", and a minute, is due at that bound;
  either is logged as a warning.
- **It changes nothing** (W11): no command to a thermostat, no change of a room, mode or
  schedule.
- **The guess from the room sensor** (W13 to W20, below): with `guess: true`, a room with both
  sensors and no contact gets one notification when its air becomes drier as with a window open.
- **Buttons on the phone** (W12): when `input_text.cave_notify_service` names the Home Assistant
  phone app's notify action, each reminder from contacts carries "Remind me in 15 min" and "Stop
  reminding", the last one of an opening only "Remind me in 15 min". The first makes the next
  reminder due 15 minutes after the press (after the last reminder: one more); the second sends
  none more until the window has been closed and opened again; the later press wins. Both are
  kept in the state file with the opening. A press of an opening that has ended, of a room the
  reminder no longer covers, or of another app does nothing. The detection's reminder, the
  leaving message and a reminder shown again after a start carry none.

**What it sends.** Through `script.cave_notify`, or as a persistent notification while that
script does not exist, with the title "Window open", one notification per room with the id
`cave_heating_window_<room id>` (each repeat replaces it in the UI and goes to the phone again),
and the leaving message with the id `cave_heating_windows_away`. Each goes to the script with its
id as the field `tag` too, so that on the Home Assistant phone app a repeat replaces the last one.
Its removal (the closing, a guessed closing, a room no longer covered, the block removed) goes
through `script.cave_notify_clear` with the id as `notification_id` and `tag`, which removes it
from the UI and, on the phone app only, from the phone, but only when the integration sent the
room's notification since it was set up (a reminder shown again in the UI after a restart counts,
since its phone copy came before the restart); otherwise, and while that script does not exist,
it is dismissed from the UI alone. So a window closed before its first reminder sends nothing to
the phone. The texts, with ", and it is
3 °C outside" left out while there is no outdoor temperature:

| When | Text |
|---|---|
| From contacts | `Bad: a window has been open for 20 minutes, since 07:12, and it is 3 °C outside. Close it once the room is aired.` |
| The last | The same, ending `This is the last reminder until it has been closed.` |
| An opening begun at a start | `Bad: a window has been open since at least 07:12, when Home Assistant started, and it is 3 °C outside. Close it once the room is aired.` |
| From the detection | `Bad: the thermostat noticed an open window at 07:12, 20 minutes ago, and it is 3 °C outside. It cannot tell whether the window has been closed since: if it is still open, close it.` |
| On leaving | `A window is still open: Badezimmer since 07:12, Bad since 09:40.` |

The buttons (W12) reach the script in its field `actions`, which sends them to the phone app only
(`homeassistant/packages/cave_notifications.yaml`): "Remind me in 15 min" as
`CAVE_HEATING_WINDOW_SNOOZE:<room id>|<opening>` and "Stop reminding" as
`CAVE_HEATING_WINDOW_STOP:<room id>|<opening>`, `<opening>` being the opening's start in whole
seconds since the Unix epoch. The integration listens to the app's event
`mobile_app_notification_action` and acts only on these two.

A duration of an hour or more reads "1 hour and 20 minutes"; the temperature is rounded to a
tenth.

**"Window left open".** While `switch.cave_window_reminder` is on or off, the notification
package's "Window left open" leaves out the rooms in its attribute `rooms`, so that a room with a
contact is not told twice. While the switch is unavailable, or without `window_reminder`, it works
as before for every room (W10).

**Switching it off.** For everything, `switch.cave_window_reminder` on the dashboard or in the
app; for one room, `window_reminder: false` in its entry, or its entry removed from
`other_rooms`; for one long airing, the room switched `off`. A reminder that falls due while the
room is off waits: when the room is switched on again and the window is still open, it goes out at
once. Removing the block removes the switch and every reminder's notification, and brings back
"Window left open" as it was.

### The window guessed from the room sensor

Work package 56 (concept section 5.10, W13 to W20). In the cold half of the year the outdoor air
holds less water than a heated room's, so an open window lowers the room's dew point whatever the
radiator does to the temperature, and once the window is closed the room's own moisture lifts it
again. With `guess: true` a room without a contact is guessed for from its room sensor's
temperature and humidity. The first stage only tells: one notification, removed when the guess
sees the window closed. Its defaults are set from the owner's 18 recorded airings
(`docs/reviews/window-guess-recordings.md`).

- **Which rooms** (W13): with `guess: true`, a room's sources are its contacts, else its room
  sensor's guess, else, with `detection: true`, its thermostat's detection. A room of `rooms` or
  of `watched_rooms` with both a `temperature_sensor` and a `humidity_sensor` and no contact is
  guessed for, unless its entry says `window_reminder: false`. A contact always wins: a room with
  one under its `windows`, or a watched room with an entry of `other_rooms` of its id, is never
  guessed for, also while the contact is unavailable.
- **The dew point and its median** (W14): each change of either sensor gives the room's dew point
  with the mould guard's formula, held until the next change; a reading not known (unavailable,
  unknown or out of range) for less than 10 minutes is held through. The median over the last
  5 minutes weighs each dew point by how long it was held, so a burst of a minute (a person at the
  sensor, steam through a door) does not count. It is evaluated at each change and once a minute.
- **An opening** (W14a) begins when the median is `guess_fall` (1.1 K) or more below its highest
  within `guess_within` (90 minutes). After a guessed closing only the level begins anew; at a
  start of Home Assistant, at a reload that gives the room the guess or other sensors, and after
  a break, the readings begin anew too, and no opening begins in their first 5 minutes.
- **A door is not a window** (W14b): beside the fall of W14a, an opening begins only when the median
  is `guess_below` (0.3 K) or more below the lowest median within `guess_baseline` (2 hours) before
  the highest one (the room's level before a rise), or has fallen `guess_deep` (2.5 K) from the
  highest. Opening the door of a room whose air a shower or a hood made wetter lets the moisture
  out and the dew point falls back to that level, not below it; an open window takes it below. Without a rise before the highest
  value the lowest is the highest itself, and the rule changes nothing. A window opened
  right after a shower is guessed later than before (the median must pass the level first). The
  lowest medians are kept per minute, as far back as `guess_within` plus `guess_baseline`, and
  begin anew where the highest ones do, so a restart starts without them and behaves as before.
- **Closed** (W15): when the median has risen `guess_recover` (0.3 K) above its lowest since the
  opening began.
- **One notification** (W16), at once when the opening is guessed, with the title "Window may be
  open" and the room's id `cave_heating_window_<room id>`; removed from the UI and the phone app
  when the opening ends, no message of its own. Not while W5 holds reminders back (the switch off, the home mode `off`, the
  room switched `off`, or `colder_than` or warmer outside), and then not later either; no room
  gets a second within 30 minutes of its last. No reminders of W3, no buttons, no line in the
  leaving message (W18), and a guessed room is not in the switch's attribute `rooms`.
- **Rooms that share their air** (W16a): a room of a `guess_shared` group whose opening begins while
  another room of the group has a notified opening, or less than `guess_shared_hold` (20 minutes)
  after one ended (closed, or dropped as stale; whatever that room's opening is by then), tracks it
  as always but does not notify. If its opening closes meanwhile, nothing is ever sent for it; if it
  is still open when nothing holds it any more, it is notified then, with the fall to its lowest
  median, the minutes from the level to now and the outdoor temperature now. W5 is judged only
  at that moment (if it does not let it through then, nothing is ever sent for the opening; a short
  time without it while waiting loses nothing), and after a break only once the median holds 5
  minutes of readings. Only a notified opening holds: one held back by W5 or the 30 minutes, and
  one that waits, hold nobody. When two rooms begin together the first in the order of the file
  (`rooms`, then `watched_rooms`) is notified. The text of a room in a group ends "if a window is open
  here or in Dining Room, close it once the room is aired."; a room in no group keeps its text. A
  reload keeps the readings, the openings and the end of the last one, and takes the groups at once.
- **Not known** (W17): a reading not known for 10 minutes or more is a break: no opening begins,
  one goes on through it, and the readings begin anew when it ends. A sensor whose device was last
  heard from `sensor_stale` (3 hours) ago drops the opening and removes its notification, without
  a message.
- **It changes nothing** (W19): no window pause, no command, and nothing counted by the insights,
  the pre-heat or "Window left open".
- **Restarts and reloads** (W20): nothing of the guess is kept; a restart begins with no
  readings and no opening, and its notification is not shown again. A reload keeps a room's
  readings and opening while it is still guessed for with the same two sensors.

The notification, with ", and it is 3 °C outside" left out while there is no outdoor
temperature; the fall is to a tenth, and the minutes are from the last moment the median had the
level it fell from:

| When | Text |
|---|---|
| A guessed opening | `Bad: the air in the room has become drier, its dew point 1.2 K lower than 52 minutes ago, as when a window is open, and it is 3 °C outside. This is a guess from the room sensor: if a window is open, close it once the room is aired.` |

**What the guess cannot know** (concept section 5.10). A short airing with people in the room or
the radiator heating against it may barely move the dew point: two recorded wide-open airings of
6 and 8 minutes and a tilt closed after 25 minutes began none. A door to a cold room or a
stairwell dries a room as a window does and is guessed as one, which is why the text asks, and
why a room without a window, such as a hallway, is left out with `window_reminder: false`. A
shower's moisture leaving through an open door may be guessed as a window. Mild, damp weather
barely lowers the dew point, and from `colder_than` on nothing is sent anyway. A person who comes
in while a guessed window is open can end the guess early. A restart forgets the guess, and a
room without a humidity sensor has none.

**Switching it off.** `guess: false` (the default), or the key removed, turns the guess off and
removes every guessed opening's notification on the reload; `window_reminder: false` in a room's
or watched room's entry leaves that room out; `switch.cave_window_reminder` off sends nothing, as
for the reminders.

**What the detection can and cannot know.** A FRITZ! thermostat's "Open window detected" starts
when the thermostat measures a fast fall in temperature, and ends when the window mode's time set
in the FRITZ!Box is over, whether the window has been closed or not. A tilted window may never
start it. So its reminder can only ask whether a window opened at 07:12 is still open. A window
contact (`docs/bluetooth-sensors.md`, `docs/pairing.md`) tells when the window was closed, and
under the room's `windows` it also makes the window pause exact.

## The note of what is open or on

With `leaving_note:` in `heating.yaml` (concept section 5.18, rules J1 to J16), one message says
what is still open or on once the home has been left. If nothing is, nothing is sent. It switches
nothing.

- **When.** All entities of `presence` have said "not home" for `after` (10 minutes by day, the
  `away_delay` from 22:00 to 06:00), or the home mode is set to `away` from `auto` or `off`
  ("Leaving now"), when it goes at once. It goes once for each departure; the next one counts after
  10 minutes back at home. A holiday holds nothing back.
- **What.** Rooms with a window contact that says open ("Window open: Room A."), rooms where it may
  be open (a silent contact, the guess or the thermostat's detection: "Maybe open: Room B."),
  running machines of the laundry ("Still running: Dryer.") and the entries of `also` that are
  `on` ("On: TV."). Title "Open or on", button "Open dashboard". The text never says that nobody is
  home. No message does not mean that everything is closed.
- **What it replaces.** While the block exists, the window reminder's message at leaving is not
  sent, also with the note's switch off, and the next reminder for a room the note named comes at
  the earliest `repeat_every` later. Without `recipients`, a room reminded in the last 15 minutes is
  left out.
- **Removed** when somebody returns, when the home mode is taken back from `away`, when nothing it
  names holds any more, and after 12 hours. If something of `also` is on at "Leaving now", the note
  waits 30 seconds, so that a TV that "Everything off" switches off is not named.

To switch it off: `switch.cave_leaving_note`, or remove the block.

The diagnostics keep only whether the switch is on: the rest of its state says when somebody was
at home.

## Holiday mode

Concept section 5.11 has the rules H1 to H11 and the reasons; in short:

- **Two sources** (H1, H4). On the dashboard, the two dates and `switch.cave_holiday`. From a
  calendar, with `holiday.calendar`: every event whose title contains `holiday.title`, case
  ignored; events that overlap or touch are one holiday, and an all-day event runs from midnight
  to midnight. An all-day event ends at the midnight after its last day, so its warm-up begins
  at the latest the lead before that midnight, in the evening of its last day: for the day of the return use a
  timed event that ends when you arrive, or set the end on the dashboard. The calendar is read at the start, after a
  reload, whenever its entity writes its state and every 15 minutes, 60 days ahead; a read that
  fails changes nothing, and after a day of them the notice `calendar_unread` says so. When both are
  in effect, the dashboard's wins.
- **The holiday** (H2). From its start every room is at `number.cave_holiday_temperature`, preset
  `away`, reason `holiday`, whatever presence, the schedule and the pre-heat say, also while
  someone is home and with the home mode `away`; not in a room with `follows_away: false`,
  which follows its schedule throughout the holiday and its warm-up. The home mode `off`, a room switched `off` and a
  window pause still turn the radiators off; a boost or an override wins until it ends. With
  `mould` and its switch on, the mould protection keeps a room at risk at its temperature (16 °C)
  rather than the holiday's ("The mould guard" below).
- **The warm-up for the return** (H3). With `switch.cave_holiday_warmup` on, from the end less
  `number.cave_holiday_warmup_lead` at the latest, each room is at its own comfort temperature,
  whatever its schedule says at that hour, preset `comfort`, reason `warmup`, also while nobody is
  home, until `wait_after_end` after the end.
- **Earlier when a room needs it** (H3). With `preheat` in the file, also while
  `switch.cave_preheat` is off, the warm-up begins as soon as a room needs longer than is left
  until the end by what it has learnt: the dead time, its rate times the kelvin missing to comfort,
  the margin, and the no-heat times in between. That is at most 12 hours before the end; a longer
  lead set by hand stays as set. The home begins together, at the earliest any room needs. A room
  asks for nothing earlier while it has not learnt enough or its model is doubtful, while its
  temperature is unknown or comes from another thermometer than it learnt on, while it or the home
  is `off`, or with `follows_away: false`. A room with a window open asks too.
- **Once begun, it stays begun** (H3, H10) for that end: when the rooms get warmer, a sensor drops
  out, Home Assistant restarts, or the clock steps back to within 14 hours of the end (or a longer
  lead and 2 hours). An end that is moved is reckoned anew: a holiday lengthened during its warm-up
  may go back to the holiday temperature until its new time. So is a holiday that is taken away and
  set again, by its switch or in the calendar.
- **The end** (H5). Someone home during the warm-up (`binary_sensor.cave_home_occupied` on) ends
  every holiday in effect at once, also a longer one from the calendar under the dashboard's, and
  the rooms follow their schedule again; someone home before the warm-up ends nothing. One reading
  of "home" is enough, and the holiday stays ended when it changes back: a presence entity that is
  unavailable for longer than `presence_unavailable_grace` counts as home, so a phone or router
  that drops out during the warm-up ends the holiday as a return would. Without `presence` nobody
  is ever known to be home, and the warm-up runs until `wait_after_end` after the end.
  `button.cave_end_holiday` ends a holiday at once. The dashboard's holiday turns its switch off
  when it ends; one from the calendar that was ended early stays ended unless its end changes in
  the calendar.
- **Shortening a calendar holiday** (H4, H5). A shorter holiday on the dashboard ends the
  calendar's longer one under it only when someone is home during its warm-up. Without
  `presence`, or with nobody home by `wait_after_end` after the dashboard's end, the dashboard's
  holiday is over then and the calendar's takes over again at the holiday temperature: press
  `button.cave_end_holiday` ("End holiday") on the return, or shorten the event in the calendar.
- **Known by its end** (H5). A holiday from the calendar is known by its end, the return. If one
  was ended early and a new, separate event ends later at exactly the same moment (with all-day
  events: on the same last day), the new one counts as ended too: it never acts and is not shown
  as planned. Move its end in the calendar, by a minute is enough, and it acts again.
- **Refused** (H9): switching the holiday on without both dates, with the end not after the
  start, or with an end already past; while it is on, a date that puts the end before the start.
  A holiday from the calendar first read after its end does nothing.
- **It changes nothing else** (H8, H11): never the home mode, a room's mode, schedule or
  temperatures. Without the block, or with it and no holiday set or in the calendar, every room
  does what it did before. Removing the block removes the entities and forgets what was set.

**What it sends.** One notification per holiday when its warm-up begins, and one when a holiday from
the calendar begins while someone is home (`binary_sensor.cave_home_occupied`; with guest mode, a
resident), through `script.cave_notify`, or as a persistent notification while that script does not
exist, with the title "Heating" and the id `cave_heating_holiday`, neither twice for one holiday,
also across a restart. The second waits from 22:00 until 08:00, since an all-day event begins at
midnight, and comes then if the holiday still acts and someone is home. A locked phone shows it to
anybody, so it names no holiday and no time; the holiday's card on the dashboard shows until when it
lasts. On the Home Assistant phone app it carries the button **Open dashboard**, a link to the
heating dashboard's start view (`/cave-heating/rooms`); the holiday's card, one tap further on
"More", moves the end of a late return or sets a holiday again; it changes nothing itself:

| When | Text |
|---|---|
| A holiday from the calendar begins with someone home | `Somebody is home, but the rooms are being kept cooler. If you do not want that, end it on the heating dashboard under "More".` |
| The warm-up begins | `The warm-up has begun.` |
| Someone is home as it begins | `The rooms follow their schedule again.` |

**Setting one.** On the heating dashboard's holiday card (`docs/dashboard-and-notifications.md`):
the start, the end, then the switch. Or an event in the calendar named in the file, which needs
nothing on the dashboard. Do not use the FRITZ!Box's own holiday setting as well: the thermostats
would follow two masters.

**The calendar.** Give the holidays a calendar of their own that holds nothing else, and let only
the people who live in the home write to it: every matching event in it sets the heating. Turn off
that invitations are added to it by themselves (in the calendar's own settings), so that only what
you entered is in it. The simplest is Home Assistant's own integration **Local calendar**
(Settings › Devices & services › Add integration): its events are entered on Home Assistant's
Calendar page, stay on the server, and it takes no invitations. When one of its holidays begins
with somebody home, a message says so and where to end it (above).

**Diagnostics.** The download redacts whether a holiday is set, its dates, those read from the
calendar, which of them have begun and when a warm-up began, as it redacts presence: they say when the home is empty ([Diagnostics](#diagnostics)).

## On our way

`switch.cave_on_our_way` (concept section 5.21, rules Z1 to Z9) warms the rooms for whoever is coming
home, pressed on the dashboard from wherever they are. It needs no key: it is there in every home
with `presence` and at least one room without `follows_away: false`.

- **On**, every room that follows away is at its own comfort temperature at once, preset `comfort`,
  reason `warmup`, as in the warm-up of a holiday's return, also in a holiday whose end is days off.
  A window, a room or the home that is off, a boost, an override and the mould protection rule as
  there. The home mode, `binary_sensor.cave_home_occupied` and `sensor.cave_holiday` do not change,
  so lamps, camera, TV, notes and reminders go on as in an empty home.
- **It ends at the arrival**, when an entity of `presence` that was not home at the press says home:
  the home mode `away` becomes `auto`, a holiday that was in effect at the press ends, and the rooms
  follow their schedule. Each entity counts by itself. A phone that was home at the press
  arrives only after `away_delay` of "not home", so one that drops off the Wi-Fi asleep does not; a
  tracker that was only lost, however long, does not either; a holiday that began after the press goes on.
- **After six hours** without an arrival everything is as before: away, or the holiday with its dates
  and its warm-up, also with a phone at home that did not arrive.
- **Taken back** by switching it off, by the home mode `away` or `off`, and by guest mode going on.
- **Refused** while the home mode is `off`, while guest mode is on, and while the home is not set
  back.
- It sends no message. It is kept across a restart, and no change of the server's clock makes it
  last longer than six hours from then.

## Guest mode

With `guest_mode:` in `heating.yaml` (concept section 5.19), one helper of yours says that a guest stays:

```yaml
guest_mode:
  entity: input_boolean.guest_mode   # yours; it may also be a room's schedule
  # remind_after: 3                  # days from 1 to 14
  # recipients: [notify.mobile_app_phone]   # without it, the phone of input_text.cave_notify_service
  # ask_new_devices: true            # a new phone on the Wi-Fi asks
```

- While it is on, `binary_sensor.cave_home_occupied` is `on`: rooms, lamps, cooling and the camera behave as with somebody home. It switches no device itself.
- A room with `guest_mode: false` follows the residents: it goes to the away temperature once they have been gone for `away_delay`, also while a holiday waits, never to the holiday temperature or into its warm-up then, and an override set in it meanwhile waits for them. Its window pause and mould protection work as ever, its lamps and cooling are not touched.
- "Leaving now" (`away`) is refused while it is on; switching it on in a home that is `away` sets `auto`. A holiday waits, shown as planned, and begins when guest mode goes off; only the residents, the entities of `presence`, count as coming home during its warm-up.
- When the residents have been gone for 10 minutes (from 22:00 to 06:00 for `away_delay`), one message says that guest mode is on. At most one a day, never lost, only later: if the day's message has been used and the residents are still gone while guest mode is on, it comes at 08:00 the next morning, once, and never between 22:00 and 08:00; a phone that is back or guest mode going off cancels it. It is removed when a phone is back or guest mode goes off.
- Once it has been on for `remind_after` days, a reminder comes from 18:00 to 21:00, and again after as many days, whoever is home. It is removed when guest mode goes off.
- Switched off in an empty home, the away delay begins at that moment.
- A helper that is unavailable or gone keeps its last reading; a repair notice says so.
- The block needs neither `presence` nor `holiday`. `entity` is an `input_boolean` that does not start with `cave_` and is not listed in `presence`.

**A new phone asks** (`ask_new_devices: true`, default `false`; rules G13 to G17): when a router integration creates the `device_tracker` of a client it has not listed before that is a phone (by its names and its address), one message (`cave_heating_guest_question`) asks whether a guest stays and names the phone. It switches nothing, enables no tracker and keeps only a keyed hash of the address and a date (the name is read from the registry when it asks); the diagnostics do not include it. What counts and what a household needs for it: [docs/phone-and-remote.md, "Guests"](../../docs/phone-and-remote.md#6-guests).

**A helper that stands in `presence` today:** install the release first, which alone changes nothing. Then, in one edit, take the helper out of `presence` and add the block, and run `./cave apply`, also while the helper is on.

**Going back by hand** to a release without guest mode: take the block out first, such a release refuses it by name.

## Public holidays and days off

With `days_off:` in `heating.yaml` (concept section 5.20, rules DO1 to DO8), the rooms follow the
Sunday of their schedule helper on a public holiday from Monday to Friday and on a day chosen with
`switch.cave_day_off_today` or `switch.cave_day_off_tomorrow`.

- **Every reader follows**: comfort and eco, the end of an override, and the pre-heat, which on the
  evening before already plans for the Sunday's start. Everything that comes before the schedule
  (away, a holiday, a boost, a window) is unchanged.
- **Over midnight** a period belongs to the evening it began in, until 04:00 at most: a day off begins
  with what the evening before brings, and the Sunday evening's rest runs into the day after.
- **What is not known is the ordinary weekday**: a calendar that never answered, a week that was never
  read. What was read before stands while neither answers, also across a restart; a calendar that
  cannot be read for a day is told in the notice `calendar_unread`.
- **The public holidays** are read from the calendar at the start, after a reload, when it changes and
  every 15 minutes, 60 days ahead. Only all-day events count.
- **Rooms without a schedule helper** (an `input_boolean`, a `binary_sensor`, no schedule) have no
  Sunday and stay as they are.

To end it, remove the block; the chosen days are forgotten with it.

**Diagnostics.** The download holds only which helpers' weeks were read, and with the block it leaves
out of the pre-heat which comfort period is heated for: a day off says that somebody is at home by
day ([Diagnostics](#diagnostics)).

## The mould guard

Concept section 5.12 has the rules M1 to M13, the physics and its sources; in short:

- **Which rooms** (M1): each room with a `temperature_sensor` and a `humidity_sensor`, unless it
  says `mould: false`. The thermostats' own readings are never used.
- **The risk** (M2 to M5): from the two sensors while they are fresh (`sensor_stale`, as the room
  sensor), and the outdoor temperature: `sensor.cave_outdoor_temperature` while
  `outdoor_temperature` is configured and has a value, otherwise the month's long-term mean in
  Germany less 5 K (-4.1 °C in January). The coldest wall's surface is at outdoor +
  `surface_factor` × (room − outdoor), never warmer than the room; its humidity is the room air's
  vapour pressure over the saturation pressure at that temperature (the Magnus formula of the WMO).
  `high` from 80 % at the surface, `elevated` from 70 %, `low` below; a level is left only 5 points
  below where it begins.
  Configure `outdoor_temperature` (the table of the file, above) with the guard: the assumption
  errs on the cold side, and in January it makes 20 °C and 51 % in a room already `high` (about
  81 % at the wall), which with 5 °C outside would be `low` (about 68 %).
- **Without readings** (M6): the sensor is unavailable; the last level is kept for
  `sensor_stale` after the last reading, then forgotten.
- **The notification** (M7): "Mould risk", once a room has been `high` for `high_for`, through
  `script.cave_notify` with the id `cave_heating_mould_<room id>`, and one more when it is no
  longer `high`. On the phone it carries "Open dashboard", which opens the room's page of the
  heating dashboard. For example:

  > Schlafzimmer: risk of mould for 2 hours. On the coldest spot of its outer walls the humidity
  > is about 86 % (17.5 °C and 64 % in the room, dew point 10.6 °C, 2 °C outside). Air the room
  > briefly with the window wide open, and heat it to at least 16 °C.

  > Schlafzimmer: the risk of mould is over. On the coldest spot of its outer walls the humidity
  > is about 74 % now.

  Without an outdoor temperature the text says "an assumed -4.1 °C outside"; with the protection
  on it ends "...wide open; the mould protection heats it to at least 16 °C until the risk is
  low."
- **The protection** (M9, row 4a of concept section 5.3): while `switch.cave_mould_protection` is
  on, a room needs protection once it has been `high` for `high_for`, as for the notification,
  until it is `low`, and meanwhile eco, away, the schedule and a holiday do not set it below
  `number.cave_mould_protection_temperature`; its reason is `mould`, its preset theirs. A shower's
  spike raises nothing. A boost, a hand change, the window pause, a room switched off and the home
  mode `off` win; the holiday's warm-up is at comfort, so it is raised only where comfort is set
  below the protection temperature.
- **Restarts** (M8, M12): each room's level, the time of its last reading, since when it has
  been `high`, whether it was notified and whether it needs protection are kept in the state
  file; a notification shown is shown again in the UI, without a push. A kept time of the last
  reading or of since when it is `high` more than a minute ahead (stored by a clock that was
  ahead) counts as the start, with a warning in the log, so it neither keeps a level for days nor
  holds the notification and the protection back.
- **A weather warning** (M13): while a warning of storm, thunderstorm or rain of level 2 or above
  is in force, no new "Mould risk" or "High humidity" is sent; they come afterwards if their reason
  still holds, at the latest 24 hours after they were first due. One that stands stays. Levels,
  sensors and the protection are untouched. While
  `sensor.cave_weather_warnings` is unreadable (after a start, or while `cave_dwd` reloads) they
  wait up to 5 minutes for it, if it exists.
- **"High humidity"** (M11): the notification package leaves out the rooms of the switch's
  attribute `rooms` while the switch is on or off; every other room, and every room while the
  switch is unavailable or missing, is told as before.
- **A room without a thermostat** (`watched_rooms`, below) with a `humidity_sensor` takes part as
  a heated room does: the same sensor, levels and notifications, in the switch's `rooms` after the
  heated rooms. It is never protected, since nothing can heat it, and its notification ends
  "...wide open, and warm it to at least 16 °C by other means: the heating has no thermostat in
  it.", with the switch on or off; its "Open dashboard" opens the start view, as it has no page.

`sensor.cave_<room>_mould_risk` has the attributes `dew_point`, `surface_temperature` (°C) and
`surface_humidity` (%), each to a tenth; `temperature` and `humidity`, the readings used;
`outdoor` (°C) and `outdoor_assumed` (true while the outdoor temperature is the assumption);
`high_since` (ISO time or null) and `protection` (whether the room needs protection now).

To switch it off: `switch.cave_mould_protection` off ends the protection and keeps the
notifications; `mould: false` in a room's entry leaves the room out; removing the block removes
the entities, the notifications and what was stored, and brings back "High humidity" for every
room.

### Rooms without a thermostat

Work package 51 (concept section 5.1). A bathroom or a hallway with only a temperature and humidity
sensor, such as a Bluetooth one (`docs/bluetooth-sensors.md`), is listed under `watched_rooms`
rather than `rooms`, which needs a thermostat:

```yaml
watched_rooms:
  - id: hallway
    name: Hallway
    temperature_sensor: sensor.hallway_temperature
    humidity_sensor: sensor.hallway_humidity    # optional
```

Such a room is watched and never heated. It has no `climate.cave_<room>`, no reason, problem or
window sensor, no schedule and no target, and the home mode, away, the holiday, the summer mode,
the pre-heat, the insights, the window-open reminder (but for its guess, below), the thermostats'
limits and the costs do not know it. It gets:

- `sensor.cave_watched_rooms` (above), which lists it for the notification package. "High
  humidity" reads its `humidity_sensor` itself, with the same limits as a heated room's, the same
  hour without a reading before an entry ends, and the mould guard's exclusion (M11).
- With `mould`: its `sensor.cave_<room>_mould_risk` and the guard's notifications, without the
  protection (above). The sensor belongs to a device of the room, model "Room without a
  thermostat", in the area named like the room.
- With `window_reminder: {guess: true}` and a `humidity_sensor`: the guess's notification when
  its air becomes drier as with a window open ("The window guessed from the room sensor" above),
  unless its entry says `window_reminder: false`, as a hallway's should.
- A read-only line in the dashboard's start view after the heated rooms: its temperature sensor
  named like the room, with its humidity sensor beside it; on "More", its temperature sensor
  after the heated rooms' lines in the 24-hour graph. Its sensor's battery and availability
  are in the maintenance view and the notifications as every device's are.

Its `id` names one room of the home: it may not be the id of a room under `rooms`. Its window
contacts, if it has any, go under `window_reminder.other_rooms`, best with the same `id`. A room
that gets a thermostat moves from `watched_rooms` to `rooms`; on the reload its
`sensor.cave_<room>_mould_risk` moves to the new device and keeps its entity ID, in either
direction. A watched room's device exists only while it has its mould risk.

## The airing reminder

Concept section 5.14 has the rules A1 to A10; in short. It tells you, once on a morning, which rooms
to air, and says nothing on a morning when airing would bring moisture in.

- **When** (A3): at `time`, in local time. If nobody is home then, or the outdoor humidity or
  temperature is missing, stale or out of range, the day waits, and the next evaluation before
  `catch_up_until` at which someone is home and the readings are there judges it, with the readings
  of that moment. The first clean judgement ends the day, whether it sent or found nothing to say,
  so there is at most one message a day, also across a restart, a reload and a change of the clocks.
  A morning that passed while Home Assistant was down, or the switch was off, is not made up.
- **Somebody home** (A1): the home mode is not `away`, presence does not say nobody is home for
  longer than `away_delay`, and no holiday is in effect. A holiday sends nothing and never catches
  up.
- **Which rooms** (A4, A5): those of the mould guard (a room with both sensors and without
  `mould: false`, and the `watched_rooms` with both). A room is named when the humidity on the
  coldest spot of its outer walls is at least `surface_from`, its dew point is at least
  `dew_point_gap` above the outdoor dew point, and its "Mould risk" notification is not in force
  (it is told of already). Dampest first, at most `max_rooms`, the others counted.
- **The message** (A7): "Airing", the id `cave_heating_airing`, which the next day's replaces, with
  the button "Open dashboard" to the first room's page. For example:

  > Air the rooms this morning, the walls are damp: Room A about 78 %, Room B about 72 % on the
  > coldest spot. Outside the air is drier (dew point 1.2 °C against 9.8 °C inside at most). Open
  > the windows wide for a few minutes.

  Rooms beyond `max_rooms` are counted: "2 more rooms are damp too."

- **Recipients**: without `recipients` the message goes to the action of
  `input_text.cave_notify_service` as every notification does. A list **replaces** that default:
  name every phone, the first one included, for example `notify.mobile_app_pixel_8` and a second
  phone's (**Developer tools**, **Actions**, search "notify.mobile_app"). The script is called
  once for each, the text and the button are the same, and only a `notify.mobile_app_...` action
  shows the button.
- **The two outdoor sensors must be measured at the same place**, best by one device. A relative
  humidity belongs to the temperature it was measured at: at 2 °C and 90 % (dew point 0.5 °C) a
  sensor 3 K warmer reads 73 %, and the dew point computed from that and 2 °C is -2.4 °C, about
  3 K too low, which uses up the default `dew_point_gap` of 3 K, so the message could say airing
  helps when it may not. The validator cannot know this; a weather entity's temperature with a
  balcony humidity is such a mismatch. If they are not one device, make a template sensor that
  gives the humidity at the temperature of `outdoor_temperature` and name it as
  `outdoor_humidity`.
- **A room without a reading** (A2): when no room qualifies and a room that takes part has no
  known reading, the day waits like a missing outdoor reading (`waiting_no_room_reading`, ends at
  `catch_up_until` as `no_room_reading`); if another room qualifies the message is sent. Switching
  the switch off ends a wait, and on again the same morning makes nothing up. The judged day is
  saved before the message is sent: a stop between the two loses that morning's message, and a
  stop never sends it twice.
- **A weather warning** (A10): while a warning of storm, thunderstorm or rain is in force, the day
  waits (`waiting_warning`). The message goes when the warning ends before `catch_up_until`, and
  otherwise not that day (`warning`). Every level counts. A message already sent stays.
- **Why a quiet morning** is on the switch: its attribute `last` says whether the reminder sent,
  found no room, or waited and why, and the dew points it compared.
- **It changes nothing else**: no room's target, mode or schedule and no mould level; an error in
  it is logged once, shown under `failing` in the diagnostics and leaves the day waiting. The
  diagnostics leave out its days, which say whether anybody was home.

To switch it off: `switch.cave_airing_reminder`, or remove the block (the entity and what was
stored go with it).

**Pollen** (concept section 22.7, U18 and U19): with `pollen:` in `cave/dwd.yaml` and a high day, "Airing" ends with
"Pollen load today: medium to high. Shut the windows fully afterwards.", and the evening summer hint with "Pollen load
today: medium to high.". It is read from `sensor.cave_pollen` when the message is made (`pollen_line.py`); it moves,
holds back and changes nothing else.

## The summer hints

Concept section 5.15 has the rules E1 to E17; in short. They only tell: nothing is switched, heated
or cooled.

- **In the evening** (18:00 to 22:30): "Open the windows" once it is cooler outside than in a room
  that is 25 °C or warmer, for 15 minutes, after a warm day (yesterday's mean at least 18 °C).
- **In the morning** (06:30 to 12:00): "Close them" once it is warmer outside than in a room with an
  open window that is 22 °C or warmer. Only a window contact says "open"; a guess, a detection or a
  room without a source is "perhaps still open". A room that is still warmer than it is outside may
  keep its window open.
- **While a unit cools** (or did in the last 30 minutes and only rests), the evening hint says
  instead: switch the cooling off on the dashboard first, then open the windows. A cooled room
  counts from 22 °C, not from `room_from`, when the air outside is 2 K (`cooler_by`) cooler than
  it, and, with `outdoor_humidity`, the dew point outside is below 16 °C; without it the message
  says that the humidity is not known. After a unit cooled that day, the plain hint too is held
  back from that dew point on. A cooled room should have its heating room's id, or the morning
  hint only finds it by its name; one without a `temperature_sensor` gets none. Nothing is
  switched for you. A unit switched off at its remote may be switched on again by the cooling
  after 6 hours or at its schedule's next change; switched off on the dashboard it stays off until
  you switch the room on again.
- **A damp room** (`damp_in_summer: true`): `binary_sensor.cave_<room>_airing_damp` says whether
  airing would bring damp in. You are told at the change to damp (at most once a week) and when the
  window is open while it is damp (once a day), between 07:00 and 21:00.
- **A message that is no longer true is removed**, from the interface and the phone.
- **Silent** when nobody is home or in a holiday, while a cooling unit cools (but for the hint to
  stop it) and 30 minutes after, with a storm, thunderstorm or rain warning until 07:00 (an evening hint already sent is removed
  when such a warning comes or a cooling unit starts), and while the window reminder would ask to
  close again.
- **Where the outdoor sensor hangs matters:** north side, shade, free air. In the sun it reads
  several degrees high, which shows in its graph as a sharp rise on sunny mornings.
  **If your sensor gets any sun, set `weather`** (such as `weather.cave_outdoor`). Both sources
  must then agree, so the sun delays a hint but does not cause a wrong one. Without it a sensor in
  the sun tells you early in the morning to close the windows while it is still cool outside.

**Before going back by hand to a release without the summer hints**, remove `summer_hints` and every
`damp_in_summer` from `heating.yaml` and run `./cave apply`. Such a release refuses the whole file,
and then no room is controlled.

## The Dry air hint

Concept section 5.17 has the rules DA1 to DA10 and the sources; in short. It only tells.

- **A day** of a room is the mean of its humidity, weighted by time, from midnight to midnight; it
  counts when the sensor had a fresh reading for three quarters of it.
- **A room is dry** when its last `days` (3) valid days, yesterday among them, all among the last
  `days` + 2, are below `below` (35 %); it stays dry until a day reaches `below` + 3. The rooms are
  those of the mould guard, without the ones marked `damp_in_summer`.
- **The message** ("Dry air", id `cave_heating_dry_air`): one a dry spell, at least 14 days apart,
  from 08:00 to 21:00 with somebody home, only after a day colder than 10 °C (or `day_from` of the
  summer hints, if lower). A room is not named while its mould risk is not `low` or not known, or
  "Mould risk" or today's "Airing" speaks of it.
- **It is removed** when a named room is no longer dry or is told of by "Mould risk" or "Airing",
  after a mild day, with the home mode `off`, the switch off, the block removed or the recipients
  changed, and after seven days.

**Before going back by hand to a release without it**, remove `dry_air` from `heating.yaml` and run
`./cave apply`.

## Thermostat link losses

`sensor.cave_<room>_link_losses` (work package 49) counts how often each thermostat a room drives
loses its link, so that a thermostat that keeps dropping out (a FRITZ! thermostat far from the
FRITZ!Box, say) shows, and the owner can decide whether it needs a DECT repeater. It needs no
configuration and sends no notification. Home Assistant's FRITZ!SmartHome integration knows no
signal strength; it marks a thermostat `unavailable` while the box reports it not connected, and
that is what is counted.

- **A loss** begins when a thermostat goes from available to `unavailable` while Home Assistant
  runs (not while it starts or stops) and the thermostat's integration is loaded, and ends when it
  is available again. It counts once it has lasted 45 seconds, also while it still lasts; a
  shorter one is forgotten. FRITZ!SmartHome asks the box every 30 seconds, so a thermostat missing
  from a single answer is unavailable for about 30 seconds: with a minimum of 30 seconds that would
  count or not by a second either way of how the answers fall; with 45 a single missed answer does
  not count, and two in a row (about a minute) do. A thermostat that is unavailable at a start,
  or `unknown`, has no loss, so a restart counts nothing.
- **The hub's losses** are counted apart, in `hub_losses`, not in the state. The drops of one
  config entry's thermostats (one FRITZ!Box) that each follow the one before within one minute
  count together; a second drop of a thermostat already among them belongs to them but does not
  lengthen them, so that a thermostat that keeps dropping cannot hold the decision up. When at
  least two thermostats dropped together and every other thermostat of the config entry was down
  already at the first of these drops (an empty battery, its own loss that still lasts, or no
  state at all: disabled, or not set up), the box or the way to it failed, not the thermostats'
  radio: these losses are the hub's. So a thermostat that dropped on its own a little before the
  box failed keeps its own loss, and the others have the hub's. Whether a loss is the hub's is
  decided one minute after the last of the drops it is counted with, and until then it is not
  counted. A thermostat alone in its config entry cannot be compared, so its losses are its own;
  except that a thermostat that goes unavailable while its config entry is being unloaded has the
  hub's loss: FRITZ!SmartHome reloads its entry as soon as the box stops answering, so a box that
  restarts shows as one hub loss per thermostat. A reload by hand is over within seconds, shorter
  than a loss, and changes nothing the sensor shows. A thermostat that its integration sets up
  only after `cave_heating` has started joins its config entry's comparison at once. A known
  limit: if a thermostat keeps dropping once a minute or more often at the moment the box fails,
  its last drop may count as its own loss rather than the hub's; the other thermostats are counted
  right.
- **Kept** in `.storage/cave_heating.link_losses`, written a few seconds after a change and when
  the integration stops, for 30 days. A loss that lasts across a restart counts once and ends when
  its thermostat is seen available again, so its length includes the time Home Assistant was
  stopped. A thermostat that a valid file no longer names is forgotten with its losses. The
  counting starts with the installation: nothing from before is imported.

The maintenance view lists each room's sensor (`docs/dashboard-and-notifications.md`); its history
shows when the count rose.

## The weak radiator check

`radiator_check: {}` in `heating.yaml` turns it on (concept section 5.16, rules Q1 to Q13). It needs
`preheat`, `insights` and `outdoor_temperature`. It tells when a room warms up clearly slower than it
used to, and when nothing warms up at all. It only tells.

| Key | Default | Meaning |
|---|---|---|
| `slower` | `1.6` | How many times as long as usual a warm-up takes to count as slow (1.3 to 3). Lower tells earlier and is wrong more often. |
| `recipients` | none | Notify actions that get the messages instead of the default phone. |

Every room the pre-heat records gets `sensor.cave_<room>_radiator` (`learning`, `ok`, `slow`,
`unclear`) and `button.cave_<room>_radiator_reset`. Press the button when the room has changed for
good, for example after moving furniture: the comparison begins anew. It needs 8 comparable warm-ups
before it judges, so the first weeks say `learning`.

The lines per warm-up are kept in `.storage/cave_heating.days` for two years. A room taken out of
`heating.yaml`, or given a new `id`, loses its lines. A release without this
check that writes that file drops them; they are then refilled from the pre-heat's last warm-ups, as
comparison only. They are not in the diagnostics download. What to do about a weak radiator:
`docs/dashboard-and-notifications.md`.

**Before going back by hand to a release without this check**, remove `radiator_check` from
`heating.yaml` and run `./cave apply`. Such a release refuses the whole file, and then no room is
controlled.

## The room-sensor correction

A thermostat without an input for the room's temperature, such as a FRITZ!Smart Thermo 302,
regulates on its own sensor next to the radiator, which reads warmer than the room while the
radiator is warm, so the room stays below its target. With `sensor_correction: true` in the room's
entry and a `temperature_sensor` that the thermostat cannot use (a Bluetooth thermometer, for
example), `cave_heating` corrects the target it sends the room's thermostats instead (concept
section 5.13):

- Every `sensor_correction_interval` (15 minutes) the correction moves by half of what the room
  sensor is below the room's target (above it: down), by at most 0.5 K, and not within 0.2 K of the
  target; never beyond `sensor_correction_max` (3 K) either way, and never further beyond what the
  thermostats accept. It is sent in their step, so a FRITZ! thermostat gets half degrees.
- The room shows and keeps its own target: `climate.cave_<room>`'s `temperature`, which the costs
  count, and its presets are unchanged. Its attributes `sensor_correction` (the K added now) and
  `sensor_correction_state` say what the correction does: `active` (it follows the sensor),
  `holding` (kept, not moving: the radiators are off, a boost or a
  pre-heat, a command in flight or a thermostat held or one that cannot be reached, the target just
  changed, the room on its way to its target, the room too warm with the valves shut, or the room
  sensor quiet for two intervals or unavailable for less than 30 minutes), `no_sensor` (zero: no
  fresh reading) or `failed` (zero: an error in the
  correction itself, logged once; the room heats to its own target, and the correction goes on
  when the error is gone). The state and the reason for a hold are those of the last step, which
  comes every interval; the diagnostics show its state, with `failed` true while it fails,
  except the reason for a hold, what is remembered while the home is away or on holiday and the
  target it saw last, which would tell of it ([Diagnostics](#diagnostics)).
- A turn at the thermostat's dial (or in the FRITZ! app, which looks the same) counts from what the
  thermostat showed: with 21 °C wanted and 26 °C shown, a turn to 24 °C makes the room's target
  19 °C. That is the room's override; the display stays where it was turned to, and the correction
  goes on from there. After a start or an outage, before the thermostat has answered, the
  correction wanted at that moment is taken off. A temperature set in Home Assistant is the room's
  target itself, and the correction goes on too.
- No figure on the dial is special: from 26 °C to 8 or 28 °C and back to 26 °C the room is wanted at
  21 °C again, also after a restart in between. Only `off` and `on`, which Home Assistant reports as
  a mode and as no target, are put back.
- The timetable of the FRITZ!Box has to be empty in such a room, and the comfort and setback buttons
  of the FRITZ! app must not be used: a fixed temperature set there counts as a turn.
- A room sensor that has not reported for two intervals may have a frozen reading: the
  correction holds until it reports again. Once its reading is stale (silent for `sensor_stale`)
  the correction is zero at once, and the thermostat regulates on its own reading as without it.
  A room sensor that turns unavailable or unknown keeps the correction held until 30 minutes
  after it last reported, then it is zero; back within that time, it goes on. One that was already
  silent for longer drops it at once, so a room sensor that reports less often than every 30
  minutes gets only what is left of them, often no grace at all.
- Away and on holiday it moves as on any evening: it shrinks once a thermostat would open its valve
  in a room still warmer than the lower target. Its value from before is remembered, also across a
  restart, and sent again at once with the return, the warm-up, a boost or an override. In
  the warm-up, which is at the comfort temperature, it then moves as in any comfort period, so a
  room whose correction was forgotten meanwhile learns it before the return.
- The corrected target a thermostat reports back is what was sent: it is never taken for a turned
  dial.
- Not with the FRITZ!Box's automatic offset from a FRITZ!Smart Control 440, nor with an offset set
  by hand in the box: both correct the same difference.

To switch it off, remove `sensor_correction` from the room (and `full_warmup` with it) and run
`./cave apply`; the room's own target is sent at once.

### Warm up at full power

The correction needs hours to climb, each morning anew. `full_warmup: true` beside
`sensor_correction: true` spares the room that:

- **At once instead of in steps.** At comfort, in a pre-heat, a warm-up or a boost, a room at least
  1.0 K below its target is sent the target plus the whole `sensor_correction_max`, until it is
  0.2 K below. `sensor_correction_state` then shows `full`, and `sensor_correction` the K added.
- **It remembers** the correction that last held the room, and begins with it after eco, away, a
  holiday or the mould protection. The first day with the key is therefore as without it: the
  controller learns that value first. It also begins with it when a room sensor that was gone
  reports again, instead of from zero. It forgets it when
  the room's sensor or thermostats change.
- **It stops** when the room sensor has not reported for 30 minutes, when its reading falls by
  0.5 K within 30 minutes (a window without a contact), with a window pause, a lower target, a
  target set in Home Assistant, or the room switched off. A turn at the dial ends it only when the
  room is then warm enough; the display falls by itself then, and turned back to the figure of
  before the room is wanted as before. After it ended because the room is warm or falls, it waits an hour.
- **If the server stops meanwhile,** the thermostat keeps the last target, at most
  `sensor_correction_max` above the room's, until the server is back or someone turns the dial. In
  a simulation the room then became up to 3.3 K too warm with a maximum of 5 and 1.8 K with 3
  (without the key 1.3 and 0.7 K); on a day that turns mild 4.3 and 2.6 K (3.3 and 2.3 K).
- **The room can be warmer than without the key** on the first mild day after cold ones, and on the
  day after hours without hot water, because it begins with a correction that is then too high. In a
  simulation it became 0.5 to 0.8 K too warm instead of 0.3 to 0.45 K, about 1 K with a very strong
  radiator, and 1.2 K after an evening without hot water. It corrects itself within hours
  while the room sensor reports. With a sensor that drops out for more than 30 minutes again and
  again, the room can stay too warm all day, by at most `sensor_correction_max`: mend the sensor
  first.

A room that stays short of its target with a maximum of 5 can be given 6: 22 °C and 6 K are the
28 °C a FRITZ! thermostat accepts. A room that arrives gains nothing from a higher maximum.

The pre-heat learns the faster warm-ups by itself; for the first two weeks it begins too early
rather than too late. The weak radiator check compares a warm-up with the full target only with
others like it, so after a change of the key it says nothing of the room until it has 8 of them.
After going back to a release without the key, the pre-heat still counts the faster warm-ups and
begins too late, and the radiator check may call the room slow, until they have learnt slower ones.

## Adding a feature

A feature of the heating is one class and one line. All twenty are built this way, from the outdoor
temperature to the sensor correction. The class says what the feature does in an evaluation (its
hooks) and what else it needs (its declarations); the controller asks it for both.

Read first what the feature meets: the table "What each feature touches" in
[concept section 5.3](../../docs/concept.md), and the sections of the rows it names.

1. **Its block of `heating.yaml`,** if it has one: a config class in the module of its rules, and in
   `schema.py` its key in `_TOP_KEYS`, what checks it, with the blocks it needs, and its field of
   `HeatingConfig`.
2. **The class.** It implements `Feature` of `features.py`, or `OptionalFeature` when it exists
   while its block does and keeps its figures across a reload. An `OptionalFeature` says how it is
   made and kept: `block`, `create`, `restore_into` and `reconfigure`, and where it needs them
   `keeps`, `drop` and `settled`. It stands in `builtin_features.py`,
   `home_features.py`, `room_features.py` or a module of its own, with its rules in a module without
   Home Assistant beside it. It sets its `name`, as the log and the diagnostics name it, and what it
   keeps in the state file: `key` for a part of its own, `home_keys` for keys of `home`, `room_keys`
   for keys of a room's entry. A stored part is restored once, when the feature first exists,
   through the rule for stored state that cannot be read
   ([concept section 11](../../docs/concept.md)).

   It overrides the hooks it needs:
   - of the home: `configure` (from the applied file), `hears`, `heard` and `read` (the entities
     whose states it is told, a new state, and the state at a start or on a reload; each entity
     guarded on its own), `sensors` and `awaits_report` (the sensors it reads: a change of one is a
     reason to evaluate, and each is judged by its device's reports as a room sensor is, concept
     section 5.4), `next_moments` (what arms the timer), `store` and `store_home` (the state file),
     `started`, `read_home` (first in an evaluation, before the home's away is worked out),
     `before_rooms` and `after_rooms` (around the rooms' decisions), `step_failed` and `step_ok`,
     `clock_stepped` (the server's clock was changed: move each moment kept in memory with
     `ClockStep.ends` and `starts`, an end that can stay overdue with `dues`, or with `until` when
     it is known how long it lasts), and `stopping`;
   - of one room: `room_configured` (the room is made, at the start or on reload),
     `room_preheat` (heat to comfort early), `room_decided` (what the room does),
     `room_target_offset` (what is added to the target sent), `room_hand_settled` (a change at a
     thermostat became the override, with what the dial shows and stands for),
     `room_moments` and `room_store`.

   And it declares:
   - `entities`: the home's entities it brings. For a switch a `DeclaredSwitch` is all, beside the
     methods `is_on`, `attributes` and `turn`; `turn` may refuse with an error for the person, before
     it changes anything. An attribute that would fill the recorder stands in `unrecorded`. For a
     sensor, a number, a date or a button it is a `DeclaredEntity`, whose class goes into the list
     of its platform (`DECLARED_SENSORS`, `DECLARED_NUMBERS`, `DECLARED_DATES`,
     `DECLARED_BUTTONS`); such a class names the attributes to keep out of the recorder in
     `_unrecorded_attributes`. The entity exists while the file has the feature's block; a feature that
     is no `OptionalFeature` says in `wanted` when that is;
   - `shows`: the keys of its part whose values the diagnostics download has. Every other key is
     there with `**REDACTED**`, so ask of each whether it tells when somebody is home. `None` leaves
     the whole part out. Keys deeper inside a shown one are named in `download`; entries other than
     its part come from `reports`. There is no default: `test_declared.py` fails for a class that
     does not say it. Its keys in `home` and in the rooms' entries are not covered by it: what is
     left out of those stands in the lists of `diagnostics.py`;
   - `words`: the key in `texts.py` of its name in the repair notice about what keeps failing.

   It sends with `HeatingRuntime.send`, which writes the state file first and gives each recipient
   one message, and takes a message back with `HeatingRuntime.clear`. No line of the log names a
   message, so an error of its own that it logs must not either.
3. **Its line in the list** in `HeatingRuntime.__init__` (`runtime.py`), and its import there. The
   controller makes the class with its part of the state file. The order of the list is the order in
   which the features are configured and stepped. One that reads what another says in the same
   evaluation names that one in `after`, with the reason; `test_features.py` fails when the list
   does not respect it. Only a feature that another one or a room's decision asks by name is made
   before the list, as an attribute.
4. **Its texts,** in both languages: the names of its entities and attributes in `translations/`,
   its messages and its words in `texts.py`. `CAVE_WRITE_MESSAGES=1 uv run pytest
   tests/docs/test_messages.py` then writes `docs/messages.md` anew.
5. **The documents.** `tests/docs` fails until the concept has the block's keys (section 5.1), the
   entities (section 5.2) and the feature's row in the table of section 5.3, `TITLES` of
   `test_feature_table.py` has its name, and `SETS` of `test_later_callers.py` the message that can
   wait for the daily summary (`later=True`).
6. **Its tests.** Its rules are tested without Home Assistant, and what it does in the home as
   `test_declared.py` does it with `DraughtFeature`, a made-up feature with a switch, a message and a
   stored part. That its errors stop nothing is the controller's work and tested there with a probe
   (`test_features.py`). Then give the home of `record_home.py` its block and write the record anew
   (below).
7. **The page "Extras" and the demo home:** its row in the table of `tools/features.py` and its keys
   in the classification there, its name and sentence in `tools/dashboard_texts.py`, and its block in
   `sim/demo/heating.yaml`; `tests/tools/test_extras.py` fails until each key is in a row or in the
   list of what is no option. A switch that belongs on the dashboard gets its tile in
   `tools/render_dashboard.py`. `UPDATE_GOLDEN=1 uv run pytest tests/tools/test_golden.py` writes
   the pages of the tests anew.

**The record** (`tests/cave_heating/record/`) has one line for each entity of a home with every
feature and one for each key of the diagnostics download. `test_record.py` holds it to the code, so
that an entity id that changed, an attribute that is recorded since then or a key that the download
shows is seen in the pull request. `UPDATE_GOLDEN=1 uv run pytest
tests/cave_heating/test_record.py` writes it anew. A new feature adds lines; a line that changes or
goes needs a reason.

**When a hook fails.** The controller calls every hook through one guarded helper,
`HeatingRuntime.hook`, and a room's hooks through `HeatingRuntime.room_hook`, so that an error in
one room leaves the feature's other rooms as they are. A hook that raises is logged once until it
works again, shown under `failing` in the diagnostics as `<feature>: <hook>` (`<feature>: <hook> of
room <room>`), and replaced by its first-start value: for the next moments a retry after five
minutes (so the timer comes back to the feature), for the state file the part or keys as written
last (or as the file held them at the start), for `room_preheat` the plain schedule, for
`room_target_offset` nothing added, for the others nothing. The timer, the state file, the other
features and the start of the integration go on. A feature for which "nothing" would mean a colder
room says so itself, as the presence does. A hook that fails at each try for ten minutes is told in
the repair notice `feature_failing` with the feature's words, also one that could not take its
configuration or an entity's state, or say what it listens to, and is not asked again (`LASTS` in
`failing.py`). `failing` never names the entity a feature could not be told of; the log does.

An entity whose adding fails stands there as `<feature>: adding <platform>.<key>` and is tried again
on the next reload. When it cannot be said whether the file asks for an entity, it stays as it is.
An entity that shows what a feature says is told after every evaluation on its own: one whose
display raises keeps what it showed, is logged once and stands under `failing` as `what <entity>
shows`. `turn` alone is not guarded, because a refusal has to reach the person.

**What is not behind the interface:** the entities of the rooms, which the platforms add; what a
feature adds to a room's snapshot (rule V1: `climate.cave_<room>`, the temperature and the mould
risk), which goes through a hook in `runtime.py` (`mould_shown`, `correction_attributes`), because
the three share it; what a room's decision asks of the holiday mode, the mould guard and the
presence; the notices about helpers the file names and Home Assistant lacks (`_sync_issues`); and
the report of a stale outdoor sensor.

## Diagnostics

The integration's diagnostics download (**Settings**, **Devices & services**, **Cave Heating**, the
entry's menu, **Download diagnostics**) holds the controller's state: per room whether it heats, the
thermostats and the state of what is sent to them, the feeds, the limits, the problems and the
correction, and for the home the settings, the timing, the outdoor temperature and its running day,
the summer mode, the pre-heat, the window reminder's switch and contacts, the holiday's settings,
the mould guard, the airing reminder, the summer hints, the "Dry air" hint, the switch of the note
at leaving, which helpers' weeks the days off read, what fails at the moment (`failing`), which
stored parts could not be read (`stored_state_unreadable`), and the version. A part that fails while
the download is made has the kind of error in its place (`failed`), and the others are there. It
leaves out what says whether anybody is home, so that it can be attached to an issue: the presence
entities' readings, since when nobody has been home and whether the home counts as occupied, the
home's mode with who set it and its hold, each room's preset and reason, its target and the targets
of its thermostats (wanted, queued and last confirmed), what holds its sensor correction, what it
adds now and remembers from before a setback, since when it may send the full target of a warm-up or
pauses, and the target it saw last, whether an override waits for someone to come home, whether the
window reminder's leaving message was sent and which openings it follows, with their moments and
texts, when a window was last open for the pre-heat, whether a holiday is set, its dates, when its
warm-up began and which calendar and title it is read from, whether somebody is on the way home and
until when, the airing reminder's days (the day it judged last, the day that waits and what it
found), of the "Dry air" hint its message, to whom and when it went, whether it stands and whether
the spell was told, of the summer hints what they sent, when and for which rooms, which messages
stand, what is still to be told, when a unit last cooled, whether the evening hint was the one to
stop it and what they found last, of each warm-up of the pre-heat its moments, whether someone came
home, the comfort start it served and, for a discarded one, the cause it was discarded for, the days
and times at which one showed heat, the days of a no-heat time and of its probes, when a pre-heat
that runs began, of each room since when it is in comfort and the time it has spent in settled
comfort today, and since when and until when a boost or an override lasts. Each shows `**REDACTED**`
whatever it holds, also when it holds nothing, so that these parts read the same in every home mode;
a warm-up's flags name only the causes that lie with a device, Home Assistant or the file, `reached`
says only whether it was, and of the note at leaving only the switch is there. The download keeps
the rooms' comfort and eco temperatures, an override's or a boost's temperature, the away and
holiday temperatures as settings, and the pre-heat's daily shortfalls, which it learns from and
which grow by one on each day with settled comfort. With `days_off` it also leaves out, of each room
of the pre-heat, which comfort start a running pre-heat serves and which one an override holds. The
shortfalls can show on how many days the rooms were in comfort, and the room temperatures, the
correction's offset and the commands counted can hint that a room was set back, so read the file
before you share it.

## Restarts

The state file keeps each room's mode, temperatures, boost and override (with the schedule state
it was set under), whether its window pause is in effect, since when nobody has been home, and the
presence entities' last readings, and for the summer mode the season and since when, the
streaks, the last seven days, the running day's weighted sum and the time it had a value (stored when
it begins, every hour and when Home Assistant stops), who set
the home mode and the hold, and for the insights the running day's counts, the last 21 days (14 are
shown, the rest serve a summary sent late in its week) and
the week last summarised, and for the window reminder its switch, each room's opening, the
reminders sent and the next one's time, whether "Remind me in 15 min" or "Stop reminding" was
pressed, each contact's last available state and whether the leaving message was sent, stored at
the end of each day, every hour, on every change of the reminder and when Home Assistant stops,
and for holiday mode the dashboard's switch and dates, its numbers and warm-up switch, the
holidays last read from the calendar, since when it cannot be read (once that lasts an hour), those
ended early, those whose warm-up was told and when a warm-up that has begun began, and while
somebody is on the way home until when, the ends of the holidays in effect at the press and which
presence entities arrive with their next "home", and for
the airing reminder its switch, the date of its last judgement, the date of a day that waits and
what it found last (a morning that passed while Home Assistant was down is not made up). For a room with the
sensor correction it keeps the correction, what it was before the home went away or on holiday,
while the override from a turn at the dial lasts what the display stands for (`turn`), and when
it last moved or was confirmed by a fresh reading (renewed at least every hour); it is applied again
at the start, also before the room sensor has reported, and dropped when that time lies more than
`sensor_stale` back or no fresh reading comes within it. With `full_warmup: true` it also keeps the
remembered correction, the pause and, for a running full target, the sensor's last report. For the
mould guard it keeps its switch and temperature, and per room the level, the time of its last
reading (to the quarter hour), since when it is high, whether its notification was sent and its
text, and whether it needs protection; the readings themselves are read again, and nothing of it
is read or sent before Home Assistant has finished starting. For the pre-heat it keeps each room's
warm-ups (the last 60,
none older than a year), its shortfalls, its no-heat time and when it is next probed, its other
time, its usual first rise, whether it is `late`, an override's hold, the notifications already
sent, `switch.cave_preheat` and a pre-heat that runs, stored when they change and the running day
every hour: one that ran at a stop runs on after the start, without a command to a thermostat that
matches, while its comfort start lies ahead; a warm-up that ran at a stop is not learnt from. A
reload keeps the warm-ups of the rooms that stay, and a room whose `temperature_sensor` or
thermostats change forgets them. What of the pre-heat's state cannot be read, or cannot be real (a
date outside the years 2000 to 2999, a temperature outside −50 to 100 °C, or a window that closed, a
comfort period that began or a pre-heat that started after the start), is left out, and a room whose
state cannot be read at all learns again; a warm-up that began after the start is kept, so that a
server whose clock is behind when Home Assistant starts (no clock battery, the time not yet synced)
forgets no warm-up. The time while Home Assistant was stopped counts nothing towards a room's
shortfall, and neither does a gap of more than 2 hours between two readings of a room (the
controller reads each at least once an hour) or a clock stepped back: a clock synced days or years
forward after such a start, or a host that slept, does not count as settled comfort. A reading on
a day before the one a room is counting (a clock behind at the start, a step back over midnight)
counts nothing and completes no day, so the day of the stop completes once, when the clock is
right again; a clock that stays behind for a day is taken as right from then on. After a step back
the controller's hourly checkpoint is taken again at the next evaluation, so the hourly reading of
every room goes on from the time the clock shows. A known limit: a step back is seen only when a
reading falls inside the time stepped back, so a quiet room may count less, and a warm-up read
more sparsely than the step can still give a sample that is too fast; closing that needs a
monotonic clock. The heating
starts either way, and a part of the pre-heat that fails leaves the room on its plain schedule (the
log names it). Holds of thermostats are not kept. A kept moment that lies further ahead than the
longest time that could have produced it, and a minute, was stored by a clock that was ahead
(or under an `override_max` lowered since), with a warning in the log: an override that ends more
than the room's `override_max` ahead is cut to end `override_max` from the start (a sensor
correction that gave way to it keeps giving way until then); a boost that
ends further ahead than its own duration began ahead, so it runs its duration from the start (a
boost keeps when it began; one kept by an earlier release, without it, stays as it was); "nobody
home since" in the future counts from the start; and a week last summarised that has not begun is
forgotten. The window-open reminder and the mould guard bound their kept moments the same way
(below).
Nothing is sent to the thermostats until Home Assistant has finished starting, so a restart sends
nothing to a thermostat that is where it should be.

**A clock put back while Home Assistant runs** (issue #255, work package 113). A timer waits for the
moment it was set to, so a moment reckoned from the clock that was ahead would come later by the
step. The heating's own moments do not: within a minute of the step they are moved back by it and
the timer is set anew (`clock_step.py`, `HeatingRuntime.clock_stepped`), so that a refused
thermostat, a boost or a delay waits as long as it would have. Home Assistant's own `schedule`
helpers still wait for the old time, so a room can stay on the period of the wrong time until the
next start or end of a period that the wrong clock expected; a step forward delays them too, by
what the old period had left. So restart Home Assistant after a large correction, as the repair
notice `clock_step` asks. The restart sets every timer anew and cuts the kept moments as above. The
figures of the insights and the outdoor temperature's running day do not move: they stand still
until the clock has passed what they had counted.
