# WP102 — Extras: what is on and where it is set

**State:** built. Planned on 24 December 2026, revised the same day after a review. One pull request.

**Depends on:** 58, 79, 84

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, who looks for a state that is wrong, for anything on the page that switches, and for any value of the home's files on it. **Why this level:** A page that only shows, but its states have to be true: set up, acting and running are three things. Nothing on it may switch, no value of the home's files may appear, and a new option has to fail a test until it has a row

**Decided by the owner on 24 December 2026:** build the page, as an overview only: what there is, whether it is on, and where it is set. No switches on it.

**Is it worth it?** A little. Without it nobody can see in one place what the system can do and what of it is on: that is spread over the concept and a dozen guides. A home whose owner asks an assistant for such changes can do without it. It has a running price: every later option needs a row in its table, and a test insists on it.

**Waits for:** work packages 58 (the table of optional files), 79 (the table of the dashboard's texts) and 84 (the pattern of a generated dashboard of its own). All are merged.

**Goal.** One page lists every optional feature in one sentence each, says whether it is set up and whether it acts, and names the file, key, helper or variable that sets it.

**Background, read in the code**

- **The generator knows the state.** `tools/render_dashboard.py` gets the applied copy of `heating.yaml` and of every other file there is, after each `apply` and each update.
- **A block in `heating.yaml` decides that a feature exists; its switch decides whether it acts.** The pre-heat's switch off still learns and shows, the mould guard's off still warns (concept section 5.2, P10, M9).
- **The window reminder's switch off silences "Window left open" for its rooms too** (W10), and while `leaving_note` exists the reminder's message at leaving is not sent (J9).
- **Administrators only.** Home Assistant leaves a dashboard with `require_admin: true` out of the panels it tells anybody else (`websocket_get_panels`, Home Assistant 2026.12.2). `lovelace/config` still answers any user, and `lovelace/dashboards/list` gives every user the title and address. It hides the page and is no lock, so nothing private may be on it.

## Deliverables

- **The table** `tools/features.py`, without Home Assistant: one row per optional part, with its file and key, what it needs first, its switch, the entity that shows its integration runs and its guide; beside it, for every key set of every validator, every `input_*` helper of the packages and every variable of `ops/cave_ops/envfile.py`, the row it belongs to or why it is no option.
- **The names and sentences** in `tools/dashboard_texts.py`, in both languages.
- **The page** `/cave-extras`, written by the generator as `extras.yaml`, with `require_admin: true` and an entry "Extras" in the sidebar.
- **The places a generated file needs:** its path, its placeholder from `init` and `cave_update`, its checksum in the record of the dashboards.
- **The documents:** concept sections 4.2 and 4.5 (contracts), 6 and 10; `docs/dashboard-and-notifications.md`, `docs/install.md`, `docs/operations.md`, `docs/demo.md`, `sim/README.md`, `custom_components/cave_update/README.md`, "Adding a feature" in `custom_components/cave_heating/README.md`, the part on an optional file in `ops/README.md`.

## Rules

- **FE1 Where the state comes from.** The page is made from the applied copies, so it shows what was last applied, and says so. Whether something runs or acts it reads live, in its templates. It adds no entity, attribute, service or template sensor.
- **FE2 The words.** "Set up" or "Not set up" for the file. Beside them for a switch: "acts", "switched off", "learns only" (pre-heat) or "warns only" (mould protection). "Set up, but not running: see Settings → Repairs" when a switch is neither on nor off, or an integration's entity is missing or only restored: not loaded, or its applied copy refused. A device out of reach is not that. The holiday's switch is not shown: on means a holiday runs.
- **FE3 What to do.** Each row names what it needs first. Where `key: {}` is enough and nothing is missing, it shows that one line; a key that is there without a value is named. No other lines and no placeholders.
- **FE4 It only shows.** Markdown cards only. No action but one, which opens "More" of the heating dashboard, where the switches are. No card feature and no link in a text.
- **FE5 Rooms.** The pre-heat and the mould guard name the rooms that take part and those that do not, with the reason, and say when none can. No other row says "nothing to do". A per-room option names the rooms that have it.
- **FE6 What it never shows.** No value of a file, of a helper or of `.env`. Room names are the only words of the home on it.
- **FE7 Persons.** Rows about persons (who gets a message, the pollen forecast, what is in a parcel) carry the name, the sentence, the place and the guide, never a state. Homes that differ only in `recipients`, `details_for` or `pollen` give the same bytes.
- **FE8 Classes.** Options of an absent file are not listed. Set in Home Assistant (the helpers for messages to the phone and for the daily summary): set up or not, never the value. Set on the server or a device (`.env`, the plug, Bluetooth): no state, and the page says it cannot see it.
- **FE9 It cannot drift.** A test compares the table with every `*_KEYS` set and config class of the validators, every `input_*` helper and every variable of `.env`; a made-up one of each fails it.
- **FE10 No date on the page.** The same files give the same bytes.
- **FE11 Its own errors stay its own.** The generator makes the page after every other file, in its own `try`. On any error the page says that it could not be made, one line goes to standard error without the error's words, and everything else is written.

**What changes in a home at the update.** No feature is switched on, and there is no new entity, automation or message. The other generated files stay byte for byte the same. New in every home: `dashboards/extras.yaml` and one entry in the sidebar of administrators, which each of them can hide.

**How it fails.** The page is older than the files: it says so. The generator fails for another dashboard: as before, nothing is written. An update from a release without the page: the placeholder until the new generator has run. After going back the entry is gone and the file lies unused.

## Acceptance

- A walk over `extras.yaml` of every test home finds no action but `none` and `navigate`, no feature, no entity card and no link.
- In a real Home Assistant: a switch on, off, missing and only restored; an integration not loaded; a device out of reach; a helper empty and set; each in its own words, never the helper's value.
- For every block where the line is shown: `heating.yaml` with what it needs and the line is accepted by the real validator, and refused without any one of its needs.
- A made-up key, key set, helper and variable each fail FE9's test.
- Homes whose entities and texts are marked words: none is on the page. Homes that differ only in what is about persons: the same bytes.
- A forced error, and a page that cannot be written, leave every other file as it would be.
- A mould guard without a room that can; a room left out; a pre-heat room without a schedule; `mould:` without a value; room names with markup, a template, quotes and a backtick.
- Golden files in both languages; every existing golden file unchanged.
- An update from the release before and a recovery: the page or the placeholder; a second run writes nothing.
- `make check`, the pipeline and the server rehearsal are green.

**The owner's checklist** (results stay private): compare the page with the files; look at the sidebar of an account that is no administrator's; look at it on a phone.

**Not part of it:**
- Switching from the page, writing a file, running a command, an editor, thresholds, a history.
- A second step, `starts_on: false` for the airing reminder, the summer hints and "Dry air", so that they can be added silent and chosen by their switches later. Not planned; a plan of its own if the owner asks.

**Paths**
- **Own:** `tools/features.py`, its tests and golden files in `tests/tools/`.
- **Shared:** `tools/render_dashboard.py`, `tools/dashboard_texts.py`; `homeassistant/configuration.yaml`; `custom_components/cave_update/__init__.py`; in `ops/cave_ops/` `paths.py`, `dashboard.py`, `state.py`, `commands/_update_dashboard.py`, `commands/init.py`, `commands/demo.py`, with their tests; `tests/e2e/test_dashboard_browser.py`; the documents above and this file.
- **Beside other packages:** whoever adds a key, a helper or a variable after this package adds its row and its two sentences here.
