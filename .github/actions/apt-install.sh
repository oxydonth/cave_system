#!/usr/bin/env bash
# apt-install.sh PACKAGE...: install Ubuntu packages on a runner without letting a slow mirror use up
# the job's time. retry.sh repeats a command that fails, not one that crawls: on 30 December 2026 the
# runners' mirror answered at 20 kB/s, and two packages took 18 of a job's 25 minutes.
# So loading the lists and loading the packages, normally a matter of seconds, get a minute each per
# attempt. After an attempt that failed or ran out of time, the runner image's first mirror (its
# cloud's own, `priority:1`) is left out, and apt goes on with Ubuntu's own servers, the next in the
# same file; what is already loaded is kept. Three attempts in all, then it fails and says so.
# The installation itself loads nothing and has no limit: dpkg is never stopped halfway.
# APT_LIMIT (seconds) and APT_MIRRORS (the image's list of mirrors) are there for the tests.

set -uo pipefail

limit=${APT_LIMIT:-60}
mirrors=${APT_MIRRORS:-/etc/apt/apt-mirrors.txt}
attempts=3

limited() {
  sudo timeout --kill-after=10 "${limit}" apt-get "$@"
}

for attempt in $(seq "${attempts}"); do
  if limited update && limited install -y --no-install-recommends --download-only "$@"; then
    exec sudo apt-get install -y --no-install-recommends --no-download "$@"
  fi
  echo "::warning::attempt ${attempt} of ${attempts} to load $* failed or took longer than ${limit} s"
  # Only while another mirror is left in the file.
  if [ -f "${mirrors}" ] && grep -q 'priority:1$' "${mirrors}" && grep -qv 'priority:1$' "${mirrors}"; then
    sudo sed -i '/priority:1$/d' "${mirrors}"
    echo "left out the first mirror of ${mirrors}"
  else
    echo "no mirror to leave out in ${mirrors}, the same servers again"
  fi
done
echo "::error::$* could not be loaded in ${attempts} attempts"
exit 1
