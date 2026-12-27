#!/usr/bin/env bash
# The oldest release from which a server can update directly to the current code. The part
# "from-older-release" never updates from an older one (published.sh).
#
# Move it up only in a pull request that says why a release before the new value cannot be jumped
# over. Otherwise it stays, so that a change a server on this release cannot install turns the
# weekly run red.
#
# v2026.12.21.4 is the first release with one broker login per client (work package 62, step 1).
# The current compose.yaml requires three passwords that an older release's `.env` lacks and its
# `init` does not make, so its `update` refuses (docs/operations.md, "The broker's logins").

# shellcheck disable=SC2034 # read by published.sh and the part
OLDEST_DIRECT_RELEASE=v2026.12.21.4
