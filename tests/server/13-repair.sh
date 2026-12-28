#!/usr/bin/env bash
# shellcheck disable=SC1091,SC2016 # lib.sh is found at run time; commands for the machine are in single quotes, to expand there
# Part "repair": an installed release stops working after it was installed healthy
# (docs/operations.md, "The installed release does not work"). Release 8 has a heating that does
# not start while a file is in Home Assistant's directory: a fault that shows with a stored value,
# at the next restart. The part writes that file and restarts Home Assistant.
#
# 0. Release 8 is installed by `sudo ./cave update` over an SSH connection that drops while the
#    update stops Home Assistant ("When the SSH connection drops"): the update finishes by itself.
# 1. The way back: `sudo ./cave update --back` says what the choices mean and changes nothing; with
#    `--state keep` it refuses a database whose schema is newer than the older release reads; with
#    `--state snapshot` release 5 runs again, healthy, with the state from before release 8, and
#    the next nightly update brings back neither release 8 nor the two between, 6 and 7.
# 2. The repair that fails: release 9 has the same fault, which shows after its install too, and
#    release 9b, tried over it, has a broker that is never healthy. Release 9 runs again as it did,
#    every service that ran before included. Meanwhile the allocators' receiver is in the stack and
#    not plugged in: its service does not start and keeps nothing else from starting.
# 3. The repair: the nightly update installs release 10 over release 9, although the stack is not
#    healthy, and it is.
# 4. The install whose end is missing in the record: the record is put back to what it said during
#    the switch, as a disk that is full at the end leaves it. The recovery records the release as
#    installed, by the mark the update left, and stops nothing.

. "$(dirname "$0")/lib.sh"
. "$(dirname "$0")/hangup.sh"
part repair

DATA=$(state_dir)
FAULT=${DATA}/homeassistant/rehearsal-fault

# The fault shows: its file is written and Home Assistant restarted; done when `cave status` says
# that the heating did not start.
the_fault_shows() {
  vm "sudo touch ${FAULT}" || return 1
  cave restart --no-wait homeassistant || return 1
  wait_until 240 5 contains 'config entry of cave_heating is setup_error' cave status
}

journal_since() {
  vm "sudo journalctl -u cave-update.service --since @$1 --no-pager -o cat"
}

running_services() {
  vm "sudo docker ps --format '{{.Label \"com.docker.compose.service\"}}' | sort | xargs"
}

newest_snapshot() {
  vm "sudo ls ${DATA}/.cave/ops/snapshots" | tail -n 1
}

alerts_before=$(alert_count)
check "no alert came between the part update-button and this part" \
  equals "$(recall alerts-after-update-button)" echo "${alerts_before}"
before=$(checkout)

# --- 0. The connection drops during the update to release 8
step "publish release 8" publish 8
since=$(vm 'date +%s')
step "sudo ./cave update over SSH, and the connection drops while it stops Home Assistant" \
  update_and_drop_the_connection "${DATA}" "${before}" "$(recall tag8)"
step "it ends by itself, and leaves no cave or docker compose process" wait_until 600 2 no_command_left
check "nothing is in flight, and the record says installed, exit status 0" \
  equals "nothing in flight; last: installed $(recall tag8) 0" update_record "${DATA}"
check "the outcome is in the journal" \
  contains "^cave update: Installed $(recall tag8) \\(was ${before}\\)" \
  vm "sudo journalctl -t cave --since @${since} --no-pager -o cat"
check "release 8 is installed" equals "$(recall tag8)" checkout
check "and healthy" exits 0 cave status

# --- 1. The way back
step "its fault shows at a restart of Home Assistant" the_fault_shows
check "cave status exits 1" exits 1 cave status
step "sudo ./cave update --back, without a choice" vm 'cd /opt/cave && sudo ./cave update --back > ~/back.log 2>&1; status=$?; cat ~/back.log; exit $status'
check "it names both releases" \
  contains "^$(recall tag8) is installed; the update came from ${before}\\." vm 'cat ~/back.log'
check "and the snapshot of Home Assistant's state" \
  contains "puts back the state of homeassistant from before the update \\([0-9]{4}-${before}-to-$(recall tag8), " \
  vm 'cat ~/back.log'
check "and changed nothing: release 8 is checked out" equals "$(recall tag8)" checkout
# As a newer Home Assistant would leave it; the running one reads the number at its start only, and
# the state from before, put back below, does not have it.
step "raise the number of the database's schema" \
  vm "sudo python3 -c 'import sqlite3, sys
database = sqlite3.connect(sys.argv[1], timeout=60)
with database:
    database.execute(\"INSERT INTO schema_changes (schema_version, changed) VALUES (999, CURRENT_TIMESTAMP)\")
' ${DATA}/homeassistant/home-assistant_v2.db"
check "sudo ./cave update --back --state keep exits 1" \
  exits 1 vm 'cd /opt/cave && sudo ./cave update --back --state keep > ~/back.log 2>&1; status=$?; cat ~/back.log; exit $status'
check "it says that the older release would record nothing" \
  contains "${before} would record no history: the database has the schema 999 " vm 'cat ~/back.log'
check "nothing was stopped" lacks '^Stopping the stack' vm 'cat ~/back.log'
check "nothing of the look at the database is left" vm "sudo test ! -e ${DATA}/.cave/ops/recorder"
step "sudo ./cave update --back --state snapshot" \
  vm 'cd /opt/cave && sudo ./cave update --back --state snapshot > ~/back.log 2>&1; status=$?; cat ~/back.log; exit $status'
check "it says that it went back, and with which state" \
  contains "^Went back from $(recall tag8) to ${before}\\. The state from before the update to $(recall tag8) was put back" \
  vm 'cat ~/back.log'
check "the release from before is checked out" equals "${before}" checkout
check "the state is the one from before: the file is gone" vm "sudo test ! -e ${FAULT}"
check "today's state is in the newest snapshot, the file with it" \
  vm "sudo test -e ${DATA}/.cave/ops/snapshots/$(newest_snapshot)/data/homeassistant/rehearsal-fault"
check "the stack is healthy" exits 0 cave status
check "the checkout is clean and has no file of root's" \
  equals "" vm 'sudo -u cave git -C /opt/cave status --porcelain; sudo find /opt/cave -user root'
night=$(vm 'date +%s')
step "the next nightly update" run_the_nightly_update
# Releases 6 and 7 (the part update-button) lie between the two, so going back leaves them as well.
left="failed on [0-9-]{10} [0-9:]{5} UTC \\(the owner went back to ${before}\\)"
check "it skips release 8 and the two between, 7 and 6, and names no other" \
  contains "^$(recall tag8) ${left}; $(recall tag7) ${left}; $(recall tag6) ${left} and are skipped until a newer release appears or \`sudo \\./cave update --force\` is run\\.\$" \
  journal_since "${night}"
check "and the release from before stays" equals "${before}" checkout

# --- 2. The repair that fails
step "publish release 9" publish 9
step "the nightly update installs release 9" run_the_nightly_update
check "release 9 is checked out" equals "$(recall tag9)" checkout
check "and healthy" exits 0 cave status
step "its fault shows at a restart of Home Assistant" the_fault_shows
step "publish release 9b" publish 9b
step "the allocators' receiver in the stack, not plugged in" \
  vm "sudo -u cave sed -i 's|^COMPOSE_PROFILES=.*|COMPOSE_PROFILES=radio|; s|^CAVE_WMBUS_RECEIVER=.*|CAVE_WMBUS_RECEIVER=im871a|; s|^CAVE_WMBUS_DEVICE=.*|CAVE_WMBUS_DEVICE=/dev/serial/by-id/not-there|' /opt/cave/.env"
# The heating of release 9 does not become healthy, so the way back waits its whole --timeout. Two
# minutes are enough for Home Assistant's container to pass its own health check (it takes 10 to 14
# seconds here), without which it does not run again as it did; what comes after that shows nothing.
check "sudo ./cave update, by hand, exits 2" exits 2 vm \
  'cd /opt/cave && sudo ./cave update --timeout 120 > ~/not-repaired.log 2>&1; status=$?; cat ~/not-repaired.log; exit $status'
check "it says that release 9 runs again as it did" \
  contains "The release before it, $(recall tag9), was not healthy either and runs again as it did" \
  vm 'cat ~/not-repaired.log'
check "and that the receiver's service did not start" \
  contains 'wmbusmeters did not start' vm 'cat ~/not-repaired.log'
check "release 9 is checked out" equals "$(recall tag9)" checkout
check "every service that ran before runs" equals "homeassistant mosquitto" running_services
check "no way back is left to finish" \
  contains '^No interrupted update: nothing to recover\.' sudo_cave update --recover
step "the receiver out of the stack again" \
  vm "sudo -u cave sed -i 's|^COMPOSE_PROFILES=.*|COMPOSE_PROFILES=|; s|^CAVE_WMBUS_RECEIVER=.*|CAVE_WMBUS_RECEIVER=|; s|^CAVE_WMBUS_DEVICE=.*|CAVE_WMBUS_DEVICE=|' /opt/cave/.env
      sudo docker rm --force cave-wmbusmeters-1"

# --- 3. The repair
step "publish release 10" publish 10
night=$(vm 'date +%s')
step "the nightly update, over a stack that is not healthy" run_the_nightly_update
check "the unit ran and exited 0" equals "success 0" unit_outcome cave-update.service
check "it says that release 10 repaired it" \
  contains "^Installed $(recall tag10) over $(recall tag9), which was not healthy; the heating runs again\\." \
  journal_since "${night}"
check "release 10 is checked out" equals "$(recall tag10)" checkout
check "the stack is healthy" exits 0 cave status
check "the state is today's: the file is still there" vm "sudo test -e ${FAULT}"

# --- 4. The install whose end is missing in the record
check "the update left its mark: the commit it found healthy" \
  equals "$(vm 'sudo -u cave git -C /opt/cave rev-parse HEAD')" vm "sudo readlink ${DATA}/.cave/ops/proven-healthy"
step "the record says that the switch is under way" \
  vm "sudo python3 -c 'import json, os, sys
path = sys.argv[1] + \"/update.json\"
record = json.load(open(path))
before = record[\"previous\"]
record[\"switch\"] = {\"phase\": \"switching\", \"from_commit\": before[\"commit\"],
    \"from_label\": before[\"release\"], \"to_release\": sys.argv[2],
    \"to_commit\": os.readlink(sys.argv[1] + \"/proven-healthy\"), \"snapshot\": sys.argv[3],
    \"ran\": [\"homeassistant\", \"mosquitto\"]}
json.dump(record, open(path, \"w\"))
' ${DATA}/.cave/ops $(recall tag10) $(newest_snapshot)"
containers=$(vm 'sudo docker ps --quiet --no-trunc | sort | xargs')
check "the recovery exits 0" exits 0 sudo_cave update --recover
check "nothing is left to finish" \
  contains '^No interrupted update: nothing to recover\.' sudo_cave update --recover
check "release 10 is still checked out" equals "$(recall tag10)" checkout
check "no container was made again" \
  equals "${containers}" vm 'sudo docker ps --quiet --no-trunc | sort | xargs'
check "and the state is still today's" vm "sudo test -e ${FAULT}"
step "the file is removed" vm "sudo rm ${FAULT}"
check "the service user can apply" exits 0 cave apply
check "the only alert is that of the repair that failed" \
  equals "cave-server: an update did not repair the stack (token: true)" alert_titles_after "${alerts_before}"
# The last part of its machine: every alert of it, in order, from the parts used-home, update-button
# and this one, as the part down-up has it for the machine of the updates and restores; and what
# the installs and rollbacks of these parts left of images and in the whole journal.
check "every alert of this machine, in order" \
  equals "$(printf '%s\n' \
    "cave-server: update rolled back (token: true)" \
    "cave-server: update rolled back (token: true)" \
    "cave-server: update rolled back (token: true)" \
    "cave-server: an update did not repair the stack (token: true)")" \
  alert_titles_after 0
check "docker image ls --digests prints one line per repository and tag, digest last (6.8)" \
  image_listing_as_documented
check "the alert URL's token is in no journal" equals 0 token_in_the_journal
