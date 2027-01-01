# cave_costs

What the heating costs, from the heat cost allocators' readings and the landlord's bill
(concept section 15, work package 27), and what the air conditioner's electricity costs, from its
own energy counter (rule K8, work package 29). The guide for the owner, in the order the work is
done, is [docs/costs.md](../../docs/costs.md); this page is the reference.

`cave_costs` sits beside `cave_heating` and reads nothing of it but the room ids and names of
the applied `heating.yaml`; of the cooling, the room ids and names of the applied `cooling.yaml`
and the state of each cooled room's `climate.cave_cooling_<room>`. It writes nothing to the
heating, the cooling, a thermostat or any device (rule K1): the only services it calls are the
notify action of `input_text.cave_notify_service` (through `cave_push.send` while
`cave_push.ready` is `on`), `persistent_notification`, and `script.cave_notify` and
`script.cave_notify_clear` for the one request of the daily summary. With readings
by radio (work package 30) it also subscribes to the topics of
[Readings by radio](#readings-by-radio-work-package-30) through Home Assistant's MQTT
integration.

## How it is set up

`homeassistant/configuration.yaml` holds an empty `cave_costs:` entry, and `compose.yaml` mounts
the integration, so it is always loaded. It creates its one config entry itself. It then reads
the applied copy `cave/.applied/costs.yaml` in Home Assistant's configuration directory:

- **No file** (a home without costs): no entity, no view, no notification. Its services exist
  and refuse with "No cost configuration is applied".
- **A valid file**: the entities below, the reminders, and the costs view of the dashboard.
- **An invalid file** (which `./cave apply` never writes): no entities and a repair notice
  naming every problem. Its ID, `applied_file_invalid`, is a contract (concept section 4.5,
  "Healthy"): while it is open, `cave` counts the stack as not healthy.

A stored file it cannot read (`.storage/cave_costs.readings`, `.storage/cave_costs.weights`,
`.storage/cave_costs.cooling`, `.storage/cave_costs.electricity`), or a part of one (the readings, the reminders), starts from its
first-start value: no readings, nothing remembered, nothing counted. It is logged and reported once
by the repair notice `stored_state_unreadable`, which names it and leaves the stack healthy. The
file, with its typed-in readings, is kept unchanged beside it as `<file>.unreadable-<UTC time>` (at most
three per file), named in the notice, and is in the backups (concept section 11, "Stored
state the code cannot read"; how to bring a copy back: [docs/operations.md](../../docs/operations.md#a-part-of-the-stored-state-could-not-be-read)).

The edited file is `cave/costs.yaml`, next to `cave/heating.yaml`. `./cave apply` validates it
completely against the `heating.yaml` and the `cooling.yaml` it applies at the same time (or no
cooling, without `cave/cooling.yaml`), and stores the applied copies only when all are valid; without `cave/costs.yaml` it removes the applied copy, so the
costs are taken out. It then generates the dashboard with the costs view and calls
`cave_costs.reload`. A home without costs has no applied copy and nothing for `cave update` to
check.

The validator runs without Home Assistant, in a one-off container of the Home Assistant image,
with `/config` as the working directory:

```sh
python -m custom_components.cave_costs.validate cave/costs.yaml \
    --heating cave/.applied/heating.yaml --cooling cave/.applied/cooling.yaml
```

Exit status 0 means valid; 1 means not valid or not readable, with one sentence per problem
naming the radiator, room or bill and the field; 2 means it was called wrongly. Without
`--heating` it reads the applied `cave/.applied/heating.yaml`. Each `room` of `cooling.rooms`
must be a cooled room of the file `--cooling` names; without `--cooling` that is the applied
`cave/.applied/cooling.yaml`, and a home without it cools no room. `--no-cooling` says that the
costs are applied without any cooling (`./cave apply` passes it when there is no
`cave/cooling.yaml`). A cooling file that cannot be read is a problem of its own; whether it is
a valid cooling configuration is for `cave_cooling`'s validator to say, and only its rooms' `id`
are read here.

## costs.yaml

Version 1. Every key except `version`, `reference_date` and `radiators` is optional, and a scale,
rating factor or price may be left out while it is not known: the configuration is still valid,
the units are shown raw and the euros "not priced" (rule K2). Numbers are kept exactly as
written. Serial numbers are written in quotes, as on the display. Dates are `YYYY-MM-DD`.

```yaml
version: 1
reference_date: "12-31"          # the Stichtag: the billing period ends with this day (MM-DD)
display_restarts: true           # optional, default true; false when the displays do not start
                                 # again from zero after the reference date but keep counting

rooms:                           # optional
  - id: bedroom                  # a room of heating.yaml: only to give its floor area
    area: 14.5                   # square metres; with every room's area the base share is
                                 # spread over the rooms, otherwise shown for the flat only
  - id: hall                     # a room of its own: a radiator without a thermostat
    name: Flur
    area: 6

radiators:
  - id: living_window            # fixes the entity IDs
    name: Wohnzimmer Fenster     # optional, default the id
    room: living_room            # a room of heating.yaml, or one declared under rooms
    allocator:                   # the first allocator on this radiator
      serial: "12345678"
      from: 2020-10-01           # when it was installed
      start_value: 0             # optional, default 0
      key: "00112233445566778899AABBCCDDEEFF"   # optional, with radio: its AES key, a secret
    exchanges:                   # optional, in the order they happened (rule K3)
      - date: 2025-03-10         # the new allocator counts from the start of this day
        final_value: 650         # the old allocator's last value
        serial: "12345679"       # the new allocator
        start_value: 0           # optional, default 0
        key: "..."               # optional, with radio: the new allocator's key
    ratings:                     # optional: scale and rating factor by ranges of validity
      - from: 2020-10-01         # the start of a device: the first, or an exchange's date
        to: 2025-03-09
        scale: unit              # unit or product; left out while unknown
        factor: 1.12             # the rating factor of the unit scale; left out while unknown
      - from: 2025-03-10         # the last range has no end
        scale: product

bills:                           # optional: the heating part of each yearly bill
  - from: 2025-01-01
    to: 2025-12-31               # a reference date
    price_per_unit: 0.0873       # euros per rated unit of the consumption share
    base_share: 108.77           # the flat's base share (Grundkosten), euros
    heating_total: 354.96        # the heating part, hot water excluded, euros
    allocators:                  # the bill's table of allocators, for rule K6
      - serial: "12345678"
        rated_units: "1800.0"    # in quotes to keep the digits the bill prints
        reading: 1500            # optional
        factor: 1.2              # optional

prices:                          # optional: a price per unit without a bill
  - from: 2026-01-01
    to: 2026-12-31               # optional for the last range
    price_per_unit: 0.09
    source: landlord             # landlord or metering_company

advance_payment:                 # optional: the rough scale of rule K5
  monthly: 85                    # euros a month for heating
  consumption_share: 0.7         # optional, default 0.7
  includes_hot_water: false      # optional

outdoor_temperatures:            # optional: overrides of the built-in table (concept 15.4)
  means: {1: 0.5}                # a month's mean for every year, by month number
  months:
    "2026-01": {mean: -2.1}      # one year and month: its real mean ...
    "2026-02": {degree_days: 512.3}   # ... or DWD's degree-days of a station
  entity: sensor.outdoor_temperature   # optional: for the heating weight (concept 15.7), used
                                 # while its state is a number; the table otherwise

cooling:                         # optional: the air conditioner's electricity (rule K8)
  rooms:
    - room: bedroom              # a cooled room of the applied cooling.yaml
      energy: sensor.air_conditioner_total_energy_consumption   # its total_increasing counter
      rated_input: 1.5           # kW: the rated input of the unit's manual (PortaSplit 1.5)
      outdoor_temperature: sensor.air_conditioner_outdoor_temperature  # optional, calculator
  prices:                        # the electricity price per kWh by date ranges ...
    - from: 2026-01-01
      to: 2026-12-31             # optional for the last range
      price_per_kwh: 0.32
  # price_entity: sensor.electricity_price   # ... or an entity holding it (EUR/kWh), not both
  verified: 2026-07-20           # optional: the day the checklist compared the counter with a
                                 # meter; figures before it are labelled unverified
  margin: 1.5                    # optional, 1 to 5, default 1.5: the plausibility bound's margin

reminder:                        # optional; `reminder: false` for none
  day: 1                         # 1 to 28, default 1
  time: "09:00"                  # default 09:00

readings:                        # optional
  by: notification               # notification (default) or dashboard: only the persistent
                                 # reminder, also when a phone is named
  max_units_per_day: 200         # more units a day than this is held until confirmed

radio:                           # optional: the allocators are also received by radio
  driver: qcaloric               # wmbusmeters' driver; qcaloric is the only one

changes:                         # optional: what you changed and want to ask about
  - date: 2026-11-02             # the day of the change
    rooms: [living_room]         # rooms with a radiator here; left out: the whole flat
    what: "Thermostat on the second radiator"   # one line, at most 80 characters
```

The validator refuses, each with its field: a radiator whose room is neither a room of
`heating.yaml` nor declared under `rooms`; a room of its own without a name; two allocators on
one radiator on the same day; an exchange before the first allocator, or out of order; rating
ranges that overlap, leave a gap (also before the first allocator's start, or after a last range
with an end), or begin elsewhere than at a device's start (a scale or factor is valid from the
device's start, not from the day it became known); a factor in the product scale; bills whose
periods overlap, a bill whose period does not end on a reference date, and a bill line naming an
allocator that does not exist or was not in service then; price ranges that overlap or leave a
gap; a reference date that is not a day of every year (`02-30`, `13-01`, `02-29`); a serial
number written as a number; two allocators with one serial number; unknown keys. With `radio`:
a serial number that is not eight digits (the number the telegrams carry), a driver other than
`qcaloric`, and a `key` that is not 32 hexadecimal digits in quotes; that message never shows the
key. A `key` is kept in capitals. The validator's last line then says how many allocators are in
service and how many of them have a key, and `./cave apply` takes that line as the sign to write
wmbusmeters' files. For `cooling`: no room; a room named twice, or two rooms with one counter;
an `energy` that is not a `sensor`; a `rated_input` that is not positive or above 20 kW (a value
in W); electricity price ranges that overlap or leave a gap; `prices` and `price_entity`
together; a `margin` outside 1 to 5.
Whether a costed room is a cooled room of `cooling.yaml` is checked when the integration loads,
because the validator is given only `heating.yaml`: a room that is not leaves its counter
uncounted, and the problem sensor says so.
For `changes`: more than 50 entries; a `date` that is missing, not a day or with a time; `rooms`
that is empty or not a list, or names a room that is unknown or has no radiator; a room named
twice for one day (a change without `rooms` names every room); `what` missing, empty, longer than
80 characters or on more than one line. A release before the key refuses a file that has it
(`docs/costs.md`, section 13).

**The outdoor table.** Built in: the monthly mean air temperatures of Germany, the average of the
years 1991 to 2020 of the area means the Deutscher Wetterdienst publishes as open data
([`regional_averages_DE/monthly/air_temperature_mean`](https://opendata.dwd.de/climate_environment/CDC/regional_averages_DE/monthly/air_temperature_mean/),
column "Deutschland", files of 2 November 2026): January to December 0.9, 1.5, 4.6, 9.0, 13.1,
16.4, 18.3, 18.0, 13.8, 9.4, 4.8, 1.8 °C. Degree-days are a month's days times 20 °C minus its
mean when the mean is below 15 °C, as in VDI 3807 but from monthly means (rule K5); DWD's own
degree-days of a station replace that for the months entered.

## electricity: the measured devices (rules K12 to K16, concept section 15.9)

```yaml
electricity:                     # optional: what each device with a metering plug used and cost
  devices:
    - id: dryer                  # fixes the entity IDs; different from every room's, radiator's
                                 # and other device's id, and not home or base
      name: Trockner
      energy: sensor.trockner_energy   # the plug's total_increasing counter, kWh or Wh
      max_power: 3000            # W, the most the device draws: the bound of rule K8
  prices:                        # as cooling.prices; or price_entity, or neither (kWh only)
    - {from: 2026-01-01, price_per_kwh: 0.30}
  # price_entity: sensor.electricity_price   # EUR/kWh
```

`electricity` has its own `prices` or `price_entity`: `cooling`'s are not shared. A counter is
named once, the cooling's included. `max_power` is from 10 to 20000 W; the margin of rule K8 is
its default 1.5 and not a key here.

The hours are counted, held, priced and summed by the cooling's code (`cooling.py`, `metering.py`;
rule K12), with the same dips, resets, gaps and price changes. A plug's counter measures, so every
figure is *read* from the start; there is no `verified`. An hour without a price gives kWh only,
never zero euros (K13); it leaves its device and the sum without euros, not the other devices. The
view's sum is that of the measured devices, not of the flat (K16). What is kept is in
`.storage/cave_costs.electricity`, a file of its own: the cooling's file and version stay as they
were, so a release before this one still reads the cooling's history (it refuses a `costs.yaml` with
`electricity`, so remove that block before going back).

`sensor.cave_costs_electricity_price` is the price of this moment: today's range, or the price
entity's value. It is unavailable without one, and while the price entity is missing, unavailable,
not a number or in another unit; the hourly figures keep the last price then. The laundry may name
it as its `price_entity` (`cave/laundry.yaml`).

## How the figures are made

All in `model.py` and `report.py`, pure Python without Home Assistant, from the readings and the
configuration.

- **The chain** of a radiator: its readings; at the end of each reference date the
  reference-date value and the zero the display starts again from; at each exchange the old
  device's final value and the new one's start value. What the display counted between two
  neighbours is their difference; a reference-date value not entered makes the stretch around it
  unknown, never guessed. The chain begins where the display started counting the period of
  the first reading: the end of the last reference date before it, where the allocator in
  service then started from zero (its current value is the consumption of the running
  period), or, for a radiator whose first allocator was installed after that, its start with
  its start value. Displays that keep counting (`display_restarts: false`) have no such zero:
  the new period starts at the reference-date value, and so does the chain, which is unknown up
  to the first reading until the value of the last reference date before it is entered with
  that reading. Exchanges in between join the chain with their final and start values. A
  billed period in which the readings begin is therefore counted from its start, as the bill
  counts it.
- **Rated units** are the displayed units times the factor of the device (unit scale), or the
  displayed units (product scale); unknown while either is. Euros come only from rated units,
  except the rough scale.
- **Prices** (rule K4): readings in a billed period are priced at its bill (*read*); otherwise at
  a price whose range covers them, or at the newest bill before them (*provisional*); otherwise,
  with an advance payment, at the rough price (*rough*). Never outside a price's range. The base
  share of a day comes from its bill, else the newest bill before it, else the rough scale; it is
  spread over the rooms by floor area only when every room has one.
- **The rough scale** (rule K5): the yearly advance times the consumption share, divided by the
  flat's units of the twelve months before each radiator's last reading, or, before twelve
  months, by its units so far scaled up by the degree-days of the year against those they cover.
  The rest of the advance is the base share, spread evenly. A year's rough euros add up to the
  advance payments; they cannot foretell a refund or a back payment, and the view says so.
- **Cents** (rule K5): every figure is exact and rounded once, half up; the rooms get the flat's
  rounded total by the largest-remainder method, so they always add up to it, and each
  figure's `parts` get its own total the same way.
- **A month** runs from the radiator's first reading in the ten days from the reminder day to the
  same reading of the next month; **this period** from the end of the last reference date to the
  newest reading, **the previous period** from the reference date before to the last one. A
  previous period with a bill shows the bill's figures (*billed*), with the readings' beside them.
- **The bill** (rule K6), when a radiator was read in its period (otherwise it gives its price
  only and is `not_compared`): per allocator, its rated units from the readings against the bill's,
  a difference counting when it exceeds half a unit of the last digit printed; for the flat, the
  heating total from the readings against the bill's, to the cent. A difference turns the problem
  sensor on.
- **The monthly information** (rule K6) in units is compared with the radiators' rated units of
  the month; in kWh it is shown beside them, and the month-to-month change of each as a ratio.

## The estimate and the calculator (concept section 15.7, rules K7 and K9)

In `counters.py`, `estimate.py` and `calculator.py`, pure Python like the rest.

**The two counters.** Per room of `heating.yaml` that has a radiator here, the integration reads
the heating's contracts (concept section 5.2), and nothing else: `sensor.cave_<room>_reason`, the
target (attribute `temperature` of `climate.cave_<room>`), `number.cave_<room>_comfort_temperature`,
`number.cave_<room>_eco_temperature` and `number.cave_away_temperature`. While the reason is
`comfort`, `preheat`, `eco`, `away`, `boost`, `override`, `mould` (the mould protection, concept
section 5.12), `holiday` or `warmup` (holiday mode and its warm-up, section 5.11), every hour counts as **degree-hours** the target
minus the outdoor temperature (when positive) and as **hours with radiators wanted on** its
length; nothing during `summer`, `room_off` and `window`. While the reason sensor or the room
thermostat is unavailable or unknown (the FRITZ!Box or the heating unreachable), the last known
reason and target hold, because the thermostats keep the target they last received (R9). The
outdoor temperature is the state of `outdoor_temperatures.entity` while it is a number and the
entity is a temperature in °C (°F is converted; another unit, none, or a device class other than
`temperature` is not used, and the problem sensor says why); else the mean entered for the year
and month (`months`, a `degree_days` month as the mean it implies); else the table's long-term
mean. The hours are kept, each with its reasons, targets, schedule temperatures and outdoor
temperature, in the integration's own storage `.storage/cave_costs.weights`, one short line of
text per room and hour (about 0.7 MB per room-year as Home Assistant writes it), saved every full
hour and at a stop. A closed hour is encoded once, and Home Assistant writes the file away from
the event loop. After a restart the time since the last save is counted with the state last seen
(the thermostats keep their target meanwhile), so a restart neither loses nor double-counts an
hour. Nothing is pruned yet: a room-year is small, and the calculator may ask for any past
period.
The totals are `sensor.cave_costs_<room>_degree_hours` (K·h) and
`sensor.cave_costs_<room>_heating_hours` (h), both `total_increasing`, so Home Assistant keeps
their long-term statistics; they change at every full hour.

**Target, not reading.** The weight uses the room's target, not the thermostat's own reading,
which sits next to the radiator and reads high while it heats (concept section 3.1). Compared on
six synthetic winters of the simulators' room model (`sim/cave_sim/season.py`, October to April:
an ordinary one, another, a restless one with 4 K daily departures, a heavy room, one with a
fortnight away and a daily window, one 2 K colder than the table), with the table's monthly means
as the outdoor temperature: the target's estimate missed the model's true daily heat by 10.0 to
15.7 % of the season's heat (the sum of each day's error), the reading's by 10.4 to 16.4 %, on
every season a little more; the worst single day 44 to 69 % of its month's mean day by the
target, 47 to 73 % by the reading. So the target stays. Both are dominated by the weather: with
the real hourly outdoor temperature (an entity) the target's error falls to 0.9 to 1.8 %, the
worst day to 4 to 9 % (`tests/cave_costs/test_estimate.py`).

**The estimate** (rule K7). Between two readings of an allocator its units are spread over the
days by its room's degree-hours, in hundredths of a unit by the largest-remainder method, so the
days add up to each reading exactly; an interval across an exchange is spread as one, with its
units summed by rule K5. An interval without degree-hours (the radiators off throughout while
the allocator counted) is spread evenly over its time and labelled so; one with hours the
counters have no record of (before they began, or in a room of its own without a thermostat) is
spread by the table's degree-days and labelled so. Neither enters the fit. **The factor** of an
allocator is its units over the fitted intervals of the current heating season (1 July to 30
June) divided by their degree-hours, or over every fitted interval while the season has fewer
than three; its spread is the spread of the intervals' own ratios, weighted by their
degree-hours. After the last reading each day is the factor times the day's degree-hours,
labelled `factor`, until the next reading replaces it. A radiator without readings shows no
estimate. A day with a part that is not estimated (after the last reading without a factor or
without the heating's hours, or in an interval whose units are not known) has no figure: the
sensors name it under `missing`, and `days` shows no units for it. Intervals that end before the
counters' running hour are computed once and kept until the next reload. Everything estimated is of the kind *estimated* (rule K2), or *rough* where the rough
scale prices it.

**The error to expect.** With the table, a single day's estimate is typically 15 to 25 % off and
can be off by up to about three quarters of its month's mean day, because a day's heat follows
its weather and the weight knows only the month's mean; a week much less, and the days of an
interval add up to its reading exactly. The tests hold every day of each synthetic season within
80 % of its month's mean day and the season's summed daily error within 18 % of its heat; with an
outdoor entity within 12 % and 3 %.

**The calculator** (rule K9). The service `cave_costs.calculate`, or the helpers on the view and
its button, ask: a room's or every room's `comfort_temperature`, `eco_temperature` or
`away_temperature` changed by some kelvin, `comfort_hours` a day longer or shorter by some hours
(the eco hours next to comfort ones become comfort, or the reverse), or `away_days`, the home in
`away` for some days (the mean change of a day, times the days). Over a period, by default the
last complete heating season with readings, else everything since readings began, it recomputes
each room's degree-hours hour by hour with the changed targets and the same outdoor temperatures,
and multiplies the difference by each allocator's factor over the period's intervals. It answers
in units (rated where every factor is known), in percent of what was read and, where a price
exists, in euros of that price's kind; the range is the factor plus and minus its spread and
nothing else. Euros are priced day by day, each day at its own price as rule K4 prices a
reading's days, and labelled with the weakest kind used; a day with a change and no price leaves
the answer without euros. It answers only when every radiator it covers has at least three
reading intervals with positive degree-hours inside the period, covering at least 90 calendar
days of the home's time zone together (1 January to 1 April is 90 days, across the clock
change), and otherwise says, per radiator, what is missing. A period with an end (`to`) but no
start (`from`) is refused with that reason. A room of its own (no thermostat) is left out and named. The
answer lists what the model leaves out, the outdoor temperature first where the table's means
were used, and for a longer or deeper setback that it saves less than its degree-hours say. On
the synthetic winters a cooler comfort by 1 K came out within 10 % of the room model's true
saving, a winter 2 K colder than the table made the stated saving 8 to 18 % larger and its real
monthly means entered made it no larger, and two comfort hours less a day saved less in the model
than the calculator said (`tests/cave_costs/test_calculator.py`). It computes and writes
nothing: `tests/fritz_home/test_estimate.py` counts the services the heating receives during a
calculation, none.

## The cooling's electricity (rule K8, concept section 15.5)

In `cooling.py`, pure Python like the rest; `cooling_runtime.py` connects it to Home Assistant.

**The source.** The cooled room's energy counter in `cooling.rooms`, the
`sensor.<unit>_total_energy_consumption` of Home Assistant's Midea integration (kWh, state class
`total_increasing`), through Home Assistant's own hourly long-term statistics of it, never its
state: the recorder has already applied its rules (concept section 15.5), so an unavailable
counter leaves no row and the consumption of an outage appears in the hour it is heard again; a
value that falls by less than 10 % lowers the sum (a dip); one that falls further starts a new
cycle whose whole value is counted (a reset, and so also a misdecoded drop); a jump up is
counted. At five past each hour the integration reads the last 400 days of hourly rows (`sum`)
and keeps each hour's change since the row before, with the hours between them.

**The hours.** In time order, per room:

- A negative change is not counted and is carried forward; the next rises pay it back first, so
  a dip and its recovery count nothing.
- A rise, less what is carried, is held when it exceeds `rated_input` times the hours since the
  row before (the last valid value) times `margin`: 1.5 kW, one hour and 1.5 allow 2.25 kWh, three
  hours without a value 6.75 kWh. A held hour counts nothing and is not priced; the problem sensor
  is on for 31 days with "Cooling <room>: the energy counter rose by … kWh in the hour from …,
  more than the unit can draw in … hour(s) (at most … kWh); the hour is held and counts nothing.
  …", and the sensors list it under `held`. The statistic of a misread hour is corrected in
  Home Assistant (**Developer tools**, **Statistics**, the counter, *Adjust sum*); the next full
  hour reads the corrected rows and counts it.
- The rated input is the unit's from its manual: the PortaSplit's technical data give 1500 W
  ("Nennleistung", EN 60335-1) and 1230 W cooling (Midea, *PortaSplit Gebrauchsanweisung*,
  German, "Technische Daten", printed page 14,
  [PDF](https://www.midea.com/content/dam/midea-aem/de/klimatisieren-heizen/portasplit/PortaSplit-Gebrauchsanweisung-DE.pdf),
  read on 5 December 2026), so `rated_input: 1.5`. Take yours from the type plate.

**The price** (rule K4): a range of `cooling.prices` from the start of its first day to the end of
its last, or the value of `cooling.price_entity` (a number in EUR/kWh or €/kWh) from the moment
the integration saw it until it changed, kept in the storage. An hour is priced at the mean of the
prices over it, weighted exactly by the time each held, only when prices cover all of it; a price
never applies outside its range. Without any price the figures are in kWh only. While the price
entity is missing, `unknown`, `unavailable` or not a number, the last price it showed holds, as
the unit keeps cooling while its entity is unavailable: a restart before the entity has its state,
or a short outage of it, costs no hour its euros. An entity that does not exist once Home
Assistant has started is named by the problem sensor. A value below zero is a price, which a
dynamic tariff can briefly show: those hours lower the euros. A value in another unit is not a
price: the hours from then on have no price until it shows one again, and the problem sensor
says why.

**The kinds** (rule K2): an hour before `cooling.verified` is *unverified* (the unit's own
counter, not yet compared with a meter), from that day on *read*; a figure of both is
unverified. Euros are rounded once per figure, the rooms' figures given the flat's cents by the
largest-remainder method (rule K5).

**The periods**: `today`, `yesterday`, `this_month`, `last_month`, `this_year` and `last_year`
(calendar days, months and years of the home's time zone; the year holds the whole summer). The
figures count full hours up to the last one the recorder has compiled, so "today" lags by up to
an hour and five minutes.

**Another counter**: when `energy` names another entity, as the checklist asks when the unit's
counter disagrees with a meter, the hours before the hour it was applied stay the old counter's,
and from that hour on the new one counts. The new counter's earlier hours, perhaps of another
appliance on the same metering plug, are not counted; each counter's dips are paid back only by
its own rises.

**What is kept** (rule K10): the hourly changes of each counter, which counter is the room's from
which hour, the price entity's values and the hours the unit cooled, in
`.storage/cave_costs.cooling` (version 2; a file of version 1, keyed per room or per room and
counter, is migrated when it is loaded), saved every full hour and at a stop; every backup
contains it. The figures are computed from it again at every start, and the hourly energy is
also written as the integration's own long-term statistic `cave_costs:<room>_cooling_energy`
(kWh, `sum` and the hour's `state`): whole at every start, then every hour from the first hour
that changed. When the database loses the statistics, the figures come back from the storage at
once and that statistic at the next start; the counter's own statistic starts again with its next compiled hour, so the energy
between the loss and that hour's first row is not counted.

**The cooled rooms**: `./cave apply` refuses a room of `cooling.rooms` that the `cooling.yaml`
it applies with the costs does not cool (the validator's `--cooling`, below). Should the applied
copies still disagree, say after a restore of one file by hand, only a room of `cooling.rooms`
that the applied `cooling.yaml` cools is counted; otherwise the problem sensor says "Cooling costs: "<room>" is not a cooled room of the
applied cooling.yaml, so its electricity is not counted". A counter that does not exist, has no
state class `total_increasing` (so no long-term statistics) or is in another unit than Wh, kWh
or MWh turns the problem sensor on until it is fixed. A home without `cooling` has no cooling
entity and the calculator refuses the cooling.

**The calculator for cooling** (concept section 15.7, rule K9): `change: cooling_target`, `amount`
in kelvin (+2 cools to two degrees warmer), a cooled room or every one. It counts, for every hour,
how long the unit cooled (the attribute `cooling` of `climate.cave_cooling_<room>`) at which target
(its `temperature`) and outdoor temperature (the room's `outdoor_temperature` while it is a number,
else as for the heating weight: `outdoor_temperatures.entity`, else the table), and from that the
hour's cooling degree-hours: outdoor minus target while cooling, when positive. Per room the
factor is the counted kWh over the degree-hours of the period's days, its spread the spread of
the days' own ratios; the answer is the factor times the change of the degree-hours with the
changed target, in kWh, with that range, in percent of the kWh counted and in euros where every
hour changed is priced. It needs `cooling.verified` and at least 30 days from that day in the
period with rows and without a held hour, per room, and refuses otherwise with what is missing;
by default the period is the last calendar year when the counter was verified before it began,
else from the verified day (or the counter's first day, if later) to today. Its
answer is labelled coarse (`coarse: true`, and a caveat that says why). It writes nothing.

## Readings (rule K3)

Kept as entered, in the integration's own storage `.storage/cave_costs.readings`, which every
backup contains. A value lower than the one before within a billing period is refused with the
reason; across a reference date it is accepted, and the reference-date value is asked for. A
value meaning more units a day since the reading before than `max_units_per_day` is held until
confirmed. A correction is a new entry superseding the old one, which is kept. Everything is
computed from the stored readings again after every entry.

The readings are long-term statistics per radiator, `cave_costs:<radiator>_units` (an external
statistic): at the start of the hour of each reading its value (`state`) and the raw units
counted since the chain began (`sum`). They are written anew from the storage after every entry
and correction, and at every start for a radiator whose statistics are missing (rule K10).

## Readings by radio (work package 30)

With the block `radio`, `./cave apply` writes wmbusmeters' configuration and one meter file per
radiator, for its allocator in service (the newest, after an exchange the new one), with its key,
into `CAVE_DATA/wmbusmeters` (`ops/cave_ops/radio.py`, concept section 15.3). It asks this
integration which allocators those are, in a one-off container of the Home Assistant image:

```sh
python -m custom_components.cave_costs.meters cave/.applied/costs.yaml
```

which prints `{"radio": "qcaloric", "meters": [{"radiator": ..., "serial": ..., "key": ...}]}`
(`radio` `null` and no meters without the block); `apply` never shows it, because it holds the
keys. Exit status 1 means the file is not valid, and the message names no key.

**The topics**, a contract of concept section 15.9. The service `wmbusmeters` publishes:

| Topic | Retained | Payload |
|---|---|---|
| `cave/radio/telegram/<serial>` | no | wmbusmeters' JSON of the `qcaloric` driver for each telegram decoded: `current_consumption_hca`, `set_date` and `consumption_at_set_date_hca` (the reference date and its value), `set_date_17` and `consumption_at_set_date_17_hca` (last month's end and its value), `timestamp` and others |
| `cave/radio/problem/<serial>` | yes | `{"reason": "key_missing", "time": "2026-01-01T12:00:00Z"}`, when a telegram of a configured allocator could not be decrypted: `key_missing`, `key_wrong` or `not_encrypted`; emptied (a retained empty message) with every telegram of it that is decoded |

`<serial>` is the allocator's eight digits; a topic for a number that is not one of the
configuration's allocators is ignored. The integration subscribes once Home Assistant has
started, and only while the configuration has `radio`; without Home Assistant's MQTT integration
set up, the problem sensor says so and everything else works.

**What a telegram becomes.**

- The **first telegram of a local day** whose values could be read becomes that day's reading of
  the radiator, with the source `radio` and the time Home Assistant received it, checked as any
  reading (rule K3). The allocator the telegram comes from must be the radiator's allocator in
  service on that day; a telegram of an exchanged one counts no more.
- **Its reference-date value**: when the telegram's `set_date` is the configured reference date
  and that reference date ended between the radiator's reading before and now, the reading gets
  `consumption_at_set_date_hca` as its reference-date value. A reading without it (the first
  telegram after the reference date carried none yet) is completed by a later telegram that
  has it. A device that sends another reference date is a problem, and its reference-date values
  are not used.
- **The period before, received after its end**: when a reference date ended between the
  radiator's reading before (taken by the allocator now in service, decided by the day it was
  taken, as the ledger decides it) and now, a telegram whose `set_date` is not that reference date still
  counts the period before (the allocator's clock is behind, or it has not rolled over yet). It is
  held: neither a reading nor a point of the statistic, until a telegram of the new period
  arrives. Recorded, its value would be the new period's first reading and refuse every later,
  lower one for a year. Displays that keep counting are held alike: the telegram that shows the
  reference date brings its value with it.
- **Later telegrams of the day** change no reading: each adds a point to the radiator's
  statistic `cave_costs:<radiator>_units` at the start of its hour, so the statistic shows the
  day's course; the next entry rebuilds the statistic from the readings, which keeps the points
  of the radio readings only. A telegram of an allocator that did not take the newest reading
  (after an exchange, before the new one's first reading is kept) adds none: it counts from
  another start.
- **Last month's value** (`consumption_at_set_date_17_hca`) checks the newest reading before that
  month's end in the same billing period: a reading higher than what the allocator counted by
  then is a problem, naming the reading, its source and both values.
- A reading by radio is no different from one typed in: the phone, the dashboard and the
  services keep working, and a value typed in and one received for the same moment agree.
- **A correction keeps the source it was made by** (work package 63): a radio reading corrected
  on the dashboard shows `dashboard`, on the phone `phone`, and through the `correct_reading`
  service `service`; only a later telegram that completes a radio reading with its reference-date
  value keeps the source `radio`. The correction supersedes the reading it replaces rather than
  adding a second one of the day.
  A reading recorded by the `record_reading` service shows `dashboard`, as before.

**Problems** (`binary_sensor.cave_costs_problem`, rule K11), each naming the radiator:

- "the radio telegrams of the allocator `<serial>` cannot be decrypted: ..." with the reason
  (`key_missing`: encrypted and no key; `key_wrong`: the key does not decrypt them;
  `not_encrypted`: a key, but they are plain), until a telegram of the allocator is decoded after
  it. `not_encrypted` within a day of a decoded telegram is not shown: an allocator that sends
  some telegrams plain and the rest encrypted would otherwise turn it on and off with each;
- "... cannot be decoded: ...": a telegram arrived without the values (a version the driver does
  not know), until one with them arrives;
- "a value received by radio could not be recorded: ..." with the reason the ledger gave, until
  a value is recorded;
- the reference date and last month's value, as above;
- "... still sends the period that ended ... (its clock is behind?)": a day of telegrams held as
  the period before (see above), until one of the new period arrives; "... sends no reference
  date ..." when its telegrams carry no `set_date` at all, so that none can show the new period;
- "no telegram of the allocator `<serial>` has arrived since ...": an allocator in service not
  heard for a day, counted from the subscription (Home Assistant's start): out of the receiver's
  range, a version that wmbusmeters' driver does not handle (wmbusmeters publishes nothing of
  it), or a serial number that is not the allocator's; until it is heard. Not while its
  telegrams cannot be decrypted: wmbusmeters reports that once and then ignores the allocator,
  so the silence is that problem. These two come with time alone: the check every five minutes
  shows them.

Without Home Assistant's MQTT integration the radio is a problem of its own; the check every five
minutes subscribes once MQTT is set up, without a reload of the costs.
A subscription that fails is a problem too: the log says why, and the same check tries again for
what is not subscribed yet.

## Entities

Every entity belongs to the device "Heating costs". `<radiator>` and `<room>` are ids of
`costs.yaml` and `heating.yaml`; `home` stands for the flat; `<period>` is `last_month`,
`this_period` or `previous_period`.

| Entity | State | Attributes |
|---|---|---|
| `sensor.cave_costs_<radiator>_reading` | The newest reading that counts | `time`, `age_days`, `source` (phone, dashboard, radio, or service for a correction made by the `correct_reading` service), `serial` of the allocator in service, `reading_id`, `units_this_period`, `rated_units_this_period`, `held` (a value waiting for confirmation), `reference_value_needed` (the reference dates whose value is missing), `check_value` |
| `sensor.cave_costs_home_units_<period>`, `sensor.cave_costs_<room>_units_<period>` | Units: rated where every radiator's are known, else raw | `period`, `basis` (rated or raw), `kind` (read), `radiators`, `share_percent` (rooms), `note` (raw units), `missing`; for `last_month` also `previous_month` and `change_percent` |
| `sensor.cave_costs_home_cost_<period>`, `sensor.cave_costs_<room>_cost_<period>` | Euros, or unknown when not priced | `kind` (billed, read, provisional, rough or not priced: the weakest of its parts), `parts` (each with its source, kind and euros), `base_share` (per room or for the flat only), `base_share_euros` (home), `note` (the rough scale's sentence), `not_priced`, `missing`, `billed` and `read` for a billed period, `rough_scale` (why there is none) |
| `sensor.cave_costs_bill_check` | `no_bill`, `not_compared` (no billed period has readings yet), `matches`, `differs` or `incomplete` | `bills` (per bill and allocator: billed, read, difference, whether it counts), `differences` |
| `sensor.cave_costs_monthly_information` | The newest monthly figure | `month`, `unit`, `months` (each compared with the radiators) |
| `sensor.cave_costs_week_comparison` | Week B against week A, percent | `week_a`, `week_b`, `units_a`, `units_b`, `radiators_a`, `radiators_b`, `missing_a`, `missing_b`, `degree_days_a`, `degree_days_b` (the weather of each week, or empty while it is not known), `note`: the percentage corrects nothing, neither for the weather nor between radiators of different rating factors |
| `sensor.cave_costs_changes` (only with `changes`) | The newest change's result: `waiting`, `less`, `more` or `cannot_tell` (rules K17 to K29, `docs/costs.md`, section 13) | `changes`, the newest ten, not recorded: `date`, `dates`, `rooms`, `whole_flat`, `what`, `result`, `reason`, `range` (only less and more), `final`, `next_look`, `look_days`, `before`, `after`, `apart_days`, `radiators`, `witnesses`, `witness_percent`, `flat`, `conditions`, `lines`, `details` |
| `binary_sensor.cave_costs_problem` | On while something needs attention | `messages`: a held reading, readings that go down, a bill that differs beyond rule K6's tolerance, a value answered on the phone that could not be recorded; for the cooling an hour held in the last 31 days, a counter that cannot be counted, a price entity that does not exist, is in another unit, a costed room that is not cooled |
| `date.cave_costs_week_a`, `date.cave_costs_week_b` | The first day of each week compared | |
| `select.cave_costs_reading_radiator`, `number.cave_costs_reading_value`, `number.cave_costs_reading_reference_value` | The form: radiator, value, reference-date value | |
| `button.cave_costs_record_reading`, `button.cave_costs_correct_reading`, `button.cave_costs_confirm_reading` | The form's actions | |
| `sensor.cave_costs_home_units_<day period>`, `sensor.cave_costs_<room>_units_<day period>` (`<day period>`: `today`, `yesterday`, `this_week` from Monday, `last_week`) | Estimated units (rule K7): rated where every radiator's are known, else raw | `period`, `basis`, `kind` (estimated), `how` (how the days were estimated), `radiators`, `note`, `missing`; `today` also `days`, the last 14 days with their units and how |
| `sensor.cave_costs_home_cost_<day period>`, `sensor.cave_costs_<room>_cost_<day period>` | Estimated euros, or unknown when not priced | as the other cost sensors; `kind` estimated, or rough by the rough scale, or the base share's where it is weaker |
| `sensor.cave_costs_<room>_degree_hours`, `sensor.cave_costs_<room>_heating_hours` | The two counters, totals since they began; `total_increasing` | `since`, `room` |
| `sensor.cave_costs_home_cooling_<cooling period>`, `sensor.cave_costs_<room>_cooling_<cooling period>` (`<cooling period>`: `today`, `yesterday`, `this_month`, `last_month`, `this_year`, `last_year`; only with `cooling`, per room of `cooling.rooms` that `cooling.yaml` cools) | The cooling's electricity in kWh (device class `energy`), counted up to the last full hour (rule K8) | `period`, `kind` (unverified or read), `euros` and `euros_kind` where a price covers every hour, `not_priced` (why there are no euros), `held_kwh` and `held` (the held hours, local, the last ten), `hours`, `note`, `rooms` (home) or `room` |
| `sensor.cave_costs_calculator` | The last answer's change in percent of the units read (kWh for the cooling) | the answer as the service returns it |
| `select.cave_costs_calculator_room`, `select.cave_costs_calculator_change`, `number.cave_costs_calculator_amount`, `date.cave_costs_calculator_from`, `date.cave_costs_calculator_to`, `button.cave_costs_calculate` | The calculator's inputs and its button | |

With `electricity` (rules K12 to K16):

| Entity | Shows |
|---|---|
| `sensor.cave_costs_home_electricity_<period>`, `sensor.cave_costs_<id>_electricity_<period>` | All measured devices together, and each one; `<period>` is `today`, `yesterday`, `this_month`, `last_month`, `this_year` or `last_year`. kWh, up to the last full hour, unknown for a period in which no hour was counted (K16); attributes `period`, `kind` (`read`), `euros` and `euros_kind` where a price covers every hour with energy, of that device or, for `home`, of every device, `not_priced`, `held_kwh`, `held`, `hours`, `note`, and `devices` (all) or `device`. |
| `sensor.cave_costs_electricity_price` | The price of this moment in EUR/kWh, unavailable without one. |

## Services

| Service | Fields | Does |
|---|---|---|
| `cave_costs.record_reading` | `radiator`, `value`, optional `time` (default now), `reference_value`, `check_value` | Records a reading (rule K3). Refused: the call fails with the reason. Returns `status` (recorded or held), `reason`, `reading_id`, `needs_reference_value`. |
| `cave_costs.correct_reading` | `radiator`, optional `value`, `reference_value`, `reading_id` (default the newest) | Supersedes a reading by a new entry at its time, checked against its neighbours. The new entry's source is `service` (work package 63), not the superseded reading's. |
| `cave_costs.confirm_reading` | `radiator` | The held reading counts from now on. |
| `cave_costs.record_monthly_information` | `month` (`YYYY-MM`), `units` and/or `kwh` | The provider's monthly figure; a second one for the month supersedes the first. |
| `cave_costs.reload` | | Reads the applied copy again and builds the entities anew; an invalid copy fails the call and the running configuration stays. |
| `cave_costs.month` | `month` (`"2026-11"`, optional: the month of yesterday) | Answers the month in numbers: units and euros of all radiators, the measured devices, the cooling and the reservations, for the month, the month before and the same month a year earlier. Changes nothing; every user may call it. A month that is over equals "last month"; the running one is the estimate. |
| `cave_costs.calculate` | `change` (`comfort_temperature`, `eco_temperature`, `away_temperature`, `comfort_hours`, `away_days`, or `cooling_target` with `cooling`), `amount` (K, hours a day or days; negative is less), optional `room` (default every room; a cooled room for the cooling), `from`, `to` (default the last complete heating season with readings; for the cooling the last complete year with verified counter, else from the checklist's day) | The calculator (rule K9). Returns `status` (answered or refused), `missing`, `period`, `basis`, `units`, `units_range`, `read_units`, `percent`, `percent_range`, `euros`, `euros_range`, `euros_kind`, `not_priced`, `degree_hours`, `degree_hours_changed`, `radiators` (factor, spread, intervals, days per radiator), `excluded`, `caveats`; for `cooling_target` also `change`, `amount`, `unit_of_change`, `room`, `coarse` (true) and `rooms` (per room its `name`, `factor` in kWh per degree-hour, `spread`, `read_kwh` and the change `kwh`), with `basis` `kWh` and the figures in kWh; and shows it in `sensor.cave_costs_calculator`. Changes nothing. |

The services that write or correct the ledger (`record_reading`, `correct_reading`,
`confirm_reading`), `record_monthly_information` and `reload` require an administrator (Home
Assistant enforces it); a call that carries no user, such as an automation or `./cave apply` with
the script token, is allowed, as it is for Home Assistant's own administrator-only services. The
form's buttons are open to every login, by the owner's decision (concept section 10).
`cave_costs.calculate` changes nothing (rule K1) and stays open to
any logged-in user.

## Exchanges

There is no service to record an exchange: an exchange is part of `costs.yaml` (`exchanges`
under the radiator), with the old allocator's final value, the new serial number and start
value, because a scale or factor can change with it and it must be in every backup with the
file (concept section 15.9). Write it and run `./cave apply` **before** entering the new
allocator's first reading. A reading entered before that is refused as lower than the one
before, and the refusal says that an exchange entered in `costs.yaml` and applied allows it.

## Reminders and notifications (rule K11, concept section 15.3)

From the reminder's moment each month, every radiator without a reading since the reminder day
began is due.

- **A companion app's notify action** in `input_text.cave_notify_service`
  (`notify.mobile_app_<phone>`, the only kind that carries actions): one notification per
  radiator, tagged `cave_costs_<radiator>`, with the action "Enter the value" (a text field,
  `CAVE_COSTS_READING:<radiator>|<month>`) and "Later" (`CAVE_COSTS_LATER:…`, asks again after
  three hours). The answer, the event `mobile_app_notification_action` with `reply_text`, is
  recorded for the moment it was sent, with source `phone`, whatever month the notification
  asked for; the notification is then taken back. It counts for a month the phone was asked
  for, by this notification or by the one message below (`asked` in the stored `memory`, the
  last 24 months of each radiator), also when a reading is in already: a second
  value is a further reading, checked like any other. The value is up to nine digits, with up to
  six after a decimal point or comma. A refused value comes back as a new
  notification that says why; a held one as a notification that says so. A reading after the
  reference date gets a notification asking for the reference-date value
  (`CAVE_COSTS_REFERENCE:<radiator>|<reading id>`), taken while that reading has none. Any other
  value records nothing and is told so on the phone. The requests go through `cave_push.send`,
  which repeats a push that fails. A request counts as asked once it was handed over. While the
  notify action is not there, the phone was not asked, and it is tried again after 30 minutes,
  2 hours and 6 hours, the retries only between 06:00 and 22:00; a call that failed in another
  way may have arrived: it is not made again, and an answer to it counts. A radiator whose
  request is not tried again that month is listed in the persistent notification
  `cave_costs_readings_due` until it is read.
- **With a companion app and a time in `input_text.cave_notify_summary_at`** (the daily
  summary, work package 100): one message for all radiators through `script.cave_notify` with
  `later: true`, id and tag `cave_costs_readings_due`, with "Enter the value" as a link to the
  costs view; the persistent notification of that id lists the radiators not yet read. Both are
  removed, and the waiting copy with them, once all are read since the reminder day, or when a
  new month asks. No month asks twice; "Later" and typed values of older requests work as
  above. A call of the script that fails is tried again after 30 minutes, 2 hours and 6 hours,
  the retries only between 06:00 and 22:00, and then the persistent notification lists the
  radiators.
- **Otherwise** (the helper empty, another notify action, or `readings.by: dashboard`): one
  persistent notification, `cave_costs_readings_due`, that lists the radiators due and links to
  the costs view; it shrinks as readings come in and is dismissed when they are all in. A
  missing reference-date value gets a persistent notification of its own,
  `cave_costs_reference_<radiator>`.

A radiator last read more than a month ago is named with the date of that reading (rule K10:
after a restore of an older backup, the readings entered since are lost).

The problem sensor is reported by the notifications package like a room's
(`homeassistant/packages/cave_notifications.yaml`, "Heating problem"), after it has been on for
the package's problem delay. That keeps one tested path for every problem sensor; the requests
for a single allocator need a field for typing, which `script.cave_notify` does not carry, so the
integration sends them itself.

## After the server's clock was put back

A timer at a time of day does not fire until the clock has caught up with the time it had already
reached (issue #255). Two timers here are of that kind.

- **The counters' full hour.** Nothing is lost by the wait. The counters never count a moment
  twice, so they count nothing until the clock is past where they were. Then they count every hour.
- **The pass at five past** of the cooling and of the devices. It reads all the statistics anew.
  Home Assistant compiles no statistics meanwhile. The energy of the wait appears in the first hour
  after it. If that is more than the device can draw, it is held (rule K8) and the problem sensor
  says so.

The figures of a day ("today", "this month") do not wait when the date changes with the
correction. The check every five minutes computes them for the day the clock shows.

## Not yet

The calculator's period helpers cannot be emptied on the view once set; they return to the
default when the integration reloads (`./cave apply` or a restart), and the service takes any
period.
