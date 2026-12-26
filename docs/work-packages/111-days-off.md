# WP111 — Public holidays and days off

**State:** built on 26 December 2026. One pull request. Not yet seen on real thermostats.

**Depends on:** 38, 42, 57, 102, 107

**Reads:** 5.1, 5.2, 5.3, 5.4, 5.9, 5.11, 5.13, 5.16, 5.19, 6, 10, 14.3, 15.7; it changes 5.1 to 5.4, 5.9 and 6, and adds 5.20

**Implementer:** Opus 5.6, medium. **Reviewer:** Opus 5.6, medium, who looks for a room that is cold or warm on the wrong day, an error of one day at midnight, an override or a pre-heat that still believes the weekday, a switch that holds for longer than its day, and anything that changes in a home without the block. **Why this level:** Everything that reads a room's schedule gets another answer on such a day

**Goal.** A room's schedule helper knows weekdays only, so on a public holiday from Monday to Friday the heating starts as for work. On such a day the rooms follow the Sunday of their own schedule. "Day off tomorrow" does the same for one day of leave at home.

**The owner's wish of 26 December 2026.** The decisions below are the plan's.

## Decisions (with what was rejected)

**Where the public holidays come from.** A calendar that the household names under `days_off.public_holidays`, meant for the one of Home Assistant's own Holiday integration: it works offline, comes with the image, and the country and region are chosen in its dialog and stand nowhere in this repository. It is read as the holiday mode reads its calendar.

- Rejected: a Workday `binary_sensor`. It speaks of today only, while the pre-heat needs tomorrow; it is off at weekends too; and in a home with a day of part-time work it is off on that day.
- Rejected: the Python package `holidays` as a dependency of our own, with a country and a region in `heating.yaml`. A second copy of what Home Assistant has, to be kept in step with it.
- Rejected: every calendar with a title filter, as the holiday mode has. A day of leave has its switch; a filter would invite the private calendar, where every birthday lasts all day.
- The Workday integration's own calendar lists the working days, so every working day would become a Sunday. It is not read, and a repair notice says so.

**Which days.** A public holiday counts from Monday to Friday. Saturday stays Saturday: it is no working day for most, and its evening is not a Sunday's. A day switched off by hand counts on every weekday, Saturday too, because somebody chose it. On a Sunday nothing changes.

**What such a day is.** The periods of the helper's Sunday, read with `schedule.get_schedule` as the dashboard's week is.

- A period over midnight stands in the helper as two, one until 24:00 and one from 00:00. It belongs to the evening it began in. So what runs on after midnight into a day off is what the evening before brings, and the Sunday evening's own tail, which stands under Monday, runs on into the day after.
- The tail counts until 04:00 at most. A Sunday that is on from 00:00 to 24:00 beside such a Saturday is on from 04:00 then, and not off for the whole day.
- Rejected: exchanging the two calendar days as they stand. The tail of a Saturday night would heat a room from 00:00 that went to eco at 22:00, and an evening before a day off would be cut at midnight.

**One answer for every reader.** The controller asks one function for a room's schedule. On an ordinary day it hands on the helper's state itself; on a day off, and while the next change lies in or after one, it answers with the state and the `next_event` of the day that counts. Rows 7 and 8, the end of an override, the pre-heat's comfort start and what the pre-heat records all read that.

- Rejected: a schedule helper of our own per room, or rewriting the household's. The first is a second plan to keep, the second loses the weekday when anything goes wrong in between.
- Rejected: a new row of the decision table. The override and the pre-heat would still read the weekday.

**What follows by itself, and what does not change**

| Reader | On a day off |
|---|---|
| Rows 7 and 8, the reasons `comfort` and `eco` | By the Sunday |
| An override | Ends at the next change of the day that counts. A switch pressed while that changes the room from on to off, or back, is a change, as an edit of the helper is |
| The pre-heat (5.9) | Its comfort start is the Sunday's; one that runs for the weekday's ends when the switch moves the start further than `max_lead` away |
| The warm-up after a holiday (5.11) | Unchanged: it heats to comfort whatever the schedule says. Once somebody is home the rooms follow the day that counts |
| Away, guest mode, mould protection, boost | Unchanged, their rows come first or do not read the schedule |
| Insights, radiator check, costs, sensor correction | Unchanged: they read the reason and the warm-ups |
| The dashboard's week | Stays the helper's week; a sentence says which day follows the Sunday |
| Cooling, lamps, bins, laundry, airing reminder, weekly summary | Do not follow. The cooling has schedules of its own (14.3), and the others have nothing that a weekday starts, or a fixed time that suits a day off as well |

**Which rooms.** Every room whose `schedule` is a `schedule` helper, those with `follows_away: false` too. A room with an `input_boolean` or a `binary_sensor`, or without a schedule, has no Sunday and stays as it is. Rejected: a key per room; nobody asked for it, and a room that should be warm on a day off has it in its Sunday.

**What is not known means the ordinary weekday.** A helper that is unavailable or missing means comfort, as on any day (5.4). A week that was never read, a calendar that never answered, a day beyond what was read: the ordinary weekday. What was read before stands while the helper or the calendar does not answer, also across a restart; without that, every restart on a public holiday would heat for work for some seconds and end the overrides. Rejected: guessing a Sunday.

**The switches.** `switch.cave_day_off_tomorrow` and `switch.cave_day_off_today`.

- Both, because "tomorrow" pressed after midnight means the wrong day, and because a morning in bed is decided in the morning. Rejected: one switch that means today until noon.
- What is kept is the date, not "on". At midnight "tomorrow" is off and "today" is on; a midnight later "today" is off. Nothing has to end it, so nothing can forget to, across a restart, a jump of the clock and the days of 23 and 25 hours. A date that is neither yesterday, today nor tomorrow is dropped; yesterday's only gives its evening's tail.
- Switched off again, the day is an ordinary one from then on. A public holiday cannot be switched off; whoever works that day sets the room by hand. The switch does not show a public holiday as on; its attribute says so.

**Messages:** none. The household knows its day off.

**State file.** A part `days_off` of its own: the dates, what was read from the calendar, and the weeks. A file of the release before has no such part and is read as it is. The release before drops the part, and refuses a `heating.yaml` with the key, as for every new key: it is taken out before going back.

**Privacy.** A day off says that somebody is at home by day, and public holidays say in which region. The diagnostics hold neither the dates nor the calendar, only which rooms' weeks were read, and with the block configured they leave out of the pre-heat when a comfort period began, which start is being heated for and which one is held. The log names neither a date nor the calendar.

**Optional, off without the block** `days_off` in `heating.yaml`; `days_off: {}` gives the two switches alone.

## Acceptance

- On a public holiday on a Wednesday a room follows its Sunday, and the days before and after it their own, with a real schedule helper in Home Assistant. "Day off tomorrow" does the same once.
- A public holiday on a Saturday and one on a Sunday change nothing.
- Periods over midnight at both edges, one that begins after midnight, a day on throughout, two days off in a row, and days of 23 and 25 hours.
- An override ends at the Sunday's change and not at the weekday's. The pre-heat starts for the Sunday's comfort start, also the evening before.
- The switches move at midnight and end after the day, also after a restart, a stop over the day and a jump of the clock.
- An unavailable helper, an unread week, a missing, failing or empty calendar: never colder than the ordinary weekday.
- A home without the block has the state file, entities, commands, dashboard and diagnostics it had. A state file of the release before is read; damaged parts are left out.

**Paths:** `custom_components/cave_heating/` (`days_off.py`, `days_off_feature.py`, `runtime.py`, `room_features.py`, `schema.py`, `switch.py`, `diagnostics.py`, `icons.json`, `translations/`, `README.md`), `tools/render_dashboard.py`, `tools/dashboard_texts.py`, `tools/features.py`, their tests and golden files; shared: `docs/concept.md`, `docs/dashboard-and-notifications.md`, `docs/operations.md`, `docs/messages.md` (written by its test), this file.
