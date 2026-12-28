# `ops/`: the `cave` command

The command-line tool that operates the stack (concept section 4.4). Python, **standard library
only**, and it must run on Python 3.11 or newer, because it runs on the server's own Python. The
entry point is `./cave` in the repository root; it stops with a clear message on an older Python.
Run as root (`update`, `backup`, `restore`), it writes no bytecode, so that no root-owned
`__pycache__` appears in the service user's checkout.

Ruff and mypy check `ops/` and `cave` against Python 3.11 (`ops/ruff.toml`, `make typecheck`), and
the tests in `tests/ops/` run on 3.11 (`make test-py311`) and on 3.14 with the rest of the suite.
Nothing in `ops/` or in `tests/ops/` may import Home Assistant.

## Modules

Everything a command needs from the outside reaches it through the `Context`, so tests can replace
each part (`tests/ops/conftest.py`).

| Module | Provides |
|---|---|
| `cli.py` | Command discovery (`discover()`), the argument parser and `main(argv, root=, ctx=)`. A `CaveError` becomes `cave: <message>` and exit status 1. |
| `context.py` | `Context`: `paths`, `env` (`.env` overlaid by the process environment), `runner`, `out`/`err`, `ha()`, `lock(name)`, `docker(...)`, `compose(...)`, `git(...)`, `say()`/`warn()`, `journal`, `sleep`/`monotonic`, `wall` (seconds since the epoch, for what is compared across runs), `host` (the root of the host's own files, `/`; tests give a directory), `compose_files`, `compose_env`. `Context.create(root)` builds the real one. See "Compose with overlays and environment" below. |
| `paths.py` | `Paths(root, data)`: every path of concept sections 4.2 and 4.5 (`heating`, `heating_applied`, `edited(key)` and `applied(key)` for an optional file, `dashboard`, `token`, `lock_file`, `stopped_record`, `watch_record`, ...), and `container_path(host_path)` for the path inside the Home Assistant container. Also the container's paths of the dashboard generator and its files (`GENERATOR`, `APPLIED_IN_CONTAINER`, `DASHBOARD_IN_CONTAINER`), which `apply` and `demo` both use. |
| `envfile.py` | The variable table of concept section 4.2 (`VARIABLES`), `.env` parsing (`parse_env`: quotes, inline comments; no `$` interpolation, so use single quotes for values with `$`), `missing_names()` / `apply_updates()` to complete a `.env` in place, and rendering. `.env.example` is rendered from the table: `PYTHONPATH=ops python3 -m cave_ops.envfile > .env.example`. |
| `runner.py` | `Runner` protocol and `SubprocessRunner`: `run(args, cwd=, env=, capture=, check=, input_text=, timeout=) -> Result(returncode, stdout, stderr)`. A missing program is status 127 and a timeout is status 124, not exceptions; `check=True` raises `CommandError`. `tail(result)`: the last lines of a result's output on one line, for a message. Nothing in `cave` runs unbounded by accident: `ctx.git()` defaults to 120 s, the health check asks Docker with 60 s, `run_in_homeassistant` defaults to 600 s, which also has to cover the first pull of the image (about 2 GB): pull first with `pull.pull()` where a slow link is likely. |
| `signals.py` | `@outlives_the_terminal()` on the `run` of a command that changes the home: a dropped SSH session (SIGHUP) ends neither it nor the programs it starts. `handled(numbers, handler)`: a handler while a block runs, the ones from before afterwards; a SIGHUP ignored already (`nohup`) stays ignored. |
| `pull.py` | `pull(ctx, what, budget=)`: `docker compose pull` for `ctx`, the one way `cave` pulls images (today `update`, for the release's images). A failed pull is tried again after `WAITS` (10 and 30 seconds; three tries), each failed try logged with its output (`what` names the images), except when the output says the registry does not have an image (`PERMANENT`: `manifest unknown`, `no matching manifest`, `repository does not exist`, `name unknown`, `repository … not found`, containerd's `failed to resolve reference "…": …: not found`). All tries and waits together take at most `budget` seconds: each try gets what is left, and a try starts only with more time left than its wait. Returns the last try's `Result`. |
| `ha.py` | `read_token(paths)` and `HAClient`: `config()`, `config_entries()`, `repair_issues()`, `get_state()`, `states()`, `services()`, `has_service()`, `call_service()`. `repair_issues()` renders `REPAIR_ISSUES_TEMPLATE` (`POST /api/template`, which needs an administrator's token), the one way over REST to Home Assistant's active repair issues; `parse_repair_issues` decodes its answer. Failures are `HAError` (with `status`) and `HAUnreachable`. The transport is replaceable; the real one goes to the URL directly, without a proxy from the environment and without following a redirect. `read_token` reads the token only as a regular file (`nofollow.py`). |
| `health.py` | `check_health(ctx)` and `wait_healthy(ctx, timeout=, interval=)`: "Healthy" as defined in concept section 4.5, returning `Health(healthy, problems, running)`; `running` counts the services whose container runs (`None`: Docker could not be asked), `stopped` is `running == 0`, and `state()` says it in the fixed words an alert may carry. Without the script token it proves: every container of the active profiles runs and passes its health check, which for Home Assistant includes that it logged "Home Assistant initialized". It does not prove that Home Assistant is out of recovery mode. With the token it also requires `/api/config` to report `state` RUNNING, no `recovery_mode`/`safe_mode`, and then every config entry of `cave_heating` (and of the components of the rows of `integrations.ROWS`, while their applied copy exists) to be `loaded` (`/api/config/config_entries/entry?domain=...`, `HAClient.config_entries`): the `components` list names an integration whose entry failed to set up. Of those whose entries are loaded, none may have refused its applied copy: none may have a repair issue of `refusals()` (the rows' `refusals`; `HAClient.repair_issues`, judged by `copy_problems()`), since such an integration still loads its entry, without rooms or with nothing. Nor may `cave_heating` miss its applied copy (its repair issue in `MISSING`, `applied_file_missing`), which is no refusal and has its own message; the optional integrations raise nothing without their copy. `Health.heating` is the lower level an update decides by: nothing the heating needs is wrong; `aside` and `parts` name the other parts that are not in order, and `blocking(known)` the problems an update may not end with. `wait_healthy(enough=)` ends at a verdict that will do. |
| `integrations.py` | The table of the optional files and integrations: `ROWS`, one `Integration` for each (concept section 4.5 lists them), in the order every command does its steps. A row holds its `key`, after which the file, its two paths (`edited(paths)`, `applied(paths)`) and the demo's file are named, its component (none for a file that is no integration), what its validator reads beside it (`against_heating`, `needs`, `told_without`), the `mode` of its copies, `refusals` (the repair issues by which the component says it refused its copy), `stay` (what `status` says stays in effect; `None`: no line), `generator_flag` and `also_untouched`. `validate`, `validation_result` (the applied copy against a release's validator) and `store_applied` are those of `optional_file.py`, or of the row's own `module`. `health`, `update`, `restore`, `apply`, `demo`, `status` and `dashboard` read `ROWS` when they run; `heating.yaml` is not in it. **To add an optional file:** one row here, then run `uv run pytest tests/docs/test_optional_file_places.py`, which names every place outside the table that still lacks it (Compose mount, the integration, the generator's option, the texts, the tests' and documents' lists); no command, path or module changes. A module of its own is only for a file that does more than the others; `load_validators()` loads every row's module when `update` and `restore` are imported, before a checkout can change under them. |
| `optional_file.py` | `validate`, `validation_result` and `store_applied` for every optional file, as its row describes it. `bins.py`, `dwd.py` and `plan.py` add what only their file needs; `lamps.py` reads what the generator made of the lamps. |
| `notify.py` | `notify(ctx, title, message, later=False)`: the notification contract of concept section 4.5 (`script.cave_notify` called with the fields `title` and `message`, and `ui_message` where a quoted text is written differently for the UI, else `persistent_notification.create`, always also the journal). `title` and `message` are `Text`s (`texts.py`): the journal gets the English one, the phone the household's language. `later=True` lets the phone's copy wait for the daily summary (concept section 6); it goes to the script only. It is for a plain success: decide it with `can_wait(message, BACKUP_WAITS)` or `INSTALLED_WAITS`, closed lists of keys. A key of `backup.`, `installed.` or `update.` messages is classed in `tests/ops/maintenance/test_waits.py`. Never raises. |
| `texts.py` | Every message sent through Home Assistant, in English and German: the table `TEXTS` (key, then `en` or `de`, with named placeholders), `render(key, language, values, quote)` (`quote`: the rule by which `notify` shows a plain string in a message; without it the string stays as it is), and `msg(key, **values)`, `join(parts, separator)`, `when(time)`, `word(prefix, raw)` (a word of Docker's or of the records, translated where the table has `<prefix>.<raw>`), `quoted(output)` (the same in every language) and `english_only(text)`, which make a `Text`: a string that reads as English everywhere (terminal, journal, the record of the last update and check, `cave status`, the Install button's last request) and can still be written in German. Do not extend a `Text` with `+` or an f-string: that gives a plain string, which `notify` does not take. An exception raised with a `Text` keeps its translation through `errors.worded(error)`. The German speaks to the reader with "du". |
| `language.py` | `message_language(ctx)`: `GERMAN` (`de`) when `input_select.cave_message_language` says `Deutsch`, else `ENGLISH` (`en`); asked when a message is sent, with a timeout of `TIMEOUT` (3) seconds. No answer or anything else means English. The alerts to `CAVE_ALERT_URL` are always English. |
| `silence.py` | The alarm of a silent home (`CAVE_SILENCE_URL`, concept section 4.5, work package 101): `run(ctx)` is the first thing `cave watch` does (at most one delayed report to ntfy and one "reports again", `CAVE_DATA/.cave/silence.json`), `describe(ctx)` the line of `cave status`, `test(ctx)` is `cave watch --silence-test`. `alert.post(url, headers, body, variable=)` sends for it and returns the answer. |
| `alert.py` | Alerts without Home Assistant (concept section 4.5), only when `CAVE_ALERT_URL` is set: `send(ctx, title, body)` posts ntfy's format with `post(url, headers, body, variable=)`: no proxy, no redirect, at most `TIMEOUT` (10) seconds in a thread it abandons after that, of a name with several addresses the first of each family (IPv6, IPv4) in the order the system lists them and then the others, `CONNECT` (3) seconds each and the last one what is left of the 10, never raises, never prints the URL. `warn_owner(ctx, command, headline, happened, health=None, about_the_stack=False)` is what a command calls for a warning: fixed words only, never its message; `about_the_stack` marks an alert that tells of the stack itself, which then also counts as the watch's alert for the incident. `Memory`, `load_memory`, `save_memory`, `mark_alerted`: what `cave watch` has sent (`CAVE_DATA/.cave/watch.json`), and the names of the archives it saw dated ahead of the clock. |
| `retention.py` | Which archives are kept (`kept`, also for the copies outside the home), which may go to make room and in which order, and the record of `cave backup` (`CAVE_DATA/.cave/backup.json`). It deletes nothing. |
| `offsite.py` | What `cave offsite`, `status` and `watch` share: the target of `CAVE_OFFSITE_TO`, the names at the provider, the retention, the record (root's, in `/var/lib/cave-offsite/private`) and its summary `CAVE_DATA/.cave/offsite.json`. The command is in `commands/offsite.py`, with the keys (`_offsite_keys.py`), rclone run as `cave-offsite` (`_offsite_provider.py`) and the monthly test (`_offsite_test.py`). `Runner.run(..., sink=)` hands a program's output over in blocks, for a download that is never held in memory; `ctx.stdin` is where a key is read from. |
| `nofollow.py` | Files in the state directory, read and written only as regular files reached without following a symbolic link: each directory below `CAVE_DATA` is opened from its parent with `O_NOFOLLOW`, the file with `O_NOFOLLOW`, and its type is checked on the descriptor. `read_bytes(path, top)`, `read_bytes_and_mode`, `holds` (the applied copy already has these bytes), `replace` (atomic, as the applied copies are stored), `remove` (an applied copy that is no longer wanted), `Staging` (the validators' staged copies), `open_directory`, `open_file`, `make_directory` (a new directory in an opened one, opened in turn) and `remove_tree` (a file, link or tree, removed through its directories' descriptors without following a link). A link or a file that is not a regular file raises `NotRegularFile` (an `OSError`), and nothing behind it is read or written. Used for the applied and edited files, the staged copies, the dashboard, the script token, the files a backup archives and the copy of `/config` that the update's configuration check runs on; `DIRECTORY`, `FILE` and `LINK_ERRORS` are its flags and errors for a walk of its own through directory descriptors. |
| `records.py` | `ahead_of_clock(when, now)`: whether a stored time or a file's time is more than `CLOCK_SLACK` (5 minutes) ahead of the clock, and so was written by a clock that was wrong; what reads such a time (the watch's memory and the newest archive, `status`, the Install button's spacing, the stopped record) does not take it as "just done". `write_atomic(path, data, mode, writer=)` (`writer` gives each of several writers its own temporary file), and the record of a stack stopped on purpose (`CAVE_DATA/.cave/stopped.json`): `note_stopped(paths, what, at)`, `stopped(paths)`, `clear_stopped(paths, at)`, and `read_stopped` / `restore_stopped` for a command that must put it back after a failure. |
| `container.py` | `run_in_homeassistant(ctx, command, entrypoint=, workdir=, capture=)`: a one-off command in the pinned Home Assistant image with the service's mounts (`/config`, `/cave/tools`); for everything that needs Home Assistant's own Python packages. `/config` is the `homeassistant` directory of the `CAVE_DATA` that Compose gets: the live one, except for `check_config`, the update's and `cave check`'s, which gets a copy (`commands/_update_precheck.py`). |
| `dashboard.py` | `regenerate(ctx, timeout=) -> Regenerated(result, changed)`: the heating, wall, neon, month, floor plan and Extras dashboards from the applied copies, by the checked-out release's `tools/render_dashboard.py` in a one-off container, with the `generator_flag` of every row of `integrations.ROWS` whose applied copy exists, such as `--costs` (`generator_arguments(paths)`). `apply` runs it, and `update` after an install. They are written in the language of the message setting (`asked_language`, once per run; `file_language`, the dashboard's header line, without an answer). The generator leaves a file that is already right (its bytes, mode 0644) untouched; `changed` says whether it wrote the file, `said` what a successful generator reported about the page Extras. |
| `heating.py` | `validate_and_store(ctx, source=None) -> ApplyResult`: reads the file **once**, validates a staged copy of exactly those bytes in a one-off container, and only if it passes stores those same bytes as the applied copy. Also `validate()`, `validation_result()` (the validator's `Result` itself, to tell a rejection from a validator that could not run) and `store_applied(ctx, path_or_bytes)`. |
| `starting.py` | `up(ctx, only=None)`: `docker compose up` for the services the heating needs, then each of the others (`health.NOT_FOR_THE_HEATING`) alone, returning the first's result and the others that did not start; `each(ctx)`: every service by itself, the last resort of the update's way back; `alone_each(ctx, names)`: these, leaving every other container as it is; `await_docker(ctx)`: wait up to `DOCKER_WAIT` for the daemon; `wait(ctx, not_started, timeout)`; `missing_devices(ctx, config)`: the devices of a Compose configuration that the host does not have. `up`, `update` and `restore` start the stack through it. |
| `lock.py` | `Lock(path, command, sleep=, monotonic=)` and `ctx.lock(command)`: the one lock of concept section 4.5, `with ctx.lock("update"): ...`. Raises `LockBusy` naming the holder after trying for `PATIENCE` (2) seconds; the holder is named only while its process lives. Root and the service user take it in either order: it needs no write access to the file (a read-only holder only cannot write its name), and root gives `.cave` and the lock file to the owner of `CAVE_DATA` (a linked `.cave` is refused). `held_by(path)` says who holds it without taking it (for `status` and `cave watch`): an instant's shared lock, which the patience covers. The release check (`cave update --check`) holds it under `CHECK_NAME`, `release check`, for at most 90 seconds: a command that finds it there waits up to `CHECK_WAIT` (130) seconds, reading the holder again at every try, and then refuses naming it (`ctx.lock(command, name=, wait_for_check=)`). `holder_words()` turns a holder into the fixed words of the Install button's last request. |
| `logins.py` | The broker's logins (`HOME_LOGINS`, `DEMO_LOGINS`): `ensure(paths, env)` completes `.env` with the logins' passwords and makes the password file accept every login, changing nothing when all is right (`init`, every run of `update` as root, `restore`; `write_passwords` for the demo). A file the container owns is trusted through the stamp, a hash of every login, which root writes too; root keeps the file's owner. `update` holds its lock while it calls `ensure`. `home_assistant_user_problem(env)`: why `CAVE_MQTT_USER` is not the login the broker's access control list (`mosquitto/acl`) names, which `check` and `up` refuse. |
| `mosquitto.py` | `password_line(user, password)`: a line of the broker's password file; `accepts(text, user, password)`: whether a password file lets that login in. |
| `versioncheck.py` | The version check behind `make versions`. |
| `shown.py` | How a text is made fit to be shown (concept section 6), by rules with names: the same file as in the integrations that have a copy, which `tests/test_shown.py` compares. A release's subject takes `cleaned` and `cut` here, and `notify` shows with it what a message quotes. |
| `errors.py` | `CaveError`: raise it for failures the user can act on. |

## How a command is added

A command is one module in `ops/cave_ops/commands/`. Nothing else is registered, so adding one
touches no other file. The module name is the command name with underscores as hyphens
(`device_check.py` is `cave device-check`); modules starting with `_` are helpers
(`_common.py` has `require_initialised(ctx)`).

```python
"""``cave example``: what it does."""

from __future__ import annotations

import argparse

from ..context import Context

HELP = "One line for `cave help`"


def add_arguments(parser: argparse.ArgumentParser) -> None:  # optional
    parser.add_argument("--flag", action="store_true")


def run(ctx: Context, args: argparse.Namespace) -> int:
    ctx.say("hello")
    return 0
```

Rules for commands:

* Run programs only through `ctx.compose(...)`, `ctx.docker(...)`, `ctx.git(...)` or `ctx.runner`,
  talk to Home Assistant only through `ctx.ha()`, write output with `ctx.say()`/`ctx.warn()`, and
  wait with `ctx.sleep()`; then the fixtures replace all of them.
* A command that uses Compose starts with `require_initialised(ctx)`.
* A command that changes the home has `@outlives_the_terminal()` on its `run` (`signals.py`), unless
  it asks something at the terminal or follows something there.
* `apply`, `bootstrap`, `check`, `update`, `backup` and `restore` hold `ctx.lock(...)`; `apply`, `bootstrap`
  and `backup` also refuse while `_update_state.maintenance_pending(ctx)` names an interrupted
  update (not one that only waits, for a service to start or for its owner: `at_rest`) or a restore that
  stopped half-way. `up` and `restart` take no lock but refuse for the
  same, as `apply` does, with its words (`_update_state.refused_while_pending(ctx, "Not started")`).
  `demo` (its own state), `device-check` (no state of its own) and `watch` (it only reads
  `held_by`) take no lock.
* Report every outcome of a script (`update`, `backup`) through `notify()`, and every outcome whose
  message is a warning also through `alert.warn_owner()`, with fixed words.
* A command that starts the home's stack calls `records.clear_stopped()` once it has started it or
  changed the state; one that stops it on purpose calls `records.note_stopped()`. A command that
  refuses or fails before it changes anything leaves the record as it was.
* Whatever needs Home Assistant's own Python packages runs in a one-off container, as
  `heating.validate()` does, never by importing Home Assistant here.
* Document the command in `docs/` where a user would look.

## Compose with overlays and environment

`ctx.compose(...)` runs `docker compose` from the checkout. By default Compose chooses its own
files (`compose.yaml` and, if it exists, `compose.override.yaml`). Set `ctx.compose_files = ("compose.sim.yaml",)` to add overlays: the context then names `compose.yaml`, the local
`compose.override.yaml` if present, and the overlays, in that order, because any `-f` stops
Compose from reading its default files. Set `ctx.compose_env = {"CAVE_DATA": "/srv/demo"}` (or pass
`env={...}` to a call) to give Compose environment variables; Compose lets the environment win over
`.env`, which is how the demo gets a state directory of its own. Pass a copy of the context, not
the original, when only one command should use them (`dataclasses.replace(ctx, compose_files=...)`).

`CAVE_DATA` in `compose_env` alone does not make a separate demo. The demo also needs its own
Compose project name (`COMPOSE_PROJECT_NAME` in `compose_env`; the project is `cave` otherwise, so
`up` would replace the home's containers) and its own `ctx.paths` (`Paths(root, demo_data)`), because
the token, the applied copy and `validate_and_store` follow `ctx.paths`, which still points at the
home's state.

## Hand-over to the work packages that build on this

* Files that containers create in the state directory (the script token, Home Assistant's
  `.storage`, Mosquitto's data) are owned by root or by the container's user, mode 0600 or
  similar. **Bootstrap** must give the script token to the user that runs `./cave`. **Backup** and
  **restore** cannot read `.storage` or Mosquitto's data as that user: they need `docker compose
  exec`/`run` as root inside the containers, or root.
* `homeassistant/configuration.yaml` sets no core setting (name, time zone, units, country,
  currency, location): any of them in YAML would lock them all in the UI. **Bootstrap** has to
  set the time zone from `TZ`, metric units, country and currency through Home Assistant, or
  Home Assistant stays on UTC; the owner sets the home's location in the UI or in onboarding.
* `init` records which broker logins it wrote into `passwd` (a hash of every login's name and password, `logins.stamp_of`) in `CAVE_DATA/.cave/mqtt-credentials`, because after the first start the broker's container owns `passwd` and `init` cannot read it. The record can only mislead if the password file is changed outside `init` while it is unreadable; the broker login is changed only through `.env` and `init`.
* `script.cave_notify` is called with the fields `title` and `message`, and `later` for a plain success of `backup` and `update`.
* `init` stores the starter as the applied copy without the validator. Once the validator has
  merged, a later work package may switch `init` to `validate_and_store`.

## Update, backup and restore

`update`, `status`, `backup`, `restore` and `watch` share helpers that only they use, in
`commands/_server.py` (which user may run them, Git as the owner of the checkout,
`check_out` and, after an interrupted checkout, `check_out_exactly`, which returns what it left and
what it removed; both leave the mark by which the script `cave` finds a checkout that was cut off and
makes it whole before it imports anything, so change the release only through them,
copying files with their owners, `state_entries` (never the commands' own records), and
`extract`, which checks an archive as a whole and never writes outside its target; use it for
every archive that root unpacks), `commands/_update_state.py` (the update record
and the snapshots), `commands/_record_names.py` (the forms of the commits and names that the
update record, a snapshot's manifest and the restore marker may hold; a value of another form
makes the file unreadable, `… could not be read (<place> is not …)`, and a snapshot or set-aside
directory is used only when it is a directory of its own there; `_server.require_own_ops`, which `require_state_access`
runs for `update`, `backup` and `restore`, refuses when `.cave/ops`, its `snapshots` or `discard`
or a snapshot's `data` is a link, not the running user's or writable by group or others),
`commands/_archives.py` (backup archives, the compact copy
of a SQLite database, the checkout's `compose.override.yaml` in them, reading an archive through
(`inspect`), the verified copy, and the newest archive and its age, which `status` shows and
`cave watch` alerts on after two nights), `commands/_databases.py` (a live database copied into a cell and
copied, or checked, there by `commands/_database_child.py`, a program of its own without root: the
only place where SQLite opens a file), `commands/_places.py` (the backup directory and the
second place: every deletion of an archive is there, `rotate` and `make_room`, by
`retention.py`'s rules) and
`commands/_os_updates.py` (the server's own operating-system updates: `look(ctx)` reads below
`ctx.host` whether unattended-upgrades is switched on, its last finished run and a pending reboot,
on Debian or Raspberry Pi OS run by systemd only; `describe` is the line of `status` and `watch`,
`stuck` the watch's alerts after three days) and
`commands/_releases.py` (release tags, which release an update installs, and those it must not jump
over, `ops/update-steps.txt`; also run by the pipeline's release job) and
`commands/_images.py` (removing the images of releases no longer needed, at the end of an update
run) and `commands/_update_button.py` (the Install button in Home Assistant, concept section 4.6:
its two directories and how root puts them right without following a link, the release file and
the last request, the button's state from systemd that `update` and `status` share, the release
notes, and taking and checking a request) and `commands/_update_dashboard.py` (the heating
dashboard after an install: `owed(ctx)`, whether the dashboard is not the one the checked-out
release makes, `refresh(ctx, title, release)`, which makes it, never raises, and notifies a
failure once per release when the notification reaches Home Assistant, and `made_by_apply(ctx)`,
with which `apply` records what it made; the record is `CAVE_DATA/.cave/dashboard.json`, the
service user's, so that `apply` can write it) and `commands/_update_precheck.py` (`config_copy(ctx)`:
the stand-in state directory, `CAVE_DATA/.cave/ops/precheck`, with a copy of `/config` without the
recorder's database, the logs and Home Assistant's backups, that the new release's `check_config`
gets as `CAVE_DATA` instead of the live one, which it might write to; removed when the check is
over. `copy_config` reads the state through open directories and copies regular files only, up
to the size each had when it was opened, as the backup does, without recursion, writes the copy
through open directories as well (the stand-in made and opened from its directory's descriptor,
owners, modes and times set on descriptors, removed with `nofollow.remove_tree`, also by the next
update), and names what it leaves out,
quoted and at most `SHOWN` names; `config_copy(ctx, for_check=True)` is the same for
`cave check`, in `check_dir(ctx)`: root's own `CAVE_DATA/.cave/ops/check` as root, and as the
service user `CAVE_DATA/.cave/check`, a record of `_server.NOT_STATE`, whose directories keep
read, write and search for that user so that it can always remove them; it leaves out what the
service user may not read, naming it, where the update fails). Their working files live in `CAVE_DATA/.cave/ops/`,
which neither a snapshot nor a backup contains, and neither contains the lock, `stopped.json`,
`watch.json`, `dashboard.json`, `backup.json`, the button's directories, `CAVE_DATA/.cave/update/`, nor `cave check`'s copy, `CAVE_DATA/.cave/check`. Every other entry of
`CAVE_DATA`, including the rest of `CAVE_DATA/.cave/`, is in both. docs/operations.md
explains them to the owner; their tests are in `tests/ops/maintenance/`.

`update` has two modes besides the nightly run (`--auto`), the owner's run and `--recover`:
`--check`, the release check that `cave-release-check.timer` and a check request run as the
service user (it fetches the release tags and writes the release file, installs nothing, never
runs anything, and ends after 90 seconds at most), and `--request`, which only
`cave-update-request.service` runs as root, for the request Home Assistant left (concept section
4.6, "Taking a request"). Both write the release file at their start, at each stage and at their
end, as every run that holds the lock does; a failed write is a warning and changes no outcome.
A request run holds `CAVE_DATA/.cave/ops/request-run.lock` (an `flock`) for its whole life, so
that `--recover` can tell a request a kill or a power cut left under way, which it ends as
`interrupted`, from one that waits for the lock.
A third, `--back`, is the owner's: it goes through the same `check_release`, `switch` and
`roll_back`, with `Switch.back` set, and `--state` says whether today's state stays or
`Switch.put_back`, the snapshot from before the installed release, is put back.

## Recipes

```python
# Validate a heating.yaml and store it as the applied copy (apply, demo). An invalid file
# changes nothing; the messages name the room and field and can be printed as they are.
result = validate_and_store(ctx, source)  # source=None: the edited cave/heating.yaml
if not result.ok:
    for line in result.messages:
        ctx.warn(line)
    return 1
# result.changed, result.applied_path (ctx.paths.heating_applied)

# Home Assistant's API; None means "no script token yet" (before `cave bootstrap`).
client = ctx.ha()
if client is None:
    ctx.say("Home Assistant has to be restarted instead.")
else:
    client.call_service("cave_heating", "reload")  # HAError / HAUnreachable are CaveErrors

# A one-off command in the Home Assistant image, with /config and /cave/tools mounted.
result = run_in_homeassistant(
    ctx, ["/cave/tools/render_dashboard.py", "/config/cave/.applied/heating.yaml"]
)

# Tell the owner, and the journal, without ever raising.
notify(ctx, msg("title.update"), msg("healthy"))

# Hold the lock for the whole operation.
with ctx.lock("update"):
    health = wait_healthy(ctx, timeout=300)
```

## Testing a command

`tests/ops/conftest.py` documents the fixtures at its top. A typical test:

```python
def test_example(run_cave, fake_runner, fake_ha, write_token):
    fake_runner.on(["docker", "compose", "ps"], out="...")  # what the program prints
    write_token()  # the script token exists
    fake_ha.services["script"] = ["cave_notify"]  # Home Assistant has this service

    result = run_cave("example", "--flag")  # runs cave_ops.cli.main with ctx

    assert result.code == 0
    assert fake_runner.ran("docker", "compose", "ps")
    assert fake_ha.service_calls == [...]
```

An unexpected command fails the test, so a test states every program the command may run. The
tests of `tests/ops/maintenance/` fake Docker's image store too (`server.runner.images`), and
`alert_endpoint` is a local HTTP receiver for `CAVE_ALERT_URL`. Tests
must also pass on Python 3.11 (`make test-py311`): no syntax or library newer than 3.11.
