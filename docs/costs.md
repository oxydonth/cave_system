# What the heating costs

The system shows what the heating costs: the units your heat cost allocators count, per radiator,
room and month, each room's share of the flat, and euros as soon as there is a price, each figure
labelled with what it is (concept section 15). This guide goes in the order the work is done,
starting before anything is set up. The reference, with every key, entity and service, is
[custom_components/cave_costs/README.md](../custom_components/cave_costs/README.md).

Costs are optional. A home without `cave/costs.yaml` has no costs view, no cost entities and no
reading reminder; the heating does not notice either way (rule K1: the costs change nothing in
the heating).

## 1. Note the readings from this month on

Every reading taken before the first bill is one the bill can later be compared with. So from
now on, on the 1st of each month, stand at each radiator and note its allocator's **current
value** (section 2 says which of the numbers that is), with the date. Paper is fine. Once the
costs are set up (section 6), the system asks for the readings itself, and the ones you noted
can be entered with their date (`cave_costs.record_reading` with `time`).

Around the reference date (the "Stichtag", 31 December unless your bill says otherwise) also
note the **reference-date value**, the one shown after **M**: the display starts again from
zero after the reference date, and that value closes the old period.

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
every key. A minimal file:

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
range under `ratings` from that date. Apply it **before** you enter the new allocator's first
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
notification late. **Later** asks again after three hours. A value that cannot be right (lower
than the one before within a billing period) comes back as a new notification that says why; a
value that would mean far more units a day than usual is kept but held until you confirm it on
the dashboard. After the reference date the phone also asks for the reference-date value.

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
| rough | Spread from the advance payment (section 4). |
| not priced | No price yet, or the scale or rating factor of an allocator is not known. |

A figure made of parts of different kinds is labelled with the weakest of them. Units are
**read**: measured between two readings of the same allocator. A month on the view runs from the
reading that opens it (the first in the ten days from the reminder day) to the one that opens the
next; the euros of a part month after the newest reading, and of a single day, come with the
estimate of work package 28.

The system knows exactly each allocator's value when you read it, the units between two readings,
the reference date and every bill you entered. It does not know the heat a radiator gave between
two readings; how the building, the neighbours' flats, the pipes, the sun or an open window
shared in it; how the allocator treats a lukewarm radiator; or what the price per unit of the
running period will be (concept section 15.4). An allocator measures temperatures, not heat.
