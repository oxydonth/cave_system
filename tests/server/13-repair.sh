#!/usr/bin/env bash
# shellcheck disable=SC1091,SC2016 # lib.sh is found at run time; commands for the machine are in single quotes, to expand there
# Part "repair": an installed release stops working after it was installed healthy
# (docs/operations.md, "The installed release does not work"). Release 8 has a heating that does
# not start while a file is in Home Assistant's directory: a fault that shows with a stored value,
# at the next restart. The part writes that file and restarts Home Assistant.
#
# 1. The way back: `sudo ./cave update --back` says what the choices mean and changes nothing; with
#    `--state snapshot` release 5 runs again, healthy, with the state from before release 8, and
#    the next nightly update does not bring release 8 back.
# 2. The repair: release 9 has the same fault, which shows after its install too; the nightly
#    update then installs release 10 over it, although the stack is not healthy, and it is.

. "$(dirname "$0")/lib.sh"
part repair

DATA=$(state_dir)
FAULT=${DATA}/homeassistant/rehearsal-fault

publish() {
  local tag
  tag=$(vm "sudo bash forge.sh publish r$1") || return 1
  echo "release $1 is ${tag}"
  remember "tag$1" "${tag}"
}

checkout() {
  vm 'sudo -u cave git -C /opt/cave describe --tags --exact-match'
}

# The fault shows: its file is written and Home Assistant restarted; done when `cave status` says
# that the heating did not start.
the_fault_shows() {
  vm "sudo touch ${FAULT}" || return 1
  cave restart --no-wait homeassistant || return 1
  wait_until 240 5 contains 'config entry of cave_heating is setup_error' cave status
}

run_the_nightly_update() {
  vm 'sudo systemctl start cave-update.service'
  local status=$?
  wait_until 600 2 vm '[ "$(systemctl show -p ActiveState --value cave-update.service)" != deactivating ]'
  return "${status}"
}

journal_since() {
  vm "sudo journalctl -u cave-update.service --since @$1 --no-pager -o cat"
}

newest_snapshot() {
  vm "sudo ls ${DATA}/.cave/ops/snapshots" | tail -n 1
}

alerts_before=$(alert_count)
before=$(checkout)

# --- 1. The way back
step "publish release 8" publish 8
step "sudo ./cave update" sudo_cave update
check "release 8 is installed" equals "$(recall tag8)" checkout
check "and healthy" exits 0 cave status
step "its fault shows at a restart of Home Assistant" the_fault_shows
check "cave status exits 1" exits 1 cave status
step "sudo ./cave update --back, without a choice" vm 'cd /opt/cave && sudo ./cave update --back > ~/back.log 2>&1; status=$?; cat ~/back.log; exit $status'
check "it names both releases" \
  contains "^$(recall tag8) is installed; the update came from ${before}\\." vm 'cat ~/back.log'
check "and the snapshot of Home Assistant's state" \
  contains "puts back the state of homeassistant from before the update \\([0-9]{4}-${before}-to-$(recall tag8), " \
  vm 'cat ~/back.log'
check "and changed nothing: release 8 is checked out" equals "$(recall tag8)" checkout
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
check "it skips release 8" \
  contains "^$(recall tag8) failed on .* and is skipped until a newer release appears" journal_since "${night}"
check "and the release from before stays" equals "${before}" checkout

# --- 2. The repair
step "publish release 9" publish 9
step "the nightly update installs release 9" run_the_nightly_update
check "release 9 is checked out" equals "$(recall tag9)" checkout
check "and healthy" exits 0 cave status
step "its fault shows at a restart of Home Assistant" the_fault_shows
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
step "the file is removed" vm "sudo rm ${FAULT}"
check "the service user can apply" exits 0 cave apply
check "none of it sent an alert" equals "${alerts_before}" alert_count
