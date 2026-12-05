# Devices: what is tested, and checking a real one

Every product of [concept section 3.1](concept.md#31-recommended-products) is tested through Home
Assistant's own integrations with the heating logic on top: now against the simulators of
[`sim/`](../sim/README.md), and with `./cave device-check` against the real device once it is
paired (requirement R3).

- [The device integration tests](#the-device-integration-tests)
- [Per device](#per-device)
- [Checking a real thermostat: `cave device-check`](#checking-a-real-thermostat-cave-device-check)

## The device integration tests

`tests/devices/` runs Home Assistant in-process with its real MQTT integration, fed by the
Zigbee2MQTT stand-in, and its real FRITZ!SmartHome integration, talking HTTP to the fake
FRITZ!Box; `cave_heating` is set up from an applied `heating.yaml` exactly as on the server. The
garage door's Shelly runs through the real Shelly integration in the same way
([below](#shelly-1-gen4-garage-door)). There
are no stand-in entities: what a device receives is read where it arrives, as MQTT messages on
`zigbee2mqtt/<name>/set...` and as `sethkrtsoll` requests at the FRITZ!Box, and every test counts
the commands, because these devices run on two AA cells. Time is simulated, so the suite runs in
under a minute although it covers days of heating.

The tests are parametrised by device, so their names read as a matrix:
`test_<capability>[<device>]`, or `[<device>-<variant>]` where a capability has several cases. A
capability that does not apply to a device is still listed for it, skipped with the reason. The
capabilities, where each applies, and the variants each device must run are
`tests/devices/capabilities.py`.

```sh
make test                                   # the whole suite, these included
uv run pytest tests/devices -v              # only these, by name
uv run pytest tests/devices -k FRITZ-302    # only one device
```

**The matrix.** Every pipeline run shows the devices against the capabilities in its job summary
(job `test`, step "Device matrix", also printed in its log). A cell says `pass`, `FAIL`, `n/a`
(with the reason in `capabilities.py`), `GAP` (the capability, or one of its declared variants,
applies but did not run, which fails the step), or ⚠️ with the number of an open finding (see
below). To make it locally:

```sh
uv run pytest --junitxml=test-results.xml
uv run python -m tests.devices.matrix test-results.xml
```

**Findings.** Where the integration or a simulator does not do what the concept requires, the
test keeps asserting the concept, and the case is recorded in `capabilities.py` (`FINDINGS`, and
the capability's `findings`) as a strict expected failure whose reason starts with `finding:`.
Such a case holds only the assertions the finding breaks, so the mark hides nothing else, and it
fails the run as soon as the fix lands, so the mark has to go. None is open. The three the suite
found first (F1, F2, F3) were fixed in pull request #15. F4
([issue #21](https://github.com/oxydonth/cave_system/issues/21)), a live room sensor in a
perfectly steady room taken for stale, was fixed in work package 10: its case,
`sensor_stays_fresh_while_it_reports[SNZB-02P-everything-steady]`, now runs twelve hours of
identical hourly reports and passes.

**Behaviours not confirmed on real hardware** (concept section 12) are tested in every variant the
simulators can play, and each test says which one it covers: a Sonoff that does or does not go
back to the external temperature by itself; a FRITZ!Box that reports a new setpoint at once, after
3 minutes (302) or after 15 (301); a locked FRITZ! thermostat whose box refuses a command or
accepts it without effect; and FRITZ! window detection shown with the target unchanged or as OFF.

## Per device

Each section lists what is tested; the matrix shows the result. The known differences between the
simulator and the real device that matter here are listed with it; the full list is in
[`sim/README.md`](../sim/README.md#known-differences-from-the-real-devices).

### Every thermostat

Discovery (entity IDs, range and step); a room target arriving on the thermostat's step (every
model has 0.5 K, like the room) and, on the FRITZ!, clamped to its narrower 8 to 28 °C range; off
and back to heat, with the command forms of concept 5.5; confirmation by the
device's report; an unanswered command resent three times, then `unresponsive` with a repair
notice and retried every 30 minutes; a dial turned on the device becoming the room's override; a
mode changed on the device put back; the mode never set to heat without the target; unavailable
and back, with a dial turned meanwhile not adopted; the battery level; the hold `device-check`
uses, a hold that ends by itself, and (FRITZ!) a late report after the release that is not
adopted; and a room built from the model: comfort and eco by schedule, window pause with a dial
turned during it, away, boost, and an override that ends with the schedule. A mixed room with all four models stays in step whichever
dial is turned.

### Sonoff TRV Gen2 (TRV-ZBT) and Sonoff TRVZB

Also: the room temperature reaches `number.<name>_external_temperature_input`, at once at the
start, after 10 minutes for a change and every 25 minutes in a steady room, no more often; not at
all while the room is switched off, and at once when it is back on; the sensor selection
(`select.<name>_temperature_sensor_select: remote_temperature`) is written once and left alone
when the device switches to `remote_source_offline` by itself two hours after the feed stops;
when the device does not go back by itself, it is written again five minutes after the feed
resumes; the on-device window detection (`switch.<name>_open_window: "off"`) is switched off once
and again when the device returns from being unavailable; a dial turned while the device is
silent (dead battery: Zigbee2MQTT keeps it available for 25 hours) is adopted when it answers.

Differences: the two-hour fallback and the return on the next value are documented for the TRVZB
only; for the Gen2 they are assumed. Frost protection, PID regulation and valve positions are not
modelled.

### Bosch Thermostat II (BTH-RA)

Also: the room temperature reaches `number.<name>_remote_temperature` (rounded to its 0.2 K step)
at least every 25 minutes, so the device, which falls back to its own sensor after 30 minutes
without a value, never does; the window detection (`switch.<name>_window_detection: "off"`) is
switched off. Its mode in Home Assistant is its `operating_mode`: `manual` is heat, `pause` off,
`schedule` auto; both changed on the device are put back.

Differences: a setpoint written over Zigbee is assumed to be reported with
`setpoint_change_source: externally`; boost and window mode close or open the valve as documented.

### FRITZ!Smart Thermo 302

Also: a new setpoint reported at once, after 3 minutes or after 15, each confirmed with one
command (it is a slow thermostat: 20 minutes before a resend); a late report of an earlier command
while a later one waits is not taken for a dial turn; a command refused in summer mode, holiday
mode or key lock makes it `blocked`, including a lock the box has but Home Assistant has not yet
polled (both answers of the box); its own window detection with the target shown unchanged
(nothing is sent) or as OFF (put back with one command); the dial turned all the way down (off)
or up (ON) put back. It has no external input and no settings entities: it regulates on its own
sensor.

Differences: one delay governs when the box reports a setpoint and when the valve applies it; the
measured temperature is reported live; the timetable is always neutral; Home Assistant shows
summer mode as off and, in holiday mode, no target at all.

### Sonoff SNZB-02P (room temperature and humidity)

The room shows its temperature and humidity; it feeds the thermostats' inputs; when it falls
silent, the room counts it as stale three hours after Zigbee2MQTT last heard it, shows the
average of the thermostats' readings and stops the feed, which writes again at once when the
sensor answers. A sensor that keeps reporting stays fresh even when none of its values changes
for twelve hours: its `sensor.<name>_last_seen` changes with every message (concept 5.4). That
entity is enabled by this project's Zigbee2MQTT settings (`device_options` in `compose.yaml`);
one that Home Assistant registered disabled before is enabled by `cave_heating`, and the reload of
the MQTT integration that follows, with a window pause in effect, sends no command and ends no
pause (`sensor_last_seen_enabled_after_an_upgrade`). In that minute of the reload every Zigbee
thermostat is unavailable too: a `cave device-check` started then reports its thermostat as
unavailable; run it again a minute later. `Last seen` is not recorded, so it has no history. It
reports by its configured reporting (1 °C or 1 %, at least hourly); real ones may report smaller
changes, and how often a real one repeats
both readings exactly is on the [hardware acceptance checklist](hardware-acceptance.md).

### Sonoff SNZB-04P (window contact)

It starts the window pause after a minute open and ends it two minutes after closing; a shorter
airing sends nothing. A contact that falls silent while open keeps reading open until Zigbee2MQTT
declares it unavailable (25 hours by default), then the pause lasts 30 minutes more and ends with
the problem sensor on.

### FRITZ!Smart Control 440 (room temperature and humidity)

Tested with a FRITZ!Smart Thermo 302 as the room's thermostat, through Home Assistant's
FRITZ!SmartHome integration, which polls the box every 30 seconds. A 440 named `Wohnzimmer` gives
`sensor.wohnzimmer_temperature`, `_humidity` and `_battery` (and a battery-low sensor, disabled),
nothing for its buttons (`fritz_sensor_entities`). The room shows its temperature and humidity
within a poll of a change, not the thermostat's own reading. It is not judged by age: every poll
is a report, so it stays fresh in a room steady for twelve hours; the box reporting it not present
makes it unavailable at the next poll and the room shows its thermostat's reading until it is back
(`sensor_not_present_and_back`). With the 440 chosen in the box as the thermostat's external
sensor, the box's automatic offset makes a thermostat that reads 1.5 K high regulate on the 440:
the room comes within the thermostat's proportional band of its target instead of staying clearly
below it, and the offset sends no command and makes no override (`box_regulates_on_the_440`).

Differences: the box changes the offset at each step of the simulator, in 0.5 K steps, and the
thermostat reports its reading with the offset; how often a real box does it, and what it reports,
is on the [hardware acceptance checklist](hardware-acceptance.md#19-the-fritz-room-sensor-and-window-contact).
The 440's buttons are never pressed.

### FRITZ!Smart Control 350 (window contact)

One device in Home Assistant, with its battery and, from its unit `<AIN>-1`,
`binary_sensor.<name>_alarm` of the class window. It starts the window pause after a minute open
and ends it two minutes after closing, each up to 30 seconds later than a Zigbee contact, since a
change reaches Home Assistant with the next poll. A contact the box reports not present while open
makes the alarm unavailable at the next poll; the pause then lasts 30 minutes more and ends with
the problem sensor on, and when the contact is back the box reports the window as it is now.

Differences: the alarm is on while the window is open, which FRITZ!'s interface document does not
say; the box knows of a change at once, and a device out of reach is not present at once instead
of after the box's own wait. Both are on the [hardware acceptance checklist](hardware-acceptance.md#19-the-fritz-room-sensor-and-window-contact).

### Shelly 1 Gen4 (garage door)

The garage door's Shelly (concept section 13) runs through Home Assistant's real Shelly
integration and its client `aioshelly`, which talk to the simulated device over HTTP and its RPC
WebSocket as to a device on the network; Bluetooth and zeroconf, which the integration depends on,
are the test library's mocks. The tests are `tests/devices/test_garage_door.py`, with the door
model behind the device; the heating's capabilities are `n/a` for it, and its own rows say:

- **Entities.** `switch.garage` for the relay and `binary_sensor.garage_input_0` for the reed
  contact on its input (device class `power`, `on` while the door is closed), named after the
  device's name; the full list of what the integration creates is pinned too. Work package 22's
  validator and work package 23's guide rely on these IDs.
- **No sensor for a button input.** With the input's type `button` the integration creates no
  binary sensor, only `event.garage_input` for the pushes, so the door's state cannot be read;
  changing the type in the device's own page reloads the entry, and the sensor comes and goes.
- **An impulse.** Switching the relay on through Home Assistant is seen on, then off when the
  device's automatic switch-off ends it after a second; the door gets exactly one impulse.
- **The contact.** A change reaches Home Assistant when it happens: the device pushes it, the
  integration does not have to poll (it polls only every 60 s). In the tests it arrives without
  any simulated time passing; how long a real device takes is on the hardware acceptance list.
- **Unavailable and back,** for a lost Wi-Fi and for lost power: the entities go unavailable at
  once, a command meanwhile is not sent, and the integration connects again at its next try
  (every 60 s), showing what happened meanwhile.
- **A command as the connection drops,** carried out or not: Home Assistant reports an error
  either way, connects again and shows what the device did.
- **The device password.** The device is set up with its password; when the password changes on
  the device, the next command is refused and Home Assistant asks for the password again.

None of the Shelly's settings that rule G7 asks for (the input's type and inversion, detached,
the state at power-on, the automatic switch-off) has an entity in Home Assistant; the simulated
device has each of them, settable in the demo home's description and through the control API
([sim/README.md](../sim/README.md#simulated-shelly-1-gen4-port-8482-with-a-garage-door)). What
the simulated Shelly takes from Shelly's documentation and what it assumes is listed in
[sim/README.md](../sim/README.md#known-differences-from-the-real-devices); a recording of the real
device replaces its answers ([hardware-acceptance.md](hardware-acceptance.md#recording-the-shelly-1-gen4-of-the-garage-door)).
`cave device-check` is for thermostats; a real Shelly is checked by the guide of work package 23.

## Checking a real thermostat: `cave device-check`

Once a radiator thermostat is paired and its room is in the applied `heating.yaml`, run on the
server:

```sh
./cave device-check climate.bad_heizung
./cave device-check climate.wohnzimmer_heizung_fenster --timeout 300
```

Name a **radiator thermostat**, as listed under `trvs` in `heating.yaml`, never a room
thermostat `climate.cave_<room>`: setting a temperature on that would put the whole room into an
override. The command refuses `climate.cave_*` and anything else that belongs to `cave_heating`
(by its room IDs and by Home Assistant's entity registry). A radiator thermostat whose entity ID
happens to start with `climate.cave_` has to be renamed in Home Assistant first.

It needs the script token (`./cave bootstrap` creates it) and a running Home Assistant. It takes
no lock. The nightly update asks, right before it would stop the stack, whether a thermostat is
held, and if one is, it leaves the stack alone and tries again on its next run; a check started
while an update is already under way can still be spoiled by it, so run checks by day. It asks
the real device what the tests ask the simulators:

1. It reads the thermostat's entry from the applied `heating.yaml`, with the integration's own
   loader in a one-off Home Assistant container: its room, external input and settings, and from
   Home Assistant's entity registry which integration the entity belongs to.
2. It holds the thermostat with `cave_heating.hold`, so the controller neither reacts to the
   check nor passes it on to the room. The hold is longer than the check can take (three times
   `--timeout`, plus 6 minutes: 66 minutes by default), and ends by itself if the command is
   killed outright. If Home Assistant restarts during the check, the hold ends with the restart
   and the clean-up takes a new one (two times `--timeout`, plus 5 minutes), after up to 15
   minutes of waiting for `cave_heating`: the thermostat can then be out of the controller's reach
   for longer in all than the 66 minutes, though no single hold lasts more than four hours and the
   last one is released (or its end is named).
3. It checks that the entity exists, is available and reports a temperature; that it accepts a
   target half a degree higher and reports it back, and how long that took (see below); where
   the file names them, that the external input accepts the room sensor's current reading, and
   that the settings entities exist with the configured options.
4. Whatever happens, also on an error from Home Assistant, Ctrl-C, SIGTERM or a dropped SSH
   session (SIGHUP), it sends the original target back, waits until the thermostat reports it (if
   the half degree was never reported, it watches for a late report for another `--timeout` and
   undoes it), and then, in a step of its own that runs even if the restore failed, releases the
   hold. The clean-up does not depend on the terminal: once a dropped session has taken it away,
   the command goes on without printing. If Home Assistant restarts meanwhile (the check notices
   that by the hold being gone, or by Home Assistant not answering, at whatever step), it holds
   the thermostat again for the whole restore and keeps trying for 15 minutes, also while
   `cave_heating` has not loaded yet and its services are not found; a reading that fails is
   retried the same way, and so is the release. If `cave_heating` has still not loaded after the
   15 minutes, the controller is not running, so the original target is sent without a hold
   rather than left at the check's (once the controller starts, it takes no report as a change at
   the dial for a while, and corrects a thermostat that differs).

During the check itself, before the clean-up, a reading that fails (an error answer or a timeout
from Home Assistant, of the thermostat, the problem sensor, the room sensor, the external input
or a setting) is tried again for up to a minute before the check gives up as "could not
complete".

**What it changes while it runs.** The thermostat's target, by half a degree, until it is put
back. The external input, with the room sensor's current reading, which is what the controller
writes anyway. If the room sensor is unavailable, or its temperature has not been reported for
`sensor_stale`, the check writes nothing there and skips that row with the reason. (The
controller also counts the sensor's other readings as reports, so it may still be feeding it;
skipping is the safe side.) And for the duration of the hold, the
controller leaves the thermostat alone: during the check it ignores a window pause, the room's
schedule and every change made in the UI, for at most the length of the hold.

**What it never changes.** The device settings (it only reads them), the room's mode, target,
schedule or override, and every other thermostat. After the release the controller brings the
thermostat back to its room's target, whatever happened.

If the hold could not be released (Home Assistant unreachable), the output says when it ends by
itself. An interrupt during the check starts the clean-up and says so. Interrupting again skips
putting the thermostat back: the hold is still released, and the controller then brings the
thermostat to its room's target. Without a hold (`--not-in-heating-yaml`) the thermostat then
may stay at the check's target, which the message names. The table then shows the original target
as not confirmed, with whether it was sent, and the check as not completed.

| Option | Default | Meaning |
|---|---|---|
| `--timeout SECONDS` | 1200 | How long to wait for the thermostat to report a target: 20 minutes, enough for a FRITZ! thermostat. A Zigbee thermostat answers within seconds; 300 is plenty. |
| `--interval SECONDS` | 2 | Time between two looks at the thermostat. |
| `--not-in-heating-yaml` | off | Check a thermostat that is paired but not yet in the applied `heating.yaml`. It is checked without a hold, because the controller does not drive it; without this option such a thermostat is refused, so that a typing error in the entity cannot check something the controller does not know. |

It always prints a table of the checks with pass, FAIL or skipped and the time each took, and
exits with 0 when every check passed, 1 when one failed, 2 when **the check could not complete**,
and 130 when it was interrupted. "Could not complete" means: Home Assistant refused a request (a
FRITZ! thermostat with its key lock on, for example) or could not be reached; the hold
disappeared during the check, which happens when Home Assistant restarts; or the thermostat is
off or shows no target (its room switched off or paused, summer mode, a FRITZ! thermostat in
holiday mode); run it again while the room heats. In these cases the result says so rather than
blaming the device.

**What the measured time means.** The clock starts before the command is sent and stops when
Home Assistant shows the new target. For a Zigbee thermostat that is the device's own answer,
through Zigbee2MQTT. For a FRITZ! thermostat it is what the FRITZ!Box reports, which Home
Assistant polls every 30 seconds (and once right after the command). Whether the box reports a
new setpoint before the valve has it is one of the open points of concept section 12: a time near
zero on a FRITZ! thermostat means the box reports it at once, and the valve's real delay has to be
read on the thermostat's display. Note both for each thermostat in the hardware acceptance
checklist.
