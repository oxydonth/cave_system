# Hardware acceptance: what to verify on real devices

Everything in this repository was proven against simulated devices and Home Assistant's own
integrations. A simulator is a model built from documentation, so a few things can only be found
out on real devices. [`cave device-check`](devices.md#checking-a-real-thermostat-cave-device-check)
asks each thermostat the questions the tests ask the simulators; this checklist is what it cannot
ask: how the real devices behave where the simulators had to guess, and what depends on your
building and your network.

Work through it once, after the trial room of [pairing.md](pairing.md) is running, and again for
whatever you add later that behaves differently (another model). Tick each box when you have the
answer, write the answer in the line below it, and do what the point says with it. Most points
take a few minutes of watching and some a few hours of waiting; the longest, the timetable, takes
a day.

## A home with FRITZ! thermostats only: the first day

If your home has FRITZ!Smart Thermo 302 and nothing else (no coordinator, no Zigbee sensor or
contact), this is the list, in the order of the day the thermostats arrive. The points that need a
Zigbee device do not apply; the room is described with
[the example for such a home](pairing.md#a-home-with-fritz-thermostats-only). FRITZ!Smart Control
440 room sensors and 350 window contacts add point 1.9, on the day they arrive.

| Order | Point | For you | Write down |
|---|---|---|---|
| 1 | [Before you start](#before-you-start) | Yes, with one FRITZ! room as the trial room. Check also that `./cave bootstrap` ended without "FRITZ!SmartHome is not set up"; a line saying that presence is not set up is fine for now, point 4 is about it | The `device-check` output |
| 2 | [1.1 When the FRITZ!Box reports a new setpoint](#11-when-the-fritzbox-reports-a-new-setpoint) | Yes | Report time, valve time |
| 3 | [1.2 Its own window detection](#12-what-the-fritzbox-reports-during-its-own-window-detection) | Yes, and it matters more: in a room without a FRITZ!Smart Control 350 it is the only window pause | Unchanged or off; whether it flaps |
| 4 | [4. Presence through the FRITZ!Box](#4-presence-through-the-fritzbox) | Yes, if you want the setback while nobody is home | How long leaving and returning take |
| 5 | [1.6 The server's absence](#16-the-servers-absence) | Yes | What the thermostats did |
| 6 | [1.3 A neutral FRITZ!Box timetable](#13-a-neutral-fritzbox-timetable) | Yes, over the first day and night | Neutral, or the time it changed |
| 7 | [1.8 The FRITZ!Box restarting](#18-the-fritzbox-restarting) | Yes, at the next FRITZ!OS update, or when you restart the box anyway | How long the thermostats were unavailable |
| 8 | [6. The server](#6-the-server) | Yes, as for any home | As there |
| 9 | [1.9 The FRITZ! room sensor and window contact](#19-the-fritz-room-sensor-and-window-contact) | Yes, once you have a FRITZ!Smart Control 440 or 350 | Alarm on when open; delays; the offset |
| — | 1.4, 1.5 (Sonoff), 1.7 (a room sensor), 2 (Zigbee range), 3 (the coordinator), 5 (recording Zigbee devices) | No: you have none of these | — |

What such a home does without (a room sensor, humidity warnings, a window pause from a contact) is in
[hardware.md](hardware.md#a-home-with-fritz-thermostats-only); none of it is a point to check.

## Before you start

- [ ] The trial room is paired, described in `cave/heating.yaml`, applied, and its schedule exists
  ([pairing.md](pairing.md#5-describe-the-rooms)).
- [ ] `./cave device-check` passed for each of its thermostats. Keep its output: the times are used below.
- [ ] You can open Home Assistant's **History** and **Logbook** (sidebar) and Zigbee2MQTT's web page
  (`http://<server>:8080`).
- [ ] You know the entity IDs of the room (`climate.cave_<room>` is the room, `sensor.cave_<room>_reason`
  says why it is where it is, `binary_sensor.cave_<room>_problem` says whether something needs attention).

Some observations take hours and run through the night. The nightly update (03:30) restarts the
stack when it installs a new release: the History then has a gap, and for five minutes after the
restart a dial turned on a thermostat is not taken over (`confirm_timeout`). For the length of this
checklist set `CAVE_AUTO_UPDATE=0` in `/opt/cave/.env` (`sudo -u cave editor /opt/cave/.env`), which
stops only the timer-started updates, and **set it back to `1` when you are done**; check afterwards that
`.env` says `1` again. Run `cave device-check` by day for the same reason.

Every observation below is a look at the **History** of an entity (Home Assistant, sidebar, pick the
entity and a time span), and the controller's own words are in `sensor.cave_<room>_reason` and the
problem sensor's attribute `messages`.

## 1. The open points of concept section 12

[Concept section 12](concept.md#12-risks-and-open-points) lists what is not confirmed without
hardware. The controller is built so that it works whichever way each turns out; the checks tell
you which way it is, so that the documentation and the simulators say what the real devices do.

### 1.1 When the FRITZ!Box reports a new setpoint

Whether the FRITZ!Box reports a new target before the valve has it, or only after the valve has it
(about three minutes on the 302, up to fifteen on the 301), is not known. The simulator does both.

- **Observe.** `cave device-check` printed how long the FRITZ! thermostat took to report a target half
  a degree higher: a time near zero means the box reports at once. Then read the thermostat's own
  display: set a target in Home Assistant (the room's card, any change) and note after how many
  minutes the number on the thermostat's display follows. Do it three times and write down the
  longest. A target set by hand is an override that lasts until the room's next schedule change or six
  hours; press **Resume schedule** on the room's card when you have the numbers, and check that
  the room reads its schedule's temperature again.
- **Result:** report time ______ , valve time ______ .
- **Do with it.** If the box reports within the time the valve takes (the first case), nothing to
  change. If the valve needs longer than 20 minutes, which is the controller's patience for a FRITZ!
  thermostat (`timing: confirm_timeout_slow`, [the integration's README](../custom_components/cave_heating/README.md#timing)),
  raise that value in `heating.yaml` above the time you measured, and apply. Either way, a result
  that the simulators cannot play, for instance a report that comes before the valve has the
  value but never at a fixed delay, is a defect to report as an issue in the repository, with the
  numbers, so that the fake FRITZ!Box is changed (`sim/README.md` lists its known differences).

### 1.2 What the FRITZ!Box reports during its own window detection

The FRITZ! thermostat can detect an open window by a fast temperature drop and close its valve. The
box may then show the target unchanged, or as OFF. The simulator plays both.

- **Observe.** On a cold day, in a room that is heating, open a window wide. The thermostat reacts to
  a fast fall of the temperature, so it may take a few tries; it shows a window symbol when it has
  detected it, and the FRITZ!Box reports it as `binary_sensor.<name>_open_window_detected`. Watch
  `climate.<name>`: does it keep its target and mode, or show `off`? Watch the room's problem sensor
  and its `messages` for a minute after. If the detection never fires, write that down and move on.
  Close the window again, and if the room has a window contact its pause ends two minutes later: check that the
  room is back at its target.
- **Result:** target unchanged / shows off (cross out one).
- **Do with it.** Unchanged: nothing. Shown as `off`: the controller takes it for a mode changed by
  hand and puts the thermostat back to heat, which is a command to the thermostat every time the
  detection fires, up to 20 an hour before it holds back. If the room's problem sensor then comes on
  or the thermostat keeps flapping, report the behaviour as an issue. The detection cannot be
  switched off: AVM's knowledge base article 3391 ("Fenster-auf-Erkennung für
  FRITZ!-Heizkörperregler nutzen", read on 5 December 2026) says it is always on, for every
  thermostat, and offers only its sensitivity and how long the valve stays closed
  ([pairing.md](pairing.md#the-window-pause-without-a-window-contact) has the labels). An earlier
  version of this point said to switch it off in a room with a window contact; the box does not
  offer that. So:
  - **It fires without an open window, or flaps:** set its sensitivity to `niedrig` (a fall of
    1.9 °C within 2 minutes), and see whether that is enough.
  - **A room with a window contact** (Zigbee, or a FRITZ!Smart Control 350): the contact pauses
    the heating anyway, so `niedrig` costs nothing there. Do not link a 350 to the thermostat in
    the FRITZ!Box ([pairing.md](pairing.md#with-a-fritz-room-sensor-and-window-contacts) says why).
  - **A room without a window contact:** the thermostat's own detection is that room's only window
    pause, so keep it as sensitive as the room allows. Do not list
    `binary_sensor.<name>_open_window_detected` under `windows:` instead;
    [pairing.md](pairing.md#the-window-pause-without-a-window-contact) says why.
- **Three more observations, for the window reminder's `detection`** (concept section 5.10, W4).
  In a bathroom on a cold day, with the room heating, and the history of
  `binary_sensor.<name>_open_window_detected` open beside you:
  - [ ] **Tilted.** Tilt the window and leave it for 15 minutes. Did the window mode start?
  - [ ] **Closed early.** Open the window wide until the window mode starts, then close it after
    two minutes. Did the sensor go `off` before the valve's minutes set in the FRITZ!Box were over?
  - [ ] **Left open.** Open the window wide until the window mode starts, and leave it open past
    the end of the mode and 15 minutes more. Did the mode start again while the window stayed open?
- Result: tilted starts it: yes / no ; ends when closed: yes / no ; starts again while open:
  yes / no.
- **Do with it.** These say what a reminder from the detection is worth in a room without a
  contact; `detection` stays `false` unless they and the counts on the insights say it helps. A
  mode that ends when the window is closed would make the detection better than concept section
  5.10 assumes: report it, with the history.

### 1.3 A neutral FRITZ!Box timetable

What a timetable has to look like so that the box never changes the thermostat's target by itself
is not confirmed. [pairing.md](pairing.md#give-it-a-timetable-that-changes-nothing) says: no switching times, equal
comfort and saving temperature.

- **Observe.** Touch nothing for a whole day and night. Open the **History** of the FRITZ! thermostat
  `climate.<name>` and of its room `climate.cave_<room>` for the 24 hours. The thermostat's target
  may only change when the room's does (the controller's schedule at work). A step at any other
  time came from the box, most likely at a time that used to be a switching time. Also look at
  `sensor.cave_<room>_reason`: `override` appearing without you touching anything means the thermostat
  changed its target and the controller took it for a dial turn.
- **Result:** neutral / changed at ______ .
- **Do with it.** A step means the timetable still switches: open the thermostat's profile in the
  FRITZ!Box, find that time and remove it, and run the day again. When you have the recipe that
  works, write it into [pairing.md](pairing.md#give-it-a-timetable-that-changes-nothing) in a pull request, replacing the
  intention with what you found.

### 1.4 Whether and when a Sonoff leaves the external temperature, and whether it comes back

A Sonoff thermostat regulates on the room temperature the controller writes to it. The TRVZB is
documented to go back to its own sensor after two hours without a value, showing
`remote_source_offline` as its sensor selection, and to return when the next value arrives. For
the TRV Gen2 that is assumed. It matters because, if a thermostat never lets go, a dead room-sensor
battery leaves it regulating on a number that no longer changes.

- **Observe.** Do this on a mild day, or in a room you do not need warm: for three hours the room is
  switched off, which means its radiators heat only against frost. In a room with a Sonoff, a room
  sensor and the feed running, switch the room off in the dashboard (the feed stops while it is off).
  Open the History of `select.<name>_temperature_sensor_select`. Wait three hours. Then switch the
  room back on: the feed starts again at once. Watch the select for ten minutes, and check that
  the room's thermostat is in the mode `heat` and at the room's target again.
- **Result:** went to `remote_source_offline` after ______ ; came back by itself / only after the controller's
  write (5 minutes after the feed resumed).
- **Do with it.** Both ways are covered: the controller leaves the switch alone and writes the
  selection again after the feed resumed. If the select **never** leaves `remote_temperature`, the
  thermostat holds the last value for good: report it as an issue (the answer decides whether a
  stale room sensor has to be handled differently), and in the meantime watch the battery level
  of the room sensors on the Maintenance view.

### 1.5 What a Sonoff reports while its own frost protection is heating

With the thermostat in the mode `off` in a cold room, a Sonoff opens its valve below its frost
protection temperature (5 to 15 °C on the TRV Gen2, per its Zigbee2MQTT page). The simulator opens
the valve and reports `off`. What a real one reports is not known.

- **Observe.** Switch the room off in the dashboard: its radiators now heat only against frost. Let
  the room cool below the thermostat's frost protection temperature (read it on its Zigbee2MQTT
  page: `frost_protection_temperature`; the room is cold only on a cold day or in an unheated room)
  and watch `climate.<name>` in the History: does the mode stay `off`, does `hvac_action` show
  heating? You may raise `frost_protection_temperature` to 15 °C to shorten the wait, but **write down
  its value first**. The controller does not manage that setting, so if you leave it at 15 °C every
  room you switch off later is heated to 15 °C and nothing on the dashboard says why. When you have
  the result, set it back to the value you wrote down, and look at the device's Zigbee2MQTT page to
  check that it is back. Switch the room on again.
- **Result:** mode stays off / flips to ______ .
- **Do with it.** Staying `off`: nothing. A mode that flips to `heat` is taken for a change by hand
  and put back, a command each time. The command budget (20 an hour) bounds it and turns the
  room's problem sensor on. Report what you saw as an issue.

### 1.6 The server's absence

Requirement R9: if the server is down, the radiators keep their last setpoint and their frost
protection, and a radiator that was off stays off.

- **Observe.** With one room heating and another switched off, run `sudo -u cave ./cave down`,
  and wait ten minutes: Home Assistant records nothing while it is down, so watch the thermostats'
  displays (the targets they show, and whether the switched-off room's radiator stays cold) and
  write them down. Then `sudo -u cave ./cave up`, wait until `sudo -u cave ./cave status` says
  healthy, and check that the rooms are back at their targets. The radiators are not controlled
  for those ten minutes.
- **Result:** the thermostats kept their targets / did something else: ______ .
- **Do with it.** Anything else than keeping their last setpoint is a defect to report.

### 1.7 A room sensor in a perfectly steady room

Home Assistant records a state only when a value changed, so a sensor that is alive and reports
every hour, but whose temperature, humidity and battery level all stay exactly the same, would look
silent ([issue #21](https://github.com/oxydonth/cave_system/issues/21)). The room therefore judges
the sensor by its `sensor.<name>_last_seen`, which Zigbee2MQTT moves with every message (concept
section 5.4). This was proven against the simulators only: whether a real SNZB-02P sends a message
at least every three hours when nothing changes, and whether Zigbee2MQTT then moves `last_seen`, is
what this point checks.

- **Observe.** After pairing, open the room sensor's device page in Home Assistant: `Last seen`
  is listed under Diagnostic, enabled, with a time. If it is disabled, open the entity's settings:
  when Home Assistant says it was disabled by the integration, run `./cave apply` (or restart Home
  Assistant), which enables it; when it says disabled by the user, enable it there by hand
  (`cave_heating` leaves an owner's choice alone). Then look again a minute later: about half a
  minute after it was enabled every Zigbee device shows unavailable for a moment (Home Assistant
  reloads its MQTT integration), and their values return within another half minute. Note how
  long it took, and whether a thermostat received anything but its settings meanwhile
  (`sudo -u cave ./cave logs --tail 200 zigbee2mqtt`). Then, after a night in which the room was
  empty and steady, open the **History** of the sensor's temperature and humidity. Is there a
  stretch of three hours or more in which neither changed? If so, did the room's
  `climate.cave_<room>` show the sensor's temperature throughout (not the thermostats' average)?
  `Last seen` has no history (the recorder leaves it out, `homeassistant/configuration.yaml`):
  how often the sensor sent during the stretch shows in Zigbee2MQTT's log, one `MQTT publish`
  line on `zigbee2mqtt/<name>` per message. For a whole night:
  `sudo -u cave ./cave logs --since 12h --tail all zigbee2mqtt | grep "topic 'zigbee2mqtt/<name>'"`.
  A restart of Home Assistant or Zigbee2MQTT adds one such line that is not a message from the
  sensor: Zigbee2MQTT sending its states again.
- **Result:** longest steady stretch ______ ; longest gap between two messages of the sensor
  ______ ; the room showed the thermostats' reading: yes / no.
- **Do with it.** A gap between messages longer than three hours means the sensor reports less often
  than assumed: raise `sensor_stale` in the `timing:` block above that gap, and report it on the
  issue. The room showing the thermostats' reading while `Last seen` moved is a defect to report.

### 1.8 The FRITZ!Box restarting

Not one of the points of concept section 12, but of the same kind. A FRITZ!OS update restarts the box, and with it the DECT base. The fake FRITZ!Box can be down, and
the tests show what Home Assistant and the heating then do (`tests/fritz_home/test_restart.py`):
the thermostats are unavailable while the box is down, each room whose only thermostat that is is
unavailable and its problem sensor names the thermostat, the controller sends them nothing, and
afterwards each thermostat that differs from its room's target gets one command. What happens in
between depends on how the restarting box fails a request, which is not confirmed without a real
box ([sim/README.md](../sim/README.md#known-differences-from-the-real-devices)):

- If it refuses the connection, or does not accept it in time, Home Assistant sets the
  FRITZ!SmartHome integration up again by itself, with a delay that grows up to ten minutes, so
  the thermostats can stay unavailable for up to ten minutes after the box is back.
- If it accepts the connection and then answers with an error, with a page Home Assistant cannot
  read, or not at all, Home Assistant gives the integration up (its state is then `setup_error`)
  and does not try again: the thermostats stay unavailable until it is reloaded. The heating goes
  on by itself after that.

Also not confirmed: how long a restart takes, and what the box reports for the thermostats right
after.

- **Observe.** At the next FRITZ!OS update (or restart the box from its interface on purpose), note
  when it went, when it was back, and in the **History** of a FRITZ! thermostat `climate.<name>`
  when it was unavailable. Afterwards the rooms are at their targets, and the thermostats' displays
  show the same targets.
- **Result:** box away ______ min, thermostats unavailable ______ min; afterwards at their targets
  yes / no; FRITZ!SmartHome's state if they did not come back: `setup_retry` / `setup_error` / ______ .
- **Do with it.** Thermostats at their targets: nothing. If they are still unavailable ten minutes
  after the box is back, look at FRITZ!SmartHome's state under **Settings**, **Devices &
  services** and write it down, then reload FRITZ!SmartHome: under **Settings**, **Devices & services**, open FRITZ!SmartHome and reload its entry from the entry's menu, or restart Home Assistant with `sudo -u cave ./cave restart homeassistant` (the menu's labels are not checked here). Each room is brought in line by itself
  once its thermostat is back. Report a state other than `setup_retry` as an issue, with the times;
  so is a thermostat that comes back with another target that the controller does not correct
  within its 20 minutes.

### 1.9 The FRITZ! room sensor and window contact

The fake FRITZ!Box plays the FRITZ!Smart Control 440 and 350 from FRITZ!'s interface document, the
client library and one real 350 in Home Assistant's issue tracker (`sim/README.md` lists what is
assumed). Four things are not confirmed without real devices (concept section 12):

1. that the 350's alarm, `binary_sensor.<name>_alarm`, is on while the window is open and off
   while it is closed (FRITZ!'s document does not say which state is open);
2. how long an opened or closed window takes to reach Home Assistant: the integration asks the box
   every 30 seconds, so up to about 30 seconds if the 350 tells the box at once;
3. how long a 440 or 350 that has stopped answering (batteries out, out of reach) stays present in
   the box, so that its entities stay available in Home Assistant;
4. how the box's automatic offset behaves (pairing.md,
   [with a FRITZ! room sensor](pairing.md#with-a-fritz-room-sensor-and-window-contacts)): how often
   and in which steps it changes the thermostat's offset, and whether the thermostat reports its
   reading with the offset (`climate.<name>`'s current temperature near the 440's) or without it.
   The simulator changes it at each of its steps, in 0.5 °C steps, and reports the reading with it.

- **Observe.** (1) and (2): with the room heating, open the window with the 350 and watch
  `binary_sensor.<name>_alarm` and `binary_sensor.cave_<room>_window_open` in the **History**: note
  the seconds from opening to the alarm turning on, and from closing to it turning off; the pause
  follows a minute and two minutes later. Do it three times. (3): take the batteries out of the 350
  while the window is closed, and note after how long its alarm shows `unavailable`; put them back
  and note how long until it is `off` again. The same with the 440 and
  `sensor.<name>_temperature`; while the 440 is away the room shows its thermostat's reading.
  (4): before enabling the automatic offset, note the thermostat's and the 440's readings for an
  hour; enable it, and for a day watch the **History** of `climate.<name>` (its current
  temperature) beside `sensor.<name>_temperature` of the 440, and the offset in the thermostat's
  profile in the FRITZ!Box now and then. Note whether the room (the 440) still stays below its
  target while the radiator is hot, and whether `binary_sensor.<name>_open_window_detected`
  turns on when the offset changes, with no window opened. `sensor.cave_<room>_reason` must not
  show `override` through any of it.
- **Result:** alarm on when open: yes / no; open ______ s, closed ______ s; 350 unavailable after
  ______ , back after ______ ; 440 unavailable after ______ ; the offset changed every ______ in
  steps of ______ ; the thermostat reports with the offset: yes / no; below target while the
  radiator is hot: yes / no, by ______ ; window detection on an offset change: yes / no;
  `override` seen: yes / no.
- **Do with it.** The alarm the other way round (on while closed) is a defect in the fake box and
  in this guide: report it as an issue at once, and until it is fixed do not list the 350 under
  `windows:`. Delays of more than a minute, a device that stays available for hours after it
  stopped answering, an offset that does not follow the 440, a room that stays clearly below its
  target with it, an offset change that sets off the window detection (meanwhile set its
  sensitivity to `niedrig`, point 1.2), or `override` without a hand at the thermostat: report each as an issue with the numbers, so that the fake FRITZ!Box and
  concept section 12 say what the real one does. Everything as expected: nothing to change.

## 2. Radio range

Battery-powered Zigbee devices do not relay for each other, so each one has to reach the
coordinator, or a mains-powered Zigbee device, directly.

- **Observe.** For every Zigbee device note its link quality in Zigbee2MQTT's **Devices** list (the
  LQI column). Compare the farthest rooms with the nearest. Then watch for a week: **Unavailable devices**
  on the Maintenance view, and the problem sensors, must stay quiet; a device that is lost and
  found again repeatedly is at the edge.
- **Result:** the lowest LQI ______ in the room ______ ; devices lost in the week: ______ .
- **Do with it.** A device that drops out is the reason for one of two things: put a mains-powered
  Zigbee plug between it and the coordinator as a relay, or use a FRITZ!Smart Thermo 302 in that
  room ([hardware.md](hardware.md#where-the-coordinator-goes)). Moving the coordinator is the third:
  it is on a cable, and the best place is central. Concrete walls and floors are the usual cause.

## 3. The coordinator

The SMLIGHT SLZB-06MG24 is attached by network. Check that it holds.

- [ ] **It reconnects after a reboot of the server.** `sudo reboot`; when the server is back, `sudo -u cave ./cave status`
  is healthy, Zigbee2MQTT's page opens and the devices are available without pairing again. While the
  server reboots, nothing controls the radiators; they keep their last setpoint.
- [ ] **It survives its own power loss.** Unplug the coordinator for a minute and plug it back; meanwhile the Zigbee thermostats keep their
  setpoint and receive nothing, and the room sensors and window contacts are not heard. Look at
  `sudo -u cave ./cave logs --tail 100 zigbee2mqtt`: does Zigbee2MQTT reconnect by itself, or exit? The
  stack restarts it if it exits, but note how long the devices were unavailable, and check that every
  device is available again afterwards (**Unavailable devices** on the Maintenance view reads "All devices are available.").
- [ ] **Its address is fixed.** The FRITZ!Box always gives it the same address ([install.md](install.md#2-give-the-server-a-fixed-address)),
  the same as `CAVE_Z2M_SERIAL_PORT` in `.env`.
- [ ] **The network key is backed up.** `CAVE_DATA/zigbee2mqtt/configuration.yaml` is in the latest
  backup ([operations.md](operations.md#backups)); without the key every device has to be paired again.
- [ ] **Every Zigbee device reports and takes a command under the broker's access control list.**
  Since work package 62 Zigbee2MQTT logs in with its own login, `zigbee2mqtt`, and the broker lets
  it use only its base topic and the discovery prefix ([The broker's
  logins](operations.md#the-brokers-logins)); the pipeline shows that with the simulator standing
  in for Zigbee2MQTT, never with the real one, and a rule too narrow would drop a device's states
  without an error. After the first update with the list, and whenever a release changes
  `mosquitto/acl`: every Zigbee device is available (**Unavailable devices** on the Maintenance
  view reads "All devices are available."), each room sensor's and window contact's values change
  in Home Assistant within its usual interval, each thermostat takes a target set on the
  dashboard (its own display shows it), and Zigbee2MQTT's page shows the bridge online. The
  broker's log shows Zigbee2MQTT under its own login: `sudo -u cave docker compose logs mosquitto
  | grep "u'zigbee2mqtt'"`.
- Result and the coordinator's firmware version (Zigbee2MQTT, **Settings**, **About**): ______ .

## 4. Presence through the FRITZ!Box

The demo cannot test this: the simulated FRITZ!Box has no TR-064 interface, which FRITZ!Box Tools
needs, so presence from the FRITZ!Box is unproven until it runs against a real one.

- [ ] Your phone's tracker is enabled and reads `home` on the Wi-Fi, and is listed under `presence`
  ([phone-and-remote.md](phone-and-remote.md#3-presence-setting-the-heating-back-when-nobody-is-home)).
- [ ] **Leaving.** Turn the phone's Wi-Fi off (if someone else's phone is listed and at home, the home
  stays occupied; do this when you are the one at home or take theirs off too). After `away_delay` the
  rooms heat at the away temperature, until the Wi-Fi is back on, so do not leave it off for longer than the
  test. Note how long the tracker takes to read `not_home`, and
  then how long `binary_sensor.cave_home_occupied` takes to go off (the tracker's delay plus `away_delay`).
  The rooms' reason (`sensor.cave_<room>_reason`) should read `away`.
- [ ] **Returning.** Turn the Wi-Fi on again: the home is occupied and the rooms go back to their
  schedule within moments. Check that `sensor.cave_<room>_reason` no longer reads `away`.
- [ ] **A sleeping phone.** Leave the phone idle on a table for an hour with the screen off. The home
  must stay occupied. If it flips to away, raise `away_delay` in `heating.yaml` or the tracker's
  **consider home** option ([phone-and-remote.md](phone-and-remote.md#35-what-the-away-delay-does)).
- [ ] **With an indoor camera** ([cameras.md](cameras.md)): turn the Wi-Fi of one phone off while its
  owner stays at home and nobody else's listed phone is there. After the away delay the home counts as
  empty and the camera watches the person at home. Check that this is what you expect, and that
  **Camera paused** stops it.
- Result: tracker takes ______ to leave; occupied changes after ______ .

### 4.1 On our way, from outside

"On our way" ([phone-and-remote.md](phone-and-remote.md#44-warm-the-rooms-on-the-way-home), concept
section 5.21) is tapped far from home over the VPN. The tests prove it with simulated phones; what a
real FRITZ!Box says of a phone on its VPN, and how long real rooms take, they cannot.

- [ ] **A phone on the VPN is not at home.** Away, on mobile data with the VPN on and nobody at home:
  the phone's chip under "Who is home" stays grey for ten minutes. If it is coloured, the home counts
  as occupied whenever the VPN is on: the rooms follow their schedule, and "On our way" is not there.
  In a holiday or with `away` it is there, but the VPN switched off and on again would then end the
  holiday as an arrival: do not use it, and write that down.
- [ ] **The tap.** With the home away, tap **On our way**: the sentence with the time appears, and each
  room that follows away shows `warmup` and its own comfort temperature. The lamps, the camera and the
  TV do nothing, and no message comes.
- [ ] **The arrival.** When the first phone is back on the Wi-Fi the sentence is gone and the rooms show
  what their schedule asks.
- Result: a phone on the VPN counts as home: yes / no ; last room at comfort ______ h after the tap,
  from ______ °C . Write down only hours, no dates.

## 5. Recording a real device's messages for the simulators

The simulators publish what their models say a device publishes. A recording of a real device
replaces that, so the simulators converge on reality. It is optional, and it goes through a pull
request like any other change. The tool is in `sim/cave_sim/zigbee/record.py`; the details are in
[sim/README.md](../sim/README.md#models-fixtures-and-recordings).

You need a development checkout (`make setup`), and the real Zigbee2MQTT's broker. The broker
listens on the server's loopback address only, so open a tunnel from your development machine:

```sh
ssh -N -L 1883:127.0.0.1:1883 <your user>@<server>
```

Pair the device under a friendly name with a capital letter or a space in it (the names of
[pairing.md](pairing.md#1-choose-the-names) have both), then record, in a second terminal, with
Home Assistant's broker login from the server's `.env`, which may read both Zigbee2MQTT's topics
and the discovery messages the recorder takes (Zigbee2MQTT's own login is for Zigbee2MQTT alone,
[The broker's logins](operations.md#the-brokers-logins)):

```sh
export CAVE_MQTT_USER=cave CAVE_MQTT_PASSWORD='<from /opt/cave/.env>'
cd sim && uv run python -m cave_sim.zigbee.record --host 127.0.0.1 --username "$CAVE_MQTT_USER" \
    --password-env CAVE_MQTT_PASSWORD --friendly-name "Wohnzimmer Heizung Fenster" \
    --model TRV-ZBT --seconds 120
```

`--model` is one of `TRV-ZBT`, `TRVZB`, `BTH-RA`, `SNZB-02P` and `SNZB-04P`. While it records, make the
device report: turn the dial, open the window, or publish `{"state": ""}` to `zigbee2mqtt/<name>/get`.
The recording replaces `sim/cave_sim/zigbee/fixtures/<model>.json`. Then:

```sh
cd sim && uv run python -m cave_sim.zigbee.fixtures --check
make check
```

The check compares the recording with the model (entities, modes, ranges, steps, options,
payloads, command topics) and names what to change in `sim/cave_sim/zigbee/models.py` where they
differ. Fix the model, run `make check` again, and open a pull request with the recording and
the change (`CLAUDE.md` has the delivery rules). Read the recording before you commit it: it is
a real device's messages. There is no recorder for the FRITZ!Box: what a real box reports is noted by hand in
[devices.md](devices.md) and `sim/README.md` under the known differences.

### Recording the Shelly 1 Gen4 of the garage door

No real Shelly 1 Gen4 has been seen: the simulated one answers what Shelly's documentation
describes, and assumes the rest (its firmware, its application name, the prefix of its ID, its
list of methods, its settings as it comes; [sim/README.md](../sim/README.md#known-differences-from-the-real-devices)).
Record the real device's answers once it is on the Wi-Fi with its password, **before it is wired
to the opener**: recording only reads, but nothing should be able to reach a Shelly that drives a
door while you work on it. From a development checkout in the same network:

```sh
export CAVE_SHELLY_PASSWORD='<the password you gave the Shelly>'
cd sim && uv run python -m cave_sim.shelly.record --host <the Shelly's address> \
    --password-env CAVE_SHELLY_PASSWORD
make check
```

- [ ] The recording replaced `sim/cave_sim/shelly/fixtures/S4SW-001X16EU.json`, with a `source`
  that starts `recorded:` and names the firmware.
- [ ] Read the file before you commit it; nothing of your home may be left. The recorder replaces:
  the Shelly's MAC address in every spelling, its ID and its name by the placeholders `@MAC@`,
  `@ID@` and `@NAME@`; the names you gave its input, its switch and any script by `null`; the
  names of your Wi-Fi networks (the station's, the second station's, the Shelly's own access
  point's); the router's BSSID (its MAC address, which public Wi-Fi databases map to a street
  address); the Shelly's addresses (IPv4, IPv6, Ethernet, a static address with its netmask,
  gateway and name server); latitude and longitude (the time zone stays); the time server; the
  MQTT server, user, client ID and topic prefix; the outbound WebSocket server; the UDP addresses
  for debugging and RPC; the link of a backup; and the free-form `ui_data`. Everything else is
  recorded as the device answers. Look for anything you would not want public all the same,
  above all in fields of components the simulator does not know.
- [ ] `make check` passes, the device tests (`tests/devices/test_garage_door.py`) included. A test
  that fails now names something the simulator assumed and the device does differently: correct
  the simulator (`sim/cave_sim/shelly/device.py`) and its list of assumptions in `sim/README.md`,
  and open a pull request with the recording.
- Result: firmware ______ ; application name ______ ; components the documentation did not list
  ______ .

### Recording the PortaSplit's messages

No real PortaSplit has been seen: the simulated one speaks what `midea-local`, the client of Home
Assistant's Midea integration, sends and reads, and assumes the rest; `sim/README.md`
([the PortaSplit's messages](../sim/README.md#simulated-portasplit-tcp-port-6444-udp-port-6445-with-a-portasplit))
marks every message and behaviour as taken from the client, from reports, or assumed. Record the
real unit once it is on your Wi-Fi and set up in Home Assistant, by turning on the Midea
integration's debug log (Settings → Devices & services → Midea → Enable debug logging), which
logs every message the unit sends, decrypted, as hexadecimal. Then, with the log on:

- [ ] Reload the integration (it discovers, connects and queries the capabilities, the status,
  the new-protocol properties and every group): note which group queries the unit leaves
  unanswered ("Does not supports the protocol") and copy the capability reply (`B5`) and the
  power query's reply (`C1 21 01 44`).
- [ ] Change the target and the fan at the unit's remote, and at the panel: note whether a status
  arrives at once (a pushed `A0`/`notify`), and whether it carries the outdoor silent mode.
- [ ] Fill or simulate a full water tank, if the unit shows it, and cut and restore its power:
  note what it reports while the tank is full (off, or as before), and whether it comes back
  off or as before after power returns.
- [ ] Set a half degree from Home Assistant: note the target the unit reports back (kept, or the
  whole degree above, core issue 194444).
- [ ] Two commands within a second (the target, then the fan): note whether the second one takes.
- [ ] Turn the logging off again and download the log. **Before you share any of it, remove the
  appliance ID, the serial number, the MAC address and the addresses**, which the log names in
  every line; and never copy the unit's token or key from Home Assistant (they are in the
  integration's entry, not in the log): they open the unit to anyone on your network.

Bring the notes to a pull request that corrects the simulator (`sim/cave_sim/midea/unit.py`, its
default settings, and the source column in `sim/README.md`), with no line of the log copied
unredacted. `make check` then shows where the device tests (`tests/devices/test_portasplit.py`)
assumed differently.

- Result: groups unanswered ______ ; capability modes ______ ; half degrees ______ ; power format
  ______ ; pushes a remote change ______ ; full tank reports ______ ; after a power cut ______ .

## 6. The server

The update, backup, restore and watch are tested with real files and real Git, but with Docker
faked, as an ordinary user, without systemd and without pulling a plug. The
[server rehearsal](operations.md#the-server-rehearsal) does what those tests cannot: on a Debian 13
virtual machine it provisions the host, installs, backs up, updates, rolls back, restores, reboots,
restarts with its way out blocked, cuts the power during updates, installs and checks through Home Assistant's update entry and waits
for the watch's alert, as root and as the service user,
under systemd, with a real Docker. It runs on every change to the operations commands, so each
point below says whether the rehearsal answers it, and with what, or what stays for your server
and why. The rehearsal's machine is not a Raspberry Pi, has no SD card, no ntfy and no real mains;
what follows from that is all that is left here. Do it once after the install, on your server, and
again after a release that changes [operations.md](operations.md). Run each command in `/opt/cave`.

| Point | Answered by | Evidence, or why it stays |
|---|---|---|
| 6.1 Git as the service user, started by root | The rehearsal | `update`: the nightly unit fetched as the service user and installed, no message about `/root`; `watch`: `runuser -u cave` gives `HOME=/var/lib/cave-home`, root's fetch as the service user works from the checkout and from the public repository over HTTPS without a key. |
| 6.2 Files that belong to root and to the containers | The rehearsal | `restore`: the owners and modes of every path present before and after a backup and its restore are equal (the guide's own `find`), no path is lost but the one written after the backup, also in a new state directory and after an `--undo`, whose `.env` is the service user's; `.cave` and the lock are the service user's after every root command, and `apply` takes the lock after each. |
| 6.3 The timers and the boot | The rehearsal, except the nights | `provision`, `reboot`: three timers with a next run, the backup's next run between 02:30 and 02:40 and the update's between 03:30 and 03:45, the recovery started after Docker and exited 0, the stack back by itself; `watch`: a run every five minutes, as the service user, without "permission denied". Stays: the nightly runs themselves (the rehearsal starts the units instead of waiting for the night), and the boot of a Raspberry Pi. |
| 6.4 Docker creating a missing bind-mount source | The rehearsal | `install`, `restore`: nothing in `/opt/cave` is root's after the first `up`, after every update and restore; the mount points `packages` and `custom_components/cave_heating` are the service user's. |
| 6.5 A real power cut | Partly | `power-cut`: the machine killed while an update stopped the stack and while it started the new release; at boot the recovery did what "Interrupted updates" says for each phase (a file written into the state during the switch and flushed to the disk was gone after the way back), the checkout was clean, one alert (`update rolled back`) and none for the cut itself; `reboot`: the stack comes back by itself. Stays: a real plug, which can also cut a write to the disk half-way (an SD card or an SSD without power-loss protection), and the minutes a real server is off. |
| 6.6 The alert and the watch | Partly | `down-up`, `watch`: nothing after `down`; one alert 15 to 20 minutes after a container was stopped, no second one, the all-clear after `up`; the alert holds only the server's name, the command, fixed words and the stack's state; the URL's token is in no journal. Stays: your own receiver (ntfy on the home network, its app on the phone, its token). |
| 6.7 The disk over many releases | Partly | `update`, `update-broken`: after an installed update the previous release's image is kept; after a rollback the failed release's image is removed by name and the others kept. Stays: many releases over months on your disk. |
| 6.8 What Docker lists, and what it refuses to remove | The rehearsal | `down-up`, `watch`: `docker image ls --digests` prints one line per repository and tag with the `sha256:` digest last; `watch`: `docker image rm` of the image of a stopped container is refused ("conflict … is using its referenced image" for an image named by its tag, "conflict … image is being used by stopped container" for one pinned by its digest, as `compose.yaml` pins them) and the image stays; `update-broken`: an image pulled by its digest only is listed with the tag `<none>` and its digest, and the clean-up read the real listing and removed exactly that image and the failed release's. |
| The lock's holder after a reboot | The rehearsal | `down-up`: a lock held under a name written before its process started is not named, one written after it is (Linux's `/proc`); `power-cut`: `status` names the running update. |
| 6.9 The Install button in Home Assistant | Partly | `update-button`: through Home Assistant's own API with the script token, an administrator's: the button not set up after an update from an older release, the nightly run putting its directories right and notifying once, `ready` after `provision-host.sh`; the release notes headed by the offered release and each change after its release; the release check's timer of an earlier release renewed by the nightly unit to every 15 minutes; Install waiting for a backup and then installing; requests forged from inside the Home Assistant container refused and removed, `/etc/shadow` unchanged; Check for updates run as the service user; Install refused after 60 seconds with the path unit stopped; a broken release and one stopped during its switch rolled back, with their alerts. Stays: pressing in the owner's browser and in the phone app, and a user who is not an administrator unable to install (shown in Home Assistant's tests and the end-to-end tests, not on the server). |
| 6.10 The internet unplugged | Partly | `unplugged`: with everything beyond private addresses and every DNS question refused, the rebooted stack is healthy and a room's target reaches its thermostat over the broker. Stays: your router, which may leave connections unanswered instead of refusing them, your own devices, and every integration that asks outside (Met.no, the DWD warnings, mail, push) or your FRITZ!Box: the rehearsal's home has none of them. |

On a Raspberry Pi, ARM64 adds a question to each point: is it shown on ARM64 too? The
[ARM64 run](operations.md#the-arm64-run) runs on GitHub's ARM64 runner, which has no KVM, so the
rehearsal, and with it every point of this section, runs on x86-64 only. What the ARM64 run shows
is what these points stand on: the images exist for ARM64 and run natively, the stack becomes
healthy, first-run setup, the dashboard and the demo work, and `provision-host.sh` finds every
package for Debian 13 on ARM64.

| Point | On ARM64 |
|---|---|
| 6.1 Git as the service user, started by root | Stays for your Raspberry Pi. Git and the `cave` command are the same on both processors; only the rehearsal runs them as root and as the service user. |
| 6.2 Files that belong to root and to the containers | Stays for your Raspberry Pi. The ARM64 run starts the containers, but as the runner's user, not under the rehearsal's owners. |
| 6.3 The timers and the boot | Stays for your Raspberry Pi: no systemd timers or boot on the ARM64 runner, and Raspberry Pi OS boots differently from Debian's cloud image. |
| 6.4 Docker creating a missing bind-mount source | Stays for your Raspberry Pi, as 6.2. |
| 6.5 A real power cut | Stays for your Raspberry Pi; on an SD card it matters most. |
| 6.6 The alert and the watch | Stays for your Raspberry Pi. |
| 6.7 The disk over many releases | Stays for your Raspberry Pi. The ARM64 run shows, before an image is changed, that it exists for ARM64, so the update's pull finds them. |
| 6.8 What Docker lists, and what it refuses to remove | Stays for your Raspberry Pi. The ARM64 run asks Docker for each image's processor, but neither lists images with their digests nor tries to remove one, and its Docker is the runner's, not the one `provision-host.sh` installs. |
| The lock's holder after a reboot | Stays for your Raspberry Pi. |
| A release whose ARM64 run failed | Stays for your Raspberry Pi. A changed image or package has passed the ARM64 run before its merge, but no release waits for the run ([When a release is made](operations.md#when-a-release-is-made)). [The ARM64 run](operations.md#the-arm64-run), "A red weekly run", says from reading the code that a Home Assistant image built for x86-64 only changes nothing and is tried again the next night; no run shows it. And it holds only while nothing runs x86-64 programs on the Pi: with an emulator registered (`ls /proc/sys/fs/binfmt_misc/` lists `qemu-x86_64`), Docker would run such an image emulated, slowly, instead of failing. Check that none is registered. |
| 6.9 The Install button in Home Assistant | Stays for your Raspberry Pi: the path unit and the timer are systemd's, which the ARM64 run does not have. The end-to-end tests that the ARM64 run includes show the entry, an Install that nobody takes, and the check request. |
| 6.10 The internet unplugged | Stays for your Raspberry Pi. The ARM64 run has its internet throughout. |

What stays is below, for your server.

### 6.1 Git as the service user, started by root

Covered by the rehearsal. On your server only if an update says "Could not fetch releases": then
`sudo runuser -u cave -- sh -c 'echo $HOME; git -C /opt/cave fetch --dry-run'`, and report the
output if it names a path below `/root` or asks about a host key.

### 6.2 Files that belong to root and to the containers

Covered by the rehearsal. Delete the `before-restore-*` directory and the `.env.before-restore-*`
file a restore names once all is well.

### 6.3 The nights and the boot of your server

The rehearsal reads the timers' next runs and starts the units itself; it does not wait for a
night.

- **Observe.** The morning after the install,
  `journalctl -u cave-backup.service -u cave-update.service --since yesterday` shows both nightly
  runs. After the first `sudo reboot` of your server, `systemctl status cave-recover.service` (ran
  and exited 0) and `sudo -u cave ./cave status` (healthy).
- **Result:** both nightly runs are in the journal: yes / no; after the reboot the stack is
  healthy: yes / no.
- **Do with it.** A timer that is missing: run `sudo /opt/cave/scripts/provision-host.sh` again.
  Anything else is a defect to report.

### 6.4 Docker creating a missing bind-mount source

Covered by the rehearsal.

### 6.5 A real power cut

The rehearsal kills its machine, which loses what the machine had not written to its disk, but its
disk never fails half-way through a write, as an SD card or an SSD without power-loss protection
can, and it is off for seconds, not minutes.

- **Observe.** While the stack runs normally, pull the plug, wait a minute, and plug it in again.
  Ten minutes after the start, `sudo -u cave ./cave status`.
- **Result:** the stack came back healthy by itself: yes / no; an alert arrived (with
  `CAVE_ALERT_URL` set): ______ .
- **Do with it.** The stack has to come back by itself. An alert for the minutes of the power cut
  itself is a defect (two runs far apart start the watch's count afresh). If the server does not
  boot or Docker's or Home Assistant's files are damaged, that is the disk: restore the last backup
  ([operations.md](operations.md#restoring-a-backup)) and consider an SSD.

### 6.6 Your alert receiver

The rehearsal's receiver is a few lines of Python in its machine. Yours is ntfy, on the phone.

- **Observe.** Set `CAVE_ALERT_URL` to a topic of your ntfy server and subscribe to it on the phone.
  Stop one container without `cave`, `sudo docker stop cave-homeassistant-1`: after 15 to 20
  minutes one alert arrives on the phone. `sudo -u cave ./cave up`: within five minutes "healthy
  again".
- **Result:** both arrived on the phone: yes / no.
- **Do with it.** If nothing arrives, look for `The alert to CAVE_ALERT_URL could not be sent` in
  `journalctl -u cave-watch.service` and check the receiver. If your receiver needs a token, check
  that it is not in `journalctl -u cave-watch.service` nor in `journalctl -t cave`.

### 6.7 The disk over many releases

The rehearsal installs two releases and rolls back one; your server installs many over months.

- **Observe.** After the second and every later installed update, `sudo docker image ls` and
  `df -h /var/lib/cave`.
- **Result:** versions of the Home Assistant, broker and Zigbee2MQTT images listed: ______ .
- **Do with it.** At most two versions of each (the running release's and the one before) are
  expected, three after a rollback, plus any your `compose.override.yaml` names. More than that
  after an update that said "Installed": look for `Old images were not removed` in
  `journalctl -u cave-update.service`, and report it if the reason does not explain it.

### 6.8 What Docker lists, and what it refuses to remove

Covered by the rehearsal, on Debian 13's Docker from Docker's repository, which is what
`provision-host.sh` installs on Raspberry Pi OS as well.

### 6.9 The Install button in Home Assistant

The rehearsal presses Install and Check for updates through Home Assistant's API with an
administrator's token, as the frontend calls them; it opens no browser and no phone app, and has
one user. What it does is in [operations.md](operations.md#the-install-button-in-home-assistant).

- **Observe.** After `sudo /opt/cave/scripts/provision-host.sh` on your server,
  `sudo -u cave ./cave status` shows `Install button: ready`. In the browser, logged in as an
  administrator, open Settings › Updates: the entry `cave_system` shows the installed release.
  Choose **Check for updates** in the menu; within a minute and a half the entry says
  `Checked at …`. The next time a release is offered, press **Install** in the phone app: the
  dialog closes within a minute, the entry shows the stages, Home Assistant is away for the
  switch, and then the notification `Installed v…` arrives. Log in as the partner (a user who is
  not an administrator): Home Assistant shows no Settings, and in the entry's own dialog (search
  for `update.cave_system`) Install either is not offered or is refused with an error, while the
  button `Check for updates` works.
- **Result:** `ready`: yes / no; the check answered: yes / no; Install from the phone installed
  the release: yes / no; the partner could not install: yes / no.
- **Do with it.** `NOT SET UP` or a repair in Home Assistant: run the command it names. An
  Install that fails after 60 seconds naming `cave-update-request.path`:
  `systemctl status cave-update-request.path` and `journalctl -u cave-update-request.service`.
  The partner installing a release is a defect to report: Install is for administrators
  only.

### 6.10 The internet unplugged

- [ ] Once, on your own home: unplug the router's internet cable (the home network stays), `sudo reboot` the server, and after ten minutes `sudo -u cave ./cave status` says healthy, the dashboard and the app on the Wi-Fi open, and a room's temperature changed there reaches its thermostat; then plug the cable in again. Result: ______ .

## 7. The garage door

Deprecated for the moment: read the top of [the guide](garage-door.md) first.

For a home with a garage door, from part 7 of [the garage door's guide](garage-door.md#7-the-checklist)
on, and before arrival opening is switched on. The tests prove every rule on the simulated Shelly
and door ([devices.md](devices.md#shelly-1-gen4-garage-door)); this is what only the real ones
show: the Shelly's settings, which Home Assistant cannot see, what the opener does, and what the
phone reports and when. Work through it in this order. At **every** point at which the door may
move, someone watches the door, the car is out of its way, and nobody stands under it. A point
that turns out other than expected is a finding: stop there, and do what the point says.

The door's history is the **History** of `cover.cave_garage_door`, `binary_sensor.garage_input_0`
and `switch.garage` (sidebar, pick the entity), and the **Logbook**. The door's own words are on
its card and in the notifications. The manual's sections named below are those of Hörmann's
TR10A039-F, as in the guide.

### 7.1 Before the system may move the door

- [ ] **The Shelly's settings, tried on the table** (guide, part 3.2): auto off after about a
  second; no auto on; the relay does not follow the input; off when power returns, with the input
  off and with it on; off after a reboot; the page asks for the password. The system cannot see
  any of them (concept section 13.3, G7 (1) to (7)).
- [ ] **The device's real answers recorded** for the simulator
  ([Recording the Shelly 1 Gen4](#recording-the-shelly-1-gen4-of-the-garage-door)).
- [ ] **The force limit**, as the manual describes the test (8.2): hold the door with both hands
  while it closes, moved by the remote; it stops and runs back; while it opens, it stops.
- [ ] **The voltage at terminal 5 against 20 with the Shelly connected**, or "own supply".
- [ ] **The Wi-Fi at the Shelly's place**: its RSSI with the door closed, on the Shelly's page.
- [ ] **Power cut with the door closed**: pull the opener's plug (and the battery), and if the
  Shelly is on its own supply, unplug that too, so that the Shelly loses its power as in a real
  power cut; wait 30 seconds, plug both in. The door does not move, the relay is off on the
  Shelly's page, and once the Shelly is back Home Assistant shows `switch.garage` off and
  `binary_sensor.garage_input_0` on. If the door moved, the Shelly's action on power-on is wrong:
  pull the opener's plug and the battery, disconnect `I` and `O` from the opener, and do part 3
  of the guide again (its try-out switches the relay on, which on the opener is an impulse).
- [ ] **The contact's two states and a pulled wire**: door closed, `binary_sensor.garage_input_0`
  is `on` and the card says closed; door open (remote), `off` and open; door closed again and one
  of the contact's wires loosened, `off`, which reads as not closed. Connect it again.
- [ ] **How far the door is open when the contact turns off**, and whether a door stopped a hand's
  width open still reads closed.
- Result: voltage ______ V; RSSI ______ dBm; the contact turns off after ______ cm.

### 7.2 Each rule once on the real door

With the file of part 6 of the guide (no `arrival` block), applied. Before each point the door
is closed and has no problem, unless the point says otherwise.

- [ ] **The time Home Assistant needs to see a change.** Open the door with the remote; note when
  it started to move and when `binary_sensor.garage_input_0` turned off in the History. It has to
  be well within `open_check` (10 s), the time the system allows after an impulse to open.
- [ ] **The real travel time**, open and close, with a watch. It has to be well below
  `travel_time` (60 s, the opener's own limit, 13.1).
- [ ] **The first impulse**: **Open** on the card, confirmed. The door opens; `switch.garage` is on
  for about a second, once; the cover shows `opening`, then `open`. If the relay switched and the
  door did nothing, the Shelly is on the wrong terminals; terminals 21 and 20 (guide, part 4.3)
  are tried here, if you used them.
- [ ] **G1, one impulse per command**: **Open** again within the travel time is refused: "An
  impulse was sent less than one travel time ago; the next one is possible from …".
- [ ] **G2, opening only a closed door**: with the door open, **Open** is refused: "The contact
  says the door is not closed, so opening is not carried out (rule G2)."
- [ ] **G3 and G9, no closing**: the card has no **Close**. Close the door with the remote.
- [ ] **G2, a locked door**, only if the door's lock can still be used (guide, part 4.1): lock it,
  press **Open**. The opener pushes against the lock and stops; the system raises the problem
  "… still said closed 10 s after the impulse to open: the door may be locked, …" with a
  notification, and refuses every command until **Clear problem**. Unlock, clear.
- [ ] **The force limit against an obstacle, with the system's impulse**: someone holds the door
  as it opens after **Open**; it stops (8.2). Close it with the remote and hold it: it stops and
  runs back.
- [ ] **G5, the Shelly unreachable**: with the door closed, unplug the opener (or the Shelly's
  own supply). **Open** is refused: "The Shelly cannot be reached or the door's contact has not
  reported …". After 10 minutes (`unreachable_alert_after`) the notification "The garage door's
  Shelly has not been reachable since …". Plug in: the notification goes, and for one travel time
  **Open** is refused: "After a start, or after the Shelly was unreachable, no impulse is sent for
  one travel time, until … (rule G6)."
- [ ] **The first impulse after a power cut**: after the previous point, wait out the travel time
  and press **Open**. The opener may show "Kein Referenzpunkt" (14.1). Write down what the door
  did; the system judges only by the contact.
- [ ] **G6, a restart sends nothing**: with the door closed, `sudo -u cave ./cave restart
  homeassistant`. No impulse in the History of `switch.garage`, the door still closed, and
  `cover.cave_garage_door` has the attribute `blocked_by: start` (**Developer tools**, **States**).
  Once more with the door open (remote).
- [ ] **G7, the relay switched past the system**: with the door closed, switch `switch.garage` on
  in Home Assistant directly. The door opens (an impulse of the Shelly's own); the problem "The
  Shelly's relay switched on without a command from this system …" and its notification come, and
  the relay is off. Close the door with the remote, clear the problem.
- [ ] **G8, the door left open**: open it and leave it for 10 minutes (`open_alert_after`): one
  notification "The garage door has not been closed for more than …", which goes when the
  door is closed.
- [ ] **G9, no phone at home**: switch the Wi-Fi of every phone in `phones` off and wait until
  their trackers say `not_home` (minutes, with FRITZ!Box Tools' **consider home**). **Open** is
  refused: "No phone named in the configuration is at home …". Wi-Fi on again.
- [ ] **A light barrier**, only if the door has one: an obstacle in its beam while the door
  closes (remote) stops it and sends it back to open (3.7.7). Only after this may
  `light_barrier: true` be written; closing by command is then tried the same way.
- Result: Home Assistant saw the contact after ______ s; travel time open ______ s, close
  ______ s; the first impulse after a power cut ______ .

### 7.3 The arrival

With the phone and the `arrival` block of part 8 of the guide applied, and **arrival opening
off** for the first four points: the History of the arrival entity and of the condition shows
what the rule would have seen. Do each with the VPN connected on the phone while away, and once
without.

- [ ] **Where the phone joins the Wi-Fi**, walking and driving home: the place where the arrival
  entity turns `home` (its time in the History against your watch), and the place from which you
  first see the door. Joining before you see the door means the door opens before you can see it
  (concept section 13.3, after the table).
- [ ] **The car connection in time**: drive away for more than 10 minutes (`away_for`) and back.
  The condition, for example `binary_sensor.<phone>_android_auto`, must have a report after you
  left and before the decision, 30 seconds after the arrival: its `last_reported` in
  **Developer tools**, **States**. Once with the car switched off and on again while away, and once
  on a round trip with the car connected throughout; concept section 13.4 expects both not to
  open without the VPN.
- [ ] **A walk home without the car**: the condition is off, so the rule would not open.
- [ ] **Whether the FRITZ!Box shows a phone connected through its VPN as at home**: away, on
  mobile data with the VPN on, look at the phone's tracker. If it says `home`, connecting the VPN
  would be an arrival: then the tracker cannot be the arrival entity for you.
- [ ] **Arrival opening on, with someone standing at the door**: switch it on and come home by
  car. The door opens once, with the notification "The garage door was opened because a phone
  arrived home (…)". Then the repeat lock: close the door with the remote, drive away and stay
  away for more than 10 minutes (`away_for`), and be back within 30 minutes of the opening. The
  door does not open again, and the notification "An arrival did not open the garage door: …" ends
  with "… opened the door less than 30 min before (the repeat lock)". Back within
  10 minutes, there is no arrival at all and no notification; with the door still open, the
  notification gives "the contact says the door is not closed" instead. Neither tries the repeat
  lock: do it again.
- [ ] **A drive past the house** without stopping, arrival opening on, someone at the door.
- [ ] **A short stop in front of the house**, long enough for the phone to join the Wi-Fi, then
  drive on. Concept section 13.3 expects the door to open, and without a light barrier the system
  cannot close it: someone closes it with the remote.
- Result: the phone joins ______ m before the door comes into view; the car connection was
  current with the VPN yes / no, without yes / no; a phone on the VPN counts as home yes / no;
  the drive past opened yes / no; the short stop opened yes / no.

**Do with it.** Arrival opening stays off until these points are as expected. A phone that joins
the Wi-Fi where you cannot see the door, or a drive past that opens it, is a reason to keep it
off: the system cannot tell a drive past from an arrival. Every point that went other than the
guide or the concept says is an issue in the repository, with what you wrote down.

## 8. Bluetooth room sensors

For a server that reads Bluetooth room sensors ([bluetooth-sensors.md](bluetooth-sensors.md), work
package 36). The pipeline has no radio: it proves the provisioning, the overlay and, on a Debian 13
virtual machine without an adapter, that BlueZ is installed with its experimental interfaces and
that Home Assistant's container reaches the system bus with it and not without it. Everything
below needs the real adapter, sensor and FRITZ!Box. Do the points in the guide's order.

### 8.1 The sensor and its firmware

- [ ] **The unit.** Connected in TelinkMiFlasher before flashing: did the page show a hardware
  version, and which? Which firmware version did Xiaomi's firmware have? Was "Do Activation" enough,
  or did it ask for a Login (firmware 2.1.1_0159)?
- [ ] **The flash.** Did the custom firmware flash at the first try? After it: the advertising type
  (expected "BTHome v2"), whether "Encrypted beacon" was off, the name the sensor advertises, the
  measure interval you set.
- Result: hardware version ______ ; Xiaomi firmware ______ ; activation: plain / Login ;
  advertising type ______ ; encrypted: yes / no ; name ______ ; measure interval ______ .
- **Do with it.** A version the guide calls bad (B1.1, B1.5, B1.6) goes back to the seller. A
  default other than the guide says is a correction of the guide.

### 8.2 The server's Bluetooth

- [ ] Before `--bluetooth`: what did `cave-bluetooth` say about the adapter and rfkill?
- [ ] After `sudo /opt/cave/scripts/provision-host.sh --bluetooth`: `cave-bluetooth` says
  `bluetooth.service: enabled, active` and `Passive scanning: offered (bluetoothd --experimental)`.
  `bluetoothctl show` lists the adapter with `Powered: yes`.
- Result: adapter ______ ; rfkill before ______ ; active and offered: yes / no.
- **Do with it.** `Passive scanning: not offered` after the run is a defect of the drop-in (for
  example, `bluetoothd` at another path on this system): report it with
  `systemctl cat bluetooth.service`.

### 8.3 Home Assistant and the sensors

- [ ] After part 3 of the guide: the Bluetooth adapter set up in Home Assistant, no repair
  "Bluetooth adapter requires additional permissions", and the scanning mode Passive offered and
  chosen.
- [ ] Each sensor discovered by BTHome; its entity IDs after the rename (the guide expects
  `sensor.<device>_temperature`, `_humidity`, `_battery`, `_voltage`).
- [ ] A Govee H5104 instead ([the guide's part](bluetooth-sensors.md#a-sensor-without-flashing-the-govee-h5104)):
  discovered by "Govee Bluetooth" with the scanning mode Passive, and its entity IDs after the
  rename (`_temperature`, `_humidity`, `_battery`). Over the first months its battery level, and
  once, beside a thermometer you trust, its temperature and humidity.
- [ ] With a measurement a minute: how often do the temperature and the humidity change? In the
  sensor's **History**, the longest stretch in a night in which neither changed, as in point 1.7 for
  a Zigbee sensor. If it is three hours or more, did the room show the thermostat's reading meanwhile?
- [ ] How far apart may sensor and server (or proxy) be? Note a room where the sensor goes
  unavailable now and then.
- Result: repair: yes / no ; passive: yes / no ; entity IDs ______ ; longest steady stretch ______ ;
  room fell back: yes / no ; rooms out of reach ______ .
- **Do with it.** A steady stretch near three hours means the room could fall back to the thermostat
  while the sensor is fine: raise `sensor_stale`, or enable the sensor's "Packet Id" entity, which
  changes at every measurement, and report it. Entity IDs other than expected: correct the guide.

### 8.4 The Wi-Fi beside Bluetooth

- [ ] Part 7 of the guide, before part 3 and a day after, with the sensors in place: the band, the
  packet loss and the average and maximum time of `ping -c 300` to the FRITZ!Box, the bit rate of
  `iw dev <interface> link`.
- Result: band ______ ; before: loss ______ avg ______ max ______ bit rate ______ ; after: loss
  ______ avg ______ max ______ bit rate ______ .
- **Do with it.** Loss that appeared, or times that doubled: take the guide's ways back, in its
  order, and measure again after each. Write down which one you kept.

### 8.5 The FRITZ! thermostat's offset

- [ ] After two days of heating, the sensor's and the thermostat's reading at three times of a day,
  then the offset entered in the FRITZ!Box (guide, part 6): the labels the box showed, the steps and
  the range it offered, and the difference a day later.
- [ ] The room's reason and problem sensor after the change: no override, no command (concept
  section 5.5).
- Result: differences ______ / ______ / ______ ; offset entered ______ ; labels as the guide says:
  yes / no ; range and step ______ ; difference a day later ______ ; override or command: yes / no.
- **Do with it.** Labels, range or steps other than the guide says are a correction of the guide.
  An override or a command after the offset is a defect to report.

### 8.6 If you use an ESP32 proxy

- [ ] The board, how it was installed, and whether Home Assistant listed it under Discovered and
  then with the Bluetooth adapters; its scanning mode set to passive.
- [ ] With the laptop's Bluetooth switched off (guide, part 7, way 3): each sensor still updates,
  and as often as before (point 8.3).
- Result: board ______ ; discovered: yes / no ; passive: yes / no ; readings as often as before:
  yes / no.

### 8.7 The window contact: Shelly BLU Door/Window

For the window reminder (concept section 5.10,
[bluetooth-sensors.md](bluetooth-sensors.md#a-window-contact-the-shelly-blu-doorwindow)), on each
contact once it hangs on its window.

- [ ] **Beacon mode, and the sleepy flag.** With beacon mode on, close the window and leave it for
  an hour. Does the contact's `binary_sensor.<device>_window` stay `off` and available, or does it
  go unavailable? How often does it send? (Home Assistant's Bluetooth integration lists each
  device's advertisements; where in its pages is not confirmed here.) If it never goes
  unavailable even with its battery taken out for 20 minutes, its advertisements carry BTHome's
  sleepy flag.
- [ ] **Range.** From each bathroom to the server (or the proxy): open and close the window five
  times with the bathroom door closed; did each change reach Home Assistant within seconds?
- [ ] **Battery.** Its battery sensor on the first day, after a week and after four weeks.
- [ ] **Rotation.** The rotation sensor with the window tilted, and turned wide open.
- [ ] **The reminder.** With `window_reminder: {}` and the room's contact applied, on a day below
  15 °C: open the window for 25 minutes. One "Window open" on the phone at 20 minutes, removed from
  the bell and from the phone when the window is closed.
- Result: interval ______ ; goes unavailable: yes / no ; sleepy: yes / no ; changes reached the
  server: ___ of 5 from ______ and ___ of 5 from ______ ; battery ___ % / ___ % / ___ % ;
  rotation tilted ______ , wide ______ ; reminder at 20 minutes and removed: yes / no.
- **Do with it.** A sleepy contact is never shown unavailable: a flat battery or a contact out of
  range while its window is open then gives three reminders and silence, with no "Device
  unavailable", and only "Low battery" at 20 % warns before; write it down beside the contact. A
  contact that goes unavailable while nothing is wrong, or misses changes, is too far from the
  server: move the server or add an ESP32 proxy (point 8.6). A battery that falls faster than a
  few percent a month is worth a note in the guide. The rotation is for information only: the
  reminder does not use it.

### 8.8 The room-sensor correction

For a room with a FRITZ! thermostat, a Bluetooth room sensor and `sensor_correction: true`
(concept section 5.13, [bluetooth-sensors.md](bluetooth-sensors.md#6-set-the-fritz-thermostats-offset-with-the-sensor)),
with the thermostat's offset in the FRITZ!Box at 0. The tests prove it against a simulated
thermostat that reads up to 2 K above the room; how a real one answers is what this point finds out.

- [ ] **It reaches the target.** On a day at comfort, the room's temperature (the sensor's) and
  `sensor_correction` of `climate.cave_<room>` every hour from the comfort start: how long until
  the room is within 0.3 K of its target, and how far above it went on the way.
- [ ] **It stays calm.** In the thermostat's **History**, the targets the thermostat received in
  that day: how many, never more than 3 K above the room's target, never more than 0.5 K a quarter
  of an hour (without `full_warmup`). In the evening, after the change to eco, `sensor_correction_state` shows `holding`
  until the room has cooled.
- [ ] **The display.** What the thermostat's own display shows (the corrected target) and whether
  the box's app shows the same.
- [ ] **A turned dial.** While `sensor_correction` is not 0, note the display and the room's target,
  and turn the dial down by two degrees: after 45 seconds the room's reason becomes `override`, its
  target is two degrees lower than before (not the dial's value), and the thermostat keeps what you
  set. Do the same in the FRITZ! app. In the quarter of an hour after it the display changes by half
  a degree at most, and the room's target does not.
- [ ] **There and back.** Turn it to the lowest figure (8 °C, not `OFF`), wait two minutes, and back
  to what it showed: the room's target is what it was. The same with the highest (28 °C, not `ON`).
- [ ] **A turn right after a change.** What the thermostat shows is known only from the box's reports
  (point 1.1). Set the room two degrees higher in Home Assistant, and within a minute, before the
  number on the valve has followed, turn the valve up by one degree. Note the valve's number before
  and after, when the thermostat in Home Assistant reported the new target, and the room's target
  two minutes later. Expected is the room's old target and one degree. If the box reports before the
  valve has the target, the room's target is instead lower than before: write down both numbers and
  the minutes, for a rule is needed then.
- [ ] **A turn down in a full warm-up,** for a room that also has `full_warmup: true`. While
  `sensor_correction_state` shows `full` and the room is within a degree of its target, turn the dial
  down by one degree: the room's target falls by one, and minutes later the display by some degrees
  more. Turn it back to the first figure: the room's target is what it was at first.
- [ ] **The sensor gone.** Take the sensor's battery out: once it is unavailable,
  `sensor_correction_state` is `holding` for up to 30 minutes after its last reading, then the
  thermostat is sent the room's own target, and `sensor_correction_state` is `no_sensor`.
- [ ] **The morning after the boiler's night.** If the boiler lowers its water at night, read
  `sensor_correction` at the end of the night and the room's temperature in the first two hours of
  comfort: a correction that climbed to its maximum overnight while no heat came may make the room
  overshoot its target in the morning.
- [ ] **Slow hunting.** Over a day at comfort, whether the room swings slowly by about half a
  degree around its target, the correction moving up and down by one step: within 0.2 K the room
  counts as there, while the thermostat moves in 0.5 K steps.
- [ ] **A day away.** After a day or more away or on holiday in cold weather: the room's lowest
  temperature and where it settled (within about 0.5 K of the away or holiday temperature, if it had
  time to cool that far), and that `sensor_correction` was the value from before within a minute of
  the return or the warm-up.
- [ ] **Warm up at full power,** for a room that also has `full_warmup: true`. On the second
  morning or later, after a night of eco: `sensor_correction_state` shows `full` and the
  thermostat's **History** one target, the room's plus `sensor_correction_max`, until the room is
  0.2 K below its target. Compare the time to 0.2 K below, the highest temperature after it and the
  targets received with a morning without the key, at about the same outdoor temperature. Note
  whether the thermostat's own reading stays below the target it has: once it reads that target,
  it closes the valve, and only a larger `sensor_correction_max` opens it further.
- Result: hours to within 0.3 K ______ ; above the target on the way ______ K ; targets received
  in the day ______ ; correction at rest ______ K ; display shows ______ ; dial two degrees
  down: target from ______ to ______ ; there and back: same target: yes / no ; right after a change:
  valve ______ to ______ , target from ______ to ______ , box reported after ______ min, valve
  followed after ______ min ; down in a full warm-up: display falls to ______ , back: same target:
  yes / no ; sensor gone: room's target sent: yes / no ; morning overshoot ______ K ; slow
  hunting: yes / no ; settled away at ______ K above the away temperature ; with the full target: minutes to
  0.2 K below ______ (without ______ ), above the target ______ K, targets received ______ .
- **Do with it.** A room that does not reach its target with `sensor_correction` at 3.0 needs a
  larger `sensor_correction_max` (up to 6). A room that swings around its target by more than half
  a degree for hours, or targets sent more often than the rule allows, is a defect to report with
  the diagnostics download of `cave_heating`.

### 8.9 The window guessed from the room sensor

For the first weeks with `guess: true` in `window_reminder:` (concept section 5.10, W13 to W20,
[bluetooth-sensors.md](bluetooth-sensors.md#a-room-sensor-instead-of-a-contact-the-guess)). The
tests run the guess on the 18 recorded airings of the plan; how often it is right in the home
over weeks is what this point finds out, so that you can decide whether a later stage gives a
guessed opening the reminders of a contact (W3), and whether a hold-off after a shower is worth a
rule.

- [ ] **Each notification against what was open.** For every "Window may be open" on the phone,
  note the room, the time it came and when it was removed from the bell, and what was open: a
  window (tilted or wide), a door to a cold room, nothing after a shower with the door open, or
  nothing you know of. Note too each window you left open for 50 minutes or more that brought no
  notification, and each shower (window or door open).
- Result: notifications ______ ; of them a window ______ , a door ______ , after a shower ______ ,
  nothing known ______ ; windows left open 50 minutes or more without one ______ ; removed within
  20 minutes of the closing: ___ of ___ .
- **Do with it.** A guess that is mostly right is the case for a later stage with reminders. Many
  notifications after showers are the numbers for a hold-off rule. A room that is guessed for
  often with nothing open, such as one beside a stairwell, is left out with `window_reminder:
  false` in its entry, or gets a contact.

### 8.10 The warm-up for the return from a holiday

With `holiday:` in `heating.yaml` (concept section 5.11, H3), after the first holiday in cold
weather. The tests prove the beginning on simulated rooms; whether it comes early enough in real
ones, after days at the holiday temperature, is what this point finds out.

- [ ] **Each room's own temperature.** In the warm-up each room shows the reason `warmup` and its
  own comfort temperature, and no thermostat's **History** shows more than that, but for the
  sensor correction (point 8.8).
- [ ] **The beginning.** When it began (`warmup_from` of `sensor.cave_holiday`, or the
  notification "The warm-up has begun."), against the lead: earlier only with `preheat` and a room
  whose pre-heat sensor is not `learning` or `doubtful`, never more than 12 hours before the end
  unless the lead is longer.
- [ ] **In time.** Each room's temperature at the holiday's end, and when it reached comfort.
- Result: began ______ h before the end ; coldest room at the beginning ______ °C ; last room at
  comfort ______ h before / after the end ; above comfort sent: yes / no.
- **Do with it.** Rooms that were still cold at the end, without a learnt model or with the
  beginning at 12 hours, need a longer `number.cave_holiday_warmup_lead`. Write down only hours
  before the end, no dates.

## 9. Cooling

For a home with the PortaSplit, from part 6 of [the cooling guide](cooling.md#6-do-the-checklist)
on. The tests prove every rule on the simulated unit through Home Assistant's real Midea
integration ([devices.md](devices.md#midea-portasplit-and-portasplit-cool-air-conditioner)); this
is what only the real unit shows: what it reports and when, what it keeps of what it is sent, and
how it sounds. The names below are those of a unit called "PortaSplit" in the app
(`climate.portasplit`); use yours. The unit's history is the **History** of its climate entity,
of `climate.cave_cooling_<room>` and of `sensor.cave_cooling_<room>_reason`, and the **Logbook**;
the card shows the target sent and the target the unit reports.

### 9.1 The unit in Home Assistant

Before `cave/cooling.yaml` names the unit (guide, part 4), or with the room switched off on the
card, so that the system sends nothing while you try.

- [ ] **The entities**, on the unit's device page, against those the tests recorded for the
  simulated unit ([sim/README.md](../sim/README.md#the-demo-home-and-its-entity-ids), there under
  the name "Air Conditioner"): which are missing, which are new, which are unavailable.
- [ ] **Modes, range and step** of the climate entity (**Developer tools**, **States**): its
  `hvac_modes` (`cool` must be there; `heat` only on a PortaSplit, not on a PortaSplit Cool),
  `min_temp`, `max_temp` and `target_temp_step`. A unit whose modes lack `cool` cannot be cooled by
  the system (Midea AC LAN issue 1008, [concept 14.5](concept.md#145-configuration-and-entities)).
- [ ] **A half degree**: set the climate entity to cool at 23.5 °C from Home Assistant, wait a
  minute, and read the target it reports. Kept: `unit_step: 0.5` may be set under `timing:`
  ([concept 14.3](concept.md#143-rules), C4). 24 (core issue 194444): leave `unit_step` at 1.
  Switch the unit off again.
- [ ] **The real unit's messages recorded** for the simulator
  ([Recording the PortaSplit's messages](#recording-the-portasplits-messages)).
- Result: entities missing ______ , new ______ ; modes ______ ; range ______ to ______ °C,
  step ______ ; 23.5 kept / became ______ .

### 9.2 What the unit does and reports

With the room switched off on the card (its climate entity `climate.cave_cooling_<room>` set to
off), so that the system sends nothing while you try. Before 9.3, switch it on again and press
**resume**, which ends any change at the unit that these tries left holding (C9).

- [ ] **How long a change takes to reach Home Assistant**, from the remote, from the panel and from
  the app: switch it on, change the target, and note the seconds until the climate entity shows it
  in the History. At once means the unit pushes its changes; up to 30 seconds means Home Assistant
  saw it at its next query
  ([devices.md](devices.md#midea-portasplit-and-portasplit-cool-air-conditioner)).
- [ ] **Power returning**: with the unit cooling, pull its plug for a minute, plug it in. Off, or
  cooling as before? The manual does not say ([cooling guide](cooling.md#sources), PM). Then
  Home Assistant shows it unavailable and back, and the system waits two minutes before it sends
  anything (C8).
- [ ] **The protection delay**: switch the unit off at the remote and on again at once. Does it
  report cooling while the compressor waits (up to 3 minutes, PM 36), or something else?
- [ ] **A full tank**, only if you meet one: what the climate entity showed while P1 or EH44 was on
  the display (off, or cooling as before), and whether the notification "…: the air conditioner
  stopped while the system was cooling, by itself or by a person." came.
- [ ] **The Wi-Fi lost and back**: switch the FRITZ!Box's Wi-Fi off for ten minutes, which takes
  every Wi-Fi device off with the unit, then on again. Note when the climate entity turned
  unavailable and when it came back; the tests expect about two minutes for the first, and up to
  ten minutes after a long absence for the second
  ([devices.md](devices.md#midea-portasplit-and-portasplit-cool-air-conditioner)).
- [ ] **Two commands within a second**: the target, then the fan, from **Developer tools**,
  **Actions**. Did the second take? Then the same with 5 seconds between them, the system's
  `command_spacing`. If 5 seconds lose the second, set `command_spacing: 10` (core issue 195799;
  guide, part 5).
- [ ] **The readings over a hot afternoon**: the unit's own indoor temperature, the FRITZ!
  thermostat's of the same room and, if there is one, a room sensor's, side by side in the History,
  while the unit cools and while it is off. A unit that reads two degrees lower than the room while
  it cools stops early; then name a sensor under `temperature_sensor` (guide, part 4).
- [ ] **The energy counter against a meter**, only if the costs count the cooling
  ([costs guide, section 11](costs.md#11-what-the-cooling-costs); rule K8, concept 15.5): put the
  unit on a metering plug (or switch everything else off and read the flat's electricity meter),
  let it cool for at least an hour, and note the plug's (or meter's) kWh and the unit's
  `sensor.portasplit_total_energy_consumption` at the start and at the end, and
  `sensor.portasplit_real_time_power` while it cools. The two differences should agree within the
  plug's accuracy and the counter's steps of 0.01 kWh. If they agree, write the day as `verified`
  under `cooling:` in `cave/costs.yaml` and apply. If they disagree (a counter decoded in the
  wrong format rises by roughly 0.6 or 1.6 times the meter, or jumps), the metering plug is the
  source instead: name its energy sensor as `energy` there, compare again, and write an issue
  with the figures and the unit's model.
- Result: remote ______ s, panel ______ s, app ______ s; after power returns off / as before;
  during the protection ______ ; full tank reported ______ ; Wi-Fi: unavailable after ______ ,
  back after ______ ; 5 s between commands enough yes / no; the unit reads ______ K below the room
  while cooling; over ______ min the counter rose ______ kWh, the meter ______ kWh, power
  ______ W.

### 9.3 Each rule once on the real unit

With the file of part 4 of the guide applied, the heating's home mode `off`, and the room's
thermostats confirmed off (their status `ok` in the `radiators` attribute of
`binary_sensor.cave_cooling_<room>_problem`), unless the point says otherwise. Lower the target on
the card to just below the room's temperature to make the room want cooling.

- [ ] **C4, a start**: after the start delay the unit cools at the target less one degree; the
  reason is `cooling`. Raise the target above the room's temperature: it goes off when the room
  reaches the target less half a degree, not before the run's ten minutes (C5).
- [ ] **C1 with the home mode `auto`**: while it cools, set the heating's home mode to `auto`. The
  unit goes off at once and the reason is `heating`; the notification "… should cool but does not:
  the radiators are not confirmed off (…)." comes once that day. Set `off` again: the room cools
  only after every thermostat has confirmed off, which for a FRITZ! thermostat can take 20 minutes
  and more.
- [ ] **C1, a thermostat that does not answer**: take the batteries out of the room's thermostat
  and wait until the heating shows it unavailable. The room does not cool, and "… does not cool
  because of …" names the thermostat. Put them back.
- [ ] **C6, the schedule**: edit the cooling schedule so that its block ends now: the unit goes off
  (after the run's ten minutes) and the reason is `schedule`.
- [ ] **C6, quiet hours heard at night**: with the unit cooling when quiet hours begin, the fan goes
  to silent. Listen to the indoor unit and, at the window, the outdoor one. Then switch
  `switch.portasplit_outdoor_silent_mode` on in Home Assistant and listen again (about 6 dB less is
  reported for the outdoor silent mode, guide, part 5, source RP2); look at the switch after a
  minute. If it stays on and the outdoor unit is quieter, add `silent_switch` to the file and apply;
  if it goes back off, or nothing changes, leave it out (guide, part 4). When quiet hours end, the
  fan returns to what it was.
- [ ] **C7, nobody home**: with the phones in `presence` away for longer than the away delay, the
  unit goes off and the reason is `away`.
- [ ] **C9, a change at the remote**: switch the unit off with the remote while it cools. The
  reason is `override`, the card says until when, the notification "…: the air conditioner stopped
  while the system was cooling, by itself or by a person." comes, and nothing is sent until then.
  Press **resume** on the card: the rules apply again, after the five minutes the unit rests (C5).
- [ ] **C9, fan and preset at the remote**: change the fan, and switch ECO on. Neither starts an
  override; under ECO the system sends no target (C4).
- [ ] **C11, a restart sends nothing**: with the unit cooling, `sudo -u cave ./cave restart
  homeassistant`. No command in the debug log or the History, the unit still cooling at the same
  target.
- [ ] **C8, unreachable**: pull the unit's plug for 20 minutes while it cools. After 15 minutes
  the notification "…: the air conditioner (…) cannot be reached since …. Nothing is sent to it
  meanwhile." and the problem sensor on; when it is back, "… can be reached again." and, after two
  minutes, the rules.
- Result: C1 with `auto` stopped the unit after ______ s; the thermostats confirmed off after
  ______ min; the outdoor silent mode works yes / no; anything that went other than the rule says
  ______ .

### 9.4 The unit without the internet

Only if you block the unit's internet access (guide, part 1), and only after 9.1 to 9.3.

- [ ] **A day blocked**: block it in the FRITZ!Box and leave the unit with a schedule that cools for
  some hours. Afterwards look at the History of its climate entity: how often it went unavailable,
  for how long, whether a notification "cannot be reached" came, and whether a command was lost (the
  reason `override` or a problem `unresponsive` without a person at the unit).
- [ ] **A restart of the unit and of the FRITZ!Box** while blocked: it comes back and takes
  commands.
- [ ] **The app at home**: whether Midea's app still reaches the unit on the home Wi-Fi.
- Result: unavailable in Home Assistant ______ times, each for ______ s;
  a command lost yes / no; the app at home works yes / no.

**Do with it.** A point that went other than the rule or the guide says is an issue in the
repository, with what you wrote down. The repository is public: attach only the integration's
diagnostics download (it leaves out the token, key, MAC address and serial number) or your own notes
with those removed, never `core.config_entries` or a backup. If the unit fails with Home Assistant's
own integration in a way that the next Home Assistant upgrade does not fix (look at the release
notes of the Midea integration and the open issues first), write that here, and ask the owner
whether to plan the fallback of [concept 14.1](concept.md#141-hardware-and-path), the community
integration Midea Smart AC, as a work package of its own. If blocking the internet costs commands or
notifications, unblock it, and note it: the default of concept 14.6, question 2, is to leave it.

## 10. The allocators by radio

For a home that receives its allocators by radio ([costs.md](costs.md#10-readings-by-radio),
concept section 15.3), once the receiver is set up. The tests decode telegrams that the simulator
generates in the format of wmbusmeters' own test telegrams; only your allocators show whether
they encrypt, and whether what they send is what their displays show. What you record stays on
the server: your allocators' numbers and values are household data and never go into the
repository or an issue.

- [ ] **A few telegrams recorded on the server and compared with the displays.** Record what
  wmbusmeters publishes for 20 minutes, two or three telegrams of each allocator, into a file in
  your home directory on the server, readable by you only and outside the state directory, so
  that no backup takes it along (the login is wmbusmeters' own, `wmbusmeters`, which may read
  `cave/radio/#` and nothing else; it comes from the service's own options file, never from the
  command line):

  ```sh
  cd /opt/cave
  umask 077
  sudo docker compose exec -T -e XDG_CONFIG_HOME=/tmp/cave wmbusmeters \
    mosquitto_sub -t 'cave/radio/#' -v -W 1200 | tee ~/radio-check.txt
  ```

  Meanwhile stand at each radiator and note the display's current value and the time. Each line
  `cave/radio/telegram/<serial>` names an allocator by its number; its `current_consumption_hca`
  is the current value at `timestamp` (UTC) and lies between the display's value before and
  after, its `set_date` and `consumption_at_set_date_hca` are the reference date and its value
  (the display's **MD** and **M**), `set_date_17` and `consumption_at_set_date_17_hca` last
  month's end and its value. Write down any allocator whose values differ from its display, or
  which sends nothing. Delete the file when you are done: `rm ~/radio-check.txt`.
- [ ] **Encrypted or not.** A line `cave/radio/problem/<serial>` with `key_missing` means that
  allocator encrypts: decide with [costs.md](costs.md#the-first-telegrams-encrypted-or-not)
  whether to ask the metering company for the keys or to stay with the phone. With the keys
  entered and applied, record again; every allocator now has its telegram lines and no problem
  line.
- [ ] **A telegram that cannot be decoded** (the costs' problem sensor says "cannot be
  decoded"): note the allocator's article number from its label and the names of the fields in
  its line, not their values, and open an issue with that.
- [ ] **The next day**, each radiator's reading on the costs view has the source *radio* and the
  time of the first telegram after midnight; after the reference date, its reference-date value
  is the one the display shows after **M**.

## 11. The lamps

For a home with lamps on Shelly Plug M Gen3 plugs, from part 11 of
[the lamps' guide](lamps.md#11-the-checklist) on. The tests prove rules B1 to B3 and B9 on simulated plugs
through Home Assistant's real Shelly integration ([devices.md](devices.md#shelly-plug-m-gen3-lamp));
this is what only the real plugs show: their settings, which Home Assistant cannot see, "restore
last", the Wi-Fi where each plug sits, and the rule once in your home. The names below are those of
a plug named "Wohnzimmer Lampe" (`switch.wohnzimmer_lampe`); use yours. A lamp's history is the
**History** of its switch and of its power sensor, and the **Logbook**; what rules B3 and B9 did is
in their automations' traces (guide, part 8). Do every point for each plug.

What you write down here stays with you: when a lamp was switched tells when someone was home
(concept section 18.3, B8). Write no time of day or date of a lamp or of the home being away into
an issue.

### 11.1 On the table

With the lamp in the plug, before the plug is added to Home Assistant (guide, part 2).

- [ ] **The settings of part 2.1**, line by line, on the plug's page, and **where each one is**:
  the guide's menu names are those of Shelly's guide for the Plug S Gen3, as Shelly publishes none
  for the Plug M Gen3. Note every item that is named or placed differently, and every one that is
  missing.
- [ ] **The device name**: where the page lets you set it (Shelly's guide describes only what the
  item **Device name** shows). It is `device.name` of the plug's Sys component; on the owner's plugs
  "Wintergarten Lampe" named the entities `switch.wintergarten_lampe` and so on (seen on the
  owner's device, 17 December 2026).
- [ ] **"Restore last known state"** under the action on power on: that the page offers it, and
  what the plug came with. Shelly does not document it; the owner's two plugs came with **off**
  (seen on the owner's device, 17 December 2026), so expect to change it.
- [ ] **A power-restore delay**: whether the page offers one, and that it is off. On the owner's
  plugs the API had it from firmware 2.2.0, off, and not on 2.1.99 (seen on the owner's device,
  17 December 2026).
- [ ] **Matter**: whether it was on when the plug came, and where it is switched off. It was on
  on the owner's two plugs (seen on the owner's device, 17 December 2026).
- [ ] **What else the plug came with** (guide, part 2, "What the plug comes with"): on the
  owner's plugs the cloud off, control over Bluetooth on, and the access point on and open until
  the plug joined the home Wi-Fi; on one of them it was off by itself afterwards. Check each on
  yours.
- [ ] **"Restore last" tried** (guide, part 2.2): the lamp on, the plug pulled and put back, and
  the lamp on again within a few seconds; the same with the lamp off, and it stays off.
- [ ] **The button** switches the lamp; **the cloud is off** (the 3-second press shows yellow
  flashing slowly, not constant green); **the page asks for the password** in a private window;
  **the access point is gone**.
- [ ] **The firmware**, after the update of part 2.1: its version (**Settings**, **Device
  settings**, **Firmware**). The owner's plugs came with 2.1.99. One took the stable 2.2.0 at the
  second run, after the first only switched the firmware slot and restarted on 2.1.99; the other
  got no update information while Shelly's update server (`updates.shelly.cloud`) timed out from
  the home network, and was still on 2.1.99 (seen on the owner's device, 17 December 2026). So read
  the version after each update, and try again later when none is found.
- Result: the device name set under ______ ; "Restore last" found under ______ , the plug came
  with ______ ; a power-restore delay offered yes / no; Matter on when it came yes / no, switched
  off under ______ ; firmware ______ ; items named or placed differently ______ .

### 11.2 In its place

With the plug in Home Assistant (guide, part 3) and `cave/lamps.yaml` applied (guide, part 4).

- [ ] **The Wi-Fi signal where the plug sits**: its RSSI on its page (**Settings**, **Device
  settings**, **Device name**), or `sensor.wohnzimmer_lampe_signal_strength` once you enable it.
  No Shelly source says which value is enough. While the plug is unreachable the system does not
  switch it, and rule B3 switches it off when it comes back on while the home is away. So a weak
  signal costs switching, and each drop while nobody is home switches off a lamp that someone
  switched on by hand (guide, part 5).
- [ ] **How soon Home Assistant sees a plug without power, and sees it back**: with the lamp on,
  pull the plug and note when `switch.wohnzimmer_lampe` turns `unavailable` in the History; put it
  back and note when the switch is `on` again. The simulated plug closes its connection at once,
  and Home Assistant tries again every 60 seconds ([devices.md](devices.md#shelly-plug-m-gen3-lamp));
  a real plug without power cannot close its connection, so how soon Home Assistant notices is
  not known.
- [ ] **From the dashboard**: tap the lamp's tile in the start view, and on its room's page if the
  file names a room. The lamp follows, and `sensor.wohnzimmer_lampe_power` shows the lamp's watts
  while it is on and about nothing while it is off.
- [ ] **From the phone**: the same in the Home Assistant app, at home and over the VPN.
- [ ] **At the plug**: its button switches the lamp, and the tile follows at once.
- Result: RSSI ______ dBm; unavailable after ______ s, back after ______ s; the app over the VPN
  switched it yes / no.

### 11.3 The home away

With both lamps in the file, neither with `off_when_away: false` nor in a room with
`follows_away: false`.

- [ ] **"Leaving now" with both lamps on**: switch both on, press **Leaving now** on the dashboard
  and confirm. Both lamps go off. The trace of "Cave: lamps off when the home becomes away" shows
  the run, started by the home mode, with both lamps switched off.
- [ ] **"Back home"**: press it and confirm. Nothing goes on, also not in the minutes after.
- Result: both off after ______ s; anything that went other than the guide says ______ .

### 11.4 A lamp at dusk

Only for a lamp with `dusk` in the file (guide, part 6), on an evening when someone is home and
the home mode is **auto**.

- [ ] **The home's location** is set in Home Assistant (**Settings**, **System**, **General**),
  and the Sun's **Next setting** is the sunset where you live (guide, part 6).
- [ ] **On at dusk while home, off at the set time**: the lamp off before the dusk moment goes on
  at it, and goes off at `off_at`. The trace of its automation ("Cave: … on at dusk while someone
  is home, off at …") shows two runs, started by `dusk` and by `off_at`, each switching the lamp.
- Result: on at the dusk moment yes / no; off at `off_at` yes / no; anything that went other than
  the guide says ______ (no time or date).

### 11.5 Everything off and Good night

With `good_night: {}` or a `stays_on` in `cave/lamps.yaml` applied (guide, part 7).

- [ ] **Both buttons with all lamps on**: press **Everything off** on the dashboard, switch the
  lamps on again and press **Good night**. The lamps go off; those of `stays_on` stay on at
  **Good night**. The line under the buttons follows.
- [ ] **A plug pulled**: it appears in the line as not reachable, and a press leaves it alone.
- [ ] **A window opened**: the line names its room, within the time its source needs, and no
  longer after it is closed.
- Result: anything that went other than the guide says ______ (no time or date).

**Do with it.** A point that went other than the guide or the concept says is an issue in the
repository, with what you wrote down but no time or date of a lamp or of the home. A setting that
your plug's page names or places differently from the guide's table is a correction of that table,
in a pull request, so that the next owner does not have to find it again.

## 12. The lamps' remote

For a home whose `cave/lamps.yaml` maps a Shelly BLU RC Button 4 ZB, from
[the remote's guide](bluetooth-sensors.md#the-lamps-remote-the-shelly-blu-rc-button-4-zb) on, with
the lamps of section 11 working and the server's Bluetooth of section 8. The tests prove rules B4
and B5 with a simulated remote through Home Assistant's real BTHome integration
([devices.md](devices.md#shelly-blu-rc-button-4-zb-remote)); this is what only the real remote
shows. The names below are those of a remote renamed `Fernbedienung` as the guide says
(`event.fernbedienung_button_1`); use yours. What the owner saw on a real remote is marked "seen
on the owner's device, 17 December 2026": it tells you what to expect, and you check it on
yours.

What you write down here stays with you: when a button was pressed tells when someone was home
(concept section 18.3, B8). Write no time of a press, no key and no address of the remote into an
issue.

- [ ] **Shelly's app and the key**: whether the app asks for a Shelly account, where the
  encryption is switched on, and how you got the key. Seen on the owner's device, 17 December 2026:
  the app needs an account; the device's **Security**, **Enable secure Bluetooth connection**, a
  6-digit pass code, **Encrypt**; the app does not show the key, and Shelly's app **Shelly BLE
  Debug** (Android) shows it as `encryptionKey`. The key and the pass code are in your password
  manager.
- [ ] **The firmware** the app shows (Home Assistant shows "BTHome BLE v2 (encrypted)" instead).
  The owner's remote had 1.2.13, and BTHome worked with it.
- [ ] **The name in Home Assistant**: what the discovered BTHome device is called before you
  rename anything. The owner's was `BTHome sensor` followed by the last four hexadecimal digits
  of its address (the tests' simulated remote is `BTHome sensor 53B4` too). Then rename it and its
  entity IDs (guide, step 6).
- [ ] **The sleepy flag**: after the remote is added, the BTHome entry's data says whether the
  remote marks its advertisements as sent only on a press. Download the entry's diagnostics
  (**Settings**, **Devices & services**, **BTHome**, the remote's entry, the three dots,
  **Download diagnostics**) and read `sleepy_device` in it; keep the file to yourself. Or watch
  whether its battery sensor turns unavailable when the remote is out of range for more than 15
  minutes.
- [ ] **Each mapped button**, from where the remote will be used, pressed once: its lamp toggles,
  once, and the trace of its automation (for example "Cave: remote Button 1, press: toggle Living
  room lamp") shows one run that toggled it. Pressed again: the lamp goes back.
- [ ] **The other buttons and kinds**: buttons 3 and 4, and a double and a long press of buttons 1
  and 2, toggle nothing; the event entities show the press.
- [ ] **Two presses quickly**: button 1 twice, about a second apart. The lamp goes on and off
  again; the trace shows two runs.
- [ ] **The battery**: `sensor.fernbedienung_battery` shows a percentage (the owner's new remote
  100 %), and is in the maintenance view.
- [ ] **No plain advertisement by itself**: in the weeks after, the repair "Encryption disabled on
  …" does not appear while the encryption is on. A Shelly BLU H&T ZB is reported to send a plain
  advertisement now and then ([the guide](bluetooth-sensors.md#the-lamps-remote-the-shelly-blu-rc-button-4-zb),
  BTHOME-448); not seen on the owner's remote so far.
- [ ] **A plain advertisement**, only if you want to try it: switch the encryption off in Shelly's
  app and press button 1. Nothing toggles, and the repair "Encryption disabled on …" appears. Do
  not press **Submit** in it: switch the encryption on again in the app and press button 1; the
  lamp toggles and the repair goes. Whether switching it on again keeps the old key is **not
  confirmed**: Shelly's app sets a pass code and makes the key itself. If Home Assistant asks for
  the key (a re-authentication of the BTHome entry), read the new one with Shelly BLE Debug (the
  guide, step 3) and enter it there; write down which it was.
- Result: account asked for yes / no; key read with ______ ; firmware ______ ; device name
  ______ ; sleepy flag yes / no / not found; each mapped button acted once yes / no; the others
  did nothing yes / no; repair seen yes / not tried; repair by itself yes / no.

**Do with it.** A point that went other than the guide or the concept says is an issue in the
repository, with what you wrote down but no time of a press, no key and no address. A name or
label that differs from the guide is a correction of the guide, in a pull request.

## 13. Laundry

For a home with `cave/laundry.yaml`, from [the laundry's guide](laundry.md) on. The tests prove
rules L2 to L8 on simulated FRITZ! plugs through Home Assistant's real FRITZ!SmartHome integration,
with the box's two-minute refresh, and on a simulated Shelly Plug M Gen3
([devices.md](devices.md#laundry-plugs)); this is what only the real plug and the real machines
show. Which plug you bought is not decided yet (concept section 17.5); the points marked "FRITZ!"
are for a FRITZ! plug, the others for either.

What you write down here stays with you: when a machine ran tells when someone was home (concept
section 17.3). Write no time of day of a run into an issue; seconds from a program's start are
fine.

- [ ] **The power and the energy in Home Assistant**: the plug's device shows a power sensor in W
  and an energy sensor in kWh, and the power follows the machine when you switch it on. For a
  FRITZ!Smart Energy 201 this is the first proof that Home Assistant reads its power (concept
  section 17.1); without it, the 200 or another plug is the fallback.
- [ ] **FRITZ! The DECT signal** of each plug in the FRITZ!Box, where the machine stands. A weak
  one needs a repeater with DECT before you rely on it.
- [ ] **How often the power changes**: with the machine running, the power sensor's history
  changes at most every ______ seconds (a FRITZ!Box about every 120 is expected; write it into
  `refresh` when it differs).
- [ ] **FRITZ! None of the FRITZ!Box's own switching is set** for the plug: no time switching, no
  switching off in standby, no routine or template, not in the FRITZ!App's or a voice assistant's
  reach, and switched on again after a power cut. For a Shelly plug: power-on default on, no
  schedule, no auto-off, no power limit below the machine's.
- [ ] **The rating**: the plug's rating is above the machine's rated power on its label, and
  `max_power` in the file is the plug's figure.
- [ ] **One real cycle of the washing machine**: the time of the notification against the end of
  the program you saw (the display at 0, or the door unlocking): ______ minutes later. It should
  be about `stop_after` (10 minutes by default), at most a refresh more. The duration in the text
  against the program's: ______ .
- [ ] **One real cycle of the dryer**, the same: ______ minutes after its end.
- [ ] **The crease protection** after the dryer's program is not taken for a new run: no second
  notification within its two hours, and `sensor.cave_laundry_dryer` stays `done` until "Emptied".
  The history shows what a turn draws: ______ W (below `start_power`).
- [ ] **"Emptied"** on the phone, on the card and, with a floor plan, in the window there each make
  the machine idle and remove the notification.
- [ ] With `recipients` only: **"Emptied"** on one phone removes the message from the other phone
  too: yes / no; with the other phone's app not used for a day: yes / no.
- Result: power and energy shown yes / no; refresh ______ s; own switching off yes / no; washing
  machine told ______ min after its end; dryer ______ min; crease protection ignored yes / no.

**Do with it.** A threshold that does not fit your machines is a change of `cave/laundry.yaml`
(the guide, step 4). A point that went other than the guide or the concept says is an issue in
the repository, without a time of day.

## Security

What only your own server, devices, accounts and network can show
([threat model](security.md)). Every point only reads or asks. Go through it once after the
installation, and again when you change the network or add a device to it.

**Keep the answers outside the repository**: not in this file, an issue, a commit or a pull request.
What is not as it should be, you put right; if the system's code or a guide is the cause, report it
privately ([SECURITY.md](../SECURITY.md)).

**Which ports answer.** `nmap` shows it from a computer: `nmap -Pn -p- <server>`. Scan only your own
devices.

- [ ] **From the home network**: 8123 (Home Assistant) and SSH answer, and 8080 (Zigbee2MQTT) in a
  home with Zigbee. 1883 (the broker) does not. You know what every other open port is.
- [ ] **From the guest network**: nothing of the server answers.
- [ ] **From the internet**, from a computer on a phone's mobile data with Wi-Fi and the **VPN off**:
  nothing of the server answers. Scan the server's own IPv6 address with
  `nmap -6 -Pn -p 22,1883,8080,8123 <address>`, and the FRITZ!Box's public IPv4 address with the
  same ports, without `-6`. On a DS-Lite line
  ([phone-and-remote.md](phone-and-remote.md#43-if-your-provider-gives-no-public-ipv4-ds-lite))
  only the IPv6 scan says something.

**The server.**

- [ ] **SSH takes only a key**, if you log in with one:
  `ssh -o PubkeyAuthentication=no <your user>@<server>` ends with "Permission denied" and asks for
  no password. If it does ask: `PasswordAuthentication no` in the SSH server's settings ends that;
  try the key in a second window before you close the first.
- [ ] **Zigbee2MQTT's page** (`http://<server>:8080`), in a home with Zigbee, asks for the token in
  a private browser window, and joining is switched off when you are not pairing.
- [ ] **What the server announces**: an app that lists the network's services (Bonjour, mDNS) shows
  no name you would not tell a guest.

**The devices.**

- [ ] **The FRITZ!Box user** of the system has the two permissions of
  [install.md](install.md#the-fritzbox-user) and no others, and no access from the internet.
- [ ] **The FRITZ!Box's own pages** are not open to the internet, unless you use that. Leave the
  MyFRITZ! address itself: the VPN needs it
  ([phone-and-remote.md](phone-and-remote.md#41-preparation)).
- [ ] **Each Shelly** asks for a password on its web page, and its cloud connection is off.
- [ ] **The air conditioner**: its connection to its maker is as you decided (concept section 14.6).

**The accounts.**

- [ ] **Home Assistant** (**Settings**, **People**): you know every user, only those who need it are
  administrators, and every administrator has a strong password and a second factor.
- [ ] **The owner's second factor** does not hang on one phone: the code app is set up on a second device too,
  or its setup code is printed and lies in a safe place at home.
- [ ] **A lost phone**: you have found, on another device, where you would
  [end its login](when-a-secret-leaks.md#end-the-login-of-a-phone-or-tablet) and where you would delete its VPN
  connection.
- [ ] **Wrong passwords** end in a block: **Settings**, **System**, **Network**, **HTTP server**,
  "Login attempts before ban" says 10. Home Assistant starts with no limit; saving restarts it and
  asks you to confirm within five minutes. A blocked device stays blocked until you
  [take it off the list](operations.md#a-device-is-blocked-after-wrong-passwords).
- [ ] **GitHub**: the account has two-factor authentication. You know which tokens exist, what each
  may do and where it is kept; delete what is not needed.
- [ ] **The repository's settings**: the rulesets `main` and `release tags` are active, and the
  Actions settings require full commit hashes and allow only the actions that `CLAUDE.md` names.

**The copies.**

- [ ] **The backups**: you know every place where one lies, and who can read it and write there.
- [ ] **The server's disk**: you know who can get at it, and what happens to it when you replace it.
- [ ] **A locked phone** shows of a notification only what a stranger may read; the phone's own
  settings hide the content
  ([what a locked phone shows](dashboard-and-notifications.md#what-a-locked-phone-shows)).

## The dashboard on your own screens

The browser check of the pipeline looks at the dashboard at one desktop and one phone width,
and fails only for a card that shows an error; whether a label is cut it cannot judge for your
screens. On the desktop the labels "Comfort temperature" and "Away temperature" were cut in narrow
columns, and the tile "Away temperature" on a phone too
([dashboard-and-notifications.md](dashboard-and-notifications.md) says how rows are named).

- [ ] Open the heating dashboard on your computer and in the phone app, both views. Write down
  every label that is cut, with the screen (the browser window's width, the phone's model).
- **Result:** labels cut ______ ; on which screen ______ .

## The day the first heating bill arrives

For the costs ([costs.md](costs.md), concept section 15.10). The bill's heating part has the
billing period, the price per unit, the flat's base share, the heating total and a table of the
allocators with each one's reading, rating factor and rated units ([costs.md](costs.md#5-when-the-bill-comes)).
Have the bill and the costs view (`/cave-heating/costs`) open.

1. **Each allocator's reading.** Compare the reading the bill prints for each allocator with the
   last value you entered before the reference date and the reference-date value you entered
   after it (the sensor `sensor.cave_costs_<radiator>_reading` keeps both; the view's
   *Allocators* card shows the newest). The bill's reading is the value at the reference date,
   so it lies between the two. Write down any that does not.
2. **Scale and factors.** Enter the scale and each radiator's rating factor from the bill under
   `ratings` in `cave/costs.yaml`, valid from the allocator's start, if you did not have them
   yet. The bill's table shows the factor; a display in the product scale needs none.
3. **Enter the bill** under `bills` (period, price per unit, base share, heating total, and per
   allocator its rated units as printed, in quotes) and run `sudo -u cave ./cave apply`.
4. **The rated units.** On the *Bills* card, each allocator's rated units from your readings
   stand beside the bill's. A difference is marked only when it exceeds half a unit of the
   last digit the bill prints (rule K6); `sensor.cave_costs_bill_check` is `matches`,
   `differs` or `incomplete` (a reference-date value or a reading at an edge of the period is
   missing: enter it, then look again).
5. **The heating total.** The card shows the heating total from the readings beside the bill's,
   to the cent. With readings that match, they are equal.

**What to do with a difference.** A reading entered wrongly: correct it on the costs view
(*Correct the newest reading*, or `cave_costs.correct_reading` with the `reading_id` of an older
one) and look again. A reading on the bill that is not what the display showed you: write down
the date and both values, photograph the display, and ask the metering company; the bill is the
truth until it is corrected (rule K6). A factor or scale you had entered wrongly: correct it in
`costs.yaml` and apply. A heating total that differs while every allocator matches: compare the
price per unit and the base share you entered with the bill's. A difference of a single cent
while every allocator matches can come from the bill's own rounding (it computes from the
rated units it prints, the system from the readings); it needs no action. Write down what you found, as for
every other point of this checklist.

## When you are done

What turned out as the controller expects is now known behaviour. What did not is a defect: open
an issue in the repository for each, with the numbers you wrote down. The section
[Security](#security) is the exception: nothing of it goes into an issue. Where this guide told you to
change another guide (the neutral timetable in [pairing.md](pairing.md)), do it in a pull request,
so that the next owner does not have to find out again.
