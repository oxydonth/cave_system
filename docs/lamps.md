# Lamps on Shelly plugs

This guide takes a Shelly Plug M Gen3 from its box to a lamp that the system switches: from the
dashboard and the phone app, off when nobody is home, and, if you ask for it, on at dusk while
someone is home and off at a set time. It is optional: a home without
`cave/lamps.yaml` has nothing of the lamps, no tile and no automation. Why the system behaves as
it does is in [concept section 18](concept.md#18-lamps-and-the-remote), the rules B1 to B16 are in
[18.3](concept.md#183-rules), and the file and the automations made from it are in
[18.4](concept.md#184-configuration-and-where-the-behaviour-lives).

**What the system does, and what it does not.**

- **A lamp is its plug** (B1). The system keeps nothing of its own about a lamp: it switches the
  plug from the state Home Assistant has of it, and a plug that is unavailable is not switched.
  You switch a lamp on the dashboard, in the phone app, which shows the same dashboard, or with
  the plug's own button. The system itself switches a lamp **on** only under B9, and only a lamp
  whose entry in the file has `dusk`; during a holiday, one with `lived_in` (part 8); and, if you
  set it up in `tv.yaml`, one lamp it switched off itself for a film
  ([A lamp follows the film](tv.md#5-a-lamp-follows-the-film)).
- **The plug does nothing of its own, and restores its last state** (B2). No schedule, timer,
  script or action on the plug; its cloud, its access point and its control over Bluetooth off;
  a password. After a power cut the lamp is as it was before. Home Assistant shows none of these
  settings, so part 2 sets them on the plug's own page and tries "restore last" on the table.
  One script is allowed on one plug, since it switches nothing: the one that tells you
  [when the server is silent](server-silent.md).
- **All lamps off when nobody is home** (B3). When the home becomes away, every lamp that is on is
  switched off, once; while the home stays away, a lamp whose plug comes back and is on is
  switched off too. Coming home switches nothing on under this rule. A lamp with
  `off_when_away: false` in the file, or in a room with `follows_away: false` in `heating.yaml`,
  is left alone. Part 5 says exactly when the rule acts.
- **A lamp on at dusk while someone is home, off at a set time** (B9), only for a lamp with
  `dusk` in the file: it goes on at sunset plus the minutes you give while someone is home, or
  when someone comes home later in the evening, and off at the time you give. A hand change in
  between holds. Part 6 says exactly when it acts.
- **Nothing in a cloud.** Home Assistant talks to the plug on the home network, without Shelly's
  cloud [HA-SHELLY], and part 2 switches the plug's cloud off.
- **Switching a lamp is presence data** (B8). When a lamp goes on and off tells when someone is
  home, and B3 and B9 make the lamps follow the home's presence. All of it stays on the server, as every
  reading does: in Home Assistant's recorder and logbook, in the automations' traces and in the
  backups ([concept section 10](concept.md#10-security-and-privacy)). Nothing of it goes into the
  repository: an issue about a lamp says what happened, never when.

**Sources.** Every statement about the plug and Home Assistant's Shelly integration names its
source in square brackets, for example [SG 5] for page 5 of Shelly's user and safety guide for this
plug; the list is at the [end](#sources). What no source settles is marked **not confirmed**: you
find it out on your plug, and the [checklist](hardware-acceptance.md#11-the-lamps) has a line for
it. What the owner found on two real plugs is marked "seen on the owner's device, 17 December
2026": what one firmware did then, not a promise of Shelly's. What the system does is sourced to
its rule in the concept.

**Shelly publishes no web interface guide for the Plug M Gen3.** Its knowledge base lists one for
its sibling, the Plug S Gen3, and none for this plug [KB-GEN3]. Part 2 therefore takes the names of
the menus from the Plug S Gen3's guide [SWI-S], and what each setting does from Shelly's API, which
lists the Plug M Gen3's components [API-PLUG]. Whether your plug's page has the same menus is
**not confirmed**: where it names or places an item differently, look for it by what the table
says it does, and write down where it was (checklist).

Do the parts in order. Nothing of the lamps acts before part 4: the system switches only a lamp
named in an applied `cave/lamps.yaml`.

## 1. What to have

| Item | Why | Source |
|---|---|---|
| A Shelly Plug M Gen3 (model S3PL-30110EU) per lamp | A plug with a Schuko socket that switches up to 13 A and measures power and energy, on 2.4 GHz Wi-Fi; it draws less than 1 W itself | [SG 4, 8, 9], [SKB] |
| A lamp with an ordinary mains plug | Shelly: "Do not plug direct-plug-in equipment (e.g., chargers, power adapters, plug-in transformers) into the Device." A lamp whose mains plug is itself a power adapter is not for this plug. LED lamps are among its loads ("LED light drivers") | [SG 3, 5] |
| A place for it | "For indoor use only", at −20 °C to 40 °C and 30 % to 70 % relative humidity, not "covered by cloths or furniture", and not plugged into another plug. A conservatory that gets hot in summer may be outside that range: measure it first | [SG 3, 8] |
| A socket on a protected circuit | Shelly wants the circuit protected by a circuit breaker "with a B or C tripping characteristic, max. 16 A rated current"; the label in your fuse box says which yours is | [SG 3] |
| A phone or laptop with Wi-Fi and a browser | For the plug's page, first through the plug's own network | [SG 6] |
| A password manager | For the plug's password | — |

## 2. Set the plug up on the table

Plug it into a socket next to you, without a lamp yet. "The LED indication starts flashing with a
blue light, indicating the Device is in Access point (AP) mode" [SG 6]. A plug that does not, for
example one that was set up before: unplug it, plug it in again, and within 60 seconds hold its
button for 5 seconds, which "Performs network reset, enables AP and Bluetooth" [SG 5].

**What the plug comes with.** Seen on the owner's two plugs, 17 December 2026, read from the plug's
configuration ([part 2.3](#23-the-same-settings-from-a-computer)): firmware 2.1.99; no device name;
the cloud **off**; control over Bluetooth **on**; Matter **on** and ready to be added to a Matter
controller; MQTT and the outbound WebSocket off, RPC over UDP empty; the access point **on and
open**; the action on power-on **off**, not "restore last"; auto on and auto off off; the button
switching the lamp (`momentary`, not detached); no schedules, scripts or webhooks. So part 2.1
changes at least the firmware, the name, Bluetooth, Matter, the access point, the action on
power-on and the password. A plug with another firmware may come otherwise: check every line.

**Do not add the plug to Home Assistant yet.** Home Assistant can find a Shelly by itself, on the
network [HA-SHELLY], and, while the plug's control over Bluetooth is on, over Bluetooth, which
offers "Provision Wi-Fi via Bluetooth" [HA-CF]. Leave such an entry, or choose **Ignore**: part 3
adds the plug once its settings are done, and Home Assistant shows none of them.

**Do not add the plug to Shelly's app** (Shelly Smart Control). It needs a Shelly account, and
adding a plug there switched the plug's cloud **on** and its control over Bluetooth **on** again
(seen on the owner's device, 17 December 2026). If you did, switch both off again (lines 7 and 8)
and do part 2.2 afterwards. The system needs nothing of the app.

### 2.1 The settings

In this order: the Wi-Fi and the fixed address first, then the firmware and the settings, the
password last. Each of the plug's settings can also be made from a computer on the home network
instead of the page ([part 2.3](#23-the-same-settings-from-a-computer)).

| # | Where | Set | Why | Source |
|---|---|---|---|---|
| 1 | Join the Wi-Fi network `ShellyPlugMG3-XXXXXXXXXXXX` with your phone or laptop, open `http://192.168.33.1` | | The plug's own page | [SG 6] |
| 2 | **Settings**, **Wi-Fi** | Wi-Fi 1: your home network and its password; it has to offer 2.4 GHz, the plug's only band. Wi-Fi 2: off. Once the plug has joined, the page shows a link with its new address above the Wi-Fi settings: note it | Home Assistant reaches the plug on the home network; Wi-Fi 2 is a fallback network the plug would use when the first fails | [SWI-S], [SG 9], [SKB], [API-WIFI] |
| 3 | In the FRITZ!Box | Give the plug a fixed address, as [install.md](install.md#2-give-the-server-a-fixed-address) does for the server; it is the device with the address of line 2. Then open the plug's page at that address, on your home network, for the lines below | Home Assistant reaches the plug at the address it was set up with | — |
| 4 | Once the plug answers at its home address: **Settings**, **Network settings**, **Access point and Range Extender** | "Enable access point" not ticked; range extender off. The access point is an **open** network by default, and it was on and open on the owner's plugs when they came. It may switch itself off once the plug has joined the home Wi-Fi (on one of the owner's two plugs it was off by then; seen on the owner's device, 17 December 2026): check it | Otherwise anyone nearby can join the plug's own network and reach its page | [SWI-S], [API-WIFI], [HA-CF] |
| 5 | **Settings**, **Device settings**, **Firmware** | Check for an update and install it; it needs the internet. **Then read the version again**: on the owner's first plug the first update only switched to the other firmware slot and restarted on the old version (2.1.99), and a second run installed the stable 2.2.0. The second plug got no update information: the check answered nothing (`{}`) and the update "No update info!", while Shelly's update server (`updates.shelly.cloud`) timed out from the home network; it was still on 2.1.99 (an empty answer to the check is also what the plug gives when it knows of no update [API-SHELLY]). Then try again later. Seen on the owner's device, 17 December 2026; a beta (2.2.2-beta1 then) is not needed | "To keep it updated and secure, update the Device through its web interface". The firmware comes before the settings: an update can change them, and line 14's setting exists only from 2.2.0 | [SG 6], [SWI-S], [API-SHELLY] |
| 6 | **Settings**, **Device settings**, **Device name** | The name the lamp's entities get, for example `Wohnzimmer Lampe`. It is `device.name` of the plug's Sys component [API-SYS]; the Plug S Gen3's guide lists the item but describes only what it shows, so where the Plug M Gen3's page sets it is **not confirmed** (from a computer: part 2.3). Give the output **no** name of its own | Home Assistant names the entities after the device's name: `Wintergarten Lampe` gave `switch.wintergarten_lampe` (seen on the owner's device, 17 December 2026). A name on the output is added to the entities' names | [API-SYS], [HA-SHELLY], [SWI-S] |
| 7 | **Settings**, **Connectivity**, **Cloud** | Off. It is on by default on the Plug S Gen3; it was off on the owner's plugs when they came, and adding a plug to Shelly's app switched it on | Home Assistant needs no cloud; Shelly's app and cloud are optional | [SWI-S], [SG 7], [HA-SHELLY], [API-CLOUD] |
| 8 | **Settings**, **Network settings**, **Bluetooth** | Off. It is on by default on the Plug S Gen3, and it was on on the owner's plugs. If your firmware offers only "RPC" there, switch that off: since firmware 2.0.0 only control over Bluetooth can be switched, and scanning starts by itself when something needs it | Rule B2: no control over Bluetooth | [SWI-S], [API-BLE] |
| 9 | A menu item **Matter**, if the page has one | "Enable" not ticked. It was **on** when the owner's plugs came, ready to be added to a Matter controller (seen on the owner's device, 17 December 2026); where the page switches it is **not confirmed** (from a computer: part 2.3) | Matter would be a second way to switch the lamp, past Home Assistant; scripts work only while it is off | [SKB], [SG 7], [API-PLUG], [API-MATTER] |
| 10 | **Settings**, **Connectivity**: **MQTT**, **Outbound Websocket**, **Local network messaging**, **RPC over UDP** | Off or empty. MQTT and the outbound WebSocket are off by default on the Plug S Gen3; on the owner's plugs MQTT and the outbound WebSocket were off and RPC over UDP empty when they came | Each is a way to give the plug a command past Home Assistant | [SWI-S] |
| 11 | **Actions**, **Schedules**, **Scripts**, **Components** | All empty; they were on the owner's plugs. Later one plug may get the script of [server-silent.md](server-silent.md) | Rule B2: nothing on the plug switches the lamp of its own | [SWI-S], [API-PLUG] |
| 12 | **Timers**, in the main menu | **Auto on** off, **Auto off** off; both were off on the owner's plugs | Auto off would switch the lamp off after a time; auto on would switch it on again after every off, also after the one of rule B3 | [SWI-S], [API-SW] |
| 13 | The output's settings, **Input/output settings**, **Action on power on** | **Restore last known state**: "When powered, the output's state will be as it was the last time the device was ON (before the power loss)." The owner's plugs came with **off** (`initial_state: off`; seen on the owner's device, 17 December 2026), so this line has to be changed | Rule B2: after a power cut the lamp is as it was | [SWI-S], [API-SW] (`initial_state: restore_last`) |
| 14 | The same settings: a **power-restore delay**, if the page offers one | Off. The API has it, off by default; it holds the output off for a while after a power cut. On the owner's plugs it was there from firmware 2.2.0, off with 60 seconds, and not there on 2.1.99 (seen on the owner's device, 17 December 2026); whether the page shows it is **not confirmed** | With it, a lamp that was on would come back off and go on only later. Rule B3 switches off a lamp whose plug comes back **on** while the home is away, and would miss that one | [API-SW] (`power_restore_delay_enable`) |
| 15 | The same settings: **Consumption type** | Leave it as it is, empty | Home Assistant then makes the lamp a `switch`. Set to lights it is a `light` instead, which `lamps.yaml` takes too; the file then names the light | [SWI-S], [HA-SHELLY] |
| 16 | The same settings: **Detach switch** | Not ticked, as on the owner's plugs when they came | The plug's button switches the lamp ("momentary"); detached, it would not. The system follows whatever the plug reports (B1) | [SWI-S], [API-PLUG] |
| 17 | Last: **Settings**, **Device settings**, **Authentication** | On, with a password from your password manager. The user name is always `admin` | Everything but the device's description (`/shelly`, `Shelly.GetDeviceInfo`) is then protected | [SWI-S], [API-AUTH] |

Leave the rest as it comes: the LEDs and their night mode, and the protections against overpower,
overcurrent and overvoltage [SWI-S]. A lamp draws far less than the plug's 3,000 W [SG 8].

**Hold the button only as this guide says.** Within 60 seconds of plugging the plug in, holding
its button for 5 seconds resets its network and switches its access point and Bluetooth on, and
holding it for 10 seconds "Performs factory reset" [SG 5], which puts every setting back to its
default [SWI-S]. Whether those are what the plug came with (above: the access point on and open,
Bluetooth and Matter on, the action on power-on off) is **not confirmed**; the password is gone
either way. After either, do this part again.

### 2.2 Try it on the table

Plug the lamp into the plug, still on the table. Each line is a box of the checklist.

1. **The button.** A single press switches the lamp on and off [SG 5]; the plug's page shows it.
2. **Restore last, with the lamp on.** Switch it on, pull the plug from the socket, wait ten
   seconds, put it back. The lamp comes on again by itself, within a few seconds and not a minute
   later (that would be a power-restore delay, line 14).
3. **Restore last, with the lamp off.** Switch it off, pull the plug, wait, put it back. The lamp
   stays off.
4. **The cloud is off.** More than a minute after plugging the plug in (earlier, a long press is
   the reset above), with the lamp off, hold the button for 3 seconds: the LED flashes yellow
   slowly, "Connected to Wi-Fi, not connected to Shelly Cloud", and is not constant green,
   "Connected to Wi-Fi and Shelly Cloud" [SG 5].
5. **The password.** The plug's page at its home address asks for it, in a private browser
   window.
6. **The access point is gone.** Your phone no longer offers the network `ShellyPlugMG3-…`.

If a line does not hold, correct the setting and try it again before part 3.

### 2.3 The same settings from a computer

Optional. The settings of part 2.1 in the table below are also calls to the plug's local API, from
a computer on the home network, once the plug has its fixed address; make the others (lines 2,
10, 11, 15 and 16) on the page. A call is a GET of
`http://<address>/rpc/<method>` with its parameters in the URL; an object parameter such as
`config` goes in as URL-encoded JSON [API-RPC]. `Shelly.GetConfig` shows every setting at once,
which is how the owner's plugs were read (seen on the owner's device, 17 December 2026).

| Line of 2.1 | Method and parameters | Source |
|---|---|---|
| 4 | `WiFi.SetConfig`, `config` `{"ap":{"enable":false}}` | [API-WIFI] |
| 5 | `Shelly.CheckForUpdate`, then `Shelly.Update` with `stage` `stable`; `Shelly.GetDeviceInfo` shows the version afterwards | [API-SHELLY] |
| 6 | `Sys.SetConfig`, `config` `{"device":{"name":"Wohnzimmer Lampe"}}` | [API-SYS] |
| 7 | `Cloud.SetConfig`, `config` `{"enable":false}` | [API-CLOUD] |
| 8 | `BLE.SetConfig`, `config` `{"rpc":{"enable":false}}` | [API-BLE] |
| 9 | `Matter.SetConfig`, `config` `{"enable":false}` | [API-MATTER] |
| 12 to 14 | `Switch.SetConfig`, `id` `0`, `config` with `auto_on` and `auto_off` `false`, `initial_state` `restore_last`, and `power_restore_delay_enable` `false` (from 2.2.0) | [API-SW] |
| 17 | `Shelly.SetAuth` with `user` `admin`, `realm` the device's id (`id` of `Shelly.GetDeviceInfo`) and `ha1`, the SHA-256 of `admin:<device id>:<password>` in hexadecimal | [API-SHELLY], [API-AUTH] |

Once the password is set, every call but the device's description needs HTTP digest
authentication with the user `admin` [API-AUTH]. On the owner's plug with firmware 2.2.0, a POST
with digest authentication was refused with "Bad Request", and the GET with the parameters in the
URL worked (seen on the owner's device, 17 December 2026). Give `curl` the user without the
password, so that it asks for the password and keeps it out of your shell's history:

```sh
curl --digest -u admin "http://<address>/rpc/Shelly.GetConfig"
```

## 3. Add the plug to Home Assistant

Put the plug and its lamp in their place.

**Add the plug.** **Settings**, **Devices & services**, **Add integration**, **Shelly**. The first
form is **Enter address manually**, with **Host**, **Port** and **Verify SSL** (seen on the owner's
server, 17 December 2026; when Home Assistant has found Shelly devices, it lists them in front of
that choice [HA-CF]). Type the plug's fixed address under **Host**, and leave **Port** and **Verify
SSL** as they are [HA-CF]. With a password set (part 2.1, line 17) the next form asks only for it,
"Password for the device's web panel"; Home Assistant fills in the user name `admin` itself
[HA-CF]. If the plug is listed under **Discovered**, that entry does the same. Home Assistant
keeps the password in the plug's entry [HA-CF], and so in every backup, as it keeps the air
conditioner's key ([cooling.md](cooling.md#34-the-way-back-without-midea)).

**The entities.** For a plug named "Wohnzimmer Lampe", as the tests record them for the simulated
plug ([devices.md](devices.md#shelly-plug-m-gen3-lamp); the full list is in
[sim/README.md](../sim/README.md#the-demo-home-and-its-entity-ids)):

- `switch.wohnzimmer_lampe`, the lamp. It is `light.wohnzimmer_lampe` instead only if the plug's
  consumption type is set to lights (part 2.1, line 15) [HA-SHELLY].
- `sensor.wohnzimmer_lampe_power` (W) and `sensor.wohnzimmer_lampe_energy` (kWh).
- `sensor.wohnzimmer_lampe_voltage`, `_current` and `_temperature`, disabled by default.
- The LED mode, the meter's four problem sensors, the firmware's update entities, and diagnostic
  sensors, among them `sensor.wohnzimmer_lampe_signal_strength`, disabled by default.

A real plug named "Wintergarten Lampe" got `switch.wintergarten_lampe`,
`sensor.wintergarten_lampe_power`, `_energy` and `_energy_returned` (the energy the meter counts
in the other direction, which a lamp never gives back), the binary sensors `_overheating`,
`_overpowering`, `_overvoltage` and `_overcurrent`, `select.wintergarten_lampe_led_mode`,
`button.wintergarten_lampe_restart` and `update.wintergarten_lampe_firmware` (seen on the owner's
device, 17 December 2026). The simulated plug has `_energy_returned` too (and the disabled `_energy_consumed`); the system
uses none of these but the switch.

If they are named differently, the plug has no name of its own or its output has one (part 2.1,
line 6): use the IDs you see in part 4.

**A repair notice.** If Home Assistant shows "Open Wi-Fi access point on …", the plug's access
point is still on and open [HA-CF]: do part 2.1, line 4.

Leave the entry's option **Bluetooth scanning mode** at **Disabled**, its default [HA-CF]. A plug as
a Bluetooth proxy for the server is a later option
([concept 18.5](concept.md#185-what-the-owner-still-decides-and-what-the-hardware-shows)).

**A plug added before it is used** (still in its box, or without its lamp) is unavailable, and
after an hour "Device unavailable" names it: the plugs are devices that matter. Give it the label
**Cave ignore** until it is in use, and take the label off then, so that a plug that drops off is
reported ([dashboard-and-notifications.md](dashboard-and-notifications.md#which-devices-are-watched)
says how labels are set).

## 4. Describe the lamps and apply

**The file.** On the server, as the service user:

```sh
sudo -u cave editor /var/lib/cave/homeassistant/cave/lamps.yaml
```

For two lamps in [the FRITZ! home's `heating.yaml`](pairing.md#a-home-with-fritz-thermostats-only),
one in its living room and one in a winter garden, which that home does not heat:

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
```

Use your plugs' entity IDs and your rooms' ids. The keys
([concept 18.4](concept.md#184-configuration-and-where-the-behaviour-lives)):

| Key | Required | Meaning |
|---|---|---|
| `version` | yes | `1`; another number is refused |
| `lamps` | yes | The list of lamps, which may be empty: `lamps: []` has no tile and no automation |
| `good_night` | no | Adds the button **Good night** (part 7): `good_night: {}`, or with `stays_on`, a list of lamp `id`s that it leaves alone |
| `remote` | no | What the buttons of a Shelly BLU RC Button 4 ZB do: each toggles a lamp of this file. Its guide is [the remote's part of bluetooth-sensors.md](bluetooth-sensors.md#the-lamps-remote-the-shelly-blu-rc-button-4-zb) |
| `id` | yes, per lamp | A lower-case ASCII slug (letters a to z, digits and `_`, not starting with `_`), unique in the file. It names the lamp in the messages |
| `name` | yes, per lamp | A non-empty text, shown on the lamp's tile |
| `entity` | yes, per lamp | The plug's `switch`, or its `light`. Not an entity of the system itself (`switch.cave_…`), not one that another lamp names, and in a home with a garage door not its `relay` or `contact` from `cave/garage.yaml`: a tap on a lamp's tile switches its entity, which for the relay would be a push on the opener's button past every rule of the door ([garage-door.md](garage-door.md)) |
| `room` | no | The `id` of a room of `rooms` in `heating.yaml`: the lamp's tile is also on that room's page, and B3 reads that room's `follows_away`. A room of `watched_rooms` is refused, because it has no page and no `follows_away`: leave `room` out for a lamp there, and its tile is in the start view only |
| `off_when_away` | no | `true`, the default, or `false`: whether B3 switches the lamp off when the home becomes away |
| `dusk` | no | Rule B9: the lamp goes on at dusk while someone is home and off at a set time (part 6). A mapping of the two keys below and no other |
| `dusk.minutes_from_sunset` | no | When the lamp goes on, in whole minutes from sunset: `-30` is half an hour before, `20` twenty minutes after; from `-180` to `180`, default `0` (at sunset) |
| `dusk.off_at` | yes, with `dusk` | When the lamp goes off, as `HH:MM` local time, from `"00:00"` to `"23:59"`. From 12:00 on it is the same evening; before 12:00 it is after midnight, so `"00:30"` is half past midnight in the night that follows |
| `lived_in` | no | A lived-in look during a holiday (part 8): a mapping of `off_at`, required, and `minutes_from_sunset` |

Any other key is refused. A lamp without `room` is in the start view only, as the winter garden's
above.

```sh
cd /opt/cave
sudo -u cave ./cave apply
```

`apply` validates the file with `tools/lamps.py` against the `heating.yaml` it applies, and in a
home with a garage door against the `garage.yaml` it applies too, names every error by its lamp and
field, and changes nothing while it is invalid. A `relay` or `contact` of that `garage.yaml` that
is not a whole entity ID is an error as well, named by its field there. The update's check of a new
release and `cave restore` run the same validator on the applied copies. Two of its messages, for a
lamp that names the plug's power sensor and a room with a typing error:

```text
/var/lib/cave/homeassistant/cave/lamps.yaml is not valid:
  /var/lib/cave/homeassistant/cave/lamps.yaml is not valid (2 problems):
  Lamp "living_room_lamp" (lamps[0]), field "entity": must be the plug's switch or its light (domain switch or light), but is "sensor.wohnzimmer_lampe_power".
  Lamp "living_room_lamp" (lamps[0]), field "room": "livingroom" is not a room of heating.yaml; its rooms are: "living_room", "bedroom", "bathroom".
Nothing was changed: the applied copies, the dashboard, the lamps' automations and Home Assistant are as they were.
```

A valid file is stored as the applied copy; then the dashboard is generated with the lamps' tiles,
rule B3's automations are written into `/var/lib/cave/homeassistant/cave/.automations/lamps.yaml`,
which only the generator writes, and Home Assistant reloads `cave_heating` and its automations. The
end of the output:

```text
/var/lib/cave/homeassistant/cave/lamps.yaml is valid.
  /var/lib/cave/homeassistant/cave/lamps.yaml is valid: version 1, 2 lamps (living_room_lamp, winter_garden_lamp), 2 switched off when the home is away.
Applied copy:    unchanged (already up to date)
Applied lamps:   updated
Dashboard:       regenerated (dashboards/heating.yaml, shown at /cave-heating)
Home Assistant:  cave_heating reloaded; automation reloaded
```

Every file with a lamp gets the automation of **Everything off** (part 7); rule B3's two only while
a lamp is switched off when the home is away (not each with `off_when_away: false` or in a room with
`follows_away: false`). `apply` reloads the automations
also after a change of `heating.yaml` alone, because B3 reads the rooms' `follows_away`,
`presence` and `holiday` from it. The update's check of a new release and `cave restore` validate
the applied `lamps.yaml` too ([operations.md](operations.md#how-an-update-works)).

**The tiles.** The dashboard's start view has, after the rooms' lines, the heading **Lamps** with a
tile per lamp, named as the file names it, and the living room's page has its lamp's tile after
the room's card. A tap on a tile, or on its icon, switches the lamp; holding it opens the lamp's
dialog ([dashboard-and-notifications.md](dashboard-and-notifications.md#what-it-shows)). The
phone app shows the same dashboard, at home and over the VPN
([phone-and-remote.md](phone-and-remote.md#4-access-from-outside-the-fritzbox-vpn)).

**The status.** `sudo -u cave ./cave status` now has a line for the file:

```text
lamps.yaml:   applied, no changes since
```

It says `CHANGED since the last ./cave apply; …` after an edit you have not applied, and `never
applied: run ./cave apply` before the first. A home without the file has no such line.

## 5. What rule B3 does, and what it does not

**When the lamps go off.** Each time the home becomes away, the system switches every lamp that is
on off, once. The home becomes away when one of these changes
([concept 18.3, B3](concept.md#183-rules)):

- the phones of `presence` in `heating.yaml` have all been gone for the away delay
  (`binary_sensor.cave_home_occupied` turns from `on` to `off`;
  [phone-and-remote.md](phone-and-remote.md#35-what-the-away-delay-does)), only in a home with
  `presence`;
- someone presses **Leaving now** on the dashboard, or sets the home mode to `away` from `auto` or
  `off` (`select.cave_home_mode`);
- a holiday takes effect (`sensor.cave_holiday` becomes `holiday`), only in a home with `holiday`
  in `heating.yaml`. Its warm-up before the return is not away.

Each of them counts on its own: after **Leaving now**, the phones going for the away delay is
another change, and switches off a lamp that is on again by then. While [guest mode](phone-and-remote.md#6-guests) is on, the home counts as occupied, so B3 switches nothing off when everybody has left. A lamp whose plug is unavailable
at the change is not switched (Home Assistant could not reach it); it goes off when it is back,
below.

**While the home is away.** The home is away while the occupancy sensor is `off`, or the home mode
is `away`, or the holiday is in its phase `holiday`. Then a lamp whose plug comes back from
unavailable and is on is switched off as soon as it is back: one that was off the Wi-Fi at the
change, and one whose power came back after a cut, which "restore last" switched on again.

**A lamp switched on by hand while nobody is home**, at its button, on the dashboard or from the
phone, stays on, with one exception: it goes off again when its plug drops off the Wi-Fi and comes
back, and when Home Assistant restarts, also for the nightly update, and loads the plug's Shelly
entry after the automations. In both cases the plug comes back from unavailable, on, while the
home is away. The system keeps no state of its own about a lamp (B1), so it cannot tell such a
lamp from one that power brought back on. The owner accepted this on 15 December 2026. To keep a
lamp on while you are away, give it `off_when_away: false` and apply.

**Nothing happens:**

- when you come home: the phones' return, **Back home** and the end of a holiday switch nothing on;
- to a lamp with `off_when_away: false`, or in a room with `follows_away: false`, which is left
  alone as that room's heating is;
- for the change to away, when Home Assistant starts while the home is away: the home's state at
  a start is no change (a lamp that comes back on is another matter, above);
- when the occupancy sensor, the home mode or the holiday's sensor becomes unavailable or unknown
  and comes back, for example while `cave_heating` reloads;
- when the heating holds the home occupied because a phone's tracker is unavailable
  ([concept 5.4](concept.md#54-inputs-that-are-missing-unknown-or-unavailable)).

A home without `presence` always counts as occupied: there only the home mode and the holiday
switch the lamps off. B3 sends no notification.

## 6. A lamp at dusk: what rule B9 does, and what it does not

Optional, per lamp. Give the lamp `dusk` in the file, for example for a reading lamp that goes on
at sunset and off at ten in the evening:

```yaml
  - id: reading_lamp
    name: Reading lamp
    entity: switch.reading_lamp
    dusk:
      minutes_from_sunset: 0
      off_at: "22:00"
```

and apply. The output of `apply` then ends its validator's line with `1 switched on at dusk while
someone is home.`, and the automation **Cave: Reading lamp on at dusk while someone is home, off
at 22:00** is under **Settings**, **Automations & scenes**
([concept 18.3, B9](concept.md#183-rules)). The tiles do not change.

**Home Assistant needs the home's location.** Sunset is computed by Home Assistant from the
location under **Settings**, **System**, **General**. The first-run setup does not set it, so set
it there yourself: a point on the map near your home is enough, since sunset moves by about four
minutes per degree of longitude. It stays on the server, in Home Assistant's settings and its
backups, and nothing in the system sends it anywhere. Without it Home Assistant computes sunset for
latitude and longitude 0, about 19:00 in German winter time all year. To check it, open
**Settings**, **Devices & services**, **Sun**, and its sensor **Next setting** (or the attribute
`next_setting` of `sun.sun`): it should be the next sunset where you live.

**When the lamp goes on.** At sunset plus `minutes_from_sunset`, the dusk moment, if someone is
home and the lamp is off. And when someone comes home in the evening, from the dusk moment to
`off_at`: when `binary_sensor.cave_home_occupied` turns from `off` to `on`
([phone-and-remote.md](phone-and-remote.md#35-what-the-away-delay-does)), under the same
conditions. **Someone is home** means all of these:

- the phones of `presence` say so (`binary_sensor.cave_home_occupied` is `on`); a home without
  `presence` always counts as occupied, and there only the dusk moment switches the lamp on, not
  an arrival;
- the home mode is `auto` or `off`, not `away`: after **Leaving now** the lamp stays off, also if
  the phones are still at home;
- in a home with `holiday`, no holiday is in effect (its warm-up does not count).
- in a home with `guest_mode`, an arrival does not count while the helper of guest mode is on: switching it on lights no lamp. The lamp still goes on at dusk ([guests](phone-and-remote.md#6-guests)).

A plug that is unavailable is not switched (B1), and is not switched later when it comes back.

**When the lamp goes off.** At `off_at`, if it is on, whoever switched it on. When the home becomes
away before, rule B3 switches it off as every other lamp, unless B3 leaves it out: a lamp with
`off_when_away: false`, or one in a room with `follows_away: false`. Such a lamp still goes on only
while someone is home.

**The evening** is from the dusk moment to `off_at`. With `off_at` from 12:00 on it ends the same
evening: if a summer sunset comes after it, the lamp does not go on that day, and an arrival after
`off_at` switches nothing on. With `off_at` before 12:00 it ends after midnight: `"00:30"` keeps
the evening open past midnight, and someone coming home at a quarter past midnight gets the lamp
on, for a quarter of an hour.

**Off times that surprise.** Both follow from the rule above, and the validator accepts them:

- an `off_at` in the morning, such as `"09:00"`, keeps the evening open until then, so someone
  coming home at half past seven, in daylight, gets the lamp switched on;
- an `off_at` between 12:00 and dusk, such as `"14:00"`, ends the evening before it begins: the
  lamp is never switched on, and a lamp switched on by hand goes off at that time every day.

**When the clocks change.** `off_at` is the local wall-clock time. On the night the clocks go
forward, an `off_at` from 02:00 to 02:59 does not exist; Home Assistant then switches the lamp off at
that time the next night, so it stays on a day longer. On the night they go back, such a time comes
twice and may act twice, which switches off a lamp that is already off: nothing happens.

**When the server's clock was put back** while Home Assistant ran, the dusk moment and `off_at`
wait until the clock has caught up with the time it had reached (issue #255). Until then a lamp
is not switched off at `off_at`. Restart Home Assistant after a large correction.

**A hand change holds.** Only the three moments act: the dusk moment, an arrival and `off_at`.
Switched off by hand after dusk, the lamp stays off for the evening, unless someone comes home.
Switched on by hand after `off_at`, it stays on until the next `off_at`.

**Nothing happens:**

- at a start or restart of Home Assistant, a reload of the automations by `apply` or the update,
  or a reload of `cave_heating`: none of them is one of the three moments, and the phones' state at
  a start is no arrival;
- for a moment that falls while Home Assistant is stopped, for example during an update's restart:
  it is not made up afterwards; switch the lamp by hand, or wait for the next moment;
- for **Back home** (the home mode from `away` to `auto`): only the phones coming home are an
  arrival.

The dusk moment is at most three hours from sunset (`-180` to `180`). Where a large offset after
sunset puts it after midnight in summer, Home Assistant sees no evening that day, and someone
coming home after midnight and before `off_at` gets the lamp on even before the dusk moment.

## 7. Everything off and Good night

Every home with a lamp has the button **Everything off**, on the dashboard's start view after the
lamps' tiles and on the wall dashboard. **Good night** is added by the key `good_night`
([concept 18.3, B10 to B16](concept.md#183-rules)):

```yaml
good_night:
  stays_on: [winter_garden_lamp]   # leave this out, or write good_night: {}, to switch every lamp
```

and apply. `stays_on` takes the `id`s of lamps of the file; a wrong one is refused.

- **Everything off** switches off every lamp of the file that is on. **Good night** does the same,
  but leaves the lamps of `stays_on` as they are.
- They switch nothing on, and nothing but the lamps: not the heating, not the cooling, not the
  garage door. A lamp whose plug cannot be reached is left alone and is not switched off later
  (rule B3 still acts when the home becomes away). A lamp whose switch-on is still under way when
  you press, as at dusk in the seconds before its plug reports it, can still come on. No message goes to a phone.
- **Under the buttons**, without a tap, one line names the lamps that are on (those of `stays_on`
  marked "stays on") and those that cannot be reached. With `good_night` a second line names the
  open windows: "Window open" from a window contact, "Maybe open" from a thermostat's detection or
  the guess from a room sensor, which are both often wrong. It never says that all windows are
  closed: it says "No open window known" and, if not every room has something that tells, how many
  rooms are watched.
- **Good night changes nothing else.** The home mode and the heating's schedule stay as they are,
  and a lamp with `dusk` can come on again (rule B9): at dusk, if you press early, or when somebody
  comes home later in the evening.

The dashboards, the wall dashboard among them, are German while **Language of messages and dashboard**
is `Deutsch`; after a change they are when they are made anew ([The language of messages and
dashboard](dashboard-and-notifications.md#the-language-of-messages-and-dashboard)).

**A machine's plug is no lamp.** `apply` refuses a lamp whose `entity` is the `switch` of a machine
in `cave/laundry.yaml`. It can only see what that file says: a machine entered there without its
`switch` is not recognised, and **Everything off** would then cut the power of a running washing
machine. Give every machine its `switch` in `laundry.yaml`, and never list a washing machine's or a
dryer's plug as a lamp.

## 8. A lived-in look during a holiday

Optional, per lamp. While a holiday is in effect and nobody is home, a lamp with the key `lived_in`
goes on and off in the evening at times that differ from day to day, and is off at a set time at
the latest ([concept 18.3, B17 to B22](concept.md#183-rules)). It needs `presence` and `holiday`
in `heating.yaml`.

```yaml
  - id: reading_lamp
    name: Reading lamp
    entity: switch.reading_lamp
    lived_in:
      minutes_from_sunset: 0     # optional, -60 to 180: from then on the lamp may go on
      off_at: "22:30"            # required, "18:00" to "23:59": off by then
```

and apply. The time from sunset plus `minutes_from_sunset` to `off_at` is the lamp's **evening**.
`apply` refuses the key, naming the field, without `presence` and `holiday`, for a lamp with
`off_when_away: false` or in a room with `follows_away: false`, and beside a `dusk` whose `off_at`
is from 12:00 on and earlier than that of `lived_in`. Home Assistant needs the home's location for
sunset (part 6).

**Which lamps.** An LED lamp of a few watts, which no camera sees; more than 25 W at the plug is
a wrong choice. Nothing that heats or moves, no halogen lamp, none near a curtain or bedding or
that could be knocked over, none with a mains adapter.

**What it does.**

- A lamp goes on only while `sensor.cave_holiday` is `holiday` or `warmup`,
  `binary_sensor.cave_home_occupied` is `off` and **Holiday lamps paused** is off. Anything else,
  also a missing or unavailable entity, switches nothing on. The home mode is not read.
- Once a minute of the evening the system throws dice. A lamp goes on some 20 minutes after its
  evening begins, may go off and on again, and goes off for good at a random moment of the last
  40 minutes. Two lamps are independent.
- It goes off at `off_at`; while the holiday is in effect and nobody is home, also every minute
  from then to 06:00, so that a call that failed is made again. It goes off when the holiday ends
  with nobody home, when you pause while nobody is home, and after a start of Home Assistant
  outside its evening with nobody known to be home.
- **Coming home does nothing to a lamp.** One that is on stays on until its `off_at`; one that is
  off stays off, unless `dusk` switches it on (part 6).

**The pause.** "More", with the holiday's card, has a line per lamp and the switch **Holiday lamps
paused**. On, no lamp goes on, and one that is on goes off while nobody is home. It stays as set
until you switch it back, also across restarts.

**Good to know.**

- **Summer:** an evening of 40 minutes stays dark, and one of 60 minutes lights on about a third
  of the days. A late `off_at` helps.
- While the server or the Wi-Fi is down, a lamp stays as it was.
- The trace of a switch is gone after five minutes, since both automations of a lamp run every
  minute. The lamp's **History** keeps when it went on and off.
- In an empty home **Good night** and **Everything off** hold only until the next draw; the pause
  holds.
- A camera may take a lamp's change of light for a movement; its message then says that a lamp
  was switched shortly before ([cameras.md](cameras.md#4-what-it-does)).

**Limits with somebody home.**

- A restart of Home Assistant on the evening you come home, before or after you do, can leave a
  lamp of the look on past `off_at`, or switch off once at `off_at` one that was switched on by
  hand before the restart.
- Entering, changing or deleting a holiday while a lamp is on can switch it off once at `off_at`.
- A reload or a failure of `cave_heating`, a phone that is not recognised, or a holiday still in
  effect can switch a lamp off once at `off_at`; a failure and such a phone also once after a
  start. Switched on again, it stays on.
- During a holiday, a lamp goes off every minute from `off_at` to 06:00 while the only phone at
  home is not recognised.
- With a holiday in effect the look also runs in front of somebody who is home but not
  recognised (a phone that is not recognised, or somebody without a phone in `presence`); switch
  **Holiday lamps paused** on.
- If the phone's tracker fails during the warm-up for longer than its grace time and the plug
  drops out the same evening, a lamp can stay on until the tracker is back.

**Taking the key out** removes the automations; a lamp that is on at that moment stays on. Pause
first, or switch it off.

**Check it once.** Read the power of each lamp with the key on its plug. Then set a holiday on the
dashboard for one evening out (the heating follows it too), and look afterwards at the lamps'
history and at what a camera reported. Keep what you find to yourself: when the home is empty
belongs in no issue or commit.

## 9. When a lamp did something unexpected

The two automations of rule B3 are under **Settings**, **Automations & scenes**:

- **Cave: lamps off when the home becomes away**, which acts on the changes of part 5;
- **Cave: a lamp that comes back on while the home is away goes off**.

With `dusk`, a lamp's automation of rule B9 is there too, **Cave: <name> on at dusk while someone
is home, off at <time>** (part 6). Its trace shows which moment started it (`dusk`, `arrival` or
`off_at`) and, for the dusk moment and an arrival, which condition kept the lamp off: someone home,
the home mode, the holiday, the evening, or the lamp not off.

With `lived_in`, a lamp has two more there (part 8): **Cave: <name> on and off during a holiday,
until <time>**, whose trace is gone after five minutes, and **Cave: <name> off when the holiday
look ends**.

Their description ends "Made from cave/lamps.yaml.": they are generated, and read-only in Home
Assistant. Change `cave/lamps.yaml` and apply instead
([concept 18.4](concept.md#184-configuration-and-where-the-behaviour-lives)). Open one and its
**Traces**: each run, what started it (which of the home's entities changed, or which lamp's plug
came back), whether the home counted as away, and per lamp whether it was on and was switched
off. The **History** of the lamp's switch shows when it went on, off and unavailable, and the
**Logbook** has each change.

- **A lamp went off while you were away, though someone had switched it on:** its plug dropped
  off the Wi-Fi, or Home Assistant restarted (part 5).
- **A lamp stayed on when the home became away:** its plug was unavailable at the change and has
  not come back; it has `off_when_away: false` or its room `follows_away: false`; or the change
  was none of part 5's. If neither automation ran at all, look at `apply`'s last line
  (`automation reloaded`) and run it again.
- **A lamp came on by itself:** only a lamp with `dusk` is switched on by the system, at the dusk
  moment or when someone came home in the evening (part 6; its trace says which), one with
  `lived_in` during a holiday while nobody is home (part 8), and the `film_lamp` of `tv.yaml` after
  a pause or the end of a film ([tv.md](tv.md#5-a-lamp-follows-the-film); it keeps no trace). Otherwise power
  came back with "restore last" while the home was not away, someone pressed the plug's button, or
  the plug has a schedule or timer after all (part 2.1, lines 11 and 12).
- **A lamp with `dusk` did not come on:** its trace says why, or there is no run at the dusk
  moment: Home Assistant was stopped then, or its home location is not set (part 6), so that its
  sunset is another one.

Do not switch an automation off in Home Assistant to keep one lamp on: that takes every lamp out.
Give that lamp `off_when_away: false` and apply.

## 10. Taking the lamps out

To take one lamp out, delete its entry from the file and apply. To take them all out, remove the
file and apply:

```sh
sudo -u cave rm /var/lib/cave/homeassistant/cave/lamps.yaml
cd /opt/cave
sudo -u cave ./cave apply
```

`apply` says `Applied lamps:   removed: there is no cave/lamps.yaml any more`, removes the applied
copy, the tiles and the automations, and has Home Assistant reload its automations. Until you
apply, `./cave status` says that the file was removed but the lamps stay in effect. The plugs stay
in Home Assistant: delete their entries under **Settings**, **Devices & services**, **Shelly**, or
give a plug you keep in a drawer the label **Cave ignore** (part 3).

## 11. The checklist

Work through [the lamps' checklist](hardware-acceptance.md#11-the-lamps) now: each plug's settings
and its Wi-Fi where it is placed, each lamp from the dashboard and the phone, "restore last", the
home sent away, and a lamp with `dusk` at dusk and at its off time. It is also where what this guide marks as not confirmed is found out.

## What to know afterwards

- **The plug's button** switches the lamp at any time. Hold it only more than a minute after
  plugging the plug in: earlier, 5 seconds reset its network and 10 seconds all its settings
  (part 2.1).
- **A firmware update** can change the plug's settings, and add new ones (the power-restore delay
  came with 2.2.0, part 2.1, line 14): install one deliberately, on the plug's page or with its
  update entity in Home Assistant, read the version afterwards (the first run may only switch the
  firmware slot, line 5), and do part 2.2 again. Nothing in Home Assistant shows those settings.
- **A plug that is pulled for longer than an hour** raises "Device unavailable". A plug you put
  away on purpose gets the label **Cave ignore** (part 3).

## Sources

Read for this guide on 16 December 2026; API-SHELLY, API-CLOUD and API-RPC on 17 December 2026, with
what was seen on the owner's two plugs that day.

| Tag | Document | What was read |
|---|---|---|
| SG | Shelly, *Shelly Plug M Gen3 User and safety guide*, version 1.0 of 14 November 2025, the English edition attached to the [knowledge base page](https://kb.shelly.cloud/knowledge-base/shelly-plug-m-gen3). Page numbers as printed | 3 (safety information), 4 (identification, the access point's name), 5 (load types, the button, the LED), 6 and 7 (firmware, the web interface at 192.168.33.1, Shelly Cloud optional, Matter), 8 and 9 (specifications, firmware capabilities, the reset) |
| SKB | Shelly knowledge base, [Shelly Plug M Gen3](https://kb.shelly.cloud/knowledge-base/shelly-plug-m-gen3) | Identification, features (Matter; "Scripting (only supported when Matter is not enabled)"), the button, the LED, specifications |
| KB-GEN3 | Shelly knowledge base, [Gen3 devices](https://kb.shelly.cloud/knowledge-base/gen3-devices), the list of web interface guides | One for the Plug S Gen3, none for the Plug M Gen3 |
| SWI-S | Shelly knowledge base, [Shelly Plug S Gen3 web interface guide](https://kb.shelly.cloud/knowledge-base/shelly-plug-s-gen3-web-interface-guide), the sibling plug's | Accessing the page and the Wi-Fi, the output settings (action on power on, consumption type, detach switch, protections, LEDs), actions, schedules, timers, scripts, components, and every item of Settings with the defaults it states |
| API-PLUG | Shelly API, [Shelly Plug M Gen3](https://shelly-api-docs.shelly.cloud/gen2/Devices/Gen3/ShellyPlugMG3) | The components (Switch, PLUGS_UI, Matter, Cloud, BLE, MQTT, Outbound Websocket, scripts), PLUGS_UI's `controls.switch:0.in_mode` `momentary` or `detached` |
| API-SW | Shelly API, [Switch](https://shelly-api-docs.shelly.cloud/gen2/ComponentsAndServices/Switch) | `initial_state` (`off`, `on`, `restore_last`, `match_input`), `auto_on`, `auto_off`, the power-restore delay and its default |
| API-SHELLY | Shelly API, [Shelly](https://shelly-api-docs.shelly.cloud/gen2/ComponentsAndServices/Shelly) | `Shelly.CheckForUpdate` (an empty object when there is no update), `Shelly.Update` and its `stage`, `Shelly.SetAuth` (`user` `admin`, `realm` the device's id, `ha1`), `Shelly.GetConfig`, `Shelly.GetDeviceInfo` |
| API-CLOUD | Shelly API, [Cloud](https://shelly-api-docs.shelly.cloud/gen2/ComponentsAndServices/Cloud) | `enable` |
| API-RPC | Shelly API, [RPC channels](https://shelly-api-docs.shelly.cloud/gen2/General/RPCChannels) | HTTP GET of `/rpc/<method>` with the parameters in the query string |
| API-SYS | Shelly API, [Sys](https://shelly-api-docs.shelly.cloud/gen2/ComponentsAndServices/Sys) | `device.name` |
| API-WIFI | Shelly API, [WiFi](https://shelly-api-docs.shelly.cloud/gen2/ComponentsAndServices/WiFi) | `ap.enable`, the open network as the access point's default, the range extender, `sta1` as a fallback |
| API-BLE | Shelly API, [BLE](https://shelly-api-docs.shelly.cloud/gen2/ComponentsAndServices/BLE) | `rpc.enable`; `enable` removed in 2.0.0, scanning started when needed |
| API-AUTH | Shelly API, [Authentication](https://shelly-api-docs.shelly.cloud/gen2/General/Authentication) | The user name `admin`, what stays unprotected |
| API-MATTER | Shelly API, [Matter](https://shelly-api-docs.shelly.cloud/gen2/ComponentsAndServices/Matter) | `enable` |
| HA-SHELLY | Home Assistant, [Shelly integration](https://www.home-assistant.io/integrations/shelly/); the page shows the current release (2026.12, the pinned one) | Discovery, local without a cloud, entity names after the device's name and a channel's, a relay as a light with the consumption type set to light |
| HA-CF | Home Assistant 2026.12.3, `homeassistant/components/shelly`, as `uv.lock` installs it ([on GitHub](https://github.com/home-assistant/core/tree/2026.12.3/homeassistant/components/shelly)) | `config_flow.py` and `strings.json` (the device list with "Enter address manually", the password only with `admin` filled in for generation 2 and later, provisioning over Bluetooth only while control over Bluetooth is on, the option "Bluetooth scanning mode" disabled by default); `repairs.py` (the repair for an open access point); `utils.py` (`is_rpc_channel_type_light`) |
