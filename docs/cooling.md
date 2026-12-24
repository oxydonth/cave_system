# Cooling with the PortaSplit

This guide takes a Midea PortaSplit that already runs on your Wi-Fi through Midea's app to a room
that the system cools by its temperature and a schedule, quietly at night, and not while nobody is
home. It is optional: a home without `cave/cooling.yaml` has nothing of cooling, no entity, no card
and no notification. Why the system behaves as it does is in
[concept section 14](concept.md#14-cooling), the rules C1 to C12 are in
[14.3](concept.md#143-rules), and the reference for the file, the entities, the reasons and the
services is [custom_components/cave_cooling/README.md](../custom_components/cave_cooling/README.md).

**What the system does, and what it leaves to the unit and to you.** The system switches the
unit to cool at a target, or off, and at quiet hours sets its fan to silent and, where the unit has
it, the outdoor unit's silent mode (C2, C6). Everything else is the unit's or yours: its own
regulation towards the target it was sent, the compressor's own protection, the water tank, the
window the refrigerant line passes through, presets such as ECO and sleep, swing, and every change
made at the remote, the panel or the app, which the system leaves alone until it ends (C9). It never
heats with the unit.

**The cloud, once.** Home Assistant talks to the unit on your home network only. The one exception
is part 3: to add the unit, Home Assistant logs into Midea's cloud once with your account and
fetches the unit's token and key, the two values without which the unit takes no command. After
that, nothing of cooling uses the internet, and the unit's own internet access can be blocked
(part 1).

**Sources.** Every statement about the unit, Midea's app and cloud, the FRITZ!Box and Home
Assistant's Midea integration names its source in square brackets, for example [PM 36] for page 36
as printed in the PortaSplit's manual; the list is at the [end](#sources). What no source settles
is marked **not confirmed**: you find it out on your unit, and the
[checklist](hardware-acceptance.md#9-cooling) has a line for it. What the system itself does is
sourced to its rule in the concept and its reference.

Do the parts in order. Nothing in parts 1 to 3 lets the system send the unit anything: the system
sends commands only to a unit named in an applied `cave/cooling.yaml`, which part 4 writes.

## 1. In the FRITZ!Box: a fixed address, and the internet

**The unit on the home network.** The unit joins a 2.4 GHz Wi-Fi with WPA-PSK, WPA2-PSK or
WPA3-SAE [PM 32]. Home Assistant reaches it on TCP port 6444 [CF, the manual form's default] and
finds it by Midea's discovery [CF], so it belongs in your home network, the one the server is in,
not in the guest network. A change of Wi-Fi network means setting it up again in the app
[PM 32].

**A fixed address.** The integration connects to the address it stored when the unit was added. When
it cannot reach the unit at a start, it searches the network for the unit and takes its new address
[HA-INIT], and a known unit that asks the FRITZ!Box for an address is followed to the new one
[CF, `async_step_dhcp`]; otherwise it keeps trying the old one
([concept 14.2](concept.md#142-what-the-system-can-know)). Home Assistant's documentation advises a
DHCP reservation where its search cannot reach the unit [HA-DOC, Troubleshooting]; a fixed address
avoids the question. In the FRITZ!Box: **Heimnetz**, **Netzwerk**, the tab **Netzwerkverbindungen**,
the edit button next to the unit, the tab **Heimnetz**, **IPv4-Adresse dauerhaft zuweisen**, then
**Übernehmen** [AVM-201]. The unit is the device that appeared when you set it up in the app; its
name in the box is whatever its Wi-Fi module reports (**not confirmed** which name that is). Note
the address: part 3 needs it.

**The unit's internet access.** The unit's Wi-Fi module keeps a connection to Midea's cloud by
design. Midea AC LAN's README says that when its internet access is blocked, "the module will
repeatedly restart and probe for connectivity until it can reach Midea Cloud" [MAL]; one owner
reports that his unit leaves and rejoins the Wi-Fi every hour without it [MS-277]. What a blocked
unit may cost, as far as sources say: the app may no longer work away from home, and firmware
updates may no longer download [RP2]. The system needs neither. Firmware cuts both ways: an update
can close a security hole or add a feature (the outdoor silent mode came with one), but it can
also "invalidate tokens, disable the local API" [RP2], and then the unit would have to be added
again through Midea's cloud, which may no longer issue tokens by then (part 3.1). Whether the unit
updates by itself while it has its internet is **not confirmed**; a blocked unit gets an update
only when you unblock it for one. Rafael Pfister, who wrote the most careful guide for
the PortaSplit, advises to set the unit up with the internet, back up the token and key, then
block it and watch it for several days before keeping it so, and not to rule out updates for
good, but to install them deliberately after a backup [RP2].

So: **leave the internet as it is for now**. Midea's app needs it to bind the unit to your account,
and part 3 needs the unit bound. Block it only after part 3 has succeeded and the checklist's parts
[9.1 to 9.3](hardware-acceptance.md#9-cooling) went as expected, and then do its part
[9.4](hardware-acceptance.md#94-the-unit-without-the-internet) over a day. To block it:
**Internet**, **Filter**, the tab **Kindersicherung**, and **Sperren** next to the unit; the same
place unblocks it [AVM-8]. Whether the system rides the hourly drop out without a notification is
**not confirmed**. In the tests, a unit that falls silent without closing its connection is not
noticed for about two minutes, so a shorter silence passes unseen; a notification comes only after
15 minutes unreachable
([devices.md](devices.md#midea-portasplit-and-portasplit-cool-air-conditioner); C8). Whether the
unit closes its connection when it drops off is **not confirmed**; if it does, or if its module
restarts and the connection is gone, Home Assistant shows it unavailable and connects again after
5 seconds, then after longer waits
([concept 14.2](concept.md#142-what-the-system-can-know)). Either way the system waits two minutes
(`confirm_timeout`) after the unit is back before it sends anything (C8).

Never forward a port of the FRITZ!Box to the unit: anyone who has its token and key and reaches it
on the network can control it [RP2].

## 2. In Midea's app: the unit's own timers and schedules off

Midea's manual calls the app "SmartHome" [PM 25, 32]; in the app stores it is MSmartHome. It
offers schedules that "Turn the air conditioner on or off at a specified times" [PM 33], saved in
the app and toggled in its **Schedules** menu [MSH 15, 16]. The unit also has a timer of its own
on the remote and the panel, which switches it on or off after up to 24 hours [PM 31].

**Switch off every schedule of the unit in the app, and do not use the timer.** The system is the
only scheduler, for the same reason the FRITZ!Box's timetable is kept neutral for the heating
([pairing.md](pairing.md#give-it-a-timetable-that-changes-nothing)): two schedulers fight. To the
system, whatever the app's schedule or the timer does is a change at the unit by a person
([concept 14.2](concept.md#142-what-the-system-can-know)): the system then leaves the unit alone for
up to six hours (C9), and a schedule that switches the unit off while the system cools also brings
the notification that the unit stopped (C12).

Before part 3, **close the app** on every phone. Home Assistant's documentation says that Midea
devices typically accept only one local connection at a time and that the setup fails while
another app is connected [HA-DOC, Troubleshooting].

## 3. Add the unit in Home Assistant

What follows is the setup as Home Assistant 2026.12.2 with `midea-local` 15.5.0 behaves, read in
its config flow [CF] and the cloud client [ML]; the names in bold are the ones the flow shows. A
later Home Assistant may differ: the document check of this repository fails when the pinned
version changes, so that this part is read again.

### 3.1 What goes to Midea, and what Home Assistant keeps

**To Midea's cloud:** once, your account name and password, a request for the list of your
account's appliances (for the unit's name and model number), and the unit's appliance ID with the
request for its token and key [CF, ML]. Home Assistant does not store your account or password:
they live only while the setup runs [CF].

**In Home Assistant:** the Midea integration's entry holds the unit's name, appliance ID, type,
protocol, address, port, model, subtype, MAC address and serial number, and its token and
key [CF, the entry's data]. Home Assistant keeps entries in
`/var/lib/cave/homeassistant/.storage/core.config_entries` on the server [HA-CE]. The integration's
diagnostics download leaves out the token, key, MAC address and serial number [HA-DIAG]; the file
itself does not.

**The token and key do not expire.** Concept section 14.1 and [RP2] say so. There is no documented
way to get them from the unit itself [RP2]. Midea may stop issuing them [MAL]. Removing the unit
from your Midea account, resetting it to factory settings or replacing its Wi-Fi module needs a new
token [RP2]: do none of these once it works. A firmware update of the unit can also "invalidate
tokens" [RP2]: install one deliberately, after a backup, and do the checklist's
[9.1](hardware-acceptance.md#91-the-unit-in-home-assistant) afterwards (part 5).

### 3.2 Which account

Use your own MSmartHome account, the one the unit is bound to in the app. The flow offers
two ways to log in:

- **Preset cloud credentials**, the default: an account built into `midea-local` on the cloud
  **NetHome Plus** [ML]. The flow offers it as the default, and a comment in Home Assistant's
  code says it "is usually enough to retrieve most data" [CF]. Midea AC LAN's README, changed on
  3 December 2026, says instead that NetHome Plus "cannot retrieve
  Tokens for now", that "the preset account has no appliances bound to it", and that Midea issues
  tokens "only through a personal account containing a valid Midea appliance" [MAL]. Which is
  right for your unit is **not confirmed**.
- **Your account credentials**, with the cloud **Server** your app uses. For MSmartHome that is
  **SmartHome** [ML; MAL; RP1]. The form's default is **NetHome Plus** [CF, ML]: change it.

If your MSmartHome account was migrated from another Midea app rather than registered new, Midea
AC LAN's README says it "cannot retrieve appliance Tokens" [MAL]; whether that holds for Home
Assistant's integration is **not confirmed**.

### 3.3 The steps

1. **Settings**, **Devices & services**, **Add integration**, **Midea** [HA-DOC].
2. The menu **Set up Midea** offers three ways [CF]. Take **List all appliances only** first: it
   searches the network and shows a table with each appliance's code, type, address and serial
   number, and asks no cloud. Your unit should be there, of type `AC`, with the fixed address of
   part 1; note its appliance code. Close the table with **Submit**, which returns to the menu.
3. Take **Search automatically**. Under **IP address** the form says `auto`; type the unit's
   fixed address instead, so that the search asks only the unit [CF].
4. **Select a discovered device**: **Device** shows the appliance code and "Air Conditioner".
   **Submit**. A unit of protocol version 3, which a PortaSplit is
   ([concept 14.1](concept.md#141-hardware-and-path)), now needs the cloud [CF].
5. **Authentication**: under **Login mode** choose **Your account credentials** (not the default
   **Preset cloud credentials**). **Submit**.
6. **Cloud login**: **Account** (the e-mail address of your MSmartHome account), **Password**, and
   **Server**: **SmartHome**. **Submit**. The form says that the Midea cloud supports passwords
   of up to 20 characters [CF-STRINGS].
7. The flow logs in, reads the name and model number your account has for the unit, asks the
   cloud for the unit's token and key, and tries each pair it got, together with a well-known
   default pair built into `midea-local`, against the unit itself; the first the unit accepts is
   kept [CF, ML]. The entry is created and named as the unit is named in your app [CF, ML]. That
   name makes the entity IDs: a unit called "PortaSplit" in the app becomes `climate.portasplit`
   and `switch.portasplit_outdoor_silent_mode`. (The demo's unit, added by hand, is named "Air
   Conditioner", which gives `climate.air_conditioner`;
   [sim/README.md](../sim/README.md#the-demo-home-and-its-entity-ids) lists every entity under
   that name.) A unit added with **Preset cloud credentials** or by **Configure manually** gets
   that name too, because only your own account lists your unit [CF, ML]. Look the IDs up on the
   device's page before part 4, and whenever the unit is added again: `unit` and `silent_switch`
   in `cooling.yaml` must name them.

**What happens when something fails.** The flow's own messages are quoted [CF, CF-STRINGS]:

- **The login is refused.** The form comes back with "Could not log in to the selected cloud
  server" or the cloud's own reason, among them "This account is not registered on the selected
  cloud server. Choose the server where the account was created." (the wrong **Server**), "Too
  many failed sign-in attempts. Wait about five minutes before trying again." and "The Midea cloud
  account has too many active sign-ins. Sign out of the Midea app on other devices and try again."
  Correct it and submit again.
- **Your account logs in but no pair works.** Then the flow logs into the preset account by
  itself and asks again, without the default pair. If that fails too, you are back at **Select a
  discovered device** with "Could not get a valid token and key from the cloud" or the cloud's
  reason, and the next **Submit** asks for the **Login mode** again. The reason shown can be the
  preset account's, not yours: "This Midea cloud account is not authorized for this device. The
  device is registered to a different account." after this fallback says nothing about your own
  account, and neither does "Could not log in with the preset account", which the form can show
  although you chose your own account: it means the automatic fallback could not log in.
- **You chose the preset account and it fails:** "Could not log in with the preset account" or the
  cloud's reason, and the **Authentication** form comes back to choose again.
- **Configure manually** with **Token** and **Key** left empty asks only the preset account,
  never yours [CF]. Do not use it to get a token. With both filled in it asks no cloud at all
  (below, [The way back](#34-the-way-back-without-midea)).
- "Could not connect with the provided configuration": the unit refused the connection. Close the
  app on every phone (part 2) and try again [HA-DOC, Troubleshooting].

**If no token comes back at all.** This is
[concept 14.6, question 1](concept.md#146-what-the-owner-still-decides). Check that the **Server**
is **SmartHome**, that the account is the one the unit is bound to in the app, and try once with
**Preset cloud credentials**. A new MSmartHome account with the unit added to it again is Midea AC
LAN's advice for a migrated account [MAL]; adding the unit again resets its Wi-Fi setup [PM 32], and
whether it then gets a token from Home Assistant's integration is **not confirmed**. If nothing
works, the unit cannot be added to Home Assistant's integration, and the system cannot cool with it.
The remaining way is a board that takes the place of the unit's Wi-Fi module, which means opening
the unit ([concept 14.1](concept.md#141-hardware-and-path)): that is a work package of its own, and
the owner decides whether to plan it.

**When it worked:** look at the device's entities: the climate entity with its modes, the
`switch.…_outdoor_silent_mode`, the indoor temperature and the others. Home Assistant shows the
outdoor silent switch for every Midea air conditioner, also one that has no outdoor silent mode
[HA-SW; found by work package 25]; whether yours has it is checked in
[9.3](hardware-acceptance.md#93-each-rule-once-on-the-real-unit). The PortaSplit has it from a
firmware of January 2026 on [RP2], which is **not confirmed** for your unit.

**If the address changes.** Should it change although part 1 fixed it, the entry's menu has
**Reconfigure**, which asks for the new **IP address** and checks that the same unit answers there
[CF].

### 3.4 The way back without Midea

Every `cave backup` archives Home Assistant's state, `.storage/core.config_entries` with it
([operations.md](operations.md#cooling-during-updates-backups-and-restores)). **So every backup
contains the unit's token and key.** That is why an archive is as secret as a password (it is
written with mode 0600). It is also the way back if Midea stops issuing tokens: a restore brings
the entry back whole, on this server or a new one, and the unit works without the cloud, as long
as its token is still valid, that is until the unit is reset, removed from your account, or a
firmware update invalidates it (part 3.1).

Keep the first archive written after this part somewhere safe, off the server: `cave backup` keeps
only the newest 14 (`CAVE_BACKUP_KEEP`, [operations.md](operations.md#backups)). The token does
not change, so that archive stays a way back for as long as the token is valid.

If the entry itself is ever lost, take the values from a backup's `core.config_entries` (the
entry of the domain `midea`) and add the unit with **Configure manually**: **Device ID**, **Type**
(**Air Conditioner**), **IP address**, **Port** (6444), **Protocol** (3), **Model**, **Subtype**,
**Token** and **Key**, each as the backup has it [CF]. With token and key given, the flow asks no
cloud [CF]. The entry is then named "Air Conditioner" (part 3.3, step 7): check the entity IDs
against `cooling.yaml`. Never copy the token or key into a message, an issue or a chat: with them
and access to your network, anyone can control the unit [RP2].

## 4. Describe the cooled room and apply

**The schedules.** Make two schedule helpers: **Settings**, **Devices & services**, the tab
**Helpers**, **Create helper**, **Schedule** [HA-SCHED]. One for when the room may be cooled (for
example "Bedroom cooling", every day 14:00 to 23:00), one for quiet hours (for example "Bedroom
quiet", 22:00 to 07:00). A schedule is `on` during its blocks [HA-SCHED]. Name them in English
words, so that the entity IDs are plain: `schedule.bedroom_cooling`, `schedule.bedroom_quiet`.
Look the IDs up in the helper's settings. Quiet hours outside the cooling schedule do nothing:
the unit is off then.

**Which temperature decides** (C3,
[concept 14.6, question 4](concept.md#146-what-the-owner-still-decides)):

| Choice | In the file | What it is |
|---|---|---|
| The unit's own reading | nothing: leave `temperature_sensor` out | Measured at the indoor unit, near the floor; while the unit cools it may read lower than the rest of the room ([concept 14.2](concept.md#142-what-the-system-can-know)). The default |
| The FRITZ! thermostat of that room | `temperature_sensor: sensor.schlafzimmer_heizung_temperature` for a thermostat named "Schlafzimmer Heizung" ([sim/README.md](../sim/README.md#the-demo-home-and-its-entity-ids)) | Next to the radiator, which is cold in summer, in steps of 0.5 K, and some minutes old ([concept 14.2](concept.md#142-what-the-system-can-know)) |
| A room sensor | its temperature entity, for a FRITZ!Smart Control 440 named "Schlafzimmer" `sensor.schlafzimmer_temperature` ([devices.md](devices.md#fritzsmart-control-440-room-temperature-and-humidity)), or a [Bluetooth sensor](bluetooth-sensors.md) | Better than both. A sensor that has not reported for three hours counts as stale, and the unit's reading decides meanwhile, with a notification (C3, C12) |

**The heating room.** Name the heating room the unit stands in under `heating_room`. Then the room
cools only while that room's heating is switched off, by summer or in the UI, and each of its
thermostats has confirmed off (C1). Without it, the whole home's heating has to be off.

**Presence.** Cooling uses the heating's presence: the phones listed under `presence` in
`heating.yaml` ([phone-and-remote.md](phone-and-remote.md#34-tell-the-heating)). Without them the
home always counts as occupied and cooling ignores presence (C7). Listing them also turns on the
heating's away setback in winter
([concept 14.6, question 7](concept.md#146-what-the-owner-still-decides)).

**The file.** On the server, as the service user:

```sh
sudo -u cave editor /var/lib/cave/homeassistant/cave/cooling.yaml
```

For a unit named "PortaSplit" in the app, standing in the bedroom of
[the FRITZ! home's `heating.yaml`](pairing.md#a-home-with-fritz-thermostats-only), with the unit's
own reading and no silent switch yet:

```yaml
version: 1
rooms:
  - id: bedroom
    name: Schlafzimmer
    unit: climate.portasplit
    target: 25
    heating_room: bedroom
    schedule: schedule.bedroom_cooling
    quiet_schedule: schedule.bedroom_quiet
```

Use your unit's and helpers' IDs. Leave `silent_switch` out until
[9.3](hardware-acceptance.md#93-each-rule-once-on-the-real-unit) shows that the unit keeps the
outdoor silent mode: a switch the unit does not keep leaves the system's command unconfirmed, and
after two resends the unit counts as `unresponsive`, with a problem and a notification (C10).
Then add `silent_switch: switch.portasplit_outdoor_silent_mode` and apply again.

```sh
cd /opt/cave
sudo -u cave ./cave apply
```

`apply` validates the file against `heating.yaml`, names every error by its room and key, and
changes nothing while it is invalid; then it stores the applied copy, generates the cooling card on
the heating dashboard and reloads `cave_cooling`
([README](../custom_components/cave_cooling/README.md#the-file-cavecoolingyaml)). Each room has
`climate.cave_cooling_bedroom` (its target and its off switch),
`sensor.cave_cooling_bedroom_reason`, `binary_sensor.cave_cooling_bedroom_problem` and
`button.cave_cooling_bedroom_resume`. The unit's own climate entity (`climate.portasplit`) is then
hidden in the dashboards Home Assistant generates, so that its Climate page shows the room once;
it still takes every command, and its device page still lists it. Shown again in its settings
(**Visible** on), it stays shown
([README](../custom_components/cave_cooling/README.md#the-entities)).

**What the rules mean at home** ([concept 14.3](concept.md#143-rules)):

- **The target** is 25 °C at first; change it on the card. Cooling starts once the deciding
  temperature has been at 25.5 °C or more for five minutes, and ends at 24.5 °C (C4). While it
  cools, the unit is sent 24 °C, one degree below, because it regulates on its own sensor (C4).
- **Never against the radiators** (C1). In spring, while the heating still runs, the room does not
  cool: switch the heating's home mode to `off` first, or let the summer mode do it
  ([concept 5.7](concept.md#57-outdoor-temperature-and-the-automatic-summer-mode)).
- **Cool or off** (C2): never heat, auto, dry or fan only.
- **The compressor rests** (C5): a run lasts at least ten minutes, the unit stays off at least five,
  and the system starts it at most four times an hour.
- **The schedule** (C6): outside it the unit is kept off. In quiet hours, while it cools, the fan
  goes to silent, and back to what it was afterwards unless you changed it meanwhile.
- **Nobody home** (C7): cooling ends once the heating's presence says so, after its away delay,
  and not before the run's ten minutes are over.
- **A change at the unit is yours** (C9), see part 5.
- **Nothing is notified** when cooling simply starts or ends (C12).

## 5. Living with it

**A change at the remote, the panel or the app** (C9). Switching the unit on or off, changing its
mode or its target there is yours: the system sends the unit nothing until the earliest of six
hours later, the next change of the room's schedule, the **resume** button on the card, or the
room switched off on the card. The card shows until when. Fan, swing and presets changed at the
unit start no such hold and are left as you set them. Home Assistant sees the change at once when
the unit reports it by itself, otherwise within 30 seconds
([devices.md](devices.md#midea-portasplit-and-portasplit-cool-air-conditioner)); the checklist
measures it on your unit.

**The resume button** ends that hold now, and tries a unit again that did not confirm or that Home
Assistant refused; the rules apply again, with the compressor's rest (C5, C9).

**Why the room does not cool.** The card's reason says it
([README](../custom_components/cave_cooling/README.md#the-entities)). `heating` means a radiator
that could warm the room is not confirmed off (C1). For that, the heating's home mode has to be `off`
(the tile under "Who is home" on the dashboard), or, with `heating_room`, that room's reason
`summer` or `room_off` (the list on the room's page). A FRITZ! thermostat can take 20 minutes and
more to confirm ([concept 5.5](concept.md#55-how-thermostats-are-driven)); until
then the room waits. A thermostat with flat batteries, or one the FRITZ!Box's own summer mode or
key lock refuses, keeps the room from cooling for as long as that lasts, and the notification
names it with what to check (C12). `away`, `schedule`, `override`, `protection` and the others are
in the README.

**What the notifications mean** is in
[dashboard-and-notifications.md](dashboard-and-notifications.md#what-notifies-and-when), with the
title "Cooling".

**A full water tank.** The unit stops by itself and shows P1 or EH44 when it needs to be drained:
put a shallow container under it, remove the drainage plug at its back, let the water out, put
the plug back and start the unit again [PM 36]. The system cannot see why the unit stopped
([concept 14.2](concept.md#142-what-the-system-can-know)): to it, the unit was switched off by a
person. While it was cooling, you get "…: the air conditioner stopped while the system was
cooling, by itself or by a person. If nobody switched it off, its water tank may be full (P1 or
EH44 on its display)." After draining, press **resume** on the card. What the unit reports while
its tank is full is **not confirmed**: if it reports as before, cooling, there is no notification,
and only the room getting warm shows it.

**When the night is cooler.** With `summer_hints` in `heating.yaml`, an evening on which the unit
cools although it is cooler outside (the room 22 °C or warmer) brings "Switch the cooling off on
the dashboard first, then open the windows"
([concept 5.15](concept.md#515-summer-hints), E17). Nothing is switched for you. Switched off on
the card, the room stays off until you switch it on again; switched off at the remote, the hold
above ends by itself and the system may cool again, with the windows still open. A unit started at
the remote while its room is already off on the dashboard is switched off by choosing "off" there
once more.

**The window stays ajar.** The refrigerant line passes through a window or door, held with a
window lock or a sealing cloth [PM 17, 20, 22]. Cooling has no window pause: the window it would
watch is the one that has to stay open ([concept 14.3](concept.md#143-rules)). If the unit stays
installed into the heating season and that window has a contact under the heating's `windows:`,
the heating's window pause holds the room's radiators off. Take the line out and close the window
before you heat.

**Presets at the unit.** While ECO, sleep or another preset is on, the system sends only on and
off, no target (C4). In cooling, ECO sets 24 °C; the manual says once that the target cannot then
be set below 24 °C [PM 30] and once that setting it below 24 °C ends ECO [PM 26]. Sleep moves the
target hour by hour [PM 31].

**Half degrees.** The system sends whole degrees (`unit_step: 1`) until the checklist shows that
your unit keeps a half degree (C4); one report says a PortaSplit turns 23.5 into 24 [I-194444].

**Commands close together.** Home Assistant's integration loses a command sent right after
another to a PortaSplit; the report was still open on 6 December 2026, and its reporter said that a
pause of 10 seconds between them helps [I-195799]. The system waits at least `command_spacing`
(5 seconds) between commands (C10). If the checklist shows that 5 seconds are not enough, set
`command_spacing: 10` under `timing:` and apply.

**The unit's firmware** can change what it offers: the January 2026 firmware added the outdoor
silent mode, which is reported to make the outdoor unit about 6 dB quieter [RP2]. A firmware
update could also change its local protocol, or invalidate its token [RP2] (part 3.1). Install
one deliberately, after a `cave backup`, and do the checklist's
[9.1](hardware-acceptance.md#91-the-unit-in-home-assistant) again afterwards. A unit whose internet
is blocked has to be unblocked for it (part 1).

**Midea's app** keeps working for you while the unit has its internet access. Whatever you do
there counts as a change at the unit (C9).

**What it costs.** The costs view can show the unit's electricity per day, month and year, from
its own energy counter, and what a warmer cooling target would have saved: add `cooling` to
`cave/costs.yaml` as [costs.md](costs.md#11-what-the-cooling-costs) describes. Until the
checklist's point "The energy counter against a meter" (part 6) has compared the counter with a
metering plug, every figure is labelled unverified: which format Home Assistant reads your unit's
counter in is not known
([concept 15.5](concept.md#155-what-the-system-can-know-about-cooling)).

## When it needs care

The system counts the hours the unit is on, in any mode, because the fan draws air through the
filter in each, and reminds you after real use: "Schlafzimmer: the air conditioner was on for 200
hours since this count began. Clean the filter." Add it under the room and apply:

```yaml
    care:
      - id: filter
        task: Luftfilter reinigen
        every_hours: 200
```

**Where the number is:** in the manual's chapter on care or cleaning, under the maker's name and the
exact type from the rating label. Where the manual gives weeks, count a usual week's hours once and
multiply. Where it says "when needed", choose a number, look at the part at the first message and
correct it. A unit that shows its own reminder needs no entry. There is no default.

The count starts at zero the first time the entry is there, so clean the part once and press
**Done**. Time counts from one look at the unit to the next (at every report and at least every 15
minutes), at most 30 minutes at a time; while the unit cannot be reached or Home Assistant is
stopped nothing counts. After some days, compare the hours with the unit's history in Home
Assistant. The message comes at the number, again after as many hours more, and only from 08:00
until before 21:00. **Done** asks on the card first, begins the count at zero and removes the
message; there is no undo. It only tells: the unit is never switched or held because of it.

**Before you go back to an older release by hand,** take every `care` out of `cooling.yaml` and
apply: an older release refuses the whole file, so there would be no cooling.

## 6. Do the checklist

Work through [the cooling checklist](hardware-acceptance.md#9-cooling) now: the unit's entities and
what it reports, compared with what the tests assumed, and every rule once on the real unit. Then,
if you want the unit off the internet, block it (part 1) and do its last part.

## Sources

Read for this guide on 6 December 2026, unless the tag says otherwise.

| Tag | Document | What was read |
|---|---|---|
| PM | Midea, *PortaSplit User Manual* (English), CS035UI-CSP, 2024.03.30: [PDF](https://www.midea.com/content/dam/midea-aem/nl/nl-en/air-solutions/air-conditioning/portasplit/portasplit/Portasplit-User-Manual-ENG.pdf). Page numbers as printed | 13 (operating ranges), 17, 20, 22 (window lock, sealing cloth), 25 to 31 (modes, ECO, sleep, timer, silent), 32 and 33 (the app, Wi-Fi, scheduling), 36 (troubleshooting: the protection of up to 3 minutes, P1 and EH44) |
| MSH | Midea, *MSmartHome Air Conditioner and Dehumidifier Instructions*, version A-03-2023, for the US: [PDF](https://www.midea.com/content/dam/midea-aem/us/msmarthome/updated-rac-user-manual/MSmartHome-AC-and-Dehum-Instructions.pdf). Not specific to the PortaSplit | 15 and 16 (Schedules) |
| CF | Home Assistant 2026.12.2, [`components/midea/config_flow.py`](https://github.com/home-assistant/core/blob/2026.12.2/homeassistant/components/midea/config_flow.py), identical to the copy `uv.lock` installs | `async_step_user` (the menu), `async_step_list`, `async_step_search`, `async_step_auto` (the two phases with your account and the preset one), `async_step_auth_method`, `async_step_login_credentials`, `_check_key_from_cloud`, `async_step_manually` (empty token: preset only), `_async_create_midea_entry` (the entry's data and name), `async_step_reconfigure`, `async_step_dhcp` |
| CF-STRINGS | The same version's [`strings.json`](https://github.com/home-assistant/core/blob/2026.12.2/homeassistant/components/midea/strings.json) | `config` (step titles, fields, menu, errors) and `selector.login_mode` |
| HA-INIT | The same version's [`__init__.py`](https://github.com/home-assistant/core/blob/2026.12.2/homeassistant/components/midea/__init__.py) | `async_setup_entry`: the search for a unit that moved; no cloud after setup |
| HA-SW | The same version's [`switch.py`](https://github.com/home-assistant/core/blob/2026.12.2/homeassistant/components/midea/switch.py) and [`utils.py`](https://github.com/home-assistant/core/blob/2026.12.2/homeassistant/components/midea/utils.py) | `out_silent` for every air conditioner; the entities removed by capability, of which it is not one |
| HA-DIAG | The same version's [`diagnostics.py`](https://github.com/home-assistant/core/blob/2026.12.2/homeassistant/components/midea/diagnostics.py) | What the diagnostics leave out |
| HA-CE | Home Assistant 2026.12.2, [`config_entries.py`](https://github.com/home-assistant/core/blob/2026.12.2/homeassistant/config_entries.py) | `STORAGE_KEY = "core.config_entries"` |
| ML | `midea-local` 15.5.0, [`midealocal/cloud.py`](https://github.com/midea-lan/midea-local/blob/v15.5.0/midealocal/cloud.py), identical to the copy `uv.lock` installs | `SUPPORTED_CLOUDS` (NetHome Plus the default, SmartHome the MSmartHome cloud), the preset account, `DEFAULT_KEYS`, `get_cloud_keys`, `list_appliances` of the SmartHome cloud (the name) |
| HA-DOC | Home Assistant, [the Midea integration](https://www.home-assistant.io/integrations/midea/); the page shows the current release (2026.12, the pinned one) | Setup, the cloud only for the token and key, Troubleshooting (one local connection, the changed address, a DHCP reservation) |
| HA-SCHED | Home Assistant, [Schedule](https://www.home-assistant.io/integrations/schedule/) | Creating the helper, its states |
| MAL | Midea AC LAN, [README](https://github.com/wuwentao/midea_ac_lan) on `main`, last changed on 3 December 2026 | The Wi-Fi module and a blocked internet; the token services (personal account, NetHome Plus, the preset account, migrated SmartHome accounts, possible closing) |
| MS-277 | midea-msmart, [issue 277](https://github.com/mill1000/midea-msmart/issues/277), open, July 2026 | A unit without internet leaves and rejoins the Wi-Fi every hour (one owner's report) |
| RP1 | R. Pfister, [Midea PortaSplit in Home Assistant: Setup and Dashboard](https://rafaelpfister.ch/en/blog/midea-portasplit-home-assistant-setup-and-hardening), 24 July 2026, with Midea AC LAN v2026.9.2 | The server SmartHome for an MSmartHome account; a DHCP reservation |
| RP2 | R. Pfister, [Securing Midea PortaSplit in Home Assistant: Token, Key, and Home Network](https://rafaelpfister.ch/en/blog/midea-portasplit-home-assistant-integration), updated 25 October 2026 | Token and key (from the cloud only, not expiring, what needs a new one, treated as passwords), blocking the internet and what it costs, no port forwarding, the firmware of January 2026 |
| AVM-201 | FRITZ!, knowledge base 201 for the FRITZ!Box 6660 Cable, [Netzwerkgerät immer die gleiche IP-Adresse zuweisen](https://fritz.com/apps/knowledge-base/FRITZ-Box-6660-Cable/201_Netzwerkgerat-immer-die-gleiche-IP-Adresse-von-FRITZ-Box-zuweisen-lassen); no date or FRITZ!OS version shown | The menu path |
| AVM-8 | FRITZ!, knowledge base 8 for the FRITZ!Box 6660 Cable, [Internetnutzung mit FRITZ!Box-Kindersicherung einschränken](https://fritz.com/apps/knowledge-base/FRITZ-Box-6660-Cable/8_Internetnutzung-mit-FRITZ-Box-Kindersicherung-einschranken); no date or FRITZ!OS version shown | Blocking one device, the guest network |
| I-194444 | Home Assistant core, [issue 194444](https://github.com/home-assistant/core/issues/194444), open | A half degree rounded up on a PortaSplit |
| I-195799 | Home Assistant core, [issue 195799](https://github.com/home-assistant/core/issues/195799), open; the reporter still saw it with 2026.12.0 | Commands in quick succession lost; 10 seconds between them help |
