# WP117 — Faster to a merge

**State:** built on 28 December 2026, both halves in one pull request, which saves a round of the checks.

**Depends on:** 17, 33

**Reads:** 4.6, 8

**Implementer:** Opus 5.6, high. **Reviewer:** Opus 5.6, high, who looks for a check that got lost or weaker, for a part that stands on a state its machine no longer has, and for a green verdict over a part that ran nowhere. **Why this level:** Pipeline structure, where a mistake lets a broken change through unseen

**Goal.** A pull request is merged sooner, and not one check is lost or weakened.

**Background.** Measured on 28 December 2026 over 60 pull requests and 500 runs since 24 December 2026:

- A pull request takes a median of 49 minutes from its opening to its merge, and is merged 1 minute after its last check. The checks are the waiting time.
- `ci-ok` takes about 19 minutes, 16 of them the longest part of the demo's scenarios.
- The server rehearsal ran on 37 of the 60. It took 25 minutes until it began to use every optional file, and 47 since, in one line on one machine beside the watch's (32 minutes, on a pull request only when what it tests changes). A push to `main` waits for both before its release.
- The minutes of that line: setup 4, `backup` 1.7, `update` 4.2, `update-broken` 2.7, `restore` 6.2, `reboot` 1.1, `unplugged` 1.1, `power-cut` 2.2, `update-button` 7.3, `down-up` 0.6, `repair` 13.6, `offsite` 1.1, `from-release` 1.1.

**First half: the rehearsal**

1. **Three machines instead of two.** `updates and restores` keeps the long line, `the Install button and the repair` takes `update-button` and `repair`, `the watch` stays as it is. Each of the first two takes about 26 minutes or less, so neither is longer than the watch.
2. **A new part `used-home`** makes the home that `update-button` and `repair` stood on, by the commands that make it on a server: every optional file, a newer release installed at night, the state moved to another directory by a restore, the optional files taken out again, a release that failed and one never tried. It takes about 3 minutes.
3. **`down-up`, `offsite`, `from-release` and `from-older-release` stay behind the updates, restores and power cuts,** so that they still meet a home with a past. The full list of alerts, the listing of the images and the search for the alert URL's token in the journal are checked in `down-up`, as before, and at the end of `repair` as well.
4. **One wait is shorter:** in `repair` the update that does not repair the stack has `--timeout 120` instead of 300. Its way back ends at a release whose heating cannot start, so it always waits the whole time, and what it waits for comes after 10 to 14 seconds.
5. **The workflow's repeated steps are written once** and named (YAML anchors); every job still shows each of its steps.

**Second half: the pipeline**

1. The demo's scenarios run in four parts instead of three, since the longest part decides when `ci-ok` is there.
2. The parts of the test suite are balanced anew from measured times.
3. The scenario of the restart that must send no impulse waits until the garage's repeat lock has passed: in the new split it follows the arrival, whose lock would have hidden a wrong opening.
4. A test holds the parts to an even share.

**Decisions** (with what was rejected):

- One more machine. Rejected: two more, one for `update-button` and one for `repair`. `repair` goes back over the releases that `update-button` tried, so its machine would have to make that state first, and the watch would still be the longest.
- `used-home` runs the real commands. Rejected: writing the record of a failed release by hand, which would go on passing when the record's form changes.
- `cave update` gives a stack that is not healthy two minutes to settle before it installs over it. `repair` waits for that twice, and keeps it: it is what a server does. The same holds for the 60 seconds after which Home Assistant gives up on Install in `update-button`.
- What no longer meets: the button and the repair after a reboot and a power cut, and `down-up`, `offsite` and `from-release` after the button's releases. No check asked for these combinations, and each machine has a home with a past of its own.
- A test compares what each part recalls with what the parts before it on its own machine remembered. Rejected: a comment, which the next part moved would not read.

**Deliberately not done:**

- **Skipping tests by which file changed,** beyond what exists (documents only, the paths of the rehearsal, the watch, the ARM64 run and the security scan). A list of what a change can break is wrong the day somebody adds a dependency, and nothing then says that a test did not run.
- **Dropping the rule that a branch is up to date with `main`.** Two pull requests that are green alone can break each other, and the release is made from what was merged.
- **Dropping the full run on `main`.** It is what the release waits for, and the only run that has the watch for every merged change.
- **Merging with a red or an unfinished check.** The time is won by checks that end sooner, not by not waiting for them.

**Acceptance**

1. Every part and every assertion of before runs, each part on one machine and the setup on every one; the job `server rehearsal` is red when a part ran nowhere, twice, or did not pass.
2. A pull request whose rehearsal needs no watch has its result in about 30 minutes or less, and no machine takes longer than the watch's.
3. A part that recalls something its own machine did not make fails a test before anything is pushed.
4. The second half: `ci-ok` takes clearly less than 19 minutes, and every scenario and every test still runs exactly once.
