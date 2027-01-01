# What the heating costs

The system shows what the heating costs: the units your heat cost allocators count, per radiator,
room and month, each room's share of the flat, and euros as soon as there is a price, each figure
labelled with what it is (concept section 15). This guide goes in the order the work is done,
starting before anything is set up. The reference, with every key, entity and service, is
[custom_components/cave_costs/README.md](../custom_components/cave_costs/README.md).

Costs are optional. A home without `cave/costs.yaml` has no costs view, no cost entities and no
reading reminder; the heating does not notice either way (rule K1: the costs change nothing in
the heating). A home with the PortaSplit can also see what its electricity costs
([section 11](#11-what-the-cooling-costs)), and what devices on a metering plug used and cost
([section 12](#12-what-the-machines-cost)). And after a change, it can tell whether the radiators
counted less since ([section 13](#13-what-did-it-bring)).

## 1. Note the readings from this month on

Every reading taken before the first bill is one the bill can later be compared with. So from
now on, on the 1st of each month, stand at each radiator and note its allocator's **current
value** (section 2 says which of the numbers that is), with the date. Paper is fine. Once the
costs are set up (section 6), the system asks for the readings itself, and the ones you noted
can be entered with their date (`cave_costs.record_reading` with `time`).

Around the reference date (the "Stichtag", 31 December unless your bill says otherwise) also
note the **reference-date value**, the one shown after **M**: the display starts again from
zero after the reference date, and that value closes the old period.

**Check whether yours really do.** Some allocators keep counting: early in the new period the
current value is then a little above the value after **M** instead of close to zero. Write
`display_restarts: false` into `costs.yaml` (section 6) and apply it **before** you enter the
first reading of the new period. Otherwise the whole value counts as used since the reference
date. Applied later it still puts the figures right; the stored curve of a radiator follows
with the next reading you enter or correct by hand.

With this key the count starts at the reference-date value as well. If an allocator was already
installed on the last reference date before your **first** reading, the system asks for that
value too, and shows no units up to that reading until it has it. The display still shows it
after **M** until the next reference date. A first reading entered on the phone is
answered with the request. For readings that were there before the key, the costs view says that
the value is missing: call `cave_costs.correct_reading` with `radiator`, `reference_value` and,
when there are newer readings, the `reading_id` of the first one. If you no longer know the value, only that first
period stays without a figure.

## 2. Reading the QUNDIS Q caloric 5.5

Your allocators are QUNDIS Q caloric 5.5 in their C-mode radio variant: the label reads
"Q caloric 5.5", "P2-AMR+WB" and an article number of the form HCA5xxx8, which the
[data sheet of 7 May 2026](https://qundis.com/fileadmin/user_upload/01_Produkte/01_Qcaloric_HKV/02_PDF/02_ENG/QUNDIS_Q_caloric_5.5_datasheet_05-2026.pdf)
lists on page 4 as "C-Mode (Q AMR, Q walk-by)". Its display has five digits, 00000 to 99999
(page 6).

The display shows its values one after the other in a loop, without a button (data sheet,
page 8, "Display indications in normal operation"):

| Shown | For | Mark on the display | Take it? |
|---|---|---|---|
| Consumption value: current | 2 s | none | **Yes: this is the value to note** |
| Display test: everything on, then everything off | 0.5 s each | every segment, then none | No |
| Due date (the reference date), for example 31 December | 2 s | **MD** | No |
| Consumption value at the due date | 5 s | **M** | Only as the reference-date value (section 1) |
| Checksum | 2 s | **c** | No; you may note it as the check value |
| Evaluation level (K-level) | 1 s | **k** | No |
| Variable display: radio mode, algorithm, sensors | 1 s | for example **FC**, then 2s or 1s | No |

The durations and marks are those of the pictures on page 8 of that data sheet; the German data
sheet, version 2.6 of 3 December 2019
([hundt.at](https://hundt.at/pdf/Datenblatt%20Q%20Caloric%205.pdf), page 4), gives each frame
of the display test 0.5 s. One loop takes about fourteen seconds, and the current value is on for
two of them, right after the variable display and before the display test: wait for the display
test (every segment lit), and the number shown **before** it, without a letter, is the current
value. In the variable display, "FC" stands for Q walk-by and Q AMR in C mode, and the last part
for a one-sensor ("1s") or two-sensor ("2s") device (page 8).

Two more things from the German data sheet:

- A device still in the sleep mode it is delivered in has a different loop and does not measure
  (page 5). Your installed allocators are past that; a new one after an exchange should show the
  loop above.
- If the metering company programmed it so, a device whose housing was opened or that was
  tampered with shows a small **c** in every display, the current value's too (page 6). If you
  see the c on every number, note the value anyway and tell the landlord.

The data sheets do not say how the checksum is computed, so the system cannot verify it; it keeps
one you enter (`check_value`) for comparison with the metering company's reading. QUNDIS gives
the battery 10 years of operation (page 6): an allocator is replaced when it ends, when it fails,
or with its radiator, and that is an exchange (section 6).

## 3. Ask the landlord

Ask the landlord, or the metering company the landlord names:

- **Which company reads the allocators, and how the monthly information comes.** Where the
  allocators can be read remotely, the tenant is to be informed of the consumption every month
  (Heizkostenverordnung § 6a, concept section 15.1). Your allocators are labelled "AMR"
  (automatic meter reading). Ask whether it comes by e-mail, as a PDF or through a portal.
  When it comes, enter each month's figure with `cave_costs.record_monthly_information`: in
  units it is compared with the radiators' sum, in kWh it is shown beside it (rule K6).
- **The price per unit of the last billing period** (it is the same for the whole building),
  for a provisional price (`prices` in `costs.yaml`, `source: landlord` or `metering_company`).
- **Whether the displays show the unit scale or the product scale, and each radiator's rating
  factor.** In the product scale the display shows rated units already; in the unit scale they
  are multiplied by the factor. Until they are known, radiators can be compared each with
  itself, but the shares between rooms are of raw units and may differ from what will be billed
  (concept section 15.2).

## 4. The advance payment: rough euros

Before there is a price, euros can only be rough. Enter the monthly heating advance payment
(Vorauszahlung) of the rental contract or the last service-charge statement under
`advance_payment`. The system then spreads it over the months, rooms and radiators by their
units: 70 % (or the `consumption_share` you enter) by units, the rest evenly over the days as
the base share. Before twelve months of readings, the year is extrapolated by the degree-days of
the outdoor temperature table (concept section 15.4).

**What rough euros can say**: how the advance falls on months, rooms and a week with a longer
setback. **What they cannot say**: whether a refund or a back payment is coming. By construction
the rough euros of a year add up to the advance payments, whatever you use; the view says so next
to them. If the advance also covers hot water, they are rougher still (`includes_hot_water`).
A price from the landlord or the metering company replaces the rough scale.

## 5. When the bill comes

The heating part of the yearly bill (Heizkostenabrechnung) states, by the Heizkostenverordnung
(concept section 15.1), the billing period ending on the reference date, the price per unit of
the consumption share, the flat's base share (Grundkosten), the heating total, and a table of
every allocator with its reading, its rating factor and its rated units; an allocator exchanged
during the period appears with both devices. Hot water is billed by its own meter on the same
bill and stays out. Where exactly each figure is printed depends on the metering company's
layout; look for those words. Enter them under `bills`, with each allocator's rated units in
quotes as printed, so that the comparison knows the last digit:

```yaml
bills:
  - from: 2026-01-01
    to: 2026-12-31
    price_per_unit: 0.0873
    base_share: 108.77
    heating_total: 354.96
    allocators:
      - {serial: "12345678", rated_units: "1800.0", reading: 1500, factor: 1.2}
```

Then work through "The day the first heating bill arrives" in
[hardware-acceptance.md](hardware-acceptance.md#the-day-the-first-heating-bill-arrives).

## 6. Describe the radiators and apply

On the server, write `cave/costs.yaml` next to `cave/heating.yaml` in the state directory: the
reference date and, per radiator, an `id`, the room (a room of `heating.yaml`, or a room of its
own declared under `rooms` for a radiator without a thermostat), and its allocator with the
serial number as on the label and the day it was installed. Leave out what you do not know: a
scale, factor or price left out is valid, and the figures say "not priced". The reference has
every key. If the displays keep counting after the reference date (section 1), add
`display_restarts: false`. A minimal file:

```yaml
version: 1
reference_date: "12-31"
radiators:
  - id: living_window
    name: Wohnzimmer Fenster
    room: living_room
    allocator: {serial: "12345678", from: 2020-10-01}
```

An **exchange** is written under the radiator (there is no service or form for it): its date, the old allocator's final value, the
new one's serial number and start value (usually 0), and, if the scale or factor changed, a new
range under `ratings` from that date. A factor you do not know is left out of the new range
(give the scale only): a guessed one would be taken for the truth. Apply it **before** you enter the new allocator's first
reading: until then the system knows only the old allocator, refuses the new one's low value as
lower than the one before, and says that an exchange entered and applied allows it. Then:

```sh
sudo -u cave ./cave apply
```

It checks `costs.yaml` against the `heating.yaml` it applies, names every problem by its field
and changes nothing while either file is invalid; otherwise it stores both, generates the
dashboard with its **Costs** view (`/cave-heating/costs`) and reloads both integrations.
Removing `cave/costs.yaml` and applying again takes the costs out; the readings stay stored.

## 7. Entering readings

**On the phone.** If `input_text.cave_notify_service` names the companion app's notify action
(`notify.mobile_app_<phone>`, see [phone-and-remote.md](phone-and-remote.md)), on the 1st of
each month at 09:00 (`reminder` changes both) the phone gets one notification per radiator.
Stand at the radiator, open the notification, choose **Enter the value**, type the current value
and send it. It is recorded for the moment you send it, also when you answer an older
notification late. A second value for the same month is recorded as a further reading and checked
like any other; one that was typed too high is corrected in the costs view. **Later** asks again
after three hours. A value that cannot be right (lower
than the one before within a billing period) comes back as a new notification that says why; a
value that would mean far more units a day than usual is kept but held until you confirm it on
the dashboard. After the reference date the phone also asks for the reference-date value.

**With the daily summary.** If you have also set a time in **Notify: what can wait comes at**
([the guide](dashboard-and-notifications.md#one-daily-summary)), the phone gets one message for
all radiators at that time, or as a line of the summary, instead of one per radiator: "The
allocators' readings are due." It has no field to type in. Its button **Enter the value** opens
the costs view, whose form takes every radiator; as part of a summary, open the view from the
dashboard. The bell lists the radiators still to read under *Heating costs: readings due*. Once
all are in, the message is removed, also the one still waiting. Dismissing it in the bell counts
as read for the phone: it does not come there again that month. The bell lists it again after the
next reading or a restart, while radiators are still to read. Setting or emptying the time within
a month asks nothing twice.

**Without the app** (the helper empty, or naming another notify action): one notification in
Home Assistant lists the radiators due and links to the costs view; it shrinks as readings come
in and disappears when they are all in.

**On the dashboard**, at any moment (a reading missed, the edges of a week with a longer
setback): the form at the top of the costs view. Choose the radiator, type the value, press
**Record the reading**. **Correct the newest reading** replaces the newest one (the old one is
kept, superseded); **Confirm the held reading** lets a held value count. The form is built from
Home Assistant's own cards: a selector, two number boxes and three buttons in one list, which a
phone shows full width.

## 8. What each figure is, and what the costs cannot know

Every figure says what it is (rule K2), from the strongest to the weakest:

| Kind | Means |
|---|---|
| billed | From the bill you entered. |
| read | Readings priced at the bill of their period. |
| provisional | Readings priced at a price that is not their period's bill: an older bill's, or the landlord's or metering company's. |
| estimated | Units or euros of days, weeks or "today", which no reading covers: from the estimate (section 9). |
| rough | Spread from the advance payment (section 4). |
| not priced | No price yet, or the scale or rating factor of an allocator is not known. |

A figure made of parts of different kinds is labelled with the weakest of them. Units are
**read**: measured between two readings of the same allocator, or **estimated** for the days and
weeks between them (section 9). A month on the view runs from the reading that opens it (the
first in the ten days from the reminder day) to the one that opens the next.

The system knows exactly each allocator's value when you read it, the units between two readings,
the reference date and every bill you entered. It does not know the heat a radiator gave between
two readings; how the building, the neighbours' flats, the pipes, the sun or an open window
shared in it; how the allocator treats a lukewarm radiator; or what the price per unit of the
running period will be (concept section 15.4). An allocator measures temperatures, not heat.

## 9. Days, weeks and "what if"

**What an estimate is.** Readings come once a month, so a day, a week or "today" has none. The
system knows, from the heating, when each room's radiators were wanted on and at which target,
and it takes the outdoor temperature from the table of monthly means (or from your entity, see
below). From that it counts each room's **degree-hours**: per hour, the target minus the outdoor
temperature while the radiators are wanted on. The units between two readings are then spread
over the days in proportion to those degree-hours. The radiators count as wanted on whenever the
room's reason wants them on: `comfort`, `eco`, `away`, `boost`, `override` and, with the learning
pre-heat (concept section 5.9), `preheat`, the hours a room is warmed before its comfort period, at
its comfort temperature, with holiday mode (concept section 5.11), `holiday` and `warmup`, a
holiday and its warm-up for the return, and, with the mould guard (concept section 5.12), `mould`,
the hours a damp room is kept at its protection temperature. The days of an interval add up to what you
read, exactly; after your last reading, each day is estimated from how many units the allocator
counted per degree-hour so far (its factor), and the next reading replaces that estimate. The
view's section **Days and weeks** shows today, yesterday, this week and last week per room and
for the flat, and the flat's last seven days, each figure labelled *estimated*.

**What it is not.** A day's estimate is not a measurement. A day much colder or warmer than its
month's mean, sun through the window, a party, the neighbours' heating: none of it is in the
weight, so a single day can be off by half or more; on the room model the system was tested on,
a typical day was 15 to 25 % off, the worst about 70 % of the month's mean day. A week is closer,
a month between two readings is exact. Two radiators off for a whole interval while the
allocator still counted (from the pipes) are spread evenly over its days and say so. A radiator
without a thermostat of the system, and days before the system counted, are spread by the
table's degree-days and say so.

**A better outdoor temperature.** With the real values of the months, entered under
`outdoor_temperatures.months` in `costs.yaml` (DWD's monthly station values; the reference shows
the format), the estimate and the calculator know each month's real cold. Better still is the
hourly outdoor temperature the heating already has once `CAVE_WEATHER_LOCATION` is set and
`heating.yaml` names `outdoor_temperature` (Met.no, its location rounded; `docs/install.md`, "The
weather location", and concept section 5.7): name the heating's own sensor in `costs.yaml`:

```yaml
outdoor_temperatures:
  entity: sensor.cave_outdoor_temperature
```

`sensor.cave_outdoor_temperature` is in °C with the device class `temperature`, and unavailable
while Met.no cannot be reached or its answer is older than three hours; for every hour it has no
number, the table counts instead. An outdoor sensor of your own can be named there as well, or,
better, as the heating's `outdoor_temperature`, so that the summer mode uses it too. An entity's
state is used while it is a number in °C (°F is converted), the table otherwise; an entity in
another unit, or one that is not a temperature, is not used, and the costs' problem sensor says
so. On the room model the daily error then fell to a few percent.

**The calculator.** In the view's section **Calculator** choose the room (or all rooms), what
changes and by how much, and optionally the period (left alone: the last complete heating season
with readings, 1 July to 30 June), then *Calculate*:

| Change | Amount |
|---|---|
| Comfort temperature, eco temperature, away temperature | Kelvin; -1 is one degree cooler |
| Comfort hours a day | Hours; -2 is two comfort hours less a day, at the edges of the comfort time |
| Days away | Days in `away`, for comparison; nothing changes in a room with `follows_away: false` in `heating.yaml`, which keeps its schedule while the home is away, and the answer names it |

The hours of a pre-heat are the comfort temperature's: a changed comfort temperature changes them
as it changes the comfort hours, and days away replace them as they replace comfort. Changing the
comfort hours moves the comfort time's edges and leaves the pre-heat's hours as they were, because
how early a room would then start is not known in advance.

It answers with the difference to what was read, in units, in percent and, where there is a
price, in euros of that price's kind (provisional, rough, ...), each with a range. It needs, for
every radiator it covers, at least three reading intervals with heating in them that together
cover 90 days of the period, so at least three monthly readings and a heating season begun;
otherwise it says per radiator what is missing. It changes nothing in the heating.

Read its answer with what it lists below it. The range covers only how well the allocator's
counting followed the degree-hours, not what the model leaves out: the real outdoor temperature
where the table holds means (a month 2 K colder than its mean makes the saving about 13 % too
large; entering the real months removes most of it); heat stored in the walls, so a longer
setback saves less than its degree-hours say, because the room is warmed again afterwards; the
neighbours' flats; the sun, cooking and people; the allocators' start temperature; the
building's flow temperature; and that the price per unit depends on the whole building. A
saving reduces only the consumption share of the bill, not the base share. The often repeated
"six percent per degree" is a rule of thumb; the calculator's figure is your flat's own.

The same calculation is the service `cave_costs.calculate`, for a script.

## 10. Readings by radio

Optional, and built because you asked for it on 5 December 2026 (concept section 15.11, question
4). Your allocators send their values by radio every 7.5 minutes (C mode at 868 MHz, concept
section 15.2). With a receiver on the server, the service `wmbusmeters` decodes them and hands
them to the costs: the first telegram of each day becomes that day's reading with the source
**radio**, with the reference-date value after the reference date, and the values in between
go into the long-term statistics only. Last month's value, which every telegram carries, checks
the reading before the month's end. The phone notification and the form on the dashboard keep
working beside it; a value typed in and one received agree, because both are the display's
current value.

**The legal question first.** The telegrams are addressed to the metering company. § 5 Abs. 1
TDDDG says: "Mit einer Funkanlage (§ 3 Absatz 1 Nr 1 des Funkanlagengesetzes) dürfen nur solche
Nachrichten abgehört oder in vergleichbarer Weise zur Kenntnis genommen werden, die für den
Betreiber der Funkanlage, für Funkamateure im Sinne des § 2 Nummer 1 des Amateurfunkgesetzes, für
die Allgemeinheit oder für einen unbestimmten Personenkreis bestimmt sind." Abs. 2 forbids telling
others what other messages said, or that they were received, and § 27 makes both an offence. No
court decision or commentary was found that applies this to receiving one's own allocators
(concept section 15.3). This guide does not answer the question; you may want legal advice before
you switch the radio on. What the system does to stay on its own side of it: wmbusmeters listens
for your allocators' numbers only, and the neighbours' devices, which the receiver hears too,
leave nothing in its log, on the broker or in the costs.

### Which receiver

Any of these receives C mode at 868 MHz, as wmbusmeters' README at the pinned release lists
them ([README of 3.1.1](https://github.com/wmbusmeters/wmbusmeters/blob/3.1.1/README.md), read on
5 December 2026):

| Receiver | `CAVE_WMBUS_RECEIVER` | `CAVE_WMBUS_DEVICE` | What the README says |
|---|---|---|---|
| IMST iM871A USB stick | `im871a` | `/dev/serial/by-id/usb-...` | "can listen to either s1, c1 or t1"; with firmware 0x15 to c1 and t1 at once |
| IMST iU891A USB stick | `iu891a` | `/dev/serial/by-id/usb-...` | "can listen to either s1, c1 or t1 or c1,t1 at the same time" |
| Amber AMB8465-M (Metis-II) USB stick | `amb8465` | `/dev/serial/by-id/usb-...` | "can listen to either s1, c1 or t1", and to c1 and t1 at once |
| An RTL-SDR USB stick (RTL2832U) | `rtlwmbus` | `/dev/bus/usb/BBB/DDD` (below) | "With the latest rtlwmbus you can listen to s1, c1 and t1 at the same time"; `rtl_sdr` and `rtl_wmbus` are in the image |

Not suitable: a CUL stick (`cul`) is accepted, but the README warns that it "is limited to
shorter telegrams", and the allocator's walk-by telegrams between 8 and 18 h are long ones; the
Radiocraft RC1180 "can listen only to t1"; the Amber AMB3665 works at 169 MHz. A dedicated
wireless M-Bus stick decodes the radio itself and uses little power; an RTL-SDR stick is cheaper
and decodes in software, which costs some processor time on the server. An RTL-SDR stick is
claimed by the kernel's DVB-T driver when it is plugged in; the `rtl_sdr` of the image is built
to detach it. If `./cave logs wmbusmeters` still says that the device is busy, keep the driver
off the stick with a line `blacklist dvb_usb_rtl28xxu` in
`/etc/modprobe.d/rtl-sdr-blacklist.conf` and plug it in again.

**A cheap RTL-SDR stick may listen beside the frequency.** A generic RTL2832U/R820T2 DVB-T stick
has no temperature-compensated crystal (TCXO) and can be tens of ppm off: the author of
rtl-wmbus had to tune 50 kHz below 868.95 MHz with his DVB-T stick, about 58 ppm
([rtl-wmbus's README](https://github.com/xaelsouth/rtl-wmbus)). If such a
stick hears none of your allocators, set its correction in `.env` as `CAVE_WMBUS_PPM`, a whole
number of ppm from -1000 to 1000. It is handed to wmbusmeters as `rtlwmbus(ppm=<n>)`, which
wmbusmeters passes to `rtl_sdr` as `-p <n>` (its README of 3.1.1: "`rtlwmbus(ppm=17)`, to tune
your rtlsdr dongle accordingly"). It works only with `CAVE_WMBUS_RECEIVER=rtlwmbus`:
`./cave check` and the service refuse it with any other receiver, and any value that is not
such a number. A stick sold with a TCXO ("0.5 ppm", "1 ppm") needs none: leave it empty. Two
ways to find the value:

- **Measure it** with `rtl_test -p`, which is in wmbusmeters' image. The service holds the stick,
  so stop it first and run the tool in a one-off container of the service, which gets the same
  device; it needs no allocator and no key. From the checkout:

  ```sh
  cd /opt/cave
  sudo docker compose stop wmbusmeters
  sudo docker compose run --rm --no-deps --entrypoint rtl_test wmbusmeters -p
  ```

  It prints a line every few seconds; after ten minutes or so the number after
  "cumulative PPM" stays put. Stop it with Ctrl-C: that number is the value. It compares the
  stick with the server's clock, which the server keeps on network time, and a stick drifts
  with its temperature, so a value within a few ppm of it is as good.
- **Try values** while watching for telegrams. Set `CAVE_WMBUS_PPM`, start the service with
  `sudo -u cave ./cave up`, and wait for the first telegram of one of your allocators, at most
  15 minutes (they send every 7.5 minutes); only its topic is printed, with the serial number.
  It logs in with wmbusmeters' own broker login, from the service's options file, which may read
  `cave/radio/#` and nothing else ([The broker's logins](operations.md#the-brokers-logins)):

  ```sh
  cd /opt/cave
  sudo docker compose exec -T -e XDG_CONFIG_HOME=/tmp/cave wmbusmeters \
    mosquitto_sub -t 'cave/radio/telegram/#' -C 1 -W 900 -F '%t'
  ```

  Nothing within 15 minutes: try the next value, 50, then -50, 75, -75, 25, -25. Once telegrams
  come, the value is near enough.

`sudo -u cave ./cave check` says whether the value is accepted; start the stack again with
`sudo -u cave ./cave up` after either way.

wmbusmeters' container gets the receiver's device and nothing else, and no capability but
`DAC_OVERRIDE`, to read the files `apply` writes as the service user; its root and every mount
are read-only. (Not `DAC_READ_SEARCH`, which would read them too: with it, Docker's seccomp
profile allows `open_by_handle_at`, through which a taken-over service could reach any file of
the server.) For a wireless M-Bus stick the device is its
`/dev/serial/by-id/` path, which stays the same. For an RTL-SDR stick it is its one USB node,
`/dev/bus/usb/BBB/DDD`, with the bus and device numbers `lsusb` shows; the device number changes
when the stick is plugged in again and may change when the server starts, and then `.env` has to
follow (step 1 below). Passing the whole `/dev/bus/usb` instead would spare that, but would hand
the container every USB device of the server, the Zigbee coordinator among them; this guide does
not do it.

### Where it goes

In a USB port of the server, which must be in the flat: the allocators send weakly, and a
building's floors and walls take much of it. A short USB extension cable keeps the stick away
from the server's own interference. You see within 15 minutes whether every allocator is heard
(below); if one is not, move the server or the stick closer to it.

### Set it up

1. Plug the receiver in and find its name: `ls -l /dev/serial/by-id/` for a wireless M-Bus stick;
   an RTL-SDR stick shows in `lsusb` as a Realtek RTL2838, for example `Bus 001 Device 005: ID
   0bda:2838 Realtek ...`, and is passed in as `/dev/bus/usb/001/005`.
2. In `.env` on the server (`/opt/cave/.env`), add `radio` to `COMPOSE_PROFILES` (`radio`, or
   `zigbee,radio` with a Zigbee coordinator) and set `CAVE_WMBUS_RECEIVER` and
   `CAVE_WMBUS_DEVICE` from the table, for example:

   ```sh
   COMPOSE_PROFILES=radio
   CAVE_WMBUS_RECEIVER=im871a
   CAVE_WMBUS_DEVICE=/dev/serial/by-id/usb-<the name ls showed>
   ```

3. In `cave/costs.yaml`, add the block `radio` and check that every allocator's serial number
   is the eight digits on its label (the telegrams carry it so):

   ```yaml
   radio:
     driver: qcaloric
   ```

4. Apply and start:

   ```sh
   sudo -u cave ./cave apply
   sudo -u cave ./cave up
   ```

   `apply` says "Received by radio: N allocators in service, K with a key" and then, on its line
   `Radio:`, that it wrote wmbusmeters' configuration into `CAVE_DATA/wmbusmeters`: one file per
   radiator, for the allocator in service (after an exchange, the new one). It restarts the
   service whenever the files change, and stops it and removes them when you take the block
   `radio` out (then take `radio` out of `COMPOSE_PROFILES` too). The service refuses to start
   without a receiver or without an allocator to listen for, and says why in
   `./cave logs wmbusmeters`.

5. Within 15 minutes, each radiator's reading on the costs view has the source *radio*, or the
   costs' problem sensor says why not. An allocator that is not heard at all (out of range, a
   version of the device that wmbusmeters' driver does not handle, which it then does not publish,
   or a serial number that is not the allocator's) is a problem after a day without a telegram
   from it, counted from Home Assistant's start; so is an allocator that sends the period before
   a reference date for a day after it (its clock behind, or no reference date at all).

**While `radio` is in `COMPOSE_PROFILES`, the receiver is part of the stack.** Unplugged, or with
an RTL-SDR stick under another device number, wmbusmeters does not start or keeps restarting, so
the stack is not healthy: `./cave status` says so, and the watch sends its alert after 15 minutes.
The heating does not need it: Home Assistant and the broker start without it, and the nightly
update goes on and names it in its message. Plug it in again (with the new number in `.env`), or take
`radio` out of `COMPOSE_PROFILES`, then `sudo -u cave ./cave up`.

### The first telegrams: encrypted or not

Whether your allocators encrypt is found out only now (concept section 15.2). The problem
sensor says which case you are in, per radiator:

- **"they are encrypted and costs.yaml has no key for it"**: each allocator has its own AES key,
  which only the metering company has. Ask it (through the landlord, if they do not answer you)
  for the key of each allocator, by serial number, and add it to the allocator, in quotes:
  `allocator: {serial: "12345678", from: 2020-10-01, key: "<32 hexadecimal digits>"}`; after
  an exchange the new device's key goes under the exchange as `key` too. Then apply. If you do
  not get the keys, stay with the phone notification: take the block `radio` out, apply, and
  unplug the receiver.
- **"the key in costs.yaml does not decrypt them"**: the key belongs to another allocator or was
  mistyped; compare it with what the metering company sent.
- **"costs.yaml has a key for it, but they are not encrypted"**: take that key out and apply.
- **"cannot be decoded"**: the telegram arrived but carried no value the driver knows;
  [the hardware acceptance checklist](hardware-acceptance.md#10-the-allocators-by-radio) says what
  to note for an issue.

The keys are secrets like the passwords in `.env`: `apply` never prints one and its messages
never show one. They are kept in `cave/costs.yaml`, which you make readable by the service user
only (`sudo -u cave chmod 600 /var/lib/cave/homeassistant/cave/costs.yaml`), and `apply` keeps
its applied copy and `CAVE_DATA/wmbusmeters` so; every backup contains them.

A correction keeps the source it was made by (the dashboard, the phone or the `correct_reading`
service) rather than `radio`; only a later telegram that fills in a missing reference-date value
keeps a radio reading's source `radio`.

## 11. What the cooling costs

With the PortaSplit set up ([cooling.md](cooling.md)), the costs view can show its electricity
per day, month and year, for each cooled room and the flat, from the unit's own energy counter
(rule K8). Nothing is measured beside it: the figures are the counter's, and until the
checklist has compared that counter with a meter they are labelled **unverified**.

**Describe it.** Add to `cave/costs.yaml`, then `./cave apply`:

```yaml
cooling:
  rooms:
    - room: bedroom                  # the id of the cooled room in cave/cooling.yaml
      energy: sensor.air_conditioner_total_energy_consumption
      rated_input: 1.5               # kW, from the unit's type plate or manual
```

`energy` is the unit's *Total energy consumption* sensor, which Home Assistant's Midea
integration creates on the unit's device page (diagnostic); its entity ID follows the name you
gave the unit. `rated_input` is the unit's rated power input in kilowatts: the PortaSplit's manual
gives 1500 W, so 1.5. It only decides what is implausible (below), not what is counted.

Every `room` must be a room that `cave/cooling.yaml` cools: `./cave apply` refuses a costed room
that it does not cool, and changes nothing. So to take the cooling out of `cave/cooling.yaml`
(or to remove that file), remove the costs' `cooling` block, or that room's entry, in the same
apply.

**A price, if you want euros.** Without one the view shows kilowatt-hours only, and says that no
price is configured. With your contract's price per kWh by date ranges, each hour is priced at the
price of its date, never at a price outside its range:

```yaml
  prices:
    - {from: 2026-01-01, to: 2026-12-31, price_per_kwh: 0.32}
```

With a dynamic tariff, name instead an entity that holds the current price in EUR/kWh
(`price_entity: sensor.electricity_price`); each hour is priced at the mean of what it showed
during that hour. While that entity has no value (Home Assistant is starting, or its integration
lost the connection), the last price holds; a price below zero, which a spot-based tariff can show
for an hour, counts as it is and lowers the euros; a value in another unit than EUR/kWh stops the
euros until it is a price again, and the problem sensor says so.

**After the checklist.** Compare the counter with a metering plug or the flat's meter
([hardware-acceptance.md](hardware-acceptance.md#92-what-the-unit-does-and-reports), "The energy
counter against a meter"). If they agree, write the day you compared them,
`verified: 2026-07-20` under `cooling:`, and apply: from that day on the figures are labelled
*read* instead of *unverified*, and the calculator can answer for the cooling once it has 30
such days. If they disagree, the counter is not your source: name the
metering plug's energy sensor as `energy` instead, and compare again. The hours before you apply
that stay counted from the unit's counter; the plug counts from the hour you apply it, and what it
measured before (another appliance) is not counted.

**Reading the view.** The section **Cooling electricity** shows today, yesterday, this month,
last month, this year and last year in kWh, with euros where every hour of the figure has a
price, and a bar chart of the last 31 days. Figures count full hours, from Home Assistant's
hourly statistics of the counter, so "today" lags by up to an hour.

**An hour held.** A counter that is misread for a moment, or reset, can make an hour rise by more
than the unit can draw: more than `rated_input` times the hours since the counter last had a value
times 1.5 (`margin`). Such an hour counts nothing, the view lists it under **Held**, and the costs'
problem sensor says by how much it rose. After the Wi-Fi was lost for hours, the hour the counter
returns may rise by that much: that is allowed, because the bound grows with the hours missing.
If you know what the hour really used (the History of the counter shows the misread value),
correct it in Home Assistant: **Developer tools**, **Statistics**, find the counter, adjust its
sum, choose the hour (the view lists it in local time) and set its change to what it really used.
At the next full hour the costs read the corrected statistics and count the hour. A counter that falls
a little and rises again (a dip) costs nothing: the fall is carried forward against the next rise.

**What if it were warmer.** In the calculator choose *cooling target*, a cooled room (or all),
and the change in kelvin: +2 asks what cooling to two degrees warmer would have used. It answers
in kWh with a range, and in euros where there is a price. It is coarser than the heating's
answer, because the unit regulates on its own sensor near the floor and the sun decides much of
the cooling; the answer says so. It needs `verified` and at least 30 days of counter after it.

**What the costs cannot know** about cooling: how much of the electricity was the fan rather than
the compressor, the sun on the room, and the window held ajar for the refrigerant line. The
counter is the unit's own; the Midea integration decodes it in one of several formats chosen by
the unit's model, and only the checklist's comparison shows that yours is read right
([concept 15.5](concept.md#155-what-the-system-can-know-about-cooling)).

## 12. What the machines cost

A plug that meters a device (the laundry's, a lamp's) has an energy counter. Name it in
`cave/costs.yaml`, then `./cave apply`; the costs view then has a part **Electricity** with a line
per device, the dearest first, and their sum, for today, yesterday, this month, last month, this
year and last year:

```yaml
electricity:
  devices:
    - id: dryer
      name: Trockner
      energy: sensor.trockner_energy   # the plug's energy sensor in Home Assistant
      max_power: 3000                  # W, the most the device can draw
  prices:
    - {from: 2026-01-01, price_per_kwh: 0.30}   # your contract's price per kWh
```

The price is by date ranges, or `price_entity: sensor.electricity_price` (EUR/kWh), and belongs to
this part alone: the cooling keeps its own. Without one the view shows kilowatt-hours only; an hour
outside every range has no euros for that device and for the sum, never zero. The contract's basic
charge is not counted, and neither is the cooling, which has its own part, so the sum is that of
the **measured devices**, not the flat's electricity. Figures count full hours, from Home Assistant's hourly statistics of each
counter; a period in which no hour was counted shows **-**. An hour in which a counter rose by more
than the device can draw (`max_power` times the hours since it last had a value, times 1.5) is
held and listed, as in section 11.

**What a new device brings along.** Home Assistant has kept the statistics of the plug's energy
sensor since the plug was added, and up to 400 days of them are counted as soon as you name it,
including what the plug measured on another appliance before: figures of the time before the plug
was moved are not those of the device. The statistics belong to the sensor. Renaming it takes them
along, and a plug that is removed and added again can get its old sensor back with them.

**What a run cost.** The laundry's message can name it: see [laundry.md](laundry.md). The last run
is on the laundry's card; earlier runs are in Home Assistant's history of the machine's sensor.

**Check it once.** Put your contract's working price in, run the dryer once and compare the
figure with the counter on the plug's own page.


## 13. What did it bring?

After a change (a thermostat on a radiator, a lower temperature, a new schedule) the costs view
can say whether the room's radiators counted fewer units at equal weather, as a range, in its
section **What did it bring?** below the calculator (concept sections 15.6, 15.8 and 15.9).

**Read on the day.** On the day of a change, read the allocators of that room and enter them
with the form on the costs view. A reading not taken that day cannot be made up. Everything else
can wait: the comparison is computed from stored readings, so a change of today can be entered
in the file months later. Then read as usual; the first answer comes with the first reading
that gives 14 days of *after*, which begins 3 to 7 days after the change: on day 17 with daily
readings, on day 21 with weekly ones.

### What can be seen at all

Know this before you write the key: most small changes end in "cannot tell". These numbers
come from a model of invented rooms with sun, habits and a building's ups and downs, not from a
home.

- A comfort temperature 1 °C lower, 16 hours a day, brings about 4 % in the simulator's room; an
  eco temperature 2 °C lower about 3 %; six comfort hours less a day about 6 %. A radiator held
  at 23 °C day and night that gets a schedule of 20 and 16 °C: about 20 %.
- How often the rules then say "less":

| Truly less | After 28 days | After 56 days |
|---|---|---|
| nothing | 1 of 50 | 1 of 80 |
| 10 % | 1 of 9 | 1 of 5 |
| 20 % | 1 of 2 | 7 of 10 |
| 30 % | 9 of 10 | nearly always |

The figures rest on invented homes. A home with stronger ups and downs than those sees more
false claims until it has readings enough for its own quiet stretches to widen the range. A
change from mid-February on is the weakest case: winter is then compared with spring, the sun
grows, and even 30 % less shows in only about 6 of 10 homes after 28 days, in some kinds of homes
in 3 of 10, and waiting longer does not help there. Leave four weeks between two changes: closer
ones are judged as one.

So one degree less will nearly always end in "cannot tell", with daily readings too. For that
question the [calculator](#9-days-weeks-and-what-if) is the better tool. A thermostat on a
radiator that used to run all day can be seen.

### Enter the change

In `cave/costs.yaml`, then `./cave apply`:

```yaml
changes:
  - date: 2026-11-02
    rooms: [living_room]        # left out: the whole flat
    what: "Thermostat on the second radiator"
```

`date` is the day, `rooms` are rooms of this file that have a radiator, `what` is one line of at
most 80 characters, shown as you typed it. At most 50 entries. Refused, each by its field: an
unknown room or one without a radiator, and a room named twice for one day (a change without
`rooms` names every room). Two changes on one day cannot be told apart.

A release before this one does not know the key and refuses the file. Whoever goes back by hand
takes `changes` out first; the update's own way back is not concerned, since it uses the file
from before.

### The answer

Each change has a paragraph, newest first. Its result is one of:

- **less** or **more**: a range in percent, never a single number. It is said only when the whole
  range lies on one side of zero, also after the rooms without a change are taken into account.
- **cannot tell**: no percentage, but one reason: too small to be seen here (a change of less
  than about 20 % does not show), the other rooms used less too, a rating factor is not known,
  the outdoor temperature is not known, there was no heating before, or too little time before.
  "Yet" and a date mean a later look may still tell.
- **waiting**: no percentage either, with the date from which a reading helps. A missing
  reference-date value waits too, with the radiator's name: enter it (section 7).

It looks at the first reading that gives 14, 28 and 56 days after the change, and at no other:
whoever looks every day finds a saving by chance. Monthly readings with one on the day of the
change need about four weeks before and after for a large change (30 %), two months each for 20 %
to mostly show. Without a reading on the day, it takes 5 to 9 weeks after the change. Daily
readings by radio (section 10) give the exact day, not a finer range.

What is compared is units, the figure the bill counts, not heat and not euros.

### What it cannot take out

- The sun: a south room in December and in March are two rooms. The other rooms help only as far
  as they face the same way.
- The neighbours' heating, guests, cooking, a door now left open, a curtain in front of a
  radiator, windows open longer.
- Heat that moves between rooms: the room's own saving is then larger than the flat's.
- An allocator with one sensor behind a cover or a curtain counts more, without more heat.
- A radiator without an allocator in the file: the system does not know that it took over.

The outdoor temperature has to be real: the outdoor entity, or a month's real mean under
`outdoor_temperatures.months` (section 9). The table's long-term means are never used here, so
without either the answer is "cannot tell".
