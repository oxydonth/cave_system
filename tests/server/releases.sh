#!/usr/bin/env bash
# The releases the rehearsal updates between, made on the runner from the checkout under test and
# written as a Git bundle for the machine's stand-in for GitHub (forge.sh). Each is a commit on
# top of the one before, as releases on main are:
#
#   r1  the commit under test, as it is
#   r1n r1 and a document: a release that changes nothing a service runs, which the update
#       installs without stopping anything (work package 47)
#   r1h r1n and a comment line in homeassistant/configuration.yaml: a release that changes only
#       what Home Assistant runs, so that the update restarts Home Assistant alone and the broker
#       keeps running
#   r2  r1h with an older tag of the broker's image: a harmless change that makes the update pull
#       a second image and leaves the first behind for the image clean-up; and a dashboard
#       generator whose dashboard begins with one more comment line, "# Rehearsal release 2.",
#       so that the update can be seen to make the dashboard with the release it installs. The
#       releases after it keep that generator. It changes what every service runs: the whole
#       stack restarts
#   r3  r2 with yet another broker tag and a broker whose health check cannot log in: a release
#       that does not become healthy, so the update rolls back and removes its image. Its check
#       runs every 2 seconds instead of 30 once the start period is over, so that Docker gives
#       up on the broker after about 25 seconds instead of about 2 minutes: the update fails in
#       the same way, at the same point, only sooner
#   r4  r2's Compose file again, plus a file that only this release has and a comment line of its
#       own in homeassistant/configuration.yaml: a healthy release that restarts Home Assistant
#       alone, for the switch that the power cut interrupts, and the one that used-home stops,
#       whose way back has to remove that file. Its cave has a module that cli.py imports and Git
#       writes after cli.py: cut off between the two, a checkout leaves a cave that cannot start
#   r5  r2's Compose file, configuration.yaml and cave, and a file of its own instead of r4's: the
#       healthy release that the Install button in Home Assistant installs (part update-button),
#       which changes nothing a service runs, so Home Assistant keeps running
#   r6  r5 with r3's broker: a release that does not become healthy, installed from Home
#       Assistant and rolled back
#   r7  r5's Compose file, a file of its own and a comment line in configuration.yaml: installed
#       from Home Assistant, restarting Home Assistant alone, and stopped in its switch
#   r8  r5 with a file of its own and a cave_heating that does not start while the file
#       rehearsal-fault is in Home Assistant's directory: a release that is healthy when it is
#       installed and stops working later (part repair)
#   r9  r8 and a file of its own: the same fault again
#   r9b r9 with r3's broker: a release that does not become healthy either, so that it repairs
#       nothing and is rolled back
#   r10 r5's cave_heating and a file of its own: the release that repairs it
#
# Usage: releases.sh BUNDLE. Prints the commits. Each edit is checked to have changed exactly what
# it means to, so that a Compose file that has moved on fails here and not in the machine.

set -euo pipefail

bundle=$1
repository=$(git rev-parse --show-toplevel)
work=$(mktemp -d)
trap 'git -C "${repository}" worktree remove --force "${work}" > /dev/null 2>&1 || true' EXIT

git -C "${repository}" worktree add --quiet --detach "${work}" HEAD
cd "${work}"
# commit NAME MESSAGE: commit what changed as release NAME (refs/rehearsal/NAME).
commit() {
  git -c user.name="cave rehearsal" -c user.email="rehearsal@invalid" commit --quiet -am "$2"
  git update-ref "refs/rehearsal/$1" HEAD
}
# The number of lines of compose.yaml an edit changed.
changed_lines() {
  git diff --numstat -- compose.yaml | awk '{ print $1 }'
}
# comment_home_assistant TEXT: one comment line more at the end of Home Assistant's
# configuration.yaml, which it reads and ignores: a change to what Home Assistant runs, and to
# nothing that another service runs.
comment_home_assistant() {
  echo "# $1" >> homeassistant/configuration.yaml
  [ "$(git diff --numstat -- homeassistant/configuration.yaml | awk '{ print $1 "+" $2 }')" = 1+0 ]
}
# break_the_broker FROM TO: the broker's image tag FROM becomes TO, its health check logs in with a
# wrong password and, after its start period, runs every 2 seconds (r3 and r6).
break_the_broker() {
  sed -i "s|image: eclipse-mosquitto:$1\$|image: eclipse-mosquitto:$2|" compose.yaml
  # shellcheck disable=SC2016 # the line of compose.yaml, literally
  sed -i 's|^      CAVE_MQTT_HEALTH_PASSWORD: \${CAVE_MQTT_HEALTH_PASSWORD:?run ./cave init first}$|      CAVE_MQTT_HEALTH_PASSWORD: not-the-password|' compose.yaml
  sed -i '/^  mosquitto:$/,/^  [a-z]/ s|^      interval: 30s$|      interval: 2s|' compose.yaml
  [ "$(changed_lines)" = 3 ]
}

git update-ref refs/rehearsal/r1 HEAD
mkdir -p docs
echo "A document that only release 1n of the rehearsal has." > docs/rehearsal-release-1n.md
git add docs/rehearsal-release-1n.md
commit r1n "Rehearsal release 1n: a document, which no service runs"

comment_home_assistant "Rehearsal release 1h: a line that Home Assistant reads and ignores."
commit r1h "Rehearsal release 1h: a comment in Home Assistant's configuration"

# The broker's tag, pinned with its digest (work package 53); the older tags below are named by
# tag alone, as a release may do.
current=$(sed -nE 's|^ *image: eclipse-mosquitto:([0-9.]+)(@sha256:[0-9a-f]{64})?$|\1|p' compose.yaml)
older=()
for tag in 2.0.22 2.0.21 2.0.20; do
  [ "${tag}" = "${current}" ] || older+=("${tag}")
done
if [ -z "${current}" ] || [ "${#older[@]}" -lt 2 ]; then
  echo "compose.yaml names no eclipse-mosquitto:<version> image that this script knows" >&2
  exit 1
fi

sed -i -E "s#image: eclipse-mosquitto:${current}(@sha256:[0-9a-f]{64})?\$#image: eclipse-mosquitto:${older[0]}#" compose.yaml
[ "$(changed_lines)" = 1 ]
sed -i 's|^HEADER = ($|&\n    "# Rehearsal release 2.\\n"|' tools/render_dashboard.py
[ "$(git diff --numstat -- tools/render_dashboard.py | awk '{ print $1 "+" $2 }')" = 1+0 ]
commit r2 "Rehearsal release 2: the broker's image ${older[0]} and a dashboard of its own"

break_the_broker "${older[0]}" "${older[1]}"
commit r3 "Rehearsal release 3: the broker's health check cannot log in"

git checkout --quiet refs/rehearsal/r2 -- compose.yaml
echo "A file that only release 4 of the rehearsal has." > rehearsal-release-4.txt
module=ops/cave_ops/rehearsal_release_4.py
echo '"""A module that only release 4 of the rehearsal has."""' > "${module}"
sed -i 's|^from \. import commands as commands_package$|&\nfrom . import rehearsal_release_4 as rehearsal_release_4|' ops/cave_ops/cli.py
[ "$(git diff --numstat -- ops/cave_ops/cli.py | awk '{ print $1 "+" $2 }')" = 1+0 ]
git add rehearsal-release-4.txt "${module}"
comment_home_assistant "Rehearsal release 4: a line of its own."
commit r4 "Rehearsal release 4: release 2, a file of its own and a comment for Home Assistant"

git rm --quiet rehearsal-release-4.txt "${module}"
git checkout --quiet refs/rehearsal/r2 -- homeassistant/configuration.yaml ops/cave_ops/cli.py
echo "A file that only release 5 of the rehearsal has." > rehearsal-release-5.txt
git add rehearsal-release-5.txt
commit r5 "Rehearsal release 5: release 2 and a file of its own, for the Install button"
# Nothing that a service runs differs from release 2's.
git diff --quiet refs/rehearsal/r2 refs/rehearsal/r5 -- \
  compose.yaml homeassistant custom_components tools mosquitto wmbusmeters ops cave

break_the_broker "${older[0]}" "${older[1]}"
commit r6 "Rehearsal release 6: release 5 with release 3's broker, which cannot log in"

git checkout --quiet refs/rehearsal/r5 -- compose.yaml
echo "A file that only release 7 of the rehearsal has." > rehearsal-release-7.txt
git add rehearsal-release-7.txt
comment_home_assistant "Rehearsal release 7: a line of its own."
commit r7 "Rehearsal release 7: release 5, a file of its own and a comment for Home Assistant"

git checkout --quiet refs/rehearsal/r5 -- homeassistant/configuration.yaml
git rm --quiet rehearsal-release-7.txt
echo "A file that only release 8 of the rehearsal has." > rehearsal-release-8.txt
git add rehearsal-release-8.txt
heating=custom_components/cave_heating/__init__.py
sed -i '/^async def async_setup_entry(/,/^    """/ s|^    """.*$|&\
    from pathlib import Path\
\
    fault = Path(hass.config.path("rehearsal-fault"))\
    if await hass.async_add_executor_job(fault.exists):\
        raise RuntimeError("the fault of rehearsal release 8")|' "${heating}"
[ "$(git diff --numstat -- "${heating}" | awk '{ print $1 "+" $2 }')" = 5+0 ]
python3 -c 'import ast, sys; ast.parse(open(sys.argv[1]).read())' "${heating}"
commit r8 "Rehearsal release 8: a heating that does not start while a file is there"

git mv rehearsal-release-8.txt rehearsal-release-9.txt
commit r9 "Rehearsal release 9: release 8 under another name, with its fault"

break_the_broker "${older[0]}" "${older[1]}"
commit r9b "Rehearsal release 9b: release 9 with release 3's broker, which cannot log in"

git checkout --quiet refs/rehearsal/r5 -- compose.yaml custom_components/cave_heating
git mv rehearsal-release-9.txt rehearsal-release-10.txt
commit r10 "Rehearsal release 10: release 5's heating again, which has no such fault"
# Nothing that a service runs differs from release 5's.
git diff --quiet refs/rehearsal/r5 refs/rehearsal/r10 -- \
  compose.yaml homeassistant custom_components tools mosquitto wmbusmeters

git bundle create --quiet "${bundle}" refs/rehearsal/r1 refs/rehearsal/r1n refs/rehearsal/r1h \
  refs/rehearsal/r2 refs/rehearsal/r3 refs/rehearsal/r4 refs/rehearsal/r5 refs/rehearsal/r6 \
  refs/rehearsal/r7 refs/rehearsal/r8 refs/rehearsal/r9 refs/rehearsal/r9b refs/rehearsal/r10
git log --oneline --no-decorate -13
