# WP90 — A note when everybody has left

**State:** built (#301): step 1 (23 December 2026), step 2 (24 December 2026). Two pull requests; step 1 was a small correction of a message that exists.

**Depends on:** 71, 73, 76; 55 where there is laundry

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, who looks for the message that comes while everybody sleeps, and for every word that tells a stranger that the home is empty. **Why this level:** One message, but it must not come while everybody sleeps, and no word of it may tell a stranger that the home is empty

**Is it worth it?** Step 1: yes, in every home with window contacts; it is built. Step 2: yes, but it is only as good as what the home measures. In a home without window contacts and without measuring plugs it can name little more than a guess, and a window opened shortly before leaving is not yet guessed then. If neither contacts nor plugs are planned, step 2 can wait for them.

**Waits for:** step 2 for work packages 71 (a module of its own and `recipients`), 73 (the messages' language) and 76 (`sensor.cave_open_windows`), all merged. It reads the laundry (55) where a home has it.

**Goal.** When everybody has left, one message says what is still open or on. If nothing is, there is no message.

**Background, read in the code and the concept**

- **A message at leaving exists already** (W6 in concept section 5.10): once the home is away it names the rooms whose *contact* says open. It comes after the away delay (30 minutes by default) and only while W5 lets reminders through. It names no guess (W18) and no machine.
- **Until step 1 that message told the lock screen that the home is empty:** "Nobody is home, and a window is open: …" The camera's message avoids exactly this (C5 in concept section 20.3).
- **How leaving is seen.** The router's integration asks every 30 seconds and keeps a phone "home" for 180 seconds after it was last seen (`SCAN_INTERVAL` in `fritz/const.py`, `DEFAULT_CONSIDER_HOME` in `device_tracker/const.py`, Home Assistant 2026.12.2). How long the router itself lists a phone that has gone is not known here. A phone that sleeps can drop out for minutes; that is what the away delay is for. An unavailable tracker keeps its last reading for 30 minutes and then counts as home (section 5.4).
- **What settles itself or is told already:** the lamps go off (B3), the cooling ends (C7), the garage door reports a door that stays open (G8), the laundry reports a machine that is done or stopped (L4, L6).

## Step 1 (built): the message at leaving no longer says that nobody is home

**Deliverable.** W6's text in `custom_components/cave_heating/texts.py` and wherever it is quoted (W8 in the concept, the README, `docs/messages.md`, `docs/dashboard-and-notifications.md`, the tests). Nothing else about W6 changes. The same change made the messages neutral that quoted the home mode or the heating's reason.

| Before | After |
|---|---|
| Nobody is home, and a window is open: {rooms}. | A window is still open: {rooms}. |
| Niemand ist zu Hause und ein Fenster ist offen: {rooms}. | Ein Fenster ist noch offen: {rooms}. |

**Acceptance.** A test goes through every text of every message table in both languages and fails on one that says that nobody is home, away or out (a short list of phrases, with exceptions named one by one, each with its reason). It fails with the old text put back. One exception is known: the message at a holiday's warm-up (H7) names the holiday's end. Its wording is the owner's decision of 11 December 2026 and stays unless the owner changes it (question 8).

**Size:** a few lines and one test.

## Step 2: the note

**Deliverables**

- **A pure module** `leaving.py` and its feature in the controller's list.
- **The configuration,** an optional block `leaving_note:` in `heating.yaml` (below), and the validator's rules.
- **The entity** `switch.cave_leaving_note`, on at first. Attribute `last`, not recorded: `sent`, `nothing`, `came_back`, `switched_off` or `failed`. The diagnostics leave it out, as they do for the airing reminder.
- **The dashboard:** the switch on "More" beside the other reminders'. Nothing on the start view, nothing on the wall.
- **The documents:** concept sections 5.1 and 5.2 (contracts), 5.10 (W3, W6, W18: what changes while the block exists), 6 and a new subsection at the end of 5; section 23, where the TV's file refuses an entity of `heating.yaml` (J8); the README, the page of all messages, `docs/dashboard-and-notifications.md` with the phones' settings of J12.

**Configuration**

| Key of `leaving_note` | Meaning |
|---|---|
| `after` | `"00:10:00"`, or `away_delay` where that is shorter; from 10 seconds (for the demo) to `away_delay`: how long all phones have been gone before the note (J1). |
| `only_when_cold` | `false`. `true`: windows only while W5 lets reminders through, as W6 does today. W5's limit is `colder_than` of the window reminder, or its default of 15 °C in a home without that block. |
| `machines` | `true`: name machines that are running (J7). |
| `also` | None by default, at most 10: things that count as left on while their state is `on`, each with `entity` (`switch`, `binary_sensor`, `input_boolean` or `media_player`) and `name` (up to 40 characters). For example the TV. |
| `recipients` | As the airing reminder's: notify actions that each get the note; without it, the phone of the helper. |

`leaving_note: {}` takes every default. The block needs `presence`; the validator says so. Refused: any other key, an entity of the system's own (`cave_...`), one named twice, and an `after` longer than `away_delay`.

**Rules: when**

- **J1 Left.** The home is left when every `presence` entity has said "not home" for `after`, without a break and by the rules of section 5.4 (an unavailable one counts as home once its grace time is over). The time runs from the moment the trackers change, so the note comes about 13 minutes after the last phone was seen, plus what the router needs.
- **J2 At night only the away delay counts.** From 22:00 to 06:00 the longer time, `away_delay`, is used in place of `after`: then phones sleep beside their owners. A departure that begins at 21:55 is judged by the hour at which `after` ends.
- **J3 "Leaving now" is certain.** When the home mode changes to `away` from `auto` or `off`, the note is judged at once (J8 has the one exception). Whoever pressed the button is still at the door, so this is when the note helps most. The phones' departure afterwards gives no second one.
- **J4 Once per departure.** What is open or on is looked at one time, at that moment. Nothing found: no message, and the departure is over for this package. The next departure counts only after somebody was home for 10 minutes without a break, or after the home mode was taken back from `away`. After "Leaving now" these 10 minutes count only from a return, not from phones that have not left yet. So a phone that drops out again and again gives one note, not five.
- **J5 A holiday holds nothing back.** Leaving for a holiday is when the note matters most, and the holiday may already have begun (H2). The beginning or end of a holiday is no departure: nobody leaves an empty home.

**Rules: what**

- **J6 Windows.** One source decides for each room, as in `sensor.cave_open_windows`.
  - A contact that says open: "Window open". A contact that fell silent while it was open: "Maybe open"; this one case is not in the sensor, which lists no room whose contacts are all silent, and comes from the reminder's opening (W2).
  - A guess or a thermostat's detection: "Maybe open", never more. That is the word B14 uses on the dashboard, and it claims less than "probably": a door or another room's window gives the same readings.
  - A guess is named only while W5 lets it through, because it is weak in mild weather. Of rooms that share their air (W16a) only the one is named whose notice was sent.
  - A contact counts in every weather, unless `only_when_cold` is `true`: a window open in an empty home is not only a question of heat. It counts also in a room that is switched off, one with `window_reminder: false` excepted.
- **J7 Machines.** One whose `sensor.cave_laundry_<id>` is `running`, by its name. Not one that is done or stopped: the laundry has told that. The entities are found through the registry (integration `cave_laundry`), so nothing has to be named twice.
- **J8 What else is on:** the entries of `also`. For the TV only the name is said, never what is playing; F5 gets this one exception, and `tools/tv.py` lets its `tv` entity be named here and nowhere else in `heating.yaml`. Lamps do not belong here: B3 switches them off, and those it leaves on are meant to stay on. "Everything off" and the end of the music at leaving switch the TV off by themselves. So if an entry of `also` is `on` at "Leaving now", the whole note waits 30 seconds; windows, machines and `also` are all read then, and it stays one message. If none is `on`, the note goes out at once (J3). If the home mode is taken back from `away` within the 30 seconds, there is no note.
- **J9 No matter twice.** While the block exists,
  - W6 sends nothing, whatever `on_leaving` says; the note takes its place, also with the note's switch off;
  - for a room the note named, the next reminder of W3 is due at the earliest `repeat_every` after the note. It still counts as before, so the last one still says that it is the last;
  - without `recipients`, a room whose reminder or notice reached the same phone in the last 15 minutes is left out. With `recipients` it is named, because the other phone never got the reminder (W3 and W16 go to the helper's phone).

  A room whose reminders were stopped with the button (W12) is named: this is the last chance.
- **J10 What it never says.** Not that all windows are closed, not that all is well, not that something was not reachable. No message means "nothing known", and the guide says so. The stove, an iron and a tap are not known to the system unless a plug in `also` tells.

**Rules: the message**

- **J11 To whom.** To all `recipients`, the same text. The system could work out whose phone left last, but not whose phone belongs to which notify action, and the last to leave may be driving. The TV does not show it (F14).
- **J12 The lock screen.** The text never says that nobody is home, that somebody left or since when. Title and wording say only what is open or on. That is not enough for somebody who knows this system: the note comes only at leaving. So the guide also says how to hide the text on a locked phone, with the steps for both systems:
  - Android: the app's notifications follow the phone's setting for sensitive content, because their `visibility` is `private` unless set otherwise ([Companion app, basic notifications](https://companion.home-assistant.io/docs/notifications/notifications-basic/));
  - iPhone: Settings, Notifications, Show Previews, "When Unlocked" ([Apple's guide](https://support.apple.com/guide/iphone/change-notification-settings-iph7c3d96bab/ios)).

  Not chosen: `visibility: secret`, which hides the note from the lock screen altogether, so that it would be seen too late, and which the iPhone does not have.
- **J13 The text,** by the table below; a part without an entry is left out, at most five names a part and then the number of the others. Id and tag `cave_heating_leaving`, the button "Open dashboard" to the start view, `tv` not set.
- **J14 Somebody returns.** Home before the time is over: no note. Home afterwards, or the home mode taken back from `away`: the note is removed from the interface and from each phone (`script.cave_notify_clear` with `notify_service`). After "Leaving now" the phones are still home for a while; only a change from "all gone" to "home" counts as a return. The note is also removed once nothing it names holds any more, and after 12 hours. It is never sent again or extended.
- **J15 A restart repeats nothing.** The state file keeps the departure's start, whether it was judged, what the note named and the switch. The departure is marked as judged before the message is sent. If Home Assistant was stopped when the note was due, it is judged after the start, but only within an hour of the departure's start. A home that was already empty at the first start is no departure.
- **J16 It only tells.** It switches nothing, and no rule reads it.

| Part | English | German |
|---|---|---|
| Title | Open or on | Offen oder an |
| Contact | Window open: Room A. | Fenster offen: Zimmer A. |
| Guess, detection | Maybe open: Room B. | Vielleicht offen: Zimmer B. |
| Machine | Still running: Dryer. | Läuft noch: Trockner. |
| `also` | On: TV. | An: Fernseher. |
| More than five | and 2 more | und 2 weitere |
| The guide on J10 | No message does not mean that everything is closed. | Keine Nachricht heißt nicht, dass alles zu ist. Sieh im Zweifel auf dem Dashboard nach. |

**Acceptance**

- `after` just short of, at and past its end; a phone back for one minute in between; two phones of which one stays; a tracker unavailable for 29 and for 31 minutes.
- A simulated night with all phones dropping out for 25 minutes three times and a window open by its contact: no note. The same by day with 12 minutes: one note, and none for the second and third time within 10 minutes of being home.
- "Leaving now" with the phones still home: one note at once, or after 30 seconds with an entry of `also` on, not removed by the phones that are still there, none when they go, 15 minutes later neither; removed at the return. A TV in `also` that goes off within 30 seconds is not named, one that stays on is.
- Each source of a window gives its word, in both languages. No text says "open" of a room without a contact that says or last said so. A guess at 16 °C outside is not named, a contact is, and with `only_when_cold` neither.
- Each combination of parts, and nothing at all: no message. Six rooms.
- With a contact open for 25 minutes and the reminder due in the same minute: one message, the next reminder `repeat_every` later. W6 is silent with the block and works as before without it.
- A machine that is `idle`, `running`, `done`, `stopped`, unavailable; no laundry at all.
- A departure into a running holiday gives the note; a holiday that begins in an empty home does not.
- A restart before, at and after the moment, and one of two hours: never two notes, none about an old departure. A clock set back and the days of the clock change.
- Step 1's test covers these texts too. The text, title, id and button hold no time and no word about presence.
- Two recipients, one of which fails: the other gets the note, and both are cleared.
- A home without the block has no entity and unchanged golden files. `make check`, the pipeline and the server rehearsal are green.

**The owner's checklist** (results stay private): one departure with a window open on purpose, and how long after the door the note came; the locked phones looked at.

**Risks**

- **A false alarm at home.** A phone asleep by day for more than 13 minutes gives a note while somebody is home. It costs a glance and is true all the same, since it claims nothing about who is home. A longer `after` makes it rarer.
- **Too late to turn back.** Without "Leaving now" nobody is at the door any more. What can still be done is to go back or to ask a neighbour. A shorter `after` helps little, because the router's part of the delay stays.
- **Somebody at home without a listed phone** (a visitor, a child): the note comes and the window is open on purpose.
- **Habit.** Whoever leaves with the dryer running every time gets a note every time and stops reading it. That is what `machines: false` is for.

**Paths**
- **Own:** `leaving.py` in `custom_components/cave_heating/` and its tests.
- **Shared:** there `builtin_features.py`, `runtime.py` (the list), `schema.py`, `window_reminder.py` (J9), `switch.py`, `diagnostics.py`, `texts.py`, `translations/` and the README, with their tests; `tools/tv.py` and its test (J8); `tools/render_dashboard.py`, its table of texts and golden files; `docs/concept.md`, `docs/messages.md`, `docs/dashboard-and-notifications.md`, this file.

**Size:** step 2 is about as large as the airing reminder (work package 71): one module of 300 to 450 lines, more tests than code, one pull request.

**Open questions for the owner**

1. How soon: after 10 minutes, or safer and later? *Recommended: 10 minutes by day, the away delay at night, at once with "Leaving now".*
2. To whom? *Recommended: both phones, the same text.*
3. Should a running machine alone be worth a message? *Recommended: yes at first; switch it off if it comes with every load.*
4. An open window in summer too? *Recommended: yes, but only from a contact.*
5. May the note say that the TV is on? *Recommended: yes, only its name, by an entry in `also`.*
6. The lock screen: is the neutral text with the phones' own setting enough? *Recommended: yes. Set both phones so that the text shows only when unlocked.*
7. Answered: step 1 is built.
8. Answered on 24 December 2026: yes. The holiday's message (H7) says "The warm-up has begun." under the title "Heating", with the way to the dashboard and without the end of the holiday; when someone is home already it says "The rooms follow their schedule again."
