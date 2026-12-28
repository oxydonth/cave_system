#!/usr/bin/env bash
# shellcheck disable=SC1091,SC2016 # lib.sh is found at run time; commands for the machine are in single quotes, to expand there
# Part "backup": the nightly backup, started by its systemd unit as the timer would start it
# (docs/operations.md, "Backups"), and what it leaves: the archive, the owners of the lock, and a
# service user who can still apply.
#
# First, every optional file is put beside heating.yaml and applied (options.sh): the backup holds
# them, and the updates and restores of the parts after this one have to leave them in effect. Here
# and not in the part "install", which the watch's machine runs too.

. "$(dirname "$0")/lib.sh"
. "$(dirname "$0")/options.sh"
part backup

newest_archive() {
  vm 'sudo ls /var/backups/cave' | grep -E '^cave-backup-[0-9]{8}T[0-9]{6}Z\.tar\.gz$' | tail -n 1
}

remember_the_archive() {
  local name
  name=$(newest_archive)
  echo "the archive: ${name}"
  [ -n "${name}" ] && remember archive-1 "${name}"
}

the_process_from_inside() {
  vm_put "${SERVER_TESTS}/walls.py" walls.py &&
    vm 'sudo python3 -B - /opt/cave/ops < walls.py'
}

check "the alert receiver has received nothing so far" equals 0 alert_count
step "every optional file put in place and applied (cave apply)" put_the_options
# The battery's reading is stored 60 s late by Home Assistant, or when the restart below stops it,
# within the stop's grace period. If "batteries.yaml: the store has no mark" ever appears, look here
# first.
step "write a value into each store (tests/server/ha.py)" ha seed
step "restart Home Assistant, which reads the written store files" cave restart homeassistant
check "every optional file is applied and loaded, and every store has its value" \
  the_options_are_there
step "start cave-backup.service, as its timer does" vm 'sudo systemctl start cave-backup.service'
check "the unit ran and exited 0" equals "success 0" unit_outcome cave-backup.service
step "remember the archive's name" remember_the_archive
check "the unit's journal says the backup was written" \
  contains "^Backup $(recall archive-1) written" \
  vm 'sudo journalctl -u cave-backup.service --no-pager -o cat'
check "the archive is root's, mode 600 (it holds every password)" \
  equals "root 600" vm "sudo stat -c '%U %a' /var/backups/cave/$(recall archive-1)"
check "the archive holds neither the commands' own records nor the lock" \
  lacks '^data/\.cave/(ops|lock)' vm "sudo tar -tzf /var/backups/cave/$(recall archive-1)"
check "the archive has its manifest, .env and Home Assistant's storage" \
  equals "data/homeassistant/.storage/core.config_entries env manifest.json" \
  vm "sudo tar -tzf /var/backups/cave/$(recall archive-1) | grep -E '^(manifest\.json|env|data/homeassistant/\.storage/core\.config_entries)\$' | sort | xargs"
# Root starts SQLite only shut in, and makes no backup when it cannot (ops/cave_ops/commands/
# _databases.py): that the archive has a whole copy proves that it worked here, with Debian's
# unshare, setpriv and timeout, on the database Home Assistant was writing.
check "Home Assistant's database was copied whole, by the process without root" \
  equals '["homeassistant/home-assistant_v2.db"] []' \
  vm "sudo tar -xzOf /var/backups/cave/$(recall archive-1) manifest.json | python3 -c 'import json, sys; m = json.load(sys.stdin); print(json.dumps(m[\"databases\"]), m[\"unreadable_databases\"])'"
check "that process is shut in, seen from inside it, and out of time it calls nothing damaged" \
  equals "$(printf '%s\n' "Uid 65534 65534 65534 65534" "Gid 65534 65534 65534 65534" "Groups" \
    "NoNewPrivs 1" "capabilities 0" "root db" "network lo" "parent 1" \
    "out of time: SQLite was stopped before it was done (status 137)")" \
  the_process_from_inside
check "and nothing of its work is left in the backup directory" \
  equals "" vm "sudo find /var/backups/cave -mindepth 1 -name '.*'"
check ".cave and its lock are the service user's after root's backup (hardware-acceptance 6.2)" \
  equals "cave cave" vm "sudo stat -c '%U' /var/lib/cave/.cave /var/lib/cave/.cave/lock | xargs"
check "the service user can apply after root has run (it takes the lock)" exits 0 cave apply
check "cave status names the backup" \
  contains "^Last backup: +/var/backups/cave/$(recall archive-1), [0-9.]+ MiB, [0-9]+ min old; 1 kept\$" cave status
check "the record of the backup is the service user's and readable by it (.cave/backup.json)" \
  equals "cave 644" vm "sudo stat -c '%U %a' /var/lib/cave/.cave/backup.json"
check "cave status shows the free space of the state's disk and of the backups'" \
  contains '^Free space: .* on /var/lib/cave; .* on /var/backups/cave' cave status
check "a successful backup sends no alert" equals 0 alert_count
