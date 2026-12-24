# WP52 — Architecture review

**State:** built (#164).

**Depends on:** —

**Implementer:** Fable 5.2, extra-high. **Reviewer:** Opus 5.5, high. **Why this level:** It changes nothing the system runs and judges everything: fifty packages were each reviewed against their own section and never against the whole, so its worth is in evidence that a second reader can reproduce, and in telling what to leave alone

**Goal.** One independent review of the whole system as it is built says where the architecture holds, where the code has moved away from the concept, and what should change before more is built on it. Every finding has evidence and ends as an issue, a later work package, or a recorded decision to leave it.

**Background.** Asked for by the owner on 11 December 2026. In four weeks about fifty work packages were built, each reviewed against its own section and never against the whole. The parts that every package added to have grown with them: `custom_components/cave_heating/runtime.py` has about 3,500 lines, the schema about 1,500, and five integrations, the `cave` command, the generator and the notification package now share rules that were written for one of them. This package changes nothing the system runs. It reads `main` at one commit, which the report names.

**A weakness that still works: the rule for work packages 52 to 54.** A finding that someone could use against a running server, the repository, the owner's account, the home or the people in it (a way to open the door, or to tell when the home is empty) is not written into a report, an issue, a pull request, a commit message or a workflow's log while it works.

- It is recorded in a draft security advisory of the repository, which only the owner and those he adds can read (`SECURITY.md`).
- Its fix is a pull request of its own. The repository is public and `main` takes a change only through a pull request with `ci-ok` (the temporary private fork of an advisory runs no workflows), so the fix and its test are public from the moment they are pushed. Therefore the fix is finished and reviewed before it is pushed to a public branch, in the advisory's temporary private fork (a review works there, though no workflow runs) or, for work package 54, in its private copy; and its pull request says what the change makes stricter, not how the weakness is used. From that push on, the fix, its test and the logs of their runs are public, and nothing else is until the release is installed.
- The owner is told before the push. He installs the release with the Install button as soon as the pipeline has made it, or decides to let the night's update do it.
- The advisory is published, and the reports gain the detail, once the release is installed.

**Waits for:** nothing.

**Deliverables**

- **The report**, a new document `architecture.md` in a new directory for reviews under `docs/`: the commit it read; a map of the system as built (the components, who calls whom, what is stored where, what crosses which boundary), compared with concept section 4; the findings; and what proved right and should stay, so that a later change does not undo it.
- **The areas**, each with its findings or with "read, nothing found" and what was read:
  1. The integrations' structure: the decision table and the runtime of `cave_heating`, its modules per feature, `cave_cooling`, `cave_costs`, `cave_garage` and `cave_update`; what they share and what they repeat.
  2. The contracts: every name of concept sections 4.1, 4.2, 4.4, 4.5, 5.1, 5.2, 13.5, 14.5 and 15.9 against the code, and every entity, key and variable of the code against those sections, as a table made by a script.
  3. State: every file and store, its format, its version, what a damaged one does and what a restore brings back.
  4. Time: clocks, timers, restarts, daylight saving and clock steps, which several fixes of December 2026 were about.
  5. Failure: what can stop a room's heating, whether every optional feature is kept from doing so, and what the owner is told.
  6. Operations: the `cave` command, the update with its rollback and recovery, backup and restore, the provisioning, the units and the watch.
  7. Configuration: how `heating.yaml` and `.env` have grown, their validation and defaults.
  8. The dashboard generator and the notification package, whose logic lives in templates.
  9. Tests and pipeline: what each level proves, what is proved twice, how long it takes, what flakes, how far the simulators can be trusted, and what only hardware shows.
  10. Dependencies: the pinned Home Assistant and its client libraries, and the way to the next version.
  11. Documents: the size of the concept and of this file, and where a guide and the code disagree.
  12. Trust boundaries and data flows, as a diagram and a table: which part trusts which input. This is the map work package 54 starts from; it is not a test.
- **The script of area 2**, the one file of code this package adds: a new script beside the document check in `tests/docs/`, which prints the table from the concept and the code, with a test there on a made-up concept and a made-up module. It is not in `tools/`, which Home Assistant's container mounts and whose changes start the server rehearsal. The report gives its command. Nothing else calls it: whether it becomes a check of the pipeline is one of the review's recommendations, not part of this package.
- **Each finding** has an identifier, its area, its evidence (a file and line, or a command and its output), what it costs or risks, a recommendation, a size (a fix, or a work package) and one of three severities that the report defines.
- **What follows from it.** Every finding of the two higher severities gets an issue, an outline under [Later work packages](../planning-history.md#later-work-packages), or the sentence "left as it is, because". Apart from the script, no code changes in this package.
- **Weaknesses an attacker could use** follow the rule above; the report gives their number and area only.

**Acceptance**

- The report covers the twelve areas, and each says what was read.
- The reviewer reproduces, on the named commit, the evidence of every finding of the highest severity and of at least a third of the others, chosen by the reviewer.
- No finding is without a recommendation and a size; every finding of the two higher severities links its issue, its outline or its decision.
- The table of area 2 can be made again with the command the report gives, and the script's test fails when a name is missing on either side.
- The report holds no private value of the owner, nothing about his presence, and no description of a weakness that still works.
- The pipeline is green.

**Paths:** the new report under `docs/`; the new script and its test in `tests/docs/`; this file, for the later work packages the review outlines. Nothing else.
