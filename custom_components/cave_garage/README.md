# cave_garage

> **Deprecated for the moment (the owner's decision of 28 December 2026):** not developed further, see
> [the guide](../../docs/garage-door.md). The code stays and its tests go on running.

> **Connect a real door only by [the garage door's guide](../../docs/garage-door.md).** This
> integration is the logic for the garage door of
> [concept section 13](../../docs/concept.md#13-garage-door). The guide sets the Shelly up and
> tries it before it touches the opener, and has the checklist for the real door. Do not add the
> Shelly to Home Assistant or create `cave/garage.yaml` before the guide says so. On a server
> without that file nothing of the garage door exists: no entity, no card, no notification.

The reference for the configuration, the entities, the services and the rules. The concept
(section 13) says why; the guide says in which order a real door is connected.

## What it does

A Shelly 1 Gen4 is wired to the opener's push-button input; its relay gives the impulse, a reed
contact on its input says whether the door is closed. Home Assistant's own Shelly integration
makes the relay `switch.garage` and the contact `binary_sensor.garage_input_0` (on while the
door is closed). `cave_garage` sits on top: it opens the door on a person's command, closes it
only with a light barrier, opens it by itself only on arrival, and refuses everything the rules
below do not allow, saying why.

`configuration.yaml` holds an empty `cave_garage:`; the integration creates its config entry
itself and reads only the applied copy `cave/.applied/garage.yaml`, at start-up and on
`cave_garage.reload`. `./cave apply` validates `cave/garage.yaml` and writes that copy
(concept sections 4.4 and 4.5). An invalid applied copy means no door and a repair notice; it
never stops Home Assistant. The notice's ID, `applied_file_invalid`, is a contract (concept section
4.5, "Healthy"): while it is open, `cave` counts the stack as not healthy.

## The file `cave/garage.yaml`

```yaml
version: 1
relay: switch.garage                      # the Shelly's relay
contact: binary_sensor.garage_input_0     # the Shelly's input: on while the door is closed
travel_time: 20                           # seconds, at least the door's real travel
light_barrier: false                      # true only once the checklist verified one
phones:                                   # a command opens only while one of these is home
  - device_tracker.max_phone              # the FRITZ!Box's tracker of the phone
arrival:                                  # optional: opening by itself on arrival
  entity: device_tracker.max_phone
  conditions:
    - binary_sensor.max_phone_android_auto
  accept_without_light_barrier: true      # the owner's acceptance, see rule G9
```

| Key | Default | Meaning |
|---|---|---|
| `version` | required | `1`. |
| `relay` | required | The Shelly's relay, a `switch`. |
| `contact` | required | The Shelly's input with the door's contact, a `binary_sensor`: on means closed. |
| `travel_time` | `60` | Seconds; from 5 to 120. No impulse follows another within it (G1), none is sent for it after a start or a reconnection (G6), and the door has to be closed at its end after closing (G2). The opener stops any travel after about 60 s (Hörmann TR10A039-F, section 13.1), which is why 60 s is the default: a longer value only makes the system wait longer, a value shorter than the door's real travel is unsafe. |
| `light_barrier` | `false` | Whether the door has a light barrier that the checklist verified on the door. Without one, closing is not offered and only the two kinds of entity below may say that a phone is at home (G9). |
| `phones` | required without a light barrier | One entity or a list. A command is carried out only while at least one is at home; unknown or unavailable is not at home (G9). With a light barrier it is optional and, when given, applies the same way. |
| `arrival.entity` | required in `arrival` | The entity whose change to home (or on) is an arrival. |
| `arrival.conditions` | required in `arrival` | At least one entity that has to be on and current, such as the phone app's sensor for the car connection. |
| `arrival.accept_without_light_barrier` | required without a light barrier | Must be `true`: the door then opens on arrival without anyone seeing it (concept section 13.3). |
| `arrival.settle_time` | `30` | Seconds after the change to home at which the rule decides, once. At most 2 minutes. |
| `arrival.away_for` | `"00:10:00"` | How long the running system must have seen the entity away before; at least 1 minute. |
| `arrival.repeat_lock` | `"00:30:00"` | No second opening by the rule within this time after the last; at least 2 minutes. |
| `arrival.max_accuracy` | `50` | Metres; only with a light barrier, for an arrival from the phone's location. |
| `open_alert_after` | `"00:10:00"` | Notify when the door has not been closed for longer, once per opening (G8). |
| `unreachable_alert_after` | `"00:10:00"` | Notify when the Shelly has not been reachable for longer (G8). |
| `open_check` | `10` | Seconds within which the contact has to leave closed after an impulse to open (G2). At most `travel_time`; with a shorter `travel_time` the default is held to it, so that the check is due before a second command can come. |
| `relay_on_max` | `5` | Seconds after which a relay still on raises the problem (G7), and its off is sent again. From 3 to 60. |

A duration is a number of seconds or `"HH:MM:SS"` (or `"HH:MM"`) in quotes. Every error names
its field; nothing changes while the file is invalid.

**Which entities may say that a phone is at home (rule G9).** Without a light barrier, `phones`
and `arrival.entity` may only be:

- a **device tracker whose source is the router**: the FRITZ!Box's tracker of the phone, from
  FRITZ!Box Tools. Its attribute `source_type` must be `router`; a tracker of the phone app
  (`gps`) is refused.
- the **helper for the phone app's Wi-Fi connection**: a template binary sensor created as a
  helper in Home Assistant's UI (Settings, Devices and services, Helpers, Template, Binary
  sensor), whose state template names exactly one entity, in quotes, and reads nothing else,
  and that entity is the phone app's Wi-Fi sensor (Android: Wi-Fi connection or Wi-Fi BSSID;
  iOS: SSID or BSSID). For example `{{ is_state('sensor.pixel_8_wifi_connection', 'Home') }}`.

The validator checks the domain (a person entity is refused with its reason); the running
system checks the rest every time it asks, and an entity it refuses counts as not at home and
gets a repair notice naming it. With a light barrier, a person entity, a tracker of the phone's
location and a plain switch are allowed too.

## Entities

All belong to one device, "Garage door". The entity IDs are fixed (concept section 13.5).

| Entity | What it is |
|---|---|
| `cover.cave_garage_door` | The door, device class `garage`. `closed` while the contact says closed, `open` for anything else (open, stopped on the way, moving: the contact cannot tell), `opening` or `closing` only within the travel time of this system's own impulse, unknown while the contact is not known. Offers open; close only with a light barrier; never stop. Attributes `light_barrier`, `blocked_until` and `blocked_by` (`travel_time`, `start` or `reconnected`) while no impulse can be sent, `last_command`, `last_command_by` (`person` or `arrival`), `last_command_at`, `last_refusal` and `last_refusal_at`; `phones` (the file's `phones`) and `arrival_entity` (its `arrival.entity`, or none), which the notification package reads to keep reporting these phones when they go silent, and which the recorder leaves out. |
| `switch.cave_garage_arrival_opening` | Arrival opening. Only with an `arrival` block. Off after the install, stored in `.storage/cave_garage.arrival_opening` at every change before it takes effect, written directly so that a failed write is seen: switching on then fails and stays off, switching off is off at once and removes the file if it cannot write it. Off whenever that file cannot be read, off after `cave restore`, because `cave backup` leaves the file out, and the file is removed when the configuration has no `arrival` block, so that a rule added later starts off. |
| `binary_sensor.cave_garage_problem` | On while a problem stands (G2, G7); attributes `messages` and `since`. While it is on, nothing is carried out and the door does not open on arrival. It stays on across a restart until a person clears it, and so does the check of an impulse that a reload or a restart interrupted, which is then decided after the start and, if it fails, says that what the door did is not known. A state file that cannot be read is a problem itself. |
| `button.cave_garage_clear_problem` | A person has looked at the door and clears the problem. |

A command that is refused fails with its reason, which the dashboard shows as the frontend's
message and in the card; the reasons are in `translations/en.json` under `exceptions`.

**The relay is hidden in Home Assistant's own dashboards** (concept section 13.5, work package
46). The `relay` gets `hidden_by` "integration" in Home Assistant's entity registry, so that the
dashboards Home Assistant generates offer no switch that moves the door past every rule; the
door's card is the way to open it. The rules are those of the heating's thermostats
(`custom_components/cave_heating/README.md`, "Entities"), with the records in
`.storage/cave_garage.hidden`: only a relay that is not hidden is hidden (one you hid as
`docs/garage-door.md` said stays yours); one you show again in its settings (**Visible**) stays
shown; without a door (no file, or an invalid one) and when the config entry is removed, it is
shown again. The relay still takes the door's impulse, and the contact stays as it is.

## Services

| Service | Does |
|---|---|
| `cover.open_cover`, `cover.close_cover` on `cover.cave_garage_door` | A person's command, under the rules below. |
| `cave_garage.clear_problem` | What the button does. |
| `cave_garage.reload` | Reads the applied copy again; an invalid one fails the call and the running configuration stays. A copy that reads the same as what runs changes nothing; any other restarts the door's controller, which is a start: no impulse for one travel time (G6). `./cave apply` calls it on every run in a home with a garage door. |

Both `cave_garage.clear_problem` and `cave_garage.reload` require an administrator (Home
Assistant enforces it). A call that carries no user, such as an automation or `./cave apply` with
the script token, is allowed, as it is for Home Assistant's own administrator-only services. The
button "Clear problem" is open to every login, by the owner's decision (concept section 10).

## The rules

The rules of concept section 13.3, as this integration keeps them (`logic.py`, tested in
`tests/cave_garage/test_logic.py` with simulated time and on the simulated Shelly in
`tests/devices/test_garage_rules.py`):

- **G1** An impulse, sent or only tried, blocks every further impulse for the travel time,
  whoever asks. A refused command is forgotten. Nothing is repeated.
- **G2** Opening only for a closed door, closing only for one that is not closed. After an
  impulse to open, the contact has to leave closed within `open_check`; after one to close, it
  has to be closed at the end of the travel time. If not, or if it cannot be read then, the
  problem sensor goes on and a notification says what happened.
- **G3** Nothing of this system closes the door: closing is only `cover.close_cover`, and only
  with a light barrier.
- **G4** The only impulse without a person's command is the arrival rule's.
- **G5** No impulse while the relay or the contact is unknown or unavailable, or has not
  reported since the start.
- **G6** After a start of Home Assistant or of the integration, and after every time the Shelly
  became reachable again, no impulse for one travel time. Nothing asked before is carried out.
- **G7** A relay that switches on without this system's command, that is still on when this
  system sends its own off 2.5 s after the relay reported on (the Shelly's own off after one
  second should have come by then), or that stays on longer than `relay_on_max`, raises the
  problem. After each impulse the system sends the relay's off itself. Beyond that it sends one
  corrective off for a relay that is on when it should not be, none while a problem stood
  already when the relay came on, and no second one until a person has cleared the problem: an
  off is no impulse for the opener, but a Shelly with "automatic on" switches on again after
  every off. What this cannot see, as the device tests show (concept section 13.3, G7):
  - the relay on when power returns, "Turn ON" or "Match input" (with the door closed; the
    simulated device's assumed factory value), together with the auto-off: the relay is on
    only at the Shelly's start, before Home Assistant is connected again, so the opener gets an
    impulse that is never seen; only the open door shows, after `open_alert_after` (G8). Without
    the auto-off the relay is still on when Home Assistant connects, and the problem goes on;
  - "Restore last state": a power cut within a pulse gives a second impulse when power
    returns, unseen the same way;
  - an inverted input: the contact agrees with every command; without a light barrier nothing
    opens and the closed door is reported as not closed (G8), with one a command to close opens
    the closed door unseen by G2;
  - an input that is not detached, a schedule, a script or an action: seen only when they switch
    the relay while Home Assistant is connected;
  - no auto-off: seen at the system's own off, but while Home Assistant is stopped or has lost
    the Shelly between the on and the off, nothing ends the pulse until it is seen;
  - automatic on: the on after the system's off is seen and answered by no further off, so the
    relay holds the opener's input after one impulse of the Shelly's own;
  - the access point, Bluetooth, Matter and the password: not seen at all.

  That is why the guide has every setting tried on the table.
- **G8** The notifications below.
- **G9** Closing only with a light barrier; a command only while a named phone is at home; only
  the two kinds of entity above without a light barrier; arrival opening only with the owner's
  acceptance.

**The arrival rule** (concept section 13.4). The door opens by itself when the arrival entity
changed to home (or on) and, `settle_time` later, all of this holds: arrival opening is on; the
running system saw the entity away for at least `away_for` before, counted from a change from
home to away that it saw itself (a state found at a start, a change from unknown or
unavailable, and anything unknown or unavailable in between do not count); every condition is
on and current; the entity is still home; the contact says closed, no problem stands and no
travel time runs; the rule has not opened within `repeat_lock`; and, for a location, the fix is
accurate enough. Then one impulse, and a notification.

**When a condition counts as current.** Only when Home Assistant received a report of it,
changed or not (the state's `last_reported`), after the running system saw the arrival entity
leave. A car connection that was on when the phone left, and whose end the phone could not
report, proves nothing. The phone apps decide what that means for a round trip in which the
phone stayed connected to the car:

- The Android app sends a sensor only when its state or icon changed since the last successful
  send (`SensorUpdater.kt`, home-assistant/android at `d99cc257`, lines 341 to 349), also at
  its start, on its 15-minute worker and when the Wi-Fi changes. A send that fails moves
  nothing: line 359 moves the last sent state only after a send that succeeded, and lines 364
  to 373 take a failure for want of the server (the phone away without the VPN) as no error.
  So **on Android the arrival opens only if the app got the car connection through to Home
  Assistant after the departure the system saw**: with the VPN connected while away, or after a
  departure the app could not report before the phone left the Wi-Fi (an "on" still unsent then
  goes out when it joins the Wi-Fi again). Without the VPN, a round trip with the car connected
  throughout **does not open**, and neither does an ordinary trip in which the car was switched
  off and on again away from home: the evening's "on" equals what the app last sent, in the
  morning before the departure, so nothing is sent, and the door stays shut without a
  notification (a condition did not hold). Whether the same trip opens thus depends on whether
  a send got through in the half minute of the departure. A stale connection is corrected by
  the same rule: when the phone joins the Wi-Fi the app sends the change to off together with
  the Wi-Fi's.
- The iOS app sends every sensor at every update (`HAAPI.swift`, home-assistant/iOS at
  `d4c62704`, lines 1083 to 1116), which would count as current; but it has no sensor for a car
  connection (CarPlay shows only in the audio output sensor).

Concept section 13.4 says what wins when both cannot be had: a stale condition does not open
the door, even if a round trip then does not open it either.

**For the checklist of the real door** (work package 23): an arrival after a trip with the car
switched off and on away from home, with the VPN connected while away and without it; a round
trip with the car connected throughout; whether the phone joins the Wi-Fi before the door
comes into view; and every Shelly setting of G7 tried on the table, among them the relay's state
when power returns (a power cut with the door closed must not move it), the auto-off, and
that "automatic on" is off (after the relay is switched off it must stay off).

## Notifications

Through `script.cave_notify` (title "Garage door"), or a persistent notification while that
script does not exist. None carries a button. The notification ids are `cave_garage_<key>`:

| Key | When |
|---|---|
| `problem` | A command did not do what it should (G2), or the Shelly did something of its own (G7). Removed when the problem is cleared. After a restart it is shown again in the UI, without a second copy to the phone. |
| `arrival` | The door was opened by the arrival rule; or an arrival for which every condition held did not open it, with the reason (a problem, the contact not known or not closed, a running travel time, the repeat lock). |
| `open` | The door has not been closed for longer than `open_alert_after`, once per opening, counted from when the contact left closed, also across a restart. Removed when it closes. |
| `unreachable` | The Shelly has not been reachable for longer than `unreachable_alert_after`. Removed when it is back. |

The notifications package does not treat `binary_sensor.cave_garage_problem` as a room's
problem: this integration notifies it at once itself.

## What is stored

`.storage/cave_garage.state`: a standing problem, when the door left closed and whether that
was notified, when the arrival rule last opened, and the check of an impulse that is not yet
decided (its save gets one second's head start before the impulse goes out, no more: a disk that
hangs does not hold the impulse back, and an impulse whose rules no longer hold when it would go
out, because a problem arose meanwhile, is not sent and counts as sent). `.storage/cave_garage.arrival_opening`: the
switch. Both are written at every change, directly and not through Home Assistant's own storage
helper, which logs a failed write and carries on, and moves a damaged file aside as if it were
missing. The state is written one save at a time, each with the state as it is when it writes, so a
slow write cannot put back an older state. A state that cannot be stored, and a damaged state
file or one of another version, are standing problems. Each write syncs the file and its directory to the disk.
A file of either that cannot be read is also kept unchanged beside it as
`<file>.unreadable-<UTC time>` (at most three), logged and reported once by the repair notice
`stored_state_unreadable`, which names it and the copy (concept section 11, "Stored state the code
cannot read"; how to bring a copy back: [docs/operations.md](../../docs/operations.md#a-part-of-the-stored-state-could-not-be-read));
the notice goes away at the next start of Home Assistant that reads both, and leaves the stack
healthy.

**An entity ID that is taken.** A heating room whose id is `garage` makes
`binary_sensor.cave_garage_problem` too (and one whose id is `costs` makes
`binary_sensor.cave_costs_problem`). The entity that starts second gets `_2`, and the door's
card then shows the other. The notifications package tells them apart by their integration, so both
problems are still told. Such a room id stays allowed (concept section 13.5); `cave_garage` raises a
repair notice when one of its entities did not get its ID; give the heating room another id.

**A clock put back while Home Assistant runs** (issue #255). A moment reckoned from the clock that
was ahead comes later by the step, for example the alert about a door left open. This is accepted: a
shorter timer alone would not help, since the rules compare their moments with the same clock.
Restart Home Assistant after a large correction. At a start a kept moment ahead of the clock counts
as now: the open door's time counts from the start, and an interrupted check is decided one travel
time after it. Nothing is sent to the door for this. The lock between two openings on arrival is not
cut; it stays closed longer, which is the safe side. The Shelly's own auto-off does not depend on
the server's clock.

## Files

| File | |
|---|---|
| `schema.py` | The file's format and validation; no Home Assistant imports. |
| `logic.py` | The rules; no Home Assistant imports. |
| `kinds.py` | Rule G9's check of an entity's kind in the running system. |
| `runtime.py` | Follows the entities, feeds the rules, carries out what they answer. |
| `validate.py` | `python -m custom_components.cave_garage.validate <file>`, as `./cave apply` and `./cave update` run it. |
| `hiding.py` | Hides the relay in Home Assistant's own dashboards; the same file as in `cave_heating` and `cave_cooling`. |
