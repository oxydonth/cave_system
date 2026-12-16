# Lamps on Shelly plugs

This guide takes a Shelly Plug M Gen3 from its box to a lamp that the system switches: from the
dashboard and the phone app, and off when nobody is home. It is optional: a home without
`cave/lamps.yaml` has nothing of the lamps, no tile and no automation. Why the system behaves as
it does is in [concept section 18](concept.md#18-lamps-and-the-remote), the rules B1 to B8 are in
[18.3](concept.md#183-rules), and the file and the automations made from it are in
[18.4](concept.md#184-configuration-and-where-the-behaviour-lives).

**What the system does, and what it does not.**

- **A lamp is its plug** (B1). The system keeps nothing of its own about a lamp: it switches the
  plug from the state Home Assistant has of it, and a plug that is unavailable is not switched.
  You switch a lamp on the dashboard, in the phone app, which shows the same dashboard, or with
  the plug's own button. The system itself never switches a lamp **on**.
- **The plug does nothing of its own, and restores its last state** (B2). No schedule, timer,
  script or action on the plug; its cloud, its access point and its control over Bluetooth off;
  a password. After a power cut the lamp is as it was before. Home Assistant shows none of these
  settings, so part 2 sets them on the plug's own page and tries "restore last" on the table.
- **All lamps off when nobody is home** (B3). When the home becomes away, every lamp that is on is
  switched off, once; while the home stays away, a lamp whose plug comes back and is on is
  switched off too. Coming home switches nothing on. A lamp with `off_when_away: false` in the
  file, or in a room with `follows_away: false` in `heating.yaml`, is left alone. Part 5 says
  exactly when the rule acts.
- **Nothing in a cloud.** Home Assistant talks to the plug on the home network, without Shelly's
  cloud [HA-SHELLY], and part 2 switches the plug's cloud off.
- **Switching a lamp is presence data** (B8). When a lamp goes on and off tells when someone is
  home, and B3 makes the lamps follow the home's presence. All of it stays on the server, as every
  reading does: in Home Assistant's recorder and logbook, in the automations' traces and in the
  backups ([concept section 10](concept.md#10-security-and-privacy)). Nothing of it goes into the
  repository: an issue about a lamp says what happened, never when.

**Sources.** Every statement about the plug and Home Assistant's Shelly integration names its
source in square brackets, for example [SG 5] for page 5 of Shelly's user and safety guide for this
plug; the list is at the [end](#sources). What no source settles is marked **not confirmed**: you
find it out on your plug, and the [checklist](hardware-acceptance.md#11-the-lamps) has a line for
it. What the system does is sourced to its rule in the concept.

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

**Do not add the plug to Home Assistant yet.** Home Assistant can find a Shelly by itself, on the
network [HA-SHELLY], and, while the plug's control over Bluetooth is on, over Bluetooth, which
offers "Provision Wi-Fi via Bluetooth" [HA-CF]. Leave such an entry, or choose **Ignore**: part 3
adds the plug once its settings are done, and Home Assistant shows none of them.

### 2.1 The settings

| # | Where | Set | Why | Source |
|---|---|---|---|---|
| 1 | Join the Wi-Fi network `ShellyPlugMG3-XXXXXXXXXXXX` with your phone or laptop, open `http://192.168.33.1` | | The plug's own page | [SG 6] |
| 2 | **Settings**, **Wi-Fi** | Wi-Fi 1: your home network and its password; it has to offer 2.4 GHz, the plug's only band. Wi-Fi 2: off. Once the plug has joined, the page shows a link with its new address above the Wi-Fi settings: note it | Home Assistant reaches the plug on the home network; Wi-Fi 2 is a fallback network the plug would use when the first fails | [SWI-S], [SG 9], [SKB], [API-WIFI] |
| 3 | In the FRITZ!Box | Give the plug a fixed address, as [install.md](install.md#2-give-the-server-a-fixed-address) does for the server; it is the device with the address of line 2. Then open the plug's page at that address, on your home network, for the lines below | Home Assistant reaches the plug at the address it was set up with | — |
| 4 | **Settings**, **Device settings**, **Device name** | The name the lamp's entities get, for example `Wohnzimmer Lampe`, if the page lets you set it there: the Plug S Gen3's guide lists the item but describes only what it shows (**not confirmed** where the name is set). Give the output **no** name of its own | Home Assistant names the entities after the device's name: `Wohnzimmer Lampe` gives `switch.wohnzimmer_lampe`. A name on the output is added to the entities' names | [API-SYS], [HA-SHELLY], [SWI-S] |
| 5 | **Settings**, **Device settings**, **Firmware** | Check for an update and install it. It needs the internet | "To keep it updated and secure, update the Device through its web interface" | [SG 6], [SWI-S] |
| 6 | **Settings**, **Device settings**, **Authentication** | On, with a password from your password manager. The user name is always `admin` | Everything but the device's description (`/shelly`, `Shelly.GetDeviceInfo`) is then protected | [SWI-S], [API-AUTH] |
| 7 | **Settings**, **Connectivity**, **Cloud** | Off. It is on by default on the Plug S Gen3 | Home Assistant needs no cloud; Shelly's app and cloud are optional | [SWI-S], [SG 7], [HA-SHELLY] |
| 8 | **Settings**, **Network settings**, **Bluetooth** | Off. It is on by default on the Plug S Gen3. If your firmware offers only "RPC" there, switch that off: since firmware 2.0.0 only control over Bluetooth can be switched, and scanning starts by itself when something needs it | Rule B2: no control over Bluetooth | [SWI-S], [API-BLE] |
| 9 | A menu item **Matter**, if the page has one | "Enable" not ticked. The plug supports Matter, and Shelly's guide sets it up from the QR code in the box (**not confirmed** whether it is on when the plug comes, and where it is switched) | Matter would be a second way to switch the lamp, past Home Assistant; scripts work only while it is off | [SKB], [SG 7], [API-PLUG], [API-MATTER] |
| 10 | **Settings**, **Connectivity**: **MQTT**, **Outbound Websocket**, **Local network messaging**, **RPC over UDP** | Off or empty. MQTT and the outbound WebSocket are off by default on the Plug S Gen3; for the others Shelly states no default | Each is a way to give the plug a command past Home Assistant | [SWI-S] |
| 11 | **Actions**, **Schedules**, **Scripts**, **Components** | All empty | Rule B2: nothing on the plug switches the lamp of its own | [SWI-S], [API-PLUG] |
| 12 | **Timers**, in the main menu | **Auto on** off, **Auto off** off | Auto off would switch the lamp off after a time; auto on would switch it on again after every off, also after the one of rule B3 | [SWI-S], [API-SW] |
| 13 | The output's settings, **Input/output settings**, **Action on power on** | **Restore last known state**: "When powered, the output's state will be as it was the last time the device was ON (before the power loss)." Shelly does not document what a plug comes with (**not confirmed**) | Rule B2: after a power cut the lamp is as it was | [SWI-S], [API-SW] (`initial_state: restore_last`) |
| 14 | The same settings: a **power-restore delay**, if the page offers one (**not confirmed** whether it does) | Off. The API has it, off by default; it holds the output off for a while after a power cut | With it, a lamp that was on would come back off and go on only later. Rule B3 switches off a lamp whose plug comes back **on** while the home is away, and would miss that one | [API-SW] (`power_restore_delay_enable`) |
| 15 | The same settings: **Consumption type** | Leave it as it is, empty | Home Assistant then makes the lamp a `switch`. Set to lights it is a `light` instead, which `lamps.yaml` takes too; the file then names the light | [SWI-S], [HA-SHELLY] |
| 16 | The same settings: **Detach switch** | Not ticked | The plug's button switches the lamp ("momentary"); detached, it would not. The system follows whatever the plug reports (B1) | [SWI-S], [API-PLUG] |
| 17 | Last, once the plug answers at its home address: **Settings**, **Network settings**, **Access point and Range Extender** | "Enable access point" not ticked; range extender off. The access point is an **open** network by default | Otherwise anyone nearby can join the plug's own network and reach its page | [SWI-S], [API-WIFI], [HA-CF] |

Leave the rest as it comes: the LEDs and their night mode, and the protections against overpower,
overcurrent and overvoltage [SWI-S]. A lamp draws far less than the plug's 3,000 W [SG 8].

**Hold the button only as this guide says.** Within 60 seconds of plugging the plug in, holding
its button for 5 seconds resets its network and switches its access point and Bluetooth on, and
holding it for 10 seconds "Performs factory reset" [SG 5], which puts every setting back to its
default [SWI-S]: the cloud and the access point on, the password gone, and the action on power-on
at a value Shelly does not document. After either, do this part again.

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

## 3. Add the plug to Home Assistant

Put the plug and its lamp in their place.

**Add the plug.** **Settings**, **Devices & services**, **Add integration**, **Shelly**. The form
lists the Shelly devices Home Assistant has found and **Enter address manually**: choose that,
type the plug's fixed address under **Host**, and leave **Port** and **Verify SSL** as they are
[HA-CF]. With a password set (part 2.1, line 6) the next form asks only for it, "Password for the
device's web panel"; Home Assistant fills in the user name `admin` itself [HA-CF]. If the plug is
listed under **Discovered**, that entry does the same. Home Assistant keeps the password in the
plug's entry [HA-CF], and so in every backup, as it keeps the air conditioner's key
([cooling.md](cooling.md#34-the-way-back-without-midea)).

**The entities.** For a plug named "Wohnzimmer Lampe", as the tests record them for the simulated
plug ([devices.md](devices.md#shelly-plug-m-gen3-lamp); the full list is in
[sim/README.md](../sim/README.md#the-demo-home-and-its-entity-ids)):

- `switch.wohnzimmer_lampe`, the lamp. It is `light.wohnzimmer_lampe` instead only if the plug's
  consumption type is set to lights (part 2.1, line 15) [HA-SHELLY].
- `sensor.wohnzimmer_lampe_power` (W) and `sensor.wohnzimmer_lampe_energy` (kWh).
- `sensor.wohnzimmer_lampe_voltage`, `_current` and `_temperature`, disabled by default.
- The LED mode, the meter's four problem sensors, the firmware's update entities, and diagnostic
  sensors, among them `sensor.wohnzimmer_lampe_signal_strength`, disabled by default.

If they are named differently, the plug has no name of its own or its output has one (part 2.1,
line 4): use the IDs you see in part 4.

**A repair notice.** If Home Assistant shows "Open Wi-Fi access point on …", the plug's access
point is still on and open [HA-CF]: do part 2.1, line 17.

Leave the entry's option **Bluetooth scanner mode** at **Disabled**, its default [HA-CF]. A plug as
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
| `remote` | no | What the buttons of a Shelly BLU RC Button 4 ZB do: each toggles a lamp of this file. Its guide is [the remote's part of bluetooth-sensors.md](bluetooth-sensors.md#the-lamps-remote-the-shelly-blu-rc-button-4-zb) |
| `id` | yes, per lamp | A lower-case ASCII slug (letters a to z, digits and `_`, not starting with `_`), unique in the file. It names the lamp in the messages |
| `name` | yes, per lamp | A non-empty text, shown on the lamp's tile |
| `entity` | yes, per lamp | The plug's `switch`, or its `light`. Not an entity of the system itself (`switch.cave_…`), not one that another lamp names, and in a home with a garage door not its `relay` or `contact` from `cave/garage.yaml`: a tap on a lamp's tile switches its entity, which for the relay would be a push on the opener's button past every rule of the door ([garage-door.md](garage-door.md)) |
| `room` | no | The `id` of a room of `rooms` in `heating.yaml`: the lamp's tile is also on that room's page, and B3 reads that room's `follows_away`. A room of `watched_rooms` is refused, because it has no page and no `follows_away`: leave `room` out for a lamp there, and its tile is in the rooms view only |
| `off_when_away` | no | `true`, the default, or `false`: whether B3 switches the lamp off when the home becomes away |

Any other key is refused. A lamp without `room` is in the rooms view only, as the winter garden's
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

A file in which no lamp is switched off when the home is away (each with `off_when_away: false`, or
in a room with `follows_away: false`) gets tiles and no automation. `apply` reloads the automations
also after a change of `heating.yaml` alone, because B3 reads the rooms' `follows_away`,
`presence` and `holiday` from it. The update's check of a new release and `cave restore` validate
the applied `lamps.yaml` too ([operations.md](operations.md#how-an-update-works)).

**The tiles.** The dashboard's rooms view has, after **At a glance**, the heading **Lamps** with a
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
another change, and switches off a lamp that is on again by then. A lamp whose plug is unavailable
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

## 6. When a lamp did something unexpected

The two automations of rule B3 are under **Settings**, **Automations & scenes**:

- **Cave: lamps off when the home becomes away**, which acts on the changes of part 5;
- **Cave: a lamp that comes back on while the home is away goes off**.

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
- **A lamp came on by itself:** the system never switches a lamp on. Power came back with
  "restore last" while the home was not away, someone pressed the plug's button, or the plug has a
  schedule or timer after all (part 2.1, lines 11 and 12).

Do not switch an automation off in Home Assistant to keep one lamp on: that takes every lamp out.
Give that lamp `off_when_away: false` and apply.

## 7. Taking the lamps out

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

## 8. The checklist

Work through [the lamps' checklist](hardware-acceptance.md#11-the-lamps) now: each plug's settings
and its Wi-Fi where it is placed, each lamp from the dashboard and the phone, "restore last", and
the home sent away. It is also where what this guide marks as not confirmed is found out.

## What to know afterwards

- **The plug's button** switches the lamp at any time. Hold it only more than a minute after
  plugging the plug in: earlier, 5 seconds reset its network and 10 seconds all its settings
  (part 2.1).
- **A firmware update** can change the plug's settings: install one deliberately, on the plug's
  page or with its update entity in Home Assistant, and do part 2.2 again afterwards. Nothing in
  Home Assistant shows those settings.
- **A plug that is pulled for longer than an hour** raises "Device unavailable". A plug you put
  away on purpose gets the label **Cave ignore** (part 3).

## Sources

Read for this guide on 16 December 2026.

| Tag | Document | What was read |
|---|---|---|
| SG | Shelly, *Shelly Plug M Gen3 User and safety guide*, version 1.0 of 14 November 2025, the English edition attached to the [knowledge base page](https://kb.shelly.cloud/knowledge-base/shelly-plug-m-gen3). Page numbers as printed | 3 (safety information), 4 (identification, the access point's name), 5 (load types, the button, the LED), 6 and 7 (firmware, the web interface at 192.168.33.1, Shelly Cloud optional, Matter), 8 and 9 (specifications, firmware capabilities, the reset) |
| SKB | Shelly knowledge base, [Shelly Plug M Gen3](https://kb.shelly.cloud/knowledge-base/shelly-plug-m-gen3) | Identification, features (Matter; "Scripting (only supported when Matter is not enabled)"), the button, the LED, specifications |
| KB-GEN3 | Shelly knowledge base, [Gen3 devices](https://kb.shelly.cloud/knowledge-base/gen3-devices), the list of web interface guides | One for the Plug S Gen3, none for the Plug M Gen3 |
| SWI-S | Shelly knowledge base, [Shelly Plug S Gen3 web interface guide](https://kb.shelly.cloud/knowledge-base/shelly-plug-s-gen3-web-interface-guide), the sibling plug's | Accessing the page and the Wi-Fi, the output settings (action on power on, consumption type, detach switch, protections, LEDs), actions, schedules, timers, scripts, components, and every item of Settings with the defaults it states |
| API-PLUG | Shelly API, [Shelly Plug M Gen3](https://shelly-api-docs.shelly.cloud/gen2/Devices/Gen3/ShellyPlugMG3) | The components (Switch, PLUGS_UI, Matter, Cloud, BLE, MQTT, Outbound Websocket, scripts), PLUGS_UI's `controls.switch:0.in_mode` `momentary` or `detached` |
| API-SW | Shelly API, [Switch](https://shelly-api-docs.shelly.cloud/gen2/ComponentsAndServices/Switch) | `initial_state` (`off`, `on`, `restore_last`, `match_input`), `auto_on`, `auto_off`, the power-restore delay and its default |
| API-SYS | Shelly API, [Sys](https://shelly-api-docs.shelly.cloud/gen2/ComponentsAndServices/Sys) | `device.name` |
| API-WIFI | Shelly API, [WiFi](https://shelly-api-docs.shelly.cloud/gen2/ComponentsAndServices/WiFi) | `ap.enable`, the open network as the access point's default, the range extender, `sta1` as a fallback |
| API-BLE | Shelly API, [BLE](https://shelly-api-docs.shelly.cloud/gen2/ComponentsAndServices/BLE) | `rpc.enable`; `enable` removed in 2.0.0, scanning started when needed |
| API-AUTH | Shelly API, [Authentication](https://shelly-api-docs.shelly.cloud/gen2/General/Authentication) | The user name `admin`, what stays unprotected |
| API-MATTER | Shelly API, [Matter](https://shelly-api-docs.shelly.cloud/gen2/ComponentsAndServices/Matter) | `enable` |
| HA-SHELLY | Home Assistant, [Shelly integration](https://www.home-assistant.io/integrations/shelly/); the page shows the current release (2026.12, the pinned one) | Discovery, local without a cloud, entity names after the device's name and a channel's, a relay as a light with the consumption type set to light |
| HA-CF | Home Assistant 2026.12.2, `homeassistant/components/shelly`, as `uv.lock` installs it ([on GitHub](https://github.com/home-assistant/core/tree/2026.12.2/homeassistant/components/shelly)) | `config_flow.py` and `strings.json` (the device list with "Enter address manually", the password only with `admin` filled in for generation 2 and later, provisioning over Bluetooth only while control over Bluetooth is on, the option "Bluetooth scanner mode" disabled by default); `repairs.py` (the repair for an open access point); `utils.py` (`is_rpc_channel_type_light`) |
