# WP94 — Air too dry

**State:** built (#289). Planned on 23 December 2026; the owner's go-ahead was given on 23 December 2026. One pull request.

**Depends on:** 43, 71, 73, 87

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, who looks for the room that is told "air" and "air less" at once, and for a missing reading that counts as dry. **Why this level:** One message a dry spell, but it says "air less" beside a guard and a reminder that say "air": for one room the two may never stand together from the same day, and a missing reading must never count as dry air

**Is it worth it?** A little, and only because it is small. No German authority sets a lower limit for a home, and the hint itself moistens nothing: what it can change is a window left open for long in the cold and a room kept warmer than needed, and both also save heat. Expect a few messages a winter, or none. A home that would not act on it should leave the block out.

**Waits for:** work packages 43 (the guard's rooms and readings), 71 (the pattern, `recipients`), 73 (the messages' language) and 87 (what the summer hints say, `script.cave_notify_clear`). All are merged.

**Goal.** In cold weather, when a room's air has been below a limit for days, one message names the dry rooms and says what helps.

**Background: the sources** (all read on 23 December 2026)

| What | Source |
|---|---|
| The humidity in homes should lie between 30 and 60 %. Where the air is too dry in winter, a lower setting of a ventilation system is mostly enough to raise it. | Umweltbundesamt, [Lüftungskonzeptionen, Teil II: Wohngebäude](https://www.umweltbundesamt.de/system/files/medien/1410/publikationen/fb_anforderungen_an_lueftungskonzeptionen_in_wohngebaeuden_bf.pdf), pages 14 and 38 of the PDF |
| For schools the same range; in winter it can drop to about 20 to 25 % for a short time. | Umweltbundesamt, [Lüftungskonzeptionen in Unterrichtsgebäuden](https://www.umweltbundesamt.de/system/files/medien/1410/publikationen/uba_empfehlungspapier_lueftung_unterrichtsgebaeude_final_bf.pdf), page 10 of the PDF |
| For workplaces there is no minimum and none is intended. In winter most offices without humidifiers are below 30 %. 2 K cooler air has about 5 points more humidity. | Bundesanstalt für Arbeitsschutz und Arbeitsmedizin, [Einfluss niedriger Luftfeuchten](https://www.baua.de/DE/Angebote/Publikationen/Fokus/Luftfeuchte.pdf?__blob=publicationFile&v=2), December 2024, pages 2 and 7 |
| Outdoor air of 80 %, warmed to 20 °C, has 9 % if it came in at -10 °C, 21 % at 0 °C and 42 % at 10 °C. Spun laundry gives off 50 to 200 g of water an hour, house plants 1 to 5 g, more with many. The guide advises against drying laundry in humid rooms in the cold season, and asks to air when it dries in a closed one. | Umweltbundesamt, [Schimmelleitfaden](https://www.umweltbundesamt.de/system/files/medien/4031/publikationen/240513_uba_fb_schimmelleitfaden_0.pdf), pages 56 to 58 and 77 of the PDF |

- **So 30 % has a source and 35 % has none.** 35 % is this plan's margin above it: a hint while something can still be done, and room for the error of a cheap sensor. "For days" has no source either; three days is a choice. The guide says both.
- **Plants are left out of the advice:** a few grams an hour do not show in a room.
- **Laundry is advice for dry rooms only,** as this message names them. The guide page says so, with the source's two warnings.

**Background: read in the code**

- `DayMeans` and `DayClock` in `summer.py` make a day's time-weighted mean with a coverage, days of 23 and 25 hours, a value that counts only until its sensor is stale, and a state that survives a stop, whose time counts as unknown. Nothing in them but words is about temperature: imported, not copied or changed.
- The completed outdoor days are in `SummerMode.days`, also without a `summer:` block. `SummerHintsFeature._warm_day` finds yesterday's there.
- The guard (`mould.py`) has each covered room's level, `risk` with the present readings, and `in_force`. `level` is kept for up to 3 hours without readings (M6), so whether it is known now is read from `risk`, which is then `None`. "High humidity" leaves its rooms out (M11). The airing reminder's `last` has the day, the result and the rooms it named.
- `_send_stored` in `runtime.py` first writes the state file and sends afterwards. A removal that falls in between would reach the phone before the message does (DA9).
- **Dry air and a damp wall can occur together:** at 21 °C and 34 % in the room and -20 °C outside, the guard's coldest wall is at about 75 %. So a rule has to say who wins (DA5).

**Deliverables**

- **A pure module** `dry_air.py`, tested without Home Assistant, and `DryAirFeature` in `builtin_features.py`, listed in `runtime.py` directly after the airing reminder (DA5 needs that order).
- **The configuration,** an optional block `dry_air:` (below).
- **The entity** `switch.cave_dry_air`, on at first, kept across restarts; it governs messages only. Attributes: `rooms` (the ids that take part), `dry` (the ids that are dry now, DA3) and `last` (`date` and `rooms` of the last message sent, or nothing).
- **A small helper** in `runtime.py`, yesterday's outdoor mean or `None`, which `_warm_day` then uses too, with the same result as before.
- **The dashboard:** the switch on "More" after the other reminders' (`_reminder_cards`). Nothing else: the rooms already show their humidity.
- **The documents:** concept sections 5.1 and 5.2 (contracts), 6 and a new subsection at the end of 5; the README, the page of all messages, `docs/dashboard-and-notifications.md` (the message, the sources, what helps and how little), and in `docs/operations.md` the key among those to remove before going back to an older release.

**Configuration**

| Key of `dry_air` | Meaning |
|---|---|
| `below` | 35 %, a number from 20 to 40: a day whose mean is below this is a dry day. |
| `days` | 3, a whole number from 2 to 7: how many dry days make a room dry. |
| `recipients` | As the airing reminder's (A7). |

`dry_air: {}` takes every default. The validator refuses, naming the field:

- `dry_air` without `mould` ("needs the mould guard, which supplies the rooms and says which are damp") and without `outdoor_temperature` ("needs outdoor_temperature, to know the cold days");
- `dry_air.below` and `dry_air.days` outside their bounds or of another type, `true` and 2.5 days among them;
- `dry_air.recipients` as `airing_reminder.recipients`; an unknown key.

**Rules**

- **DA1 Which rooms.** Those the guard covers (M1), heated and watched, but not one marked `damp_in_summer`, whose own message may say the opposite. So a bathroom or kitchen with `mould: false` is left out, and "High humidity" leaves out every room of this package (M11) while `cave_heating` runs.
- **DA2 The day's figure** is the mean of the room's humidity over a local calendar day, weighted by time (S1): `DayClock(ONE_DAY, ...)`, whatever `summer_day` says. It is valid when the sensor had a fresh reading (M2) for at least 75 % of the day. So half an hour of airing moves it by less than half a point, and an hour's shower by about two. The time Home Assistant was stopped or starting counts as unknown.
- **DA3 A room is dry** when yesterday is valid and its last `days` valid days, all among the last `days` + 2 calendar days, each have a mean below `below`. These days are counted by their date, not by the entries kept. A day that is not valid is skipped: it is neither dry nor humid. The room stays dry until a valid day has a mean of at least `below` + 3, or until none of the last `days` + 2 days is valid. A room with another humidity sensor in the file begins anew. The limits here and in DA4 are compared with the tolerance `airing.py` uses (`_TOLERANCE`, 1e-9), so that a mean of exactly 35.0 % is not dry, one of 38.0 % ends it and 10.0 °C is not cold.
- **DA4 Only on cold days.** The home mode is not `off`, and yesterday's outdoor mean is valid and below 10 °C, and below `day_from` where the summer hints are configured. (Outdoor air of 10 °C and more rarely makes a room this dry, see the table.) So on a day of the summer hints (E2) nothing is sent. Without yesterday's mean nothing is sent.
- **DA5 Damp wins.** When the message is sent, a room is held, which means not named, while one of these is true:
  - the guard's level for it is not `low`, or not known now;
  - its "Mould risk" message is in force;
  - today's "Airing" message named it.
- **DA6 One message a dry spell.** The home's spell begins when a room becomes dry and ends when none is. In each spell one message is sent, at the first evaluation between 08:00 and 21:00 at which somebody is home (A1), no holiday is in effect and DA4 and DA5 leave a room. It names every dry room not held whose mean of yesterday was below `below`, driest first, at most five and the number of the others. If every dry room is held, or was between `below` and `below` + 3 yesterday, nothing is sent and the spell stays untold. A room that becomes dry later in the spell is not told; the switch shows it. Between two messages lie at least 14 days, also across spells.
- **DA7 What it says.** Title "Dry air", id `cave_heating_dry_air`, the button "Open dashboard" as A7 has it, not on the TV. The figures are yesterday's means, in whole percent.
  - "The air has been dry for days: Room A about 31 %, Room B about 33 %. When it is cold outside, air only briefly, with the window wide open: long airing makes the rooms drier. A degree cooler, or laundry drying in the room, raises the humidity a little."
  - "Seit Tagen ist die Luft trocken: Raum A etwa 31 %, Raum B etwa 33 %. Lüfte bei Kälte nur kurz und mit weit geöffnetem Fenster: Langes Lüften macht die Räume trockener. Ein Grad weniger oder Wäsche, die im Raum trocknet, erhöht die Feuchte etwas."

  It says nothing about health, names no time to air and asks nobody to open a window. So it needs no hold for a weather warning (A10) and cannot contradict advice about when to air (work package 95).
- **DA8 How it ends.** The message is removed without a sound from the interface and every recipient's phone (`script.cave_notify_clear`):
  - as soon as a room it named is no longer dry, is named by today's "Airing", has its "Mould risk" in force, or has left the file;
  - when the home mode is `off`, or yesterday's outdoor mean is known and not cold (DA4);
  - when the switch is turned off or the block is removed;
  - at the latest 7 days after it was sent.

  A level that is only `elevated`, or `high` for less than the guard's `high_for`, does not remove it: no message speaks against it yet, and one shower would otherwise take away the only message of the spell. No message tells the end, and it is not sent again in that spell. The check runs in the same evaluation as the guard's and the airing reminder's and after them, so for one room this message and one that asks to air never stand together from the same day. Yesterday's "Airing", which speaks of its own morning and which nothing removes, is not counted.
- **DA9 A restart sends nothing twice.** The state file keeps under `dry_air` the switch, each room's sensor, running day, the days of the last `days` + 2 dates and whether it is dry, whether this spell was told, `last`, and whether that message still stands. All this is stored before the message goes (`_send_stored`). A message removed between the storing and the sending is not sent: `_send_stored` takes an optional check for that, asked before it sends, and its other callers stay as they are. A date ahead of the clock counts as today. After a restart the message is not shown again in the interface; the copy on the phone stays, and DA8 still removes it. The diagnostics leave out `last`, whether the message stands and whether the spell was told, as A9 does.
- **DA10 It only tells.** No target, mode, schedule or level changes, and no rule of the guard, the airing reminder or the summer hints. While the switch is off the days are still counted. An error is caught by the interface's guarded helper and tried again after five minutes, as the airing reminder's.

**Acceptance** (invented figures; each rule a test that can fail)

- Three days at 34.9 % are dry, at 35.0 % not; two dry days are not enough. The end at a mean of 38.0 %, not at 37.9 %.
- Half an hour at 15 % on a day at 36 % (mean about 35.6 %) makes no dry day. An hour at 80 % on a day at 34 % (mean about 35.9 %) does not end a spell.
- An hour at 80 % in a named room leaves the message standing, though the guard's level is `high` meanwhile. After two hours of `high` (`high_for`) "Mould risk" comes and this message goes, in the same evaluation.
- A sensor silent for 7 hours beyond `sensor_stale` makes the day not valid, for 5 hours it stays valid. Dry, missing, dry, dry is dry, and so it is when a day has no entry at all; three dry days of which one is six days old are not; yesterday missing is not judged; no reading for a week ends the room's dry state. A humidity of 0 or 101 % is no reading.
- A restart on each day of the count, and one with a stop of 7 hours; one while the message stands, which shows nothing anew and after which DA8 still removes it from the phone; the 23 and 25 hour days; another sensor in the file.
- Yesterday's outdoor mean at 9.9 and 10.0 °C, missing, and `day_from: 5`; the home mode `off`.
- Every line of DA5, each with a room that would otherwise be named, and beside it a second dry room that is; a level kept from before with no reading now holds the room. Every dry room held: nothing is sent, and the message comes in the same spell once one is free. The case of -20 °C from the background: "Airing" may name the room, this package does not.
- **Never both:** a simulated winter with cold spells, showers, airings and drop-outs, where after every evaluation no room named by this message has a "Mould risk" in force or is named by an "Airing" of the same day. The test fails with DA8's check on the two taken out. And every room of `rooms` is one that "High humidity" leaves out (the attribute `rooms` of `switch.cave_mould_protection`).
- One message for two rooms dry on the same day; none for a third two days later; the first message on day 0, its spell ended on day 5, a new one on day 9 that lasts: the second message on day 14, not before.
- 07:59, 08:00, 21:00 and 21:01; nobody home until 10:00; a holiday; a stop between storing and sending; a removal between the two, after which nothing reaches the phone.
- Each way DA8 ends the message, once for each recipient, and that it does not come back in the same spell.
- Each refusal by its field; both bounds accepted. Both texts through the language setting, with one room, two, and more than five.
- A home without the block has no entity, no key in the state file and unchanged golden files; the tests of the guard, the airing reminder and the summer hints pass unchanged. `make check`, the pipeline and, when it runs, the server rehearsal are green.

**The owner's checklist** (results stay private)

1. Add `dry_air: {}` to `heating.yaml` and run `./cave apply`; the switch is on "More", and its `rooms` are the expected ones.
2. After four days, compare `dry` with the rooms' humidity graphs.
3. At the first message: is it right, and is it of use? If it comes too often, set `below: 30`.

**Risks**

- **It tells too often.** In a cold winter a flat may be below 35 % for weeks. DA6 keeps that to one message a spell and one in 14 days; `below: 30` is the sourced figure.
- **A sensor that reads low** makes a room dry that is not. Two sensors side by side for a day show it; the guide says so.
- **Laundry in a room raises mould's chance** where walls are cold. The room is named only while the guard calls it `low`, and the message goes when the guard or "Airing" tells of the room.

**Not part of it:** a sensor or card of its own for each room, a humidifier or its control, a second message in a long spell, the outdoor dew point (the advice says "when it is cold outside", which stays true), a change to any rule about damp.

**Rough size:** small, one pull request: about 300 lines of module and feature, 60 of schema, switch and texts, twice that in tests.

**Paths:**
- **Own:** `dry_air.py` in `custom_components/cave_heating/`; its tests `test_dry_air*.py` in `tests/cave_heating/` (the pure module's, Home Assistant's and the schema's); a golden home for the switch in `tests/tools/`.
- **Shared:** there `builtin_features.py`, `runtime.py`, `const.py`, `schema.py`, `switch.py`, `diagnostics.py`, `texts.py`, `translations/` and the README; `tools/render_dashboard.py` with its table of texts; `tests/cave_heating/test_schema.py` (the list of keys) and `tests/docs/contracts.py`; `docs/concept.md`, `docs/messages.md`, `docs/dashboard-and-notifications.md`, `docs/operations.md`, this file.
- **Beside work package 95** (pollen), which touches most of the same shared files: neither needs the other, and the order does not matter. This package only adds there (a class at the end of `builtin_features.py`, one line in the list, one block in the schema, one switch) and leaves `airing.py`, `summer_hints.py` and `mould.py` alone; its only changes to existing code are `_warm_day` and the optional check of `_send_stored`. The second to merge rebases, takes the next free subsection of concept section 5 and generates the golden files anew.

**Open questions for the owner** (the builder takes the recommendations)

1. 35 or 30 %? *Recommended: 35, as proposed, for an early hint; 30 is the figure with a source and the one to set if it comes too often.*
2. How many days? *Recommended: 3.*
3. Another message when a spell lasts for weeks? *Recommended: no.*
4. Should a room with `mould: false` take part? *Recommended: no; those are the rooms with steam, and "High humidity" speaks of them.*
