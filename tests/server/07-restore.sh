#!/usr/bin/env bash
# shellcheck disable=SC1091,SC2016 # lib.sh is found at run time; commands for the machine are in single quotes, to expand there
# Part "restore": docs/operations.md, "Restoring a backup" and "A restore that cannot finish".
#
# 1. A backup by hand, then changes after it (a file in the state, a line in .env), then a restore
#    of the backup onto the same state directory: the changes are gone, the .env from before is
#    kept, and every other file keeps its owner and mode (hardware-acceptance 6.2).
# 2. A restore that stops half-way: an entry of the state that cannot be moved (made immutable,
#    which a rename cannot pass) stops it while it moves the state into place. Update, backup and
#    apply refuse; `restore --undo` puts the state from before back (a file written before the
#    restore is there again) and starts the stack.
# 3. A restore killed after it has put the state and .env in place, before it starts the stack;
#    then `restore --undo`, which puts the .env from before back: it must be the service user's.
#    Then a restore that ends with the stack not healthy (it looks once, right after the start): its
#    marker stays, `cave status` offers the undo, and `restore --undo` puts the state from before back.
# 4. A restore onto a new state directory (--data): .env then names it, and the stack runs from it.
#    The rest of the rehearsal runs on that directory.

. "$(dirname "$0")/lib.sh"
. "$(dirname "$0")/cards.sh"
. "$(dirname "$0")/options.sh"
part restore

NEW=/var/lib/cave-restored
AFTER_THE_BACKUP=/var/lib/cave/homeassistant/written-after-the-backup
BEFORE_THE_RESTORE=/var/lib/cave/homeassistant/written-before-the-half-way-restore
# Files that Home Assistant writes, rotates or removes while it runs, and the commands' records
# in .cave, which no backup holds: a list of owners taken at another moment may lack them.
TRANSIENT='home-assistant\.log(\.[0-9]+)?$|\.db-(shm|wal|journal)$|^\.cave/(watch|stopped|dashboard)\.json$'

# The owners and modes of a state directory, relative paths, without the commands' own records
# (hardware-acceptance 6.2): .cave/ops, and .cave/update, which Home Assistant and the update
# exchange files in, which no backup holds and which Docker makes root's when the stack starts on
# a directory without it (docs/operations.md, "The Install button in Home Assistant"). Into a
# file in the machine.
owners() {
  vm "sudo find $1 \( -path '*/.cave/ops' -o -path '*/.cave/update' \) -prune -o -printf '%u:%g %m %P\n' | sort -k3 > $2 && wc -l < $2"
}

# owner_changes BEFORE AFTER: the paths in both lists whose owner or mode differ.
owner_changes() {
  vm "set -o pipefail; join -1 3 -2 3 -o 1.1,1.2,2.1,2.2,0 $1 $2 | awk '\$1 != \$3 || \$2 != \$4'"
}

# unpaired BEFORE AFTER: the paths of BEFORE that AFTER lacks, but Home Assistant's own transient
# files; and how many were paired. So that a path missing afterwards cannot hide from
# owner_changes, which compares only the paths in both.
unpaired() {
  vm "set -o pipefail
      echo \"paired: \$(join -1 3 -2 3 $1 $2 | wc -l) of \$(wc -l < $1)\" >&2
      join -v 1 -1 3 -2 3 -o 0 $1 $2 | { grep -vE '${TRANSIENT}' || true; } | xargs"
}

newest_archive() {
  vm 'sudo ls /var/backups/cave' | grep -E '^cave-backup-[0-9]{8}T[0-9]{6}Z\.tar\.gz$' | tail -n 1
}

backup_by_hand() {
  sudo_cave backup || return 1
  remember archive-2 "$(newest_archive)"
  echo "the archive: $(recall archive-2)"
}

# change_after_the_backup FILE LINE: a file in the state (root's, as Home Assistant's are) and a
# line at the end of .env (by the service user, who owns it).
change_after_the_backup() {
  vm "sudo touch $1 && echo '$2' | sudo -u cave tee -a /opt/cave/.env > /dev/null"
}

env_has() {
  vm "sudo -u cave grep -cxF '$1' /opt/cave/.env || true"
}

log() {
  vm "cat $1"
}

config_entries() {
  vm 'sudo sha256sum /var/lib/cave/homeassistant/.storage/core.config_entries'
}

# Start a restore as root in its own unit, as the owner's `sudo ./cave restore` would run, and
# kill it the moment it has put the state and .env in place and is about to start the stack.
restore_and_kill_before_the_start() {
  vm "sudo systemd-run --quiet --collect --unit=rehearsal-restore --working-directory=/opt/cave \
        /opt/cave/cave restore /var/backups/cave/$(recall archive-2) &&
      sudo bash when.sh start-owed /var/lib/cave > /dev/null &&
      sudo systemctl kill --signal=KILL rehearsal-restore && echo killed"
}

alerts_before=$(alert_count)
step "copy the helper that reports how far a restore got" vm_put "${SERVER_TESTS}/when.sh" when.sh

# --- 1. onto the same state directory
step "sudo ./cave backup, by hand" backup_by_hand
step "record a later meter reading, which the restore has to take away" record_a_later_reading
step "change the state and .env after the backup" \
  change_after_the_backup "${AFTER_THE_BACKUP}" "# written after the backup"
step "the owners and modes before (hardware-acceptance 6.2)" owners /var/lib/cave owners-before
step "sudo ./cave restore the archive" \
  vm "set -o pipefail; cd /opt/cave && sudo ./cave restore /var/backups/cave/$(recall archive-2) 2>&1 | tee ~/restore-1.log"
check "it restored into /var/lib/cave, because .env names it, and the stack is healthy" \
  contains "^Restored $(recall archive-2) \(taken .* with $(recall tag2)\) into /var/lib/cave\. .*The stack is healthy\.\$" \
  log restore-1.log
check "Home Assistant serves the release's cards again after the restore, at the listed addresses" \
  wait_until 180 5 the_cards_are_served /opt/cave
check "it chose the state directory from CAVE_DATA in .env and said so" \
  contains '^Restoring into /var/lib/cave \(CAVE_DATA in /opt/cave/\.env\)\.$' log restore-1.log
check "the file written after the backup is gone" vm "sudo test ! -e ${AFTER_THE_BACKUP}"
check "the line written into .env after the backup is gone" \
  equals 0 env_has "# written after the backup"
check "the .env from before is kept, with that line, the service user's, mode 600" \
  contains '^cave 600 /opt/cave/\.env\.before-restore-[0-9]{8}T[0-9]{6}Z 1$' \
  vm "for f in /opt/cave/.env.before-restore-*; do echo \$(stat -c '%U %a %n' \$f) \$(sudo -u cave grep -cxF '# written after the backup' \$f); done"
step "the owners and modes after" owners /var/lib/cave owners-after
check "no file or directory changed its owner or mode" equals "" owner_changes owners-before owners-after
# The switch for arrival opening, which options.sh turned on, is in no backup (13.4).
check "every path but the arrival switch's file and the one written after the backup is still there" \
  equals "homeassistant/.storage/cave_garage.arrival_opening homeassistant/written-after-the-backup" \
  unpaired owners-before owners-after
check "after the restore, every optional file is applied and loaded, and every store is what it was" \
  the_options_hold --restored
check "the state from before is kept in a before-restore directory" \
  contains '^before-restore-[0-9]{8}T[0-9]{6}Z$' vm 'sudo ls /var/lib/cave/.cave/ops'
check ".env is the service user's, mode 600" equals "cave 600" vm "stat -c '%U %a' /opt/cave/.env"
check ".cave and its lock are the service user's" \
  equals "cave cave" vm "sudo stat -c '%U' /var/lib/cave/.cave /var/lib/cave/.cave/lock | xargs"
check "nothing in /opt/cave is root's after the restore (6.4)" equals "" vm 'sudo find /opt/cave -user root'
check "the mount points packages and custom_components/cave_heating are not root's (6.4)" \
  equals "cave cave" vm "sudo stat -c '%U' /var/lib/cave/homeassistant/packages /var/lib/cave/homeassistant/custom_components/cave_heating | xargs"
check "the service user can apply after the restore" exits 0 cave apply
check "cave status exits 0" exits 0 cave status
check "a restore that worked sends no alert" equals "${alerts_before}" alert_count

# --- 2. a restore that stops half-way, and --undo
step "write a file into the state before the next restore" vm "sudo touch ${BEFORE_THE_RESTORE}"
step "record a later meter reading again, which the undo has to bring back" record_a_later_reading
entries_before=$(config_entries)
step "the owners and modes before the half-way restore" owners /var/lib/cave owners-before-half-way
step "make the state's zigbee2mqtt entry immutable, so that it cannot be moved" \
  vm 'sudo chattr +i /var/lib/cave/zigbee2mqtt && sudo lsattr -d /var/lib/cave/zigbee2mqtt'
step "sudo ./cave restore the archive again (it is meant to stop half-way)" \
  vm "cd /opt/cave && sudo ./cave restore /var/backups/cave/$(recall archive-2) > ~/restore-2.log 2>&1; echo \"exit status \$?\" >> ~/restore-2.log; cat ~/restore-2.log"
check "the restore exits 1" contains '^exit status 1$' log restore-2.log
check "it says it stopped half-way" \
  contains '^cave: the restore stopped half-way while moving the state into place: .*Operation not permitted' \
  log restore-2.log
check "it alerted: restore stopped half-way" \
  equals "cave-server: restore stopped half-way (token: true)" alert_titles_after "${alerts_before}"
check "cave status names the interrupted restore" \
  contains '^INTERRUPTED: +a restore of /var/backups/cave/cave-backup-.* was interrupted' cave status
check "cave status exits 1" exits 1 cave status
check "update refuses: Not updating, a restore was interrupted" \
  contains '^Not updating: a restore of .* was interrupted' sudo_cave update
check "update exits 1" exits 1 sudo_cave update
check "apply refuses: Not applied" contains '^Not applied: a restore of .* stopped half-way' cave apply
check "apply exits 1" exits 1 cave apply
check "a backup refuses: no backup" \
  contains '^No backup was made: a restore of .* was interrupted' sudo_cave backup
check "backup exits 1" exits 1 sudo_cave backup
check "the alerts so far: restore stopped half-way, and no backup for each refused backup" \
  equals "$(printf '%s\n' "cave-server: restore stopped half-way (token: true)" \
    "cave-server: no backup: a restore is unfinished (token: true)" \
    "cave-server: no backup: a restore is unfinished (token: true)")" \
  alert_titles_after "${alerts_before}"
step "the cause is removed" vm 'sudo chattr -i /var/lib/cave/zigbee2mqtt'
step "sudo ./cave restore --undo" \
  vm 'set -o pipefail; cd /opt/cave && sudo ./cave restore --undo 2>&1 | tee ~/undo.log'
check "the undo says the state from before is back and the stack is healthy" \
  contains '^The restore that stopped half-way was undone: /var/lib/cave holds the state from before\. The stack is healthy\.$' \
  log undo.log
check "the file written before the restore is there again" vm "sudo test -e ${BEFORE_THE_RESTORE}"
check "cave status exits 0 again" exits 0 cave status
check "after the undo, every optional file is applied and loaded, and the later reading is back" \
  options_hold_against options-later.json --restored
check "no restore marker is left" vm 'sudo test ! -e /var/lib/cave/.cave/ops/restore.json'
step "the owners and modes after the undo" owners /var/lib/cave owners-after-undo
check "every file has the owner and mode it had before the half-way restore" \
  equals "" owner_changes owners-before-half-way owners-after-undo
check "every path from before the half-way restore is there again" \
  equals "" unpaired owners-before-half-way owners-after-undo
check "Home Assistant's configuration entries are those from before" \
  equals "${entries_before}" config_entries
# The restore's alert was about the stack and went out while it was stopped, so it counts as the
# incident's alert: the watch's next run sends the all-clear. The run is started as its timer
# starts it, rather than waited for (up to five minutes); the part "watch" shows the timer's runs.
step "the watch's next run, started as its timer starts it" run_the_watch
check "the watch sends the all-clear" wait_until 30 2 alert_count_is "$((alerts_before + 4))"
check "the alerts of this part: restore stopped half-way, no backup twice, healthy again" \
  equals "$(printf '%s\n' "cave-server: restore stopped half-way (token: true)" \
    "cave-server: no backup: a restore is unfinished (token: true)" \
    "cave-server: no backup: a restore is unfinished (token: true)" \
    "cave-server: healthy again (token: true)")" \
  alert_titles_after "${alerts_before}"

# --- 3. a restore killed before it starts the stack, and --undo, which puts .env back
step "write a line into .env before the next restore" \
  vm "echo '# written before the restore that is killed' | sudo -u cave tee -a /opt/cave/.env > /dev/null"
step "a restore, killed once it has put the state and .env in place" restore_and_kill_before_the_start
check "the killed restore had replaced .env" \
  equals 0 env_has "# written before the restore that is killed"
check "cave status says the restore put the state in place but did not start the stack" \
  contains '^NOT STARTED: +the restore of .* put the state in place but did not start the stack' \
  cave status
check "cave status offers the undo next to the recovery" \
  contains '`sudo \./cave restore --undo` puts the state from before the restore back instead' cave status
step "sudo ./cave restore --undo" \
  vm 'set -o pipefail; cd /opt/cave && sudo ./cave restore --undo 2>&1 | tee ~/undo-2.log'
check "the undo puts the state from before back and the stack is healthy" \
  contains '^The restore of .* had put the state in place but did not start the stack; it was undone: /var/lib/cave holds the state from before\. The stack is healthy\.$' \
  log undo-2.log
check "the .env from before is back" equals 1 env_has "# written before the restore that is killed"
check "the .env put back is the service user's, mode 600" \
  equals "cave 600" vm "stat -c '%U %a' /opt/cave/.env"
check "the file written before the first undo is there again" vm "sudo test -e ${BEFORE_THE_RESTORE}"
check "cave status exits 0" exits 0 cave status
check "the service user can apply" exits 0 cave apply

alerts_before_unhealthy=$(alert_count)
# --timeout 0: one look right after the start, while Home Assistant's container is still starting.
# Any longer wait looks again five seconds later, when a fast machine is healthy already.
step "sudo ./cave restore the archive without waiting for healthy (it ends not healthy)" \
  vm "cd /opt/cave && sudo ./cave restore /var/backups/cave/$(recall archive-2) --timeout 0 > ~/restore-unhealthy.log 2>&1; echo \"exit status \$?\" >> ~/restore-unhealthy.log; cat ~/restore-unhealthy.log"
check "the restore exits 1" contains '^exit status 1$' log restore-unhealthy.log
check "it says the stack is not healthy and offers the undo" \
  contains '^Restored .* The stack is not healthy: .* `sudo \./cave restore --undo` puts the state from before the restore back' \
  log restore-unhealthy.log
check "its marker stays, as a restore that started the stack" \
  vm 'sudo grep -q "\"started\": true" /var/lib/cave/.cave/ops/restore.json'
check "cave status offers the undo" \
  contains '^RESTORED: +the restore of .* started the stack, which was not healthy when the restore ended' cave status
check "the file written before the restore is gone" vm "sudo test ! -e ${BEFORE_THE_RESTORE}"
step "sudo ./cave restore --undo" \
  vm 'set -o pipefail; cd /opt/cave && sudo ./cave restore --undo 2>&1 | tee ~/undo-3.log'
check "the undo puts the state from before back and the stack is healthy" \
  contains '^The restore of .* had put the state in place and started the stack, which was not healthy at its end; it was undone: /var/lib/cave holds the state from before\. The stack is healthy\.$' \
  log undo-3.log
check "the file written before the restore is there again" vm "sudo test -e ${BEFORE_THE_RESTORE}"
check "no restore marker is left" vm 'sudo test ! -e /var/lib/cave/.cave/ops/restore.json'
check "cave status exits 0 after the undo" exits 0 cave status
# The restore's alert was about the stack and went out while it was not healthy, so it is the
# incident's alert: the watch's next run sends the all-clear (or a run while the stack had become
# healthy before the undo did).
step "the watch's next run, started as its timer starts it" run_the_watch
check "the watch sends the all-clear" wait_until 30 2 alert_count_is "$((alerts_before_unhealthy + 2))"
check "the alerts of the restore that ended not healthy: restored stack not healthy, healthy again" \
  equals "$(printf '%s\n' "cave-server: restored stack not healthy (token: true)" \
    "cave-server: healthy again (token: true)")" \
  alert_titles_after "${alerts_before_unhealthy}"

# --- 4. onto a new state directory
# Work package 59: the restore changes CAVE_DATA, so the installed cave-update-request.path, which
# names the state directory, is no longer the checkout's until the provisioning runs again, as an
# owner does after the restore says so. The watch's timer is stopped meanwhile (it stays enabled),
# so that no run of it in between alerts the difference: the alert lists of the parts after this
# one stay as they are. The alert itself is the unit tests'.
step "the watch's timer is stopped while the host's files differ (work package 59)" \
  vm 'sudo systemctl stop cave-watch.timer'
step "the owners and modes in /var/lib/cave" owners /var/lib/cave owners-old
step "sudo ./cave restore the archive --data ${NEW}" \
  vm "set -o pipefail; cd /opt/cave && sudo ./cave restore /var/backups/cave/$(recall archive-2) --data ${NEW} 2>&1 | tee ~/restore-3.log"
check "it restored into the new directory and the stack is healthy" \
  contains "^Restored $(recall archive-2) .* into ${NEW}\. .*The stack is healthy\.\$" log restore-3.log
check "the new directory is the service user's, mode 750, like the provisioned one" \
  equals "cave:cave 750" vm "sudo stat -c '%U:%G %a' ${NEW}"
check ".env names the new directory" equals "CAVE_DATA=${NEW}" vm 'sudo -u cave grep "^CAVE_DATA=" /opt/cave/.env'
check "Home Assistant runs from the new directory" \
  contains "^${NEW}/homeassistant /config\$" \
  vm "sudo docker inspect --format '{{range .Mounts}}{{println .Source .Destination}}{{end}}' cave-homeassistant-1"
step "the owners and modes in the new directory" owners "${NEW}" owners-new
check "every file has the owner and mode it had in /var/lib/cave" equals "" owner_changes owners-old owners-new
# .cave/backup.json is what `cave backup` knows of its archives (work package 78). It is in no
# backup, and a new state directory gets one with its first backup.
check "the new directory has every path of the archive: all but the backup's record and the files written after the backup" \
  equals ".cave/backup.json homeassistant/written-before-the-half-way-restore" unpaired owners-old owners-new
check "the service user can apply on the new directory" exits 0 cave apply
check "on the new directory, every optional file is applied and loaded, and every store is what it was" \
  the_options_hold --restored
check "cave status exits 0" exits 0 cave status
check "the restore says that the host's files now differ and which command makes them agree" \
  contains "The state directory changed from /var/lib/cave to ${NEW}, so the host's files that name it .* now differ from the checkout's: .sudo /opt/cave/scripts/provision-host\\.sh. makes them agree" \
  log restore-3.log
check "cave status names the path unit, which still names the old directory" \
  contains '^Host files: +1 of [0-9]+ installed differ from the checkout.s: cave-update-request\.path\.' cave status
step "the provisioning runs again, as the restore said" vm 'sudo /opt/cave/scripts/provision-host.sh'
check "cave status: the installed units and scripts are the checkout's again" \
  contains "^Host files: +the installed units and scripts are the checkout's \\([0-9]+ compared\\)\$" cave status
step "the watch's timer runs again" vm 'sudo systemctl start cave-watch.timer'
step "the rest of the rehearsal runs on ${NEW}" remember data "${NEW}"
# Each update and restore validates every optional file in a container of its own; the parts after
# this one show other things, so they run without them, on the home the part "install" made.
step "the optional files taken out again (cave apply)" take_out_the_options
check "no applied copy but the heating's is left" \
  equals "heating.yaml" vm "sudo ls ${NEW}/homeassistant/cave/.applied | xargs"
