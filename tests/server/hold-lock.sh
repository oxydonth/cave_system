#!/usr/bin/env bash
# Run as the service user inside the machine: hold the cave lock for a while under a name
# written the way a cave command writes it, "`cave update` (pid N, since YYYY-MM-DD HH:MM:SS)",
# with this process's number. SINCE "now" writes the time after this process started; an older
# time makes the process look younger than its name, as a later process with a reused number does.
# COMMAND names another command than update, such as backup. With RELEASE, a file's path, it
# creates RELEASE.held once it has the lock and lets the lock go as soon as RELEASE exists, after
# SECONDS at the latest. It waits at most SECONDS for the lock.
#
#   hold-lock.sh SINCE LOCK_FILE [SECONDS [COMMAND [RELEASE]]]

set -euo pipefail

since=$1
lock=$2
[ "${since}" = now ] && since=$(date '+%Y-%m-%d %H:%M:%S')
# shellcheck disable=SC2016 # the backquotes are part of the name
write_name() {
  printf '`cave %s` (pid %s, since %s)\n' "$1" "$$" "${since}" > "${lock}"
}
seconds=${3:-8}
release=${5:-}
write_name "${4:-update}"
exec 9< "${lock}"
flock -x -w "${seconds}" 9
if [ -z "${release}" ]; then
  sleep "${seconds}"
  exit
fi
# Again: whoever held the lock until now may have written its own name over this one.
write_name "${4:-update}"
touch "${release}.held"
for ((tenth = 0; tenth < seconds * 10; tenth++)); do
  [ -e "${release}" ] && break
  sleep 0.1
done
