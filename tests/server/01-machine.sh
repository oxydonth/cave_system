#!/usr/bin/env bash
# shellcheck disable=SC1091,SC2016 # lib.sh is found at run time; commands for the machine are in single quotes, to expand there
# Part "machine": a Debian 13 machine to install on, as an owner has after step 1 of
# docs/install.md. Debian's own cloud image, its checksum verified, started with QEMU and KVM.

. "$(dirname "$0")/lib.sh"
part machine

install_qemu() {
  sudo apt-get update -qq &&
    sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends \
      qemu-system-x86 qemu-utils cloud-image-utils > /dev/null &&
    qemu-system-x86_64 --version
}

# The owner's first commands on a new server (docs/install.md, step 1), and what cloud-init did.
first_login() {
  vm_script << 'EOF'
set -e
cloud-init status --wait > /dev/null || true
cloud-init status --long
. /etc/os-release && echo "${PRETTY_NAME}"
uname -m
python3 --version
nproc
free -m
df -h /
EOF
}

# The machine starts in UTC, and its nightly timers fire at 02:30 and 03:30 local time. A run that
# met them had the real backup or update beside its own (issue #143). So the machine gets the time
# zone in which it is now midday (noon_zone, lib.sh), before the provisioning installs the timers:
# they stay installed and enabled as on a server, half a day away. The commands write their own
# times in UTC, and the containers keep the TZ of .env.
set_the_time_zone() {
  local hour zone
  hour=$(vm 'date -u +%H') || return 1
  zone=$(noon_zone "${hour}") || return 1
  echo "the hour ${hour} in UTC is 12 o'clock in ${zone}"
  vm "sudo timedatectl set-timezone ${zone} && timedatectl" && remember time-zone "${zone}"
}

# Debian's daily apt runs stay on, as on an owner's server: apt-daily.timer is persistent and has
# a random delay of up to twelve hours, so it may hold the package lock right after this first
# boot. The owner whose `apt-get` says "Could not get lock" waits and runs it again (install.md);
# here apt waits for the lock itself. The provisioning script waits on its own.
apt_timers() {
  vm 'systemctl list-timers --all apt-daily.timer apt-daily-upgrade.timer; systemctl is-active apt-daily.service apt-daily-upgrade.service || true'
}

# The loop waits for the lock of the package lists, which DPkg::Lock::Timeout does not cover: at
# most 30 turns of 10 s (the step is tried three times, so a quarter of an hour of waiting at
# most, plus the updates' own time). Error-Mode=any makes a mirror that fails an error here, where apt would otherwise only
# warn and upgrade by old lists.
update_the_system() {
  vm 'updated=
      for _ in $(seq 30); do
        sudo apt-get -o DPkg::Lock::Timeout=600 -o APT::Update::Error-Mode=any update -qq &&
          { updated=yes; break; }
        echo "apt-get update failed (the package lists locked, or a mirror); trying again"; sleep 10
      done
      [ -n "${updated}" ] &&
      sudo DEBIAN_FRONTEND=noninteractive apt-get -o DPkg::Lock::Timeout=600 full-upgrade -y -qq > /dev/null &&
      echo upgraded'
}

step "install QEMU on the runner (tried again when a mirror fails)" retried install_qemu
step "download Debian's cloud image ${IMAGE_BUILD} and verify its SHA-512" vm_get_image
step "the machine's disk, key pair and cloud-init seed" vm_create
step "power the machine on" vm_start
step "the machine answers over SSH" vm_wait_ssh 300
step "the first login: Debian 13, cloud-init done" first_login
check "the machine is Debian 13" equals 13 vm '. /etc/os-release && echo "${VERSION_ID}"'
check "the machine's Python is 3.11 or newer (the cave command needs it)" \
  vm 'python3 -c "import sys; sys.exit(sys.version_info < (3, 11))"'
step "the machine's time zone: midday now, the nightly timers' hours half a day away (issue #143)" \
  set_the_time_zone
check "the machine runs in the zone chosen" \
  equals "$(recall time-zone)" vm 'timedatectl show -p Timezone --value'
check "it is midday on the machine (12 or 13 o'clock)" contains '^1[23]$' vm 'date +%H'
step "Debian's daily apt timers are on, as on a server (shown, not changed)" apt_timers
step "the owner brings the system up to date (docs/install.md, step 1; tried again when a mirror fails)" \
  retried update_the_system
