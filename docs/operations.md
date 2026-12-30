# Operating the server: updates, backups, and what to do when one fails

The server updates itself at night and makes a backup before that. Both report every result
as a notification in Home Assistant (and on the phone, once the notify service is set). When Home
Assistant itself is down it cannot tell you, so the server can also send short alerts that do not
depend on it ([Alerts without Home Assistant](#alerts-without-home-assistant)). With a time for the
[daily summary](dashboard-and-notifications.md#one-daily-summary) set, the phone gets a plain success
at that time: a backup without any warning or remark, and an update that installed without a note.
Everything else comes at once. This page is what
to read when such a notification or alert says something went wrong.

**First, always:**

```sh
cd /opt/cave
sudo -u cave ./cave status
```

It shows the installed release, whether the stack is healthy, the last update's result, failed
releases, the last backup, and whether `heating.yaml` has changes that were not applied.

A lost phone, a password that somebody knows, a stolen server or a backup in the wrong hands:
[when-a-secret-leaks.md](when-a-secret-leaks.md).

## A notification arrived: what now?

Find the start of the message in the left column.

| The message starts with | What happened | The system now | What to do |
|---|---|---|---|
| `Installed v…` | The new release runs and is healthy. | Fine. | Nothing. |
| `CAVE_MQTT_USER is …, but the broker's access control list (mosquitto/acl) gives Home Assistant's topics to the login cave alone` | A run of `sudo ./cave update` found `CAVE_MQTT_USER` in `.env` set to another name than `cave`: the stack would come up healthy and Home Assistant would receive none of the broker's topics. | The update goes on. A notification with the same words, on every run until it is put right. | Set `CAVE_MQTT_USER=cave` in `.env`, run `sudo ./cave update`, `./cave up` and `./cave bootstrap`. |
| `Not updated: Home Assistant asked for v…, but …` | Install was pressed in Home Assistant, but the release it showed is no longer the one the server would install: installed already, failed before, a newer release has appeared since, or another one has to come first (`… must not be jumped over`) ([The Install button](#the-install-button-in-home-assistant)). | Unchanged. | Press Install again for the release the entry offers now. |
| `Not updated: … held the lock for 30 minutes, so v… was not installed` | Install was pressed while a long backup or restore ran. | Unchanged. | Press Install again. |
| `… The request for v… was not carried out and is not tried again: press Install again.` | An install from Home Assistant found an interrupted update or an unfinished restore, finished that first (the rest of the message), and did not install. | As the rest of the message says. | Press Install again. |
| `The heating dashboard was not regenerated with v… (…)` (once per release; every run that tries again says it in the journal, and while Home Assistant cannot be reached only the journal has it, so the next run that fails sends it again) | After an install, or at a later run that found the dashboard not to be the installed release's ([How an update works](#how-an-update-works), step 5), the release's dashboard generator could not make it from the applied copies; the parenthesis has its message, or why it could not run. The install itself stands. After an install from Home Assistant the last request's message ends with the same sentence. | The release runs; Home Assistant shows the dashboard file as it was, which may lack what the release changes in it. The heating is not affected. | `sudo -u cave ./cave apply` on the server, which regenerates it and shows the generator's message if it fails again (fix what it names in `cave/heating.yaml`, then apply). Otherwise every following update run, and the recovery after it, tries again by itself. |
| `The heating dashboard was made with v…, but a part of it is missing: what belongs to …` (once per release; while Home Assistant cannot be reached the next run sends it again) | The release's dashboard generator has a fault in making the cards of one of the files, or the page Extras. Everything else was made ([dashboard](dashboard-and-notifications.md)). | A notice stands where the cards would be; on the wall and its neon look, on a touch device in landscape, the card covers it. The heating is not affected. | Nothing on the server; it is a fault of the release, to be fixed by a later one. |
| `The heating dashboard was regenerated with v…` / `The heating dashboard is already the one v… makes` (journal and output only) | After an install, or at a recovery or a run that found nothing to install, the dashboard was made with the checked-out release's generator: changed, or found right and left untouched. | Fine. | Nothing. |
| `The regeneration of the heating dashboard was interrupted` (journal and output only) | Ctrl-C or `systemctl stop` while the dashboard was made. The install, if one was made, stands. | The dashboard file is the old one or the new one, never half of one. | Nothing; the recovery after the run, or the next run, makes it. |
| `The generated automations of v… were written, but Home Assistant could not be told to reload them: …` (journal and output only) | In a home with lamps or cameras, after the dashboard was made: the new automations are in place, and Home Assistant did not take the reload (down, still starting, no script token). | Home Assistant runs the generated automations it had, until it starts again or is told to reload; it loads the new ones at its next start. | Nothing; the next run tells it again. `sudo -u cave ./cave apply` does it at once. |
| `The generated automations are not known to be loaded: … cannot be read …` (journal and output, and the run's message) | A file in `/var/lib/cave/homeassistant/cave/.automations`, or the applied `lamps.yaml` or `cameras.yaml`, is a link or not a regular file: only the generator writes there. | Home Assistant loads whatever it finds there at its next start. | Remove what does not belong there, then `sudo -u cave ./cave apply`. |
| `The Install button in Home Assistant is not set up: …` (once per installed release; every run says it in the journal) | The units of the Install button are missing, not enabled, failed or out of date, or its directories are not right. The nightly update and `sudo ./cave update` work as before. | Fine. | `sudo /opt/cave/scripts/provision-host.sh` ([The Install button](#the-install-button-in-home-assistant)). |
| `Backup cave-backup-… written` | The nightly backup worked. | Fine. | Nothing. |
| `Up to date` (journal only, no notification) | There was no newer release. | Fine. | Nothing. |
| `v… failed on … and is skipped` (journal only, no notification) | The newest release failed before and is not tried again by itself, and no release between it and the installed one is left that has not failed. | Fine. | Nothing, or `sudo ./cave update --force` to try the newest again. |
| `Installed v… (was v…) … Note: v… failed before and was skipped; v… is the newest release that has not failed` | The newest release failed before, so the newest one between it and the installed release that has not failed was installed instead. | The release named first runs, healthy. | Nothing. A release newer than the failed one is installed by itself; `sudo ./cave update --force` tries the failed one again. |
| `Installed v… (was v…) … Note: v… must not be jumped over: v… is installed only after it` | The server was behind, and a release in between has to be installed by itself first ([When a change needs two releases](#when-a-change-needs-two-releases)). | The release named first runs, healthy. | Nothing: the next nightly update goes on. `sudo ./cave update` does it at once. |
| `… v… must not be jumped over, so it stays skipped when a newer release appears: …` (as a note at the end of a notification; after `v… failed on … (…).` in the journal only) | A release that must not be jumped over failed here, or you went back from it, so nothing after it is installed either. What the same message says of skipped releases, that they wait for a newer one, does not hold for this one. | Fine, but the server gets no newer release. | [See to the cause](#when-a-change-needs-two-releases), then `sudo ./cave update --force`, which tries that release again. |
| `Not updating to v… now: \`cave device-check\` holds …` | A device check held a thermostat when the update was about to stop the stack, which would have spoiled the check. Asked right before the switch, after every other check passed. | Unchanged. Not remembered as failed. | Nothing; the next run tries again. Run `cave device-check` by day. A check that was killed leaves its hold until the hold ends by itself (at most four hours). |
| `Not updating to v… automatically: there is no script token yet` (journal only: without the token the notification cannot reach Home Assistant either) | Nightly updates start only once `./cave bootstrap` has created the script token; see [Without the script token](#without-the-script-token). | Unchanged. | Run `./cave bootstrap`. |
| `Not updating to v…: cannot read the script token` / `… is not a single line of printable characters` | The script token file is unreadable or damaged. | Unchanged. | Remove `/var/lib/cave/homeassistant/.cave/token` and run `./cave bootstrap` again. |
| `Not updating to v…: the running stack is … A newer release cannot change that.` | The stack is not healthy in a way that no release changes: it was stopped on purpose (`down`, `--no-start`), Docker does not say what runs, or the applied `heating.yaml` is gone. | As before the update. | See [The running stack is not healthy](#the-running-stack-is-not-healthy). |
| `Not updating to v…: … needs the device …, which the server does not have now` | A service that the heating needs (Zigbee2MQTT with a stick) has a device that is unplugged or has another name. No release starts it without the device, so nothing was stopped for one. | Unchanged. Not remembered as failed. | Plug it in, correct its name in `.env` or `compose.override.yaml`, or take the service out of `COMPOSE_PROFILES`; then `sudo -u cave ./cave up`. |
| `… Note: wmbusmeters did not start (…); the heating runs without it` | The allocators' receiver is unplugged or has another device number. It holds no update and no way back: its service is started last and by itself. | The heating runs, the allocators are not read. | [Which receiver](costs.md#which-receiver). |
| `… Note: it does not accept the applied …, which the heating does not need: …` | The new release does not accept an optional file. It was installed all the same, because the installed release was not healthy, or did not accept the file either. | The heating runs; what the file configures does not. | Fix the named field in the file, then `sudo -u cave ./cave apply`. |
| `Installed v… over v…, which was not healthy; the heating runs again.` | The installed release was not healthy, and the newer one repaired it. | Fine. The snapshot named is of the state from before. | Nothing, or read the note about what is still not in order. |
| `Installed v… (was v…); the heating runs. … Note: not in order, but the heating does not need it: …` | The new release runs. A part the heating does not need (an optional file refused, its integration not loaded, the allocators' radio) is not in order, and was not before either. | The heating runs; the part named does not. | See [The running stack is not healthy](#the-running-stack-is-not-healthy) for the part. |
| `Update to v… failed: …. The release before it, v…, was not healthy either and runs again as it did: …` | The installed release was not healthy, and the newer one did not repair it. | As before the update: still not healthy. The newer release, and those before it, are not tried again while that is so. | See [The installed release does not work](#the-installed-release-does-not-work). |
| `Went back from v… to v…. …` | You went back with `sudo ./cave update --back --state …`; the message says which state runs. | The older release runs, healthy. The one you left, and any between the two, is skipped until a newer one appears; [one that must not be jumped over](#when-a-change-needs-two-releases) keeps back the newer ones too, and the message says so. | Nothing. |
| `Not going back: …` / `Not going back to v…. The check before the switch said: …` | The way back is not possible, for the reason named. | Unchanged. | See [The installed release does not work](#the-installed-release-does-not-work). |
| `Going back to v… failed: …. v… runs again, with the state it had.` | The older release did not become healthy, or the way back was cut off. | The release from before the attempt runs, as it did. The way back is not tried again by itself. | See [The installed release does not work](#the-installed-release-does-not-work). |
| `Not updating to v…: the checkout … has local changes` | Someone edited files in `/opt/cave`. | Unchanged. | See [Local changes](#local-changes). |
| `Not updating to v…: the snapshot needs about … MiB` | Not enough disk space for the safety copy, measured after the new images were pulled. | Unchanged. | Free space on the disk that holds `/var/lib/cave`: old files in `/var/backups/cave`, `/var/lib/cave/.cave/ops/before-restore-*` left by a restore that finished (never while `status` shows an unfinished restore: the directory named in `/var/lib/cave/.cave/ops/restore.json` is then the only copy of the state from before), images: the update removes the images of this system's repositories that no kept release needs by itself ([Old images](#old-images)), so `sudo docker image ls` should show at most two or three versions of each of them; images of other repositories are yours to remove. The next night tries again. |
| `Not updating to v…: pulling its images failed`, `Could not fetch releases` or `Could not list the releases` | No internet, GitHub or the image registry unreachable (the pull is tried up to three times, 10 and 30 seconds apart, but only once when the registry does not have an image the release names or the hour for the pull is used up; the log shows each try), or Git could not read the checkout. | Unchanged. | Nothing; the next night tries again. If it repeats for days, check the internet connection, and whether the service user can fetch (`sudo -u cave -H git -C /opt/cave fetch`). |
| `Not updating to v…: exporting it failed` | The release could not be unpacked into `/var/lib/cave/.cave/ops/tmp` (disk full, or a damaged repository). | Unchanged. | Free space; if it repeats, `sudo -u cave git -C /opt/cave fsck`. |
| `Not updating to v…: its Compose file does not accept this server's .env and compose.override.yaml` | The new release needs a variable that `.env` lacks, or the local `compose.override.yaml` does not fit it. | Unchanged. Not remembered as failed. | `sudo -u cave ./cave init` (it adds missing variables), check `compose.override.yaml`, then `sudo ./cave update`. If the message names `CAVE_MQTT_HEALTH_PASSWORD`, `CAVE_MQTT_Z2M_PASSWORD` or `CAVE_MQTT_WMBUS_PASSWORD`, `init` does not help: see [A server older than the broker logins](#a-server-older-than-the-broker-logins). |
| `Not updating to v…: the check_config could not run` / `the validator could not run` | The check in the new image did not run at all: Docker failed, it timed out, or the validator is not in the release (see [Before the validator exists](#before-the-validator-exists)). This says nothing about your configuration. | Unchanged. Not remembered as failed. | Nothing; the next night tries again. If it repeats, look at `journalctl -u cave-update.service`. |
| `Not updating to v…: its Home Assistant rejects the configuration` | The new release's Home Assistant does not accept the configuration. | Unchanged. The release is skipped from now on. | Nothing urgent. A newer release will be tried automatically. Report the message. |
| `Not updating to v…: it does not accept the applied heating.yaml` | The new release's validator ran and found an error in your home description. | Unchanged. The release is skipped from now on. | Fix the named room and field in `/var/lib/cave/homeassistant/cave/heating.yaml`, run `sudo -u cave ./cave apply`, then `sudo ./cave update --force`. |
| `Not updating to v…: it does not accept the applied laundry.yaml` | In a home with laundry, the new release's validator found an error in the laundry's configuration (concept section 17.4). | Unchanged. The release is skipped from now on. | Fix the named field in `/var/lib/cave/homeassistant/cave/laundry.yaml`, run `sudo -u cave ./cave apply`, then `sudo ./cave update --force`. |
| `Not updating to v…: it does not accept the applied parcels.yaml` | In a home with parcels, the new release's validator found an error in the parcels' configuration (concept section 19.4). | Unchanged. The release is skipped from now on. | Fix the named field in `/var/lib/cave/homeassistant/cave/parcels.yaml`, run `sudo -u cave ./cave apply`, then `sudo ./cave update --force`. |
| `Not updating to v…: it does not accept the applied garage.yaml` | In a home with a garage door, the new release's validator found an error in the door's configuration (concept section 13.5). | Unchanged. The release is skipped from now on. | Fix the named field in `/var/lib/cave/homeassistant/cave/garage.yaml`, run `sudo -u cave ./cave apply`, then `sudo ./cave update --force`. |
| `Not updating to v…: it does not accept the applied cooling.yaml` | In a home with cooling, the new release's validator found an error in the cooling's configuration, or a cooled room that no longer fits the applied `heating.yaml` (concept section 14.5). | Unchanged. The release is skipped from now on. | Fix the named room and field in `/var/lib/cave/homeassistant/cave/cooling.yaml`, run `sudo -u cave ./cave apply`, then `sudo ./cave update --force`. |
| `Not updating to v…: it does not accept the applied lamps.yaml` | In a home with lamps, the new release's validator found an error in the lamps' configuration, or a room that no longer fits the applied `heating.yaml`. | Unchanged. The release is skipped from now on. | Fix the named lamp and field in `/var/lib/cave/homeassistant/cave/lamps.yaml`, run `sudo -u cave ./cave apply`, then `sudo ./cave update --force`. |
| `Not updating to v…: it does not accept the applied cameras.yaml` | In a home with an indoor camera, the new release's validator found an error in the cameras' file, or a room or entity that no longer fits the other applied files. | Unchanged. The release is skipped from now on. | Fix the named camera and field in `/var/lib/cave/homeassistant/cave/cameras.yaml`, run `sudo -u cave ./cave apply`, then `sudo ./cave update --force`. |
| `Not updating to v…: it does not accept the applied bins.yaml` | In a home with bin days, the new release's validator found an error in the bins' configuration (concept section 21.3). | Unchanged. The release is skipped from now on. | Fix the named field in `/var/lib/cave/homeassistant/cave/bins.yaml`, run `sudo -u cave ./cave apply`, then `sudo ./cave update --force`. |
| `Not updating to v…: it does not accept the applied batteries.yaml` | In a home with the battery forecast, the new release's validator found an error in it (concept section 6.1). | Unchanged. The release is skipped from now on. | Fix the named field in `/var/lib/cave/homeassistant/cave/batteries.yaml`, run `sudo -u cave ./cave apply`, then `sudo ./cave update --force`. |
| `Not updating to v…: it does not accept the applied dwd.yaml` | In a home with weather warnings, the new release's validator found an error in the warnings' configuration (concept section 22.5). | Unchanged. The release is skipped from now on. | Fix the named field in `/var/lib/cave/homeassistant/cave/dwd.yaml`, run `sudo -u cave ./cave apply`, then `sudo ./cave update --force`. |
| `Not updating to v…: it does not accept the applied tv.yaml` | In a home with a TV, the new release's validator found an error in the TV's file, or an entity that the applied `heating.yaml` now names. | Unchanged. The release is skipped from now on. | Fix the named field in `/var/lib/cave/homeassistant/cave/tv.yaml`, run `sudo -u cave ./cave apply`, then `sudo ./cave update --force`. |
| `Not updating to v…: it does not accept the applied household.yaml` | In a home with a shopping list or appointments, the new release's validator found an error in the household's file, or a calendar in it that the applied `heating.yaml` names too (concept section 24.3). | Unchanged. The release is skipped from now on. | Fix the named field in `/var/lib/cave/homeassistant/cave/household.yaml`, run `sudo -u cave ./cave apply`, then `sudo ./cave update --force`. |
| `Not updating to v…: it does not accept the applied plan.yaml` | In a home with a plan view, the new release's validator found an error in the plan's file, or a room, lamp, machine or camera that no longer fits the applied `heating.yaml`, `lamps.yaml`, `laundry.yaml`, `tv.yaml` or `cameras.yaml`. | Unchanged. The release is skipped from now on. | Fix the named entry and field in `/var/lib/cave/homeassistant/cave/plan.yaml`, run `sudo -u cave ./cave apply`, then `sudo ./cave update --force`. |
| `Not updating to v…: … heating.yaml does not exist` | The applied copy is missing. | Unchanged. | `sudo -u cave ./cave apply`. |
| `Not updating to v…: it does not accept the applied costs.yaml` | In a home with costs ([costs.md](costs.md)), the new release's validator of the cost configuration ran and found an error in it. A home without costs has no applied `costs.yaml` and nothing to check. | Unchanged. The release is skipped from now on. | Fix the named radiator, room or bill and field in `/var/lib/cave/homeassistant/cave/costs.yaml`, run `sudo -u cave ./cave apply`, then `sudo ./cave update --force`. |
| `Not updating to v…: the costs validator could not run` | As for the heating's validator above: the check did not run at all, which says nothing about `costs.yaml`. | Unchanged. Not remembered as failed. | Nothing; the next night tries again. |
| `Update to v… stopped before the switch` … `is running again and healthy` | The stack was stopped, but the snapshot could not be taken (or the stack could not be stopped). Nothing was changed. | The previous release runs, healthy. | Read the reason (often a full disk). The next night tries again. |
| `Update to v… failed: …` … `Rolled back` | The new release was installed but did not become healthy, or could not be started. Everything was put back. | The previous release runs, healthy, with the state from just before the update. The failed release is skipped from now on. | Nothing urgent. A newer release is tried automatically, unless the message says that this one [must not be jumped over](#when-a-change-needs-two-releases); `sudo ./cave update --force` tries this one again. Report the message. |
| `… The previous release v… was started and left running, but it is NOT healthy` | The new release failed, and after putting everything back the previous release does not become healthy either. | The previous release runs, unhealthy. | See [The rollback is not healthy](#the-rollback-is-not-healthy). |
| `… NOTHING IS RUNNING` | Not even the previous release could be started. Home Assistant does not control the heating. | Stack stopped. Thermostats keep their last setpoint and their frost protection. | Act now: see [Nothing is running](#nothing-is-running). |
| `… running and healthy, but the way back was not clean` | Rolled back, but a step of the way back failed (named in the message). | The previous release runs, healthy, but see the message. | See [The way back was not clean](#the-way-back-was-not-clean). |
| `… The way back is tried again at the next start of the server …` | The way back could not finish (the snapshot is not back, or a service that ran before does not run). The update stays recorded as in flight. | As the message says; no backups until it is finished. | It repeats by itself at the next boot, after the next nightly run, or now with `sudo ./cave update --recover` once the cause (often Docker, or a full disk) is fixed. |
| `… What runs stays, and backups go on, until you decide …` | An update did not go through, and the state from before it could not be put back (the message says why). | The release from before runs, in order, on the state the new one left. No run puts the snapshot back by itself any more, because what runs learns from now on. Backups are made; nothing is installed. | Decide: [Your decision](#your-decision). |
| `An update from … was interrupted` / `it was interrupted (killed or a power cut)` | The server lost power or the update was killed during an update. The next run (at boot) finished it. | As the rest of the message says. | See [Interrupted updates](#interrupted-updates). |
| `Not updated: … is running` / `No backup was made: … is running` | Update, backup and restore never run at the same time; one was still busy. | Unchanged. | Nothing; the next night runs again. |
| `The backup failed: there is not enough room in the backup directory …` / `… the disk of the backup directory … filled up …` | No new archive. What was needed and what is free is named. Nothing is deleted when deleting everything that may go would not be enough. The alert is `no room for the backup`. | No fresh backup. The older archives are there, but for those the message says were deleted to make room. | Free space on that disk (`sudo du -sh /var/backups/cave /var/lib/cave`), or set `CAVE_BACKUP_DIR` to a larger one, then `sudo ./cave backup`. |
| `Backup … written …; to make room … archive(s) were deleted, among them some that would have been kept: … left there` | The disk is too small for all the archives the rules keep. | Backup fine, with less history. | Free space, use a larger disk, or lower `CAVE_BACKUP_KEEP`, `_WEEKS` or `_MONTHS`. |
| `…; WARNING: room is short in … and none of its newest archives can be read whole, so nothing was deleted there` | Room was needed, and the three newest archives there are damaged. The alert is `no whole backup …`. | Nothing was deleted. | Check the disk (`sudo tar -tzf <archive>`, `journalctl -k`); delete the damaged archives by hand. |
| `…; WARNING: deleting in … did not free its space …` | An archive was deleted to make room, and the free space did not grow, within a minute either: a file system with snapshots, for example, or something else that used the space at once, or a disk that is completely full. Nothing more is deleted there for room, in this run or a later one, until as much is free as the message names. The backup did not fit and fails each night until then. | One archive fewer; no fresh backup at that place. | Free that much there: delete or expire snapshots, or free other files, or use a larger disk. Then `sudo ./cave backup`. |
| `…There is not enough room at the second place …` | The copy was not made; nothing was deleted if deleting would not have been enough. The alert is `no room for the backup copy`. | The archive in `CAVE_BACKUP_DIR` is fine. | Free space at the second place. |
| `…; WARNING: … is on the server's own disk …` | `CAVE_BACKUP_COPY_TO` is on the same disk as the server's: most likely a drive that is not mounted. | The copy protects against nothing there. | Mount the drive ([Backups](#backups), "The second place"). |
| `The backup failed: …` | No new archive was written. Archives that were deleted to make room before the failure are gone: the message then says how many. Also for a value in `.env` that cannot be used (`The backup failed: CAVE_BACKUP_KEEP=… in .env must be a whole number of at least 1`). | Fine, but without a fresh backup. | Read the reason (often a full disk, or the value in `.env`). Run `sudo ./cave backup` once fixed. |
| `Backup … written …; … symbolic link(s) pointing outside their directory were left out` | The state contained links that are absolute or contain `..`. A restore refuses such links, so the backup leaves them out to stay restorable; the manifest lists them. | Backup fine. | None of the services makes such links; look at the named ones. |
| `Backup … written …; WARNING: … could not be read as a SQLite database` | The backup was made, but one database file is damaged (Home Assistant renames a damaged database to `home-assistant_v2.db.corrupt.<time>`). It is archived as it is, and the alert `backup with an unreadable database` goes out. | Backup fine. | If the named file is a `….corrupt.*` file, Home Assistant has replaced it already: delete it to save space, and the next backup sends no alert. Otherwise look at `journalctl -t cave`. |
| `Backup … written …; compose.override.yaml was left out (…)` | `/opt/cave/compose.override.yaml` is a symbolic link that is absolute or contains `..`, or neither a file nor a link: a restore could not put it back as it is, so the backup leaves it out ([Backups](#backups)). | Backup fine, without the override. | Make it a file, or a link to a file in `/opt/cave` (as the Bluetooth guide's link to `compose.bluetooth.yaml` is). |
| `Not updating to v…: the validator could not run (the validator could not read the file it was given …)` | The validator ran but could not open the staged copy of `heating.yaml` (it judged nothing). | Unchanged. Not remembered as failed. | Nothing; the next night tries again. If it repeats, look at `journalctl -u cave-update.service`. |
| `… had put the state in place but was cut off before it started the stack. The stack was started …` | A restore or an `--undo` was cut off (or its `up` failed) after the state was in place; this run (often the boot's) started the stack. | Running, as the message says. | Nothing, or see the stack's health in the message. If it is not healthy after a restore, `sudo ./cave restore --undo` still puts the state from before back ([Restoring a backup](#restoring-a-backup)). |
| `Restored … The stack is not healthy: … sudo ./cave restore --undo puts the state from before the restore back` | The restore put the state in place and started the stack, but it was not healthy when the restore stopped waiting (15 minutes, `--timeout`). | Running, not healthy; the restore's marker stays, `cave status` shows `RESTORED`. Nothing refuses because of it. | Fix what the message names (`sudo -u cave ./cave status`), or put the state from before back with `sudo ./cave restore --undo`. Once the stack is healthy, the next `cave update` (the nightly run, or `sudo ./cave update --recover`) forgets the restore. |
| `Restored … This release's validator REJECTS the applied …` | An applied copy in the archive is not accepted by the release checked out here, for example one taken with an older release whose validator was less strict. The validator's messages name the room and field. | Restored and started (unless `--no-start`); what such a file describes does not run, so the stack is not healthy. Exit status 1, alert `restored copy rejected`. | Fix the named edited file (`cave/heating.yaml`, …) and run `sudo -u cave ./cave apply`, or restore another archive. If the message also offers `sudo ./cave restore --undo` (the stack was started and is not healthy), that puts the state from before back. |
| `cave restore --undo`: `… is not complete in …/before-restore-… (missing: …), so --undo cannot put it back` / `… had no state before it …: --undo would leave an empty state` | The set-aside state from before the restore was removed (in whole or in part), or there was none (a restore onto a new server or an empty directory). | Nothing was changed. | Restore another archive (`sudo ./cave restore <archive>`), or the same one again. |
| `cave restore`: `… is neither a file nor a symbolic link, and the archive holds a compose.override.yaml to put in its place` | `/opt/cave/compose.override.yaml` is a directory or something else that cannot be kept as a copy. | Nothing was changed. | Move it away, then restore again. |
| `cave restore`: `… is neither empty nor a cave state directory` | The chosen target holds something else. | Nothing was changed. | Check `--data` (or `CAVE_DATA` in `.env`); `--force` only if you mean it. |
| `cave restore`: `refusing archive member …` | The archive breaks a rule (see [What an archive may contain](#restoring-a-backup)). | Nothing was stopped or changed. | Use another archive; a backup written by `cave backup` never breaks these rules. |
| `cave restore`: `… Variables in the archive's .env that cave does not know were left out: …` / `From the archive's .env, check: …` | The restore wrote only the known variables and names the settings that decide where root writes. | Restored. | Check the named settings in `/opt/cave/.env`. |
| `cave restore`: `… CAVE_ALERT_URL is now the archive's (set / empty: no alerts); check it in .env.` | The restored `.env` names another alert URL than the one before, or none. Its value is never printed, because it may hold a token. This restore's own alerts still went to the one before. | Restored. | Check `CAVE_ALERT_URL` in `/opt/cave/.env`. |
| `The restore failed while unpacking: … The stack was not started again (--no-start)` | A restore with `--no-start` could not unpack its archive; nothing was restored. If a restore before it had put its state in place without starting it, that state is still complete, and the message says so. | Stack stopped on purpose ([Stopped on purpose](#stopped-on-purpose)); nothing refuses because of it, the boot starts nothing. | `sudo -u cave ./cave up` when you want it to run. |
| `The restore failed while unpacking: … The update to v… is still interrupted; with --no-start its way back, which starts the stack, was not run` | A restore with `--no-start` could not unpack its archive while an update was interrupted. | Stack stopped; the update still in flight. | `sudo ./cave update --recover` finishes the update's way back and starts the stack; the next start of the server does it too. |
| `The restore failed while unpacking: … The state is still half restored from the earlier attempt, so the stack was NOT started` | A repeat of a restore that stopped half-way failed before it moved anything. | Stack stopped; the state half restored; the marker stays. | See [A restore that cannot finish](#a-restore-that-cannot-finish). |
| `Not applied: …` (`cave apply`) / `cave: not bootstrapping: …` / `Not started: …` (`cave up`) / `Not restarted: …` (`cave restart`) | An update is interrupted or a restore stopped half-way; a change made now would be undone or land in a half-restored state, and a stack started now would run on a state that is half switched or half restored. Not while an update only waits, for a service or for you: then the commands run. | Nothing was changed. | Finish that first (`sudo ./cave update --recover`, or see [A restore that cannot finish](#a-restore-that-cannot-finish)), then run it again. |
| `…/.cave/ops… is a symbolic link` / `… is not a directory` / `… belongs to uid …` / `… can be written by its group or others …`; `… uses it only as a directory of its own` (`cave update`, `cave backup`, `cave restore`) | The commands' own directory `/var/lib/cave/.cave/ops`, its `snapshots` or `discard`, or a snapshot's `data`, is not a directory of root's that only root can write. | Nothing was changed; the command did not run. | Find out how it came to be so. Put it right (`sudo chown root:root …`, `sudo chmod go-w …`, or replace a link by the directory it points to), then run the command again. |
| `cannot take the lock …/.cave/lock …` | `.cave` belongs to root (left by an earlier version) and the lock file is missing. | Nothing was changed. | The next root command that takes the lock (the nightly backup, or `sudo ./cave backup`) gives it back to the service user. |
| `The restore failed while unpacking: …` | A restore could not unpack the archive; nothing was restored. | The stack runs again unchanged (or the message says it could not be started). If an update was interrupted, its way back was finished instead (`… was finished instead`), so the release and the state belong together; its own notification says how that went. If an earlier restore had not been started yet, the stack was started on that restore's state (`… started on the state of the restore before this one`). | Read the reason (often a full disk). |
| `Not updating: a restore of … was interrupted` / `No backup was made: a restore of … was interrupted` | A restore was cut off while moving the state into place. Update and backup wait for it. | The stack is stopped; the state may be half restored. | Run the same `sudo ./cave restore …` again; if it stops at the same place again, restore another archive. See [A restore that cannot finish](#a-restore-that-cannot-finish). |
| `… Note: left in place, because they are not the new release's files: …` | After a rollback, files in `/opt/cave` that the new release would have added, but whose content is not the release's, were kept: they are yours. | As the rest of the message says. | Look at the named files; move them out of `/opt/cave` if they are in the way of the next release. |
| `… Note: removed, because they are v…'s own files, byte for byte (Git gives them back with v…): …` | After an interrupted checkout, files the new release adds were in `/opt/cave` with exactly the release's content, so they were removed with the rest of the release. A file of yours with the same content is among them. | As the rest of the message says. | Nothing; if you had put such a file there on purpose, `sudo -u cave git -C /opt/cave show v…:<path>` gives its content back. |
| `cave update: removed … image(s) that no release here needs any more: …` (journal and output) | After the update, old images of this system were removed ([Old images](#old-images)). | Fine. | Nothing. |
| `Old images were not removed: …` (output only) | The update removed no images this time, for the reason named (the stack is not healthy, an update is interrupted, a restore unfinished, the last update ended with exit status 3, the previous release not recorded yet, an image line it cannot read). | Fine. | Nothing; a later update tries again. |
| `Could not ask Home Assistant whether a thermostat is held: …` (`cave update`, output only) | Right before the switch, Home Assistant did not answer the question whether `cave device-check` holds a thermostat. | The update goes ahead. | Nothing. It had answered the health check with the same token a moment before; holding back every update because this one list could not be read would stop updates for good, while a check the switch spoils only has to be run again. |
| `The alert to CAVE_ALERT_URL could not be sent: …` | An alert could not be delivered: the receiver refused, did not answer within 10 seconds, or answered with an error or a redirect (which is not followed). | As the rest of the message says; the command's exit status is unchanged. | Check the receiver and `CAVE_ALERT_URL` ([Alerts](#alerts-without-home-assistant)). `cave watch` tries its own alerts again every five minutes. |
| `Not updating to v…: … is on another file system than the rest of the state` | Something is mounted at an entry of `/var/lib/cave` (for example a separate disk at `homeassistant`). Snapshots are put back by renaming, which cannot cross file systems. | Unchanged. | Keep all of `/var/lib/cave` on one file system: mount the disk at `/var/lib/cave` itself instead. |
| `… The copy to CAVE_BACKUP_COPY_TO=… FAILED` | The backup was written locally, but the second location was not reachable (not mounted?). | Local backup fine. | Mount the second location, or fix `CAVE_BACKUP_COPY_TO` in `.env`. |
| `Second place: …: this user may not read it: …` (`cave status`) | `CAVE_BACKUP_COPY_TO`, or a directory above it, is closed to the user who runs the command, for example a directory only root can read. | It says nothing about the copies themselves. | Run `sudo ./cave status`. |
| `… what is left is to start …. Every nightly update tries that again …` | An update did not go through, the state and the release from before it are back, and one service that ran before did not start again; often its device is gone. | Everything else runs, backups are made, and `apply`, `up`, `restart` and `bootstrap` work. This is told once, when it begins, and its end once. | Connect the device: the next `sudo ./cave update --recover` starts the service, and touches nothing else. After another cause is fixed, `sudo ./cave update`, or the next night. Or take the service out of `COMPOSE_PROFILES` in `.env`. |
| `Not updating to v…: The update record could not be written …` | The disk is full, most likely. An update that could not be recorded could not be finished after a power cut either. | Unchanged. | Look at `df -h /var/lib/cave` and make room; the next night tries again. |
| `No backup was made: the update to v… was interrupted` | An update was interrupted; the state may be incomplete, so it is not archived. | See [Interrupted updates](#interrupted-updates). | `sudo ./cave update --recover`. |

When Home Assistant itself is down, a notification cannot reach it. Every message is also written
to the system journal: `journalctl -t cave` lists them, `journalctl -u cave-update.service` and
`journalctl -u cave-backup.service` show the full output of the nightly runs. With
`CAVE_ALERT_URL` set, the outcomes that need you also arrive as an alert, as does a stack that is
down: see the next section.

## Alerts without Home Assistant

Set `CAVE_ALERT_URL` in `/opt/cave/.env` (`sudo -u cave editor /opt/cave/.env`) to a URL, and the
server posts a short text to it when it needs you, also while Home Assistant is down. Empty, which
is how `./cave init` writes it, nothing leaves the server and nothing is sent.

**The format** is [ntfy](https://ntfy.sh)'s: an HTTP POST with the text as a plain UTF-8 body and
the title in a `Title` header. A self-hosted ntfy on the home network, with its app on the phone,
is the intended receiver (`CAVE_ALERT_URL=http://<ntfy server>/<topic>`); most webhook receivers
take the same, other servers are not targeted. A token goes into the URL: ntfy takes an access
token as the password of basic authentication with an empty user name,
`http://:<token>@<ntfy server>/<topic>` (a user name and password work the same way), or the
`?auth=` parameter its documentation describes. Write the value in single quotes if it contains
`#` or `$`.

**What it says**, and nothing else: the server's name, the command (`cave watch`, `cave update`,
`cave backup`, `cave restore`), what happened in fixed words, and the stack's state in fixed words
(`running and healthy`, `running, but NOT healthy`, `stopped: nothing runs`, `unknown`). No room, no
device, no reading, and not the command's own message: that stays in the notification, the journal
and `./cave status`.

**Where it goes.** A receiver on the home network keeps everything in the home. A public one, such
as ntfy.sh, receives the server's name and those words, and anyone who knows the topic can read
them. The URL, with any token in it, is never printed or logged, and goes only to that URL: no
proxy from the environment is used, and a redirect is not followed (it counts as a failed send).

**When the server itself is silent** (off, frozen, off the network), nothing here can tell you, since all of it runs
on the server. A small script on a Shelly plug can: [server-silent.md](server-silent.md). **When the whole home is
silent** (power or internet gone), only something outside it can: [the alarm of a silent home](#the-alarm-of-a-silent-home).

**When.**

* `cave watch`, every five minutes (`cave-watch.timer`, as the service user): once when an incident
  has lasted **15 minutes** (at the fourth run that sees it, not a run later when the timer fires a
  few seconds off its mark; a third run more than two and a half minutes late, after a suspend or
  a step of the clock, alerts then, up to 2.5 minutes early, and still says 15 minutes), and once
  when the stack is **healthy again**. An incident is the stack
  not healthy or stopped, an update that was interrupted or whose end could not be recorded, or a
  restore that stopped half-way. While another command holds the lock (an update, a backup, a
  restore, `apply`, `bootstrap`, `check`, the release check), it says nothing and skips the run;
  the count of an incident it saw before goes on, so an alert due at a skipped run comes at the
  next run after the lock is free (the release check, which holds it for seconds, delays it by
  five minutes, not by another fifteen; its timer runs it between the watch's runs, so only a
  check that a request asked for can meet one). It never takes the lock itself, so it cannot make the
  nightly update refuse. A stack that is stopped on
  purpose is not an incident ([Stopped on purpose](#stopped-on-purpose)). Two runs more than eleven
  minutes apart (the server was off) start the count afresh too, so a power cut is not reported
  for the hours it lasted while the stack is still starting.
* `cave watch`, also at every run that is not skipped: once, at once, when **no backup was made
  for two nights**, and once when an archive newer than that alert is written. That is: the
  newest archive in
  `CAVE_BACKUP_DIR` was written more than 50 hours ago (the nightly backup runs at 02:30, up to ten
  minutes late, so two nights are 48 hours, 49 across a change from summer time, plus the
  difference between the two backups' durations), or there is none. An archive dated ahead of the
  server's clock does not count (below). A home without an archive
  yet, and a server that was off for more than six hours, are measured from when the watch began
  to look, so a new home or a server switched on after a long break hears of it only after two
  nights without a backup. A backup directory that the service user cannot read counts as one
  without an archive (the provisioning makes `/var/backups/cave` the service user's, mode 750).
  `cave-watch.timer` and `cave-backup.timer` are installed and enabled together by the
  provisioning, so a server that runs the watch runs the nightly backup too: one switched off by
  hand makes no backups, and that is what this alert is for.
* `cave watch`, also at every run that is not skipped, on Debian or Raspberry Pi OS run by systemd:
  once, at once, when the server's **own operating-system updates are stuck**: a reboot that an
  installed update asked for has been pending for more than three days, or `unattended-upgrades`
  is not switched on, or has not finished a run for more than three days; and once each when that
  is over. Both are counted from no earlier than the watch's first run with this release, or its
  first after a break of more than six hours; [The server's own
  updates](#the-servers-own-updates) says what is read and what to do. While the memory cannot be
  written, the files' times alone decide, and an alert that is due goes out at every run, saying
  so, with no all-clear.
* `cave watch`, also at every run that is not skipped: once, at once, when the server **no longer
  follows the releases**, which Home Assistant alone tells otherwise. Either a newer release has
  been waiting on this server for more than three days, whatever the reason: a run postponed or
  refused it, it failed, or the nightly timer does not run. The three days begin when the watch
  first sees the release here, not at the date in its tag, so releases that come after days
  without the internet have their three days; of several, the one that has waited longest counts.
  A release whose interrupted update you ended with a restore is not waited for, nor one that you
  left with `cave update --back`. A stack you stopped yourself installs nothing, so after three days
  this alert comes then too. Not with
  `CAVE_AUTO_UPDATE=0`, where a release waits because you decided so; switched on again, the three
  days begin then. Or nobody has been able to look for a release for more than three days, also
  with `CAVE_AUTO_UPDATE=0`: GitHub does not answer, or neither the nightly update nor the release
  check runs. And once each when that is over. Both are measured from no earlier than the watch's
  first run with this release, or its first after a break of more than six hours. The watch asks
  the checkout and the release file only; it fetches nothing. While the memory cannot be written,
  what it held before and the release file decide, and an alert that is due goes out at every run,
  saying so, with no all-clear.
* `cave update`, `cave backup` and `cave restore`, at once, for each outcome whose message is a
  warning, in addition to the notification: an update rolled back (exit status 2) or left not
  healthy or not running (3); a backup that failed (also for a value in `.env` that cannot be
  used), was not made (an interrupted update, an unfinished restore, another command at work),
  could not be copied, or archived a database as it is because it could not be read; a restore
  that failed while unpacking, stopped half-way, put back an applied copy this release rejects, or
  whose stack could not be started or is not healthy. Outcomes
  that are no warning send nothing: installed, up to date, not updated because a check or the
  download failed (the next night tries again).

An alert of a command about the stack (an update left it not healthy or not running; a restore
stopped half-way, or its stack was not started or is not healthy) that is delivered while the
stack is not healthy counts as that incident's alert: `cave watch` does not send another for it,
and sends the all-clear once the stack is healthy. An update that waits, for a service to start or
for [your decision](#your-decision), is an incident of its own: alerted once when that begins (by
the update, or by the watch if that alert did not arrive) and once when it ends. A stack that is
not healthy meanwhile, apart from that service, is alerted like any other. An alert about something else, such as a
backup that was not made, does not: the watch still reports the stack. What the watch has sent is
in `/var/lib/cave/.cave/watch.json`; an alert that could not be delivered is tried again at its
next run. A send takes at most 10 seconds, whatever the receiver does, and never changes a
command's exit status.

**A clock that was wrong.** A time more than five minutes ahead of the server's clock was written
while the clock was ahead, and does not keep the watch quiet. An archive dated so is no backup
(`cave status` says how many there are, and does not show one as the last backup). The watch
remembers the archives it saw dated so: they stay no backup once the clock reaches their date.
Where every archive is dated ahead, it remembers none, because then the clock is more likely
behind; so where the only archive is a wrongly dated one, the watch can say `a backup was made
again` when its date is reached and report the missing backup only two nights later. Without `CAVE_ALERT_URL` there is no watch and no memory, and such an archive counts again
from its date on. If the clock was behind for a while, the watch can remember a rightly dated
archive and alert although a backup was made; the next backup ends that. A good backup that was
finished while the clock was a little ahead stays not counted, so `no backup for two nights` can
come after one failed night; the next good backup ends it. What `cave offsite` does with an
archive made while the clock was ahead is in [offsite.md](offsite.md). A time in the
watch's memory counts as not there: an alert remembered at one is sent once more if what it told
of still lasts, and its all-clear may be missing. The same holds for the time of a run of
`unattended-upgrades` or of a pending reboot, and for the record of a stack stopped on purpose while
containers run.

**When the watch cannot write its memory** (a full disk, or `/var/lib/cave/.cave` not writable by
the service user), it trusts nothing it has remembered, because it could not remember what it does
next either. Each run tries the write first. While it fails (the backups too: the newest archive's
age alone decides, and one that is overdue is alerted at every run, saying that it repeats until a
backup is made; without any archive it says nothing, since it cannot know how long it has looked):

* every run with an incident sends that incident's alert, at once, without waiting fifteen
  minutes, and whatever the memory says was sent before; each says "this repeats every five
  minutes while the incident lasts, and no all-clear follows";
* no all-clear is sent: without a memory it would go out again every five minutes for as long as
  the stack is healthy and the disk full. When the stack is healthy again, the repeated alerts
  simply stop;
* once the memory can be written again, the watch works as usual: an incident it had alerted
  and remembered before the disk filled gets its all-clear then.

So an unwritable memory brings more alerts, never fewer, and never silence during an incident. A
full disk is a likely reason for Home Assistant to fail, and exactly when you need to hear. A
memory that cannot be read (a damaged file) counts as empty: the next incident is alerted after its
fifteen minutes as usual, and the file is written anew.

The title is `<server>: <what happened>`:

| The alert's title ends with | From | What to do |
|---|---|---|
| `the stack is stopped`, `the stack is not healthy`, `Docker does not answer` | `cave watch`, after 15 minutes | `sudo -u cave ./cave status`; see [Nothing is running](#nothing-is-running) or [The running stack is not healthy](#the-running-stack-is-not-healthy). |
| `a service did not start again after an update`, `an update waits for your decision` | `cave watch`, when the update's own alert did not arrive | See [Interrupted updates](#interrupted-updates), the rows that wait. |
| `the update does not wait any more` | `cave watch` | Nothing. |
| `an update was interrupted` | `cave watch`, after 15 minutes | See [Interrupted updates](#interrupted-updates). |
| `offsite upload waiting`, `offsite test failed`, `offsite upload works again`, `offsite test passes again`, `offsite cannot write its record`, `offsite backup time differs from its name` | `cave offsite`, at once | [What you are told](offsite.md#what-you-are-told). |
| `the backup outside the home does not run`, `no test of the backup outside the home for 40 days`, and their all-clears | `cave watch` | [What you are told](offsite.md#what-you-are-told). |
| `a restore stopped half-way` | `cave watch`, after 15 minutes | See [A restore that cannot finish](#a-restore-that-cannot-finish). |
| `healthy again` | `cave watch` | Nothing. |
| `no backup for two nights` | `cave watch`, at once | `sudo -u cave ./cave status` shows the newest archive and its age (`Last backup`); `journalctl -u cave-backup.service` shows the nightly runs. Is the timer on (`systemctl status cave-backup.timer`; `sudo systemctl enable --now cave-backup.timer` switches it on: the provisioning leaves a timer you disabled disabled)? Is the disk full? Can the service user read `CAVE_BACKUP_DIR`? Then `sudo ./cave backup` by hand. |
| `a backup was made again` | `cave watch` | Nothing. |
| `a reboot is pending for 3 days` | `cave watch`, at once | `sudo -u cave ./cave status` names the packages in its line `OS updates`; `sudo reboot` when it suits. See [The server's own updates](#the-servers-own-updates). |
| `OS updates are not switched on` | `cave watch`, at once | `sudo /opt/cave/scripts/provision-host.sh` switches them on. |
| `no OS updates for 3 days` | `cave watch`, at once | `journalctl -u apt-daily-upgrade.service` and `/var/log/unattended-upgrades/` say why; see [The server's own updates](#the-servers-own-updates). |
| `the pending reboot was made`, `OS updates run again` | `cave watch` | Nothing. |
| `installed units or scripts differ from the checkout's` | `cave watch`, at once | `sudo -u cave ./cave status` names them in its line `Host files`; `sudo /opt/cave/scripts/provision-host.sh` installs the checkout's. See [The host's files](#the-hosts-files). |
| `the host's files are the checkout's again` | `cave watch` | Nothing. |
| `a newer release has waited for 3 days` | `cave watch`, at once | `sudo -u cave ./cave status`: its lines `Last update` and `Last check` say why the last run did not install it; `systemctl status cave-update.timer` whether it runs at all. Remedy that, or `sudo ./cave update`. A release that failed is skipped until a newer one appears ([Withdrawing a bad release](#withdrawing-a-bad-release)), except [one that must not be jumped over](#when-a-change-needs-two-releases), which keeps back the newer ones too. |
| `no look for a new release for 3 days` | `cave watch`, at once | `journalctl -u cave-release-check.service` says why: no internet, GitHub does not answer; or `systemctl status cave-release-check.timer cave-update.timer` shows that they do not run (`sudo /opt/cave/scripts/provision-host.sh` installs them; a timer you disabled stays disabled). |
| `no newer release waits any more`, `new releases are looked for again` | `cave watch` | Nothing. |
| `update rolled back` | `cave update` | As for its notification: nothing urgent. |
| `an update did not repair the stack` | `cave update` | [The installed release does not work](#the-installed-release-does-not-work). |
| `update failed, act now` | `cave update` | Read its notification (or `journalctl -t cave`): the rows "NOT healthy", "NOTHING IS RUNNING" and "the way back was not clean" above. |
| `restored stack not started`, `restored stack not healthy` | `cave update` (a restore's owed start), `cave restore` | `sudo -u cave ./cave status`; the boot tries a start that is owed again. A restore whose stack is not healthy can be undone: `sudo ./cave restore --undo`. |
| `restored copy rejected` | `cave restore` | The row of `This release's validator REJECTS` above. |
| `backup failed`, `backup copy failed`, `no backup: …` | `cave backup` | The rows of `The backup failed`, `The copy to CAVE_BACKUP_COPY_TO … FAILED` and `No backup was made` above. |
| `archives deleted for room` | `cave backup` | The row of `to make room` above: the history of the backups is getting shorter. Sent once a run, whichever place it was, and only when fewer archives are left there than the run before left, or than there were at the start of this one: a disk that just holds the same number each night is named in the notification only. |
| `no room for the backup`, `no room for the backup copy` | `cave backup` | The rows of `not enough room` above. |
| `new backup not whole` | `cave backup` | The disk of the backup directory gave back something else than was written: check it (`journalctl -k`), then `sudo ./cave backup`. |
| `no whole backup in the backup directory`, `no whole backup at the second place` | `cave backup` | The row of `none of its newest archives can be read whole` above. |
| `the server's disk is short of room` | `cave watch`, after an hour | `sudo -u cave ./cave status`, line `Free space`; free room on that disk before a backup or update finds none. |
| `the server's disk has room again` | `cave watch` | Nothing. |
| `backup with an unreadable database` | `cave backup` | The row of `WARNING: … could not be read as a SQLite database` above. |
| `restore failed`, `restore failed again`, `restore stopped half-way` | `cave restore` | The rows of `The restore failed while unpacking` above, and [A restore that cannot finish](#a-restore-that-cannot-finish). |

`sudo -u cave ./cave watch` runs the watch by hand and says what it found. To test the receiver,
stop one container without `cave` (`sudo docker stop cave-homeassistant-1`): after 15 to 20
minutes the alert arrives, and after `sudo -u cave ./cave up` the all-clear.

What `cave watch` prints (its journal is `journalctl -u cave-watch.service`), and what it leaves:

| It says | Meaning | It leaves |
|---|---|---|
| `CAVE_ALERT_URL is not set: nothing is watched, and nothing leaves the server.` | The variable is empty (and `CAVE_SILENCE_URL` too). | Nothing: it asked nothing and wrote nothing. |
| `CAVE_ALERT_URL is not set: only the silence alarm reports; nothing else is watched.` | Only `CAVE_SILENCE_URL` is set. | Only the silence alarm's record. |
| `Silence alarm: reported.` / `Silence alarm: no report: …` | [The alarm of a silent home](#the-alarm-of-a-silent-home). | The pending alarm; `/var/lib/cave/.cave/silence.json`. |
| `… is at work: nothing to say until it has finished.` | A command holds the lock. | The run is skipped; its count of an incident goes on, and an incident already alerted stays open. |
| `The stack is healthy.` / `Alert sent: healthy again.` | No incident; the all-clear went out if an incident had been alerted. | Nothing open. |
| `The stack is stopped on purpose: nothing to report.` | Stopped by `down`, `--no-start` or before the first `up`. | An incident alerted before stays open until the stack is healthy. |
| `… (since HH:MM UTC): alerted once it has lasted 15 minutes.` | An incident that fewer than four runs have seen: not yet 15 minutes old. | The time it was first seen. |
| `Alert sent: …` / `…: alerted already.` | The incident's alert went out now / earlier. | The incident open, until healthy. |
| `The alert (…) could not be sent: …. The next run tries again.` | The receiver did not take it. | The incident not alerted; the next run tries again. |
| `cave watch cannot remember what it has alerted (…): until the memory can be written it alerts an incident at once and at every run, and sends no all-clear.` (exit status 1) | `/var/lib/cave/.cave/watch.json` could not be written (a full disk, `.cave` not the service user's). | An incident is alerted at once and again every five minutes while it lasts, each alert saying so; no all-clear. Free space on the disk that holds `/var/lib/cave`, or give `.cave` back to the service user. |
| `The stack is healthy (no all-clear while the memory cannot be written).` (exit status 1) | The stack is healthy, and the memory cannot be written. | No all-clear; the repeated incident alerts have stopped. |
| `Alert sent: no backup for two nights.` / `No backup for two nights: alerted already.` | The newest archive is more than 50 hours old, or there is none while the watch has looked for 50 hours: the alert went out now / earlier. | That alert open, until a backup is made; then `Alert sent: a backup was made again.` |
| `OS updates: switched on; last run … (… ago); no reboot pending.` | On Debian or Raspberry Pi OS run by systemd only: the state of the operating system's own updates, as `cave status` shows it ([The server's own updates](#the-servers-own-updates)). A reboot pending, or no run recorded yet, is said here and alerted only after three days. | Nothing. |
| `Host files: the installed units and scripts are the checkout's (N compared)` / `Host files: N of M installed differ from the checkout's: …` | On Debian or Raspberry Pi OS run by systemd only: what `cave status` shows in its line `Host files` ([The host's files](#the-hosts-files)). Differences are alerted once, at once. | Nothing, or the provisioning. |
| `Alert sent: installed units or scripts differ from the checkout's.` / `…: alerted already.` | Some installed units or scripts are not the checkout's: the alert went out now / earlier. | That alert open, until they are the checkout's (`Alert sent: the host's files are the checkout's again.`). |
| `Alert sent: a reboot is pending for 3 days.`, `… OS updates are not switched on.`, `… no OS updates for 3 days.` / `…: alerted already.` | The operating system's updates are stuck: the alert went out now / earlier. | That alert open, until the machine has booted (`Alert sent: the pending reboot was made.`) or a run has finished (`Alert sent: OS updates run again.`). |
| `Releases: v… is newer than the installed v….` / `Releases: no newer one is known here.` | What the fetched tags show. A release that waits is alerted only after three days. With `, and passed over` at its end: a restore ended its interrupted update, and it is not waited for. | Nothing. |
| `Alert sent: a newer release has waited for 3 days.`, `… no look for a new release for 3 days.` / `…: alerted already.` | The server does not follow the releases: the alert went out now / earlier. | That alert open, until none waits (`Alert sent: no newer release waits any more.`) or somebody looked (`Alert sent: new releases are looked for again.`). |
| `Whether a newer release waits could not be found out: ….` / `When a release was last looked for could not be judged: ….` | Git, or the release file, could not be read. | The rest of the run goes on. |

## The alarm of a silent home

With `CAVE_SILENCE_URL` set in `/opt/cave/.env`, the server keeps a message pending on an ntfy server outside the home:
every 15 minutes it publishes it again, due 75 minutes later. While it reports, nothing arrives. 60 to 75 minutes after
the power or the internet goes, or the server is off, your phone gets it; when the server reports again, one message
says how long it was silent. How to set it up and switch it off: [server-silent.md](server-silent.md#the-whole-home-is-silent).
It does not need `CAVE_ALERT_URL`, and it goes on while a command holds the lock or after `cave down`.

The messages (`<server>` is the server's name; all English):

| Title | Text | Meaning, what to do |
|---|---|---|
| `<server>: has not reported` | No report has come in for this alarm for about 75 minutes. Most likely the power or the internet is down, or the server is off. It also comes once after the alarm was switched off, moved or set up anew. If the server reports here again, a message usually follows. | High priority. Look whether the home has power and internet. |
| `<server>: reports again` | The server reports again after about 2 h 10 min. It was running, but could not reach the message service: the internet connection was down, the router had no power, or the service could not be used. | Over. The server ran. |
| `<server>: reports again` | The server reports again after about 2 h 10 min. For most of that time it was off, not working, or could not keep its record. | Over. Look at `journalctl` if you did not switch it off. |
| `<server>: silence alarm not armed` | This message should have been replaced before it arrived. Either this receiver cannot hold messages back, or the server fell silent within minutes of switching the alarm on. `cave status` says which. | `cave status`, line `Silence alarm`. |
| `<server>: the silence alarm is off` (to `CAVE_ALERT_URL`) | The receiver of the silence alarm does not answer as ntfy does, so no new alarm is kept there. An alarm that is still pending may come once. The server tries again after an hour, then once a day; `cave status` says when the alarm is armed again. | Check `CAVE_SILENCE_URL`: an ntfy older than 2.16.0, or a page of a proxy or provider in the way. |
| `<server>: silence alarm test` | TEST, part 1: this must not arrive. If it does, the alarm cannot be used with this receiver. | Only from `cave watch --silence-test`. |
| `<server>: silence alarm test` | TEST passed, if this is the only test message within five minutes. | As above. |

The line `Silence alarm` of `cave status` (only with the variable set; never the address; it does not change the exit
status):

| It says | Meaning |
|---|---|
| `armed; last report 5 min ago` | An alarm is pending. With `…, 5 tries failed since (the receiver answered 429)`: it is still pending, but goes out if this lasts. |
| `armed, but its receiver has a private address: in this home it falls silent with it; …` | The receiver is on the home network: it cannot tell of a power cut. It is right if you reach it through a VPN. |
| `NOT ARMED: no report has worked yet (…)` / `the first message went through; the next report arms it` | Just set up, or the receiver cannot be reached. Wait ten minutes, then look at the reason. |
| `NOT ARMED: the address changed since the last report; the next run sets it up` | `CAVE_SILENCE_URL` was changed. |
| `NOT ARMED: no report recorded for 2 h 10 min, so its alarm has gone out, …` | The reports fail, or the record cannot be written. |
| `NOT ARMED: this receiver does not answer as ntfy does, so no new alarm is kept there; tried again after an hour, then once a day` | See the alert above. |
| `NOT ARMED: its record cannot be read (…); nothing is sent until it can` | `/var/lib/cave/.cave/silence.json` belongs to the wrong user, or is not a file. Give it back to the service user (`sudo chown cave: /var/lib/cave/.cave/silence.json`) or remove it. |
| `NOT ARMED: its record cannot be written, and nothing is sent without one` | A full disk, or `.cave` not the service user's. |

A `cave watch` that no longer runs, or fails before it reports, also gives the alarm: nobody watches any more. A report
that works prints `Silence alarm: reported.` and writes nothing to `journalctl -t cave`; being armed, not suitable,
"reports again" and the first failure in a row are written there.

## Stopped on purpose

`./cave down`, a restore or `restore --undo` with `--no-start`, and `./cave init` for a state it has
just created (before the first `./cave up`) record that the stack is stopped on purpose, in
`/var/lib/cave/.cave/stopped.json`. While it is there and nothing runs, `status` says
`NOT STARTED: … so the stack was not started: on purpose`, and `cave watch` raises no alert. Every
start of the stack by `cave` removes it: `./cave up` once Compose has started the containers, a
restore or `--undo` once it changes the state, and the recovery. A command that refuses or fails
before it has changed anything leaves it as it was: a restore that says "Nothing was changed", an
`up` whose Compose fails, a `down` whose Docker fails (it records the stop first and takes it back
then).

**The record says what was meant; what runs decides.** It can be stale: you started the stack
with `docker compose` directly after `./cave down`, or an `up` or `down` was cut off between its
steps. So no command leaves a running stack stopped, or stays silent about it, because of the
record alone:

* `status` shows `NOT STARTED` only while nothing of the stack runs; over running containers the
  `Stack` line says what is wrong;
* `cave watch` counts only a stack of which nothing runs as stopped on purpose; a stack that runs
  but is unhealthy is reported whatever the record says, and a record that containers outlive by
  five minutes is removed, so that a later stop is reported; a record that cannot be read does not
  count for the watch, which reports the stopped stack, while nothing is started because of it;
* a restore that cannot unpack its archive leaves the stack stopped only if nothing of it ran
  when the restore began (and the record says it was stopped on purpose); a stack that ran is
  started again;
* the recovery at boot, `update`, `restore --undo` and the way back of an interrupted update
  start the stack without asking the record.

The record does not cover Docker not answering, an interrupted update or a restore that stopped
half-way: those are reported in any case.

An `up` that fails entirely after `./cave down` (Compose refuses, nothing starts) keeps the record:
`cave watch` then stays silent about the stopped stack, although you asked for a start. You saw the
failure in the terminal; run `./cave up` again once its cause is fixed, and the record goes when
Compose has started the containers.

After an update from v2026.11.22.1, the note of a `--no-start` restore of that version may still
be in `/var/lib/cave/.cave/ops/not-started.json`, which the service user cannot remove. A start
by the service user (`./cave up`) then writes `"started": true` into `stopped.json`, which counts
before the old note; the next start by root removes both.

## How an update works

The timer `cave-update.timer` starts `cave update --auto` at 03:30 (plus up to 15 minutes); the
backup runs at 02:30 before it. `cave update`, holding the one lock that update, backup and restore
share (concept section 4.5):

1. Fetches the release tags from GitHub, so that the server's tags are exactly GitHub's: a tag
   moved there is moved here, a deleted (withdrawn) one is deleted here. It takes the newest
   release (`vYYYY.MM.DD.N`) **whose commit is on `main`**: only the pipeline creates release
   tags, and only for `main` ([When a release is made](#when-a-release-is-made)), so a matching
   tag anywhere else (pushed by hand, on a branch) is ignored. So is a tag dated more than a day
   ahead of the server's clock, also one on the installed commit: the date orders the releases,
   and such a tag would stand above every release made until that day. The output names it
   (`Leaving out v…: it is dated more than a day ahead of this server's clock …`), and `cave
   status` has a line `Left out`. Nothing happens if no release is
   newer than the installed one. A release that failed before is skipped: the newest release
   between it and the installed one that has not failed is installed instead, and nothing
   happens if there is none (`--force` takes the newest, failed or not). A few releases must not be
   jumped over ([When a change needs two releases](#when-a-change-needs-two-releases)): a server
   that has not passed one installs that one first, also with `--force`, and what comes after it
   with the next update. A server on `v2026.12.21.4` or later has none of them before it today.
2. **Before anything is touched:** the running stack is looked at. An installed release that is not
   healthy (after two more minutes, in case it is only starting) does not hold a newer one back,
   which may be what repairs it: see [The installed release does not
   work](#the-installed-release-does-not-work). What no release can change does: Docker does not
   say what runs, the stack was stopped on purpose, the applied `heating.yaml` is gone, or the
   device of a service the heating needs is not there (looked up after the export, below). A part
   the heating does not need that is not in order (an optional file such as `bins.yaml` or
   `dwd.yaml` refused by its integration, the allocators' radio) does not hold a release back
   either; the message names it. The checkout must have no
   local changes; the script token must exist (for the nightly run, see below). The new release
   is exported to a temporary directory (`/var/lib/cave/.cave/ops/tmp`); its Compose file must
   accept this server's `.env` and `compose.override.yaml`; its container images are pulled
   (a pull that fails is tried again after 10 and after 30 seconds, three tries in all, each failed
   try in the log; not when the registry does not have an image the release names; all tries
   together within the hour a single pull had); then there must be room on the disk for the snapshot (measured after the pull, which usually
   fills the same disk); then the new release's Home Assistant checks the configuration and the
   new release's validators check the applied copy of every configuration file, both in the new
   image. An optional file it does not accept refuses the release as well, except when the
   installed release is not healthy, or did not accept that file either; then the message tells it. Home
   Assistant's check runs on a copy of `/var/lib/cave/homeassistant`, made for it in
   `/var/lib/cave/.cave/ops/precheck` and removed when the check is over, whatever its outcome:
   the check reads the stored registries, and a newer Home Assistant writes a stored file it reads
   back in its own format, which the running one may not read. The live directory is not mounted
   in its container at all (`compose.yaml` names the state through `CAVE_DATA`; a
   `compose.override.yaml` of your own that mounts a path of the state by its absolute path would
   still reach the check). The copy leaves out the recorder's database (with its `-wal` and
   `-shm` files), Home Assistant's log files and its own backups, which the check does not read;
   the room it needs is part of the room for the snapshot. It reads the state through open
   directories and copies regular files only, as the backup does: a symbolic link, a pipe or
   anything else in `/config` is left out and named in the output ("Left out of the copy for the
   configuration check …", each name quoted, at most 20 of them and how many more), and if `/var/lib/cave/homeassistant` itself is a link, the update
   stops before anything is touched. One left by a power cut is removed by the next update.
   Last, it asks
   Home Assistant whether `cave device-check` holds a thermostat, and waits for the next run if
   so, for at most three days: a hold ends by itself after four hours at the latest, so one found
   at every run for longer is not a check worth waiting for. The update then goes on, whoever
   started it, and its message says so. For the thermostat that is safe: the restart of Home
   Assistant ends the hold, and the controller sends the room's target; a check that really is
   under way waits for Home Assistant and puts the target from before back itself. If Home Assistant cannot answer that one question, it goes ahead (it answered the health
   check with the same token a moment before, and refusing would stop updates for good). Last,
   it works out [what the switch restarts](#what-an-update-restarts) and says so in its output
   ("What the switch to … restarts: …"). If anything fails here, the system has not been
   stopped for a second.
3. **The switch** restarts only the services that run something the release changes:
   * **None:** the release changes nothing a service runs (a document, a script of the server's
     own). Nothing is stopped and no snapshot is taken; the release is checked out and the stack
     must still be healthy. Home Assistant keeps running.
   * **Some:** stop those services (Home Assistant alone, typically), copy their part of the
     state (`/var/lib/cave/homeassistant` for Home Assistant) into a snapshot while nothing
     writes to it, check out the release, recreate exactly those services, and wait until the
     stack is healthy. The others keep running.
   * **The whole stack**, as every update did before 2026-12-10 and still does whenever it is
     not sure: stop the stack, copy the state (`/var/lib/cave`) into a snapshot while nothing
     writes to it, check out the release, start it.

   What the heating needs is started first and by itself, then the allocators' receiver
   (`wmbusmeters`): Docker starts nothing more once one container does not start, and an unplugged
   receiver must not keep Home Assistant down. One that does not start is told and decides nothing.

   Either way it waits up to 15 minutes until the stack is healthy, asking every 2 seconds.
   Healthy means here: everything the heating needs, and every other part that was in order before
   the update. So a release that refuses an optional file the previous one took is rolled back, and
   one that refuses a file the previous one refused too is not.
4. **If the switch fails:** stop the whole stack (a second try after 10 seconds), put back the
   snapshot, if one was taken, and the previous release, start the whole stack and wait until it
   is healthy. A service that kept running had run the previous release's content all along, so
   starting the previous release is right for it too; after a switch that restarted nothing,
   there is no snapshot to put back and none is needed, since no state was copied or changed by
   the switch. The snapshot is put back by
   renaming its files into place, which needs no free disk space and uses the snapshot up. If
   the stack does not start as a whole (a second try after 10 seconds), each service is started by
   itself, so that none stays down because of another. If
   even the previous release is not healthy, it is left running and the message says so. In
   every case the last thing the update does is start the stack; Ctrl-C and `systemctl stop` are
   ignored during the way back, because interrupting it would leave the stack stopped. If the
   way back could not finish (the snapshot is not back, or a service that ran before the update
   does not run), the update stays recorded as in flight and a later run goes on with it. What
   runs then is left alone: once the state and the release are back, only what does not run is
   started, by itself. Before the stack is stopped or started on the way back, Docker gets up to
   10 minutes to answer, in case it is starting again. [What runs after an update that did not go
   through](#what-runs-after-an-update-that-did-not-go-through) lists every case.
5. **After an install,** once it is recorded: the new release's dashboard generator makes the
   heating dashboard (`/var/lib/cave/homeassistant/dashboards/heating.yaml`) from the applied
   copies, as `./cave apply` does, so that a release that changes the dashboard shows it without
   an apply. It reads the applied `heating.yaml` and the applied copy of every optional file the
   home has (the table in [concept section 4.5](concept.md#45-contracts-between-components)), never an edit in `cave/`
   that was not applied, and applies nothing. The same run makes the wall's, the neon look's, the
   floor plan's and the month's files beside it (`dashboards/wall.yaml`, `dashboards/neon.yaml`, `dashboards/floor_plan.yaml`,
   `dashboards/month.yaml`) and the page "Extras" (`dashboards/extras.yaml`). Each file is replaced in one step, and left untouched when it comes out
   the same. Nothing is reloaded, as after `./cave apply`: Home Assistant reads a changed
   dashboard file by itself the next time the page is opened. If the generator fails, the release
   stays installed (exit status 0), the dashboard stays as it was, and one notification says so
   ([below](#a-notification-arrived-what-now)); the heating is never affected.
   In a home with lamps the same run writes the lamps' automations (rules B3 and B9,
   `/var/lib/cave/homeassistant/cave/.automations/lamps.yaml`) from the applied `lamps.yaml`, and
   when they differ from what Home Assistant was last told to load, the update has it reload its
   automations, now that it is healthy: `Home Assistant reloaded its automations, so the lamps'
   rules of v… run.` in the journal. A reload that Home Assistant does not take (still starting,
   down) is said there too, and the next run tells it again; meanwhile a start of Home Assistant
   loads them anyway. A home without `lamps.yaml` has no such directory, nothing is written and
   nothing is reloaded ([lamps.md](lamps.md)). A home with `cameras.yaml` gets `cameras.yaml`
   in the same directory in the same way ([cameras.md](cameras.md)).

The dashboard is the update's to keep right in one more way: `cave update --recover` (after every
run of the update units, and at boot) and a run that finds nothing to install make it again when
it is not the one the checked-out release makes from the applied copies, or when the setting
**Language of messages and dashboard** names another language than the heating dashboard is in
(asked once per run, with a time limit of 3 seconds; no answer changes nothing and keeps the
language of the file). That covers a
regeneration that was cut off or failed (tried at every such run, notified once per release), a
release installed by a version of `cave update` without step 5 (the first release with it is
installed by the one before; its recovery right after makes the dashboard), a dashboard put back
by a restore, and one edited by hand or gone. A recovery with only this to do takes the lock as
`./cave apply` does: it tries for two seconds while another command holds it, and waits up to 2
minutes and 10 seconds while the release check holds it; when it still cannot, it leaves the
dashboard to the next run and exits 0, never waiting for a backup. What was made last is recorded
in `/var/lib/cave/.cave/dashboard.json` (the release whose generator made the file and the
file's checksum, and, as `automations`, a checksum of the applied `lamps.yaml` and the generated
automations Home Assistant was last told to load, `null` without lamps and cameras), by the update and by
`./cave apply`, so that nothing is owed after an apply. The lamps' automations are owed the same
way: written but not loaded, because a run was cut off between the two or Home Assistant did not
take the reload, or put back by a restore with the archive's `lamps.yaml`; the next run makes
them and has them loaded. It is the service user's, and no snapshot and no backup contains it. A
rollback needs none of this: the snapshot it puts back holds the dashboard and the lamps'
automations from before the update, and step 5 runs only once the install is recorded, after
which nothing rolls back.

At the end of every run except `--recover`, still holding the lock, the update removes the
images of releases that are no longer needed: see [Old images](#old-images).

A release whose Home Assistant rejected the configuration or whose validator rejected
`heating.yaml` (exit status 1 from a check that ran), or that failed in step 3, is remembered and
skipped until a newer release appears or `sudo ./cave update --force` is run. After [one that must
not be jumped over](#when-a-change-needs-two-releases) a newer release alone does not help: nothing
after it is installed until it is, or until a newer release names another in its place. A failed download,
and a check that could not run at all (Docker failed, it timed out, the validator is missing), is
not remembered: the next night tries again.

At most two snapshots are kept in `/var/lib/cave/.cave/ops/snapshots/`, the newest, each named
after the releases it was taken between: after a successful update its snapshot stays. After a
rollback it has been used up: it is removed and does not count, so the two from before stay. Where
[a later run](#interrupted-updates) put the state back, the state it replaced counts as one, named
`…-until-back-to-…`. While an update runs there is a third, and the free space it asks for before
the switch is what is free beside the two. A snapshot of a switch that restarted some services
holds only their part of the state, and an update that restarted nothing takes none, so the two
kept may be from older updates. Its `snapshot.json` lists under `entries` every state entry there
was when it was taken and under `copied` those it holds in its `data/` (all of them for the whole
stack; a snapshot from before this format has no `copied` and holds all its `entries`). Putting it
back puts back what `data/` holds and sets aside every entry that is not among `entries`, one the
new release made; an entry it did not copy, of a service that kept running, stays as it is. A
release from before this format reads `entries` the same way, so it too puts back such a snapshot
without touching the state of the services that kept running. The update record
(`/var/lib/cave/.cave/ops/update.json`) holds the last result, the failed releases and, while an
update runs, what it is doing; the last result of an install names under `restarted` the services
it restarted (`[]` for none; left out when the whole stack restarted because not even its services
could be listed). The output of `cave update`, the update service's journal and the notification
of the install say which way it went: "Nothing was restarted …", "Only homeassistant restarted,
the other services kept running …", or the snapshot of the whole state.

### What runs after an update that did not go through

After an update that did not install its release, no service is down that ran before it, but one
that cannot start any more. "All" are the services that ran before; the installed release is
checked out in every row, with the state it had, and the exit status in brackets is for one that
was not healthy before.

| What fails | What runs then | Exit status | Tried again |
|---|---|---|---|
| A check before the switch, also a device that is not there | All; nothing was stopped | 1 | The next run, unless the release itself was refused |
| The stack does not stop | All, started again | 1 | The next run; over an installed release that is not healthy, only a newer release |
| The snapshot (a full disk) | All, started again | 1 | As above |
| The checkout of the new release | All, after the way back | 2 | Only a newer release |
| The new release does not start | All, after the way back | 2 | Only a newer release |
| The new release is not healthy | All, after the way back | 2 | Only a newer release |
| A kill or a power cut before the snapshot is complete | All, once `--recover` has run (at boot, or after the unit) | 1 | The next run; over an installed release that is not healthy, only a newer release |
| A kill or a power cut after it | All, once `--recover` has run | 2 | Only a newer release |
| One service does not start again on the way back (its device has gone meanwhile), or exits after every start | All but that one, each started by itself | 3 | That service alone, once every night, and by `--recover` once its device is there again; the others are not touched. The nightly run also tries a newer release. Backups are made |
| The broker is not healthy any more | All; Home Assistant is started without waiting for it | 3 (2) | Only a newer release; see [The rollback is not healthy](#the-rollback-is-not-healthy) |
| Docker is away on the way back (it starts again) | All, once it answers within 10 minutes | 2 | Only a newer release |
| Docker stays away, or starts nothing | Nothing | 3 | The start, at every run: at once after the unit, at boot, every night, which also tries a newer release |
| The allocators' receiver does not start, or exits after every start | All others | of the row it happens in | It fails no update and is not waited for; the message names it |
| The first write of the update's record (a full disk) | All; nothing was stopped | 1 | The next run |
| The second write of the record (the disk fills up while the snapshot is made) | All, started again; nothing had changed | 1 | `--recover` finds everything running and touches nothing, however often it runs; once there is room it records the end. Then the next run |
| The last write of the record, after the new release has become healthy | All, on the new release | 0 | `--recover` records the release as installed once there is room; it stops nothing and takes nothing back |
| The snapshot cannot be put back | All, on the state the new release left | 3 | By no run while that is in order: you decide ([Your decision](#your-decision)). Backups are made |

`cave update --back` ends in the same way, with the release it was to leave.

What each later run then does is one table: [Interrupted updates](#interrupted-updates).

### What an update restarts

A service runs three things: its image, its definition as Docker Compose resolves it from
`compose.yaml`, `compose.override.yaml` and `.env`, and the files of the checkout that are
mounted into it (concept section 4.2). The state in `/var/lib/cave` is changed by the services,
never by a switch. So the update compares, for every service, by content and not by file name
(and paths as the system reads them: `CAVE_DATA=/var/lib/cave/` or `/var/lib//cave` is
`/var/lib/cave`):

| What | Before the switch | Against |
|---|---|---|
| The image | the image its running container was made from | the image the release names, after the pull (a tag moved by its publisher counts as a change) |
| The definition | `docker compose config` of the checkout | the same of the exported release, with the directory written as one placeholder |
| The files it mounts | Git's entry (mode and content hash) of each path below the checkout that its definition names, in the installed release | the same in the new release |
| The container | Compose's hash of the definition, written on the container when it was made | Compose's hash of the checkout's definition now: a `.env` or `compose.override.yaml` edited since the last start counts as a change |

A service for which nothing differs keeps running. It is conservative everywhere else:

* A service that depends on a restarted one is restarted too, and so is one that shares a part of
  the state with a restarted one, so that nothing writes into what the snapshot copies.
* The whole stack restarts, as every update did before, when:
  * `CAVE_UPDATE_RESTART=all` is set in `.env` (any value but empty counts the same);
  * a service is added or removed, or anything in the Compose file outside the services changes
    (networks, volumes);
  * the Compose files use what the comparison does not follow: top-level `configs` or `secrets`,
    `volumes_from`, a `network_mode`, `ipc` or `pid` of another service or container, a named
    volume of more than one service, a project `name:` that the release changes, or a path a
    service mounts that is, or lies in or below, a symbolic link or submodule in Git;
  * `compose.override.yaml` is a link into the checkout whose target the release changes;
  * a service has not exactly one container of its own that runs and carries Compose's hash of
    its definition, or the release's image cannot be inspected;
  * a service to restart mounts something that is neither in the checkout nor a part of the state
    that exists (nor one of the update's own records in `.cave`), or it mounts no part of the
    state at all: a snapshot of its part alone could miss what it writes. A read-only bind mount
    of a host path that is apart from the checkout and the state directory (neither in, nor at,
    nor above either, followed through links), such as `/run/dbus:/run/dbus:ro` of
    `compose.bluetooth.yaml`, does not count: no snapshot holds it, of some services or of the
    whole stack, and the service cannot write into it. So in a home with Bluetooth a change to
    Home Assistant restarts Home Assistant alone, as in one without. A writable mount from
    outside still restarts the whole stack, and a read-only one of a part of the state counts as
    that part of the state;
  * the state directory is inside the checkout (a development checkout's `./data`);
  * or anything cannot be found out (a Docker or Git command that fails).

If an update ever restarts too little (a service that should have picked up a change did not),
set `CAVE_UPDATE_RESTART=all` in `/opt/cave/.env` (as the service user, `sudo -u cave`): from the
next update on, every update stops and starts the whole stack and snapshots all of the state, as
before. It needs no restart of anything; remove the line, or leave it empty, to go back.

Home Assistant mounts its configuration, its packages, the integrations of this repository and
the dashboard generator (`tools/`), so a release that changes any of them restarts it; the broker
restarts with a changed image or configuration, and Home Assistant with it, since it depends on
the broker. A release that changes only documents, tests, the pipeline or the server's own
commands (`ops/`, `scripts/`) restarts nothing.

The release check makes the same comparison before anything is pulled, from the release's
Compose file in Git, and writes the result into the release file (`restarts`, concept section
4.6), where Home Assistant's update dialog shows it: "Installing restarts Home Assistant for about
a minute …", "Installing should restart only mosquitto; Home Assistant should keep running." or
"Installing should
not restart Home Assistant …". It cannot look at the images and containers, so the install may
restart more than it said (a tag moved by its publisher, a `.env` edited since the last start),
never less; when it cannot tell, it writes `null` and the dialog says that installing *may*
restart Home Assistant.

### Old images

Every release pulls its images and leaves the previous ones behind, so after many releases the
disk check above would refuse every update. So the update removes them at the end of its run,
holding the lock:

* Candidates are **every image of the repositories** that this system's Compose files
  (`compose.yaml`, `compose.sim.yaml`) name: `ghcr.io/home-assistant/home-assistant`,
  `eclipse-mosquitto`, `ghcr.io/koenkk/zigbee2mqtt` and the simulator's, whoever pulled it. An
  image of one of these repositories that other software on the server uses is removed too if no
  container of it exists (Docker refuses one that a container, even a stopped one, uses). Images
  of every other repository are never touched.
* Kept are the images that these releases name: the checked-out one; the one the last installed
  update came from; and the one the last switch started from, which a way back by hand returns
  to. Also every image `compose.override.yaml` names. An image pinned by digest
  (`name:tag@sha256:…`) is kept by its tag and by its digest (`docker image ls --digests`). A
  release that failed and was rolled back has its images removed with the rest.
* Each one is removed by its name, `docker image rm`, never forced. `docker image prune -a` and
  `docker system prune` are never run.
* Nothing is removed while an update is interrupted, a restore is unfinished, the last update
  ended with exit status 3 (the owner may have to put the previous release back by hand, which
  needs its images without internet), or the stack is not running and healthy; nor before an
  update has recorded which release it came from (the first update with this version records
  it), nor when an `image:` line names a variable.

Per outcome of the update run (the exit status in brackets):

| The run ended | Images removed? | Kept, besides the override's |
|---|---|---|
| Installed (0) | Yes | The new release's; the one it came from |
| Up to date, or the newest release failed before and is skipped (0) | Yes, unless the last update ended with exit status 3 | The running release's; the previous; the last switch's starting point |
| Automatic updates off, `--auto` (0) | No | All |
| Not updated before anything was touched: no release list, a check failed or could not run, the download failed, local changes, no token, no room for the snapshot, `device-check` holds a thermostat (1) | Yes, if the stack is healthy; the new release's downloaded images go and are downloaded again next time | The running release's; the previous; the last switch's starting point |
| Not updated: the running stack is not healthy, and a release cannot change that (1); or not repaired by a newer release (2) | No (not healthy) | All |
| Not updated: a restore is unfinished (1) | No | All |
| Not updated: another command holds the lock (1) | No (it never ran) | All |
| `--back`, whatever its end | No; the next run of another kind decides | All |
| Stopped before the switch, running again unchanged (1) | Yes | The running release's (the switch's starting point); the previous |
| Rolled back (2) | Yes; the failed release's images go | The running release's (the switch's starting point); the previous |
| Not healthy, nothing running, or the way back not clean (3) | No, and not on the nights after either, until an update ends otherwise; even then the last switch's starting point is kept, which is the release to put back by hand | All |
| A restore's owed start: healthy (0) / not (3) | Yes / no | As above / all |
| `--recover`, at boot or by hand (any) | Never | All |

### Before the validator exists

The validator of `heating.yaml` comes with the heating integration (work package 4). Until a
release contains it, the validator check of every release "could not run": the update stops
before touching anything, sends `Not updating to v…: the validator could not run (the validator
is not in this release …)` every night, and does not remember the release as failed. Nothing is
ever stopped because of it.

### Without the script token

"Healthy" (concept section 4.5) can only see whether Home Assistant is in recovery mode by asking
its API, which needs the script token that `./cave bootstrap` creates. Without it, a release whose
configuration sends Home Assistant into recovery mode would look healthy and would not be rolled
back. So nightly updates start only after `./cave bootstrap`: until then the **nightly** update
does nothing and says so in the journal (a notification cannot reach Home Assistant without the
token either). A manual `sudo ./cave update` still works, with a warning, for someone who watches
the result.

### When a release is made

Every push to `main` runs the pipeline (`.github/workflows/ci.yml`), and in the same run
[the server rehearsal](#the-server-rehearsal). Its last job, `release`, creates the tag and the
GitHub Release only when both passed on that commit: `ci-ok` and the rehearsal (about 35 minutes,
the longer of them). A commit on which one of them failed or was cancelled is not released, and your server keeps what it has.
The next commit whose run passes is released, and with it everything merged before it. To release
the commit of a red run after all (when, say, the rehearsal failed for a reason outside the code,
such as the runner), use "Re-run failed jobs" on that run in GitHub: once everything has passed,
its `release` job runs and releases the commit, unless a newer release already contains it. A
failure outside the code that stays (the pinned Debian image no longer offered, a change of the
runners) is not cured by running again: it is fixed in a pull request, and until then GitHub shows
the red runs on `main` and your server keeps the release it has. A release is therefore made
about 35 minutes after its merge, and your server installs it at the next nightly
update, or sooner with [the Install button](#the-install-button-in-home-assistant). The owner
decided this on 7 December 2026; it holds from the merge of pull request #114 on. The releases
made before that merge followed `ci-ok` alone, while the rehearsal only reported.

The release waited for [the ARM64 run](#the-arm64-run) too until 28 December 2026. Since then it runs before the
merge of a pull request that changes what can differ by processor, and once a week, and no
release waits for it: the owner's decision, because it repeated the end-to-end tests with every
push, and of its nine failures in 200 runs eight had failed on x86-64 as well (the x86-64 run of the ninth was
cancelled).

### When a change needs two releases

An update installs the newest release, so a server that was off jumps over many. Now and then a
change works only when an earlier release has run on the server first, as with
[a new broker login](#the-brokers-logins): the first release writes something that the second
needs. `ops/update-steps.txt` lists these first releases, a tag and the reason in each line, the
oldest first.

**What a maintainer does.** Merge the first half and wait for its release. Add that release's tag
to the end of the list in the pull request of the second half, which must not be merged before
the tag is there. An entry stays for good, because some server may be older, unless another release takes over its
part (below). The file keeps its path and its form, because servers read it with the code of the
release they have installed.

**What a server does.** It reads the list from the newest release on `main`, not from its own
checkout, which is older. Of the releases in the list that are newer than the installed one, it
installs the oldest first, and that is one update: the next one, the following night or by hand, goes on.
The nightly update, `sudo ./cave update`, `--force`, the release check and Install in Home
Assistant all follow this one rule, so Home Assistant offers that release, and the newer one once
it is installed. In special cases:

- **Such a release failed on the server.** It is not tried again by itself, and nothing after it is
  installed: neither a stop every night nor a jump. A release before it that has not failed still
  is. `cave status` shows why in its line `Last check`, and with `CAVE_ALERT_URL` set `cave watch` alerts after
  three days. When the cause was the server's, remedy it and run `sudo ./cave update --force`. When
  it was the release's, a newer release brings the repair, and its list names that release (its tag
  is known only after its merge, so the list follows in one more pull request) in place of the one
  that failed: the servers that wait then go there. The same holds after `sudo ./cave update --back` from such a
  release. The messages and the line `Failed` of `cave status` say so.
- **The installed release is not healthy, and such a release is not healthy here either.** No command
  goes past it: `--force` tries the same one again. When a newer release is known to repair the home,
  go there by hand. When the failed update said `Every nightly update tries that again`, first forget the
  update in flight, with the `python3` line that [Giving up on a way back](#giving-up-on-a-way-back) names:
  otherwise `cave update` finishes that way back first and checks out the old release again. With any other
  message about a way back that is not finished, finish it first: the state may not be back yet. Then use the
  commands of [A server older than the broker logins](#a-server-older-than-the-broker-logins) and the tag of
  the release that must not be jumped over in place of `v2026.12.21.4`: it is checked out but never started, its `update` runs as root and
  installs the newest release over the stack that is not healthy. When the
  update does not say `Installed`, do as that section says, with one difference: once you have gone back to the
  release you noted, its own update cannot install the newest one, which still waits for the release
  that must not be jumped over; so repeat these steps when the cause is gone. This is enough when what the later releases need is
  written by `cave` itself, as the logins are; the reason in `ops/update-steps.txt` says what it is.
  These steps were read from the code and not rehearsed.
- **It was withdrawn, or its tag is dated ahead**: the oldest release after it takes its place.
- **A line that does not begin with a release's tag** is ignored, and the others count. A jump that comes of
  it is checked before the switch and rolled back like any update; a server that installed
  nothing would have no way on by itself. The tests refuse such a line before it is merged.
- **Git cannot give the file, or it is not text**: nothing is installed (`Could not list the
  releases: …`), as when Git cannot list the tags, and the next run tries again.
- **The newest release has no such file**: no release is held to be one that must not be jumped over.

**A server whose installed release is older than this list still jumps** to the newest release: its
code does not know the file. When the second half refuses it, it needs [a step by
hand](#a-server-older-than-the-broker-logins), as before.

## The commands

| Command | Does |
|---|---|
| `sudo -u cave ./cave status` | Shows what is installed, health, the last update, failed releases, the last backup, unapplied `heating.yaml` changes, why the stack does not run if it was stopped on purpose, the Install button in Home Assistant: the release it offers, whether it is set up, the last request, the server's own operating-system updates ([The server's own updates](#the-servers-own-updates)), whether the units and host scripts that the provisioning installed are the checkout's (`Host files`, [The host's files](#the-hosts-files)), and, only when they differ, which address the FRITZ! integrations have in Home Assistant and which is in `.env` (`FRITZ!Box`; a name and the number it resolves to do not differ). Changes nothing. Exit status 1 if unhealthy or an update was interrupted. |
| `sudo -u cave ./cave check` | Says when `CAVE_AUTO_UPDATE` in `.env` is neither on nor off (not a failure), validates `compose.yaml`, the radio receiver's settings in `.env` where the radio is used, and Home Assistant's configuration with the checked-out release's Home Assistant. That check runs on a copy of `/var/lib/cave/homeassistant`, made as the update makes its own ([How an update works](#how-an-update-works), step 2), never on the live directory, and removed when the check is over. It holds the lock meanwhile, so it refuses while an update, a backup or `apply` runs. As the service user it makes the copy in `/var/lib/cave/.cave/check`, giving itself read, write and search on every directory of it, and cannot read the files that only root may read (Home Assistant's `.storage/auth`, for example): it leaves them out and names them ("Left out of the copy for the configuration check, as this user may not read them …"), so Home Assistant checks without such stored files, its core settings (`.storage/core.config`: location, units, time zone) among them. `sudo ./cave check` copies them too and checks with them, into root's own `/var/lib/cave/.cave/ops/check`. A copy left by a kill is removed by the next `cave check` of the same user; root's also by the next update. If the service user's copy cannot be removed (a file the check wrote there as root, in a directory of its own), the check says so and `sudo rm -r /var/lib/cave/.cave/check` removes it. Changes nothing else. Exit status 1 if anything is invalid. |
| `sudo -u cave ./cave watch` | What `cave-watch.timer` runs every five minutes: alerts through `CAVE_ALERT_URL` ([Alerts](#alerts-without-home-assistant)), also when the server's own operating-system updates are stuck, and once when installed units or scripts differ from the checkout's. Does nothing while it is unset. |
| `sudo ./cave update` | Installs the newest release now, as described above. |
| `sudo ./cave update --force` | The same, also for a release that failed before. |
| `sudo ./cave update --back [--state keep\|snapshot]` | Goes back to the release before the installed one, with today's state or the one from before the update. Without `--state` it only says what each means and changes nothing. See [The installed release does not work](#the-installed-release-does-not-work). While an update waits for you, it is [your decision](#your-decision) about that update instead. |
| `sudo ./cave update --recover` | Only finishes an interrupted update, or a way back that could not finish, after putting the Install button's directories right and ending a request from Home Assistant that a kill or a power cut cut off (`interrupted`). A service that did not start again after an update is started only when something about it has changed (its device is there again); the nightly update tries it in any case. Runs at every boot and after every nightly update and every request from Home Assistant; waits for a backup that holds the lock, but ends at once when there is nothing to finish. |
| `sudo -u cave ./cave update --check` | The release check: fetches the release tags and tells Home Assistant what an update would install. Installs nothing. What `cave-release-check.timer` runs every 15 minutes, day and night ([The Install button](#the-install-button-in-home-assistant)). |
| `cave update --request` | Only for `cave-update-request.service`: carries out the request Home Assistant left. |
| `sudo ./cave update --timeout SECONDS` | How long a started release may take to become healthy (default 900). |
| `sudo ./cave backup` | Writes a backup now. |
| `sudo ./cave restore ARCHIVE [--data DIR] [--no-start] [--force]` | Puts back a backup; see [Restoring](#restoring-a-backup). |
| `sudo ./cave restore --undo [--data DIR] [--no-start]` | Puts back the state from before a restore that stopped half-way, or that put its state in place but did not start the stack; see [A restore that cannot finish](#a-restore-that-cannot-finish). |

`update` exits with 0 (installed, or nothing to do), 1 (not updated, the previous release runs as
before), 2 (the release failed and was rolled back; the previous release runs, healthy, or as it
did before the update if it was not) or 3 (the previous release is not back healthy, or nothing
runs: act now).

### When the SSH connection drops

`update`, `backup`, `restore`, `apply`, `up`, `down` and `restart` finish what they began when the
connection they were started from drops or the terminal is closed. Stopping there would be worse: a
restore cut off half-way leaves the stack stopped, and an update would go back and record a good
release as failed. Their output is lost from then on. For `up`, `down` and `restart` this holds when
they were started on a terminal (a login, or `ssh -t`): without one, as in a script's
`ssh server '… ./cave down'`, Docker Compose can end at the next line it writes, with only a part of
the services started or stopped. Run the command again then. Log in again and look:

* `sudo -u cave ./cave status` shows an `update`, `backup`, `restore` or `apply` that is still at
  work (`Running now: …`, with its process number), and afterwards what became of an update or a
  backup. `update` and `backup` also send their notification as always, and so does a restore that
  started the stack or could not start it. A restore that ended in another way (`--no-start`, a
  refusal) says so only on the terminal: look at `cave status`, or run it again.
* `up`, `down` and `restart` are not in `status`; `pgrep -af 'cave (up|down|restart)'` shows one that
  is still at work.
* `apply` says what it did only on the terminal: run it again, which changes nothing that is right
  already.

To stop one that is still at work, use `sudo kill <process number>`. An update then ends as with
Ctrl-C: before the switch nothing has changed, during it the previous release comes back, and the
way back is not interrupted. After a restore that was stopped so, wait until the `docker compose`
it had started has ended (`pgrep -af 'docker compose'` shows nothing), then run it again
([Restoring](#restoring-a-backup)).

The other commands end with the connection: `logs`, `status`, `check`, `bootstrap` (run it again, it
continues where it stopped), `offsite` started by hand, and `device-check`, which first puts the
thermostat back and releases it. With `nohup` in front, `device-check` goes on too.

### One file system

All of `/var/lib/cave` must be on **one file system**: snapshots and restores put state back by
renaming, which needs no free space but cannot cross file systems. An update or restore refuses,
before touching anything, when an entry is on another one. To give the state a disk of its own,
mount it at `/var/lib/cave` itself.

### Which user

`update`, `backup` and `restore` run as **root**; the systemd units do. `apply`, `bootstrap` and
`check` run as the service user. All six take the one lock of concept section 4.5 (`/var/lib/cave/.cave/lock`),
in any order: taking it needs no write access to the file, and a root command gives `.cave` and
the lock file to the owner of `/var/lib/cave` (the service user), so whichever ran first, the
other can take it next. A command that finds the lock taken tries for two seconds before it says
who holds it, because `status` and `cave watch` look at the lock for an instant without taking
it. It names the holder only while that process lives: a holder that could not write its name
(the service user, while the lock file is still root's from an earlier version) is "another cave
command". Where Linux says when a process started, a process that started after the name was
written is not taken for the holder either: after a reboot, another process may have the same
number. `cave watch` runs as the service user, who may ask Docker, and takes no lock.
`bootstrap` holds the lock for as long as it runs: a minute or two as a rule, and at most about
52 minutes with the default `--timeout` of 300 s (four times the timeout, for the waits for a
healthy stack before and after and for Home Assistant within the first-run tool, plus the tool's
own limits for its flows, `RUN_MARGIN` in `ops/cave_ops/commands/bootstrap.py`), which only a hung
Docker or Home Assistant reaches; during a step that hangs it shows nothing until that step's limit
has run out. A nightly backup or update that meets it gives up after the two seconds and says so.
`cave device-check` changes no state of its own and takes no lock; the nightly update does not
stop the stack while a check holds a thermostat, but a check started while an update is under way
can still be spoiled by it, not the home: run checks by day. The state directory holds
files that the containers created, owned by root or by the broker's user and readable only by them
(Home Assistant's `.storage`, the broker's data). Only root can copy all of them and give a copy
back its owner. Run as the service user, these commands stop at once with
`` `cave update` must run as root ``, before touching anything; run them with `sudo`. (In a
development checkout, where every file belongs to you, they work without root.)

Git, however, always runs as the owner of `/opt/cave` (the service user `cave`), also when the
update runs as root: the fetch then uses the service user's Git configuration (and, on a server
cloned over SSH while the repository was private, its deploy key in `/var/lib/cave-home/.ssh`),
and no file in the checkout becomes root's (run as root, `cave` also writes no Python bytecode
there). `status` needs no root.

**What this means for security.** Root runs `/opt/cave/cave`, which the service user can change,
and works in directories the service user owns (`/var/backups/cave`, the export directory). So
the service user can become root. That adds nothing today, because the service user is in the
`docker` group, which is equivalent to root anyway. Do not remove it from the `docker` group in
the belief that this "hardens" the server: the hole described here would then be the open one.
Protect the service user's login (and a deploy key, if the server still has one) as you would
root's.

### Turning automatic updates off

Set `CAVE_AUTO_UPDATE=0` in `/opt/cave/.env` (`sudo -u cave editor /opt/cave/.env`). The nightly
run then does nothing; `sudo ./cave update` still updates by hand, and `cave watch` does not
alert a release that waits. The recovery of an interrupted
update always runs. To stop the timers entirely: `sudo systemctl disable --now cave-update.timer`
(or `cave-backup.timer`). `sudo /opt/cave/scripts/provision-host.sh` leaves a timer that is
installed and disabled as it is, and says so ([The host's files](#the-hosts-files)); switch it on
again with `sudo systemctl enable --now cave-update.timer`.

### Withdrawing a bad release

A release that must not reach the server, found before the nightly run:

- **The usual way:** revert the change in a pull request and merge it. Its release is newer, so the server installs
  that one and never the bad one, provided the release is published before the nightly run (03:30): it appears only
  after the whole pipeline on `main`, the server rehearsal included, about 35 minutes after the merge
  ([When a release is made](#when-a-release-is-made)). If that is not sure, also turn automatic updates off (below).
- **When there is no time for that:** delete the bad release and its tag. The ruleset `release tags` keeps a `v*`
  tag from being deleted or moved, so on GitHub open **Settings**, **Rules**, **Rulesets**, `release tags`, set
  **Enforcement** to **Disabled**, run `gh release delete <tag> --repo oxydonth/cave_system --cleanup-tag --yes`,
  and set it back to **Active**. The next nightly run deletes the tag on the server too and does not install it
  (step 1 of [How an update works](#how-an-update-works)). The next release made the same day may reuse the deleted
  tag's name; the server follows the moved tag, unless it had already recorded that name as failed.
- **A tag dated ahead** (a mistake in the date): the servers leave it out, and the pipeline's `release` job fails,
  naming it, until it is deleted, because no release is made below it. Delete it the same way, then use "Re-run
  failed jobs" on that run, or wait for the next push to `main`.
- **On the server itself:** [turn automatic updates off](#turning-automatic-updates-off).

### The Install button in Home Assistant

Under **Settings › Updates**, Home Assistant shows the entry `cave_system`: the installed release
against the one the server would install now, its release notes (below), and for administrators the **Install** button, which starts the same update as
`sudo ./cave update`, with its checks, snapshot and rollback (concept section 4.6). **Check for
updates** in the menu of Settings or of Settings › Updates, or the button
`button.cave_system_check_for_updates` on a dashboard, asks the server to look for a new release
now. Home Assistant runs nothing on the server and reaches nothing new on the internet: it reads
two files the server writes, and leaves a request that the server checks strictly.

**The release notes** are the titles of the pull requests between the installed release and the
offered one, newest first, each after the release that brought it, the releases that failed in
between included, under a first line that names both: `What v2026.12.10.1 brings, since the
installed v2026.12.07.5, newest first:`, then `- v2026.12.10.1: WP40: dashboard rework (#113)`,
`- v2026.12.09.3: …` and so on, at most 30 lines (beyond that the last says how many earlier
changes there are and in which releases). The server writes them with the offer, from the commits
it has fetched; Home Assistant fetches nothing. **The link** under them opens the offered
release's page on GitHub, which lists that release's own pull requests only. Home Assistant's
update dialog reads the notes once, when it opens (frontend 20261125.7, as 20261028.8,
`src/dialogs/more-info/controls/more-info-update.ts`, `firstUpdated`), and keeps them while the
offer changes under it, for example when a press of Install found a newer release: the version at
the top then is the new offer, the notes below are still the old one's, and their first line says
so. Close the dialog and open it again to read the offer's own.

| Part | What it is |
|---|---|
| `cave-update-request.path` | Watches `request.json` in the request directory below and starts the request service when it appears. It names the state directory of `.env`, which the provisioning puts in. |
| `cave-update-request.service` | `cave update --request`, as root: takes the request, checks it, and installs, or starts a check. After every run, `cave update --recover` finishes a switch that was cut off, and says `interrupted` for a request that a kill left under way. |
| `cave-release-check.timer`, `cave-release-check.service` | `cave update --check`, as the service user (with `NoNewPrivileges=` and a `/tmp` of its own), every 15 minutes, day and night (at 7, 22, 37 and 52 minutes past the hour, plus up to a minute), and at once for a check request: fetches the release tags and writes the release file. Installs nothing, notifies nothing, holds the lock at most 90 seconds. |
| `/var/lib/cave/.cave/update/status/` | `release.json` (what is installed and offered, whether the button is set up, the stage of an update under way) and `last-request.json` (what became of the last request). The service user's, mode 755; Home Assistant reads it as `/cave/update/status`. |
| `/var/lib/cave/.cave/update/request/` | Where Home Assistant leaves `request.json`. The service user's, mode 700; Home Assistant writes it as `/cave/update/request`, the only place on the server it can write besides its own state. |

`provision-host.sh` installs the units, enables the path unit and the timer, puts the directories
right and runs one release check. Like the lock and `.cave/ops`, the two directories are in no
snapshot and no backup.

**The release check, every 15 minutes.** A release is made about 35 minutes after its pull request
is merged, at any hour ([When a release is made](#when-a-release-is-made)); the check offers it in
Home Assistant within the next 15 minutes, so that the entry offers the newest release whenever
someone looks. It is timed away from everything else: the watch runs at the full five minutes, the
check at 7, 22, 37 and 52 minutes past the hour (plus up to a minute) and ends within its 90
seconds. When the backup (02:30), the nightly update (03:30), a restore, `apply` or an install
from Home Assistant holds the lock, the check ends at once, writes nothing and counts as done: no
notification, no alert, no failed unit (exit status 75; that command writes the release file
itself). When the check holds the lock, those wait for it, at most 2 minutes and 10 seconds and in
practice seconds, and then go on as before. A check that cannot reach GitHub (exit status 1)
leaves the release file's offer as it was, with the time it was last checked; `systemctl status
cave-release-check.service` then shows it failed until the next check succeeds, and neither `cave
status` nor the watch reports it.

What it costs: one `git fetch` of the release tags from GitHub over HTTPS, as the nightly update
does. When nothing is new, that is two HTTPS requests that ask which tags and branches exist and
fetch nothing: about 5 KB of answer (measured on 10 December 2026 with 61 tags; about 60 bytes
more for each new release), with the TLS handshake some 10 to 15 KB, so about 1 to 1.5 MB a day.
A new release is fetched once, its commits only, which the nightly update would fetch anyway. It
uses Git's protocol and not GitHub's REST API, whose limit of 60 unauthenticated requests an hour
does not apply to it; GitHub publishes no fixed limit for Git fetches, and eight requests an hour
are few.

**A server provisioned before the check ran every 15 minutes** has the hourly timer of an earlier
release (every hour from 06:00 to 23:00), and only `provision-host.sh` installs units. So `cave
update` renews that one file itself: every run as root (the nightly one, its recovery right after
it, an install from Home Assistant, `sudo ./cave update`) that finds
`/etc/systemd/system/cave-release-check.timer` to be exactly the earlier release's replaces it with
this release's, runs `systemctl daemon-reload`, restarts the timer and says `cave update:
cave-release-check.timer renewed: …` in its output and the journal. The nightly update that
installs this release runs the release before's code, which cannot do it; the recovery that its
unit runs right after it is this release's, and renews it then. Until then the earlier timer counts
as up to date: the button stays `ready`, and the check runs hourly by day as before. Nothing for
you to run. A timer file changed by hand, or a link, is left as it is: `cave status` then says
`Install button: NOT SET UP: cave-release-check.timer out of date`, and `sudo
/opt/cave/scripts/provision-host.sh` installs the release's. A run that finds an interrupted
update or restore to finish renews nothing: its recovery may return to the release before, whose
button would find the new file out of date; the first run after the recovery renews it. A renewal
that fails is a warning and changes nothing else. If `systemctl daemon-reload` fails after the
file was replaced, the warning says so: systemd keeps running the earlier schedule until it reloads
its units (at the next boot, with `sudo systemctl daemon-reload`, or with `provision-host.sh`),
and the button counts the file as the release's meanwhile.

**Install.** Home Assistant writes the request for the release it shows and waits up to 60 seconds
for the server to take it, and up to 150 seconds more while the server runs a check, which it
finishes before it takes the next request. The server then refuses it if it breaks a rule below; waits for the
lock, at most 30 minutes, while a backup, `apply` or another command holds it (the entry says
`waits for a backup`); and updates exactly as `sudo ./cave update` does, whatever
`CAVE_AUTO_UPDATE` says, if the release is still the one it would choose. If a newer release has
appeared since the button was shown, nothing is installed and the newer one is offered: press
Install again, at once (below). Every outcome of a request the server accepted is a notification (a refused
request is an error in Home Assistant's dialog instead), `Not updated: Home Assistant asked for …`
included (the release is installed already, failed before, or is no longer the newest),
because someone pressed and waits; a rollback also sends its alert. While the update runs, the
entry shows its stage and a bar that moves with the time the steps usually take. During the
switch Home Assistant is stopped if the release changes what it runs, and the dialog says beforehand whether it does, in its summary and right after the first line
of the notes ([What an update restarts](#what-an-update-restarts)); if it does, the page loses its
connection for about a minute and reconnects by itself. A request
run that is killed, or cut off by a power cut, is ended by the recovery that follows it (or by the
next boot's): the entry says `Install of v… at … was interrupted`, and Install can be pressed again
at once.

Only administrators can press Install, but an automation or a script an administrator made that
calls `update.install` runs for whoever starts it, a user who is not an administrator included
(from a dashboard button, for example). Make one only if everyone who can start it may install.

**The 5 minutes between installs** keep a request that is repeated, by a person, an automation or
a file that something in the Home Assistant container forged, from stopping Home Assistant more
than once in 5 minutes: every install that goes on past the choice of the release exports it,
pulls its images, checks it and switches, or tries to, and each switch stops the stack for
minutes. A press that ended with nothing changed does not count: when the newer release had
appeared, or the release was installed already, failed or was withdrawn meanwhile (`Not updated:
Home Assistant asked for …`). Such a run pulled nothing and touched nothing, so pressing Install
for what the entry offers then works at once; the 5 minutes still count from the last install that
did go on, and the journal says `the install request changed nothing and does not count for the 5
minutes between installs`. A press whose wait for the lock ran out does count, but it was accepted
30 minutes before, so pressing again works at once too. A failed fetch still counts. And a request for a release older than one the server has fetched and would
choose instead is refused when it is taken (`a newer release is offered now`), before it waits
or fetches, so that a repeated request costs no more than one fetch for each release that
appears.

**What a request must be.** The server refuses anything else, and the last request and the journal
say `Request refused: <rule>. Nothing was done.`, with the rule in these words, never the
request's content:

* `it was a symbolic link, not a regular file` (or `a FIFO`, `a character device`, `a block
  device`, `a socket`, `a directory`): only a regular file is opened; anything else is removed,
  a directory however deep. What cannot be removed is said in the journal (`What was taken could
  not all be removed …`) and left in `.cave/ops/taken/`; the next request tries again.
  `it was replaced between being looked at and being opened`: what was opened is checked again,
  and read only if it is the regular file that was looked at.
* `it was larger than 1 KiB`, `it was not UTF-8`, `it was nested too deeply`, `a key occurred
  twice`, `it contained NaN or Infinity`, `it was not JSON`, `it was not one JSON object`.
* `its keys were not exactly format, kind, release, id, requested_at and user`, `its format was
  not the JSON integer 1`, `its kind was neither install nor check`, `its release was not a whole
  release tag`, `a check names no release`, `its id was not 32 lower-case hexadecimal characters`,
  `its time was not ISO 8601 with a UTC offset`, `its user was neither null nor a Home Assistant
  user id`.
* `its id was taken in the last 11 minutes`: a request is taken once (its time may be a minute
  ahead, so it is not too old until 11 minutes after it was taken).
* `it was older than 10 minutes`, `its time was more than a minute ahead of the server's clock`:
  a request left while the path unit was stopped is never carried out later.
* `it came less than 5 minutes after the last install the server accepted`, `it came less than a
  minute after the last check ended`.
* `its release is not newer than the installed one`, `its release failed before and is skipped`
  (it stays for `sudo ./cave update --force`), `its release is not a release on main that is
  listed here`, `its release could not be compared with the releases listed here`, `a newer
  release is offered now` (the server has fetched a newer one since the entry showed this one;
  the entry offers it now), `another release has to be installed before it` ([one that must not be
  jumped over](#when-a-change-needs-two-releases), which the entry offers now, or which failed here), `a release that must not be jumped over failed, and the
  installed one is not healthy`: compared with the tags the server has fetched, when the request is
  taken, before it waits for the lock.

**Check for updates** is refused while a request waits or the button is not set up, at most once a
minute counted from the end of the last check, and skipped without a word while an update runs or
an install waits for the lock (its end writes the release file anyway). The server starts
`cave-release-check.service`, and the entry then says `Checked at …: v… is available` or `no newer
release`, `the server was busy` (an update, backup or restore held the lock, or an interrupted
update or an unfinished restore comes first), that the check failed (no internet, or it took
longer than 90 seconds) or that it was interrupted (the request service was killed). Every user may check; only administrators may install, skip, or read the
full release notes.

**Skip** in Home Assistant hides an offered release in Home Assistant only. While automatic updates
are on, Home Assistant offers no Skip, because the nightly update installs the release anyway;
with `CAVE_AUTO_UPDATE=0`, a skipped release is still offered by the server, and `sudo ./cave
update` still installs it.

**When the button is not set up.** A server provisioned before this release gets the integration
with its next update, but not the units, and Docker makes the two directories as root's. Every
run of `sudo ./cave update` and the nightly one put the directories right (keeping them the same
directories, which the running container holds) and say what else is missing, once per installed
release as a notification: `The Install button in Home Assistant is not set up: …`. `cave status`
says it on its line `Install button:`, and Home Assistant in the entry's summary and as a repair
(Settings › Repairs); Install and Check for updates are refused at once. Run:

```sh
sudo /opt/cave/scripts/provision-host.sh
```

The same after `sudo ./cave restore … --data DIR`: the path unit still watches the old state
directory, which the provisioning changes. The repair goes away within a minute, once the release
file says `ready`.

**Install fails after 60 seconds** with `The server did not take the request within 60 seconds, so
nothing will be installed. Its path unit cave-update-request.path is missing or stopped`: Home
Assistant took its request back, so nothing is installed later. `systemctl status
cave-update-request.path` shows why (stopped by hand, or stopped by systemd after too many starts
in a minute); `sudo /opt/cave/scripts/provision-host.sh` starts it again.

**`cave status`** shows three lines for it, and a fourth while a request waits to be taken:

```text
Available:    v2026.12.04.1, which Install in Home Assistant installs; checked 2026-12-04T09:00:12+00:00
Install button: ready
Request:      one waits for cave-update-request.path to take it
Last request: 2026-12-04T09:01:30+00:00: install of v2026.12.04.1, installed. Installed v2026.12.04.1 (was v2026.12.03.1); …
```

Neither changes its exit status: a button that is not set up leaves the home as healthy as
before. `journalctl -u cave-update-request.service` shows every request (accepted, from which
Home Assistant user or automation, or refused and why), `journalctl -u cave-release-check.service`
every check.

## What to do

### A part of the stored state could not be read

Home Assistant shows the repair notice "A part of the stored state could not be read" of Cave
Heating, Cave Costs, Cave Cooling or Cave Garage (`stored_state_unreadable`, concept section 11,
"Stored state the code cannot read"). The integration runs; the part it names started anew, as at
its first start (the garage door's state stands as the door's problem instead). Causes: a way back to
an older release that meets a file a newer one wrote, a damaged file, a date stored while the clock
was far off. The stack stays healthy, and the notice goes away at the next start that reads
everything.

The file that held the part is kept, its bytes unchanged, beside it in
`/var/lib/cave/homeassistant/.storage/` as `<file>.unreadable-<UTC time>`, for example
`cave_costs.readings.unreadable-20261215T131500.123456Z`: once per file and start of Home
Assistant, written before the integration writes the file again, with the file's permission bits.
The new copy always stays; of the earlier copies of the same file, the newest two by name stay, so
a copy made while the clock was ahead never removes the new one. The notice and the log name it
once it is written (or say that no copy could be kept, and the log why). The backups of the
nights before hold the file as well.

A copy is worth bringing back only to a release that can read it, for example after the newer
release that wrote it is installed again; on the release that could not read it, the same part
starts anew again. Stop the stack, copy it over the file as root, keeping its owner and mode, and
start the stack:

```sh
sudo -u cave ./cave down
sudo cp -p /var/lib/cave/homeassistant/.storage/cave_costs.readings.unreadable-20261215T131500.123456Z \
  /var/lib/cave/homeassistant/.storage/cave_costs.readings
sudo -u cave ./cave up
```

Stopped, Home Assistant writes its files one last time; the copy goes over them after that, so
nothing overwrites it before the start reads it.

### A part of the heating keeps failing

Home Assistant shows the repair notice "Parts of the heating keep failing" (`feature_failing`,
concept section 11). An error inside Cave Heating has kept the parts it names from working for at
least ten minutes; they stand still, and everything else goes on: the schedules, hand changes, the
window contacts and the other features. The stack stays healthy, so an update that brought the
error is not undone. While the presence is among them, somebody counts as home: nothing is set back
when everybody leaves, unless the home is set to away by hand. The rest of the home believes it
too: the cameras' automatic detection is off while you are out, no lamp of the lived-in look goes
on, and the cooling runs as if somebody were home. A room among them keeps what its thermostats
were sent last, and its problem sensor is on.

The notice goes away by itself when all of it works again. If it stays, restart Home Assistant
(`sudo -u cave ./cave restart homeassistant`). If it comes back, the log says what failed, once for
each part:

```sh
sudo -u cave ./cave logs --tail all homeassistant | grep -A 30 'custom_components.cave_heating'
```

Report it with those lines, after taking out names of the home; the error is in the code, not in
your files. Until a release fixes it, the feature can be left out of `heating.yaml`
(`sudo -u cave ./cave apply`).

### A calendar of the heating cannot be read

Home Assistant shows the repair notice "A calendar of the heating cannot be read" (`calendar_unread`,
concept section 5.4). The holiday calendar or the calendar of the public holidays has not answered for
at least a day; the notice names it and says since about when. The heating goes on with what it last
read from it: a holiday that was changed or deleted there since still acts as it was, and a new one
is not seen. The holiday set on the dashboard and the switches for a day off work as before, the stack
stays healthy, and no message goes to a phone.

1. Open the calendar in Home Assistant. If it shows no entries or is unavailable, look at its
   integration under Settings, Devices & services: a calendar kept at a provider needs the internet,
   and a login that is still valid.
2. If a holiday begins meanwhile that no longer applies, end it on the heating dashboard under "More".
   One that is missing can be set there.
3. To do without the calendar, take it out of `heating.yaml` and run `sudo -u cave ./cave apply`. What
   was read from it is then forgotten.

The notice goes away by itself with the next successful reading, at most a quarter of an hour after
the calendar answers again. A restart of the server does not begin the day anew, unless the calendar
has failed for less than an hour then.

### A device is blocked after wrong passwords

With a limit set for wrong logins ([the checklist](hardware-acceptance.md#security)), Home Assistant
answers a blocked address with "403: Forbidden", also on the right password, and the notification
"Banning IP address" names it. The block does not end by itself. Look first which device it is: an
old login stored in an app counts like a wrong password. Then delete the address with its line
`banned_at` from the list, or the whole file if nothing else is in it, and restart:

```sh
sudo nano /var/lib/cave/homeassistant/ip_bans.yaml
cd /opt/cave
sudo -u cave ./cave restart homeassistant
```

If the list holds `127.0.0.1`, the server has blocked itself: the script token was deleted or
revoked in Home Assistant, and the stack shows as not healthy. Take the address off the list, and
remove the old token before the restart, or the restart's own health check gets the server blocked
again:

```sh
sudo nano /var/lib/cave/homeassistant/ip_bans.yaml
sudo rm /var/lib/cave/homeassistant/.cave/token
cd /opt/cave
sudo -u cave ./cave restart homeassistant
sudo -u cave ./cave bootstrap
```

The last command makes a new token. It logs in with the owner's password from `.env` and cannot
answer a second factor: if the owner has one, switch it off in the owner's profile for this run and
set it up again afterwards.

### The running stack is not healthy

Find out why: `sudo -u cave ./cave status`, `sudo -u cave ./cave ps`, `sudo -u cave ./cave logs --tail 100
homeassistant`. Often `sudo -u cave ./cave up` fixes it. If the release itself is the
cause, see [The installed release does not work](#the-installed-release-does-not-work).

An update looks at two levels. What the heating needs: the containers, Home Assistant, and
`cave_heating` with its applied file. And the rest: each optional file with its integration, and
the allocators' radio. `status` and the watch call the stack not healthy for either; for an update
only the first level decides, and of the second what was in order before it. A receiver whose
service does not start at all never decides.

`cave up` and a restore start the same way as an update: what the heating needs first, then the
receiver by itself. `./cave up` ends with exit status 1 when that one does not start, and the rest
runs.

`Home Assistant's config entry of cave_heating is setup_error, not loaded` (or `cave_costs`,
`cave_garage`, `cave_cooling`, or another state than `setup_error`) means that Home Assistant runs
but the integration did not start: no room is controlled (or nothing of the costs, the door or the
cooling). Home Assistant shows it under Settings, Devices & services, and its log says why:
`sudo -u cave ./cave logs --tail 200 homeassistant | grep -i cave_`. `setup_retry` and
`setup_in_progress` can pass by themselves; `setup_error` and `migration_error` need the cause
fixed. An entry disabled under Settings, Devices & services reads `not_loaded` and counts as not
loaded until it is enabled there again. `Home Assistant has not set up cave_heating: it has no
config entry of it` means the entry is missing altogether, for example deleted in the UI: the
integration creates it again at Home Assistant's next start, so restart it:
`sudo -u cave ./cave restart homeassistant`.

`cave_heating refused its applied file cave/.applied/heating.yaml: Home Assistant's repair notice
of it says why` (or `cave_costs`, `cave_garage`, `cave_cooling` with their file) means that Home
Assistant runs and the integration is loaded, but without what the applied copy configures: the
heating without rooms, or nothing of the costs, the door or the cooling. When a reload refused the
copy (`./cave apply` then said "reload refused"), the heating keeps the rooms of the copy before
until Home Assistant restarts. Settings, Repairs names each problem of the file. Fix the edited
file (`/var/lib/cave/homeassistant/cave/heating.yaml`, or `costs.yaml`, `garage.yaml`,
`cooling.yaml`, `laundry.yaml` next to it) and run `sudo -u cave ./cave apply`, which validates it, shows any
problem left, stores it as the applied copy and reloads the integration; the notice goes away and
the stack is healthy again. If `./cave apply` finds no problem in the file but the integration
refuses it again, the release's validator and its integration disagree: that is a bug, please
report it. In the message of a failed update it means that the new release
refused the copy the previous one took, although its validator had accepted it before the
install, and the update rolled back to the previous release.

``cave_heating has no applied file cave/.applied/heating.yaml, so the heating runs no room: run
`sudo -u cave ./cave apply`, or restore the file from a backup`` means that Home Assistant runs
and `cave_heating` is loaded, but found no applied copy when it started, so it controls no room;
Settings, Repairs shows the same notice. `./cave init` writes that copy and `./cave apply`
replaces it, so it was removed by hand or lost. A backup holds the state as it was when it was
taken: one taken after the copy was lost does not have it either, and restoring it gives this
message. Run
`sudo -u cave ./cave apply`: it validates the edited `/var/lib/cave/homeassistant/cave/heating.yaml`,
stores it as the applied copy and reloads the heating; the notice goes away and the stack is
healthy again. If the edited file is gone as well, take it first from the newest backup that
still holds it (in `CAVE_BACKUP_DIR`, `/var/backups/cave` by default; `sudo tar -tzf <archive>
data/homeassistant/cave/heating.yaml` names the file only if the archive has it); `sudo -v` asks
for the password once, so that
the two `sudo` of the pipe do not both ask for it at the same time:
`sudo -v && sudo tar -xzOf /var/backups/cave/<archive> data/homeassistant/cave/heating.yaml |
sudo -u cave tee /var/lib/cave/homeassistant/cave/heating.yaml >/dev/null`, then run
`sudo -u cave ./cave apply`. `./cave status` and an update that refuses report this message, the end of a restore
names it, and the watch alerts "the stack is not healthy". A copy removed while Home Assistant
runs is noticed at its next start; until then the heating keeps its rooms, and an update refuses
with ``Not updating to v…: /var/lib/cave/homeassistant/cave/.applied/heating.yaml does not exist.
Run `sudo -u cave ./cave apply`. Nothing was changed.``

### The installed release does not work

A release was healthy when it was installed and is not any more: a fault that shows at the next
restart, on a date or with a stored value; or the notification says that a newer release did not
repair it.

* **A newer release repairs it, by itself.** The next night, or Install in Home Assistant, or
  `sudo ./cave update`, installs a newer release over one that is not healthy, with the same checks,
  the same snapshot and the same way back as always; the whole stack restarts. If the new release is
  not healthy either, everything is put back as it was before (`an update did not repair the
  stack`), and it is not tried again every night: while the installed release is not healthy, only
  a release newer than the failed one is tried. Once the installed release is healthy again, the
  failed one gets one more try, because its failure said little about it: the next night, or by
  Install, which offers it again, also with automatic updates off. `sudo ./cave update
  --force` tries the newest at once.
* **Or go back to the release before it**, when there is no newer one or you do not want to wait:

  1. `sudo ./cave update --back` says which release that is and what the two choices below mean,
     and changes nothing.
  2. `sudo ./cave update --back --state keep` goes back with today's state: history, settings and
     learnt values stay. The older release checks the configuration first, as an update does, and
     nothing changes when it cannot read what the newer one has written. That includes the
     recorder's database: a newer Home Assistant may have raised its schema, and an older one then
     runs, looks healthy and records nothing. So the number of the schema is compared (on a copy,
     by a process without root), and a newer one is refused with the advice to take `--state
     snapshot`. Take this one first.
  3. `sudo ./cave update --back --state snapshot` puts back the state from before the update
     instead, from the snapshot the update took. What was recorded, learnt or changed since then
     is gone from the running system. When the update restarted Home Assistant alone, the snapshot
     holds its state alone, and the broker's stays; the first step names what it holds.

  Either way the whole stack stops for a few minutes, a snapshot of today's state is taken first
  and kept, and when the older release does not become healthy, the installed one runs again with
  the state it had. If that failed with `--state snapshot`, the snapshot from before the update is
  used up, and only `--state keep` and a backup are left.

  Afterwards the release you left, and any between the two, is skipped: neither the nightly update
  nor the Install button brings it back; a release newer than it is installed as always, unless you
  left [one that must not be jumped over](#when-a-change-needs-two-releases). `cave
  status` lists it under `Failed`. One step back is possible, not two. `cave status` may say
  afterwards that installed units differ from the checkout's: [The host's files](#the-hosts-files).

  It is refused, with the reason, when it is not known which release the installed one came from,
  when that release's images are gone and cannot be downloaded, or, with `--state snapshot`, when
  the snapshot is no longer there or whole (the two newest are kept; `cave restore` puts back a
  backup). `sudo ./cave update --back` works also when the stack was stopped, and starts it. A
  withdrawn release whose tag is gone can be left like any other: the snapshot is found by the
  commits it was taken between.
* **A fault outside the release** (the network, the thermostats' box, a full disk, a token) is
  repaired by no release: [The running stack is not healthy](#the-running-stack-is-not-healthy).

### Local changes

`/opt/cave` must stay exactly as released, because an update replaces it. See what was changed
with `sudo -u cave git -C /opt/cave status`, and undo it with
`sudo -u cave git -C /opt/cave checkout -- .` (local settings belong in `.env` or
`compose.override.yaml`, which Git ignores).

### The rollback is not healthy

The previous release runs again with the state from just before the update, and is still not
healthy. Look at the logs: `sudo -u cave ./cave logs --tail 200 homeassistant`. A restart may be
enough: `sudo -u cave ./cave up`. If it was healthy before the update and is not now, put back the
last backup (it was taken an hour before the update): see [Restoring](#restoring-a-backup).

### Nothing is running

Home Assistant is not controlling the heating. The thermostats keep their last setpoint and
their own frost protection, and can be set by hand on the device. If the message also says that
the snapshot was NOT put back, the state is the one the failed release left behind (its database
may be migrated); the way back is then tried again by itself, see the row "The way back is tried
again" above. Then:

1. `sudo ./cave update --recover` and watch what it says. When something ran before the update,
   the update is still recorded as in flight, also when it was to repair a release that was not
   healthy: this tries the way back again, which starts the stack (`cave up` refuses until the
   update is finished). When it says `nothing to recover`, nothing ran before the update either:
   `sudo -u cave ./cave up`. `sudo systemctl status docker` if Docker itself is the problem; a
   reboot often helps (`sudo reboot`; the recovery runs at boot).

   When the installed release does not start at all, another one may: `sudo ./cave update` tries
   the way back once more and then a newer release, as every night does, and `sudo ./cave update
   --back` goes to the one before.
2. `sudo -u cave ./cave status` and `sudo -u cave ./cave logs --tail 200`.
3. If the state is damaged, put back the last backup: [Restoring](#restoring-a-backup).

### The way back was not clean

The message names what failed:

* **"the containers could not be stopped … the snapshot was NOT put back"**, **"the snapshot … could
  not be put back"**: the previous release runs on the state that the failed release left behind
  (Home Assistant may have migrated its database). Putting it back only renames files, so this is
  rare; the message names the error. When all is in order all the same, you decide
  ([Your decision](#your-decision)); otherwise every run tries it again.
* **"the previous release … could not be checked out"**: whatever is checked out was started.
  `sudo -u cave git -C /opt/cave status` shows what. If Git complains about `index.lock`, remove
  `/opt/cave/.git/index.lock` (no other Git may be running); then
  `sudo -u cave git -C /opt/cave checkout --force --detach <previous release>` and
  `sudo -u cave ./cave up` finish the job.

**Putting a snapshot back by hand**, only if the automatic way back keeps failing. The snapshot's
`data/` is a copy of the parts of `/var/lib/cave` that the update stopped, from just before the
switch: all of it when the whole stack restarted, else the parts of the services it restarted
(listed under `copied` in its `snapshot.json`; the others kept running and their parts are
current). Move, do not copy: it is on the same disk, so moving needs no free space, which is
often what is missing.

```sh
cd /opt/cave
sudo systemctl stop cave-update.timer
sudo -u cave ./cave down
S=/var/lib/cave/.cave/ops/snapshots/<name>/data      # sudo ls /var/lib/cave/.cave/ops/snapshots
B=/var/lib/cave/.cave/ops/broken                     # same disk as the state
sudo mkdir -p "$B/.cave"
for e in homeassistant zigbee2mqtt mosquitto .cave/mqtt-credentials; do   # those that exist in $S
  sudo mv "/var/lib/cave/$e" "$B/$e"; sudo mv "$S/$e" "/var/lib/cave/$e"
done
sudo -u cave git checkout --force --detach <the commit or release named before "-to-" in the snapshot name>
# forget the update in flight, but keep the record of failed releases:
sudo python3 -c 'import json; p="/var/lib/cave/.cave/ops/update.json"; d=json.load(open(p)); d["switch"]=None; json.dump(d, open(p, "w"), indent=2)'
sudo -u cave ./cave up
sudo systemctl start cave-update.timer               # delete $B once everything works
```

### Your decision

The previous release runs in order on the state the failed release left behind, and learns: no run
replaces that state by itself, also not once the snapshot can be put back. Backups go on, because
what runs is a whole home, and `apply`, `up`, `restart` and `bootstrap` work. Nothing is installed
or looked for until you have chosen (after three days `cave watch` says that as well), and nothing
is repaired by itself either: a service that stops meanwhile is alerted, and `sudo -u cave ./cave
up` starts it. `sudo ./cave update --back` says the same:

* `sudo ./cave update --back --state keep` keeps today's state and ends the update. Nothing is
  stopped. This is right when the home works. The snapshot stays like that of any update.
* `sudo ./cave update --back --state snapshot` stops the stack and puts the state from before the
  update back. What it replaces is kept as a snapshot, which the message names; without room to begin
  one, nothing is stopped and the command says why. When the old state cannot be put back,
  today's stays and you are asked again.

### Giving up on a way back

When a service that is waited for will not come back, take it out of `COMPOSE_PROFILES`, and
`sudo ./cave update --recover` ends the wait. When a way back that every run repeats keeps
failing, put the state right by hand (above), then forget the update in flight with the `python3`
line in that recipe; it keeps the record of failed releases.

### Interrupted updates

If the server loses power, or the update is killed, the update record says how far it got. The
next run finishes the job: `cave-recover.service` at boot, the update service itself when it
stops for any reason, or any later `cave update`. `sudo ./cave update --recover` does it by hand.
A dropped SSH connection does not interrupt an update
([When the SSH connection drops](#when-the-ssh-connection-drops)).

Every state an update in flight can be in, the first that fits; "in order" means that every service
that ran before the update runs and nothing the heating needs is wrong:

| What the next run finds | What it does | What is told | Who ends it |
|---|---|---|---|
| Cut off before the snapshot was complete; all is still in order | Records the end. Stops nothing, however often it runs while the disk is full | Not updated | The run |
| Cut off there, the stack or some services stopped | Removes the partial snapshot, starts the previous release, waits for healthy. The release is not marked as failed | Not updated | The run |
| The new release had passed its health check and is checked out (the mark `proven-healthy` beside the record names it), only its end is not recorded | Records it as installed and makes the dashboard. Stops nothing; what is wrong by now, or edited, stays and is told as after any install | Installed | The run |
| Cut off during a switch that restarts nothing; all in order | Checks out the previous release. Stops nothing | Rolled back | The run |
| Cut off before the health check had passed; the snapshot cannot be read, and the new release runs in order | Gives it the health check now. Stops nothing | Installed, with the reason | The run |
| The state and the release are back; the start was cut off | Starts what does not run, by itself | Rolled back | The run |
| **Waits for you:** the previous release is checked out and all is in order, but the snapshot is not back (a run has ended so, also when a full disk kept that from the record) | Stops nothing | Once when it begins (each time while the disk is full), once when it ends | You: [Your decision](#your-decision) |
| Any other cut-off after the snapshot, also one while rolling back | The full rollback: stop, put back the snapshot, remove Git's stale lock files, check out exactly the previous release, start, wait. The state it replaces is kept as a snapshot if there is room. The release is marked as failed; `--force` tries it again | Rolled back | The run |
| **Waits for a service:** the state and the release are back; a run has ended, and one service does not start | `--recover`: nothing, until its device is there again or another service is lost. Each night: one try, then a look for a newer release. Nothing after `cave down` | Once when it begins, once when it ends | The service that starts, or you take it out of `COMPOSE_PROFILES` |
| The state and the release are back; a run has ended, and nothing runs | Starts the stack, at every run | Every time | The start |
| A run has ended with the snapshot not back, and not in order | The full rollback again, at every run; when the snapshot cannot be read, or there is no room to keep today's state first, only what does not run is started | Every time | The rollback, or [you](#giving-up-on-a-way-back) |

The full rollback removes a file the new release added only if its content is the release's own;
anything else, such as a file of yours at that path, is left in place and named in the message. When
putting the snapshot back fails half-way, what that run moved goes back too, so that the state is not
left mixed. The mark is a symbolic link, which needs no room on a full disk; where not even that can
be made, the release goes back like any that was cut off. An update cut off after its end was
recorded is installed, and the next run makes the dashboard.

**A cut while the release's files are written.** Git writes them one after the other, so a power cut
in that second or two leaves files of both releases in `/opt/cave`, and most of `cave` cannot start. The
update therefore leaves a mark, `/opt/cave/.git/cave-checkout`, from before the first file until all
are on the disk; the script `cave` itself follows in one step after that. Every `cave` command looks for it first, before it loads anything else. When it is
there and no update is at work, `cave` makes `/opt/cave` the release from before again and says so:

```text
cave: a change of the release was cut off (killed, or a power cut). Finishing it ...
cave: the checkout is 0123456789ab again, the release from before: 12 files put back, 3 of the other release removed.
```

At boot the recovery is the first to do so, or the watch; the recovery then goes on as the table
says. No container is stopped or started for it, and files of yours are left alone, with one
exception: an untracked file at a path where the new release has one is taken for a half-written file of
that release when it is empty or holds nothing but the beginning of it. While an update is writing,
another command waits for it: `cave update` up to ten minutes, any other (and `cave update --check`) up to
30 seconds. If it says `the checkout could not be made
whole`, the reason follows; the mark stays, and the next command tries again. By hand, `/opt/cave/.git/cave-checkout`
names the release from before (its first word) and the other one (its second). Git's index goes first, since
a cut can leave it such that `git checkout` refuses or passes over `cave`. `git read-tree` writes it anew for
the other release, so that the checkout removes the files that only that one has. Remove the mark afterwards,
whichever release you check out. A file of yours at a path that only the other release has is removed too: copy
it away first.

```bash
sudo rm -f /opt/cave/.git/index /opt/cave/.git/index.lock /opt/cave/.git/HEAD.lock
sudo -u cave git -C /opt/cave read-tree "$(cut -d ' ' -f 2 /opt/cave/.git/cave-checkout)"
sudo -u cave git -C /opt/cave checkout --force --detach "$(cut -d ' ' -f 1 /opt/cave/.git/cave-checkout)"
sudo rm /opt/cave/.git/cave-checkout
sudo ./cave update --recover
```

An update from a release that does not have this step yet leaves no mark: cut off in that second, it needs
the same by hand, with the names of the two releases. Git leaves its lock file, and would refuse without
the first line:

```bash
sudo rm -f /opt/cave/.git/index /opt/cave/.git/index.lock /opt/cave/.git/HEAD.lock
sudo -u cave git -C /opt/cave read-tree <the new release>
sudo -u cave git -C /opt/cave checkout --force --detach <the release that was installed>
sudo ./cave update --recover
```

**Rare cases that no run puts right by itself:**

- The power fails while a snapshot is being put back, and the next try fails on the disk: the state
  is then partly the old and partly the new release's, and `--back --state snapshot` can no longer
  succeed. Both states are still in listed snapshots. Restore a backup
  ([Restoring](#restoring-a-backup)). Until then further runs may stop and start a stack that is
  not healthy.
- Docker refuses to stop the stack and the run is killed right after that: the new release's
  containers may still run while you are asked, and the message names the previous one. Look at the
  age (`CREATED`) in `sudo docker ps` before you decide: every start makes the containers anew, so
  those made when the update started the new release are still the new release's. The next
  `cave up` starts the previous release on the state of the new one.
- Several cut-off updates in a row push the snapshot of the installed release out of the two that
  are kept. `--state keep` and the backups remain.

In the two rows that wait, the state is a running home's: backups are made, and `apply`, `up`,
`restart` and `bootstrap` run, since no run puts anything back over a change by itself; `up` and
`restart` leave out the service that cannot start, or start each by itself. In the others no backup
is made, so that a half-switched state is never archived, and these commands refuse (`Not
started: …`): `sudo ./cave update --recover` finishes the update and starts the stack.
A restore, on the other hand, supersedes an interrupted update: see
[Restoring](#restoring-a-backup). The lock is released by the operating system when its holder dies, so a lock file left
behind blocks nothing.

## What the database holds

Home Assistant's database is `/var/lib/cave/homeassistant/home-assistant_v2.db`, and every backup
archive holds a copy of it. `homeassistant/configuration.yaml` says what is recorded, each setting
with its reason; `homeassistant/packages/cave_history.yaml` thins it.

| What | How long |
|---|---|
| Measured numbers: every sensor with a state class, and the mould risk sensors | 30 days |
| Every other recorded state, the events and the logbook, `climate.cave_<room>` among them | 90 days |
| Hourly long-term statistics | for good |
| Cameras, trackers (`device_tracker`), media players, remotes, `notify` entities (only the time of their last message), to-do lists and calendars, radio quality, the router's throughput, "Last seen" sensors | not recorded |

The automation "Cave: thin the history" runs at 04:05 every night, before Home Assistant's own
purge. A night missed is made up the next. After the server's clock was put back, both wait until
the clock has caught up with the time it had reached (issue #255), and the nights until then are
made up the same way. Switched off, everything stays 90 days. The database
file itself shrinks only when Home Assistant repacks it, after the purge of the second Sunday of
each month.

**A database from before this release** needs nothing done. The first night removes the rows of
what is no longer recorded, and numbers older than 30 days; hourly statistics stay. The rest ages
out, so the database is above its later size for up to 90 days. To thin the room thermostats' old
history at once, call the action under Developer tools › Actions:

```yaml
action: recorder.purge_entities
data:
  entity_globs:
    - climate.cave_*
  keep_days: 30
```

It costs the targets, modes and actions of the room thermostats (and of
`climate.cave_cooling_<room>`) older than 30 days; the reasons and windows stay. It cannot be
undone, except from a backup.

**After going back to an older release** the older one reads the same database and keeps
everything for 90 days again.

## Backups

`cave-backup.timer` runs `cave backup` at 02:30. It archives `/var/lib/cave` (without the update's
own snapshots), `.env` and, where there is one, `/opt/cave/compose.override.yaml` (the local Compose
override, for a USB coordinator or Bluetooth) into `CAVE_BACKUP_DIR` (default `/var/backups/cave`) as
`cave-backup-YYYYMMDDTHHMMSSZ.tar.gz`, mode 0600, because it holds every password. `.env` must be
a regular file; a link is not followed, and the backup fails and says so. Nothing is
stopped: Home Assistant's database (and any other SQLite database in the state) is copied with
SQLite's `VACUUM INTO`, which gives a consistent copy without the unused pages while Home
Assistant writes (where that does not work, with SQLite's online backup), and the copy is checked
before it goes into the archive. A database that cannot be read either way (a damaged one) is
archived as it is and named in the notification, so that it cannot stop the
backup of everything else. The backup runs as root, but SQLite does not: root only copies the
bytes of the database's files, while it holds the locks of a reader, and a process of its own
makes and checks the copy, as the user `nobody`, without capabilities, without the network and
with nothing but a new directory in `CAVE_BACKUP_DIR` for its whole file system. Home Assistant can
write, stop and start meanwhile, also for the first time after a power cut: what it does to put its
database right is left to it, and a copy it got in the way of is made anew. When that process
cannot be started (`The backup failed: the databases can only be copied by a process without root
…`), there is no backup, and root does not do it instead: `unshare`, `setpriv` and `timeout` of
Debian's `util-linux` and `coreutils` are what it needs. It has 30 minutes for a database; one it
has not finished then is archived as it is. Other files are copied as they are at that moment. The database
holds the last 90 days of states, measured numbers for 30 days ([what the database holds](#what-the-database-holds)), the
home's mode, the holiday mode and, where `presence` is configured, who was at home among them: every archive kept,
and every copy in `CAVE_BACKUP_COPY_TO`, holds them too, so keep the archives where only you can
read them.

| `.env` | Meaning |
|---|---|
| `CAVE_BACKUP_DIR` | Where the archives go: an absolute path (a `~` would be root's home for the backup and the service user's for `cave watch`). Created if missing. |
| `CAVE_BACKUP_KEEP` | The newest archive of each of the last so many days that have one is kept (default 14, at least 1). |
| `CAVE_BACKUP_KEEP_WEEKS` | And of each of the last so many calendar (ISO) weeks (default 4; 0: none). |
| `CAVE_BACKUP_KEEP_MONTHS` | And of each of the last so many calendar months (default 3; 0: none). |
| `CAVE_BACKUP_COPY_TO` | Optional second directory, for example storage on the FRITZ!Box mounted at `/mnt/fritz`. Each archive is copied there, and the same rules apply there for themselves. It is never created: a path that does not exist fails the copy. A mount point that is there with nothing mounted on it is a directory, so the copy is then made on the local disk, with a warning (below). |

### Which archives are kept, and room for new ones

The archives are rolling. With the defaults that is up to about 19 at each place: the last 14
days, then one a week for four weeks and one a month for three months, of which the newest
overlap with the days. Days, weeks and months are UTC's, read from the archive's name. Kept in
any case are the archive just written, every archive whose file was written within the last 7
days (so that one you fetched is there when you want to restore it) and the newest archive in
which every database could be read, because a damaged database that lies in the state is in every
later one. A name dated ahead of the server's clock is kept and counts for no day, week or month,
and after a gap of more than 45 days between the two newest archives these rules delete nothing
(making room for a new archive still may, below). Only
regular files named `cave-backup-<time>.tar.gz` are touched.

**An archive dated ahead is kept longer than newer ones that are dated right, and that is meant**
(issue #255). Its date says nothing about its age, so it could be the only copy of what it holds,
and keeping it costs only room. The same holds when room is made: it goes last. From its date on it
counts as any other archive of that date, so it can take that day's, week's or month's place from a
rightly dated one of an earlier time of that day, week or month. Remove it by hand once you know
that you do not need it.

A new archive is read back from the disk to its end before it gets its name, and the copy at the
second place is compared with it; only then are old ones deleted there.

Before writing, `cave backup` removes what a killed backup left (`.cave-backup-*.partial`,
`.cave-backup-spool-*`) and looks at the free space. In `CAVE_BACKUP_DIR` it asks for the newest
archive's size and a quarter, what the state has grown since, twice the largest database (its files
and the copy made of them) and 256 MB; at
the second place for the new archive's size and 256 MB. If that is not free, it deletes one
archive at a time until it is: first what the rules above do not keep, then what they keep, the
oldest first, then those written within the last 7 days, those dated ahead last. It never deletes
the three newest it keeps, nor the newest in which every database could be read, and deletes
nothing before one of those three was read through and found whole. If deleting all it may would
not be enough, it deletes nothing, writes no archive there and says so; the other place is served
all the same. When something that would have been kept went, the notification and `cave status`
say how many archives are left and that room was the reason. When that is fewer than the run
before left, or than there were at the start of this one, the alert `archives deleted for room`
goes to `CAVE_ALERT_URL` too.

Where a deleted archive does not give its space back (snapshots of the file system), `cave backup`
waits up to a minute for it, then stops: it deletes nothing more there for room until as much is
free as it names, and says so every night. Before each deletion it records that in
`.cave/backup.json`; where it cannot, it deletes nothing for room.

`cave status` shows the free space of the state's disk and of both places (`Free space`), and
`cave watch` alerts once when the disk of the state or of `CAVE_BACKUP_DIR` has had less free
than twice the state's size and 1 GB for an hour.

**The second place.**

* Two homes must not share one directory for their copies: the archives' names are alike, so each
  would delete the other's by its own rules.
* A stick that is not mounted leaves an empty directory on the server's own disk. The copy is made
  there all the same, and the notification and `cave status` say that it is on the server's own
  disk (the same file system as the state or `CAVE_BACKUP_DIR`) and protects against nothing
  there. Copies that were written into the empty mount point are hidden once the stick is mounted,
  and still take the server's room. To find and remove them, unmount the stick, look into the
  directory (`sudo ls -l <directory>`), delete the `cave-backup-*.tar.gz` files there you do not
  need and mount the stick again.

**Going back to an older release.** It keeps `CAVE_BACKUP_KEEP` archives by count (14), so its
first backup deletes the weekly and monthly ones. Copy what you want to keep elsewhere first.
Before you go back by hand, remove from `heating.yaml` the keys that the older release does not know
and run `sudo -u cave ./cave apply`: `dry_air`, `summer_hints`, `radiator_check`,
`days_off` and `damp_in_summer` are such keys for a release without them. It refuses the whole file, and then no
room is controlled. The same holds for `care` in `laundry.yaml` and `cooling.yaml` (then there is
no laundry or no cooling), for `changes` in `costs.yaml` and for `pollen` in `dwd.yaml` (then there
are no weather warnings). And for `tell_short_run` in `laundry.yaml`, with the same effect as
`care`. A `time` without quotes in `batteries.yaml` or `bins.yaml` needs them there: write
`"10:00"`. And for `cameras` in `plan.yaml`: the older release refuses the plan, and the next update from it
ends with "the home has no cameras.yaml, so there is nothing to place", although the home has one, and
skips that release from then on. Take the key out, run `sudo -u cave ./cave apply`, then
`sudo ./cave update --force`.

A backup is only useful somewhere else as well: set `CAVE_BACKUP_COPY_TO`, or copy the newest
archive from time to time. Both stay in the home. [A backup outside the home](offsite.md) is the
optional encrypted copy elsewhere (`cave offsite`), with a monthly test that it can be read back.

The override goes into the archive as it is: a file, or a symbolic link, such as the Bluetooth
guide's link to `compose.bluetooth.yaml` ([bluetooth-sensors.md](bluetooth-sensors.md)), whose
target is relative and has no `..`, so that it can only name a file in `/opt/cave`. A link that is
absolute or contains `..`, or anything that is neither, is left out and named in the notification,
so that every archive can be restored. Its file is read without following a link, so that root
never archives what a link points to outside `/opt/cave`.

Every failure is notified and alerted, also a value in `.env` that cannot be used. `cave status`
shows the newest archive with its size and age (`Last backup: … 12.3 MiB, 7 h old; 19 kept`), and
`cave watch` alerts once no backup was made for two nights
([Alerts without Home Assistant](#alerts-without-home-assistant)).

A backup missed while the server was off is made after the next start. It waits for the recovery
at boot (`cave-backup.service` is ordered after `cave-recover.service`), which holds the lock while
it finishes an interrupted update or makes the heating dashboard; started beside it, the backup
would give up after two seconds and send an alert. A server whose `cave-backup.service` still has the
earlier order shows it in `cave status` (`Host files: … cave-backup.service`); `sudo
/opt/cave/scripts/provision-host.sh` installs the changed unit ([The host's files](#the-hosts-files)).

Home Assistant's integrations are part of its state, so every backup holds them. With
`CAVE_WEATHER_LOCATION` set, that includes the Met.no entry `cave_system Met.no` with the rounded
location, and `.env` with the value as you wrote it ([install.md](install.md#the-weather-location)).
A restore brings the entry back. Without a backup, `./cave bootstrap` creates it again from `.env`,
and names its entity `weather.cave_outdoor` again.

## The broker's logins

The MQTT broker has one login per client (concept section 4.2): Home Assistant's (`CAVE_MQTT_USER` with
`CAVE_MQTT_PASSWORD`, the one `./cave bootstrap` stored in Home Assistant's MQTT entry), `zigbee2mqtt`
(`CAVE_MQTT_Z2M_PASSWORD`), `wmbusmeters` (`CAVE_MQTT_WMBUS_PASSWORD`) and `healthcheck`, the broker's own
health check (`CAVE_MQTT_HEALTH_PASSWORD`). The passwords are generated on the server, kept in `.env` and written,
hashed, to `CAVE_DATA/mosquitto/passwd`, which is generated: change a password in `.env`, not in that file. The demo
and the pipeline add one more, `simulator` (`CAVE_MQTT_SIM_PASSWORD` in the demo's `demo.env`); it is never in a
home's file. All four exist whichever Compose profiles are on. Each client is given its own login and no other:
Home Assistant through its MQTT entry, the others through `compose.yaml` (`compose.sim.yaml` for the simulator), and
a client whose profile is off gets none. Home Assistant's login name stays `cave`: `./cave check` and `./cave up`
refuse another, because the access control list names it.

**The access control list** `mosquitto/acl` is tracked beside `mosquitto.conf` and mounted read-only with it; the
broker's entry point `mosquitto/entrypoint.sh` copies it to `/mosquitto/acl` inside the container at every start, the
broker's own and readable by it alone (Mosquitto warns about a list others may read). Per login it says what the
client may read and write, and nothing else:

| Login | Reads | Writes |
|---|---|---|
| `cave` (Home Assistant) | `homeassistant/#`, `zigbee2mqtt/#`, `cave/radio/#`, `cave_sim/#` (the demo's outdoor sensor) | `homeassistant/#` (its birth and last will, empty discovery messages when an entity is removed), `zigbee2mqtt/#` (commands and bridge requests) |
| `zigbee2mqtt` | `zigbee2mqtt/#`, `homeassistant/#` | `zigbee2mqtt/#`, `homeassistant/#` |
| `wmbusmeters` | `cave/radio/#` | `cave/radio/#` |
| `healthcheck` | `$SYS/broker/version` | nothing |
| `simulator` (demo and pipeline) | `zigbee2mqtt/#`, `homeassistant/status` | `zigbee2mqtt/#`, `homeassistant/#`, `cave_sim/#` |

A subscription is always accepted; the broker checks each message against the list when it is published and when
it is delivered. A message a login may not publish is dropped without an error, and one it may not read is not
delivered, so a rule written too narrow shows only as a device whose states never arrive. The broker's log names
each connection's login (`New client connected from … (p2, c1, k60, u'zigbee2mqtt')`):

```sh
cd /opt/cave && sudo -u cave docker compose logs mosquitto | grep "New client connected"
```

To watch what a client sends, log in as that client: the allocators' topics with wmbusmeters' login inside its
container (docs/costs.md, "Readings by radio"), Zigbee2MQTT's and the discovery messages with Home Assistant's
(`CAVE_MQTT_USER` and `CAVE_MQTT_PASSWORD`), which reads both.

What creates a login that is missing (and the password in `.env`, and its line in the password file), and changes
nothing when all are there:

* `./cave init`, also run again.
* Every run of `sudo ./cave update` (the timer's, the Install button's, `--check`, `--recover`, and one with
  `CAVE_AUTO_UPDATE=0`), before it looks at a release, holding the lock (so no other command runs beside it;
  while one holds the lock, the run says so and leaves the logins to the next). This is the first code of a release
  that has the logins to run: the update that installs it runs the previous release's code and creates nothing, so the logins appear at the
  next run, normally the night after. A run that cannot complete them (a read-only file) warns and goes on.
  Run as the service user, `update` creates nothing: once the broker's container owns the password file, only root
  can replace it.
* `sudo ./cave restore`, so that a backup from before the logins ends with every login.
* `./cave demo`.

`./cave init` run as the service user, after the broker has started and before the first run of `update` as root,
says that the file does not hold every login and cannot be replaced: run `sudo ./cave update` (it writes the file
as root and keeps its owner), or the `chown` command it names, then `./cave init`. The broker reads its password
file at start, so a new login works after the next `./cave up` or restart; nothing changes for a client meanwhile.

To give a further client a login of its own (a Shelly set up for MQTT, a further integration):

1. a row in `ops/cave_ops/logins.py` (`HOME_LOGINS`) with its password's variable in the table of
   `ops/cave_ops/envfile.py`; `init`, `update`, `restore` and `demo` create it;
2. a block `user <login>` in `mosquitto/acl` with exactly the topics it reads and writes, taken from what the client
   really sends and subscribes to, and the rules Home Assistant needs to read and command it in the block of `cave`;
   the cases in `tests/e2e/test_broker_acl.py` for both;
3. its login and password variable in the client's environment in `compose.yaml`, and nowhere else.

A release that does all three cannot be installed in one update by a server whose release lacks the new login: that
release's update checks the new `compose.yaml` against `.env` and refuses it until the variable is there. So the
login comes first, in a release of its own (step 1), and the client uses it in a later one, once the server has run
`update` as root with the first (work package 62 did it so). The pull request of the second adds the first's tag to
`ops/update-steps.txt` ([When a change needs two releases](#when-a-change-needs-two-releases)).

### A server older than the broker logins

A server on `v2026.12.21.3` or older cannot install a release that gives each client its own login, and
says so every night: `Not updating to v…: its Compose file does not accept this server's .env and
compose.override.yaml: … required variable CAVE_MQTT_… is missing a value`. The stack keeps running as
it is. The advice in that message, `./cave init`, does not help: the installed release's `init` does not
know these variables. Nor does the list of releases that must not be jumped over, which the installed release
does not know either. Check out the first release with the logins and update from there.
These steps were read from the code and not rehearsed.

```sh
cd /opt/cave
sudo -u cave git describe --tags                   # note it: the release you have now
sudo -u cave git checkout --detach v2026.12.21.4   # the refused update has fetched the tags
sudo -u cave docker compose pull                   # that release's images, while the stack runs
sudo ./cave update
sudo -u cave ./cave up                             # once the update says Installed
```

`update`, run as root from that release, first writes the three passwords into `.env` and their lines into
the broker's password file, and then updates to the newest release with its checks and its way back, which
now leads to `v2026.12.21.4`. It pulls only the newest release's images, so without the `pull` a way back
would download `v2026.12.21.4`'s with the stack stopped. `up` recreates every container, so that none still
runs what the old release started.

When the update does not say `Installed`:

- A message that begins `Not updating`, `Not updated` or `Could not`: no container was touched, and the old
  release's containers run beside `v2026.12.21.4`'s files, which they would start with after the next
  reboot. Go back with `sudo -u cave git checkout --detach <the release you noted>`, then see to the cause
  ([A notification arrived](#a-notification-arrived-what-now)). The passwords stay in `.env`, so once the
  cause is gone the old release's own update (`sudo ./cave update`, or the nightly one) can install the
  newest release, unless the run warned `The broker's logins were not completed`.
- A message that begins `Update to` (`… stopped before the switch`, `… failed … Rolled back`): what runs
  now is `v2026.12.21.4`. Leave it checked out. That does not hold when the message says `NOTHING IS
  RUNNING` or `NOT healthy`, or that the way back was not clean: then follow the section it names
  ([Nothing is running](#nothing-is-running), [The rollback is not healthy](#the-rollback-is-not-healthy),
  [The way back was not clean](#the-way-back-was-not-clean)).

## Restoring a backup

**Restore only with `cave restore`, never with Home Assistant's own restore** (**Settings**, **System**,
**Backups**, or the welcome page of a new installation). That one cannot work here:
`configuration.yaml` is mounted into the container from the checkout, so Home Assistant cannot
replace it and stops with `Resource busy`, after it has already deleted part of the state. If it
happened, put back the last backup of `cave` from before it happened, as described here:
`cd /opt/cave && sudo ./cave restore /var/backups/cave/cave-backup-….tar.gz`.

`sudo ./cave restore ARCHIVE` checks the whole archive first, then stops the stack, puts back
the state, `.env` and, if the archive holds one, `compose.override.yaml`, checks the applied copies
with this release's validators, and starts the stack. The `.env` from before is copied to `.env.before-restore-<time>` (`-2`, `-3` … added for a second restore within the same second) and `.env` is then
replaced in one step, so there is always a `.env` that names the state directory. `.env` must be a
regular file; a link is not followed, and the restore refuses before it changes anything. Values are
written back as `./cave init` and Docker Compose read them: in single quotes where they contain
`$`, `#` or spaces; a value that cannot be written so that both read it unchanged is left out and
named.

`compose.override.yaml` follows the same rules: the one in `/opt/cave` (a file or a link) is kept as
`compose.override.yaml.before-restore-<time>`, the archive's is put in its place in one step, as
the service user's, and `--undo` puts the one from before back (or removes the archive's, where
there was none before). An archive without one (taken without one, or by a release before this
one) leaves the one in `/opt/cave` as it is, and the restore says so. The restore says when it put
one back: check that the devices it names (a USB coordinator's `/dev/serial/by-id/…`) are those of
this server.

**The applied copies are checked.** Once the state is in place, the restore runs the validators
that `cave apply` and `cave update` run (concept section 4.5, "Validator") on the applied
`heating.yaml` and on the applied copy of every optional file the home has (the table there), with
the release checked out here. An archive taken with an older release may hold a copy that this
release's validator rejects. The restore does not refuse it beforehand: before the state is in
place, the validator could only run against the state and `.env` from before (on a new server there
are none), and with the release checked out before an interrupted update is put back; and a
rejected copy leaves the rest of the home working, which a refused restore on a new server would
not. It says so instead (`This release's validator REJECTS …`, with the validator's messages,
exit status 1, the alert `restored copy rejected`) and still starts the stack, which is then not
healthy (concept section 4.5, "Healthy"): the restore ends "not healthy" and keeps its marker, so
that `sudo ./cave restore --undo` puts the state from before back, as below. Or fix the edited
file and run `sudo -u cave ./cave apply`, or restore another archive. With `--no-start`, and in
the rare case that the stack is healthy all the same, there is no marker and no undo: fix the
file and apply, or restore another archive. A validator that cannot run (Docker) is named and
changes nothing.

**Where it restores to** is never taken from the archive: `--data DIR` if given, else `CAVE_DATA`
of the existing `/opt/cave/.env`, else the default state directory (`/var/lib/cave` on a
provisioned server). The restore says which it chose and why, and, if the archive was taken
from another directory, that the restored `.env` names the chosen one. A directory that is
neither empty nor a cave state directory (one with `.cave`, `homeassistant`, `mosquitto` or
`zigbee2mqtt`) is refused unless `--force` is given, so that a mistyped `--data` cannot move a
foreign directory's contents aside. The state it replaces is kept in
`/var/lib/cave/.cave/ops/before-restore-<time>` and the replaced `.env` as
`/opt/cave/.env.before-restore-<time>`; once that restore has finished and everything works, delete them (each
`before-restore-*` is a full copy of the state and counts against the update's disk check). If a
restore is interrupted, run the same command again (or restore another archive; see
[A restore that cannot finish](#a-restore-that-cannot-finish)). If it fails while unpacking (for
example a full disk; it checks the space first), nothing is restored and the stack is started
again.

When the restore changes the state directory (`--data` naming another one than the `CAVE_DATA` it
found), it says so: the path unit `cave-update-request.path` still names the old directory, so
`cave status` shows it in `Host files` and `cave watch` alerts once. Run
`sudo /opt/cave/scripts/provision-host.sh` afterwards; it installs the unit with the new directory
([The host's files](#the-hosts-files)).

**What an archive may contain.** Directories, regular files and symbolic links, each once, below
`data/`, none below a link, with no absolute path and no `..` in a name. A link must be relative
and contain no `..` at all, so it can only point at or below its own directory; and once the
whole archive is unpacked, every link in it is resolved and must stay inside. An archive that
breaks a rule is refused before anything is stopped or touched. `data/.cave` must be a plain
directory, and nothing may lie at or below `data/.cave/ops` or `data/.cave/lock` (the commands'
own records and lock, which a backup never contains); no link may point there, nor at a
directory that contains them (`.cave` itself, or the state directory). `cave backup` leaves out
such links too. Modes keep
only the permission bits, so an archive cannot plant a setuid or setgid file. So, with the
target chosen as above, nothing in an archive can make the restore write outside the state
directory and `.env`, nor leave a link there that points outside (which a container's bind
mount would otherwise follow). `cave backup` leaves out links that break the rule and names
them, so every archive it writes can be restored.

**What the archive still decides**, and what it does not: it decides the state's content, file
owners and permission bits, and the values of the `.env` variables of concept section 4.2. The
restored `.env` holds only those variables (any other, such as `COMPOSE_FILE`, is left out and
named), with `CAVE_DATA` set to the directory actually used. The restore names the restored
settings that decide where root writes later (`CAVE_BACKUP_DIR`, `CAVE_BACKUP_COPY_TO`) or what
reaches a container (`CAVE_Z2M_SERIAL_PORT`, `COMPOSE_PROFILES`): check them. Files of the old
server's service user get this server's service user as owner, whatever its user number; root's
files stay root's, whatever the archive's manifest says. The archive does not decide the
release that is checked out (only the update record does, for an interrupted update), nor any
command that is run. Its record of the release it was taken with can only make the restore
refuse, never make it do more.

If an update was interrupted (`cave status` shows it), the restore supersedes it. Only once the
archive is unpacked does it check out the release from before that update, mark that update's
release as failed and forget the update; then it moves the archive's state in. So no later
recovery can put the update's snapshot back over the restored state. If unpacking fails, it
finishes the update's way back instead (the update's release and state belong together), and
says so. The archive is compared with the release from before the update.

While the state is moved in, a marker (`/var/lib/cave/.cave/ops/restore.json`) is kept: if the
restore is cut off there, `status` shows it, and update and backup refuse until the same restore
has been run again.

**A restore that ends with the stack not healthy can be undone.** The marker stays until the
stack is healthy: if it is not when the restore stops waiting (`--timeout`, 15 minutes), the
message, the alert `restored stack not healthy` and `cave status` (`RESTORED: the restore of … started the
stack, which was not healthy when the restore ended …`) offer `sudo ./cave restore --undo`, which
puts the state, the `.env` and the `compose.override.yaml` from before the restore back and starts
the stack ([A restore that cannot finish](#a-restore-that-cannot-finish)). Nothing refuses because
of such a marker: `apply`, `up`, `restart`, `update` and `backup` run as usual, so that you can
fix what is wrong instead. Once the stack is healthy, the next `cave update` (the nightly run, or
`sudo ./cave update --recover`) removes the marker and says so; from then on the restore is done,
and `--undo` no longer applies. A new restore in the meantime is a new one; if it cannot unpack
its archive, the marker of the restore before stays.

`--undo` puts back what the restore moved aside, so the message keeps the `before-restore-*`
directory while the undo is offered: keep it until the stack is healthy and the next `cave update`
has forgotten the restore (only after a healthy end does it say to remove it when all is well).
`--undo` refuses, before it changes anything, when that directory is gone or lacks an entry the
state had before the restore, and when there was no state before (a restore onto a new server or
an empty directory): it would leave an empty or a mixed state. Restore another archive, or the
same one again, instead. A restore with no state before keeps no marker once it has started the
stack, and offers no undo.

* `--data DIR` restores into another state directory (`.env` is changed to name it).
* `--timeout SECONDS`: how long the restore waits for the started stack to be healthy (default
  900).
* `--no-start` does not start the stack afterwards, also when the restore fails: see
  [Stopped on purpose](#stopped-on-purpose). An interrupted update is the exception: with
  `--no-start` the restore leaves it in flight, and its way back, at the next boot or with
  `sudo ./cave update --recover`, starts the stack; `--undo --no-start` of a restore that had
  superseded an update puts that update back in flight and finishes its way back at once, which
  starts the stack too.
* An archive taken with a newer release than the one checked out is refused, because an older
  Home Assistant may not read a newer database. Check out that release first
  (`sudo -u cave git -C /opt/cave checkout --detach <release>`), or pass `--force`. A release
  dated more than a day ahead of the server's clock counts as none here too
  ([Withdrawing a bad release](#withdrawing-a-bad-release)), so its date is not compared: an
  archive taken with one is restored only when the checkout has that release, and is refused
  otherwise. Both name the date of the clock. When the clock is wrong (`timedatectl`), set it
  right and run the restore again; when the date in the release's name is the mistake, pass
  `--force`.
  `--force` also allows a target directory that is neither empty nor a state directory.

### A restore that cannot finish

A restore cut off while moving the state in leaves a marker (`/var/lib/cave/.cave/ops/restore.json`);
`status` shows it, and `update` (also `--recover`), `backup`, `apply`, `bootstrap`, `up` and
`restart` refuse, because the state may be half restored. Every attempt of the same series moves
the state from before into one and the same `before-restore-*` directory, named in the marker. **Do not delete
that directory** while the restore is unfinished: it is the only copy of the state from before,
and `--undo` needs it (the messages name it). The ways out:

1. Run the same `sudo ./cave restore <archive>` again. It unpacks again and moves the state in
   from the start.
2. If it stops at the same place again, or there is not enough space, restore another archive
   (`sudo ./cave restore <older archive>`), after freeing space if needed: old archives, but
   keep the one you restore and the one you would fall back to; unused images with
   `sudo docker image prune`, **without** `-a`: with the stack stopped, `-a` also removes the
   stack's own images, and `up` then has to download them again, which fails without internet.
   Any completed restore removes the marker.
3. Or go back to the state from before the first attempt: `sudo ./cave restore --undo`. It
   discards what the attempts moved in, puts back every entry from before (from the
   `before-restore-*` directory, or where no attempt touched it), puts back the `.env` from
   before if an attempt had replaced it, removes the marker and starts the stack (`--no-start`:
   do not). If the restore had superseded an interrupted update, the state from before is the
   one that update left (possibly migrated by its new release): `--undo` then puts that update
   back in flight and finishes its way back, which puts its snapshot and the release from before
   it back together, as `sudo ./cave update --recover` would. If `--undo` is cut off, run it
   again; once it had put the state back, the next `cave update` (at boot) also finishes it,
   starting the stack.
   A marker written by an earlier version does not record the state from before; `--undo`
   and a repeat then refuse, before stopping anything, and say what to do by hand. They do the
   same for a marker that cannot be read (`… could not be read (…)`): one that is not JSON, or
   that names its directory or its copy of `.env` otherwise than a restore names them; and for
   one whose `before-restore-*` directory is a symbolic link or a file.

If an attempt fails while unpacking (a full disk, an unreadable archive) it changes nothing, but
the state is still half restored from the attempt before: the stack is not started, the marker
stays, and the message says so.

**A restore or `--undo` is finished only once the stack is started.** When the state is in
place, the marker stays (as "start owed") until `up` was issued; if the command is cut off in
between, or `up` fails, `status` shows `NOT STARTED: … put the state in place but did not start the
stack`, and `sudo ./cave update --recover` (which the boot runs) starts the stack and says so.
If you do not want that restore after all, `sudo ./cave restore --undo` also works in this state:
it puts the state from before the restore and the `.env` from before back, starts the stack, and
says that the restore had put its state in place but did not start the stack (not that it stopped
half-way).

Once `up` was issued, the marker of a restore says that the stack was started, and it stays until
the stack is healthy: the restore itself removes it when it ends healthy, the next `cave update`
when it finds the stack healthy later. Until then `cave status` shows `RESTORED: …` and
`sudo ./cave restore --undo` puts the state from before back, saying that the restore had started
the stack, which was not healthy at its end. Nothing refuses because of this marker, and the boot
does not start anything for it. The same holds when the boot's recovery started the stack for a
restore whose start was owed. The marker of an `--undo` goes once its `up` was issued: there is
nothing left to undo.

What an `--undo` that is cut off leaves is told by its marker. Until the marker says that the
state from before is back (the undo writes that after the entries and the `.env`), it is the one
of a restore that stopped half-way, however far the undo got: `status` shows
`INTERRUPTED` and offers `--undo`, the boot does not start the stack (the state may be part
restored, part from before), and update and backup wait; run `sudo ./cave restore --undo` again,
which finishes it and still says that the restore had put its state in place. If it is cut off
before it changed anything, the start is still owed as before. Once the marker says that the state
from before is back, the boot starts the stack on that state; `status` offers only the recovery
once the start is owed (between those two marker writes it still shows `INTERRUPTED` and offers
`--undo`, which finishes the same).

With `--no-start` the marker goes at once, since the state is complete, and `status` shows
`NOT STARTED: … finished with --no-start` while the stack is not running; nothing refuses because
of it, the boot does not start what you kept stopped, `cave watch` does not report it, and
`sudo -u cave ./cave up` starts it (which also ends the note, whatever happens after). The only
case in which the boot leaves the stack stopped without you having asked for it is a state that
is still half restored: starting that would start Home Assistant unconfigured, so `status` names
the ways out above instead.

A restore run while a start is still owed is a new restore, not a repeat: the state in place is
complete, so it becomes this restore's state from before, in a `before-restore-*` directory of
its own. If this restore stops half-way, the state is half restored as described above, the boot
does not start it, and `--undo` brings back the complete state that was waiting and starts it.
If it cannot unpack its archive, nothing is changed and it starts the stack on the state that
was waiting; should that start fail, the start stays owed. With `--no-start` it starts nothing:
the state that was waiting is complete, so the owed start is given up for "stopped on purpose".

### Onto a new server

1. Do the steps of [install.md](install.md) up to the clone, but not the configuration: put the
   operating system on it and give it a fixed address, [provision the host](install.md#3-provision-the-host),
   and [get the code and install the timers](install.md#4-get-the-code-and-install-the-timers).
   Stop there: do **not** run `./cave init` ([create the configuration](install.md#5-create-the-configuration)),
   because the restore brings `.env` and the state.
2. Copy the archive onto the server, for example to `/var/backups/cave/`.
3. Before the restore, if the old server had a `compose.override.yaml` (the archive holds it, and
   the restore puts it back and starts the stack with it):
   * a USB coordinator or another USB stick under `devices:`: plug it into this server and check
     that its path exists here (`ls /dev/serial/by-id/`). It names the stick itself, so the same
     stick has the same path on any server; another stick has another, and Docker refuses to start
     the container while the path is missing: correct it in `/opt/cave/compose.override.yaml` after
     the restore, then `sudo -u cave ./cave up`.
   * Bluetooth (a link to `compose.bluetooth.yaml`, or its `volumes` and `cap_add` lines): provision
     this server with Bluetooth first (`sudo /opt/cave/scripts/provision-host.sh --bluetooth`,
     [bluetooth-sensors.md](bluetooth-sensors.md), part 2), and check that the adapter is there
     (`bluetoothctl list`).
4. **Only on a machine you use for a trial,** so that it does not arm
   [the alarm of a silent home](#the-alarm-of-a-silent-home) of your home: stop the watch before the restore with
   `sudo systemctl stop cave-watch.timer` (it reports whether or not the stack runs). Then restore as in step 5 with
   `--no-start`, empty `CAVE_SILENCE_URL` in `/opt/cave/.env` (the restore puts the archive's `.env` in place), and only
   then `sudo systemctl start cave-watch.timer` and `cd /opt/cave && sudo -u cave ./cave up`. A stopped timer does not
   survive a restart of the machine, so empty the variable before you restart it.
5. `cd /opt/cave && sudo ./cave restore /var/backups/cave/cave-backup-….tar.gz`. With no `.env`
   yet, it restores into the default state directory, `/var/lib/cave` (it says so), whatever
   directory the archive was taken from; give `--data DIR` for another. A restore is finished only
   once it has started the stack: wait for the command to end, and see
   [A restore that cannot finish](#a-restore-that-cannot-finish) if it does not.
6. `sudo -u cave ./cave init`: it creates what this release needs and the archive lacks (a
   variable a newer release added to `.env`, the `tools/` directory) and changes nothing else.
   Without it, a release that needs a new variable would be refused at the Compose check every
   night.
7. If the coordinator's address or the FRITZ!Box changed, edit `.env` and run
   `sudo -u cave ./cave up`.

A restored server arms [the alarm of a silent home](#the-alarm-of-a-silent-home) by itself with the restored
`CAVE_SILENCE_URL`; the old one's last alarm comes once, unless the old one still runs. A trial machine that skips step
4 arms itself too, and its alarm comes when you switch it off.

## The laundry during updates, backups and restores

Only in a home with laundry ([laundry.md](laundry.md)). Nothing of it switches a plug, so an
update, a rollback or a restore cannot stop a machine.

- **A run across a restart.** An update that restarts Home Assistant, a rollback and a restore
  keep each machine's state, the start of its run and its energy at the start
  (`.storage/cave_laundry`, concept section 17.3, L7); the waiting for its end begins again after
  the start. A machine that finished while Home Assistant was away is told about `stop_after`
  after the start. A restore puts back the state of the archive: a run that ended since may show
  as running until the next reading below `stop_power`, and then ends.
- **What the backup contains.** `cave/laundry.yaml`, its applied copy and `.storage/cave_laundry`.
- **A refused update** for the laundry's configuration is in the
  [table above](#a-notification-arrived-what-now) (`it does not accept the applied laundry.yaml`).
- **A home without laundry**, as most are: nothing of the laundry is validated, written,
  generated or reloaded, and "Healthy" does not ask for `cave_laundry`.

## Parcels during updates, backups and restores

Only in a home with parcels ([parcels.md](parcels.md)). The mailbox is only read, so an update, a
rollback or a restore changes nothing in it.

- **What the backup contains.** `cave/parcels.yaml`, its applied copy and `.storage/cave_parcels`
  (the parcels' numbers and the hashes of the messages read; with `details_for` also what is in
  each parcel of the list on that day, readable in the archive, [parcels.md](parcels.md)). The IMAP
  entry and its password are
  in Home Assistant's own storage, which the backup includes.
- **After a restore** the list is the archive's; the next reading adds what arrived since.
- **A refused update** for the parcels' configuration says `it does not accept the applied
  parcels.yaml`: fix the named field in `/var/lib/cave/homeassistant/cave/parcels.yaml`, run
  `sudo -u cave ./cave apply`, then `sudo ./cave update --force`.
- **A home without parcels:** nothing of them is validated, written, generated or reloaded.

## The bin days during updates, backups and restores

Only in a home with `cave/bins.yaml` ([bins.md](bins.md)).

- **What the backup contains.** `cave/bins.yaml`, its applied copy, `cave/.applied/bins-dates.json`,
  `.storage/cave_bins` (what was sent and, with the city's form, its dates and how asking went)
  and, while you keep it there, `cave/bins.ics`, which holds your address. With `form`,
  `cave/bins.yaml` and its applied copy hold the address too.
- **The calendar file is read by `./cave apply` only.** An update and a restore leave the dates as
  they are; after a restore they are the archive's. With the city's form, a restored server may
  ask it again, by the rules of concept section 21.
- **A release before the city's form** refuses a `bins.yaml` with `form`: take the field out
  before you go back to one.
- **A refused update** for the bins' configuration says `it does not accept the applied bins.yaml`:
  fix the named field in `/var/lib/cave/homeassistant/cave/bins.yaml`, run
  `sudo -u cave ./cave apply`, then `sudo ./cave update --force`.
- **A home without bin days:** nothing of them is validated, written, generated or reloaded.

## The weather warnings during updates, backups and restores

Only in a home with `cave/dwd.yaml` ([weather-warnings.md](weather-warnings.md)).

- **What the backup contains.** `cave/dwd.yaml`, its applied copy and `.storage/cave_dwd` (the events a
  message was sent for, nothing of your place). The DWD integration's own entry, which names your
  municipality, is in Home Assistant's storage, which the backup includes as well.
- **After a restore** nothing is judged until a new answer of the weather service came; sent messages
  still end on time.
- **A refused update** for the warnings' configuration says `it does not accept the applied dwd.yaml`:
  fix the named field in `/var/lib/cave/homeassistant/cave/dwd.yaml`, run
  `sudo -u cave ./cave apply`, then `sudo ./cave update --force`.
- **A release without the weather warnings** leaves `dwd.yaml` unread.
- **A home without weather warnings:** nothing of them is validated, written, generated or reloaded.

## The TV during updates, backups and restores

Only in a home with `cave/tv.yaml` ([tv.md](tv.md)).

- **What the backup contains.** `cave/tv.yaml` and its applied copy. The generated automations are
  written again after a restore.
- **A refused update** for the TV's configuration says `it does not accept the applied tv.yaml`:
  fix the named field in `/var/lib/cave/homeassistant/cave/tv.yaml`, run `sudo -u cave ./cave apply`,
  then `sudo ./cave update --force`.
- **A release without the TV** leaves `tv.yaml` unread.
- **Going back to a release from before the music when coming home:** it refuses a `tv.yaml` with
  `receiver` or `welcome`, by name, and changes nothing. Take them out and run
  `sudo -u cave ./cave apply` before you install that release by hand. An update that fails and goes
  back needs none of this: the release before it already read the same file.
- **Going back to a release from before the lamp that follows a film:** it refuses a `tv.yaml`
  with `film_lamp` in the same way.
- **Going back to a release from before the TV goes off on leaving:** it refuses a `tv.yaml`
  with `off_when_leaving` in the same way.
- **A home without a TV:** nothing of it is validated, written or generated.

## The shopping list and the appointments during updates, backups and restores

Only in a home with `cave/household.yaml` ([shopping-list.md](shopping-list.md)).

- **What the backup contains.** The list itself and a local calendar (Home Assistant's own files in `.storage`), an external calendar's settings with its secret address, `cave/household.yaml` and its applied copy.
- **A refused update** says `it does not accept the applied household.yaml`: fix the named field in `/var/lib/cave/homeassistant/cave/household.yaml`, run `sudo -u cave ./cave apply`, then `sudo ./cave update --force`.
- **A release without it** leaves `household.yaml` unread.

## The garage door during updates, backups and restores

Only in a home with a garage door ([garage-door.md](garage-door.md)).

- **No impulse.** An update that changes what Home Assistant runs
  ([What an update restarts](#what-an-update-restarts)), a rollback and a restore stop Home
  Assistant and start it again. Nothing is sent to the door at a start, nothing asked for before it is carried out afterwards,
  and for one travel time after every start no impulse goes out at all (concept section 13.3,
  rule G6). The tests restart Home Assistant with the door closed and open and count no impulse;
  an update, a rollback and a restore do nothing else to the door.
- **What the backup contains.** `cave/garage.yaml`, its applied copy and
  `.storage/cave_garage.state`: a standing problem, when the door left closed, when the arrival
  rule last opened, and the check of an impulse that was not decided yet. It leaves out the switch
  for arrival opening (`.storage/cave_garage.arrival_opening`).
- **After a restore** arrival opening is **off**. Switch it on again on the card once you have
  looked at the door. A problem that stood when the backup was taken stands again; a check of an
  impulse that was running then is decided one travel time after the start, and if the contact
  does not agree, it becomes a problem saying that what the door did is not known. Look at the
  door, then **Clear problem**.
- **A refused update** for the door's configuration is in the
  [table above](#a-notification-arrived-what-now) (`it does not accept the applied garage.yaml`).
- **A full disk** stops the door through the system: its state cannot be stored, which is a
  problem, and clearing it has to store again. The remote and the wall button still work. Free
  space, then clear the problem.

## Cooling during updates, backups and restores

Only in a home with cooling ([cooling.md](cooling.md)).

- **Nothing the unit already matches.** An update that changes what Home Assistant runs
  ([What an update restarts](#what-an-update-restarts)), a rollback and a restore stop Home
  Assistant and start it again. To cooling that is a restart (concept section 14.3, rule C11): nothing is
  sent before Home Assistant has started, nothing to a unit that already does what the rules want,
  and nothing during the two minutes after the start (`confirm_timeout`, rule C8), in which the
  unit's reports are not taken for a change at the unit. The times of the last start and stop are
  stored, so the compressor's rest holds across the restart; a unit found other than stored counts
  as changed just now (rule C5). The tests restart Home Assistant with the unit cooling and count
  no command.
- **What the backup contains.** `cave/cooling.yaml`, its applied copy and
  `.storage/cave_cooling.state` (each room's target, whether it is switched off, a change at the
  unit that holds, the times of the last start and stop). And Home Assistant's
  `.storage/core.config_entries`, which holds the Midea integration's entry with **the unit's token
  and key**: keep the archives as secret as the passwords they also hold.
- **A restore onto a new server** brings the Midea entry back with its token and key. The unit is
  then reached on the home network as before, without Midea's cloud; only adding it anew needs
  the cloud ([cooling.md](cooling.md#34-the-way-back-without-midea)). The unit has to be at the
  address the entry names: keep its fixed address in the FRITZ!Box. A restored state may be old:
  a change at the unit that it held has ended by its time, and a target or a room switched off
  comes back as it was then.
- **A refused update** for the cooling's configuration is in the
  [table above](#a-notification-arrived-what-now) (`it does not accept the applied cooling.yaml`).

## The host: name resolution at boot and the battery

`scripts/provision-host.sh` installs two things for the machine itself, on every server, from
the checkout (its second run, [install.md](install.md#4-get-the-code-and-install-the-timers)):
Docker's wait for a nameserver at boot and the battery guard. Running the script again puts back
whatever differs from the release's files, in text, mode or owner (each is root's), and leaves the
rest; a timer that is installed and disabled stays disabled ([The host's files](#the-hosts-files)). Bluetooth it sets up only when asked ([below](#bluetooth-only-when-asked)).

**A server installed before this release** gets both the same way: after its update to this
release, run the provisioning once from the checkout,

```sh
sudo /opt/cave/scripts/provision-host.sh
```

and then remove a drop-in made by hand for the same wait, if the server has one, as the owner's
had (`/etc/systemd/system/docker.service.d/wait-for-dns.conf`; the script names it when it finds
it):

```sh
sudo rm /etc/systemd/system/docker.service.d/wait-for-dns.conf
sudo systemctl daemon-reload
```

Left in place it does no harm, as long as it cannot fail: Docker then only waits twice for the
same file.

### Name resolution at boot

**What it is for.** Docker starts the stack when it starts, early in the boot. A container on the
host's network, as Home Assistant's is, gets a copy of `/etc/resolv.conf` at its start and keeps
it until it is started again. On a server on Wi-Fi the boot can reach the point where Docker
starts before the Wi-Fi has an address and its DHCP client has written that file; Home Assistant
then started with an empty copy, and for as long as it ran, every name failed: Met.no, for
example, logged `ClientConnectorDNSError` (found on the owner's laptop on 5 December 2026, until
the container was restarted). After a power cut the FRITZ!Box starts again too, and a mini PC or
a Raspberry Pi can be up before the box hands out addresses.

**What it does.** The drop-in `/etc/systemd/system/docker.service.d/cave-wait-for-dns.conf`
orders Docker after `network-online.target` (Docker's own unit asks for that too) and runs
`/usr/local/sbin/cave-wait-for-dns` (from `scripts/host/cave-wait-for-dns.sh`) before Docker
itself. That script returns as soon as `/etc/resolv.conf` has a `nameserver` line, and after five
minutes without one at the latest; it never fails, so Docker always starts: the heating must not
wait for the internet. Any nameserver counts, also `127.0.0.53` of systemd-resolved or another one
on the machine itself: such a resolver follows the network as it changes, and Home Assistant,
on the host's network, reaches it. A missing file, a link into `/run` that is not there yet, and
a file with only comments do not count. The drop-in also sets `TimeoutStartSec=infinity`, as
Docker's own unit does today, so that a Docker package with a shorter limit cannot end its start
during the wait. Provisioning does not restart Docker, which would stop the stack: the wait
applies from Docker's next start, which is the next boot.

**How to check it**, after a boot:

```sh
journalctl -b -u docker.service | grep cave-wait-for-dns
```

`… names a nameserver (waited 0 s)` is the normal case; a few seconds are a Wi-Fi that came up
late. `no nameserver in /etc/resolv.conf after 300 s` means Docker started without one: once the
network is there, restart Home Assistant, which then copies the file again:

```sh
cd /opt/cave && sudo -u cave ./cave restart homeassistant
```

### A server with a battery

**What it is for.** A laptop on its battery keeps running through a power cut, the owner's for
about an hour and a half, and then goes off without shutting down: a crash, in the middle of
whatever Home Assistant's database or an update was writing. The guard shuts it down cleanly
before that.

**What it does.** `cave-power-guard.timer` starts `cave-power-guard.service` every minute, which
runs `/usr/local/sbin/cave-power-guard` (from `scripts/host/cave-power-guard.sh`) as root. It
reads the power supplies the kernel lists in `/sys/class/power_supply` and runs
`systemctl poweroff` only when all of this holds:

- the machine has a battery of its own: one of the type `Battery`, present, and not marked as a
  device's (the battery of a wireless mouse or keyboard has the scope `Device` and does not
  count);
- the machine lists an adapter, a supply of the type `Mains` or `USB`, beside the battery. The
  firmware of some cheap mini PCs lists a battery that is not there (0 %, `Discharging`), and the
  battery of a UPS or a peripheral may lack the scope; without an adapter beside it, a battery is
  not taken for the machine's own, or such a machine would shut down two minutes after every
  boot;
- no adapter is online, and a battery says `Discharging` (a laptop on its adapter that holds its
  battery at 60 % says `Not charging`, and counts as on mains);
- every battery of the machine is at 8 % or less (its `capacity`, or else `energy_now` against
  `energy_full`, or `charge_now` against `charge_full`), or says `Critical` where no percentage can
  be read; a battery whose charge cannot be read at all keeps the machine running;
- the machine started more than two minutes ago, so that someone who switched it on during a cut
  can log in and stop the timer (`sudo systemctl stop cave-power-guard.timer`).

On a machine without a battery of its own, a Raspberry Pi, a mini PC or a desktop, it finds none
and does nothing. Provisioning prints what the guard sees on the machine, in a line
`battery guard: …` of its last step: on a mini PC it should say `No battery of this machine's
own` or `No adapter (Mains or USB)`; on a laptop on its adapter, `Not on battery`. A minute
with nothing to do leaves no line in the journal: under its timer the guard writes a line only
when it shuts down or its threshold is wrong, and the unit keeps only systemd's messages of the
level notice and above (`LogLevelMax=notice`). The dry run below says what it sees at any time.
The shutdown is a warning:

```text
mains: none online; battery BAT0: 8 % (Discharging); threshold 8 %. On battery at or below the threshold: shutting down (systemctl poweroff). Press the power button once the power is back.
```

A shutdown during an update is an interruption like any other: `cave-recover.service` finishes it
at the next boot ([Interrupted updates](#interrupted-updates)).

**What it does not do: switch the machine on again.** Once the power is back, the machine stays
off until someone presses its power button. Many laptops have no setting that starts them when
the adapter gets power, and the owner's Lenovo IdeaPad has none. Look in the firmware's settings
(often called "Power on AC attach" or "AC power recovery"); if yours has one, switch it on, and
the server starts by itself when the power returns. A wake alarm in the machine's clock
(`rtcwake`) is not set, on purpose: the owner's laptop does not start from off by that alarm,
and on one that does, the alarm would start the machine while the power may still be cut, on a
battery that is already at its threshold, where it would run down to the crash that the guard is
there to prevent. So after a long cut, press the power button. Nothing tells you that the server
is off: `cave watch` ([Alerts](#alerts-without-home-assistant)) runs on the server itself.

**The threshold.** 8 % gives the owner's laptop several minutes for a shutdown that takes less
than one. An older battery whose percentage falls quickly at the end needs more. Set it in
percent, a whole number from 1 to 99, in a drop-in of the service, which provisioning leaves
alone:

```sh
sudo systemctl edit cave-power-guard.service
```

and write

```ini
[Service]
Environment=CAVE_POWER_GUARD_LOW=15
```

A value that is not a whole number from 1 to 99 is reported in the journal every minute, and 8 is
used.

**How to check it.** On the adapter and with the adapter pulled (wait a few seconds after pulling
it; it needs no root):

```sh
/usr/local/sbin/cave-power-guard --dry-run
systemctl list-timers cave-power-guard.timer          # a next run within a minute
journalctl -u cave-power-guard.service --since today  # empty, until it shut down or failed
```

The dry run says what it sees and what it would do: `Not on battery: nothing to do` on the
adapter; `On battery, not down to the threshold` without it; `would run systemctl poweroff` once
the battery is at the threshold; `No battery of this machine's own` on a machine without one. To
see a real shutdown without waiting for the battery, set the threshold above the battery's charge
as above, pull the adapter, and wait a minute; afterwards remove the drop-in:
`sudo rm -r /etc/systemd/system/cave-power-guard.service.d`, then `sudo systemctl daemon-reload`.

A server made before this existed may have a guard made by hand. Provisioning puts its own in the
same places, `/usr/local/sbin/cave-power-guard`, `cave-power-guard.service` and
`cave-power-guard.timer`, and replaces what differs, an owner other than root included; a guard
by hand under other names has to be removed by hand.

### Bluetooth, only when asked

Bluetooth is for [Bluetooth room sensors](bluetooth-sensors.md) only, and the guide says why it
is not set up by itself: the Wi-Fi of a laptop may share its antenna with it, and Home Assistant's
container needs more rights for it. Without the option `--bluetooth`, provisioning installs
nothing for it and says so in its last step (`adapter hci0 (USB 8087:0a2a): left alone`, or `no
adapter: nothing to do`). With it, it installs Debian's `bluez`, the drop-in
`/etc/systemd/system/bluetooth.service.d/cave-passive-scanning.conf` (from `scripts/systemd/`),
which starts `bluetoothd` with `--experimental` so that Home Assistant can scan passively, and
enables `bluetooth.service`. From then on every run keeps the drop-in as the release has it, with
the option or without, and restarts the service when it changed; it also enables and starts the
service again when it finds it disabled or stopped. It never removes Bluetooth; the guide's [ways
back](bluetooth-sensors.md#7-wi-fi-and-bluetooth-on-one-card) do, by removing the drop-in, after
which a run without the option leaves Bluetooth alone again. A masked `bluetooth.service` is left
masked, also one masked until the next boot (`systemctl mask --runtime`): the run says so and goes
on.

`/usr/local/sbin/cave-bluetooth` (from `scripts/host/cave-bluetooth.sh`), installed on every
server, says what the machine has: its adapters, rfkill, BlueZ, the service, passive scanning,
whether Home Assistant's container is given Bluetooth (`compose.override.yaml` linked to
`compose.bluetooth.yaml`) and the Wi-Fi's band. It changes nothing and needs no root. An update
carries `compose.bluetooth.yaml` like every file of the release; the link to it, which is
`compose.override.yaml`, stays, and `cave update` starts the new release with it.

## The host's files

An update changes the checkout and nothing on the host: the units of `scripts/systemd/` (the
drop-ins below it too) and the scripts of `scripts/host/` are installed by
`scripts/provision-host.sh`, by hand, as root. `cave status` compares each of them that is
installed with the checkout's, byte for byte, as the provisioning would install it (a unit with the
service user's name and the state directory in place), and says it in one line, on Debian or
Raspberry Pi OS run by systemd:

```text
Host files:  the installed units and scripts are the checkout's (14 compared)
Host files:  2 of 14 installed differ from the checkout's: cave-backup.service, cave-power-guard. `sudo /opt/cave/scripts/provision-host.sh` installs the checkout's; it leaves a timer you disabled disabled
```

Names are a unit's below `/etc/systemd/system` (a drop-in as `docker.service.d/cave-wait-for-dns.conf`)
or a script's below `/usr/local/sbin`. A file that is not installed is not compared (the Bluetooth
drop-in is there only when you asked for it), and a file that is installed but is a link or no
regular file differs. The release check's timer of an earlier release, which `cave update` renews
itself ([The Install button](#the-install-button-in-home-assistant)), counts as the release's. A
file the user may not read makes the line say `could not be compared: …` and names nothing. The line
changes no exit status. Nothing is installed from `cave status` or `cave watch`, and an update does
not install a unit either: it would let the checkout change what root runs.

`cave watch` runs the same comparison and alerts once, at once, `installed units or scripts differ
from the checkout's`, with the names and the command, and once `the host's files are the checkout's
again` when they are. A difference that appears while one is open is not alerted again. Nothing is
said while an update or another command holds the lock. Run

```sh
sudo /opt/cave/scripts/provision-host.sh
```

**A timer you disabled stays disabled.** The provisioning enables the timers it installs. A timer
that is installed and that systemd reports as `disabled` (`sudo systemctl disable --now
cave-backup.timer`, as [Turning automatic updates off](#turning-automatic-updates-off) describes)
is left so, and the run says it: `cave-backup.timer: disabled, as it was left; not enabled again`,
with the command that switches it on, `sudo systemctl enable --now cave-backup.timer`. A timer
whose unit is not installed yet is new and is enabled; only the state `disabled` is left alone, and
the path unit and the recovery service are always enabled. The two timers of Debian's own updates
([The server's own updates](#the-servers-own-updates)) are switched on by every run, as before.
`cave watch` still alerts that no backup was made when the backup timer stays off.

**After a restore onto another state directory** the path unit names the old one, so it shows in
`Host files` until the provisioning has run again ([Restoring](#restoring-a-backup)).

## The containers' rights

Every container drops all of Docker's default capabilities and adds back only those in the table,
none may gain another (`no-new-privileges`), and the root file system is read-only except Home
Assistant's:

| Service | Capabilities | What needs them | Root file system |
|---|---|---|---|
| `homeassistant` | `DAC_OVERRIDE`, `CHOWN`, `FOWNER` | It runs as root in its container and reads and writes the state directory, which is the service user's; `./cave bootstrap` gives the script token to the service user (`CHOWN`) and corrects its mode (`FOWNER`); the recorder's new `-wal` and `-shm` files get the database's owner (`CHOWN`) | Writable: Home Assistant installs into it the Python packages of an integration that the image lacks |
| `homeassistant` with `compose.bluetooth.yaml` | also `NET_ADMIN`, `NET_RAW` | [Bluetooth](bluetooth-sensors.md#3-bluetooth-for-home-assistant) | As above |
| `mosquitto` | `CHOWN`, `DAC_OVERRIDE`, `SETUID`, `SETGID` | Its start only: it makes the access control list's copy and its state its own, then becomes its own user, who has none | Read-only; `/mosquitto` in memory |
| `zigbee2mqtt` | `DAC_OVERRIDE` | It runs as root in its container and writes into the state directory | Read-only; `/tmp` in memory |
| `wmbusmeters` | `DAC_OVERRIDE` | It reads the meter files, which are the service user's ([costs.md](costs.md)) | Read-only; `/tmp` in memory |
| `sim` (the demo only) | None | | Read-only |

`tests/server/test_compose_grants.py` holds the list with the reason of each and compares it with the
Compose files. `tests/server/container_rights.py` compares what those ask for with what the kernel
says of the running processes, and looks for refused operations in the logs: for Home Assistant and
the broker in the pipeline's stack check, its demo and the server rehearsal, for the simulator and
wmbusmeters in the demo only. Zigbee2MQTT has no coordinator in the pipeline and ends at its start,
so only its log is looked at there, not its processes.

An update from a release before this list makes the containers anew with these rights. **It needs
nothing from you if Home Assistant has only what the guides of this repository set up**; otherwise
read the next section before it. The files the containers write have the same owners and modes as
before, so a rollback to the older release starts on them too. If a service does not become healthy
with the new rights, the update is rolled back as after any other failure.

### An integration you added that sends raw packets

Until this list, Home Assistant's container had `NET_RAW` from Docker's defaults, also without
Bluetooth; now it has it only with `compose.bluetooth.yaml`. Three integrations that no guide here
sets up need it, and none of them writes an error into Home Assistant's log without it:

| Integration | Without `NET_RAW` |
|---|---|
| Ping (ICMP) | Its connectivity sensor is off and its `device_tracker` says `not_home`, unless the server lets every group send pings: `cat /proc/sys/net/ipv4/ping_group_range` begins with `0`, as in `0 2147483647`. With `1 0`, the kernel's default, it does not |
| Nmap Tracker | `nmap` ends with `Couldn't open a raw socket`; the scan finds nothing and the devices it knew become `not_home` |
| Wake on LAN, as a switch in YAML with a `host` | It pings the host, as Ping does, so its state stays off; it still wakes the device. The button that the web interface adds pings nothing and needs nothing |

**If one of these trackers stands under `presence:` in `heating.yaml`, the heating then takes that
person to be away, although they are at home. The update still counts as healthy and is not rolled
back.** So whoever added one of the three gives Home Assistant `NET_RAW` before the update; it changes
nothing under the older release. `ls -l /opt/cave/compose.override.yaml` says how:

* It is a link to `compose.bluetooth.yaml`: there is nothing to do, that file gives `NET_RAW` already.
  Do not edit it through the link: it is a tracked file, and an update refuses a
  [changed checkout](#local-changes).
* It is a file of your own: add the `cap_add` line below to its `homeassistant` service.
* There is none: create it (`sudo -u cave nano /opt/cave/compose.override.yaml`) with

  ```yaml
  services:
    homeassistant:
      cap_add: [NET_RAW]
  ```

Compose merges it into the list; `cd /opt/cave && sudo -u cave ./cave up` puts it into effect.
After the update `cave status` shows a line `Raw packets` when Home Assistant has an entry of Ping
or Nmap Tracker that cannot work as the container is; it does not see a switch written in YAML.

Another right that an integration you added lacks usually shows in Home Assistant's log as
`Operation not permitted`, and is given in the same way.

## The server's own updates

`cave update` keeps the system's own code and images up to date; the operating system and Docker
are Debian's to update. `scripts/provision-host.sh` switches that on (its step 4, on every run,
also the first one of the script copied on its own), and `cave watch` alerts when it is stuck.

**What the provisioning sets up.** It installs Debian's `unattended-upgrades` if it is missing,
enables Debian's two daily timers that run it (`apt-daily.timer` fetches the package lists,
`apt-daily-upgrade.timer` installs, every morning from 06:00 within an hour), and writes its own
drop-in, `/etc/apt/apt.conf.d/52cave-unattended-upgrades` (root's, mode 644):

```text
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
Unattended-Upgrade::Origins-Pattern {
        "origin=Debian,codename=${distro_codename}-updates,label=Debian";
        "origin=Docker,label=Docker CE";
};
Unattended-Upgrade::Automatic-Reboot "true";
Unattended-Upgrade::Automatic-Reboot-WithUsers "true";
Unattended-Upgrade::Automatic-Reboot-Time "05:00";
```

Debian's own `50unattended-upgrades` is never edited: its patterns already take Debian's stable
release and its security updates (`trixie` and `trixie-security`), and the drop-in adds Debian's
stable updates (`trixie-updates`) and Docker's own repository, which the provisioning added for
Docker Engine and which Debian's patterns leave alone. Its two `APT::Periodic` switches win over
Debian's `20auto-upgrades`, which apt reads before it. A run of the script puts the drop-in back as
the release has it whenever it differs, in text, owner or mode.

**On Raspberry Pi OS** the same patterns take Debian's packages and Docker's, but not those of
Raspberry Pi's own repository (`archive.raspberrypi.com`, origin `Raspberry Pi Foundation`), where
the Pi's kernel and firmware come from: those are not installed by themselves. Install them by hand
now and then (`sudo apt update && sudo apt full-upgrade`, then `sudo reboot`), or add a pattern for
that origin in a file of your own (below, "Changing it").

**When it reboots.** Only when an installed update asks for it (`/var/run/reboot-required`, as a
new kernel does), and then at the next 05:00, also while someone is logged in: after the nightly
backup (02:30, up to ten minutes late) and `cave update` (03:30, up to fifteen minutes late, plus
its own few minutes), and before the morning's install. A reboot that meets an update all the same
is finished at boot by `cave-recover.service`
([Interrupted updates](#interrupted-updates)).

**What it means for the home.** An update of Docker restarts Docker's daemon, which stops the
containers; they come back by themselves (`restart: unless-stopped` in `compose.yaml`) within a
minute or two. A reboot takes the stack away for a few minutes; it comes back by itself, as the
rehearsal's part `reboot` shows. Meanwhile Home Assistant is away: the thermostats keep their last
setpoint and their frost protection, and nothing is switched. `cave watch` alerts only an outage
that lasts 15 minutes, so neither is reported when it goes as it should.

**What the watch says.** On Debian or Raspberry Pi OS run by systemd (anywhere else it looks at
none of this), every run of `cave watch` says one line, `OS updates: …`, and `./cave status` the
same in its line `OS updates`: switched on or not, when unattended-upgrades last finished a run,
and whether a reboot is pending, since when and for which packages. It alerts once, at once:

* `a reboot is pending for 3 days`: `/var/run/reboot-required` was written more than three days
  ago (its time is when the last update that asks for a reboot was installed). The automatic
  reboot did not happen: was `Automatic-Reboot` switched off? `sudo reboot` when it suits. Once the
  machine has booted, `the pending reboot was made` follows.
* `OS updates are not switched on`: `unattended-upgrades` is not installed (also when it was
  removed but not purged), or `APT::Periodic::Update-Package-Lists` or
  `APT::Periodic::Unattended-Upgrade` is unset or `0`, or `APT::Periodic::Enable` is `0`. A
  server provisioned before this release, or one whose owner installed Debian without it, gets this
  alert at the watch's first run with this release: run the provisioning again,
  `sudo /opt/cave/scripts/provision-host.sh`.
* `no OS updates for 3 days`: unattended-upgrades has not finished a run without an error for more
  than three days. Its sign is `/var/lib/apt/periodic/upgrade-stamp`, which Debian's
  `apt.systemd.daily` touches only when `unattended-upgrade` succeeded. `apt-daily-upgrade.service`
  is no sign: it ends successfully also when unattended-upgrade failed or did not run at all.
  `journalctl -u apt-daily-upgrade.service` and `/var/log/unattended-upgrades/` say why; a timer
  switched off by hand (`systemctl is-enabled apt-daily-upgrade.timer`) shows as this alert too,
  and the provisioning enables it again.

When it is over, once: `OS updates run again` after a finished run. Both three days are counted
from no earlier than the watch's first run with this release, or its first after a break of more
than six hours (the server was off), so neither a new server nor one switched on after a long
break, whose timers catch up within the hour, hears of it early. A file the service user cannot
read, or `apt-config` failing, is said in the line and alerts nothing.

**Checking it by hand:**

```sh
apt-config dump APT::Periodic Unattended-Upgrade   # the switches, the origins, the reboot
systemctl list-timers 'apt-daily*'                 # the next runs
sudo unattended-upgrade --dry-run --debug          # what it would install, with its "Allowed origins"
ls -l /var/run/reboot-required /var/lib/apt/periodic/upgrade-stamp
```

**Changing it.** Leave `52cave-unattended-upgrades` as it is: the next run of the provisioning
puts it back. A file of your own that apt reads after it wins for a single value, for example
`/etc/apt/apt.conf.d/60local-reboot` with `Unattended-Upgrade::Automatic-Reboot-Time "04:30";`. A
pattern cannot be taken out that way, only added. Without automatic reboots
(`Unattended-Upgrade::Automatic-Reboot "false";` in such a file) a pending reboot is alerted after
three days, which is what that alert is for.

## The server rehearsal

The tests in `tests/ops/` run every command above with real files and real Git, but with Docker
faked, as an ordinary user, without systemd and without a power cut. The server rehearsal
(`.github/workflows/server-rehearsal.yml`, its scripts in `tests/server/`) runs them for real: on
GitHub's runner it starts a Debian 13 virtual machine from Debian's official cloud image (a dated
build whose SHA-512 is kept in `tests/server/debian-13-genericcloud-amd64.sha512` and checked
before every use), with QEMU and KVM, and does everything inside it over SSH, as root and as the
service user, under systemd, with a real Docker.

**Three machines side by side**, each on a runner of its own. The first four parts, `runner`,
`machine`, `provision` and `install`, set the machine up and run on every one. After them each has
its own parts, one after the other:

- **`updates and restores`** has `backup`, `update`, `update-broken`, `restore`, `reboot`, `unplugged`,
  `power-cut`, `down-up`, `offsite`, `from-release` and `from-older-release`. They share a machine
  because each stands on what the ones before it left: `restore` restores the state an update made,
  `reboot`, `unplugged` and `power-cut` follow on the restored directory, `down-up` lists every alert so
  far, and the last three start from that home.
- **`the Install button and the repair`** has `used-home`, `update-button` and `repair`. The first makes
  the home that the other two start from, with the commands that make it on a server; `repair` goes back
  over the releases that `update-button` tried.
- **`the watch`** has `watch`, which mostly waits in real time.

A part that stands on something an earlier one left has to find it on its own machine. For what the
scripts hand on by name (release tags, archives, counts of alerts), `tests/server/test_machines.py`
fails when it does not; for the rest, the part itself fails. The job `server rehearsal` judges the machines
together (`tests/server/verdict.py`) and is the one check to look at. It is red when a job failed,
was cancelled or was skipped without a reason that holds, and when a part ran in no job or a
setup part not on every machine, even if every job is green.

**What it proves**, each part a script and each assertion a line of the log with its name and how
long it took:

| Part | What happens | What it asserts |
|---|---|---|
| `runner` | The runner's CPUs, memory, disk and KVM. | KVM is there; without it the run stops. |
| `machine` | The image is downloaded, verified and booted; the time zone in which it is midday ("The time of day", below); the owner's `apt-get full-upgrade` of [install.md](install.md#1-put-the-operating-system-on-the-machine). | Debian 13, Python 3.11 or newer, the zone set and 12 or 13 o'clock on the machine. |
| `provision` | [install.md](install.md#3-provision-the-host), steps 3 and 4: `provision-host.sh` copied on its own (dry run, then for real, its check of the operating system included, while a process holds apt's locks for 30 seconds as Debian's daily apt run can), the clone, the second run from the checkout. | The first run met the locks held, said it waits and tries again, and succeeded once they were free; the service user, its directories and their modes, Docker's key, the three timers with a next run, the nightly backup and update further away than the longest rehearsal (else the run stops there), the recovery enabled, which unit runs as whom, the backup ordered after the recovery at boot, a third run changes nothing, Debian's own `50unattended-upgrades` unchanged by the three runs; the host's two scripts root's, Docker's drop-in loaded with its wait before dockerd and no start timeout, the battery guard's timer within a minute, the guard finding no battery on the machine and its run leaving no line in the journal; no BlueZ without `--bluetooth`, and with it (on a machine without an adapter) BlueZ whose `bluetoothd` takes `--experimental`, the drop-in loaded with it, root's, the service enabled and not failed, `cave-bluetooth`'s report, and a later run without the option keeping it; the backup timer disabled by hand, a run that leaves it disabled and says so, and the timer enabled again. |
| `install` | Steps 5 to 8: `init`, `.env`, the pull, `check`, `up`, `bootstrap`, `apply` with a room. | Owners and modes of `.env`, the token and the mount points, `status`, `Host files` saying the installed units and scripts are the checkout's, the watch as the service user with Docker; Home Assistant's container from `compose.yaml` without D-Bus, NET_ADMIN, NET_RAW or MKNOD, and with `compose.bluetooth.yaml` on the host's system bus, BlueZ there, with NET_ADMIN and NET_RAW and still without MKNOD; the running containers' processes with the rights of [The containers' rights](#the-containers-rights) and no refused operation in their logs; `apply`'s record of the dashboard it made (the service user's, the release's commit, the file's checksum), so that nothing is owed; a home without `lamps.yaml` has no directory of generated automations and nothing recorded for them. The server's configuration, read only (work package 53): the sockets that listen equal `tests/server/listening.txt`; every path the provisioning and the commands create has the owner and mode of `tests/server/modes.txt`; no unit of cave is more exposed by `systemd-analyze security` than `tests/server/unit-exposure.txt` allows. The operating system's own updates ([The server's own updates](#the-servers-own-updates)): `unattended-upgrades` installed and both daily apt timers enabled, the drop-in root's with mode 644, both switches on as apt reads them, Debian's stable updates and Docker's repository among the origins a dry run of `unattended-upgrade` allows, the reboot at 05:00 also with users logged in; the watch's line says they are switched on, and nothing about them was alerted; `status` has the line. |
| `backup` | First the home with options: every optional file of the table in `ops/cave_ops/integrations.py`, from `tests/server/options/` (invented values; nothing in them asks a service outside), is put beside a `heating.yaml` with presence and applied with `cave apply`; a value is written into the stores (`tests/server/ha.py`, `seed`) and Home Assistant restarted. Then `cave-backup.service`, as its timer starts it. | Every optional file is applied (the copy equals the file, and `status` says so where it has a line), its integration's config entry is loaded with an entity available, or its automations run, or the floor plan's dashboard shows its floor; every integration's store has its value (`tests/server/options.py`; a new row of the table without its file fails `tests/server/test_options.py`). The archive is root's, mode 600, holds neither `.cave/ops` nor the lock; `.cave` and the lock are the service user's afterwards; `apply` works; no alert. |
| `update` | Three newer releases, each installed by `cave-update.service`: one that changes a document only, one that changes Home Assistant's configuration only, one that changes the broker's image and the dashboard generator. | What the release file says each restarts (`[]`, `["homeassistant"]`, both); for the first, `Nothing was restarted`, Home Assistant and the broker in the same containers, no snapshot; for the second, `Only homeassistant restarted`, a new Home Assistant container beside the same broker, a snapshot of Home Assistant's state alone; `restarted` in the record each time; how long Home Assistant was away, from the journal. After the three, every optional file is in effect and every store what it was. For the third, `Installed …`, the recovery after it found nothing, the new image runs and the previous one is kept, the snapshot, a clean checkout without root's files, the dashboard made by the new release's generator (its own first line, the journal line, the record naming the release and still the service user's), no reload of the generated automations, which the release does not change, `apply` works, no alert. |
| `update-broken` | First the release below refused before the switch, its applied `heating.yaml` set aside for the run, with the live area registry one minor version older, which Home Assistant's check would migrate on the live state (issue #168). An image of the broker pulled by its digest only; a release whose broker never becomes healthy; `sudo ./cave update`, and a file written into the state once the switch has begun. | For the refusal: exit status 1 after Home Assistant's check ran on a copy of the state, the stored files that check reads byte for byte as before, the copy gone. The digest-only image listed with the tag `<none>`; exit status 2, `Rolled back`, the file written during the switch gone (the snapshot was put back), its image and the digest-only one removed and the others kept, `Failed` in `status`, the alert `update rolled back` with only its fixed words, the next run skips it; the used-up snapshot gone and those of the two installed updates kept. After the rollback, every optional file is in effect and every store what it was; the bins' store, changed during the switch, shows that the stores were put back and not only left. |
| `restore` | A backup by hand, a file and a line of `.env` written after it, and the backup restored onto the same directory; a restore that stops half-way (an entry made immutable), then `--undo`; a restore killed after it put the state and `.env` in place, then `--undo`; a restore onto a new directory with `--data`. | What was written after the backup is gone, the `.env` from before kept; no owner or mode changed and no path lost (the commands' own working files, `.cave/ops`, and the Install button's directories, `.cave/update`, which no backup holds, left aside); `status`, `update`, `apply` and `backup` refuse while half-way, with their exit status; the undo brings back what was there before, the `.env` it puts back is the service user's; the alerts `restore stopped half-way`, `no backup: …` and the watch's `healthy again`; the new directory's owners equal the old one's, and the stack runs from it. After the first restore, after the first `--undo` and on the new directory, every optional file is in effect and every store what it was: a meter reading recorded after the backup is gone after the first restore and on the new directory, and one recorded before the half-way restore is there again after its `--undo`. But for the switch for arrival opening, which no backup holds and which is off. At its end the optional files are taken out again: each update and restore validates every one in a container of its own, and the parts after this one run the home without them, and no applied copy but the heating's is left. |
| `reboot` | `sudo reboot`. | The stack is back by itself, the recovery ran after Docker and exited 0, the previous boot's journal is kept, the timers' next runs (02:30 and 03:30 plus their delays), Docker waited for a nameserver before it started, the battery guard ran and exited 0, no reboot pending any more and the watch's line on the operating system's updates saying so, the drop-in of unattended-upgrades still there, no alert. |
| `unplugged` | Requirement R1 ([concept](concept.md)) when it counts most, a restart during an outage: the machine refuses everything it and its containers send beyond private, link-local and multicast addresses, and every DNS question that leaves it, in IPv4 and IPv6 (`tests/server/unplug.sh`, a unit that runs before Docker), then `sudo systemctl reboot` as in `reboot`. The block is in the machine; the runner keeps its contact with GitHub. A stand-in thermostat for the room, discovered over the broker as a Zigbee one is. | Before the block the internet is reached from the machine, from Home Assistant's container and from a container on the stack's network, and after the reboot each is refused (`tests/server/probe_outside.py`); the stack is healthy again, at most two minutes later than after the reboot with the internet; Home Assistant answers, no set-up of it ran into its time-out, the watch finds the stack healthy; a target set on the room's thermostat as the dashboard sets it is the room's target, the thermostat's, and the command on the broker; no alert. Then traffic is let out and the stand-in removed, also when the part fails. |
| `power-cut` | The machine killed hard twice during the nightly update: while it stops the stack, and while it starts the new release, after a file was written into the state and flushed to the disk; and a third time during an update by hand, while Git writes the new release's files (a filter makes it wait at one of them). | For each phase what [Interrupted updates](#interrupted-updates) says: the previous release again and not marked failed, or the full rollback (the file written during the switch gone, the new release's file removed, the release marked failed, the state it replaced kept as the only snapshot, with that file in it, and named); a clean checkout; `Running now` in `status` during the update; for the third, `cave` cannot be imported before the cut, and afterwards makes the checkout whole before the recovery; one alert for each update rolled back, none for the power cuts themselves. |
| `used-home` | The home an owner has when he presses Install, which is no fresh installation: every optional file put in place, a newer release installed by the nightly update, a backup restored onto a new state directory, the provisioning run again and the optional files taken out, one release published and never tried, and the nightly update to the next one stopped by `systemctl stop` once its switch has begun. | The newer release runs healthy; Home Assistant runs from the new directory and the installed units are the checkout's; after the stopped update that release is back and healthy, the stopped one marked failed and the other not; one alert, `update rolled back`. |
| `update-button` | The Install button and the check in Home Assistant (concept section 4.6), with `CAVE_AUTO_UPDATE=0` throughout and three more releases (the first changes nothing a service runs, the last changes Home Assistant's configuration only): the button not set up as after the first update to this release (units removed, the directories made by Docker), then provisioned; Install while a backup's name holds the lock; forged requests written from inside the Home Assistant container, and a character device placed by root; Check for updates; the path unit stopped; Install of a broken release; Install stopped by `systemctl stop` during its switch; the release check's hourly timer of an earlier release put back. | `Install button: NOT SET UP` with the units, the directories and the command, the repair issue, Install and the check refused without a request, the nightly run putting the directories right with the same inodes and notifying once, `ready` after the provisioning; the release notes headed by the offered and the installed release, each change after the release that brought it, the release in between that failed and the one never tried included; the release check's timer every 15 minutes, the earlier one counted as `ready` and renewed by the nightly unit to the release's own file, its next run within 16 minutes; the request waiting for a backup, then installed by the path unit's one run, the entry back and not in progress, `Installed …`, the dialog having said beforehand that it should not restart Home Assistant, `Nothing was restarted` and Home Assistant in the same container; what the release file says the other two restart; each forged request refused with its rule in fixed words, removed, nothing installed, `/etc/shadow` unchanged, the path unit still active, no line of their content in the journal; the check run as the service user's `cave-release-check.service`, a second within the minute refused; Install refused after 60 seconds with the request gone; the rollbacks with the file written during the switch gone, the entry back on the previous release, `update rolled back` twice. |
| `down-up` | `down`, the watch, `up`; a lock held under a name written before and after its process started. | `NOT STARTED … on purpose`, nothing to report; who holds the lock, as Linux's `/proc` tells a reused process number apart; every alert of its machine so far, in order; after the updates and restores, `docker image ls --digests` with one line per repository and tag and the digest last, images named by tag and pinned by digest side by side, and the alert URL's token in no journal. |
| `watch` | On a machine of its own, right after `install`: Home Assistant's container stopped without `cave`, left so in real time; `cave up`. | One alert after 15 to 20 minutes (a run later if the run at which it was due found the lock held, by a release check or another command), no second one, the all-clear after `up`, a run every five minutes as the service user, the alert's fixed words, the URL's token in no journal, no alert from the installation before. |
| `repair` | An installed release that stops working later ([The installed release does not work](#the-installed-release-does-not-work)): four more releases, two with a heating that does not start while a file is in Home Assistant's directory. The first is installed by `sudo ./cave update` over `ssh -tt`, whose client is killed when the update says that it stops Home Assistant ([When the SSH connection drops](#when-the-ssh-connection-drops)). That file is written and Home Assistant restarted; `sudo ./cave update --back`, then, with the number of the database's schema raised, `--state keep`, then `--state snapshot`; the next nightly update; the second such release and its fault; the third release, whose broker is never healthy, by hand, with the allocators' receiver in the stack and not plugged in; the fourth release by the nightly update. | The machine ended the session of the cut connection while the record said that the switch was in flight (otherwise the part stops: the cut missed its moment); the update ends by itself with that release installed and healthy, nothing in flight, the outcome in the record and the journal, and no `cave` or `docker compose` process left. Without a choice `--back` names both releases and the snapshot and changes nothing; with it the release from before runs healthy with the state from before (the file gone), today's state is in a snapshot, the checkout is clean, and the nightly update skips the release that was left and the two between. `--state keep` refuses the database with the newer schema and stops nothing. After the third release Home Assistant and the broker run again as they did, not healthy, the receiver's service is named, no way back is left to finish, and `an update did not repair the stack` is the only alert since `update-button`. The fourth release is installed over the stack that is not healthy, which is healthy afterwards, with today's state. At its end every alert of its machine, in order, and, as in `down-up`, the listing of the images and the alert URL's token in no journal. |
| `offsite` | The backup outside the home with Debian 13's `age` and `rclone` as `provision-host.sh --offsite` installs them; the provider is a folder of the machine through rclone's local backend ([offsite.md](offsite.md); work package 75). | No alert since `down-up`; nothing of it without `--offsite`; the user and the directories' owners and modes; a key made on a terminal and confirmed; the unit's run uploads, reads back and tests; the upload user can read neither the archive, `.env` nor the key; the journal lacks the key; a changed byte fails the test with one alert and the all-clear follows; a fresh checkout without `.env` fetches the archive byte for byte with the imported key, and it restores onto a new state directory. |
| `from-release` | The newest release published on GitHub (not a draft or pre-release) that is an ancestor of the commit under test, served by the machine's stand-in for GitHub as a repository of its own; the home of the parts before stopped with its timers; that release cloned into `/opt/cave-published` with its state in `/var/lib/cave-published`, `init`, the pull, `up`, `bootstrap`; the commit under test published on top of it and installed by `sudo ./cave update` (work package 62). | The checkout is the published release, whose `init` made every client's broker login; `Installed …` with the stack healthy, `status` naming the new release and a healthy stack; the containers with their rights and no refused operation in their logs, on the state the published release wrote; the password file with every login and no other; after the update the broker has Home Assistant and the health check each under its own login (since the two containers last started, so also after an update that restarts neither); the access control list in force (Home Assistant's login reads a topic of its own, the health check's does not); a clean checkout without root's files. This home has no optional file: after the update it has no directory of generated automations, nothing recorded for them and nothing of the laundry. |
| `from-older-release` | Last on its machine, only in the weekly run and on demand with `older` (below): `from-release` again, from the newest release published at least 30 days ago, but never one before the oldest release that can update directly to the current code (the last entry of `ops/update-steps.txt`, today `v2026.12.21.4`; that one while it is younger than 30 days), after the stack, checkout and state of `from-release` are removed. The machine's summary names the release, and says when that bound decided. | The same as `from-release`. |

**How to start it**: it runs on every push to `main`, in the pipeline's run, whose release waits
for it ([When a release is made](#when-a-release-is-made)); once a week; on every pull request that
changes `ops/`, `cave`, `scripts/`, what an update carries to a server (`compose.yaml`,
`compose.bluetooth.yaml`, `homeassistant/`, `mosquitto/`, `tools/`), the update's integration in Home Assistant
(`custom_components/cave_update/`) or the rehearsal itself; and on demand:

```sh
gh workflow run server-rehearsal.yml                       # every part but from-older-release
gh workflow run server-rehearsal.yml -f parts=restore      # the parts up to restore
gh workflow run server-rehearsal.yml -f older=true         # every part, from-older-release too
gh run watch                                               # follow it
```

`parts` names the last part to run, in the order of the table, for working on the rehearsal itself; the
parts after it are left out on every machine. A run on demand, like
the weekly one, releases nothing; with a last part before `watch`, the watch's machine is not
started. The summary of the job `server rehearsal` lists each part with its outcome and what is
wrong; each machine's job (`updates and restores`, `the Install button and the repair`, `the watch`) has a
summary of its own with the durations, every failed assertion and every known finding. The artifacts
`server-rehearsal-logs-updates`, `server-rehearsal-logs-button` and `server-rehearsal-logs-watch` hold
the machines' journals, `cave status` and the alerts. On `main` they are in the pipeline's run, whose jobs of the rehearsal
begin with `server rehearsal (main) / `.

**When the part `from-older-release` runs**: in the weekly run and on demand with `older`, not on a
pull request and not on a push to `main`, whose release waits for the run. Every other run records
it as `skipped`, and the summary of the job `server rehearsal` says so. A server installs one release
a night, however many were made since, so it jumps over many; one that was off for weeks jumps over
hundreds. The oldest it starts from is the last release in `ops/update-steps.txt`, the list from which the
servers learn what they must not jump over ([When a change needs two
releases](#when-a-change-needs-two-releases)); so a change that a server on that release cannot
install, and that came without an entry, turns the weekly run red.

**After a catch-up with main**: a pull request has to be up to date with `main` before it is merged,
so every merge sends the other open pull requests through their checks again. The rehearsal of a
pull request has to be green on its latest commit, except after a catch-up (a rebase onto the
current `main`) that cannot have changed its result. Then the green rehearsal of the commit before
the catch-up still counts, and the merge need not wait for the new run. Whoever merges checks it,
from the repository's root:

```sh
gh run list -w server-rehearsal.yml -b <branch> --json headSha,event,conclusion  # <head before>
git fetch origin
git range-diff origin/main <head before> <head after>      # every commit: "="
base=$(git merge-base <head before> <head after>)
git log --no-renames --format= --name-only "$base"..origin/main | grep -Ev '^docs/|\.md$|^tests/'
git log --no-renames --format= --name-only "$base"..origin/main -- tests/server tests/tools
                                                           # the last two print nothing
```

`<head before>` is the commit of a green run of the event `pull_request`; a run on demand does not
count. `<head after>` is the pull request's head after the catch-up. The range diff shows that the
pull request's own changes are the same; a conflict resolved in the catch-up changes a commit and so
fails it. The other two show that no commit on `main` since the old base touched anything but
documents (`docs/`, Markdown files) and tests outside `tests/server/` and `tests/tools/`. They list
every file any of those commits touched, without rename detection, so a file moved into `docs/` is
still listed under its old path, and a file changed and changed back is listed too. That matters
because the pull request's run tested `main` as it was at the push, which may be later than the old
base; every file that differs between that `main` and the current one was touched by a commit in
the range (`main` takes squash merges only, so there are no merge commits to miss). The list is an
allowlist on purpose: the rehearsal runs much more than the paths that start it. It loads every
integration under `custom_components/` in Home Assistant and validates and reloads the heating with
`cave apply`, reads `compose.bluetooth.yaml`, `compose.sim.yaml` and `zigbee2mqtt/`, and applies a
heating file from `tests/tools/golden/`. So a change from `main` to any of these, or to a file added
later, needs the new run.

The new run still starts and is not cancelled, and the push to `main` runs the rehearsal on the
same code again: a release waits for that run to be green
([When a release is made](#when-a-release-is-made)). The rule is for the rehearsal only: `ci-ok`,
which the ruleset requires, and the ARM64 run still have to be green on the latest commit.

**When the part `watch` runs**: on a push to `main`, in the weekly run and on demand, always. On a
pull request only when it changes a path the part tests; otherwise its machine is not started (the
job `the watch` is skipped), and the summary of the job `server rehearsal` lists the part as
`skipped` with the reason. The paths are those of `tests/server/scope.py`: the `cave` script, `ops/cave_ops/cli.py`
and every module that `cave watch` and `cave up` import, directly or through others (read from
their imports, so a new import counts at once), `scripts/systemd/cave-watch.service` and
`cave-watch.timer`, `scripts/provision-host.sh`, which installs them, and of the rehearsal its
helpers (`lib.sh`, `vm.sh`), the four setup parts (`install` starts the alert receiver), the
receiver, `12-watch.sh`, `known-findings.tsv`, `scope.py` itself, `summary.sh`, `verdict.py` and the
workflow. A change elsewhere, to
another command, `compose.yaml` or the Home Assistant configuration, is tested by the other parts
and the pipeline, and the watch with it on the next push to `main`.

**How long it takes**: about 32 minutes, the time of the watch's machine (30 to 36); on a pull request
that skips the watch about 26, the time of the longer of the other two, which take about as long as each
other. (Added up from the parts' times of 28 December 2026, when one machine ran every part but the
watch and took 47 minutes.) The setup takes 4 to 5 minutes on each machine, depending on how fast the
runner installs QEMU. The part `watch` takes 25 to 30: the alert 15 to 20 minutes after the stop,
one more run to see that no second alert follows, the all-clear within five minutes. Of the other
parts `repair` takes about 10: the release that does not repair the stack 5, the one that does nearly 3,
and in each of them `cave update` gives a stack that is not healthy its two minutes to settle first.
`update-button` takes about 7 (three updates, two of them rolled back, and Install's 60 seconds without
the path unit), `restore` 5 to 6, `update` 3 to 4, `update-broken` 2 to 3, `power-cut` 2
for its first two cuts,
`used-home` about 3, and the rest about one or less. The weekly run and a
run with `older` take 2 to 3 minutes longer by the part `from-older-release`. Each machine's job
stops after 90 minutes.

The home with options (parts `backup` to `restore`, and `used-home`) is about 5 of these minutes on the first machine and 1 on the second: each `apply`,
update and restore of those parts runs one container more for every optional file.

**The time of day**: the machine's nightly timers fire at 02:30 (the backup, plus up to 10
minutes) and 03:30 (the update, plus up to 15) in its local time. A run at those hours met the
real backup or update beside its own: an extra alert, or a release installed by the timer
(issue #143).
The machine boots in UTC, so the part `machine` gives it, before the provisioning installs the
timers, the time zone in which it is midday at that moment: `Etc/GMT-12` to `Etc/GMT+11`, chosen
from the hour in UTC (`noon_zone` in `tests/server/lib.sh`; in these names the sign is POSIX's,
`Etc/GMT-5` is five hours ahead of UTC). Every run is then a run at midday, whenever it starts: the
timers stay installed, enabled and active as on a server, and their next runs are more than eight
hours from the whole run. The part `provision` checks that the next runs of `cave-backup.timer` and
`cave-update.timer` are further away than the 90 minutes of a machine's job, and stops the run with their times
when they are not, rather than letting it fail by chance later. What the rehearsal asserts holds
in each of these zones. Most of it does not read the zone at all: the commands write their times in
UTC (the lock's holder its own in local time, which `cave status` reads back the same way), the
containers keep the `TZ` of `.env`, and the release check's timer counts minutes past the hour.
Two parts do read the machine's local time, and expect what holds in any zone: the part `machine`
that it is 12 or 13 o'clock there, and the part `reboot` that the backup's next run is between
02:30 and 02:40 there and the update's between 03:30 and 03:45, as their timers fire.

**Known findings** are listed in `tests/server/known-findings.tsv` with their issue: such a
failure is reported and does not fail the run, and one that starts to pass fails it until the line
is removed.

**What it does not cover**, and why it does not weaken what it asserts about the server:

* Raspberry Pi OS, an ARM processor and an SD card: the machine is Debian 13 on x86-64. The
  commands are the same Python and the same Docker; what differs is speed and the card's wear.
  The images, the stack and the provisioning's packages on ARM64 are what
  [the ARM64 run](#the-arm64-run) shows; the rehearsal itself cannot run there, for want of KVM.
* Real devices: there is no coordinator and no FRITZ!Box, as on a server before its devices.
  `COMPOSE_PROFILES` and the FRITZ! variables stay empty, so the stack is Home Assistant and the
  broker, exactly what [install.md](install.md#7-check-and-start) starts without a coordinator.
  Zigbee2MQTT's container never runs; its entry in the state does.
* GitHub: releases come from a Git server in the machine (`git://127.0.0.1`), made from the commit
  under test and tagged by the release job's own planner; the images come from the real
  registries. A check of the same run clones the public repository over HTTPS as the service user.
* A real power cut: QEMU is killed, so whatever the machine had not written to its disk is lost,
  but the disk itself does not fail half-way through a write, as a card or a cheap SSD can.
* A battery and Wi-Fi: the machine has neither, and its network is up before Docker starts. The
  rehearsal shows that the battery guard and Docker's wait are installed and run at boot, and
  that the guard leaves a machine without a battery alone; what the guard decides on a laptop
  (on the adapter, on battery, at the threshold, two batteries, a mouse's battery) and how long
  Docker waits for which file are shown by `tests/ops/test_power_guard.py` and
  `tests/ops/test_wait_for_dns.py` on a fake `/sys/class/power_supply` and a fake
  `/etc/resolv.conf`. A real battery running down stays for the server
  ([A server with a battery](#a-server-with-a-battery), "How to check it").
* The receiver is a few lines of Python in the machine, not ntfy on the home network, and the
  timers' nightly times are read, not waited for.
* A router that answers nothing: the part `unplugged` refuses at once, so it does not show what a
  time-out on every connection would do, nor what a real router answers to names. The release
  server of the rehearsal is in the machine, so a release check that cannot reach GitHub is not
  shown either. And the rehearsal's home has no integration that asks the internet, so a start
  that waits for one is not shown: it has no weather location (no test asks Met.no), no DWD
  warnings, no mailbox, no push to a phone and no FRITZ!Box. [Hardware acceptance](hardware-acceptance.md#610-the-internet-unplugged) has it
  once on the real home.
* Waiting that shows nothing is left out. The part `update-button` shows the server's 5 minutes
  between installs refusing an install that comes too soon; before its next two installs it moves
  the server's memory of the last accepted install (`.cave/ops/requests.json`) instead of waiting
  for the rest of the 5 minutes. Before the first of them it moves it to 290 seconds ago, where
  a valid install is still refused, and then to 305, where the install is taken. In its
  scenario 2 the install waits for a backup only seconds, not a minute: the backup's name holds
  the lock until the checks of the wait have run, and its process is then stopped, rather than
  ending by itself. The broken releases' broker runs its health check every 2 seconds instead of
  30, so that Docker gives up on it after about 25 seconds rather than 2 minutes; the update fails
  at the same point and rolls back the same way. In the part `repair` the release that does not repair
  the stack is tried with `--timeout 120`: its way back ends at a release whose heating does not start
  either, so it waits that whole time, and what it waits for, Home Assistant's container passing its own
  health check, comes after 10 to 14 seconds. The restore's all-clear comes from a run of the
  watch started as its timer starts it; the part `watch` shows the timer's own runs.
* The owner's `sudo` asks for no password in the machine. Debian's daily apt timers stay on, as
  on a server: `apt-daily.timer` is persistent and has a random delay of up to twelve hours, so it
  can hold the package lock right after the first boot. `provision-host.sh` waits for the lock;
  the part `provision` does not leave that to chance and holds apt's locks itself
  (`tests/server/hold-apt-lock.py`: the lock of the package lists and dpkg's lock, taken with
  `fcntl` as apt takes them) while the script's first run starts.

## The ARM64 run

A Raspberry Pi is ARM64; the pipeline and the server rehearsal run on x86-64. The ARM64 run
(`.github/workflows/arm64.yml`) runs on GitHub's ARM64 runner, `ubuntu-24.04-arm`, which is free
for a public repository ([GitHub's hosted runners](https://docs.github.com/en/actions/reference/runners/github-hosted-runners),
read on 28 November 2026: 4 processors, 16 GB of memory).

**What it proves**, on ARM64:

| Part | What it asserts |
|---|---|
| `runner and provisioning` | What the runner offers (processor, Docker, `/dev/kvm`), in the job summary. `provision-host.sh --dry-run` names Docker's repository for `arm64`. In a Debian 13 container for ARM64 the script's dry run takes the system for Debian 13, the base packages install from Debian's repository, Docker's key matches the script's fingerprint, and Docker's five packages are in Docker's `trixie` repository for `arm64` and their installation resolves. |
| `e2e` | The same jobs as the pipeline's `e2e` ([CLAUDE.md](../CLAUDE.md) and `e2e.yml` list their parts): the stack check, the simulator image built and run, the cards alone in a browser and first-run setup in one job; the scenarios on the demo in parts side by side, one with the dashboard in a browser. Every running container, and every image the job pulled or built, is built for `arm64` and runs as `aarch64` (`tests/e2e/check-processor.sh`; the pipeline asserts the same for x86-64). |
| `arm64` | The one check of the run: both parts succeeded. Its summary lists what the run does not cover, with the reason, and how long each step took. |

**How to start it**: it runs on a pull request that changes what can differ by processor
(`compose.yaml`, `compose.sim.yaml`, `sim/Dockerfile` and its ignore file, `uv.lock`,
`pyproject.toml`, `scripts/provision-host.sh`, `e2e.yml`, `.github/actions/`, `tests/e2e/`) or the
run itself; on `main` once a week; and on demand:

```sh
gh workflow run arm64.yml
gh run watch
```

It is not part of `ci-ok`: when it ran on a pull request it has to be green on the latest commit
before the merge. GitHub does not enforce that (the ruleset requires `ci-ok` only), and no later run
stops the release, so whoever merges looks at the check `arm64` as well. A branch is merged only when
it is up to date with `main`, so a change of an image or a package merged by this rule has passed it.
It does not run again for the push, and no release waits for it
([When a release is made](#when-a-release-is-made)): what this repository's Python and YAML do is
the same on both processors, and if that is ever wrong, the weekly run shows it, up to a week
after the release. The names of its end-to-end artifacts end in `-arm64`.

**How long it takes**: about as long as the pipeline's `e2e`, whose jobs run side by side: 15 to 17 minutes in December 2026 with the scenarios in three parts, and about 13 expected since they run in four (`tests/e2e/shard.py` balances them by their measured times). On the runner
Home Assistant became healthy from a fresh state in about 13 seconds (x86-64: about 8), and the
stack check took about two minutes (x86-64: about one and a half). A runner is not a Raspberry Pi:
on a Pi's processor and an SD card or USB disk the first start takes several minutes
([install.md](install.md#7-check-and-start)). `cave up` waits up to 5 minutes by default,
`cave update` and `cave restore` up to 15, and Home Assistant's health check allows 3 minutes
before it counts failures: none of them came near its limit on the runner, and whether they are
enough on your Pi is for the first start to show.

**What it does not cover**: Raspberry Pi OS itself, the Pi's boot, its speed, an SD card, and
everything the server rehearsal shows (systemd, the timers, updates, restores, a power cut): the
runner has no KVM ([`actions/runner-images` issue 14062](https://github.com/actions/runner-images/issues/14062)),
so the rehearsal stays on x86-64. Section 6 of [hardware-acceptance.md](hardware-acceptance.md#6-the-server)
says what that leaves for a Raspberry Pi.

**A red weekly run.** GitHub tells the owner of a scheduled run that failed. When the same step is
green on x86-64, the releases since the last green run may not work on a Raspberry Pi: fix it at
once, or withdraw them ([Withdrawing a bad release](#withdrawing-a-bad-release)). Until then a
Raspberry Pi's nightly update would try to install such a release. The update
protects itself as on every server ([How an update works](#how-an-update-works)), in one of three
ways, each with a notification:

* An image whose tag has no ARM64 build at all fails the pull ("no matching manifest"): nothing
  is changed, and the next night tries again.
* An image that Docker pulls although it is built for x86-64 only (a tag or digest of that one
  build; Docker warns that the platform does not match and pulls it anyway) does not run on the
  Pi. If it is Home Assistant's, the configuration check that runs in the new image before
  anything is touched cannot run: nothing is changed, and the next night tries again.
* If it is the broker's or Zigbee2MQTT's, nothing runs in it before the switch, so the update
  stops the stack and starts the new release, whose container does not start (`exec format
  error`); the stack does not become healthy, the update rolls back to the release before, and
  that release is marked failed and not tried again.

To see the last runs on `main`:

```sh
gh run list --repo oxydonth/cave_system --workflow arm64.yml --branch main --limit 5
```

## The security scan

Known vulnerabilities and insecure patterns in what the system is made of are looked for by
tools, every day and on every pull request that changes what they read (work package 53). A
scan that asks a vulnerability database changes its answer without the repository changing, so
it never decides `ci-ok` or the release: a vulnerability published overnight must not stop an
unrelated pull request.

**What runs where.**

| Where | What | Asks the network |
|---|---|---|
| `lint` (`make lint`) | zizmor over `.github/` (permissions wider than a job needs, actions not pinned to a commit, credentials and caches that cross a trust boundary; settings and their reasons in `.github/zizmor.yml`); Ruff's security rules (`S`) over the code, with the ignores of `pyproject.toml` and, line by line, `# noqa` with its reason; actionlint | No |
| `lint` (`make versions`) | Every image of `compose.yaml` pinned by tag and digest, no digest pinned twice | No |
| `.github/workflows/security-scan.yml`, job `dependencies` (`make scan`) | pip-audit over every package `uv.lock` locks, on every platform, Home Assistant's own dependencies included, in the Python Packaging Authority's advisory database; each digest pin still its tag's, and a multi-platform index with x86-64 and ARM64 | Yes |
| the same, job `images` | Grype over the images of `compose.yaml` and the simulator image built from `sim/Dockerfile`, from "high" upwards | Yes |
| the same, job `codeql` | GitHub's CodeQL over the Python code and the workflows | Yes |
| the same, job `home-assistant` | No scan: [a newer Home Assistant](#a-new-home-assistant) than the pinned one | Yes |
| the server rehearsal, part `install` | The sockets that listen, the owners and modes, each unit's exposure, the machine's own updates set up as [The server's own updates](#the-servers-own-updates) says ("The server rehearsal", above) | No |

The workflow runs every day on `main`, on demand (`gh workflow run security-scan.yml`), and on a
pull request that changes `uv.lock`, `pyproject.toml`, a Compose file, `sim/Dockerfile`, Python
code, `cave`, `scripts/`, `.github/` or `security/`. It uses the event `pull_request` only, never
`pull_request_target`, and no secrets; only the jobs `codeql` (its results, into the
repository's code scanning) and `home-assistant` (issues) may write. Each scan's job ends with the verdict against the accepted list
(`security/scan.py`). On a development machine `make scan` runs the job `dependencies` and `make
scan-images` (Docker) the job `images`, and both name every finding; CodeQL is below.

**What fails a pull request.** Only what it brings. When the verdict would fail, the same verdict
is taken of the pull request's base, the first parent of the merge commit that GitHub checks out,
and what the base's verdict says as well is counted ("main has too") and does not fail:

| Job | The base's findings |
|---|---|
| `dependencies` | pip-audit over the base's `uv.lock`, when its packages differ; a digest pin that the base has too does not fail either |
| `images` | For a pinned image that the base names too, what was just found. Another image of the base is pulled and scanned, and the base's simulator image is built from the base's files and scanned. A pull request that changes none of `compose.yaml`, `compose.sim.yaml`, `sim/`, `pyproject.toml`, `uv.lock`, `security/` and `.github/` is not scanned at all: its images are `main`'s |
| `codeql` | `main`'s alerts in code scanning, open and dismissed |

Only `main` counts as a base: a pull request into another branch is judged in full, since moving
it to `main` later starts no new run. A finding is the base's only if the pull request adds
nothing to it: CodeQL's rule at more places of a file than `main` has alerts there, or a known
vulnerability in a package of an image that did not have it there, is the pull request's. The
places are counted, not compared: where `main` has an alert that is not accepted, a pull request
that removes one place of that rule and adds another in the same file passes. A rule
that the accepted list names for a file is accepted at every place of that file, and a
vulnerability named for an image in every package of it. `main`'s alerts are as old as its last
daily run, so a finding fixed on `main` that day and brought back before the next run passes.

The base's accepted list judges the base: a finding taken off the list, an entry left behind by a
fix and a new review date in the past are the pull request's. An entry that is past its review
date on `main` is `main`'s. When the base cannot be told (the checkout is not that merge commit,
an image of the base cannot be pulled, the alerts cannot be read), every finding fails. So does a
registry that does not answer about a digest. A run of `main`, daily or on demand, fails for
every finding that is not accepted.

**Where the results are, and who sees them.** The log and the summary of a run are public. A
known vulnerability of a public package or image is public already, and a pull request's run names
those the pull request brings. Findings that are not accepted and are `main`'s, or whose origin
cannot be told, are counted only: there is no private place for pip-audit's and Grype's results,
so the owner reads them by running `make scan` or `make scan-images` on their own machine (which
scans that machine's processor: an ARM64 Mac gets the ARM64 images, the workflow the x86-64
ones). A finding in the system's own code (CodeQL) goes to the repository's code scanning
(**Security**, **Code scanning**), which only people with write access see; the log gives its
count only. A finding that a pull request brings in its own new lines is shown on that pull
request; that code runs nowhere yet. A weakness that someone could use against a running server is
reported and fixed privately ([SECURITY.md](../SECURITY.md)), never written into an issue, a pull
request or a log while it works.

**Accepting a finding.** `security/accepted.yaml` holds the findings that stay, one entry per
reason: the scanner, where the finding is (a package, an image's repository, a file), its
identifiers, the reason, the date, and a review date at most 90 days later. The verdict fails on
a finding the list does not name, on an entry past its review date, and on an identifier that
matches nothing any more (the finding was fixed: remove it, as with
`tests/server/known-findings.tsv`). A finding in a dependency that follows Home Assistant's pin
names the upgrade it waits for and is renewed with new dates while that upgrade has not come.
Ruff and zizmor keep their exceptions where they live, each with its reason.

**When the daily run is red.** Open the run's summary for the counts, and run `make scan` or `make
scan-images` for the names. For a new finding of a package or an
image: update it if a fixed version exists and the update is ours to make (Dependabot proposes
the tools, the Actions, Mosquitto, wmbusmeters and the simulator's base image), or accept it
with a reason in a pull request. A finding of Home Assistant's image or of a library it pins
waits for the Home Assistant upgrade; accept it naming that. An entry past its review date is
looked at again and renewed or removed. A finding of CodeQL is read in code scanning, then fixed,
accepted, or dismissed there with a reason. A digest that is no longer its tag's means the
registry moved the tag: find out why before pinning the new digest. GitHub turns a scheduled
workflow of a public repository off after 60 days without activity in the repository; after a
quiet spell check that it still runs (`gh workflow enable security-scan.yml`).

**The images pinned by digest.** Home Assistant, Mosquitto, Zigbee2MQTT and wmbusmeters are pinned
as `name:tag@sha256:<digest>`, so that a server pulls exactly the image that was scanned. The
digest is that of the tag's multi-platform index (x86-64 and ARM64 both), not that of one
platform's image. A bump by hand (Home Assistant, Zigbee2MQTT) changes tag and digest together;
`docker buildx imagetools inspect <name>:<tag>` prints the index's digest. Dependabot proposes
Mosquitto and wmbusmeters with both.

**The scanners' own versions.** Each is pinned in one place and gets its updates from
Dependabot: pip-audit and zizmor in the `dev` group of `pyproject.toml` (and in Dependabot's
`allow` list); Grype's image and gitleaks' image in `security/scanners.Dockerfile`, which is
never built but read by Dependabot's docker ecosystem and by the workflow; CodeQL with its
action in the workflow (Dependabot's Actions updates). Grype was chosen over Trivy because
Trivy's releases and actions were compromised in March 2026 (Trivy's advisory
GHSA-69fq-xp46-6x23); Grype's two published advisories concern registry credentials, and the
workflow gives it none: it reads images saved to files, without Docker's socket.

**CodeQL on a development machine.** The workflow's job `codeql` names the version (the bundle of
its codeql-action, CodeQL 2.27.7 for v4.39.7) and the query suites (the default ones,
`python-code-scanning.qls` and `actions-code-scanning.qls`), and reports everything on a pull
request too. To run the same before pushing a new query or a change it might flag, from a clean
checkout (no `.venv` in it), with that version's bundle from github/codeql-action's releases:

```sh
codeql database create /tmp/cave-db --language=python --source-root=. --build-mode=none
codeql database analyze /tmp/cave-db codeql/python-queries:codeql-suites/python-code-scanning.qls \
  --format=sarif-latest --output=/tmp/cave-python.sarif
```

and the same with `actions`. Its results stay on that machine; they belong in code scanning, not
in a pull request.

**The history.** Every branch and tag of a fresh clone, as they are since the history's rewrite
of 11 December 2026, was scanned once with gitleaks (the image of `security/scanners.Dockerfile`)
on 11 December 2026: its findings were the invented example keys of the simulated allocators,
nothing real. To repeat it, offline, from a fresh clone:

```sh
git clone https://github.com/oxydonth/cave_system.git /tmp/cave-history
image=$(sed -nE 's/^FROM ([^ ]+) AS gitleaks$/\1/p' security/scanners.Dockerfile)
docker run --rm --network none -v /tmp/cave-history:/repo:ro "${image}" \
  git /repo --log-opts=--all --redact --no-banner
```

The commits that GitHub keeps for old pull requests are not part of a clone and are not scanned:
removing them is GitHub Support's to do, on the owner's request. GitHub's own secret scanning
and push protection, and the owner's push hook, go on as before.

**The server's own security updates.** The scan looks at the images and the Python packages, not
at the server's operating system. That one installs its own updates, Debian's and Docker's, by
itself: the provisioning switches Debian's `unattended-upgrades` on, and `cave watch` alerts when
it is stuck ([The server's own updates](#the-servers-own-updates)). The rehearsal's part `install`
checks that it is set up as described there.

### A new Home Assistant

The version of Home Assistant is pinned, and Dependabot ignores it (`make versions` says why the
places move together). So that a new release does not wait for somebody to think of looking, the
security scan's run of `main` on Mondays, or a run on demand, compares the pin of `compose.yaml`
with the newest release of
[Home Assistant](https://github.com/home-assistant/core/releases) (`security/ha_release.py`). When
that one is newer it opens the issue "Home Assistant: a release newer than the pinned one", or
updates the one that is open, and closes it once the pin has caught up. An issue closed by hand
stays closed until a still newer release is out. It raises no version and changes nothing else,
and it does not run on a pull request. A run that cannot compare the two is red.
