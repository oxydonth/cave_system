# WP103 — Guest mode

**State:** partly built: steps 1 and 3 are built (concept section 5.19), step 2 is not. Planned on 24 December 2026, revised the same day after a review. Three steps, one pull request each; every step can be installed without the later ones.

**Depends on:** 42, 66, 82, 90, 102

**Reads:** 5.1, 5.2, 5.3, 5.4, 5.5, 5.9, 5.10, 5.11, 5.14, 5.15, 5.17, 5.18, 6, 10, 14.3, 18.3, 18.4, 20.3, 21.2, 23.2; step 1 changes 5.1 to 5.5, 5.10, 5.11, 5.18, 6, 14.3, 18.3, 20.3 and 23.2, step 2 changes 5.1 and 5.3, step 3 changes 5.1 and 10

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, who looks for a guest left in the cold or the dark, for an empty home that stays heated without anybody being told, and for a home without the setting in which anything changes. **Why this level:** One condition in one place, but nearly everything that follows presence depends on it

**Goal.** While a guest stays, the home does not shut down when the residents leave. One switch does it.

**Is it worth it?** Step 1: yes, for a home where guests stay while the residents go out or away. A home where that happens twice a year gets most of it today, without any code ("Without building anything"). Step 2 pays only when the residents are away for days. Step 3 helps somebody who forgets to switch it on.

## Background, read in the code

- **One entity carries presence.** `binary_sensor.cave_home_occupied` is `off` once every entity of `presence` has said "not home" for `away_delay` (`AwayTracker`, `cave_heating/logic.py`). Two more states shut things down whoever is there: the home mode `away` ("Leaving now") and a holiday.
- **A `presence` entity may be of any domain;** anything but a zone, person or tracker is home while it is `on` (`presence_of`).
- **A room with `follows_away: false`** keeps its schedule while the home is away and on holiday. Its schedule can be a guest switch, as in the concept's example.
- **An `input_boolean` restores only on or off** (`input_boolean/entity.py`, Home Assistant 2026.12.2), so how long guest mode has been on must be kept by the system. The nightly update restarts Home Assistant.

**Everything that follows presence, the home mode or the holiday**

| What | When the residents leave, today | With guest mode |
|---|---|---|
| Rooms (rows 5 and 6, `cave_heating`) | Away temperature after the away delay; no pre-heat | Schedule and pre-heat as with somebody home; step 2 lets chosen rooms cool down |
| An override set while the home is away (5.3) | Waits until somebody is home | Ends at the next schedule change |
| A room with `follows_away: false` | Keeps its schedule | The same |
| "Leaving now" (home mode `away`) | Away at once | Refused with a sentence (G5); hidden on the start view, still shown on the wall card |
| Holiday (rows 4b and 4c, H2 to H7) | Every room to 8 °C, then the warm-up to 26 °C, also with somebody home | Waits as "planned" (G6) |
| Airing reminder, summer hints, dry air (A1, E13, DA6) | Nothing while away or on holiday | As with somebody home, to the residents' phones |
| Window reminder and guess (W3, W16) | Go on | The same |
| Message at leaving (W6), note at leaving (J1 to J16) | Come once | Not while guest mode is on, but one message says that it is on (G9); the note comes when guest mode ends and nobody is home (G8) |
| Cooling (C7) | Stops | Goes on by its schedule |
| Lamps off (B3), a lamp that comes back on (B3) | Off once; off again | Neither |
| Dusk lamps (B9) | Do not go on | Go on at dusk; switching guest mode on lights none (G7) |
| Lived-in look (B17) | Only on holiday in an empty home | Not |
| Camera (C1, C4) | Begins to watch, and tells of movements | **Does not watch** |
| Camera cards on the start view, the wall card's camera buttons | Shown | Hidden while the camera does not watch; the live picture stays on "More" |
| TV music (F8, F9, F11) | Ends when the home becomes away; starts at an arrival | Goes on; starts at no arrival |
| Bins (T4) | Silent during a holiday | Told, because the holiday waits |
| A TV automation made by hand | Off, if it listens to the entities above | Not switched off; one that listens to the phones themselves has to listen to `binary_sensor.cave_home_occupied` instead |
| "Device unavailable" (attribute `presence`) | Watches the listed phones | The same |
| Costs, the comparison before and after a change | Days in `away` or `holiday` are told apart | Guest days count as days at home |

**What does not read them, and so does not change:** the garage door (it has phones and an arrival entity of its own), the laundry and the dryer's messages, batteries, "Heating problem", weather warnings, parcels, backups, updates, the alarms of a silent server or home (99, 101).

## Without building anything

`presence` accepts the guest switch today: one more line in `heating.yaml`, then `./cave apply`.

```yaml
presence:
  - device_tracker.phone_a
  - input_boolean.guest_mode
```

While the switch is on, the home counts as occupied, with every effect of the table that hangs on presence alone: rooms, lamps, cooling, camera, the messages at leaving. What it does not do is why step 1 exists:

- "Leaving now" and a holiday still shut everything down, and a holiday can begin by itself from the calendar;
- switched on in an empty home in the evening, it is an arrival: dusk lamps go on, and the TV's music may start unless the switch is also a room's schedule;
- nobody is told that it is on.

## Decided

- **Guest mode counts as presence,** decided in `cave_heating`. Every other part follows without knowing of it. Rejected: a condition in each consumer; a new feature would forget it.
- **It reads one helper that the household names,** and the same helper may be a room's schedule. So a home with a guest room keeps its one switch. Rejected: a new switch of the system (two that can contradict each other); taking any room's `input_boolean` schedule as guest mode by itself (a home that updates would change without being asked).
- **"Leaving now" and a holiday give way,** because each would leave a guest in the cold. Rejected: a fourth home mode, which every automation and card would have to learn.
- **It never ends by itself.** Two messages come instead (G9, G10). Rejected: an end date (a guest who stays a day longer loses heat and light); an automatic end after some days (the same, later).

## Step 1: the switch

**Configuration,** an optional block in `heating.yaml`:

| Key of `guest_mode` | Meaning |
|---|---|
| `entity` | Required: an `input_boolean`, no entity of the system's own (`cave_...`). It may be a room's `schedule`. It may not stand in `presence` as well; the error says to take it out there. |
| `remind_after` | `3`: days from 1 to 14, for G10. |
| `recipients` | As the airing reminder's: notify actions that each get the messages; without it, the phone of the helper. |

Without the block nothing changes, also where a guest switch is a room's schedule. The block needs neither `presence` nor `holiday`.

**From the line in `presence` to the block:** install the release first; it alone changes nothing. Then, in one edit, take the helper out of `presence` and add the block, and run `./cave apply`, also while the helper is on.

**Rules**

- **G1 It only holds back.** Guest mode switches no device. While it is on, the home is not set back; what a schedule, a pre-heat, the cooling or the dusk rule then does is what it does with somebody home. It comes after the summer mode, a room that is off, a window pause, a boost and an override, and changes only rows 4b, 4c and 5 of the decision table.
- **G2 It counts as presence.** While it is on, `binary_sensor.cave_home_occupied` is `on`. When it goes off with every entity of `presence` gone, the away delay begins at that moment, so a switch pressed by mistake costs nothing if it is put back within it. Without `presence` the home counts as occupied, whether guest mode is on or off: the helper is never one more reading beside an empty list. The attribute `presence` does not name the helper: it is no person.
- **G3 The residents are counted apart.** A second `AwayTracker` over `presence` alone says since when they have been gone; its start is in the state file. G6, G9 and step 2 read it. It reads the entities by section 5.4. Without a stored start it takes over `nobody_home_since`; if that is empty too and everybody is gone, it counts from now, and until a phone has said "home" this absence counts as complete for H5, and G9 sends nothing for it. Without `presence`, H5 knows nobody who comes home, as today.
- **G4 A lost helper keeps its last reading,** for as long as it is gone, also across a restart. It is a person's choice and does not grow old as a phone's reading does. The reading belongs to the entity named in the block: another `entity` starts without one, and without one it counts as off. A helper that does not exist raises a repair notice; if its last reading was `on`, the notice says that guest mode is still on, and to restore the helper or take out the block.
- **G5 The home mode `away` and guest mode exclude each other.** While it is on, `away` is refused: "Guest mode is on, so the home stays as it is. Switch it off first." `off` stays possible. When it is switched on in a home that is `away`, the home mode becomes `auto`, with the effects of "Back home" (S6 too). Only a helper that says `on` now does this, not a kept reading, and not before Home Assistant has started.
- **G6 A holiday waits.** While guest mode is on, no holiday and no warm-up is in effect. `sensor.cave_holiday` shows the holiday as `planned`, also after its start, with its real dates. No message of H7 is sent. When guest mode goes off within the holiday, the phase that the time asks for begins at once. For H5 and H7 only the residents (G3) count as somebody home, never guest mode or the away delay that follows it; so with everybody gone the warm-up runs, and with a phone home it ends the holiday as today. When the holiday's end passes meanwhile, it is over as by H5 and `switch.cave_holiday` goes off. `button.cave_end_holiday` also ends a waiting one.
- **G7 Switching it on is no arrival.** The arrival edge of a dusk lamp (B9) and the TV's music (F8) need the helper to be `off`; for the music, a helper that is a room's schedule is among its guest switches already and stands there once. While it is on, the sensor is `on` already, so the only arrival this leaves out is guest mode's own. The residents' return starts nothing either: somebody may be asleep.
- **G8 Its end is a departure.** For the note at leaving (J1, J4) guest mode counts as somebody at home. Switched off in a home that is then empty, the note comes after its `after` and says what the guest left open or on.
- **G9 The residents hear that it is on when they leave.** When they have been gone (G3) for 10 minutes, from 22:00 to 06:00 for the away delay (J1, J2: phones asleep), while guest mode is on, one message comes. At most one a day, never lost, only later: if the day's message has been used and the residents are still gone while guest mode is on, it comes at 08:00 the next morning, once, and never between 22:00 and 08:00; a phone that is back or guest mode going off cancels it. (A second one with every errand would be too much; a longer absence after an errand must still be told.) Removed when a phone itself says "home" again or guest mode goes off; a phone's return removes only this message, not G10's. Switched on after they left, it needs none. It does not need `leaving_note`.
- **G10 It is not forgotten.** Once guest mode has been on for `remind_after` days, a reminder comes at the first evaluation from 18:00 to 21:00, and again after as many days, whoever is home. Removed when guest mode goes off. The state file keeps since when and what was told, for both; a start in the future counts as now.
- **G11 Every safety rule stays.** The window pause, the mould guard, frost, the problem sensors, the laundry's messages and its plugs that are never switched, the silent-server alarms: none reads guest mode, and a test holds that.

| Text | English | German |
|---|---|---|
| Title of both | Guest mode | Gastmodus |
| When the residents leave (G9) | Guest mode is on: the home keeps running. | Der Gastmodus ist an: Zu Hause läuft alles weiter. |
| Reminder (G10) | Guest mode has been on for 3 days. Switch it off when it is no longer needed. | Der Gastmodus ist seit 3 Tagen an. Schalte ihn aus, wenn er nicht mehr gebraucht wird. |
| The same, one day | Guest mode has been on for a day. … | Der Gastmodus ist seit einem Tag an. … |
| Under the tile, on | The home stays as it is when you leave: heating, lamps and cooling go on. | Wenn ihr geht, bleibt alles an: Heizung, Lampen und Kühlung laufen weiter. |
| With a holiday that waits | The holiday begins when guest mode is switched off. | Der Urlaub beginnt, wenn der Gastmodus ausgeschaltet wird. |
| Refused (G5) | Guest mode is on, so the home stays as it is. Switch it off first. | Der Gastmodus ist an, deshalb bleibt alles, wie es ist. Schalte ihn zuerst aus. |

Both have the id and tag `cave_heating_guest_mode`, so the newer replaces the older, and the button "Open dashboard" to the start view. They come at once, not with the daily summary. The phones named in `recipients` get them; they also stand in the bell for everybody signed in, the wall tablet too, so no text names a person or a device.

**Who may switch it, and where.** Everybody who may use the dashboard, as with the lamps; the residents switch it before they leave, and a guest needs no account. The start view gets a tile under "Who is home" with the sentence above while it is on; "Leaving now" is hidden meanwhile. The holiday's card says that it waits. The wall tablet has the switch where the floor plan shows a room whose schedule it is, as today, so a guest can use it there; the wall card does not change: its "Leaving now" asks first and then shows the refusal. "Extras" gets a row.

**Security and privacy**

- **Guest mode stops the camera's watching,** as "Camera paused" does. That is meant: a guest is not to be watched for movement. The live picture stays available (C8). Whoever can use the dashboard can stop the watching, as today.
- Guest mode says that somebody may be there without the residents. The diagnostics leave out the reading, the time and what was told, as they do for presence. The log names nothing. The helper's history stays in the recorder as today.
- No text says that nobody is home or that a guest is alone. As with the note at leaving (J12), somebody who knows the system can tell from the hour of G9's; the guide's way to hide texts on a locked phone covers it.

**How it fails**

- **Forgotten on:** the home is heated and cooled, dusk lamps go on, the camera does not watch, a holiday's warm-up does not run, and neither the lived-in look nor the note at leaving comes, until somebody acts on a message. G9 says it minutes after leaving, G10 again after days.
- **Forgotten off:** as today, everything shuts down after the away delay. The switch can be set from afar, over the VPN.
- **The residents come back during a holiday that waits** and switch guest mode off: the holiday begins, as it does today with somebody home (H2). The card says so beforehand.
- **An older release** refuses a `heating.yaml` with the block by name. The guide says to take it out before going back by hand.

**Acceptance**

- A home without the block: entities, state file, golden files and generated automations are unchanged, also with a guest switch as a room's schedule.
- Every combination of guest mode, phones, home mode, holiday phase and `follows_away` in the decision table; rows 1 to 4a never change.
- Guest mode on before, within and after the away delay; off with a phone home, and with none: away exactly `away_delay` later. Without `presence`: never away, with guest mode on, off and switched off.
- `away` refused by the select, the dashboard and a service call; switched on in a home that is `away`: `auto`, and in summer held as after "Back home".
- A holiday from the dashboard and one from the calendar: begins, warms up and ends while guest mode is on; guest mode ends in each phase. In the warm-up with everybody gone: the warm-up runs until its end and H7 says that it has begun; with a phone home: the holiday is over. The block first applied during a warm-up with everybody gone, and a warm-up in a home without `presence`: in both the warm-up runs. The end button. The bins tell, the lamps stay.
- The real automations in Home Assistant: the residents leave with guest mode on and no lamp goes off, a plug that comes back stays on, a dusk lamp goes on at dusk; guest mode switched on in an empty home in the evening lights no lamp and starts no music; the camera's detection goes off.
- The helper unavailable, reloaded and deleted, on and off before; another `entity` in the block; a restart with it on in an empty home: no edge, no lamp switched; a first start without a reading.
- From `presence` to the block with the helper on, nobody home: no edge, nothing switched. The block added while the helper is on and the home mode is `away`: `auto`.
- G9: at 10 minutes and just short of it, at night, a second departure the same day, a phone back, across a restart, switched on after leaving, without `leaving_note`, without `presence`.
- G10: at `remind_after`, one short of it, twice, across a restart, after an outage at 18:00, with the clock set back, with two recipients of which one fails; removed when guest mode goes off.
- The note at leaving after guest mode ends in an empty home, and none with a phone home.
- The test that no text says the home is empty covers the new ones. `make check`, the pipeline and the server rehearsal are green.

**Paths**
- **Own:** `guest_mode.py` in `custom_components/cave_heating/` and its tests.
- **Shared:** there `home_features.py`, `holiday.py`, `builtin_features.py`, `runtime.py`, `schema.py`, `diagnostics.py`, `texts.py`, `translations/`, the README; `tools/lamps.py` and `tools/tv.py` (G7, a condition each), `tools/features.py`, `tools/render_dashboard.py`, `tools/dashboard_texts.py`, their tests and golden files; `docs/concept.md`, `docs/messages.md`, `docs/dashboard-and-notifications.md`, `docs/phone-and-remote.md` (a section "Guests"), `docs/lamps.md`, `docs/cameras.md`, `docs/tv.md`.

**Size:** 250 to 350 lines and two to three times as much in tests.

## Step 2: rooms the guest does not use

By default every room keeps its schedule: a guest is cold in no room, and nobody has to configure anything. `guest_mode: false` on a room lets it follow the residents' phones instead.

- **G12** Such a room goes to the away temperature (row 5) once the residents (G3) have been gone for the away delay, also during a holiday that waits. It never goes to the holiday's 8 °C, and gets no warm-up: it stands beside rooms that are heated. When a phone is back, it follows its schedule. An override set in it meanwhile waits as in a home that is away.
- The mould guard, the window pause and frost apply as ever. The lamps in it stay as they are, and a room that is cooled goes on cooling: C7 reads only the home's sensor.
- Refused: without the block `guest_mode`, without `presence`, and together with `follows_away: false`, which already says that the room never follows.

**Acceptance:** the two kinds of room side by side, in each phase of a holiday that waits; a phone back and gone; a lost tracker counts as home; the pre-heat waits only in the one that is set back; a home without the key as after step 1.

**Paths:** `schema.py`, `home_features.py`, `runtime.py` and their tests, concept sections 5.1 and 5.3, the guide. **Size:** about 40 lines and the tests.

## Step 3: a new device on the Wi-Fi asks

**What Home Assistant knows** (2026.12.2)

- **FRITZ!Box Tools** asks the box every 30 seconds (`SCAN_INTERVAL`, `fritz/const.py`). Each device that the box lists for the first time gets an entry in the device registry with its address and name, and a `device_tracker` (`manage_device_info`, `fritz/coordinator.py`; `fritz/device_tracker.py`). A device the box has forgotten counts as new when it returns.
- **The tracker is created disabled,** by every router integration that uses the common class (`ScannerEntity`, `device_tracker/entity.py`). A disabled tracker has no state. So Home Assistant sees that a device is *new*, but not whether it is *still there*.
- **The guest Wi-Fi:** its devices are treated like the others, as far as the box lists them, which is to be checked on it. Only an enabled tracker names its network.
- **Private addresses.** An iPhone keeps one address per network with WPA2 or better, and changes it every two weeks only on a weak or open network or if set to "Rotating" ([Apple](https://support.apple.com/en-us/102509), 5 December 2025). Android keeps one per network by default ([Android](https://source.android.com/docs/core/connect/wifi-mac-randomization-behavior), read on 24 December 2026). So a returning guest is mostly the same device.

**What is an "unusual" device?**

| Definition | Judgement |
|---|---|
| (a) A list of guests' devices, confirmed once | Precise, but says nothing about a first visit, and needs their phones watched ("Not built" below). |
| (b) A device never seen before | Seen without watching anybody. It is also every new gadget, so it may only ask. **Chosen.** |
| (c) New, and still there when the residents have left | Needs the tracker of every new device enabled, so it watches everybody who ever joins. A new plug or television passes it too, and would heat an empty home. Rejected. |

**Configuration:** `ask_new_devices: true` in the block `guest_mode`, default `false`.

**Rules**

- **G13 It asks, it never decides.** A new device leads to one message with one button, "Open dashboard" (a link to the start view, where the tile is). Nothing listens for an answer, and no button switches anything, as section 6 says. Rejected: a button that switches guest mode on; it would switch the heating from afar and stop the camera with one tap on a phone, and from afar it needs the VPN just as the dashboard does.
- **G14 What counts as new.** A `device_tracker` created in the registry whose device is known only by a network address: no identifiers of an integration and no other enabled entities than a router's (trackers, switches, buttons), as "Device unavailable" tells a router's clients. Not counted: what comes while Home Assistant starts or in the first hour after the router's integration was added, more than five within ten minutes (a new or reset router), and a device that was asked about before.
- **G15 One question at a time, one a day.** Devices that join within ten minutes, or while a question is open, are one question: a guest brings a phone, a watch and a laptop. It is asked from 08:00 to 22:00, otherwise the next morning, and not while guest mode is on. It is removed when guest mode goes on, or after 24 hours.
- **G16 Never twice for the same device.** Kept for that: for each device asked about, a keyed hash of its address and the date, at most 200, for 12 months. No name and no address.
- **G17 Nobody is watched.** No tracker is enabled, and nothing records when the device comes or goes.

| Text | English | German |
|---|---|---|
| Question | A new device is on the Wi-Fi. Is a guest staying? | Ein neues Gerät ist im WLAN. Bleibt ein Gast? |

Title, recipients and the bell are as in step 1, with an id of its own, `cave_heating_guest_question`. It never names the device: "Anna's phone" is another person's, and a locked phone shows it.

**Where asking is not enough**

- **Everybody who lives there is already out.** The message arrives by push, but the dashboard opens from afar only over the VPN. If nobody acts, the home shuts down as today.
- **A guest who does not use the Wi-Fi,** or who was here before, is not asked about.

**Misuse.** A stranger or neighbour with the Wi-Fi password causes one question a day at most, and nothing else: nothing is switched on, opened or shown.

**It is fair to tell the guest.** The section "Guests" of `docs/phone-and-remote.md` says so and offers a sentence for it: "When your phone joins our Wi-Fi, our system asks us once whether a guest is staying. It does not record when you come and go." It also says what is so without this step: the router and Home Assistant's registry hold the names and addresses of the devices that joined, and so do the backups.

**Acceptance:** a real registry with a played router integration: one new client, three within ten minutes, six at once; the phone app's own tracker, a client with an integration's identifiers; one that is forgotten and returns; at 23:00; while guest mode is on; during a start; the integration freshly added. Removed after 24 hours and when guest mode goes on. No tracker is enabled, and no name or address is in the message, the log, the diagnostics or the state file. Off: no listener and nothing stored.

**Paths:** a module `guest_devices.py` in `custom_components/cave_heating/` and its tests; `schema.py`, `runtime.py`, `texts.py`, the README; `tools/features.py`; concept sections 5.1 and 10; the guides. **Size:** about 150 lines and the tests.

## Not built

- **A known guest's phone that holds the home by itself** and, once gone, reminds of the end. It would record when another person comes and goes, and a tablet left behind would keep an empty home heated for weeks. For somebody who comes often, their phone in `presence`, with their consent, does it today.
- **The TV off when everybody has left** (`off_when_away` in `tv.yaml`): guest mode does not need it; a package of its own when it is wanted.
- An end date, a guest's own login or dashboard, other temperatures for guests, the garage door for guests, a list of the devices on the network.

**Order:** step 1 first; steps 2 and 3 in any order, when they are wanted.

## Open questions for the owner

1. Should all rooms keep their normal heating while a guest is there and you are out, or may rooms the guest does not use cool down? *Recommended: all rooms at first; step 2 is built when rooms may cool down.*
2. If guest mode is forgotten: messages (when you leave, and every three days), or should it also switch itself off on a date you set? *Recommended: the messages. A date that is too early leaves the guest in a cold, dark home.* With a date, step 1 gets a helper for it (`input_datetime`), and at that moment guest mode goes off by G2 with a message; the evening before, a message announces it. It takes the place of G10; everything else stays.
3. When a new phone joins the Wi-Fi: should the system ask you once whether a guest is staying? *Recommended: yes, step 3, and nothing more: it does not watch when that phone is there.*

Step 1 is the same whatever the answers to 1 and 3 are.
