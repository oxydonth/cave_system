#!/usr/bin/env bash
# shellcheck disable=SC1091,SC2016 # lib.sh is found at run time; commands for the machine are in single quotes, to expand there
# Part "provision": docs/install.md, steps 3 and 4. The provisioning script is copied to the
# server on its own and run for real (its check of the operating system included), the code is
# cloned from the stand-in for GitHub, and the script runs a second time from the checkout, which
# installs the timers, the battery guard and the drop-in that makes Docker wait for a nameserver.
# Then Bluetooth (work package 36): nothing of it without --bluetooth, and with it BlueZ on a
# machine without an adapter, as a server is before its USB adapter is plugged in.
#
# The first run meets apt's locks held, as Debian's daily apt run (persistent, with a random delay
# of up to twelve hours) can hold them after a new server's first boot: hold-apt-lock.py holds the
# lock of the package lists and dpkg's lock for 30 seconds, and the script has to wait and then
# succeed (issue #35).

. "$(dirname "$0")/lib.sh"
part provision

copy_the_script() {
  vm_put "${REPOSITORY}/scripts/provision-host.sh" provision-host.sh && vm 'chmod +x provision-host.sh'
}

make_the_releases() {
  "${SERVER_TESTS}/releases.sh" "${REHEARSAL_DIR}/releases.bundle" &&
    vm_put "${REHEARSAL_DIR}/releases.bundle" releases.bundle &&
    vm_put "${SERVER_TESTS}/forge.sh" forge.sh &&
    vm 'sudo bash forge.sh setup releases.bundle'
}

publish_release_1() {
  local tag
  tag=$(vm 'sudo bash forge.sh publish r1') || return 1
  echo "release 1 is ${tag}"
  remember tag1 "${tag}"
}

# The timers that systemd lists with a time for their next run; the listing goes to the log.
timers_with_a_next_run() {
  vm "systemctl list-timers --all 'cave-*' >&2
      for timer in cave-backup.timer cave-update.timer cave-watch.timer; do
        [ -n \"\$(systemctl show -p NextElapseUSecRealtime --value \$timer)\" ] && echo \$timer
      done | xargs"
}

# A run of the script that finds everything done prints, for each of its steps, the line that
# says so; a step that acts prints nothing of the kind (most of its commands print nothing).
third_run_does_nothing() {
  local output line missing=0
  output=$(vm 'sudo /opt/cave/scripts/provision-host.sh') || return 1
  printf '%s\n' "${output}"
  local expected=(
    "  ca-certificates: installed" "  curl: installed" "  git: installed" "  gnupg: installed"
    "  openssh-client: installed" "  python3: installed"
    "  signing key: present" "  /etc/apt/sources.list.d/docker.sources: up to date"
    "  installed" "  docker service: enabled"
    "  unattended-upgrades: installed" "  /etc/apt/apt.conf.d/52cave-unattended-upgrades: up to date"
    "  apt-daily.timer: enabled" "  apt-daily-upgrade.timer: enabled"
    "  exists" "  is in the docker group"
    "  /opt/cave: ready" "  /var/lib/cave: ready" "  /var/backups/cave: ready"
    "  no adapter: nothing to do"
  )
  for line in cave-update.service cave-update.timer cave-backup.service cave-backup.timer \
    cave-recover.service cave-watch.service cave-watch.timer cave-power-guard.service \
    cave-power-guard.timer /usr/local/sbin/cave-wait-for-dns /usr/local/sbin/cave-power-guard \
    /usr/local/sbin/cave-bluetooth /etc/systemd/system/docker.service.d/cave-wait-for-dns.conf; do
    expected+=("  ${line}: up to date")
  done
  for line in cave-update.timer cave-backup.timer cave-recover.service cave-watch.timer \
    cave-power-guard.timer; do
    expected+=("  ${line}: enabled")
  done
  echo "---"
  for line in "${expected[@]}"; do
    if ! grep -qxF -- "${line}" <<< "${output}"; then
      echo "missing: ${line}"
      missing=1
    fi
  done
  [ "${missing}" -eq 0 ] && echo "every step said it had nothing to do"
}

# The guard's service started by hand; then, after a pause, its outcome, which only a machine that
# is still up can report.
unit_and_still_up() {
  vm 'sudo systemctl start cave-power-guard.service' && sleep 5 && unit_outcome cave-power-guard.service
}

owner_mode() {
  vm "stat -c '%U:%G %a' $1"
}

# apt's locks, held by a process of their own for APT_LOCK_SECONDS, detached from the SSH session.
# Returns once it holds them (or after 10 minutes, should Debian's daily apt run hold them first).
APT_LOCK_RECORD=/run/rehearsal-apt-lock
APT_LOCK_SECONDS=30
hold_the_apt_locks() {
  vm_put "${SERVER_TESTS}/hold-apt-lock.py" /tmp/hold-apt-lock.py &&
    vm "sudo rm -f ${APT_LOCK_RECORD} &&
        sudo systemd-run --quiet --unit=rehearsal-apt-lock /usr/bin/python3 /tmp/hold-apt-lock.py \
          ${APT_LOCK_SECONDS} ${APT_LOCK_RECORD} /var/lib/apt/lists/lock /var/lib/dpkg/lock-frontend" &&
    wait_until 600 1 vm "grep '^held ' ${APT_LOCK_RECORD}"
}

# How long the holder held the locks, in seconds, by its monotonic clock (the record's third field,
# in nanoseconds): nothing while it still holds them.
apt_locks_held_for() {
  vm "awk '\$1 == \"held\" { h = \$3 } \$1 == \"released\" { r = \$3 } END { if (r) printf \"%.9f\\n\", (r - h) / 1e9 }' ${APT_LOCK_RECORD}"
}

# The holder held the locks for at least APT_LOCK_SECONDS and for less than APT_LOCK_SLACK seconds
# more, by its monotonic clock. Its sleep runs on that clock, which never wakes it early, and the
# two readings are taken before and after the sleep, so less than APT_LOCK_SECONDS means the locks
# went early. Over it come the wake-up, closing two files and opening the record: milliseconds, a
# little more when the runner's virtual machine is not scheduled for a moment, nowhere near 2
# seconds. A holder that hangs, or keeps the locks for one more of the script's 10-second waits,
# is caught. The wall-clock times of the record are no measure: the machine's clock starts from
# the emulated hardware clock, which counts whole seconds, and systemd-timesyncd's first
# synchronisation steps it by up to about a second, now and then while the locks are held (it once
# made the 30 seconds read as 31).
APT_LOCK_SLACK=2
apt_locks_held_for_their_time() {
  local held
  held=$(apt_locks_held_for) || return 1
  echo "expected: at least ${APT_LOCK_SECONDS} s, less than $((APT_LOCK_SECONDS + APT_LOCK_SLACK)) s"
  echo "    held: ${held:-nothing, the locks are not released}${held:+ s}"
  [ -n "${held}" ] &&
    awk -v held="${held}" -v least="${APT_LOCK_SECONDS}" -v slack="${APT_LOCK_SLACK}" \
      'BEGIN { exit !(held >= least && held < least + slack) }'
}

# "before" when the holder let the locks go before the provisioning's first run ended (the time
# written right after it, provision-1.end), "after" otherwise; nothing without both times.
apt_locks_released_before_the_run_ended() {
  vm "awk 'FILENAME == \"provision-1.end\" { e = \$1 } \$1 == \"released\" { r = \$2 }
         END { if (r && e) print (r < e ? \"before\" : \"after\") }' ${APT_LOCK_RECORD} provision-1.end"
}

# Debian's own configuration of unattended-upgrades, which the provisioning never edits: its
# checksum before the first run, compared after the third.
debian_unattended_upgrades() {
  vm 'md5sum /etc/apt/apt.conf.d/50unattended-upgrades | cut -d " " -f 1'
}

step "copy the provisioning script to the server on its own (install.md, step 3)" copy_the_script
step "Debian's own 50unattended-upgrades before the provisioning (the cloud image has it)" \
  debian_unattended_upgrades
remember debian-unattended-upgrades "$(debian_unattended_upgrades)"
check "the dry run says what it would do and changes nothing" \
  contains '^Dry run finished: nothing was changed\.$' vm 'sudo ./provision-host.sh --dry-run'
check "after the dry run there is no Docker and no service user" \
  vm '! command -v docker && ! id cave'
step "apt's locks are held, as Debian's daily apt run holds them" hold_the_apt_locks
step "provision the host while apt's locks are held" \
  vm 'set -o pipefail; sudo ./provision-host.sh 2>&1 | tee provision-1.log && date +%s.%N > provision-1.end'
check "apt-get found the locks held, by the holder" \
  contains 'Could not get lock /var/lib/(apt/lists|dpkg)/lock(-frontend)?\. It is held by process [0-9]+ \(python3\)' \
  vm 'cat provision-1.log'
check "the script said that it waits for the lock and tries again" \
  contains "^  the package lock is held \(Debian's daily apt run\?\); trying again in 10 s$" \
  vm 'cat provision-1.log'
check "the holder kept the locks for its ${APT_LOCK_SECONDS} s (less than ${APT_LOCK_SLACK} s more)" \
  apt_locks_held_for_their_time
check "the holder let the locks go before the run ended" \
  equals before apt_locks_released_before_the_run_ended
check "copied on its own, the script skips the timers and says to run it again from the checkout" \
  contains 'Run /opt/cave/scripts/provision-host.sh again once the repository is cloned there' \
  vm 'cat provision-1.log'
check "Docker and the Compose plugin work" vm 'sudo docker version && sudo docker compose version'
check "Docker's signing key has the fingerprint Docker publishes" \
  contains 'fpr:+9DC858229FC7DD38854AE2D88D81803C0EBFCD88:' \
  vm 'gpg --show-keys --with-colons /etc/apt/keyrings/docker.asc'
check "the service user cave: home /var/lib/cave-home, no login shell, in the docker group" \
  equals "/var/lib/cave-home /usr/sbin/nologin docker" \
  vm 'echo "$(getent passwd cave | cut -d: -f6) $(getent passwd cave | cut -d: -f7) $(id -nG cave | tr " " "\n" | grep -x docker)"'
check "/opt/cave is the service user's, mode 755" equals "cave:cave 755" owner_mode /opt/cave
check "/var/lib/cave is the service user's, mode 750" equals "cave:cave 750" owner_mode /var/lib/cave
check "/var/backups/cave is the service user's, mode 750" \
  equals "cave:cave 750" owner_mode /var/backups/cave

step "the stand-in for GitHub, with the releases made from the commit under test" make_the_releases
step "publish release 1, the commit under test" publish_release_1
# docs/install.md, step 4, for a public repository: no key, the clone goes over the network.
step "clone into the empty /opt/cave as the service user" \
  vm 'sudo -u cave -H git clone git://127.0.0.1/cave_system.git /opt/cave'
check "every file of the checkout is the service user's" \
  equals "" vm 'sudo find /opt/cave ! -user cave'
step "run the provisioning script again, from the checkout" \
  vm 'set -o pipefail; sudo /opt/cave/scripts/provision-host.sh 2>&1 | tee provision-2.log'
check "the second run installs the units and names the next steps" \
  contains '^  \./cave init, edit \.env, \./cave check, \./cave up, \./cave bootstrap$' \
  vm 'cat provision-2.log'
check "the second run points to the restore for a new server, which stops before init" \
  contains '^docs/operations\.md, "Onto a new server"\.$' vm 'cat provision-2.log'
check "the three timers are listed with their next run" \
  equals "cave-backup.timer cave-update.timer cave-watch.timer" timers_with_a_next_run
step "the nightly backup and update are further away than the longest rehearsal (issue #143)" \
  nightly_runs_out_of_the_way
check "the timers and the recovery at boot are enabled" \
  equals "enabled enabled enabled enabled" \
  vm 'systemctl is-enabled cave-update.timer cave-backup.timer cave-watch.timer cave-recover.service | xargs'
check "the watch runs as the service user, update, backup and recovery as root" \
  equals "cave root root root" \
  vm 'for u in watch update backup recover; do systemctl show -p User --value cave-$u.service; done | xargs'
check "a backup at boot waits for the recovery (systemd loaded the order)" \
  contains '(^| )cave-recover\.service( |$)' vm 'systemctl show -p After --value cave-backup.service'
check "a third run finds everything done, and says so for every step" third_run_does_nothing
check "Debian's own 50unattended-upgrades is unchanged by the three runs" \
  equals "$(recall debian-unattended-upgrades)" debian_unattended_upgrades
# Work package 59: a timer the owner disabled stays disabled when the provisioning runs again, and
# the run says so; then the owner switches it on again, as the run told him how.
step "the owner disables the nightly backup's timer" vm 'sudo systemctl disable --now cave-backup.timer'
check "a run of the provisioning leaves it disabled and says so" \
  contains 'cave-backup\.timer: disabled, as it was left; not enabled again' \
  vm 'sudo /opt/cave/scripts/provision-host.sh'
check "the timer is still disabled after that run" \
  equals "disabled" vm 'systemctl is-enabled cave-backup.timer || true'
step "the owner switches the timer on again, as the run said" \
  vm 'sudo systemctl enable --now cave-backup.timer'
check "the timer is enabled again" equals "enabled" vm 'systemctl is-enabled cave-backup.timer'
# Work package 35: Docker waits for a nameserver at boot, and the battery guard runs every minute.
# Docker is not restarted by the provisioning; the drop-in counts from its next start, which the
# part reboot shows.
check "the host's scripts are root's, mode 755, in /usr/local/sbin" \
  equals "root:root 755 root:root 755" \
  vm "stat -c '%U:%G %a' /usr/local/sbin/cave-wait-for-dns /usr/local/sbin/cave-power-guard | xargs"
check "Docker's unit has the drop-in, which runs the wait for a nameserver before dockerd" \
  equals "/etc/systemd/system/docker.service.d/cave-wait-for-dns.conf yes" \
  vm 'echo $(systemctl show -p DropInPaths --value docker.service | tr " " "\n" | grep cave-wait-for-dns) $(systemctl show -p ExecStartPre --value docker.service | grep -q "path=/usr/local/sbin/cave-wait-for-dns ;.*ignore_errors=yes" && echo yes)'
check "Docker's start has no time limit that would cut the five minutes' wait short (the drop-in pins it)" \
  equals "infinity" vm 'systemctl show -p TimeoutStartUSec --value docker.service'
check "the provisioning says what the battery guard sees on this machine" \
  contains "^  battery guard: No battery of this machine's own: nothing to do\.$" \
  vm 'cat provision-2.log'
check "the battery guard's timer is enabled and runs within a minute" \
  vm 'n=$(systemctl show -p NextElapseUSecRealtime --value cave-power-guard.timer); systemctl is-enabled cave-power-guard.timer && [ $(( $(date -d "$n" +%s) - $(date +%s) )) -le 60 ]'
check "the guard sees no battery of the machine's own here (a virtual machine, like a mini PC)" \
  contains "^No battery of this machine's own: nothing to do\.$" \
  vm '/usr/local/sbin/cave-power-guard --dry-run'
check "the guard's service, started as its timer starts it, exits 0 and the machine stays up" \
  equals "success 0" unit_and_still_up
check "a minute with nothing to do leaves no line in the journal (the guard writes none, LogLevelMax=notice hides systemd's)" \
  equals "" vm 'sudo journalctl -q -b -u cave-power-guard.service --no-pager -o cat'

# Work package 36: Bluetooth only when asked. The machine has no adapter, as a mini PC without
# one, or a server before its USB adapter is plugged in.
bluetooth_drop_in_and_option() {
  vm 'echo $(systemctl show -p DropInPaths --value bluetooth.service | tr " " "\n" | grep cave-passive-scanning) $(systemctl show -p ExecStart --value bluetooth.service | grep -o "argv\[\]=/usr/libexec/bluetooth/bluetoothd --experimental ;")'
}

check "without --bluetooth, no BlueZ is installed and the run says there is no adapter" \
  vm '! dpkg -s bluez > /dev/null 2>&1 && grep -qxF "  no adapter: nothing to do" provision-2.log'
step "run the provisioning script with --bluetooth" \
  vm 'set -o pipefail; sudo /opt/cave/scripts/provision-host.sh --bluetooth 2>&1 | tee provision-bt.log'
check "BlueZ is installed, and its bluetoothd takes the option --experimental" \
  contains '--experimental' vm 'dpkg -s bluez > /dev/null && /usr/libexec/bluetooth/bluetoothd --help 2>&1'
check "bluetooth.service has the drop-in, which starts bluetoothd with --experimental" \
  equals "/etc/systemd/system/bluetooth.service.d/cave-passive-scanning.conf argv[]=/usr/libexec/bluetooth/bluetoothd --experimental ;" \
  bluetooth_drop_in_and_option
check "the drop-in is root's, mode 644" \
  equals "root:root 644" owner_mode /etc/systemd/system/bluetooth.service.d/cave-passive-scanning.conf
check "bluetooth.service is enabled and has not failed without an adapter" \
  vm 'systemctl is-enabled --quiet bluetooth.service && ! systemctl is-failed --quiet bluetooth.service'
check "the run says that bluetooth.service starts once an adapter is there" \
  contains '^  no adapter: bluetooth\.service starts once one is there' vm 'cat provision-bt.log'
check "cave-bluetooth says that bluetoothd offers passive scanning" \
  contains '^Passive scanning: +offered \(bluetoothd --experimental\)$' vm /usr/local/sbin/cave-bluetooth
check "cave-bluetooth says that Home Assistant's container is not given Bluetooth yet" \
  contains "^Home Assistant's container: +not given Bluetooth" vm /usr/local/sbin/cave-bluetooth
check "a run without --bluetooth keeps Bluetooth set up and has nothing to do for it" \
  contains '^  /etc/systemd/system/bluetooth\.service\.d/cave-passive-scanning\.conf: up to date$' \
  vm 'set -o pipefail; sudo /opt/cave/scripts/provision-host.sh 2>&1 | sed -n "/\[9\/9\]/,\$p"'
