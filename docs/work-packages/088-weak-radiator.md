# WP88 — Weak radiator check

**State:** built (#278). Planned on 23 December 2026. One pull request.

**Depends on:** 38, 73, 76; step 1 of 84

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, who looks for the healthy room that gets an alarm. **Why this level:** The warm-ups exist, but the weather, a window, a late boiler and a cold building all look like a weak radiator: a healthy room must never be told, and nothing may be claimed that no device measures

**Waits for:** work packages 38 (the warm-ups), 73 (the messages' language), 76 (`sensor.cave_open_windows`) and step 1 of 84 (the store of the book of days).

**Goal.** Tell when a room warms up clearly slower than it used to: air in the radiator, a stuck valve, a radiator that is covered or turned off. And tell it apart from a building whose heating is off, where every room is slow.

**Background: what is measured already**

- **The pre-heat records every warm-up** (`Warmup` in `preheat.py`, P4), also while it is switched off: the start, the temperature then, the comfort temperature, when each 0.1 K above the start was first reached, when the thermostats confirmed the target, the mean outdoor temperature, and what spoiled it (P5: an open window, an unreachable thermostat, a stop and more).
- **Its own model hides a weak radiator.** It drops slow warm-ups as outliers (P7), its median follows a slow change, and the level it calls "warm" sinks with the room (P4). After a while it only says `doubtful`. It keeps the last 60 samples, and of the others only the last 14.
- **The insights** (I1) count how long a room calls for heat, which a cold day raises as well: not used. **The book of days** has no warm-ups, but a store that is written once a day and kept for good.

**Deliverables**

- **A pure module** `radiator_check.py` and its feature in the controller's list. It reads the completed warm-ups and the one that runs (`RoomPreheat.warmups`, `samples`, `running`). While one runs, and for the 30 minutes before, the check itself notes the room's window by `open_windows.py` and the thermostats' own reading. These notes are in the state file until the line is written. The pre-heat's rules do not change, but for one message (Q9).
- **The memory:** in the book's store a list per room, one short line per warm-up that counts (Q2), kept for two years. At every start it adds the warm-ups whose start is not yet in the list, once each (the start is the key; a sample can be in both of the pre-heat's lists). One whose notes are in the state file gets its line as usual and is judged. Those without notes serve as comparison only, are never judged, and Q11 gives no hint until 8 later ones have the reading.
- **The configuration,** an optional block `radiator_check:` in `heating.yaml` with `slower` (1.6, from 1.3 to 3) and `recipients`. It needs `preheat`, `insights` and `outdoor_temperature`, and the validator says so.
- **The entities** per room that the pre-heat records: `sensor.cave_<room>_radiator` (`learning`, `ok`, `slow`, `unclear`) with the attributes `factor` (how many times as long as usual), `judged`, `compared_with`, `since` and `hint`; and `button.cave_<room>_radiator_reset`, "this is the new normal", for a room where the furniture was moved.
- **The dashboard:** a line per room in the maintenance view, and on the room's page while it is `slow`, with the button. No banner on the wall.
- **The documents:** concept sections 5.1, 5.2 (contracts), 5.8 (the store), 6 and a new subsection at the end of 5; the README, the page of all messages, and in `docs/dashboard-and-notifications.md` what to do about a weak radiator.

**Rules**

- **Q1 The figure** of a warm-up is the time from the thermostats' confirmation until the room is 1.0 K warmer than at its start. It does not depend on the target or on the level the room settles at. One that is cut off or gives up before that has the figure "at least" the time it ran. The figure is taken once the warm-up is no longer `tracking`; with a small `min_rise` it ends before +1.0 K.
- **Q2 Which warm-ups count.** Not one whose `flags` hold any cause of P5 but `reason`: a window, a changed comfort temperature, a thermostat, a change of sensor, a stop, the home mode, the heating's hours, a no-heat time. The `flags` decide, not the `result`, which names only the first cause and so hides the others. The results `sample`, `outlier`, `not_reached` and `rate` count. Nor one whose target the thermostats never confirmed. Nor one that started less than 1.5 K below the comfort temperature: near its target a thermostat closes and every room is slow. Nor one for which the check noted an open window, the guess too, from 30 minutes before its start (the pre-heat does not look at the guess, W19). Nor one in the home's no-heat time (P6).
  - Two kinds that the pre-heat discards can count. One that came late (`no_heat`) counts only if another room's warm-up that overlapped it had its first rise in its usual time. One that ended because the room's reason changed (`reason`), and holds no other flag, counts if its "at least" is already slow: until then heat was asked for.
- **Q3 Like with like.** A warm-up is compared with the room's earlier ones on the same basis (room sensor or thermostat) whose outdoor mean lay within 5 K of its own, that started at most 1 K colder and that began at most 90 minutes earlier or 10 minutes later in the day (many boilers run cooler at night, and one that began later had hot water sooner; changed by the review, since with 90 minutes on both sides healthy rooms were told). (From further down a radiator warms a room faster, so an earlier one that started warmer is a fair measure.) At least 8 are needed, else it is not judged. So the first weeks and a first cold spell are not judged. A warm-up without an outdoor mean (`outdoor()` is `None` below 3/4 coverage) is neither judged nor compared with.
- **Q4 Slow** is a warm-up that took at least `slower` times the median of its like ones and at least 15 minutes more. One in which the room did not rise by even 0.5 K in 4 hours is slow without like ones, once the room has 8 of any kind. An "at least" below the slow limit is not judged.
- **Q5 The room is `slow`** when 4 of its last 5 judged warm-ups, all from the last 21 days, were slow. It is `ok` again after 3 in a row that were not. The five, and all while the room is `slow`, are not part of what it is compared with. The verdict on a warm-up is fixed when given and stored in its line. The room is `learning` until 5 warm-ups were judged since the last new start. `unclear` is decided by the like ones of the newest warm-up: they scatter by more than half their median, by the pre-heat's measure (P8). It is never told, and it never ends `slow`.
- **Q6 All rooms slow is the building.** On a day on which more than half of the rooms judged were slow, and at least two, the day counts for the building and for no room. A day is judged when it is over. A building's day is taken out of every room's five and out of the comparison. So a room's message comes the next morning from 08:00. After 3 such days within 7 the message is: "All rooms warm up more slowly than they used to. That points to the building's heating, not to your radiators." Messages about a single room then wait for 28 days, except for a room of which 4 of the last 5 judged warm-ups were slow "at least" figures (it hardly ever warms).
- **Q7 No heat at all** is told the same morning. At least two rooms have warmed up for 2 hours without a rise of 0.5 K, and no room whose warm-up began in the last 4 hours has risen, although at least 5 earlier warm-ups of each of the named rooms at this time of day (started within 60 minutes of it) had risen in half that time. Only rooms whose room sensor, if it has one, was heard from at least an hour after the warm-up began, whose thermostats confirmed the target and whose running warm-up has no `flags`. "Nothing has warmed up since 06:10: Room A, Room B. The building's heating may be off. Feel a radiator; if it is cold, tell the building's management." So a boiler that always starts late raises nothing. When a room rises while the warm-ups run, the message is replaced by one that says so. If the warm-ups end without a rise, the message stays until a named room is 0.5 K above its start, at the latest until midnight, and is then removed without a text. At most once a day.
- **Q8 A home where only one room warms up** cannot tell the two apart, and its message names both. The same holds when no other room was judged on any of the slow days.
- **Q9 How often it tells.** Once when a room becomes `slow`, once more after 4 weeks if it still is. The second message only if a warm-up of the last 7 days was judged slow. It ends on the dashboard without a message. Between 08:00 and 21:00 only, except Q7, which may come from 07:00 on. While a room is `slow`, the pre-heat's "doubtful" for `not_reached`, `late` and `low_level` is not sent for it: one matter, one message. It is sent while the room's own message is held back (Q6, or the 4 weeks), so that one matter never gives none. A `doubtful` held back is not marked as told, and is sent if it still holds when the room is `ok`.
- **Q10 What it advises.** "Room A has taken about 2.1 times as long as usual to warm up, in 4 of its last 5 warm-ups. Feel the radiator while it heats: cold at the top means air in it; cold all over means a stuck valve or one that is turned off; hot means that something covers it or that cold air gets in." Then the way to the room's page.
- **Q11 The thermostat's own reading helps** where the room has a sensor of its own. It is measured at the radiator, so its rise in the first hour tells whether the radiator gets warm. If it rises as it used to while the room does not, the hint is "covered, or cold air"; if neither does, "the radiator stays cold". Only in rooms whose earlier warm-ups show the two apart: a FRITZ!Box that corrects the thermostat from a FRITZ!Smart Control 440 may make them equal, and then there is no hint.
- **Q12 It only tells.** It sends nothing to a thermostat and changes no target, lead or schedule.
- **Q13 A new start.** Another room sensor or thermostat (the pre-heat's `identity`), and the button, begin the comparison anew; the old lines stay but are not used. Each line carries the number of its comparison; the number and the `identity` are in the store. A restart loses and repeats nothing: what was told, and when, is kept in the state file.

**What stays uncertain, and the guide says so**

- No device here measures the radiator. A FRITZ! thermostat reports neither its valve nor whether water flows. The system knows only: heat was asked for, the thermostat confirmed the target, and the room was slow.
- Without a window contact a window left open looks like a weak radiator. So does a door that is now left open.
- A room without a sensor of its own is judged by the thermostat's reading, in steps of 0.5 K at the radiator. That shows a cold radiator, but not a covered one, which makes the reading rise faster.
- A radiator that was weak from the beginning is normal for this check, and so is one that weakens over a whole winter until it has become 1.6 times as slow.
- A room that is never set back, one without a schedule helper and one with `preheat: false` have no warm-ups and no entity here. A heating that fails at noon is noticed at the next warm-up, not at once.

**Acceptance**

- In the simulator's winter (`tests/cave_heating/preheat_season.py`, `sim/cave_sim/season.py`), with several seeds, cold spells and a boiler with a night: no healthy room is told in a whole winter; pre-heat switched on in mid-winter with a boiler that is lowered at night: no message; a radiator that drops to half its power is told within 10 mornings that can be judged; one that gives nothing within 5; one that sinks slowly is told once it is past `slower`. If 1.6 does not hold that, the builder changes the default and says so.
- All rooms at half power: the building's message and none for a room; one of two weak: that room's; the only room of a home: Q8. The boiler off one morning: Q7 after 2 hours, its end when heat comes, and nothing in a home whose comfort begins two hours before the boiler's day.
- Each exclusion of Q2, and each of the two kinds that count, by a warm-up that would otherwise turn the result. A guessed window on five mornings gives no message.
- Seven like warm-ups give no judgement, eight do; a colder start, a colder day and a change of basis are handled as in Q3.
- The taking over of the pre-heat's warm-ups at every start, each once; the button; a changed sensor; a restart in each state; a store that cannot be read (set aside, the check learns again, the heating goes on).
- The pre-heat's `doubtful` is held back only while the room is `slow`; its other tests and the book's pass unchanged. Two years of 15 rooms add at most 600 KB to the store.
- Every text in both languages; no text claims a cause as known.
- A home without the block has no entity and unchanged golden files. `make check`, the pipeline and the server rehearsal are green.

**The owner's checklist** (results stay private): the factors of the healthy rooms after some weeks; one radiator turned down on purpose for a week.

**Paths:**
- **Own:** `radiator_check.py` in `custom_components/cave_heating/` and its tests.
- **Shared:** there `builtin_features.py`, `runtime.py` (the list), the module of the book of days, `preheat.py` (Q9 only), `schema.py`, `sensor.py`, `button.py`, `texts.py`, `translations/`, `diagnostics.py` (the warm-ups tell when somebody was home, so the list stays out, Y7) and the README, with their tests; `tools/render_dashboard.py`, its table of texts and golden files; `docs/concept.md`, `docs/messages.md`, `docs/dashboard-and-notifications.md`, this file.

**Open questions for the owner**

1. How much slower before it tells? *Default: 1.6 times; lower tells earlier and is wrong more often.*
2. Should a room with `preheat: false` be measured for this check alone? *Default: no, it stays out as P10 says.*
3. Is "nothing warms up" wanted on the phone the same morning? *Default: yes; in winter it is the most urgent message of the package.*
