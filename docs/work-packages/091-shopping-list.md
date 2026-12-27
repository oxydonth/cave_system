# WP91 — A shared shopping list and the day's appointments

**State:** built. Steps 0 to 2; the appointments are off until `household.yaml` names a calendar.

**Depends on:** 58, 70, 79

**Reads:** 4.2, 4.4, 4.5, 5.11, 6, 10, 11, 21, 23.2

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, with a read of what a visitor at the wall can see and do, and of every place an entry's text can end up. **Why this level:** Home Assistant has the list; what is left is what a visitor at the wall can see and do, and where an entry's text ends up

**Decided by the owner on 27 December 2026:** build the whole package without waiting for the trial of step 0. The plan's recommendations answer the open questions 1 to 4: a local list, visitors may open it from the wall, nothing from a phone's "Share" is put on it. The appointments (step 2) are built off by default, with nothing on the wall until the file says so. The trial and the steps on the phones remain the owner's to do.

**As built, where it differs from the acceptance tests below.** Not in the test suite:

- a real local list with two users (an entry that appears on the other's page, one entry ticked twice);
- hostile names and notes on Home Assistant's own list card;
- the database after ten appointments, which holds no title;
- a calendar server that fails or returns 10 MB, and what a backup and a log hold of the address;
- the list through `cave backup` and `cave restore`, and a list file cut off in the middle.

The reviewer tried the first four by hand on 27 December 2026 in the pinned image without a network, except the backup. Names stayed text, the database and the log held neither a title nor the address, and a calendar of 11 MB took about two seconds. One thing showed: a picture in an entry's note is asked for by the browser, which X4 and the guide now say. The address is in Home Assistant's `.storage`, which a backup copies. Backup and restore of the list, the phones and the VPN belong to the owner's trial. A list file cut off in the middle usually loads as empty, which X7 does not recognise.

**In an existing home,** the first nightly clean-up after the update removes the recorded history of every calendar and to-do list (`cave_history.yaml` purges both domains).

**Is it worth it?** In three parts:

- **The list itself: nothing to build.** Home Assistant has it. The guide (step 0) is enough to try it for some weeks, and it should come first.
- **The list on the dashboards (step 1): worth it if the trial shows that both use the list.** It is small.
- **The appointments (step 2): not worth building now.** Appointments live in the phones' own calendars, which show them better and without the VPN. A calendar inside Home Assistant would be a second one to keep. An external one brings its titles into the home for every user, into the backups and near the wall. The only gain is the wall display. The step is planned below so that the decision can be made with its price known.

**Waits for:** the owner's trial of step 0. Step 1 for work packages 58 (the table of optional files), 70 and 79 (the wall card and the table of texts), all merged.

**Goal.** Two people keep one shopping list, on both phones and on the wall. If wanted later, the wall and the dashboard also say what is on today.

**Background: what Home Assistant gives**

Read in Home Assistant 2026.12.2 and its frontend 20261125.5, and in the documentation, on 23 December 2026.

| Part | What it does | Source |
|---|---|---|
| Local to-do (`local_todo`) | Lists kept on the server, no account; add, change, tick, sort, delete, a due date and a note. One file per list, `.storage/local_todo.<name>.ics` | `local_todo/todo.py`, `__init__.py` |
| Shopping list (`shopping_list`) | The older kind, one list only; no advantage here | `shopping_list/manifest.json` |
| To-do lists in the sidebar | A page with every list, for every user | [To-do list](https://www.home-assistant.io/integrations/todo/) |
| The card `todo-list` | Add, tick, edit, clear; hides done entries on request | [To-do list card](https://www.home-assistant.io/dashboards/todo-list/) |
| Android widget | Shows a list and ticks entries; adding opens the app | [Android widgets](https://companion.home-assistant.io/docs/integrations/android-widgets/) |
| iPhone widget | Shows 2 to 12 open entries, ticks and adds; not on the lock screen; from iOS 17; iOS decides when it refreshes, every 15 minutes at best | [iOS widgets](https://companion.home-assistant.io/docs/integrations/ios-widgets/) |
| Share from another app | Both apps only fire the event `mobile_app.share` with a text or link; nothing puts it on a list by itself | [Sharing](https://companion.home-assistant.io/docs/integrations/sharing/) |
| Local calendar (`local_calendar`) | A calendar on the server, no account | `local_calendar/manifest.json` |
| Remote calendar (`remote_calendar`) | Reads a calendar from an address (`.ics`), read only, once a day | `remote_calendar/coordinator.py`, [Remote calendar](https://www.home-assistant.io/integrations/remote_calendar/) |
| Google Calendar, CalDAV | Need an account's access; ask every 15 minutes | `google/coordinator.py`, `caldav/coordinator.py` |
| The card `calendar` | Month, day, or the next 7 days as a list | [Calendar card](https://www.home-assistant.io/dashboards/calendar/) |

- **No rights per person.** The code of `todo`, `calendar`, `local_todo` and `local_calendar` asks nowhere for an administrator. Whoever has a login here can read, change and empty every list.
- **What is recorded.** The list's state is only the number of open entries; no entry is in an attribute (`todo/entity.py`). But each entry added, renamed or ticked is an action, and the recorder keeps the action with its text, up to 90 days (section 11). A calendar's attributes hold the title, place and times of the current or next appointment, and are recorded; only the description is not (`calendar/entity.py`).
- **Text on the cards.** The list card shows an entry's name as plain text, but its *note* as Markdown. The calendar's cards show title, place and description as plain text. (Read in the built frontend.)
- **What is missing:** the list on the system's own dashboards, a way to it from the wall, the recorder's exceptions and a guide.

**Local list or cloud list.** Recommended: local. It needs no account, no price and no provider that knows what a household buys. Its price is the shop: the phone needs the VPN there ([phone-and-remote.md](../phone-and-remote.md)), and without a connection the list cannot be relied on. Lists such as Bring! or Todoist have apps of their own, with integrations in Home Assistant (`bring`, `todoist`); that way the provider sees the entries, and its login lies in Home Assistant and the backups. The file of step 1 takes any `todo` entity, so the choice can be changed later without a new release.

## Step 0: the guide

**Deliverable.** A guide in `docs/` with, for both phones: create the list (Settings, Devices & services, Local to-do); find it in the sidebar; the widgets; the VPN by itself outside the home, with a test in a shop; "clear completed"; who can see it; what is kept and for how long; the trial's question at its end ("Did both of you use it in the shop?").

**Acceptance.** Each step tried on an Android phone and an iPhone by the owner. The names of buttons are those of the pinned version. The document check is green.

**Size:** one guide of about 100 lines, no code.

## Step 1: the list on the dashboards

**Deliverables**

- **The file** `cave/household.yaml` in the state directory, optional, a row of the table in `ops/cave_ops/integrations.py` without an integration, as the plan's and the TV's. Keys: `version` (`1`), `shopping` (a `todo` entity) and `shopping_on_wall` (`true`). Any other key is refused; an error names the field.
- **The dashboard:** on the start view one tile with the number of open entries, which opens a page of its own, `/cave-heating/shopping`, with Home Assistant's `todo-list` card.
- **The wall card and the neon look:** one chip with the number, which opens the same page.
- **The recorder** leaves out the domains `todo` and `calendar`, in every home; the list in `cave_history.yaml` follows.
- **The documents:** a concept section at its end (the file, the page, the rules), also in the contract lists; sections 4.2, 4.4, 4.5, 6, 10 and 11; the guide.

No integration, no automation, no message and no entity of the system's own.

Decided against: a fixed entity id without a file. Every home would get the tile, and a cloud list or a second name would not fit.

**Rules**

- **X1 The list is Home Assistant's.** The system stores no entry, copies none and sends none.
- **X2 Everybody in the home may do everything:** see, add, tick, delete. Home Assistant has no rights per list, so the guide says: no surprise presents here, and nothing about health.
- **X3 The wall shows a number, no entry.** A visitor who taps it gets the page, and can read and change the list there; that is accepted for a shopping list, and `shopping_on_wall: false` takes the chip away. The wall's closed list of actions (section 10) does not grow: the chip only navigates, under `/cave-heating`.
- **X4 An entry is text.** The system's own cards and templates print the number only. The built-in card shows the entries, and a note there is Markdown; only somebody with a login can write one. Entries that come from outside are not taken: no automation listens to `mobile_app.share`, to a mail or to a message.
- **X5 What stays on the server.** The recorder keeps nothing of the list's state. The text of an added entry stays in the record of its action, up to 90 days, as every action of the home does (F5 says the same of the TV). Leaving out all actions would take the logbook's "who did it" from the whole home; that is not worth it for a shopping list.
- **X6 Backups.** The list is in every backup, the encrypted one outside the home included, and a deleted entry stays in the old ones. A restore brings back the list of that day.
- **X7 Nothing depends on it.** No list, a renamed one or one that cannot be read: the tile and the chip say so, and everything else goes on. The health check does not look at it.
- **X8 No message.** Nobody's phone rings because of an entry.

**Texts**

| English | German |
|---|---|
| Shopping list | Einkaufsliste |
| 5 to buy | 5 offen |
| Nothing to buy | Nichts offen |
| List not reachable. Look under Settings, Devices & services. | Liste nicht erreichbar. Sieh unter Einstellungen, Geräte & Dienste nach. |

**Acceptance**

- The number for no entry, one, five and only ticked ones; the entity `unavailable`, `unknown` and missing; both languages; both dashboards and the neon look in the real browser at phone and tablet size.
- In a real Home Assistant with a local list: an entry added by one user appears on the open page of the other without a reload. Both tick the same entry within a second: it is ticked once, without an error that stays.
- An entry named `<img src=x onerror=…>`, `{{ states('sun.sun') }}` and one of 5,000 characters, and a note with a picture's address: no script runs, no template is rendered, the page stays usable. If the browser asks for the picture, the test records it and the guide says it.
- A test over the wall's configuration and markup finds no entry's text, and section 10's test shows the same closed list of actions as before.
- After ten entries were added and ticked, the database holds no state of the list, and the rows of the actions are the only place with their text.
- The list survives `cave backup` and `cave restore`. A list file cut off in the middle leaves Home Assistant, the heating and the dashboards working.
- A home without the file has unchanged golden files. `apply`, `update`, `restore` and `status` know the file through the table. `make check`, the pipeline and the server rehearsal are green.

**Risks**

- **The list is not reachable in the shop.** Then nobody uses it, however good the tile is. That is why the trial comes first.
- **A power cut while it is saved.** Home Assistant writes the list's file in place (`local_todo/store.py`), so a cut at that moment can leave half a file. Such a list usually loads as empty (state 0, "Nothing to buy"), and the next entry overwrites what was left. The way back is the file from the last backup; the guide says to add nothing and restore it.
- **Somebody empties the list by mistake.** There is no undo but the backup.

**Paths**
- **Own:** `household` in `ops/cave_ops/` and `tools/`, their tests, the guide of step 0.
- **Shared:** `integrations.py`, `paths.py`, `state.py` and the commands `apply` and `demo` in `ops/cave_ops/`; `tools/render_dashboard.py`, its table of texts and golden files; the wall card; `homeassistant/configuration.yaml` and the package `cave_history.yaml` (the recorder); `sim/demo/`; `CLAUDE.md`, `docs/concept.md`, `docs/dashboard-and-notifications.md`, `docs/operations.md`, this file.

**Size:** small, one pull request: a validator of about 100 lines, a view, a tile and a chip, and more tests than that.

## Step 2: the appointments, an option that is off

Not recommended now (above). It is off until `household.yaml` names a calendar.

**Deliverables**

- **Two keys** in `household.yaml`: `calendars`, 1 to 6 `calendar` entities, and `appointments_on_wall`: `none` (default), `time` or `title`.
- **The dashboard:** a page `/cave-heating/appointments` with the `calendar` card as a list of the next 7 days, today first, and a tile on the start view that opens it.
- **The wall:** nothing (`none`), "Next at 15:00" (`time`) or that with the title (`title`), as a chip that opens the page.
- **One generated automation** that asks the calendars anew once an hour from 06:00 to 22:00 (`homeassistant.update_entity`), because a remote calendar is otherwise read once a day and an appointment made this morning would be missing until tomorrow.
- **The guide:** which calendar to choose, and the rules below in plain words.

**Rules**

- **X9 External is a choice, with a price.** A local calendar sends and fetches nothing. For an external one the guide recommends an address (`.ics`) of a calendar made for this purpose, which both people fill and which holds only what may be seen at home:

  | | What leaves the home | What comes in |
  |---|---|---|
  | An address | The secret address and the home's IP address, at each fetch: the provider sees that and when it is read | The whole calendar: titles, places, descriptions, past and future |
  | Google or CalDAV | The same, and an access that may reach more than this calendar | The calendars chosen |

  The address is a password: whoever has it reads the calendar. It lies in Home Assistant's own entry and so in every backup. It is never written into `household.yaml`, a log or the repository.
- **X10 Everybody in the home sees every appointment,** on the page and in Home Assistant's own calendar page. A calendar of work or health does not belong here.
- **X11 The wall shows nothing by itself.** A visitor who reads "Next at 15:00" learns when somebody goes out, so even `time` is a choice. With `none` there is no chip at all. The page can still be opened from the dashboard on that tablet; the guide says so.
- **X12 A title is a stranger's text,** because anybody can send an invitation. The wall card folds it, cuts it at 60 characters and shows it as text, as F4 does for the TV. No own card shows a place, a description or a link. No template and no message gets a title.
- **X13 No calendar of this kind steers the home.** `apply` refuses a calendar that `holiday` in `heating.yaml` names too (H1): otherwise an invitation with the right word in its title would cool the flat down. The files are checked together.
- **X14 The next one only.** A calendar's state knows one appointment, the current or the next, so an all-day one can hide a later one on the wall. The chip therefore never says "nothing today"; it is absent. The page has them all.
- **X15 No reminder.** The phones do that. The bins stay with work package 81, because their calendar names the address.
- **X16 Old news is marked.** If a calendar is unavailable, the tile says "Calendar not reachable", and never "no appointments".

**Texts**

| English | German |
|---|---|
| Appointments | Termine |
| Next at 15:00 | Nächster um 15:00 Uhr |
| Next today, all day | Heute, ganztägig |
| Calendar not reachable. Look under Settings, Devices & services. | Kalender nicht erreichbar. Sieh unter Einstellungen, Geräte & Dienste nach. |

**Acceptance**

- One and two calendars, a timed, an all-day, a running and a cancelled appointment, one over midnight, the days of the clock change, in both languages; `none`, `time` and `title` on the wall.
- With `none` and `time` no title is in the wall's configuration, markup or a request of the page. (Home Assistant sends every entity's state to every logged-in browser, the title among its attributes; the test and the guide name this limit.)
- Titles with markup, a template, a link and 5,000 characters: shown as text and cut on the wall; on the page no script runs.
- After a day with ten appointments the database holds no title and no place. A backup holds the address, and no log at the level of the installation does.
- A calendar named in `holiday` too is refused by its field. A server that gives an error, nothing, or 10 MB: the heating and the dashboards go on.
- The automation asks 17 times a day and not at a start or reload. A home without `calendars` has no automation and unchanged golden files.
- No test and no demo contacts a real calendar. The pipeline and the server rehearsal are green.

**Risks**

- **The secret address leaks** through a backup or a shared screen. It is ended by making a new one at the provider.
- **A very large or hostile calendar** is read by Home Assistant's own library, not by this system; the test above shows what happens and does not repair it.
- **Two truths.** With a local calendar the phones' own calendars do not know the appointments; with an external one a change shows up to an hour late.

**Paths:** step 1's, and the generator's automation with its tests.

**Size:** small to medium, one pull request; the wall's rules and tests are the larger part.

**Open questions for the owner**

1. Try the list with the guide first, and build step 1 only if both use it? *Recommended: yes.*
2. Local, or a cloud list with an app of its own? *Recommended: local, if the VPN on both phones comes on automatically outside the home. If not, a cloud app is the better choice, and nothing needs building.*
3. May visitors open the list from the wall? *Recommended: yes.*
4. Should "Share" on the phone put a text on the list? *Recommended: no. It would need an automation that takes any text, and typing the entry is as quick.*
5. Are the appointments wanted on the wall at all? *Recommended: not now.*
6. If yes: whose calendar, and may its provider see when the home reads it? *Recommended: a shared calendar of its own, by its address, with nothing on the wall but the time.*
