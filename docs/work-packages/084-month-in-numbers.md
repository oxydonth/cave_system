# WP84 — The month in numbers

**State:** built (#270, #276). Planned on 22 December 2026 and revised the same day after its review. Two pull requests. Step 1 goes first: part of what it keeps is lost every day until it runs.

**Depends on:** 76, 77, 79

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, who reads every comparison of two periods. **Why this level:** Comparing two months honestly: days missing, a month not over, an outage that the statistics show as a steady value, and costs that must equal the costs view to the cent. Its first step keeps what is lost every day today

**Decided by the owner on 22 December 2026:** a dashboard of the month, with an entry of its own in the sidebar, against the month before and the same month a year earlier; the runs of each machine too; no summary, no message, no mail.

**Background: what exists and what is lost**

| Figure | Where it is today | Kept |
|---|---|---|
| Heat demand, temperature, humidity, outdoor temperature | Hourly statistics of the sensors | For good |
| kWh and euros of the devices in `costs.yaml` and the cooling, the allocators' units | The costs' own storage (K10) | For good |
| **Runs of a machine** | The history of its sensor | **Lost** after 90 days |
| **Days with a mould risk** | `sensor.cave_<room>_mould_risk`, a word, so without statistics | **Lost** after 90 days, after 30 with work package 78 |
| **Openings from a contact or a thermostat** | The history of their entities | **Lost** after 90 days |
| **Openings guessed from the room sensor** | Attribute `rooms` of `sensor.cave_open_windows`, not recorded | **Lost** at once |
| **Hours not known, and when the system was not running** | The insights' last 21 days | **Lost** after that |

The last row spoils the good ones too: at a start Home Assistant compiles the statistics it missed from the last value before the stop, so an outage looks like a steady temperature (read in 2026.12.2; its statistics job, run over a gap, does so).

## Step 1: the book of days

**Waits for:** work packages 76 (`sensor.cave_open_windows`) and 77 (the euros of a run). Not for 78.

**Goal.** The system keeps what nothing else keeps. Nothing is shown yet.

**Deliverables**

- **The book**, a store of its own of `cave_heating` (`.storage/cave_heating.days`), kept while `insights:` is configured, with its rules as a pure module. The insights count two more figures for it: the mould risk and the openings.
- **The runs**, a store of its own of `cave_laundry` (`.storage/cave_laundry.runs`).
- **The documents:** concept sections 5.8 and 17.3 (the rules), 17.4 (the store, a contract) and 11 (what is kept for how long).

**Rules**

- **Y1 One entry per completed local day,** with the time the system was running, and per room: the time it called for heat; the openings by source (`contact`, `guess`, `detection`) and, from contacts, the time open; the time the mould risk was `high`, and whether M7's condition (high for `high_for` without a break) held at any moment. Each with its time known, as in I4; without `mould:` the risk is missing, not zero. Watched rooms and `other_rooms` are in it too.
- **Y2 An opening** is a change from closed to open of the source that decides for the room in `sensor.cave_open_windows`. It counts on its first day. One that begins within 5 minutes of the last closing continues it, and so does a window still open after its source was silent or Home Assistant stopped. In a `guess_shared` group a guess that begins while another room of the group has one, or within `guess_shared_hold` after it, is the same opening and not counted again (W16a).
- **Y3 Written once a day,** and made whole at every start with the days that the insights still keep and the book lacks. From days before the book began it takes only the heat demand and the time running; windows and mould begin with it. A day in the book never changes and is never deleted, also when its room leaves the file.
- **Y4 Compact.** One line of numbers per day and room, and a room's last name once. Home Assistant's store writer indents: measured with it, a year of 15 rooms is 340 KB so, and 1.4 MB with named fields.
- **Y5 Only calendar days.** With a shortened `insights_day` (the demo) nothing is written.
- **Y6 Every run that ended,** done or stopped, once: the machine, the moment it finished, which gives its local day and tells it from every other run, minutes, kWh and euros, each of the last two missing where not known. The last run, which `cave_laundry` stores anyway, is added at a start if it is missing. Never deleted.
- **Y7 Quiet.** No entity, no message, no row in the recorder. The openings tell when somebody was home, so the diagnostics download leaves the book out.

**Acceptance**

- Simulated days with every source, a stop over midnight, a crash, the 23 and the 25 hour day and the turn of the year give the entries expected by hand; a figure of which nothing is known is missing, not zero.
- A door that swings for 4 minutes is one opening; a contact unavailable while open and a restart with an open window add none; a guess that W5 keeps silent counts; one that starts in two rooms of a group counts once, and again after the hold.
- A shower of 40 minutes marks no mould day; a risk from 23:00 to 01:30 marks the second day.
- The write at a day's end fails: the next start adds the day, once. An unreadable book or list of runs is set aside and reported as every store is (`stored.py`), and all else goes on.
- A run over midnight belongs to the day it finished; one shorter than `min_run` is none; a restart, also one between a run's end and its write, neither loses nor doubles it.
- A year of 15 rooms in Home Assistant's store is at most 500 KB.
- The release before starts with the new files beside it, and the way back up fills in the heat demand. The weekly summary and all entities are unchanged.
- `make check`, the pipeline and the server rehearsal are green.

**Paths:** `insights.py`, `builtin_features.py`, `runtime.py`, `diagnostics.py` and a new module in `custom_components/cave_heating/`; `runtime.py` and a new module in `custom_components/cave_laundry/`; both READMEs and tests; `docs/concept.md`, this file. (78 changes the heating's `runtime.py` too; whichever merges second rebases.)

## Step 2: the dashboard

**Waits for:** step 1, issue #253 (the pattern of a third generated dashboard) and step 1 of work package 79 (the table of texts).

**Goal.** One page shows a month, how it differs from another one, and what it does not know.

**One card of our own, fed by three services.** Home Assistant's cards cannot do it: their date selection needs the `energy` integration, which this system leaves out, and none shows a second month or an outage. The arithmetic is in Python; the card only draws.

**Deliverables**

- **Three services** that change nothing, return an answer and are open to every user, as `cave_costs.calculate` is: `cave_heating.month` (weather, heat demand, climate, mould, windows), `cave_costs.month` (heating units and euros, devices, cooling) and `cave_laundry.month` (runs), each with `month: "2026-11"`. Each answers for the month and the two it is compared with: per figure the value, the days counted, and the difference or why there is none.
- **The card** `cave-month-card.js`, in the look of the wall card, for a phone first: the month with arrows to earlier ones, a switch to the year before once there is data for it, and the parts
  - weather: mean, lowest and highest outdoor temperature, degree-days;
  - heating: hours of heat demand, all rooms and each; units and euros with their kind; a bar per day, the outdoor temperature as a line, unknown days hatched;
  - rooms: temperature and humidity (mean, lowest, highest), days with a mould risk;
  - windows: how often per room, and how long where a contact tells;
  - measured devices, dearest first, and the cooling;
  - machines: runs, with their kWh and euros. A part of its own, since nothing links a machine to a device of `costs.yaml`.

  A part without a source is not there. A tap on a room opens its page; a link leads to "Costs".
- **The dashboard** `/cave-month`, generated as `month.yaml` by the pattern of #253, a panel view with an entry in the sidebar. Every home has the entry; without `insights:` the page says what is missing.
- **Its title** is "Trends", fixed in `configuration.yaml`; it reads in both languages.
- **The documents:** concept sections 5.2, 15.9 and 17.4 (the services) and 4.5 (the third file), all contracts; 5.8, 6, 10 (what the card may call); `docs/dashboard-and-notifications.md` with what each comparison can and cannot say, and that a new sensor needs the old one's entity ID to keep its past.
- **The demo** gets a book and runs of three invented months, relative to today.

**Rules**

- **Y8 Which days.** Months and days are the home's local ones. A month that is over counts whole. The running month counts up to yesterday, and the others stop at the same day of the month, or at their last; the card names both ranges. On the 1st the card opens the month before.
- **Y9 A day counts** for a figure when three quarters of it are known, as S1 has it. For temperature and humidity the system must have been running that long by the book, and the sensor have statistics for as many hours; the card says that before the book began an outage cannot be seen. An energy counter goes on during an outage and K8 books it afterwards, so all its days count, but a range with a held hour has no difference. Runs count from the day their store began. Heat demand comes from the book, not from the statistics, which do not know the hours missing.
- **Y10 Nothing is filled in.** A sum holds what was measured and is never scaled up. Beside a figure with days missing stands "26 of 30 days". Missing days are counted from the calendar, not from the book's entries, which a day in which the system did not run does not have. A missing day is "not known", never "the system was off".
- **Y11 Differences are per day.** Compared is the mean per counted day, so that a month of 28 days, or one with a gap, is not "less". There is a difference only when both sides have at least 7 counted days and three quarters of their range. Amounts differ in percent, but not against zero, and the card says "per day" at each percentage; temperature and humidity in °C and points, as the difference of the two values shown. Runs and days with a mould risk show the numbers alone. A sum of several rooms or devices is compared only when the same ones, counted for the same days, make up both sides.
- **Y12 Weather explains and corrects nothing.** Degree-days are the sum of 20 °C minus the day's mean over the days whose mean is below 15 °C (VDI 3807, as in 15.4). They stand beside the heating ("18 % more degree-days") and adjust none of its figures: hours of heat demand are no energy (I4), and estimated units are themselves made from the outdoor temperature.
- **Y13 The costs view stays right.** `cave_costs.month` calls the functions behind the costs' entities (`figure`, the days of K7, `period_sums`), so a month that is over shows the figure of "last month" to the cent. A month without readings at its edges, and the running one, are the sum of K7's days, *estimated*. Every euro has its kind and its reservation (K2), a difference has the weaker kind, and raw units are never compared with rated ones.
- **Y14 Windows say what their source can.** How often from every source, how long only from a contact. Rooms with different sources are not added up. A `guess_shared` group is one line with all its names, since the guess cannot tell whose window it was.
- **Y15 Light on the server.** An answer reads the hourly statistics of its three ranges and no others, one query at a time; the costs and the laundry answer from their own storage. A month before the first data or after the running one is refused.
- **Y16 Two languages.** The services return numbers, days, names and words of a fixed list; the costs' reservations come from their `texts.py` (N14). The card has a text for each word in both languages and takes its language as the wall card does (N12).

**Not part of it:** bills, a forecast, the calculator, a year's view, an export, targets, "good" and "bad" colours, and any message.

**Acceptance**

- Invented months, each difference worked out by hand: February against January; the running month on the 1st, 2nd and 31st; both clock changes; a leap year; the turn of the year; a gap of 10 days; the first month of all; a room added, taken out and renamed. A constant 1 kWh a day gives no difference in any pair.
- An outage of 20 hours within one day, compiled by the real recorder, takes its day out of the temperatures, and the statistics' steady line is in no mean.
- For a month that is over, every euro and kWh equals the matching "last month" entity, with a bill, a price, a rough scale, no price and a held hour.
- With two years of invented hourly statistics, an answer reads only the rows of its three ranges and sensors (counted).
- A user who is no administrator gets the answer. The card's test allows these three services, navigation below `/cave-heating`, and nothing else; every name is escaped.
- In a real browser at 360 pixels and at the tablet's size, in both languages: no word cut off, no scrolling sideways, a month without data, a service that fails. Pictures are in the pull request.
- Without `insights:` the note; without `costs.yaml` or `laundry.yaml` the page without that part. An update from the release before, a rollback and a restore on a new machine have the page, or the placeholder until `apply`, never an error.
- `make check`, the pipeline, the server rehearsal and the ARM64 run, where they start, are green.

**The owner's checklist** (results stay private): the last month against the costs view; the month on the phone after the 1st.

**Paths:**
- **Own:** `cave-month-card.js` in `homeassistant/www/`, a pure module for the month in each of `cave_heating`, `cave_costs` and `cave_laundry` below `custom_components/`, their tests.
- **Shared:** `services.py`, `services.yaml` and `runtime.py` of the three integrations; the heating's `manifest.json` (`recorder` in `after_dependencies`); `homeassistant/configuration.yaml` (the card and the dashboard); `tools/render_dashboard.py`, its table of texts and golden files; in `ops/cave_ops/` what #253 touches (`dashboard.py`, `paths.py`, `state.py`, and in `commands/` `_update_dashboard.py`, `init.py`, `apply.py`, `demo.py`), with its tests; `tests/tools/test_cards.py`, `tests/e2e/`, `tests/server/`; `sim/demo/`; `docs/concept.md`, `docs/dashboard-and-notifications.md`, `docs/operations.md`, the READMEs and this file.
