#!/usr/bin/env bash
# shellcheck disable=SC1091,SC2016 # lib.sh is found at run time; commands for the machine are in single quotes, to expand there
# Part "from-release": an update from the newest release published on GitHub to the commit under
# test (work package 62). The other parts build every release from the commit under test, so they
# cannot show an update from a release that lacks what it brings; this part installs the code an
# owner's server really runs, and updates it as `sudo ./cave update` does.
#
# The steps are in published.sh, which the part "from-older-release" runs for an older release.
# The release here is the newest of the repository's releases on GitHub (not a draft, not a
# pre-release) that is an ancestor of the commit under test and not that commit itself; its
# objects are in the bundle the part provision gave the forge (releases.sh bundles the whole
# history). The forge serves it as a repository of its own, published.git, whose main is that
# release with its tag; the commit under test is then published on top of it, tagged by the
# release job's planner, as the next release would be.
#
# It runs on the machine that the updates and restores leave: the home's stack is stopped and its
# timers with it, and the published release is installed beside it, in /opt/cave-published with the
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
. "$(dirname "$0")/cards.sh"
. "$(dirname "$0")/published.sh"
part from-release

update_from_the_published_release
