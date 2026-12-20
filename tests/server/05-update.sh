#!/usr/bin/env bash
# shellcheck disable=SC1091,SC2016 # lib.sh is found at run time; commands for the machine are in single quotes, to expand there
# Part "update": newer releases appear, and the nightly update installs each, started by its
# systemd unit as the timer would start it (docs/operations.md, "How an update works"). Each
# restarts what runs something it changes, and no more (work package 47):
#
# 1. Release 1n changes a document only: nothing is stopped, no snapshot is taken, and Home
#    Assistant and the broker keep running in the same containers.
# 2. Release 1h changes Home Assistant's configuration only: Home Assistant alone is stopped,
#    snapshotted and started again; the broker keeps running.
# 3. Release 2 names an older broker image and a dashboard generator of its own: the whole stack
#    restarts, the update pulls a second image and the first stays behind as the previous
#    release's.
#
# Before each, the release check says in the release file what installing it restarts, as Home
# Assistant's dialog shows it; after each, how long Home Assistant was away is printed, from the
# journal: from the line that stops it to the line that says it is installed and healthy.

. "$(dirname "$0")/lib.sh"
part update

STATUS=/var/lib/cave/.cave/update/status

# publish NAME: publish release NAME of releases.sh, and remember its tag as tag-NAME.
publish() {
  local tag
  tag=$(vm "sudo bash forge.sh publish $1") || return 1
  echo "release $1 is ${tag}"
  remember "tag-$1" "${tag}"
}

machine_time() {
  vm 'date +%s'
}

# The unit is a oneshot with ExecStopPost: `systemctl start` returns once cave update has ended,
# and the recovery after it may still be running. Wait for the unit to be inactive again.
run_the_nightly_update() {
  vm 'sudo systemctl start cave-update.service'
  local status=$?
  wait_until 600 2 vm '[ "$(systemctl show -p ActiveState --value cave-update.service)" != deactivating ]'
  return "${status}"
}

update_journal() {
  vm 'sudo journalctl -u cave-update.service --no-pager -o cat'
}

# away_for SINCE: how long Home Assistant was away in the update run started after SINCE (the
# machine's seconds): from the line that stops it (or the whole stack) to the line that says the
# release is installed and healthy; "0 s" when nothing was stopped.
away_for() {
  vm "sudo journalctl -u cave-update.service --since @$1 -o short-unix --no-pager" |
    awk '
      / Stopping (the stack|homeassistant[ ,])/ && !stopped { stopped = $1 }
      / Installed v[0-9.]+ \(was / { installed = $1 }
      END {
        if (!installed) { print "no install in the journal"; exit 1 }
        if (!stopped) { print "0 s: nothing was stopped"; exit 0 }
        printf "%.1f s, from the stop to the install\n", installed - stopped
      }'
}

# container NAME: its id and when it started, as Docker says.
container() {
  vm "sudo docker inspect --format '{{.Id}} {{.State.StartedAt}}' cave-$1-1"
}

restarts_offered() {
  vm "sudo cat ${STATUS}/release.json" | jq -c .restarts
}

restarted_recorded() {
  vm "sudo cat /var/lib/cave/.cave/ops/update.json" | jq -c .last_result.restarted
}

broker_image() {
  vm "sudo docker inspect --format '{{.Config.Image}}' cave-mosquitto-1"
}

# The broker's images as `docker image ls` names them: repository and tag, or repository and
# digest for an image pulled by its digest, as a release that pins one pulls it (the tag <none>).
broker_images() {
  vm "sudo docker image ls --digests eclipse-mosquitto --format '{{.Repository}} {{.Tag}} {{.Digest}}'" |
    awk '{ print ($2 == "<none>" ? $1 "@" $3 : $1 ":" $2) }' | sort | xargs
}

previous_release() {
  vm "sudo python3 -c 'import json; print(json.load(open(\"/var/lib/cave/.cave/ops/update.json\"))[\"previous\"][\"release\"])'"
}

snapshots() {
  vm 'sudo ls /var/lib/cave/.cave/ops/snapshots | xargs'
}

# snapshot_entries NAME: the state entries a snapshot copied (`copied`; `entries` lists all there were).
snapshot_entries() {
  vm "sudo cat /var/lib/cave/.cave/ops/snapshots/$1/snapshot.json" | jq -c .copied
}

# The first lines of the heating dashboard: release 2's generator begins it with
# "# Rehearsal release 2." (releases.sh).
dashboard_head() {
  vm 'sudo head -n 3 /var/lib/cave/homeassistant/dashboards/heating.yaml'
}

commit_of() {
  vm "sudo -u cave git -C /opt/cave rev-parse $1^{commit}"
}

# The release check runs every 15 minutes and would fetch the releases by itself, beside the
# checks this part runs: its timer waits, with no check running, until `cave status` has shown
# that it does not fetch release 2.
pause_the_release_check() {
  vm 'sudo systemctl stop cave-release-check.timer' || return 1
  wait_until 150 2 vm '[ "$(systemctl show -p ActiveState --value cave-release-check.service)" = inactive ]'
}

alerts_before=$(alert_count)
step "the release check's timer paused" pause_the_release_check

# --- 1. A release that changes nothing a service runs
step "publish release 1n: a document only" publish r1n
step "the release check, as the service user" cave update --check
check "the release file says that installing it restarts nothing" equals "[]" restarts_offered
step "note Home Assistant's container" remember ha-before-1n "$(container homeassistant)"
step "note the broker's container" remember broker-before-1n "$(container mosquitto)"
started_1n=$(machine_time)
step "start cave-update.service, as its timer does" run_the_nightly_update
check "the unit ran and exited 0" equals "success 0" unit_outcome cave-update.service
check "the journal says: Installed release 1n, nothing restarted, no snapshot needed" \
  contains "^Installed $(recall tag-r1n) \(was $(recall tag1)\); the stack is healthy\. Nothing was restarted: the release changes nothing a service runs, so Home Assistant kept running, and no snapshot was needed\.\$" \
  update_journal
check "Home Assistant kept running in the same container" \
  equals "$(recall ha-before-1n)" container homeassistant
check "the broker kept running in the same container" \
  equals "$(recall broker-before-1n)" container mosquitto
check "no snapshot was taken" equals "" snapshots
check "the record says it restarted nothing" equals "[]" restarted_recorded
check "cave status names release 1n" contains "^Release: +$(recall tag-r1n)\$" cave status
step "how long Home Assistant was away" away_for "${started_1n}"

# --- 2. A release that changes only what Home Assistant runs
step "publish release 1h: a comment in Home Assistant's configuration" publish r1h
step "the release check, as the service user" cave update --check
check "the release file says that installing it restarts Home Assistant alone" \
  equals '["homeassistant"]' restarts_offered
step "note Home Assistant's container" remember ha-before-1h "$(container homeassistant)"
step "note the broker's container" remember broker-before-1h "$(container mosquitto)"
started_1h=$(machine_time)
step "start cave-update.service, as its timer does" run_the_nightly_update
check "the unit ran and exited 0" equals "success 0" unit_outcome cave-update.service
check "the journal says: Installed release 1h, only Home Assistant restarted" \
  contains "^Installed $(recall tag-r1h) \(was $(recall tag-r1n)\); the stack is healthy\. Only homeassistant restarted, the other services kept running" \
  update_journal
check "Home Assistant runs in a new container" \
  lacks "$(recall ha-before-1h)" container homeassistant
check "the broker kept running in the same container" \
  equals "$(recall broker-before-1h)" container mosquitto
check "the snapshot holds Home Assistant's state alone" \
  equals '["homeassistant"]' snapshot_entries "0001-$(recall tag-r1n)-to-$(recall tag-r1h)"
check "the record says it restarted Home Assistant alone" \
  equals '["homeassistant"]' restarted_recorded
step "how long Home Assistant was away" away_for "${started_1h}"

# --- 3. A release that changes what every service runs
step "publish release 2: main moves on, the release job tags it" publish r2
remember tag2 "$(recall tag-r2)"
check "cave status, before the update, does not know release 2 yet (it does not fetch)" \
  lacks "$(recall tag2)" cave status
check "the dashboard is the one release 1 made (apply, part install)" \
  lacks '^# Rehearsal release 2\.$' dashboard_head
step "the release check, as the service user" cave update --check
check "the release file says that installing it restarts Home Assistant and the broker" \
  equals '["homeassistant","mosquitto"]' restarts_offered
step "the release check's timer started again" vm 'sudo systemctl start cave-release-check.timer'
started_2=$(machine_time)
step "start cave-update.service, as its timer does" run_the_nightly_update
check "the unit ran and exited 0" equals "success 0" unit_outcome cave-update.service
check "the journal says: Installed release 2 (was release 1h)" \
  contains "^Installed $(recall tag2) \(was $(recall tag-r1h)\); the stack is healthy\. The snapshot of the state from before the update is kept as " \
  update_journal
check "the dashboard is release 2's: the update made it with release 2's generator" \
  contains '^# Rehearsal release 2\.$' dashboard_head
check "the journal says the dashboard was regenerated with release 2" \
  contains "^The heating dashboard was regenerated with $(recall tag2)\.\$" update_journal
check "the record names release 2 as the dashboard's maker, root left it the service user's" \
  equals "cave $(commit_of "$(recall tag2)") same" dashboard_record
check "a home without lamps.yaml, updated: still no directory of generated automations (18.4)" \
  equals "absent null" lamps_state
check "a home without laundry.yaml, updated: still nothing of the laundry (17.4)" \
  equals "absent 1 0" laundry_state
check "the update had Home Assistant reload no automation" \
  lacks 'reloaded its automations|could not be told to reload them' update_journal
check "the recovery after the run (ExecStopPost) found nothing to recover" \
  contains '^No interrupted update: nothing to recover\.$' update_journal
check "the fetch as the service user, started by root, left no message about /root (6.1)" \
  lacks '/root' update_journal
check "cave status: release 2 installed, healthy, the update's result" \
  contains "^Last update: .*Installed $(recall tag2) \(was $(recall tag-r1h)\)" cave status
check "cave status exits 0 and names release 2" contains "^Release: +$(recall tag2)\$" cave status
check "the broker runs release 2's image" equals "$(broker_tag_of "$(recall tag2)")" broker_image
check "release 1's broker image is kept as the previous release's" \
  equals "$(printf '%s\n' "$(broker_tag_of "$(recall tag-r1h)")" "$(broker_tag_of "$(recall tag2)")" | sort | xargs)" \
  broker_images
check "the update record names release 1h as the previous release" \
  equals "$(recall tag-r1h)" previous_release
check "the snapshots of both restarts are kept; the one of release 2 holds every entry" \
  equals "0001-$(recall tag-r1n)-to-$(recall tag-r1h) 0002-$(recall tag-r1h)-to-$(recall tag2)" \
  snapshots
check "the record says it restarted both services" \
  equals '["homeassistant","mosquitto"]' restarted_recorded
step "how long Home Assistant was away" away_for "${started_2}"
check "the checkout is clean and has no file of root's" \
  equals "" vm 'sudo -u cave git -C /opt/cave status --porcelain; sudo find /opt/cave -user root'
check ".cave and its lock are the service user's" \
  equals "cave cave" vm "sudo stat -c '%U' /var/lib/cave/.cave /var/lib/cave/.cave/lock | xargs"
check "the service user can apply after the update" exits 0 cave apply
check "an installed update sends no alert" equals "${alerts_before}" alert_count
