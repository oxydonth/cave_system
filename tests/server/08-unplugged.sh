#!/usr/bin/env bash
# shellcheck disable=SC1091,SC2016 # lib.sh is found at run time; commands for the machine are in single quotes, to expand there
# Part "unplugged": requirement R1, every control path works with the internet unplugged, at the
# moment it counts most: a server that restarts during an outage. The machine's way out is blocked
# (unplug.sh says what is and is not), shown to be blocked from the machine, from Home Assistant's
# container and from one on the stack's network, and the machine is rebooted as in the part
# before. The stack has to be healthy about as soon as with the internet, and a room's target,
# set as the dashboard sets it, has to reach its thermostat: a stand-in that Home Assistant
# discovers over the broker (offline-thermostat.json), as it does a Zigbee one. At the end, and
# whatever fails, traffic is let out and the thermostat removed, so the later parts find the home
# as before. Not covered: a router that drops packets without an answer instead of refusing them.

. "$(dirname "$0")/lib.sh"
part unplugged

DATA=$(state_dir)
ROOM=climate.cave_office
THERMOSTAT=climate.office_thermostat
DISCOVERY=homeassistant/climate/office_thermostat/config
BASE=zigbee2mqtt/office_thermostat

# mqtt COMMAND ARGS: mosquitto_pub or _sub in the broker's container, with Zigbee2MQTT's login;
# what follows the password on standard input is the command's (mosquitto_pub -s).
mqtt() {
  local command=$1
  shift
  # The first ssh reads nothing: it would take the input meant for the second.
  { vm "sudo -u cave sed -n 's/^CAVE_MQTT_Z2M_PASSWORD=//p' /opt/cave/.env" < /dev/null && cat; } |
    vm "sudo docker exec -i cave-mosquitto-1 sh -c 'IFS= read -r p; exec ${command} -h 127.0.0.1 -u zigbee2mqtt -P \"\$p\" $*'"
}

add_the_thermostat() {
  mqtt mosquitto_pub -q 1 -r -t "${DISCOVERY}" -s < "${SERVER_TESTS}/offline-thermostat.json" &&
    printf '19.0' | mqtt mosquitto_pub -q 1 -r -t "${BASE}/current" -s
}

# Its discovery and every retained message about it, emptied.
remove_the_thermostat() {
  local topic
  for topic in "${DISCOVERY}" "${BASE}/current" "${BASE}/set/mode" "${BASE}/set/temperature"; do
    mqtt mosquitto_pub -q 1 -r -n -t "${topic}" < /dev/null || return 1
  done
}

# api CURL_ARGS: Home Assistant's REST API in the machine, with the script token on curl's input.
api() {
  vm "printf 'Authorization: Bearer %s' \"\$(sudo cat ${DATA}/homeassistant/.cave/token)\" |
    curl -sS --fail --max-time 30 -H @- $1"
}

# state_of ENTITY JQ_FILTER
state_of() {
  api "http://127.0.0.1:8123/api/states/$1" | jq -r "$2"
}

# call DOMAIN/SERVICE JSON
call() {
  api "-H 'Content-Type: application/json' -d '$2' http://127.0.0.1:8123/api/services/$1" > /dev/null
}

room_is() {
  [ "$(state_of "${ROOM}" .state)" = "$1" ]
}

target_is() {
  local got
  got=$(state_of "$1" .attributes.temperature) || return 1
  echo "$1: target ${got}"
  [ "${got}" = "$2" ]
}

target_is_not() {
  local got
  got=$(state_of "$1" .attributes.temperature) || return 1
  echo "$1: target ${got}"
  [ "${got}" != "$2" ]
}

command_is() {
  equals "$1" mqtt mosquitto_sub -C 1 -W 10 -t "${BASE}/set/temperature" < /dev/null
}

# The probe, with the machine's Python, in Home Assistant's container (the host's network), and in
# a container of its own on the stack's network, as a bridged service is.
from_the_machine() {
  vm "python3 - $1" < "${SERVER_TESTS}/probe_outside.py"
}

from_home_assistant() {
  vm "sudo docker exec -i cave-homeassistant-1 python3 - $1" < "${SERVER_TESTS}/probe_outside.py"
}

from_the_stacks_network() {
  local image
  image=$(home_assistant_image) || return 1
  vm "sudo docker run --rm -i --pull never --network cave_default --entrypoint python3 ${image} - $1" \
    < "${SERVER_TESTS}/probe_outside.py"
}

unplug() {
  vm "sudo bash unplug.sh $1"
}

# Home Assistant moved on without waiting for an integration until its own time-out. The lines
# about slow set-ups and the errors of this start are printed for whoever reads the log.
no_setup_timed_out() {
  local log
  log=$(vm "sudo cat ${DATA}/homeassistant/home-assistant.log") || return 1
  grep -E 'Setup timed out|Waiting for integrations|is taking over| ERROR ' <<< "${log}" | head -n 60
  grep -q 'Home Assistant initialized' <<< "${log}" && ! grep -q 'Setup timed out' <<< "${log}"
}

# Whatever happened: traffic out again and the thermostat gone, before part_end.
clean_up() {
  unplug off
  remove_the_thermostat
}

# part_end records the part's outcome from the exit status it finds.
on_exit() {
  local status=$?
  clean_up > /dev/null 2>&1
  (exit "${status}")
  part_end
}

alerts_before=$(alert_count)
step "copy unplug.sh" vm_put "${SERVER_TESTS}/unplug.sh" unplug.sh
trap on_exit EXIT
step "a thermostat for the room appears over the broker" add_the_thermostat
step "the room is available" wait_until 120 3 room_is heat

check "before the block the internet is reached from the machine" \
  wait_until 60 5 from_the_machine open
check "and from Home Assistant's container" wait_until 60 5 from_home_assistant open
check "and from a container on the stack's network" wait_until 60 5 from_the_stacks_network open
step "unplug the internet (unplug.sh on)" unplug on

restarted=${SECONDS}
step "sudo reboot" reboot_the_machine
check "the stack is healthy again by itself (cave status exits 0 within ten minutes)" \
  wait_until 600 10 healthy
took=$((SECONDS - restarted))
check "it took at most two minutes longer than the reboot with the internet" \
  test "${took}" -le "$(($(recall reboot-healthy-seconds) + 120))"
echo "healthy ${took} s after the reboot; with the internet $(recall reboot-healthy-seconds) s"

check "from the machine the outside is refused" from_the_machine shut
check "and from Home Assistant's container" from_home_assistant shut
check "and from a container on the stack's network" from_the_stacks_network shut
check "Home Assistant answers" \
  vm 'curl --fail --silent --max-time 30 --output /dev/null http://127.0.0.1:8123/manifest.json'
check "no set-up of Home Assistant ran into its time-out" no_setup_timed_out
check "the watch, run now, finds the stack healthy" \
  contains 'The stack is healthy\.' \
  run_the_watch

check "the room is available" wait_until 120 3 room_is heat
check "its target is not yet what is set next" target_is_not "${ROOM}" 22.5
check "a target set as the dashboard sets it is taken" \
  call climate/set_temperature "{\"entity_id\": \"${ROOM}\", \"temperature\": 22.5}"
check "the room's target follows" wait_until 30 2 target_is "${ROOM}" 22.5
check "the thermostat is told" wait_until 30 2 target_is "${THERMOSTAT}" 22.5
check "the command went over the broker" command_is 22.5
check "the room goes back to its schedule" \
  call cave_heating/resume_schedule "{\"entity_id\": \"${ROOM}\"}"
check "without the internet nothing was alerted" equals "${alerts_before}" alert_count

check "let traffic out again" unplug off
check "the internet is reached from the machine again" wait_until 120 5 from_the_machine open
check "and from a container on the stack's network" wait_until 60 5 from_the_stacks_network open
check "the stand-in thermostat is removed" remove_the_thermostat
check "the room is as before, without a thermostat" wait_until 60 3 room_is unavailable
check "cave status exits 0" exits 0 cave status
