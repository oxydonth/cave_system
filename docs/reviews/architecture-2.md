# cave_system — second architecture review

| | |
|---|---|
| Commit read | `cce5e646`, the `main` of 27 December 2026. Every line number below is one of that commit |
| Compared with | The [first review](architecture.md), read at `9184ff86` (13 December 2026); 143 commits lie between the two |
| States | As of #395, 28 December 2026 |

About fifty work packages were merged in the two weeks after the first review. This one asks what they did to the
architecture, which findings of the first are done, and what should change before more is built. It judges what
makes the next change slow, risky or wrong, not taste, and no finding rests on size alone.

## How to read it

**Method.** Six readers, each with a part and the same questions: A the heating, B the other integrations, the
generators and the notifications, C operations and pipeline, D the first report, the contracts and the documents, E
the security of the running system, F the server and the supply chain. They read the code and the history, ran small
probes on copies and read the pipeline's runs. Nothing live was touched. Afterwards the places in the code that the
open findings name were read again at the commit, and the state of this review's findings was read from the code on
`main`, not from a pull request's text. Figures about past runs, the larger counts and the first report's findings that
were done before the commit are the readers'.

**Severities.** high: can stop the heating, lose data, or misleads the owner about safety. medium: makes the next
changes clearly slower or riskier, or gives a wrong result after an unusual but plausible event. low: the rest.

**Sizes.** "A fix" is one small pull request. "A work package" needs a plan of its own.

**States.** *Done*: seen in the code of `main`, with the pull request. *Open*: with what comes next. *Left*: with the
reason. "When next touched" is no state: in the first report it had no reader (D3).

**Identifiers.** A letter for the reader's part and a number. The first report's have a point (`F3.2`), this one's have
none (`F2`). A finding that two readers made has two identifiers and one row.

**Weaknesses that still work** are not in this document, by the rule of the [first report](architecture.md#how-to-read-it).
This one is stricter: it does not say whether there are any, how many, or in which area, and a subject that is
missing here says nothing about it. What was fixed is described only by what is stricter now.

## Summary

The lines the first review praised have held. The heating's decision is still one pure function, no integration
imports another, an update still writes down each step before it takes it, and names are a contract that the
pipeline now checks. All findings of the first review's two higher severities were acted on.

What is weak lies around these parts:

1. **An installed release that turned out bad was a dead end** (C1, high, done since): the update refused on an unhealthy
   stack, also the release that repairs it. The rehearsal, which every release waits for, ran a home without any of the
   optional files (C2, done since), and updated from the newest release only (C3, done since: once a week also from
   one about 30 days old, and a list of the releases that must not be jumped over).
2. **What fails quietly was told to nobody** (A2, B1, F2): a feature that kept failing, a check of the notifications, a
   server that no longer follows the releases. All three are told now.
3. **A new feature was written into many places by hand** (A5, B3, B6; all done since). Each place is easy; together
   they were what a package cost, and what it could forget.
4. **The amount to read** grows faster than the system (D4): the concept went from 481 to 852 kB in two weeks.

**The findings by severity and state** (45 rows; three findings were made twice):

| | done | open | left | all |
|---|---|---|---|---|
| high | 1 | | | 1 |
| medium | 22 | 2 | 1 | 25 |
| low | 17 | 2 | | 19 |
| **All** | **40** | **4** | **1** | **45** |

**What to do first** was A5, before the next feature with a switch; it is done. Next is the rest of D4.

## All findings

| Finding | Severity | Size | State |
|---|---|---|---|
| A1 Two ways into the heating's features bypassed the guard | medium | a fix | done in #352 |
| A2 A hook that keeps failing was told to nobody | medium | a fix | done in #352 |
| A3 Turning a corrected thermostat down could make the room warmer | medium | a fix | done in #352 |
| A4 A clock set back while the heating runs stopped retries and commands | medium | a fix | done in #352 |
| A5 A feature still costs 9 to 22 places in the controller | medium | a work package | done in #385, #388, #391, #393 and #394 |
| A6 The order of the features was held by comments only | low | a fix | done in #352 |
| A7 The test of every combination stopped at the rows of November | low | a fix | done in #352 |
| A8 The state file was rewritten after nearly every evaluation | low | a fix | done in #352 and #359 |
| A9 Leftovers in the heating: a calendar that cannot be read | low | a fix | done in #344, #347, #359 and #364 |
| B1 One bad value stopped all five "attention" sensors | medium | a fix | done in #344 |
| B2 Optional files travelled by position through the dashboard generator | medium | a work package | done in #361 |
| B3, C9 Whole dashboards as golden files repeat every shared card | medium | a fix | done in #379 |
| B4 Eight hand-written ways to send a message | medium | a work package | done in #344, #357, #381, #382 and #395; the garage door keeps its own way while it is paused |
| B5 Copied modules carried a list of names in their docstrings | low | a fix | done in #344 |
| B6 A new optional file has many places nobody checks together | medium | a fix or a small work package | done in #378 |
| B7 Nine schemas in two families that read YAML differently | low | a fix per file | open: five loaders of integrations and the one of `tools/lamps.py`; the four newer files are done in #374 |
| B8 Small findings of the first report that nobody tracked | low | a fix | done in #344 |
| B9 The demo home leaves out most optional blocks and files | medium | a work package | done in #370 |
| B10 The line between YAML and Python was not written down | low | a paragraph | done in #347 |
| C1 A server whose installed release is unhealthy could go neither forward nor back | high | a work package | done in #358 |
| C2 The server rehearsal updates a home that has only the heating | medium | a work package | done in #360 and #369 |
| C3 An update is proved from the newest release only | medium | a fix and a rule | done in #367 and #371 |
| C4, F1 The security scan was red on every pull request | medium | a fix | done in #343 |
| C5 One push to `main` in seven was red for a reason outside its change | medium | a fix and a rule | done in #343, #347 and #362; the rule comes with this document |
| C6 Everything runs for everything: about 200 runner minutes a push | medium | a fix | done in #372 |
| C7 Leftovers in operations and pipeline | low | a fix | done in #343, #347, #358, #363 and #377 |
| C8 Nothing said that a new Home Assistant is there | low | a fix | done in #347 |
| D1 What leaves the home was told in four places that contradicted each other | medium | a fix | done in #342 |
| D2 "Works with the internet unplugged" was tested for the dashboards only | medium | a fix | done in #356 |
| D3 Low findings left "to the package that next touches the part" were not done | medium | fixes | open: [one of 34 is left, and one partly](#the-first-reports-findings) |
| D4 The concept grew by 77 percent in two weeks | medium | a work package | open: step 2; the table is done in #376 |
| D5 `CLAUDE.md` described the pipeline before #335 | low | a fix | done in #337 |
| D6 The contract check has gaps worth knowing | low | a fix | done in #347 |
| D7 Sentences of the planning page and the concept that no longer held | low | a fix | done in #347 |
| E1 The threat model did not have the sources added since | medium | a fix | done in #342 |
| E2 One rule for texts, written in several modules | medium | a work package | done in #383, #387, #389 and #392 |
| E3, F5 The containers were hardened unequally | low | a fix | done in #345 |
| E4 The guides did not ask for a tablet's own login and the guest Wi-Fi where it matters | low | a fix | done in #342 |
| E5 "What a locked phone shows" was explained for one message only | low | a fix | done in #342 |
| F2 Nothing outside Home Assistant said that the server no longer follows the releases | medium | a fix | done in #350 |
| F3 A waiting time before the nightly install | medium | a small work package | left, because the owner decided so |
| F4 There was no page for "a secret has leaked" | medium | documents | done in #344 |
| F6 How a changed unit reaches the server | low | a decision | open: the owner's decision |
| F7 Accepted findings were all due for review at once | low | process | done in #343; the pin was raised in #354 |
| F8 The pull request template had no line for the review's verdict | low | a fix | done with this document |

## Open

What was done since this document was first written stays here, with what was done.

### The heating

**A5 — A feature still costs 9 to 22 places in the controller** (medium, a work package; the rest of F1.1).
*Evidence.* Work package 57 aimed at "one module and one line of a list". Changed places in `runtime.py` since then
(`git show <commit> --format= --unified=0 -- <file> | grep -c '^@@'`):

| Package | Places | | Package | Places |
|---|---|---|---|---|
| WP87 summer hints | 22 | | WP103 guest mode, step 1 | 12 |
| WP90 leaving note | 21 | | WP94 dry air | 11 |
| WP111 days off | 19 | | WP107 return warm-up | 11 |
| WP109 on our way | 14 | | WP88 radiator check | 9 |

WP94 only sends a message and still needed a property, an entry in `HOME_EXTRA_DOMAINS` (`runtime.py:253`), an `if` in
`wanted_home_extras` (1247), a `send_...` and a `set_...` method, a line in the diagnostics and a switch class like three
others in `switch.py`. #352 added one more list, the words of the notice (`failing.py`); a test holds that one.
*Cost.* The interface does not catch what a package forgets.
*Recommendation.* A feature declares its home entities (key, platform, wanted, on, turn, attributes), with one generic
switch class; it says itself what it gives to the diagnostics; one `send(message,
recipients, ...)` replaces the `send_...` methods. Move the dry air hint and the airing reminder first.
*Done.* [Work package 118](../work-packages/118-what-a-feature-declares.md) (#385, #388, #391, #393, #394). A feature's class
says which entities it has, what the download shows of it, what it sends and the words of the notice. The places in the
controller's five files went from 301 to 118 for all features together; "Dry air" needs 2, before 21. What stays by hand
is a feature that others ask by name, and the classes of sensors, numbers, dates and buttons.

### The other integrations and the generators

**B3, C9 — Whole dashboards as golden files repeat every shared card** (medium, a fix).
*Evidence.* 119 files with 32,355 lines; 21 homes have a whole `dashboard.yaml`. WP109, one button, changed 12 golden files
with 762 lines, mostly the same block again.
*Cost.* Cheap to write (`UPDATE_GOLDEN=1`), not to review: one change is read a dozen times or not at all, and two
branches that both add a card conflict in every file.
*Recommendation.* Whole dashboards for few homes: `every_feature` in both languages, `demo_home`, `one_room`. Each other
home compares only the views or cards it exists for.
*Done* (#379), in another way: every home's whole dashboard is still proven, but only `every_feature`, `demo_home` and
`one_room` have it as a file. The other 27 have the difference to one of them.

**B4 — Eight hand-written ways to send a message** (medium, a work package).
*Evidence.* `cave_heating` (`runtime.py:2755-2815`), laundry, bins, cooling, garage, batteries, weather warnings and
`ops/cave_ops/notify.py` each write the call of `script.cave_notify` themselves. They differ in what they do without the
script, in whether that fallback is guarded (cooling and garage: no), in a time limit (weather warnings only) and in
the fields they know. One new field (`later`) changed five integrations, the package, `cave_push` and `ops/`.
*Done first.* The two that lost messages (F5.6): a request for a reading counts as sent only once it was handed over, is tried
again and then listed; `cave` shows its message in Home Assistant when the script answers with an error (#344, #357).
*Recommendation.* One small module for the integrations, copied and held identical by a test, as `stored.py` is, with the
deliberate differences as arguments.
*Done.* [Work package 119](../work-packages/119-one-way-to-tell.md) (#381, #382, #395): `telling.py`, the same file in six
integrations. With `cave`, which stays outside Home Assistant and is held to the script's fields by a test, seven of the
eight senders are done. The garage door is paused and moves when it is taken up again.

**B6 — A new optional file has many places nobody checks together** (medium, a fix or a small work package).
*Evidence.* The table of work package 58 (`ops/cave_ops/integrations.py`, `ROWS`) made `apply` and the update uniform.
Beside a row, a file still needs a module in `ops/cave_ops/` (garage, laundry, parcels and batteries have 70 lines each,
the same but for the name), two properties in `paths.py`, an entry in `MOUNT_DIRS` (`state.py:89`), a text, the help of
`apply` and about eight lists in tests. #341 added the thirteenth row, and again a module and two properties.
*Cost.* A forgotten place is found only where a test happens to look.
*Recommendation.* The row carries the key and the file mode; validator, store and paths follow from it, and a module
stays only where it does something else. One test lists, for every row, the places where it is missing.
*Done* (#378). A new optional file is a row; nine modules and 26 properties are gone. A test names each place outside the
table where a row is still missing. It found places that had been forgotten.

**B7 — Nine schemas in two families that read YAML differently** (low, a fix per file; F1.3).
*Evidence.* Each `custom_components/*/schema.py` and `tools/lamps.py` has its own strict loader, and no test holds them
together. Heating, cooling, costs, garage and laundry keep `10:00` as text; batteries, bins, weather warnings and
parcels leave it to YAML, which makes a number of it. Two of the newer ones then ask for quotes, so nothing wrong is applied.
The drift the first report named is still there: the cooling's validator refuses what its integration accepts
(`cave_cooling/validate.py:48`, `runtime.py:121`).
*Recommendation.* One `strict_yaml.py`, copied and held identical, and one rule for times.
*Done.* The module, with batteries, bins, weather warnings and parcels on it (#374).
*Next:* heating, cooling, costs, laundry and `tools/lamps.py`, one by one; the garage door when it is taken up again.

**B9 — The demo home leaves out most optional blocks and files** (medium, a work package; F8.3).
*Evidence.* `sim/demo/heating.yaml` has none of the twelve blocks that `EVERY_OPTIONAL_BLOCK` in `tests/docs/contracts.py`
lists (window reminder, holiday, mould protection, guest mode, days off and others). Six of the thirteen optional files are
missing there today: batteries, cameras, weather warnings, household, parcels and TV.
*Cost.* No test runs these with a real Home Assistant, a real frontend and the whole stack before a release does.
*Recommendation.* Switch the blocks on, add the files that need no service outside, and let one end-to-end scenario read
their entities. Look at the wall time of the demo parts afterwards.
*Done* (#370). The demo has every block of `heating.yaml` and every optional file that needs no service outside; parcels and
weather warnings are left out with their reasons (`LEFT_OUT` in `tests/docs/contracts.py`). One scenario reads their
entities, and a test without Docker fails when a new block or file is in neither.

### Operations and pipeline

**C3 — An update is proved from the newest release only** (medium, a fix and a rule).
*Evidence.* The rehearsal's part `from-release` starts from the newest published release. From 23 to 26 December 61
releases were made and a server updates once a night, so it regularly jumps over many. Work package 62 needed two
releases in order: "A release that does all three cannot be installed in one update by a server whose release lacks the
new login" (`docs/operations.md:1417`). An update always chooses the newest release that has not failed
(`ops/cave_ops/commands/_releases.py:66-76`), and such a refusal is not remembered as failed, so the one before is never
tried.
*Cost.* A server that was behind at that moment does not get past it by itself, and the next change in two steps has the
same trap.
*Recommendation.* A tracked list of releases that must not be jumped over; `installable` goes to the oldest not yet
passed. Weekly, `from-release` starts from a release about 30 days old as well.
*Done.* The weekly run (#367) and the list (#371): `ops/update-steps.txt`, which a server reads from the newest release.
The oldest entry it has not passed is installed first, one release an update. The weekly run takes its bound from the same
file. A server whose installed release does not know the list still jumps.

**C7 — Leftovers in operations and pipeline** (low, a fix).
*Evidence.* Coverage was measured and had no limit (F9.7).
*Cost.* A module that no test ran showed only to somebody who read the report.
*Done.* `update`, `backup`, `restore` and `apply` go on when their SSH session drops, and so do `up`, `down` and `restart`
when they were started on a terminal; the time limit of the release check can no longer be swallowed (F6.3 and F4.3,
#363). `apply` says what it had stored when it
fails half-way (F6.5, #347); test files have names that say what they test (F9.5, #343); the rehearsal starts for
`compose.bluetooth.yaml` (F9.6, #343); the versions of uv, playwright and the Python 3.11 tools are held (F10.1, #343,
#347). `up` refuses while an update or a restore is pending, which is what F6.4 asked for, except where the update only
waits for the owner or for a service that does not start (#358).
A floor per package fails the pipeline, and so does a module that no test runs (F9.7, #377). The tests of the garage
door's `kinds.py`, which F9.7 asked for as well, wait while the door is paused.

### Documents and process

**D3 — Low findings left "to the package that next touches the part" were not done** (medium, fixes).
*Evidence.* At the commit 23 of the 34 low ones were open and two partly done, although their files were changed up to 46
times. `CLAUDE.md` does not mention the report, so an implementer does not know that his file has a finding.
*Done.* Most, since then (#343, #344, #347, #352, #357, #359, #363, #364, #374, #377).
*Next:* the one that is left and the one done partly have their next step in [the table below](#the-first-reports-findings). A later report uses
the states of this one.

**D4 — The concept grew by 77 percent in two weeks** (medium, a work package; F11.1).
*Evidence.* `git show <commit>:docs/concept.md | wc -c`: 481,215 at the first review, 852,019 at the commit, 910,625 now.
The sections under **Reads:** add up to 237 kB for WP107, 332 for WP111, 643 for WP103. The rules of a room's features name
each other, so each new one changes the others' sections. About an eighth of the file tells how something came to be.
*Cost.* Every package on the heating pays it twice, implementer and reviewer, and the more there is to read, the
likelier a clash between two features is missed.
*Recommendation.* No reform of the whole file. (1) One table in section 5.3 with a row per feature and a column per thing it
can touch (target, window pause, correction, pre-heat's learning, messages, costs, the end of a holiday, guest mode), so
that a new feature reads the table and then only the rows it meets. (2) History goes out, sources move to the guides that
use them, and "What the owner still decides" loses what is decided.
*Done.* The table (#376): concept section 5.3, "What each feature touches". A test holds its rows and their order to the
controller's list.
*Next:* (2), as a pull request that changes no rule.

**E2 — One rule for texts, written in several modules** (medium, a work package).
*Evidence.* Several modules each have functions of their own for how a text is shown.
*Cost.* A new package has to choose one of them, and a change to one has to be made in the others by hand.
*Recommendation.* One module with named rules, copied and held identical by a test, as `hiding.py`, `language.py` and
`stored.py` are.
*Done.* `shown.py`, the same file in seven places, with a rule for each purpose (#383, #387, #389). What cannot call it, the
templates and the cards, is compared with it by tests. The concept's section 6 says which text takes which rule; the
notices and the generated dashboards follow it for what comes from outside (#389, #392).

**F6 — How a changed unit reaches the server** (low, a decision).
*Evidence.* An update installs no systemd unit; the provisioning does, by hand. `cave status` and `cave watch` name what differs
(work package 59).
*Cost.* An improvement of a unit waits until somebody runs the provisioning.
*Next:* the owner decides whether it stays so. A wrong unit is harder to roll back than a wrong release, which speaks for it.

## Left

**F3 — A waiting time before the nightly install.** The recommendation was that the nightly run installs a release only
after a set time and says beforehand what it will install. The owner decided against it.

## Done

| Finding | What holds now |
|---|---|
| A1 | What a feature is told, its first reading and every entity's display go through the guard, each on its own (`features.py`, `hears`, `heard`, `read`) |
| A2 | What fails for ten minutes is named in one repair notice (`failing.py`). A presence that cannot be read counts as somebody at home. The notice does not turn the update's health check red: the owner's decision, recorded in [work package 113](../work-packages/113-heating-guard.md) |
| A3 | A turn at the dial counts from what the thermostat showed |
| A4 | The minute's check hands a clock step to every part that keeps moments in memory (`clock_step.py`) |
| A6 | `Feature.after` declares the order, and a test holds the list to it |
| A7 | The test of every combination knows the pre-heat, the holiday, its warm-up and the mould protection |
| A8 | The outdoor temperature and the "Dry air" hint store their running day through one checkpoint, not at every report |
| A9 | After a day without a reading one repair notice names the calendar, since about when, and what the heating does meanwhile. The owner decided on 27 December 2026 that an old reading goes on counting. The reasons are held by a test, and a lost connection is no refusal any more |
| B1 | Each of the five sensors has its own trigger block; one that stops says "Check not working" |
| B2 | The loaded files are one frozen record, passed by name. An error while making one file's cards leaves out only those, with a notice in their place and, after an update, one in Home Assistant. A list with an entry per file was not made: loading, card, section and wall differ in shape and order, and it would have moved code without making it shorter |
| B5 | The docstrings name no copies; the tests of `language.py` and `stored.py` find them by glob |
| B8 | A room may be called `garage` or `costs`; every reason of the heating is counted or left out by name; the cooling refuses a `heating.yaml` of an unknown version |
| B10 | Concept section 2 says what goes into YAML and what into Python. The notification package and the TV's two long automations stay until they are changed and are no pattern. So two rules stay written twice, in the package and in Python: which weather warnings hold a message back, and which batteries count |
| C1 | A newer release is installed over an unhealthy one, with the same checks and way back; `cave update --back` returns to the release before; the rehearsal's part `repair` does both. Two levels of health, "the heating runs" and "everything runs", were not built |
| C2 | Every row's real validator runs as `apply` and the update call it. The rehearsal puts every optional file in place and checks after the updates, the rollback and the restores that each is loaded and that each integration's store is what it was; the update from a published release stays the home without options. Left out: the part `repair` and the parts after `restore` run without the files, and what asks a service outside (the pollen, the city's form, a real mailbox) is not in the rehearsal's files |
| C4, F1 | A pull request fails only for what it brings; `main` is scanned daily. Every finished scan of a pull request since was green, up to this document |
| C5 | The causes in the last hundred runs are fixed or were already, each at its place, with one helper for waiting; downloads and the rehearsal's packages are tried again. Two that happened once are left: a registry's limit and a download that stalls. The rule for a red push is in [the work packages](../work-packages.md) |
| C6 | The ARM64 run starts for a pull request that changes what can differ by processor, and once a week; no push to `main` runs it and no release waits for it: the owner's decision of 28 December 2026. The recommendation was to keep two of its jobs in the release. A push to `main` takes about 57 runner minutes less, of about 200 |
| C8 | A job compares the pin with the newest release each Monday and keeps one issue about it |
| D1 | Concept section 10.1 has one table of what leaves the home and one of what comes in; a test asks for a row for every new variable, host and file |
| D2 | The rehearsal restarts the machine with the internet cut off and changes a room's target. Its home has no integration that asks outside, so a start that waits for one is still only in the hardware checklist (6.10) |
| D5 | `CLAUDE.md` describes the three parts of the tests and where a check goes |
| D6 | The script reads the keys of `care` and names what it does not see. That a key named only in a sentence can vanish unnoticed is a known limit |
| D7 | The sentences are corrected, and the two "written once" rules replaced by the ones that hold |
| E1 | `docs/security.md` has a row for each source outside the system: who can write to it, what it can change at most, what bounds it |
| E3, F5 | Every container drops all capabilities, adds back only those it needs and can gain none; all but Home Assistant's have a read-only root |
| E4, E5 | Both advices stand where the reader sets the thing up; one section on the locked phone, linked from the guides |
| F2 | `cave watch` alerts when a newer release has waited for three days, or nobody could look for one for three days |
| F4 | [When a secret leaks](../when-a-secret-leaks.md): the urgent steps, then a table of every secret; a test asks for a row for each new one |
| F7 | The review dates are spread over eight Mondays; Home Assistant's patch release was taken eight days after it appeared |
| F8 | The checklist has a line for the verdict and the commit that was read |

**Also stricter since the commit:** an integration that asks Home Assistant for FFmpeg gets a command that ends at once (#336);
the mailbox's IMAP actions are for administrators (#339); an answer from the phone counts only for what was asked, and
devices are entered by their address (#342); the backup copies and checks databases without root, and a release dated
ahead counts as none (#350).

## What proved right and must stay

- **One pure decision table.** Six packages added a condition or a row, and none a second place that decides. 2,304
  combinations were crossed in a probe, and no bound broke.
- **Warm-ups are targets, not modes**, so nothing has to be put back after a failure; "On our way" ends by the time alone.
- **`stored.py`:** an unreadable part costs only that part, and the file is kept.
- **No integration imports another.** Entity IDs are the contract, and the pipeline checks them both ways.
- **Identical copies held by a test** instead of a shared package: nine integrations without one drift.
- **The persistent notification first, the phone's copy by an event**, and `cave_push`'s list on disk.
- **One table for the optional files** (`integrations.ROWS`), and an invalid file never touches another's applied copy.
- **The generator** is deterministic, makes everything before it writes anything and checks its output against a list.
- **The update's record before each step**, the recovery that reads it, a snapshot put back by renaming, and restarting only
  what a release changes.
- **The rehearsal's parts** `power-cut`, `update-broken` and `from-release`, which no test with fakes replaces.
- **A release per merge.** It costs nothing beyond the runs and a small release is easy to blame. What it lacked was a way
  back (C1, done since), not a slower rhythm.
- **Alerts outside Home Assistant**, and the monthly test that reads the outside copy back instead of trusting the upload.
- **A closed vocabulary leaves each parser** (parcels, weather, bins), and no message says that nobody is home.
- **The door's rules sit in the controller:** whatever asks for the cover meets them.
- **Each optional service outside is off until set up**, and no control path uses one.
- **`Reads:` lines and one file per work package.** Of 13 packages compared, the line named nearly every section they changed.

## Read without a finding

- **Heating:** daylight saving; a downgrade after a rollback; evaluations that would ask for another without end; the mould
  protection together with a holiday, away and the correction. #334 (the full warm-up) was read before its merge and fits.
- **Integrations:** `cave_update`; `cave_push`; the runtimes of parcels, bins and batteries; the history package;
  `tools/plan.py`; the texts' table. The cards were read, not run in a browser.
- **Operations:** the provisioning and the order at boot; the lock; retention and room for backups; the outside copy;
  `release.yml`; `ci-ok`; the device matrix.
- **Documents:** no reference to a section of the concept that does not exist, no work package in a wrong state.
- **Not judged:** whether the simulators are right about the hardware (work package 60), and what only the owner's devices
  show ([hardware acceptance](../hardware-acceptance.md)).

## The first report's findings

The first report is a record of its day and stays as it is; this table says what became of its 47 findings. 43 are done,
three partly and one is open.

| Finding | Now |
|---|---|
| F1.1 The features have no interface | done: the hooks and the guard (WP57, #352), the wiring as A5 (WP118) |
| F1.2 Optional integrations written out in each command | done: WP58 (#233) |
| F1.3 The schemas' scaffolding | partly: four of the files (#374); the rest is B7 |
| F1.4 The costs' own list of reasons | done: #344, #347 |
| F1.5 A corrected reading's source | done: WP63 (#327) |
| F2.1, F2.2 Names outside the contract sections | done: #308 |
| F2.3 Two statements of section 4.5 | done: #347 |
| F3.1 A stored file the code cannot read | done: #187, #202 |
| F3.2 The state written after every evaluation | done: #352, #359 |
| F3.3 Records read without a check of their shape | done: `update.json` earlier, a damaged record of a stop no longer silences the watch (#347) |
| F3.4 An unreadable snapshot manifest | done: `read_manifest` in `_update_state.py` |
| F3.5, F3.6, F3.7 Backup, restore, the Compose override | done: #182 |
| F4.1 Stored moments believed after a restart | done: #186, #190; while running #352 |
| F4.2 The insights' gap | done: #186 |
| F4.3 The release check's time limit can be swallowed | done: #363 |
| F5.1 "Healthy" does not see a failed set-up | done: #171, #176, #178 |
| F5.2 Shared paths without a guard | done: #187, #228, #352 |
| F5.3 Any error of a command counts as a refusal | done: #359, for a lost connection |
| F5.4 The holiday acts on the calendar as last read | done: #364. The owner decided that an old reading goes on counting |
| F5.5 The cooling's reader of `heating.yaml` | done: #344 |
| F5.6 Two notifications are lost | done: #344, #357 |
| F6.1 The pre-check writes to the live state | done: #181 |
| F6.2 Provisioning in step with the release | done: WP59 (#219) |
| F6.3 An update dies with its SSH session | done: #363 |
| F6.4 `up` during an interrupted update | done: #174 |
| F6.5 "Nothing was changed." | done: #347 |
| F7.1 When `version` changes | done: concept section 5.1 |
| F7.2 A value of `.env` is checked only where it is used | done for the one that mattered: `check` and `status` say when `CAVE_AUTO_UPDATE` is not understood (#347) |
| F7.3 The version of `costs.yaml` | done: #347 |
| F8.1 A room called `garage` | done: #344, by telling the sensors apart, not by refusing the id |
| F8.2 Names typed again | done: WP61, `tests/docs/contracts.py` |
| F8.3 Features missing in the demo | done in #370, as B9 |
| F9.1 A step passes when every test is skipped | done: an unknown `CAVE_E2E` is refused (#347) |
| F9.2 The FRITZ! simulator's open points | partly: the recorder is built (WP60, #229). Next: recordings from a real box |
| F9.3 The rehearsal failed and nothing recorded why | done: a failed image pull, found from the log in [#170](https://github.com/oxydonth/cave_system/issues/170); the pull is tried again since #172 |
| F9.4 One image is pulled by a test | done: #347 |
| F9.5, F9.6 Names of tests, a path of the rehearsal | done: #343 |
| F9.7 Coverage has no limit | done: #377, as C7; the garage door's tests wait while it is paused |
| F10.1 Versions held by nothing | done: #343, #347 |
| F10.2 A boolean from `async_setup_entry` | open: Home Assistant still allows it to custom integrations. Next: with the next monthly version, in the pull request that raises the pin |
| F11.1 The planning documents' state and size | partly: state, files and contracts (WP61); the size is D4, step 2 |
| F11.2 The document check's roots | done: #347 |
| F11.3 Small disagreements | done: #347 |
