# Laundry: knowing when the washing machine and the dryer are done

The washing machine and the dryer stand where nobody hears them finish. With a smart plug that
measures power in front of each, the system tells you when each is done, from how much power it
draws: one notification with how long it ran and the energy it used, and a button "Emptied". It
never switches the plug, on or off: a plug switched off stops a machine in the middle of its
program (concept section 17, rule L1).

Laundry is optional. Without `cave/laundry.yaml` nothing of it exists: no entity, no card, no
notification. The integration is `cave_laundry`
([its README](../custom_components/cave_laundry/README.md) has every rule and text).

## 1. Choose the plug

**The choice is not made yet** (concept section 17.5). Two kinds of plug fit; the system reads any
Home Assistant power sensor, so either works:

| | A FRITZ! plug | A Shelly Plug M Gen3 |
|---|---|---|
| Models | FRITZ!Smart Energy 201 (16 A, 3,680 W), FRITZ!Smart Energy 200 (formerly FRITZ!DECT 200; 10 A, 2,300 W for a resistive load) | Shelly Plug M Gen3 (13 A, 3,000 W for a resistive load), the lamps' plug ([lamps.md](lamps.md)) |
| Radio | DECT to the FRITZ!Box, as the thermostats | Wi-Fi |
| In Home Assistant | FRITZ!SmartHome, which the heating uses already | Shelly, which the lamps use |
| How often the power changes | About every two minutes, the FRITZ!Box's refresh (`refresh: "00:02:00"`, the default) | Within seconds (`refresh: 10` or so) |
| Known shortcoming | The 201 is new; that Home Assistant shows its power is not confirmed here (the checklist confirms it) | A schedule, auto-off or power limit set in the plug's own page switches the machine off |

**The rule for either: the plug's rating must exceed the machine's rated power.** Read the rating
label on the machine (inside the door or on the back: "W" or "kW", and "A"). A washing machine that
heats its water draws about 2 kW, a condenser or vented dryer often more; a heat-pump dryer
usually less than 1 kW. A plug of 10 A is enough only where the label says clearly less than
2,300 W. Write the plug's figure into the file as `max_power`: the system raises a problem when
the machine draws more for longer than two refreshes (L8), and switches nothing.

Neither plug is for a damp room: the FRITZ! plugs are made for dry rooms, the Shelly for indoor
use.

## 2. Put the plug in

### A FRITZ! plug

1. Plug it into the socket of the machine, the machine switched off, and pair it with the
   FRITZ!Box as the thermostats were paired ([pairing.md](pairing.md)): press the plug's button
   until its LED flashes, then the FRITZ!Box's DECT button.
2. Give it the machine's name in the FRITZ!Box ("Waschmaschine", "Trockner"): Home Assistant's
   entity IDs follow it (`sensor.waschmaschine_power`, `sensor.waschmaschine_energy`,
   `switch.waschmaschine`).
3. **The signal.** DECT reaches about 40 m indoors, less through a floor. The FRITZ!Box shows each
   device's DECT signal; with a weak one, add a FRITZ! repeater with DECT before you rely on it. A
   plug that loses its link during a run ends that run as `stopped` (L6), and one that stays
   unreachable is reported as "Device unavailable".
4. **Switch off the FRITZ!Box's own switching** for the plug, in its settings in the FRITZ!Box's
   Smart Home pages (the names as AVM's manuals give them; not confirmed here on FRITZ!OS 8, the
   checklist confirms each):
   - no time switching (timers, a calendar, a random switching);
   - no switching off in standby, below a power: it would stop a machine that soaks or pauses;
   - no routine or template that switches it;
   - no switching from the FRITZ!App or a voice assistant;
   - after a power cut: switched **on** again (the setting for the state after a power failure),
     so that the machine has power when the mains return.
5. **Lock its button** (optional, concept section 17.5): the lock of operation at the device keeps
   anyone from switching the machine off at the plug. The box's lock of switching "via UI/API"
   keeps Home Assistant's switch from working, which the system never uses anyway.

Home Assistant's FRITZ!SmartHome integration finds the plug by itself within a minute.

### A Shelly Plug M Gen3

Set it up on its own page first, as [lamps.md](lamps.md#2-set-the-plug-up-on-the-table) shows
for a lamp, with these differences for a machine: power-on default **on** (not "restore last": the
machine needs power after a power cut), no schedule, no auto-off, and a power limit, if the plug
offers one, above the machine's rated power or off. Then add it in Home Assistant as that guide
shows. Its entities follow its name in the same way.

## 3. Describe the machines

Write `cave/laundry.yaml` in the state directory (`/var/lib/cave/homeassistant/cave/laundry.yaml`
on the server), with the entity IDs Home Assistant shows for your plugs:

```yaml
version: 1
machines:
  - id: washing_machine
    name: Waschmaschine
    power: sensor.waschmaschine_power
    energy: sensor.waschmaschine_energy
    switch: switch.waschmaschine
    max_power: 3680
  - id: dryer
    name: Trockner
    power: sensor.trockner_power
    energy: sensor.trockner_energy
    switch: switch.trockner
    max_power: 3680
```

For a Shelly plug, add `refresh: 10` on top. `refresh` is how often the plug's power reading
changes at most, and the defaults that depend on it follow it (concept section 17.4): with a fast
plug the washing machine's `ignore_short` is 5 seconds, so that each drum turn the plug shows, even
one of 10 seconds with a stop below 5 W after it, counts as the program going on, and a loss of the
plug ends a run as stopped only after two minutes, longer than Home Assistant's reconnect to a
Shelly on Wi-Fi. With a FRITZ!Box leave it out: its two minutes are the default. `energy` and
`switch` may be left out: without the
counter the energy of a run is unknown, without the switch a run cut at the plug ends as done
rather than as stopped. Then:

```sh
sudo -u cave ./cave apply
```

It validates the file and names every problem with its field, for example
`Field "machines[0].max_power": must be above 100 W and at most 3680 W, but is 5000 W.`, and changes
nothing until the file is valid. `sudo -u cave ./cave status` shows a line `laundry.yaml:` while the
file and the applied copy differ. The dashboard's "More" view gets the card "Laundry": each
machine's state and since when, "Emptied", and the plug's problem; the start view has a line for a machine only while it is running, done, stopped or has a problem.

### Who is told

Without `recipients` the messages go to the phone named in the helper **Notify service**, as
every notification does. To tell more than one phone, list their notify actions in the file, outside
the machines:

```yaml
version: 1
recipients:
  - notify.mobile_app_first_phone
  - notify.mobile_app_second_phone
machines:
  - id: dryer
    name: Trockner
    power: sensor.trockner_power
    max_power: 3680
```

Each phone gets each message once, with its "Emptied" button; pressing it on one phone empties the
machine for all. The list replaces the helper's phone, so name that one too if it should still be
told. Apply it with `./cave apply`.

With `recipients`, the message also goes from every listed phone once the machine is no longer
done: "Emptied" pressed on any phone, on the card or on the floor plan, the machine being switched
off (with [`off_power`](#a-machine-that-is-switched-off)), the machine starting its next run, or
the 12 hours running out. A reminder, or the next message of the same machine, replaces the one on the
phone instead of adding to it. This works with the Home Assistant app
(`notify.mobile_app_...`) only; another notify action is sent nothing. A phone that cannot be
reached does not hold back the others. The app's own documentation says removing may need the app
to have been used recently, on iPhones for every notification and on Android for those not marked
critical, as these are not; so a copy can stay, and its button then does nothing. The warning
about an overloaded plug is not removed. A phone or a machine taken out of the file keeps what it
has.

Without `recipients` the helper's phone keeps its copy until it is swiped away.

The messages are in the language of the helper **Language of messages and dashboard** (English or Deutsch), see
[Heating dashboard and notifications](dashboard-and-notifications.md).

### What a run cost

To have the message and the card name the euros, add the line
`price_entity: sensor.cave_costs_electricity_price` to the file, outside the machines. That is the price of the costs' measured devices ([costs.md](costs.md#12-what-the-machines-cost));
or name any `sensor`, `number` or `input_number` of your own with the unit EUR/kWh. A run that
ended then reads "Trockner is done: 1 h 12 min, 0.8 kWh, 0.29 €." The price is the one of the
moment the run is told: with a tariff that changes during the run that is an approximation, and
the costs view's hourly figures are the exact ones. Without a usable price, or when the energy of
the run is not known, the message says no euros, and the machine's sensor says why in
`not_priced`; so is a price beyond 100 EUR/kWh either way. A home without costs can use an entity
of its own, or leave the line out. Before going back to a release without this, remove the line:
the older one refuses a file that has it.

## 4. Set the thresholds from the first real cycle

The defaults (concept section 17.4) come from simulated cycles. After the first cycle of each
machine, open Home Assistant's history of its power sensor (Settings › History, or the sensor's
dialog) for the whole program, and look at:

- **What it draws when idle**, with its display on or a delayed start set: `stop_power` must lie
  above that (default 5 W).
- **Its longest pause** inside the program (a washing machine soaks or pauses between rinses near
  2 W): `stop_after` must be longer than that pause, plus one refresh, plus `ignore_short`. A longer
  `stop_after` makes the notification later by as much.
- **For a washing machine with a fast plug, its drum turns**: the history shows short turns with
  stops near 2 W between them. `ignore_short` must stay shorter than the shortest turn (its default
  is half a refresh), or `stop_power` above what the machine draws between turns; otherwise a long
  enough stretch of turns would be taken for the end.
- **For a dryer, its crease protection** after the program (a turn of the drum every few minutes):
  `start_power` must lie above what a turn draws (default 300 W against about 150 W), and
  `ignore_short` must be longer than one turn as the history shows it, held for a refresh.
- **The shortest real program**: `min_run` must be shorter (default 10 minutes).

### A machine that is switched off

Without more, a finished machine stays "done" when you switch it off. With `off_power` under a
machine, switching it off then counts as "Emptied": the machine is idle, the message and its
reminders go. There is no default, since it depends on the machine. To find the value, read the
power sensor twice:

1. with the machine finished but still on (for a dryer between the turns of its crease
   protection), for instance about 2 W;
2. with the machine switched off, often 0 W.

Choose a value between the two, for instance `off_power: 1`. It must be above 0 and below
`stop_power`. If both readings are the same, or the machine draws nothing while it is still on,
leave the key out.

The machine counts as switched off once its power has been below `off_power` for two refreshes,
and only if it drew at least that at or after the moment it was told done. So a machine that
switches itself off at its end stays "done". One that switches itself off a while after that
message (a standby timer, the end of the crease protection) looks the same as one you switched
off, and becomes idle too: leave the key out if the message should stay then. Switching the
machine off before the message has arrived changes nothing. Before going back to a release without
this, remove the line: the older one refuses a file that has it.

Change the keys under the machine and apply again. The notification comes `stop_after` after the
program's end, seen up to a refresh late; the checklist compares it with the real end.

### A dryer's short run

A dryer whose door is not shut, whose water container is full or whose lint filter is clogged can
stop soon after its start, and the laundry is still wet in the evening. But a dryer with a moisture
sensor also ends after a few minutes when the laundry is dry already: the power cannot tell the two
apart. So the message never says that it broke off.

**First, look at the plug's history for the drum's turns** (crease protection) after a program:
`start_power` must lie above their peak, above all with a slow plug. A turn above it that the plug
holds for a whole reading counts as a new run of a couple of minutes: "done" is withdrawn, and a
short run is told after every normal program. With a FRITZ! plug `start_after` must also be longer
than `refresh` (`start_after: "00:03:00"`), or `./cave apply` refuses the key; a run shorter than
that is then not seen at all. A longer `start_after` alone does not prevent the false messages: two
readings in a row can each fall on a turn. Under the dryer:

```yaml
version: 1
machines:
  - id: dryer
    name: Trockner
    power: sensor.trockner_power
    max_power: 3680
    start_after: "00:03:00"
    tell_short_run: true
```

A run that ended within `min_run` (10 minutes), with the dryer still switched on, is then told
once:

- begun at most an hour after a run that was done: "Trockner ended after 8 min: the laundry is
  probably dry already."
- otherwise: "Trockner ended after 8 min. Either the laundry is dry already, or it stopped: check
  the door, the water container and the lint filter."

The message comes `stop_after` after it stood still; start it again before that and nothing is
said. Switched off at the plug, or below `off_power`, it was on purpose and nothing is said: set
[`off_power`](#a-machine-that-is-switched-off) so that the machine's own button counts. Such a run
is in no count and no list, and the card shows the dryer as idle. A second load put in within that
hour that stops at once is called probably dry too.

**What it cannot know.** A dryer that switches itself off (below `off_power`) before the message
is due is not told. While the run is shorter than `min_run`, every turn of the drum begins the
waiting anew: a dryer that turns afterwards can be told with too long a time ("ended after 10 min"
for a 3 minute program), or as "done: 10 min", and the message comes later than `stop_after`. It
reads only the power, and whether the drum turns afterwards says
nothing: a complete program can end without a turn. A run of `min_run` or longer that broke off is
therefore told as done. After a restart of Home Assistant or a missing reading late in a run,
nothing is said. Before going back to a release without this, remove the line: the older one
refuses a file that has it.

## 5. Every day

- When a machine is done, the notification says so; press "Emptied" on the phone, on the card
  or, with a floor plan, in the window that a tap on the machine opens there, once it is emptied.
  Without that, the machine becomes idle at its next run, after 12 hours, or, with `off_power`,
  when you switch it off.
  Each removes the notification from Home Assistant, and, with `recipients`, from the listed
  phones ([Who is told](#who-is-told)). Without `recipients` the copy on the phone stays until you
  swipe it away, and its button then does nothing.
- With `remind_after: "00:30:00"` under a machine, a done machine reminds you every 30 minutes,
  three times at most.
- "ended after ...": only with `tell_short_run` ([above](#a-dryers-short-run)).
- "may have stopped before its program ended": the plug was switched off, or could not be reached
  for longer than a refresh and at least two minutes. The system cannot tell a power cut from a lost link; look at the
  machine.
- "carries more than its limit": the machine draws more than the plug is made for. Replace the
  plug by one that carries it; the system does not switch it off.

**After the server's clock was put back** while Home Assistant ran, a step that waits for a time,
such as the end of a cycle or a reminder, can come later by the step (issue #255). Restart Home
Assistant after a large correction.

## When it needs care

A machine can remind you after real use, not after a date: "Trockner has run 30 times since this
count began. Clean the heat exchanger." Add it under the machine and apply:

```yaml
version: 1
machines:
  - id: dryer
    name: Trockner
    power: sensor.trockner_power
    max_power: 3680
    care:
      - id: heat_exchanger
        task: Wärmetauscher reinigen
        every_runs: 30
```

**Where the number is:** in the manual's chapter on care or cleaning, under the maker's name and the
exact type from the rating label. Where the manual gives weeks, count a usual week's runs once and
multiply. Where it says "when needed", choose a number, look at the part at the first message and
correct it. A machine that shows its own reminder needs no entry. There is no default.

The count starts at zero the first time the entry is there, so clean the part once and press
**Done**. Every run counts, also one that was cut short; a run shorter than `min_run` is none. The
message comes at the number, again after as many runs more, and only from 08:00 until before 21:00.
The card on "More" shows the count, the start view a line while it is due. **Done** (card or phone)
asks on the card first, begins the count at zero and removes the message; there is no undo, and a
"Done" by mistake costs one interval.

What it cannot know: a run while the server or the plug was away is not counted, so the message can
come late by that much. Another machine behind the same plug keeps the old count until you press
**Done**. A number that is too small makes a message nobody reads; correct it at the first look at
the part.

**Before you go back to an older release by hand,** take every `care` out of `laundry.yaml` and
apply: an older release refuses the whole file, so there would be no laundry.

## 6. Taking it out

Remove `cave/laundry.yaml` and run `sudo -u cave ./cave apply`: every entity of the laundry goes,
the plugs' switches are shown again in Home Assistant's own dashboards, and the card goes.

## 7. The checklist

Before you rely on it, go through [hardware-acceptance.md](hardware-acceptance.md#13-laundry).

## Sources

- AVM, FRITZ!Smart Energy 200 and 201: switching capacity and conditions of use, as concept
  section 16 lists them under "Laundry".
- pyfritzhome 0.6.21's own test data for a FRITZ!DECT 200 (its file of a power meter's device list):
  the power in mW, the energy in Wh, as the simulated plug reports them (`sim/cave_sim/fritz/box.py`).
- Shelly Plug M Gen3: as [lamps.md](lamps.md#sources) lists it.
