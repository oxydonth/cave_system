#!/usr/bin/env bash
# Shows, from the broker's own log, that every client logged in under its own login (work package
# 62): Mosquitto logs each connection at notice level as
# "New client connected from <address>:<port> as <client id> (p2, c1, k60, u'<login>')".
# The e2e job runs it for each stack it starts. Usage, from the repository root:
#
#   tests/e2e/check-broker-logins.sh [docker compose options...] -- LOGIN... [SERVICE=LOGIN...]
#
# It fails unless the logins seen are exactly the LOGINs (and those of the SERVICE=LOGIN pairs),
# and unless every connection from the address of each SERVICE's container (one on the Compose
# network) came under its LOGIN, at least one. Home Assistant runs on the host network and the
# health check inside the broker's container, so neither has an address of its own to match; for
# them the login alone is checked. Only login names are printed, never a password.
set -euo pipefail

options=()
while [ "$#" -gt 0 ] && [ "$1" != -- ]; do
  options+=("$1")
  shift
done
[ "$#" -gt 0 ] || {
  echo "usage: $0 [docker compose options...] -- LOGIN... [SERVICE=LOGIN...]" >&2
  exit 2
}
shift

work=$(mktemp -d)
trap 'rm -rf "${work}"' EXIT

docker compose "${options[@]}" logs --no-color --no-log-prefix mosquitto > "${work}/broker.log" 2>&1
# "<address> <login>" per connection; a connection without a login would show as "-".
sed -nE "s/.*New client connected from (.+):[0-9]+ as [^ ]+ \(p[0-9]+, c[0-9]+, k[0-9]+(, u'([^']*)')?\)\.$/\1 \3/p" \
  "${work}/broker.log" | awk '{ print $1, ($2 == "" ? "-" : $2) }' > "${work}/connections"
if [ ! -s "${work}/connections" ]; then
  echo "::error::the broker logged no connection; has the format of its log changed?"
  exit 1
fi

expected=()
pairs=()
for argument in "$@"; do
  case "${argument}" in
  *=*)
    pairs+=("${argument}")
    expected+=("${argument#*=}")
    ;;
  *) expected+=("${argument}") ;;
  esac
done

echo "Connections per login:"
awk '{ print $2 }' "${work}/connections" | sort | uniq -c
seen=$(awk '{ print $2 }' "${work}/connections" | sort -u | xargs)
wanted=$(printf '%s\n' "${expected[@]}" | sort -u | xargs)
failed=0
if [ "${seen}" != "${wanted}" ]; then
  echo "::error::the broker saw the logins '${seen}', expected '${wanted}'"
  failed=1
fi

for pair in "${pairs[@]}"; do
  service=${pair%%=*}
  login=${pair#*=}
  container=$(docker compose "${options[@]}" ps --quiet "${service}")
  address=$(docker inspect --format '{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}' "${container}" | awk '{ print $1 }')
  if [ -z "${address}" ]; then
    echo "::error::${service} has no address on the Compose network"
    failed=1
    continue
  fi
  logins=$(awk -v a="${address}" '$1 == a { print $2 }' "${work}/connections" | sort -u | xargs)
  echo "${service} (${address}): ${logins:-no connection}"
  if [ "${logins}" != "${login}" ]; then
    echo "::error::${service} connected as '${logins}', not as '${login}' alone"
    failed=1
  fi
done
exit "${failed}"
