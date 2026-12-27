# cave_system — architecture review

| | |
|---|---|
| Work package | 52 ([work-packages.md](../work-packages/052-architecture-review.md#wp52--architecture-review)) |
| Commit read | `9184ff86881efede60aa4b4e95204ec76ff7b711`, the `main` of 13 December 2026 |
| State | Complete. Every line number below is one of that commit. What became of each finding is in the [second review](architecture-2.md#the-first-reports-findings) of 27 December 2026 |

This is a review of the whole system as it is built, at one commit. It changes nothing the system runs. It says
where the architecture holds, where the code has moved away from the [concept](../concept.md), and what should
change before more is built on it. Every finding has evidence that a second reader can reproduce at the commit
above: a file and line, or a command and its output.

## How to read it

**Severities.** Three, by what a finding costs if nothing is done:

| Severity | Meaning |
|---|---|
| high | In normal operation, with no damaged file, no edit by hand and no hardware fault, a wrong result can reach a room's heating, the door, the cooling or the state, or a central promise of the system (an update that is rolled back when it fails, a backup that can be restored) does not hold. To be decided before more is built on the part |
| medium | The same kind of result, but it needs an event that is unusual and plausible: a clock that was wrong, a file of another release, a write that failed, a device that answers differently from its simulator. Or a cost that grows with every package built on the part, or a rule kept in several places that has drifted. To be planned |
| low | Small and local, or it needs an unlikely fault and its result is visible and can be put right. To be fixed when the part is next touched, or left |

**Sizes.** "A fix" is one small pull request. "A work package" needs a plan of its own.

**Identifiers.** `F<area>.<number>`: `F3.2` is the second finding of area 3. A finding that belongs to several
areas is written once, in the area where its evidence is, and named in the others.

**What follows each finding.** Every finding of the two higher severities ends in an issue of the repository, an
outline under ["Later work packages"](../planning-history.md#later-work-packages), or a sentence that says why it is
left. The issues and outlines state what the review recommends. Nothing in them is decided: the owner decides.

**Weaknesses that still work.** A finding that someone could use against a running server, the repository, the
owner's account, the home or the people in it is not in this document (the rule of work packages 52 to 54). The
summary gives their number and area only.

**How it was read.** The code was read in nine parts by nine readers, each with a narrow part and the same
questions, and their notes were then checked: every finding below was read again in the code at the lines it
names, and where it states what the code does, the code was run. A claim that could not be shown again was left
out. `make check` passes at the commit (7,534 tests passed and 1,079 skipped in the main run, 1,651 passed on
Python 3.11), so no finding is a failing test.

## Summary

The system holds where it was designed once and then left alone: the heating's decision is one pure function, the
door fails closed, the costs never change a number they were given, the update writes down what it is about to do
before it does it, and the pipeline has one gate. Those parts are listed under
["What proved right and should stay"](#what-proved-right-and-should-stay).

It is weakest where every work package added a little to a shared part. Three things stand out.

1. **"Healthy" does not mean that the heating runs** (F5.1, high). The health check asks whether Home Assistant
   lists `cave_heating` among its components. It does so even when the integration's set-up failed and no room
   exists. The update, the watch and `status` all rely on that check, so a release whose heating does not start
   is kept and reported as healthy.
2. **A stored value the code cannot read is handled by a different rule in each part** (F3.1, F5.2, F4.1,
   medium). The heating and the costs stop at a state file they do not understand, the cooling starts afresh
   without a word, the door never looks at the file's version. The heating and the cooling believe a stored
   time after a restart; of their parts only the pre-heat bounds it. Each rule was reasonable in its own
   package; together, one odd value in one feature's part can take the heating down, and by the first point
   nothing reports it.
3. **The parts that every package touches have no interface** (F1.1, F1.2, F11.1, medium). A feature of the
   heating is wired into its controller by hand, at 18 to 25 places for each of the last three; an optional
   integration into the `cave` command at seven files and the Compose file; and nearly every change rewrites
   one of two planning documents of more than 400,000 bytes each. Nothing is wrong today; each next package
   costs more and can forget one place.

**The findings by severity and area:**

| Area | high | medium | low |
|---|---|---|---|
| 1. The integrations' structure | | 2 | 3 |
| 2. The contracts | | | 3 |
| 3. State | | 3 | 4 |
| 4. Time | | 1 | 2 |
| 5. Failure | 1 | 1 | 4 |
| 6. Operations | | 2 | 3 |
| 7. Configuration | | | 3 |
| 8. The dashboard generator and the notification package | | | 3 |
| 9. Tests and pipeline | | 2 | 5 |
| 10. Dependencies | | | 2 |
| 11. Documents | | 1 | 2 |
| 12. Trust boundaries and data flows | | | |
| **All: 47** | **1** | **12** | **34** |

**Not in this document:** seven findings that fall under the rule above: one each in areas 1, 3, 4, 5 and 6,
and two in area 12. They are recorded privately for the owner.

**What follows.** Six issues: [#165](https://github.com/oxydonth/cave_system/issues/165) (F5.1),
[#166](https://github.com/oxydonth/cave_system/issues/166) (F3.1, F5.2),
[#167](https://github.com/oxydonth/cave_system/issues/167) (F3.5, F3.6, F3.7),
[#168](https://github.com/oxydonth/cave_system/issues/168) (F6.1),
[#169](https://github.com/oxydonth/cave_system/issues/169) (F4.1, F4.2) and
[#170](https://github.com/oxydonth/cave_system/issues/170) (F9.3). Five outlines under
"Later work packages", proposed as work packages 57 to 61: an interface for the heating's features (F1.1), one
table of the optional integrations in `ops/` (F1.2), provisioning in step with the release (F6.2), the FRITZ!
simulator against a live home (F9.2), and the planning documents' state and size (F11.1). The low findings are
left to the package that next touches their part; the [table at the end](#the-findings-in-one-table) lists them.

## The system as built

Concept section 4 draws the system of 15 November 2026: Home Assistant with `cave_heating`, the broker,
Zigbee2MQTT and the nightly update. This is what the commit holds.

| Part | Where | Size | What it does | Calls or reads |
|---|---|---|---|---|
| Home Assistant | `compose.yaml`, service `homeassistant`, host network | image 2026.12.2 | Runs the five integrations and the package; serves the UI on port 8123 | The state directory as `/config`, read-write; the checkout's code, read-only |
| `cave_heating` | `custom_components/cave_heating/` | 31 modules, 15,051 lines | Rooms, schedules, presence, windows, the thermostats; summer mode, insights, pre-heat, window reminder, holiday, mould guard, sensor correction, link losses, watched rooms | The applied `heating.yaml`; its state in `.storage/cave_heating.state` and two smaller stores; other integrations' entities; `script.cave_notify` |
| `cave_costs` | `custom_components/cave_costs/` | 26 modules, 9,631 lines | The allocators' readings as a ledger, units and euros per period, the estimate, the bill's check, the cooling's electricity | The applied `costs.yaml`, `heating.yaml` and `cooling.yaml`; three stores; the heating's and cooling's entities by name; MQTT for readings by radio |
| `cave_garage` | `custom_components/cave_garage/` | 16 modules, 3,080 lines | The door as a cover over a relay and a contact; arrival opening | The applied `garage.yaml`; two files it writes itself |
| `cave_cooling` | `custom_components/cave_cooling/` | 14 modules, 3,487 lines | Cools a room by temperature and schedule through the unit's climate entity | The applied `cooling.yaml` and `heating.yaml`; one store; the heating's entities by name |
| `cave_update` | `custom_components/cave_update/` | 8 modules, 1,405 lines | Shows the installed and newest release, takes "Install" and "Check" | `release.json` and `last-request.json` (read-only mount); writes `request.json` (the one read-write mount besides the state) |
| The package | `homeassistant/packages/cave_notifications.yaml` | 765 lines | `script.cave_notify`, five "attention" sensors, eight helpers, the automations behind them | The integrations' entities by name pattern |
| The generator | `tools/render_dashboard.py` | 2,745 lines | Writes the dashboard from the applied copies | The four applied files; imports nothing of the integrations |
| Bootstrap | `tools/bootstrap.py` | 2,101 lines | First run: the owner, the script token, MQTT, Met.no, the FRITZ! integrations | Home Assistant's REST and WebSocket API |
| The `cave` command | `cave`, `ops/cave_ops/` | 52 modules, 13,256 lines, standard library, Python 3.11 | 18 commands: `init`, `up`, `apply`, `update`, `backup`, `restore`, `watch`, `status` and the rest | Docker Compose, Git, Home Assistant's REST API with the script token, `.env`, the records in `.cave/` |
| The host | `scripts/provision-host.sh`, `scripts/systemd/`, `scripts/host/` | 15 units | Timers for the update (03:30), the backup (02:30), the watch (every 5 minutes), the release check (four times an hour); the recovery at boot; the request path unit | The `cave` command as root |
| The broker | service `mosquitto` | image 2.0.23 | MQTT for Zigbee2MQTT and the readings by radio | A password file in the state directory |
| Zigbee2MQTT | service `zigbee2mqtt`, profile `zigbee` | image 2.14.3 | Zigbee devices as MQTT | The coordinator |
| wmbusmeters | service `wmbusmeters`, profile `radio` | image 3.1.1 | The allocators' radio telegrams as MQTT | A radio stick |
| The simulators | `sim/`, `compose.sim.yaml` | 38 modules, 11,844 lines | A FRITZ!Box, Zigbee devices, a Shelly, a PortaSplit, an allocator sender, a demo home | Used by the tests, the demo and the pipeline only |
| The pipeline | `.github/workflows/` | | `ci.yml` (`lint`, `test`, `e2e`, the gate `ci-ok`, the release), the server rehearsal, the ARM64 run, the security scan | |

**What is stored where.**

| What | Where | Written by | In a backup |
|---|---|---|---|
| The edited configuration | `cave/heating.yaml`, `costs.yaml`, `garage.yaml`, `cooling.yaml` in the state directory | A person | yes |
| The applied copies | `cave/.applied/` | `cave apply`, `demo`, `init` | yes |
| The integrations' state | `.storage/cave_*` | Each integration | yes, except the door's arrival switch |
| Home Assistant's own state and its database | `.storage/`, `home-assistant_v2.db` | Home Assistant | yes; the database through SQLite's online backup |
| The settings | `.env` beside the checkout | `cave init`, a person | yes |
| A local Compose override | `compose.override.yaml` beside the checkout | A person | no (F3.7) |
| The update's record, the lock, what was stopped on purpose, the watch's memory, the dashboard's record | `.cave/` in the data directory | The `cave` command | no, by design (concept section 4.5) |
| The snapshot of an update | `.cave/ops/` | `cave update` | no |
| The release file, the request | `.cave/update/status/`, `.cave/update/request/` | `cave update`; `cave_update` | no |
| The code | the checkout, a release tag on `main` | `cave update`, by Git | no; it is the repository |

**Compared with concept section 4.** The names agree: every service, command, variable, entity and action that
the contract sections name exists in the code (area 2). Three things have moved.

- The picture and the layout are those of the first design. The diagram at the head of section 4 shows one
  integration and no path to Met.no, the alert address, the air conditioner or the request directory; the layout
  in 4.3 lists `custom_components/cave_heating/` only, and not `mosquitto/`, `zigbee2mqtt/` or `security/`
  (`docs/concept.md:123-148`, `docs/concept.md:204-223`). The text below them was kept up to date; the two
  overviews were not (F11.1).
- Two statements of 4.5 are not what the code does (F2.3): the applied copy "written only through one shared
  function that validates first, used by `init`, `apply` and `demo`", and `last-request.json` "written by the
  request service only".
- "Healthy" in 4.5 is implemented exactly as written, and as written it cannot see a failed set-up (F5.1).

## The areas

### 1. The integrations' structure

**Read:** every module of the five integrations; for each the line between its pure logic and what touches Home
Assistant, what is written twice, what one integration knows of another, and the history of
`custom_components/cave_heating/runtime.py` (`git log --follow`, 23 commits).

**What holds.** Each integration has its rules in modules that do not import Home Assistant and take the time as
an argument, and one runtime module that feeds them. No integration imports another: `cave_costs` and
`cave_cooling` read the heating's entities and applied file, never its code. The heating's decision is one table
(`custom_components/cave_heating/logic.py:567-615`) that matches concept section 5.3 row by row.

**F1.1 — The heating's features have no interface: each is wired into the controller by hand** (medium, a work
package, also areas 3 and 5).
*Evidence.* `runtime.py` had 1,522 lines after work package 10 (`git show 3612f22:custom_components/cave_heating/runtime.py | wc -l`)
and has 3,551 now, in one class. Each feature added since (summer mode, insights, pre-heat, window reminder,
holiday, mould guard, sensor correction) has its own configure method (`runtime.py:793`, `814`, `844`, `922`,
`946`, `968`), its own restore call, its own branch in the next timer (`runtime.py:3033-3068`), its own entry in
the stored state (`runtime.py:3137-3183`) and its own hooks in the evaluation. The word `mould` occurs 134 times
in the controller, `holiday` 145 times (`grep -c -i mould custom_components/cave_heating/runtime.py`). The
commits that added the window reminder, the holiday mode and the mould guard each changed the controller in 25,
18 and 25 separate places (`git show 315e7d3 --format= --unified=0 -- custom_components/cave_heating/runtime.py | grep -c '^@@'`,
the same for `eaf3a8c` and `5bc8712`). The file holds 29 `except Exception`, each placed by hand, and where one
is missing differs from feature to feature (F3.1, F5.2).
*Cost.* Every feature costs more than the last, and its review has to find the places that were forgotten: of
the 23 commits on the file, nine are fixes or follow-ups of a package merged days before.
*Recommendation.* One small interface that a feature implements (configure, restore, the next moment, what it
stores, what it does in an evaluation), a list of the features in the controller, and the guard written once
around each call. Move one feature first and keep the tests as they are.
*Follow-up.* Outlined as work package 57 under "Later work packages".

**F1.2 — An optional integration, and the rule for which release would be installed, are written out in each
command** (medium, a work package, also area 6).
*Evidence.* The package that added the cooling changed seven files of the `cave` command and the Compose file
(`git show --stat ad4ff85 -- ops/ compose.yaml`). Each of the three optional integrations is a block of its own
in the health check (`ops/cave_ops/health.py:133-138`), in the update's pre-check
(`ops/cave_ops/commands/update.py:1284-1316`, with the names again at `update.py:211-216`), in `apply`, `demo`
and the paths. "The newest release that has not failed" is computed at four places
(`update.py:1009-1013`, `update.py:1056`, `update.py:802`, `ops/cave_ops/commands/_update_button.py:703`), and
`status` reports "newer" by a fifth rule that does not know of failed releases
(`ops/cave_ops/commands/status.py:177-185`).
*Cost.* A fourth optional integration (the laundry of concept section 17 is planned) repeats those edits, and
one forgotten place is a health check or a pre-check that does not cover it.
*Recommendation.* One table in `ops/` with a row per integration (its component, its edited and applied file,
its validator) that health, update, apply, demo and status read; one function for the release that would be
installed.
*Follow-up.* Outlined as work package 58.

**F1.3 — The four schema modules repeat their scaffolding, and the copies have drifted** (low, a fix).
*Evidence.* Each of `schema.py` in the four integrations has its own error collector, strict YAML loader,
duration and entity-ID patterns. Two places where they now differ: the cooling's validator refuses a
`cooling.yaml` without a `heating.yaml` (`custom_components/cave_cooling/validate.py:48`), the integration
accepts it (`custom_components/cave_cooling/runtime.py:102`); the guard against naming one's own entities tests
the prefix `cave_garage` in one (`custom_components/cave_garage/schema.py:289`) and `cave_cooling_` in the other
(`custom_components/cave_cooling/schema.py:400`).
*Cost.* A rule fixed in one schema stays wrong in the next.
*Recommendation.* When one of them is next touched, move the shared part into one module that the four import
(it has to stay importable by the validators, which run without Home Assistant's event loop).

**F1.4 — The costs keep their own list of the heating's reasons** (low, a fix).
*Evidence.* `WANTED_ON` in `custom_components/cave_costs/counters.py:37-39` names nine of the twelve reasons of
`custom_components/cave_heating/logic.py:40-54`. A third list, `sim/cave_sim/season.py:56`, names five (without
`preheat`, `mould`, `holiday` and `warmup`), and the costs' tests take theirs from it
(`tests/cave_costs/seasons.py:16`). No test ties the three.
*Cost.* A new reason of the heating with the radiators on is left out of the costs' counters (the degree hours
and heating hours of section 15.7) until someone adds it by hand, without a message.
*Recommendation.* A test in `tests/cave_costs` that fails for a member of `Reason` that the costs' list neither
has nor leaves out by name, and that holds the simulator's list to the same.

**F1.5 — A corrected reading keeps the source of the reading it replaces** (low, a fix).
*Evidence.* `custom_components/cave_costs/ledger.py:376-383` builds the correction with `source=target.source`.
*Cost.* A reading received by radio and corrected by hand is shown as received by radio.
*Recommendation.* Record the correction's own source.

One finding of this area is recorded privately.

### 2. The contracts

**Read:** concept sections 4.1, 4.2, 4.4, 4.5, 5.1, 5.2, 13.5, 14.5 and 15.9 against the code, in both
directions, with a script; the ports of 4.1 and the JSON records of 4.5 by hand. The paths of 4.2 were not
compared one by one.

**The table.** `tests/docs/contracts.py` reads the names those sections give and the names the code has, and
prints which are on one side only. For the entities it also starts the five integrations in Home Assistant's
test harness on the demo home, because `cave_heating` puts its entity IDs together at run time. It takes about
three seconds:

```sh
uv run python tests/docs/contracts.py          # the counts and the differences
uv run python tests/docs/contracts.py --all    # every name, 351 rows
```

At the commit it prints:

| Kind | Both | Concept only | Code only |
|---|---|---|---|
| Compose service | 5 | 0 | 0 |
| action | 15 | 0 | 0 |
| command | 17 | 0 | 1 |
| entity | 74 | 0 | 12 |
| key of cooling.yaml | 28 | 0 | 0 |
| key of costs.yaml | 55 | 2 | 0 |
| key of garage.yaml | 18 | 5 | 0 |
| key of heating.yaml | 68 | 1 | 14 |
| name in capitals | 29 | 0 | 7 |

**Every name of the contract sections exists in the code.** The eight rows "concept only" are not keys: the
script cannot tell a value in code font from a key when it has an underscore. They are `metering_company` and
`total_increasing` (values, 15.9), `connectivity_bssid`, `connectivity_ssid`, `source_type`, `wifi_bssid` and
`wifi_connection` (attributes of the phone app's sensors, 13.5) and `home_outdoor` (a room id that is refused,
5.1). The rows "code only", read by hand:

| Rows | What they are | Finding |
|---|---|---|
| 14 keys of `heating.yaml`: `budget_exhausted_hours`, `command_budget_per_hour`, `confirm_timeout`, `confirm_timeout_slow`, `debounce`, `feed_max_interval`, `feed_min_interval`, `feed_threshold`, `manual_settle`, `presence_unavailable_grace`, `resend_attempts`, `retry_interval`, `sensor_stale`, `window_unavailable_grace` | Keys of the `timing:` block, named in sections 5.4 and 5.5, which are not contract sections | F2.1 |
| `update.cave_system`, `button.cave_system_check_for_updates` | The entities of `cave_update`, named in section 4.6, which is not a contract section | F2.2 |
| Eight helpers `input_text.cave_notify_...`, `sensor.cave_attention_battery`, `sensor.cave_attention_unavailable` | The package's entities, which the generator and `cave_costs` use by name; described in `docs/dashboard-and-notifications.md` | F2.2 |
| The command `help` | Not in the table of 4.4 | none: it lists the others |
| `CAVE_BLUETOOTH_SYS_DIR`, `CAVE_DIR`, `CAVE_POWER_GUARD_LOW`, `CAVE_POWER_SUPPLY_DIR`, `CAVE_RESOLV_CONF`, `CAVE_UPTIME_FILE`, `CAVE_SIM_MQTT_HOST` | Variables that the host's scripts and the simulator overlay read for their tests; none is a setting of `.env` | none |

**By hand.** The ports of 4.1 are those of `compose.yaml` (8123 on the host network, 1883 on `127.0.0.1`,
8080 on the LAN). The keys of `release.json` and `request.json` in 4.5 are exactly the keys the code writes
(`ops/cave_ops/commands/_update_button.py:746-759`, `_update_button.py:88`); those of `last-request.json` agree
where the request service sets them (`ops/cave_ops/commands/update.py:614`, `640-641`, `683`). What the script
does not see and the reading found: F2.3.

**F2.1 — Fourteen keys of `heating.yaml` are named outside the sections that are its contract** (low, a fix,
also area 7).
*Evidence.* The table above. Section 5.1 says only that the `timing:` block "overrides the timing values named
in sections 5.4 and 5.5" (`docs/concept.md:487`); those sections are not in the list of contracts in `CLAUDE.md`,
so by the delivery rules a change to one of these keys needs no change of the concept.
*Cost.* A key of the `timing:` block can be renamed, removed or given another default without the concept
changing, and whoever reads 5.1 for the keys of `heating.yaml` does not find these.
*Recommendation.* A table of the `timing:` keys with their defaults in 5.1.

**F2.2 — Names that parts share and no contract section holds** (low, a fix).
*Evidence.* The table above: the entities of `cave_update` (section 4.6) and the package's helpers and attention
sensors. `cave_costs` reads `input_text.cave_notify_service` by name, the generator the two attention sensors.
*Cost.* A rename of one of these entities leaves the part that uses it by name without it, and no rule asks
the pull request to change the concept or to look for the users.
*Recommendation.* Add section 4.6 to the list of contract sections, and name the package's entities in a
contract section (section 6 describes them in prose).

**F2.3 — Two statements of section 4.5 are not what the code does** (low, a fix, also area 11).
*Evidence.* "Applied copy ... written only through one shared function that validates first, used by `init`,
`apply` and `demo`" (`docs/concept.md:254`): `init` writes the starter file as the applied copy without the
validator and says why (`ops/cave_ops/commands/init.py:227-231`); `apply` calls two functions, the validation
and then the store (`ops/cave_ops/commands/apply.py:66`, `apply.py:269`); only `demo` calls the one that does
both (`ops/cave_ops/commands/demo.py:340`). "`last-request.json` ... written by the request service only"
(`docs/concept.md:258`): the recovery writes it too (`ops/cave_ops/commands/update.py:383-385`).
*Cost.* None today: what the code does is reasonable. A reader who relies on the sentence is misled.
*Recommendation.* Change the two sentences to what is done.

**Whether the script should become a check of the pipeline.** Yes, with two changes first. It needs a way to
mark the eight values it now reports as keys (a list in the script, or the concept writing values differently
from keys), so that its normal result is "no difference"; and F2.1 and F2.2 have to be settled, so that "code
only" is empty as well. Then a test in `tests/docs` can assert both, and a renamed entity or a new key without
its line in the concept fails before the merge. As a step of the job `lint` it costs three seconds. Until then it
is a way to look. Its limits are written at its head: a key is compared by its name and not by its place in the
file, a key without an underscore that the code lost is not noticed, and a placeholder such as `<room>` matches
any id.

### 3. State

**Read:** everything that is stored: the integrations' stores and files, the records of the `cave` command in
`.cave/`, the snapshot, the archive; who writes each, who reads it, what happens when it cannot be read, what a
backup holds and what a restore does with it.

**What holds.** There is one definition of what the state is (`ops/cave_ops/commands/_server.py:242-262`), and
the snapshot, the backup and the restore all use it. The restore distrusts the archive it is given. Records are
written under a temporary name and renamed. The
door stores its problem with a direct, synchronised write and treats a failed write as a problem.

**F3.1 — A stored file the code cannot read is handled by a different rule in each part** (medium, a fix, also
area 5).
*Evidence.* `cave_heating` loads its state without a guard (`custom_components/cave_heating/__init__.py:56-57`)
and restores each feature's part without one (`runtime.py:480`, `808-809`, `837-838`, `941-942`, `964-965`,
`991-992`, `702`); only the pre-heat's restore is guarded (`runtime.py:875-880`). The two smaller stores of the
same integration guard the same call with the comment "Whatever the file holds, the integration must start"
(`custom_components/cave_heating/hiding.py:71-80`, `custom_components/cave_heating/link_watch.py:81-90`).
`cave_costs` loads three stores without a guard (`custom_components/cave_costs/runtime.py:182-193`).
`cave_cooling` catches everything and starts from first-start values
(`custom_components/cave_cooling/runtime.py:597-602`). `cave_garage` reads its file itself and takes its `data`
whatever the version says (`custom_components/cave_garage/storage.py:40-46`). The probe of
[appendix A](#appendix-a-the-set-up-probe) shows the heating's two cases: a state file of version 2, and a state
file of version 1 with one stored day in year 1, each end the set-up with no room.
*Cost.* One value in one feature's part takes the whole heating down at the next restart. The files are written
by the code itself, so it needs an unusual event: a way back to an older release that reads the newer file, a
damaged file, a date stored while the clock was far off. Since F5.1 the stack still counts as healthy then.
*Recommendation.* One rule in the concept, applied by all five: a stored part that cannot be read is logged,
reported once and replaced by its first-start value; the integration starts.
*Follow-up.* [#166](https://github.com/oxydonth/cave_system/issues/166).

**F3.2 — The heating's state is handed to the store after every evaluation while an outdoor temperature is
configured** (low, a fix).
*Evidence.* The stored state includes the running day of the summer mode with the moment it was last advanced
(`custom_components/cave_heating/summer.py:310-317`, `runtime.py:3163-3164`). That moment changes with every
evaluation, so the comparison in `runtime.py:3185-3189` never finds the state unchanged, and the file is written
again five seconds later (`custom_components/cave_heating/const.py:21`).
*Cost.* The whole state file is rewritten every few seconds while anything in the home changes: wear on a
server that runs from an SD card, and a longer window in which a power cut meets a write.
*Recommendation.* Store the running day at its checkpoint, as the insights and the pre-heat do.

**F3.3 — The records of the `cave` command are read without a check of their shape, and their readers disagree**
(low, a fix).
*Evidence.* In `update.json`, a `failed` that is not a mapping raises in `dict(...)`
(`ops/cave_ops/commands/_update_state.py:124`). A
`stopped.json` that cannot be read counts as "stopped on purpose" (`ops/cave_ops/records.py:116-135`), and the
watch then raises no alert for a stopped stack (`ops/cave_ops/commands/watch.py:107-108`). `release.json`
declares `format` 1 (concept section 4.5): `cave_update` checks it (`custom_components/cave_update/model.py:196`), the
`cave` command's own reader of the same file does not (`ops/cave_ops/commands/_update_button.py:309-315`).
*Cost.* A damaged record of a few bytes can silence the watch or stop the update with a traceback.
*Recommendation.* One reader per record that returns "unreadable" as a value, and each caller decides; an
unreadable `stopped.json` should not silence an alert.

**F3.4 — A snapshot whose manifest cannot be read stops the way back** (low, a fix, also area 6).
*Evidence.* The way back asks whether the snapshot was put back already (`ops/cave_ops/commands/update.py:1537`,
`1540`) before the guarded call at `update.py:1549-1551`; those two questions read the manifest and catch only a
missing file (`ops/cave_ops/commands/_update_state.py:352-355`).
*Cost.* The one moment a damaged manifest matters is the moment the old release has to come back: the command
ends with an exception after the stack was stopped.
*Recommendation.* Treat an unreadable manifest as "could not be put back", which the code below already reports.

**F3.5 — A backup can fail or degrade without anyone being told** (medium, a fix, also areas 5 and 6).
*Evidence.* The settings are read before the `try` that reports a failure
(`ops/cave_ops/commands/backup.py:55-59`). A database that cannot be read is archived as it is, the message
carries the word "WARNING" and the status stays 0 (`backup.py:196-212`); the alert is sent only for another
status (`backup.py:229-232`), although concept section 4.5 says a warning "also goes out as an alert". `status`
prints the newest archive's name and size (`ops/cave_ops/commands/status.py:208-224`); nothing compares its age
with anything, and `cave watch` does not look at archives.
*Cost.* The backup is the one part nobody looks at until it is needed. Weeks without one, or weeks of archives
of a damaged database that push the last good one out of the retention, would be found at the restore.
*Recommendation.* The settings inside the guarded part; the alert for a warning; an incident of the watch when
the newest archive is older than two nights.
*Follow-up.* [#167](https://github.com/oxydonth/cave_system/issues/167).

**F3.6 — A restore that finished has no way back, and checks nothing before it stops the stack** (medium, a
fix, also area 6).
*Evidence.* The restore removes its marker and then waits for the stack to be healthy
(`ops/cave_ops/commands/restore.py:588-589`); `restore --undo` refuses without the marker
(`restore.py:783-790`). No validator runs on the applied copies of the archive (the word "validat" does not occur
in `restore.py`), where the update runs all four before it stops anything. The first is the documented design,
not a slip: the guide says a restore "is finished only once the stack is started" and offers `--undo` for one
that stopped half-way or that put its state in place without starting the stack
(`docs/operations.md:1032-1036`). The finding is that "started" is not "healthy".
*Cost.* A restore that ends "not healthy" leaves the owner with the state that was set aside still on the disk
and no command to put it back. By F5.1 a restored applied copy that the integration refuses is not even "not
healthy".
*Recommendation.* Keep the marker until the stack is healthy, or let `--undo` take the newest finished restore
while what it set aside exists; run the validators of the checked-out release on the archive's applied copies
first.
*Follow-up.* [#167](https://github.com/oxydonth/cave_system/issues/167).

**F3.7 — `compose.override.yaml` is in no backup** (low, a fix, also area 7).
*Evidence.* The archive holds `.env` and the entries of the state (`ops/cave_ops/commands/backup.py:137-150`).
The override is beside the checkout and not tracked (`.gitignore:24`); a home with a USB coordinator or
Bluetooth sensors has one (`docs/install.md:372`, `docs/bluetooth-sensors.md:208`). The guide for a restore
"Onto a new server" in `docs/operations.md` does not mention it.
*Cost.* After a restore onto a new server Zigbee2MQTT has no coordinator, or Home Assistant no Bluetooth, until
someone remembers the file.
*Recommendation.* Archive it beside `.env`, or name it in the guide.
*Follow-up.* [#167](https://github.com/oxydonth/cave_system/issues/167).

One finding of this area is recorded privately.

### 4. Time

**Read:** where each part takes "now" from, what it stores as a moment, what it does with a stored moment after
a restart, how it counts durations, and what a clock that jumps or a change of the clocks does.

**What holds.** The pure modules take the time as an argument, so every rule about time is tested without
waiting. The heating has one idempotent evaluation and one timer, armed from the time the evaluation used
(`custom_components/cave_heating/runtime.py:1784-1788`). The `cave` command waits with the monotonic clock. Days
are local calendar days, with 23 and 25 hours when the clocks change, in the summer mode and the insights.

**F4.1 — The heating and the cooling believe a stored moment after a restart; only the pre-heat bounds it**
(medium, a fix per integration).
*Evidence.* A stored boost or override is kept if its `until` is later than now, however much later
(`custom_components/cave_heating/logic.py:646-650`). The moment the away delay counts from is restored as it is
(`runtime.py:445`). The cooling restores the end of an override and the last start and stop as plain numbers
(`custom_components/cave_cooling/logic.py:427-433`) and derives the override's end and the minimum run time from
them (`logic.py:877-878`, `974-976`). The insights restore the day they last summarised
(`custom_components/cave_heating/insights.py:433-435`). Of these, only the pre-heat has bounds, from two fixes
after its merge (`83091b9` "pre-heat counts no clock jump", `14ed25b` "pre-heat after a clock step back";
`custom_components/cave_heating/preheat.py:52-55`).
*Cost.* A server whose clock was wrong for a while (a start before the time is synchronised, a battery that ran
down: the server is a laptop) stores moments from that clock. With the clock right again, a boost lasts days, or
a room is not cooled until a minimum run time that ends in the future.
*Recommendation.* One rule for a restored moment: one that is further ahead than the longest duration that could
have produced it is dropped.
*Follow-up.* [#169](https://github.com/oxydonth/cave_system/issues/169).

**F4.2 — The insights count a gap without evaluations as known time** (low, a fix).
*Evidence.* `custom_components/cave_heating/insights.py:265-270` adds the whole time since the last count to
every track. The pre-heat counts nothing for a gap of more than two hours (`preheat.py:52-54`).
*Cost.* After a night in which Home Assistant did not run, the day's figures show the last state for the whole
night.
*Recommendation.* The same bound as the pre-heat's.
*Follow-up.* [#169](https://github.com/oxydonth/cave_system/issues/169).

**F4.3 — The release check's time limit can be swallowed** (low, a fix, also area 6).
*Evidence.* The limit of 90 seconds is an alarm that raises `_CheckTooLong`, a subclass of `Exception`
(`ops/cave_ops/commands/update.py:446`). The check calls code that catches `Exception` to report "not ready"
(`ops/cave_ops/commands/_update_button.py:548-551`); an alarm that fires there is taken for a missing unit, and
the check goes on without its limit.
*Cost.* The release check holds the lock for longer than the 90 seconds that concept section 4.5 promises the
other commands.
*Recommendation.* Derive the class from `BaseException`, as an interrupt is.

One finding of this area is recorded privately.

### 5. Failure

**Read:** for each part what happens when something it needs is missing, late or wrong: a sensor, a thermostat,
the broker, a file, Home Assistant, the network; what is contained where, what is reported, and what "healthy"
means.

**What holds.** The heating fails warm: someone counts as at home unless every presence entity reliably says
otherwise (`custom_components/cave_heating/logic.py:97-100`), and a missing or stale input leads to the room
being heated, not to it being left cold. One room's error does not stop the others
(`custom_components/cave_heating/runtime.py:1836-1843`). The door refuses a command while its state is not
known (`custom_components/cave_garage/logic.py:587-594`), and a command that cannot be carried out now is never
kept for later. The update records each step before it takes it, so that a run that dies anywhere can be
finished or undone. The watch can only add alerts: it takes no lock and changes nothing.

**F5.1 — "Healthy" does not see an integration whose set-up failed** (high, a fix with a change of the
contract, also areas 2 and 6).
*Evidence.* The check asks Home Assistant's `/api/config` whether `cave_heating` is in `components`, and the
optional integrations while their applied copy exists (`ops/cave_ops/health.py:130-138`), exactly as concept
section 4.5 defines "Healthy". Home Assistant lists a domain there once the integration's `async_setup` has
run, and keeps it listed when the set-up of its entry then fails. The probe of
[appendix A](#appendix-a-the-set-up-probe) prints:

```
no state file: entry loaded; the room exists; in components: True
a state file of version 2: entry setup_error; the room is missing; in components: True
a stored day of year 1: entry setup_error; the room is missing; in components: True
```

*Cost.* The update decides with this check whether a new release stays or is rolled back
(`ops/cave_ops/commands/update.py:1468`), and `status`, the watch and the end of a restore use the same check
(`ops/cave_ops/commands/status.py:51`, `ops/cave_ops/commands/watch.py:87`,
`ops/cave_ops/commands/restore.py:589`). A release whose heating does not start, for any reason that lets Home
Assistant itself start, is kept and reported as running and healthy, with no alert, while no room is controlled
and the thermostats keep their last target. The rollback is the promise that makes an unattended nightly update
acceptable, and this is the case it is for. The check also cannot see an applied copy that the integration
refused: the entry then loads without rooms (`custom_components/cave_heating/__init__.py:64-66`).
*Recommendation.* Ask for the entries too: `GET /api/config/config_entries/entry?domain=cave_heating` returns
each entry's `state`, and healthy needs `loaded`. The definition in section 4.5 changes with it, in the same
pull request. Whether an applied copy that was refused is "not healthy" as well is for the owner to decide.
*Follow-up.* [#165](https://github.com/oxydonth/cave_system/issues/165).

**F5.2 — The heating's controller has shared paths that one feature's error leaves for all** (medium, a fix,
also area 1).
*Evidence.* The next timer is the earliest of every feature's next moment, computed in one method
(`runtime.py:3033-3068`). The pre-heat's and the holiday's are guarded, with the comment "the timer must still
be armed for everything else" (`runtime.py:3048-3052`, `2152-2156`); the insights' and the window reminder's
are not (`runtime.py:3038-3046`, `3057-3059`). The method is called from the evaluation's `finally`
(`runtime.py:1784-1788`, `3117-3129`), after the last timer has fired, so an exception there leaves no timer
armed. The stored state is built from each feature's `to_dict` in one unguarded method
(`runtime.py:3137-3183`), called inside the evaluation before the entities are told (`runtime.py:1780-1783`).
*Cost.* An error in the newest feature's arithmetic stops what the oldest part depends on: until some entity
changes, no schedule switches and no boost ends. The rooms themselves are contained (see above); the paths
around them are not.
*Recommendation.* The guard written once, around every feature's call (F1.1 gives the place for it); until then,
the two missing guards in the timer and one around each `to_dict`.
*Follow-up.* [#166](https://github.com/oxydonth/cave_system/issues/166).

**F5.3 — Any error of a thermostat's command counts as a refusal, which can block it for half an hour** (low, a
fix).
*Evidence.* Every exception of the service call counts as a refusal (`runtime.py:2918-2921`), and a refusal sets
the thermostat to blocked until `retry_interval`, 30 minutes by default
(`custom_components/cave_heating/driver.py:506-508`, `custom_components/cave_heating/schema.py:55`). A command
that is not confirmed is sent again three times first (`schema.py:54`).
*Cost.* A device that drops out and comes back is not affected: a thermostat that was unavailable is tried
again as soon as it returns (`driver.py:286-296`), as the concept says of a blocked thermostat
(`docs/concept.md:639`). What remains is a call that fails while the entity stays available, a timeout of the
call for one: that room keeps its old target for up to half an hour, with the problem sensor on.
*Recommendation.* Tell a failure of the transport (a timeout, no connection) from a refusal, and send again
after a short time as for an unconfirmed command.

**F5.4 — The holiday mode acts on the calendar as last read, for as long as reading fails** (low, a fix; one
question is left to the owner).
*Evidence.* A failed read keeps what was last read and writes one line at the level `info`
(`runtime.py:2210-2214`); the spans are also restored from the state file after a restart
(`custom_components/cave_heating/holiday.py:502-504`). Nothing limits how old they may be.
*Cost.* A calendar that has been unreachable for days still sets rooms to the holiday temperature, or no longer
does, by an entry that has changed since.
*Recommendation.* A problem after a number of failed reads, so that the owner knows: that is the fix. Whether
a reading that is too old should stop counting is the owner's decision and not part of it.

**F5.5 — The cooling's own reader of `heating.yaml` skips what it does not understand** (low, a fix, also
area 2).
*Evidence.* `custom_components/cave_cooling/schema.py:249-256` takes the rooms and thermostats out of the
heating's applied file and skips everything that does not look like one, without looking at the file's version.
Rule C1 (no cooling while the room's thermostats heat) rests on that list.
*Cost.* If the heating's format ever changes, the cooling reads no thermostats for a room and C1 has nothing to
check, without a message.
*Recommendation.* Refuse a version it does not know, as the generator does for the same file
(`tools/render_dashboard.py:345-350`).

**F5.6 — Two notifications are lost when the sending fails** (low, a fix).
*Evidence.* The monthly request for a reading is marked as sent before it is sent
(`custom_components/cave_costs/runtime.py:966-969`), so a failed call is not tried again that month. The
`cave` command falls back to a persistent notification only when `script.cave_notify` does not exist; when the
call fails, the journal alone has the message (`ops/cave_ops/notify.py:47-54`). The three integrations fall
back in both cases (`runtime.py:2747-2762`, `custom_components/cave_cooling/runtime.py:539-561`,
`custom_components/cave_garage/runtime.py:502-526`).
*Cost.* A month's request for a reading is not sent, and found only when the owner misses it; an outcome of an
update or a backup stays in the journal and does not appear in Home Assistant.
*Recommendation.* Mark after sending; the same fallback in `notify.py`.

One finding of this area is recorded privately.

### 6. Operations

**Read:** every command of `ops/cave_ops/commands/`, the units and scripts of the host, the provisioning, and
the server rehearsal as the description of what is promised; the update from the request to the way back.

**What holds.** The update is the most carefully built part of the system: it writes what it is about to do
into its record before it does it, so that a run that dies anywhere can be finished by the recovery; a request
from Home Assistant is taken by one rename and checked strictly; a release is installed only if it is a tag on
`main`. The lock is one file with a holder that is named only while its process lives. `device-check` holds a
thermostat for a limited time and cleans up when it is interrupted.

**F6.1 — The update's pre-check runs the new release's `check_config` on the live state, before the snapshot**
(medium, a fix, also areas 3 and 10).
*Evidence.* The pre-check runs in a one-off container of the new image
(`ops/cave_ops/commands/update.py:1257-1261`) made with `compose run`, which has the service's volumes
(`ops/cave_ops/container.py:45-49`): the live `/config`, read-write (`compose.yaml:34`), while the running Home
Assistant uses it. The snapshot is taken later (`update.py:1447`). `check_config` is not read-only. In an empty
directory with an empty `configuration.yaml` and a file `.storage/core.area_registry` holding
`{"version": 1, "minor_version": 8, "key": "core.area_registry", "data": {"areas": []}}`, the command

```sh
uv run python -m homeassistant --script check_config --config <directory>
```

logs `Migrating core.area_registry storage from 1.8 to 1.9`, and the file then holds `"minor_version": 9`.
*Cost.* An update that the pre-check refuses, or that is rolled back later, can leave files of the state in the
new Home Assistant's format, written under the running old one. The snapshot was taken after it and holds the
changed files. Only a release that moves Home Assistant across a change of a storage format can do this; such
releases are the ones the pre-check exists for.
*Recommendation.* Check a copy: `/config` read-only with a writable layer over it, or the snapshot first and the
check on it. A part of the rehearsal that compares the live state before and after a refused pre-check.
*Follow-up.* [#168](https://github.com/oxydonth/cave_system/issues/168).

**F6.2 — What the provisioning installs does not follow the release** (medium, a small work package, also
area 11).
*Evidence.* The units and host scripts are installed by `scripts/provision-host.sh`, by hand, as root
(`scripts/provision-host.sh:48-49` lists them). An update changes the checkout and nothing on the host. It
compares four of the units with the release's, those of the Install button
(`ops/cave_ops/commands/_update_button.py:71`, `565-570`), and keeps the texts of their earlier versions to tell
"older" from "changed by hand" (`_update_button.py:399`). For the others nothing notices: the guide says of a
changed order of two units that a server "provisioned before 10 December 2026 gets this order once
`sudo /opt/cave/scripts/provision-host.sh` is run again" (`docs/operations.md:914-916`). Run again, the script
enables every timer that is not enabled (`scripts/provision-host.sh:494-504`), also one the owner turned off as
the guide describes (`docs/operations.md:571-572`).
*Cost.* The host's side falls behind without a sign, and catching up undoes a decision of the owner.
*Recommendation.* `cave status` compares every installed unit and host script with the checkout's and says
which differ; the provisioning leaves a disabled timer disabled.
*Follow-up.* Outlined as work package 59.

**F6.3 — An update started by hand dies when its SSH session drops** (low, a fix).
*Evidence.* The update handles `SIGTERM` and, in its critical part, ignores `SIGINT` and `SIGTERM`
(`ops/cave_ops/commands/update.py:259`, `274-277`); `SIGHUP` keeps its default, which ends the process.
`device-check` handles it, with the reason in its documentation: "a dropped SSH session"
(`ops/cave_ops/commands/device_check.py:398-406`).
*Cost.* The record lets the recovery finish the update, but until someone runs it or the server restarts, the
stack may be stopped.
*Recommendation.* Treat `SIGHUP` as `SIGTERM` in the update, the backup and the restore.

**F6.4 — `up` takes no lock and does not look at the update's record** (low, a fix).
*Evidence.* `ops/cave_ops/commands/up.py:37-45` goes straight to Compose. `apply`, `bootstrap` and `backup`
refuse while an update is interrupted or a restore stopped half-way (concept section 4.5, "Lock").
*Cost.* A `cave up` at the wrong moment starts the stack on a state that is half switched.
*Recommendation.* The same refusal, with the way out it names elsewhere.

**F6.5 — `apply` can say "Nothing was changed." after it changed the heating's applied copy** (low, a fix).
*Evidence.* The message is printed for any `OSError` of the whole run
(`ops/cave_ops/commands/apply.py:171-177`); the heating's applied copy is stored first
(`apply.py:269`) and the optional ones after it.
*Cost.* The owner is told that nothing changed, and the heating reads a new applied copy at its next reload or
restart.
*Recommendation.* Say what was stored before the error.

One finding of this area is recorded privately.

### 7. Configuration

**Read:** the four configuration files from the edited file to the running integration: the schema modules,
the validators, the applied copies, `apply`; `.env` and its table in `ops/cave_ops/envfile.py`; the examples and
the demo home.

**What holds.** A file is validated as a whole, an unknown key is refused, and a message names the room and
the field. The integrations read only the applied copy, which was valid when it was stored. Whether a new
release can read the applied copies is decided by running that release's validators before anything stops.
`.env` and `.env.example` are made from one table of variables.

**F7.1 — `version: 1` has named every format so far, and no rule says when it changes** (low, a fix).
*Evidence.* Concept section 5.1 says: "`version` is the format of the file. A newer release keeps accepting
every earlier version and converts it on load" (`docs/concept.md:488`). The version has been 1 since the first
release and the table of converters is empty (`custom_components/cave_heating/schema.py:29`, `305-309`), over
eleven commits that changed the schema. Most added optional keys, which needs no new version. One refused what
was valid: a room with the id `outdoor` was accepted until 11 December 2026 (`598c85c`) and is refused since
(`schema.py:39`).
*Cost.* None so far: the update's pre-check tells the owner before anything stops. But the sentence of 5.1 does
not hold for such a file, and nobody can tell from the concept whether a tightened rule needs a new version.
*Recommendation.* Write the rule into 5.1: a new optional key keeps the version; a file that was valid stays
valid, or the version changes with a converter.

**F7.2 — A value of `.env` is checked only where it is used** (low, a fix).
*Evidence.* `cave check` looks at the radio's settings and nothing else of `.env`
(`ops/cave_ops/commands/check.py:33-41`). `CAVE_AUTO_UPDATE` turns the nightly install off for `0`, `false`,
`no` and `off` (`ops/cave_ops/commands/update.py:246-247`); any other word, `disabled` for one, leaves it on
without a message.
*Cost.* A mistyped value means something else without a word: the owner believes the nightly installs are off,
and they are not.
*Recommendation.* Each variable's check in the table of `ops/cave_ops/envfile.py`, run by `check` and `status`.

**F7.3 — The generator checks the version of three of the four files** (low, a fix).
*Evidence.* `tools/render_dashboard.py:345-350`, `1258-1263` and `1431-1436` refuse an unknown version of
`heating.yaml`, `garage.yaml` and `cooling.yaml`; `parse_costs` does not look (`render_dashboard.py:1718-1724`).
*Cost.* None while there is one format. A later format of `costs.yaml` would be rendered by a generator that
does not know it, where the other three files are refused with a message.
*Recommendation.* The same check in `parse_costs`.

### 8. The dashboard generator and the notification package

**Read:** `tools/render_dashboard.py` section by section, `homeassistant/packages/cave_notifications.yaml`,
`tools/bootstrap.py`, their tests and golden files, and which names each shares with the integrations.

**What holds.** The package does not hard-code rooms: it uses lists that the integrations publish as attributes
and patterns of entity IDs. Every template of the package runs in a real template engine in the tests, and those
tests fail on any logged error (`tests/packages/conftest.py:48-60`). A notification is persistent first and its
copy to the phone a separate step, so a wrong phone target cannot lose it. The generator is deterministic,
checks its own output against a list of allowed card types, and leaves a file alone that already holds what it
would write. Bootstrap can be run again.

**F8.1 — A heating room with the id `garage` never raises "Heating problem"** (low, a fix, also area 2).
*Evidence.* The package leaves `binary_sensor.cave_garage_problem` out of the heating's problems by its ID
(`homeassistant/packages/cave_notifications.yaml:365-367`), because it is the door's. A heating room's problem
sensor is `binary_sensor.cave_<room>_problem`, and the schema reserves only the ids `outdoor` and `home_outdoor`
(`custom_components/cave_heating/schema.py:39`). Concept section 13.5 records the clash as an open point
(`docs/concept.md:1355`). A room called `costs` would claim `binary_sensor.cave_costs_problem`
(section 15.9) in the same way.
*Cost.* A problem of the heating in that room raises no "Heating problem" notification, and the room and the
door want the same entity ID.
*Recommendation.* Reserve `garage`, `costs` and ids that begin with `cooling_` or `costs_` in the heating's
schema, which closes the open point.

**F8.2 — The generator and the package type the integrations' names again, and nothing ties them** (low, a
fix, also area 2).
*Evidence.* The generator imports nothing of the integrations, by design (`tools/render_dashboard.py:37`,
`46-57`). At the commit every entity it names exists: in the table of area 2, each entity that the generator
names is also registered by an integration or defined by the package. One test ties the names of one room
(`tests/packages/test_real_integration.py:155-180`).
*Cost.* A renamed entity leaves a card without its entity or a notification that never fires, and outside that
one room it is a person who notices, not a test.
*Recommendation.* The script of area 2 as a check (see there): it already reads the generator's names.

**F8.3 — The four newest features are not in the demo home** (low, a fix, also area 9).
*Evidence.* `sim/demo/heating.yaml` has no `window_reminder`, `holiday`, `mould` or `watched_rooms`
(`grep -rlE "window_reminder|holiday|mould|watched" tests/e2e sim/demo` finds nothing). The end-to-end tests
and the browser check run the demo, so no check runs these four with a real Home Assistant, a real frontend and
the generated dashboard together.
*Cost.* A fault that shows only with a real frontend and the generated dashboard would reach the home first for
these four features.
*Recommendation.* Add the four blocks to the demo home and one scenario for each.

### 9. Tests and pipeline

**Read:** the 250 test files by level (pure logic, an integration in Home Assistant's test harness, the device
matrix, the simulators, the `cave` command, the package, the generator, end to end with containers and a
browser, the server rehearsal), the workflows, and six runs of the pipeline on `main`.

**The figures.** `make check` at the commit, on a machine with 11 cores: `lint` 5 seconds, `typecheck` 8,
`test` 386 (7,534 passed, 1,079 skipped), `test-py311` 148 (1,651 passed), `versions` under one. The skipped
tests are the cells of the device matrix that do not apply to a device and the tests that need Docker, which the
pipeline runs. On `main` the newest run (49092539356) took 45 minutes: `lint` 0.7, `test` 9.8, the four parts
of `e2e` between 3.0 and 13.0, so `ci-ok` after 13 minutes; the ARM64 run 11 minutes; the server rehearsal 44.8
minutes, which is what a release waits for.

**What holds.** One check, `ci-ok`, stands for the pipeline and fails when a job it needs failed, was cancelled
or was skipped when it should have run (`.github/workflows/ci.yml:278-285`); the release needs it, the rehearsal
and the ARM64 run (`ci.yml:272`). The device matrix is a contract: a capability without a test for a device it
applies to fails the matrix (`tests/devices/matrix.py:130-134`). The simulators are driven by the real client
libraries at the versions Home Assistant pins, and `make versions` holds those pins together. The end-to-end
scenarios are spread over three jobs by their measured times (`tests/e2e/shard.py`).

**F9.1 — A step of the end-to-end job passes when every test in it is skipped** (low, a fix).
*Evidence.* The tests skip themselves unless `CAVE_E2E` is `home` or `demo` (`tests/e2e/conftest.py:66-72`,
`tests/e2e/test_scenarios.py:74-77`, `tests/e2e/test_first_run.py:32-35`), and the workflow sets the variable per
step (`.github/workflows/e2e.yml:147`, `336`, `364`). With a wrong value nothing runs and the step is green:

```sh
CAVE_E2E=demos CAVE_E2E_SHARD=1/3 uv run pytest tests/e2e/test_scenarios.py -q -n 0 -p no:cacheprovider
```

ends with `10 skipped, 20 deselected` and exit status 0.
*Cost.* A slip in the workflow turns the end-to-end tests off without a red check.
*Recommendation.* In the pipeline a skip of these tests is a failure: a variable that the workflow sets and
the fixture reads, as the device matrix refuses a missing cell.

**F9.2 — The FRITZ! simulator's open points have not been closed from real hardware** (medium, a small work
package).
*Evidence.* Concept section 12 still lists as "Not confirmed without hardware" whether the FRITZ!Box reports a
new setpoint before the valve has it, what a neutral timetable looks like and what the box reports during its
own window detection (`docs/concept.md:1243`). The simulator assumes one delay for both and that a turn of the
dial is known at once (`sim/README.md:860-862`, `tests/devices/capabilities.py:138-139`). There is no recorder
for the FRITZ!Box as there is for Zigbee: "what a real box reports is noted by hand"
(`docs/hardware-acceptance.md:413-414`). The sources the simulators were written from are named for Home
Assistant 2026.11.3 and `aioshelly` 14.0.1 (`sim/README.md:785-789`); the pins are 2026.12.2 and 14.8.0
(`pyproject.toml:28`, `pyproject.toml:63`).
*Cost.* Every rule about the thermostats is tested against the simulator. Where the simulator guesses, the tests
confirm the guess, and work package 18 made FRITZ! thermostats a home's only ones.
*Recommendation.* A recorder for what the FRITZ!Box integration reports, as the Zigbee one; the three open
points answered on hardware and the simulator changed to match; the sources read again at each bump of Home
Assistant.
*Follow-up.* Outlined as work package 60.

**F9.3 — The server rehearsal failed on `main` on a commit that changed only documents, and nothing records
why** (medium, a fix, also area 6).
*Evidence.* Run 49092273696 (commit `d8c23af`) failed in the part "update-button": six checks, among them
"rolled back" and "Home Assistant is back, with release 6 no longer offered (5m04s)". The update's message in
that log: "could not be started: ... dependency mosquitto failed to start ... container cave-mosquitto-1 is
unhealthy. Rolling back." The runs before and after it passed.
*Cost.* Either the rehearsal is not repeatable, and then a red rehearsal stops meaning something, or the way
back does not end healthy in five minutes when the broker is slow, which would matter on a server.
*Recommendation.* Read the log while GitHub keeps it and fix the cause.
*Follow-up.* [#170](https://github.com/oxydonth/cave_system/issues/170).

**F9.4 — One image is pulled by a test and not through the retry** (low, a fix).
*Evidence.* `tests/sim/test_zigbee2mqtt_settings.py:97-105` starts the Zigbee2MQTT image of `compose.yaml` with
`docker run`. The job pulls the wmbusmeters image first through `.github/actions/retry.sh`, "so that no test
pulls it itself" (`.github/workflows/ci.yml:200-206`), and not this one.
*Cost.* A registry that is slow for a moment fails the job `test` at this test, without the retries every other
pull has.
*Recommendation.* The same step for this image.

**F9.5 — Nine test files are named after the review that asked for them, and four say "Not for merging"**
(low, a fix).
*Evidence.* `find tests -name '*review*'` lists nine files; `test_zz_review.py` (since renamed
`tests/ops/maintenance/test_update_restore_recovery.py`), its two successors and `tests/ops/maintenance/test_restore_repeats.py:1-2` open with "Not for merging". Those four hold 26
tests, which run in every pipeline.
*Cost.* A reader cannot tell from the name what a test protects.
*Recommendation.* Move each test to the file of what it tests when that file is next touched.

**F9.6 — The server rehearsal does not run for a path it uses** (low, a fix).
*Evidence.* Its path filter (`.github/workflows/server-rehearsal.yml:45-55`) does not have
`compose.bluetooth.yaml`, which the rehearsal checks (`tests/server/03-install.sh:150-152`).
*Cost.* A pull request that changes only that file is merged without the rehearsal having run. The run on
`main` would still catch it, after the merge and before the release.
*Recommendation.* Add the file to the filter.

**F9.7 — Coverage is measured and nothing reads it** (low, a fix).
*Evidence.* `make test` prints 93 % for the whole; no threshold is set (`pyproject.toml` and the `Makefile` name
none). `custom_components/cave_garage/kinds.py`, which decides what kind of entity the door's file names, has
79 %, with lines 57 to 59 and 120 to 125 not run.
*Cost.* A package can lose tests, or gain branches that no test runs, without any check changing.
*Recommendation.* A threshold per package, set to today's figure, and tests for those lines.

### 10. Dependencies

**Read:** `pyproject.toml`, `uv.lock`, `ops/cave_ops/versioncheck.py`, `.github/dependabot.yml`, the images of
the Compose files and `sim/Dockerfile`, and what Home Assistant 2026.12 says it will stop accepting from a
custom integration.

**What holds.** One Home Assistant version in three places, held together by a check; ten client libraries
pinned to what Home Assistant's own manifests ask for (`ops/cave_ops/versioncheck.py:44-57`); every image pinned
by tag and digest; the Actions pinned to commits. The `cave` command needs nothing but Python 3.11's standard
library, and its tests run on that version.

**F10.1 — Three versions are not held by anything** (low, a fix, also area 9).
*Evidence.* `make test-py311` lets `pytest` and `PyYAML` resolve anew at every run (`Makefile:70-76`). The
version of `uv` is written in four places (`.github/workflows/ci.yml:58`, `.github/workflows/e2e.yml:95` and
`234`, `.github/workflows/security-scan.yml:52`). `playwright` is pinned by hand (`pyproject.toml:82`) and is
neither in Dependabot's list (`.github/dependabot.yml:59-69`) nor part of `make versions`.
*Cost.* The Python 3.11 run can pass one day and fail the next on the same commit, when `pytest` or `PyYAML`
publish a version; a new `uv` has to be written in four places; `playwright` stays where it is until someone
remembers it.
*Recommendation.* Read the first from `uv.lock` as the line above it does for `pytest-xdist`; one place for the
second; a line in Dependabot's list for the third.

**F10.2 — The integrations return a boolean from `async_setup_entry`, which Home Assistant is phasing out**
(low, a fix).
*Evidence.* All five return `True` (for one, `custom_components/cave_costs/__init__.py:49-55`). Home Assistant
2026.12.2 reports this for its own integrations as an error and still ignores it for custom ones: "Only custom
integrations may still return a boolean" (`config_entries.py`, lines 350 to 367, of the installed `homeassistant` package).
*Cost.* Nothing today: Home Assistant ignores it for custom integrations. If a later version ends that
exception, the bump of Home Assistant stops all five from setting up until they are changed.
*Recommendation.* Return `None` and raise for a failure, at the next bump of Home Assistant.

### 11. Documents

**Read:** `README.md`, `CLAUDE.md`, the concept, the work packages, the thirteen guides in `docs/`, the
integrations' and the simulators' READMEs, the pull request template, and the document check
`tests/docs/test_documentation.py`.

**What holds.** The documents are checked: links, `cave` commands with their options and the repository's
paths in code font have to exist, in every Markdown file, with every push. Texts that a guide quotes from the
code are tied to it by tests that run the module, for the holiday mode for one
(`tests/docs/test_holiday_texts.py`).

**F11.1 — The two planning documents no longer say what state they describe, and every change rewrites them**
(medium, a work package).
*Evidence.* `docs/concept.md` has 481,215 bytes and `docs/work-packages.md` 413,019. Of the 40 commits up to the
one read, 31 changed at least one of them (`git log -40 --name-only`). The concept's head still reads "Proposed,
third revision after review. Becomes binding when this pull request is merged", dated 15 November 2026
(`docs/concept.md:5-6`). Sections 13 and 14 open with "until they are merged, nothing of this section exists"
(`docs/concept.md:1271`, `docs/concept.md:1359`), although the door and the cooling are built; section 17, which
is not built, opens with the same sentence (`docs/concept.md:1753`). The diagram and the layout of section 4 show
the first design (see "The system as built"). The keys of the `timing:` block are nowhere listed together
(F2.1).
*Cost.* A reader cannot tell a plan from a description. Two packages that run at the same time both rewrite
the same long lines, and every review has to read the document's change beside the code's.
*Recommendation.* A marker per section (planned, built in which package, changed by which), kept by the package
that changes it; the contracts as tables of their own that the script of area 2 can read; the history of
decisions moved out of the sections into one list.
*Follow-up.* Outlined as work package 61.

**F11.2 — The document check does not look at every path it says it does** (low, a fix).
*Evidence.* `README.md:109` says "every path of the repository written in code" must exist. The check knows a
list of roots (`tests/docs/test_documentation.py`, `REPOSITORY_ROOTS`), which has neither `security/` nor
`wmbusmeters/`, and it leaves the files `cave`, `SECURITY.md` and `LICENSE` alone.
*Cost.* A path under `security/` or `wmbusmeters/` that a guide names can be renamed without the check
noticing, and the README promises more than is checked.
*Recommendation.* Add the two roots, or say what is checked.

**F11.3 — Small disagreements between documents and code** (low, a fix).
*Evidence.* `README.md:97` lists four linters for `make lint` and not zizmor, and its table has no `make scan`.
`README.md:99` and the `Makefile`'s own help (`Makefile:58`) name three directories for mypy, where the run
includes `security` (`Makefile:16`), and the comment above says it "arrives in later work packages"
(`Makefile:11`). `docs/operations.md:266-267` says the new release's validator checks the applied
`heating.yaml`; it checks all four files. The pull request template names six contract sections
(`.github/PULL_REQUEST_TEMPLATE.md:11`), `CLAUDE.md` nine.
*Cost.* Each is a sentence a reader may act on: a contributor who follows the template looks at six sections
where nine are contracts.
*Recommendation.* One pull request for the four.

### 12. Trust boundaries and data flows

**Read:** concept section 10, the Compose files' mounts, ports and capabilities, where each token and password
is made, stored and used, and what each part accepts from which other. This is a map for work package 54. It is
not a test, and it does not say where a boundary fails.

```mermaid
flowchart LR
  subgraph net["Home network"]
    people["People: browser, phone app"]
    devices["Devices: FRITZ!Box, Shelly,<br/>air conditioner, Zigbee coordinator"]
    subgraph server["Server"]
      subgraph docker["Docker Compose"]
        ha["Home Assistant<br/>five integrations, the package"]
        mq["Mosquitto"]
        z2m["Zigbee2MQTT"]
        wm["wmbusmeters"]
      end
      ops["The cave command<br/>as root, from timers, and as the service user"]
      state[("State directory, .env,<br/>records in .cave")]
    end
  end
  gh["GitHub: the repository, its releases"]
  reg["Image registries"]
  met["Met.no"]
  alert["The alert address"]
  cloud["Midea's cloud"]

  people -- "login, port 8123" --> ha
  devices -- "local APIs, each with its own login" --> ha
  devices -- "Zigbee" --> z2m
  z2m -- "MQTT, password" --> mq
  wm -- "MQTT, password" --> mq
  mq -- "MQTT, password" --> ha
  ha -- "request.json, one directory" --> ops
  ops -- "release.json, read-only" --> ha
  ops -- "REST, the script token" --> ha
  ha -- "reads and writes" --> state
  ops -- "reads and writes" --> state
  ops -- "HTTPS, release tags on main" --> gh
  docker -- "images by digest" --> reg
  ha -- "rounded location" --> met
  ops -- "fixed words" --> alert
  devices -- "the unit's own module" --> cloud
```

| Boundary | What crosses it | Who trusts what | Where it is described |
|---|---|---|---|
| The internet to the server | Nothing inbound: no port is opened, remote access is the FRITZ!Box VPN | | Concept 10 |
| The server to GitHub | The checkout, over HTTPS, without a key | The server trusts a release tag whose commit is on `main`; `main` takes a change only through a pull request with `ci-ok` | Concept 10, `CLAUDE.md` |
| The server to the registries | The four images | The server trusts a digest written in `compose.yaml` | Concept 10, `make versions` |
| People to Home Assistant | A login over the home network or the VPN | Home Assistant trusts a logged-in user with every room and the door; only an administrator may press Install | Concept 10 |
| Devices to Home Assistant | States and events of thermostats, sensors, contacts, the relay, the air conditioner, the phones | The integrations trust a state for what it says, within a freshness each rule sets; the phones' presence decides "away" and, for the door, "at home" | Concept 5.4, 13.3, 14.3 |
| The broker | MQTT from Zigbee2MQTT, wmbusmeters and the simulators | Home Assistant trusts what is published on the topics it reads; the broker asks for a password and listens on localhost and the Compose network | Concept 10 |
| The radio | Telegrams of every allocator in range | Only the flat's own numbers are kept; the rest is discarded unread | Concept 10, 15.3 |
| Home Assistant's container to the host | The state directory, read-write; the code, read-only; `release.json`, read-only; the request directory, read-write | The host trusts a request only after taking it by a rename and checking it strictly, and runs nothing named in it | Concept 4.6, 10 |
| The `cave` command to Home Assistant | REST calls with the script token (`.cave/token`, mode 0600) | Home Assistant trusts the token as an administrator; the command trusts `/api/config` for "healthy" | Concept 4.5 |
| Root to the service user | Root's timers run the checkout's `cave`, which the service user can change; the service user is in the `docker` group | Root trusts the service user entirely | `docs/operations.md`, "What this means for security" |
| The configuration files | A person's edits | The integrations trust only the applied copy, which a validator accepted | Concept 4.5 |
| The archive | The state, with every token and key Home Assistant stores | The restore trusts the archive's content as state, not its paths or links | Concept 10, `docs/operations.md` |
| Outbound from the home | The rounded location to Met.no; fixed words to the alert address; the air conditioner's own connection to its maker | | Concept 10 |

Two findings of this area are recorded privately.

## What proved right and should stay

These are decisions the next packages should not undo. Each was read in the code.

- **Rules as pure functions with the time as an argument.** The heating's decision is one table
  (`custom_components/cave_heating/logic.py:567-615`); the door, the cooling and the costs have the same split.
  It is why rules about time, absence and failure have fast and exact tests.
- **One idempotent evaluation and one timer** in the heating (`custom_components/cave_heating/runtime.py:1761-1788`,
  `3117-3129`): whatever happened, the same function brings everything up to date.
- **Fail warm, and one room cannot stop another** (`logic.py:97-100`, `runtime.py:1836-1843`).
- **The edited file, the applied copy and the validator of the release that will read it.** The integrations
  never read what a person is editing, and an update asks the new release whether it can read the files before
  anything stops.
- **One definition of the state** (`ops/cave_ops/commands/_server.py:242-262`), used by the snapshot, the backup
  and the restore.
- **The update writes down each step before it takes it**, and takes a request from Home Assistant by one rename,
  checks it strictly and runs nothing named in it.
- **The watch can only add alerts.** It takes no lock and changes nothing.
- **One table of the variables** makes `.env` and `.env.example` (`ops/cave_ops/envfile.py`).
- **The door refuses when it does not know** (`custom_components/cave_garage/logic.py:587-594`), keeps nothing
  for later, and stores its problem with a direct write.
- **The costs never change a number they were given.** A correction is a new entry of the ledger, and an
  unknown link in a chain of readings stays unknown and is not estimated.
- **The integrations do not import each other.** They meet at entities and applied files, which is what the
  contract sections describe.
- **The package runs in a real template engine in its tests, and those tests fail on any logged error**
  (`tests/packages/conftest.py:48-60`).
- **The device matrix as a contract, and simulators driven by the real client libraries** at Home Assistant's
  pinned versions.
- **One gate.** `ci-ok` is the only check anyone has to look at (`.github/workflows/ci.yml:278-285`).
- **The documents are checked**, and `make versions` holds every pin that belongs together.
- **Three copies of one module that are meant to be the same are held the same by a test**
  (`tests/cave_heating/test_hiding.py`): where code is repeated on purpose, this is how.

## The findings in one table

| Finding | Areas | Severity | Size | Follow-up |
|---|---|---|---|---|
| F5.1 "Healthy" does not see an integration whose set-up failed | 5, 2, 6 | high | a fix | [#165](https://github.com/oxydonth/cave_system/issues/165) |
| F1.1 The heating's features have no interface | 1, 3, 5 | medium | a work package | outline WP57 |
| F1.2 An optional integration is written out in each command | 1, 6 | medium | a work package | outline WP58 |
| F3.1 A stored file the code cannot read: a different rule in each part | 3, 5 | medium | a fix | [#166](https://github.com/oxydonth/cave_system/issues/166) |
| F3.5 A backup can fail or degrade without anyone being told | 3, 5, 6 | medium | a fix | [#167](https://github.com/oxydonth/cave_system/issues/167) |
| F3.6 A finished restore has no way back and checks nothing first | 3, 6 | medium | a fix | [#167](https://github.com/oxydonth/cave_system/issues/167) |
| F4.1 The heating and the cooling believe a stored moment after a restart | 4 | medium | a fix per integration | [#169](https://github.com/oxydonth/cave_system/issues/169) |
| F5.2 Shared paths of the heating's controller without a guard | 5, 1 | medium | a fix | [#166](https://github.com/oxydonth/cave_system/issues/166) |
| F6.1 The update's pre-check writes to the live state | 6, 3, 10 | medium | a fix | [#168](https://github.com/oxydonth/cave_system/issues/168) |
| F6.2 What the provisioning installs does not follow the release | 6, 11 | medium | a small work package | outline WP59 |
| F9.2 The FRITZ! simulator's open points are not closed from hardware | 9 | medium | a small work package | outline WP60 |
| F9.3 The server rehearsal failed on `main` and nothing records why | 9, 6 | medium | a fix | [#170](https://github.com/oxydonth/cave_system/issues/170) |
| F11.1 The planning documents' state and size | 11 | medium | a work package | outline WP61 |
| F1.3 The schema modules' scaffolding has drifted | 1 | low | a fix | when next touched |
| F1.4 The costs' own list of the heating's reasons | 1 | low | a fix | when next touched |
| F1.5 A corrected reading keeps the old source | 1 | low | a fix | when next touched |
| F2.1 Fourteen keys named outside the contract sections | 2, 7 | low | a fix | with WP61 |
| F2.2 Shared names that no contract section holds | 2 | low | a fix | with WP61 |
| F2.3 Two statements of 4.5 are not what the code does | 2, 11 | low | a fix | when next touched |
| F3.2 The heating's state is written after every evaluation | 3 | low | a fix | when next touched |
| F3.3 Records read without a check of their shape | 3 | low | a fix | when next touched |
| F3.4 An unreadable snapshot manifest stops the way back | 3, 6 | low | a fix | when next touched |
| F3.7 `compose.override.yaml` is in no backup | 3, 7 | low | a fix | [#167](https://github.com/oxydonth/cave_system/issues/167) |
| F4.2 The insights count a gap as known time | 4 | low | a fix | [#169](https://github.com/oxydonth/cave_system/issues/169) |
| F4.3 The release check's time limit can be swallowed | 4, 6 | low | a fix | when next touched |
| F5.3 Any error of a thermostat's command counts as a refusal | 5 | low | a fix | when next touched |
| F5.4 The holiday mode acts on the calendar as last read | 5 | low | a fix | when next touched; whether an old reading stops counting is the owner's decision |
| F5.5 The cooling's reader of `heating.yaml` skips what it does not understand | 5, 2 | low | a fix | when next touched |
| F5.6 Two notifications are lost when the sending fails | 5 | low | a fix | when next touched |
| F6.3 An update started by hand dies with its SSH session | 6 | low | a fix | when next touched |
| F6.4 `up` takes no lock and does not read the update's record | 6 | low | a fix | when next touched |
| F6.5 `apply` says "Nothing was changed." after a change | 6 | low | a fix | when next touched |
| F7.1 No rule says when `version` changes | 7 | low | a fix | with WP61 |
| F7.2 A value of `.env` is checked only where it is used | 7 | low | a fix | when next touched |
| F7.3 The generator does not check the version of `costs.yaml` | 7 | low | a fix | when next touched |
| F8.1 A room with the id `garage` never raises "Heating problem" | 8, 2 | low | a fix | when next touched |
| F8.2 Names typed again in the generator and the package | 8, 2 | low | a fix | with the script as a check |
| F8.3 The four newest features are not in the demo home | 8, 9 | low | a fix | when next touched |
| F9.1 An end-to-end step passes when every test is skipped | 9 | low | a fix | when next touched |
| F9.4 One image is pulled by a test | 9 | low | a fix | when next touched |
| F9.5 Tests named after reviews, four "Not for merging" | 9 | low | a fix | when next touched |
| F9.6 The rehearsal does not run for a path it uses | 9 | low | a fix | when next touched |
| F9.7 Coverage is measured and nothing reads it | 9 | low | a fix | when next touched |
| F10.1 Three versions are not held by anything | 10, 9 | low | a fix | when next touched |
| F10.2 A boolean from `async_setup_entry` | 10 | low | a fix | at the next bump of Home Assistant |
| F11.2 The document check skips two roots | 11 | low | a fix | when next touched |
| F11.3 Small disagreements between documents and code | 11 | low | a fix | when next touched |

## Appendix A: the set-up probe

It starts `cave_heating` three times in Home Assistant's test harness, each time on a state directory of its
own, and prints the entry's state, whether the room exists, and whether Home Assistant lists the integration
among its components, which is what the health check asks. Save it outside the repository and run it from the
repository's root with `uv run python <file>`.

```python
"""What Home Assistant reports when cave_heating's set-up fails. Run from the repository root."""

import asyncio
import json
import logging
import sys
import tempfile
from pathlib import Path

sys.path[:0] = ["."]
import custom_components.cave_heating  # noqa: E402,F401
from homeassistant import loader  # noqa: E402
from homeassistant.helpers import frame  # noqa: E402
from homeassistant.setup import async_setup_component  # noqa: E402
from pytest_homeassistant.common import async_test_home_assistant  # noqa: E402

HEATING = """\
version: 1
insights: {}
rooms:
  - id: attic
    name: Attic
    trvs:
      - entity: climate.a
"""
YEAR_1 = "0001-01-01T00:00:00+00:00"
CASES = {
    "no state file": None,
    "a state file of version 2": {"version": 2, "data": {}},
    "a stored day of year 1": {
        "version": 1,
        "data": {"insights": {"day_start": YEAR_1, "at": YEAR_1, "summarised": None, "tracks": {}}},
    },
}


async def run(case: str, stored: dict | None) -> None:
    with tempfile.TemporaryDirectory() as config:
        applied = Path(config, "cave", ".applied")
        applied.mkdir(parents=True)
        (applied / "heating.yaml").write_text(HEATING, encoding="utf-8")
        if stored is not None:
            file = {"minor_version": 1, "key": "cave_heating.state", **stored}
            Path(config, ".storage").mkdir()
            Path(config, ".storage", "cave_heating.state").write_text(json.dumps(file))
        async with async_test_home_assistant(config_dir=config) as hass:
            frame.async_setup(hass)
            hass.data.pop(loader.DATA_CUSTOM_COMPONENTS, None)
            await async_setup_component(hass, "cave_heating", {"cave_heating": None})
            await hass.async_block_till_done()
            entry = hass.config_entries.async_entries("cave_heating")[0]
            room = "exists" if hass.states.get("climate.cave_attic") else "is missing"
            listed = "cave_heating" in hass.config.components
            print(f"{case}: entry {entry.state.value}; the room {room}; in components: {listed}")
            await hass.async_stop(force=True)


logging.disable(logging.CRITICAL)
for name, state in CASES.items():
    asyncio.run(run(name, state))
```
