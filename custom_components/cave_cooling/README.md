# cave_cooling

> **Add the real air conditioner with [the cooling guide](../../docs/cooling.md).** This
> integration is the logic for cooling with the owner's Midea PortaSplit of
> [concept section 14](../../docs/concept.md#14-cooling). The guide adds the unit to Home
> Assistant (its fixed address, the one cloud login for its token and key, the unit's own timers
> off), describes the room, and ends with the checklist that tries on the real unit what the tests
> could only simulate. On a server without `cave/cooling.yaml` nothing of cooling exists: no
> entity, no card, no notification.

The reference for the configuration, the entities, the services and the rules. The concept
(section 14) says why; this file says what each key and entity does.

## What it does

Home Assistant's own Midea integration makes the unit a climate entity and a switch for the
outdoor unit's silent mode, named after the unit: `climate.air_conditioner` and
`switch.air_conditioner_outdoor_silent_mode` for a unit added by hand, as the demo's, and after
its name in Midea's app for one added through the cloud login (the guide, part 3). The switch is
shown for every Midea air conditioner, also one without the outdoor silent mode.
`cave_cooling` sits on top: per cooled room it switches the unit to cool at a target, or off, by
the room's temperature, a schedule, quiet hours and presence, never against the radiators, and
leaves the unit alone while a person has changed it. It sends nothing else: never heat, auto, dry
or fan only, never presets or swing (C2).

`configuration.yaml` holds an empty `cave_cooling:`; the integration creates its config entry
itself and reads only the applied copies `cave/.applied/cooling.yaml` and
`cave/.applied/heating.yaml` (for the heating's rooms and their thermostats), at start-up and on
`cave_cooling.reload`. `./cave apply` validates `cave/cooling.yaml` against `cave/heating.yaml`,
writes the applied copy, generates the card and reloads (concept sections 4.4 and 4.5). An
invalid applied copy means no cooled room and a repair notice; it never stops Home Assistant.
The notice's ID, `applied_file_invalid`, is a contract (concept section 4.5, "Healthy"): while it
is open, `cave` counts the stack as not healthy.
A state file `.storage/cave_cooling.state` that cannot be read starts every room from its
first-start values, and a room's part that cannot be read that room only; either is logged and
reported once by the repair notice `stored_state_unreadable`, which names it and the copy of the
file kept beside it (`<file>.unreadable-<UTC time>`, at most three), and leaves the stack
healthy (concept section 11, "Stored state the code cannot read"; how to bring a copy back:
[docs/operations.md](../../docs/operations.md#a-part-of-the-stored-state-could-not-be-read)).
The heating reads nothing of the cooling.

## The file `cave/cooling.yaml`

```yaml
version: 1
timing:                                   # optional: for every room
  start_delay: "00:05:00"
rooms:
  - id: bedroom                           # fixes the entity IDs
    name: Schlafzimmer
    unit: climate.air_conditioner         # the Midea integration's climate entity
    target: 25                            # the cooling target at the first start
    silent_switch: switch.air_conditioner_outdoor_silent_mode
    temperature_sensor: sensor.bedroom_temperature
    heating_room: bedroom                 # an id of heating.yaml
    schedule: schedule.bedroom_cooling    # cool only while it is on
    quiet_schedule: schedule.bedroom_quiet
    timing:                               # optional: only for this room
      min_run: "00:15:00"
```

| Key | Default | Meaning |
|---|---|---|
| `version` | required | `1`. |
| `rooms` | required | A list, empty or with any number of cooled rooms. Empty means no cooling, as no file does. |
| `rooms[].id` | required | Lower-case ASCII letters, digits and single `_`, not at the start or end. It fixes the entity IDs below and may equal a heating room's id. Unique. |
| `rooms[].name` | required | The room's name in the UI and in notifications. |
| `rooms[].unit` | required | The unit's climate entity. Not one of `cave_heating`'s or `cave_cooling`'s own, not a thermostat of `heating.yaml`, and not the unit of another room. It has to offer the mode `cool`; while it does not, the problem sensor is on. |
| `rooms[].target` | `25` | The cooling target T at the first start, 16 to 30 °C in steps of 0.5. After that the target set in the UI counts and survives restarts; a changed value here does not replace it. In Home Assistant it is kept to what the unit accepts ("The entities" below). |
| `rooms[].silent_switch` | none | The outdoor unit's silent switch, a `switch`, set for quiet hours (C6). Leave it out for a unit without one. |
| `rooms[].temperature_sensor` | none | A temperature `sensor` that decides instead of the unit's own reading while it is fresh (C3); also the FRITZ! thermostat's temperature sensor of that room. |
| `rooms[].heating_room` | none | An `id` of `heating.yaml`. Then C1 reads that room's reason and its thermostats; without it, the home mode and every thermostat of every room. |
| `rooms[].schedule` | none | A `schedule`, `input_boolean` or `binary_sensor`: the room is cooled only while it is on. Without it the room may be cooled at any time. |
| `rooms[].quiet_schedule` | none | The same kinds of entity, different from `schedule`: quiet hours while it is on (C6). |
| `timing`, `rooms[].timing` | see below | The timing values of rule C1 to C12. A room's block overrides the top-level block key by key, which overrides the defaults. |

`rooms[].care` (optional, C13) is a list of 1 to 5 reminders after real use:

```yaml
    care:
      - id: filter
        task: Clean the filter
        every_hours: 200        # your number is in the unit's manual
```

`id`: lower-case letters, digits and single `_`, starting with a letter, not ending with `_`, at
most 30 characters, unique in the room. `task`: at most 60 printable characters; a full stop at its
end is dropped. `every_hours`: a whole number from 10 to 10000. The hours are those the unit was on
in any mode, counted by the system itself. It is told at the number and again after as many hours
more, only from 08:00 until before 21:00; "Done" begins the count at zero. Stored in
`.storage/cave_cooling.care`. An older release refuses a file with `care`: take it out before going
back by hand.

Durations are seconds or `"HH:MM:SS"` (`"HH:MM"` is hours and minutes). Every value is checked
against its range by `./cave apply`; a value out of range is refused with its room and key.
The command budget and the spacing are counted in memory: a reload or a restart of Home Assistant
starts them afresh (the times of C5 are stored and are not).

| Timing key | Default | Range | Meaning |
|---|---|---|---|
| `start_above` | `0.5` | 0 to 5 K | Cooling starts at T + this (C4). |
| `start_delay` | `"00:05:00"` | 1 s to 2 h | … after the temperature has stayed there this long. |
| `stop_below` | `0.5` | 0 to 5 K | Cooling ends at T − this. `start_above` and `stop_below` may not both be 0. |
| `setpoint_offset` | `1.0` | 0 to 5 K | The unit's own target is T − this while it cools … |
| `unit_step` | `1` | `0.5` or `1` | … rounded down to this step and clamped to the unit's range. Whole degrees until the checklist of work package 26 shows that the unit keeps a half degree. |
| `min_run` | `"00:10:00"` | 1 s to 2 h | No stop by the system sooner after a start (C5); C1 and a room switched off stop at once. |
| `min_off` | `"00:05:00"` | 1 min to 2 h | No start sooner after the unit went off, for whatever reason. Less than a minute would not protect the compressor. |
| `max_starts_per_hour` | `4` | 1 to 12 | Starts by the system within any hour. |
| `override_max` | `"06:00:00"` | 1 s to 24 h | The longest a change at the unit holds (C9). |
| `confirm_timeout` | `"00:02:00"` | 1 s to 30 min | How long a command waits for its confirmation (C10), and the waiting time after a start of Home Assistant and after the unit is back (C8). |
| `unreachable_grace` | `"00:15:00"` | 1 s to 24 h | After this long unreachable, the problem sensor turns on and a notification goes out. |
| `resend_attempts` | `2` | 0 to 5 | An unconfirmed command is sent again this often; then the unit is `unresponsive`. |
| `retry_interval` | `"00:30:00"` | 1 s to 24 h | An unresponsive unit is tried again this often; a stop by C1 or by the room switched off is not held to it: it is sent again about every `confirm_timeout` until it is confirmed, outside the command budget. |
| `command_budget_per_hour` | `20` | 1 to 60 | Commands to the unit (and its silent switch) within any hour. A stop by C1 or by the room switched off goes out also when the budget is used up (and counts). |
| `command_spacing` | `5` | 1 to 60 s | The least time between two commands, also between a confirmed command and the next: Home Assistant's Midea integration loses commands sent in quick succession (core issue 195799). |
| `sensor_stale` | `"03:00:00"` | 1 s to 24 h | A room sensor without a report for this long is stale (section 5.4's rule: the Zigbee2MQTT device's `last_seen` sensor if it is enabled, otherwise the newest report of any entity of the sensor's device). |

`cave_cooling` does not enable a disabled `last_seen` sensor of a Zigbee2MQTT device; enable it in
Zigbee2MQTT and Home Assistant if the room sensor is one, as for the heating's sensors.

Check a file by hand with
`uv run python -m custom_components.cave_cooling.validate cave/cooling.yaml --heating cave/heating.yaml`
(exit status 0 valid, 1 invalid, 2 wrong use); `./cave apply` runs the same checks.

## The entities

Per cooled room `<room>` (its `id`), one device named as the room, in the heating room's area if it
names one:

| Entity | Shows and does |
|---|---|
| `climate.cave_cooling_<room>` | Modes `cool` (the rules apply) and `off` (the room switched off: the unit goes off at once and stays off). Its target is the cooling target T, within what the unit reports it accepts (below); its current temperature is the one that decides. `hvac_action` is `cooling` while the unit cools, else `idle` or `off`. Attributes: `reason`, `source` (the entity whose temperature decides), `cooling` (whether the unit cools), `unit_target` (what the system sends as the unit's target), `unit_reported_target` (what the unit reports), `override_until` and `protection_until` (ISO times or none). |
| `sensor.cave_cooling_<room>_reason` | Why the room cools or does not: the first of the reasons below that applies. |
| `binary_sensor.cave_cooling_<room>_problem` | On while something needs a person. Attributes: `messages` (one sentence per problem), `unit` (`ok`, `pending` while a command waits for its confirmation, `unresponsive`, `refused`, `held` while the command budget is used up, `unreachable`) and `radiators` (each thermostat C1 looks at, with `off`, `heating`, or the heating's own status such as `pending` or `blocked`). |
| `button.cave_cooling_<room>_resume` | Ends an override now (C9) and tries a refused or unresponsive unit again; the rules apply again, with C5. |
| `binary_sensor.cave_cooling_<room>_care_<id>` | With `care`: on while the care is due; named by the task. Attributes `count` (whole hours), `every`, `unit` (`hours`), `since`. |
| `button.cave_cooling_<room>_care_<id>_done` | "Done: `<task>`": the count begins at zero. |

| Reason | Meaning |
|---|---|
| `override` | A person changed the unit; the system sends nothing until the override ends (C9). |
| `room_off` | The room is switched off in the UI. |
| `unreachable` | The unit's entity is unavailable (C8). |
| `starting` | The waiting time after a start of Home Assistant or after the unit came back (C8). |
| `cannot_cool` | The unit's entity does not offer the mode `cool`. |
| `heating` | C1 does not hold: a radiator that could warm the room is not confirmed off. |
| `away` | Nobody is home (C7). |
| `schedule` | The room's schedule is off (C6). |
| `no_temperature` | Neither the room sensor nor the unit reports a temperature. |
| `protection` | The compressor's protection holds a start or a stop (C5); `protection_until` says until when. |
| `cooling` | The unit cools under C4. |
| `start_delay` | Warm enough to start, waiting for `start_delay` to pass (C4). |
| `idle` | Cool enough; the unit is off. |

Entity IDs are fixed by the room's `id`. If one is taken by another entity, the room's entity is
not renamed silently: a repair notice names it.

**What the unit accepts** (concept section 14.5, work package 48). The room's target offers only
the range the unit reports it accepts, its `min_temp` to `max_temp`, in half degrees whatever the
unit's own `target_temp_step`: the target is never sent as it is, but less `setpoint_offset` and
rounded down to `unit_step` (above). A target of 24.5 °C on a unit of whole degrees therefore
stays 24.5. The range's ends are taken to the half degrees within it. While the unit is
unreachable, the range it reported last counts, kept in `.storage/cave_cooling.state` with the
room (`unit_range`); before it has ever reported, 16 to 30 °C in steps of 0.5. A target outside is
refused with a message that names the range; one within is rounded to half degrees, half up. A
target kept from before, or the file's first-start `target`, that lies outside a range the unit
reported becomes the nearest accepted one, is stored, and the log says so once at info level;
16 to 30 °C never changes a target.

**The unit is hidden in Home Assistant's own dashboards** (concept section 14.5, work package
46). Each room's `unit` gets `hidden_by` "integration" in Home Assistant's entity registry, so
that the Climate page and the area views show the cooled room once, as
`climate.cave_cooling_<room>`, and not also the unit under "Other devices"; a change at the unit's
own card would be a change at the remote, an override (C9). The rules are those of the heating's
thermostats (`custom_components/cave_heating/README.md`, "Entities"), with the records in
`.storage/cave_cooling.hidden`: only a unit that is not hidden is hidden; one you show again in
its settings (**Visible**) stays shown, also across a time without cooling; a unit no cooled room names any more, and every unit when
there is no cooling (no file, an invalid one, or no room) or the config entry is removed, is
shown again. The unit still takes every command, and the silent switch stays as it is.

## The services

| Service | Does |
|---|---|
| `cave_cooling.reload` | Reads the applied copies again. An invalid copy is refused with its errors and the running rooms stay; an unchanged one changes nothing. `./cave apply` calls it. |
| `cave_cooling.resume` | Target: one or more `climate.cave_cooling_<room>`. Ends their overrides, clears a refused command and tries an unresponsive unit again at once, as the button does. Any other target is refused. |

Switching a room off and on, and setting its target, are Home Assistant's own climate services on
`climate.cave_cooling_<room>` (`climate.set_hvac_mode`, `climate.turn_off`, `climate.turn_on`,
`climate.set_temperature`).

`cave_cooling.reload` changes the applied configuration and requires an administrator (Home
Assistant enforces it); a call that carries no user, such as `./cave apply` with the script token
or an internal call, is allowed, as it is for Home Assistant's own administrator-only services.
`cave_cooling.resume` is comfort control and stays open to any logged-in user.

## The rules

Concept section 14.3 is the contract; in short, as built:

- **C1, never against the radiators.** The room cools only while every radiator that could warm it
  is confirmed off: its status in the `thermostats` attribute of the heating's problem sensor is
  `ok` *and* the thermostat's own climate entity reports `off` (or its minimum target where it has
  no off mode). With `heating_room`, that room's reason must be `summer` or `room_off`; without
  it, the home mode must be `off`. Anything unknown counts as heating. When C1 stops holding,
  the unit goes off at once. This holds equally when work package 32's summer mode sets the home
  mode `off` and back.
- **C2, cool or off.** Starts are `climate.set_temperature` with `hvac_mode: cool` and the unit's
  target in one call; while the unit shows a preset other than `none`, `climate.set_hvac_mode`
  with `cool` alone. Stops are `climate.set_hvac_mode` with `off`.
- **C3, which temperature.** The room sensor while it is fresh, else the unit's own reading.
- **C4, on above, off below,** with the start delay and the unit's target as in the table.
- **C5, the compressor.** `min_run`, `min_off`, `max_starts_per_hour`. The last start and stop are
  stored; after a restart they count as just now when nothing was stored, the unit was
  unreachable, or it is found in another state than stored, and when they lie more than a minute
  ahead (stored by a clock that was ahead; the start delay's start and the starts of the last
  hour that `max_starts_per_hour` counts likewise). An override stored to end more than
  `override_max` and a minute ahead (a clock that was ahead, or an `override_max` lowered since)
  is cut to end `override_max` from the start, as the heating's. Either is logged as a warning.
- **C6, schedule and quiet hours.** Quiet hours set the fan to `silent` and the silent switch on,
  once; when they end, the fan returns to what it was (or `auto`) and the switch goes off, unless a
  person changed the fan meanwhile. A missing schedule counts as on, a missing quiet schedule as
  off; either is listed on the problem sensor. A schedule that is unavailable for a moment
  therefore counts as on, and its change ends an override (C9) as any change of the schedule does.
  Before Home Assistant has started, the schedules are not read for their changes: helpers that
  appear only after `cave_cooling` neither end an override nor begin or end quiet hours.
- **C7, nobody home.** Cooling ends under C5 while `binary_sensor.cave_home_occupied` is off; while
  it is unavailable, someone counts as home.
- **C8, unreachable.** Nothing is sent and nothing is queued. When the unit is back, and after a
  start of Home Assistant, the system waits `confirm_timeout`, then brings the unit to what the
  rules want.
- **C9, a change at the unit is a person's.** A change of power, mode or target that the system
  did not send starts an override; fan, swing and presets do not, nor does a target change under a
  preset. It ends after `override_max`, at the next change of the room's schedule, with the resume
  button or service, or with the room switched off.
- **C10, one command at a time.** A command is confirmed by the next report with the mode it sent;
  a target that the unit reports within 1 K of the target sent (the unit's rounding or clamping)
  counts as confirmed and is remembered, so it is not sent again. Unconfirmed commands are
  resent `resend_attempts` times, then the unit is `unresponsive` and is tried again every
  `retry_interval`, except for a stop by C1 or by the room switched off, which is sent again about
  every `confirm_timeout` until it is confirmed. A command Home Assistant refuses
  is not repeated until the unit's state changes, the unit comes back, or resume; other commands
  still go out, and a refused stop is tried again after `confirm_timeout`. A stop is never held
  back for long: a stop by C1 or by the room switched off goes out also while the unit is
  `unresponsive` and when the command budget is used up, after the command in flight and
  `command_spacing`. When the unit comes back after being unreachable, it is no longer
  `unresponsive`.
- **C11, fails gently.** Each room's mode and target, override, last start and stop, start delay,
  quiet-hours state and what was notified are kept in `.storage/cave_cooling.state`, which every
  backup contains. A restart sends nothing to a unit that matches.
- **C12, notifications** through `script.cave_notify`, titled "Cooling", or a persistent
  notification where the script does not exist; each has the id
  `cave_cooling_<room>_<what>`: `heating` (once a day per room), `thermostats` (a thermostat that
  is `blocked`, `unavailable` or `missing`, with what to check), `hand_cooling` (once per
  override), `sensor` (stale or unavailable, removed when it is fresh again), `unreachable` (and
  back), `unresponsive`, `stopped` (the unit stopped while the system cooled: the tank may be
  full). Nothing is notified when cooling simply starts or ends.

**A clock put back while Home Assistant runs** (issue #255). A moment reckoned from the clock that
was ahead comes later by the step, and Home Assistant's `schedule` helpers wait the same way. This
is accepted: a shorter timer alone would not help, since the rules compare their moments with the
same clock. Restart Home Assistant after a large correction. The restart sets every timer anew and
cuts the kept moments as in C5.

## Why the rules are copied, not shared with the heating

The heating's controller solves similar problems (confirmation, a hand change against a late
report, the command budget), but for a different device: a thermostat that confirms in minutes
through the FRITZ!Box, has no power state and no compressor. `logic.py` copies the ideas, not
the code, so that the heating's controller and its tests stay exactly as they are (concept
section 14.4); its tests pass unchanged.
