# WP93 — Care by use

**State:** built (#288). Planned on 23 December 2026; the owner's go-ahead was given on 23 December 2026. One pull request.

**Depends on:** 25, 55, 73, 79, 84

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, who looks for a count that is lost or begins again without a press, and for the message that comes twice. **Why this level:** Small, on counts that mostly exist, but in two integrations at once: a count must survive restarts, updates and a clock that jumps, a message comes by use and never every day, and nothing may switch or hold a machine

**Waits for:** work packages 25 (`cave_cooling`), 55 (`cave_laundry`), 73 (the messages' language), 79 (the dashboard's words) and 84 (the list of runs, Y6). All are merged.

**Goal.** A reminder that a machine needs care after real use, not after a date: "Dryer has run 30 times since this count began. Clean the heat exchanger." The laundry's machines count runs, the air conditioner counts hours. Somebody says "Done", and the count begins again.

**Background, read in the code**

- **Runs exist and are kept.** `cave_laundry` records every run that ended, done or stopped, once and for good in `.storage/cave_laundry.runs` (`runs.py`, Y6), also the last one before a stop (`_record_runs` at the start). Each line has the machine and the moment it finished. A run shorter than `min_run` is none (L3). So the count needs no counter: it is the number of the machine's lines after a moment.
- **The unit's hours do not exist in a usable form.** `cave_costs` records hours cooled (`CoolingHours`), but only in a home with cooling costs, only in the mode `cool`, and also the time while Home Assistant was stopped. A filter collects dust whenever the fan runs. `cave_cooling` hears every report of the unit (`unit_report`, `UnitReport.on`: any mode but `off`) and can count them itself. It stores no hours yet.
- **The measured devices of `cave_costs` have no count.** Their counters are read by the hour: that gives kWh, neither runs nor hours in use. They stay out, as does every machine without a plug or a climate entity: it gets nothing.
- **"Emptied" is the pattern for "Done"** (L4): a button entity, and a phone action that names the machine and the moment it belongs to, so that an old message does nothing. `cave_cooling` has neither a listener for `mobile_app_notification_action` nor buttons on its messages; it gets both.
- **No quiet hours exist for all messages.** Each feature has its own; this one takes 08:00 to 21:00, as work package 88 does (Q9).

**Decided in this plan: no new integration.** Each count stays where its use is measured. What both need is one small module `care.py`, the same file in both, held identical by a test as `month_days.py` is. An integration of its own would need a home file, a store, a card and a place in `apply`, `update` and `restore`, only to read what these two know.

**Deliverables**

- **The module** `care.py`, without Home Assistant: the entries of the file and their checks, one entry's stored state, whether it is due, whether and when to tell (L11), and the phone's action. And in `cave_cooling` a pure module `hours.py` for L10.
- **The key** `care` (below) in `laundry.yaml` per machine and in `cooling.yaml` per room.
- **Two entities per entry**, on the machine's or room's device: `binary_sensor.cave_laundry_<machine>_care_<id>` and `button.cave_laundry_<machine>_care_<id>_done`; for the cooling `binary_sensor.cave_cooling_<room>_care_<id>` and `button.cave_cooling_<room>_care_<id>_done`. The sensor is on while the care is due, has no device class, and carries `count`, `every`, `unit` (`runs` or `hours`) and `since` (the moment the count began). It is named by the task, the button "Done: `<task>`". Both leave the registry with their entry, and only then: `_remove_entities` of the laundry looks at the machine alone and has to look at the entry too, and `_remove_stale` in the cooling's `__init__.py` works from the fixed `ENTITY_KEYS` and has to keep the care entities.
- **The message** (L11, L12) with the button "Done".
- **The dashboard:** on "More", in the laundry's card and the cooled room's card, per entry a line "Clean the heat exchanger: 12 of 30 runs since 3 May", marked as due when it is, and the button "Done" behind a confirmation. On the start view a line per entry only while it is due; a tap opens "More". Nothing on the wall, the neon look and the plan.
- **The demo:** the dryer and the cooled room get one entry each, with numbers the demo does not reach.
- **The documents:** concept sections 14.3 (C13), 14.5, 17.3 (L9 to L14) and 17.4 (contracts); both READMEs; `docs/laundry.md` and `docs/cooling.md`, a section each "When it needs care"; `docs/messages.md`; `docs/dashboard-and-notifications.md`.

**Configuration**

```yaml
machines:
  - id: dryer
    # ...
    care:
      - id: heat_exchanger
        task: Clean the heat exchanger
        every_runs: 30        # an example; your number is in the machine's manual
```

In `cooling.yaml` the same under a room, with `every_hours`. `care` is a list of 1 to 5 entries; absent, nothing of this package exists for that machine or room. Refused, each with its field, `machines[0].care[1].every_runs`, or, for the cooling, the room and `care[1].every_hours`:

| Key | Required | Refused |
|---|---|---|
| `care` | no | anything but a list of 1 to 5 mappings |
| `id` | yes | anything but lower-case letters, digits and single underscores, beginning with a letter and not ending with an underscore, at most 30 characters; one used twice in the same `care` |
| `task` | yes | an empty text, one with a character that does not print, one longer than 60 characters. The owner writes it in the household's language; a full stop at its end is dropped |
| `every_runs` (laundry) | yes | anything but a whole number from 2 to 1000 (`true` is none) |
| `every_hours` (cooling) | yes | anything but a whole number from 10 to 10000 |
| any other key, the other file's `every_...` too | | as an unknown field |

There is no default number and no suggestion by kind of machine. **The guide says where the number is:** in the manual's chapter on care or cleaning, under the maker's name and the exact type from the rating label. Where the manual gives weeks, count a usual week's runs once and multiply. Where it says "when needed", choose a number, look at the part at the first message and correct it. A machine that shows its own reminder needs no entry.

**Rules** (L9 to L14 in concept section 17.3; C13 in 14.3 says that L9 and L11 to L14 hold for the cooling, and holds L10)

- **L9 What a run is.** Every run of Y6, done or stopped: a run cut short has used the machine too. The count is the number of the machine's lines with `since` < finished <= now. A line dated ahead of the clock does not count. So a run that is under way at "Done" belongs to the new count, and one that had finished but was not told yet belongs to the old one. Two programs closer together than `stop_after` are one run, as everywhere.
- **L10 What an hour is.** The time between two looks at the unit, when it was on at the first, in any mode. The runtime looks at every report and, while the unit is on, at least every 15 minutes. The look has a timer of its own in the runtime. It reads the unit's state and calls neither `_evaluate` nor `RoomLogic`; `next_wakeup` stays as it is. One interval counts at most 30 minutes and never less than nothing: a step of the clock forward adds at most 30 minutes, a step back nothing. While the unit cannot be reached or Home Assistant is stopped nothing is counted, and the first look after a start counts nothing backwards. Whole hours are shown, rounded down. Each entry keeps its own seconds, and "Done" sets them to zero.
- **L11 Told by use, not by the day.** A care is due from the moment the count reaches the number until "Done". With `told`, the count it was last told at, it is told when count >= number and (`told` is null, or `told` < number, or count >= `told` + number). With 30 that is at 30 and at 60; one that waited for 08:00 and was told at 31 comes next at 61. A changed number is judged by the same rule and sends no second message at once unless the rule says so. Only from 08:00 until before 21:00 local time; due outside, it is told at the next 08:00 with the count of that moment, if it is still due. Nothing before Home Assistant has started. `told` is stored, and the store awaited (`async_save`), before the message is sent, so a restart repeats nothing. A stop between the two loses that message; the sensor and the start view still show the care as due.
- **L12 The message** goes the way the integration's others go: the laundry's `recipients` or the helper's phone, the cooling's always to the helper's phone. Id `cave_laundry_<machine>_care_<id>` or `cave_cooling_<room>_care_<id>`, the button "Done", not on the TV (F14). It replaces nothing and does not touch "is done": right after a run there can be two messages, each with its own button. It holds no date and no time.
- **L13 "Done"** is said by the button on the dashboard or on the message, by everybody who sees one of them, as "Emptied" is. It begins the count at zero, also before the care is due, ends the sensor, and removes the message as `Dismiss` does in each integration. The phone's action is `CAVE_LAUNDRY_CARE:<machine>|<id>|<since>` or `CAVE_COOLING_CARE:<room>|<id>|<since>`, `<since>` in whole seconds: it acts only on the count it was sent for, so a second phone's press or an old message does nothing.
- **L14 What is kept.** Each integration has a store of its own, `.storage/cave_laundry.care` and `.storage/cave_cooling.care`, version 1, read through `stored.py`: per entry `since` and `told` (the count it was told at, or null), for the cooling also its seconds (L10). A `told` above the count is forgotten.
  - A new entry begins at zero at the first start with it. Runs from before are not counted, since nobody knows when the last care was. After an unreadable part, that entry begins anew, reported as every stored part is.
  - Another number or another `task` keeps the count; another `id` is a new entry at zero. Entries missing from the file are written back unchanged at each save. So one taken out and put back goes on: the laundry counts the runs in between, the cooling not its hours.
  - The laundry's count follows from the list of runs, and no count is kept beside the list; a run that ended while the clock was ahead can be listed twice after a restart (Y6), and is then counted twice at most once. Runs the list itself has lost are missing in the count. A `since` ahead of the clock at a start counts as now, as L7 has it. The cooling writes its seconds at least every 15 minutes while the unit is on, when it goes off, at "Done" and at a stop: a crash loses at most that.
  - An update and a restored backup bring both stores as they were; what ran after the backup is missing, in the list of runs too. An older release leaves the stores alone but does not know the key `care` and refuses the whole file: no laundry, or no cooling, until `care` is taken out. The guide names this and says to take it out before going back by hand.
- **It only tells.** L1 and C2 stay as they are: no machine and no unit is switched, held or slowed because care is due, and no other rule reads these entities.

| Text | English | German |
|---|---|---|
| Laundry | {name} has run {count} times since this count began. {task}. | {name} ist seit Beginn der Zählung {count}-mal gelaufen. {task}. |
| Cooling | {name}: the air conditioner was on for {count} hours since this count began. {task}. | {name}: Die Klimaanlage war seit Beginn der Zählung {count} Stunden an. {task}. |
| Button | Done | Erledigt |
| Card, runs | {task}: {count} of {every} runs since {day} | {task}: {count} von {every} Läufen seit {day} |
| Card, hours | {task}: {count} of {every} hours since {day} | {task}: {count} von {every} Stunden seit {day} |
| Card, due | due now | jetzt fällig |
| Confirmation | Is it done? The count begins at zero again. | Ist es erledigt? Die Zählung beginnt wieder bei null. |

**Built so that it stays cheap.** The laundry reads its list of runs for the count at a start, when a run is added and at "Done", not at every power reading; the entities show the kept number.

**Acceptance**

- **L9:** 29, 30 and 31 runs; a stopped one counts; one shorter than `min_run` and another machine's do not; "Done" during a run, and between a run's end and its message; a run dated a day ahead: "Done" still gives zero.
- **L10:** cooling, fan only and dry count, off does not; an interval of 29 and of 31 minutes; a clock put forward by a day adds at most 30 minutes, put back nothing; an outage, once reported, and a stop of Home Assistant add nothing; a unit that reports nothing for hours counts through the 15-minute look.
- **L11:** with 30, over 95 runs exactly three messages (30, 60, 90) and none more from days going by; due at 20:59, 21:00, 07:59 and 08:00; due at 22:00 and "Done" at 23:00: none in the morning; due at 22:00 with a run more before the morning: told at 31, next at 61; told at 30 and the count at 35, the number raised to 50: next at 50, lowered to 10: next at 40, neither at once; never told and the count at 25, lowered to 10: told at once; the two days of the clock change; a restart just before and just after the message: one message; a stop between the store and the message: none, and the sensor is on.
- **L12, L13:** each button; two phones, the second press does nothing; the message of the count before does nothing; a press before it is due; another app's action; with `recipients` one that fails does not keep it from the others; the notification is gone from Home Assistant afterwards. "Emptied" does not touch the count, and "Done" does not empty the machine.
- **L14:** first start with a list of 100 old runs: zero, no message; another `task`, another `id`; an entry out of the file, a save, and in again, in both integrations; the list of runs unreadable with `told` 30: told again at 30, not at 60; a restart, an unreadable store (kept aside, the rules of the laundry and the cooling go on), a store put back from before.
- Every line of the refusal table names its field, in both files. The files of the release before are accepted unchanged.
- `tests/cave_laundry/test_never_switches.py` passes with a home that has `care`; a test of the cooling shows that the commands to the unit are the same with and without `care`, due or not, over a time long enough for several looks (L10).
- Both copies of `care.py` are identical (`test_care.py`, new among the laundry's tests). All texts exist in both languages; the card, with a task that holds Markdown and template characters, shows them as plain text.
- The generated dashboard: the lines, the confirmation, the start view's line only while due, nothing on the wall. A home without `care` has no new entity, no new store and unchanged golden files.
- `make check`, the pipeline and, where it runs, the server rehearsal are green.

**The owner's checklist** (results stay private): the number from each manual; the part cleaned once and "Done" pressed, so that the first count begins with a clean machine; after some days of cooling, the hours compared with the unit's history in Home Assistant.

**Risks**

- **The count is a lower bound.** A run while the server or the plug was away is not known. A message can come late by that much, and early only after a clock that was ahead.
- **"Done" by mistake** costs one interval; there is no undo. The dashboard asks first, the phone does not.
- **A number that is too small** makes a message nobody reads. The guide says to correct it at the first look at the part.
- **Another machine behind the same plug** keeps the old count until "Done" is pressed; the guide says so.

**Not part of it:** care by date (a calendar does that), a list of past care, devices of `cave_costs`, the garage door, a wear estimate from kWh, ordering parts, and holding a machine until it was cleaned.

**Paths**

- **Own:** `care.py` in `custom_components/cave_laundry/` and `custom_components/cave_cooling/`, `hours.py` in the second, and their tests, among them `test_care.py` in `tests/cave_laundry/`, which holds the copies identical.
- **Shared:** in both integrations `__init__.py`, `schema.py`, `runtime.py`, `const.py`, `button.py`, `texts.py`, `translations/`, the README, and `binary_sensor.py`, with their tests (both `entity.py` stay unchanged: their base classes take any entity ID and key); `custom_components/cave_cooling/logic.py` (buttons on `Notify`, no rule); `tools/render_dashboard.py`, its table of texts and golden files; `sim/demo/laundry.yaml` and `sim/demo/cooling.yaml`; `docs/concept.md`, `docs/laundry.md`, `docs/cooling.md`, `docs/messages.md`, `docs/dashboard-and-notifications.md`, this file.

**Size:** one pull request: about 400 lines in the two integrations (`care.py` about 120 of them, twice), 60 in the generator, and twice as many tests.

**Open questions for the owner** (the builder takes the recommendations)

1. Tell again when it is forgotten? *Recommended: yes, after the same use once more, never by the day.*
2. A line on the wall display while a care is due? *Recommended: no. The start view on the phone has it.*
3. May everybody in the household press "Done"? *Recommended: yes, as with "Emptied".*
4. Does a run that was stopped count? *Recommended: yes.*
5. Count the air conditioner's hours in every mode, or only while it cools? *Recommended: in every mode, because the fan draws air through the filter in each.*
