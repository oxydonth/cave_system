#!/usr/bin/env bash
# The server rehearsal's helpers (docs/operations.md, "The server rehearsal"). Every part,
# tests/server/NN-*.sh, sources this file and then reads as a list of what happens:
#
#   step NAME COMMAND...   something the owner or the server does. If it fails, the part stops
#                          there and the parts after it do not run (their state would be noise).
#   check NAME COMMAND...  an assertion: what docs/operations.md promises. A failure is recorded
#                          and the part goes on, so that one run shows every broken promise.
#
# Both print their name, the output of their command (folded into a group) and how long they took,
# and append the result to $REHEARSAL_DIR/results.tsv, from which summary.sh writes the job
# summary. A step or check named in known-findings.tsv is a known finding: its failure is reported
# as that finding, and its success fails the part, because the finding has to be taken out of the
# list (as the device tests do with their findings).
#
# The commands of a check are usually `equals`, `contains`, `lacks` or `exits` (below) around
# `vm`, which runs a shell command in the virtual machine as its administrator, the user an owner
# logs in with. Like the owner, that user reaches root and the service user through sudo.

set -uo pipefail

REHEARSAL_DIR=${REHEARSAL_DIR:-/mnt/rehearsal}
SERVER_TESTS=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck disable=SC2034 # used by the parts
REPOSITORY=$(cd "${SERVER_TESTS}/../.." && pwd)
RESULTS=${REHEARSAL_DIR}/results.tsv
KNOWN_FINDINGS=${KNOWN_FINDINGS:-${SERVER_TESTS}/known-findings.tsv}
# Where the parts leave what a later part needs (the release tags, the archive of a backup).
FACTS=${REHEARSAL_DIR}/facts

# shellcheck source=tests/server/vm.sh
. "${SERVER_TESTS}/vm.sh"

PART=""
PART_STARTED=0
PART_FAILED=0

# part NAME: begin a part. Ends the script at once when a step of an earlier part on this machine
# failed (the state it left would make this part's results noise), or when the workflow's input
# leaves it out.
part() {
  PART=$1
  PART_STARTED=${SECONDS}
  mkdir -p "${FACTS}"
  touch "${RESULTS}"
  if [ -f "${REHEARSAL_DIR}/stopped" ]; then
    # The failed step has failed its own part already, and the summary fails the job for it and
    # lists this part as not run.
    echo "Part ${PART} does not run: $(cat "${REHEARSAL_DIR}/stopped")."
    printf '%s\t%s\t%s\t%s\t%s\t%s\n' "${PART}" part "(not run)" "NOT RUN" 0 \
      "$(cat "${REHEARSAL_DIR}/stopped")" >> "${RESULTS}"
    exit 0
  fi
  if ! selected "${PART}"; then
    echo "Part ${PART} is left out by the workflow's input (parts: ${REHEARSAL_PARTS})."
    printf '%s\t%s\t%s\t%s\t%s\t%s\n' "${PART}" part "(left out)" "LEFT OUT" 0 \
      "the input parts: ${REHEARSAL_PARTS}" >> "${RESULTS}"
    exit 0
  fi
  if [[ " ${ON_DEMAND_PARTS} " == *" ${PART} "* && ${REHEARSAL_OLDER:-} != true ]]; then
    echo "Part ${PART} is skipped: only the weekly run and a run on demand that asks for it run it."
    printf '%s\t%s\t%s\t%s\t%s\t%s\n' "${PART}" part "(skipped)" "SKIPPED" 0 \
      "only the weekly run and a run on demand with older=true run it" >> "${RESULTS}"
    exit 0
  fi
  echo "=== Part ${PART}"
  trap part_end EXIT
  local malformed
  malformed=$(malformed_findings)
  if [ -n "${malformed}" ]; then
    echo "::error title=known-findings.tsv::lines that are not part, name and #issue: ${malformed}"
    record part "(known-findings.tsv)" FAIL 0 "malformed: ${malformed}"
    PART_FAILED=1
    exit 1
  fi
}

# The parts, in the order of their scripts. The workflow runs them on several machines side by side
# (server-rehearsal.yml says which on which), each machine its own in this order. The setup parts
# make the machine and install the system on it, so they run on every one. verdict.py reads both
# lists. What a part needs of an earlier one, its own machine has to make: test_machines.py holds
# what is remembered (below) to that.
PARTS_IN_ORDER="runner machine provision install backup update update-broken restore reboot unplugged power-cut used-home update-button down-up watch repair offsite from-release from-older-release"
# shellcheck disable=SC2034 # read by verdict.py
SETUP_PARTS="runner machine provision install"
# The parts that run only when asked for: REHEARSAL_OLDER is "true" in the weekly run and in a run
# on demand with the input `older` or with such a part as the input `parts` (server-rehearsal.yml).
# verdict.py reads this list.
ON_DEMAND_PARTS="from-older-release"

# selected NAME: whether REHEARSAL_PARTS ("all", or the last part to run) includes the part.
selected() {
  local wanted=${REHEARSAL_PARTS:-all} name
  [ "${wanted}" = all ] && return 0
  for name in ${PARTS_IN_ORDER}; do
    [ "${name}" = "$1" ] && return 0
    [ "${name}" = "${wanted}" ] && return 1
  done
  return 1
}

# retried COMMAND...: the command, and when it fails, again: at most three times in all, 15 and
# then 30 seconds apart. For pulls, against a registry's passing errors, and for apt, against a
# mirror's, as .github/actions/retry.sh does in the pipeline (which cannot run `vm`, a function).
retried() {
  local attempt status=0
  for attempt in 1 2 3; do
    "$@" && return 0
    status=$?
    if [ "${attempt}" -lt 3 ]; then
      echo "attempt ${attempt} of 3 failed with exit status ${status}, again in $((15 * attempt)) s"
      sleep $((15 * attempt))
    fi
  done
  return "${status}"
}

part_end() {
  local status=$?
  local took=$((SECONDS - PART_STARTED))
  if [ "${status}" -ne 0 ] && [ "${PART_FAILED}" -eq 0 ]; then
    # Something outside a step or check failed (a helper, the shell itself).
    record part "(the part's script)" FAIL "${took}" "exit status ${status}"
    PART_FAILED=1
  fi
  printf '%s\t%s\t%s\t%s\t%s\t%s\n' "${PART}" part "(whole part)" \
    "$([ "${PART_FAILED}" -eq 0 ] && echo PASS || echo FAIL)" "${took}" "" >> "${RESULTS}"
  echo "=== Part ${PART}: $([ "${PART_FAILED}" -eq 0 ] && echo passed || echo FAILED) in $(duration "${took}")"
  [ "${PART_FAILED}" -eq 0 ] || exit 1
}

duration() {
  printf '%dm%02ds' $(($1 / 60)) $(($1 % 60))
}

# The issue of a known finding, or nothing.
known_finding() {
  local name=$1
  [ -f "${KNOWN_FINDINGS}" ] || return 0
  awk -F '\t' -v part="${PART}" -v name="${name}" \
    '!/^#/ && $1 == part && $2 == name { print $3 }' "${KNOWN_FINDINGS}"
}

# The lines of known-findings.tsv that are not "part<TAB>name<TAB>#issue": such a line would
# silently not be a finding, so the part fails instead.
malformed_findings() {
  [ -f "${KNOWN_FINDINGS}" ] || return 0
  awk -F '\t' '!/^#/ && !/^[[:space:]]*$/ && (NF != 3 || $1 == "" || $2 == "" || $3 !~ /^#[0-9]+$/)' \
    "${KNOWN_FINDINGS}"
}

record() {
  local kind=$1 name=$2 outcome=$3 took=$4 note=${5:-}
  printf '%s\t%s\t%s\t%s\t%s\t%s\n' "${PART}" "${kind}" "${name}" "${outcome}" "${took}" \
    "${note//$'\t'/ }" >> "${RESULTS}"
}

# _run KIND NAME COMMAND...: run, time and record a step or check. Returns 0 when the part may go
# on: the command passed, or it is a check, or it failed as a known finding.
_run() {
  local kind=$1 name=$2
  shift 2
  local started=${SECONDS} status finding took outcome
  echo "::group::${kind} ${PART}: ${name}"
  "$@" < /dev/null 2>&1
  status=$?
  echo "::endgroup::"
  took=$((SECONDS - started))
  finding=$(known_finding "${name}")
  if [ "${status}" -eq 0 ] && [ -z "${finding}" ]; then
    outcome=PASS
    echo "PASS     ${kind} ${PART}: ${name} ($(duration "${took}"))"
  elif [ "${status}" -ne 0 ] && [ -n "${finding}" ]; then
    outcome=FINDING
    echo "FINDING  ${kind} ${PART}: ${name} ($(duration "${took}")): known finding ${finding}"
    echo "::warning title=Known finding ${finding}::${PART}: ${name}"
  elif [ "${status}" -eq 0 ]; then
    outcome=FAIL
    echo "FAIL     ${kind} ${PART}: ${name} ($(duration "${took}")): passes, but it is listed" \
      "as the known finding ${finding}; take it out of tests/server/known-findings.tsv"
    echo "::error title=A known finding passes::${PART}: ${name} (${finding})"
    PART_FAILED=1
  else
    outcome=FAIL
    echo "FAIL     ${kind} ${PART}: ${name} ($(duration "${took}")): exit status ${status}"
    echo "::error title=${kind} failed::${PART}: ${name}"
    PART_FAILED=1
  fi
  record "${kind}" "${name}" "${outcome}" "${took}" "${finding}"
  if [ "${kind}" = step ] && [ "${outcome}" = FAIL ] && [ "${status}" -ne 0 ]; then
    return 1
  fi
  return 0
}

step() {
  local name=$1
  if ! _run step "$@"; then
    echo "${PART}: the step '${name}' failed" > "${REHEARSAL_DIR}/stopped"
    exit 1
  fi
}

check() {
  _run check "$@"
}

# ------------------------------------------------------------------------------------ assertions
# equals EXPECTED COMMAND...: the command succeeds and prints exactly EXPECTED (surrounding blank
# space aside).
equals() {
  local expected=$1 got status
  shift
  got=$("$@")
  status=$?
  printf 'expected: %s\n     got: %s\n' "${expected}" "${got}"
  [ "${status}" -eq 0 ] || {
    echo "(the command failed with exit status ${status})"
    return 1
  }
  [ "$(trim "${got}")" = "$(trim "${expected}")" ]
}

trim() {
  local text=$1
  text=${text#"${text%%[![:space:]]*}"}
  printf '%s' "${text%"${text##*[![:space:]]}"}"
}

# contains PATTERN COMMAND...: the command's output has a line matching the extended regular
# expression PATTERN. The command's exit status does not matter (use exits for that).
contains() {
  local pattern=$1 got
  shift
  got=$("$@" 2>&1)
  printf '%s\n' "${got}"
  echo "--- looking for: ${pattern}"
  grep -qE -- "${pattern}" <<< "${got}"
}

# lacks PATTERN COMMAND...: no line of the command's output matches PATTERN, and the command
# succeeded (a command that failed proves nothing about what it would have printed).
lacks() {
  local pattern=$1 got status
  shift
  got=$("$@" 2>&1)
  status=$?
  printf '%s\n' "${got}"
  echo "--- must not contain: ${pattern}"
  [ "${status}" -eq 0 ] || {
    echo "(the command failed with exit status ${status})"
    return 1
  }
  ! grep -qE -- "${pattern}" <<< "${got}"
}

# exits STATUS COMMAND...: the command ends with exit status STATUS.
exits() {
  local expected=$1 status
  shift
  "$@"
  status=$?
  echo "--- exit status ${status}, expected ${expected}"
  [ "${status}" -eq "${expected}" ]
}

# ------------------------------------------------------------------------------ the machine
# The longest a machine of the rehearsal can run, in seconds: the timeout-minutes of its job in
# server-rehearsal.yml, the same for each (test_lib.py holds them together).
# shellcheck disable=SC2034 # used by the parts
REHEARSAL_LONGEST=$((90 * 60))

# noon_zone UTC_HOUR: the time zone in which the hour UTC_HOUR (00 to 23) of UTC is 12 o'clock,
# Etc/GMT-12 to Etc/GMT+11. The part machine gives it to the machine before the timers are
# installed, so that every run is a run at midday: the nightly backup (02:30 plus up to 10
# minutes, local time) and update (03:30 plus up to 15) are more than eight hours from the whole
# rehearsal, whenever it starts (issue #143). In the names of Etc/GMT the sign is POSIX's, the
# other way round: Etc/GMT-5 is five hours ahead of UTC.
noon_zone() {
  local ahead=$((12 - 10#$1))
  if [ "${ahead}" -gt 0 ]; then
    echo "Etc/GMT-${ahead}"
  elif [ "${ahead}" -lt 0 ]; then
    echo "Etc/GMT+$((-ahead))"
  else
    echo Etc/GMT
  fi
}

# nightly_runs_out_of_the_way: the next runs of the nightly backup and update, random delay
# included, are each more than the longest rehearsal (REHEARSAL_LONGEST) from now. Otherwise the
# real backup or update could start during a part and break its checks (issue #143): the part
# provision stops the run with this step instead, and says why. The part machine's time zone
# (noon_zone) keeps them about fourteen hours away. Here, not in the part, so that test_lib.py
# runs it with a stand-in for systemctl.
nightly_runs_out_of_the_way() {
  vm "now=\$(date +%s)
      for timer in cave-backup.timer cave-update.timer; do
        next=\$(TZ=UTC systemctl show -p NextElapseUSecRealtime --value \$timer)
        [ -n \"\$next\" ] || { echo \"\$timer has no next run\"; exit 1; }
        next=\$(date -d \"\$next\" +%s) || exit 1
        echo \"\$timer: next run \$(date -d @\$next '+%F %T %Z'), \$(( (next - now) / 60 )) minutes from now\"
        [ \$((next - now)) -gt ${REHEARSAL_LONGEST} ] || {
          echo \"that is within the longest rehearsal, $((REHEARSAL_LONGEST / 60)) minutes\"; exit 1; }
      done"
}

# cave ARGS: `cd /opt/cave && sudo -u cave ./cave ARGS`, the owner's everyday form.
cave() {
  vm "cd /opt/cave && sudo -u cave ./cave $*"
}

# sudo_cave ARGS: `cd /opt/cave && sudo ./cave ARGS`, for update, backup and restore.
sudo_cave() {
  vm "cd /opt/cave && sudo ./cave $*"
}

# unit_outcome UNIT: "<result> <exit status>" of the unit's last run, as systemd recorded them.
unit_outcome() {
  vm "echo \$(systemctl show -p Result --value $1) \$(systemctl show -p ExecMainStatus --value $1)"
}

# run_the_watch: start the watch as its timer does, and print what that run of it wrote to the
# journal (selected by the unit's InvocationID), however many lines that is. A run that
# found the lock held (the release check takes it every 15 minutes) is skipped and has nothing to
# say, so the watch is started again, for at most WATCH_DEADLINE seconds: more than the release
# check's unit may run (TimeoutStartSec=2min).
run_the_watch() {
  local started=${SECONDS} out status
  while true; do
    # shellcheck disable=SC2016 # the command expands in the machine
    out=$(vm 'sudo systemctl start cave-watch.service; status=$?
      run=$(systemctl show -p InvocationID --value cave-watch.service)
      sudo journalctl _SYSTEMD_INVOCATION_ID=$run --no-pager -o cat; exit $status')
    status=$?
    printf '%s\n' "${out}"
    grep -q ' is at work: nothing to say until it has finished\.$' <<< "${out}" || return "${status}"
    if [ $((SECONDS - started)) -ge "${WATCH_DEADLINE:-150}" ]; then
      echo "--- every run was skipped for $(duration $((SECONDS - started)))"
      return 1
    fi
    sleep 5
  done
}

# The image Home Assistant's container was made from, as Compose names it: name:tag@digest.
home_assistant_image() {
  vm "sudo docker inspect --format '{{.Config.Image}}' cave-homeassistant-1"
}

# image_listing_as_documented: `docker image ls --digests` prints one line per repository and tag,
# the digest in the last column (hardware-acceptance 6.8).
image_listing_as_documented() {
  local listing image pinned digest='sha256:[0-9a-f]{64}' tag
  listing=$(vm "sudo docker image ls --digests --format '{{.Repository}}\t{{.Tag}}\t{{.Digest}}'") ||
    return 1
  printf '%s\n' "${listing}"
  image=$(home_assistant_image) || return 1
  # Every image here was pulled, so every line has a digest; Home Assistant's has its own line.
  # compose.yaml pins it as name:tag@digest (work package 53): Docker lists such an image with
  # its tag or, as on the rehearsal's machine, with the tag <none>, and with the pinned digest.
  pinned=${image%@*}
  tag=${pinned##*:}
  [ "${pinned}" = "${image}" ] || { digest=${image#*@}; tag="(${tag}|<none>)"; }
  awk -F '\t' 'NF != 3 || $3 !~ /^sha256:[0-9a-f]{64}$/ { bad = 1; print "not as documented: " $0 } END { exit bad }' \
    <<< "${listing}" &&
    grep -qE "^${pinned%:*}"$'\t'"${tag}"$'\t'"${digest}\$" <<< "${listing}"
}

# state_dir: the state directory in use, /var/lib/cave until the restore part moves it.
state_dir() {
  cat "${FACTS}/data" 2> /dev/null || echo /var/lib/cave
}

# dashboard_record: "<owner> <commit> same|differs" of the heating dashboard's record in the state
# directory in use (docs/operations.md, "How an update works", step 5): who owns it, which commit's
# generator it names, and whether its checksum is the dashboard file's. While it is the same,
# nothing is owed and no run starts the generator.
dashboard_record() {
  local data owner record file
  data=$(state_dir)
  owner=$(vm "sudo stat -c %U ${data}/.cave/dashboard.json") || return 1
  record=$(vm "sudo python3 -c 'import json; r = json.load(open(\"${data}/.cave/dashboard.json\")); print(r[\"commit\"], r[\"dashboard\"])'") ||
    return 1
  file=$(vm "sudo sha256sum ${data}/homeassistant/dashboards/heating.yaml") || return 1
  if [ "${record#* }" = "${file%% *}" ]; then
    echo "${owner} ${record%% *} same"
  else
    echo "${owner} ${record%% *} differs"
  fi
}

# lamps_state [DATA]: "<directory> <record>" of the lamps' generated automations in the state
# directory DATA, or the one in use (concept section 18.4): whether the directory
# cave/.automations exists ("absent", or the *.yaml files in it), and what the heating dashboard's
# record says Home Assistant was told to load ("null" for nothing, as a home without lamps.yaml
# has, or "unset" for a record written before the key). A home without lamps.yaml has
# "absent null".
lamps_state() {
  local data directory record
  data=${1:-$(state_dir)}
  directory=$(vm "sudo sh -c 'cd ${data}/homeassistant/cave/.automations 2> /dev/null && ls -A | xargs || echo absent'") ||
    return 1
  record=$(vm "sudo python3 -c 'import json; r = json.load(open(\"${data}/.cave/dashboard.json\")); print(json.dumps(r[\"automations\"]) if \"automations\" in r else \"unset\")'") ||
    return 1
  echo "${directory:-empty} ${record}"
}

# laundry_state [DATA]: "<applied copy> <entities>" of the laundry (concept section 17.4) in the
# state directory DATA, or the one in use: whether cave/.applied/laundry.yaml exists ("absent" or
# "present"), and how many entities of cave_laundry are in Home Assistant's entity registry (0 while
# the registry has not been written yet). A home without laundry.yaml has "absent 0".
laundry_state() {
  local data
  data=${1:-$(state_dir)}
  vm "sudo python3 -c '
import json, os
ha = \"${data}/homeassistant\"
applied = \"present\" if os.path.exists(ha + \"/cave/.applied/laundry.yaml\") else \"absent\"
registry = ha + \"/.storage/core.entity_registry\"
entities = json.load(open(registry))[\"data\"][\"entities\"] if os.path.exists(registry) else []
print(applied, sum(e[\"platform\"] == \"cave_laundry\" for e in entities))
'"
}

# head_commit: the commit checked out in /opt/cave.
head_commit() {
  vm 'sudo -u cave git -C /opt/cave rev-parse HEAD'
}

# checkout: the release checked out in /opt/cave, by its tag; fails on a commit without one.
checkout() {
  vm 'sudo -u cave git -C /opt/cave describe --tags --exact-match'
}

# publish NUMBER: publish release NUMBER of releases.sh (1, 1n, 2, ...) and remember its tag as
# tagNUMBER.
publish() {
  local tag
  tag=$(vm "sudo bash forge.sh publish r$1") || return 1
  echo "release $1 is ${tag}"
  remember "tag$1" "${tag}"
}

# run_the_nightly_update: start cave-update.service as its timer does. The unit is a oneshot with
# ExecStopPost: `systemctl start` returns once cave update has ended, and the recovery after it may
# still be running. Wait for the unit to be inactive again.
run_the_nightly_update() {
  vm 'sudo systemctl start cave-update.service'
  local status=$?
  # shellcheck disable=SC2016 # the command expands in the machine
  wait_until 600 2 vm '[ "$(systemctl show -p ActiveState --value cave-update.service)" != deactivating ]'
  return "${status}"
}

# newest_archive: the name of the newest backup.
newest_archive() {
  vm 'sudo ls /var/backups/cave' | grep -E '^cave-backup-[0-9]{8}T[0-9]{6}Z\.tar\.gz$' | tail -n 1
}

# broker_tag_of RELEASE: the broker image that the release's compose.yaml names, as
# `broker_images` names it: `eclipse-mosquitto:<tag>`, or `eclipse-mosquitto@<digest>` for an image
# pinned by tag and digest, which Docker pulls by its digest alone (work package 53).
broker_tag_of() {
  vm "sudo -u cave git -C /opt/cave show $1:compose.yaml" |
    sed -nE -e 's|^ *image: (eclipse-mosquitto):[0-9.]+@(sha256:[0-9a-f]{64})$|\1@\2|p' \
      -e 's|^ *image: (eclipse-mosquitto:[0-9.]+)$|\1|p'
}

# alerts: every request the alert receiver got, one JSON object per line, oldest first.
# A machine that cannot be asked fails the read, so that no "sent no alert" check passes on it.
alerts() {
  # shellcheck disable=SC2016 # expands in the machine
  vm 'f=/var/lib/alert-receiver/alerts.jsonl; if sudo test -e $f; then sudo cat $f; fi'
}

alert_count() {
  local all
  all=$(alerts) || {
    echo "the alert receiver's record could not be read" >&2
    return 1
  }
  if [ -z "${all}" ]; then echo 0; else printf '%s\n' "${all}" | wc -l | tr -d ' '; fi
}

alert_count_is() {
  local count
  count=$(alert_count) && [ "${count}" -ge "$1" ]
}

# alert_titles_after N: the titles of the alerts after the first N, one per line, each with
# whether it carried the URL's token.
alert_titles_after() {
  local all
  all=$(alerts) || return 1
  [ -z "${all}" ] || printf '%s\n' "${all}" | tail -n "+$(($1 + 1))" |
    jq -r '"\(.title) (token: \(.authorised))"'
}

last_alert_body() {
  local all
  all=$(alerts) || return 1
  printf '%s\n' "${all}" | tail -n 1 | jq -r .body
}

# token_in_the_journal: how many lines of the machine's whole journal hold the alert URL's token.
token_in_the_journal() {
  vm "sudo journalctl --no-pager | grep -c -F '$(recall alert-token)' || true"
}

boot_id() {
  vm 'cat /proc/sys/kernel/random/boot_id'
}

# reboot_the_machine: `sudo reboot` in the machine; done when its boot ID has changed.
reboot_the_machine() {
  local before
  before=$(boot_id) && [ -n "${before}" ] || return 1
  vm 'sudo systemctl reboot'
  wait_until 300 3 new_boot "${before}"
}

# new_boot OLD_BOOT_ID: the machine answers, with another boot ID.
new_boot() {
  local now
  now=$(vm 'cat /proc/sys/kernel/random/boot_id' 2> /dev/null) && [ -n "${now}" ] &&
    [ "${now}" != "$1" ]
}

healthy() {
  vm 'cd /opt/cave && sudo -u cave ./cave status > /dev/null'
}

# no_setup_timed_out: Home Assistant moved on without waiting for nothing until a time-out, of its
# start's stages or of one integration's or platform's set-up. The lines about slow set-ups and the
# errors of this start are printed for whoever reads the log.
no_setup_timed_out() {
  local log timed_out='Setup timed out|is taking longer than'
  log=$(vm "sudo cat $(state_dir)/homeassistant/home-assistant.log") || return 1
  grep -E "${timed_out}|Waiting for integrations|is taking over| ERROR " <<< "${log}" | head -n 60
  grep -q 'Home Assistant initialized' <<< "${log}" && ! grep -qE "${timed_out}" <<< "${log}"
}

# remember NAME VALUE / recall NAME: facts that a later part needs.
remember() {
  printf '%s' "$2" > "${FACTS}/$1"
}

recall() {
  cat "${FACTS}/$1"
}

# wait_until SECONDS INTERVAL COMMAND...: repeat the command until it succeeds; fail after SECONDS.
wait_until() {
  local limit=$1 interval=$2 started=${SECONDS}
  shift 2
  until "$@"; do
    if [ $((SECONDS - started)) -ge "${limit}" ]; then
      echo "--- still not so after $(duration "${limit}")"
      return 1
    fi
    sleep "${interval}"
  done
  echo "--- so after $(duration $((SECONDS - started)))"
}
