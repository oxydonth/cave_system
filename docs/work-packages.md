# cave_system — work packages

This splits the [concept](concept.md) into work packages. Each is implemented by a coding agent on its own branch, reviewed by a second agent, and merged only after that review.

Work packages 1 to 9 build the system. Work packages 10 to 12 close what their reviews left open. Work package 16 made the pipeline cheaper to run, and 17 rehearses the operations commands on a real Linux machine. Work package 18 proved and documented a home that has FRITZ! thermostats and nothing else, which is what the owner bought, and 20 proved the system on ARM64, which is what a Raspberry Pi is. Work packages 21 to 23 add the garage door (concept section 13), and 24 to 26 add cooling with the owner's Midea PortaSplit (concept section 14), and 27 to 29 show what heating and cooling cost (concept section 15), with 30 as an option that receives the allocators by radio, and 32 takes the outdoor temperature from Met.no and switches the heating to summer and back by itself (concept section 5.7), and 34 puts the system's own update into Home Assistant's Settings › Updates, with an Install button for administrators that starts the same update as `cave update` (concept section 4.6); all are planned and start when the owner says so. Work package 35 makes provisioning prepare the machine itself for what the owner's laptop server met on 5 December 2026: Docker waits for a nameserver at boot, and a machine on its battery shuts down cleanly before the battery is empty. Work package 15 moved the system to Home Assistant 2026.11.3 and its tests to Home Assistant's own test library. Work packages 13, 14, 19 and 31 are defined so that they can be picked up, but each waits for something outside this repository; see [Later work packages](#later-work-packages).

## How a work package is delivered

1. **Implement.** The implementer works on branch `wp/<number>-<slug>` created from the current `main`, reads the concept and its work package, and builds exactly the deliverables listed.
2. **Verify.** `make check` passes locally. It covers everything that can run on the development machine: linting, type checking and the tests. Docker is not available there, so hassfest and anything that needs containers are verified by the pipeline on the pull request.
3. **Pull request.** One pull request per work package, with a description that states what was built, how it was verified, and every deviation from the concept. A deviation that changes a contract (concept sections 4.1, 4.2, 4.4, 4.5, 5.1, 5.2, 13.5 and 15.9) updates the concept in the same pull request.
4. **Review.** A reviewer running on an Opus-class model or better reviews the pull request against the concept and the acceptance criteria, runs the checks itself, and posts a review comment that starts with `VERDICT: APPROVE` or `VERDICT: REQUEST CHANGES`. GitHub does not allow approving one's own pull request, so the verdict comment is the approval record.
5. **Fix and re-review** until the verdict is APPROVE and the pipeline is green on the latest commit, rebased on the current `main`.
6. **Merge.** Squash merge. Nobody merges their own work package.

The repository is public since 23 November 2026. Branch protection and rulesets are available since then, but none is set up, so these rules are conventions that everyone working on the repository follows until the owner sets one up. (While the repository was private, the free plan offered neither.)

### Definition of done, for every work package

- All acceptance criteria are met and demonstrated in the pull request.
- The pipeline is green and the review verdict is APPROVE.
- Tests assert behaviour, not just that code runs. A test that cannot fail does not count.
- No secrets, no commented-out code, no `TODO` without an explanation of what is missing and why.
- Every new command, variable or configuration key is documented where a user would look for it.
- Nothing outside the work package's own paths is changed, except the shared files named in its section.

## Overview

```mermaid
flowchart LR
  wp1["WP1 Scaffold and pipeline"] --> wp2["WP2 Runtime stack"]
  wp1 --> wp3["WP3 Simulators"]
  wp1 --> wp4["WP4 cave_heating"]
  wp2 --> wp5["WP5 Dashboard and notifications"]
  wp4 --> wp5
  wp2 --> wp6["WP6 First-run setup, demo, end-to-end"]
  wp3 --> wp6
  wp4 --> wp6
  wp2 --> wp7["WP7 Device integration tests"]
  wp3 --> wp7
  wp4 --> wp7
  wp2 --> wp8["WP8 Release, self-update, backup"]
  wp5 --> wp9["WP9 Integration polish and documentation"]
  wp6 --> wp9
  wp7 --> wp9
  wp8 --> wp9
```

| # | Work package | Depends on | Implementer | Reviewer | Why this level |
|---|---|---|---|---|---|
| 1 | Scaffold and pipeline foundation | — | Sonnet 5.5, high effort | Opus 5.5, high | Conventional tooling, but everything else builds on it |
| 2 | Runtime stack and host provisioning | 1 | Sonnet 5.5, high | Opus 5.5, high | Compose, configuration and a small command-line tool; careful rather than hard |
| 3 | Device simulators | 1 | Opus 5.5, high | Opus 5.5, high | Protocol fidelity decides what the tests are worth |
| 4 | `cave_heating` integration | 1 | Opus 5.5, extra-high | Fable 5.2, high | The control logic; timing, state and Home Assistant internals |
| 5 | Dashboard and notifications | 2, 4 | Sonnet 5.5, high | Opus 5.5, high | Generator plus configuration |
| 6 | First-run setup, demo mode, end-to-end tests | 2, 3, 4 | Opus 5.5, high | Opus 5.5, high | Crosses every component and uses Home Assistant internals |
| 7 | Device integration tests | 2, 3, 4 | Opus 5.5, high | Opus 5.5, high | The evidence for requirement R3; needs each device's behaviour understood |
| 8 | Release, self-update and backup | 2 | Opus 5.5, high | Opus 5.5, high | Rollback must be right the first time |
| 9 | Integration polish and documentation | 5, 6, 7, 8 | Sonnet 5.5, high | Opus 5.5, high | Wiring and prose, checked against the real commands |
| 10 | Sensor freshness and controller follow-ups | 4, 7, 9 | Opus 5.5, high | Opus 5.5, high | The control logic and the simulators' fidelity again, in a small area |
| 11 | Operations follow-ups and alerts without Home Assistant | 8, 9 | Opus 5.5, extra-high | Opus 5.5, high | Update and restore code: work package 8 needed eight review rounds, each for another interruption that was not handled |
| 12 | Notification and dashboard follow-ups | 5, 9 | Sonnet 5.5, high | Opus 5.5, high | Templates, the generator and their tests |
| 13 | Room-sensor regulation for FRITZ! thermostats | 10 | Opus 5.5, extra-high | Fable 5.2, high | Touches the most delicate rule of the controller. Later |
| 14 | Heating insights | 10, 12 | Sonnet 5.5, high | Opus 5.5, high | New entities, statistics and a dashboard view. Later |
| 15 | Home Assistant upgrade | all others | Sonnet 5.5, high | Opus 5.5, high | Mechanical, proven by the whole pipeline. Later |
| 16 | Pipeline diet | 9 | Opus 5.5, high | Opus 5.5, high | Pipeline structure, where a mistake lets a broken change through |
| 17 | Server rehearsal | 8, 11, 16 | Opus 5.5, high | Opus 5.5, high | Runs the operations commands for real, as root, on a throw-away machine |
| 18 | A home with FRITZ! thermostats only | 10, 11, 12, 17 | Opus 5.5, high | Opus 5.5, high | Tests across the simulator, the controller, first-run setup and the dashboard, and the owner's first day with real devices depends on the guides being right |
| 19 | FRITZ! room sensor and window contact | 18 | Opus 5.5, high | Opus 5.5, high | The fake FRITZ!Box has to show what a real one shows for two more devices. Later |
| 20 | The system on ARM64 | 16, 17 | Opus 5.5, high | Opus 5.5, high | Pipeline structure again, on a second kind of runner whose limits have to be found out first |
| 21 | A simulated Shelly and garage door | 3, 6, 18, 20 | Opus 5.5, high | Opus 5.5, high | Protocol fidelity decides what the tests are worth, as for work package 3. Planned |
| 22 | The garage door | 21 | Opus 5.5, extra-high | Fable 5.2, high | It moves a door: every rule is a safety rule. Planned |
| 23 | The garage door's guide and checklist | 22 | Opus 5.5, high | Opus 5.5, high | The reader has the opener open and a wire in the hand: every statement needs its source. Planned |
| 24 | A simulated PortaSplit | 3, 6, 18, 20 | Opus 5.5, high | Opus 5.5, high | An encrypted protocol transcribed from the client library: fidelity decides what the tests are worth, as for work packages 3 and 21. Planned |
| 25 | Cooling | 24 | Opus 5.5, extra-high | Fable 5.2, high | Control logic with hand changes, timing and an interlock with the heating, as delicate as section 5.5; a compressor and a night's sleep depend on it. Planned |
| 26 | The cooling guide and checklist | 25 | Opus 5.5, high | Opus 5.5, high | Every statement needs its source, as for work package 23, and the one cloud login has fallbacks that are easy to get wrong. Planned |
| 27 | Heating costs from the allocators and the bill | 18 | Opus 5.5, high | Opus 5.5, high | A new integration with its own file, contract changes and money: a reading, an exchange or a period cut on the wrong day changes what the owner believes he pays. Planned |
| 28 | The heating estimate and the calculator | 27 | Opus 5.5, high | Opus 5.5, high | A model that must not claim more than it knows, fitted to sparse readings and tested on recorded seasons. Planned |
| 29 | Cooling costs | 15, 26, 28 | Opus 5.5, high | Opus 5.5, high | A counter whose decoding format is not known, with gaps, dips, resets and spikes, through the simulated unit. Planned |
| 30 | Allocators by radio | 27 | Opus 5.5, high | Opus 5.5, high | A container of its own with a receiver, a simulator that replays telegrams with and without encryption, and the neighbours' telegrams to discard. Planned, optional |
| 31 | The monthly information from the mailbox | 27 | Sonnet 5.5, high | Opus 5.5, high | Home Assistant's own IMAP integration and a pattern, wired to the costs. Later |
| 32 | Outdoor temperature and the automatic summer mode | 18; 28 for the costs' part | Opus 5.5, extra-high | Fable 5.2, high | It switches the whole home's heating off by itself and changes the contract of `cave_heating`: a wrong rule leaves the flat cold or fights the owner. Planned |
| 34 | The update in Home Assistant | 11, 17 | Opus 5.5, extra-high | Opus 5.5, high | Update code again, as for work package 11, now started by a file that a less trusted container writes: a request must never install what the nightly run would not, and a press during a broken release must end as cleanly as the nightly run. Planned |
| 35 | A server on battery and Wi-Fi | 17, 34 | Opus 5.5, high | Opus 5.5, high | Root scripts at boot and a shutdown: small, but one that shuts down a server on mains, or keeps Docker from starting, takes the whole home down |

Work packages 2, 3 and 4 run in parallel, as do 5, 6, 7 and 8 once their dependencies are merged. Work packages 10, 11 and 12 run in parallel. Their paths overlap only in three documents: `docs/concept.md` (10: section 5.4; 11: sections 4.2 and 4.5), `docs/devices.md` (10: the device tests and the SNZB-02P; 11: the `device-check` section) and `docs/hardware-acceptance.md` (10: the point about a sensor in a steady room; 11: a new section for the server). Each edits only its own sections, and whichever merges second rebases. Work packages 16 and 17 run one after the other: 17 adds a workflow of its own next to the pipeline that 16 restructures, and starts once 16 is merged. Work packages 18 and 20 run in parallel, next to a tidy-up of the operations commands (branch `tidy/operations-leftovers`, issues #35 and #27). 20 changes workflows, which the other two do not. The three overlap in documents: 18 and 20 both edit `docs/hardware.md`, `docs/install.md` and `docs/hardware-acceptance.md` (18 for a home without Zigbee, 20 for the server's processor), and the tidy-up and 20 both edit `docs/operations.md`. 18 and 20 may both touch `tests/e2e/`; 20 changes a test there only where the test assumes x86-64. Each edits only its own sentences, and whichever merges second rebases. Work packages 21, 22 and 23 run one after the other: 22 builds on the simulated device of 21, and 23 describes what 22 built. Work packages 24, 25 and 26 run one after the other in the same way. The two series are independent of each other and may run side by side, but they touch the same places: the version check, the first-run tool and `cave demo` (21 and 24), the demo home, `sim/README.md`, `docs/devices.md`, `docs/demo.md` and `docs/hardware-acceptance.md`, and, for 22 and 25, what a second custom integration needs from `apply`, `update`, the pipeline and the `Makefile`. Whichever of 22 and 25 comes first makes that general, and updates the contract sections it touches in the same pull request: concept section 4.2 (a second home description and its applied copy in the state directory), 4.4 (`apply` validating and reloading more than `cave_heating`) and 4.5 ("Home description", "Validator" and "Healthy"). The other uses it and adds its own file to the same sentences. Whichever merges second rebases. Cooling does not need work package 19: a room sensor from it can be named later. It does gain from work package 15, because Home Assistant's Midea integration is changing fast (concept section 14.1); if the test library pins a newer Home Assistant when work package 24 starts, 15 goes first. Work packages 27, 28 and 29 run one after the other. The heating's part, 27 and 28, needs neither cooling nor the garage door and may start before them; 29 waits for 25 and 26 (it adds a point to the cooling's checklist that 26 creates), and for 15, because Home Assistant 2026.11.0 changed how the PortaSplit's power is decoded and the energy counter is to be checked against the version that will run (concept section 15.5). 27 is a third custom integration with a file of its own, so it meets 22 and 25 in the same places: whichever of the three comes first makes `apply`, `update`, "Healthy" and the pipeline general, and the others add their file to the same sentences of concept sections 4.2, 4.4 and 4.5. All three add a view or card to the generated dashboard and a notification; each edits only its own part, and whichever merges second rebases. Work package 14 also plans a view of the heating dashboard: the costs view is a view of its own, and whichever of the two comes second places its view after the other. 28 counts, per room, the hours its radiators were wanted on, which is part of what work package 14 plans; whichever comes second uses the other's sensors instead of adding its own. 30 is optional: it starts after 27 only when the owner has answered question 4 of concept section 15.11, and may run beside 28 and 29; it adds a service to the Compose file and a source to the simulator, which 29 also touches (`sim/`), so whichever merges second rebases. 31 waits for the first monthly information by e-mail and the owner's answer to question 5 of concept section 15.11. Work package 32 needs 18 (its tests run on the FRITZ! home) and, only for the costs' part, 28, which adds the key `outdoor_temperatures.entity` that 32 feeds: whichever of 28 and 32 is merged second names `sensor.cave_outdoor_temperature` there in the demo's cost configuration and adds the test of the counters with it. The plan of 32 (pull request #67) is merged after 28's pull request (#66) and rebased onto it, and then brings the sentence of concept section 15.9 about an outdoor entity in line with question 6, answered. It is the first package since 10 to change the behaviour and contract of `cave_heating` (15 changed its code, not its behaviour; #55 changed only what a room shows when its thermostats report no action), and it meets 13 and 14, which are later work packages that change it too, in `logic.py`, `runtime.py`, `sensor.py`, the schema and concept sections 5.1 and 5.2; whichever comes second rebases and adds its keys and entities beside the others. It adds a variable to `.env.example` and `init`, as 11 did, and changes the first-run tool and the demo home, which 21, 22, 24 and 25 also touch, and a line to the dashboard's header, which the cards and views of 22, 25, 27 and 28 do not touch. The cooling (25) reads `select.cave_home_mode` and is not changed by its new attribute: if 25 is merged first, 32 shows with a test that C1 holds when the summer mode sets `off`; if 32 is merged first, 25 adds that test. Whichever merges second rebases. Work package 34 depends on neither 23 nor 32, which are under way, but it edits what both edit, `docs/operations.md` (23: what an update does to the door; 34: the button, the check and the request), `ops/cave_ops/commands/init.py` (32: a variable; 34: two directories) and, with 32, concept section 4.2; whichever merges second rebases. It changes `ops/cave_ops/commands/update.py` and `status.py`, which 25 also changes (the cooling's validator), and `compose.yaml` and `homeassistant/configuration.yaml`, which 25 and 30 also change, each in lines of its own; whichever merges second rebases. In the server rehearsal it adds a part of its own, between `power-cut` and `down-up`, and three releases to `releases.sh`; the part `down-up` checks every alert of the run so far, in order (work package 33), so 34 adds its part's alerts at the end of that list; whether the part `watch` runs on its pull request is for `tests/server/scope.py` to decide, from the imports, with no list to edit. The rehearsal does not start today for a change under `custom_components/`, so 34 adds its integration's directory to the rehearsal's paths and to the sentence of `CLAUDE.md` that lists them. Work package 35 comes after 34, whose units it installs beside its own in the same step of `scripts/provision-host.sh`; it adds checks to the rehearsal's parts `provision` and `reboot` and no part of its own, and it edits `docs/operations.md` and `docs/install.md` only in sections of its own and in the lines that list what provisioning installs.

### Shared files

Several work packages add to the same files. To keep that mechanical:

- **`.github/workflows/ci.yml`** lists the jobs of the pipeline. Standard GitHub-hosted runners, `ubuntu-24.04-arm` included, are free and unlimited for a public repository ([GitHub-hosted runners](https://docs.github.com/en/actions/reference/runners/github-hosted-runners), read on 3 December 2026; while the repository was private, GitHub billed every job rounded up to the whole minute). A job still spends about a minute setting up, and the account runs a limited number at once (20 on the Free plan, [Actions limits](https://docs.github.com/en/actions/reference/limits)), so a check that takes seconds is a step of a job that exists anyway, not a job of its own (WP16); a job of its own is for wall time only (WP33). The jobs:
  - `lint`: Ruff, yamllint, ShellCheck, actionlint, mypy, the version check, the document check (`tests/docs/`), the dry run of `scripts/provision-host.sh`, and whether the change touches code at all (below).
  - `test`: the test suite in parallel with coverage, the tests of the `cave` command on Python 3.11, the device matrix, and hassfest.
  - `e2e` (`e2e.yml`): everything with containers, in three jobs side by side (WP33). `home`, one part after the other: the stack check (the composite action in `.github/actions/stack/`), the simulator check (`.github/actions/sim/`), then first-run setup; the first part that fails ends the job. `demo 1/2` and `demo 2/2`, each on a demo of its own: every other scenario (`CAVE_E2E_SHARD`, `tests/e2e/shard.py`, so that the halves are every scenario once, new ones included), the second also the dashboard in a browser. The calling job `e2e` fails when any of the three does, and so `ci-ok`. `stack.yml` and `sim.yml` run the stack check or the simulator check on its own, on demand; the pipeline does not call them. Its input `runner` names the runner: the pipeline leaves it at `ubuntu-24.04` (x86-64), and `arm64.yml` (WP20) calls the same job on `ubuntu-24.04-arm`. A check added to `e2e.yml` therefore runs on both processors; one that cannot run on ARM64 says so in the list of `arm64.yml`'s summary, with its reason.
  - `ci-ok`: the one check that says a commit is good. It passes when every job in its `needs` succeeded. A failed or cancelled job fails it, and so does a skipped one, except under the rule for documents below. `needs` is the only list to edit.
  - `release` (`release.yml`): the exception. It has `needs: ci-ok`, runs only for pushes to `main`, and `ci-ok` does not depend on it. Its calling job sets `permissions: contents: write`, because a reusable workflow cannot raise the read-only default.
- **A new check** goes into the job that already has what it needs: a static check into `lint`, a test into the suite, a check of the integration with Docker into `test`, a check with containers into the matching part of `e2e`. A check step after the first of a job has `if: ${{ !cancelled() }}`, so that one failing check does not hide the others; the parts of `e2e` are the exception, because each needs the one before to have left a clean runner. A new check with many steps becomes a composite action under `.github/actions/` run as a step there; a new job is the last resort, with the same `needs: lint` and `if:` as `e2e`, and is added to the `needs` of `ci-ok`.
- **Documents only.** A pull request that changes nothing but Markdown files runs `lint`, which includes the document check, and skips `test` and `e2e`; `ci-ok` accepts those as skipped. `lint` decides it from the diff of the merge commit GitHub makes of the pull request against its base, so the pull request counts as a whole, whatever was pushed. No test except the document check reads a Markdown file, and none may, unless this rule is widened. A push to `main` always runs everything.
- **`make check`** runs on the development machine what `lint` and `test` run, except the provision-host dry run, hassfest and the device matrix; these, the tests that need Docker and the job `e2e` run only in the pipeline.
- Superseded runs are cancelled for pull requests only. Every run on `main` completes.
- **Pulls from a registry.** A job that pulls from ghcr.io logs in first with its own read-only token (`docker/login-action`, `permissions: packages: read`), except on a pull request from a fork; a failed login does not fail the job. Every pull goes through `.github/actions/retry.sh` (three attempts, 15 and 30 seconds apart), the rehearsal's in the machine through `retried` in `tests/server/lib.sh`. A new pull does both (WP33, after ghcr.io refused anonymous pulls on 3 December 2026).
- **The `cave` command** discovers its commands from `ops/cave_ops/commands/`, one module per command. A work package adds modules there and does not edit other commands.
- **Core modules of the `cave` command.** WP2 delivers, besides its own commands, what later commands need: the runner for `docker` and `git`, the `.env` loader and the paths, the script-token reader, a small client for Home Assistant's REST API, the health check and the notification call of concept section 4.5, the function that validates a `heating.yaml` and stores its applied copy, the lock, and the test fixtures that fake them. Later work packages import these and do not write their own. If one of them lacks something, the work package that needs it extends it and says so in its pull request.
- **`.env.example` and the `init` command** are written once, in WP2, for the complete variable table in concept section 4.2, including the variables only later work packages read. Later work packages do not need to change them. WP11 is the planned exception: it adds a variable, and it changes existing commands where its issues ask for that. WP32 is the second: it adds `CAVE_WEATHER_LOCATION`. WP34 changes `init` only so that it creates the two directories of concept section 4.6, and adds no variable.
- **`tests/conftest.py`** stays free of Home Assistant, so that tests of the `cave` command can run on Python 3.11. Each test directory that needs Home Assistant has its own `conftest.py`.
- **`pyproject.toml` and `uv.lock`**: add dependencies to the dev group, then run `uv lock`. After a rebase, regenerate the lock file instead of merging it by hand.
- **`homeassistant/configuration.yaml`** is written once in WP2 with the hooks later work packages need: packages are loaded from a directory, the heating dashboard is registered as in concept section 4.5, and `cave_heating` is enabled.

---

## WP1 — Scaffold and pipeline foundation

**Goal.** A repository where `make check` and the pipeline work, so every later work package starts from working tooling.

**Deliverables**

- `pyproject.toml` and `uv.lock`: Python 3.14.2 or newer, managed with uv. Dev dependencies include pytest, pytest-cov, `pytest-homeassistant-custom-component` 0.13.375 (which pins Home Assistant 2026.10.4; work package 15 replaced it with Home Assistant's own `pytest-homeassistant`), Ruff, mypy and yamllint. ShellCheck and actionlint come from packages uv can install, so no system packages are needed.
- `custom_components/cave_heating/` as a minimal integration that Home Assistant loads: `manifest.json`, `__init__.py` with a permissive configuration schema, `const.py`. A test proves Home Assistant sets it up.
- `Makefile` with `setup`, `lint`, `format`, `typecheck`, `test` and `check`. `check` is everything that can run locally; hassfest runs only in the pipeline.
- Lint configuration: Ruff for linting and formatting; mypy in strict mode for `custom_components`, `sim` and `tools`, arranged so that `ops/` can later be checked against Python 3.11; yamllint rules that accept Home Assistant's `!include` and `!secret` tags; ShellCheck; actionlint. All of them skip `.venv`, `.claude` and the state directory `data` at the repository root, and nothing else. The rules accept idiomatic Home Assistant entity code and what the later packages legitimately need, such as printing in a command-line tool.
- `.github/workflows/ci.yml`: runs on pull requests and on pushes to `main`; cancels superseded runs for pull requests only; jobs `lint`, `test`, `hassfest` and `ci-ok`, which fails unless every job it needs succeeded. Actions are pinned to full commit hashes with the version in a comment. hassfest runs in the image of the Home Assistant version the tests use. The default token permission is read-only.
- `.github/dependabot.yml` for Actions, Python packages, Compose images and Dockerfiles: weekly, grouped, with Home Assistant excluded in every form — the image, the `homeassistant` package and the test library that pins it (concept section 9).
- `.github/PULL_REQUEST_TEMPLATE.md`, `.editorconfig`, and `CLAUDE.md` with the commands and the delivery rules from this document, kept short.
- A developer section in `README.md`.

**Acceptance**

- `make setup && make check` passes on a clean clone on macOS and on Linux.
- The pipeline is green on the pull request, including hassfest.
- The pull request shows that a failing test and a lint error each make `make check` fail, and that a job added to the `needs` of `ci-ok` makes `ci-ok` fail when it fails.

**Paths:** repository root files, `.github/`, `custom_components/cave_heating/` (skeleton only), `tests/` (skeleton).

---

## WP2 — Runtime stack and host provisioning

**Goal.** `./cave init && ./cave up` turns a clean checkout into a running, healthy Home Assistant with the broker, on a Debian server or a Raspberry Pi.

**Deliverables**

- **The `cave` command** as in concept section 4.4: the executable `cave`; the package `ops/cave_ops/` using only the standard library and running on Python 3.11 or newer; command discovery from `ops/cave_ops/commands/`; the commands `init`, `up`, `down`, `restart`, `ps`, `logs`, `check`, `version` and `help`; and the core modules listed under "Shared files". With an older Python it stops with a clear message.
- **`init`** creates the state directories and every file listed in concept section 4.2, including the starter `cave/heating.yaml` and its applied copy; generates passwords and tokens; writes `.env` (mode 0600) for the complete variable table in that section; and writes the broker's password file. Run again, it changes nothing.
- **`compose.yaml`** with the services `homeassistant`, `mosquitto` and `zigbee2mqtt` exactly as in concept section 4.1: pinned versions, health checks, restart policies, log rotation, and the read-only code mounts, state directories and container paths of sections 4.2 and 4.5.
- **`homeassistant/configuration.yaml`**: packages loaded from `packages/`; the heating dashboard registered as in section 4.5; `cave_heating` enabled with an empty entry, because the integration reads its applied copy itself; recorder retention; the UI-managed `automations.yaml`, `scripts.yaml` and `scenes.yaml` included from the state directory.
- **`homeassistant/heating.example.yaml`**: a commented starter with the defaults from concept section 5.1 and an empty room list.
- **`mosquitto/mosquitto.conf`** (password authentication, persistence, listeners as in section 4.1) and **`zigbee2mqtt/configuration.template.yaml`**: Home Assistant discovery on; availability on, with Zigbee2MQTT's 25 hours for battery devices stated explicitly; `last_seen` enabled; coordinator address, driver and UI token from the environment. `init` copies it into the state directory, where Zigbee2MQTT keeps writing to it.
- **`.env.example`** documenting every variable of the table in section 4.2.
- **A version check**, part of `make check`: the Home Assistant image tag in `compose.yaml` and the hassfest image tag in the pipeline both equal the `homeassistant` version locked in `uv.lock`; and the client libraries of Home Assistant's MQTT and FRITZ! integrations, `paho-mqtt` and `pyfritzhome`, are locked at exactly the versions those integrations ask for, whenever they are locked at all.
- **`scripts/provision-host.sh`** for Debian 13 and Raspberry Pi OS 64-bit: installs Docker Engine and the Compose plugin from Docker's package repository, Git and Python; creates the service user, `/opt/cave` and `/var/lib/cave`. Idempotent, with a `--dry-run` mode.
- **Tests** in `tests/ops/` for the commands and the core modules, with the runner replaced by a fake. They import nothing from Home Assistant and run on Python 3.14 with the rest of the suite and on Python 3.11 in a separate pipeline step. Ruff and mypy check `ops/` against Python 3.11.
- **`.github/workflows/stack.yml`** and its calling job: `./cave init`, `./cave check`, `./cave up` without the `zigbee` profile, wait until healthy as in section 4.5, assert from the log that `cave_heating` was set up and that no errors were logged apart from an explicit, commented allow-list, then `./cave down`.
- **`docs/install.md`**, first version.

**Acceptance**

- The `stack` job proves a healthy boot from a clean checkout with no interaction.
- `docker compose config` is valid with and without the `zigbee` profile; the shell script passes ShellCheck.
- No secret is tracked; a second `./cave init` is a no-op, asserted by a test.
- The `tests/ops` tests pass on Python 3.11 and 3.14.

**Paths:** `compose.yaml`, `cave`, `ops/`, `tests/ops/`, `scripts/provision-host.sh`, `homeassistant/`, `mosquitto/`, `zigbee2mqtt/`, `.env.example`, `docs/install.md`, `.github/workflows/stack.yml`. Shared: `ci.yml`, `Makefile`, `pyproject.toml`.

---

## WP3 — Device simulators

**Goal.** Software stand-ins for every recommended device (concept sections 3.1 and 8), faithful enough that Home Assistant's own integrations accept them.

**Deliverables**

- Package `sim/cave_sim` with:
  - a **Zigbee2MQTT stand-in** for the models TRV-ZBT, TRVZB, BTH-RA, SNZB-02P and SNZB-04P: discovery messages, state, availability and command handling, derived from Zigbee2MQTT's source and documentation at the pinned version, with the reference noted next to each model. Models are described as data. The thermostat models include the external temperature input and the settings entities of concept section 5.6 (sensor selection, window detection), and a Sonoff model switches its sensor selection by itself when the external temperature stops arriving, as the real device is documented to. Entity IDs come out as Zigbee2MQTT's scheme produces them (concept section 4.1). Message fixtures are laid out so that recordings from real devices can replace the hand-built ones, and a documented way to make such a recording is included;
  - a **fake FRITZ!Box**: the session login with the PBKDF2 challenge–response, and the smart-home commands that `pyfritzhome` and Home Assistant's `fritzbox` integration use, with FRITZ!Smart Thermo 302 devices. It can report a new setpoint at once or only after a configurable delay, and it can refuse commands the way a real box does while its summer or holiday mode or the key lock is active;
  - a **room model** in which temperature follows valve opening and open windows;
  - a **control API** over HTTP: open or close a window, set a room or outdoor temperature, take a device offline, change the FRITZ! behaviour, turn a thermostat's dial, read device state.
- `cave_sim.testing`: an importable module that wires the simulators into Home Assistant in-process, feeding the Zigbee2MQTT stand-in's messages into Home Assistant's MQTT integration and starting the fake FRITZ!Box on the loopback address. The tests here, the demo test in WP6 and the device tests in WP7 all use it.
- `paho-mqtt` and `pyfritzhome` as dev dependencies, pinned to exactly the versions Home Assistant's MQTT and FRITZ! integrations ask for, because the test library does not install them, and excluded from Dependabot like Home Assistant itself.
- `sim/demo/home.yaml`: a demo home of three rooms that between them use every simulated model and both device families.
- `python -m cave_sim`, configured through the environment; `sim/Dockerfile`; `compose.sim.yaml` adding the `sim` service with the ports of concept section 4.1.
- `.github/workflows/sim.yml` and its calling job: builds the image and runs it against a real broker, checking that it publishes its devices and answers a command.
- Tests in `tests/sim/` that show the simulators are accepted by the real clients:
  - the fake FRITZ!Box driven by the real `pyfritzhome` client: log in, list devices, set and read back a target temperature, both reporting behaviours, a refused command;
  - the discovery messages of every model fed into Home Assistant's real MQTT integration in-process, asserting that the expected entities appear with the expected entity IDs and that one command per model issued through Home Assistant changes the simulated device;
  - the room model and the control API.
- `sim/README.md`: every MQTT topic and HTTP endpoint implemented, and the known differences from real devices.

The exhaustive tests of each device against each capability belong to WP7, not here.

**Acceptance**

- The tests above pass locally and in the pipeline; the `sim` job is green.
- Every model in concept section 3.1 that is marked as simulated has a model here and is used in the demo home.

**Paths:** `sim/`, `tests/sim/`, `compose.sim.yaml`, `.github/workflows/sim.yml`. Shared: `ci.yml`, `.github/dependabot.yml`, `pyproject.toml`, `uv.lock`.

---

## WP4 — `cave_heating` integration

**Goal.** The heating logic of concept section 5, complete and tested.

**Deliverables**

- The integration in `custom_components/cave_heating/`: the configuration schema and validation of section 5.1 including `version`, `presence` lists, `settings`, `slow` and the `timing` block; the entities and services of section 5.2 with exactly the entity IDs and unique IDs given there; the decision table and rules of section 5.3; the input handling of section 5.4; the thermostat handling of section 5.5.
- The integration reads the applied copy of `heating.yaml` itself (concept section 4.5), at start-up and on `cave_heating.reload`. A missing or invalid file at start-up means no rooms and a repair notice; an invalid file on reload leaves the running configuration in effect. It never keeps Home Assistant from starting.
- The validator of concept section 4.5, `python -m custom_components.cave_heating.validate <file>`, using the same schema.
- The file format carries a `version`. The loader converts older versions; a test loads a stored example of every version that ever existed.
- The integration is represented by one config entry, which it creates itself on first start, so that each room is a device in its Home Assistant area.
- The services `cave_heating.hold` and `cave_heating.release` of section 5.5.
- The decision logic of sections 5.3 and 5.4 is a pure module without Home Assistant imports. A separate controller applies section 5.5.
- State restore after a restart, the problem sensor and repair notices, diagnostics, English and German translations, strict typing.
- Tests in `tests/cave_heating/`:
  - unit tests with simulated time for every row and rule of sections 5.3 and 5.4;
  - integration tests with fake thermostat entities for every rule of section 5.5: rounding and clamping to a thermostat's step and range, including a thermostat without a step; the command form for heat and off; confirmation, resend and `unresponsive`; a refused command and `blocked`; a late report of an earlier command while a later one is waiting, which must not count as a hand change; a dial turned to a value that was sent earlier and since superseded, which must count; a thermostat that differs without a hand change, which is corrected; a dial turned through intermediate values; two dials turned within seconds of each other; a dial turned during a window pause; the first report after a start and after a thermostat returns from being unavailable, neither of which is adopted; a held thermostat, which receives nothing and from which nothing is adopted, released by the service and by its own time limit; the command budget; the temperature feed with its limits, its stops and its restart; device settings at their three moments, and a setting the device changes by itself, which is left alone; restore after restart; reload with a valid and an invalid file; a file with no rooms; a file that names entities which do not exist.

**Acceptance**

- The pull request contains a table mapping every row and rule of sections 5.3, 5.4 and 5.5 to the tests that prove it.
- A test asserts the exact entity IDs of section 5.2.
- Line coverage of the package is at least 90 %.
- hassfest passes; there is no blocking I/O in the event loop.
- Configurations with no rooms and with missing entities load without errors, the latter with the problem sensor on.

**Paths:** `custom_components/cave_heating/`, `tests/cave_heating/`. Shared: `pyproject.toml`, `uv.lock`.

---

## WP5 — Dashboard and notifications

**Goal.** The heating dashboard of concept section 6, generated from the room configuration with one command, and the notifications.

**Deliverables**

- `tools/render_dashboard.py`: reads a `heating.yaml` and writes the dashboard with the room view and the maintenance view. Output is deterministic. Built-in cards only, enforced by an allow-list of card types. Battery levels on the maintenance view come from a built-in card that lists every battery sensor Home Assistant knows, so the generator does not have to guess entity names.
- The `apply` command (`ops/cave_ops/commands/apply.py`), in this order: validate the edited file and store it as the applied copy, using the shared function from WP2; regenerate `dashboards/heating.yaml` from it; and call `cave_heating.reload` using the script token. Without a token it says that Home Assistant has to be restarted instead. An invalid file changes nothing and the errors are shown.
- `homeassistant/packages/cave_notifications.yaml`: `script.cave_notify` and `input_text.cave_notify_service` as described in concept section 6, and the notifications for a low battery, a device unavailable for too long, a window left open, high humidity and a room's problem sensor.
- Tests in `tests/tools/` and `tests/ops/`: golden-file tests for the generator, including the demo home and a home with no rooms; a test that fails when a card type outside the allow-list is produced; tests for `apply` with a fake Home Assistant, covering the valid, the invalid and the no-token case.

**Acceptance**

- `make check` passes with the new tests.
- The `stack` job still passes with the package loaded, and additionally shows that `./cave apply` produces a dashboard file for the starter configuration.

**Paths:** `tools/render_dashboard.py`, `ops/cave_ops/commands/apply.py`, `tests/tools/`, `tests/ops/` (apply only), `homeassistant/packages/`. Shared: `stack.yml`, `pyproject.toml`, `uv.lock`.

---

## WP6 — First-run setup, demo mode and end-to-end tests

**Goal.** A fresh stack sets itself up without clicking, a demo with simulated devices starts with one command, and the pipeline proves the whole system end to end.

**Deliverables**

- `tools/bootstrap.py` and the `bootstrap` command, run inside the Home Assistant container: creates the owner account from `.env`; sets Home Assistant's own time zone (from `TZ`), unit system, country and currency, which `configuration.yaml` does not set; sets up the MQTT integration, handling a config flow that opens with a menu; sets up the FRITZ!SmartHome integration and FRITZ!Box Tools when credentials are present; creates a schedule helper with a default timetable for every room that names one; stores the script token as in concept section 4.5. Running it again changes nothing.
- The `demo` command: the stack with `compose.sim.yaml`, a state directory of its own, the demo home's `heating.yaml` with timings in seconds validated and stored as the applied copy through the shared function from WP2, and the bootstrap run against the simulators.
- `sim/demo/heating.yaml`: the `cave_heating` configuration for the demo home, and a test in `tests/demo/` that every entity it names is one the simulators produce.
- `tests/e2e/`: against the running demo stack, through Home Assistant's API and the simulators' control API, the scenarios of concept section 8: schedule, window pause, away, boost, room-sensor feed, a slow FRITZ! thermostat, an offline device. Both device families are covered.
- `.github/workflows/e2e.yml` and its calling job. Home Assistant and simulator logs are uploaded as artifacts when the job fails.
- `docs/demo.md`.

**Acceptance**

- The `e2e` job passes three times in a row on the final commit and takes no more than about ten minutes.
- A second `cave bootstrap` is a no-op, asserted by a test.
- No scenario relies on fixed sleeps; each waits for a condition with a timeout.

**Paths:** `tools/bootstrap.py`, `ops/cave_ops/commands/bootstrap.py`, `ops/cave_ops/commands/demo.py`, `sim/demo/heating.yaml`, `tests/demo/`, `tests/e2e/`, `.github/workflows/e2e.yml`, `docs/demo.md`. Shared: `ci.yml`, `compose.sim.yaml`, `pyproject.toml`, `uv.lock`.

---

## WP7 — Device integration tests

**Goal.** Proof, device by device, that every recommended product works through Home Assistant with the heating logic: now against the simulators, and with one command against the real device once it is bought (requirement R3).

**Deliverables**

- `tests/devices/`: an in-process suite that runs every recommended device through Home Assistant's real MQTT and FRITZ! integrations, fed by the simulators, with `cave_heating` on top. Tests are parametrised by device model, so the test names read as a device-by-capability matrix.
  - **Every thermostat model** (TRV-ZBT, TRVZB, BTH-RA, FRITZ!Smart Thermo 302):
    - discovery gives the expected entities, entity IDs, temperature range and step;
    - heat at a target, with rounding and clamping to that model's step and range; off; back to heat;
    - a command is confirmed from the device's report, and an unanswered one is resent and then flagged;
    - a dial turned on the device becomes the room's override, and a mode changed on the device is put back;
    - the device going offline and coming back;
    - the battery level is available.
  - **Model-specific behaviour:**
    - Sonoff: the room temperature reaches the external input; the sensor selection is set once and is left alone when the device switches it by itself;
    - Bosch: the external temperature arrives at least every 30 minutes; window detection is switched off;
    - FRITZ!: both reporting behaviours; a command refused during summer mode, holiday mode or key lock makes the thermostat `blocked`; the mode is never set to `heat` on its own.
  - **Sensors:** the SNZB-02P supplies the room's temperature, humidity and the feed, including going stale; the SNZB-04P starts and ends the window pause, including going silent while open.
  - **Rooms built from each thermostat model** run the core scenarios of concept section 5.3: comfort and eco by schedule, window pause, away, boost, and an override that expires.
  - **A mixed room** with a Zigbee thermostat and a FRITZ! thermostat stays in step.
- **The matrix in the pipeline.** A small script turns the test results into a table of devices against capabilities, shown in the job summary of every pipeline run.
- **`cave device-check <thermostat entity>`** (`ops/cave_ops/commands/device_check.py`): the same questions asked of a real, paired device on the server, through Home Assistant's API with the script token. It first holds the thermostat with `cave_heating.hold`, so the controller neither reacts to the check nor passes it on to the room, and releases it at the end. It checks that the entity exists and is available, that it reports a temperature, that it accepts a target half a degree higher and reports it back, how long that took, and restores the original target; where the applied `heating.yaml` lists them, that the external temperature input accepts a value and that the settings entities exist with the configured options. It prints a pass/fail table with timings and exits non-zero on a failure. It changes nothing permanently: the original target is restored and the hold released whatever happens, and the hold ends by itself if the command is killed.
- Tests for `device-check` in `tests/ops/` with a fake Home Assistant: a device that passes, one that never confirms, one that is unavailable, and that in every case the original target is restored and the hold released.
- `docs/devices.md`: per device, what is tested, the known differences between simulator and real device, and how to run `device-check`.

**Acceptance**

- Every device of concept section 3.1 that is marked as simulated appears in the suite, and the matrix in the job summary has no gap for a capability that applies to the device.
- The suite runs as part of `make check` and takes no more than about two minutes.
- The pull request shows that breaking one simulated behaviour, such as a thermostat that ignores commands, makes the matching device tests fail.
- The `device-check` tests pass on Python 3.11 and 3.14.

**Paths:** `tests/devices/`, `ops/cave_ops/commands/device_check.py`, `tests/ops/` (device-check only), `docs/devices.md`. Shared: `ci.yml` (job summary), `pyproject.toml`, `uv.lock`.

---

## WP8 — Release, self-update and backup

**Goal.** A green `main` becomes a release, and the server installs releases by itself without ever being left broken (concept sections 9 and 11).

**Deliverables**

- `.github/workflows/release.yml` and its calling job, wired as described under "Shared files": creates the tag `vYYYY.MM.DD.N` and a GitHub Release with generated notes, and does nothing if the commit is already released.
- The `update` and `status` commands. `update` follows concept section 9 exactly:
  - holding the lock of section 4.5, fetch tags and find a newer release, skipping one remembered as failed unless `--force` is given;
  - before anything is touched: check that the running stack is healthy; export the new release into a temporary directory; pull its images; validate the Home Assistant configuration and the applied `heating.yaml` with the new release in the new image;
  - the switch: stop, snapshot, check out, start, wait for healthy;
  - on failure: stop, restore the snapshot and the previous release, start, wait for healthy; if that fails too, leave the previous release running and say so;
  - report every outcome through the notification contract of section 4.5, remember a failed release, and keep the last two snapshots.
  - `CAVE_AUTO_UPDATE=0` stops timer-started runs only.
- `status` shows the installed release, whether the stack is healthy, the last update's outcome, and whether `heating.yaml` differs from its applied copy.
- The `backup` and `restore` commands, holding the same lock: archive the state directory and `.env` without stopping the stack, using the SQLite online backup for Home Assistant's database; keep `CAVE_BACKUP_KEEP` archives; optionally copy to `CAVE_BACKUP_COPY_TO`; restore onto a fresh host.
- systemd service and timer units for update and backup in `scripts/systemd/`, installed by `scripts/provision-host.sh`.
- Tests in `tests/ops/`, with the runner replaced by a fake and real temporary directories and Git repositories: no new release; a successful update; an unhealthy stack before the update, which is left alone; a failed image pull, a failed configuration check and an invalid applied `heating.yaml`, after each of which nothing was stopped; a failed health check, after which the previous release and the snapshot are back and running; a failed rollback; a failed release that is skipped the next night and installed with `--force`; a refused concurrent run, including backup against update; backup retention; a backup-and-restore round trip including the database.
- `docs/operations.md`.

**Acceptance**

- The tests pass on Python 3.11 and 3.14.
- After the merge, the pipeline on `main` creates a release. This is checked on GitHub, not assumed.

**Paths:** `ops/cave_ops/commands/update.py`, `status.py`, `backup.py`, `restore.py` and helpers only they need, `scripts/systemd/`, `tests/ops/` (these commands), `.github/workflows/release.yml`, `docs/operations.md`. Shared: `ci.yml`, `scripts/provision-host.sh`.

---

## WP9 — Integration polish and documentation

**Goal.** The pieces are joined up, the web UI is shown to work, and someone can go from unboxed hardware to working heating by following the documentation alone.

**Deliverables**

- The demo mode runs `apply`, so it shows a dashboard generated for the demo home.
- The `e2e` job fetches the dashboard configuration from Home Assistant, opens the heating dashboard in a browser, fails if any card shows an error, and uploads a screenshot as an artifact on every run.
- `docs/hardware.md` (the shopping list from concept section 3), `docs/install.md` (complete, for the mini PC and the Raspberry Pi), `docs/pairing.md` (Zigbee2MQTT pairing, the Bosch install code, FRITZ! registration and its neutral timetable, the `settings` entries per model, describing rooms in `heating.yaml` and applying them, running `device-check`, and that a room is switched off in the UI and not at a FRITZ! dial), `docs/phone-and-remote.md` (the apps, enabling the phones' trackers for presence, the FRITZ!Box VPN), `docs/hardware-acceptance.md` (what to verify on real devices beyond `device-check`, including the open points of concept section 12 and recording messages for the simulators), and a final `README.md`.
- A pipeline check that relative links in the documentation resolve and that every `cave` command mentioned exists.

`docs/hardware.md` and `docs/phone-and-remote.md` were delivered ahead of the rest, in their own pull request, because they depend on no code.

**Acceptance**

- The screenshot artifact shows the demo home's rooms with live values and no error cards.
- The reviewer follows `docs/install.md` and `docs/demo.md` step by step against the repository and finds no command or path that does not exist.

**Paths:** `docs/`, `README.md`, `tests/e2e/` (dashboard check), `.github/workflows/e2e.yml`. Shared: `ci.yml`, `ops/cave_ops/commands/demo.py`.

---

## WP10 — Sensor freshness and controller follow-ups

**Goal.** A room sensor that is alive is never treated as stale, and the open items from the controller's reviews are closed (issues #21 and #13).

**Background.** Concept section 5.4 calls a room sensor stale when no entity of its device has reported for `sensor_stale`. Home Assistant's MQTT entities record no report when a message repeats a value, so a sensor whose temperature, humidity and battery level all stay exactly the same goes stale although it sends a message every hour. The room then falls back to the thermostat's own reading and the temperature feed stops, until a value changes. The device tests pin this as finding F4, a strict expected failure.

**Deliverables**

- Freshness that follows the messages a device sends, not the values that changed. Zigbee2MQTT already adds `last_seen` to every device's state (`advanced.last_seen: ISO_8601` has been in the configuration template since WP2), and the stand-in already publishes it and its discovery entry as Zigbee2MQTT 2.14.3 does. What is missing: Home Assistant's `last_seen` sensor is disabled by default (`enabled_by_default: false` in the discovery entry), so it has no state and the controller cannot see it. Once it is enabled, the existing rule, which takes the newest report of any entity of the sensor's device, counts every message. The expected design is that Zigbee2MQTT's discovery enables it, through `device_options`, `homeassistant`, `last_seen`, `enabled_by_default: true`, set from `compose.yaml` with Zigbee2MQTT's `ZIGBEE2MQTT_CONFIG_*` environment override so that no state file is edited. The stand-in transcribes the `device_options` merge and the per-entity override of Zigbee2MQTT's Home Assistant extension at 2.14.3, with the source cited as `sim/README.md` does for everything else. Read the source at the pinned version before building, including whether `device_options` can be set through the environment; if it shows that this cannot work, choose the mechanism it does support (for example Zigbee2MQTT's availability with a shorter timeout for room sensors, which issue #21 names) and give the reason in the pull request.
- Prefer the value of `last_seen` over the time Home Assistant recorded a report, if the rule can take it: a restart of Home Assistant, and Zigbee2MQTT's republish after it, write every entity again, so a sensor that died looks fresh for `sensor_stale` after every restart. That is today's behaviour too; say what you decided and why.
- A sensor entity that Home Assistant registered as disabled before this change stays disabled, because `enabled_by_default` applies only when an entity is first registered. Say how such an entity gets enabled without the owner doing it by hand (for example by `./cave apply`), and handle what follows from it: enabling an entity makes Home Assistant reload the MQTT integration about half a minute later, and during that reload every MQTT entity is unavailable, which window contacts, `window_unavailable_grace` and the problem sensors see. The change must not touch the Zigbee network key, the paired devices or anything else in Zigbee2MQTT's state. Test it.
- A sensor that stops sending still goes stale after `sensor_stale`, exactly as before. A thermostat's own entities, and FRITZ! devices, are not affected; say why.
- The strict expected failure for F4 is removed from the device tests, the case passes, and the device matrix shows no finding.
- From issue #13:
  - a window contact that is open and whose entity is then removed holds the pause for `window_unavailable_grace`, as an open contact that goes silent already does;
  - the three duplicate-command sequences listed there are either removed or shown, with the reason, to be unavoidable; each is covered by a test that asserts the exact commands sent;
  - a test for each of the three rules the issue lists as untested, each failing when its rule is broken.
- Concept section 5.4, `docs/devices.md`, `docs/pairing.md` and the matching point of `docs/hardware-acceptance.md` say what is now true. Issue #21's own suggestion to turn `last_seen` on in the template is out of date, as described above.

**Acceptance**

- A simulated SNZB-02P that sends identical values every hour for twelve hours keeps its room on the sensor's reading, and the feed continues. Without the change the same test fails.
- A simulated sensor that stops sending goes stale after `sensor_stale`.
- Breaking each new or newly tested rule fails a test; the pull request lists the breakages tried.
- The pipeline is green, including the device matrix without a finding and the end-to-end job.

**Paths:** `custom_components/cave_heating/`, `sim/`, `zigbee2mqtt/`, `compose.yaml`, `tests/cave_heating/`, `tests/sim/`, `tests/devices/`. Shared: `docs/concept.md` (section 5.4), `docs/devices.md` (the device tests and the SNZB-02P), `docs/pairing.md`, `docs/hardware-acceptance.md` (the point about a sensor in a steady room), and, only if enabling existing entities needs it, `ops/cave_ops/commands/apply.py` with its tests in `tests/ops/test_apply.py`.

---

## WP11 — Operations follow-ups and alerts without Home Assistant

**Goal.** The open items from the reviews of the operations commands are closed, the server neither fills its disk nor stops updating over time, and the owner hears about a stack that is down even when Home Assistant cannot tell them (issues #24 and #25, and the `demo` item of #16).

**Deliverables**

- Every item of issue #25. Each change of behaviour has a test that fails without it, and each item that only asks for a test gets one that fails when the code it guards is broken. The item about `runuser` and `HOME`, and what the issue's last paragraph lists as not verifiable in the pipeline (files owned by root, the systemd timers and the boot unit, Docker creating a missing bind-mount source, real power cuts), become a new section, "The server", in `docs/hardware-acceptance.md`: what to do on the real server, what to observe, and what to do with the answer. The two items that matter most in daily use:
  - container images of releases that are no longer needed are removed, so that the disk check does not start refusing updates after many releases. Only images of the repositories named in this project's Compose files are candidates. Of those, the images of the checked-out release and of the release a rollback would return to are kept, and nothing else on the host is touched: never `docker image prune -a`, never `docker system prune`. Nothing is removed while another command holds the lock, while an update is interrupted or a restore unfinished, or while the stack is not running;
  - when the newest release is remembered as failed, the newest release that is not is installed.
- An alert that does not depend on Home Assistant. Today "nothing is running" and "unhealthy" reach only the system journal while Home Assistant is down. Deliver:
  - a new variable in `.env` that names a URL. When it is set, a short text is sent to it with an HTTP POST, as a plain UTF-8 body with the title in a `Title` header. That is ntfy's format, which a self-hosted ntfy and most webhook receivers accept; other servers are not targeted. When the variable is unset, nothing leaves the server and the behaviour is as today. Standard library only. The URL may carry a token: it is never printed, logged or sent anywhere but to itself;
  - what the text contains: the server's name, the state of the stack and the command concerned. No room, no device and no reading, so that device data stays in the home (concept section 10). The guide says that a receiver on the home network keeps everything local and a public one does not;
  - a periodic health watch, a systemd timer that runs every five minutes as the service user, who may ask Docker. It alerts once when the stack has been unhealthy or stopped for fifteen minutes, and once when it is healthy again; both times are constants, named in the guide. It does not take the lock, because a nightly `update` that coincides with it would then refuse; it reads who holds it and stays quiet while a command is at work. An interrupted update and a restore that stopped half-way are incidents: that is when the owner is needed. A stack that is stopped on purpose is not: after `./cave down`, after a restore or undo with `--no-start`, and before the first `up`. `down` records nothing today, so this needs a record: `down` and the `--no-start` paths write it, and `up` clears it. What it has already alerted is remembered below `CAVE_DATA/.cave/`, in a place the service user may write;
  - the same channel for every outcome of `update`, `backup` and `restore` whose message is a warning (for example: rolled back, left unhealthy, nothing running, a restore that stopped half-way), in addition to the notification of concept section 4.5;
  - a send that fails or hangs never fails or delays the command beyond its timeout, and never changes its exit status.
- From issue #24: items 1 to 4, each with a test; items 5 and 6 as corrections of `docs/devices.md`. Item 7, that the check refuses every `climate.cave_*` name, stays as it is, as the issue decided. And `update` does not begin its switch while a thermostat is held by `device-check`; it says so and tries again on its next run.
- From issue #16: the path constants `demo` imports from the `apply` command move to a core module.
- `docs/operations.md`, `docs/devices.md` (the `device-check` section), `docs/install.md` (the new variable and the watch), `ops/README.md`.

A new variable and the fallback channel change contracts: concept sections 4.2 and 4.5 are updated in the same pull request, and `.env.example` and `init` learn the variable.

**Acceptance**

- The reviewers' failing tests named in issues #24 and #25 are in the suite under proper names and pass.
- Against a local HTTP endpoint in the tests: one alert per incident and one all-clear; none when the variable is unset; a hanging or refusing endpoint costs the command no more than its timeout and does not change its exit status.
- After a series of simulated releases, only the images of the running and the previous release remain among this project's images, an unrelated image is untouched, and nothing is removed while maintenance is unfinished or the stack is stopped.
- The watch: no alert for a stack stopped on purpose; one for an interrupted update; none while a command holds the lock; and a coinciding `update` is not refused because of it.
- The tests pass on Python 3.11 and 3.14, and the `provision-host dry run` job shows the new timer.

**Paths:** `ops/`, `scripts/`, `tests/ops/`, `docs/operations.md`, `ops/README.md`. Shared: `docs/concept.md` (sections 4.2 and 4.5), `.env.example`, `docs/devices.md` (the `device-check` section), `docs/install.md`, `docs/hardware-acceptance.md` (the new section only). If WP10 changes `ops/cave_ops/commands/apply.py`, whichever of the two merges second rebases.

---

## WP12 — Notification and dashboard follow-ups

**Goal.** Notifications and the dashboard have no known rough edges (issue #16, and the dashboard item of issue #24).

**Deliverables**

- A high-humidity notification no longer stands for ever once the room's reading is gone: it ends when the room has had no reading for an hour, and does not come back after a restart for a room that has no humidity sensor any more. `docs/dashboard-and-notifications.md` ("What notifies, and when") names that hour.
- The package tests allow a logged error only in the tests that provoke it, and only with the expected text.
- The intermittent failures of the package tests are not part of this package: they kept `main` red, so they are fixed ahead of it in a pull request of their own. The cause, reproduced in the review of this plan, is the tests' frozen clock: Home Assistant runs a time-pattern timer up to half a second after the minute, the test library fires only timers due within half a second of the frozen time, and a clock frozen in the last half-second before a minute boundary can therefore miss every other evaluation. If a package test still fails now and then when this package starts, that comes first; say what it raced with.
- `docs/dashboard-and-notifications.md` says that a first install pushes nothing to the phone for conditions that already exist.
- On the generated dashboard the row of a window contact reads as a window. Today it shows the name Home Assistant derives from the device class, "Wohnzimmer Fenster Door" for a window. The generator knows a contact only by its entity ID, so choose how the label is made (for example the device's name through what the frontend offers, or the room's name with "window" and a number when a room has several), say why, and say what a contact on a balcony door shows. Check every other generated row for the same kind of label.

**Acceptance**

- Each change has a test that fails without it.
- The screenshots of the browser check show the contact rows with the chosen label and no error card.

**Paths:** `homeassistant/packages/`, `tools/render_dashboard.py`, `tests/packages/`, `tests/tools/`, `docs/dashboard-and-notifications.md`. Something outside these paths that shows a defect found here is reported in the pull request and in an issue, not changed.

---

## WP16 — Pipeline diet

**Goal.** A pipeline run costs clearly less than it does now, and checks exactly what it checked before.

**Background.** In November 2026 the pipeline used more than the 2,000 Actions minutes a private repository gets for free. A run billed about 21 minutes, 22 on `main`: GitHub bills every job rounded up to the minute, five jobs take seconds, and the test job had grown to nearly seven minutes. The repository is public since 23 November 2026, so runs on GitHub's runners are free: the diet now buys time, not money.

**Deliverables**

- Fewer, fuller jobs: checks that take seconds share a job with others instead of each billing a minute. What is checked, and that a failing check fails the pipeline, does not change.
- A faster test job, for example by running the tests in parallel, with the same tests and the same coverage report.
- Nothing downloaded twice that can be cached: the browser of the dashboard check, tool and package caches.
- A change that touches only documents does not start the stack, the simulator or the end-to-end checks; the document check still runs. A push to `main` always runs everything, so that every release has passed the whole pipeline.
- `ci-ok` stays the one check that says a commit is good, and it fails when any check it stands for failed or was cancelled. A check that was skipped on purpose under the rule above does not fail it.
- `CLAUDE.md` and the "Shared files" section of this document describe the pipeline as it is afterwards.

**Acceptance**

- A table in the pull request with the billed minutes per job of a run before and after, taken from GitHub's own job data, for a pull request that changes code and for one that changes only a document. The run for a code change bills at most 14 minutes.
- For every check the pipeline made before, the pull request says where it runs now. Each is shown to still fail the pipeline: by a deliberately failing change for each job that was restructured, in as few pipeline runs as possible, and by the workflow's logic for the rest.
- A run on `main` still ends with a release.

**Paths:** `.github/workflows/`, `Makefile`, `pyproject.toml` and `uv.lock` (only for what the faster test job needs), `CLAUDE.md`, the "Shared files" section of `docs/work-packages.md`.

---

## WP17 — Server rehearsal

**Goal.** What the reviews of the operations commands could not verify without root, systemd and a real Docker is verified on a real Debian machine before the owner installs.

**Where it runs.** GitHub's runners are Ubuntu, the provisioning script accepts only Debian 13 and Raspberry Pi OS 64-bit (which is Debian 13 too), on purpose, and a runner cannot reboot. So the rehearsal starts a Debian 13 virtual machine on the runner (QEMU with KVM, from Debian's official cloud image, whose published checksum is verified) and does everything inside it over SSH. The provisioning script's check of the operating system is never switched off, and no check of any command is weakened for the rehearsal. Before anything else is built, the first step shows that the runner offers KVM; without it the rehearsal is not feasible, and the work package says so and stops. Raspberry Pi OS is not covered and stays for the owner's server.

**Deliverables**

- A rehearsal, as a workflow of its own that the ordinary pipeline does not call: it starts on demand, once a week, on a push to `main` that changes the operations commands or the provisioning, and on a pull request that changes the rehearsal itself. It uses the `pull_request` event only, never `pull_request_target`, and no secrets.
- In the virtual machine it provisions the host with the provisioning script for real, installs from a local Git remote that carries releases, and then goes through what an owner does and what happens to a server: `init`, `check`, `up`, `bootstrap`, `apply`; a backup by its systemd unit; an update to a newer release; an update to a release that does not become healthy, and its way back; a restore onto the same state directory and onto a new one; `restore --undo`; a reboot of the machine, after which the stack runs again and the recovery unit has done its part; the machine switched off hard in the middle of an update's switch and started again, after which the update is finished or rolled back and nothing is left half-done; `down`, `up`; and the watch with an alert receiver in the machine: the stack is made unhealthy and left so, in real time, until the alert arrives after its fifteen minutes, and the all-clear after the stack is healthy again.
- After each step it asserts what `docs/operations.md` promises: who owns which file, that the service user can still `apply` after root has run, what `cave status` says, which timers are enabled, which containers run, which images remain, what the receiver got.
- It answers the points of section 6 of `docs/hardware-acceptance.md` that a virtual machine can answer, among them what Docker really prints when images are listed with digests, that Docker refuses to remove an image a stopped container uses, Git run for the service user by root, the timers and the boot order, and a power cut as far as a hard switch-off shows it. That section then says for each point whether the rehearsal covers it or whether it stays for the owner's server.
- A time budget: the whole rehearsal finishes within an hour, the job has a timeout, and the log says how long each part took.
- A step whose failure is a known finding is named in one list, with its issue. The summary reports it as a finding, the job still fails for every other failed step, and a finding that starts to pass fails the job too, as in the device tests. No step is allowed to fail silently.
- Defects the rehearsal finds in the operations commands are fixed in the same pull request when the fix is small, each with a test in the ordinary suite; otherwise they become issues and known findings.
- The rehearsal is documented where the operations commands are: what it proves, how to start it, how long it takes.

**Acceptance**

- The rehearsal has run green on the pull request, and its log shows each step and each assertion by name.
- It fails when it should: shown for three assertions chosen from different steps.
- A table of the points of section 6 with "rehearsal" or "owner's server" for each, and the evidence for the first kind.

**Paths:** a new workflow under `.github/workflows/` and its scripts under `tests/`, `docs/operations.md`, `docs/hardware-acceptance.md` (section 6), and in `ops/` and `scripts/` only the fixes of what it finds.

---

## WP18 — A home with FRITZ! thermostats only

**Goal.** An owner who has a FRITZ!Box and FRITZ! thermostats, and nothing else, gets from the install to heated rooms on a path that the pipeline has run and that the guides describe without a detour through Zigbee.

**Background.** On 28 November 2026 the owner bought three FRITZ!Smart Thermo 302 for a FRITZ!Box 6660 Cable: no coordinator, no room sensor, no window contact. Zigbee2MQTT runs only with the `zigbee` profile, so such a home starts today, and a room may consist of one thermostat. But everything about FRITZ! was built and tested as one room among Zigbee rooms: the demo home's FRITZ! room has a Zigbee room sensor, the device tests run one room at a time, and the guides are written for a Zigbee home in which a FRITZ! thermostat is the exception. Three things follow for such a home:

- With a FRITZ!Box in `.env`, `bootstrap` sets up FRITZ!SmartHome and then FRITZ!Box Tools, which this system uses for presence only. `tests/bootstrap/test_bootstrap_tool.py` runs both of Home Assistant's real config flows, with the client libraries replaced, so the forms are proven; what has never been met is a real TR-064 (the fake FRITZ!Box has none, and the demo leaves FRITZ!Box Tools out). On a real box a failure of its setup ends `bootstrap` before the rooms' schedules are created and before the integrations that onboarding added are removed.
- `ensure_fritz` takes any entry that exists for set up. An entry whose flow succeeded but which did not load stays in Home Assistant, and every later run reports it as set up and succeeds, for FRITZ!SmartHome as for FRITZ!Box Tools.
- The thermostat's own window detection is this home's only window pause. The device tests cover it for one room, and `docs/hardware-acceptance.md` (point 1.2) tells the owner to switch it off because "the room's window contact does the job anyway", which is false here.

**Deliverables**

- **The home in the tests.** A home of three rooms, each with one FRITZ!Smart Thermo 302 and nothing else, on one fake FRITZ!Box, with Home Assistant's real FRITZ!SmartHome integration and no Zigbee device at all. Its `heating.yaml` is the example for such a home in the pairing guide; the document check, and no other test, keeps the two the same. Tests placed in `tests/devices/` are registered in `tests/devices/capabilities.py`, as the device matrix demands; a test of the home rather than of a device may live in a directory of its own that uses the same rig, outside the matrix. The pull request says which was chosen. Against the home:
  - it starts, every room reaches its target and reports no problem, and the commands the box received are asserted exactly, so that a start sends no more than it must;
  - the schedule, away and coming home, boost, a room switched off and on again, the home mode `off` and back, and a dial turned at one thermostat, which changes that room and no other;
  - one thermostat's own window detection, in both ways the fake box can report it: the other rooms are not touched, and the commands are those the single-room test asserts today;
  - the box restarting, as after a FRITZ!OS update. The fake box cannot do that today: it can only mark one thermostat as not present, and its server always answers and never forgets a session. It gains a state in which it is down (requests fail as they do against a box that is restarting, and sessions are lost), switched through the runtime and the control API as the other behaviours are, with the integration's behaviour at the pinned version read first and cited as `sim/README.md` does. The test asserts what the rooms and their problem sensors say meanwhile, and that afterwards each thermostat is brought in line with the fewest commands;
  - each room shows its thermostat's own reading as its temperature, and neither the room nor its problem sensor says that a sensor or a window contact is missing;
  - with the notification package on the same home: nothing needs attention while all is well, and a low battery and a thermostat that stays unavailable are reported, with the entities the real integration creates for a thermostat.
- **The dashboard of such a room in a browser.** That first-run setup creates the schedule of a room with one thermostat, and that the generator accepts a minimal room, is tested already (`tests/e2e/test_first_run.py` with `tests/e2e/first_run_heating.yaml`, `tests/tools/test_render_dashboard.py`). New is the browser check: the card of a room that has a FRITZ! thermostat and nothing else shows no error card. One such room added to the demo home is enough; a second stack is not asked for. Every room has `binary_sensor.cave_<room>_window_open`, and the dashboard shows it for every room; in a room without contacts it can never change. The generator leaves that row out for such a room, with a test, and the pull request says what else on the card stands for something the room does not have. The pull request also says what the end-to-end job takes before and after.
- **First-run setup and the two FRITZ! integrations.**
  - Heating does not need FRITZ!Box Tools. When its setup fails, for whatever reason (TR-064 switched off in the box, the user lacking the permission, a flow that differs from what `bootstrap` expects, an entry that does not load), `bootstrap` does everything else and exits with status 0. Its closing line, and the last line the `cave` command prints after it, say that presence from the FRITZ!Box is not set up, why, where the guide says what to change in the box, and that the next run looks again; such a run never ends with "nothing to change". A flow it began is not left open in Home Assistant.
  - A failure of FRITZ!SmartHome stays an error, because the thermostats depend on it, but it no longer costs the steps that do not: they are done first or all the same, and the exit status is non-zero. Its message names what to check in the box (the address, the user, the Smart Home permission) besides Home Assistant's own error.
  - An entry that exists is looked at on every run, not taken for set up: one that is not loaded is waited for as a new one is, and if it stays so, it is reported as above, a warning for FRITZ!Box Tools and an error for FRITZ!SmartHome. `bootstrap` removes no entry, because the owner may have made it.
  - Concept section 8 says, without a condition, that `bootstrap` sets up the FRITZ! integrations. That is not one of the contract sections, so the concept is not edited and the pull request describes the difference. A fake TR-064 is not part of this package: presence stays on the hardware acceptance checklist.
- **The guides, for this owner.** Each says what is true for a home without Zigbee, where a reader looks for it:
  - `README.md` and `docs/hardware.md`: what to buy for a home with FRITZ! thermostats only, what such a home does without (regulation on a room sensor, humidity warnings, the window pause from a contact), and what each of these would take later; for a FRITZ! room sensor and window contact that is work package 19, and the guide claims nothing about them that is not sourced;
  - `docs/install.md`: which steps such an owner skips, and that the FRITZ!Box user comes before `bootstrap`;
  - `docs/pairing.md`: the order of the steps for such a home; the example `heating.yaml` of three rooms; the sentence about starting a registration from the box's own pages, which is hedged today: the owner's FRITZ!Box 6660 Cable shows the button "FRITZ!Smart-Home-Gerät anmelden" under Smart Home, Geräte und Gruppen (seen on 28 November 2026; say only what was seen, the buttons stay the documented way); what the room's temperature is without a room sensor, and the box's own correction for a thermostat that measures next to the radiator (an offset in the thermostat's profile; AVM's knowledge base article 3422, "Am FRITZ!-Heizkörperregler gemessene Temperatur anpassen", whose labels are to be read at the source), with what the controller makes of a changed measurement (concept section 5.5) shown by a test or by the rule it follows from;
  - the window pause of such a home, in `docs/pairing.md` and in point 1.2 of `docs/hardware-acceptance.md`: the thermostat's own detection stays on and is all there is, so the advice to switch it off holds only for a room with a contact, and the guide says what is left when the detection has to go. The guide also says that the integration's "Open window detected" sensor does not belong under `windows:`, and a test shows what a room does when it is listed there all the same, so that the reason given is true;
  - `docs/dashboard-and-notifications.md`: what such a home is and is not notified about;
  - `docs/hardware-acceptance.md`: the list for such a home, in the order of the first day: which points apply, which do not, and what the owner writes down.
- `sim/README.md`, for the fake box's new state and, if the demo home changes, its entity IDs, with the tests that pin them.

**Acceptance**

- Each test of the first deliverable fails when the rule it stands for is broken; the pull request lists the breakages tried.
- A test in which the setup of FRITZ!Box Tools fails: the schedules exist afterwards and the onboarding integrations are gone, the output names what is missing and does not say "nothing to change", the exit status is 0, no flow is left open, and a second run looks again. A test in which an entry of each integration exists but does not load: a warning and status 0 for FRITZ!Box Tools, an error for FRITZ!SmartHome, on the first run and on the second. A test in which FRITZ!SmartHome fails: the schedules exist all the same and the exit status is non-zero. Without the change each of them fails.
- The fake box's down state is tested in `tests/sim/` against what the integration's client library does, not only through Home Assistant.
- The screenshots of the browser check show the card of a room that has a FRITZ! thermostat and nothing else, without a window row.
- The pipeline is green, with the device matrix and the end-to-end job, and so is the server rehearsal, which runs because `tools/` changes.

**Paths:** `tools/bootstrap.py`, `tools/render_dashboard.py`, `ops/cave_ops/commands/bootstrap.py`, `sim/cave_sim/` (the fake FRITZ!Box, and the runtime and control API for its new state), `sim/demo/`, `tests/devices/` or a new directory for the home's tests, `tests/sim/`, `tests/demo/`, `tests/e2e/`, `tests/bootstrap/`, `tests/ops/test_bootstrap.py`, `tests/packages/`, `tests/tools/`, `tests/docs/`. Shared: `README.md`, `docs/hardware.md`, `docs/install.md`, `docs/pairing.md`, `docs/dashboard-and-notifications.md`, `docs/hardware-acceptance.md`, `docs/phone-and-remote.md` (only what it says about `bootstrap` and FRITZ!Box Tools), `sim/README.md`, and `Makefile` and `pyproject.toml` only if a new test directory needs an entry. A defect this home shows in the controller or the notification package is fixed in the same pull request when the fix is small, with a test; otherwise it becomes an issue and a strict expected failure.

---

## WP20 — The system on ARM64

**Goal.** What the guides promise for a Raspberry Pi is shown on ARM64 before the owner installs on one: the images exist and start, first-run setup and the demo work, and the provisioning finds its packages.

**Background.** `docs/hardware.md` calls a Raspberry Pi 4 or 5 that the owner already has "fine to start on", and says that all images the system uses exist for x86-64 and ARM64. Nothing has ever run on ARM64: every job of the pipeline and the server rehearsal run on `ubuntu-24.04`, which is x86-64. What can differ by processor: an image without an ARM64 build (Dependabot moves the image versions every week), the simulator image that is built here from `sim/Dockerfile` with the packages in `uv.lock`, the browser of the dashboard check, how long Home Assistant takes to start, and the packages `scripts/provision-host.sh` installs from Docker's repository for the processor `dpkg` reports. What cannot differ is the Python and YAML of this repository, which is the same on both.

**Where it runs.** On GitHub's ARM64 runner, `ubuntu-24.04-arm`, a standard runner and as such free of charge for a public repository (GitHub's reference for its hosted runners, read on 28 November 2026). It has Docker, Compose and Buildx. It has no KVM (`actions/runner-images` issue 14062, closed as not planned on 20 August 2026), so the server rehearsal stays on x86-64 and is not part of this package; emulating an ARM64 machine on an x86-64 runner is not asked for either, it would take hours. A first step of the run still records what the runner offers, `/dev/kvm` included, so that a change shows.

**Deliverables**

- The checks that need containers, on ARM64: the stack check, the simulator check, first-run setup, the dashboard in a browser and the scenarios on the demo, which is what the job in `e2e.yml` runs, unchanged in what it asserts. The same steps run on both processors from one definition, through an input of `e2e.yml` that names the runner; they are not copied.
- Every container the run starts is asserted to run an image of the runner's own processor, by a step that fails the run otherwise. A line in the log is not enough: Docker can pull an image built for another processor with only a warning, and may even run it emulated.
- Failures of the test machine are kept apart from failures of the system. The job installs the whole development group (`make setup`), Home Assistant included; a development-only package without an ARM64 build says nothing about an owner's server. Such a case, and any check that cannot run on ARM64, is named in one list with its reason, the summary reports it, and the checks that do not need it still run. None is skipped silently.
- When it runs, written into the workflow as explicit paths, as `server-rehearsal.yml` does:
  - on demand and once a week;
  - on every push to `main`, so that each release has an ARM64 result;
  - on a pull request that changes what can differ by processor or what the run itself is: `compose.yaml`, `compose.sim.yaml`, `sim/Dockerfile` and its ignore file, `uv.lock`, `pyproject.toml`, `.github/workflows/e2e.yml`, the new workflow, `.github/actions/**` and `tests/e2e/**`. That includes Dependabot's weekly pull requests for image versions, which is when an image without an ARM64 build would arrive. A pull request that changes only this repository's Python or YAML elsewhere does not start it: the x86-64 run decides that, and the push to `main` runs ARM64 afterwards.
  - A newer commit of a pull request cancels the run of the one before; every other run completes.
  - It is not part of `ci-ok`, as the server rehearsal is not: when it ran on a pull request, it has to be green before the merge, and `CLAUDE.md` says so. Only the `pull_request` event, never `pull_request_target`, and no secrets.
- The provisioning on ARM64, as far as it can be shown without a server: that every package `scripts/provision-host.sh` would install exists for Debian 13 on ARM64 in the repositories it sets up, and that its dry run on the ARM64 runner names the ARM64 repository. The script's check of the operating system is not switched off.
- What the run measures and the guide then says: how long Home Assistant takes to become healthy on the ARM64 runner next to the x86-64 one, with the note that a runner is not a Raspberry Pi. If a start period or timeout in `compose.yaml` or the `cave` command turns out to be too short there, that is a finding: fixed in the same pull request when the fix is a number, with the measurement in the pull request; otherwise an issue.
- The guides say what is now proven and what is not: `docs/hardware.md` (the sentence about the images), `docs/install.md`, `docs/operations.md` (next to where the server rehearsal is described: what the ARM64 run proves, how to start it, how long it takes) and section 6 of `docs/hardware-acceptance.md`: per point, whether ARM64 is covered by a run or stays for the owner's Raspberry Pi. Raspberry Pi OS itself, its boot, an SD card, the Pi's speed and everything the server rehearsal shows only on x86-64 stay for the owner's server.

**Acceptance**

- A run on the pull request is green on ARM64, with the assertion of the containers' processor in its log.
- It fails when it should, shown twice, with the failed runs linked: an image pinned to the digest of its x86-64 build alone, which the processor assertion (or the pull) refuses; and one assertion of the end-to-end check broken on purpose.
- The ordinary pipeline is unchanged in what it checks and in its billed minutes on a pull request that does not start the ARM64 run; the pull request shows the job data of a run before and after.
- The pull request has a table: each check, whether it ran on ARM64, and the time it took on each processor.

**Paths:** `.github/workflows/` (a new workflow, and `e2e.yml` only for what lets one definition run on both runners), `.github/actions/`, `tests/e2e/` (only where a script or test assumes x86-64), `compose.yaml` and `ops/` (only a start period or timeout that a measurement shows to be too short), `scripts/provision-host.sh` (only a defect found), `CLAUDE.md`, the "Shared files" section of this document, `docs/hardware.md`, `docs/install.md`, `docs/operations.md`, `docs/hardware-acceptance.md` (section 6).

---

## WP21 — A simulated Shelly and garage door

**Goal.** Home Assistant's real Shelly integration talks to a simulated Shelly 1 Gen4 that has a garage door behind it, so that everything work package 22 builds is tested before it reaches the real door (concept sections 8 and 13, requirements R3 and R7).

**Background.** The owner's garage door opener, a Hörmann SupraMatic E of series 2, is to be driven by a Shelly 1 Gen4 wired to its push-button terminals, with a wired reed contact on the Shelly's input (concept section 13.1). Nothing of this is in the repository. Home Assistant's Shelly integration at the pinned version requires `aioshelly==13.34.1`, which the development environment does not install: the test library brings Home Assistant without the requirements of its integrations, which is why `paho-mqtt` and `pyfritzhome` are pinned by hand and checked by `make versions`. The integration also depends on other integrations of Home Assistant, Bluetooth among them. It creates a binary sensor for an input only when the input's type is a switch, not a button, and it has no entity for the settings that matter here (detached, the state when power returns, the automatic switch-off, inversion). It is pushed state changes by the device and tries to reconnect every 60 seconds. No real Shelly 1 Gen4 has been seen: what it reports is known from Shelly's documentation and from the client library only.

**Deliverables**

- `aioshelly` in the `dev` group at exactly the version Home Assistant requires, checked by `make versions` as the other two client libraries are.
- **The simulated Shelly**, in `sim/`. It answers what `aioshelly` at the pinned version asks of a device of this generation and what the Shelly integration needs to set up a Shelly 1 Gen4 and to keep it: the device's description, its configuration, its status, the changes it pushes, and the command that switches the relay. With and without a device password, because the guide will tell the owner to set one. Transcribed from Shelly's API documentation and from `aioshelly`'s source, each cited in `sim/README.md` as for the other simulators, with the known differences listed. Which values are from documentation and which are assumed is stated, and `docs/hardware-acceptance.md` gets a point for recording the real device's answers, so that the simulator can be corrected from them.
- **The settings that matter for a door**, each settable in the home's description and through the control API, because work package 22 has to show what happens with each wrong one: the input's type (switch or button), whether it is inverted, whether it is detached from the relay, what the relay does when power returns (off, on, as before), and after how long it switches off by itself.
- **The door model** behind it: with each impulse (the relay closing; a relay that stays closed is one impulse) the next step of open, stop, close, stop; a travel time; the contact, closed only while the door is completely closed; a door that is locked and does not move; an impulse from the remote, sent through the control API, which the Shelly does not see. The opener's sequence is taken from Hörmann's manual for the series, cited; what the manual does not settle is configurable and listed as open.
- **What can go wrong**, through the control API: the device loses the Wi-Fi and returns; it loses power and returns, with what its setting then does to the relay and so to the door; a command arrives just as the connection drops; the contact's wire breaks (it reads not closed); the contact sticks at closed; the magnet has shifted (it reads not closed although the door is closed).
- **The home's description** gains an optional garage door, and the demo home has one. The first-run tool gains the step that sets the Shelly integration up through its config flow, with the device's address and port, switched on by a setting that only `cave demo` passes, as the demo's presence switch is. `.env` and a real home's first-run setup do not change: on a real home the owner adds the device in Home Assistant's UI, which work package 23's guide describes.
- **Tests.**
  - In `tests/sim/`: the real `aioshelly` client against the simulated device, as `tests/sim/test_fritzbox.py` drives the real `pyfritzhome`.
  - Device tests through Home Assistant's real Shelly integration, in-process: which entities appear for the relay and for the input (their IDs are recorded, because work package 22's validator and work package 23's guide rely on them), that none appears for a button input, an impulse seen as on and then off, a change of the contact reaching Home Assistant and within what time, unavailable and back, the device password. The device is in the device matrix with its own capabilities. Replacing the integration's client by a mock is not a device test: the point is the real client against the simulated device. What that needs is expected to be the test library's fixtures for Bluetooth, its HTTP server, the simulated device on a port of 127.0.0.1, and that port in the config entry; if it needs more, the pull request says what stood in the way and how it was solved.
  - End to end: the demo's first run sets the device up, and an impulse sent through Home Assistant moves the simulated door and the contact follows. The pull request says what the job takes before and after.
- `sim/README.md`, `docs/devices.md`, `docs/demo.md`.

**Acceptance**

- Each behaviour of the simulated device and of the door model has a test that fails when the behaviour is broken; the pull request lists the breakages tried.
- The device matrix shows the Shelly without a finding, or with findings that are named, each with an issue.
- The pipeline is green with the end-to-end job, and so are the ARM64 run, which starts because `uv.lock` and the simulator's Compose file change, and the server rehearsal, which starts because `tools/` and `ops/` change.

**Paths:** `sim/`, `compose.sim.yaml`, `tests/sim/`, `tests/devices/`, `tests/demo/`, `tests/e2e/`, `tools/bootstrap.py` and `ops/cave_ops/commands/demo.py` (only the step for the demo and its setting) with `tests/bootstrap/` and `tests/ops/`, `ops/cave_ops/versioncheck.py` with its tests, `pyproject.toml`, `uv.lock`. Shared: `sim/README.md`, `docs/devices.md`, `docs/demo.md`, `docs/hardware-acceptance.md` (the one new point).

---

## WP22 — The garage door

**Goal.** The system shows the garage door, opens it on command, closes it where concept section 13 allows that, and opens it by itself on arrival, under the rules of that section and nothing else (requirement R10).

**Background.** This is the first thing in the system that moves something a person or a car can stand under, and the first that acts on a phone's whereabouts. Every rule of concept section 13.3 is therefore a safety rule: a test for each, the impulses counted exactly, and no rule left to a setting of the device alone. The owner does not know yet whether the door has a light barrier, so the case without one (G9) is the one that will run first.

**Deliverables**

- **The logic**, as a custom integration of its own, `cave_garage`, next to `cave_heating` under `custom_components/` (not part of `cave_heating`, which stays about heating): the cover entity, the switch for arrival opening with its own storage (concept section 13.4), the problem sensor and the way a person clears it, rules G1 to G9 and every clause of the arrival rule, including what concept section 13.4 leaves to this work package: when a condition counts as current. What has to outlast a restart is stored: the switch, a standing problem, and when the door left closed (G8). Unit tests with simulated time, one or more for every rule and every clause.
- **Its configuration** (concept section 13.5): optional, versioned, validated completely by `./cave apply` with each error named by its field, among them: no condition entity for the arrival rule; without a light barrier, an arrival entity or a phone at home that is not of the two kinds G9 allows, a missing phone at home, and arrival opening without the owner's acceptance. An applied copy as for `heating.yaml`. `cave update` checks the applied copy against a new release before it stops anything, as it does for `heating.yaml` in `ops/cave_ops/commands/update.py`; a home without a garage door has no such copy, and then there is nothing to check and the update goes on. The update's advice for a refused copy, which names `heating.yaml` today, names the right file, and `docs/operations.md` says what the owner does then. A home that configures no garage door has nothing of it. The pull request writes the file, its keys, the entity IDs and the services into concept section 13.5, and `CLAUDE.md` and the top of this document then name that subsection among the contract sections.
- **In the stack:** the integration mounted and enabled as `cave_heating` is (`compose.yaml`, `homeassistant/configuration.yaml`), checked by hassfest and mypy. While a garage door is configured, `cave_garage` is part of "Healthy" (concept section 4.5) as `cave_heating` is, so that an update whose integration does not load is rolled back. The door's file, its applied copy and its validator go into concept sections 4.2, 4.4 and 4.5 in the same pull request, as the overlap paragraph above says. The switch's stored value is not in what `cave backup` archives, or is removed by `cave restore`, whichever is the smaller change; the pull request says which and shows that after a restore the switch is off.
- **The card** on the dashboard, generated by `apply`: the door's state; opening behind a confirmation, with the sentence that it is for a person who sees the door; closing only with a light barrier in the configuration; the switch for arrival opening; the problem sensor and how to clear it. No card without a configured door.
- **The notifications** of G8, through `script.cave_notify`, in the notification package or the integration, whichever keeps each testable; the pull request says where and why.
- **Reference documentation** of the configuration, the entities and the rules where a user would look: the integration's own README, as `cave_heating` has one. Every green `main` is released to the owner's server, so this ships before the owner's guide of work package 23: the README says at its top that the real door is not connected before that guide exists, and nothing of the garage door exists on a server without a configuration.
- **Device tests** with the integration on top of Home Assistant's real Shelly integration and the simulated device of work package 21: every rule again, and what only the device can show: each wrong setting of the Shelly (G7), the device unreachable and back, a command as the connection drops, power lost and back, the remote used behind the system's back, the locked door, and each wrong contact (wire broken, stuck at closed, magnet shifted), with what the door did and that the system stopped after it (G2). And G9 without a light barrier, which is how the owner's home starts and which the demo does not show: an arrival and a phone at home from a tracker whose source is the router, a command refused while no named phone is at home, a person entity and a location tracker refused, closing not offered.
- **End to end** on the demo, whose home gets the garage door's configuration, with a comment in it that its light barrier belongs to the simulated door and is no example for a real home: opening through Home Assistant; the arrival rule opens once and not twice; Home Assistant restarted with the door closed and with it open, and the simulated device received no impulse (G6); the browser check shows the card.

**Acceptance**

- For every rule G1 to G9 and every clause of the arrival rule, a test that fails when the rule is broken; the pull request has the table of rules, tests and breakages tried.
- Every test in which an impulse could be sent asserts exactly how many were sent: at the entity that stands for the relay in unit tests, at the simulated device in device and end-to-end tests.
- A home without a configured garage door has no entity, card or notification of it, shown by a test.
- G6 is shown in-process and end to end for a restart. For an update, a rollback and a restore the pull request says, by what they do to Home Assistant, why the restart tests cover them, or adds what is missing.
- The pipeline is green with the device matrix, the end-to-end job, the server rehearsal and the ARM64 run, which start because `compose.yaml` changes.

**Paths:** the new integration `cave_garage` under `custom_components/`, `compose.yaml`, `homeassistant/configuration.yaml`, `homeassistant/packages/`, `tools/render_dashboard.py`, `ops/cave_ops/commands/apply.py`, `ops/cave_ops/commands/update.py` (the check of the applied copy), `ops/cave_ops/commands/demo.py`, `ops/cave_ops/commands/backup.py` or `restore.py` (only for the switch's stored value), `sim/demo/`, `tests/` (a directory for the integration with its own `conftest.py`, `tests/devices/`, `tests/packages/`, `tests/tools/`, `tests/ops/`, `tests/demo/`, `tests/e2e/`). Shared: `docs/concept.md` (sections 4.2, 4.4 and 4.5 for the door's file, its validator and "Healthy"; sections 13.4 and 13.5 where they leave something to this work package, and what else of section 13 the build shows to be wrong, each named in the pull request), `CLAUDE.md`, the top of this document, `docs/dashboard-and-notifications.md`, `docs/demo.md`, `docs/operations.md` (only the update's refusal), `.github/workflows/ci.yml` and `Makefile` only where hassfest, mypy or the tests have to be told about the second integration.

---

## WP23 — The garage door's guide and checklist

**Goal.** The owner gets from the parts on the table to a door that opens on arrival, in an order in which no step can move the door by surprise, and has checked on the real door what the tests could only simulate.

**Background.** The hardware statements in concept section 13.1 are the owner's research and unconfirmed. This work package is where each is read at its source. Its reader will have the opener's cover off and a wire in the hand, so what it says has to be right or marked as not known.

**Deliverables**

- **The guide**, a document of its own in `docs/` for the garage door, in the order the owner works:
  1. What to buy, and how to tell whether the door has a light barrier, with what follows from the answer (G9).
  2. Check the Wi-Fi in the garage.
  3. Set the Shelly up on the table, before it touches the opener: Wi-Fi, firmware, cloud off, the password, and every setting of G7, each with where it is in the Shelly's own pages and why it matters; then try on the table that the relay does not follow the input and stays off when power returns.
  4. Pull the opener's plug and wire it: which terminals, which polarity, what the output can deliver against what the Shelly draws, each with its source in Hörmann's manual for the series and Shelly's documentation, or marked as not confirmed.
  5. Mount the contact so that it fails to the safe side, with what a steel door means for a reed contact.
  6. Add the device in Home Assistant; describe the door and apply.
  7. Do the checklist.
  8. Set up the phone for the arrival rule: each documented arrival entity (the FRITZ!Box's tracker needs FRITZ!Box Tools, which first-run setup may have left out), the helper the phone app's Wi-Fi connection needs, the sensor for the car connection, the phone that counts as at home for a command, and what each depends on.
  9. Only then switch arrival opening on.
- What Hörmann's documentation says about operating the door without sight of it, quoted with its source, next to G3 and G9. What the applicable standard requires is named only as far as a source that was read supports it.
- **The checklist**, a new section of `docs/hardware-acceptance.md` for the real door: the Shelly's settings tried on the table; the voltage at the opener's terminal with the Shelly connected; the device's real answers recorded for the simulator; power cut and return with the door closed; the contact's two states and a pulled wire; the time Home Assistant needs to see a change; each rule once on the real door, among them a locked door and the opener's force limit against an obstacle as its manual describes the test; whether the phone reports the car connection in time when it joins the Wi-Fi, on a round trip and on a walk home without the car; where the phone joins the Wi-Fi compared with where the door comes into view; a drive past the house and a short stop in front of it; whether the FRITZ!Box shows a phone that is connected through the VPN as at home; and the arrival rule tried with arrival opening on while someone stands at the door.
- `README.md`, `docs/install.md` (that the garage door is optional and where its guide is), `docs/dashboard-and-notifications.md` (what the owner is told about the door), `docs/operations.md` (that an update, a rollback and a restore send no impulse and leave arrival opening off after a restore, and that the backup contains the door's configuration).

**Acceptance**

- Every statement about the opener and the Shelly in the guide has a source that the pull request lists with what was read there, or is marked as not confirmed without the hardware. The reviewer opens the sources.
- Every command, setting name, entity and message the guide quotes matches the code; the document check pins what it can.
- The order of the guide is shown to be safe: for each step, the pull request says what could move the door at that point and why it does not.

**Paths:** the new guide for the garage door in `docs/`, `docs/hardware-acceptance.md`, `README.md`, `docs/install.md`, `docs/dashboard-and-notifications.md`, `docs/operations.md`, `tests/docs/`. A defect in work package 22's reference documentation or messages that the guide shows is fixed here when it is a sentence, otherwise it becomes an issue.

---

## WP24 — A simulated PortaSplit

**Goal.** Home Assistant's own Midea integration talks to a simulated Midea PortaSplit on the local network, so that everything work package 25 builds is tested before it reaches the real unit (concept sections 8 and 14, requirements R3 and R7).

**Background.** The owner's PortaSplit is to be controlled through Home Assistant's own "Midea" integration (concept section 14.1). At the pinned Home Assistant 2026.10.4 it requires `midea-local==12.2.0`, which the development environment does not install, for the same reason as `paho-mqtt`, `pyfritzhome` and `aioshelly`. The client finds a unit by a UDP message to ports 6445 and 20086 of the address it is given, then keeps one TCP connection to port 6444: a handshake with the unit's token (protocol version 3), messages encrypted with its key, a capability query that decides which modes and entities Home Assistant shows, a status query every 30 seconds, a heartbeat every 10, changes the unit pushes, and a reconnect with a back-off from 5 seconds to 10 minutes. The integration's config flow takes the token and key typed in without contacting any cloud, which is how the tests and the demo set it up. No real PortaSplit's messages have been recorded: what it sends is known from `midea-local`'s source and from reports (concept section 16).

**Deliverables**

- `midea-local` in the `dev` group at exactly the version Home Assistant requires, checked by `make versions` as the other client libraries are, and excluded from Dependabot like them.
- **The simulated PortaSplit**, in `sim/`: the discovery answer, the version 3 handshake with a token and key of the demo's own, the encryption, and the air conditioner's messages that `midea-local` at the pinned version sends and parses: capabilities, status, set, the new-protocol properties among them the outdoor unit's silent mode, and the pushed changes. Its capabilities are those reported for a PortaSplit (concept section 14.1: modes off, auto, cool, dry, heat and fan only, 16 to 30 °C, the fan modes, swing, the presets), and a variant without heat stands for the PortaSplit Cool. Transcribed from `midea-local`'s source, each message cited in `sim/README.md` as for the other simulators, with what is taken from documentation, what from reports and what is assumed, and with the known differences. A unit with a wrong token or key refuses the handshake as a real one does. The simulator does its own encryption with `cryptography`, which Home Assistant pins exactly and which therefore fits the `sim` dependency group; it imports nothing from `midealocal`, so that client and simulator agree because both follow the protocol, not by construction.
- **The unit model** behind it: its own regulation (in cool, the compressor runs while its own reading is above its target and stops below it, the fan keeps running); the compressor's protection, which delays a start for up to three minutes after a stop; what it does with a target it is sent: kept, rounded up to a whole degree as core issue 194444 reports, or clamped, configurable; ECO raising a target below 24 °C to 24 °C and sleep shifting it, as the manual describes; and the room model of section 8 extended so that cooling lowers the room's temperature and the outdoor temperature raises it, with the unit's own reading near the floor allowed to differ from the room's.
- **What can go wrong**, through the control API: a change at the remote, the panel or the app, which reaches the system only as a pushed report; the water tank full, after which the unit stops (what it reports then is not known, so the report is configurable and listed as open); power lost and back, with what the unit does after it (off, or as before: configurable, open); the Wi-Fi lost and back, both silently (no answer, the connection left open, which the client notices only after about two minutes) and with a refused connection, including the hourly drop of a unit whose internet access is blocked; capabilities that omit modes, as Midea AC LAN issue 1008 reports for a PortaSplit; the connection closed by the unit and new ones refused for a while, as Midea Smart AC's README describes; commands that arrive in quick succession and are lost, as core issue 195799 reports, switchable, so that work package 25 can show rule C10.
- **The demo** gains a PortaSplit and the first-run tool a step that sets up the Midea integration through its manual flow with the simulator's ID, address, port, token and key, switched on by a setting that only `cave demo` passes, as for the Shelly in work package 21. The client takes the unit's address from the sender of the discovery reply and the manual flow accepts exactly one reply from exactly that address, so in the demo the reply has to come back from 127.0.0.1 through Docker's UDP port publishing; the end-to-end job proves that first, before anything else of this package is built on it. `.env` and a real home's first-run setup do not change: the owner adds the unit in Home Assistant's UI, as work package 26's guide describes. The simulator's ports in `compose.sim.yaml` (the discovery port 6445/UDP, which the client does not let one change, and a TCP port) change the simulator's row in concept section 4.1, which this package updates as a contract change.
- **Tests.**
  - In `tests/sim/`: the real `midea-local` client against the simulated unit: discovery, connect and handshake, a wrong key refused, capabilities, status, set, a pushed change, and a reconnect after the unit dropped.
  - Device tests through Home Assistant's real Midea integration, in-process: the manual config flow with token and key, and that it contacts nothing but the simulated unit; which entities appear for a PortaSplit and for a PortaSplit Cool, with their IDs recorded, because work package 25's validator and work package 26's guide rely on them; the climate entity's modes, range and step; a command and its report; a change at the remote reaching Home Assistant and within what time; the unit unreachable and back, and the time until Home Assistant sees it again after a short and after a long outage; a restart of Home Assistant with the unit cooling. The unit is in the device matrix with its own capabilities. Replacing `midea-local` by a mock is not a device test. The library runs a thread per unit and discovery needs the fixed UDP port 6445; if the test library's check for lingering threads or the parallel test workers stand in the way, the pull request says what stood in the way and how it was solved.
  - End to end: the demo's first run sets the unit up, and a command sent through Home Assistant changes the simulated unit, and the room model follows. The pull request says what the job takes before and after.
- `sim/README.md`, `docs/devices.md`, `docs/demo.md`, and a point in `docs/hardware-acceptance.md` for recording the real unit's messages, so that the simulator can be corrected from them.

**Acceptance**

- Each behaviour of the simulated unit and of the unit model has a test that fails when the behaviour is broken; the pull request lists the breakages tried.
- The device matrix shows the PortaSplit without a finding, or with findings that are named, each with an issue.
- The pipeline is green with the end-to-end job, and so are the ARM64 run, which starts because `uv.lock` and the simulator's Compose file change, and the server rehearsal, which starts because `tools/` and `ops/` change.

**Paths:** `sim/`, `compose.sim.yaml`, `tests/sim/`, `tests/devices/`, `tests/demo/`, `tests/e2e/`, `tools/bootstrap.py` and `ops/cave_ops/commands/demo.py` (only the step for the demo and its setting) with `tests/bootstrap/` and `tests/ops/`, `ops/cave_ops/versioncheck.py` with its tests, `.github/dependabot.yml`, `pyproject.toml`, `uv.lock`. Shared: `docs/concept.md` (the simulator's row in section 4.1), `sim/README.md`, `docs/devices.md`, `docs/demo.md`, `docs/hardware-acceptance.md` (the one new point).

---

## WP25 — Cooling

**Goal.** The system cools a room with the PortaSplit by its temperature, on a schedule and only while someone is home, under the rules of concept section 14 and nothing else (requirement R11).

**Background.** The heating's controller is the most carefully tested part of the system, and cooling must not change it. Cooling therefore reads the heating's contracts that concept section 14.4 lists and is otherwise separate. Its rules are about a compressor, a person who changes the unit with a remote that the system cannot see, and an interlock with the radiators: each gets a test, and every command to the unit is counted.

**Deliverables**

- **The logic**, as a custom integration of its own, `cave_cooling`, next to `cave_heating` under `custom_components/`: per cooled room the entities of concept section 14.5, rules C1 to C12, and what has to outlast a restart (each room's override, the times of the last start and stop, the start delay, the target). The decisions are a pure module without Home Assistant imports, as in `cave_heating`, with unit tests in simulated time, one or more for every rule and every clause of a rule. Where the heating's controller already solves the same problem (confirmation of a command, telling a hand change from a late report, the command budget), the pull request says whether it shares that code or copies the rule, and why; the heating's behaviour does not change either way, shown by its tests passing unchanged.
- **Its configuration** (concept section 14.5): optional, versioned, validated completely by `./cave apply` with each error named by its field, among them: a unit entity that is not a climate entity, a heating room that `heating.yaml` does not have, two rooms with one unit, a timing value out of range. An applied copy as for `heating.yaml`, checked by `cave update` against a new release before it stops anything; a home without cooling has no copy and nothing to check. The pull request writes the file, its keys, the entity IDs, the reasons and the services into concept section 14.5, and `CLAUDE.md` and the top of this document then name that subsection among the contract sections.
- **In the stack:** the integration mounted and enabled as `cave_heating` is (`compose.yaml`, `homeassistant/configuration.yaml`), checked by hassfest and mypy. While a cooled room is configured, `cave_cooling` is part of "Healthy" (concept section 4.5) as `cave_heating` is, so that an update whose integration does not load is rolled back. The cooling's file, its applied copy and its validator go into concept sections 4.2, 4.4 and 4.5 in the same pull request, as the overlap paragraph above says.
- **The card** on the dashboard, generated by `apply`: per cooled room the deciding temperature and where it comes from, the cooling target, whether the unit cools and the reason, the room's off switch, the resume button and the problem sensor. No card without a cooled room.
- **The notifications** of C12, through `script.cave_notify`, in the notification package or the integration, whichever keeps each testable; the pull request says where and why.
- **Reference documentation** of the configuration, the entities and the rules in the integration's own README. It says at its top that the real unit is added after work package 26's guide exists.
- **Device tests** with the integration on top of Home Assistant's real Midea integration and the simulated unit of work package 24: every rule again, and what only the device can show: C1 against the heating's real entities (the home mode `off` and back, a room switched off, a heating room in `auto`); a change at the remote, a change of fan mode at the remote, which starts no override; the unit stopping by itself with a full tank; power lost and back with both behaviours of the unit; the Wi-Fi lost for a minute and for an hour; commands in quick succession that the unit loses, which C10 must not send; the protection delay after a stop; quiet hours on a unit with and without the outdoor unit's silent switch; a unit that rounds a half degree up or clamps the target, which counts as confirmed and starts neither an override nor a resend (C10); ECO and sleep switched on at the remote, after which the system sends no target (C4); a heating room whose thermostat is still `pending` after the home mode went `off`, one whose off command is still in the heating's `debounce`, and one whose off command the heating's command budget holds back, each of which keeps the room from cooling until the thermostat's own entity reports off (C1); a thermostat that is `blocked` or `unavailable` in summer, with the notification naming it; a unit whose climate entity stops offering `cool`; the room sensor going stale and the unit's reading taking over.
- **End to end** on the demo, whose home gets a cooled room: cooling starts and ends with the room model, the schedule and quiet hours, presence away and back, the heating's home mode switched to `auto` stopping the cooling, a change at the remote held as an override, Home Assistant restarted with the unit cooling and nothing sent to it; the browser check shows the card.

**Acceptance**

- For every rule C1 to C12, a test that fails when the rule is broken; the pull request has the table of rules, tests and breakages tried. Among the breakages: C1 reading only the `thermostats` attribute, which the debounce and the budget tests must catch.
- Every test in which a command could be sent asserts exactly which commands were sent: at the unit's entity in unit tests, at the simulated unit in device and end-to-end tests.
- A home without cooling has no entity, card or notification of it, shown by a test, and the heating's tests pass unchanged.
- C11 is shown in-process and end to end for a restart. For an update, a rollback and a restore the pull request says, by what they do to Home Assistant, why the restart tests cover them, or adds what is missing.
- The pipeline is green with the device matrix, the end-to-end job, the server rehearsal and the ARM64 run, which start because `compose.yaml` changes.

**Paths:** the new integration `cave_cooling` under `custom_components/`, `compose.yaml`, `homeassistant/configuration.yaml`, `homeassistant/packages/`, `tools/render_dashboard.py`, `ops/cave_ops/commands/apply.py`, `ops/cave_ops/commands/update.py` (the check of the applied copy), `ops/cave_ops/commands/demo.py`, `sim/demo/`, `tests/` (a directory for the integration with its own `conftest.py`, `tests/devices/`, `tests/packages/`, `tests/tools/`, `tests/ops/`, `tests/demo/`, `tests/e2e/`). Shared: `docs/concept.md` (sections 4.2, 4.4 and 4.5 for the cooling's file, its validator and "Healthy"; section 14.5; and what else of section 14 the build shows to be wrong, each named in the pull request), `CLAUDE.md`, the top of this document, `docs/dashboard-and-notifications.md`, `docs/demo.md`, `docs/operations.md` (only the update's refusal), `.github/workflows/ci.yml` and `Makefile` only where hassfest, mypy or the tests have to be told about another integration.

---

## WP26 — The cooling guide and checklist

**Goal.** The owner adds the PortaSplit to the system, knows what the system does with it and what it leaves to the unit and the person, and has checked on the real unit what the tests could only simulate.

**Background.** The statements about the unit in concept section 14 come from its manual, from Home Assistant's and the community integrations' source and issues, and from two owners' guides. This package reads each at its source again, and the checklist turns the open points of concept section 14.2 into answers.

**Deliverables**

- **The guide**, a document of its own in `docs/` for cooling, in the order the owner works:
  1. In the FRITZ!Box: a fixed address for the unit; whether its internet access stays as it is, and what blocking it costs (concept section 14.6).
  2. In the MSmartHome app: the unit's own timers and schedules off, and why (two schedulers).
  3. Add the unit in Home Assistant: the Midea integration, search or manual entry, the one cloud login and which account to use (through "search", because manual entry with an empty token tries only the preset account), what Home Assistant stores and where, that every `cave backup` contains the token and key and that a backup is the way back if Midea stops issuing them, and what to do if the setup does not find a token, as the flow behaves at the pinned version (concept section 14.6, question 1).
  4. Describe the cooled room and apply: which temperature to name (the unit's own, the FRITZ! thermostat's sensor, later a room sensor), the heating room, the schedules for cooling and for quiet hours, presence through the heating's `presence`, and what each rule of concept section 14.3 means at home.
  5. Living with it: what a change at the remote does and how long it holds, the resume button, why a room does not cool while the heating is on or one of its thermostats is not confirmed off (flat batteries, the FRITZ!Box's summer mode), what the notifications mean, a full water tank, and the window that stays ajar, including the heating's window pause if a contact sits on that window in winter.
  6. Do the checklist.
- **The checklist**, a new section of `docs/hardware-acceptance.md` for the real unit: the entities Home Assistant creates, compared with those work package 24 recorded; the modes, range and step the climate entity reports, and whether a half degree is kept, which decides `unit_step` (concept section 14.3, C4); the real unit's messages recorded for the simulator; how long a change at the remote, the panel and the app takes to reach Home Assistant; what the unit does when power returns; what it reports with a full tank (if the owner meets one) and during the protection delay; the Wi-Fi lost and back, and, if the owner blocks its internet access, its behaviour over a day; quiet hours, the fan and the outdoor unit's silent switch, heard at night; the unit's own reading against the FRITZ! thermostat's and, if there is one, a room sensor's, over a hot afternoon; and every rule once on the real unit, C1 with the heating's home mode switched to `auto` among them.
- If the real unit fails with Home Assistant's own integration in a way that the next Home Assistant upgrade does not fix, the checklist says so, and the owner is asked whether to plan the fallback of concept section 14.1 as a work package of its own.
- `README.md`, `docs/install.md` (that cooling is optional and where its guide is), `docs/dashboard-and-notifications.md` (what the owner is told about cooling), `docs/operations.md` (that backups contain the unit's token and key, that an update, a rollback and a restore send the unit nothing it already matches, and that a restore onto a new server keeps the unit working without the cloud).

**Acceptance**

- Every statement about the unit, the integration and the cloud in the guide has a source that the pull request lists with what was read there, or is marked as not confirmed without the hardware. The reviewer opens the sources.
- Every command, setting name, entity and message the guide quotes matches the code; the document check pins what it can.
- The guide's description of the setup is shown against Home Assistant's config flow at the pinned version: each field and choice it names exists there.

**Paths:** the new guide for cooling in `docs/`, `docs/hardware-acceptance.md`, `README.md`, `docs/install.md`, `docs/dashboard-and-notifications.md`, `docs/operations.md`, `tests/docs/`. A defect in work package 25's reference documentation or messages that the guide shows is fixed here when it is a sentence, otherwise it becomes an issue.

---

## WP27 — Heating costs from the allocators and the bill

**Goal.** From the first reading on, the owner sees the heating's units per radiator, room and month, each room's share and comparisons between periods; and euros as soon as there is a price, rough, provisional or billed, each labelled (concept section 15, requirement R12).

**Background.** The flat's heating is paid through the yearly bill, divided by the heat cost allocators on the radiators (concept section 15.1). The allocators are known: QUNDIS Q caloric 5.5 in C mode (15.2). Not known are the scale of their displays and the rating factors, and there is no bill yet (2 December 2026), so there is no price either (15.11, questions 1 and 7). This package therefore works without them: units are real measurements, a configuration without scale, factor or price is valid, and euros appear only where a price exists. The readings come from a phone notification on the 1st of each month and from the dashboard (15.3). The estimate between readings and the calculator are work package 28; until it is merged the view shows no figure for a single day.

**Deliverables**

- **The logic**, as a custom integration of its own next to `cave_heating` under `custom_components/` (not part of `cave_heating`, which stays about heating and reads nothing of it): readings, exchanges, bills, prices and their periods, the rough scale, rules K1 to K6, K10 and K11 of concept section 15.6 as far as they concern heating, and the kinds and their order of K2. The calculations are a pure module without Home Assistant imports, as in `cave_heating`, with unit tests for every rule and every clause, sums asserted exactly in cents with the largest-remainder rule of K5.
- **The readings**: a service to record a reading, one to correct it, and one to record an exchange, as K3 describes; the phone notification of concept section 15.3, one per allocator, and without a companion app's notify action in `input_text.cave_notify_service` the persistent notification that links to the form instead, with its text field, its postpone action, a refused value answered by a new notification that says why, and a late answer recorded for the moment it was typed; the form on the view for any other moment, with built-in cards only and usable on a phone (the pull request says how and why). The integration's own storage, which every backup contains, and the readings as long-term statistics per allocator, rebuilt from the storage when they are missing (K10), shown by a test that empties the statistics; a corrected past reading rewrites the statistics after it, shown by a test next to the one for the storage across a restart. A reading just after the reference date asks for the reference-date value. The monthly information, typed in for the flat, is a reading of its own kind and is compared as K6 says.
- **Units first**: per radiator, room and month; each room's share of the flat, marked as raw units while a factor or the scale is unknown (15.2); a month against the one before; and two weeks chosen by the owner, from readings taken at their edges.
- **Euros where there is a price**: the rough scale of K5 from the advance payment, with the outdoor temperature table of concept section 15.4 (monthly long-term means from DWD with the source cited, overridable per year and month by a mean temperature or by DWD's degree-days of a station) for the year's shape; a price per unit from the landlord or the metering company, provisional; the bill. Each labelled by K2.
- **Its configuration** (concept section 15.9): optional, versioned, validated completely by `./cave apply` with each error named by its field, among them: a radiator whose room is neither a room of the applied `heating.yaml` nor declared as a room of its own; two allocators on one radiator on the same day; an exchange whose date lies outside the allocators' date ranges; scale or factor ranges that overlap or leave a gap (the ranges are of validity, from the device's start, not of when a value became known); bills whose periods overlap; a price range with a gap; a reference date that is not a day of the year. A scale, factor or price that is unknown is valid, shown by a test in which such a configuration is applied and readings are recorded and shown as not priced. An applied copy as for `heating.yaml`, checked by `cave update` against a new release before it stops anything; a home without costs has no copy and nothing to check. The pull request writes the file, its keys, the entity IDs and the services into concept section 15.9, and `CLAUDE.md` and the top of this document then name that subsection among the contract sections.
- **In the stack:** the integration mounted and enabled as `cave_heating` is (`compose.yaml`, `homeassistant/configuration.yaml`), checked by hassfest and mypy. While costs are configured, the integration is part of "Healthy" (concept section 4.5) as `cave_heating` is. Its file, applied copy and validator go into concept sections 4.2, 4.4 and 4.5 in the same pull request, as the overlap paragraph above says.
- **The view** on the heating dashboard, generated by `apply` (concept section 15.8) without the calculator. Statistics graphs and statistic cards join the generator's allow-list from Home Assistant's documentation at the pinned version, as `docs/dashboard-and-notifications.md` describes. No view without a cost configuration.
- **The notifications** of K11 through `script.cave_notify` and the phone notifications of 15.3, in the notification package or the integration, whichever keeps each testable; the pull request says where and why.
- **Reference documentation** in the integration's own README. **A guide** of its own in `docs/` for costs, in the order the owner works: noting readings from the first month, before anything is set up; reading the Q caloric 5.5 (which of the fourteen seconds of its loop is the current value, 15.2), with each statement sourced to QUNDIS's data sheet; asking the landlord for the monthly information, the price per unit and the factors; the advance payment for the rough scale; where on the bill the period, the price per unit, the flat's base share and each allocator's reading and factor are, once there is one; describing the radiators, allocators and exchanges and applying; answering the phone notification, and what comes instead without the app; what rough euros can and cannot say (they add up to the advance payment and foretell no refund or back payment); what each kind of figure means and what the costs cannot know (15.4). `docs/dashboard-and-notifications.md` gains the view and the notifications.
- **The checklist** for the day the first bill arrives, as a new section of `docs/hardware-acceptance.md`: each allocator's reading on the bill against the last one entered before the reference date, the rated units, the heating total, and what to do with a difference.
- **Tests.** The pure module as above, among them: an exchange in the middle of a billing period summed by K5; a factor that changes with an exchange; a factor entered later, which prices the device's earlier provisional figures again from its start and leaves billed ones alone; a configuration without scale, factor or price; the rough scale's degree-days for a year of the table, for a month whose mean is 15 °C (none), for a month entered as DWD's degree-days (used as they are) and for a part month, the extrapolation before twelve months, and a year whose rough euros add up to the advance payments; the reading reminder with the helper empty and with a notify action that is not a companion app's, each giving one persistent notification that links to the form and is dismissed when the readings are in. In Home Assistant, with the real `cave_heating` on the FRITZ! home of work package 18: the entities, the services, a notification answered and one answered late, the storage across a restart, a reading refused and one corrected with the statistics rewritten, a bill entered later that prices a period again and no other, and that the heating's own tests pass unchanged (K1). Synthetic histories only. End to end: the demo home gets a cost configuration with three allocators and one bill, a reading entered through the dashboard and one through the notification action change the costs, and the browser check shows the view.

**Acceptance**

- For every rule and clause this package builds, a test that fails when it is broken; the pull request has the table of rules, tests and breakages tried.
- A home without a cost configuration has no entity, view or notification of it, shown by a test, and the heating's tests pass unchanged.
- For a billed period whose readings at the reference date match the bill, the rooms' consumption costs and the base share add up to the bill's heating total (hot water excluded) exactly in cents, by K5's rounding.
- For a billed period with a deliberate difference in one allocator's reading and one in the total, each difference is shown by K6, and one within K6's tolerance is not.
- The pipeline is green with the end-to-end job, the server rehearsal and the ARM64 run, which start because `compose.yaml` changes.

**Paths:** the new integration under `custom_components/`, `compose.yaml`, `homeassistant/configuration.yaml`, `homeassistant/packages/`, `tools/render_dashboard.py`, `ops/cave_ops/commands/apply.py`, `ops/cave_ops/commands/update.py` (the check of the applied copy), `ops/cave_ops/commands/demo.py`, `sim/demo/`, the new guide in `docs/`, `tests/` (a directory for the integration with its own `conftest.py`, `tests/fritz_home/`, `tests/packages/`, `tests/tools/`, `tests/ops/`, `tests/demo/`, `tests/e2e/`). Shared: `docs/concept.md` (sections 4.2, 4.4 and 4.5 for the file, its validator and "Healthy"; section 15.9; and what else of section 15 the build shows to be wrong, each named in the pull request), `CLAUDE.md`, the top of this document, `docs/dashboard-and-notifications.md`, `docs/hardware-acceptance.md` (the new section), `docs/demo.md`, `docs/operations.md` (only the update's refusal), `README.md` and `docs/install.md` (that costs are optional and where the guide is), `.github/workflows/ci.yml` and `Makefile` only where hassfest, mypy or the tests have to be told about another integration.

---

## WP28 — The heating estimate and the calculator

**Goal.** Between two readings the owner sees each day's heating as an estimate that adds up exactly to what was read, and the calculator answers "what if" for the heating with a range and its caveats (concept sections 15.6, K7 and K9, and 15.7).

**Background.** Readings arrive once a month; a day, a week or "since the last reading" has no reading. The heating knows per room when its radiators were wanted on and at which target, which is the basis of the heating weight of concept section 15.7, but not the outdoor temperature, which comes from the table of work package 27 unless the owner names an entity (15.11, question 6).

**Deliverables**

- **The two counters per room** of concept section 15.7, degree-hours and hours with radiators wanted on, as sensors with long-term statistics, computed from the heating's contracts only, across restarts (a restart neither loses nor double-counts an hour), with the outdoor temperature from the table, its value for the year and month where the owner entered one, or the named entity.
- **Target or reading.** The weight uses the room's target. The package compares it with the thermostat's reading on synthetic seasons generated by the simulators' room model (concept section 8) with a known heat loss, and states in the pull request and the README how far each tracks the model's true heat, and why the choice stands or changes.
- **The estimate** of K7: distribution between readings, exact to the reading; intervals with zero weight spread evenly, labelled, and left out of the fit; intervals across an exchange; the estimate after the last reading with the allocator's factor (a ratio of sums, 15.7), labelled; replaced when the next reading arrives. Days, weeks and "today" on the view, each with its kind.
- **The calculator** of K9 and concept section 15.7 for the heating: the inputs as helpers created by the integration, a calculation service that returns its answer and updates a sensor the card shows, the range from the fit's spread and nothing else, the refusal at the boundary of K9 (three intervals with positive degree-hours covering 90 days), and the caveats in words, the outdoor temperature first where the table holds means. It writes nothing to the heating, shown by a test that counts the service calls the heating receives during a calculation: none.
- **Tests** on synthetic seasons with a known truth: the estimate's daily error against the room model's heat stays within a bound the pull request states and justifies; distribution sums equal the readings exactly; an interval of zero weight is spread evenly and changes no factor; the calculator answers at 90 days with three intervals and refuses at 89 days or with two; a month 2 K colder than the table's mean makes the stated saving larger by about the share 15.7 names, and the same month entered with its real value does not; a setback lengthened in the model saves less than its degree-hours say, and the calculator says so. Each clause of K7 and K9 has a test that fails when it is broken.
- The README, the guide of work package 27 (what an estimate is and is not, how to use the calculator), and the entities and services in concept section 15.9.

**Acceptance**

- Each clause of K7 and K9 has a test that fails when it is broken; the pull request lists the breakages tried.
- On every synthetic season in the tests, the estimate of each day sums to the readings exactly and its error against the model's truth is within the stated bound.
- The heating's tests pass unchanged; the pipeline is green with the end-to-end job, whose browser check shows the calculator.

**Paths:** the integration of work package 27, its tests, `tools/render_dashboard.py` with `tests/tools/`, `sim/` (only what the synthetic seasons need from the room model) with `tests/sim/`, `tests/e2e/`, `sim/demo/`. Shared: `docs/concept.md` (sections 15.7 and 15.9), the guide and README of work package 27, `docs/dashboard-and-notifications.md`.

---

## WP29 — Cooling costs

**Goal.** The owner sees what the PortaSplit's electricity costs per day, month and summer and per cooled room, from the unit's own energy reading, labelled unverified until it has been compared with a meter, and the calculator answers "cooling to 26 instead of 24 °C" (concept sections 15.5 to 15.7).

**Background.** Which format the PortaSplit's energy counters use is not known: `midea-local` 12.2.0 decodes every unit as BCD, 15.0.0 (Home Assistant 2026.11.0) picks the format per model, and a format that decodes energy and power differently (101) exists (concept section 15.5). Core issue 189923 confirms only that the power was wrong at 12.2.0 and right at 15.0.0. This package therefore starts after work package 15 has moved Home Assistant to 2026.11.0 or newer, so that the counter is checked against the version that will run, reads the new `midea-local` again before building on it, and lets the comparison with a meter decide.

**Deliverables**

- **The simulated PortaSplit answers the power query**, if work package 24 did not build it: the unit's energy counters and power, encoded in each of the formats 1 (BCD), 12 (binary) and 101 (BCD energy, binary power), configurable per simulated model, with what `midea-local` at the new pinned version decodes for each cited in `sim/README.md`; and a counter that can be reset, dip, go silent and jump, through the control API.
- **The cooling's costs** of K8 in the integration of work package 27: the hourly change of the counter from the long-term statistics; the electricity price by date or from an entity; the plausibility bound that scales with the hours since the last valid value, against the rated input from the unit's manual (cited); negative changes carried forward; the problem sensor; per cooled room through the cooling's configuration; the label unverified until the configuration records the date of the checklist's comparison; and the priced energy per day in the integration's storage, from which it is rebuilt (K10).
- **Device tests** on the simulated unit through Home Assistant's real Midea integration: an outage of three hours of cooling, whose consumption is priced in the hour the counter returns; a dip and its recovery, which cost nothing extra; a misdecoded drop that the recorder's reset rule turns into a spike, which is held; a reset of the counter; a restart; the price changing within a day; each of the three formats, showing what the integration's sensors report for each at the pinned version; the statistics emptied and rebuilt from the storage.
- **The calculator for cooling** (concept section 15.7), with its refusal before 30 days of verified counter and its coarser label.
- **The checklist**, a point in the cooling's section of `docs/hardware-acceptance.md`, which work package 26 creates: the counter against a metering plug or the flat's meter, and what to do if it disagrees (the metering plug as the source instead).
- The README, the guide of work package 27 and the cooling guide of work package 26 (where the costs are), and the entities in concept section 15.9.

**Acceptance**

- Each clause of K8 and of the calculator for cooling has a test that fails when it is broken; the pull request lists the breakages tried.
- A home without cooling shows no cooling costs, and the cooling's own tests pass unchanged.
- The pipeline is green with the device matrix and the end-to-end job, and so are the ARM64 run and the server rehearsal where they start.

**Paths:** the integration of work package 27 and its tests, `sim/` (the power query) with `tests/sim/` and `tests/devices/`, `tools/render_dashboard.py` with `tests/tools/`, `tests/e2e/`, `sim/demo/`. Shared: `docs/concept.md` (sections 15.5 and 15.9), `sim/README.md`, `docs/hardware-acceptance.md` (the one point), the guides and READMEs named above.

---

## WP30 — Allocators by radio

**Optional.** Built only when the owner has answered question 4 of concept section 15.11 with yes, knowing that the legal question of § 5 TDDDG is open (concept section 15.3). The phone notification and the dashboard stay the default and keep working beside it.

**Goal.** The readings of the owner's QUNDIS Q caloric 5.5 allocators arrive by themselves every 7.5 minutes, per radiator, with the reference-date value at the reference date, and are tested like everything else: against a simulator that replays telegrams, with and without encryption.

**Background.** The owner's allocators are the C-mode variant (article HCA5xxx8) and send OMS telegrams every 450 seconds (concept section 15.2). wmbusmeters decodes them with its `qcaloric` driver from tag 3.1.1 on (concept section 15.3). Whether the owner's devices encrypt is not known until they are received; if they do, the key can only come from the metering company, and without it the path ends there. Telegrams received at home carry the devices' serial numbers and the household's consumption, and the receiver hears the neighbours' devices too: none of it goes into this repository.

**Deliverables**

- **wmbusmeters as a service** in `compose.yaml`, under a profile of its own so that the stack starts without it, with the image pinned to a release that has the `qcaloric` detection of version 0x3a (`release-3.1.1` or newer, by digest) for x86-64 and ARM64, the receiver passed through (an RTL-SDR stick through `rtlwmbus`, or a wireless M-Bus USB receiver), and its output to Mosquitto with the broker login of concept section 4.2. A contract change of concept section 4.1, made in the same pull request.
- **Its meter files**: `./cave apply` writes wmbusmeters' configuration and one meter file per allocator in service, with its serial number, driver and key if any, from the applied cost configuration into a directory of the state directory (concept section 4.2), never into the checkout, with the keys readable only by the service, and restarts the service when they change; an exchange (K3) replaces the device's file. The keys are secrets: kept in the state directory, never printed, in every backup. wmbusmeters listens for these devices only and is configured so that telegrams of other devices are neither logged, stored nor passed on (concept section 10); the package finds the settings at wmbusmeters' source and proves them with a foreign device's telegrams in a test.
- **Into the costs**: the integration reads the decoded telegrams from an MQTT topic that the pull request writes into concept section 15.9 as part of the contract. Each becomes a reading of the source radio (K3): one per allocator and day in the integration's storage, the finer values in long-term statistics only, with the reference-date value and date taken from the telegram, and last month's value as a check of the readings before it. A telegram that cannot be decoded (a missing or wrong key, an unknown version) turns the costs' problem sensor on with the reason; the other ways go on working.
- **The simulator**: a telegram source in `sim/` that replays telegrams into wmbusmeters through the input its README documents for this (`stdin:rtlwmbus` or a telegram file), so that the demo, the device tests and the end-to-end job run the real wmbusmeters with the same configuration as at home except the device. Its telegrams are generated for invented serial numbers in the format of the driver's own test telegrams (cited), unencrypted and encrypted with a key of the demo's own (OMS security mode 5), with values that change over a simulated season and cross a reference date, plus telegrams of a foreign device. Recordings of the owner's real allocators stay on the server; the hardware acceptance checklist says how to record a few there, compare them with the displays, and decide from them whether a key is needed.
- **Tests**: the generated telegrams decoded by wmbusmeters at the pinned version into exactly the values the simulator encoded, with and without the key, and a wrong key refused; the meter files written by `apply` for a configuration with an exchange; the foreign device's telegrams leave no trace in logs, MQTT or the costs; readings from radio and by hand for the same allocator agree; the device matrix gains the allocator with its capabilities.
- **The guide** of work package 27 gains the radio path: which receiver, where it goes, setting the profile, what to do when the first telegrams turn out encrypted (ask the metering company, or stay with the phone notification), and the legal question as concept section 15.3 states it, without answering it.

**Acceptance**

- Each behaviour above has a test that fails when it is broken; the pull request lists the breakages tried.
- A home without the profile is unchanged, shown by the stack check; the pipeline is green with the end-to-end job, and so are the ARM64 run and the server rehearsal, which start because `compose.yaml` changes.
- The repository contains no telegram, serial number or reading of the owner's devices; the reviewer checks the fixtures.

**Paths:** `compose.yaml`, `sim/` with `tests/sim/`, `compose.sim.yaml`, the integration of work package 27 and its tests, `ops/cave_ops/commands/apply.py` (the meter files) with `tests/ops/`, `tests/devices/`, `tests/e2e/`, `sim/demo/`, `.github/dependabot.yml` (the image), `ops/cave_ops/` otherwise only if `init` or `up` has to know the profile. Shared: `docs/concept.md` (sections 4.1, 4.2, 15.3 and 15.9), the guide of work package 27, `docs/hardware-acceptance.md` (the one new point), `sim/README.md`, `docs/devices.md`, `.env.example` only if a variable is needed.

---

## WP32 — Outdoor temperature and the automatic summer mode

**Goal.** The system knows the outdoor temperature from Met.no, sending nothing but the home's location rounded to about a kilometre, and switches the heating to `off` after a sustained warm spell and back to `auto` after a cold one, never against a mode set by hand and never off on missing data (concept section 5.7, rules S1 to S9, requirement R1).

**Background.** The owner asked for a schedule that depends on the outdoor temperature (3 December 2026). Targets that move with the weather would add little, because the building's boiler follows the outdoor temperature with its heating curve and the thermostats close their valves at the target; an automatic summer mode does add something, and it lets cooling start in spring without the owner switching the heating off first (concept section 14.3, C1, and 14.6, question 6). The owner agreed to an internet path for it: Home Assistant's own Met.no integration, free and without an account, which the concept now records under R1 with what it sends, how often, to whom and what happens while it is down. The same temperature feeds work package 28's estimate through `outdoor_temperatures.entity`, which answers question 6 of concept section 15.11. The summer mode lives in `cave_heating`, which owns `select.cave_home_mode` and already tells a hand change of it from its own; concept section 5.7 says why not an automation. An adaptive start ("optimum start") is not part of this package: it waits for the measurements of work package 14 (concept section 11).

**Deliverables**

- **The outdoor temperature** in `cave_heating`: the optional key `outdoor_temperature` (a `weather` entity's `temperature` attribute or a temperature sensor) and `sensor.cave_outdoor_temperature`, unavailable while the source is missing, unavailable, not a number or older than `outdoor_stale` (concept section 5.7). It changes no room's target, shown by a test.
- **The summer mode**, rules S1 to S9, as a pure module without Home Assistant imports beside `logic.py`, driven by the runtime: the days' means with their coverage, clock changes and the time Home Assistant was stopped; the two streaks and the season with its three states (S4); the change of the home mode, with the effects of a hand change of section 5.3 (S5); `set_by` and the hold of S6; S7 for missing data, in every home mode; what S8 restores; the notifications of S9, in the integration or the notification package, whichever keeps each testable, the pull request says where and why. `sensor.cave_season` and the attribute `set_by` of `select.cave_home_mode`.
- **The configuration**: the `summer:` block and the timing values `summer_day` and `outdoor_stale`, validated by `./cave apply` with each error named by its field, among them: `summer` without `outdoor_temperature`; `heating_below` not lower than `summer_from`; a number of days below 1; `min_coverage` outside 0.5 to 1; an `outdoor_temperature` that is neither a `weather` nor a `sensor` entity. `heating.yaml` stays at version 1; a file without the new keys behaves exactly as before. The pull request writes the keys and entities into concept sections 5.1 and 5.2, where the pointers to section 5.7 now stand, and keeps section 5.7 as the rules.
- **Met.no, set up by `cave bootstrap`**, as concept section 5.7 describes: the `.env` variable `CAVE_WEATHER_LOCATION` (`<latitude>,<longitude>,<elevation>`, all three required), written empty by `./cave init` and documented in `.env.example` and concept section 4.2; bootstrap rounds latitude and longitude to two decimals and the elevation to 10 m before anything is stored, creates the entry through Home Assistant's real Met.no config flow at the pinned version with a fixed location (never the entry that follows the home), titles it `cave_system Met.no`, which is how it recognises its own entry, and renames its entity to `weather.cave_outdoor`, after waiting for the entry to load within its timeout; every run makes sure that name, renaming an entity of its own entry found under another ID and reporting an ID taken by another entity. Run again, it changes nothing else when the rounded values match; a changed variable removes its own entry and creates it again, never through the options flow, which would orphan `weather.cave_outdoor`; a location changed by hand on the map is left and reported; an entry added by hand is never touched and is reported, as is Home Assistant's `already_configured` when such an entry sits at the same rounded location. A variable that does not parse, or lacks the elevation, is refused with a message before anything is changed. Empty: no entry, and bootstrap's own earlier entry is removed, so that nothing is sent. The demo's, the end-to-end tests' and the server rehearsal's `.env` leave it empty. Bootstrap keeps completing onboarding before any home location exists, so that Met.no's onboarding entry is never created; a test shows it.
- **`PyMetno`** pinned in the `dev` group at exactly the version Home Assistant requires (`0.13.0` at 2026.11.3), because the test library does not install integrations' requirements, and checked by `make versions` as `pyfritzhome` is; `CLAUDE.md` names it with the others.
- **A simulated outdoor temperature**: the simulator publishes an outdoor temperature sensor through MQTT discovery, settable and taken offline through the control API, for the demo and the end-to-end tests, because Met.no's address is fixed in Home Assistant's integration and the container stack cannot be pointed at a fake one. The demo home names it as `outdoor_temperature`, has a `summer:` block with `summer_day` in seconds, and its cost configuration names `sensor.cave_outdoor_temperature` as `outdoor_temperatures.entity`.
- **The dashboard**: the header shows the outdoor temperature and the season with since when and whether a hand change holds, generated by `apply` only while they are configured.
- **Documentation**: the integration's README (keys, entities, rules, the Met.no path); a section of `docs/install.md` on `CAVE_WEATHER_LOCATION`, what is sent to Met.no and how to leave it empty; `docs/dashboard-and-notifications.md` (the header line and the notifications); the costs guide `docs/costs.md` (naming `sensor.cave_outdoor_temperature`); `docs/operations.md` (that the Met.no entry is in every backup and bootstrap creates it again without one).

**Acceptance**

- No test reaches the internet: Home Assistant's test library blocks sockets, and the Met.no tests answer the integration's requests in-process with the test library's mocked HTTP client, in Met.no's answer format with invented values.
- For every rule S1 to S9 and every clause, a test that fails when the rule is broken, in the pure module with simulated days; the pull request has the table of rules, tests and breakages tried. Among them: a mean exactly at `summer_from` counts and one just below `heating_below` counts, the band between changes nothing; the two clock changes, with 23 and 25 hours; a day with 17 hours of values is missing; three warm days with a missing one among them switch nothing off; `missing_days` missing days make the season `unknown` in every home mode, return the summer mode's own `off` to `auto` and leave a hand `off`, `away` and `auto` alone; on an `unknown` season nothing sets `off`, and a warm spell after the outage sets `off` again; a hand `auto` in summer, also one from `away`, is not switched off again until the season has changed between `summer` and `heating`, and not when it returns from `unknown` to `summer` after an outage; `heating` → `unknown` (Home Assistant stopped or Met.no down for three days) → `summer` sets `off` both over a non-held `auto` and over a hand `auto` set in the heating season; the first summer after a first start sets `off`; `away` is never changed; a heating season that begins under a hand `off` is notified once and changes nothing; a restored `auto` without `set_by` holds nothing; the home mode changes at most once a day.
- **Fail safe, in Home Assistant**, with `cave_heating` on the FRITZ! home of work package 18 and the real Met.no integration: the request carries exactly the rounded `lat`, `lon` and `altitude` that bootstrap stored; the entity's temperature reaches `sensor.cave_outdoor_temperature`; an answer of 500, an answer that never comes (the mocked client raises `TimeoutError`) and an entry that is not ready at start each make it unavailable, switch nothing and leave every room's target as before; the cost counters use the table for those hours and the entity's value for the others. Every test in which the home mode could change asserts exactly which changes were made, and that the thermostats received the commands of section 5.5 for `off` and for `auto` and no others.
- Bootstrap's tests run Home Assistant's real Met.no config flow: a precise location is stored rounded; an unchanged variable changes nothing; a changed one leaves exactly one entry and one entity, `weather.cave_outdoor`, with the new location, and no orphan in the entity registry; a location changed by hand in the options is left and reported; an empty variable creates none and removes bootstrap's own; an entry added by hand is not touched, and one at the same rounded location makes bootstrap report `already_configured`; Met.no unreachable while bootstrap runs leaves the entity unnamed and the next run renames it from `weather.met_no_…` to `weather.cave_outdoor`; a variable that does not parse or lacks the elevation changes nothing.
- A home without `outdoor_temperature` and `summer` has no new entity, header line or notification, and the heating's existing tests pass unchanged.
- End to end on the demo: a warm spell of the simulated sensor switches the home mode to `off` and the rooms' reason to `summer`, a cold spell back to `auto`; a hand `off` survives a cold spell; the sensor taken offline during a warm spell switches nothing off; Home Assistant restarted in the middle of a streak continues it; the browser check shows the header.
- The pipeline is green with the device matrix and the end-to-end job, and so are the server rehearsal and the ARM64 run where they start.

**Paths:** `custom_components/cave_heating/` (a new pure module, `runtime.py`, `sensor.py`, `select.py`, the schema and validator, translations, README) with `tests/cave_heating/`, `tools/bootstrap.py` with `tests/bootstrap/`, `ops/cave_ops/commands/init.py` and `ops/cave_ops/commands/bootstrap.py` with `tests/ops/`, `ops/cave_ops/versioncheck.py`, `pyproject.toml` and `uv.lock` (`PyMetno`), `sim/` with `tests/sim/`, `sim/demo/`, `tools/render_dashboard.py` with `tests/tools/`, `homeassistant/packages/` with `tests/packages/` if the notifications go there, `tests/fritz_home/`, `tests/demo/`, `tests/e2e/`. Shared: `docs/concept.md` (sections 4.2, 5.1, 5.2 and 5.7; section 6 for the dashboard's header and the notifications; section 8 for what first-run setup creates and the simulated outdoor sensor; and what else the build shows to be wrong, each named in the pull request), `.env.example`, `CLAUDE.md` (the client libraries `make versions` checks), `docs/install.md`, `docs/dashboard-and-notifications.md`, `docs/costs.md`, `docs/operations.md`, `docs/demo.md`, `sim/README.md`.

---

## WP34 — The update in Home Assistant

**Goal.** Home Assistant shows, under Settings › Updates, the installed release against the one an update would install, with its release notes; a check for a new release can be asked for there at once; and an administrator's Install starts the update that `cave update` does, with its checks, snapshot, rollback and notification, while Home Assistant runs nothing on the server and reaches no new address on the internet (concept section 4.6, requirement R8).

**Background.** The owner asked for it on 3 December 2026 and agreed to the outline that concept section 4.6 records: the server writes what is available into a file that Home Assistant reads; Home Assistant leaves a request that a systemd path unit on the server picks up; the update holds the same lock and takes the same snapshot as the nightly one; only administrators can install. He then answered the plan's questions and asked for a check now from the same entry (concept section 4.6, "What the owner decided"). Today the server fetches the release tags only when the nightly run is about to install, so a release made by day would be offered only the next morning, and under `CAVE_AUTO_UPDATE=0` never: hence the release check by day and on request. The request is the first input to a root command that another program writes, the Home Assistant container, which runs as root inside its container and is less trusted than the server's root. The update itself does not change; what is new is who may start it, what it reports while it runs, and the rules a request has to pass.

**Deliverables**

- **The release file and the last request**, written by `cave update` as concept section 4.6 describes: `release.json` by every run that holds the lock, at its start, at each stage and at its end, the way back and `--recover` included; `last-request.json` by the request service alone. Written atomically, root's temporary file created with `O_EXCL` and `O_NOFOLLOW`; a failed write is a warning and changes no outcome or exit status. The notes from the commits on `main` between the installed and the latest release, at most 30 subjects of at most 120 characters, and `notes_url` only for an `origin` on GitHub.
- **The release check**: a check-only mode of `cave update`, its option documented in `ops/README.md` and `docs/operations.md`, run as the service user by `cave-release-check.timer` and its service every hour from 06:00 to 23:00 whatever `CAVE_AUTO_UPDATE` says, and by the request service for a check request. With the rules of concept section 4.6: its own fetch timeout of 60 seconds; an alarm that ends it after 90 seconds; `TimeoutStartSec=2min` on its unit; the lock name "release check"; no demand for root in this mode; nothing written while an update is interrupted or a restore unfinished or owing its start; never a `run`. A command that finds the lock held by the release check waits at most 2 minutes and 10 seconds and then refuses naming it; for every other holder, two seconds as before (`ops/cave_ops/lock.py`).
- **The request service**: `cave-update-request.path` (`PathExists=` on the request) and `cave-update-request.service`, which runs `cave update` for the request as root, with the timeouts and the `ExecStopPost=` recovery of `cave-update.service`. It takes the request with one `rename(2)` into the root-only `CAVE_DATA/.cave/ops/taken/`, looks at it with `lstat` without opening it, opens only a regular file (`O_RDONLY`, `O_NOFOLLOW`, `O_NONBLOCK`, checked again with `fstat`), reads at most 1 KiB and one byte, and removes what it took, a directory through descriptors without following a link. It checks every rule of concept section 4.6, step 2, and refuses with the rule in the journal and in the last request, never the content. A check runs the release check at once and never installs. An install waits for the lock at most 30 minutes, then installs exactly the requested release if it is the one `cave update` would choose now, and nothing otherwise, whatever `CAVE_AUTO_UPDATE` says; never `--force`; and notifies every outcome. The ids of the last 10 minutes and the times of the last accepted install and check are kept in `CAVE_DATA/.cave/ops/`. The nightly run (`--auto`) never reads the request directory, and an error while taking a request ends that run and touches nothing else.
- **`cap_drop: [MKNOD]`** for the `homeassistant` service in `compose.yaml`, with a comment that says why; the stack check and the end-to-end job show that Home Assistant still starts and is healthy.
- **The directories**: `CAVE_DATA/.cave/update/`, `status/` and `request/`, with the owners and modes of concept section 4.6, created by `init`, `up` and `update` when missing, mounted into the Home Assistant container at `/cave/update/status` (read-only) and `/cave/update/request` (read-write), and added to the records that no snapshot, backup or restore contains (`NOT_STATE` in `ops/cave_ops/commands/_server.py`). Every run of `cave update` as root and `scripts/provision-host.sh` put existing directories right, as Docker leaves them after the first update to this release: owner and mode on the directory itself by `lchown` and `chmod`, never inside, the inode kept, a link or a non-directory refused. `up` and `init` report directories they cannot put right, with the command.
- **`scripts/provision-host.sh`** installs and enables the four new units, as it does the others, puts the directories right, and then starts the release check's service once; its dry run in the pipeline shows each step.
- **The button not set up, detected and shown** (concept section 4.6, "When the button is not set up", the owner's decision 5): one function, shared by `cave update` and `cave status`, that asks systemd about the four units, compares their installed files with the release's, and looks at the two directories, answering `ready`, `missing`, `disabled`, `failed`, `outdated`, `directories` or `no-systemd`, and `missing` when asking fails. `cave update` writes it into the release file's `button` in every run, the nightly one under `CAVE_AUTO_UPDATE=0` included (which writes the release file without fetching), says it in its output and the journal with `sudo /opt/cave/scripts/provision-host.sh`, and notifies it once per installed release. `cave status` shows the line `Install button:` from systemd and the directories themselves. The entities show it in the update entity's summary, raise a repair issue with the command, which goes away at `ready`, and refuse Install and a check at once without writing a request; a missing release file counts as not set up.
- **`cave status`**: the newest available release and when it was checked; the line `Install button:` above; and the last request with its outcome, or a request that waits. Its exit status does not change.
- **The integration `cave_update`** under `custom_components/`, mounted and enabled as `cave_heating` is, creating its own config entry, checked by hassfest and mypy, and not part of "Healthy": the entities `update.cave_system` (not polled) and `button.cave_system_check_for_updates` with their attributes, the reading of the two files, the Install action with its acknowledgement, refusal and exact withdrawal, the check request from `homeassistant.update_entity` and from the button with its feedback, the removal at setup of a request older than 10 minutes, and what it shows during the switch and after a rollback, exactly as concept section 4.6 says. It reports `in_progress` as `False`, not `None`, when nothing runs, because Home Assistant's install action refuses anything else. No picture; names in English and German; a README with what the entry shows, who may press what, and what happens then.
- **Documentation**: `docs/operations.md` (a section on the button and the check: what they do, what they refuse and why, the check and its timer, the two files and the directories, the rows of the notification table that a pressed button adds, the refusals in fixed words, the line of `status`, the repair issue, and that Skip in Home Assistant hides an offer only there), `ops/README.md`, `docs/install.md` (the units that provisioning installs), `docs/dashboard-and-notifications.md` (the entry, the check and the notifications of a requested update), section 6 of `docs/hardware-acceptance.md` (what the rehearsal covers and what is left for the real server: the button and the check pressed in the owner's browser and phone app, and the partner's account seeing no Install). The pull request writes the names into concept sections 4.2, 4.4 and 4.5 and replaces the pointers there, in sections 6, 9, 10 and 12 and in R8.

**Acceptance**

- **The server's side, in `tests/ops/`**, with the runner faked, on Python 3.11 and 3.14.
  - **Taking a request.** For every rule, a request that breaks only that rule, which is refused, removed and installs nothing, with the journal naming the rule and not the content: a link to a file outside the directory (the file is neither opened nor changed); a FIFO (the run does not block); a character device (never opened, shown with `os.open` watched); a socket; a directory with a tree in it, and a link in that tree to a file outside, which stays; 1 KiB and one byte; not UTF-8; not an object; a key missing, a key more, a key twice; `true` as `format`; `NaN` and `Infinity`; a nesting deep enough to make the reader give up; a `kind` of its own; `--force` as the release; a tag followed by a line break; an older release; a failed release; a tag not on `main`; a release with `kind` `check`; an `id` of 31 characters and one in upper case; an `id` taken 9 minutes before; `requested_at` without an offset, 10 minutes and one second old, two minutes ahead; a `user` that is neither `null` nor 32 lower-case hexadecimal characters; an install 4 minutes 59 seconds after an accepted one and a check 59 seconds after one. An `id` taken 11 minutes before is forgotten and does not grow the record. A rename that finds nothing ends quietly; a request that the test removes between the path unit's start and the rename installs nothing.
  - **Installing.** A valid request installs under `CAVE_AUTO_UPDATE=0`; a run of the request service without a request installs nothing; the nightly run under `CAVE_AUTO_UPDATE=0` installs and fetches nothing, writes the release file, and leaves a waiting request alone; a request while a backup holds the lock waits and installs after it, and one whose wait outlasts 30 minutes installs nothing; a request during an interrupted update finishes the way back and installs nothing; a request for a release that is no longer the one to choose installs nothing and says why; a request that is rolled back ends with the release file and the last request saying so and the snapshot back; the two files at every stage and outcome, `--recover` included; an unwritable status directory changes no exit status.
  - **The release check.** It installs, stops and removes nothing and writes the file; it runs as the service user; it writes the lock name "release check"; a fetch that hangs ends at 60 seconds, a check that hangs elsewhere at 90, and the lock is free after it; it writes nothing while an update is interrupted, a restore is unfinished or owes its start; it never sets `run`; a check request while the lock is taken ends as `busy` at once. `apply`, `backup` and `restore` wait for a check and refuse after 2 minutes and 10 seconds naming it, and still refuse after two seconds for the name `` `cave update` `` and every other holder.
  - **The directories.** Created with their owners and modes; a rollback and a restore leave each with the same inode, owner and mode; directories made by root with mode 0755, as Docker makes them, are put right by `update` as root with the same inode; a link in their place is refused and not followed; `up` as the service user reports them with the command.
  - **The button not set up**, with `systemctl` faked: each answer of the shared function (a unit unknown, the path unit or the timer disabled, the path unit failed, an installed file that differs from the release's, the service user's name put in and not counted as a difference, directories of root's, no systemd, `systemctl` failing, which gives `missing`, and all in order, which gives `ready`); for each, the `button` in the release file written by `cave update`, the line of `cave status` with the command, and the same exit status as with `ready`; the notification once per installed release and not again the next night, again after another release is installed while it is still not set up, and never under `ready` or `no-systemd`.
- **Home Assistant's side, in-process**, with the real update, button and `homeassistant` components: each attribute from the two files, the summary within 255 characters, the entity unavailable for an unreadable, unknown or incomplete file, and a stale run; `in_progress` `False` when idle; `update.install`, `update.skip` and the full release notes refused for a user who is not an administrator (Home Assistant's own check, with its test fixture for such a user), allowed for an administrator and for an automation; Install refused while a run or a request is under way and when nothing is newer; the request written exactly in its format, atomically; the acknowledgement, a refusal with the server's reason, a timeout that withdraws the request, and a request taken in the last moment that does not end in an error; a `request.json` older than 10 minutes removed at setup, and one younger left. **The check**: `homeassistant.update_entity` on `update.cave_system` and a press of `button.cave_system_check_for_updates`, each by an administrator and by a user who is not one, write one request of kind `check`; a second within a minute writes none; none while a request waits or the button is not set up, and none while an update runs; the stage `checking` without the entry being in progress, and then the newer release or "no newer release"; Install still possible during a check; the entity is not polled by Home Assistant's own timer. **The button not set up**: for each `button` that is not `ready`, and for a missing release file, the summary names the command, a repair issue with the command exists, and Install and a check fail at once and write no request; when the file then says `ready`, the repair issue is gone and Install writes its request; under `no-systemd` there is no repair issue.
- **End to end** on the demo, which has no systemd: a release file written by the test, with `button` `ready`, shows in `update.cave_system`; an administrator's Install writes one well-formed request and, with nobody to take it, ends after 60 seconds with the message that names the path unit, leaving the request directory empty; Home Assistant's own "Check for updates" (`homeassistant.update_entity` on every update entity, as the frontend calls it) writes one check request; a user who is not an administrator, made by the test and logged in through Home Assistant's own login, is refused Install and may ask for a check; `mknod` in the Home Assistant container fails.
- **The server rehearsal** gains a part of its own, `update-button`, between `power-cut` and `down-up`, so that the releases the parts before it expect stay as they are. `releases.sh` makes three more releases on top of r4: **r5**, r2's Compose file and a file of its own, healthy; **r6**, a broker whose health check cannot log in, as r3, broken; **r7**, r5 and a file of its own, healthy. At the start of the part r2 runs and r3 and r4 have failed; the server's `CAVE_AUTO_UPDATE` is `0` throughout. `tests/server/hold-lock.sh` gets an optional name argument, so that a backup's name can hold the lock. Scenarios, in this order, each assertion by name:
  1. **The button not set up, as after the first update to this release.** r5 is published. `cave down`; the four units disabled and their files removed, `systemctl daemon-reload`; `.cave/update` removed; the stack started with `docker compose up` as root, so that Docker makes the two directories, root's, mode 0755. `cave status` says `Install button:` with the units, the directories and the command; Home Assistant shows the summary and the repair issue with the command, and Install and a check write nothing. The nightly unit, started as its timer would start it, puts the directories right with the same inodes (the running container sees its request directory writable by the service user's mode, and the release file appears in it), writes `missing` and sends the notification with the command; a second run sends none. Then `sudo /opt/cave/scripts/provision-host.sh`: `cave status` and the release file say `ready` without waiting for the hour, the repair issue is gone, and r5 is offered with notes from its commits.
  2. **Install while a backup's name holds the lock for a minute**: the last request says waiting for a backup; once the lock is free, r5 is installed; `cave-update-request.service`, started by the path unit and not by a timer, ran exactly once; Home Assistant comes back with the entry not in progress and r5 installed; the notification `Installed v…`; `cave status` shows the request.
  3. **Forged requests, written from inside the Home Assistant container** (`docker exec`), each refused and removed: invalid JSON; 2 KiB; a link to `/etc/shadow`; a FIFO; a directory with a file in it; `--force` as the release; r1 as the release; `requested_at` 11 minutes old; an `id` used twice; a valid install of r5 less than 5 minutes after scenario 2's, refused as too soon, which exercises the spacing as it is; and `mknod` in the container, which fails. A character device placed by root on the server, which the container can no longer make, is refused without the service blocking. Nothing is installed, `/etc/shadow` is unchanged, the path unit is still active, and the journal holds no line of their content.
  4. **Check for updates now.** r6 is published. `homeassistant.update_entity` on `update.cave_system` through Home Assistant's API with the script token: within the check's 90 seconds, r6 is offered; a press of the button within the minute writes no request; the journal of the check shows that it ran as the service user's check and not as an update.
  5. **The path unit stopped**: Install fails after 60 seconds with the message of concept section 4.6, the request is gone, and starting the path unit again installs nothing.
  6. **Install of the broken r6**, at least 5 minutes after scenario 2's (the part waits for the rest, if any), with a file written into the state once the switch has begun: exit status 2 in the service's journal, `Rolled back`, the file written during the switch gone, Home Assistant back on r5 with r6 no longer offered and the summary saying why, the alert `update rolled back`, the request directory empty, and the service not started again.
  7. **Install of r7, stopped in its switch.** r7 is published and offered by a check; Install at least 5 minutes after scenario 6's; `systemctl stop cave-update-request.service` once the switch has begun: the recovery of the unit's `ExecStopPost=` rolls back as for the nightly unit, r7 is marked failed, nothing is left half-done, the alert `update rolled back`.

  The part's alerts, in order, are `update rolled back` (scenario 6) and `update rolled back` (scenario 7), and they go at the end of the list that the part `down-up` checks. The spacing of 5 minutes between installs is the server's own in every scenario: the refusals of scenarios 3 to 5 lie between the first two installs, and scenario 7's publish and check lie before the third, so that the part waits only for what is left, if anything. The part takes about 20 minutes; the pull request gives the measured time of each scenario and of the whole rehearsal, and updates the durations in `docs/operations.md`. If the run with the part `watch` then takes more than WP17's hour, the pull request says by how much; the job's timeout of 90 minutes stays.
- For every rule of taking a request, the pull request lists the breakage tried and the test that failed.
- The pipeline is green with the device matrix and the end-to-end job, and so are the server rehearsal, which starts because `ops/`, `scripts/` and `compose.yaml` change, and the ARM64 run, which starts because `compose.yaml` and `scripts/provision-host.sh` change.

**Paths:** the new integration `cave_update` under `custom_components/` with a test directory of its own and its `conftest.py`, `compose.yaml`, `homeassistant/configuration.yaml`, `ops/cave_ops/commands/update.py`, `status.py`, `init.py`, `up.py` (the directories only), `_server.py` (`NOT_STATE`), `_update_state.py` and a new helper module for the two files, the request and the shared function, `ops/cave_ops/lock.py` (the wait for the release check), `scripts/systemd/`, `scripts/provision-host.sh`, `tests/ops/`, `tests/e2e/`, `tests/server/` (the new part, its releases in `releases.sh`, the name argument of `hold-lock.sh`, and the list of `down-up`), `.github/workflows/server-rehearsal.yml` (the new part, and the integration's directory among its paths), `docs/operations.md`, `ops/README.md`. Shared: `docs/concept.md` (sections 4.2, 4.4, 4.5 and 4.6, the pointers in R8 and sections 6, 9, 10 and 12, and what else the build shows to be wrong, each named in the pull request), `CLAUDE.md` (the rehearsal's paths), `docs/install.md`, `docs/dashboard-and-notifications.md`, `docs/hardware-acceptance.md` (section 6), `.github/workflows/ci.yml` and `Makefile` only where hassfest, mypy or the tests have to be told about another integration.

---

## WP35 — A server on battery and Wi-Fi

**Goal.** A fresh install on any server, a laptop on Wi-Fi included, starts Home Assistant with name resolution after every boot, and a server that runs on its battery shuts down cleanly before the battery is empty, while a server without a battery is not touched (concept section 11, "The host").

**Background.** The owner's server is an old Lenovo IdeaPad on Debian 13, on Wi-Fi only, with its battery held at about 60 % by the IdeaPad's conservation mode (`docs/install.md`, "A laptop"). On 5 December 2026 two problems were found on it and fixed by hand. At boot Docker started before the Wi-Fi had written `/etc/resolv.conf`; Home Assistant's container, on the host's network, kept an empty copy, and Met.no failed with `ClientConnectorDNSError` for 45 minutes, until the container was restarted. The hand fix was a drop-in of `docker.service` that waits up to 120 seconds for a `nameserver` line. And on battery the laptop runs about an hour and a half and then goes off without shutting down; the hand fix was a script run every minute by a timer that, on battery at 8 % or less and not in the first 120 seconds after the boot, set a wake alarm with `rtcwake` and ran `systemctl poweroff`. Testing showed that this laptop does not start from off by the wake alarm and has no setting to start when the adapter gets power. The fixes become part of provisioning, so that a fresh install has them.

**Deliverables**

- **Docker's wait for a nameserver**: `scripts/host/cave-wait-for-dns.sh`, installed as `/usr/local/sbin/cave-wait-for-dns`, and the drop-in `scripts/systemd/docker.service.d/cave-wait-for-dns.conf`, installed into `/etc/systemd/system/docker.service.d/`, which orders Docker after `network-online.target`, runs the script before dockerd with `-`, so that it never stops Docker, and pins `TimeoutStartSec=infinity`, so that a Docker package with a shorter limit cannot end the start during the wait. The script returns once `/etc/resolv.conf` has a `nameserver` line with an address, a loopback one included (systemd-resolved's stub and a local resolver follow the network themselves, and Home Assistant shares the host's network), and after five minutes at the latest, saying so in Docker's journal with the command that restarts Home Assistant. No `seq`, no dependency on NetworkManager or ifupdown, so the same holds on Debian 13 and Raspberry Pi OS. Provisioning does not restart Docker.
- **The battery guard**: `scripts/host/cave-power-guard.sh`, installed as `/usr/local/sbin/cave-power-guard`, and `cave-power-guard.service` and `.timer` in `scripts/systemd/`, the timer every minute, the service as root with `LogLevelMax=notice`. It finds any adapter (a supply of the type `Mains` or `USB`) and any battery of the machine's own under `/sys/class/power_supply` (not one of the scope `Device`, such as a mouse's, nor one not present), and does nothing on a machine without a battery, on one that lists no adapter beside its battery (a battery that cheap firmware lists but the machine lacks, or a UPS's without a scope, found in the review), while an adapter is online or no battery discharges, while a battery is above the threshold or its charge cannot be read, and in the first 120 seconds after the boot; otherwise it logs a warning and runs `systemctl poweroff`. The charge is `capacity`, else `energy_now` against `energy_full` or `charge_now` against `charge_full`, else `capacity_level` `Critical`; with two batteries, both must be low. The threshold is 8 %, changed with `CAVE_POWER_GUARD_LOW` in a drop-in of the service (`systemctl edit`), not in `.env`, which only the work packages named under "Shared files" change; a value that is not a whole number from 1 to 99 is reported and 8 used. `--dry-run` says what it sees and would do. No wake alarm: the pull request says why.
- **`scripts/provision-host.sh`** installs the two scripts, the drop-in and the two units with the others of step 6, each only when it differs in text, mode or owner (root's) from the release's, reloads systemd and enables the timer, idempotent and in its dry run. It prints what the guard sees on the machine (its dry run), and names a drop-in made by hand as `docker.service.d/wait-for-dns.conf` when it finds one.
- **Documentation**: `docs/operations.md` (a section on both: what they do and do not do, that after a long cut someone presses the power button, the threshold, how to check them, a hand-made drop-in to remove; the rehearsal's table and what it does not cover), `docs/install.md` (step 4 and "A laptop"), concept section 11 ("The host") and the layout line of section 4.3.

**Acceptance**

- **The guard**, in `tests/ops/` on a fake `/sys/class/power_supply` and a fake `/proc/uptime`, with `systemctl` recorded: on battery at the threshold and below, a shutdown, and above it none; with the adapter online none, whatever the battery's status and charge; beside an offline USB supply only a discharging battery counts; an online USB or Mains supply is mains; a discharging low battery without any adapter (a phantom battery, a UPS's without a scope) and beside an adapter of another type does nothing; no supply, no directory, a mouse's battery and a battery not present do nothing; 119.99 seconds after the boot nothing, 120 a shutdown; the charge from energy and from charge, unknown, and `Critical`; two batteries; the threshold from the environment and each wrong value reported with 8 used; the journal's levels, the dry run, an unknown option, and a failing `systemctl poweroff` failing the run.
- **The wait**, in `tests/ops/` with `/etc/resolv.conf` replaced and `sleep` counted: no wait with a nameserver, also `127.0.0.53` and `::1`; a wait that ends at the second the file gets one; a missing file, a link into a directory written later, comments, `search` and `options` alone, `nameserver` without an address and a line that starts with a space all waited for; after 300 seconds it ends with status 0 and the message; the drop-in's lines, `TimeoutStartSec=infinity` among them.
- **Provisioning**, in `tests/ops/`: the dry run installs each file at the path the units and the drop-in run it from and enables the timer, and never restarts Docker; a script in place is left, and one whose text, mode or owner differs is put back; the dry run prints the guard's line.
- **The server rehearsal**: in `provision`, the scripts root's with mode 755, the drop-in loaded with the wait before dockerd and its errors ignored, Docker without a start timeout that cuts the wait short, the guard's line in the provisioning's output, the guard's timer enabled with a run within a minute, the guard's dry run finding no battery on the virtual machine, its service exiting 0 and leaving no line in the journal, and a third run of provisioning saying "up to date" for each new file; in `reboot`, Docker's journal of the boot with the wait's line, and the guard run since the boot with success. The parts take seconds more.
- The pipeline is green, and so are the server rehearsal, which starts because `scripts/` and `tests/server/` change, and the ARM64 run, which starts because `scripts/provision-host.sh` changes.

**Paths:** `scripts/host/` (new), `scripts/systemd/` (the two units and the drop-in), `scripts/provision-host.sh`, `tests/ops/` (the guard, the wait, the units and their installation), `tests/server/02-provision.sh` and `08-reboot.sh`, `docs/operations.md`. Shared: `docs/concept.md` (section 11, "The host", and the line of `scripts/` in section 4.3; no contract section changes), `docs/install.md`.

---

## Later work packages

These are defined so that they can be started without another round of planning. None is scheduled: each waits for something outside this repository.

### WP13 — Room-sensor regulation for FRITZ! thermostats

**Waits for:** a room that has a FRITZ! thermostat and a room sensor the FRITZ!Box cannot use, which is a Zigbee one. The owner bought FRITZ! thermostats on 28 November 2026, without room sensors. A FRITZ!Smart Thermo 302 has no input for an external temperature that Home Assistant could feed, so its room is regulated on the sensor next to the radiator. With a FRITZ! room sensor the box corrects that itself: AVM's knowledge base article 3422 ("Am FRITZ!-Heizkörperregler gemessene Temperatur anpassen") describes an automatic offset from an external temperature sensor and names the FRITZ!Smart Control 440 for it. So in a home with FRITZ! devices only this package is not needed; see work package 19.

**Goal.** A room whose thermostats accept no external temperature still reaches its target on the room sensor (concept section 11, "Later additions").

**Outline.** A slow, bounded correction of the setpoint sent to such a thermostat, derived from the difference between the room sensor and the room's target. The correction must be told apart from a change made by hand at the device, which is the most delicate rule of the controller (concept section 5.5); it is limited in size and rate, drops to zero when the room sensor is stale, and is visible in the room's reason. Proven against the fake FRITZ!Box with a room model whose radiator-side reading is offset from the room, and listed for the real device on the hardware acceptance checklist. Its pull request updates requirement R2, which says today that FRITZ! thermostats regulate on their own sensor, and moves the line out of the "Later additions" of concept section 11.

### WP14 — Heating insights

**Waits for:** real thermostats that have run for a few weeks. Until then there is nothing to measure, and whether "the room called for heat" matches what a radiator did can only be checked against one.

**Goal.** The owner sees where the heat goes: per room and day, how long the room called for heat and how long its windows were open, and a weekly summary.

**Outline.** New sensors of `cave_heating` per room (a contract change, concept section 5.2), long-term statistics, a third dashboard view generated by `apply`, and one weekly notification through the existing script. No energy in kWh is claimed: without heat meters these are durations, and the guide says so.

### WP15 — Home Assistant upgrade

**Done.** It waited for a release of the test library `pytest-homeassistant-custom-component` that pins a newer Home Assistant; on 22 November 2026 its newest release, 0.13.375, pinned 2026.10.4. That release never came: on 3 November 2026 the library was declared broken and retired in favour of Home Assistant's own `pytest-homeassistant`, built from Home Assistant's repository with release numbers that follow Home Assistant's. On 2 December 2026 the package moved the system to Home Assistant 2026.11.3, the newest stable release, and replaced the test library with `pytest-homeassistant` 2026.11.3 in the same pull request.

**Goal.** The system runs on the current Home Assistant, and the upgrade is shown to work end to end, including the self-update with its rollback.

**Outline.** The version moves in the three places `make versions` checks, in one pull request; `paho-mqtt` and `pyfritzhome` follow Home Assistant's own requirements; the whole pipeline, including the device tests, the end-to-end job and the browser check, decides. Whatever the upgrade breaks is fixed in the same pull request, and the frontend's element names used by the browser check are read again from the new frontend.

### WP19 — FRITZ! room sensor and window contact

**Waits for:** the owner's decision to add a room sensor or window contacts to a home without Zigbee.

**Goal.** A home with FRITZ! devices only can have what a Zigbee home has: the room's temperature and humidity from a sensor away from the radiator, and the window pause from a contact.

**Outline.** What is known on 28 November 2026, to be read again at the source when the package starts: the FRITZ!Box can regulate a thermostat on a FRITZ!Smart Control 440 by itself (AVM's knowledge base article 3422); Home Assistant's FRITZ!SmartHome integration has a humidity sensor for the 440 (core pull request 54597); its documentation says that event-based devices such as window and door contacts and buttons, with the FRITZ!Smart Control 350 and 440 as its examples, "cannot be controlled or used via this integration, but their sensors can still be integrated", and core issue 142506 reports two devices for one 350. So the package starts by finding out, from the integration and `pyfritzhome` at the pinned versions, what Home Assistant shows for each, and how late: the integration polls the box every 30 seconds. The fake FRITZ!Box then gains the 440, and the 350 if its state reaches Home Assistant. The device tests cover a room whose `temperature_sensor` and `humidity_sensor` come from a 440, including when such a sensor counts as stale (concept section 5.4), and a window pause from a 350 with the polling delay. The guides say what to buy and how to set the box. If the 350's state does not reach Home Assistant, the package says so, the guide names a Zigbee contact as the way to a window pause, and the thermostat's own window detection stays the answer for a home without Zigbee.

### WP31 — The monthly information from the mailbox

**Waits for:** the first monthly information (concept section 15.1) to arrive as an e-mail with the figure in its text, and the owner's answer to question 5 of concept section 15.11.

**Goal.** The monthly information is recorded by itself when its e-mail arrives, and is compared with the radiators' sum as K6 says.

**Outline.** Home Assistant's own IMAP integration, set up by the owner in the UI for the mailbox that receives the message (concept section 15.3), with its search restricted to the provider's sender (for example `FROM <the provider's address> UnSeen`) or to a folder into which a rule of the mailbox files only the provider's messages; text and headers left out of the event's message data; and a custom event template that extracts the figure and its unit from the text, so that the event carries the figure and not the message. The event `imap_content` is excluded from the recorder in `homeassistant/configuration.yaml`. The integration fires for the newest matching message at each check, which suits one message a month; the cost configuration names the sender, and an event whose template found a figure becomes a reading of the source "monthly information" for the flat. The figure belongs to the month the text names, or, if it names none, to the month before the message's date. The integration remembers the message it reported last only in memory and reads with `BODY.PEEK[]`, so the message stays unread and keeps matching: it reports the same message again after every start or reload of Home Assistant, and an older one again when a newer matching message is deleted. So an event for a month already recorded from the same message changes nothing. The same message is told by the month, the message's `date` and its `sender`, which every event carries; not by its `uid`, a sequence number that shifts when messages are deleted, nor by its `Message-ID`, which arrives only with the headers that are left out of the event; a different figure for a month already recorded is a correction under K3, shown as one, not a second reading. A message from the provider in which the template finds no figure turns the problem sensor on, so that a changed layout is noticed. R1 in the concept names the read-only path, and section 10 the mailbox login in every backup, in the same pull request. The tests run Home Assistant's real IMAP integration against a fake IMAP server that serves messages in the layout of the provider's real message, rewritten with invented figures (the real message stays out of the repository), and a foreign message in the same mailbox: it leaves nothing in an event, in the database or in the costs. Further tests: Home Assistant restarted between two checks, after which the same message is reported again and the month is recorded once; the newer of two provider messages deleted, after which the older one is reported again and changes nothing; and a later message with a different figure for the same month, which becomes a correction. If the information comes as a PDF or a portal link, this package is not built, and the guide says to type the figure in.
