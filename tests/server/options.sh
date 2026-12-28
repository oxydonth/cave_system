# shellcheck shell=bash disable=SC2016 # commands for the machine are in single quotes, to expand there
# The home with options (docs/operations.md, "The server rehearsal"), sourced after lib.sh: every
# optional file of the table in ops/cave_ops/integrations.py, from tests/server/options/, put in
# place by the part "backup"; checked once after the three updates, after the rollback, after two of
# the restores and one of the three undos; taken out again at the end of the part "restore".
# The part "used-home" puts them in place and takes them out again on its own machine.
# options.py judges what ha.py reads in one call, and cave status.

OPTIONS_SCRIPT="${SERVER_TESTS}/options.py"

# ha COMMAND: tests/server/ha.py in the Home Assistant container.
ha() {
  vm_put "${SERVER_TESTS}/ha.py" ha.py &&
    vm "sudo docker exec -i cave-homeassistant-1 python3 - $1 < ha.py"
}

put_the_options() {
  vm "set -e; cd /opt/cave/tests/server/options
      sudo -u cave cp -- *.yaml $(state_dir)/homeassistant/cave/
      cd /opt/cave && sudo -u cave ./cave apply"
}

take_out_the_options() {
  local cave name files removed=""
  cave=$(state_dir)/homeassistant/cave
  files=$(python3 "${OPTIONS_SCRIPT}" files) || return 1
  for name in ${files}; do
    removed+=" ${cave}/${name}"
  done
  # Full paths: the administrator may not enter the state directory.
  vm "set -e
      sudo -u cave rm -f --${removed}
      sudo -u cave cp /opt/cave/tests/tools/golden/one_room/heating.yaml ${cave}/heating.yaml
      cd /opt/cave && sudo -u cave ./cave apply"
}

# options_judged [--before FILE] [--restored]: read the home once and judge it. What was read is
# left in ${REHEARSAL_DIR}/options-now.json.
options_judged() {
  ha options > "${REHEARSAL_DIR}/options-now.json" || return 1
  # Its exit status says other things than these lines, which the judge reads.
  cave status > "${REHEARSAL_DIR}/options-status.txt" || true
  python3 "${OPTIONS_SCRIPT}" judge "${REHEARSAL_DIR}/options-now.json" \
    "${REHEARSAL_DIR}/options-status.txt" "$@"
}

# Right after a start an integration may still be loading, so both wait for it.
the_options_are_there() {
  wait_until 120 5 options_judged &&
    cp "${REHEARSAL_DIR}/options-now.json" "${FACTS}/options-before.json"
}

# options_hold_against BASELINE [--restored]: there, and every store what it was in the snapshot
# of this name in the facts.
options_hold_against() {
  local baseline=${FACTS}/$1
  shift
  if [ ! -f "${baseline}" ]; then
    echo "no baseline: the check in part backup failed"
    return 1
  fi
  wait_until 120 5 options_judged --before "${baseline}" "$@"
}

# the_options_hold [--restored]: there as before, and every store what it was.
the_options_hold() {
  options_hold_against options-before.json "$@"
}

# A second meter reading, after what a way back will use was taken: a way back to that has to take
# it away, and an undo of it has to bring it back. What is stored then is kept as options-later.json.
record_a_later_reading() {
  # Compared with a snapshot of its own: without part backup's this step would stop all later parts.
  local before=${REHEARSAL_DIR}/options-now.json now=${FACTS}/options-later.json
  ha options > "${before}" && ha later && ha options > "${now}" &&
    python3 "${OPTIONS_SCRIPT}" changed "${before}" "${now}"
}
