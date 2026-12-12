#!/usr/bin/env bash
# shellcheck disable=SC1091,SC2016 # lib.sh is found at run time; commands for the machine are in single quotes, to expand there
# Part "watch": docs/operations.md, "Alerts without Home Assistant", in real time. One container
# is stopped without cave, as the guide says to test the receiver; the watch's timer runs it every
# five minutes as the service user; after fifteen minutes one alert arrives and no second one;
# after `cave up` the all-clear. Nothing else touches the machine while the incident lasts, except
# what only reads or cannot change the stack: the answers to hardware-acceptance 6.1 and 6.8.

. "$(dirname "$0")/lib.sh"
part watch

DATA=$(state_dir)
HOME_ASSISTANT=$(vm "sudo docker inspect --format '{{.Config.Image}}' cave-homeassistant-1")

machine_time() {
  vm 'date +%s'
}

watch_memory() {
  vm "sudo cat ${DATA}/.cave/watch.json"
}

watch_says_alerted_already() {
  vm "sudo journalctl -u cave-watch.service --since @${alerted_at} --no-pager -o cat" |
    grep -q '^The stack is not healthy: alerted already\.$'
}

body_after_its_first_line() {
  last_alert_body | tail -n +2
}

# The seconds between the incident's start and the alert's arrival.
alert_delay() {
  local arrived
  arrived=$(alerts | tail -n 1 | jq -r '.time | floor')
  echo $((arrived - incident_started))
}

# The runs of the watch since the incident started that found the lock held (a release check holds
# it for seconds and is timed to miss the watch's runs, but one that starts late may still meet
# one): each is skipped, and the incident's count goes on.
skipped_runs() {
  vm "sudo journalctl -u cave-watch.service --since @${incident_started} --no-pager -o cat" |
    grep -c ' is at work: nothing to say until it has finished\.$' || true
}

# The latest the alert may arrive after the stop: 20 minutes and the timer's accuracy, and five
# minutes more if the run at which it was due was skipped.
latest_alert() {
  local skipped
  skipped=$(skipped_runs)
  echo "runs skipped while the lock was held: ${skipped}" >&2
  [ "${skipped}" -eq 0 ] && echo 1260 || echo 1560
}

# within LOW HIGH COMMAND...: the command prints a number from LOW to HIGH.
within() {
  local low=$1 high=$2 got
  shift 2
  got=$("$@")
  echo "got ${got}, expected from ${low} to ${high}"
  [ "${got}" -ge "${low}" ] && [ "${got}" -le "${high}" ]
}

# The gaps in seconds between the watch's runs since the incident started. A run ends with two
# lines, which can fall into two seconds (the run that sends the alert takes longer): lines less
# than ten seconds after the last run's end belong to that run.
watch_run_gaps() {
  vm "sudo journalctl -u cave-watch.service --since @${incident_started} -o short-unix --no-pager |
      awk '/Finished cave-watch.service|cave-watch.service: Deactivated successfully/ { print int(\$1) }' | sort -n -u |
      awk 'NR == 1 || \$1 - last >= 10 { print; last = \$1 }' |
      awk 'NR > 1 { print \$1 - previous } { previous = \$1 }' | xargs"
}

gaps_are_five_minutes() {
  local gaps gap
  gaps=$(watch_run_gaps)
  echo "gaps between the runs: ${gaps}"
  [ -n "${gaps}" ] || return 1
  for gap in ${gaps}; do
    [ "${gap}" -ge 240 ] && [ "${gap}" -le 360 ] || return 1
  done
}

# hardware-acceptance 6.8: one line per repository and tag, the digest in the last column.
image_listing() {
  vm "sudo docker image ls --digests --format '{{.Repository}}\t{{.Tag}}\t{{.Digest}}'"
}

listing_as_documented() {
  local listing
  listing=$(image_listing) || return 1
  printf '%s\n' "${listing}"
  # Every image here was pulled, so every line has a digest; Home Assistant's has its own line.
  # compose.yaml pins it as name:tag@digest (work package 53): Docker lists such an image with
  # its tag or, as on the rehearsal's machine, with the tag <none>, and with the pinned digest.
  local pinned=${HOME_ASSISTANT%@*} digest='sha256:[0-9a-f]{64}' tag
  tag=${pinned##*:}
  [ "${pinned}" = "${HOME_ASSISTANT}" ] || { digest=${HOME_ASSISTANT#*@}; tag="(${tag}|<none>)"; }
  awk -F '\t' 'NF != 3 || $3 !~ /^sha256:[0-9a-f]{64}$/ { bad = 1; print "not as documented: " $0 } END { exit bad }' \
    <<< "${listing}" &&
    grep -qE "^${pinned%:*}"$'\t'"${tag}"$'\t'"${digest}\$" <<< "${listing}"
}

removal_refused() {
  vm "sudo docker image rm ${HOME_ASSISTANT}"
  local status=$?
  echo "--- exit status ${status}"
  [ "${status}" -ne 0 ]
}

# hardware-acceptance 6.1: what HOME runuser gives Git, and a fetch as the service user started by
# root, from the checkout and from the public repository on GitHub, without any key.
runuser_home() {
  vm "sudo runuser -u cave -- sh -c 'echo \$HOME'"
}

alerts_before=$(alert_count)
check "the watch has no incident open" lacks '"alerted": [0-9]' watch_memory
incident_started=$(machine_time)
step "stop Home Assistant's container without cave (sudo docker stop cave-homeassistant-1)" \
  vm 'sudo docker stop cave-homeassistant-1'

# While the incident lasts, only what reads or is refused.
check "docker image ls --digests prints one line per repository and tag, digest last (6.8)" \
  listing_as_documented
# Docker words the refusal by how the image is named: for name:tag "container … is using its
# referenced image", for a digest pin "image is being used by stopped container …".
check "docker image rm refuses the image of a stopped container (6.8)" \
  contains '^Error response from daemon: conflict: .*(container [0-9a-f]+ is using its referenced image|image is being used by stopped container [0-9a-f]+)' \
  removal_refused
check "and the image is still there" vm "sudo docker image inspect ${HOME_ASSISTANT} > /dev/null"
check "runuser gives Git the service user's HOME (6.1)" equals /var/lib/cave-home runuser_home
check "root fetches as the service user from the checkout without messages about /root (6.1)" \
  lacks '/root|[Pp]ermission denied' vm 'cd /opt/cave && sudo runuser -u cave -- git -C /opt/cave fetch --dry-run 2>&1'
check "the public repository clones over HTTPS without a key, as the service user" \
  vm 'sudo -u cave -H git clone --quiet --depth 1 https://github.com/oxydonth/cave_system.git /tmp/public-clone'
check "and root fetches from it as the service user (6.1)" \
  lacks '/root|[Pp]ermission denied' vm 'sudo runuser -u cave -- git -C /tmp/public-clone fetch --dry-run 2>&1'

step "wait for the watch's alert (at most 27 minutes: 22, and a run skipped while the lock was held)" \
  wait_until 1620 15 alert_count_is "$((alerts_before + 1))"
# From 840 s: a stop seconds before a run that the timer fires late, up to its accuracy of 30 s,
# leaves an incident first seen then and alerted at the fourth run, which may fire on its mark,
# 870 s after the stop; the watch's tolerance (ops/cave_ops/commands/watch.py) allows that.
check "the alert arrived 15 to 20 minutes (give or take the timer's accuracy) after the stop, or a run later if the run at which it was due found the lock held" \
  within 840 "$(latest_alert)" alert_delay
check "its title: the stack is not healthy" \
  equals "cave-server: the stack is not healthy (token: true)" alert_titles_after "${alerts_before}"
# Twenty minutes when a release check held the lock at the run that was due: the watch
# skips that run and keeps its count, and alerts at the next.
check "its body says what happened, in fixed words" \
  contains '^The stack runs, but it is not healthy\. This has lasted (1[5-9]|20) minutes, since [0-9]{2}:[0-9]{2} UTC\.$' \
  last_alert_body
check "and otherwise only the server, the command and the stack's state" \
  equals "$(printf '%s\n' "" "Server: cave-server" "Command: cave watch" \
    "Stack: running, but NOT healthy" "" \
    "On the server, \`./cave status\` shows more; docs/operations.md says what to do.")" \
  body_after_its_first_line
alerted_at=$(machine_time)
step "wait for the watch's next run" wait_until 400 15 watch_says_alerted_already
check "no second alert for the same incident" equals "$((alerts_before + 1))" alert_count
check "the watch ran every five minutes" gaps_are_five_minutes
check "the watch ran as the service user" \
  equals "_UID=$(vm 'id -u cave')" \
  vm "sudo journalctl _SYSTEMD_UNIT=cave-watch.service --since @${incident_started} -o export | grep -a '^_UID=' | sort -u"
up_at=$(machine_time)
step "cave up" cave up
step "wait for the all-clear (at most five and a half minutes)" \
  wait_until 330 10 alert_count_is "$((alerts_before + 2))"
check "the alerts of this part: not healthy, then healthy again" \
  equals "$(printf '%s\n' "cave-server: the stack is not healthy (token: true)" \
    "cave-server: healthy again (token: true)")" \
  alert_titles_after "${alerts_before}"
check "the URL's token is in no journal" equals 0 token_in_the_journal
# Every alert of the parts before is checked, in order, at the end of the part down-up, which runs
# whenever this part does and also when a pull request skips this one; here only that none came
# in between.
check "no alert came between the part down-up and this part" \
  equals "$(recall alerts-after-down-up)" echo "${alerts_before}"
echo "The all-clear came $(( $(alerts | tail -n 1 | jq -r '.time | floor') - up_at )) s after cave up."
