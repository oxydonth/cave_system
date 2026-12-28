# WP97 — Batteries that run low soon

**State:** built (#296). One pull request.

**Depends on:** 58, 73, 79

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, who looks for a forecast that is guessed, a message that comes twice, and a change to "Low battery". **Why this level:** A small calculation, but on coarse and noisy readings: it must say "not known yet" rather than guess, and tell each battery once

**Waits for:** work packages 58 (the table of optional integrations), 73 (the messages' language) and 79 (the dashboard's words). All are merged.

**Goal.** "This battery lasts about 3 more weeks", and a shopping list by type, before "Low battery" says it is too late. Where the readings do not show it, the answer is "not known yet".

**Decided**

- **A small integration of its own, `cave_batteries`,** with the calculation in `forecast.py` without Home Assistant. A template in the notification package could not keep a history, and no existing integration reads batteries.
- **A history of its own:** one value per battery and day (the highest, so that a cold night lowers nothing) in `.storage`. The recorder keeps numbers for 30 days only, and reading its statistics would tie the integration to the recorder's internals. So it starts with no history.
- **The type is configuration.** Neither Home Assistant's device registry nor the entities of the integrations this system uses name one.
- **The dashboard** adds one card to the maintenance view's "Batteries"; the start view is unchanged.

**Rules and configuration:** concept section 6.1.

**Acceptance**

- A linear fall gives its weeks; steps of 5 and 10 need two falls; noise about a level, a cold spell that passes and a sudden fall give nothing; gaps count the days that passed; too little history, an old last reading and an unavailable sensor give "not known yet", never 0 %.
- A new battery confirmed on a second day starts anew, message and all; one high reading does not.
- Each battery is announced at most once, only at `time`, in the household's language. A message replaces the one before, so it also lists what is due or announced and not yet changed. A restart keeps the history and sends nothing by itself.
- A cell that holds its level and then ends within about 6 weeks is never said to last more than 2 months while it ends.
- A flag gets no forecast; phones and devices labelled "Cave ignore" are left out.
- Without the file: no entity, no text, unchanged golden files. Every refusal names its field.
- "Low battery" and its texts are unchanged.

**Open questions for the owner** (the builder took the recommendations)

1. How far ahead? *3 weeks; `ahead_weeks` changes it.*
2. A device without a type: listed without one? *Yes.*
3. Read the older history from Home Assistant's long-term statistics, for a forecast from the first day? *Not now.*
4. Pause the message in a holiday? *No: it goes to the phone and says nothing about who is at home.*

**Paths:** `custom_components/cave_batteries/`, `tests/cave_batteries/`, its validation in `ops/cave_ops/` (today `optional_file.py`), and shared: `ops/cave_ops/integrations.py`, `paths.py`, `state.py`, `texts.py`, `commands/apply.py`, `compose.yaml`, `homeassistant/configuration.yaml`, `tools/render_dashboard.py` and `dashboard_texts.py`, the concept (6.1, 4.2, 4.4, 4.5), the documents and tests that list the integrations.
