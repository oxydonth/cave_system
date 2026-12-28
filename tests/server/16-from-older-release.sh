#!/usr/bin/env bash
# shellcheck disable=SC1091 # lib.sh is found at run time
# Part "from-older-release": the part "from-release" again, from a release about 30 days old: the
# newest published one at least that old, but never one before the oldest release that can update
# directly (ops/update-steps.txt), and that one while it is younger. A server that was off for
# weeks jumps over hundreds of releases in one update, which an update from the newest release
# before the commit under test cannot show.
#
# It runs only in the weekly run and in a run on demand with `older` (REHEARSAL_OLDER, lib.sh);
# any other run records it as skipped. It runs last, after "from-release", whose stack, checkout
# and state it removes first; the steps and checks are those of published.sh.

. "$(dirname "$0")/lib.sh"
. "$(dirname "$0")/cards.sh"
. "$(dirname "$0")/published.sh"
part from-older-release

step "what the part from-release left of its release is removed" remove_the_published_install
update_from_the_published_release 30 "${OLDEST_DIRECT_RELEASE}"
