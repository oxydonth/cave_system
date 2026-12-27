# The indoor camera

This guide takes an indoor camera from its box to the first message on your phone. While nobody is
home, a movement in front of the camera is told on the household's phones; while somebody is home,
the camera's motion detection is switched off; the live picture is one tap away on the dashboard. It
is optional: a home without `cave/cameras.yaml` has nothing of it, no card and no automation. Why
the system behaves as it does is in [concept section 20](concept.md#20-the-indoor-camera).

**It is no alarm system.** Without power, without internet, or while the camera maker's servers or
Google's push service are not working, it sees nothing and says nothing. A camera without power or
Wi-Fi is told while nobody is home if you name its network tracker
([part 3](#the-cameras-network-tracker)), and so is a camera whose movements Home Assistant cannot
receive ([part 4](#4-what-it-does)). Nothing tells you about the other cases, such as a closed
privacy cover: **open the cover before you leave.** Without the home's internet these messages
arrive only later or not at all. Do not rely on it for anyone's safety
or for your insurance.

The guide is written for a Ring Indoor Camera (2nd generation). Another camera fits if Home
Assistant gives it a motion event entity and a switch for its motion detection. Nothing here has
been tried with a real camera yet: the checklist in part 7 is where that happens, and what is marked
**not confirmed** you find out there.

## 1. Before you buy, and before you start

- **A cloud account.** The camera works through its maker's servers. It needs the internet, unlike
  everything else in this system, and its pictures and sound go to the maker.
- **People.** A camera that sees and hears a room records whoever is in it, also guests. Tell them,
  and put it where it sees what you mean to watch, not a bed, a bathroom door or a neighbour.
- **Presence** has to work: the system needs `presence` in `heating.yaml`, and the camera follows
  it. Watch it for a few days first ([hardware-acceptance.md](hardware-acceptance.md#4-presence-through-the-fritzbox)).
- **Messages on the phones**: the Home Assistant app, set up as in
  [sending a copy to the phone](dashboard-and-notifications.md#sending-a-copy-to-the-phone), with the
  texts hidden while a phone is locked
  ([what a locked phone shows](dashboard-and-notifications.md#what-a-locked-phone-shows)).
- A Ring subscription is not needed for what this guide describes.

## 2. From the box into Home Assistant

1. Set the camera up with Ring's app, following its own instructions, on your home Wi-Fi.
2. Give the Ring account a password of its own and two-factor authentication.
3. In Home Assistant: **Settings**, **Devices & services**, **Add integration**, **Ring**. Enter the
   account's username and password, then the two-factor code.
4. Open the camera's device page and note its entity ids. For a camera named "Hall" they are
   `event.hall_motion`, `switch.hall_motion_detection` and `camera.hall_live_view`.

Home Assistant now holds a login token of your Ring account: see
[If something leaks](#if-something-leaks).

## 3. Describe it and apply

On the server, as the service user:

```sh
sudo -u cave editor /var/lib/cave/homeassistant/cave/cameras.yaml
```

```yaml
version: 1
cameras:
  - id: hall
    name: Hall
    motion: event.hall_motion
    detection: switch.hall_motion_detection
    live: camera.hall_live_view
    network: device_tracker.hall_camera
    room: living_room
wait_for_arrival: 2
quiet_for: 10
recipients:
  - notify.mobile_app_phone_one
  - notify.mobile_app_phone_two
```

| Key | Required | Meaning |
|---|---|---|
| `version` | yes | `1` |
| `cameras` | yes | The list of cameras, which may be empty |
| `id` | yes, per camera | A lower-case ASCII slug, unique in the file; with `network` not `unknown` or `unavailable` |
| `name` | yes, per camera | Shown on the dashboard and in the messages |
| `motion` | yes, per camera | The camera's motion `event` entity |
| `motion_type` | no | The event type that means motion, default `motion` |
| `detection` | yes, per camera | The `switch` of the motion detection |
| `live` | no | The `camera` entity of the live picture; without it there is no tap to a picture and no button in the message |
| `network` | no | The camera's own `device_tracker` of the router; with it, a camera that is off the network while nobody is home is told ([below](#the-cameras-network-tracker)) |
| `room` | no | The `id` of a room of `rooms` in `heating.yaml`: the card is also on that room's page |
| `wait_for_arrival` | no | Whole minutes from 0 to 10, default 2: how long a movement waits for somebody to be recognised as home before it is told |
| `quiet_for` | no | Whole minutes from 1 to 120, default 10: the least time between two messages of one camera |
| `recipients` | no | The notify actions that get the messages, one per phone, as for the airing reminder. Without it, the one phone named in the helper **Notify service** |

No entity may be one of the system's own (`cave_...`), be named twice, or be named in
`heating.yaml`, `garage.yaml`, `lamps.yaml` or `laundry.yaml`. Then:

```sh
cd /opt/cave
sudo -u cave ./cave apply
```

`apply` validates the file, adds the camera's card to the dashboard, writes three automations per
camera (four with `network`) and has Home Assistant reload. An error names the camera and the field, and nothing changes.

### The camera's network tracker

The camera's own integration does not say whether the camera is there: unplugged, its entities keep
their last state. A router does. With the FRITZ!Box integration (**FRITZ!Box Tools**, as for
[presence](hardware-acceptance.md#4-presence-through-the-fritzbox)) each device in the network has a
`device_tracker`:

1. In the FRITZ!Box's list of network devices, find the camera (by its name or MAC address, which
   Ring's app shows under the device's health or settings).
2. In Home Assistant: **Settings**, **Devices & services**, **Entities**, show disabled entities
   too, and find the `device_tracker` of that device. A new one is often disabled: enable it.
3. Check it: with the camera plugged in it says **Home**; unplug it, and after a few minutes it says
   **Away**. Plug it in again.
4. Put it as `network` into `cameras.yaml`, then `./cave apply`.

It has to be the camera's tracker, not a phone's: the validator refuses one that `presence` in
`heating.yaml` names. The tracker is local, so it works without internet; the message itself reaches
a phone only over the internet.

## 4. What it does

- **Somebody home:** motion detection off. **Nobody home:** on. The switch is set when presence
  changes, when you change **Camera paused**, when Home Assistant starts, when the automations are
  reloaded and when the switch comes back after being unavailable.
- **A movement while nobody is home** waits `wait_for_arrival` minutes. If somebody is recognised in
  that time, nothing is sent: that was you coming home. Otherwise each recipient gets "Hall saw a
  movement at 14:30." (German with the message language set to German), with a button to the page
  with the camera. The message never says that nobody is home, because a locked phone shows it.
- **If the detection could not be set**, the system tries again three times and then sends one
  message naming the camera. Look in Ring's app. After that last try nothing more is attempted until
  the next change of presence or of Camera paused, a start, a reload of the automations or the
  switch coming back.
- **With `network`, a camera that is off the network is told:** "Hall is not reachable. Check its
  power and Wi-Fi." It is sent when nobody is home, **Camera paused** is off and the router has had
  the camera as away for 15 minutes without a break, also if it was unplugged before you left. A
  short drop of the Wi-Fi, a restart of the router or of Home Assistant says nothing. It comes once,
  which means it was handed to the notification script: a push to the phone app that fails is
  repeated for about an hour, but not after a restart of Home Assistant. It comes again only after the camera was back, or after somebody was home and it is still missing when the
  home is empty again. When the camera is back, the message disappears from the phones, silently.
  A camera that is on the Wi-Fi but cannot reach Ring is not noticed.
  For an unplugged camera you can also get "its motion detection could not be set"; if that one is
  still there after the camera is back, look at the dashboard to see whether it is watching.
- **A camera that cannot report movements is told:** "Hall cannot report movements at the moment.
  In Home Assistant, reload the camera's integration (Settings, Devices & services)." It is sent
  when nobody is home, **Camera paused** is off and the camera's motion entity has been
  **Unavailable** for 15 minutes without a break. A restart of Home Assistant starts the 15 minutes
  again. It comes once, again after the entity was back or after somebody was home and it is still
  unavailable when the home is empty again, and it disappears from the phones, silently, when the
  entity is back. While the router has the camera as away, only the message "is not reachable"
  comes. It needs no key in `cameras.yaml`. The message also comes when Ring's cloud is away while
  Home Assistant starts or reloads the integration: reloading does not help until the cloud is back,
  then Home Assistant recovers by itself and the message goes.
- **It only looks:** no siren, no lamp, no recording, and it never opens the live picture itself.
  A movement never counts as somebody being home.
- **A lamp of the lived-in look** ([lamps.md](lamps.md#8-a-lived-in-look-during-a-holiday)) can
  look like a movement. It is told all the same; if such a lamp changed in the 60 seconds before,
  the message ends "A lamp was switched shortly before.", does not replace the message of another
  movement and does not begin the quiet time.

**The limits.**

- **The camera can watch somebody who is at home.** When the phone of the person at home is off or
  off the Wi-Fi, the router reports it as away, and after the away delay the home counts as empty:
  detection goes on, and their movement is told on the phone of whoever is out. The same happens to
  a visitor or a child whose phone is not listed in `presence`. **For visitors, sitters and anybody
  without a listed phone, switch Camera paused on.**
- After the last person left, detection begins only after the away delay (30 minutes unless you
  changed it), also when you pressed "Leaving now".
- While [guest mode](phone-and-remote.md#6-guests) is on, the home counts as occupied, so the detection is off and the camera does not watch.
- A phone that is unavailable for longer than its grace time counts as home. The detection then goes
  off although the home may be empty. The dashboard says "not watching": look there.
- **A change by hand does not last.** Switching detection in Ring's app or in Home Assistant holds
  only until the next of the moments above. That includes a restart, an update, `./cave apply`,
  saving an automation in Home Assistant, and the switch being gone for a moment, which happens
  whenever one of the once-a-minute requests to Ring fails. A change made in the first 90 seconds
  after the system set the switch is undone at once. **To stop it for longer, switch Camera paused
  on:** detection off and no messages, and it stays so across restarts until you switch it off.
- A restart of Home Assistant or a reload of the automations in the minutes of a waiting movement
  loses that movement, and ends the quiet time.
- **A restart, an update or an outage can stop the movements.** When Home Assistant or the
  Ring integration starts, the integration signs up once for the camera's movements. If that fails
  at that moment, it may not try again: the motion entity stays **Unavailable**, and no movement is
  told until the integration is loaded anew. The dashboard then says **reports nothing**, and while
  nobody is home you get the message above. Open **Settings**, **Devices & services**, **Ring** and
  choose **Reload** in its menu, or restart Home Assistant.
- **"Watching" is no proof that movements arrive.** It means the detection is on and the motion
  entity is not unavailable. A closed privacy cover is not noticed, nor is a fault on Ring's side
  or of Google's push service that leaves the entity as it was, nor a motion entity that is missing
  (renamed, disabled, mistyped): the camera then reads "watching". The full check is the one in [part 7](#7-the-checklist):
  somebody moves in front of the camera while everybody is away.
- A movement is told only if it reaches Home Assistant soon after it happened. Keep the server's
  clock right.

## 5. The dashboard

Each camera has a card on **More**, and on its room's page, saying what the detection does:
**watching**, **not watching**, **paused**, **reports nothing** while the detection is on but no
movement can arrive (the motion entity is unavailable), or **not reachable** while the switch says
nothing or the camera's network tracker says it is away. A tap
opens the live picture; nothing asks the camera for a picture before that. The
[wall dashboard](dashboard-and-notifications.md#the-wall-dashboard) and the neon look always show the
camera. The start view shows it only while nobody is home, and also while somebody is home as long as
its detection is on, so that a camera that could not be switched off is not hidden. The tile **Camera paused** is on More.

**On the floor plan.** With a [floor plan](dashboard-and-notifications.md#the-plan-view) you can put
the camera where it stands. Add it to its floor in `plan.yaml`, with the `id` from `cameras.yaml`,
then `./cave apply`:

```yaml
    cameras:
      - {id: hall, at: [720, 60]}
```

It is a round button that says the same as the card: filled with an eye while the camera is
**watching**, plain while it is **not watching**, with a pause sign while it is **paused**, and struck
through while it is **not reachable**; while it **reports nothing** it has a "!". The last two have a
dashed edge and the words under it (on a phone without the words). A tap opens the live picture, as
on the card, and never switches the detection or the pause; without `live` a tap does nothing. It is
always there, on the Plan tab, the page **Plan** in the sidebar and the neon look.
Keep the camera at least a sixth of the floor's width away from a lamp or another button: on a small
phone they overlap otherwise, and a tap on the shared strip opens the live picture. Beside the
guest-mode button, which is wider, keep a quarter.

**Every user of your dashboard can see the live picture, at any time**, also while you are at home:
Home Assistant has no rights per device. Give accounts only to people you would give that to, and
close the camera's own cover (or unplug it) when you do not want to be seen.

**Nothing in this system tells the people at home when somebody opens the live view.** Home
Assistant's Ring integration can also send sound to the camera (two-way audio), behind a preview
feature of Home Assistant that is off by default: with it on, a user of the dashboard could speak
into your home.

**No still pictures and no recordings in Home Assistant.** They would need the video program FFmpeg,
which would read Ring's recordings on your server; the system never lets Home Assistant run it
([concept section 20](concept.md#20-the-indoor-camera), rule C9). So a card with the camera's still
picture stays empty, also with a Ring subscription and during its trial. The live picture works
without it, and recordings are in Ring's app. The same holds for any other camera you add to Home
Assistant whose integration makes its pictures with this program. One that uses Home Assistant's
`stream`, such as Generic Camera, is not stopped by it: this system has not looked at such cameras.

## 6. Taking it out

To pause it, switch **Camera paused** on. To remove it, delete the file and apply; the applied copy,
the cards and the automations go. If the camera is on the floor plan, take its line out of `plan.yaml`
before the same `apply`, which otherwise says so and changes nothing. The motion detection stays as it was last set, so check it in
Ring's app. Then delete the Ring integration in Home Assistant and end its login as below.

## 7. The checklist

With the real camera. **Write your results down for yourself only:** when the camera saw something,
or did not, tells when someone was home. Put no time of day or date of that into an issue.

- [ ] Adding the integration with the two-factor code works, and the three entities are there.
- [ ] Leave, wait for the away delay, and see in Ring's app that detection is on.
- [ ] Have someone move in front of it while everybody is away (a guest who is not in `presence`):
  the message arrives on each phone, and how long it takes.
- [ ] With `network`: with everybody away, have someone unplug the camera. After about 20 minutes
  (and the router's own delay) the message arrives. Have it plugged in again: the message
  disappears.
- [ ] Come home: no message about yourself. If there is one, raise `wait_for_arrival`.
- [ ] Within a minute of being recognised, Ring's app shows detection off.
- [ ] The live picture opens in the browser, in the phone app and on the wall tablet.
- [ ] Unplug the router's internet connection for a few minutes: the heating works as before, and
  afterwards the camera comes back by itself.
- [ ] If you switch on Ring's end-to-end encryption: does the live picture still open? (**not
  confirmed**)
- [ ] Restart Home Assistant: after a few minutes the motion entity is not **Unavailable**.
- [ ] Sign Home Assistant out in Ring's app once, to see where that is, and log in again.

## 8. What the tests cover

The tests in `tests/ring/` run Home Assistant's own Ring integration with its real libraries, in the
pinned version, and the automations made from a `cameras.yaml` like the one in part 3. Ring's servers
and the push service are played on the test machine; no test reaches the internet.

**Covered:** the three entity ids of part 2; a movement from the push to the messages, and none while
somebody is home, while paused and in the quiet time; exactly what is asked of Ring when the
detection is switched, and what happens when Ring refuses, does not answer or has ended the login;
opening and closing the live picture; that FFmpeg is never started; and what comes back after an
outage, with the limits above.

**Only the real camera shows** whether Ring's servers and Google's still speak as the library expects
(what is played was written from the library, not recorded from Ring), the login with the second
factor, whether and how fast a movement is seen and arrives, the picture and sound themselves, and
how a phone or the wall tablet shows them. So the checklist stays necessary, also after an update of
Home Assistant that changes the integration.

## If something leaks

Ring's login token lies in Home Assistant's state (`.storage`) and therefore in **every backup**.
Whoever has it can look and listen into your home from anywhere, without your password and without
the second factor. If a backup or the server may be in the wrong hands:

1. In Ring's app, sign the device of Home Assistant out (in the Control Center, under the authorized
   client devices; **not confirmed** for your app's version).
2. Change the Ring account's password.
3. In Home Assistant, the Ring integration then asks you to sign in again.

See also [concept section 10](concept.md#10-security-and-privacy).
