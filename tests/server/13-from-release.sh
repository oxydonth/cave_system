#!/usr/bin/env bash
# shellcheck disable=SC1091,SC2016 # lib.sh is found at run time; commands for the machine are in single quotes, to expand there
# Part "from-release": an update from the newest release published on GitHub to the commit under
# test (work package 62). The other parts build every release from the commit under test, so they
# cannot show an update from a release that lacks what it brings; this part installs the code an
# owner's server really runs, and updates it as `sudo ./cave update` does.
#
# The release is the newest of the repository's releases on GitHub (not a draft, not a
# pre-release) that is an ancestor of the commit under test and not that commit itself; its
# objects are in the bundle the part provision gave the forge (releases.sh bundles the whole
# history). The forge serves it as a repository of its own, published.git, whose main is that
# release with its tag; the commit under test is then published on top of it, tagged by the
# release job's planner, as the next release would be.
#
# It runs last, on the machine the other parts leave: the home's stack is stopped and its timers
# with it, and the published release is installed beside it, in /opt/cave-published with the
# state in /var/lib/cave-published (install.md, steps 5 to 8: init, the pull, up, bootstrap),
# where the timers' units, which name /opt/cave, never reach it. The home of the other parts
# stays as it is, stopped.
#
# What it shows: the published release already makes every client's login (step 1 of work
# package 62), the update installs the commit under test and ends healthy, the broker logs each
# client under its own login after it, and the access control list is in force. Nothing here prints
# a password: the checks read them inside the machine, in a root shell that sudo logs only as
# `bash -s`.

. "$(dirname "$0")/lib.sh"
part from-release

DIR=/opt/cave-published
DATA=/var/lib/cave-published

# in_published ARGS: `cd /opt/cave-published && sudo -u cave ./cave ARGS`.
in_published() {
  vm "cd ${DIR} && sudo -u cave ./cave $*"
}

# The newest published release that is an ancestor of the commit under test and not the commit
# itself, with its commit; remembered as published-tag and published-commit.
find_the_published_release() {
  local head tags tag commit
  head=$(git -C "${REPOSITORY}" rev-parse HEAD) || return 1
  tags=$(gh release list --repo "${GITHUB_REPOSITORY:?}" --exclude-drafts --exclude-pre-releases \
    --limit 30 --json tagName --jq '.[].tagName') || return 1
  for tag in ${tags}; do
    if ! commit=$(git -C "${REPOSITORY}" rev-parse --verify --quiet "refs/tags/${tag}^{commit}"); then
      git -C "${REPOSITORY}" fetch --quiet origin "refs/tags/${tag}:refs/tags/${tag}" || continue
      commit=$(git -C "${REPOSITORY}" rev-parse --verify --quiet "refs/tags/${tag}^{commit}") || continue
    fi
    [ "${commit}" != "${head}" ] || continue
    git -C "${REPOSITORY}" merge-base --is-ancestor "${commit}" "${head}" || continue
    echo "the newest published release before the commit under test: ${tag} (${commit})"
    remember published-tag "${tag}"
    remember published-commit "${commit}"
    return 0
  done
  echo "no published release is an ancestor of ${head}: ${tags:-none listed}"
  return 1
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

# Home Assistant serves each of the release's cards at the address the resource list of its
# configuration.yaml names, with exactly the checkout's bytes (work package 70): the first update
# of a home, run by the release before it, has the list and the mount before Home Assistant reads it.
the_cards_are_served() {
  vm "cd ${DIR} && for file in homeassistant/www/*.js; do
        url=/local/cave/\${file##*/}?v=\$(sha256sum \$file | cut -c1-12)
        grep -qF \"url: \$url\" homeassistant/configuration.yaml || exit 1
        curl -sf http://127.0.0.1:8123\$url | cmp - \$file || exit 1
        echo served \$url
      done"
}

publish_the_commit_under_test() {
  local tag
  tag=$(vm 'sudo bash forge.sh publish r1 published.git') || return 1
  echo "the commit under test is ${tag} in published.git"
  remember from-release-tag "${tag}"
}

step "the newest published release before the commit under test (GitHub's releases)" \
  find_the_published_release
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
  vm "cd ${DIR} && set -o pipefail && sudo ./cave update 2>&1 | tee ~/from-release-update.log"
check "it says: Installed the commit under test (was the published release); healthy" \
  contains "^Installed $(recall from-release-tag) \\(was $(recall published-tag)\\); the stack is healthy\\." \
  vm 'cat ~/from-release-update.log'
check "cave status names the commit under test's release" \
  contains "^Release: +$(recall from-release-tag)\$" in_published status
check "cave status says the stack is healthy" contains '^Stack: +healthy$' in_published status
check "Home Assistant serves the cards of the commit under test, at the listed addresses" \
  wait_until 180 5 the_cards_are_served
check "the password file still holds every client's login, and no other" \
  equals "cave zigbee2mqtt wmbusmeters healthcheck" password_file_logins
check "after the update the broker has Home Assistant and the health check, each under its own login" \
  wait_until 180 5 logins_of_the_running_containers_are "cave healthcheck"
check "the access control list is in force: Home Assistant's topic is not the health check's" \
  the_list_is_in_force
check "the checkout is clean and has no file of root's" \
  equals "" vm "sudo -u cave git -C ${DIR} status --porcelain; sudo find ${DIR} -user root"
