# WP78 — Less history, and backups that always fit

**State:** built; planned on 22 December 2026 and revised the same day after two reviews; step 1 and step 2 built and merged on 23 December 2026 (#262). Two pull requests, built at the same time by two builders: step 1 the recorder, step 2 the backups. Each block below is complete in itself, and the two share no code.

**Depends on:** 73, 75

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium; for step 2 with a read of every way in which an archive can be deleted. **Why this level:** A writing rule for three entities of a contract section that must not make the control or a message less exact, what the recorder leaves out in every home, and code that deletes backups: a full place must never cost the only good one

**Decided by the owner on 22 December 2026:** 30 days of exact history are enough, with consolidated data from day 30 to day 90; an archive of about 240 MB is fine; no new entity for the target, `climate.cave_<room>` is kept for 90 days instead.

**Open questions for the owner:** none.

**Files both steps touch.** Each changes its own lines only, and whichever merges second rebases:

| File | Step 1 | Step 2 |
|---|---|---|
| `docs/concept.md` | 5.2 (V1: how often the three entities are written), 11 (what is recorded and for how long) | 4.2 (the variables, `.cave/backup.json`), 4.4 (`backup`, `status`, `watch`), 4.5 (the watch's alert), 11 (the backups) |
| `docs/operations.md` | what the database holds and for how long | the section on backups, the message rows |
| `docs/dashboard-and-notifications.md` | the two places that name 90 days, the History page | nothing |
| `docs/install.md`, `ops/README.md`, `.env.example`, `init`, `status` | nothing | the variables, the record and the free space |
| This file | step 1's state | step 2's state |

## Step 1: what the recorder keeps

**Waits for:** nothing. Work package 73 changes `custom_components/cave_heating/runtime.py` too; whichever merges second rebases.

**Goal.** Home Assistant's database records what somebody reads later and not every flicker of a sensor: numbers exactly for 30 days, what changes rarely for 90, the hourly figures for good.

**Background.** In one home about 235,000 state rows a day made the nightly archive grow from 17 to 143 MB in two weeks. The largest writers are `climate.cave_<room>` and `sensor.cave_<room>_mould_risk`, which write a row for every advertisement of a Bluetooth thermometer (5,000 to 8,000 a day each), then those thermometers' own sensors, the router's throughput, and one `device_tracker` per device in the Wi-Fi.

The recorder at the pinned version (2026.12.2), read in its source; the builder checks it again:

- Every `state_changed` event of a recorded entity is a row, also when only an attribute of `_unrecorded_attributes` changed. Only an entity that is written less often, or not recorded, saves rows.
- An excluded entity has no history, no logbook line and no long-term statistics.
- The nightly purge (04:12) deletes states, events and five-minute statistics older than `purge_keep_days`, never hourly statistics, and does not apply the filter to rows written before it.
- `recorder.purge_entities` deletes the states of the given entities, domains and patterns that are older than its `keep_days`, on the recorder's own thread. It leaves statistics alone, knows no "all except", and refuses a call that names nothing.
- The file shrinks only at the repack, which the recorder makes after the purge of the second Sunday of each month.

**Measured** with a synthetic day through the real recorder (an invented home with 13 rooms, 6 Bluetooth thermometers, 20 router trackers and 183 other entities, five-minute statistics; gzip level 9): V1 and V3 bring 272,000 rows, 65.9 MB and 18.6 MB compressed a day down to 75,000, 14.6 and 5.3. With V5 the compressed database settles at about 240 MB.

**Deliverables**

- **V1 and V2** in `cave_heating`, in one place that all three entities use.
- **V3 and V4** in `homeassistant/configuration.yaml`, each setting with its reason beside it, and **V5 and V6** as a package `cave_history.yaml` in `homeassistant/packages/`.
- **The synthetic day** as a test of the pipeline, with the settings read from `configuration.yaml` and the real entities' writing rule.
- **The documents** of the table above. The guide says:
  - how to look up day 60: open History, choose the last 90 days and the room's `climate.cave_<room>`, reason and window. They show to the minute when the target changed, why, when the room called for heat and when a window was open;
  - what is lost: after 30 days the exact course of every measured number, after 90 every state and the logbook. The hourly mean, lowest and highest value of every sensor with a state class stay for ever;
  - that a sensor whose value does not change for 30 days (a full battery, a cooling counter in winter) has an empty graph until its next change or a restart, while its hourly statistics go on;
  - that Developer tools › Statistics lists the sensors of V3 as no longer recorded, which is meant.

**Rules**

- **V1 Numbers alone wait.** `climate.cave_<room>`, `sensor.cave_<room>_temperature` and `sensor.cave_<room>_mould_risk` are written at once when anything but a measured number changes (the mode, the target, the preset, the action, the reason, an end time, the level, `high_since`, `protection`, the availability, or a number that appears or disappears), or when the temperature moved by 0.2 °C or the humidity by 2 % since the last write. Otherwise a changed number is written when 5 minutes have passed since the last write.
  - Compared are whole tenths, not floats (21.3 − 21.1 is less than 0.2 in floats).
  - A held value is written by a timer and not by the next reading, so the last value of a quiet room is always shown.
  - The three show one stored snapshot of the room, as `sensor.cave_<room>_preheat` does since work package 38, because Home Assistant can write an entity by itself.
  - The mould sensor of a watched room (`WatchedMouldRiskSensor`), which has neither of the other two, follows the same rule alone.
- **V2 Nothing that decides reads a held value.** The control, the pre-heat, the insights, the window guess, the mould guard and the airing reminder keep working on the runtime's own readings. Two outside readers see held values, which is accepted: the dashboard, and "High humidity" of the notification package, which can come and go up to 5 minutes later.
- **V3 What is not recorded,** by patterns that are right for any home, in English and in German, because Home Assistant makes an entity's ID from the name in the home's language:
  - the domain `device_tracker`;
  - radio quality: `sensor.*_signal_strength`, `sensor.*_signalstarke`, `sensor.*_rssi`, `sensor.*_linkquality`, `sensor.*_bluetooth_signal`, `sensor.*_wi_fi_signal`, `sensor.*_wlan_signal`;
  - the router's throughput: `sensor.*_throughput` and `sensor.*_durchsatz*`;
  - of the mould sensor the attributes `dew_point`, `surface_humidity`, `surface_temperature`, `temperature`, `humidity` and `outdoor` (`_unrecorded_attributes`).
- **V4 What stays recorded:** `person` entities and `binary_sensor.cave_home_occupied`, the rooms' own sensors for temperature and humidity, `sensor.cave_<room>_temperature`, the outdoor temperature, the climate entities, `sensor.cave_<room>_reason` and `_link_losses`, the mould sensor's level, `high_since` and `protection`, the insights, the thermostats, the contacts, the energy counters (the costs read the cooling's hourly statistics, K8), the plugs' power, the laundry, the lamps and the garage door.
- **V5 Numbers 30 days, the rest 90.** `purge_keep_days` stays at 90. An automation of the package calls `recorder.purge_entities` every night at 04:05, before Home Assistant's own purge, with `keep_days: 30` for every sensor with a `state_class` (found by a template, so a thermometer bought later is among them) and the mould sensors. `climate.cave_<room>` is not among them. A night missed is made up the next; if the automation never runs, everything stays for 90 days, so less is lost and the database is larger.
- **V6 The existing database** needs no migration. The automation's second call removes, with `keep_days: 0`, the old rows of what V3 leaves out; a test holds its list equal to the filter's. The rest ages out by itself, so the database is above its later size for up to 90 days (at most about 260 MB compressed after up to a month of the old kind). The guide gives the call that thins `climate.cave_*` at once, and what it costs. After a downgrade the older release reads the same database and keeps everything for 90 days again.

**Not part of it:** a shorter time for the thermometers' raw readings (one number in the package), excluding the owner's own entities by name, thinning the hourly statistics.

**Acceptance**

- The synthetic day: at most 80,000 rows, and the compressed database grows by at most 6 MB from one day to the next, of which at most 1.8 MB stay after the thinning. The database is measured once; that the limit breaks with today's settings, without V1 and without each group of V3 is counted in rows through the listener. The pull request states the size after 90 days from the same day repeated (at most 260 MB) and the peak of a database that starts with three weeks of the old kind.
- The writing rule, with simulated time: a flicker of 0.1 °C and 0.5 % every 10 seconds gives at most one row in 5 minutes per entity; 0.2 °C (from 21.1 to 21.3 as well), 2 %, a new target, reason, level or availability is written at once; the last held value is written after 5 minutes without a further reading; the three entities agree at every moment, also when Home Assistant writes one by itself; a watched room's mould sensor obeys the rule alone.
- "High humidity" begins and ends at most 5 minutes later than before; the existing tests of everything V2 names pass unchanged.
- The filter, through Home Assistant's own listener as `tests/packages/test_recorder.py` does it: every entity of V4 is written and none of V3, with English and with German IDs. Every entity in a `history-graph` or statistics card of the golden dashboards is recorded.
- The thinning against a real recorder with rows of 100 days: afterwards no number and no mould state is older than 30 days; every reason, window, mode, lamp and state of `climate.cave_<room>` of 89 days is there; hourly statistics are untouched; a sensor with a state class that was added since is thinned too. A second run changes nothing.
- A database of the release before is opened unchanged; the first night removes the excluded rows and keeps their hourly statistics; the release before opens the database after it.
- `make check`, the pipeline, the server rehearsal and the ARM64 run are green.

**The owner's checklist:** a room's last 90 days in History after two months, with the target and the reasons still there.

**Paths:**
- **Own:** the package `cave_history.yaml`, and the synthetic day under `tests/packages/`.
- **Shared:** `entity.py`, `climate.py`, `sensor.py` and `runtime.py` in `custom_components/cave_heating/`, with their tests; `homeassistant/configuration.yaml` (81: its component's line); `tests/packages/test_recorder.py`; the documents of the table above (79 to 81 as well).

## Step 2: backups that always fit

**Waits for:** the second step of work package 73 (branch `wp/73-cave-messages`: the messages of `cave backup` are keys there).

**Goal.** The archives are rolling: old ones go by a rule, a place never runs full because of them, and the only good one is never deleted.

**Background.** `cave backup` keeps the newest `CAVE_BACKUP_KEEP` archives by count at `CAVE_BACKUP_DIR` and at `CAVE_BACKUP_COPY_TO`, and looks at no free space. One archive grew from 17 to 143 MB in two weeks; with step 1 it settles at about 240 MB. The outside copies' retention, `kept()` in `ops/cave_ops/offsite.py` (work package 75), is used here.

**Deliverables**

- **The rolling backups** (V7 to V11) in `ops/cave_ops/`.
- **Two variables in `.env`:** `CAVE_BACKUP_KEEP_WEEKS` (default 4) and `CAVE_BACKUP_KEEP_MONTHS` (default 3), from 0. `CAVE_BACKUP_KEEP` stays, default 14, and counts days from now on, not archives.
- **The documents** of the table above. The guide says:
  - that two homes must not share one directory for their copies, since the archives' names are alike;
  - how to find and remove copies that were written into the empty mount point of a stick that was not there: mounting the stick hides them, and they still take the server's room;
  - that an older release keeps 14 archives by count, so its first backup after a downgrade deletes the weekly and monthly ones.
- **The release note:** `CAVE_BACKUP_KEEP` counts days; a home that set 2 to save room keeps at least the last week's archives from now on, and about 12 with the defaults for weeks and months.

**Rules**

- **V7 The archive holds a compact copy.** Each SQLite database is copied with `VACUUM INTO` from the read-only connection instead of the online backup: also one consistent moment without stopping anything, but without the free pages. The check after it stays. A database that cannot be copied so is copied as today; a full disk is no such case but V10, never "archived as it is".
- **V8 What is kept,** at each of the two places for itself: the newest archive of each of the last `CAVE_BACKUP_KEEP` days that have one, of each of the last `CAVE_BACKUP_KEEP_WEEKS` ISO weeks (with the ISO year) and of each of the last `CAVE_BACKUP_KEEP_MONTHS` calendar months, in UTC, by the time in the name. It is `kept()`, moved to a module both use and given the weeks (0 for the copies outside the home, whose rule does not change), with its care for names dated ahead and for a jump of more than 45 days. Only names of the command's own form are touched.
  - **Kept in any case:** the archive just written; every archive whose file was written within the last 7 days, so that a fetched old one is there when it is to be restored; and the newest archive whose manifest lists no `unreadable_databases`, since a damaged database that lies in the state is in every later archive. The record of V11 names that one; without a record the archives are read for it, newest first. Otherwise an archive with an unreadable database counts as any other.
  - **Nothing is deleted before the new archive is whole:** `manifest.json` and `env` are there and the compression reads to its end. It is read through under its `.partial` name and renamed only then; otherwise it is removed, nothing else is deleted, and the alert says so.
  - **The copy is checked for itself:** after its `fsync` the command drops the file from the page cache (`posix_fadvise`, `DONTNEED`), reads it back and compares its checksum with the source's before the rename.
- **V9 Room is made before writing,** at each place for itself:
  - **First the leftovers** of a killed backup, `.cave-backup-*.partial` and `.cave-backup-spool-*`, are removed, under the lock and before anything is measured.
  - **What is needed.** At `CAVE_BACKUP_DIR` an upper bound: the newest archive's size and a quarter, the bytes the state has grown since it (never less than 0), the largest database (the spool) and 256 MB. The state's size at that archive comes from the record, else from the archive's unpacked size. For the copy: the new archive's real size and 256 MB.
  - **The sum comes first.** If less is free, the command adds up what it may delete. If that and the free space are not enough, it deletes nothing and V10 applies. Otherwise it deletes one at a time until it fits: first what V8 does not keep, then what V8 keeps, the oldest first, then those written within the last 7 days, and those dated ahead last.
  - **Never for room:** the three newest archives not dated ahead (fewer where V8 keeps fewer), and the newest without unreadable databases. Nothing is deleted before one of the three was read through and found whole; if none is, the alert says so.
  - **It is said.** When something that V8 would keep was deleted, the nightly notification and `cave status` say how many archives are left at that place and that room was the reason; the notification names an archive written within the last 7 days that had to go.
- **V10 When it does not fit,** or the disk fills up while writing, no archive and no partial file is left at that place, and what is there stays. The alert says so in fixed words and names the place by its role, "the backup directory" or "the second place", never its path; how much is needed and free is only in the notification and in `cave status`. The other place is served all the same, as far as there is an archive to copy.
- **V11 What is watched.**
  - **A record.** `cave backup` writes `CAVE_DATA/.cave/backup.json` (one more name in `NOT_STATE`, readable by the service user): the size of the state and of its largest database, and per place the number of archives, whether room was the reason, and the newest archive without unreadable databases. `cave status` and `cave watch` read it, so nothing measures the state every five minutes.
  - **The server's own disk.** `cave status` shows the free space of `CAVE_DATA` and of both places, and the newest archive's size. `cave watch` alerts once when the disk of `CAVE_DATA` or of `CAVE_BACKUP_DIR` has had less free than twice the state's size and 1 GB for an hour without a break, and once more when a quarter more than that is free. Without a record it judges nothing.
  - **A stick that is not there.** `CAVE_BACKUP_COPY_TO` on the same file system as `CAVE_DATA` or `CAVE_BACKUP_DIR` (its device number) is most likely an empty mount point. The copy is made as today, but the nightly notification and `cave status` say that it is on the server's own disk and protects against nothing there.

**Not part of it:** `restore` reading its archive before it takes the lock, a narrow window that exists today.

**Acceptance**

- The retention over 400 simulated nights, with nights missing, two archives in one night, a change of the ISO year, a clock that is a year ahead for one night and one set back by six hours, and all weeks and months at 0: exactly the files of V8. An archive a year old that was fetched yesterday stays for a week. `cave offsite` keeps exactly what it kept before.
- 60 nights with a damaged `home-assistant_v2.db.corrupt.*` in the state: the number of archives stays bounded, and the last one from before the damage is still there, also at a place that is too small and without a record.
- A place that is too small: the archives go oldest first, never below three, and the notification names the number left and a fetched archive that went. **With 16 archives and a foreign file so large that deleting would not help, all 16 are still there** and there is one alert. The foreign file is never touched.
- A disk that fills up while writing leaves no partial file and every archive that was there after V9, and alerts once. A state that has grown fivefold since the last archive ends in an archive the same night, with a record and without.
- A new archive that is damaged on the disk is never renamed, deletes nothing and alerts, and the same for the copy alone. A damaged newest archive and one without `env` do not count as whole. A left-over `.partial` and a left-over spool directory are gone before the free space is measured, a test for each.
- A full second place costs the server's own archive nothing, and a full backup directory costs the second place nothing.
- The alert's text contains no path, no size and no room. The low-space alert comes after an hour and not after a dip of 50 minutes. A second place on the server's own disk is named.
- An archive of a database that lost two fifths of its rows is smaller than with the online backup. An archive with the compact copy is restored by this release and by the one before.
- An `.env` of the release before, with `CAVE_BACKUP_KEEP=14` and without the new variables, works, and the new `.env` works under the release before.
- `make check`, the pipeline, the server rehearsal and the ARM64 run are green.

**The owner's checklist:** `cave status` the morning after (the free space of each place); the archive's size after a month.

**Paths:**
- **Own:** the retention's module in `ops/cave_ops/` with its tests.
- **Shared:** in `ops/cave_ops/` `offsite.py`, `alert.py` (the watch's memory), the message table `texts.py`, `commands/_archives.py`, `commands/_server.py` and the commands `backup`, `watch` and `offsite`; `status`, `init` and the message table also with 81; `.env.example`; `tests/server/`; the documents of the table above (79 to 81 as well).
