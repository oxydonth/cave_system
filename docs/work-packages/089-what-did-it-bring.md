# WP89 — What did it bring?

**State:** built (#290). Planned on 23 December 2026. One small pull request.

**Depends on:** 28, 32, 79; 30 optional

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, who looks for the answer that claims a saving nobody made. **Why this level:** Small, and nearly all of its data exists, but weather, sun, the building and a second radiator all look like a saving: it must say "cannot tell" more often than a number, and two figures that are at hand would give a wrong answer

**Waits for:** nothing that is not built. It stands on work packages 27, 28 and 32 and on the table of sentences of 79. It gets better with the radio of 30 and does not need it.

**Goal.** After a change (a thermostat on a radiator, a lower temperature, a new schedule) the costs view says whether the room's radiators counted fewer units at equal weather, as a range. Where that cannot be told, it says so and gives no percentage.

**Useful at once, without this package:** on the day of a change, read the allocators of that room and enter them with the form on the costs view. The comparison is computed from stored readings, so a change of today can be entered in the file months later. A reading not taken that day cannot be made up.

**Background: what exists and what is missing**

| Piece | Where | For this question |
|---|---|---|
| The units between two readings, across the reference date and an exchange | `Chain.units` in `model.py` (K3, K5) | Used as it is |
| The outdoor temperature of every hour, and whether it was real | The counters' hours (`counters.py`), kept for good | Used as it is; no recorder, no new store |
| What the heating wanted, hour by hour | The same hours: reason, target, comfort and eco temperature | Shows what else changed |
| Two chosen weeks (`sensor.cave_costs_week_comparison`) | The costs view | Knows no weather: a mild week looks like a saving |
| The month against the month before (work package 84) | `/cave-month` | Shows the degree-days beside it and corrects nothing (Y12), on purpose |
| The calculator (K9) | The costs view | Answers "what would it bring" from a model. It measures nothing |
| **The same radiators before and after a day, at equal weather, with a range** | Nowhere | **This package** |

**Two traps, both in the code of today**

- **The factor of 15.7 (units per degree-hour) must not be the measure.** Its degree-hours are the *target* minus the outdoor temperature. With a lower target they fall too, so the saving cancels out. The room's temperature minus the outdoor one fails the same way: a cooler room is the change itself. So only the weather may be in the divisor (K19).
- **The estimated days of K7 must not be compared.** Between two monthly readings they are made from the target. They would show a saving on the day of the change, whether there was one or not. Only whole intervals between readings count (K18).

**What can be seen at all**

Tried for this plan with the simulator's room (`sim/cave_sim/season.py`) and with a throw-away model of invented rooms with sun, habits and a building's ups and downs. The numbers are the model's, not a home's.

- A comfort temperature 1 °C lower, 16 hours a day, brings about 4 % in that room; an eco temperature 2 °C lower about 3 %; six comfort hours less a day about 6 %. A radiator held at 23 °C day and night that gets a schedule of 20 and 16 °C: about 20 %.
- How often the rules below then say "less":

| Truly less | After 28 days | After 56 days |
|---|---|---|
| nothing | 1 of 50 | 1 of 80 |
| 10 % | 1 of 9 | 1 of 5 |
| 20 % | 1 of 2 | 7 of 10 |
| 30 % | 9 of 10 | nearly always |

So **one degree less will nearly always end in "cannot tell"**, with daily readings too. For that question the calculator is the better tool, and the view says so. A thermostat on a radiator that used to run all day can be seen.

**Deliverables**

- **A pure module** `effect.py` in `custom_components/cave_costs/`: the pieces, the weather, the range and the result. It keeps nothing: every answer is computed again from the readings and the hours, so a corrected reading corrects it.
- **The key `changes`** in `costs.yaml`, optional, checked by `./cave apply`:

  ```yaml
  changes:
    - date: 2026-11-02
      rooms: [living_room]        # left out: the whole flat
      what: "Thermostat on the second radiator"
  ```

  `date` is a day, `rooms` are rooms of this file that have a radiator, `what` is one line of at most 80 characters. At most 50 entries. Refused, each by its field: an unknown room or one without a radiator, and a room named twice for one day. A home without the key has nothing new, but for the last deliverable.
- **One entity,** only with the key: `sensor.cave_costs_changes`. Its state is the newest change's result: `waiting`, `less`, `more` or `cannot_tell`. Its attribute `changes` holds the newest ten: date, rooms, `what`, result, the reason as a sentence, the range in percent, days, units and degree-days of both sides, each radiator, the other rooms, the share of the flat, what else changed, and the date of the next look. Not recorded.
- **A section "What did it bring?"** on the costs view, below the calculator: a paragraph per change, newest first. Not on the wall, not on the start view.
- **No message.** K11 stays as it is.
- **The week comparison** says the degree-days of both weeks beside its percentage (attributes `degree_days_a` and `degree_days_b`) and that it corrects nothing. Its percentage adds the raw units of different radiators, which is no fair sum while their factors differ (15.2); the note says so.
- **The documents:** concept sections 15.6 (the rules), 15.8, 15.9 (the key and the entities, a contract); the README; a section in `docs/costs.md`, with "read on the day" first and the table above; `docs/dashboard-and-notifications.md`.

**Rules** (they go on from K16)

- **K17 The owner names the change, the system checks it.** A change is an entry in the file. The system does not guess changes: it knows the targets, but not a thermostat turned by hand on a radiator it does not drive, a new curtain or a moved sofa. What it does know, it holds against the entry (K23). Changes of one room less than 28 days apart are one change: before the first, after the last, and the paragraph names both. A change without `rooms` is one of every room.
- **K18 Before and after are whole intervals between readings.**
  - *Before* ends at the last reading on or before the day of the change. *After* begins with the first reading 3 to 7 days after it, so that the walls have settled, else with the first on or after that day. An interval with the change inside it is in neither. With monthly readings and none on the day, up to a month is lost.
  - Each side takes the intervals nearest to the change until it has 56 days, and at most 100. It ends at the room's next or previous change. Readings closer together than a week are joined to pieces of at least 7 days, so weekdays weigh the same.
  - A piece counts only with at least 5 degree-days per day on average: near the heating limit the sun decides, not the weather. Pieces more than 180 days from the change are not used. So a change in summer is compared with spring, and the paragraph says how far apart the sides lie.
- **K19 The weather is taken out by degree-days, never by the room.** A day has 20 °C minus its mean outdoor temperature, if that mean is below 15 °C (VDI 3807, as K5 and Y12), a part of a day its share. The mean comes from the stored hours, of any room, and only from real values: the outdoor entity, or a month's real mean from `outdoor_temperatures.months`, also for the time before the counters began. The table's long-term means are never used here. A side of which less than nine tenths of the days are known gives `cannot_tell`; the days missing take the mean of the others of their piece.
- **K20 The figure** is units per degree-day after, divided by units per degree-day before. A radiator is compared with itself in raw units while its allocator, scale and factor are the same on both sides. So a wrong or later corrected factor does not move its percentage. When an exchange brought another factor or scale, rated units are compared, and without both factors the reason is "the radiator's factor is not known". A radiator that counted nothing before has no percentage.
- **K21 A room is judged as a whole,** with all its radiators, since one takes over when the other is turned down. Their units are added as rated units. A factor counts as confirmed when a bill's line for that serial number has the same one. One that is not confirmed is tried 1.3 times larger and smaller, and the range holds every result; where a radiator's sides hold different allocators, 1.5 times when no bill confirms any of them, and 2.25 times (1.5 by 1.5) for the one no bill confirms when a bill confirms the other, since how the new one counts beside the old one is only what the file says. With a factor unknown, the range goes from the lowest to the highest of the room's radiators: whatever the factors are, the room lies between them. Each radiator stands below with its own figure, as information only. A reading missing for one radiator of the room leaves the room without an answer, and the paragraph names the radiator.
- **K22 The range** holds all of this:
  - the weather computed twice, from 20 °C and from 13 °C inside (a day with heating counts at least 1 degree-day from there), because sun and people heat too. The more the weather of the two sides differs, the wider it gets by itself;
  - the display's whole units (one unit at each edge);
  - days in `away` or `holiday`: with a larger share of them *after*, the upper end is divided by one minus the difference; with more of them *before*, the lower end is multiplied by it;
  - the usual ups and downs of a home: 20 % from 14 days on, 15 % from 28, 13 % from 56, by the shorter side. When the home's own quiet pairs (neighbouring stretches of that length without a change, at least 10 of them) scatter more, the value that eight of ten stay below counts instead. It only ever gets wider.

  The view shows the range in whole percent, rounded outward, and no middle value.
- **K23 The other rooms are the witness.** The rooms without a change, over the same days, tell what the building, the wind or the caretaker did. A room is a witness when it has its readings (each at most 2 days from the room's own) and, by the stored hours, its mean target changed by less than 0.5 °C and its hours wanted on by less than one a day. With at least three witnesses, the middle one's figure counts. With fewer, or for a change of the whole flat, there is none: the ups and downs of K22 are then 10 points larger, and the paragraph says why.
- **K24 `less` or `more` is said only when it holds twice:** the whole range lies on one side of zero, and it still does after dividing by the witnesses' middle figure. If all rooms fell together, the answer is `cannot_tell`: "The other rooms used less too, so the building or the season may be the cause." The witnesses are not subtracted from the figure: a room next door gives heat to a cooler one and is no clean measure.
- **K25 When it looks, and when it stops.** At the first reading that gives *after* 14, 28 and 56 days, and at no other: whoever looks every day finds a saving by chance at some point. Between the looks the last result stands with its days.
  - Before the first look: `waiting`, with the date from which a reading helps. The same while a reference-date value is missing, with the name of the radiator.
  - `cannot_tell` before the last look adds "yet" and the next date. After it, it is final, and so it is when the next change of the room came first or 180 days are over.
  - *Before* needs 14 days as well. If it lacks them, no waiting helps, and it says `cannot_tell` at once.
- **K26 No number where there is no answer.** `waiting` and `cannot_tell` show no percentage, neither on the view nor in the attributes, but one reason: too small to be seen here ("a change of less than about 20 % does not show"), the other rooms too, a factor, the outdoor temperature, no heating before, too little before. The first one points to the calculator.
- **K27 What else was different** stands below: the room's mean target and hours wanted on, before and after; a comfort or eco temperature or the hours that were different after the change (said as it is, since the entry's text is not read); more days in `away` or `holiday` on one side, as "the heating was turned down on more days". If those days differ by more than a tenth of the time, it is a reservation; by more than a quarter, the result is `cannot_tell`. Below that the difference widens the range (K22).
- **K28 The flat's share,** only with `less` or `more`, and only with all scales and factors known: "that is about 2 to 5 of 100 units of the flat, if the other rooms stay as they are", widened as in K21. The witnesses' own change stands beside it as a figure. A change of the flat as a whole of a few percent cannot be seen and is never claimed.
- **K29 Units, not heat, and no euros.** An allocator counts a lukewarm radiator less than its heat. What is compared is what the bill counts. Euros wait for a price; the calculator has them then.

**The reference date and an exchange** need nothing new: `Chain.units` closes the old period with the reference-date value and adds the new one from zero. Without that value the units are unknown, not low. That is the most likely mistake in January.

**The shortest that says anything**

| Readings | Shortest | Useful |
|---|---|---|
| Monthly, with one on the day of the change | About 4 weeks before and after, for a large change (30 %) | Two months each: 20 % mostly shows |
| Monthly, none on the day | 5 to 9 weeks after the change | The same |
| Daily, by radio | 2 weeks each, for a very large change | 4 to 8 weeks each. The gain is the exact day, not a finer range |

**What it cannot take out, and the guide says so**

- The sun: a south room in December and in March are two rooms. The witnesses help only as far as they face the same way.
- The neighbours' heating, guests, cooking, a door that is now left open, a curtain in front of the radiator, windows open longer.
- Heat that moves between the rooms. The room's own saving is then larger than the flat's.
- An allocator with one sensor behind a cover or a curtain counts more, without more heat.
- A radiator without an allocator in the file: the system does not know that it took over.

**Not part of it:** finding changes by itself, comparing with the same weeks a year earlier (possible once there is a year of readings), single days, the cooling and the measured devices, euros, advice, "good" and "bad" colours, any message.

**Acceptance**

- The model of the season gets sun, a building's ups and downs and habits as options, off by default, so that its other tests stay as they are. Over at least 500 invented homes of eight radiators without a change, all looks together claim `less` or `more` in at most 1 of 20. With 30 % less, at least 9 of 10 say `less` after 28 days. With 4 % less, at least 9 of 10 say `cannot_tell` at the last look. If the numbers of K22 do not hold that, the builder changes them, here and in the concept, and says so.
- A target 3 °C lower in the simulator's room, without sun: the true saving at equal weather is in the range. The same test with the degree-hours of 15.7 as the divisor fails, which shows that it guards the first trap. The same schedule written into the heating's hours while the units per degree-day stay as they were gives no `less`: the second trap.
- *Before* in a mild October and *after* in a cold January without a change: no `less`, no `more`. The other way round too.
- All rooms 25 % lower on the same day, one of them named: `cannot_tell`, with the sentence about the other rooms. Only the named one: `less`. Two witnesses instead of three: the wider range. A witness whose comfort temperature moved by 1 °C is none.
- Two radiators, one 60 % less and one that takes all of it over: no `less`. With one factor unknown the range goes from one radiator to the other. A confirmed factor gives a narrower range than the same one unconfirmed. A corrected factor leaves each radiator's own percentage as it was.
- The reference date inside *before* and inside *after*: with its value the same result as without a reset, without it `waiting` and the radiator's name. An exchange with and without a new factor. A corrected reading.
- Monthly readings with and without one on the day; daily ones; the change on the day of a reading; two changes 20 and 40 days apart; a change in July; one on the first day of readings; both clock changes. With daily readings the result changes on no other day than the three looks.
- No outdoor entity and no month entered: `cannot_tell`, and the table's means are in no figure. An outage of 5 % of the hours still gives an answer, one of 15 % does not.
- With `waiting` and `cannot_tell` no attribute and no word of the view holds a percentage of the result (K26).
- Each rule K17 to K29 has a test that fails when it is broken; the pull request lists the breakages tried. K1 holds: no service call.
- Every sentence in both languages. `what` is escaped on the card: a text with HTML and with template marks shows as typed. A home without `changes` has no new entity, and its golden files change only in the week comparison.
- The demo gets two invented changes, one `less` and one `cannot_tell`. In a browser at 360 pixels no word is cut off.
- `make check` and the pipeline are green, and the server rehearsal and the ARM64 run where they start.

**The owner's checklist** (results stay private): the allocators of the room read on the day of the next change; the entry; the first look after about four weeks; then, for a radiator turned down on purpose, whether the answer agrees.

**Risks**

- **It mostly says "cannot tell".** That is the honest answer for small changes, but a section that never answers is a disappointment. The table of what can be seen therefore stands in the guide before the key.
- **The 20, 15 and 13 % are invented** until the home has quiet pairs of its own. They can only be widened by them.
- **Two changes at once.** If a thermostat and a new schedule come on one day, nobody can say which one it was. The guide asks for four weeks between two changes of a room.
- **The release before does not know the key** and refuses the file. Whoever goes back by hand takes `changes` out first. The update's own way back is not concerned, since it uses the file from before.

**Rough size:** one module of about 400 lines, about 200 lines in the schema, the report, the sentences and the dashboard, and more tests than code. A third to half of step 2 of work package 84.

**Paths:**
- **Own:** `effect.py` in `custom_components/cave_costs/` and its tests.
- **Shared:** there `schema.py`, `report.py`, `sensor.py`, `texts.py`, `translations/`, the README, with their tests; `sim/cave_sim/season.py`; `sim/demo/costs.yaml` and what gives the demo its past readings; `tools/render_dashboard.py`, its table of texts and golden files; `docs/concept.md`, `docs/costs.md`, `docs/dashboard-and-notifications.md`, this file.

**Open questions for the owner**

1. Is it worth building, knowing that one degree less will not show? *Recommended: yes, but not urgent. Nothing is lost by waiting as long as you read the room's allocators on the day of each change.*
2. A line in the file, or a form on the dashboard? *Recommended: the file. It is a few lines a year, and the day can be entered later. A form would need three or four more entities and a store.*
3. Four weeks between two changes of the same room, where you can choose? *Recommended: yes; otherwise both are judged as one.*
4. Should a finished answer come to the phone? *Recommended: no; it is on the costs view when you look.*
5. Are the rating factors in the file estimates? *Recommended: leave them. The system treats every factor as an estimate until a bill confirms it. The metering company can give the real ones before the bill.*
