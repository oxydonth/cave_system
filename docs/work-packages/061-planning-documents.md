# WP61 — The planning documents' state and size

**State:** built. Open: the reading rule in `CLAUDE.md` (question 1) waits for the owner, and `CLAUDE.md` still has its own list of the contract sections. Planned on 24 December 2026; the owner approved the package on 22 December 2026 (findings F11.1, F2.1, F2.2 and F7.1 of the [review](../reviews/architecture.md)). Four pull requests, one after the other, each useful without the next. A builder reads this head and the block of his step.

**Depends on:** 52

**Reads:** 4, 4.2, 4.4, 4.5, 4.6, 5, 6, 13, 14, 15, 17.4, 18.4; step 3 the whole concept

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, who runs the proof of the step himself and reads by hand only what the proof lists as changed. **Why this level:** Mostly moves that a script proves, but what a move loses here nobody misses until it is needed

**Waits for:** nothing.

**Goal.** Whoever works here reads the rules that hold for all, his own package and the sections it names, not two megabytes. What the concept says is built, unless it says otherwise. A name that only the code or only a contract has fails the pipeline. Two packages in flight rarely change the same line.

**Is it worth it?** Step 1 clearly, step 2 yes, step 3 yes but less, step 4 once, for what is wrong today. Measured on the commit this plan was written on:

| | Today | After |
|---|---|---|
| Read before a package starts | this file, 995 kB, and the concept, 811 kB | the rules, 11 kB; the package's own file (median 7 kB, largest 42); concept sections 1, 2, 5.6 and 10, 28 kB; the sections the package names, from 4 to 285 kB for work packages 80 to 102 (question 1) |
| Merges in the history in which the two sides changed this file differently | 42, of which 9 stopped in a conflict | replayed with one file per package: 1. The other eight were in the diagram, the table, or where two new sections met |
| The same for the concept | 56, of which 18 stopped, with 222 kB of text inside the conflict marks | replayed with step 3 and without the lists of changes: 12, with 120 kB, small enough to read. The sentences alone (D14) give 16; most of the gain needs the lists of D15 |

**Background, read in the documents, the tests and the code**

- **State.** The concept's head still says "Proposed, third revision", and sections 13, 14 and 15 say that nothing of them exists until it is merged. All are built. In this file 15 merged packages say "in review", 93 says "planned", and 89 waits for a go-ahead, though both are merged: what has to be corrected after the merge is not.
- **Lists kept by hand in several places are already wrong.** "Healthy" in 4.5 does not name `cave_batteries` among the integrations whose entry is asked for, which `ops/cave_ops/health.py` asks; "Paths in the Home Assistant container" lacks `cave_laundry` and `cave_parcels`, which `compose.yaml` mounts; 4.2 names five of the eleven integrations. The list of contract sections exists four times, in `CLAUDE.md`, here, in the pull request template and in `tests/docs/contracts.py`, and no two agree.
- **The contract script no longer runs.** Since the wall's fonts came (#269, a day before this plan) it stops with `UnicodeDecodeError`; nothing calls it, so nobody noticed. Repaired, and with every integration and file added, it finds these names in no contract section: 19 keys of `heating.yaml` (13 of `timing:`, six of `summer_hints`), the action `CAVE_LAUNDRY_CARE`, `input_boolean.cave_lived_in_pause`, six helpers `input_text.cave_notify_...` and the two attention sensors.
- **The lines that every package changes** are a few table rows: in the last 80 commits that touched the concept, "State" of 4.2 changed 14 times, "Validator" 12, "Home description" 11, `apply` of 4.4 10, "Healthy" 8. A table row has to be one line.
- **What must stay as it is.** About 1,200 places in code and tests say "concept section 5.10" or the like, and the guides link to the headings. So no section gets another number or heading, and the file stays where it is.
- **GitHub** renders Markdown "generally less than 2 MB", and shows at most 1 MB of a pull request's difference ([repository limits](https://docs.github.com/en/repositories/creating-and-managing-repositories/repository-limits), read on 24 December 2026). So step 1 is reviewed locally.

**Decisions, with what was left out**

- **One file per work package, no overview kept by hand.** A generated table would be the same line for two packages again; an archive for finished packages would move files and break links for nothing.
- **The diagram of the packages goes.** Nobody can read its 127 arrows, and every arrow but three is in the table's column "Depends on" (25 and 83 for 87, 30 for 89: they go into those heads).
- **Only what is not built is marked in the concept.** The outline's line per section with "last changed by" is one more line every package has to change, soon as stale as the states above; `git log -L` knows it.
- **The history of changes does not belong in the concept.** It is in the pull requests and in git. What is there today is kept unchanged in one closed file of about 35 kB (decided on 24 December 2026).
- **The concept stays one file.** Splitting it takes no conflict away (git merges by lines, not by files) and changes 72 links in the other documents. To be looked at again at 1.5 MB.
- **No tables of all keys with their defaults, except `timing:`.** Of 325 keys 172 stand only in sentences, which hold their range and their reason. Rewriting them by hand is where a rule gets lost, and no script could prove that none was. A new optional file or block gives its keys as a table headed "Key", as 17.4, 19.4, 22.5 and 23.3 do.
- **Not checked, as today:** the ports of 4.1, the keys of the JSON records of 4.5, the keys of `plan.yaml` (no contract section has them), and the defaults outside `timing:`.

## Step 1: one file per work package

- **D1 The files.** A new directory `work-packages/` in `docs/`, one file per package, `061-planning-documents.md`: three digits, and words from the title. The heading is `# WP61 — ...`; the headings below move up accordingly.
- **D2 The head.** Below the heading, one line each: `**State:**`; `**Depends on:**`; `**Reads:**`, the concept sections the package touches or has to respect; `**Implementer:**` with the reviewer and "Why this level". They come from the overview's row, for 57, 59 and 60 from their text. `**Reads:**` is required for `outline`, `planned` and `partly built`, not for what is built. "Depends on" begins with package numbers and commas; after a semicolon free words follow (`38, 73; step 1 of 84`); or it is `—`.
- **D3 The state** begins with one of `outline`, `planned`, `partly built`, `built`, `dropped`; the words that stand there today follow it. **It is written by the package's own pull request, as it is true after the merge**: never "in review". The pull request's number may follow, but is not required: it is not known when the state is written, and the subject on `main` has it. For the move the states are taken from those subjects, not from the text.
- **D4 `docs/work-packages.md` stays** as the way in, at its path: how a package is delivered, the definition of done, "Shared files", D1 to D3 as the rule for a new package, and nothing that a package has to change. It gets two rules more: search the concept for every entity, key, command and variable you change; and whoever writes or reviews a plan reads more than its `**Reads:**` line, because he judges whether it is complete. The seven links into this file, in `docs/hardware.md`, `docs/bluetooth-sensors.md` and `docs/reviews/`, go to the new files, and so does the comment in `sim/cave_sim/fritz/cycles.py`.
- **D5 The closed file.** `planning-history.md` in `docs/` receives, unchanged and marked as closed on the day of the move: the two long paragraphs of this file on what each package is and which ran beside which, and the introductions of "Later work packages" and of 57 to 61. Step 4 adds the concept's lists; then nobody adds to it.
- **D6 The check**, `packages.py` in `tests/docs/`, with a test: every file has the head of D2, the number in its name and its heading, exactly one heading of the first level and none skipped below it; no number is there twice; the packages before the semicolon and the sections under `**Reads:**` exist. Two plans that take the same number are so noticed at the second one's rebase. Run by hand it prints the overview, `--open` only what is not built. Work package 33, which never had a section, gets a file with nothing but its head, so that its number does not look free.

**Proof.** The script that splits also puts together again (headings down, links back, heads off), and the result is byte for byte the old text from "WP1" to the end; the table made from the heads has the old table's cells; the closed file has the rest. A wrong level or link, which the way back cannot see, fails D6 or the link test. The script prints what differs, and the pull request lists it: the states, the cells of "Depends on" in their new form, the three dependencies above, the file for 33, and the new `**Reads:**` lines, which the reviewer judges by hand. The script stands in the pull request's description, not on `main`: only a late branch needs it again.

## Step 2: the contracts are checked

- **D7 It runs again and covers everything.** `tests/docs/contracts.py` skips a file that is not text, and reads the files and integrations it misses today: `laundry.yaml` (17.4), `lamps.yaml` (18.4), `cameras.yaml` (20.4) and `tv.yaml` (23.3) with their validators in `tools/`, `cave_laundry` and `cave_push`, and section 4.6. The run of the integrations gets the demo's `laundry.yaml` and `bins.yaml` too.
- **D8 What is proven.**
  - *Code to concept:* a Compose service, a `cave` command, a variable, an entity, an action, and a key of a home file that the code has stands in a contract section.
  - *Concept to code, every name that is surely one:* the same kinds, and the keys in a `yaml` block or in the first column of a table headed "Key". A word in a sentence is matched and never reported as missing, whether or not it has an underscore: today's rule would need a list of 33 values that are no keys, such as `turn_on`, and a longer one with every package. The price: a key the code lost is not noticed if only a sentence has it.
  - *An entity that exists only with a block* is seen only if the run has the block. So it stops when a top-level key of `heating.yaml` is neither in the demo's file nor in its list `EVERY_OPTIONAL_BLOCK`; `leaving_note` and `summer_hints` are added to it now.
- **D9 Exceptions** are a list in the script, each with its reason: the command `help`, the state `cave_push.ready`, and the six variables that only the host scripts' tests and the simulator set. One that is no longer needed fails too.
- **D10 The names that are missing** are added to the concept: in 5.1 a table of the `timing:` keys with their defaults as the file writes them (F2.1), and the six keys of `summer_hints`; `CAVE_LAUNDRY_CARE` in 17.4; `input_boolean.cave_lived_in_pause` in 18.4; `CAVE_POWER_GUARD_LOW`, which `docs/operations.md` tells the owner to set, in 4.2 as a sentence below the table of `.env`, because it is set in the service's drop-in; a new subsection 6.2, "Names the parts share", with the notification package's helpers and the attention sensors (F2.2). A test reads the table of `timing:`: its keys are the fields of `Timing`, and the heating's own validator makes of it the same as without the block. The sentences of section 5 keep the same defaults, where they are read; the test compares each "`key` (30 minutes)" with the table. Every key has at least one such sentence, or the test fails; `confirm_timeout_slow` is put into that form.
- **D11 One list of the contract sections,** at the head of the concept, one line each: the 16 of `CLAUDE.md` and 4.6, 6.1 and 6.2. The script reads it there; `docs/work-packages.md` and the pull request template point to it, and `CLAUDE.md` with question 1. Until then the list marks 4.6, 6.1 and 6.2 as "read by the check"; they become contract sections with the owner's answer.
- **D12 The rule for `version`** in 5.1 (F7.1): a new optional key keeps the version. A file that was valid stays valid, or the version changes with a converter. For `heating.yaml` that has no exception, as 5.1 says today. An optional file may instead be refused with a message that says what to do, as `plan.yaml` of version 1 is by `apply`; its applied copy still passes.
- **D13 Where it runs.** `--check` ends with 1 at a difference. A test in `tests/docs` calls it in a process of its own, with a limit of 60 seconds; it takes about 7. The job `lint` runs `tests/docs` already, also for a pull request that changes only Markdown, so no workflow changes.

**Proof.** Take a name away on each side, for each kind: the check names it. The script's tests do this on a made-up concept; the pull request shows it once on the real one.

## Step 3: one sentence per line

- **D14 The form.** In `docs/concept.md` a line of more than 200 characters outside tables and code is broken after each sentence. A single line break shows as a space. Not after a digit, so that no "3." begins a numbered list, and not inside a code span.
- **D15 The three tables whose rows every package changes** become lists with the same words in the same order: 4.4, 4.5, and "Code" and "State" of 4.2. `- **Healthy.** Every container ...`, one sentence per line. The tables of rules (W1, P4 ...) and of entities stay: their rows are changed by one package at a time. The column "Work package" of 4.4 goes, as the other lists of changes do. The check of step 2 then reads the commands from the list.
- **D16 It stays so.** `sentences.py` in `tests/docs/` has a test that names the line which breaks the form and the whole command that repairs it (`--write`). The same test fails when a sentence of more than 120 characters stands twice in the concept, which is what a merge gone wrong leaves behind. Over the last 150 versions it would have failed once, and rightly.

**Proof.** Both versions rendered with `markdown-it-py` (in `uv.lock` already) give the same HTML for D14, and for D15 the same text without its tags, but for the tables' headings and that column. Tried on today's concept for D14: 4,573 lines instead of 2,881, the same HTML, a second run changes nothing, `tests/docs` passes.

## Step 4: the concept says what is, the only step written by hand

- **D17 The head** says that the document describes the system as it is built, and that what is not built begins with **Planned (work package N).** The owner's decisions and the first status move to the closed file; the date goes.
- **D18 The openings of 13, 14 and 15** lose "until they are merged, nothing of this section exists". What really is not built (work package 31 in 15.3, and whatever a search for "planned" and "will" finds) gets the mark of D17. The check of step 1 fails when a mark names a package whose state is `built` or `dropped`.
- **D19 The lists of changes** in 4.5 ("Work package 100 added ...", three paragraphs) and the one at the end of 4.6 move to the closed file. Two things in them were found that hold today and are said nowhere else; the proof shows whether there are more. They go into the entries they belong to: that a memory of the watch from before a key counts it as not yet set, and what `cave_update` makes of a release file without `restarts`.
- **D20 One table of the optional files** in 4.5, sorted by name: file, who reads it, what it is judged against, whether "Healthy" asks for it, whether the demo has one, its section. "Home description", "Validator", "Healthy", "Paths in the Home Assistant container" and 4.2 then say once what holds for every file, and point to the table; what holds for one file only stays as a sentence. A test compares the table with `ROWS` in `ops/cave_ops/integrations.py` (file, component, `needs`).
- **D21 The diagram and the layout of section 4** get one box "optional integrations", one for the services outside that a home may ask, and one line for `custom_components/`: no lists.

**Proof.** The sentences of the old and the new concept as two sets: what is missing and what is new is printed, and the pull request gives for each missing one the place where it now stands or why it was wrong. The reviewer reads that list. From then on nobody writes "work package N added ..." into the concept.

**`CLAUDE.md`**, for the owner to see. Step 1 adds "and your package's file" with the path of the new directory, and nothing else. The rest waits for question 1 and is a small pull request of its own; no step needs it.

**Branches in flight, and what can go wrong**

- **Step 1** starts when no open branch changes `docs/work-packages.md`. A late one runs the split script on its own version and on the version it started from, and then merges file by file, so that its changes to other packages' sections are not lost either.
- **Step 3** likewise for the concept, with `sentences.py --write` and the script that made the lists of D15, which stands in that pull request's description.
- **The guard before a push** looks at new lines, and a moved line is a new line. If it stops, the builder stops: no push, no proof output, no word of it in a commit or a pull request. He tells the owner privately, who decides how the value is removed. The guard is never bypassed.
- **A closed file is taken for a rule.** Its first line says that it is not kept up to date and that the concept holds. `git blame` ends at the moves; `git log -S` still finds a sentence.

**Security and privacy.** Nothing new is written about the home. Only documents, tests and one comment change, so nothing that runs at home differs.

**Acceptance**

- Per step its proof, run again by the reviewer.
- Every relative link in every Markdown file leads to a file and a heading that exist (the test that exists), and no heading of the concept is gone.
- Each new test is shown to fail for each fault that D3, D6, D8 to D10, D16, D18 and D20 name, in the table of `timing:` also for a missing row and for a sentence that disagrees.
- `make check` passes; no file outside the paths below changes.

**Paths**
- **Own:** the new directory and the closed file in `docs/`; `packages.py` and `sentences.py` in `tests/docs/` with their tests; `tests/docs/contracts.py`, `tests/docs/test_contracts.py`.
- **Shared:** `docs/work-packages.md`, `docs/concept.md`, `CLAUDE.md`, `.github/PULL_REQUEST_TEMPLATE.md`; for links or a path only `docs/hardware.md`, `docs/bluetooth-sensors.md`, `docs/reviews/`, `README.md`, `sim/cave_sim/fritz/cycles.py` and the other tests in `tests/docs/`.

**Size.** Steps 1 and 3: a script of about 100 lines each. Step 2: about 150 lines of Python and 60 of the concept. Step 4 removes about 20 kB and writes about 5.

**Open question for the owner**

1. `CLAUDE.md` tells everyone to read both documents whole before changing anything. May it say instead: read `docs/work-packages.md`, your package's file, and of the concept sections 1, 2, 5.6 and 10, the list of contract sections and the sections under your package's **Reads:**, and search it for every name you change? *Default: yes. "How a work package is delivered" then says the same, and the two lists of contract sections in `CLAUDE.md` point to the one of D11. Until then the rule stays, and little reading is saved.*
