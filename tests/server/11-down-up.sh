#!/usr/bin/env bash
# shellcheck disable=SC1091,SC2016 # lib.sh is found at run time; commands for the machine are in single quotes, to expand there
# Part "down-up": the stack stopped on purpose and started again (docs/operations.md, "Stopped on
# purpose"), and who `cave status` names as the lock's holder, which rests on when Linux says a
# process started (/proc; docs/operations.md, "Which user").

. "$(dirname "$0")/lib.sh"
part down-up

DATA=$(state_dir)

# hold_the_lock SINCE: hold the lock as the service user under a name written at SINCE
# (hold-lock.sh), and print what cave status says about it meanwhile. It looks once the holder has
# said that it has the lock, and the holder keeps it until the look is over.
hold_the_lock() {
  vm_put "${SERVER_TESTS}/hold-lock.sh" /tmp/hold-lock.sh &&
    vm "release=/tmp/rehearsal-lock-release
        sudo rm -f \$release \$release.held
        sudo -u cave bash /tmp/hold-lock.sh '$1' ${DATA}/.cave/lock 120 update \$release &
        for _ in \$(seq 300); do test -e \$release.held && break; sleep 0.1; done
        if test -e \$release.held; then
          cd /opt/cave && sudo -u cave ./cave status | grep '^Running now'; status=\$?
        else
          echo 'the lock was not held after 30 s'; status=1
        fi
        touch \$release; wait; exit \$status"
}

alerts_before=$(alert_count)
step "cave down" cave down
check "nothing runs" equals "" vm "sudo docker ps --quiet"
check "cave status says the stack was stopped on purpose" \
  contains '^NOT STARTED: .*so the stack was not started: on purpose' cave status
check "cave status exits 1 (the stack does not run)" exits 1 cave status
check "the watch, run by its unit, has nothing to report" \
  contains '^The stack is stopped on purpose: nothing to report\.$' \
  run_the_watch
step "cave up" cave up
check "the record of the stop is gone" vm "sudo test ! -e ${DATA}/.cave/stopped.json"
check "cave status exits 0" exits 0 cave status
check "a stop on purpose sent no alert" equals "${alerts_before}" alert_count

check "a lock holder whose process started after its name was written is not named (/proc)" \
  equals "Running now:  another cave command" hold_the_lock "2000-01-01 00:00:00"
check "a lock holder whose process started before its name was written is named" \
  contains '^Running now: +`cave update` \(pid [0-9]+, since [0-9-]+ [0-9:]+\)$' hold_the_lock now
check "the service user can apply once the holder has ended" exits 0 cave apply

# Every alert of the rehearsal so far, in order: those of update, restore and backup, from the parts
# update-broken, restore, power-cut and update-button: a reworded or an added alert of those
# commands fails this check. The part watch, on a machine of its own, checks its own two; the next
# part here, offsite, that nothing came in between (the count remembered below).
check "every alert of the rehearsal so far, in order" \
  equals "$(printf '%s\n' \
    "cave-server: update rolled back (token: true)" \
    "cave-server: restore stopped half-way (token: true)" \
    "cave-server: no backup: a restore is unfinished (token: true)" \
    "cave-server: no backup: a restore is unfinished (token: true)" \
    "cave-server: healthy again (token: true)" \
    "cave-server: restored stack not healthy (token: true)" \
    "cave-server: healthy again (token: true)" \
    "cave-server: update rolled back (token: true)" \
    "cave-server: update rolled back (token: true)" \
    "cave-server: update rolled back (token: true)")" \
  alert_titles_after 0
remember alerts-after-down-up "$(alert_count)"
# After the installs, the rollbacks and the restores: images named by their tag beside those pinned
# by digest, and the whole journal of the parts so far. The part watch looks at both on its own
# machine, which has only what the installation left.
check "docker image ls --digests prints one line per repository and tag, digest last (6.8)" \
  image_listing_as_documented
check "the alert URL's token is in no journal" equals 0 token_in_the_journal
