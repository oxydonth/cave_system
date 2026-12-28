#!/usr/bin/env bash
# shellcheck disable=SC1091,SC2016 # lib.sh is found at run time; commands for the machine are in single quotes, to expand there
# The parts "from-release" and "from-older-release" (docs/operations.md, "The server rehearsal"):
# an update from a release published on GitHub to the commit under test, for a release chosen by
# its age, of a home without any optional file. 15-from-release.sh and 16-from-older-release.sh
# source lib.sh, cards.sh and this file.
# Sourcing it runs nothing but the reading of the oldest release below, so that test_published.py
# runs the choice of the release here.

# The oldest release from which a server can update directly to the current code: the newest that
# must not be jumped over. The part "from-older-release" never updates from an older one.
STEPS_FILE="$(dirname "${BASH_SOURCE[0]}")/../../ops/update-steps.txt"
# shellcheck disable=SC2034 # read by the part
OLDEST_DIRECT_RELEASE=$(sed -n 's/^\(v[^ ]*\) .*/\1/p' "${STEPS_FILE}" | tail -n 1)

DIR=/opt/cave-published
DATA=/var/lib/cave-published

# in_published ARGS: `cd /opt/cave-published && sudo -u cave ./cave ARGS`.
in_published() {
  vm "cd ${DIR} && sudo -u cave ./cave $*"
}

# Every release published on GitHub (not a draft, not a pre-release), the newest first, one
# "<published, in seconds since 1970><tab><tag>" per line. All pages: there are hundreds.
published_releases() {
  gh api --paginate "repos/${GITHUB_REPOSITORY:?}/releases?per_page=100" | jq -rs '
    add // [] | map(select((.draft or .prerelease or .published_at == null) | not))
    | sort_by(.published_at) | reverse | .[] | "\(.published_at | fromdateiso8601)\t\(.tag_name)"'
}

# commit_of_release TAG: the commit of the release's tag, fetched when the checkout lacks it.
commit_of_release() {
  local ref="refs/tags/$1"
  git -C "${REPOSITORY}" rev-parse --verify --quiet "${ref}^{commit}" && return 0
  git -C "${REPOSITORY}" fetch --quiet origin "${ref}:${ref}" < /dev/null || return 1
  git -C "${REPOSITORY}" rev-parse --verify --quiet "${ref}^{commit}"
}

# find_the_published_release [DAYS BOUND]: without arguments, the newest published release that
# is an ancestor of the commit under test and not that commit itself. With them, the newest such
# release published at least DAYS days ago, but never one before the release BOUND: when there is
# no release that is both that old and BOUND or after it, BOUND itself. BOUND has to be such a
# published release too. Remembered as published-tag and published-commit; the summary says which.
find_the_published_release() {
  local days=${1:-0} bound=${2:-} head releases limit published tag commit
  local chosen="" chosen_commit="" bound_commit="" why=""
  head=$(git -C "${REPOSITORY}" rev-parse HEAD) || return 1
  releases=$(published_releases) || return 1
  if [ -n "${bound}" ]; then
    if ! cut -f2 <<< "${releases}" | grep -qxF -- "${bound}"; then
      echo "the oldest release to update from, ${bound} (ops/update-steps.txt), is not published"
      return 1
    fi
    if ! bound_commit=$(commit_of_release "${bound}") || [ "${bound_commit}" = "${head}" ] ||
      ! git -C "${REPOSITORY}" merge-base --is-ancestor "${bound_commit}" "${head}"; then
      echo "the oldest release to update from, ${bound} (ops/update-steps.txt), is not an" \
        "ancestor of ${head}"
      return 1
    fi
  fi
  limit=$(($(date +%s) - days * 86400))
  while IFS=$'\t' read -r published tag; do
    [ -n "${tag}" ] || continue
    # With no age asked for, the first is it, whatever the runner's clock says.
    [ "${days}" -eq 0 ] || [ "${published}" -le "${limit}" ] || continue
    commit=$(commit_of_release "${tag}") || continue
    [ "${commit}" != "${head}" ] || continue
    git -C "${REPOSITORY}" merge-base --is-ancestor "${commit}" "${head}" || continue
    chosen=${tag}
    chosen_commit=${commit}
    break
  done <<< "${releases}"
  if [ -n "${bound}" ] && { [ -z "${chosen}" ] ||
    ! git -C "${REPOSITORY}" merge-base --is-ancestor "${bound_commit}" "${chosen_commit}"; }; then
    chosen=${bound}
    chosen_commit=${bound_commit}
    why="; the bound decided: no release from ${bound} on was published ${days} days ago or earlier, and a server on an older one cannot update directly (ops/update-steps.txt)"
  fi
  if [ -z "${chosen}" ]; then
    echo "no published release is an ancestor of ${head}"
    return 1
  fi
  echo "the release to update from: ${chosen} (${chosen_commit})${why}"
  remember published-tag "${chosen}"
  remember published-commit "${chosen_commit}"
  record note "to update from ${chosen}${why}" NOTE 0
}

# What an earlier update from a published release left on this machine: its stack stopped, its
# checkout and its state directory removed. forge.sh replaces published.git itself.
remove_the_published_install() {
  # What it recorded and how it stood, for the job's artifact: collect.sh sees only the next one.
  mkdir -p "${REHEARSAL_DIR}/logs"
  vm "sudo cat ${DATA}/.cave/ops/update.json; cd ${DIR} && sudo -u cave ./cave status" \
    > "${REHEARSAL_DIR}/logs/from-release.txt" 2>&1 || true
  vm "if [ -e ${DIR}/.env ]; then cd ${DIR} && sudo -u cave ./cave down || exit 1; fi
      cd / && sudo rm -rf ${DIR} ${DATA}"
}

# The home of the other parts stopped, and the timers and the request path that would run in it.
stop_the_home() {
  vm 'sudo systemctl stop cave-update.timer cave-backup.timer cave-watch.timer \
        cave-release-check.timer cave-update-request.path || true
      systemctl is-active cave-update.timer cave-backup.timer cave-watch.timer \
        cave-release-check.timer cave-update-request.path | xargs' && cave down
}

# The broker's logins in the published install's password file, in order.
password_file_logins() {
  vm "sudo cut -d: -f1 ${DATA}/mosquitto/passwd | xargs"
}

# The logins under which clients connected to the broker since SINCE (a time as Docker writes it), from
# its log: "New client connected from <address>:<port> as <id> (p2, c1, k60, u'<login>')."
logins_since() {
  vm "sudo docker logs --since $1 cave-mosquitto-1 2>&1" |
    sed -nE "s/.*New client connected from .+ as [^ ]+ \(p[0-9]+, c[0-9]+, k[0-9]+(, u'([^']*)')?\)\.\$/\2/p" |
    sort -u | xargs
}

# The later start of the broker's and Home Assistant's containers, as they are now. An update that
# changes nothing either of them runs restarts neither, and then Home Assistant keeps the connection
# it has and makes no new login: its login is looked for since the containers it is between started,
# which after an update that restarted one of them is during that update.
containers_started() {
  vm "sudo docker inspect --format '{{.State.StartedAt}}' cave-mosquitto-1 cave-homeassistant-1 | sort | tail -n 1"
}

logins_of_the_running_containers_are() {
  local since got
  since=$(containers_started) || return 1
  got=$(logins_since "${since}") || return 1
  echo "logins since the containers started (${since}): ${got:-none}"
  [ -n "${since}" ] && [ "${got}" = "$1" ]
}

# Home Assistant's login writes and reads a topic of its own; the health check's reads none of it.
# The passwords stay in the machine: read from .env by root, handed to the broker's container, and
# never on a command line that sudo logs.
the_list_is_in_force() {
  vm_script << EOF
sudo bash -s << 'ROOT'
set -eu
value() { sed -n "s/^\$1=//p" ${DIR}/.env; }
home_assistant=\$(value CAVE_MQTT_PASSWORD)
health=\$(value CAVE_MQTT_HEALTH_PASSWORD)
broker() { docker exec cave-mosquitto-1 "\$@"; }
topic=homeassistant/rehearsal/acl
broker mosquitto_pub -h 127.0.0.1 -u cave -P "\${home_assistant}" -r -t "\${topic}" -m from-the-rehearsal
read_by_cave=\$(broker mosquitto_sub -h 127.0.0.1 -u cave -P "\${home_assistant}" -t "\${topic}" -C 1 -W 10)
echo "Home Assistant's login reads: \${read_by_cave}"
status=0
if broker mosquitto_sub -h 127.0.0.1 -u healthcheck -P "\${health}" -t "\${topic}" -C 1 -W 5; then
  echo "the health check's login read it"
  status=1
else
  echo "the health check's login read nothing"
fi
broker mosquitto_pub -h 127.0.0.1 -u cave -P "\${home_assistant}" -r -n -t "\${topic}"
[ "\${read_by_cave}" = from-the-rehearsal ] && exit "\${status}"
ROOT
EOF
}

publish_the_commit_under_test() {
  local tag
  tag=$(vm 'sudo bash forge.sh publish r1 published.git') || return 1
  echo "the commit under test is ${tag} in published.git"
  remember from-release-tag "${tag}"
}

# update_from_the_published_release [DAYS BOUND]: the steps and checks of both parts, for the
# release that find_the_published_release chooses.
update_from_the_published_release() {
  step "the published release to update from (GitHub's releases)" \
    find_the_published_release "$@"
  step "the forge serves it as published.git, with its tag" \
    vm "sudo bash forge.sh published $(recall published-tag) $(recall published-commit)"
  step "the home of the other parts stopped, with its timers" stop_the_home
  step "an empty checkout and state directory for the published release" \
    vm "sudo install -d -o cave -g cave -m 755 ${DIR} && sudo install -d -o cave -g cave -m 750 ${DATA}"
  step "clone the published release, as the service user" \
    vm "sudo -u cave -H git clone --quiet git://127.0.0.1/published.git ${DIR}"
  check "the checkout is the published release" \
    equals "$(recall published-tag)" vm "sudo -u cave git -C ${DIR} describe --tags --exact-match"
  step "cave init, of the published release" in_published init --data "${DATA}"
  check "the published release made a login for every client of a home (work package 62, step 1)" \
    equals "cave zigbee2mqtt wmbusmeters healthcheck" password_file_logins
  step "pull the published release's images (tried again when the registry fails)" \
    retried vm "cd ${DIR} && sudo -u cave docker compose pull --quiet"
  step "cave up, of the published release" in_published up
  step "cave bootstrap, of the published release" in_published bootstrap
  step "publish the commit under test on top of it" publish_the_commit_under_test
  step "sudo ./cave update, from the published release to the commit under test" \
    vm "cd ${DIR} && set -o pipefail && sudo ./cave update 2>&1 | tee ~/${PART}-update.log"
  check "it says: Installed the commit under test (was the published release); healthy" \
    contains "^Installed $(recall from-release-tag) \\(was $(recall published-tag)\\); the stack is healthy\\." \
    vm "cat ~/${PART}-update.log"
  check "cave status names the commit under test's release" \
    contains "^Release: +$(recall from-release-tag)\$" in_published status
  check "cave status says the stack is healthy" contains '^Stack: +healthy$' in_published status
  # This home has no optional file: the update of a bare home is proved here, since the home of the
  # parts before has every one (options.sh).
  check "a home without lamps.yaml, updated: still no directory of generated automations (18.4)" \
    equals "absent null" lamps_state "${DATA}"
  check "a home without laundry.yaml, updated: still nothing of the laundry (17.4)" \
    equals "absent 0" laundry_state "${DATA}"
  step "copy container_rights.py" vm_put "${SERVER_TESTS}/container_rights.py" container_rights.py
  check "on the published release's state, the containers have the rights compose.yaml asks for, and were refused nothing" \
    exits 0 vm 'sudo python3 container_rights.py cave-mosquitto-1 cave-homeassistant-1'
  check "Home Assistant serves the cards of the commit under test, at the listed addresses" \
    wait_until 180 5 the_cards_are_served "${DIR}"
  check "the password file still holds every client's login, and no other" \
    equals "cave zigbee2mqtt wmbusmeters healthcheck" password_file_logins
  check "after the update the broker has Home Assistant and the health check, each under its own login" \
    wait_until 180 5 logins_of_the_running_containers_are "cave healthcheck"
  check "the access control list is in force: Home Assistant's topic is not the health check's" \
    the_list_is_in_force
  check "the checkout is clean and has no file of root's" \
    equals "" vm "sudo -u cave git -C ${DIR} status --porcelain; sudo find ${DIR} -user root"
}
