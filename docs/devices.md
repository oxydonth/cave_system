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
([below](#shelly-1-gen4-garage-door)), as do the lamps' plugs
([below](#shelly-plug-m-gen3-lamp)), and the PortaSplit through the real Midea integration
([below](#midea-portasplit-and-portasplit-cool-air-conditioner)). There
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
model has 0.5 K, like the room) and, on the FRITZ!, the room offering only its narrower 8 to 28 °C
range (concept 5.2: a target beyond it is refused, its ends are sent and compared as they are); off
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

What is confirmed and what is assumed (work package 60; `pyfritzhome` 0.6.21 and Home
Assistant, sources re-read on 22 December 2026 at 2026.12.2, unchanged in the pinned 2026.12.4; the
recorder `cave_sim.fritz.record` is how the assumed cells will be settled, from the owner's own box):

| Behaviour | Status | Where it comes from |
|---|---|---|
| Entities and IDs Home Assistant creates; heat and off; presets eco, comfort and boost; 8 to 28 °C in half degrees | Confirmed | The integration's `climate.py`, `sensor.py`, `binary_sensor.py` and `strings.json`; the device tests run the real integration |
| Home Assistant polls the box every 30 seconds | Confirmed | `coordinator.py` |
| A target of 126.5 or 127 shows as no target; summer, holiday and key lock refuse commands in Home Assistant | Confirmed | `climate.py` |
| With a neutral timetable the next-change sensors read unknown | Confirmed for Home Assistant; **assumed** that a real box sends `endperiod` 0 | `sensor.py`; no source for the box |
| The box reports a new setpoint no earlier than the valve has it (one delay for both) | **Assumed** | Concept section 12; open point 1 |
| The box learns a turn of the dial at once | **Assumed** | Concept section 12 |
| During its own window detection the target shows unchanged or as off | **Assumed**, both are played (`window_target`) | Concept section 12; open point 3 |
| A locked command is refused or ignored by the box | **Assumed**, both are played (`locked_command`) | Nothing documented |
| The measured temperature is reported live, not every few minutes | **Assumed** | `sim/README.md`, "Known differences" |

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

### Shelly Plug M Gen3 (lamp)

The lamps' plugs (concept section 18) run through Home Assistant's real Shelly integration and
its client `aioshelly` 14.8.1 in the same way, each plug with a config entry of its own and a lamp
behind it that draws a set power while the relay is on. The tests are
`tests/devices/test_shelly_plug.py`, on a home with the demo's two lamps (`Wohnzimmer Lampe` and
`Wintergarten Lampe`, with MAC addresses of their own); every other device's rows are `n/a` for
the plug, and its own rows `n/a` for every other device:

- **Entities.** `switch.wohnzimmer_lampe` for the relay (a switch, not a light: the plug's
  consumption type is not set to lights), `sensor.wohnzimmer_lampe_power` (W) and
  `sensor.wohnzimmer_lampe_energy` (kWh), and `sensor.wohnzimmer_lampe_voltage`, `_current` and
  `_temperature`, which are disabled by default and read the meter once enabled; named after the
  device's name, with their unique IDs (`<MAC>-switch:0`, `<MAC>-switch:0-power` and so on). The
  full list of what the integration creates is pinned too, the LED mode's select and the meter's
  four problem sensors among it. Work package 64's lamps file and automations rely on these IDs.
- **Switched from Home Assistant.** `switch.turn_on` and `turn_off` reach the plug's relay, one
  command each, and the state follows; the other plug is not touched.
- **Switched at the plug.** A press of the plug's own button switches the lamp, and Home
  Assistant's state follows when it happens: the plug pushes it, without any simulated time
  passing.
- **Power and energy.** The lamp's power while on, nothing while off; the energy grows by the
  lamp's power for the time it is on (7.5 Wh in an hour shows as 0.0075 kWh) and not while it is
  off.
- **Wi-Fi lost and back.** The plug's entities go unavailable at once (the other plug's stay), a
  command meanwhile is not sent, and at the integration's next try (every 60 s) they come back
  with what the plug has then: here a lamp switched on at the plug meanwhile.
- **Restore last after a power cut** (rule B2), with the lamp on before and with it off: the
  entities go unavailable, the relay drops with the power, and when power returns the plug sets
  the relay as it was, which Home Assistant shows at its next try, without a command of its own.

None of the plug's settings of rule B2 (the state at power-on, the access point, the password)
has an entity in Home Assistant; the simulated plug has `initial_state`, settable in the home
description and through the control API
([sim/README.md](../sim/README.md#simulated-shelly-plug-m-gen3-port-8483-and-on-with-plugs)). What
the simulated plug takes from Shelly's documentation and what it assumes is listed in
[sim/README.md](../sim/README.md#known-differences-from-the-real-devices). The settings and
"restore last" on the real plugs are checked on the table, by the owner's checklist of work
package 64. The owner's two real plugs came with `initial_state` `off` and their meter reports the
returned energy as well (`sensor.<name>_energy_returned`); the simulated plug does both too (seen
on the owner's device, 17 December 2026; [lamps.md](lamps.md#2-set-the-plug-up-on-the-table)).
The tests of the rule set "restore last" first, as the guide does on the real plug (its part 2.1,
line 13), and the system uses only the switch.

### Laundry plugs

The washing machine's and the dryer's plugs (work package 55, concept section 17). The simulated
FRITZ!Smart Energy 200 and 201 of the fake FRITZ!Box (`sim/cave_sim/fritz/box.py`) report a
switch, a power meter (power in mW, energy in Wh, voltage in mV) and, the 200 only, a temperature,
as pyfritzhome 0.6.21's own test data shows a FRITZ!DECT 200; the box refreshes the power every
`power_refresh` seconds (two minutes by default, as a real box is reported to). Each plug plays a
scripted cycle (`sim/cave_sim/fritz/cycles.py`): a washing machine with heating, pauses of up to
four minutes and a delayed start, and a dryer with its crease protection. The tests:

- `tests/sim/test_fritz_plugs.py`: what the real pyfritzhome client reads of the plugs, the
  refresh, switching (which ends a machine's cycle), a locked box, a plug out of reach.
- `tests/cave_laundry/test_fritz_plug.py`: both cycles through Home Assistant's real
  FRITZ!SmartHome integration and `cave_laundry`, a DECT loss shorter and longer than a refresh,
  and a plug switched off at its button.
- `tests/cave_laundry/test_shelly_plug.py`: the same rules reading a simulated Shelly Plug M Gen3
  through Home Assistant's real Shelly integration, the other plug the owner considers.
- `tests/cave_laundry/test_logic.py`: rules L2 to L8 on the same cycles seen through the refresh
  at every alignment of the box and Home Assistant's poll.

Assumed, and checked by the owner's checklist ([hardware-acceptance.md](hardware-acceptance.md#13-laundry)):
that Home Assistant reads a FRITZ!Smart Energy 201's power as it reads the 200's, the two-minute
refresh, and what a real machine draws.

### Shelly BLU RC Button 4 ZB (remote)

The lamps' remote (concept section 18, rules B4 to B6) runs through Home Assistant's real
Bluetooth and BTHome integrations and BTHome's client `bthome-ble` 3.25.0. No runner has
Bluetooth, so a simulated remote (`sim/cave_sim/bthome/remote.py`) builds each advertisement byte
for byte as BTHome v2 and Shelly's page for the model describe it: the packet id, one button object
per button, the beacon with the battery, the device type and the firmware, the sleepy flag or not,
and AES-CCM with a key made for each test, or plain from the same address. The tests hand them to
Home Assistant's Bluetooth manager in-process, from a source of their own, through the test
library's helper; the BTHome entry is the one the guide's setup makes, with the remote's address
and its key. Every address is in the range kept for documentation (RFC 7042). The device's rows
are `tests/devices/test_bthome_remote.py`, its rules' rows `tests/devices/test_remote_rules.py`
with the lamps' simulated plugs; every other device's rows are `n/a` for the remote, and its own
`n/a` for every other device:

- **Entities.** Nothing of a button before its first press; then `event.bthome_sensor_53b4_button_1`
  to `_4` (the device's name, "BTHome sensor", and four characters of its address, then the
  button), of the device class `button`, each made at its button's first press with that press as
  its first state, and `sensor.bthome_sensor_53b4_battery` (%) with the packet id and the signal
  strength. The full list is pinned. Home Assistant's list of kinds includes `hold_release`, which
  the remote does not send.
- **Each button and kind** (`press`, `double_press`, `triple_press`, `long_press`,
  `long_double_press`, `long_triple_press`, `hold_press`) reaches its own button's entity as its
  `event_type`, and no other.
- **The battery** from the beacon. The firmware is not kept: Home Assistant writes the device's
  version only at a press, from that packet, so the device shows "BTHome BLE v2 (encrypted)"; the
  owner's checklist reads the firmware in Shelly's app.
- **A repeated packet** is one event: the copies of a press within its 1.5 s, and the same packet
  heard again two seconds later and a minute later.
- **Encryption.** A plain advertisement from the remote's address is refused and raises BTHome's
  repair "encryption removed", which goes with the next encrypted press; advertisements with
  another key are not decoded, and the second starts BTHome's re-authentication; a packet with a
  lower counter is refused, except one below 100, which is taken, as after a battery change
  (concept 18.3, B6).
- **The sleepy flag**, with and without: Home Assistant records it in the entry, and the presses
  arrive either way.

The owner's real remote (firmware 1.2.13) was discovered as `BTHome sensor` followed by four
characters of its address, as the simulated remote is too (it advertises no name); its entities were `event.bthome_sensor_<xxxx>_button_1` to `_4` and
`sensor.bthome_sensor_<xxxx>_battery` (seen on the owner's device, 17 December 2026). The tests
use the same IDs (`event.bthome_sensor_53b4_button_1`), and the rules are the same
([bluetooth-sensors.md](bluetooth-sensors.md#the-lamps-remote-the-shelly-blu-rc-button-4-zb)).

The rules' rows, with the automations the generator writes:

- **B4.** Each mapped button and kind toggles its lamp once (one `toggle` call, one command at the
  plug); another kind of a mapped button and the unmapped buttons do nothing.
- **B5, nothing later.** No toggle for a reload of the automations, a reload of the remote's
  entry, a start of Home Assistant (its entities restored, its last packet replayed from the
  Bluetooth history stored before the start), the press that makes a button's entity, or a plain
  advertisement; each time the next press acts, once. The press that makes the entity is written
  to it twice, a millisecond apart, by Home Assistant's BTHome integration, and the automation's
  first condition stops the second write; its trace says so.
- **B5, the clock set back.** A press after the server's clock was set back by an hour acts: the
  first condition compares when the states were written, not the entity's state, which Home
  Assistant only raises by a millisecond then.
- **B1.** A lamp whose plug is unavailable is not switched, and the trace names the condition that
  stopped it; the press after the plug is back acts.
- **B5, two presses.** A second press while the first's toggle is on its way to the plug acts
  after it, from the state it left: the lamp goes on and off again, by two commands.

What the real remote does where the simulated one assumes (its local name, that the press packet
carries a packet id, the sleepy flag, Shelly's app) is on the owner's
[checklist](hardware-acceptance.md#12-the-lamps-remote).

### Midea PortaSplit and PortaSplit Cool (air conditioner)

The air conditioner (concept section 14) runs through Home Assistant's real Midea integration and
its client `midea-local` 15.2.1, which discover the simulated unit on UDP port 6445 and talk to it
over its encrypted version 3 connection as to a unit on the network; nothing of either is
mocked. The integration is set up with its manual config flow, with the unit's appliance ID,
address, port, token and key, as the demo's first run does it; its search of the whole network,
which it runs when it cannot reach a unit at setup, is pointed at 127.0.0.1 in the tests, so
nothing reaches beyond the simulator; a test records every discovery message, in the flow and in
a setup with the unit unreachable, and fails on one to any other address. The discovery needs
UDP port 6445 on 127.0.0.1 free, the port a running `cave demo` publishes: while the demo runs on
the same machine, every PortaSplit test fails with "address already in use", so stop it first
(`cave demo down`). The tests are `tests/devices/test_portasplit.py`; each row
runs for the PortaSplit and for the PortaSplit Cool, which has no heat. The heating's and the
garage door's rows are `n/a` for both. Time is simulated, `midea-local`'s own timers included
(its heartbeat every 10 s, its query every 30 s, its read timeout of 12 times 10 s), so the times
below are what a real installation would see from the same unit behaviour:

- **Entities.** `climate.air_conditioner`, `switch.air_conditioner_outdoor_silent_mode`,
  `sensor.air_conditioner_indoor_temperature`, `sensor.air_conditioner_real_time_power` and the
  energy sensors, and the rest of the full list, which is pinned. The IDs follow the config
  entry's title, which the manual flow the tests use sets to "Air Conditioner" whatever the
  unit is called; a unit added through the search with a cloud login is named as in the
  MSmartHome app instead, for example `climate.portasplit`. The cooling work packages rely on
  the names of the manual flow ([sim/README.md](../sim/README.md#the-demo-home-and-its-entity-ids)
  lists them).
- **Modes, range and step** come from the unit's capability reply: off, auto, cool, dry, heat
  (not on the Cool) and fan only; 16 to 30 °C in half degrees; six fan modes, four swing modes,
  six presets.
- **A command and its report.** A target and mode set through Home Assistant reach the unit as one
  command, its reply shows in Home Assistant at once, the compressor starts and the room cools;
  the power query shows the unit's power within 30 s.
- **The outdoor silent mode** through its switch; a change at the remote shows only at the next
  query (within 30 s), because the unit's pushed report does not carry it.
- **A change at the remote** reaches Home Assistant at once when the unit pushes it, and at the
  next query, here after 25 s and never more than 30 s, when it does not.
- **Unreachable and back.** A Wi-Fi outage shorter than two minutes is not noticed at all: the
  unit shows as before throughout. A longer one
  is noticed after 127 s (twelve read timeouts of 10 s, then a connection attempt that is not
  answered); after 30 minutes away the unit is seen again 245 s after it is back, because
  `midea-local` waits 5, 10, 20 ... up to 600 s between attempts. The same for a power cut.
- **A connection closed and refused** for 300 s shows as unavailable at once and as back about
  317 s later.
- **A restart of Home Assistant while the unit cools** sends it nothing and shows it cooling. The
  test reloads the config entry, which is what a restart does to the integration; it does not
  restart Home Assistant itself.
- **A target kept or rounded up** (core issue 194444): what Home Assistant shows is what the unit
  reports, 23 °C for a 22.5 it took as 23. The range the capabilities give bounds what Home
  Assistant sends.
- **A command right after another lost** (core issue 195799): no error and no reply; Home
  Assistant keeps showing what the unit last reported, so the loss shows only as a change that
  did not happen.
- **A full water tank** stops the unit: the power drops to 0 within 30 s, and the unit shows off
  or, if it reports as before, cooling while it does nothing.
- **Capabilities that leave out modes** (Midea AC LAN issue 1008) hide them in Home Assistant,
  although the unit has them; a mode set at the remote shows all the same.

**Cooling costs.** The matrix's section "Cooling costs" (work package 29, concept rule K8) runs
`cave_costs` on the unit's energy counter as Home Assistant's real Midea integration reports it
from the simulated unit, in `tests/devices/test_cooling_costs.py`, for the PortaSplit and the
PortaSplit Cool alike. Its rows: three hours without Wi-Fi, after which the energy drawn meanwhile
is counted and priced in the hour the counter returns; a dip of the counter and its recovery,
which cost nothing extra; a misdecoded drop that the recorder turns into a spike, which is held
and turns the problem on; a reset of the counter to zero, from which it counts on; a restart of
the Midea integration and of `cave_costs`, after which nothing is counted twice; a price entity
that changes within an hour, which prices it by the time each price held; the three formats of
the unit's power reply, each read as `midea-local` 15.2.1 reads it (format 12 for the model
`00000Q16`, as for `00000Q1B` and `00000Q1F`, format 1 for any other model, unless the unit's
capabilities report energy statistics); and the statistics emptied, after which the figures and
`cave_costs`' own statistic come back from its storage (rule K10). The counter's hourly
statistics are compiled by Home Assistant's own recorder, with `do_adhoc_statistics` for every
five minutes that have ended, because the test harness turns the recorder's timer off; the
counter is read through `cave_costs` at five past each hour, as at home. What each format decodes
from the same counter and power is the table under "The power query's format" in
[sim/README.md](../sim/README.md#simulated-portasplit-tcp-port-6444-udp-port-6445-with-a-portasplit).

What the simulated unit takes from `midea-local`, from reports and what it assumes is listed
message by message in [sim/README.md](../sim/README.md#simulated-portasplit-tcp-port-6444-udp-port-6445-with-a-portasplit);
recording the real unit's messages settles the assumptions
([hardware-acceptance.md](hardware-acceptance.md#recording-the-portasplits-messages)).

### QUNDIS Q caloric 5.5 (allocator by radio)

The heat cost allocators received by radio (concept section 15.3, work package 30) are no part of
the heating's control: the heating's capabilities are `n/a` for them, and theirs for every other
device. The tests are `tests/devices/test_allocator.py`. The simulator's allocators
(`sim/cave_sim/wmbus/`) send C-mode telegrams in the format of wmbusmeters' own test telegram of
the `qcaloric` driver for version 0x3a, with invented serial numbers, plain and encrypted with
OMS security mode 5, over a season that crosses the reference date; the pinned wmbusmeters image
decodes them, run as the service runs at home (`wmbusmeters/entrypoint.sh`, the files
`./cave apply` writes), and what it publishes is handed to Home Assistant's MQTT integration of
the test library. Docker runs the image, so these rows run in the pipeline and are skipped where
Docker is missing. Its rows say:

- **Decoded.** The current value, the reference-date value and last month's value with their
  dates are exactly what the simulated display showed, with and without encryption.
- **The daily reading.** The first telegram of a day becomes that day's reading of the source
  `radio`, a second one of the same day does not; the first after the reference date brings the
  reference-date value.
- **Cannot decrypt.** A missing key, a wrong one and a key for a device that does not encrypt
  each publish no value, and the costs' problem sensor names the reason.
- **Neighbours.** Telegrams of devices that are not configured, a device of another make with
  the same number among them, leave no trace in wmbusmeters' log, on the broker or in the costs.

What the simulated allocator assumes (it counts evenly through a day, its device clock is exact)
is listed in [sim/README.md](../sim/README.md#known-differences-from-the-real-devices); what only
the real allocators show is the point of [hardware-acceptance.md](hardware-acceptance.md#10-the-allocators-by-radio).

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
