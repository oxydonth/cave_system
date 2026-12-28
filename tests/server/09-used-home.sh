#!/usr/bin/env bash
# shellcheck disable=SC1091,SC2016 # lib.sh is found at run time; commands for the machine are in single quotes, to expand there
# Part "used-home": the home that the parts update-button and repair start from. They run on a
# machine of their own, beside the one with the updates and restores (server-rehearsal.yml), and a
# server whose owner presses Install is no fresh installation. So this part makes what they stood on
# while one machine ran every part, by the commands that make it on a server, and says so step by
# step:
#
# 1. A home with every optional file, and a newer release installed on it by the nightly update:
#    release 2, with a broker image of its own. Releases 5 to 10 are made from it.
# 2. The state moved to another directory by a restore: CAVE_DATA is not the default, the path unit
#    of the Install button watches a directory that the provisioning took from .env, and the record
#    of the updates before is empty, since no backup holds it. Then the optional files are taken out
#    again, as at the end of the part restore: what they leave behind stays.
# 3. Release 3 published and never tried, and release 4 failed: stopped in its switch, rolled back.
#
# What the updates and restores themselves promise, for the optional files as well, is checked by the
# parts of that name; here is checked that the state is the one described.

. "$(dirname "$0")/lib.sh"
. "$(dirname "$0")/options.sh"
part used-home

NEW=/var/lib/cave-restored

# The nightly update, stopped as a shutdown would stop it once its switch has begun; done when its
# way back and the recovery after it have ended.
stop_the_nightly_update_in_its_switch() {
  vm "sudo systemctl start --no-block cave-update.service &&
      sudo bash when.sh switching ${NEW} && sudo systemctl stop cave-update.service"
}

check "no alert came before this part: the installation sent none" equals 0 alert_count
step "copy when.sh" vm_put "${SERVER_TESTS}/when.sh" when.sh

# --- 1. Every optional file, and release 2 installed at night
step "every optional file put in place and applied (cave apply)" put_the_options
step "publish release 2" publish 2
step "the nightly update installs release 2" run_the_nightly_update
check "release 2 is checked out" equals "$(recall tag2)" checkout
check "and healthy" exits 0 cave status

# --- 2. The state on another directory
# The watch's timer waits meanwhile, as in the part restore: until the provisioning has run again,
# the path unit names the old directory, and a run of the watch would alert that.
step "sudo ./cave backup, by hand" sudo_cave backup
step "the watch's timer is stopped while the host's files differ" \
  vm 'sudo systemctl stop cave-watch.timer'
step "sudo ./cave restore the archive --data ${NEW}" \
  sudo_cave restore "/var/backups/cave/$(newest_archive)" --data "${NEW}"
step "the provisioning runs again, as the restore says" vm 'sudo /opt/cave/scripts/provision-host.sh'
step "the watch's timer runs again" vm 'sudo systemctl start cave-watch.timer'
step "the parts after this one run on ${NEW}" remember data "${NEW}"
step "the optional files taken out again, on the new directory (cave apply)" take_out_the_options
check "no applied copy but the heating's is left" \
  equals "heating.yaml" vm "sudo ls ${NEW}/homeassistant/cave/.applied | xargs"
check "Home Assistant runs from it" \
  contains "^${NEW}/homeassistant /config\$" \
  vm "sudo docker inspect --format '{{range .Mounts}}{{println .Source .Destination}}{{end}}' cave-homeassistant-1"
check "cave status: the installed units and scripts are the checkout's" \
  contains "^Host files: +the installed units and scripts are the checkout's \\([0-9]+ compared\\)\$" cave status

# --- 3. Release 3 never tried, release 4 failed
step "publish release 3" publish 3
step "publish release 4" publish 4
step "the nightly update to release 4, stopped once its switch has begun" \
  stop_the_nightly_update_in_its_switch
check "release 2 is checked out again" equals "$(recall tag2)" checkout
check "cave status: release 4 failed and is skipped" contains "^Failed: +$(recall tag4) on " cave status
check "and release 3 did not" lacks "^Failed: .*$(recall tag3) " cave status
check "cave status exits 0" exits 0 cave status
check "one alert in this part: update rolled back" \
  equals "cave-server: update rolled back (token: true)" alert_titles_after 0
