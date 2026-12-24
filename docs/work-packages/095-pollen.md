# WP95 — Pollen

**State:** built (#291). Planned on 23 December 2026 and revised the same day after its review; the owner's go-ahead was given on 23 December 2026. One pull request. No hurry: the season often begins in January or February ([DWD](https://www.dwd.de/DE/leistungen/gefahrenindizespollen/gefahrenindexpollen.html)).

**Depends on:** 71, 79, 83, 87

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, with a read of where the region and the chosen kinds can escape, and of what a bad answer from outside can do to the warnings beside it. **Why this level:** One small file a day, but every morning it is yesterday's, a missing value must not read as none, the region and the kinds are nobody else's business, and nothing about pollen may hold back the advice against mould

**Waits for:** work packages 83 (`cave_dwd`, which this extends), 71 and 87 (the two messages that gain a line) and 79 (the table of texts).

**Beside work package 94** (dry air), planned the same day. The two do not need each other. Work package 94 leaves the airing reminder and the summer hints alone; the second one built rebases, and what both touch is named under Paths.

**Goal.** The dashboard shows today's and tomorrow's pollen load for the kinds the file names. The message "Airing" and the evening summer hint gain one short line on a day with a high load. If the file asks for it, one message in the morning says so.

**Background, read at the source on 23 December 2026**

- **The file.** The DWD publishes its pollen index as open data: [`s31fg.json`](https://opendata.dwd.de/climate_environment/health/alerts/s31fg.json), 16 kB, one file for all of Germany, with its [description](https://opendata.dwd.de/climate_environment/health/alerts/Beschreibung_pollen_s31fg.pdf) (28 April 2025). No key, no account.
- **What is in it.** `last_update` and `next_update` (`"2026-12-23 11:00 Uhr"`), a legend, and `content`: 27 regions, each with `region_id`, `partregion_id` and `Pollen`. Eight kinds (`Hasel`, `Erle`, `Esche`, `Birke`, `Graeser`, `Roggen`, `Beifuss`, `Ambrosia`) with `today`, `tomorrow` and `dayafter_to`.
- **The scale** is seven texts: `0`, `0-1`, `1`, `1-2`, `2`, `2-3`, `3`, from no load to a high one. `-1` is a missing value. How many grains each level means differs by kind ([table](https://www.dwd.de/DE/leistungen/gefahrenindizespollen/erklaerungen.html)).
- **It changes once a day, about 11:00.** So in the morning the newest file is yesterday's, and its `today` is *yesterday*. A reader that takes the words as they stand is a day behind every morning (U14).
- **Regions.** A region with parts has its number in `partregion_id`. Two have none (20 and 50): their `partregion_id` is -1 and `region_id` counts.
- **Terms.** [CC BY 4.0 with a source note](https://www.dwd.de/DE/service/rechtliche_hinweise/rechtliche_hinweise.html); for an extract ["Quelle: Deutscher Wetterdienst"](https://www.dwd.de/DE/service/rechtliche_hinweise/vorlagen_quellenangabe.html).
- **Home Assistant 2026.12.2 has no integration for it** (read in the installed package): `dwd_weather_warnings` reads warnings only. `accuweather`, `tomorrowio` and `iqvia` know pollen, but they are not the DWD's index.
- **Not known:** whether the file is also renewed at weekends (the description says "daily"), and how `-1` is used in practice. On the day it was read every value was `0`. U14 and U15 hold for any of these.

**Which advice is sound**

| Question | What the sources say | Here |
|---|---|---|
| At which hour to air | They disagree. The [Bundesinstitut für Öffentliche Gesundheit](https://www.klima-mensch-gesundheit.de/allergie-und-allergieschutz/tipps-fuer-menschen-mit-pollenallergie/) says in town in the morning, in the country in the evening. Measured in Berlin, mugwort peaks in the morning and grasses in the evening, at both sites; birch is high from 8 to 24 o'clock ([Allergieinformationsdienst](https://www.allergieinformationsdienst.de/krankheitsbilder/heuschnupfen/praevention), [the study](https://link.springer.com/article/10.1007/s40629-017-0012-4)) | No hour is named, and no message is moved |
| How to air | They agree: short, not tilted for long (both pages above; [measured for birch](https://pubmed.ncbi.nlm.nih.gov/27748969/) in one building in one spring) | This is what "Airing" says already. The line adds to shut the windows fully afterwards |

**Decided: `cave_dwd` is extended,** not a new integration. The service, its guide, the recipients and the source note are there, and `dwd.yaml` takes one optional block. Fetching is new to `cave_dwd`, so it gets a task and a store of its own (U13).

**Deliverables**

- **Two pure modules** in `cave_dwd`: `pollen.py` (an answer becomes values by date; what is shown; when a message is due) and `pollen_source.py` (the one request, with bounds in the manner of `form.py` of `cave_bins`), and `pollen_runtime.py`, which joins them to Home Assistant.
- **The entity** `sensor.cave_pollen`, only with the block. State: the highest level of the chosen kinds today as a number from 0 to 3 in half steps, unknown by U15. Attributes: `today` and `tomorrow`, each a list of `kind` and `level` (a number, or null when not known), the highest first, those not known last, ties in the order of `kinds`, both not recorded; `high_today` (U17); `service` (U16); `as_of`, the date of the DWD's file. A reload that drops the block removes the entity.
- **The action** `cave_dwd.test` takes `pollen` as a `kind`: the morning message with the level "high", with "Test" in the title and the id `cave_dwd_test`. It ignores `level` and `advance` and works without `message: true`. Without the block it is refused.
- **The dashboard.** Start view: one card, today and tomorrow by kind, without kinds at 0; hidden while every chosen kind is known to be 0 on both days. "More": every chosen kind for both days, the file's date and "Source: Deutscher Wetterdienst".
- **In `cave_heating`** a small module `pollen_line.py`, which reads `sensor.cave_pollen` at the moment a message is made and gives the line of U18, or nothing.
- **The documents:** concept 22.5 (the block and the entity, a contract), a new subsection 22.7 with the rules below, one sentence each in 5.14 (A7) and 5.15 (E3), and R1's internet uses; the guide `docs/weather-warnings.md`; the page of all messages; `docs/dashboard-and-notifications.md`; the README of `cave_heating`.
  - **Three sentences that become untrue** and say from now on which region they mean: U12 in 22.6 ("in no file, store ..."), the bullet on the weather warnings in section 10 ("The region stays in Home Assistant's own DWD entry") and in the guide "The system itself puts no place into its files". U12 is about the warn cell, U21 about the pollen region.
  - **`docs/operations.md`,** "Going back to an older release": `pollen` in `dwd.yaml` joins the keys to remove first.

**Configuration.** `cave/dwd.yaml`, still version 1:

```yaml
version: 1
pollen:
  # The first number that can be entered, an example. The guide has the whole list.
  region: 11
  # An example too: the first two kinds of the list.
  kinds: [hazel, alder]
```

| Key | Meaning | Refused, with the field's name and never its value |
|---|---|---|
| `pollen` | Optional; without it nothing of this exists | Not a mapping; an unknown field in it |
| `pollen.region` | Required: the number of the region, or of its part where it has parts | Missing, not a whole number, not in the table of the DWD's numbers. For a region with parts: "has parts: enter the number of the part" |
| `pollen.kinds` | Required: 1 to 8 of `hazel`, `alder`, `ash`, `birch`, `grasses`, `rye`, `mugwort`, `ragweed` | Missing, empty, an unknown kind (by its index), one twice |
| `pollen.from_level` | From which level a day counts as high: 1, 1.5, 2, 2.5 (default) or 3 | Anything else, also `true`, which Python takes for 1 |
| `pollen.message` | `true`: the morning message. Default `false` | Not `true` or `false` |

The message goes to the file's `recipients`. Hours are constants.

**Rules,** numbered on from section 22 of the concept

- **U13 The request.** One address, a constant, by HTTPS, without a redirect, with a generic client name and no cookie. At most 30 seconds and 256 KiB; `Accept-Encoding: identity` is sent, because aiohttp asks for gzip by itself, and an answer with a `Content-Encoding` is refused unread. (`form.py` accepts gzip; this differs.)
  - It asks only after Home Assistant has started, and at most once an hour while the file it holds is not the newest: from 11:10 that is the one dated today, before that yesterday's. On a normal day that is one request, also with a restart.
  - The DWD learns the home's IP address, and neither the region nor the kinds, because everybody fetches the same file.
  - It runs as a background task, cancelled on unload. Its store is read before `release()` (`stored.py`), and a failure in setting pollen up costs pollen only. Nothing in it can delay, stop or change a weather warning.
  - **The store** `.storage/cave_dwd.pollen` holds the file's date, the values of every region and kind of the table as numbers, the date of the last morning message and whether it still stands. So it says neither which region nor which kinds are chosen, and a changed `region` or `kinds` is right at once, without a request. The date alone allows no more than a guess.
- **U14 Values belong to a date,** never to the word "today". `today` of a file is the date in its `last_update`, `tomorrow` the day after, `dayafter_to` the one after that. So before 11:00 today's value is yesterday's `tomorrow`. The entity moves on at local midnight. An old file loses its days one by one, and a file dated ahead has no value for today until that date. A file older than the one held is not taken, unless the one held lies ahead of the clock.
- **U15 Not known is not none.** `-1`, a missing kind and any text outside the seven are not known, for that kind and day only. The state is the highest known level; it is unknown when no chosen kind is known, or when those known are 0 and another is not. Nothing says "no pollen" then.
- **U16 A bad answer changes nothing that is known.** No connection, a wrong status or a time-out is `unreachable`. Too large, compressed, no JSON (`ValueError`, `RecursionError`), another shape or no readable date is `changed`. The values held stay and run out by U14; the next request is an hour later.
  - An answer that only lacks regions is taken, so that the store does not depend on the choice. The missing ones are not known, and `service` is `changed` while the chosen one is among them.
  - `service` is `ok` otherwise, also when the file is old, which `as_of` tells. It is null while there is neither a file nor an ended request.
  - No repair issue and no message: "More" says it, and the log has one line per change of the word, without the region, the kinds, or anything of the answer. No text of the answer is ever shown, stored or logged; the system uses its own words.
- **U17 A high day** is one on which a chosen kind is known to reach `from_level` today.
- **U18 The line in two messages of `cave_heating`.** On a high day
  - "Airing" ends with "Pollen load today: medium to high. Shut the windows fully afterwards."
  - the evening hint "open the windows" ends with "Pollen load today: medium to high." and gives no advice, because short airing would contradict it.

  No other message changes. Without the entity, a known state or a high day there is no line, and no word about that. A failure in reading it costs the line, never the message.
- **U19 Pollen holds nothing back.** "Mould risk", "High humidity", "Airing" and the summer hints are judged, sent and timed as without this package, and a room's level, target or mode never depends on it. A damp wall is aired on a high day too.
- **U20 The morning message,** only with `message: true`: on a high day at 07:00, or at the first moment until 10:00 at which that is known. "Pollen load today: medium to high. The dashboard shows which kinds."
  - At most one a day, by the local date, which is stored before it is sent. A new file at 11:00 sends nothing.
  - Its id and tag are `cave_dwd_pollen`. It is removed from phone and interface when the day is over, also after a restart and when `message` was set to `false` meanwhile. When the block is taken out, one already sent stays until it is dismissed.
  - It is sent home or away without saying which, and never asks for the TV.
- **U21 What nobody else is told.** The region is in the owner's file and its applied copy, and so in the backups; it is in no entity, attribute, store, log line, message, error, repair issue, diagnostics or output of `cave`, and not in the generated dashboard. The chosen kinds may say something about a person. So no message names one, since a message passes the phone makers' push services and lies on a locked screen. They stand on the dashboard only, which everybody with a login can open; the wall dashboards show nothing of pollen, but their buttons lead to the settings, and from there the dashboard can be reached. The guide says so.

**Texts**

| English | German |
|---|---|
| hazel, alder, ash, birch | Hasel, Erle, Esche, Birke |
| grasses, rye, mugwort, ragweed | Gräser, Roggen, Beifuß, Ambrosia |
| none, none to low, low, low to medium | keine, keine bis gering, gering, gering bis mittel |
| medium, medium to high, high | mittel, mittel bis hoch, hoch |
| Pollen today: birch high, ash not known. Tomorrow: birch medium. | Pollen heute: Birke hoch, Esche nicht bekannt. Morgen: Birke mittel. |
| Pollen: not known. | Pollen: nicht bekannt. |
| Pollen: not known. The last forecast is of 3 March. | Pollen: nicht bekannt. Die letzte Vorhersage ist vom 3. März. |
| Pollen load today: high. Shut the windows fully afterwards. | Pollenbelastung heute: hoch. Schließe die Fenster danach ganz. |
| Pollen load today: high. The dashboard shows which kinds. | Pollenbelastung heute: hoch. Welche Arten, zeigt das Dashboard. |
| Pollen; Test: pollen (the message's title) | Pollen; Test: Pollen |
| The DWD's pollen forecast cannot be reached. ("More", `unreachable`) | Die Pollenvorhersage des DWD ist nicht erreichbar. |
| The DWD's pollen forecast cannot be read. ("More", `changed`) | Die Pollenvorhersage des DWD ist nicht lesbar. |

**Acceptance.** All with invented values and region 11; the fetch is tested against a local server. No test, demo or rehearsal contacts the DWD, and the demo has no `pollen` block.

- **The day before 11:00:** a file dated yesterday with 0, 3 and 1 gives 3 today and 1 tomorrow; after the new file its own values. The same file two days and three days later; one dated tomorrow; the nights of the clock change and of the new year.
- All seven texts, `-1`, `4`, `""`, a number and a missing kind, each beside a good one; the state and the order of the kinds in each case of U15.
- Every number of the DWD's list is taken, 20 and 50 among them; 10, 120, -1, 13, `"11"` and `true` are refused, and so is `from_level: true`. Each refusal of the table names its field and holds no value.
- Answers of 257 KiB, compressed, endless and slow, with a redirect, status 404 and 500, HTML, cut JSON, JSON nested 100,000 deep, a list for a mapping: each gives its word of U16, keeps the values, and leaves a warning that is due at that moment sent on time. A file without the chosen region, and one without another. `service` before the first request, after a restart with a stored file and with an old file.
- **Another region:** `region` and `kinds` changed by `reload` with the DWD down give the new region's values at once and never the old one's. The store's bytes are the same for two homes with different regions and kinds and no morning message.
- A damaged pollen store, and an exception while pollen is set up: the warnings load and send. An unload during a slow request ends it at once.
- The number of requests over three simulated days: normal, with a restart, with the service down, and with a file that stays old. None before Home Assistant has started.
- The line of U18 in both languages just below, at and above `from_level`; with the sensor missing, unavailable, unknown and with broken attributes the two messages are letter for letter as today. "Mould risk", "High humidity" and all moments of sending are the same on a high day as on one without pollen.
- The morning message: at 07:00; the value first known at 09:59 and at 10:01; a restart and a reload before and after it; a new file at 11:00; two recipients, one of which fails; removed after midnight, also when the system was off then. With `message: false` nothing is sent, and one that stands is still removed. The test action without `message: true`.
- The start view and "More" in both languages and in the real browser, with nothing in the air, with an unknown kind, with no file at all and with each word of `service`. The generated files of the wall and of the neon look are the same with the block as without it. Text planted in the answer's names and legend appears nowhere.
- A search for the region's number (another one of the list, planted for this test) and its name finds neither in any place U21 excludes, with logs at debug level; the kinds are in no message or log.
- A home without the block has no entity, no request and unchanged golden files. `make check`, the pipeline and the server rehearsal are green.

**The owner's checklist** (results stay private): enter the region from the guide's list and the kinds; `./cave apply`; `cave_dwd.test` with `kind: pollen`; on the first day with pollen compare the dashboard with the DWD's page, once before 11:00 and once after; after some weeks, whether `from_level` fits.

**Risks**

- **It is a forecast for a large region,** not a measurement at the window. The guide says so, and that it is no medical advice.
- **The DWD changes the file.** Then the state becomes unknown within three days and "More" says so; the warnings go on.
- **Going back to an older release** with `pollen` in `dwd.yaml`: that release refuses the whole file, and with it the warnings. So the block is removed first and `./cave apply` run; `docs/operations.md` says so.
- **The file is for its owner only** (decided on 23 December 2026, after the plan): `apply` gives `dwd.yaml`, its applied copy and the copy that is validated mode 0600, as `bins.yaml` has it, and tightens a readable copy of an earlier release. A file of another user than its directory keeps its mode, and `apply` names the `chown` to run, so that no run as root locks the service user out; the applied copy that root writes belongs to the directory's owner. The region is coarse, a part of a federal state, but it stands there with the kinds. Accepted: the backups hold it.
- **A new kind or region number** needs a release, because both are tables in the code. That is the price of a check that tells a typing error at once.

**Not part of it:** anything on the wall; an hour to air, or moving a message (the sources disagree); measured pollen counts; other countries; a history or a season's calendar; anything on the TV; a switch for the message; pollen without the weather warnings (question 3).

**Rough size:** small to medium: about 450 lines of code in `cave_dwd`, 50 in `cave_heating`, 70 in the dashboard's generator, and about twice that in tests.

**Paths**
- **Own:** `pollen.py`, `pollen_source.py` and `pollen_runtime.py` in `custom_components/cave_dwd/`, `pollen_line.py` in `custom_components/cave_heating/`, and their tests.
- **Shared in `cave_dwd`:** `__init__.py`, `const.py`, `schema.py`, `sensor.py`, `services.py`, `services.yaml`, `texts.py`, `manifest.json` (`iot_class`) and `translations/`. `runtime.py`, `events.py` and `reader.py` keep their rules.
- **Shared in `cave_heating`:** `airing.py` and `summer_hints.py` (one field with the finished line in each `Inputs`, added at the end of the message), `builtin_features.py` (fills that field) and `texts.py` (new entries in a block of their own).
- **Shared elsewhere:** `tools/render_dashboard.py` with its table of texts and golden files; `tests/docs/` with `contracts.py`; the documents above, `docs/operations.md` among them, and this file.
- **Also touched by work package 94:** `builtin_features.py`, `texts.py`, the generator with its texts and golden files, `tests/docs/contracts.py` and the documents. It leaves `airing.py` and `summer_hints.py` alone. Neither package changes what the other adds.

**Open questions for the owner** (the builder takes the recommendations)

1. May the message name the kinds? *Recommended: no. They pass the push services and stand on the locked screen; the dashboard has them.*
2. From which level is a day high? *Recommended: "medium to high" (2.5). At 2 many more days count.*
3. Should pollen also work in a home without the weather warnings? *Recommended: not now. The DWD's warnings integration has to be set up as today, or its repair issue stays.*
4. Is the pollen line wanted in the evening hint too? *Recommended: yes, as a fact without advice.*
5. Morning message at 07:00? *Recommended: yes; it is off until the file asks for it.*
