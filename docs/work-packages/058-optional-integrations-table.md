# WP58 — One table of the optional integrations in the `cave` command

**State:** built (#233).

**Depends on:** 52

**Implementer:** Sonnet 5.5, medium. **Reviewer:** Opus 5.5, medium. **Why this level:** A refactoring of seven commands whose messages and order of steps must not change; the server rehearsal runs the operations commands for real

**Goal.** An optional integration is one row in `ops/`, and the health check, the update's pre-check, `restore`'s check, `apply`, `demo`, `status` and the dashboard's arguments read that row; one function answers "which release would be installed". This is the owner's decision (22 December 2026) on finding F1.2 of the architecture review. It is a refactoring: no message, exit status, file, order of steps or notification changes.

**Background.** The package that added the cooling changed seven files of the `cave` command and the Compose file. Each optional file is a block of its own in `health.py`, in the update's pre-check, in `restore.py`, in `apply.py`, in `demo.py`, in `status.py` and in `dashboard.py`, and the laundry added a fourth block to each. "The newest release that has not failed" is computed at four places of the update and the request service, and `status` reports "newer" by a fifth rule.

**Waits for:** nothing: the owner decided on finding F1.2, and the packages that added the cooling, the lamps, the laundry and the plan are merged.

**Deliverables**

- **The table** `ops/cave_ops/integrations.py`: a frozen dataclass `Integration` and the tuple `ROWS`, one row for each of `costs.yaml`, `garage.yaml`, `cooling.yaml`, `lamps.yaml`, `laundry.yaml` and `plan.yaml`, in the order every command does its steps today. A row holds its key, the file's name, its Home Assistant component (none for the lamps and the plan, which are no integration), the edited file and the applied copy (as `Paths` gives them), the checkout's demo file, its validator, the applied-copy check of a release, `store_applied`, the keys of the other files its validator reads (`needs`: the costs read the cooling, the lamps the garage door, the plan the lamps), the repair issues by which its component says it refused its copy, what `status` says stays in effect, the generator's option for its applied copy, and the one phrase in which `apply`'s refusal differs (the lamps' automations). The table imports the modules of the files only when a row's validator is first used, so that the health check, which `cave watch` runs, does not make the validators part of the watch's code (`tests/server/scope.py`). `update` and `restore`, which can replace their own checkout (`update --request` waits for the lock while another update does), load them when they are imported (`integrations.load_validators()`), as they imported the modules before the table; a test shows that a module loaded after the checkout changed would fail.
- **The readers**, each a loop over `ROWS` looked up when it runs: `health.py` (the components to ask about, the refusals, the applied names), `update.py` (the pre-check, and the file a rejection names) and `restore.py` (the check of the applied copies), `apply.py` (read, validate, say, store, reload, summary), `demo.py` (copy the demo files, validate and store each), `status.py` (the lines of the files that have one) and `dashboard.py` (the generator's arguments). What only one command does for one row stays in that command and is named by the row: `apply`'s and `demo`'s radio set-up after the costs, the reload of the lamps' automations.
- **One rule for the release** `_releases.installable(newer, failed, force=)`: the newest release on main that has not failed, or with `force` the newest. `cave update`, the judgement of a request, the reason a request is refused and the release file (`offer`) call it instead of each writing the rule.
- **The tests** `tests/ops/maintenance/test_integrations.py`: a made-up row, added to `ROWS`, reaches every reader (the health check asks its component and judges its refusals, the update's pre-check and `restore` run its check and name its file, `apply` validates, stores, reloads and reports it, `demo` copies, validates and stores its demo file (also through the whole command), `status` has its line, the dashboard gets its option); the table's own consistency (every row's `needs` names another row of the table, which may come after it: the costs need the cooling; every component is mounted by `compose.yaml`, every row has a `Paths` property for both files); the rule for the release, with a release that failed in the middle, with `force` and with none. The existing tests of `ops/` stay as they are.
- **The documents**: `ops/README.md` (the new module, and how an optional file is added) and the docstring of `ops/cave_ops/health.py`. `docs/operations.md` describes behaviour that does not change and stays as it is.

**What stays.** Every message, exit status and notification of the commands; the order of the steps (validations, stores, reloads, the lines of the summary); that each file is read once, without following a link (`nofollow`); the update running under its lock and the release's own code doing the switch; no value of a file in a message beyond what the validators say today.

**What does not move into the table.** `heating.yaml`, which is not optional and which every other file is judged against. The `MOUNT_DIRS` of `state.py`, which mirror `compose.yaml`. The message of `status` that a newer release is available, which today ignores releases that failed and so differs from what an update installs: making it follow the rule changes a message, so that is left to the owner's word.

**Acceptance**

- The output of `apply`, `status`, the health check, `update`'s pre-check, `restore`'s check and `demo`'s preparation is the same before and after, byte for byte, for a home with none, some and all of the optional files, each valid, invalid, removed and never applied. The pull request says how it was compared.
- The tests of `ops/` that existed pass unchanged; a test that had to change is a deviation, named and justified in the pull request.
- The made-up row reaches every reader, each with a test that fails when that reader stops reading the table.
- `make check` is green. The pipeline is green and the server rehearsal, which `ops/` triggers, is green on the latest commit.
- A breakage table in the pull request: a reader made to skip the table, and the test that fails.

**Paths:**
- **Own:** `ops/cave_ops/integrations.py`, `tests/ops/maintenance/test_integrations.py`.
- **Shared:**
  - `ops/cave_ops/health.py`, `dashboard.py` and `commands/update.py`, `restore.py`, `apply.py`, `demo.py`, `status.py`, `_releases.py` and `_update_button.py`;
  - `tests/ops/conftest.py` (the made-up row, as a fixture) and `tests/ops/test_demo.py` (the demo's tests of it);
  - `ops/README.md`;
  - this file.
