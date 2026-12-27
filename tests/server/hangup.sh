# shellcheck shell=bash disable=SC2016 # commands for the machine are in single quotes, to expand there
# Sourced by the part that updates over an SSH connection which drops in the middle (after lib.sh):
# docs/operations.md, "When the SSH connection drops".
#
# update_and_drop_the_connection DATA BEFORE TAG: `sudo ./cave update` over `ssh -tt`, as the owner
#   runs it, from release BEFORE to TAG, with the state directory DATA. The SSH client is killed
#   once the update has said that it stops something. Succeeds only when it hit that moment:
#   - the client was still connected when it was killed;
#   - the machine noticed: the session's shell, which waits for the update, was ended by the
#     hangup;
#   - and after that the record still says that the switch to TAG is in flight.
#   A connection cut before the switch, after the update's end or not at all fails.
# update_record DATA: "<phase> <release>" of the switch in flight, or "nothing in flight; last:
#   <outcome> <release> <exit status>".
# no_command_left: no `cave` command and no `docker compose` runs in the machine. The timers' own
#   (the watch, the release check) count too, so ask with wait_until.

update_record() {
  vm "sudo python3 -c '
import json, sys
record = json.load(open(sys.argv[1]))
switch, last = record[\"switch\"], record[\"last_result\"] or {}
if switch:
    print(switch[\"phase\"], switch[\"to_release\"])
else:
    print(\"nothing in flight; last:\", last.get(\"outcome\"), last.get(\"release\"), last.get(\"status\"))
' $1/.cave/ops/update.json"
}

# The brackets also keep the pattern from matching the shell that carries it. pgrep exits with 1
# when it found nothing, and with more when it could not look.
no_command_left() {
  vm 'pgrep -af "/cave [a-z]|docker[ -]compose"; [ $? -eq 1 ]'
}

session_is_gone() {
  vm 'shell=$(cat ~/update-session) && [ -n "$shell" ] && ! kill -0 "$shell" 2> /dev/null'
}

update_and_drop_the_connection() {
  local data=$1 before=$2 tag=$3 client record started=${SECONDS} status=0
  local output=${REHEARSAL_DIR}/update-over-ssh.log keys=${REHEARSAL_DIR}/update-over-ssh.keys
  vm 'rm -f ~/update-session' || return 1
  rm -f "${output}" "${keys}"
  mkfifo "${keys}" || return 1
  # Held open and never written to: a keyboard at which nobody types. The shell stays beside the
  # update, because a command follows it.
  exec 8<> "${keys}"
  vm_terminal 'echo $$ > ~/update-session; cd /opt/cave && sudo ./cave update; echo "ended: $?"' \
    < "${keys}" > "${output}" 2>&1 8>&- &
  client=$!
  until grep -q "^Stopping .* to switch from ${before} to ${tag} " "${output}"; do
    if ! kill -0 "${client}" 2> /dev/null; then
      echo "--- the connection ended before the update said that it stops something"
      status=1
      break
    fi
    if [ $((SECONDS - started)) -ge "${STOPPING_DEADLINE:-600}" ]; then
      echo "--- the update has not said that it stops something"
      status=1
      break
    fi
    sleep 0.2
  done
  if ! kill -KILL "${client}" 2> /dev/null; then
    echo "--- the connection had ended by itself"
    status=1
  fi
  wait "${client}" 2> /dev/null
  exec 8>&-
  rm -f "${keys}"
  echo "--- the terminal until then:"
  tr -d '\r' < "${output}"
  [ "${status}" -eq 0 ] || return 1
  echo "--- the connection was cut; waiting until the machine has ended its session"
  wait_until "${HANGUP_DEADLINE:-60}" 0.5 session_is_gone || return 1
  record=$(update_record "${data}") || return 1
  echo "--- the update's record after that: ${record}"
  [ "${record}" = "before-switch ${tag}" ] || [ "${record}" = "switching ${tag}" ]
}
