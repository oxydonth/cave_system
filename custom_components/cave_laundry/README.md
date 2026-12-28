# cave_laundry

Tells when the washing machine or the dryer is done, from how much power each draws through a
smart plug, and switches neither (concept section 17; work package 55). The guide for setting it
up is [docs/laundry.md](../../docs/laundry.md); this file describes the integration.

## What it reads, and what it never does

`configuration.yaml` holds an empty `cave_laundry:` entry. The integration creates its one config
entry itself and reads the applied copy `cave/.applied/laundry.yaml` at its start and on
`cave_laundry.reload`, which `./cave apply` calls on every run. A home without the file has no
entity, no card and no notification of the laundry; an invalid file gives none either, and the
repair notice `applied_file_invalid` with every problem, which `cave` counts as not healthy.
`cave_laundry.reload` changes the applied configuration and requires an administrator (Home
Assistant enforces it); a call that carries no user, such as `./cave apply` with the script token
or an internal call, is allowed, as it is for Home Assistant's own administrator-only services.

Per machine it follows three entities of the plug, of any make: the power sensor (W, kW or mW),
the energy counter (kWh, Wh or MWh; optional) and the switch (optional). It reads them and calls
no service of them, nor of any other entity of a plug (rule L1): the only services it calls are
`script.cave_notify`, `script.cave_notify_clear` and `persistent_notification`. A test reads every service call of this
directory and fails when one is added (`tests/cave_laundry/test_never_switches.py`). The plug's
switch is hidden in Home Assistant's own dashboards, by the shared helper `hiding.py` of work
package 46, so that nobody switches it there by mistake; it is shown again when the machine is
taken out of the file.

## The file

```yaml
version: 1
refresh: "00:02:00"            # optional: how often the plug's power changes at most
machines:
  - id: washing_machine         # the end of the entity IDs
    name: Waschmaschine         # in the notification and on the card
    power: sensor.waschmaschine_power
    energy: sensor.waschmaschine_energy   # optional
    switch: switch.waschmaschine          # optional, read only
    max_power: 3680             # what the plug carries, from its rating
  - id: dryer
    name: Trockner
    power: sensor.trockner_power
    max_power: 3680
```

Every key, its default and its bounds are in concept section 17.4. `kind` (`washing_machine` or
`dryer`) chooses the defaults and may be left out when the `id` is one of the two. The defaults
that depend on how long the plug holds a reading follow `refresh`:

| Key | Washing machine | Dryer |
|---|---|---|
| `start_power`, `start_after` | 10 W for 1 minute | 300 W for 1 minute |
| `stop_power` | 5 W | 5 W |
| `ignore_short` | half a refresh, at least 1 s | a refresh plus 1 minute |
| `stop_after` | 10 minutes, or 4 min 30 s + `refresh` + `ignore_short` when longer | 5 minutes, or `ignore_short` + 2 minutes when longer |
| `min_run` | 10 minutes | 10 minutes |
| `remind_after` | none | none |
| `tell_short_run` | refused | `false` |
| `off_power` | none | none |

With a FRITZ!Box's refresh of two minutes (the default) that gives `ignore_short` 1 and 3 minutes
and `stop_after` 10 and 5 minutes; with a plug that reports at once (`refresh: 10`, a Shelly), 5
and 70 seconds and the same `stop_after`. They come from the simulated cycles
(`sim/cave_sim/fritz/cycles.py`) seen through either plug:

- A washing machine washes in drum turns of 10 to 20 seconds with stops below 5 W between them,
  and pauses near 2 W for up to four minutes. Its `ignore_short` is shorter than one held reading,
  so that every turn the plug shows ends L3's waiting: with a FRITZ!Box most turns fall between
  two refreshes and every reading lasts at least about 90 seconds; a fast plug shows each turn,
  which lasts longer than 5 seconds. Its `stop_after` is longer than the longest pause as seen.
- A dryer's crease protection turns at about 150 W for 20 seconds every five minutes after its
  program: its `start_power` lies above that, and its `ignore_short` covers one turn held for a
  refresh and Home Assistant's poll.

The validator is `python -m custom_components.cave_laundry.validate cave/laundry.yaml`, run by
`./cave apply`, by `cave update` on the applied copy against a new release, and by `cave restore`.
Each message names the field, for example
`Field "machines[0].max_power": must be above 100 W and at most 3680 W, but is 5000 W.`

`price_entity` (optional, outside the machines) is a `sensor`, `number` or `input_number` with
the unit `EUR/kWh`. It may be `sensor.cave_costs_electricity_price`, the price the costs publish
for their measured devices; no other entity of the system, and this one only as `price_entity`.

**What a run cost** (rules K13 to K15). A run that ended, done or stopped, is priced once, at the
price of the moment it is told (`stop_after` after the program's end), from the energy of the run,
rounded to cents half up. A price beyond 100 EUR/kWh either way counts as unusable. An older
release refuses a file with `price_entity`: remove it before going back. With a price that changes within the run it is an approximation; the
costs' hourly figures are the exact ones. A later change of the price changes nothing. Without a
usable price, or without the run's energy, there are no euros: the message is the one without a
price and the sensor's `not_priced` says why. Without `price_entity` nothing of this happens. The
price is read only at a run's end, so it does not matter which of the two integrations starts
first.

## The rules

`logic.py` holds rules L2 to L8 of concept section 17.3 without Home Assistant: every function
takes the time and the readings. All times count from the readings' changes, never from polls.

- **L2**: idle, a machine is running once its power has been at or above `start_power` for
  `start_after`. The run started when the power first reached `start_power`, and its energy counts
  from the counter's reading of that moment.
- **L3**: running, it waits for its end while the power is below `stop_power`. Before the run has
  lasted `min_run` any rise ends the waiting; after that, only a rise that lasts longer than
  `ignore_short`. When the waiting has lasted `stop_after`, the run has ended at the moment the
  waiting began. A rise that is under way then holds the end back only while it reaches
  `start_power`: a dryer's crease protection does not, a washing machine going on after a pause
  shorter than `stop_after` does. A run shorter than `min_run` is none: nothing is said.
- **L4**: a run that ended is told once, with the button "Emptied"; with `remind_after`, again at
  most three times until it is emptied. Done becomes idle when "Emptied" is pressed (the button
  `button.cave_laundry_<id>_emptied` or the phone's), when the next run starts, or 12 hours after
  the end. With `off_power` (below `stop_power`), a done or stopped machine is also idle once its
  power has been below it for two refreshes, after a reading at or above it since the run was told:
  it has been switched off. One that draws less from the moment it is told stays done; an unknown
  reading counts as neither. An older release refuses a file with `off_power`: remove it before
  going back.
- **L5**: while the power is unknown nothing starts or ends, and L3's waiting begins again when it
  reads again. An energy counter that goes down during a run makes its energy unknown.
- **L6**: a run during which the switch was off, or the power was unknown for longer than
  `refresh` and at least two minutes, ends as `stopped`, and the notification says why. A plug on
  Wi-Fi that reconnects within that time (Home Assistant's Shelly integration tries every 60
  seconds) ends nothing. A power that is unknown when
  Home Assistant starts is no loss of the plug.
- **L7**: the phase, the run's start, its energy at the start, what it has seen and whether an ended
  run was seen on (L4) are stored in `.storage/cave_laundry` and survive a restart and a reload; the
  waiting of L3 and the two refreshes of L4 begin again.
- **Y6** (work package 84): every run that ended, done or stopped, is recorded once in
  `.storage/cave_laundry.runs`, for good: the machine, when it finished, its minutes, kWh and euros
  (the last two left out where not known). The last run of each machine is added at a start if it is
  missing. Nothing shows the list yet.
- **L8**: a power above `max_power` for two refreshes turns on the problem sensor and sends one
  notification; it goes off once the power has been at or below the limit for two refreshes.
  Nothing is switched off.

- **L15** (only with a dryer's `tell_short_run: true`): a run shorter than `min_run` whose dryer
  is still switched on is told once, without a button. It is no run: the machine is idle. Begun
  within an hour of a done run's end (`done_at` in the store) the message says the laundry is
  probably dry already, else to check the dryer; it never says that it broke off. Nothing is said
  after an unknown reading or a restart until the dryer draws `start_power` again. The message goes
  at the next run or after 12 hours (`short_told`). With the key,
  `start_after` must be longer than `refresh`, or the file is refused. An older release refuses a file with the key:
  remove it before going back.

## Care by use

A machine's `care` (concept section 17.3, L9 to L14) reminds somebody after real use:

```yaml
version: 1
machines:
  - id: dryer
    name: Trockner
    power: sensor.trockner_power
    max_power: 3680
    care:
      - id: heat_exchanger
        task: Clean the heat exchanger
        every_runs: 30          # your number is in the machine's manual
```

1 to 5 entries per machine. `id`: lower-case letters, digits and single `_`, starting with a
letter, not ending with `_`, at most 30 characters, unique in the machine. `task`: what to do, at
most 60 printable characters; a full stop at its end is dropped. `every_runs`: a whole number from
2 to 1000. No default and no suggestion. The count is the number of the machine's runs (Y6) since
the count began, done or stopped. It is told at the number and again after as many runs more, only
from 08:00 until before 21:00. "Done", on the dashboard or the phone, begins the count at zero.
Stored in `.storage/cave_laundry.care`; a home without `care` has no store and no entity of it.
An older release refuses a file with `care`: take it out before going back by hand.

## Entities

| Entity | What it shows |
|---|---|
| `sensor.cave_laundry_<id>` | `idle`, `running`, `done`, `stopped`; unknown while idle with an unknown power. Attributes `power`, `started`, `finished`, `duration` (minutes), `energy` (kWh), `since`, `reason` (`switched_off` or `unreachable`); with `price_entity`, `euros` or `not_priced` of a run that ended. |
| `button.cave_laundry_<id>_emptied` | "Emptied" |
| `binary_sensor.cave_laundry_<id>_problem` | The plug carries more than `max_power` (L8); attribute `messages`. |
| `binary_sensor.cave_laundry_<id>_care_<entry>` | With `care`: on while the care is due; named by the task. Attributes `count`, `every`, `unit` (`runs`), `since`. |
| `button.cave_laundry_<id>_care_<entry>_done` | "Done: `<task>`": the count begins at zero. |

Each machine is a device of its own, named as the file names it. Another entity that already has
one of these IDs makes the repair notice `entity_id_taken`.

## The month in numbers

The action `cave_laundry.month` (`month`, `"2026-11"`, optional: the month of yesterday) answers, per
machine, the runs, their kWh and euros for the month, the month before and the same month a year
earlier, and changes nothing. Every user may call it. A run counts to the day it finished, runs count
from the day the list of runs began, a run without a kWh or a price is left out of that sum and the
answer says of how many it is known. No time of a run is in the answer.

## Notifications

Through `script.cave_notify` with the title "Laundry", or a persistent notification while the
script does not exist:

| When | Text |
|---|---|
| Done | `Waschmaschine is done: 1 h 42 min, 0.9 kWh.` (`energy not known` without one); with a price `..., 0.9 kWh, 0.29 €.` (German `0,29 €`), as the stopped messages do |
| A reminder | `Reminder: Waschmaschine is done: 1 h 42 min, 0.9 kWh. Press “Emptied” once it is emptied.` |
| Switched off | `Waschmaschine may have stopped before its program ended: its plug was switched off during the run. It ran 31 min, 0.3 kWh.` |
| Not reachable | `Waschmaschine may have stopped before its program ended: its plug could not be reached from 10:20 to 10:27, and a power cut cannot be told from a lost connection. It ran 40 min, energy not known.` |
| Short run, soon after a done one (L15) | `Trockner ended after 8 min: the laundry is probably dry already.` |
| Short run (L15) | `Trockner ended after 8 min. Either the laundry is dry already, or it stopped: check the door, the water container and the lint filter.` |
| Overloaded | `The plug of Waschmaschine carries more than its limit of 2300 W (2450 W) for longer than two refreshes. Replace it by a plug that carries the machine; the system does not switch it off.` |

The id is `cave_laundry_<id>` (the overload's `cave_laundry_<id>_overload`). The done and stopped
notifications carry the button "Emptied" as `CAVE_LAUNDRY_EMPTIED:<id>|<end>`, `<end>` being the
run's end in whole seconds since the Unix epoch; the integration listens to the phone app's event
`mobile_app_notification_action` and acts only on the button of the run that ended last.
"Emptied", a new run, the 12 hours and, with `off_power`, switching the machine off remove the
notification from Home Assistant's UI. With
`recipients`, each recipient's copy has the notification id as its `tag`, so a later message of
the same kind replaces it, and the same moments call `script.cave_notify_clear` with that
tag once per recipient, after Home Assistant has started (the overload's is never removed).
Without `recipients` no tag is sent and the copy on the phone stays; its button then does
nothing. Messages and removals wait for each other: each call of a script is given 20 seconds,
then the next one has its turn, so a script that hangs holds no overload message back for
longer per call. The
notification package's "Heating problem" leaves this integration's problem sensors out. A plug
that stays unavailable is reported as "Device unavailable" by the package, as every device that
matters.

A due care is told as `Waschmaschine has run 30 times since this count began. Clean the lint
screen.`, with the id `cave_laundry_<id>_care_<entry>` and the button "Done" as
`CAVE_LAUNDRY_CARE:<id>|<entry>|<since>`; "Done" removes it from Home Assistant and, with
`recipients`, from their phones.

The optional key `recipients` of the file (a list of `notify.` actions, each once) sends each message to
those phones instead of the helper's; absent or empty, the helper's. The language is that of
`input_select.cave_message_language` (English unless it says `Deutsch`); the sentences are in
`texts.py`.

## Taking it out

Remove `cave/laundry.yaml` and run `./cave apply`: the applied copy goes, the reload removes every
entity and device of the laundry, the plugs' switches are shown again, and the dashboard loses the
card. The stored state `.storage/cave_laundry` stays until the integration's entry is removed; the
list of runs `.storage/cave_laundry.runs` is never removed.
