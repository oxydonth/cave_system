# Bluetooth room sensors

This guide takes a cheap Bluetooth thermometer, the Xiaomi Mijia LYWSD03MMC, to a room in
`heating.yaml` that shows the temperature and humidity of the room instead of the reading next to
the radiator. The sensor gets pvvx's custom firmware, which sends its readings as BTHome, and Home
Assistant receives them through its own Bluetooth integration, with the server's own Bluetooth
adapter (or, if that disturbs the Wi-Fi, a small ESP32 board as a Bluetooth proxy). It is optional:
a server that is not told to does not install or start anything of Bluetooth.

What such a sensor does in this system:

- **The room shows the sensor's temperature and humidity** on the dashboard and in
  `climate.cave_<room>`, and the humidity notification works for the room
  ([dashboard-and-notifications.md](dashboard-and-notifications.md)).
- **A FRITZ!Smart Thermo 302 still regulates on its own reading**, next to the radiator: it has no
  input for another temperature, and the FRITZ!Box cannot use a Bluetooth sensor. What the sensor
  gives such a room is the real temperature, and with it the number to set as the thermostat's
  offset in the FRITZ!Box ([part 6](#6-set-the-fritz-thermostats-offset-with-the-sensor)). The
  FRITZ!Box sets that offset by itself only from a FRITZ!Smart Control 440, which
  [work package 19](work-packages/019-fritz-room-sensor-and-contact.md#wp19--fritz-room-sensor-and-window-contact) covers. Instead
  of the offset, `sensor_correction: true` in the room's entry makes `cave_heating` correct the
  target it sends the thermostat from the sensor by itself (concept section 5.13,
  [work package 13](work-packages/013-room-sensor-regulation.md#wp13--room-sensor-regulation-for-fritz-thermostats)).
- A thermostat with an input for an external temperature (a Sonoff, concept section 3.1) is fed
  from it as from any room sensor.

**Sources.** Every statement about the sensor, its firmware, the Intel card and Home Assistant names
its source in square brackets, for example [PVVX] for the firmware's README; the list is at the
[end](#sources). What no source settles is marked **not confirmed**: it waits for the real sensor
and the real laptop, and the [checklist](hardware-acceptance.md#8-bluetooth-room-sensors) has a
line for it. The labels of web pages and of Home Assistant are quoted as they were read on
5 December 2026; they may have moved since.

## What you need

### The sensor, and how not to get a bad one

A sensor that needs no flashing at all is the Govee H5104, which this home runs
([below](#a-sensor-without-flashing-the-govee-h5104)); what follows is about the Xiaomi.

The LYWSD03MMC is sold by Xiaomi as the "Mi Temperature and Humidity Monitor 2": a small display,
a CR2032 cell, Bluetooth 4.2 Low Energy [MI]. pvvx's firmware supports several of its hardware
versions, but its author no longer recommends buying it: "LYWSD03MMC is no longer recommended for
purchase due to low display contrast and the increasing number of defective Xiaomi hygrometers on
sale" [PVVX, HW versions]. What that means for you:

- **Good:** the hardware versions B1.4, B1.7, B1.9 and B2.0, which the README calls "normal". With
  the custom firmware's default settings a B1.4 runs "over 1 years" on its CR2032 [PVVX, Average
  power consumption]. Only a B1.9 can switch its display off to save more [PVVX].
- **Bad:** units on sale since March 2025 marked B1.5 or B1.6 on the board, built from "old printed
  circuit boards from warehouses" with "clones of cheaper sensors and an SPI-controlled LCD
  controller", with a higher current and a display of low contrast [PVVX, Warning and HW versions;
  PVVX-664]. The custom firmware runs on them and calls them "B1.1" [PVVX]; their battery life is
  shorter, by how much is **not confirmed** (pvvx measured such a unit on Xiaomi's firmware at
  about six months [PVVX-664]).
- **Awkward:** a unit whose Xiaomi firmware is 2.1.1_0159 cannot be flashed until it is registered
  in Xiaomi's Mi Home app and its keys are fetched from Xiaomi's cloud with a third-party tool
  [PVVX, Warning; PVVX-602]. That is a cloud account and a login this system otherwise avoids
  (concept section 10). Send such a unit back instead, unless you accept that once.
- **Not this sensor at all:** look-alike Tuya thermometers with the chips CHT8305 or BL55028, which
  the firmware's author calls "a dummy thermometer" [PVVX, Supported models].

No source says how to tell a good unit before you buy it. So: **buy one first**, from a seller who
takes it back, connect it with the flasher (part 1) and read the hardware version the flasher
shows; the version before flashing is **not confirmed** to show, but it shows at the latest
afterwards. B1.4, B1.7, B1.9 or B2.0: buy the others. B1.1, B1.5 or B1.6, or firmware 2.1.1_0159:
send it back. A box dated before March 2025 should avoid the bad batch, which pvvx dates from then
[PVVX-664]; that is an inference, not a promise of any source. Buying from Xiaomi's own shop [MI]
avoids the look-alikes, not the bad batch.

pvvx's firmware also runs on other thermometers with a display, among them the Xiaomi MHO-C401N,
the Qingping CGG1 and CGDK2 and the Xiaomi MJWSD05MMC [PVVX, Supported models]. This guide was
written for the LYWSD03MMC only; the steps are the same in the flasher, but nothing about those
models is checked here.

### A browser with Web Bluetooth

The flasher is a web page that talks to the sensor over the computer's Bluetooth: it needs Google
Chrome, Microsoft Edge or Opera [PVVX, Flashing], on Windows, macOS, Linux or Android. Firefox and
Safari do not support Web Bluetooth, and neither does any browser on an iPhone or iPad [WBT]. On
Android, Windows and Linux pvvx asks to switch on Chrome's
`chrome://flags/#enable-experimental-web-platform-features` and to restart the browser [PVVX,
Flashing].

### Bluetooth on the server, or an ESP32

The owner's server, the IdeaPad, has an Intel Dual Band Wireless-AC 3165 with Bluetooth 4.2 [ARK],
which Linux sees as `hci0` (USB 8087:0a2a). Parts 2 and 3 set it up. Its Bluetooth shares the card
with the Wi-Fi the server depends on; [part 7](#7-wi-fi-and-bluetooth-on-one-card) says what that
costs and how to check it, and [part 8](#8-an-esp32-as-a-bluetooth-proxy-instead) gives the way
round it.

## 1. Flash the sensor

On the computer or phone with the browser, near the sensor (it needs a battery charge above 40 %
for a reliable connection and flash [PVVX, Warnings]):

1. Open [TelinkMiFlasher](https://pvvx.github.io/ATC_MiThermometer/TelinkMiFlasher.html) (it read
   "Telink Flasher v14.4") [TMF].
2. **Connect**. The browser lists the Bluetooth devices nearby; choose `LYWSD03MMC` [PVVX,
   Flashing]. Write down the hardware version and the firmware version the page shows, and decide
   as above whether to keep the unit.
3. **Do Activation**. On Xiaomi's firmware the first flash needs it; it is done locally, with no
   account [PVVX, Flashing]. Afterwards Xiaomi's Mi Home app no longer knows the sensor [HA-XIAOMI].
   A unit with firmware 2.1.1_0159 shows a warning and the fields "Device known id", "Mi Token" and
   "Mi Bind Key" with **Login** instead [TMF; PVVX-602]: see above.
4. Press the button **Custom Firmware: ATC_v59.bin** (version 5.9 on 5 December 2026; the newest
   release on GitHub was 5.7, the flasher serves 5.9 [PVVX-REL]), then **Start Flashing** [TMF].
   Do not close the page until it says it is done. Keep a copy of the `.bin` file the page used:
   pvvx's README says that the project may be closed to English-speaking users or become paid
   [PVVX].
5. **Connect** again. The settings appear. Check:
   - **Advertising type:** "BTHome v2". It is the firmware's default [PVVX-SRC], so it should
     already be selected; the other choices ("ATC1441", "PVVX (Custom)", "MIJIA (MiHome)") are not
     for this system [TMF].
   - **Encrypted beacon:** off, the default [PVVX-SRC; **not confirmed** on a real unit]. With it
     on, the readings are encrypted with a bindkey of 32 hexadecimal characters, which Home
     Assistant then asks for [TMF; HA-BTHOME]. Your neighbours can read an unencrypted room
     temperature with a phone; decide whether that matters to you.
   - **Measure interval:** by default a measurement every 10 seconds (4 × the advertising interval
     of 2.5 seconds) [TMF; PVVX-SRC]. Every new value is a row in Home Assistant's database, and
     the temperature in 0.01 °C changes at nearly every measurement; three sensors at 10 seconds
     are tens of thousands of rows a day (our estimate, **not confirmed**). For a room, a
     measurement a minute is plenty: set it to 24 (24 × 2.5 s = 60 s); the maximum is 25 [TMF].
     The room counts a sensor as stale only after three hours without a report
     ([cave_heating's README](../custom_components/cave_heating/README.md)), so a minute is far
     inside that.
   - The firmware can also correct its own temperature and humidity by an offset [PVVX, Key
     features]; leave them at 0 unless the sensor reads differently from a reference you trust.

   Press **Send Config** to store what you changed [TMF].
6. Note the name the sensor now advertises (by default `ATC_` and the last six hexadecimal digits of
   its address: **not confirmed**). Write it on the sensor's back, with the room it goes to.

To go back to Xiaomi's firmware, the flasher offers the original file; pvvx says you can go back at
any time [PVVX; TMF].

## 2. Bluetooth on the server

Provisioning installs Bluetooth only when told to, never because the machine has an adapter: an
adapter is no reason to run BlueZ on a server that reads no Bluetooth sensor, on a laptop its radio
shares the Wi-Fi card ([part 7](#7-wi-fi-and-bluetooth-on-one-card)), and Home Assistant's
container is then given more than it gets today ([part 3](#3-bluetooth-for-home-assistant)). On
the server, from the checkout:

```sh
sudo /opt/cave/scripts/provision-host.sh --bluetooth
```

Step 7 of the script then

- installs BlueZ, Debian's package `bluez` (5.82 on Debian 13 [DEB]), unless it is there;
- installs `/etc/systemd/system/bluetooth.service.d/cave-passive-scanning.conf`, which starts
  `bluetoothd` with `--experimental`. Home Assistant scans passively, only listening, through
  BlueZ's advertisement monitor, and BlueZ 5.82 offers that only with its experimental interfaces
  [BLUEZ; HA-CONN]; without them Home Assistant scans actively and has no passive mode [HA-CODE].
  Debian's `/etc/bluetooth/main.conf` has no directory for additions, so the option goes into a
  drop-in of the unit and the package's file stays as it is;
- enables `bluetooth.service` and starts it, or starts it again when the drop-in changed;
- prints what the server now has, from `cave-bluetooth` (below).

Every later run of the script, with or without `--bluetooth`, keeps this up to date, enables and
starts the service again if it was disabled or stopped, and removes nothing; to switch Bluetooth
off for good, remove the drop-in as in [part 7](#7-wi-fi-and-bluetooth-on-one-card), way 3. A
masked `bluetooth.service` is left masked, also one masked until the next boot (`systemctl mask
--runtime`), and the run says so. Without `--bluetooth` on a server
where it was never set up, or where the drop-in was removed, the script only says what it found:
`adapter hci0 (USB 8087:0a2a): left alone`, or `no adapter: nothing to do`. On a server without
an adapter `--bluetooth` installs and enables all the same, and `bluetooth.service` starts once an
adapter is plugged in (its unit starts only while `/sys/class/bluetooth` exists [BLUEZ]).

**The check.** `cave-bluetooth` (installed in `/usr/local/sbin` on every server by provisioning;
it changes nothing and needs no root) says what the server has, one line each:

```console
$ cave-bluetooth
Adapters:                    hci0 (USB 8087:0a2a)
Switched off by rfkill:      no
BlueZ:                       5.82-1.1
bluetooth.service:           enabled, active
Passive scanning:            offered (bluetoothd --experimental)
Home Assistant's container:  given Bluetooth (/opt/cave/compose.override.yaml)
Wi-Fi:                       wlp2s0, 5 GHz (5180 MHz)
```

If it says `Switched off by rfkill: soft: sudo rfkill unblock bluetooth`, run that (the adapter
was switched off by software, perhaps when Bluetooth was removed from this server at its setup). A
`hard` block is a switch or a setting of the firmware (BIOS). The Wi-Fi line needs the program
`iw` (`sudo apt-get install iw`).

## 3. Bluetooth for Home Assistant

Home Assistant's documentation asks three things of a container that is to use Bluetooth [HA-BT,
Additional details for Container]: the host's D-Bus, mounted read-only, through which it talks to
BlueZ; and the capabilities `NET_ADMIN` and `NET_RAW`, through which it reaches BlueZ's management
interface. Without the two it works "in a degraded mode": no automatic recovery of an adapter that
stops answering, missing raw advertising data, an error in the log and a repair "Bluetooth adapter
requires additional permissions" [HA-BT; HA-CODE]. Without Bluetooth the container has neither:
`compose.yaml` drops Docker's default capabilities [DOCKER], `NET_RAW` among them
([operations.md](operations.md#the-containers-rights)).

`compose.bluetooth.yaml` in the checkout holds exactly these three lines and nothing more. It is not
part of `compose.yaml`, so a server without Bluetooth sensors, the pipeline and the demo give the
container none of it. A server turns it on by linking it as the local Compose override, which
Compose and every `cave` command, the nightly update included, merge into `compose.yaml`:

```sh
cd /opt/cave
sudo -u cave ln -s compose.bluetooth.yaml compose.override.yaml
sudo -u cave ./cave up
```

If `compose.override.yaml` exists already (for a USB coordinator, [install.md](install.md#6-fill-in-env)),
add the `volumes` and `cap_add` lines of `compose.bluetooth.yaml` to its `homeassistant` service
instead. Because the link points into the checkout, an update brings a changed
`compose.bluetooth.yaml` with it. A backup holds the link, or the override file with those lines,
and a restore puts it back ([operations.md](operations.md#onto-a-new-server)): on a new server, do
part 2 before the restore, which then does part 3.

**What this gives the container.** Through the system bus it may talk to every service of the
server as root, and with `NET_ADMIN` it may change the server's network settings, because it runs on
the server's network. Count a Home Assistant container given Bluetooth as root on the server
(concept section 10). The capability to create device nodes stays dropped, as for every server.
That is why it is a step of its own, for a server that reads Bluetooth sensors only, and why the
ESP32 of [part 8](#8-an-esp32-as-a-bluetooth-proxy-instead), which reaches Home Assistant over the
network, needs none of it.

**In Home Assistant.** `cave_system` leaves Bluetooth out of Home Assistant's configuration on
purpose (`homeassistant/configuration.yaml`), so it is added in the UI, once:

1. **Settings**, **Devices & services**. If the adapter is listed under **Discovered** ("Do you want
   to set up the Bluetooth adapter …"), set it up. Otherwise **Add integration**, **Bluetooth**,
   and confirm the adapter [HA-CODE].
2. Open the adapter's options (the cogwheel next to it under **Settings**, **Connectivity**,
   **Bluetooth**, **Adapters** in Home Assistant's documentation of 5 December 2026 [HA-BT]; on
   Home Assistant 2026.12.4 the options of its entry under Devices & services, **not confirmed**).
   **Scanning mode**: choose "Passive (lowest device battery use, some details may be missing)"
   [HA-CODE]. Passive mode only listens and never asks a device for more [HA-CONN]; BTHome sensors
   send everything in what they broadcast, so they need nothing else (Home Assistant's BTHome
   integration declares them not connectable [HA-CODE]). The default, Auto, starts passive and
   switches to active scanning when something asks for it [HA-CODE; HA-CONN]; Passive keeps the
   radio quiet for [part 7](#7-wi-fi-and-bluetooth-on-one-card).
3. If the options end with "Local Bluetooth adapters that do not support passive scanning cannot be
   configured", BlueZ runs without its experimental interfaces: `cave-bluetooth` then says
   `Passive scanning: not offered`; run part 2 again. If the repair "Bluetooth adapter requires
   additional permissions" appears, the container lacks the capabilities: check the override.

## 4. Add the sensors

Put a flashed sensor near the server and wait a minute. Home Assistant's BTHome integration finds
BTHome devices by itself once Bluetooth works [HA-BTHOME]: **Settings**, **Devices & services**,
**Discovered**, the BTHome device, **Add** (with an encrypted beacon it asks for the bindkey
[HA-BTHOME]). Then:

- **Rename the device** to the room, for example `Wohnzimmer Klima`, and let Home Assistant rename
  its entities with it. Its entities are then `sensor.wohnzimmer_klima_temperature`,
  `sensor.wohnzimmer_klima_humidity`, `sensor.wohnzimmer_klima_battery` and
  `sensor.wohnzimmer_klima_voltage`: the firmware sends temperature, humidity, battery and voltage
  [PVVX-SRC], and Home Assistant names an entity by its device and what it measures. The exact IDs
  are **not confirmed** without a real sensor: read them on the device's page.
- **Disable the voltage entity** (its settings, **Enabled** off) if you do not need it: it changes
  in thousandths of a volt and would add rows to the database for nothing.
- **Place the sensor** as any room sensor: away from the radiator, the window and the sun, on an
  inner wall ([pairing.md](pairing.md#7-place-the-room-sensors-so-they-read-right)).

Then check it from where it hangs: the values change within a minute or two (with a measurement a
minute) on the device's page.

## 5. Enter them in `heating.yaml`

`temperature_sensor` and `humidity_sensor` take any sensor entity
([cave_heating's README](../custom_components/cave_heating/README.md)). The living room of the
FRITZ! home in the [pairing guide](pairing.md#a-home-with-fritz-thermostats-only), with a sensor:

```yaml
  - id: living_room
    name: Wohnzimmer
    trvs:
      - entity: climate.wohnzimmer_heizung
    temperature_sensor: sensor.wohnzimmer_klima_temperature
    humidity_sensor: sensor.wohnzimmer_klima_humidity
    schedule: schedule.living_room_heating
```

A room without a thermostat, such as a hallway, is not under `rooms` but under `watched_rooms`
([cave_heating's README](../custom_components/cave_heating/README.md#rooms-without-a-thermostat)):
it is shown on the dashboard and warned about (high humidity, and with `mould:` the mould
guard), and never heated.

```yaml
watched_rooms:
  - id: hallway
    name: Flur
    temperature_sensor: sensor.flur_klima_temperature
    humidity_sensor: sensor.flur_klima_humidity
```

```sh
sudo -u cave editor /var/lib/cave/homeassistant/cave/heating.yaml
cd /opt/cave && sudo -u cave ./cave apply
```

A room under `rooms` then shows the sensor's temperature and humidity, its card gets their history, and a high
humidity notifies. When the sensor goes silent, the room falls back to its thermostat's reading
(concept section 5.4): Home Assistant marks a Bluetooth device that sends nothing as unavailable
after at most 15 minutes [HA-CODE], and `cave_heating` counts the sensor as stale after
`sensor_stale` (3 hours) without a report of any of its entities. Home Assistant writes a BTHome
entity only when its value changed [HA-CODE]; with values in hundredths a sensor that measures
every minute should change one of them at nearly every measurement, which the checklist confirms
in a steady room.

## 6. Set the FRITZ! thermostat's offset with the sensor

A FRITZ!Smart Thermo 302 regulates on its own reading next to the radiator, which reads higher than
the room while the radiator is warm. The FRITZ!Box can shift that reading by an offset; the
[pairing guide](pairing.md#the-rooms-temperature-without-a-room-sensor) describes the setting from
AVM's knowledge base article 3422. The sensor tells you the number to enter:

1. Hang the sensor where you sit, let the room heat to its usual temperatures for about two days
   (the article asks for that) [AVM-3422].
2. Compare, at a few times of day while the room is at its target, the room's temperature on the
   dashboard (now the sensor's) with the thermostat's own reading (`climate.wohnzimmer_heizung`, its
   current temperature). The article warns that the difference is not the same all day [AVM-3422];
   take the time of day you care about most.
3. In the FRITZ!Box: **Smart Home**, **Geräte und Gruppen** (or **Geräteverwaltung**), the edit
   button of the thermostat, under **Temperaturabweichung (Offset)** set the temperature the room
   really has, the sensor's, with minus and plus; **Übernehmen** or **OK** [AVM-3422]. The labels
   are the article's, **not confirmed** on a real box; which offsets the box allows, and in which
   steps, is **not confirmed** either.

The heating takes this calmly: a changed measurement is no change made on the thermostat, so the
offset sends no command and starts no override (concept section 5.5). The thermostat now regulates
closer to the room's real temperature. Look again after a week, and after the heating season
changes. The box can only do this by itself from a FRITZ!Smart Control 440 as its external sensor
[AVM-3422]; that is [work package 19](work-packages/019-fritz-room-sensor-and-contact.md#wp19--fritz-room-sensor-and-window-contact).

**Or let the heating correct it, and skip this part.** With `sensor_correction: true` in the
room's entry of `heating.yaml` (next to its `temperature_sensor`, then `./cave apply`),
`cave_heating` raises the target it sends the thermostat until the sensor shows the room's target,
by at most 3 K, half a degree a quarter of an hour at most (concept section 5.13). The offset by
hand is then not needed: leave it at 0 in the FRITZ!Box, or set it back to 0, because both at once
would correct the same difference twice. The room's dashboard still shows the target you set; the
thermostat's display, and the FRITZ! app, show the corrected one.

So **turn the dial by what you want to change, not to what you want to have**: two degrees down
makes the room two degrees cooler. For example, the room is wanted at 21 °C and the thermostat
shows 26 °C. Turned to 24 °C, the room's target becomes 19 °C; turned to 27 °C, 22 °C. The display stays
where you turned it and moves later by half a degree now and then, as the correction does; that is
no second change. You can always turn back: the figure from before is the temperature from before,
also from the lowest figure (for `OFF` see
[pairing.md](pairing.md#a-room-is-switched-off-in-the-dashboard-not-at-a-fritz-dial)).

**One exception, with `full_warmup`** (below): while a room warms up, the display can be up to
`sensor_correction_max` higher than the room will get. Turn it down by a little when the room is
already warm enough for that, and the display soon falls by some degrees more, by itself: the
warm-up is over. For example 26 °C shown for 21 °C in a room at 20 °C: turned to 25 °C, the room is
wanted at 20 °C, and the display falls to 20 to 23 °C. That is right, do not correct it. Changed
your mind? Turn it back to 26 °C, and the room is wanted at 21 °C again. **Warmer than before
begins above the old figure:** below 26 °C the room gets 21 °C at most, and 26.5 °C is 21.5 °C. The
display also falls by itself when a warm-up ends without any turn, so read it before you turn.

**To set a temperature as such, use the room's card on the dashboard.** Two things on the FRITZ!
side set a fixed temperature, which the heating cannot tell from a turn, so in a room with
`sensor_correction` 21 °C set there can become 16 °C: **do not use the comfort and setback buttons
of the FRITZ! app**, and **empty the thermostat's timetable in the FRITZ!Box**
([pairing.md](pairing.md#give-it-a-timetable-that-changes-nothing)).

Without the sensor's readings the correction is zero, and the thermostat regulates on its own
reading as before.

`full_warmup: true` beside it warms a cold room up at once with the most the correction may add,
instead of in steps ([`cave_heating`'s README](../custom_components/cave_heating/README.md#warm-up-at-full-power)).
It remembers the correction that held the room. If you change the offset in the FRITZ!Box later,
that value is wrong until the room has been at comfort for some hours.

## 7. Wi-Fi and Bluetooth on one card

The Intel Wireless-AC 3165 is a "1x1" card, one stream, for Wi-Fi on 2.4 and 5 GHz, with
Bluetooth 4.2 on the same card [ARK]. Bluetooth always uses 2.4 GHz. Intel says both can be used at
once, and recommends Wi-Fi on 5 GHz "when possible", which "prevents potential interference between
your Bluetooth and Wi-Fi connections" [INTEL-FAQ]. An Intel employee answered in Intel's community
that the 3165 has two antennas, "the main is for wireless and the auxiliary is for wireless and
Bluetooth" [INTEL-COMM]: Bluetooth shares an antenna with the Wi-Fi.

What scanning costs: while Home Assistant scans passively through BlueZ's advertisement monitor,
Linux 6.12 (Debian 13's kernel) listens in windows of 30 ms every 60 ms by default [LINUX]: the
radio listens about half the time and sends nothing. Active scanning sends a request to every
device it hears on top. So:

- **Passive scanning is the one to use** (part 3): it is all BTHome sensors need, and the card sends
  nothing for Bluetooth.
- **Wi-Fi on 5 GHz** keeps the server's network off the band that Bluetooth listens on;
  `cave-bluetooth` shows the band. On 2.4 GHz expect the Wi-Fi to share its air time with the
  listening.
- How much the server's Wi-Fi loses on this laptop is **not confirmed** without trying it. So
  measure it.

**The check**, on the server, before part 3 and again a day after, with the sensors in place:

```sh
cave-bluetooth                       # the Wi-Fi's band
iw dev wlp2s0 link                   # signal and bit rate (use the interface cave-bluetooth names)
ping -c 300 fritz.box                # five minutes to the FRITZ!Box: loss, average and maximum
```

Compare the two days: packet loss, the average and maximum time of `ping`, the bit rate. Note also
whether Home Assistant's pages and the phone app feel slower. A loss that was 0 % and is not
anymore, or times that doubled, is a cost: take a way back. The
[checklist](hardware-acceptance.md#8-bluetooth-room-sensors) has the lines to write it down.

**The ways back**, from the smallest:

1. **Passive scanning**, if it is not set yet (part 3).
2. **The Wi-Fi on 5 GHz**, if the FRITZ!Box and the place of the laptop allow it: in the box's Wi-Fi
   settings, which this guide does not describe.
3. **Switch the laptop's Bluetooth off**: the radio, BlueZ, and provisioning's drop-in, so that
   provisioning leaves Bluetooth alone again:

   ```console
   sudo rfkill block bluetooth
   sudo systemctl disable --now bluetooth.service
   sudo rm /etc/systemd/system/bluetooth.service.d/cave-passive-scanning.conf
   sudo systemctl daemon-reload
   ```

   `rfkill` switches the radio off at once and keeps it so after a reboot. While the drop-in is
   there, every run of provisioning enables and starts `bluetooth.service` again, with or without
   `--bluetooth` (part 2); without it, a run without `--bluetooth` leaves Bluetooth alone.
   Take Home Assistant's access away too: `cd /opt/cave && sudo -u cave rm compose.override.yaml &&
   sudo -u cave ./cave up` (only if the override is the link of part 3). The sensors' entities then
   become unavailable, and the rooms fall back to their thermostats. To use Bluetooth again: `sudo
   rfkill unblock bluetooth` and provisioning with `--bluetooth`.
4. **An ESP32 as a Bluetooth proxy**, next part, and then 3.

## 8. An ESP32 as a Bluetooth proxy instead

ESPHome's Bluetooth proxy is an ESP32 board that listens for Bluetooth where it is placed and passes
what it hears to Home Assistant over the network [ESPH; HA-CONN]. Home Assistant's own pages
recommend a proxy over an adapter connected to the server [HA-CONN]. For this home it moves the
listening off the laptop's Wi-Fi card, and the sensors can be farther from the server.

- **The board:** one with Ethernet, so that the ESP32's own radio is not busy with Wi-Fi, and with
  an external antenna; ESPHome names the Olimex ESP32-PoE-ISO-EA [ESPH], and Home Assistant's team
  uses it [HA-CONN]. Installed from ESPHome's website its Wi-Fi is off and it needs the cable
  [ESPH-PROJ]. Other boards are listed there; "Generic ESP32" means a plain ESP32, not an ESP32-C3
  [ESPH-PROJ]. Prices are not researched here.
- **Installing:** on ESPHome's page of ready-made Bluetooth proxies, with the board on a USB cable,
  in Chrome, Edge or Firefox (it uses WebSerial) [ESPH-PROJ].
- **In Home Assistant:** the ESPHome integration finds the board on the network and lists it under
  **Discovered** [HA-ESPH]; add it. It then appears with the Bluetooth adapters [HA-BT], and the
  BTHome sensors it hears arrive through it, with no change to the sensors or to `heating.yaml`
  [ESPH]. Set its **Bluetooth scanning mode** to passive in the ESPHome entry's
  **Configure** [HA-ESPH]; passive scanning "is sufficient for ongoing operation" [ESPH].
- **The server** then needs neither BlueZ nor the access of part 3: switch both off as in part 7,
  way 3. A proxy reaches Home Assistant over the network, so the container gets no right for it.

pvvx disagrees with ESP32 boards: his README says they drain BLE devices' batteries "when
connected" and that ESPHome "misses a lot of advertising packets" [PVVX, Warnings]. A passive
proxy does not connect to the sensors; whether it misses enough readings to matter is **not
confirmed**, and the checklist has a line for it if you use one.

## A sensor without flashing: the Govee H5104

The GoveeLife H5104 is a thermometer and hygrometer with a display that Home Assistant's own
"Govee Bluetooth" integration reads as it comes: no flashing, no app. The integration decodes the
H5104's temperature, humidity and battery from what it broadcasts [GOVEE-BLE], and declares every
Govee device it knows not connectable [GOVEE-HA], so the passive scanning of
[part 3](#3-bluetooth-for-home-assistant) is all it needs. This home's five H5104 were set up this
way on 12 December 2026, with passive scanning, and what this part says beyond the two sources was
seen there. It cost about €11 a sensor in a pack of three (Amazon, 11 December 2026).

1. **Parts 2 and 3 first**: Bluetooth on the server, and Home Assistant's Bluetooth integration in
   passive mode.
2. **Pull the battery tab.** Nothing else is needed on the device: it has no button to press for
   this and is not set up in Govee's app.
3. **Add it in Home Assistant**: **Settings**, **Devices & services**, **Discovered**, the
   "Govee Bluetooth" device named `H5104` and four characters of its address, **Add**; or **Add
   integration**, **Govee Bluetooth**, and choose it. Unpack the sensors one at a time, so that
   only one new device is listed and you know which room it is for.
4. **Rename the device** to the room, for example `Wohnzimmer Klima`, and let Home Assistant rename
   its entities with it: `sensor.wohnzimmer_klima_temperature`, `sensor.wohnzimmer_klima_humidity`
   and `sensor.wohnzimmer_klima_battery`. A fourth, the signal strength, is disabled.
5. **Wait until the humidity has settled** before part 5. Straight out of the pack the sensors here
   showed 88 to 93 % for some minutes, which in a room the mould guard does not cover would raise
   "High humidity" (the mould guard itself warns only after two hours at its level `high`);
   within a quarter of an hour they read as the rooms are.
6. **Place it** as part 4 says, and enter it in `heating.yaml` as part 5 does.

The sensors here send a new reading every few seconds, in tenths of a degree and of a percent.
**Not confirmed:** how long the batteries last, and the accuracy against a reference; both are
lines of [point 8.3](hardware-acceptance.md#83-home-assistant-and-the-sensors) of the checklist.

## A window contact: the Shelly BLU Door/Window

The window reminder (concept section 5.10,
[cave_heating's README](../custom_components/cave_heating/README.md#the-window-open-reminder))
reads a window contact. The Shelly BLU Door/Window (model SBDW-002C [SHELLY-DW]) is one that
Home Assistant receives over the same Bluetooth as the room sensors: parts 2 and 3 above first.
It sends whether the window is open (1 open, 0 closed), the rotation from the closed position,
the illuminance, the battery in percent and its button, as BTHome [SHELLY-DW].

1. **Set it up in Shelly's app** before you add it to Home Assistant, with the contact beside you:
   - **Beacon mode on.** With it the contact also sends its last state periodically, not only
     when it changes [SHELLY-DW, SHELLY-BLU]. Home Assistant shows a Bluetooth device that sends
     nothing for longer than its usual interval as unavailable, unless the device marks itself as
     sending only on changes [HA-CODE, BTHOME-CODE]; so with beacon mode on, a contact whose
     battery is flat or that is out of range shows as unavailable instead of keeping its last
     state. How often it sends, and whether it marks itself so, Shelly does not say: **not
     confirmed**, [point 8.7](hardware-acceptance.md#87-the-window-contact-shelly-blu-doorwindow)
     of the checklist.
   - **Encryption**, if you want it: Shelly's apps set it up, with a key of 16 bytes
     [SHELLY-BLU], which Home Assistant asks for as 32 hexadecimal characters when you add the
     contact [BTHOME-CODE]. Write the key down where you keep your other keys, never in the
     repository. Whether it is on when new Shelly does not say (**not confirmed**).
   - Which of Shelly's apps shows these settings, and under which labels, is **not confirmed**:
     Shelly names "the Shelly mobile applications", the Shelly BLE Debug app and the Shelly Smart
     Control app [SHELLY-BLU].
2. **Add it in Home Assistant**, as a room sensor (part 4): **Settings**, **Devices & services**,
   **Discovered**, the BTHome device "Shelly BLU Door/Window" followed by four characters of its
   address [BTHOME-CODE], **Add**.
3. **Rename the device** to the room and `Fenster`, for example `Bad Fenster`, and let Home
   Assistant rename its entities with it. The window's entity is then
   `binary_sensor.bad_fenster_window`, of the device class `window` and `on` while the window is
   open [BTHOME-CODE]; beside it a rotation sensor in °, a battery sensor in percent and an
   illuminance sensor in lux. The battery sensor gives the notification package's **Low battery**
   at 20 %.
4. **Enter it in `heating.yaml`**: in a room with a thermostat under the room's `windows:`, in a
   room without one under `other_rooms` of `window_reminder:`, as
   [pairing.md](pairing.md#the-window-reminder-a-bluetooth-contact-and-a-room-without-a-thermostat)
   shows, then `./cave apply`.

**The rotation is not used.** The reminder is the same for a tilted window and one turned wide
open, and what the rotation reads for each is not confirmed (point 8.7). Disable the rotation and
illuminance entities (their settings, **Enabled** off) if you do not need them.

### A room sensor instead of a contact: the guess

A room sensor with humidity can stand in for a contact for a window **left open**: with
`guess: true` in `window_reminder:` (concept section 5.10, W13 to W20;
[cave_heating's README](../custom_components/cave_heating/README.md#the-window-guessed-from-the-room-sensor)),
a room with a `temperature_sensor` and a `humidity_sensor` and no contact, a heated room or one of
`watched_rooms`, gets one notification, "Window may be open", when its dew point falls as it does
with a window open in the cold half of the year, removed when it turns up again. A sensor costs
about half of a contact and already gives the room its temperature, its humidity and the mould
guard. In the owner's 18 recorded airings every window left open 50 minutes or more was guessed
([the review of the recordings](reviews/window-guess-recordings.md)).

A contact is still the better choice:

- **For short airings.** Two wide-open airings of 6 and 8 minutes and a window tilted for 25
  minutes began no guess: a person in the room, or the radiator heating against the window, kept
  the dew point up. A contact sees every opening, and its reminders repeat (W3).
- **Beside a door to a cold room or a stairwell**, which dries a room as a window does: the guess
  takes it for a window. So does a shower's moisture leaving through an open door.
- **For a room without a window**, such as a hallway, whose air follows the rest of the flat:
  leave it out with `window_reminder: false` in its entry.
- **In mild, damp weather**, when the outdoor air holds nearly as much water as the room's; from
  `colder_than` (15 °C) on nothing is sent anyway.

A room with a contact is never guessed for: the contact wins, also while it is unavailable.

## The lamps' remote: the Shelly BLU RC Button 4 ZB

The lamps ([lamps.md](lamps.md)) can also be switched with a four-button remote, the Shelly BLU
RC Button 4 ZB (SBBT-104CUS) [SHELLY-RC4], for example by a second person in the household. Home
Assistant receives it over the same Bluetooth as the room sensors: parts 2 and 3 above first. It
is optional: a `cave/lamps.yaml` without the key `remote` has nothing of it. Why the system
behaves as it does is in [concept section 18](concept.md#18-lamps-and-the-remote), rules B4 to
B8 in [18.3](concept.md#183-rules).

**What the remote does, and what it does not.**

- **A press does only what the file maps** (B4): toggle one lamp of `cave/lamps.yaml`. A button
  can do nothing else: no garage door, no home mode, and no cooling or heating as long as each
  lamp's `entity` is a lamp's plug. Buttons and kinds of press that the file leaves out do
  nothing.
- **One press, one toggle, when it is made** (B5). The remote repeats each press for 1.5 seconds
  [SHELLY-RC4]; Home Assistant takes it once [BTHOME-RC]. Nothing acts later: not a restart of
  Home Assistant, not a reload, not a press heard before the restart. Two presses one after the
  other both act, the second from the state the first left.
- **A lamp whose plug is unavailable is not switched** (B1); the automation's trace says so.
- **It is encrypted** (B6), with a key you set once. Without the key nobody can make up a press;
  one recorded from the air can be played again only after a restart of Home Assistant, until the
  remote's next own packet (concept 18.3, B6). Either way a press can only do what B4 allows:
  toggle a lamp.
- **The presses are presence data** (B8): when a button was pressed tells when someone was home.
  They stay on the server, in Home Assistant's recorder and logbook like every other state, in the
  automations' traces and in the backups ([concept section 10](concept.md#10-security-and-privacy)).

**Sources** are in square brackets as above. Shelly's pages for this model name its objects and
how to pair it, but not every label of its app. What the owner saw on a real remote is marked
"seen on the owner's device, 17 December 2026"; what is still open is **not confirmed**, and
[point 12](hardware-acceptance.md#12-the-lamps-remote) of the checklist has a line for it.

1. **Pair it in Shelly's app** (Shelly Smart Control), with the remote beside you. The app needs a
   Shelly account (seen on the owner's device, 17 December 2026). Press any button **four times**
   in a row to start its Bluetooth pairing; **five** presses start its Zigbee pairing instead,
   which this home does not use [SHELLY-RC4-KB]. Note the firmware the app shows. The owner's
   remote came with 1.2.13 (firmware ID 260310/v1.2.13) and sent BTHome with it (seen on the
   owner's device, 17 December 2026). A Home Assistant forum thread, not a Shelly document, has
   BTHome come to this model with firmware 1.7.4; that does not fit this firmware's numbering.
   Home Assistant does not show the firmware: the device's version there reads "BTHome BLE v2
   (encrypted)" (tested, [devices.md](devices.md#shelly-blu-rc-button-4-zb-remote)).
2. **Switch the encryption on once**, in the same app [SHELLY-BLU, SHELLY-RC4-KB]: the device's
   **Security**, **Enable secure Bluetooth connection**. The app asks for a **6-digit pass code**;
   then **Encrypt**. From then on the remote's advertisements carry BTHome's encryption flag (seen
   on the owner's device, 17 December 2026). Keep the pass code in your password manager: it is
   not the key.
3. **Read the key.** Shelly's app does not show it. Shelly's separate app **Shelly BLE Debug**
   (seen on Android; whether there is one for the iPhone is **not confirmed**) connects to the
   remote and shows what it holds as JSON under **Device found**; the key is `encryptionKey`, 32
   hexadecimal characters, the 16 bytes Home Assistant asks for [BTHOME-RC]. The same dump showed
   `"encrypted": false` among its settings although the encryption was on: do not rely on that
   field (seen on the owner's device, 17 December 2026). Copy the key into your password manager.
   It never goes into the repository, an issue or a chat.
4. **Add it in Home Assistant**: **Settings**, **Devices & services**, **Discovered**. The remote
   is the BTHome device **BTHome sensor** followed by the last four hexadecimal digits of its
   address, `BTHome sensor XXXX` (seen on the owner's device, 17 December 2026; the tests'
   simulated remote advertises no name and is `BTHome sensor 53B4` too). **Add**. Home
   Assistant sees that its data is encrypted and asks for the **Bindkey**: paste the key. A wrong
   key is refused with "The provided bindkey did not work" [BTHOME-RC]; the owner's key was taken.
   Home Assistant keeps the key in its BTHome entry, and so in every backup.
5. **Press each button once.** Home Assistant makes a button's event entity only when it hears
   that button for the first time, and that first press does nothing [BTHOME-RC]: the system
   lets no press act that made its entity (concept 18.3, B5). The device's page then lists
   `event.bthome_sensor_xxxx_button_1` to `_button_4` and the battery,
   `sensor.bthome_sensor_xxxx_battery`. A button whose entity is still missing needs another press
   (on the owner's remote, button 3 did; seen on the owner's device, 17 December 2026).
6. **Rename the remote**, before the mapping: on the device's page, the pencil, a name such as
   `Fernbedienung` (or `Remote`), and accept when Home Assistant offers to rename the entity IDs
   too. They become `event.fernbedienung_button_1` to `_button_4` and
   `sensor.fernbedienung_battery`, which the file and the automations' ids then carry instead of
   an address. Rename nothing after you have written the mapping: the file names the entity IDs.
7. **Write the mapping** into `cave/lamps.yaml`, under the lamps, with the entity IDs Home
   Assistant shows. Button 1 for the living room lamp and button 2 for the winter garden lamp, each
   at a single press:

   ```yaml
   version: 1
   lamps:
     - id: living_room_lamp
       name: Living room lamp
       entity: switch.wohnzimmer_lampe
       room: living_room
     - id: winter_garden_lamp
       name: Winter garden lamp
       entity: switch.wintergarten_lampe
   remote:
     - event: event.fernbedienung_button_1
       press: press
       lamp: living_room_lamp
     - event: event.fernbedienung_button_2
       press: press
       lamp: winter_garden_lamp
   ```

   | Key | Meaning |
   |---|---|
   | `event` | A button's event entity (domain `event`) |
   | `press` | The kind of press: `press`, `double_press`, `triple_press`, `long_press`, `long_double_press`, `long_triple_press` or `hold_press`. `hold_release` is refused: BTHome knows it, but this remote does not send it |
   | `lamp` | The `id` of a lamp of the same file, which the press toggles |

   A button and kind may appear once. Any other key of a mapping, an action or a service for
   instance, is refused: a button toggles a lamp and nothing else (B4). Then:

   ```sh
   cd /opt/cave
   sudo -u cave ./cave apply
   ```

   `apply` validates the file as for the lamps ([lamps.md](lamps.md#4-describe-the-lamps-and-apply))
   and names each error by its mapping and field, for example:

   ```text
   Remote[1], field "press": "hold_release" is never sent: BTHome lists it, but the Shelly BLU RC Button 4 does not send it; use one of: press, double_press, triple_press, long_press, long_double_press, long_triple_press, hold_press.
   ```

   A valid file ends its line with the remote, then the automations are written and reloaded:

   ```text
   /var/lib/cave/homeassistant/cave/lamps.yaml is valid: version 1, 2 lamps (living_room_lamp, winter_garden_lamp), 2 switched off when the home is away. The remote: 2 buttons and kinds of press mapped.
   ```

8. **Try each button** from where it will be used: each mapped one toggles its lamp once, the
   others do nothing (checklist, point 12).

**The automations.** Each mapping is an automation in
`/var/lib/cave/homeassistant/cave/.automations/lamps.yaml`, after rule B3's, read-only in Home
Assistant: "Cave: remote Button 1, press: toggle Living room lamp", with the id
`cave_remote_press_fernbedienung_button_1` (concept 18.4). Its trace shows each press: a run
that toggled the lamp, or one stopped by a condition, "Not the press that created the button's
entity" or "Living room lamp: its plug is available". Before it acts on the next press it waits up
to 5 seconds for the plug to report the lamp's new state, so a second press right after the first
switches the lamp back.

**On the dashboard.** Under the lamps' tiles in the start view, a card **Remote** says what each
button does, "Button 1: Living room lamp", so that whoever uses the remote and you read the same
(B7). A kind other than a single press is named, "Button 2, long press: …".

**The battery** is a CR2032 [SHELLY-RC4-KB]. Its sensor is in the maintenance view like every
battery, and **Low battery** warns at 20 %; the owner's new remote showed 100 % (seen on the
owner's device, 17 December 2026). "Device unavailable" never names the remote: its
buttons' entities never become unavailable, so only the battery falling tells of a remote that is
gone (concept 18.4). Whether the remote marks its advertisements as sent only on a press (the
sleepy flag) Shelly does not say (**not confirmed**, checklist); with the flag, Home Assistant never
shows its battery as unavailable either.

**If the key is lost or changed** (B6). Lost from your password manager: Home Assistant and the
backups still hold it. A new key on the remote (read it as in step 3): Home Assistant cannot read
the remote any more and asks for the key by itself (a re-authentication of the BTHome entry under
**Settings**, **Devices & services**); enter the new one there. The entry, its event entities and the mapping
stay as they were.

**"Encryption disabled on …"** is BTHome's repair when an unencrypted advertisement comes from the
remote's address [BTHOME-RC]: either the encryption was switched off in Shelly's app, or someone
imitates the remote. Its presses are ignored meanwhile. Do **not** press **Submit** in it unless
you switched the encryption off yourself: that removes the key from Home Assistant. Set the
encryption on again in the app instead; the repair goes with the next encrypted press. Whether
**Encrypt** keeps the old key or makes a new one is **not confirmed**: the app sets a pass code and
makes the key itself, without showing it. If it is a new one, Home Assistant asks for it (the
re-authentication above): read it with Shelly BLE Debug as in step 3 and enter it there.

A third cause is possible: a Shelly device that sends a plain advertisement now and then although
its encryption is on. That is reported for a Shelly BLU H&T ZB with firmware 1.2.12, and Shelly's
support answered there that it is meant for the device to be found [BTHOME-448]. Whether this
remote does it is **not confirmed**: the owner's has not shown the repair so far. If the repair
comes back by itself while the encryption is on, it may be this: still do not press **Submit**,
and open an issue with what you saw, without the remote's address.

**Taking it out**: remove `remote` from `cave/lamps.yaml` and `./cave apply`; the remote's
automations and the card go. Then delete the BTHome device in Home Assistant, if you want.

## What is tested, and what only your devices can show

Tested in the pipeline, without a radio:

- that provisioning installs nothing of Bluetooth without `--bluetooth`, with an adapter or without;
  that with it, it installs BlueZ, the drop-in, enables and starts the service, and a second run
  does nothing; that a later run without the option keeps it and puts a changed drop-in back,
  leaves it alone once the drop-in is removed as in part 7, and leaves a masked service masked (also
  one masked until the next boot); its
  dry run (`tests/ops/test_bluetooth.py`, and the pipeline's dry run on Ubuntu);
- what `cave-bluetooth` reports for an adapter, rfkill, BlueZ, passive scanning, the container and
  the Wi-Fi band, on a fake `/sys/class`;
- that `compose.bluetooth.yaml` holds exactly the D-Bus mount and the two capabilities, and that
  `compose.yaml` holds none of them;
- in the server rehearsal, on a real Debian 13 without an adapter: BlueZ installed by
  `--bluetooth`, `bluetoothd` taking `--experimental`, the drop-in loaded, the service enabled and
  not failed, a later run up to date; and Home Assistant's container from `compose.yaml` alone
  without D-Bus, `NET_ADMIN` and `NET_RAW`, and with `compose.bluetooth.yaml` reaching the server's system bus
  and BlueZ on it, still without the capability to create device nodes.

The remote is tested through Home Assistant's real Bluetooth and BTHome integrations with a
simulated remote whose advertisements are built byte for byte as BTHome describes them, encrypted
with a key made for each test, and handed to Home Assistant in-process: its entities, each button
and kind, the battery, repeated packets, encryption and a plain advertisement, and what the
mapped buttons do to the lamps ([devices.md](devices.md#shelly-blu-rc-button-4-zb-remote)).

The window reminder is tested with a stand-in for the window contact, a binary sensor of the class
`window` that the tests set to `on`, `off` and unavailable (`tests/fritz_home/test_window_reminder.py`).
The guess is tested with stand-ins for a room sensor's temperature and humidity
(`tests/fritz_home/test_window_guess.py`) and with the owner's recorded airings
(`tests/cave_heating/test_window_guess_recordings.py`).

Not tested, because no runner has Bluetooth: an adapter, BlueZ scanning, Home Assistant receiving a
sensor, a contact or the real remote from the air, the firmware, Shelly's app, the flasher, the FRITZ!Box offset and the Wi-Fi. They are section 8 of the
[hardware acceptance checklist](hardware-acceptance.md#8-bluetooth-room-sensors), and for the remote
[section 12](hardware-acceptance.md#12-the-lamps-remote).

## Sources

Read for this guide on 5 December 2026, those of the window contact on 6 December 2026, those of the Govee H5104 on 13 December 2026, those of the remote on 16 December 2026, BTHOME-448 on 17 December 2026, with what was seen on the owner's remote that day.

| Tag | Document | What was read |
|---|---|---|
| PVVX | pvvx, [ATC_MiThermometer, README](https://github.com/pvvx/ATC_MiThermometer) (last changed 23 November 2026) | Warning, Key features, Supported models, Warnings, HW versions LYWSD03MMC, Flashing or Updating the Firmware (OTA), Average power consumption |
| PVVX-602 | [Issue 602](https://github.com/pvvx/ATC_MiThermometer/issues/602), firmware 2.1.1_0159 | The steps with Mi Home and the keys |
| PVVX-664 | [Issue 664](https://github.com/pvvx/ATC_MiThermometer/issues/664), the B1.6 of 2025, and [pvvx's comment on its current](https://github.com/pvvx/ATC_MiThermometer/issues/664#issuecomment-3092344109) | The 2025 units, about six months on Xiaomi's firmware |
| PVVX-REL | [Releases](https://github.com/pvvx/ATC_MiThermometer/releases) and the flasher's [firmware.json](https://github.com/pvvx/ATC_MiThermometer/blob/master/firmware.json) | v5.7 (21 March 2026) the newest release; the flasher serves `ATC_v59.bin` |
| PVVX-SRC | [src/app.h and src/app.c](https://github.com/pvvx/ATC_MiThermometer/tree/master/src), `src/bthome_beacon.h` | BTHome the default advertising type, 2.5 s advertising and 10 s measurement for the LYWSD03MMC, what a BTHome packet carries, encryption not set in the defaults |
| TMF | pvvx, [TelinkMiFlasher](https://pvvx.github.io/ATC_MiThermometer/TelinkMiFlasher.html), "Telink Flasher v14.4" | Its buttons, fields and tooltips |
| MI | Xiaomi, [Mi Temperature and Humidity Monitor 2, specifications](https://www.mi.com/de/product/mi-temperature-and-humidity-monitor-2/specs/) | Model LYWSD03MMC, CR2032, Bluetooth 4.2 BLE |
| WBT | Web Bluetooth Community Group, [implementation status](https://github.com/WebBluetoothCG/web-bluetooth/blob/main/implementation-status.md) | Chrome, Edge, Firefox, Safari, iOS |
| HA-BT | Home Assistant, [Bluetooth integration](https://www.home-assistant.io/integrations/bluetooth/) | Requirements for Linux systems, Additional details for Container, Configuration options, Troubleshooting |
| HA-CONN | Home Assistant, [About Bluetooth](https://www.home-assistant.io/connectivity/bluetooth/) | Scanning modes, the BlueZ requirement for passive scanning, Bluetooth proxies |
| HA-BTHOME | Home Assistant, [BTHome](https://www.home-assistant.io/integrations/bthome/) | Discovery, the bindkey |
| HA-XIAOMI | Home Assistant, [Xiaomi BLE](https://www.home-assistant.io/integrations/xiaomi_ble/) | The Telink flasher, Mi Home after the activation |
| HA-ESPH | Home Assistant, [ESPHome](https://www.home-assistant.io/integrations/esphome/) | Discovery, the Bluetooth scanning mode in the options |
| HA-CODE | Home Assistant 2026.11.3 and habluetooth 7.1.2, in this repository's locked environment then; read again at the pinned 2026.12.2 with habluetooth 7.2.1, unchanged in what is cited, also at the pinned 2026.12.4 | `components/bluetooth`: the scanning mode and its labels, Auto turned Active without passive support, the repair for missing permissions, the setup flow; `habluetooth/manager.py`: the error without `NET_ADMIN`/`NET_RAW`; `habluetooth/const.py`: 15 minutes before an unheard device is unavailable; `components/bthome/manifest.json`: not connectable; `components/bluetooth/passive_update_processor.py`: an entity is written when its value changed |
| BLUEZ | BlueZ 5.82, [src/adapter.c](https://github.com/bluez/bluez/blob/5.82/src/adapter.c), [src/main.conf](https://github.com/bluez/bluez/blob/5.82/src/main.conf), [src/bluetooth.service.in](https://github.com/bluez/bluez/blob/5.82/src/bluetooth.service.in) | The advertisement monitor only with the experimental interfaces; `Experimental` and `--experimental`; `ConditionPathIsDirectory=/sys/class/bluetooth` |
| DEB | Debian, [bluez in trixie](https://packages.debian.org/trixie/bluez) and its [file list](https://packages.debian.org/trixie/amd64/bluez/filelist) | Version 5.82-1.1, `/usr/libexec/bluetooth/bluetoothd` |
| LINUX | Linux 6.12, [net/bluetooth/hci_sync.c](https://github.com/torvalds/linux/blob/v6.12/net/bluetooth/hci_sync.c) and [include/net/bluetooth/hci_core.h](https://github.com/torvalds/linux/blob/v6.12/include/net/bluetooth/hci_core.h) | The scan window and interval while an advertisement monitor runs: 30 and 60 ms |
| DOCKER | Docker, [Running containers, Runtime privilege and Linux capabilities](https://docs.docker.com/engine/containers/run/) | The default capabilities: `NET_RAW` and `MKNOD` in, `NET_ADMIN` not |
| ARK | Intel, [Dual Band Wireless-AC 3165, specifications](https://www.intel.com/content/www/us/en/products/sku/89450/intel-dual-band-wirelessac-3165/specifications.html) | Antenna 1x1, bands 2.4 and 5 GHz, Bluetooth 4.2, discontinued |
| INTEL-FAQ | Intel, [Frequently Asked Questions about Bluetooth Technology](https://www.intel.com/content/www/us/en/support/articles/000005821/wireless/legacy-intel-wireless-products.html) (reviewed 14 February 2025) | Bluetooth and Wi-Fi at once; 5 GHz recommended |
| INTEL-COMM | Intel Communities, [How many antennas for 3165?](https://community.intel.com/t5/Wireless/How-many-antennas-for-3165/td-p/607721) (3 September 2018, an Intel employee; a forum answer, not a datasheet) | Main antenna Wi-Fi, auxiliary Wi-Fi and Bluetooth |
| ESPH | ESPHome, [Bluetooth Proxy](https://esphome.io/components/bluetooth_proxy/) | What it does, passive and active, the recommended board |
| ESPH-PROJ | ESPHome, [ready-made projects: Bluetooth proxy](https://esphome.io/projects/?type=bluetooth) | The boards, installing in the browser, the Olimex without Wi-Fi |
| GOVEE-HA | Home Assistant 2026.12.4, `components/govee_ble/manifest.json`, in this repository's locked environment | The requirement `govee-ble==1.4.0`; every Bluetooth matcher `connectable: false` |
| GOVEE-BLE | `govee-ble` 1.4.0 from PyPI, `parser.py` | The H5104 recognised by its advertised name, and its temperature, humidity and battery decoded from the advertisement |
| SHELLY-DW | Shelly, [BLU Door/Window](https://shelly-api-docs.shelly.cloud/docs-ble/Devices/BLU/dw) | The short name SBDW-002C, the objects window, rotation, illuminance, battery and button, beacon mode "with the last status" and no interval |
| SHELLY-BLU | Shelly, [BLU devices, common features](https://shelly-api-docs.shelly.cloud/docs-ble/common) | Beacon mode, encryption through "the Shelly mobile applications", the 16-byte AES CCM key, the apps named |
| BTHOME-CODE | Home Assistant's BTHome integration at 2026.11.3 (`binary_sensor.py`, `sensor.py`, `config_flow.py`; unchanged at the pinned 2026.12.4 in what is cited, where `sensor.py` differs only in restoring a timestamp), `bthome-ble` 3.25.0 (`parser.py`, `const.py`) and `habluetooth` 7.1.2 (7.2.1 at 2026.12.4), in this repository's locked environment and the published wheel, as concept section 5.10 cites them | The name SBDW-002C as "Shelly BLU Door/Window" and the device's name, the window as a binary sensor of the class `window`, the rotation, battery and illuminance sensors, the 32-character key in the form, the sleepy flag and when a device is shown unavailable |
| SHELLY-RC4 | Shelly, [BLU RC Button 4 ZB](https://shelly-api-docs.shelly.cloud/docs-ble/Devices/BLU_ZB/button4_ZB/) | The short name SBBT-104CUS, the objects of the beacon (battery, device type, firmware) and of a press (0x3A per button), the kinds of press, a press sent for 1500 ms, the beacon every 15 minutes or 12 seconds in beacon mode |
| SHELLY-RC4-KB | Shelly, [knowledge base, Shelly BLU RC Button 4 ZB](https://kb.shelly.cloud/knowledge-base/shelly-blu-rc-button-4-zb) | CR2032, four presses for Bluetooth and five for Zigbee pairing, encryption |
| BTHOME-448 | `bthome-ble`, [issue 448](https://github.com/Bluetooth-Devices/bthome-ble/issues/448), opened 6 December 2026, open when read | A Shelly BLU H&T ZB (SBHT-203C) with firmware 1.2.12 sending a plain BTHome advertisement periodically with the encryption on, the downgrade warning in Home Assistant, Shelly support's answer that it serves discovery |
| BTHOME-RC | Home Assistant's BTHome integration at the pinned 2026.12.4 (`__init__.py`, `event.py`, `config_flow.py`, `strings.json`) and `bthome-ble` 3.25.0 (`parser.py`, `event.py`), in this repository's locked environment | A button's event entity made at its first press, the kinds of press, a packet id seen again and an encrypted packet heard again dropped, the counter, the bindkey form and its error, the repair "Encryption disabled on …" and its fix that removes the key, the re-authentication, the device's version |
| AVM-3422 | AVM, knowledge base article 3422, [Am FRITZ!-Heizkörperregler gemessene Temperatur anpassen](https://fritz.com/apps/knowledge-base/FRITZ-DECT-301/3422_Am-FRITZ-Heizkorperregler-gemessene-Temperatur-anpassen?market=de-de) | The manual offset and its labels, two days of heating first, the automatic offset from a FRITZ!Smart Control 440 |
