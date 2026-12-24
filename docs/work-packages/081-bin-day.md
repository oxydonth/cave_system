# WP81 — A reminder of the bin day

**State:** built; planned on 22 December 2026 and revised the same day after two reviews. Both steps built and merged on 23 December 2026 (#265). Two pull requests; the builder of step 1 need not read step 2.

**Depends on:** 72, 73

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, with a read of where the address can escape and, in step 2, what a hostile page can do. **Why this level:** A small integration with a file of its own, but it reads a city's web form by itself with the home's address: the address may appear nowhere, a changed form or a bad calendar must not cost the dates that are known, and a missed bin is worse than a late message

**Waits for:** work package 72 (branch `wp/72-parcels`: the pattern of the integration, and the wall card's chips) and both steps of work package 73 (the messages' language).

**Decided by the owner on 22 December 2026:** the server fetches the calendar by itself (step 2); one message an evening, to one phone, and no second one.

**Open questions for the owner:** none.

## Step 1: the calendar by hand, the message and the dashboard

**Goal.** The evening before a collection one message names the bins that go out, and the dashboard shows the next collection. The dates come from the city's calendar file, which the owner puts on the server.

**Background.** The calendar files seen, and so the invented test files, have these traits:

- about 60 all-day events (`DTSTART;VALUE=DATE`), one `VEVENT` per collection, none recurring, reaching about nine months ahead;
- `SUMMARY` is the bin's name in ASCII with a blank at its end, sometimes with an addition after an escaped comma ("Organic bin\, first collection of the seasonal bin");
- each bin has its own weekday and rhythm, and dates move around public holidays;
- one event is no collection but the notice that the next calendar is out, two weeks before the last date, on a day that has a real collection too;
- `LOCATION` holds the home's address in every event. Home Assistant's own calendar integrations would show it to every user, so they are not used.

**Deliverables**

- **The file** `cave/bins.yaml` in the state directory, optional, a row of the table in `ops/cave_ops/integrations.py`, version 1, each error named by its field:
  - `bins`, required, from 1 to 10: `id`, `name` (shown), `match` (the beginning of its entries, or a list of them) and `seasonal` (default `false`; `true` for a bin that is not collected all year);
  - `ignore`, optional: a list of beginnings of entries that are no collection. It does nothing else;
  - `time`, when the message is sent (default `"17:00"`, from 12:00 to 21:00).

  Any other field is refused as unknown, `form` of step 2 included.
- **The calendar** `cave/bins.ics` beside it, read by `./cave apply` only, never by Home Assistant, `update` or `restore`. The row's `store_applied` gives it to the validator on standard input and writes only dates and bin ids to `cave/.applied/bins-dates.json` (T5). Without `bins.yaml` it removes both.
- **What `apply` says:** how many dates of which bin the calendar holds, the first and the last, whether it ends earlier than the dates before it, and the date of every unknown entry (T2), never its text. If `bins.yaml` changed and there is no calendar, it says that a changed `match` or a new bin needs the calendar again.
- **The integration** `cave_bins`, built as `cave_parcels` is, with the reader of the calendar (standard library) and the decision what is due as pure modules. It reads the applied copy and `bins-dates.json` at every start and at `cave_bins.reload` (for administrators), which also notices a change of the dates alone. A missing or unreadable dates file means no dates, not a refused copy. Its store holds only what was sent.
- **The entity** `sensor.cave_bins`: the date of the next collection from today on (device class `date`), unknown when none is left. Attributes: `bins`, every bin in the file's order with its `name` and next `date` (or none), not recorded; and `last_date`, of any bin.
- **The dashboard:** on the start view and as a chip on the wall one line while a collection is today or tomorrow ("Tomorrow: paper, organic"); on "More" the next date of every bin and until when the dates reach. Without a date left, all three say so instead of showing nothing. A line of `cave status`, from the entity, says until when the dates reach.
- **The documents:** a new concept section at the concept's end with the rules, the file and the entity as a contract (also in the contract lists); sections 4.2, 4.4, 4.5 and 10; the page of all messages; a guide with an invented example, which says that `bins.ics` may be deleted once `cave status` shows its dates, and that a message is lost when the server, or the internet at the moment of sending, is down.
- **The demo** makes its `bins.ics` with dates relative to today, so that it never runs out.

**Rules**

- **T1 Dates come from the calendar only,** never from a rhythm. An all-day date is a local date, never converted between zones; an entry with a time counts on its local day; "tomorrow" is the next date, not 24 hours later. An entry that recurs, has no readable date or lies more than 18 months ahead is not taken and counts as unknown. A cancelled one (`STATUS:CANCELLED`) is none.
- **T2 The kind is the beginning of the title,** unfolded, unescaped and trimmed, case ignored, followed by the end or something that is no letter. The longest `match` wins, `ignore` wins over `match`, and the validator refuses the same word twice. Two entries of one bin on one day are one. An entry that fits nothing is unknown and is no reminder.
- **T3 One message an evening** names all bins of the next day in the order of the file: "Tomorrow: paper, organic." It goes through `script.cave_notify` to the phone of its helper. From `time` until 22:00, if this evening's message was not sent and T4 does not hold it back, it is sent, but never before Home Assistant has finished starting. The evening is stored before the message is sent, so a stop between the two loses it and never repeats it; a stored day that lies ahead is dropped. A fixed id and tag let a new message replace the old one.
- **T4 Not during a holiday.** While `sensor.cave_holiday` is `holiday` no message of this package is sent. The warm-up, the home mode, presence and an unknown holiday hold nothing back.
- **T5 Only a sound calendar is taken.** It is complete to its `END:VCALENDAR`, is UTF-8, has at most 2 MB, 2,000 entries and 10,000 characters a line, and holds a date from today on for every bin that is not `seasonal`. Its dates replace the stored ones from its own first date on; those before it, from today on, stay, because a new calendar may begin only where the old one ends. Any other calendar, a link included, is a warning that says which condition failed: the dates stay as they were, and `apply` does everything else as always.
- **T6 The dates run out.** On the first evening with 14 days or fewer until `last_date`, and once more on the evening of `last_date`, a message with an id of its own says what to do: fetch the calendar from the city's page, put it on the server as `cave/bins.ics`, run `./cave apply`. It follows T3's hours and order.
- **T7 The address stays in `bins.ics`.** The file has mode 0600; `apply` tightens a wider one and says so. No address, title or place of an entry appears in the dates file, the store, a log, message, attribute, diagnostics download, process argument or output. Errors in `bins.yaml` are told as the parcels' are: by field, or by line and column for broken YAML, never with a value.

**Acceptance**

- An invented calendar with all the traits gives exactly its collections; a folded line, `\,` and `\;`, CRLF, an umlaut, a name that begins like another bin's, a word in both `ignore` and `match`, and the notice on a day with a collection each do what T2 says.
- Two bins on one day are one message, and one bin twice is named once; the days of the clock change and the turn of the year are right.
- `time` 11:59 and 21:01 are refused. A start, a reload, new dates, a holiday's end and a jump of the clock into the hours of T3 each send the message once, and at 22:00 none; a stop between storing and sending repeats nothing. During `holiday` nothing is sent, during `warmup` and `away` it is.
- "More" shows a bin's next date also behind ten collections of others.
- A `match` or `seasonal` corrected with the same calendar gives the bin its dates, also when nothing but the dates file changed; without the calendar `apply` says that it is needed.
- With a changed `heating.yaml` and a `bins.ics` that lacks a bin, has only past dates, is empty, a web page, cut off, not UTF-8, over each limit or a link, `apply` warns, keeps the dates and applies the heating; `update` and `restore` pass.
- A calendar that begins in three weeks keeps the dates until then; one without the seasonal bin, and one that ends earlier, is taken, and `apply` says the latter.
- An entry of a known bin dated 2099 is reported, not taken, and leaves `last_date` as it is.
- No file ever, the last date passed, and 14 days left: the line, the state and the messages of T6, none of them twice after a restart.
- With an invented address in `bins.ics`, a search through every place of T7, logs at debug level, finds no part of it, in the good case, with every bad calendar and with a broken `bins.yaml`; the same search finds an address planted in each place.
- Every text in both languages. A home without `bins.yaml` has no entity, no chip and unchanged golden files. `apply`, `update`, `restore` and `status` know the file through the table.
- The pipeline, the server rehearsal and the ARM64 run are green.

**The owner's checklist** (results stay private): `./cave apply` with his file, and the counts compared with it; the first message.

**Paths:**
- **Own:** `cave_bins` below `custom_components/`, its tests, the module `bins` in `ops/cave_ops/`, a guide under `docs/`.
- **Shared:** `integrations.py`, `paths.py`, `state.py` and the commands `apply`, `demo` and `status` in `ops/cave_ops/`; `compose.yaml`; `homeassistant/configuration.yaml`; the copies of `stored.py`, `texts.py` and `language.py` with their tests; `tools/render_dashboard.py` with its golden files; the wall card; `sim/demo/`; `tests/docs/`; `docs/concept.md`, `docs/dashboard-and-notifications.md`, `docs/operations.md`, `CLAUDE.md` and this file.
- **Shared with 78 to 80,** beside which it can be built: `homeassistant/configuration.yaml` and `status` (78), the generator and the wall card (79: from its step 1 on, the texts of a new card go into its table, in both languages; a card merged before it is moved by it), the documents (all).

## Step 2: the city's form

**Goal.** The server renews the calendar by itself. A home without `form` stays exactly as step 1 left it.

**Background.** Many cities offer no lasting address for the file but a web form that gives it out. This step supports one, which several cities use: the servlet `WasteManagementServlet` of "Athos". Its reader is one module behind one function, so that another kind can follow.

**Deliverables**

- **The field** `form` in `bins.yaml`, optional: `kind` (only `athos`), `url` (`https`, without a user, a query or a fragment), `street`, `house_number` and `addition` (optional).
- **The dates in the store.** With `form` the integration keeps its own dates, since two sources feed them: the form and `bins-dates.json` (T8). Without it `bins-dates.json` is the truth, as in step 1.
- **The change mark** in `bins-dates.json`: a random value, which `apply` makes anew when `form`, `ignore` or a bin's `id`, `match` or `seasonal` differs from the applied copy, before it replaces that copy. So a move is noticed and neither the address nor a hash of it is stored.
- **Attributes** `fetched` (the day of the last calendar taken from the form), `problem` (none, or a word of T11) and `unknown_entries` (how many lie ahead); "More" and `cave status` show the last two when there is something to show.
- **The documents:** the field, the attributes and the rules in the concept's section; the form in R1's list of internet uses, as optional and with no part in the heating; the guide: to read whether the city allows a program to use its form; that a shift published after the last monthly fetch can be missed; that after a move the old address's dates give reminders until the first calendar for the new one is taken; and that a calendar by hand that T8 refuses is forced by taking `form` out.

**Rules**

- **T8 A new calendar is compared with the stored dates.** Beside T5, the last date of every bin that is not `seasonal` may lie at most 7 days before that bin's last stored date; otherwise nothing changes. After a new change mark the form's calendar is not compared until one was taken. A calendar by hand is always compared, and each content of `bins-dates.json` is judged once, by a fingerprint of its dates in the store, so that an old one never replaces a newer one of the form.
- **T9 When it asks the city:** at a random minute between 09:00 and 17:00,
  - with more than 14 days of dates left 25 to 35 days after the last success, and a week after a failed try;
  - otherwise once a day, and after 14 failures in a row once a week until a try succeeds. A readable calendar is no failure, also when it is still the old one;
  - after a 403 or 429 not for a week, `apply` included;
  - never two tries in one day, counted before the try starts and kept across restarts. Only a new change mark starts one try at once, at most three a day.
- **T10 How it asks.** Five steps as a browser takes them: the first page, asked for with the fixed query `?SubmitAction=wasteDisposalServices` (in the reader's code), which sets the session; the form's hidden fields, which lie in a text of the page's script (`var text = '…'`) and are read as text, never run; the list of the streets of a letter; the address; the calendar. The bounds:
  - `https` with the certificate checked, and only the scheme, host and port of `url`. Every POST goes to `url` itself, never to an address in the page, and no redirect is followed;
  - 30 seconds a step, 2 minutes and 2 MB in all, counted after decompression; a new session each time;
  - pages and calendars are read outside the event loop, in a time that grows only linearly with their size (no backtracking pattern);
  - a `User-Agent` that is the same in every home, does not pretend to be a browser and names neither this system nor the home;
  - the street has to be in the city's list, compared without case, and is sent in the list's spelling and the page's declared encoding;
  - only fields of the known names are sent back, and nothing of a page is shown, stored or logged.
- **T11 What it says.** A success says nothing. A failed try or a calendar not taken is one word in `problem`: `unreachable` (also a wrong certificate or too slow), `refused` (403 or 429), `form_changed` (also a redirect or too large), `street_unknown`, `not_a_calendar`, `bin_missing` or `ends_earlier`. With `form` the first message of T6 comes at 10 days instead of 14. One more message, by T3's hours and order and with an id of its own, comes once when a calendar taken from the form brings unknown entries ahead that the one before did not have: it names their dates and says to add them to `match` or `ignore`.
- **T12 The address, now also in `bins.yaml`.** That file, its applied copy and the copy that is validated have mode 0600 as well. The address goes to the host of `url` and nowhere else. T7 holds for the street, the house number and `url`, which names the city; errors name the step and the kind of failure and quote no exception of the HTTP library, and no unknown field's name inside `form`.

**Acceptance**

- T8: a calendar of the form in which only paper ends 8 days earlier leaves the dates as they were; one that ends 7 days earlier and has a moved date is taken. After a changed street one that ends months earlier is taken, and the next is compared again.
- An old hand file, a newer calendar from the form, `ignore` changed and the form down: the dates stay. So they do at a restart with the old hand file.
- T9 over 400 simulated days with failures, restarts in the middle of a try and a clock that jumps: never two tries a day, about one a month above 14 days, one a day below, also for weeks while the city still gives out the old calendar, one a week after 14 failures, and none for a week after a 403 and a 429, also after `apply`. A changed street starts one try at once and none at the next restart, also when `bins.yaml` was taken out and put back while Home Assistant was down; a changed `time` starts none.
- T10 against an invented server on the test machine: the calendar is taken, the first request has the fixed query, and a street with an umlaut and ß arrives in the list's spelling and the page's encoding. A missing field, a changed script, an unknown street, a redirect to another host, another port and `http`, a page of 10 MB, a small one that unpacks to 10 MB, an endless answer and a wrong certificate each end the try with their word and leave the dates; an address in the page never gets the POST. The test hands the reader its own certificate authority; no option of the home weakens the check. A hostile page and a hostile calendar of 2 MB are each read within a time limit while the event loop goes on.
- A renamed seasonal bin gives one message, the number on "More" and in `cave status`, and no second message at the next fetch.
- Step 1's search for the address, with the form's address too, in every failure above and with a street as a field's name in `form`. Two addresses with the same calendar give the same store but for the mark. The modes are 0600.
- Step 1's tests pass unchanged for a home without `form`, except the one that refuses the field. No demo, test or rehearsal contacts a real form.
- The pipeline, the server rehearsal and the ARM64 run are green.

**The owner's checklist:** one fetch through the form, and `cave status` a month later.

**Paths:** step 1's, without the dashboard's start view, the wall card and the demo, and with a module for the form's reader and its tests.
