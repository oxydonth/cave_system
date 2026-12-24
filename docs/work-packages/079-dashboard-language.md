# WP79 — The dashboard in the household's language

**State:** built (#268, #274, #280). Planned on 22 December 2026 and revised the same day after its review. Three pull requests, one after the other. A builder reads this head and the block of his step.

**Depends on:** 72, 73, 74, 76, 77

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, who reads the German as well. **Why this level:** Every text of the largest file moves into a table without the dashboard showing anything else, then a second language whose change must survive a restore and a server that is not up yet, and a guard that finds a forgotten word in every branch. In three steps

**Goal.** The heating dashboard and the wall dashboard are in the language the household chose for its messages, English or German.

**Who decides which language:**

| What one reads | Its language |
|---|---|
| Every text the system writes into the two dashboards, the wall card and the plan card, and every sentence of an integration that a card prints | The setting `input_select.cave_message_language`, the same for everybody who looks |
| The name of an entity on a tile without a name of its own | Home Assistant's own language, taken anew whenever the entity is set up, so after a restart; or the name the owner gave it |
| What Home Assistant's own cards, graphs and dialogs draw: states, dates, numbers | The profile of the user who looks |
| Names from the home's files (rooms, lamps, machines, cameras, floors) | As the file has them |

**Decided:** the generator writes each dashboard's file in one language, and a change of the setting makes the file anew. View titles, headings and tile names take no template, and Home Assistant renders a template without knowing who looks.

**Order:** 73, 72, 77, 76 and 74 are merged; then step 1 at once; then 80 and 81 add their few texts to the table, as every later package does, in both languages; then steps 2 and 3. (78 does not touch the generator. A package that is merged before step 1 has its texts moved by it.)

**What stays English:** the terminal, the journal, `cave status`, Home Assistant's log, the alerts to `CAVE_ALERT_URL`, the release notes, the documents, entity IDs and addresses, the header comment of the generated files, the generated automations' names, the helpers' names outside the dashboards, the names of the costs' own statistics in the graphs ("... cooling energy"), the unit `units`, and the demo (`cave demo`). The two titles in `homeassistant/configuration.yaml` stay as they are.

**Not part of it:** a third language, a language per user or tablet, the wording of the messages, and any change of what the dashboards show or where.

**Open questions for the owner:** none. He reads the German before steps 2 and 3 are merged, on the page of all messages (`messages.md`), which gets a part made from the table.

## Step 1: one table, still in English

**Waits for:** work packages 72, 73, 74, 76 and 77. It moves every text of the generator, so no other branch changes that file beside it: it is built and merged quickly.

**Goal.** Every text the generator writes comes from one table, as a whole sentence, and a guard finds each one that does not. The dashboards show what they showed.

**Background.** `tools/render_dashboard.py` writes about 60 fixed texts and about 80 text cards, most of them templates that Home Assistant renders. In the templates, sentences are broken by the source's layout (`{#` and `#}` inside a sentence) and put together from scraps (`'by '`, `parcel{{ 's' if n > 1 }}`). Scraps cannot be translated.

**Rules**

- **N1 The table.** `dashboard_texts.py` beside the generator, of the shape of the table of the costs (`texts.py` in `custom_components/cave_costs/`): per key a text per language with named placeholders, `{name}`. `de` may be missing until step 2. `--language` chooses the language; without it the generator writes English, so `ops/` does not change.
- **N2 Whole sentences.** A key is a sentence or a complete label, never a scrap. Singular and plural, and each form of a sentence that depends on a state, are keys of their own.
- **N3 Placeholders.** The table knows one kind. Where the generator fills a text in, it gives either a value known now or an expression that Home Assistant renders later (the time of a state for `{since}`), wrapped in a helper of N6.
- **N4 Escaping is a helper's work.** A text gets into the file as a plain YAML value, as the raw text of a template, or as a string inside a Jinja expression, and each place escapes differently: an apostrophe in a Jinja string is an error of the whole card. A helper of the generator puts it in, never a hand. Whether raw text gets a helper of its own or is written as `{{ "..." }}` like a string is the builder's choice. Owner's names are never run through the texts' placeholders: they go in once, as `_template` does it today, with `json.dumps(markdown_text(name))`.
- **N5 No machine word on a card.** A text card never prints a raw state or attribute word ("running", "unresponsive", "billed", also `unknown` and `unavailable`): each has a word in the table, for now the one shown today, and an unknown one is shown as it comes. The same goes for the laundry card, the banner, the maintenance and battery lists and the calculator. States and attributes themselves do not change.
- **N6 Closed output.** Whatever a template prints that is not a text of the table goes through one of five helpers: a word (N5), a number, a date or time, a name or identifier shown as it is (an owner's name, a device, an entity ID, a carrier, a serial number, a bill's period), or a sentence from an integration's attribute.
  - A helper is a Jinja macro with a fixed name, which the generator puts in front of the templates that use it, as it does today with `_PARCEL_MACROS`. The guard knows it by that name. In this step the helpers write numbers, dates and words exactly as today.
  - **Printed** means: inside `{{ }}`, in the body of a macro, or put into a list or variable that is printed later. Most cards collect lines and print them joined at the end, so the helper stands where the value enters the text. Printing or joining such a variable, or calling such a macro, is then allowed.
- **N7 The guard** is static. It makes dashboards in a third language made up for the tests, parses each template with Jinja's parser, and requires that every raw text and every string in an output position is marked, and every other output is one of N6's helpers. Entity IDs and keys are exempt by pattern; a short list of plain words (`home`, `monday`) and the sort keys inside a row (the batteries, the electricity) by name. So it reaches every branch without a list of states. Fixed texts are checked in the same run.
  - **Its inputs** are all golden ones and some of its own, since no golden file has the holiday's card, the cameras' cards with their pause, the question of "Leaving now" for rooms with `follows_away: false` (three forms), the notice for a `plan.yaml` of version 1, or a home without a room with a thermostat. So: one home with everything, and these variants. A later package that adds a card adds its input.
  - **The mark** begins and ends with a plain sign and holds an apostrophe, a double quote, a backslash, a brace, a percent sign and an umlaut in the middle, where `markdown_text` may escape them. Every template made with it must parse and render: that proves N4 for each text.
  - Over all inputs together, every key is used. A key's languages have the same placeholders.

**The exceptions,** listed in the guard and removed by the later steps: the cards of work packages 74 and 76 that hold both languages already (step 2) and the helper for sentences from attributes (step 3).

The two JavaScript cards are left as they are until step 2.

**The remote's words** ("Button 1, long press") come from `tools/lamps.py` and also name the generated automations. The dashboard takes them from the table; the automations' names stay as they are.

**Acceptance**

- Everything outside text cards that hold a template or a `{#` break is byte for byte what it was in all golden files: titles, headings, names, questions, plain cards.
- Those text cards may change in their source. For the same states, the old and the new template **render the same text**, compared in a real Home Assistant for all states of the existing template tests and with the guard's inputs. This is done once, for the pull request, and not kept, since no old template is left after the merge. What stays: the existing template tests pass and the texts they expect are not edited.
- A text put past the table fails the guard, tried in a title, in the raw text of a branch that no test's state reaches, and in a string of an expression; so do a raw state printed on a card and a key nobody uses.
- A room whose name has braces, quotes, a percent sign, a backslash or an umlaut, or is called `{name}` like a placeholder, appears as the file has it.
- The generated automations are unchanged byte for byte.
- `make check`, the pipeline and the server rehearsal (which any change in `tools/` starts) are green.

**Paths:**
- **Own:** `dashboard_texts.py` in `tools/` and the guard under `tests/tools/`.
- **Shared:** `tools/render_dashboard.py`, `tools/lamps.py`, all golden files, the template tests and the others under `tests/tools/` that import a template (`test_weather_header.py` does), concept section 6 (one paragraph: the table, and that a new card brings its texts), and this file.

## Step 2: German, and the change

**Waits for:** step 1. Texts of 80 and 81 that come later bring their German with them.

**Goal.** With the setting on `Deutsch`, both dashboards are German but for sentences that integrations write (step 3).

**Rules**

- **N8 The setting** is the messages' one, not a second: its name in the package becomes "Language of messages and dashboard". Its entity ID and options stay.
- **N9 The language stands in the file.** A dashboard that is not English has a second header line, `# Language: de`; an English one has none, so it stays as it is. `cave` reads the language from the existing `heating.yaml`, which the generator writes after `wall.yaml`, so a run cut off between the two stays owed. The language travels with every backup, snapshot and rollback, and `dashboard.json` gets no new key.
- **N10 When the file is made anew.** `cave` asks Home Assistant for the setting, once per run and with a short time limit. A dashboard in another language than the answer is **owed**, as one of another release is (section 4.5). Without an answer (Home Assistant down, no token, the setting missing, `unknown` or `unavailable`) the language of the existing file is kept, and English is used only without a file.
  - `./cave apply` makes it at once.
  - Otherwise the next run of the update's unit does, at 03:30: with `CAVE_AUTO_UPDATE=0` its `cave update --auto` returns without touching the dashboard, and `ExecStopPost`, `cave update --recover`, makes what is owed.
  - A release installed by a `cave` that does not know `--language` gets an English dashboard first, and the same `--recover` makes it German.
- **N11 The time in between is mixed, and the guide says so.** Until the next run the dashboards are in the old language, while sentences the integrations write (the problem sensors' `messages`, and with step 3 the others) are in the new one at once. An open page shows the new file when it is loaded again; the guide says how to do that on the wall tablet.
- **N12 The two JavaScript cards** take the language from their card's configuration (`language: en` or `language: de`), which the generator always writes: left out for English, a user with a German profile would see a German wall. A card without the key, as the release before wrote it, follows the profile as before. The bilingual templates and pairs of tiles of work packages 74 and 76 become single ones from the table.
- **N13 Numbers and dates** in the text cards are written by N6's helpers in the file's language: "20,5 °C", "07.01.2030", "3 Std. 20 Min.", and the names of months and weekdays from the table, never from `strftime('%B')` or `'%a'`, which give English ones.
- `{{ how | capitalize }}` in the estimate's card, which writes the rest of a sentence small, gives way to a capital first letter alone, before step 3 brings German nouns.

**Acceptance**

- Every key has both languages. The guard runs without step 2's exceptions. The English golden files change by the `language` line of N12 and by the cards that were bilingual, nothing else. One golden file in German (`every_feature`), kept within yamllint's 120 characters by the same `{#` breaks.
- In a real Home Assistant, every template renders in German with the values it has in English, for all states of the template tests and with the guard's inputs.
- Both languages in each JavaScript card's `TEXT` have the same keys, and in a browser each card follows its `language` key, whatever the profile.
- The word lists of N5 hold every state the integrations' own lists name, so a new state without a German word fails.
- The setting changed: `./cave apply` makes both dashboards German; without it, the unit's two commands one after the other do, with `CAVE_AUTO_UPDATE` at 1 and at 0. Back to English gives the bytes of before.
- Each case of N10 without an answer: a German dashboard stays German at an apply, an update, a rollback, and a **restore on a new machine** whose Home Assistant is not up yet. An update from the release before to this one, with `Deutsch` set, ends German.
- A second run makes nothing. A regeneration that fails leaves the old file and is told once, as today.
- Pictures of an invented home in the pull request, in both languages: the start view, "More" and a room on a phone 360 pixels wide, and the wall dashboard. No word is cut off.
- `make check`, the pipeline and the server rehearsal are green.

**The owner's checklist:** the setting, Home Assistant's language and the profile on German, Home Assistant restarted (for the entities' names), `./cave apply`; then each tab, a room and the tablet.

**Paths:**
- **Shared:** `tools/render_dashboard.py`, `dashboard_texts.py`, the wall card and the plan card with their version in `homeassistant/configuration.yaml`, `ops/cave_ops/dashboard.py`, `ops/cave_ops/commands/_update_dashboard.py`, `ops/cave_ops/commands/apply.py`, the notifications package (the setting's name), their tests and golden files, `tests/server/`, concept sections 4.4, 4.5 and 6, `docs/dashboard-and-notifications.md` (the head's table, how to change the language), `docs/operations.md` (when a dashboard is owed), the page of all messages, `ops/README.md` and this file.

## Step 3: the integrations' sentences

**Waits for:** step 2.

**Goal.** The sentences that integrations put into attributes and a card prints are in the setting's language too, so nothing English is left on a German dashboard but what the head names.

**Background.** They are the notes, reservations, reasons and gaps of the costs and the cooling's costs (`note`, `caveats`, `how`, `missing`, `not_priced`), the garage door's `last_refusal`, and what a search through the generator's sentence helper (N6) finds besides. The problem sensors' `messages` follow the setting since work package 73.

**Rules**

- **N14 From `texts.py`.** Each such sentence is a key of its integration's `texts.py`, whole, with its values, and is written in the setting's language. The listeners that work package 73 put into the costs, the cooling and the garage door write the attributes anew when the setting changes.
- **N15 Nothing decides by a sentence.** The builder looks for code, templates, stored files and tests that compare one, and gives them a key. Attributes that are words for a state (`kind`, `basis`, `because`) stay as they are; the card has its word for them (N5).

**Acceptance**

- The guard's last exception is gone: the sentence helper is used only for attributes that a test knows to come from a `texts.py`.
- Every sentence that a card of the costs, the cooling or the garage door can show is German with `Deutsch`, and to the letter today's with English.
- A change of the setting writes each attribute once, without a message, a new reading or a changed number. Long-term statistics and stored files are untouched, and the release before reads them.
- `make check` and the pipeline are green.

**Paths:**
- **Shared:** `texts.py` and the modules that make a sentence in `custom_components/cave_costs/`, `custom_components/cave_cooling/` and `custom_components/cave_garage/`, their tests, the guard's list, the concept's sections 13.5, 14.5 and 15.9 where they quote a sentence, the page of all messages, `docs/dashboard-and-notifications.md` and this file.
