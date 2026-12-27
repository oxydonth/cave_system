#!/usr/bin/env bash
# retry.sh COMMAND...: run a command that downloads (an image pull from a registry, a browser's
# installation), and when it fails, run it again: at most three times in all, 15 and then 30 seconds apart. For the registry's passing
# errors (on 3 December 2026 ghcr.io answered "unauthorized" and failed to issue anonymous tokens
# for a while), not for a wrong image name, which fails three times and then fails the step.
# Exits with the command's last exit status. RETRY_ATTEMPTS and RETRY_DELAY (seconds, multiplied
# by the attempt's number) change the bounds; the tests set them.

set -uo pipefail

attempts=${RETRY_ATTEMPTS:-3}
delay=${RETRY_DELAY:-15}
status=0
for attempt in $(seq "${attempts}"); do
  "$@"
  status=$?
  [ "${status}" -eq 0 ] && exit 0
  if [ "${attempt}" -lt "${attempts}" ]; then
    echo "::warning::attempt ${attempt} of ${attempts} failed with exit status ${status}, again in $((delay * attempt)) s: $*"
    sleep $((delay * attempt))
  fi
done
echo "::error::failed ${attempts} times, the last with exit status ${status}: $*"
exit "${status}"
