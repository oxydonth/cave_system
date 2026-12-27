# Pairing devices and describing rooms

This guide takes you from a running system ([install.md](install.md)) to a heated room: you pair
the devices, tell the heating which devices make up a room, and check each thermostat. Do it for
one room first, the one of your trial purchase ([hardware.md](hardware.md)), and repeat for the
others when it works.

What only real hardware can show is not known yet, and this guide says where. Those points are
listed in [concept section 12](concept.md#12-risks-and-open-points) and checked off in
[hardware-acceptance.md](hardware-acceptance.md).

## The order

1. [Choose the names](#1-choose-the-names) of the devices.
2. [Pair the Zigbee devices](#2-pair-the-zigbee-devices): thermostats, room sensors, window contacts.
3. [Pair a FRITZ! thermostat](#3-register-a-fritz-thermostat), if you have one.
4. [Find the entity IDs](#4-find-the-entity-ids) Home Assistant gave them.
5. [Describe the rooms](#5-describe-the-rooms) in `cave/heating.yaml` and apply it.
6. [Check each thermostat](#6-check-each-thermostat) with `cave device-check`.
7. [Place the sensors](#7-place-the-room-sensors-so-they-read-right).

**A home with FRITZ! devices only** (no coordinator, no Zigbee device) does steps 1, 3, 4, 5
and 6, skips 2, and does 7 only for a FRITZ!Smart Control 440:

1. [Choose the names](#1-choose-the-names): `<Room> Heizung`, one per room, given in the FRITZ!Box;
   `<Room>` for a FRITZ!Smart Control 440 room sensor and `<Room> Fenster` for a FRITZ!Smart
   Control 350 window contact, if you have them.
2. [Register each thermostat](#3-register-a-fritz-thermostat) with the FRITZ!Box, name it, and
   [give it a timetable that changes nothing](#give-it-a-timetable-that-changes-nothing). Its own
   window detection stays on; it cannot be switched off. Register a
   [440 or 350](#a-fritz-room-sensor-or-window-contact) the same way.
3. [Find](#4-find-the-entity-ids) each `climate.<name>`, and the entities of a 440 or 350.
4. Describe the rooms with [the example for such a home](#a-home-with-fritz-thermostats-only), or
   with [the one with a 440 and 350s](#with-a-fritz-room-sensor-and-window-contacts), apply it, and
   run `./cave bootstrap` once more for the rooms' schedules.
5. [Check each thermostat](#6-check-each-thermostat).

Then read [what such a room's temperature is](#the-rooms-temperature-without-a-room-sensor) and
[what its window pause is](#the-window-pause-without-a-window-contact), and, with a 440 or 350,
[what each does in the FRITZ!Box and in `heating.yaml`](#with-a-fritz-room-sensor-and-window-contacts).

## 1. Choose the names

Home Assistant builds the entity IDs from the device's name: lower case, spaces as underscores. A
thermostat called `Wohnzimmer Heizung Fenster` becomes `climate.wohnzimmer_heizung_fenster`, and a
room sensor called `Wohnzimmer` becomes `sensor.wohnzimmer_temperature`. You will type these IDs
into `heating.yaml`, so use plain names, without umlauts, and the same scheme everywhere:

| Device | Name | Example |
|---|---|---|
| Thermostat | `<Room> Heizung <Where>`; `<Room> Heizung` if there is one | `Wohnzimmer Heizung Fenster`, `Wohnzimmer Heizung Tuer` |
| Room sensor | `<Room>` | `Wohnzimmer` |
| Window contact | `<Room> Fenster` | `Wohnzimmer Fenster` |

For a FRITZ! device the name is the one you give it in the FRITZ!Box, with the same scheme:
`Bad Heizung` for a thermostat, `Wohnzimmer` for a FRITZ!Smart Control 440 room sensor,
`Wohnzimmer Fenster` for a FRITZ!Smart Control 350 window contact.

## 2. Pair the Zigbee devices

You need the coordinator connected and Zigbee2MQTT running (`COMPOSE_PROFILES=zigbee`, see
[install.md](install.md#7-check-and-start)). Fit a thermostat on its valve **before** pairing it:
the Sonoff and Bosch thermostats calibrate their valve travel when they start, and a head that is
not seated makes the calibration fail ([hardware.md](hardware.md#will-it-fit-your-valve) covers the
adapters). Sit near the coordinator for the first one if you can; range is for
[hardware-acceptance.md](hardware-acceptance.md).

1. Open Zigbee2MQTT's web page at `http://<server>:8080` and enter `CAVE_Z2M_FRONTEND_TOKEN` from
   `.env` (`sudo -u cave grep '^CAVE_Z2M_FRONTEND_TOKEN' /opt/cave/.env`).
2. Click **Permit join (All)** at the top right. The network is open for 254 seconds; click again
   to close it early. Do one device at a time.
3. Put the device in pairing mode (the table below).
4. Watch the log in the web page. A line saying that the device was interviewed and has been paired
   (the wording differs between versions) means it is in. The device then appears under **Devices**
   with its IEEE address as its name.
5. **Rename it** now, to the name from [step 1](#1-choose-the-names): open the device and use the rename button next to its
   name, with the option to update the Home Assistant entity ID switched on. (Zigbee2MQTT's rename
   request has it as `homeassistant_rename`: without it, Home Assistant keeps the old entity IDs.)
6. In Home Assistant the device and its entities appear by themselves, through MQTT discovery.

| Device | Pairing mode | Source |
|---|---|---|
| **Sonoff TRV Gen2** (TRV-ZBT) | Press the middle button: the display shows `Calibrate` while the valve finds its travel, then the room temperature. Set the valve to manual and turn the knob down below 5 °C until the display reads `OFF`, then hold the middle button for 2 seconds. The pairing icon flashes; it stops after 3 minutes. | [localsmarthomeguide](https://localsmarthomeguide.com/articles/sonoff-trv-gen2-home-assistant-setup/), whose author did not test the valve himself; confirm on yours |
| **Sonoff TRVZB** | Wait until the display shows the temperature. If it shows `FS` or `RD`, press the top button. Hold the top button for about 5 seconds until the temperature appears. Turn the dial counter-clockwise until the display shows `OF`, then hold the top button for 3 seconds. A flashing signal icon means it is pairing. | [Zigbee2MQTT device page](https://www.zigbee2mqtt.io/devices/TRVZB.html) |
| **Bosch Thermostat II [+M]** | Switch it from Matter to Zigbee and enter its install code in Zigbee2MQTT first: see [below](#the-bosch-thermostat-matter-to-zigbee-and-its-install-code). | below |
| **Sonoff SNZB-02P** (room sensor), **SNZB-04P** (window contact) | Pull the battery tab: the device is in pairing mode for 3 minutes, its LED flashing slowly. To get there again, hold the button for 5 seconds until the LED flashes slowly. If pairing keeps failing, Sonoff's page for the SNZB-04P says to reset it by holding the button for 10 seconds and to try again. | [Sonoff's help page for the SNZB-04P](https://help.sonoff.tech/docs/snzb-04p); the 02P's manual says the same for pairing |

A thermostat that you pair needs a second look after pairing: the display should show the room
temperature, and the Zigbee2MQTT page should list the device with a link quality (LQI) value. A
device that pairs and then drops out is out of range, or has a flat battery; see
[hardware-acceptance.md](hardware-acceptance.md#2-radio-range).

### The Bosch thermostat: Matter to Zigbee, and its install code

The Bosch Thermostat II [+M] ships in Matter mode and has to be switched to Zigbee. You pair it
with an **install code**, a long string you assemble yourself, because the code printed on the
device is for Matter only. You need the Bosch controller for none of this. (The Zigbee-only Bosch
without "+M" needs no switch; its QR code under the battery cover already is the install code.)

1. **Reset it to factory settings**, which also makes it Matter again: take out one battery, hold
   the main button (marked `O`) while you put it back, and when the LED blinks orange and the display
   shows `RES`, let go and press and hold the button again until the LED is solid green. If the LED
   blinks red, it went wrong: start again.
2. **Switch to Zigbee mode.** Hold the main button until the display shows `Z` and the LED blinks
   orange (Zigbee). Blue means Matter. The sources give 3 seconds and 5 seconds for how long to hold;
   hold until the `Z` appears. If nothing happens, take out a battery, put it back and try again.
3. **Assemble the install code**, from four parts written one after another, without spaces:

   | Part | Characters | Where it comes from |
   |---|---|---|
   | Prefix | 40 | Fixed: `RB01SG0D83101826480080000000000000000000` |
   | IEEE address | 16 | Printed in the battery compartment or on the battery cover, next to the QR code, without colons |
   | `DLK` | 3 | Fixed: the three letters |
   | Install code | 36 | Printed next to the IEEE address; leave out the hyphens |

   The result is 95 characters. A string that starts with `MT:` is the Matter code: it cannot be
   used. Copy the code from the source below if your device's printing differs.
4. In Zigbee2MQTT open **Settings**, **Tools**, click **Add install code**, paste the string and
   confirm. The log says that the install code was added.
5. Click **Permit join (All)**, and put the thermostat in pairing mode by taking out a battery and
   putting it back: the display shows `>o<` (or `>☐<`, the sources differ). Wait for the interview
   to succeed.
6. Press the button on the valve to start the valve adaptation (three blocks move across the display)
   and leave it until the display shows the temperature.

"Interview failed because can not get node descriptor" means the install code is wrong: check how
you copied it. Zigbee2MQTT needs a coordinator that supports install codes: Thing King lists
the Silicon Labs (`ember`) and Texas Instruments (`zstack`) coordinators as able to, and the ConBee as unable. Sources: the [Zigbee2MQTT device page](https://www.zigbee2mqtt.io/devices/BTH-RA.html)
and Thing King on [switching to Zigbee](https://www.thing-king.de/bosch-heizkoerper-thermostat-ii-m-von-matter-thread-zu-zigbee-umstellen/),
[pairing](https://www.thing-king.de/bosch-smart-home-heizkoerper-thermostat-ii-ueber-zigbee2mqtt-mit-home-assistant-verbinden/)
and [the install code](https://www.thing-king.de/bosch-heizkoerper-thermostat-ii-m-install-code-fuer-die-zigbee-verbindung/).
Not tested here: the button timings above are the sources', and the first real Bosch is the test.

## 3. Register a FRITZ! thermostat

A FRITZ!Smart Thermo 302 talks to your FRITZ!Box over DECT. Home Assistant's FRITZ!SmartHome
integration, which `./cave bootstrap` set up if `.env` has the FRITZ!Box login, picks the
thermostat up as soon as the box knows it. That login needs the Smart Home permission:
[phone-and-remote.md](phone-and-remote.md#31-prepare-the-fritzbox) says how to create it.

1. Put the batteries in the thermostat.
2. On the thermostat press **MENU**: it starts the registration ("Anmeldung starten"). Then, within
   the time the thermostat allows, press the **Connect** button on the FRITZ!Box, or hold its **DECT**
   button for 6 seconds. (The box's own pages may be able to start a registration too, see below,
   but AVM's quick guide describes only the buttons: use the buttons.)
3. A symbol on the thermostat's display tells you that it worked; only then mount it on the radiator,
   and let it adapt the valve stroke (it shows a temperature when it has). If the display says the
   registration failed, AVM's "Alternatives Anmelden" is: hold **MENU** for 2 seconds, press the key
   under the registration symbol, then Connect or DECT on the box again. Both are in AVM's quick guide
   ([FRITZ!Smart Thermo 302](https://assets.avm.de/files/docs/fritzsmart/fritzsmart-thermo-302/fritzsmart-thermo-302_qig_de_DE.pdf),
   pages 7 and 8). Menu labels on the box differ a little between FRITZ!OS versions.
4. Give it its name: in **Smart Home**, **Devices and Groups**, the edit icon beside the thermostat
   opens its Smart Home profile (AVM's quick guide, page 11). Use the name from
   [the first step of this guide](#1-choose-the-names). The name decides the entity IDs, so give it
   before Home Assistant has settled on another one; Home Assistant polls the box every 30 seconds, so
   the thermostat shows up there shortly.

A FRITZ!Box 6660 Cable was seen (on 28 November 2026) to show a button **FRITZ!Smart-Home-Gerät
anmelden** under **Smart Home**, **Geräte und Gruppen**. What happens after pressing it was not
seen; the buttons above are what AVM's quick guide describes, and stay the way to do it.

### Give it a timetable that changes nothing

The FRITZ!Box has its own timetable (Zeitschaltung) for the thermostat: a comfort temperature
(Komforttemperatur) and a setback temperature (Absenktemperatur), and up to 8 switching points
(Schaltpunkte) a day. This system is the only scheduler. If the box's timetable also switches, the
two fight: AVM's manual (the quick guide above, page 16) says that a temperature set by hand holds
only until the next switching point is reached, so a switching point overwrites the target that
Home Assistant set. In the thermostat's profile under **Smart Home**, **Devices and Groups**:

1. Remove the switching points from the timetable, if the box lets you. This is the intention: a
   timetable without any change.
2. If the box insists on a timetable, give the comfort and the setback temperature the same value.
   That does not guarantee anything: whether a switch to either temperature still overwrites the
   target is not settled by AVM's manual. **Not in a room with `sensor_correction: true`:** there
   the timetable has to be empty, because a temperature the box sets counts as a turn at the dial,
   from what the thermostat showed: 21 °C from the box can become 16 °C for the room. If the box
   does not let you empty it, leave `sensor_correction` out of that room.
3. Look in the profile for a period during which the box turns the heating off ("Heizung aus"), and
   for a holiday setting (Urlaubsschaltung). AVM's manual says (page 13) that during a holiday
   setting the thermostat cannot be operated by hand, and the concept expects the box to refuse
   commands while its summer or holiday mode or the key lock is active: Home Assistant then shows
   the thermostat as `blocked`. Test reports and forum posts say that the box ships with a
   heating-off period of about 1 June to 31 August, with the key lock. AVM's manual for the 302, the
   quick guide linked above (28 pages, read on 6 December 2026), does not mention such a period: its
   pages on the timetable and the holiday setting (12 and 13) name none, and neither does any other
   page. If you see such a period, delete it, and use the home mode `off` in the dashboard for the
   summer instead.
4. The thermostat's own window detection (Fenster-auf-Erkennung) is always on and cannot be
   switched off ([AVM's knowledge base article 3391](https://fritz.com/apps/knowledge-base/FRITZ-Box-6660-Cable/3391_Fenster-auf-Erkennung-fur-FRITZ-Heizkorperregler-nutzen?market=de-de), read on 5 December 2026). In a room
   without a window contact it is the only thing that stops the heating while you air the room
   (see [the window pause without a window contact](#the-window-pause-without-a-window-contact)).

What a timetable has to look like to stay neutral is **not confirmed without a real box** (concept
section 12), and neither is the "Heizung aus" period. [hardware-acceptance.md](hardware-acceptance.md#13-a-neutral-fritzbox-timetable)
has the test: the thermostat's target must not change by itself over a day.

### A FRITZ! room sensor or window contact

A FRITZ!Smart Control 440 (a room sensor with a display and four buttons) and a FRITZ!Smart Control
350 (a window or door contact) talk to the FRITZ!Box over DECT as the thermostat does; both need
FRITZ!OS 7.50 or later. Home Assistant's FRITZ!SmartHome integration picks them up as it picks up
a thermostat. Register each as its manual says, then name it in its profile as the thermostat in
step 4 above:

- **The 440** comes with its batteries in. Press its **Menü** key, which starts the registration,
  then press **Connect** on the FRITZ!Box, or hold the box's **DECT** button for 6 seconds. A
  symbol on its display tells you it worked (AVM's
  [manual of the FRITZ!Smart Control 440](https://assets.avm.de/files/docs/fritzsmart/fritzsmart-control-440/fritzsmart-control-440_qig_de_DE.pdf),
  page 5, read on 5 December 2026). Place it where the room's temperature is to be measured:
  [step 7](#7-place-the-room-sensors-so-they-read-right) says where.
- **The 350**: put the batteries into the sensor's upper shell; its LED blinks. Within 2 minutes
  press **Connect** on the FRITZ!Box, or hold **DECT** for 6 seconds; the LED lights for 10
  seconds when it worked. If it did not, take the batteries out for a minute and start again.
  This is AVM's manual of the FRITZ!Smart Control 350, page 5, read on 5 December 2026 in
  [a copy that Amazon hosts](https://m.media-amazon.com/images/I/C132OwW8JRL.pdf); a download from
  AVM itself was not found. Mount it as the manual shows, the sensor on the frame and the magnet on
  the sash.

Two settings in the FRITZ!Box belong to them; [the room with them](#with-a-fritz-room-sensor-and-window-contacts)
says why:

1. In the **thermostat's** profile choose the 440 for the automatic offset (below).
2. In the **350's** profile leave **Fenster-auf-Erkennung für Heizkörperregler** empty: do not
   choose the thermostat there.

## 4. Find the entity IDs

For each device you need the entity IDs. In Home Assistant open **Settings**, **Devices &
services**, **Entities** and search for the device's name. What you need, for a device named
`<name>`:

| Device | Entity IDs you will use |
|---|---|
| Thermostat (Sonoff) | `climate.<name>`, `number.<name>_external_temperature_input`, `select.<name>_temperature_sensor_select`, `switch.<name>_open_window` |
| Thermostat (Bosch) | `climate.<name>`, `number.<name>_remote_temperature`, `switch.<name>_window_detection` |
| Thermostat (FRITZ!) | `climate.<name>` |
| Room sensor (Zigbee, or a FRITZ!Smart Control 440) | `sensor.<name>_temperature`, `sensor.<name>_humidity` |
| Window contact (Zigbee) | `binary_sensor.<name>_contact` |
| Window contact (FRITZ!Smart Control 350) | `binary_sensor.<name>_alarm`, on while the window is open |

A FRITZ!Smart Control 440 named `Wohnzimmer` gives `sensor.wohnzimmer_temperature`,
`sensor.wohnzimmer_humidity` and `sensor.wohnzimmer_battery`; its four buttons give no entity
(Home Assistant's integration only polls the box, so it cannot tell a key press). A FRITZ!Smart
Control 350 named `Wohnzimmer Fenster` is one device in Home Assistant with
`binary_sensor.wohnzimmer_fenster_alarm` (shown as "Alarm", of the class window) and
`sensor.wohnzimmer_fenster_battery`. Both, like the thermostat, also have a battery-low sensor
that Home Assistant registers disabled; leave it so.

Every Zigbee device also has a `sensor.<name>_last_seen` (shown as "Last seen" under Diagnostic):
when Zigbee2MQTT last heard from the device. This project's Zigbee2MQTT enables it for every
device it discovers (`device_options` in `compose.yaml`). It does not go into `heating.yaml`, but
`cave_heating` relies on the room sensor's: it tells a sensor whose readings stay the same from
one that has stopped sending. Leave it enabled. If you paired devices before this was set, their
`Last seen` is disabled; `cave_heating` enables the room sensors' itself when it starts or when
you run `./cave apply`, and Home Assistant then reloads its MQTT integration about half a minute
later, which makes every Zigbee device unavailable for a moment. A `Last seen` you disabled
yourself is left alone, and the room then judges the sensor by its readings alone. Further
device options for Zigbee2MQTT go into `compose.override.yaml`, not its web UI, as the comment at
`ZIGBEE2MQTT_CONFIG_DEVICE_OPTIONS` in `compose.yaml` explains.

The names follow Zigbee2MQTT's and the FRITZ! integration's scheme; the entity page in Home
Assistant is the final word, and a name that differs from the table is the one to write into the
file. If the IDs still carry the device's IEEE address, you did not rename the device in
Zigbee2MQTT with the option on: rename it again.

Once `./cave apply` has put a thermostat into a room, `cave_heating` hides it in the dashboards
Home Assistant generates, the Climate page and the area views among them: the room's own
thermostat, `climate.cave_<room>`, shows the room there once, and a change at the radiator's
entity would only be taken for a turned dial. The thermostat still works and is still listed on
its device's page; in the entity list, remove any filter that leaves hidden entities out to find
it. Do not give the thermostat's device an area to bring it back: it would then show in the room
beside the room. To see it in those dashboards anyway, switch **Visible** on in its settings; it
then stays shown ([README](../custom_components/cave_heating/README.md#entities)).

## 5. Describe the rooms

The description of the home is `cave/heating.yaml` in the state directory:
`/var/lib/cave/homeassistant/cave/heating.yaml`. Home Assistant never reads this file directly:
`./cave apply` validates it completely and only then makes it the version the heating uses, and
reloads it, so a typing error cannot stop Home Assistant. Edit it with:

```sh
sudo -u cave editor /var/lib/cave/homeassistant/cave/heating.yaml
```

The file starts with the home-wide values; leave them. It ends with the line `rooms: []`: remove the `[]` and put the rooms below `rooms:`, as here. This is a room
with two Sonoff thermostats, a room sensor and a window contact, and one with a FRITZ! thermostat:

```yaml
rooms:
  - id: living_room                  # lower-case letters, digits, single underscores: fixes entity IDs
    name: Wohnzimmer                 # the room's name, also its Home Assistant area
    trvs:
      - entity: climate.wohnzimmer_heizung_fenster
        external_temperature: number.wohnzimmer_heizung_fenster_external_temperature_input
        settings:
          select.wohnzimmer_heizung_fenster_temperature_sensor_select: remote_temperature
          switch.wohnzimmer_heizung_fenster_open_window: "off"
      - entity: climate.wohnzimmer_heizung_tuer
        external_temperature: number.wohnzimmer_heizung_tuer_external_temperature_input
        settings:
          select.wohnzimmer_heizung_tuer_temperature_sensor_select: remote_temperature
          switch.wohnzimmer_heizung_tuer_open_window: "off"
    temperature_sensor: sensor.wohnzimmer_temperature
    humidity_sensor: sensor.wohnzimmer_humidity
    windows:
      - binary_sensor.wohnzimmer_fenster_contact
    schedule: schedule.living_room_heating
  - id: bathroom
    name: Bad
    trvs:
      - entity: climate.bad_heizung
    schedule: schedule.bathroom_heating
```

Per room only `id`, `name` and one thermostat are required. Without a schedule the room is at
comfort whenever someone is home; without a room sensor it shows the average of its thermostats'
own readings; without window contacts it has no window pause. The complete list of keys, the
timing values and the validator are in [the integration's README](../custom_components/cave_heating/README.md).
**Temperatures are set in the dashboard, not in this file**: the values in the file are only the
first ones.

### A home with FRITZ! thermostats only

A home with a FRITZ!Smart Thermo 302 in each room and nothing else needs no home-wide change
except `presence`, and per room only the thermostat and the schedule. This is the whole file for
three such rooms; the tests of this repository run against exactly this file
(`tests/fritz_home/heating.yaml`):

```yaml
# The whole cave/heating.yaml of a home with three FRITZ!Smart Thermo 302 and nothing else: no
# Zigbee, no room sensor, no window contact. Use your rooms' names and your thermostats' and
# phone's entity IDs, then run ./cave apply.
version: 1

# Someone is home while this phone is in the FRITZ!Box's Wi-Fi (FRITZ!Box Tools' tracker; see
# docs/phone-and-remote.md). Without presence the home is always occupied.
presence:
  - device_tracker.phone
away_delay: "00:30:00"
away_temperature: 16.0

defaults:
  comfort_temperature: 21.0
  eco_temperature: 17.5
  boost_temperature: 25.0
  boost_duration: "00:30:00"
  override_max: "06:00:00"

# One FRITZ!Smart Thermo 302 per room, named in the FRITZ!Box "<Room> Heizung". Each room shows
# its thermostat's own reading and has no window pause: the thermostat's own window detection,
# which stays on, closes its valve when a window is opened.
rooms:
  - id: living_room
    name: Wohnzimmer
    trvs:
      - entity: climate.wohnzimmer_heizung
    schedule: schedule.living_room_heating
  - id: bedroom
    name: Schlafzimmer
    trvs:
      - entity: climate.schlafzimmer_heizung
    schedule: schedule.bedroom_heating
  - id: bathroom
    name: Bad
    trvs:
      - entity: climate.bad_heizung
    schedule: schedule.bathroom_heating
```

Replace the rooms and entity IDs with yours ([step 4](#4-find-the-entity-ids)), and
`device_tracker.phone` with your phone's tracker from FRITZ!Box Tools
([phone-and-remote.md](phone-and-remote.md#33-enable-the-phones-tracker)); without one, delete the
two `presence` lines and the home counts as always occupied. With two radiators in a room, list
both thermostats under its `trvs`. Then `./cave apply`, and `./cave bootstrap` for the schedules.

Each room then does what any room does (concept section 5.3): its schedule, away, boost, a dial
turned at its thermostat, switched off on the dashboard. What it does differently:

#### The room's temperature without a room sensor

The room shows its thermostat's own reading, which is taken next to the radiator, and the
thermostat regulates on that reading too (a FRITZ!Smart Thermo 302 has no input for another
temperature that Home Assistant could feed). So the room can feel cooler than the number says
while the radiator is hot. With two thermostats in a room it shows the average of their readings.

The FRITZ!Box has its own correction for this: an offset in the thermostat's profile. AVM's
knowledge base article 3422, "Am Smart-Home-Gerät gemessene Temperatur anpassen"
([its version for the FRITZ!Box 6660 Cable](https://fritz.com/apps/knowledge-base/FRITZ-Box-6660-Cable/3422?market=de-de), read on 5 December 2026), describes it: in the
box's interface click **Smart Home**, then **Geräte und Gruppen**, then the edit button of the
thermostat, and set under **Temperaturabweichung (Offset)** the temperature the room really has,
with minus and plus; save with **Übernehmen**. The article says to do this only after the room has
been heated steadily to its temperatures for about two days, and that the difference is not
constant over a day. The labels are the article's, not confirmed on a real box.

What the heating makes of it: a changed measurement is not a change made on the thermostat. Only a
changed target counts as one (concept section 5.5), so an offset you set changes the room's
temperature on the dashboard and nothing else: no command, no override. A test shows it
(`test_each_room_shows_its_thermostats_own_reading_and_misses_nothing` in
`tests/fritz_home/test_home.py`). The same article recommends a better way, which follows the
room by itself: a FRITZ!Smart Control 440 as the thermostat's external sensor, the box's
automatic offset ([below](#with-a-fritz-room-sensor-and-window-contacts)). With a room sensor the
box cannot use, such as a Bluetooth thermometer ([bluetooth-sensors.md](bluetooth-sensors.md)),
`sensor_correction: true` in the room's entry lets the heating correct the target it sends the
thermostat instead, with the box's offset left at 0 (concept section 5.13,
[`cave_heating`'s README](../custom_components/cave_heating/README.md#the-room-sensor-correction)).
`full_warmup: true` beside it warms such a room up faster
([there too](../custom_components/cave_heating/README.md#warm-up-at-full-power)).

#### The window pause without a window contact

The heating's window pause starts only from a window contact (`windows:`), so a room without one
has none: `binary_sensor.cave_<room>_window_open` stays off, and the dashboard leaves it out of
the room's card. What stops the heating while you air the room is the thermostat's own window
detection: it notices the temperature falling fast and closes its valve for a while. It is always
on and cannot be switched off (article 3391); in the thermostat's profile in the FRITZ!Box, under
**Fenster-auf-Erkennung**, you set only how sensitive it is (**Empfindlichkeit**: `hoch`, `mittel`
or `niedrig`, a fall of 0.7, 1.1 or 1.9 °C within 2 minutes) and how long the valve stays closed
(**Ventil geschlossen**, 1 to 120 minutes, 10 when new). What the box reports meanwhile, and what
to do if the thermostat then keeps flapping, is
[point 1.2 of the hardware acceptance](hardware-acceptance.md#12-what-the-fritzbox-reports-during-its-own-window-detection).

**Do not put the integration's "Open window detected" sensor**
(`binary_sensor.<name>_open_window_detected`) **under `windows:`.** It would work as a contact:
after the open delay the heating switches the thermostat off, although it has closed its valve
already, and when the thermostat's own window mode ends, the pause ends two minutes later with
another command to heat. That is two commands more per airing, each taking minutes over the
FRITZ!Box, and the room heats again later than the thermostat alone would; a test shows exactly
this (`tests/fritz_home/test_window_detection_as_contact.py`).

If the detection does not fire in a room, or fires when nobody opened a window (point 1.2 tells
you), change its sensitivity; nothing else pauses that room's heating while a window is open.
Switch the room off on the dashboard for a long airing, or add a window contact: a Zigbee one
needs the coordinator ([hardware.md](hardware.md#a-home-with-fritz-thermostats-only)), a
FRITZ!Smart Control 350 does not ([below](#with-a-fritz-room-sensor-and-window-contacts)).

**Where the sensor does go: `window_detection:`**, if you want the heating insights (concept
section 5.8, [the insights view](dashboard-and-notifications.md#the-insights-view)) to count how
often each room's windows were opened. The insights count an entity listed there as a window open
while it is on, and nothing pauses for it, so the thermostat's own detection stays the only thing
that acts. Add `insights: {}` once, and the sensor to each room:

```yaml
insights: {}                  # the heating insights, with their defaults

rooms:
  - id: living_room
    name: Wohnzimmer
    trvs:
      - entity: climate.wohnzimmer_heizung
    schedule: schedule.living_room_heating
    window_detection:
      - binary_sensor.wohnzimmer_heizung_open_window_detected
```

The detection stays on for as long as the valve stays closed (**Ventil geschlossen**, above),
however long the window was open, so the figure says when and how often a room was aired, not for
how long. An entity goes under `windows:` or under `window_detection:`, never both; a window
contact added later, such as a FRITZ!Smart Control 350, goes under `windows:`, and the insights
count both.

#### With a FRITZ! room sensor and window contacts

A FRITZ!Smart Control 440 gives a room what a Zigbee room sensor gives it, and a FRITZ!Smart
Control 350 what a Zigbee window contact gives it, without a coordinator
([registering them](#a-fritz-room-sensor-or-window-contact)). Each has a job in the FRITZ!Box and
one in `heating.yaml`:

- **The 440 in the FRITZ!Box: the thermostat regulates on it.** A FRITZ!Smart Thermo 302 takes no
  temperature from Home Assistant, so only the box can make it regulate on the 440. In the
  thermostat's profile (**Smart Home**, **Geräte und Gruppen**, the thermostat's edit button)
  enable under **Temperaturabweichung (Offset)** the option **Automatische Offset-Anpassung
  mittels externem Temperatursensor**, choose the 440 in the list below it, and save with
  **Übernehmen** (article 3422, section 3, "Anderen Temperatursensor nutzen", read on 5 December
  2026). The box then sets the thermostat's offset from the 440's reading, and the thermostat
  regulates to its target as the 440 measures the room: this is what helps a thermostat in a cove
  that reads too high. For the heating it is a changed measurement, not a changed target, so it
  sends nothing and takes nothing for a change by hand (concept section 5.5). How often the box
  changes the offset, and whether the thermostat then reports its reading with it, AVM does not
  say: [point 1.9 of the hardware acceptance](hardware-acceptance.md#19-the-fritz-room-sensor-and-window-contact).
- **The 440 in `heating.yaml`: the room shows it.** As the room's `temperature_sensor` and
  `humidity_sensor` it is the temperature the dashboard shows, and its humidity raises the prompt
  to air the room. If it is out of reach, the FRITZ!Box reports it as not present, Home Assistant
  shows it unavailable at its next poll, and the room shows its thermostat's reading until the 440
  is back. A FRITZ! device is not judged by the age of its readings as a Zigbee sensor is: Home
  Assistant records every poll of the box, every 30 seconds, as a report.
- **The 350 in `heating.yaml`: the window pause.** Under `windows:` its
  `binary_sensor.<name>_alarm` starts and ends the room's window pause as a Zigbee contact does,
  only up to 30 seconds later, since Home Assistant asks the box every 30 seconds. **Do not link
  the 350 to the thermostat in the FRITZ!Box** (its profile, **Fenster-auf-Erkennung für
  Heizkörperregler**): the window pause switches the thermostat off already, the box's link would
  do it a second time, about three minutes late (article 3391), and what the box then reports for
  the thermostat is not known. One airing has one brain (concept section 5.6).
- **The thermostat's own detection** stays on beside the 350, as it always does. When it fires
  during an airing that the 350 has paused, the room still ends at its target, with no command
  more than the pause costs, whatever the box reports meanwhile (a test shows it:
  `test_the_thermostats_own_detection_during_an_airing` in `tests/fritz_home/test_sensors.py`).
  If it fires too often, set its sensitivity to `niedrig`.

This is the whole file for the home above with a 440 and a 350 in the living room and a 350 in
the bedroom; the tests of this repository run against exactly this file too
(`tests/fritz_home/heating_with_sensors.yaml`):

```yaml
# The whole cave/heating.yaml of a home with three FRITZ!Smart Thermo 302, a FRITZ!Smart Control
# 440 room sensor in the living room and a FRITZ!Smart Control 350 window contact in the living
# room and the bedroom; no Zigbee. Use your rooms' names and your devices' and phone's entity IDs,
# then run ./cave apply.
version: 1

# Someone is home while this phone is in the FRITZ!Box's Wi-Fi (FRITZ!Box Tools' tracker; see
# docs/phone-and-remote.md). Without presence the home is always occupied.
presence:
  - device_tracker.phone
away_delay: "00:30:00"
away_temperature: 16.0

defaults:
  comfort_temperature: 21.0
  eco_temperature: 17.5
  boost_temperature: 25.0
  boost_duration: "00:30:00"
  override_max: "06:00:00"

# One FRITZ!Smart Thermo 302 per room, named in the FRITZ!Box "<Room> Heizung"; the 440 is named
# "<Room>", each 350 "<Room> Fenster".
rooms:
  # The thermostat regulates on the 440: it is chosen in the FRITZ!Box as the thermostat's
  # external sensor (automatic offset). Here the 440 gives the room's temperature and humidity,
  # and the 350 the window pause; the 350 is not linked to the thermostat in the FRITZ!Box.
  - id: living_room
    name: Wohnzimmer
    trvs:
      - entity: climate.wohnzimmer_heizung
    temperature_sensor: sensor.wohnzimmer_temperature
    humidity_sensor: sensor.wohnzimmer_humidity
    windows:
      - binary_sensor.wohnzimmer_fenster_alarm
    schedule: schedule.living_room_heating
  # No room sensor: the room shows its thermostat's own reading.
  - id: bedroom
    name: Schlafzimmer
    trvs:
      - entity: climate.schlafzimmer_heizung
    windows:
      - binary_sensor.schlafzimmer_fenster_alarm
    schedule: schedule.bedroom_heating
  # Neither: no window pause; the thermostat's own window detection closes its valve.
  - id: bathroom
    name: Bad
    trvs:
      - entity: climate.bad_heizung
    schedule: schedule.bathroom_heating
```

A room may have the 440 without a 350 or the other way round, and several 350s (one per window
or door) under its `windows:`. Name the 440 in the FRITZ!Box before Home Assistant has settled on
its entity IDs, as for the thermostat.

#### The learning pre-heat

The learning pre-heat (concept section 5.9) warms a room before its comfort period, so that it is
warm when the period begins; it learns from each room's own warm-ups how long that takes, and
finds by itself when the building's boiler gives no heat at night. Add `preheat: {}` once, and
leave out a room that should stay cool, such as the bedroom:

```yaml
preheat: {}                   # the learning pre-heat, with its defaults

rooms:
  - id: bedroom
    name: Schlafzimmer
    trvs:
      - entity: climate.schlafzimmer_heizung
    schedule: schedule.bedroom_heating
    preheat: false            # stays cool: no pre-heat, nothing learnt
```

After `./cave apply` the dashboard's home section has the switch "Pre-heat", which is off at
first: every room whose schedule is a `schedule` entity learns and shows on its card when it
would have started, and nothing starts early until you switch it on. A room is ready after 8
usable warm-ups, about two weeks
([what the line shows](dashboard-and-notifications.md#what-it-shows)).

- **A room sensor gives the pre-heat the room's own temperature.** Without one, a room learns on
  its thermostat's own reading next to the radiator, in steps of 0.5 K, which reaches the comfort
  temperature before the room's air does; so such a room learns and shows, and is warmed early
  only with `preheat: true` in its entry. With a 440 (above) or a Bluetooth sensor
  ([bluetooth-sensors.md](bluetooth-sensors.md)) as its `temperature_sensor` it is warmed early
  without that. Adding the sensor makes the room forget what it learnt on the thermostat's reading
  and learn again on the sensor, about two weeks more.
- **`window_detection:` serves the pre-heat as well.** A warm-up with a window open in it, or in
  the half hour before, is not learnt from: the pre-heat reads the room's `windows:` and its
  `window_detection:` (above), also without `insights:`.

#### The window reminder: a Bluetooth contact, and a room without a thermostat

The window reminder (concept section 5.10,
[cave_heating's README](../custom_components/cave_heating/README.md#the-window-open-reminder))
tells your phone when a window has stayed open for 20 minutes while it is colder than 15 °C
outside, then every 30 minutes, three times at most. It needs a window contact, because the
thermostat's own detection ends on a timer, not when the window is closed. A Shelly BLU
Door/Window on the window, received by the server's Bluetooth
([adding it](bluetooth-sensors.md#a-window-contact-the-shelly-blu-doorwindow)), or a FRITZ!Smart
Control 350 (above), is such a contact.

**In a room with a thermostat, the contact goes under the room's `windows:`**, as any contact
does, and `window_reminder: {}` once in the file turns the reminder on:

```yaml
window_reminder: {}           # the window reminder, with its defaults

rooms:
  - id: bathroom
    name: Bad
    trvs:
      - entity: climate.bad_heizung
    windows:
      - binary_sensor.bad_fenster_window
    schedule: schedule.bathroom_heating
```

Under `windows:` the contact also starts the room's window pause: the heating switches the
thermostat off a minute after the window opens and back to its target two minutes after it is
closed, so the pause is exactly as long as the airing, where the thermostat's own detection keeps
its valve closed for its fixed minutes whether the window is still open or not. The price is two
commands per airing to the thermostat, off and back, each taking minutes over the FRITZ!Box
(concept section 5.5). The room's **Window left open** of the notification package is then left
out: the reminder tells of the room instead
([what notifies](dashboard-and-notifications.md#what-notifies-and-when)).

**A room without a thermostat**, such as a bathroom without a radiator thermostat, is not a room
of `heating.yaml`, so its contact goes under `other_rooms` of the reminder, with an `id` that no
room has and a `name` for the messages. It gets reminders and nothing else: no entity, no window
pause, no card. If the room has a temperature sensor and is listed under `watched_rooms` (rooms
without a thermostat, `custom_components/cave_heating/README.md`), give its entry here the same
`id`.

```yaml
window_reminder:
  other_rooms:
    - id: main_bathroom
      name: Badezimmer
      windows:
        - binary_sensor.badezimmer_fenster_window
```

A room whose `window_reminder` is `false` (a key of the room) is left out. Without a contact, a
room gets no reminder unless the block has `detection: true`: then the thermostat's
"Open window detected" under the room's `window_detection:` (above) gives one reminder 20 minutes
after the detection began, which asks whether the window is still open, because the detection
cannot tell. Run `./cave apply` after the change, as always.

**Without a contact, from the room sensor.** With `guess: true` in the block
(`window_reminder: {guess: true}`; concept section 5.10, W13 to W20), a room with a
`temperature_sensor` and a `humidity_sensor` and no contact, such as a room with a FRITZ!Smart
Control 440 (above) or a Bluetooth sensor
([the guess](bluetooth-sensors.md#a-room-sensor-instead-of-a-contact-the-guess)), and a room of
`watched_rooms` with both sensors, gets one notification, "Window may be open", when its air
becomes drier as it does with a window open, removed when the window is seen closed. It comes
before the thermostat's detection: such a room gets no detection reminder. It is a guess, made for
windows left open: short airings may begin none, and a door to a cold room is guessed as a window.
A contact is the better choice where these matter, and a room with one is never guessed for. A
room without a window, such as a hallway under `watched_rooms`, is left out with
`window_reminder: false` in its entry. The guess sends nothing to the thermostat and starts no
window pause: the thermostat's own detection still closes its valve on a fast fall.

### The `settings` entries, per model

The controller sets these on the thermostat, so that the thermostat obeys the room's one brain
(concept section 5.6): it regulates on the room sensor, and does not run its own window detection
or schedule. The names are the entity and option names the devices show in Home Assistant.

| Model | `external_temperature` | `settings` |
|---|---|---|
| Sonoff TRV Gen2 (TRV-ZBT), Sonoff TRVZB | `number.<name>_external_temperature_input` | `select.<name>_temperature_sensor_select: remote_temperature` and `switch.<name>_open_window: "off"` |
| Bosch Thermostat II (BTH-RA) | `number.<name>_remote_temperature` | `switch.<name>_window_detection: "off"`; there is no sensor selection, the device uses the remote temperature as long as it is fresher than 30 minutes |
| FRITZ!Smart Thermo 302 | none: it regulates on its own sensor | none: set up its timetable in the box instead (above) |

Write `"off"` in quotes: unquoted, YAML reads it as false. In a room **without a room sensor**,
leave out `external_temperature` and the sensor selection: there is nothing to feed. The first
`remote_temperature` option name comes from the Zigbee2MQTT device pages of both Sonoff models, whose
selection reads `local_temperature`, `remote_temperature` or `remote_source_offline`; the option
list in Home Assistant is the final word. If a name is wrong, Home Assistant refuses it, and the room's
problem sensor says so.

A Sonoff goes back to its own sensor by itself after two hours without a temperature (the
selection then reads `remote_source_offline`), and the controller deliberately does not fight
that. The two hours were observed on the TRVZB only; for the TRV Gen2 they are an assumption.
Whether it returns by itself when the feed resumes is open (concept section 12); the controller
writes the selection again five minutes after the feed resumed, which covers it.

### Apply it

```sh
cd /opt/cave
sudo -u cave ./cave apply
```

`apply` validates the file. If it finds a mistake, it says in which room and field, and changes
nothing: fix the line and run it again. If the file is valid, it stores it as the version in use,
regenerates the dashboard from it and tells Home Assistant to reload the heating. It ends with three
lines that say what happened (applied copy, dashboard, Home Assistant). If it says that Home
Assistant has to be restarted instead, run `./cave bootstrap` once: the script token is missing.
If a room sensor's `Last seen` was still disabled, the Zigbee devices are unavailable for a moment
half a minute later: `cave_heating` enabled it (see [the entity IDs](#4-find-the-entity-ids)).

`apply` and `bootstrap` take the same lock as the nightly backup (02:30) and update (03:30). If one says
that another command holds the lock, wait a few minutes and run it again. If one says "Not applied" or
"not bootstrapping" because an update is interrupted or a restore stopped half-way, nothing was
changed: finish that first, as [operations.md](operations.md#a-notification-arrived-what-now) says
(`./cave status` shows it).

A room that names a `schedule` needs the schedule to exist. Run the first-run setup again, which
creates a schedule for each such room with a default week and never touches one that exists:

```sh
sudo -u cave ./cave bootstrap
```

Open **Heizung** in Home Assistant. Each room has a card; the room's problem sensor (the badge in its
heading) should say OK. If it names an entity as missing, check the spelling against [the entity IDs](#4-find-the-entity-ids), edit and
`./cave apply` again. Change the week's timetable under **Settings**, **Devices & services**,
**Helpers**, on the schedule of the room. Adjust the temperatures on the room's card.

### A room is switched off in the dashboard, not at a FRITZ! dial

To heat no more in a room (a guest room in winter) set its thermostat on the dashboard to the mode
`off`; for the whole home in summer, set **Home Mode** to `off`. **Do not turn a FRITZ! thermostat's
dial down to `OFF` to do it**: the thermostat then reports the mode `off`, which the controller
takes for a change it did not make, and puts back to the room's target. Turning the dial to
another temperature is fine: after 45 seconds it becomes the room's temperature, until the next
change of the room's schedule or six hours, whichever comes first, and the room's other
thermostats follow. The same holds for the dials of the
Zigbee thermostats.

In a room with `sensor_correction: true` the thermostat shows more (or less) than the room's
temperature on the dashboard. There the turn counts from what it showed: two degrees down on the
dial are two degrees less in the room, and the figure from before is the temperature from before.
Do not use the comfort and setback buttons of the FRITZ! app there
([bluetooth-sensors.md, part 6](bluetooth-sensors.md#6-set-the-fritz-thermostats-offset-with-the-sensor)).

## 6. Check each thermostat

`cave device-check` asks a paired thermostat what the device tests ask the simulated ones, and
measures how long it takes. Run it on the server for every new thermostat, after `./cave apply`
has put its room into the file. It needs the script token, so `./cave bootstrap` must have run.

```sh
cd /opt/cave
sudo -u cave ./cave device-check climate.wohnzimmer_heizung_fenster --timeout 300
sudo -u cave ./cave device-check climate.bad_heizung
```

Name the radiator thermostat as listed under `trvs`, never a room's `climate.cave_<room>` (the command
refuses those). For a
Zigbee thermostat 300 seconds is plenty. For a FRITZ! thermostat leave the default (20 minutes):
the box passes a new target to the valve only about every three minutes (up to fifteen on the older
301). The check holds the thermostat away from the controller meanwhile, sets its target half a
degree higher, waits until it is reported back, restores the target and releases the hold, whatever
happens, also if your SSH session drops. In between, a few seconds on a Zigbee thermostat and
minutes on a FRITZ! one, the thermostat sits half a degree above the room's target and the room's
schedule, window pause and dial handling do not reach it. It prints a table with pass or fail and the time each took, and exits non-zero when a
check failed. What each row means, the exit codes and how a failure looks are in
[devices.md](devices.md#checking-a-real-thermostat-cave-device-check).

Run checks by day: a nightly update that restarts the stack during a check can spoil that check
([operations.md](operations.md#which-user)). Write down the times: the FRITZ! one is an open question that
[hardware-acceptance.md](hardware-acceptance.md#11-when-the-fritzbox-reports-a-new-setpoint) uses.

## 7. Place the room sensors so they read right

A room sensor is only worth having if it reads what you feel in the room. The same goes for
humidity: the system tells you to air the room when it is high, so it has to be right.

* **Away from the radiator and its warm air.** Not above it, not on the wall behind it, not in its
  line of heat. The thermostat's own sensor sits there, which is why you have a room sensor.
* **On an interior wall, at about head height**, in the part of the room where you are. A sensor in
  a corner or on a cold outer wall reads too cold and too humid.
* **Not in the sun, not in a draught.** Not on a window sill, next to a window or a door that
  opens, or above a lamp or a television.
* **Not in a cupboard or behind a curtain**, where the air does not move.
* **In the bathroom,** not in the shower, and not right next to it. A spot a few metres away, on
  the wall opposite the shower, reads the humidity of the room instead of the shower's steam. The
  shower will push the reading up anyway; that is what the prompt to air the room is for.
* **One sensor per room**, even if the room has two radiators: they are one room.

If a sensor reads differently from a reference you trust, correct it in Zigbee2MQTT: the device
has `temperature_calibration` and `humidity_calibration`, offsets of up to 50 in either direction
([Zigbee2MQTT device page](https://www.zigbee2mqtt.io/devices/SNZB-02P.html)). According to the
source of the simulator's model, the SNZB-02P reports when the temperature or the humidity changed
by 1 or at least once an hour, so the reading does not move every minute.

A window contact has two parts: the sensor on the fixed frame and the magnet on the sash, as close
together as the window allows when it is closed. It starts the window pause after a minute open
and ends it two minutes after closing, so airing for shorter than that does not stop the heating.

## A new Zigbee network key

The key is of use only to somebody near your home, and a new one means pairing **every** Zigbee device
again. So do it only if you believe that somebody near you has the key. **Not tried yet with this system.**

1. `cd /opt/cave && sudo ./cave backup`, then `sudo -u cave ./cave down`.
2. `sudo nano /var/lib/cave/zigbee2mqtt/configuration.yaml`: below `advanced`, replace the whole value of
   `network_key` by `GENERATE`; the same for `pan_id` and `ext_pan_id`. A value can be a list over several
   lines: delete all of them.
3. If there is a `coordinator_backup.json` in the same directory, move it out: it holds the old key.
   `sudo mv /var/lib/cave/zigbee2mqtt/coordinator_backup.json /root/`
4. `sudo -u cave ./cave up`. Zigbee2MQTT makes a new key.
5. [Pair each device again](#2-pair-the-zigbee-devices), with the same name as before. Until then a radiator
   thermostat goes on by itself, with its last setting.
