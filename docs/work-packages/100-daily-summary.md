# WP100 — One daily summary

**State:** built. Planned on 24 December 2026, revised the same day after a review. Step 3 was first marked for later; the owner has since asked for it.

**Depends on:** 73, 93, 94, 97; `cave_push` (issue #263)

**Reads:** 4.5, 6, 15.6, 15.9

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, who looks for a message that is lost or late although it matters, and for a home without the setting in which anything changes. **Why this level:** A small list in one place, but it holds messages back: one that matters must never be in it, one whose reason has ended must drop out, and when anything goes wrong it comes at once

**Waits for:** work packages 73 (the messages' language), 93, 94 and 97 (senders of messages that can wait), and `cave_push` (issue #263).

**Goal.** What can wait arrives as one message at a time of day the owner chooses. What is urgent or tied to a moment comes at once, as today. Without the setting everything comes at once.

**Is it worth it?** Yes, with a limit. In a home with every option on, an ordinary week has the weekly summary and perhaps one to three other messages that can wait. So on most days the "one message" is a single one or none, and the gain is the hour: a buzz at any other time means something. It is not worth it in a home that uses two or three of the options. Without step 2 the message that comes most often, the nightly backup's at about 02:30, still comes at night.

**The simpler ways, weighed**

| Way | What it gives | Why not |
|---|---|---|
| **Quiet delivery on the phone:** the same mark on the sender, but the message goes at once without a sound (Android: a channel with `importance: low`; iPhone: `interruption-level: passive`, [Companion app](https://companion.home-assistant.io/docs/notifications/notifications-basic/), read on 24 December 2026) | The smallest: about 30 lines, nothing is held, so nothing can be lost | It keeps the phones quiet but gives neither one message nor a chosen time |
| The iPhone's own scheduled summary ([Apple](https://support.apple.com/guide/iphone/change-notification-settings-iph7c3d96bab/ios), read on 24 December 2026) | No code | It is set per app, so it would hold the urgent messages of the same app too |
| One delivery time shared by the daily messages | A few settings | They still arrive as several messages, and "Low battery", care and the bins' calendar are not daily |
| Each feature collects for itself | No common part | Several messages again, and the same code many times |

**Chosen:** the collector below, the smallest that fulfils the wish as it was said.

**Background, read in the code**

- **One way out.** Every message for a phone goes through `script.cave_notify`, which first creates the notification in Home Assistant and then starts "Cave: send a notification copy" by the event `cave_notify_copy`. Two exceptions: `cave_costs` calls the phone's action itself for all its messages, because the script drops the field for typing a value; and the group message "4 new: ..." starts the event itself.
- **`cave_push` already sees every copy for the phone app.** It knows the action, the tag and the notification's id, and hears when a notification is removed from the interface. It keeps nothing across a restart. An action that does not exist fails at the first attempt and is not repeated.
- **The helper names the phone at the moment of sending,** so a new phone gets every message from then on.
- **Most senders store "told" before they send** (batteries soon, the bins, care, dry air). "Low battery", the pre-heat, the weekly summary and the radiator check save it a little later, so a power cut can bring one of them twice (V4).
- **`cave_bins` and `cave_batteries` never remove their notification.**
- **A `Store` hides a failed write:** it logs the error and returns, and while Home Assistant stops it does not write at once (`helpers/storage.py`, Home Assistant 2026.12.2). `save_json` of `helpers/json.py` raises, and `load_json` of `util/json.py` raises for a file that cannot be read.
- **Notifications in the interface are in memory only.** A restart empties them, and the update at night restarts.
- **The package's settings are helpers** without `initial`: empty means the default, and they survive restarts and updates.
- **Size.** Apple and Google take a push of at most 4,096 bytes ([Apple](https://developer.apple.com/library/archive/documentation/NetworkingInternet/Conceptual/RemoteNotificationsPG/CreatingtheNotificationPayload.html), [Firebase](https://firebase.google.com/docs/cloud-messaging/customize-messages/set-message-type), read on 24 December 2026). What the app adds to it is not known here, so the plan stays well below.

**Decided**

- **The collector lives in `cave_push`,** the one place every sender passes. Rejected: a template sensor in the package (hard to test, and it cannot see whether a push failed); a new integration (a second place that sends).
- **The sender says that a message can wait,** with the optional field `later` of `script.cave_notify`. Rejected: a list of ids in the collector, where a room or machine with an unlucky name could delay an urgent message.
- **The setting is a helper,** not a file: no home needs a new block, validator or `apply`.
- **The text is made of the messages as they are,** never shortened.
- **Pollen comes at once.** It is true for one day and of use in the morning. Holding it needs a latest hour for this one message, which costs more rules than it saves buzzes.

**Every message and its class,** compared with `docs/messages.md` as of 24 December 2026. What is in doubt comes at once. The number is the step.

| Messages | Class | Reason |
|---|---|---|
| Low battery, by a percentage | **waits (1)** | Mostly days or weeks before the end; a device that does go silent is told at once |
| Low battery, by a low flag, or of a device that is charged | at once | How long it lasts is not known, or it is hours |
| "4 new: ..." of the package, also of batteries | at once | Many at once is a fault, not a chore |
| Device unavailable, Heating problem (the costs' problem sensor among them), Window left open, High humidity | at once | Something fails, or an act is asked for now |
| Batteries soon | **waits (1)** | It speaks of weeks |
| Window open, Window may be open, "A window is still open" | at once | A moment |
| Mould risk, and that it is over | at once | A risk; its end takes a warning off the phone that is no longer true |
| Airing | at once | This morning's advice |
| Summer heat, Airing brings damp in | at once | True only now |
| Dry air | **waits (1)** | Dry for days, and nothing to do at this minute |
| Holiday: the warm-up begins | at once | The home begins to heat |
| Heating: the summer mode, the season, a missing outdoor temperature and its return | at once | It tells whether the home heats. In doubt, so not delayed |
| Heating last week | **waits (1)** | It looks back |
| Heating pre-heat: ready, doubtful, ready again, no heat early in the morning | **waits (1)** | The rooms follow their schedules meanwhile |
| Radiator: one room, all rooms slower | **waits (1)** | Found over weeks |
| Radiator: nothing has warmed up, it is warming again | at once | The home is getting cold |
| Server clock changed | at once | Schedules may be wrong now |
| Cooling: everything but care | at once | It cools wrongly or not at all, or does again |
| Care of a machine or the air conditioner | **waits (1)** | Counted over weeks |
| Laundry done, the reminder, stopped, a dryer's short run, a plug over its limit | at once | A moment, or safety |
| Garage door: everything | at once | Safety |
| Bins: tomorrow's; the calendar ends today | at once | This evening |
| Bins: the calendar runs out, entries that fit no bin | **waits (1)** if the first date it names is at least two days away, else at once | An entry for tomorrow would be read on the day itself |
| Weather warnings, pollen, all tests by hand | at once | Safety; a morning's advice; a test wants its answer |
| Costs: readings due, one message for all (where step 3 sends it) | **waits (3)** | Any day will do |
| Costs: a request for one allocator, asked again after "Later" or a refused value | at once | Somebody has just answered |
| Costs: refused, held, the reference-date value | at once | The answer to somebody who has just typed |
| `cave backup` and `cave update`: a plain success (step 2 says exactly which) | **waits (2)** | Good news in the night |
| Everything else of `cave`: failed, any warning or remark, not updated, rolled back, restore, the copy outside | at once | A fault, or somebody is waiting for it |
| The camera, the note at leaving (work package 90) | at once | A moment |

**What stays out altogether:** the alerts of `CAVE_ALERT_URL` and `cave watch`, and the plug's script (work package 99). They exist for the time when Home Assistant is silent, so nothing in Home Assistant may hold them. The TV: a message for it is always one of the moment.

## Step 1: the collector

**Configuration**

| Setting | Meaning |
|---|---|
| `input_text.cave_notify_summary_at`, "Notify: what can wait comes at, HH:MM (empty: at once)" | A time from 06:00 to 21:59, by the helper's pattern; at most 5 characters, so that a saved `unknown` is not taken for a value. Empty at first: off |
| `later`, a field of `script.cave_notify` | `true`: may wait for the next summary. Absent or anything else: at once |

**Rules: what waits**

- **V1 At once unless everything is right.** A message waits only if it carries `later`, the helper holds a valid time, its recipient is the phone app (`notify.mobile_app_...`) and the collector has taken it. In every other case it goes the way it goes today: `cave_push` missing or not ready, any error while taking it, more than 50 waiting for one recipient. A message whose line (V10) is longer than 3,000 bytes does not wait: the push service would refuse it every time, and it would hold up what waits behind it. A message with `tv` or `copy: false` never waits.
- **V2 In the interface nothing changes.** The notification appears in Home Assistant at once, with its full text. Only the copy on the phone waits.
- **V3 Taken means written.** The list is `.storage/cave_push.later` (version 1), written as a whole by `save_json(..., private=True, atomic_writes=True)`, which raises, and not by `Store`. The writes run in the executor, one at a time under a lock, and each writes the list as it is when it begins, so an older list never lands last. If the write fails, the message goes at once. Per message it holds a number of its own, the recipient, title, text, buttons, tag, id and when it came. The recipient is the action the sender named, or "the helper's phone". A message without a tag gets its own when it is taken, so that a second delivery replaces the first. Every change of the list is written, a removal too.
- **V4 What leaves the list.** "The same recipient" is that of V3, before it is looked up (V9).
  - A message whose notification is removed from the interface, by the system or by a person: dismissing it there counts as having read it, for every phone, as the repeats of `cave_push` have it already. A removal can come before the message is taken, while the queue of copies is slow. So a message with an id that has no notification in the interface is left out when it is taken, and again when the summary is made.
  - One with the tag of a clear for the same recipient. The clear still goes to the phone, where an earlier message of that tag may lie.
  - One with the tag of a newer message for the same recipient, which takes its place, or goes at once if it has no `later`.
  - One with the same id, title and text as a newer one for the same recipient. Different texts under one id both stay: the pre-heat tells of several rooms under one.
  - One that is older than 7 days, with one line in the log that holds only a number. It can come from a restored backup, or from a phone or server that was away as long.

  "Batteries soon" and the bins' two messages are never removed by their senders. A battery changed, or a calendar put in, before the summary is still named in it.
- **V5 After a restart** `cave_push` shows the notifications of the waiting messages in the interface again, silently, while it is set up; one without an id is not shown again. The senders judge and withdraw only once Home Assistant has started, or at its start trigger, so whatever ends the reason finds a notification to remove.

**Rules: when**

- **V6 In the chosen minute** of each day, by the clock, or the first minute after it in which the helper can be read (V7), and only once Home Assistant has started. If it has not, or does not run, in that minute, what waits goes at the next day's. So after an outage in the night it comes at the usual time, not in the night, and after one over the chosen minute a day later. Nothing is lost by that within the 7 days of V4. No clock change touches these hours.
- **V7 The setting changed.** Another time holds from the next minute. Emptied, or empty once Home Assistant has started: each waiting message is given back. A helper that is `unavailable` or absent (the package is being reloaded) is not empty: what waits stays, and the next minute looks again. The same holds for the helper that names the phone (V9).
- **V8 Given back** means: `cave_push` fires the event of the copy again, without `later`, and takes the message from the list. It then goes the way every message goes today, singly.
- **V9 The recipients are looked up first, when the summary is made;** then everything for the same action becomes one message, in the order it came. So a phone that the helper names and a file names too gets one summary, not two that replace each other. "The helper's phone" is the one the helper names then, so a new phone gets what was meant for the old one. If the helper names no phone app any more, its messages are given back. If a phone's action does not exist, its messages stay in the list, with one line a day in the log, and the attempt has failed (V13).

**Rules: the message**

- **V10 One message for each action.** Two people get what was meant for each.
  - **One waiting message is sent as it is,** with its own title, text, buttons and tag, so "Done" and its later removal work as today.
  - **Two or more** become one message with the title of the table below and the tag `cave_push_summary`, each a line "title: text", in the order they came, in the words they came with. Its one button is "Open dashboard", to the start view, on which low batteries, a due care and the ways to every other page are. "Done" beside other lines would not say what is done; care is then marked done on the dashboard.
  - Nothing waiting: nothing is sent.
- **V11 Its length** is at most 3,000 bytes of UTF-8 text. Lines are added while they fit; the rest stays in the list for the next day, and a last line, not counted in the 3,000, says how many. Nothing is cut.
- **V12 It carries its date,** since the phone may show it until tomorrow. A new summary replaces the old one; a single message does not. It is not changed when one of its lines ends: an iPhone would sound again.
- **V13 Forgotten only when it has arrived, as far as can be seen.** One minute after the call has returned, if neither an error nor a rate limit was heard, exactly the messages that were in it are taken from the list, by their numbers. One that came meanwhile stays for the next summary, also one that took an older one's place by its tag. The minute, failures and retries are counted for each action.
  - While an attempt's minute runs, no other attempt begins for that action and its messages are not given back. Afterwards what arrived is removed, and only the rest follows a setting that was changed meanwhile.
  - Only an attempt of a summary counts a warning of the app's integration, the rate limit, as a failure. For every other push nothing changes: a rate limit is not repeated.
  - After a failed attempt the list stays, and a summary of what waits then is tried again each hour until 21:59, afterwards at the next day's chosen minute. The repeats of `cave_push` after 1, 5, 15 and 30 minutes do not apply to it.
  - A restart forgets the minute and the hourly try: what is still in the list goes at the next day's chosen minute, which can send a summary a second time.
  - The minute is for a push over the local connection, which falls back to the push service after 10 seconds and gives that up after 10 more.
- **V14 If the list cannot be written,** after a summary or after any other change but a taking (V3), a removal too, the log says so once. The change holds in memory, and until a write succeeds, tried again each hour, nothing more is taken and everything comes at once (V1). A restart in that time can bring back what had left the list: a summary is sent again, or a message whose reason had ended is in the next one.
- **V15 If the summary's text cannot be made,** each of its messages is given back.
- **V16 No nagging.** What was in a summary is not in the next one. It comes again only when its sender would send it again.
- **V17 Nothing new is told.** The log names no title, text or phone. The collector calls no service but the phone app's notify action, through the one place `cave_push` has for it.

**Which "Low battery" waits.** The package marks an entry of a `sensor` (a percentage). It does not mark one of a `binary_sensor`, nor one of a device that is charged: the phone app's, one with a vacuum or lawn mower entity, or one with a binary sensor of the class `battery_charging` or `plug`.

**Texts** (a new `texts.py` in `cave_push`, with the copy of `language.py`)

| | English | German |
|---|---|---|
| Title | Daily summary, 2030-01-07 | Tagesübersicht, 07.01.2030 |
| Line | Low battery: Hall contact is at 12 % | Batterie schwach: Kontakt Flur: nur noch 12 % |
| The rest (V11) | and 3 more to come | und 3 weitere folgen |
| Button | Open dashboard | Dashboard öffnen |
| Helper | Notify: what can wait comes at, HH:MM (empty: at once) | (the helpers have English names) |

**Security and privacy.** A locked phone shows the lines that it shows today one by one; none says that nobody is home, and the test of work package 90 covers the new texts. The summary comes at a fixed time whether somebody is home or not, so it tells nothing about that. The list is in the backups like the other stores. No new port, login, address or right.

**How it fails, and what is seen**

- `cave_push` does not start, or the disk takes nothing: every message comes at once.
- The internet or the push service is down at the chosen time: the summary is tried again hourly that day, then at the chosen minute of the next (V13).
- A message is too long for a push: it comes at once and fails by itself, as today.
- The phone was replaced: V9. A recipient named in a file that no longer exists keeps its messages for 7 days.
- A damaged list is set aside under another name with a line in the log, and an empty one begins.
- An older release after a rollback does not know the list. What waited stays in the file and comes after the next upgrade, if it is not older than 7 days.
- **What can be lost is the copy on the phone of a message that was allowed to wait:** after 7 days without a summary, by a damaged list, or by a push that failed without a word (as today). That is why the class table decides more than the code does.

**The guide** (`docs/dashboard-and-notifications.md`) says what waits and what does not, and recommends **08:30**: care, the radiator check and the weekly summary are judged at 08:00, so 08:00 itself would make them wait a day. A message with a later time of its own (the batteries' `time`, 10:00 unless changed) comes the next morning.

**Acceptance** (each a test that can fail; the real `mobile_app` with a played push service, as in `tests/packages/test_push_repeat.py`)

- **Without the setting,** and with one that is `unknown`: for every sender with `later`, the calls to the phone are the same as before, byte for byte, and no list is written. The golden files are unchanged.
- **V1, V3:** each reason to send at once, one test each; an error thrown while taking the message; a write that fails while taking it; a removal while a write is held (it is not back after a restart); the 51st message; a line of 3,000 bytes, which waits, and one of 3,001, which comes at once; another notify action; a call with `tv` and `later`. A list that is no JSON, and one of another shape: set aside, and `cave_push` still sends and repeats.
- **The class table is closed:** a test lists the places that set `later`, as `tests/docs/test_tv_callers.py` does for `tv`, and none of them sets `tv`. No text of a waiting message says today or tomorrow. "Low battery" of a percentage, a flag, a vacuum and a device with a charging sensor. The bins' two messages with a first date tomorrow and in two days.
- **V4:** a low battery that is replaced, "Done" pressed, "Dry air" cleared, a notification dismissed: each before the summary, not in it, and not back after a restart. A notification removed while the copy still queued. Two recipients of one message with one tag: both get it. A clear that empties the list still reaches the phone. A newer "Batteries soon" takes the older one's place; two pre-heat messages of two rooms in one minute are both in it; the same low battery told twice is there once. A list from three weeks ago: nothing is sent or shown.
- **V5, V6:** a restart before, in and after the chosen minute; the server off from 08:00 to 09:00, and from 22:00 to 02:00; a reason that ended while it was off, withdrawn at the first check after the start; a message without an id; a start that ends within the chosen minute, before and after it; the clock set back and forward by a day; both days of the clock change.
- **V7 to V9:** the time moved and emptied while two wait; the helper changed to another phone, to another kind of action and to nothing while two wait; both helpers `unavailable` and absent for a minute while two wait: nothing is given back or lost; the helper and a named recipient that are the same phone: one summary with the messages of both; an action that is missing at the chosen time and back ten minutes later (sent an hour after the attempt), and one that stays missing for two days: two lines in the log.
- **V10, V11:** none, one and two messages; one keeps its buttons, tag and removal; two phones with different lists, one of which fails; 40 long messages with umlauts: every one arrives once over the next days, none above 3,000 bytes without its last line; a line of 3,000 bytes with two messages behind it goes out and holds up neither.
- **V12, V13:** the date in both languages; the second summary replaces the first; a message taken while the push service holds its answer is in the next summary, and so is one taken within the minute with the tag of one just sent; the helper emptied, and the time moved by one minute, within the minute: nothing is sent twice; the service down for three hours: one summary, with what came meanwhile; a local push that fails after 10 seconds; a rate limit: the summary is tried again an hour later, an ordinary message is not repeated, as before; a stop in the minute after sending: sent again once, at the next day's chosen minute; a restart after a failed attempt: sent at the next day's.
- **V14, V15:** a write that fails after sending, and one that fails after a removal: no second summary and no removed message while Home Assistant runs, new messages come at once, and wait again after a write that succeeds; an error in the text: every message comes singly, once.
- **V16:** a battery still low is not in the next day's summary.
- `cave_push` still calls services in one place and only of `notify` (`tests/cave_laundry/test_never_switches.py`, widened to every file of it). `make check`, the pipeline and the server rehearsal are green.

**Paths**
- **Own:** `later.py` (when, what is left, the text; without Home Assistant), `texts.py` and `language.py` in `custom_components/cave_push/`; `test_daily_summary.py` in `tests/packages/` and a test of the pure module.
- **Shared:** `custom_components/cave_push/__init__.py` and `services.yaml`; `homeassistant/packages/cave_notifications.yaml` (the helper, the field, the copy's automation, which also passes on whether the recipient was named, and "Low battery"); the senders, a mark each: `cave_batteries`, `cave_bins`, `cave_cooling`, `cave_laundry`, and in `cave_heating` `runtime.py`, `builtin_features.py` and `room_features.py`, with their tests; `tests/docs/test_messages.py`, `tests/docs/test_tv_callers.py` or a neighbour of it, `tests/cave_heating/test_language.py`; `docs/concept.md`, `docs/messages.md`, `docs/dashboard-and-notifications.md`, this file.

**Contracts:** concept section 4.5 (the script's field `later`, the helper), and section 6 (the field, the class table in short, V1 to V17); the implementer changes them in the same pull request.

**Size:** about 300 lines in `cave_push`, 60 at the senders, two to three times as much in tests.

## Step 2: the night's good news

`cave` passes `later: true` with two results only:

- **a backup** whose message holds nothing but `backup.written` and, if they are there, `backup.pruned`, `backup.copied` and `backup.same_directory`. Every other key brings a warning or a remark and comes at once. The command's own choice between saying and warning is not enough: a copy on the server's own disk (`backup.same_disk`) and space that was not freed (`backup.room_held`) are warnings only in the text;
- **an update** that ended as `installed`, with neither `update.note` nor `update.record_unwritten` in its message. The second is the sign of a full disk.

Every other call of `notify` in `ops/` stays as it is, and so do the journal and `CAVE_ALERT_URL`. A Home Assistant without the field ignores it. The messages have no id, so they are not shown again after a restart (V5) and nothing withdraws them.

It means a line every morning, since the backup runs every night (question 2).

**Acceptance:** one case per text key that a backup's message can hold and per outcome of `cave update`, with whether it carries `later`, and a test that fails when a new key is in no list; on Python 3.11. The server rehearsal is green.

**Paths:** `ops/cave_ops/notify.py`, `commands/backup.py` and `commands/update.py`, `tests/ops/`, concept section 4.5, `ops/README.md`, `docs/operations.md`. **Size:** about 40 lines and the tests.

## Step 3: the readings

Today each allocator sends a message of its own, with a field for its value. In a home whose helper holds a time **and** where `notify_target()` names a phone, the monthly reminder would be one message instead, through the script with `later: true`, under the id `cave_costs_readings_due` and with the button "Enter the value" to the costs view, whose form takes them all. Everywhere else, with `readings.by: dashboard` or another notify action, nothing changes. It names no allocator, so it stays true while some are entered; the notification in the interface lists them under the same id. Once every reading is in, that notification is removed, and with it the message that still waits, and the one on the phone by its tag. What follows a value typed on the phone stays as it is, and so does "Later" of an older message: it asks again for its one allocator, at once. The field for typing in the notification is what is lost.

**As built.** While the one message is out, nothing else removes its notification: emptying the helper gives a waiting message back instead of losing it. It counts as answered once every allocator has a reading since the reminder day of its month, also one entered early in the next month. A new month's request retires an older one that is still open. Moving the reminder day in `costs.yaml` to a later one while a request is out keeps it open: readings before the new day no longer count for it. A message that the script could not take is tried at the next check.

| English | German |
|---|---|
| The allocators' readings are due. Enter them on the costs view. | Die Heizkostenverteiler sind abzulesen. Gib die Werte in der Kostenansicht ein. |

**Acceptance:** one, five and no radiator due; all entered before the summary; the helper set and emptied within the month: no second request; "Later" of an old message still works; `readings.by: dashboard`, another notify action, and a home without the helper's time: as today.

**Paths:** `custom_components/cave_costs/runtime.py`, `texts.py`, its tests (`tests/packages/test_readings_due.py`), `tests/docs/test_later_callers.py` and `test_tv_callers.py`, concept sections 15.3 and 15.6 (K11), `docs/costs.md`, `docs/messages.md`, `docs/dashboard-and-notifications.md`. **Size:** about 60 lines and the tests.

**Risks**

- **A message in the wrong class.** The table is the owner's to correct; a doubtful one is at once.
- **A charged device that does not say so** (a tablet with nothing but a percentage) waits although 20 % is hours. The label "Cave ignore" takes such a device out of "Low battery" altogether.
- **A summary every day is no longer read.** That is why V16 repeats nothing.

**Not part of it:** a summary at two times, one per person, a list of what waits on the dashboard (the interface's notifications are that list), "nothing to report", quiet hours for urgent messages, other notify actions than the phone app's.

**Open questions for the owner** (the builder takes the recommendations)

1. Is the class table right? Two are close: "Low battery" by a percentage waits, and the heating's own messages (season, summer mode) come at once, also at midnight. *Recommended: as in the table.*
2. The successful backup: a line every morning, or silence and only failures? *Recommended: the line, as it is told today. Silence would take away the daily sign that the backup ran.*
