#!/usr/bin/env bash
# shellcheck disable=SC1091,SC2016 # lib.sh is found at run time; commands for the machine are in single quotes, to expand there
# Part "offsite": the backup outside the home (docs/offsite.md), with Debian 13's age and rclone
# as scripts/provision-host.sh --offsite installs them. The provider is a folder of the machine,
# reached through rclone's local backend as the user cave-offsite: what a real provider does over
# the network is not rehearsed here.
#
# 1. Without --offsite nothing of it exists; with it the tools, the user, its directories and the
#    timer. A key is made in a terminal and confirmed.
# 2. A backup, then the night's run by its unit: the newest archive is at the provider,
#    encrypted, read back, and tested. The upload user can read neither the archive, .env nor the
#    key, and the journal does not hold the key.
# 3. A byte changed at the provider fails the test, with one alert, and an all-clear after.
# 4. The day after the fire: a fresh checkout without .env fetches the file with the imported
#    key, and the archive restores onto a new state directory.
#
# It ends with the timer and CAVE_OFFSITE_TO gone, as the part from-release expects the machine.
# The key is the rehearsal's own and opens nothing else; it is still never printed.

. "$(dirname "$0")/lib.sh"
part offsite

PROVIDER=/var/lib/rehearsal-provider
TARGET=rehearsal:${PROVIDER}/box
NEW=/var/lib/cave-offsite-restored
FRESH=/var/tmp/offsite-fresh
FETCHED=/var/tmp/offsite-fetched

nothing_of_it() {
  vm '! id cave-offsite 2> /dev/null && sudo test ! -e /etc/cave && sudo test ! -e /var/lib/cave-offsite &&
      ! dpkg -s age > /dev/null 2>&1 && ! dpkg -s rclone > /dev/null 2>&1'
}

# The provider and rclone's settings for it, both the upload user's, as `rclone config` run as
# that user would leave the settings.
set_up_the_provider() {
  vm "sudo install -d -o cave-offsite -g cave-offsite -m 700 ${PROVIDER} &&
      printf '[rehearsal]\ntype = local\n' | sudo -u cave-offsite tee /var/lib/cave-offsite/config/rclone.conf > /dev/null &&
      sudo chmod 600 /var/lib/cave-offsite/config/rclone.conf"
}

set_the_target() {
  vm "sudo -u cave sed -i 's|^CAVE_OFFSITE_TO=.*|CAVE_OFFSITE_TO=${TARGET}|' /opt/cave/.env &&
      sudo -u cave grep -c '^CAVE_OFFSITE_TO=rehearsal:' /opt/cave/.env"
}

# The key as the owner gets it: shown once on a terminal (`script` gives one), kept in a file of
# the administrator's own, mode 600, which stands for the password manager.
make_the_key() {
  vm 'umask 077
      script -qec "cd /opt/cave && sudo ./cave offsite --new-key" /dev/null > offsite-shown &&
      tr -d "\r" < offsite-shown | grep -oE "AGE-SECRET-KEY-1[0-9A-Z]{58}" > offsite-key
      status=$?; rm -f offsite-shown; [ $status -eq 0 ] && wc -l < offsite-key'
}

confirm_the_key() {
  vm 'set -o pipefail; tr -d "\n" < offsite-key | tail -c 6 | { cat; echo; } |
      (cd /opt/cave && sudo ./cave offsite --confirm-key)'
}

newest_archive() {
  vm 'sudo ls /var/backups/cave' | grep -E '^cave-backup-[0-9]{8}T[0-9]{6}Z\.tar\.gz$' | tail -n 1
}

at_the_provider() {
  vm "sudo ls -A ${PROVIDER}/box | xargs"
}

# Change the last byte of the file at the provider; a second call puts it back.
change_a_byte() {
  vm "sudo python3 -c 'import sys; f = open(sys.argv[1], \"r+b\"); f.seek(-1, 2); b = f.read(1); f.seek(-1, 2); f.write(bytes([b[0] ^ 1]))' ${PROVIDER}/box/$(recall offsite-name)"
}

as_the_upload_user() {
  vm "sudo setpriv --reuid=cave-offsite --regid=cave-offsite --clear-groups -- sh -c '$1'"
}

lines_of_the_journal_with_the_key() {
  vm 'sudo journalctl --no-pager | grep -c -F -f offsite-key || true'
}

alerts_before=$(alert_count)
check "no alert came between the part down-up and this part" \
  equals "$(recall alerts-after-down-up)" echo "${alerts_before}"

check "without --offsite the provisioning has set up nothing of it" nothing_of_it
step "provision the host with --offsite" \
  vm 'set -o pipefail; sudo /opt/cave/scripts/provision-host.sh --offsite 2>&1 | tee provision-offsite.log'
check "age and rclone are Debian's" vm 'dpkg -s age rclone > /dev/null && age --version && rclone version'
check "the upload user is in no group but its own" equals cave-offsite vm 'id -nG cave-offsite'
check "its directories and the keys' are as docs/offsite.md says" \
  equals "root:cave-offsite 750 cave-offsite:cave-offsite 700 root:cave-offsite 750 root:root 700 root:root 700" \
  vm "sudo stat -c '%U:%G %a' /var/lib/cave-offsite /var/lib/cave-offsite/config /var/lib/cave-offsite/outbox /var/lib/cave-offsite/private /etc/cave/offsite | xargs"
check "the timer is enabled" equals enabled vm 'systemctl is-enabled cave-offsite.timer'
check "a run without --offsite keeps it up to date" \
  contains 'cave-offsite\.timer: up to date' vm 'sudo /opt/cave/scripts/provision-host.sh'

step "the provider and rclone's settings for it" set_up_the_provider
step "CAVE_OFFSITE_TO in .env" set_the_target
check "--new-key refuses to show a key outside a terminal" \
  contains 'runs only in a terminal' sudo_cave offsite --new-key
step "make a key, on a terminal" make_the_key
step "confirm it by its last six characters" confirm_the_key
step "a backup, by hand" sudo_cave backup
remember offsite-archive "$(newest_archive)"
step "start cave-offsite.service, as its timer does" vm 'sudo systemctl start cave-offsite.service'
check "the unit ran and exited 0" equals "success 0" unit_outcome cave-offsite.service
check "its journal says the upload was read back and the test passed" \
  contains '^The test passed: [0-9TZ-]+\.age was read back, unpacked and checked\.$' \
  vm 'sudo journalctl -u cave-offsite.service --no-pager -o cat'
remember offsite-name "$(at_the_provider)"
check "one encrypted file of the command's own name is at the provider" \
  contains '^[0-9]{8}T[0-9]{6}Z\.age$' at_the_provider
check "it is an age file" equals "age-encryption.org/v1" \
  vm "sudo head -n 1 ${PROVIDER}/box/$(recall offsite-name)"
check "nothing waits in the outbox, and no test directory is left" \
  vm 'test -z "$(sudo ls -A /var/lib/cave-offsite/outbox)" && sudo test ! -e /var/lib/cave-offsite/private/work'
check "the record is root's, mode 600" equals "root 600" \
  vm "sudo stat -c '%U %a' /var/lib/cave-offsite/private/record.json"
check "the upload user can read neither .env, the archive, nor the keys" \
  as_the_upload_user "! test -r /opt/cave/.env && ! test -r /var/backups/cave/$(recall offsite-archive) && ! ls /var/backups/cave 2> /dev/null && ! ls /etc/cave/offsite 2> /dev/null && ! ls /var/lib/cave-offsite/private 2> /dev/null"
check "the journal does not hold the key" equals 0 lines_of_the_journal_with_the_key
check "cave status has a line about it" contains '^Offsite: +last confirmed upload ' cave status
check "a night that worked sends no alert" equals "${alerts_before}" alert_count
check "--list shows that file" \
  contains "^$(recall offsite-name) " sudo_cave offsite --list
check "cave offsite --check reads it back and passes" exits 0 sudo_cave offsite --check

step "change one byte of the file at the provider" change_a_byte
check "cave offsite --check fails" exits 1 sudo_cave offsite --check
check "one alert: offsite test failed" \
  equals "cave-server: offsite test failed (token: true)" alert_titles_after "${alerts_before}"
step "put the byte back" change_a_byte
check "cave offsite --check passes again" exits 0 sudo_cave offsite --check
check "and the all-clear follows" \
  equals "cave-server: offsite test passes again (token: true)" \
  alert_titles_after "$((alerts_before + 1))"

# --- the day after the fire
step "the keys on the server are gone" vm 'sudo sh -c "rm -f /etc/cave/offsite/*"'
step "a fresh checkout, without .env" \
  vm "sudo rm -rf ${FRESH} ${FETCHED} && sudo git clone --quiet git://127.0.0.1/cave_system.git ${FRESH}"
step "import the key from the password manager" \
  vm "cd ${FRESH} && sudo ./cave offsite --import-key < \$HOME/offsite-key"
step "fetch the newest file from the provider" \
  vm "cd ${FRESH} && sudo ./cave offsite --fetch --from ${TARGET} --into ${FETCHED}"
check "it is the archive that was backed up, byte for byte" \
  vm "sudo cmp /var/backups/cave/$(recall offsite-archive) ${FETCHED}/$(recall offsite-archive)"
check "it is root's, mode 600" equals "root 600" \
  vm "sudo stat -c '%U %a' ${FETCHED}/$(recall offsite-archive)"
step "restore it onto a new state directory" \
  sudo_cave restore "${FETCHED}/$(recall offsite-archive)" --data "${NEW}"
remember data "${NEW}"
check "cave status exits 0" exits 0 cave status

# The machine as the part from-release expects it.
step "switch it off again" \
  vm "sudo systemctl disable --now cave-offsite.timer &&
      sudo rm /etc/systemd/system/cave-offsite.service /etc/systemd/system/cave-offsite.timer &&
      sudo systemctl daemon-reload &&
      sudo -u cave sed -i 's|^CAVE_OFFSITE_TO=.*|CAVE_OFFSITE_TO=|' /opt/cave/.env &&
      sudo rm -rf ${FRESH} ${FETCHED} ${PROVIDER} && rm -f offsite-key"
