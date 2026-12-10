#!/usr/bin/env bash
# shellcheck disable=SC1091,SC2016 # lib.sh is found at run time; commands for the machine are in single quotes, to expand there
# Part "update-button": the update in Home Assistant (docs/operations.md, "The Install button in
# Home Assistant"; concept section 4.6). Home Assistant is asked as an owner's browser asks it,
# over its API with the script token, an administrator's (tests/server/ha.py, run in its
# container). At the start release 2 runs and releases 3 and 4 have failed; CAVE_AUTO_UPDATE is 0
# throughout, so that only the button installs.
#
# 1. The button not set up, as after the first update to this release: the units missing, the two
#    directories made by Docker as root's. Home Assistant says so and writes nothing; the nightly
#    unit puts the directories right and says so once; the provisioning sets the button up.
# 2. Install of release 5 while a backup's name holds the lock, until the backup ends.
# 3. Forged requests, written from inside the Home Assistant container: each refused and removed.
# 4. Check for updates: release 6 offered within the check's 90 seconds, as the service user.
# 5. The path unit stopped: Install fails after 60 seconds and leaves nothing behind.
# 6. Install of release 6, which does not become healthy: rolled back.
# 7. Install of release 7, stopped in its switch with `systemctl stop`: rolled back.
# 8. A request run cut off: the last request as a kill leaves it, ended by the boot's recovery.
#
# Between 1 and 2, the release check's timer of an earlier release (hourly by day) is put back and
# the nightly unit renews it to this release's every 15 minutes (work package 44).
#
# The spacing of 5 minutes between installs is the server's own rule, and scenario 3 shows it
# refusing an install that comes too soon. What is left of the 5 minutes before the installs of
# scenarios 6 and 7 is not waited for in real time: the server's memory of the install it last
# accepted is moved back instead, as if the time had passed (install_age). Before scenario 6 it is
# first moved to 290 seconds ago, where a valid install is still refused as too soon, and then to
# 305 seconds ago, where the install is taken: the rule's boundary lies within those 15 seconds.
# Not 295: the request takes a few seconds to be judged (at 296 to 299 s in run 47710415887), and
# on a slow runner it could reach the 300 s boundary, be taken, and spoil the scenarios after it.

. "$(dirname "$0")/lib.sh"
part update-button

DATA=$(state_dir)
STATUS=${DATA}/.cave/update/status
REQUESTS=${DATA}/.cave/update/request
HOME_ASSISTANT=cave-homeassistant-1
PROVISION=/opt/cave/scripts/provision-host.sh
BUTTON_UNITS="cave-update-request.path cave-update-request.service cave-release-check.timer cave-release-check.service"
NOT_SET_UP="The Install button in Home Assistant is not set up"
# In the content of forged requests: the journal must hold no line with it.
MARKER=forged-content-$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')

# --------------------------------------------------------------------------------- the machine
machine_time() {
  vm 'date +%s'
}

publish() {
  local tag
  tag=$(vm "sudo bash forge.sh publish r$1") || return 1
  echo "release $1 is ${tag}"
  remember "tag$1" "${tag}"
}

# set_auto_update VALUE: CAVE_AUTO_UPDATE in .env, as the service user, who owns it.
set_auto_update() {
  vm "sudo -u cave sed -i 's/^CAVE_AUTO_UPDATE=.*\$/CAVE_AUTO_UPDATE=$1/' /opt/cave/.env &&
      sudo -u cave grep -x 'CAVE_AUTO_UPDATE=$1' /opt/cave/.env"
}

release_file() {
  vm "sudo cat ${STATUS}/release.json"
}

last_request() {
  vm "sudo cat ${STATUS}/last-request.json"
}

# release_field FILTER / last_field FILTER: a field of the file, as jq prints it.
release_field() {
  release_file | jq -r "$1"
}

last_field() {
  last_request | jq -r "$1"
}

last_says() {
  [ "$(last_field ".$1" 2> /dev/null)" = "$2" ]
}

# The last request has its final outcome.
last_ended() {
  case "$(last_field .outcome 2> /dev/null)" in
    installed | rolled-back | broken | not-updated | refused | interrupted) return 0 ;;
    *) return 1 ;;
  esac
}

update_switch() {
  vm "sudo cat ${DATA}/.cave/ops/update.json" | jq -r .switch
}

# The button's state in the release file: "state: the units or directories concerned".
release_button() {
  release_file | jq -r '"\(.button.state): \(.button.concerned | join(" "))"'
}

directories() {
  vm "sudo stat -c '%U:%G %a' ${DATA}/.cave/update ${STATUS} ${REQUESTS} | xargs"
}

inodes() {
  vm "sudo stat -c %i ${DATA}/.cave/update ${STATUS} ${REQUESTS} | xargs"
}

requests_left() {
  vm "sudo ls -A ${REQUESTS}"
}

# runs_since UNIT SINCE: how often the unit was started since SINCE (the machine's seconds): the
# invocations its journal names.
runs_since() {
  vm "sudo journalctl -u $1 --since @$2 -o json --no-pager" |
    jq -r '.INVOCATION_ID // ._SYSTEMD_INVOCATION_ID // empty' | sort -u | wc -l | tr -d ' '
}

# The unit is a oneshot with ExecStopPost: wait until it has ended, the recovery after it included.
unit_ended() {
  local state
  state=$(vm "systemctl show -p ActiveState --value $1") || return 1
  [ "${state}" != activating ] && [ "${state}" != deactivating ]
}

request_journal() {
  vm "sudo journalctl -u cave-update-request.service --since @$1 -o cat --no-pager"
}

# runs_after_a_while UNIT SINCE: runs_since, 15 seconds from now, for "not started again".
runs_after_a_while() {
  sleep 15
  runs_since "$@"
}

checkout() {
  vm 'sudo -u cave git -C /opt/cave describe --tags --exact-match'
}

# What the release file says installing the offered release restarts, as compact JSON.
restarts_offered() {
  release_field '.restarts | tojson'
}

# Home Assistant's container: its id and when it started, as Docker says.
ha_container() {
  vm "sudo docker inspect --format '{{.Id}} {{.State.StartedAt}}' ${HOME_ASSISTANT}"
}

# The last request as a request run leaves it when it is killed while it waits for the lock:
# accepted, waiting, not ended. Written as the service user, who owns the directory.
cut_off_request() {
  last_request |
    jq -c '.outcome = "accepted" | .waiting = "a backup" | .ended = null | .message = "Accepted."' |
    vm "sudo -u cave tee ${STATUS}/.cut-off.json > /dev/null &&
        sudo -u cave mv ${STATUS}/.cut-off.json ${STATUS}/last-request.json"
}

# The release check's timer as provisioning installed it before work package 44, from the copy
# that `cave update` compares with (EARLIER_UNITS), and systemd told so.
earlier_timer() {
  vm 'cd /opt/cave && sudo -u cave env PYTHONPATH=ops python3 -c "
import sys
from cave_ops.commands._update_button import CHECK_TIMER, EARLIER_UNITS
sys.stdout.write(EARLIER_UNITS[CHECK_TIMER][0])
" | sudo tee /etc/systemd/system/cave-release-check.timer > /dev/null &&
      sudo systemctl daemon-reload &&
      systemctl show -p TimersCalendar --value cave-release-check.timer | grep -F 06..23'
}

# The timer's next run: at 7, 22, 37 or 52 minutes past the hour plus up to a minute and its
# accuracy, and no more than 16 minutes from now.
next_check_is_a_quarter_away() {
  local next now minute
  next=$(vm 'systemctl show -p NextElapseUSecRealtime --value cave-release-check.timer') || return 1
  now=$(machine_time) || return 1
  echo "next run: ${next}"
  next=$(vm "date -u -d '${next}' +%s") || return 1
  minute=$(vm "date -u -d @${next} +%M") || return 1
  case "${minute}" in
    07 | 08 | 22 | 23 | 37 | 38 | 52 | 53) ;;
    *) return 1 ;;
  esac
  [ "${next}" -gt "${now}" ] && [ $((next - now)) -le 960 ]
}

# ---------------------------------------------------------------------------- Home Assistant
# ha COMMAND: tests/server/ha.py in the Home Assistant container: state, notes, install, check,
# press, issues, notifications.
ha() {
  vm "sudo docker exec -i ${HOME_ASSISTANT} python3 - $1 < ha.py"
}

# ha_attribute NAME: an attribute of update.cave_system as jq prints it.
ha_attribute() {
  local got
  got=$(ha state) || return 1
  jq -r --arg name "$1" '.attributes[$name]' <<< "${got}"
}

ha_shows() {
  [ "$(ha_attribute "$1" 2> /dev/null)" = "$2" ]
}

ha_answers() {
  ha state > /dev/null 2>&1
}

no_repair_issue() {
  local issues
  issues=$(ha issues) || return 1
  printf '%s\n' "${issues}"
  ! grep -q '^button_not_set_up ' <<< "${issues}"
}

not_set_up_notifications() {
  local all
  all=$(ha notifications) || return 1
  grep -c -F "${NOT_SET_UP}" <<< "${all}" || true
}

# install_from_ha: Install in Home Assistant; it answers once the server has taken the request.
install_from_ha() {
  local answer
  answer=$(ha install)
  echo "${answer}"
  [ "${answer}" = "done" ]
}

# Install while nothing takes the request: Home Assistant gives up after 60 seconds and says why.
# Home Assistant hands its error over without the message's final full stop.
install_not_taken() {
  local started=${SECONDS} answer
  answer=$(ha install)
  echo "${answer} (after $((SECONDS - started)) s)"
  [ $((SECONDS - started)) -ge 60 ] &&
    grep -qE '^error: .*The server did not take the request within 60 seconds, so nothing will be installed\. Its path unit cave-update-request\.path is missing or stopped: run sudo /opt/cave/scripts/provision-host\.sh on the server, which installs it\.?$' \
      <<< "${answer}"
}

# install_age NAME SECONDS: the server's memory of when it accepted the install of scenario NAME
# (the key "install" of .cave/ops/requests.json, in the machine's seconds) is moved to SECONDS ago,
# as if the time had passed. The memory must still name that install: within 10 seconds of when
# its last request says the server took it, or of the value this function wrote for it before.
# It is rewritten under the flock that every request run holds for its whole life, so that no run
# reads or writes it meanwhile, atomically and flushed to the disk as the server writes it, and
# keeps its owner and mode.
install_age() {
  local expected answer
  if [ -f "${FACTS}/install-memory-$1" ]; then
    expected=$(recall "install-memory-$1")
  else
    expected=$(date -u -d "$(recall "taken-$1")" +%s) || return 1
  fi
  answer=$(vm "sudo flock -w 60 ${DATA}/.cave/ops/request-run.lock \
        python3 - ${DATA}/.cave/ops/requests.json ${expected} $2" << 'EOF'
import json
import os
import sys
import time

path, expected, age = sys.argv[1], float(sys.argv[2]), float(sys.argv[3])
with open(path, encoding="utf-8") as file:
    memory = json.load(file)
install = memory.get("install")
if not isinstance(install, int | float):
    sys.exit(f"the memory names no install it accepted: {install!r}")
if abs(install - expected) > 10:
    sys.exit(f"the memory's last install, {install:.0f}, is not the one expected at {expected:.0f}")
now = time.time()
memory["install"] = now - age
status = os.stat(path)
moved = f"{path}.rehearsal.tmp"
fd = os.open(moved, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
with os.fdopen(fd, "w", encoding="utf-8") as file:
    file.write(json.dumps(memory, indent=2) + "\n")
    file.flush()
    os.fsync(file.fileno())
os.chown(moved, status.st_uid, status.st_gid)
os.chmod(moved, status.st_mode & 0o7777)
os.replace(moved, path)
directory = os.open(os.path.dirname(path), os.O_RDONLY)
try:
    os.fsync(directory)
finally:
    os.close(directory)
print(f"the install was accepted {now - install:.0f} s ago; the memory says {age:.0f} s ago now")
print(f"install={memory['install']}")
EOF
  ) || return 1
  printf '%s\n' "${answer}"
  remember "install-memory-$1" "$(sed -n 's/^install=//p' <<< "${answer}")"
}

# ---------------------------------------------------------------------------- forged requests
# put_in_ha COMMANDS: run the shell commands as root in the Home Assistant container, in the
# request directory, as a process there that writes something to request.json would.
put_in_ha() {
  printf 'set -e\ncd /cave/update/request\n%s\n' "$1" |
    vm "sudo docker exec -i ${HOME_ASSISTANT} sh -s"
}

# put_file CONTENT: written under a temporary name in the container and renamed to request.json,
# so that the server sees it whole.
put_file() {
  put_in_ha "echo $(printf '%s' "$1" | base64 -w0) | base64 -d > .forged && mv .forged request.json"
}

new_id() {
  od -An -N16 -tx1 /dev/urandom | tr -d ' \n'
}

# request_text RELEASE ID [AGE]: an install request in exactly its format, AGE seconds old.
request_text() {
  local at
  at=$(date -u -d "@$(($(machine_time) - ${3:-0}))" +%Y-%m-%dT%H:%M:%SZ) || return 1
  printf '{"format": 1, "kind": "install", "release": "%s", "id": "%s", "requested_at": "%s", "user": null}\n' \
    "$1" "$2" "${at}"
}

# The server has answered what lies at request.json: the last request was written after BEFORE,
# and nothing is left there.
answered_after() {
  [ "$(last_field .written 2> /dev/null)" != "$1" ] &&
    vm "sudo test ! -e ${REQUESTS}/request.json && sudo test ! -L ${REQUESTS}/request.json"
}

# refused RULE COMMAND...: the command puts something at request.json; the server takes it at
# once, refuses it for RULE (an extended regular expression) in its fixed words, and nothing is
# left in the request directory.
refused() {
  local rule=$1 before message
  shift
  before=$(last_field .written) || return 1
  sleep 1 # the next last request is written at least a second later
  "$@" || return 1
  wait_until 30 1 answered_after "${before}" || return 1
  last_request
  message=$(last_field .message)
  [ "$(last_field .outcome)" = refused ] &&
    grep -qE -- "^Request refused: (${rule})\. Nothing was done\.\$" <<< "${message}" &&
    equals "" requests_left
}

# The time since scenario 2's install was accepted, as the server counts it.
since_install_2() {
  local taken now
  taken=$(date -u -d "$(recall taken-2)" +%s) || return 1
  now=$(machine_time) || return 1
  echo "$((now - taken)) s since the install of scenario 2 was accepted"
}

alerts_before=$(alert_count)
step "copy ha.py, which talks to Home Assistant" vm_put "${SERVER_TESTS}/ha.py" ha.py
step "copy hold-lock.sh" vm_put "${SERVER_TESTS}/hold-lock.sh" /tmp/hold-lock.sh
step "copy when.sh" vm_put "${SERVER_TESTS}/when.sh" when.sh
step "note CAVE_AUTO_UPDATE in .env" \
  remember auto-update "$(vm "sudo -u cave sed -n 's/^CAVE_AUTO_UPDATE=//p' /opt/cave/.env")"
step "CAVE_AUTO_UPDATE=0 in .env: only the button installs" set_auto_update 0

# --- 1. The button not set up, as after the first update to this release
step "publish release 5" publish 5
step "cave down" cave down
step "the four units of the button disabled and their files removed, as before this release" \
  vm "sudo systemctl disable --now cave-update-request.path cave-release-check.timer &&
      sudo systemctl stop cave-update-request.service cave-release-check.service &&
      cd /etc/systemd/system && sudo rm ${BUTTON_UNITS} && sudo systemctl daemon-reload &&
      sudo systemctl reset-failed"
# The power-cut part's recovery has said once already, for release 2, that the path unit watches
# the state directory from before the restore part; a server before this release has said nothing.
step "the button's directories removed, and what the server remembers of having said so" \
  vm "sudo rm -rf ${DATA}/.cave/update ${DATA}/.cave/ops/button.json"
step "the stack started with docker compose up as root, which makes the two directories" \
  vm 'cd /opt/cave && sudo docker compose up --detach --quiet-pull'
step "Home Assistant answers" wait_until 300 5 ha_answers
check "Docker made the directories root's, mode 755" \
  equals "root:root 755 root:root 755 root:root 755" directories
step "note the directories' inodes" remember inodes-by-docker "$(inodes)"
check "cave status names the units, the directories and the command on the line Install button" \
  contains "^Install button: +NOT SET UP: cave-update-request\.path, cave-update-request\.service, cave-release-check\.timer, cave-release-check\.service missing; ${DATA}/\.cave/update belongs to root, not cave; .*${REQUESTS} belongs to root, not cave and has mode 0755, not 0700\. \`sudo /opt/cave/scripts/provision-host\.sh\` sets it up\.\$" \
  cave status
check "Home Assistant's summary says that the button is not set up, with the command" \
  contains '^Install button not set up: run sudo /opt/cave/scripts/provision-host\.sh on the server \(no release file\)\.$' \
  ha_attribute release_summary
check "Home Assistant has the repair issue, with the command" \
  contains '^button_not_set_up .*"command": "sudo /opt/cave/scripts/provision-host\.sh"' ha issues
check "Install is refused" contains '^error: ' ha install
check "and wrote nothing" equals "" requests_left
check "a check (homeassistant.update_entity) does not fail" equals "done" ha check
check "and wrote nothing either" equals "" requests_left
started_1=$(machine_time)
step "the nightly unit, started as its timer would start it" \
  vm 'sudo systemctl start cave-update.service'
step "it has ended" wait_until 600 2 unit_ended cave-update.service
check "it put the directories right: the service user's, modes 755, 755 and 700" \
  equals "cave:cave 755 cave:cave 755 cave:cave 700" directories
check "with the same inodes, which the running container's bind mounts hold" \
  equals "$(recall inodes-by-docker)" inodes
check "the running container sees its request directory with the service user's mode" \
  equals "700 $(vm 'id -u cave')" vm "sudo docker exec ${HOME_ASSISTANT} stat -c '%a %u' /cave/update/request"
check "and the release file in its directory" \
  vm "sudo docker exec ${HOME_ASSISTANT} test -f /cave/update/status/release.json"
check "the release file says missing, with the four units" \
  equals "missing: ${BUTTON_UNITS}" release_button
check "the notification with the command arrived" \
  wait_until 60 5 equals 1 not_set_up_notifications
check "it names the units and the command" \
  contains "^\"${NOT_SET_UP}: .* missing\. \`sudo /opt/cave/scripts/provision-host\.sh\` sets it up; " \
  ha notifications
step "the nightly unit again" vm 'sudo systemctl start cave-update.service'
step "it has ended again" wait_until 600 2 unit_ended cave-update.service
check "the second run sent no notification" equals 1 not_set_up_notifications
check "both runs said it in the journal" \
  equals 2 vm "sudo journalctl -u cave-update.service --since @${started_1} -o cat --no-pager | grep -c -F 'cave update: ${NOT_SET_UP}'"
step "sudo ${PROVISION}" \
  vm "set -o pipefail; sudo ${PROVISION} 2>&1 | tee provision-button.log"
check "the release file says ready at once, without waiting for the next release check" \
  equals "ready: " release_button
check "cave status says ready" contains '^Install button: +ready$' cave status
check "the repair issue is gone" wait_until 90 5 no_repair_issue
check "release 5 is offered" wait_until 90 5 ha_shows latest_version "$(recall tag5)"
check "with notes that name it and the installed release 2" \
  contains "^What $(recall tag5) brings, since the installed $(recall tag2), newest first:\$" ha notes
check "and its commits, each after the release that brought it" \
  contains "^- $(recall tag5): Rehearsal release 5: release 2 and a file of its own, for the Install button\$" \
  ha notes
check "the failed releases 3 and 4 in between included" \
  contains "^- $(recall tag3): Rehearsal release 3: " ha notes
check "the release file says that installing release 5 restarts nothing (work package 47)" \
  equals "[]" restarts_offered
check "the dialog's summary says so beforehand" \
  contains 'Installing should not restart Home Assistant: the release changes nothing it runs\.' \
  ha_attribute release_summary
check "and the notes begin with it" \
  contains '^Installing should not restart Home Assistant: the release changes nothing it runs\.$' ha notes

# --- 1b. The release check's timer of an earlier release, renewed by the nightly unit
check "the release check's timer runs every 15 minutes" \
  contains '07/15' vm 'systemctl show -p TimersCalendar --value cave-release-check.timer'
step "the timer as a server provisioned before this release has it (hourly by day)" earlier_timer
check "cave status still says ready: the earlier timer works, only less often" \
  contains '^Install button: +ready$' cave status
started_1b=$(machine_time)
step "the nightly unit, started as its timer would start it" \
  vm 'sudo systemctl start cave-update.service'
step "it has ended" wait_until 600 2 unit_ended cave-update.service
check "it renewed the timer: the installed file is the release's own" \
  vm 'cmp /opt/cave/scripts/systemd/cave-release-check.timer /etc/systemd/system/cave-release-check.timer'
check "and said so in the journal" \
  contains '^cave update: cave-release-check\.timer renewed' \
  vm "sudo journalctl -u cave-update.service --since @${started_1b} -o cat --no-pager"
check "systemd runs it every 15 minutes: its next run is one of them, within 16 minutes" \
  next_check_is_a_quarter_away
check "the release file says ready" equals "ready: " release_button

# --- 2. Install while a backup's name holds the lock, until the backup ends
# The backup holds the lock until the two checks of the wait have run (5 minutes at most), not for
# a fixed time: the install is not held up longer than they take, and they are not cut short.
step "note Home Assistant's container" remember ha-before-5 "$(ha_container)"
started_2=$(machine_time)
step "a backup's name holds the lock" \
  vm "sudo systemd-run --quiet --collect --unit=rehearsal-backup-lock --uid=cave --gid=cave \
        /bin/bash /tmp/hold-lock.sh now ${DATA}/.cave/lock 300 backup && sleep 2 &&
      sudo cat ${DATA}/.cave/lock | grep '^\`cave backup\` (pid '"
step "Install in Home Assistant" install_from_ha
step "note when the server took it" remember taken-2 "$(last_field .taken)"
check "the last request says: waiting for a backup" wait_until 30 1 last_says waiting "a backup"
check "Home Assistant's summary says so" \
  wait_until 30 2 contains "Install of $(recall tag5) waits for a backup\." ha_attribute release_summary
check "the install is still waiting" equals "accepted a backup" last_field '"\(.outcome) \(.waiting)"'
step "the backup ends: its process stopped, the lock free" \
  vm 'sudo systemctl stop rehearsal-backup-lock.service'
step "the install has ended" wait_until 900 5 last_ended
check "once the lock was free, release 5 was installed" equals installed last_field .outcome
check "the request service ran exactly once" equals 1 runs_since cave-update-request.service "${started_2}"
check "started by the path unit, by no timer" \
  equals cave-update-request.path vm 'systemctl show -p TriggeredBy --value cave-update-request.service'
check "Home Assistant comes back with release 5 installed" \
  wait_until 300 5 ha_shows installed_version "$(recall tag5)"
check "and the entry not in progress" equals false ha_attribute in_progress
check "the notification Installed v… arrived" \
  contains "^\"Installed $(recall tag5) \(was $(recall tag2)\); the stack is healthy\." ha notifications
check "cave status shows the request" \
  contains "^Last request: +[^ ]+: install of $(recall tag5), installed\. Installed $(recall tag5) " cave status
check "and the notification says that nothing was restarted" \
  contains "^\"Installed $(recall tag5) \\(was $(recall tag2)\\); the stack is healthy\\. Nothing was restarted: " \
  ha notifications
check "Home Assistant kept running in the same container through the install" \
  equals "$(recall ha-before-5)" ha_container
check "the checkout is release 5" equals "$(recall tag5)" checkout

# --- 3. Forged requests, written from inside the Home Assistant container
started_3=$(machine_time)
step "the checksum of /etc/shadow" remember shadow "$(vm 'sudo sha256sum /etc/shadow')"
step "how long ago scenario 2's install was accepted" since_install_2
id_1=$(new_id)
check "a valid install of release 5 less than 5 minutes after scenario 2's: too soon" \
  refused 'it came less than 5 minutes after the last install the server accepted' \
  put_file "$(request_text "$(recall tag5)" "$(new_id)")"
check "invalid JSON" refused 'it was not JSON' put_file "{\"format\": 1, \"marker\": \"${MARKER}\""
check "2 KiB" refused 'it was larger than 1 KiB' \
  put_file "{\"marker\": \"${MARKER}\", \"pad\": \"$(printf '%02000d' 0)\"}"
check "a link to /etc/shadow" refused 'it was a symbolic link, not a regular file' \
  put_in_ha 'ln -s /etc/shadow request.json'
check "a FIFO" refused 'it was a FIFO, not a regular file' put_in_ha 'mkfifo .forged && mv .forged request.json'
check "a directory with a file in it" refused 'it was a directory, not a regular file' \
  put_in_ha "mkdir .forged && echo '${MARKER}' > .forged/request.json && mv .forged request.json"
check "a directory 1500 levels deep, deeper than Python recurses" \
  refused 'it was a directory, not a regular file' \
  put_in_ha 'mkdir .forged && cd .forged && i=0 && while [ $i -lt 1500 ]; do mkdir d && cd d; i=$((i + 1)); done && cd /cave/update/request && mv .forged request.json'
check "--force as the release" refused 'its release was not a whole release tag' \
  put_file "$(request_text --force "$(new_id)")"
# Still within the 5 minutes, the spacing comes first; after them, release 1 is not newer.
check "release 1 as the release" \
  refused 'it came less than 5 minutes after the last install the server accepted|its release is not newer than the installed one' \
  put_file "$(request_text "$(recall tag1)" "${id_1}")"
check "requested_at 11 minutes old" refused 'it was older than 10 minutes' \
  put_file "$(request_text "$(recall tag5)" "$(new_id)" 660)"
check "an id used twice" refused 'its id was taken in the last 11 minutes' \
  put_file "$(request_text "$(recall tag5)" "${id_1}")"
check "mknod in the container fails: it has no CAP_MKNOD" \
  contains 'Operation not permitted' put_in_ha 'mknod request.json c 1 3'
check "and left nothing" equals "" requests_left
check "nothing is left in taken/ either" equals "" vm "sudo ls -A ${DATA}/.cave/ops/taken"
check "a character device placed by root on the server is refused without the service blocking" \
  refused 'it was a character device, not a regular file' vm "sudo mknod ${REQUESTS}/request.json c 1 3"
check "the request service is not left running" \
  lacks '^(activating|deactivating|active)$' vm 'systemctl show -p ActiveState --value cave-update-request.service'
check "nothing was installed" equals "$(recall tag5)" checkout
check "/etc/shadow is unchanged" equals "$(recall shadow)" vm 'sudo sha256sum /etc/shadow'
check "the path unit is still active" equals active vm 'systemctl is-active cave-update-request.path'
check "the journal holds no line of their content" \
  equals 0 vm "sudo journalctl --since @${started_3} --no-pager | grep -c -F '${MARKER}' || true"

# --- 4. Check for updates now
step "publish release 6" publish 6
started_4=$(machine_time)
check "Check for updates (homeassistant.update_entity) answers without an error" equals "done" ha check
check "within the check's 90 seconds, release 6 is offered" \
  wait_until 90 3 ha_shows latest_version "$(recall tag6)"
check "the release file says that installing release 6 restarts Home Assistant and the broker" \
  equals '["homeassistant","mosquitto"]' restarts_offered
check "the dialog's summary says that Home Assistant restarts" \
  contains 'Installing restarts Home Assistant for about a minute; this page reconnects by itself\.' \
  ha_attribute release_summary
check "the last request: a check that found release 6" \
  equals "check checked true" last_field '"\(.kind) \(.outcome) \(.newer)"'
check "a press of the button within the minute is refused" \
  contains '^error: .*At most one check a minute' ha press
check "and writes no request" equals "" requests_left
check "the check ran as the service user, in its own unit" \
  contains "^Release check: $(recall tag6) is available \($(recall tag5) is installed\)\.\$" \
  vm "sudo journalctl _SYSTEMD_UNIT=cave-release-check.service _UID=\$(id -u cave) --since @${started_4} -o cat --no-pager"
check "the request service started the check's unit and did not fetch or update itself" \
  lacks '^(Stopping the stack|Installed |Update to |Fetching)' request_journal "${started_4}"
check "it said it accepted a check request" \
  contains '^cave update: check request [0-9a-f]{32} from an automation \(no user\) accepted$' \
  request_journal "${started_4}"

# --- 5. The path unit stopped
step "stop the path unit" vm 'sudo systemctl stop cave-update-request.path'
started_5=$(machine_time)
check "Install fails after 60 seconds with the message of concept section 4.6" install_not_taken
check "the request is gone" equals "" requests_left
step "start the path unit again" vm 'sudo systemctl start cave-update-request.path && sleep 10'
check "the request service did not run" equals 0 runs_since cave-update-request.service "${started_5}"
check "nothing was installed" equals "$(recall tag5)" checkout

# --- 6. Install of the broken release 6
MARKER_6=${DATA}/homeassistant/written-during-the-switch-to-release-6
step "the server's memory of scenario 2's install moved to 290 seconds ago" install_age 2 290
check "a valid install of release 6, 290 seconds after scenario 2's: still too soon" \
  refused 'it came less than 5 minutes after the last install the server accepted' \
  put_file "$(request_text "$(recall tag6)" "$(new_id)")"
check "and nothing was installed" equals "$(recall tag5)" checkout
step "the server's memory of scenario 2's install moved to 305 seconds ago" install_age 2 305
step "once the switch has begun, a file is written into the state" \
  vm "rm -f marker-6.log; sudo systemd-run --quiet --collect --unit=rehearsal-marker-6 /bin/bash -c \
        'bash ~owner/when.sh switching ${DATA} && touch ${MARKER_6} && sync && echo marker written > ~owner/marker-6.log'"
alerts_before_6=$(alert_count)
started_6=$(machine_time)
step "Install release 6 in Home Assistant" install_from_ha
step "note when the server took the install of release 6" remember taken-6 "$(last_field .taken)"
step "the install has ended" wait_until 1200 5 last_ended
check "rolled back" equals rolled-back last_field .outcome
step "the request service has ended" wait_until 600 2 unit_ended cave-update-request.service
check "the marker was written while the switch ran" equals "marker written" vm 'cat marker-6.log'
check "exit status 2 in the service's journal" \
  contains 'cave-update-request\.service: Main process exited, code=exited, status=2/' \
  request_journal "${started_6}"
check "Rolled back to release 5" \
  contains "^Update to $(recall tag6) failed: .*Rolled back: the previous release $(recall tag5) with the state from before the update " \
  request_journal "${started_6}"
check "the file written during the switch is gone" vm "sudo test ! -e ${MARKER_6}"
check "Home Assistant is back, with release 6 no longer offered" \
  wait_until 300 5 ha_shows latest_version "$(recall tag5)"
check "and release 5 installed" equals "$(recall tag5)" ha_attribute installed_version
check "and the entry not in progress" equals false ha_attribute in_progress
check "the summary says why" \
  wait_until 60 5 contains "Failed and skipped: $(recall tag6)\..*Install of $(recall tag6) at [0-9]{2}:[0-9]{2} failed and was rolled back\." \
  ha_attribute release_summary
check "the alert: update rolled back" \
  equals "cave-server: update rolled back (token: true)" alert_titles_after "${alerts_before_6}"
check "the request directory is empty" equals "" requests_left
check "the service was not started again: it ran once" \
  equals 1 runs_after_a_while cave-update-request.service "${started_6}"

# --- 7. Install of release 7, stopped in its switch
step "publish release 7" publish 7
check "a check offers release 7" equals "done" ha check
check "release 7 is offered" wait_until 90 3 ha_shows latest_version "$(recall tag7)"
check "the release file says that installing release 7 restarts Home Assistant alone" \
  equals '["homeassistant"]' restarts_offered
step "the server's memory of scenario 6's install moved to 305 seconds ago" install_age 6 305
alerts_before_7=$(alert_count)
started_7=$(machine_time)
step "Install release 7 in Home Assistant" install_from_ha
step "systemctl stop cave-update-request.service once the switch has begun" \
  vm "sudo bash when.sh switching ${DATA} && sudo systemctl stop cave-update-request.service"
check "the update rolled back to release 5 when it was stopped" \
  contains "^Update to $(recall tag7) failed: the update was interrupted .*Rolled back: the previous release $(recall tag5) with the state from before the update " \
  request_journal "${started_7}"
check "the recovery of ExecStopPost= ran after it and found nothing left to finish" \
  contains '^No interrupted update: nothing to recover\.$' request_journal "${started_7}"
check "the last request says rolled back" equals "install rolled-back" last_field '"\(.kind) \(.outcome)"'
check "release 7 is marked failed" contains "^Failed: +$(recall tag7) on " cave status
check "nothing is left half-done: no switch in the update record" equals null update_switch
check "the checkout is release 5, clean, without release 7's file and without a file of root's" \
  equals "" vm 'sudo -u cave git -C /opt/cave status --porcelain --untracked-files=all; sudo find /opt/cave -user root'
check "the checkout's HEAD is release 5" equals "$(recall tag5)" checkout
check "the alert: update rolled back" \
  equals "cave-server: update rolled back (token: true)" alert_titles_after "${alerts_before_7}"
check "Home Assistant is back on release 5, with nothing to offer" \
  wait_until 300 5 ha_shows latest_version "$(recall tag5)"
check "the part's alerts: two rollbacks" \
  equals "$(printf '%s\n' "cave-server: update rolled back (token: true)" "cave-server: update rolled back (token: true)")" \
  alert_titles_after "${alerts_before}"

# --- 8. A request run cut off
started_8=$(machine_time)
step "the last request as a request run killed while it waited for the lock leaves it" \
  cut_off_request
check "Home Assistant shows the install under way" wait_until 60 2 ha_shows in_progress true
step "the boot's recovery: systemctl start cave-recover.service" \
  vm 'sudo systemctl start cave-recover.service'
check "the last request says interrupted" equals "install interrupted" last_field '"\(.kind) \(.outcome)"'
check "the recovery said so in the journal" \
  contains '^cave update: request [0-9a-f]{32}: interrupted\. The request service was stopped before it ended' \
  vm "sudo journalctl -u cave-recover.service --since @${started_8} -o cat --no-pager"
check "Home Assistant no longer shows it under way" wait_until 30 2 ha_shows in_progress false
check "and its summary says so" \
  wait_until 30 2 contains "Install of $(recall tag7) at [0-9:]+ was interrupted: press Install again if it is still offered\." \
  ha_attribute release_summary

step "CAVE_AUTO_UPDATE in .env as it was" set_auto_update "$(recall auto-update)"
check "cave status exits 0" exits 0 cave status
check "the service user can apply" exits 0 cave apply
