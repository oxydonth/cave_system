# cave_update

The update of cave_system in Home Assistant: an entry under Settings › Updates that shows the
installed release against the one an update would install, a check for a new release now, and,
for administrators, an Install button that starts the update `cave update` does, with its checks,
snapshot, rollback and notification. [Concept section 4.6](../../docs/concept.md#46-updates-from-home-assistant)
says why and how; this is the reference for what Home Assistant shows and does.

Home Assistant runs nothing on the server and reaches no new address on the internet. The server
writes what is available into a file that the integration reads; Install and the check leave a
request in a directory that a systemd path unit on the server watches. Everything else happens
on the server, under the same lock as the nightly update.

`configuration.yaml` holds an empty `cave_update:`; the integration creates its config entry
itself. It is not part of "Healthy": the home works without it, and the nightly update and
`sudo ./cave update` do not need it.

## The dashboards' placeholders

At its setup the integration also writes `dashboards/floor_plan.yaml`, `dashboards/wall.yaml`,
`dashboards/neon.yaml`, `dashboards/month.yaml` and `dashboards/extras.yaml` in the configuration directory, each where nothing is there: a placeholder, so that the dashboard
never leads to a missing file. It is needed after an update from a release without such a file
([the guide](../../docs/dashboard-and-notifications.md#the-plan-in-the-sidebar)). A file that is
there is never touched. A failure to write one is ignored and leaves no half-written file.

## The two directories

`compose.yaml` mounts two directories below `CAVE_DATA/.cave/update/` into the container:

| In the container | Mounted | Holds |
|---|---|---|
| `/cave/update/status/` | read-only | `release.json`, which the server writes in every update run and every release check; `last-request.json`, what became of the last request |
| `/cave/update/request/` | read-write | `request.json`, which this integration writes and the server takes by renaming it away |

The files are read every 30 seconds, and every 5 seconds while a run, an install or a check is
under way, on the integration's own timer. Home Assistant does not poll the entities.

## The entities

Both belong to one device, "cave_system". Their names are in English and German; they show no
picture.

### `update.cave_system`

| Attribute | From |
|---|---|
| installed version | `installed` in the release file |
| latest version | `latest`: what `cave update` would install now; the installed release when there is nothing newer |
| in progress | `true` while a run is under way (`run` in the release file), an install the server accepted has not ended, or Install waits for the server to take its request; `false`, never `null`, otherwise. A check is not progress |
| update percentage | a rough guide: how far the run says it is (`run.progress`), moved on with the time its step usually takes, at most 99. When the run does not say it, by stage: waiting for the lock 0, `checking` 10, `preparing` 30, `switching` 60, `starting` 80, `rolling-back` 90 |
| `stage` | the stage of the run; `waiting` for an install that waits; `checking` while a check is under way |
| release summary | at most 255 characters, see below |
| release notes | the subjects of the commits between the installed and the latest release, newest first, each after the release that brought it, from the release file, as plain text (cleaned, each at most 120 characters, the last one "…" when something is missing, every sign escaped: `shown.py`, concept section 6), under a first line that names the latest and the installed release and the sentence on what installing restarts (below); administrators only |
| release URL | the release's page on GitHub, from the release file; none when the server's origin is not GitHub |
| automatic update | whether the nightly update installs (`CAVE_AUTO_UPDATE`). While it does, Home Assistant offers no Skip |

The entity is unavailable while the release file cannot be read, is not one JSON object of
format 1, or lacks a key. A release file that does not exist is not such an error: it means
that the server's units for the button were never installed (below).

The release summary says, in this order and as far as 255 characters go (the last ones are kept
first):

- `Automatic updates at night.` or `Manual updates only.`;
- while a release is offered and no run is under way, what installing it restarts, from the
  release file's `restarts` (work package 47): `Installing restarts Home Assistant for about a
  minute; this page reconnects by itself.`, `Installing should restart only mosquitto; Home
  Assistant should keep running.`, `Installing should not restart Home Assistant: the release changes nothing it
  runs.`, or, when the server could not tell (`null`, or a file without the key), `Installing
  may restart Home Assistant for about a minute; this page then reconnects by itself.` The
  install dialog shows the notes rather than the summary, so the notes say it too, right
  after their first line. The server works it out before it pulls anything; the install itself also compares
  the images and the running containers, so it may restart more than this says, never less;
- `Failed and skipped: v….` for releases newer than the installed one that failed before;
- what became of the last request while it is less than a day old, for example
  `Checked at 14:02: no newer release.`, `Checked at 14:02: v2026.12.03.2 is available.`,
  `Install of v2026.12.03.2 waits for a backup.`, `Installed v2026.12.03.2 at 14:10.`,
  `Install of v2026.12.03.2 at 14:10 failed and was rolled back.`,
  `Install at 14:02 refused: …` with the server's reason, or
  `Install at 14:02: the server did not take the request.`;
- `An update stopped reporting: see cave status on the server.` for a run that has not changed
  for five hours;
- `The server last wrote this on ….` when the release file is more than a day old;
- `Install button not set up: run sudo /opt/cave/scripts/provision-host.sh on the server (…).`,
  or under `no-systemd` (the demo, a development checkout)
  `Install and check need the server's systemd units, which this machine lacks.`

### `button.cave_system_check_for_updates`

Asks the server for a check now, for a dashboard and the phone app.

## Who may press what

| Action | Who |
|---|---|
| Install, Skip, the full release notes | administrators and automations; Home Assistant itself refuses everyone else |
| Check for updates (Settings › Updates › ⋮, which calls `homeassistant.update_entity` on every update entity) and the button | every user who may control entities, the non-administrator included |
| The entity's state and attributes | every user |

## What happens then

**Check for updates**, from Home Assistant's menu or the button:

- refused at once, writing nothing, while the button is not set up on the server, or while a
  request waits for the server to take it, or less than a minute after the end of the last check
  (or after this integration's own last check request, if that has not ended). The button says
  so; Home Assistant's own "Check for updates" says nothing and logs it at debug level, because
  it never fails;
- skipped, silently, while an update runs: its end writes the release file anyway;
- otherwise writes a request of kind `check` and shows the stage `checking` until the server
  answers; then the entry shows the newer release, or "no newer release" in its summary. A
  request the server has not taken after 60 seconds is withdrawn.

**Install**, for the release the entry shows:

- refused while a run is under way or a request waits, and when nothing is newer (Home Assistant
  itself);
- refused at once, without writing a request, while the release file is missing or says that
  the button is not set up, with the command that sets it up;
- otherwise writes the request and waits up to 60 seconds until the server names it in the last
  request, and up to 150 seconds more while the server runs a check, which it finishes before it
  takes the next request. Accepted: the action returns, and the entry shows the progress from then on, the
  server's notification at the end. Refused: the action fails with the server's reason. Not
  taken: the request is withdrawn, so that nothing will be installed, and the action fails
  naming the path unit `cave-update-request.path` and
  `sudo /opt/cave/scripts/provision-host.sh`, which installs it. If the server took the request
  in the very moment of the withdrawal, the action waits once more for its answer.

During the update's switch Home Assistant is stopped if the release changes what it runs; the
new release, once started, reads the release file and shows the stage `starting`. If the release
changes nothing Home Assistant runs, it keeps running and shows the stages `switching` and
`starting` as they come. After a rollback the previous release shows the
stage `rolling-back`, then the failed release in the summary and no longer as the latest.
A request the server's run did not finish, because it was killed or the power failed, ends
`interrupted` when the server's recovery runs; the summary says so, and Install is possible again.

At every start the integration removes a `request.json` older than 10 minutes, which the server
would refuse anyway, so that a request left behind by a restart never blocks Install.

When the server finds, once Install was pressed, that a newer release has appeared since the entry
showed one (it checks every 15 minutes, so this is rare), it installs nothing and the entry offers
the newer one. A press for that one works at once: an install that changed nothing does not count
for the server's 5 minutes between installs.

**The release notes in the dialog.** Home Assistant's update dialog asks for the notes once, when
it opens, and keeps them while the entry changes under it (frontend 20261125.7 of Home Assistant 2026.12.4, as 20261028.8,
`more-info-update.ts`, `firstUpdated`). So the notes start with a line that names the release they
belong to and the installed one, read from the same release file as the notes:
`What v2026.12.10.1 brings, since the installed v2026.12.07.5, newest first:`. When the version at
the top of the dialog is another, the notes are an earlier offer's: close the dialog and open it
again.

## The button not set up

The server says in the release file whether it can take a request: `ready`, or `missing`,
`disabled`, `failed`, `outdated` or `directories` with the units or directories concerned, or
`no-systemd`. For each of these but `ready` and `no-systemd`, and for a release file that does
not exist, the summary names the command, a repair issue under Settings › Repairs names it too,
and Install and the check are refused at once. Run on the server:

```sh
sudo /opt/cave/scripts/provision-host.sh
```

The repair issue goes away when the release file says `ready`. Under `no-systemd` there is no
repair issue; Install and the check are refused.

## Tests

`tests/cave_update/test_model.py` tests the formats and every rule above without Home Assistant;
`tests/cave_update/test_integration.py` the integration with Home Assistant's own update, button
and `homeassistant` components and its test users; the end-to-end scenarios of
`tests/e2e/test_scenarios.py` the integration on the demo.
