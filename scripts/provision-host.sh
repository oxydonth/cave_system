#!/usr/bin/env bash
# Prepare a Debian 13 or Raspberry Pi OS 64-bit host for cave_system (concept section 11):
#
#   * Docker Engine and the Compose plugin, from Docker's own package repository
#   * the operating system's own updates (docs/operations.md, "The server's own updates"):
#     unattended-upgrades, switched on, with a drop-in of its own that adds Debian's stable updates
#     and Docker's repository to what it installs and reboots at 05:00 when an update needs it;
#     Debian's own 50unattended-upgrades is never edited
#   * Git, an SSH client and Python 3 (the `cave` command needs Python 3.11 or newer)
#   * the service user (home /var/lib/cave-home), /opt/cave (the checkout) and /var/lib/cave (the state)
#   * the systemd units of scripts/systemd: the nightly update and backup, which run as root, the
#     recovery of an interrupted update at boot, and the watch that alerts through CAVE_ALERT_URL
#     every five minutes, which runs as the service user (docs/operations.md)
#   * the Install button in Home Assistant (concept section 4.6): the path unit that takes a request,
#     its service, the release check every 15 minutes, and the two directories it uses in the
#     state directory, put right as the owner of the state directory; then one release check, so
#     that Home Assistant shows the button at once
#   * for every server, and so for one on Wi-Fi or with a battery (docs/operations.md): Docker
#     waits at boot for a nameserver in /etc/resolv.conf (cave-wait-for-dns and a drop-in of
#     docker.service), and cave-power-guard.timer shuts a machine that runs on its battery down
#     cleanly before the battery is empty; on a machine without a battery the guard does nothing
#   * only with --bluetooth, for Bluetooth room sensors (docs/bluetooth-sensors.md): BlueZ, and
#     bluetoothd with the experimental interfaces that Home Assistant's passive scanning needs.
#     Without the option nothing of Bluetooth is installed, also on a machine with an adapter;
#     the script only says what it found. Once set up (its drop-in is there), later runs keep it
#     up to date with or without the option, and enable and start the service again; none
#     removes it. The guide's way back removes the drop-in, and then a run without the option
#     leaves Bluetooth alone again (docs/bluetooth-sensors.md, part 7)
#   * only with --offsite, for the encrypted copy of the backups outside the home
#     (docs/offsite.md): age and rclone from Debian, the user cave-offsite that rclone runs as, its
#     directory /var/lib/cave-offsite, root's /etc/cave/offsite for the keys, and cave-offsite.timer.
#     Without the option nothing of it: no package, no user, no unit. Once set up (the timer's
#     unit is there), later runs keep it up to date with or without the option
#
# Idempotent: every step first looks whether it is already done. Run it as root:
#
#   sudo scripts/provision-host.sh [--dry-run] [--user NAME] [--bluetooth] [--offsite]
#
# --dry-run prints what would be done and changes nothing; it needs no root and works on any
# system, so it can be tried anywhere.

set -euo pipefail

SERVICE_USER=cave
APP_DIR=/opt/cave
# Outside the checkout: Git's state goes here (and SSH's, on a server cloned over SSH with a
# deploy key while the repository was private), and a clone needs an empty target directory.
HOME_DIR=/var/lib/cave-home
DATA_DIR=/var/lib/cave
BACKUP_DIR=/var/backups/cave
DOCKER_KEYRING=/etc/apt/keyrings/docker.asc
# The fingerprint Docker publishes for its package signing key.
DOCKER_KEY_FINGERPRINT=9DC858229FC7DD38854AE2D88D81803C0EBFCD88
DOCKER_SOURCES=/etc/apt/sources.list.d/docker.sources
# The units next to this script; absent when the script was copied to the server on its own.
UNITS_DIR=$(cd "$(dirname "$0")" && pwd)/systemd
UNIT_FILES="cave-update.service cave-update.timer cave-backup.service cave-backup.timer cave-recover.service cave-watch.service cave-watch.timer cave-update-request.path cave-update-request.service cave-release-check.service cave-release-check.timer cave-power-guard.service cave-power-guard.timer"
ENABLED_UNITS="cave-update.timer cave-backup.timer cave-recover.service cave-watch.timer cave-update-request.path cave-release-check.timer cave-power-guard.timer"
# The host's own scripts, scripts/host/NAME.sh installed as /usr/local/sbin/NAME, and the drop-in
# of docker.service that runs one of them (docs/operations.md, "Name resolution at boot").
HOST_DIR=$(cd "$(dirname "$0")" && pwd)/host
HOST_SCRIPTS="cave-wait-for-dns cave-power-guard cave-bluetooth"
SBIN_DIR=/usr/local/sbin
DOCKER_DROP_IN=docker.service.d/cave-wait-for-dns.conf
# Only with --bluetooth: the drop-in of bluetooth.service that switches on bluetoothd's
# experimental interfaces, for Home Assistant's passive scanning (docs/bluetooth-sensors.md).
BLUETOOTH_DROP_IN=bluetooth.service.d/cave-passive-scanning.conf
SYSTEM_UNITS=/etc/systemd/system
# Only with --offsite (docs/offsite.md): the user rclone runs as, which is in no group but its own,
# its directory, and root's keys.
OFFSITE_USER=cave-offsite
OFFSITE_DIR=/var/lib/cave-offsite
OFFSITE_KEYS=/etc/cave/offsite
OFFSITE_UNIT_FILES="cave-offsite.service cave-offsite.timer"
# The owner the host's files must have: root runs them, the guard every minute; apt reads the
# drop-in of unattended-upgrades as root.
HOST_OWNER=root:root
# The name of the drop-in made by hand on the owner's server before work package 35.
HAND_DROP_IN=/etc/systemd/system/docker.service.d/wait-for-dns.conf
# The Install button's directories below the state directory, with their modes (concept 4.6).
UPDATE_DIRS=".cave/update:755 .cave/update/status:755 .cave/update/request:700"
DOCKER_PACKAGES="docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin"
# The operating system's own updates (docs/operations.md, "The server's own updates"): the drop-in
# of this script beside Debian's 50unattended-upgrades, which it never edits. Read after Debian's
# 20auto-upgrades, so its two switches win; its origins are added to Debian's own (stable and
# stable-security). ${distro_codename} is unattended-upgrades' own variable, written as it is.
APT_CONF_DIR=/etc/apt/apt.conf.d
UNATTENDED_DROP_IN=52cave-unattended-upgrades
UNATTENDED_TIMERS="apt-daily.timer apt-daily-upgrade.timer"
# shellcheck disable=SC2016 # ${distro_codename} is for unattended-upgrades, not for the shell
UNATTENDED_TEXT='// cave_system: written by scripts/provision-host.sh, whose every run puts it back as it is.
// Why, and how to change it: docs/operations.md of cave_system, on unattended-upgrades.
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
Unattended-Upgrade::Origins-Pattern {
        "origin=Debian,codename=${distro_codename}-updates,label=Debian";
        "origin=Docker,label=Docker CE";
};
Unattended-Upgrade::Automatic-Reboot "true";
Unattended-Upgrade::Automatic-Reboot-WithUsers "true";
Unattended-Upgrade::Automatic-Reboot-Time "05:00";'
DRY_RUN=0
BLUETOOTH=0
OFFSITE=0
APT_CAPTURE=""
key_tmp=""
unattended_tmp=""
# The temporary files (apt-get's captured output, the downloaded key, the drop-in of
# unattended-upgrades): removed however the script
# ends, also when `set -e` or a signal ends it in the middle of a step.
cleanup() { rm -f "$APT_CAPTURE" "$key_tmp" "$unattended_tmp"; }
trap cleanup EXIT

usage() {
  cat <<'EOF'
Usage: provision-host.sh [--dry-run] [--user NAME] [--bluetooth] [--offsite]

  --dry-run    print what would be done, change nothing, need no root
  --user NAME  the service user that owns the checkout and the state (default: cave)
  --bluetooth  also set up Bluetooth for Bluetooth room sensors (docs/bluetooth-sensors.md)
  --offsite    also set up the encrypted copy of the backups outside the home (docs/offsite.md)
  --help       show this text
EOF
}

say() { printf '%s\n' "$*"; }
die() {
  printf 'provision-host: %s\n' "$*" >&2
  exit 1
}

# Run a command, or only say that it would run. apt-get goes through apt_get below.
run() {
  if [ "$DRY_RUN" -eq 1 ]; then
    say "  would run: $*"
  elif [ "$1" = apt-get ]; then
    shift
    apt_get "$@"
  else
    "$@"
  fi
}

# apt-get, waiting for the package lock instead of failing at once. Debian's own daily apt run
# (apt-daily.timer: persistent, with a random delay of up to twelve hours) may hold the lock right
# after the first boot of a new server, which is when this script runs. apt waits for dpkg's lock
# itself (DPkg::Lock::Timeout); for the lock of its package lists this tries again every ten
# seconds, for at most ten minutes.
apt_get() {
  local tries=0 status
  local -a pipe
  APT_CAPTURE=$(mktemp)
  while :; do
    # What apt-get prints appears as it comes (the Docker install takes minutes, and a prompt of
    # dpkg must not wait unseen); tee also keeps it in a file, which is searched for the lock
    # below. tee's standard output is this script's own descriptor, not a file opened again
    # (/dev/stdout or /dev/fd/1 would truncate a log this script writes to, and fail on a
    # socket). The status is apt-get's own (PIPESTATUS: with `pipefail` alone it would be tee's
    # whenever tee fails, which is the rightmost); a failing pipeline is read in the `||`.
    pipe=(0 0)
    apt-get -o DPkg::Lock::Timeout=600 "$@" 2>&1 | tee "$APT_CAPTURE" || pipe=("${PIPESTATUS[@]}")
    status=${pipe[0]}
    if [ "${pipe[1]}" -ne 0 ]; then
      # The output could not be kept (an unwritable or full temporary directory, a terminal that
      # went away): a held lock cannot be told from another failure, so there is no retry, and
      # apt-get's own status is returned, success included.
      printf 'provision-host: the output of apt-get could not be captured; not trying again\n' >&2
      rm -f "$APT_CAPTURE"
      return "$status"
    fi
    if [ "$status" -eq 0 ]; then
      rm -f "$APT_CAPTURE"
      return 0
    fi
    if ! grep -q 'Could not get lock' "$APT_CAPTURE" || [ "$tries" -ge 60 ]; then
      rm -f "$APT_CAPTURE"
      return "$status"
    fi
    tries=$((tries + 1))
    say "  the package lock is held (Debian's daily apt run?); trying again in 10 s"
    sleep 10
  done
}

while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) DRY_RUN=1 ;;
    --bluetooth) BLUETOOTH=1 ;;
    --offsite) OFFSITE=1 ;;
    --user)
      [ $# -ge 2 ] || die "--user needs a name"
      SERVICE_USER=$2
      shift
      ;;
    --help | -h)
      usage
      exit 0
      ;;
    *)
      usage >&2
      die "unknown option: $1"
      ;;
  esac
  shift
done

# Once set up, every run keeps the backup outside the home up to date: its units are installed
# and its timer enabled as the others are (a timer the owner disabled stays disabled).
if [ -e "$SYSTEM_UNITS/cave-offsite.timer" ]; then
  OFFSITE=1
fi
if [ "$OFFSITE" -eq 1 ]; then
  UNIT_FILES="$UNIT_FILES $OFFSITE_UNIT_FILES"
  ENABLED_UNITS="$ENABLED_UNITS cave-offsite.timer"
fi

# --- what this host is
OS_ID=unknown
OS_VERSION=unknown
OS_CODENAME=""
if [ -r /etc/os-release ]; then
  # shellcheck disable=SC1091
  OS_ID=$(. /etc/os-release && printf '%s' "${ID:-unknown}")
  # shellcheck disable=SC1091
  OS_VERSION=$(. /etc/os-release && printf '%s' "${VERSION_ID:-unknown}")
  # shellcheck disable=SC1091
  OS_CODENAME=$(. /etc/os-release && printf '%s' "${VERSION_CODENAME:-}")
fi

SUPPORTED=1
case "$OS_ID" in
  debian | raspbian) [ "$OS_VERSION" = "13" ] || SUPPORTED=0 ;;
  *) SUPPORTED=0 ;;
esac

if [ "$DRY_RUN" -eq 1 ]; then
  say "Dry run: nothing will be changed."
else
  [ "$(id -u)" -eq 0 ] || die "run as root (sudo), or use --dry-run to see what would happen"
fi

say "Host: $OS_ID $OS_VERSION ${OS_CODENAME:+($OS_CODENAME)}"
if [ "$SUPPORTED" -eq 0 ]; then
  if [ "$DRY_RUN" -eq 1 ]; then
    say "Note: this is not Debian 13 or Raspberry Pi OS 64-bit. A real run would stop here;"
    say "      the plan below is for Debian 13."
    OS_CODENAME=trixie
  else
    die "unsupported system '$OS_ID $OS_VERSION': Debian 13 and Raspberry Pi OS 64-bit (Debian 13) only"
  fi
fi
[ -n "$OS_CODENAME" ] || OS_CODENAME=trixie

# Docker's repository has one path for Debian; Raspberry Pi OS 64-bit uses it too.
DOCKER_DEB_URL=https://download.docker.com/linux/debian
ARCH=$(dpkg --print-architecture 2>/dev/null || echo arm64)

# --- packages
say "[1/9] Base packages"
missing=""
for pkg in ca-certificates curl git gnupg openssh-client python3; do
  if dpkg -s "$pkg" >/dev/null 2>&1; then
    say "  $pkg: installed"
  else
    missing="$missing $pkg"
  fi
done
if [ -n "$missing" ]; then
  say "  to install:$missing"
  run apt-get update
  # shellcheck disable=SC2086  # word splitting of the package list is intended
  run apt-get install -y $missing
fi

# The first fingerprint of a key file (the primary key).
key_fingerprint() {
  gpg --show-keys --with-colons "$1" 2>/dev/null | awk -F: '/^fpr:/ { print $10; exit }'
}

say "[2/9] Docker's package repository"
SOURCES_TEXT="Types: deb
URIs: $DOCKER_DEB_URL
Suites: $OS_CODENAME
Components: stable
Architectures: $ARCH
Signed-By: $DOCKER_KEYRING"
if [ -f "$DOCKER_KEYRING" ]; then
  if [ "$DRY_RUN" -eq 0 ] && [ "$(key_fingerprint "$DOCKER_KEYRING")" != "$DOCKER_KEY_FINGERPRINT" ]; then
    die "$DOCKER_KEYRING is not Docker's signing key (fingerprint $DOCKER_KEY_FINGERPRINT); remove it and run again"
  fi
  say "  signing key: present"
else
  say "  signing key: to be downloaded to $DOCKER_KEYRING and checked against $DOCKER_KEY_FINGERPRINT"
  if [ "$DRY_RUN" -eq 1 ]; then
    say "  would run: curl -fsSL $DOCKER_DEB_URL/gpg, compare its fingerprint, install it as $DOCKER_KEYRING"
  else
    install -m 0755 -d /etc/apt/keyrings
    key_tmp=$(mktemp)
    curl -fsSL "$DOCKER_DEB_URL/gpg" -o "$key_tmp"
    [ "$(key_fingerprint "$key_tmp")" = "$DOCKER_KEY_FINGERPRINT" ] ||
      die "the key downloaded from $DOCKER_DEB_URL/gpg has an unexpected fingerprint; nothing was installed"
    install -m 0644 "$key_tmp" "$DOCKER_KEYRING"
  fi
fi
if [ -f "$DOCKER_SOURCES" ] && [ "$(cat "$DOCKER_SOURCES")" = "$SOURCES_TEXT" ]; then
  say "  $DOCKER_SOURCES: up to date"
else
  say "  $DOCKER_SOURCES: to be written"
  if [ "$DRY_RUN" -eq 1 ]; then
    say "  would write $DOCKER_SOURCES:"
    printf '%s\n' "$SOURCES_TEXT" | sed 's/^/    /'
  else
    printf '%s\n' "$SOURCES_TEXT" >"$DOCKER_SOURCES"
  fi
fi

say "[3/9] Docker Engine and the Compose plugin"
if dpkg -s docker-ce docker-compose-plugin >/dev/null 2>&1; then
  say "  installed"
else
  # Always refresh the package lists first: an earlier run may have been interrupted between
  # writing the repository and updating, and then apt would not know the packages.
  run apt-get update
  # shellcheck disable=SC2086  # word splitting of the package list is intended
  run apt-get install -y $DOCKER_PACKAGES
fi
if command -v systemctl >/dev/null 2>&1; then
  if [ "$DRY_RUN" -eq 1 ] || ! systemctl is-enabled --quiet docker 2>/dev/null; then
    run systemctl enable --now docker
  else
    say "  docker service: enabled"
  fi
fi

# The operating system's own updates: unattended-upgrades installed, its drop-in in place, and
# Debian's two daily apt timers enabled, which run it.
unattended_upgrades_step() {
  local target=$APT_CONF_DIR/$UNATTENDED_DROP_IN timer
  # dpkg-query's status, not `dpkg -s`: a package removed but not purged ("deinstall ok
  # config-files") counts as missing, so that the run the watch's alert asks for installs it again.
  if grep -q 'ok installed' <<<"$(dpkg-query -W -f='${Status}' unattended-upgrades 2>/dev/null)"; then
    say "  unattended-upgrades: installed"
  else
    run apt-get update
    run apt-get install -y unattended-upgrades
  fi
  if [ -f "$target" ] && [ "$(cat "$target")" = "$UNATTENDED_TEXT" ] &&
    [ "$(stat -c '%U:%G %a' "$target" 2>/dev/null)" = "$HOST_OWNER 644" ]; then
    say "  $target: up to date"
  elif [ "$DRY_RUN" -eq 1 ]; then
    say "  would write $target:"
    printf '%s\n' "$UNATTENDED_TEXT" | sed 's/^/    /'
  else
    unattended_tmp=$(mktemp)
    printf '%s\n' "$UNATTENDED_TEXT" >"$unattended_tmp"
    install -o "${HOST_OWNER%%:*}" -g "${HOST_OWNER##*:}" -m 0644 "$unattended_tmp" "$target"
    rm -f "$unattended_tmp"
    say "  $target: written"
  fi
  if ! command -v systemctl >/dev/null 2>&1; then
    say "  skipped the timers: this system has no systemd"
  else
    for timer in $UNATTENDED_TIMERS; do
      if [ "$DRY_RUN" -eq 0 ] && systemctl is-enabled --quiet "$timer" 2>/dev/null; then
        say "  $timer: enabled"
      else
        run systemctl enable --now "$timer"
      fi
    done
  fi
}

say "[4/9] The operating system's own updates (unattended-upgrades)"
unattended_upgrades_step

say "[5/9] Service user '$SERVICE_USER'"
if id -u "$SERVICE_USER" >/dev/null 2>&1; then
  say "  exists"
else
  run useradd --system --home-dir "$HOME_DIR" --create-home --shell /usr/sbin/nologin "$SERVICE_USER"
fi
if grep -qw docker <<<"$(id -nG "$SERVICE_USER" 2>/dev/null)"; then
  say "  is in the docker group"
else
  run usermod -aG docker "$SERVICE_USER"
fi

say "[6/9] Directories"
# The checkout is readable by everyone; the state and the backups hold secrets and are not.
for entry in "$APP_DIR:0755" "$DATA_DIR:0750" "$BACKUP_DIR:0750"; do
  dir=${entry%%:*}
  mode=${entry##*:}
  if [ -d "$dir" ] && [ "$(stat -c '%U' "$dir" 2>/dev/null || echo '?')" = "$SERVICE_USER" ]; then
    say "  $dir: ready"
  else
    run install -d -o "$SERVICE_USER" -g "$SERVICE_USER" -m "$mode" "$dir"
  fi
done

# The state directory: CAVE_DATA of $APP_DIR/.env (read by the cave command's own parser), else
# /var/lib/cave. The Install button's path unit watches a file in it.
STATE_DIR=$DATA_DIR
if [ -r "$APP_DIR/.env" ] && [ -d "$APP_DIR/ops/cave_ops" ] && command -v python3 >/dev/null 2>&1; then
  configured=$(python3 -I -B -c '
import sys
sys.path.insert(0, sys.argv[2])
from pathlib import Path
from cave_ops.envfile import load_env
value = load_env(Path(sys.argv[1])).get("CAVE_DATA", "")
print(Path(value) if value else "")
' "$APP_DIR/.env" "$APP_DIR/ops") || die "$APP_DIR/.env could not be read"
  STATE_DIR=${configured:-$DATA_DIR}
fi
case "$STATE_DIR" in
  /*) ;;
  *) die "CAVE_DATA in $APP_DIR/.env is not an absolute path: $STATE_DIR" ;;
esac
case "$STATE_DIR" in
  *[[:space:]\\]*) die "CAVE_DATA in $APP_DIR/.env contains a space or a backslash, which a systemd path unit cannot name: $STATE_DIR" ;;
esac
# For systemd a % starts a specifier; for sed's replacement & and | are special.
STATE_IN_UNIT=$(printf '%s' "${STATE_DIR//%/%%}" | sed -e 's/[&|]/\\&/g')

# A unit as it is installed: one that runs as the service user (cave-watch.service names `cave`)
# names the one given with --user; the path unit names the state directory.
unit_text() {
  sed -e "s/^User=cave\$/User=$SERVICE_USER/" \
    -e "s|^PathExists=/var/lib/cave/|PathExists=$STATE_IN_UNIT/|" "$UNITS_DIR/$1"
}

# The Install button's directories (concept section 4.6), once `./cave init` has made the state
# directory: Docker makes a missing bind-mount source itself, as root. Each is given to the owner
# of the state directory with its mode, on the directory itself and never on anything inside; a
# path that is a link or not a directory is left alone and reported.
UPDATE_DIRS_RIGHT=1
update_dirs() {
  local owner entry dir mode
  if [ ! -d "$STATE_DIR/.cave" ]; then
    say "  $STATE_DIR/.cave: not there yet; ./cave init makes the Install button's directories"
    return 0
  fi
  owner=$(stat -c '%u:%g' "$STATE_DIR")
  for entry in $UPDATE_DIRS; do
    dir=$STATE_DIR/${entry%%:*}
    mode=${entry##*:}
    if [ -L "$dir" ] || { [ -e "$dir" ] && [ ! -d "$dir" ]; }; then
      say "  $dir is a symbolic link or not a directory: left as it is. The Install button does"
      say "  not work until it is a directory: remove it, then run this script again."
      UPDATE_DIRS_RIGHT=0
      return 0
    fi
    if [ ! -e "$dir" ]; then
      run install -d -o "${owner%%:*}" -g "${owner##*:}" -m "$mode" "$dir"
    elif [ "$(stat -c '%u:%g %a' "$dir")" = "$owner $mode" ]; then
      say "  $dir: ready"
    else
      run chown -h "$owner" "$dir"
      run chmod "$mode" "$dir"
    fi
  done
}

# install_file SOURCE TARGET MODE: put a file of the checkout in place as it is, root's with its
# mode, unless it is there already; sets `changed` when it acts. A file with the right text that
# another user owns is put back too: root runs it, and its owner could change it.
install_file() {
  if cmp -s "$1" "$2" &&
    [ "$(stat -c '%U:%G %a' "$2" 2>/dev/null)" = "$HOST_OWNER ${3#0}" ]; then
    say "  $2: up to date"
  else
    run install -D -m "$3" "$1" "$2"
    changed=1
  fi
}

# Bluetooth, for Bluetooth room sensors (docs/bluetooth-sensors.md). Installed only when asked
# (--bluetooth), not because the machine has an adapter: on a laptop's Wi-Fi card Bluetooth shares
# the 2.4 GHz band, often the antenna, and Home Assistant's container is given the host's D-Bus for
# it, which a server that reads no Bluetooth sensor should not give. Once set up (its drop-in is
# there), every run keeps it up to date, with or without the option; no run removes it. The owner
# switches it off by removing the drop-in (the guide, part 7); a masked service is left masked, also
# one masked until the next boot (masked-runtime).
bluetooth_step() {
  local adapters enabled
  adapters=$(sh "$HOST_DIR/cave-bluetooth.sh" --adapters | paste -sd ',' - | sed 's/,/, /g')
  if [ "$BLUETOOTH" -eq 0 ] && [ ! -e "$SYSTEM_UNITS/$BLUETOOTH_DROP_IN" ]; then
    if [ -n "$adapters" ]; then
      say "  adapter $adapters: left alone"
      say "  (for Bluetooth room sensors: --bluetooth, docs/bluetooth-sensors.md)"
    else
      say "  no adapter: nothing to do"
    fi
    return 0
  fi
  if dpkg -s bluez >/dev/null 2>&1; then
    say "  bluez: installed"
  else
    run apt-get update
    run apt-get install -y bluez
  fi
  changed=0
  install_file "$UNITS_DIR/$BLUETOOTH_DROP_IN" "$SYSTEM_UNITS/$BLUETOOTH_DROP_IN" 0644
  if [ "$changed" -eq 1 ]; then
    run systemctl daemon-reload
  fi
  enabled=unknown
  if [ "$DRY_RUN" -eq 0 ]; then
    enabled=$(systemctl is-enabled bluetooth.service 2>/dev/null) || true
  fi
  if [ "$enabled" = masked ]; then
    # systemctl enable fails on a masked unit, and someone masked it on purpose.
    say "  bluetooth.service is masked: left as it is, neither enabled nor started"
    say "  (to use Bluetooth: sudo systemctl unmask bluetooth.service, then run this again;"
    say "  to switch it off for good: docs/bluetooth-sensors.md, part 7, way 3)"
  elif [ "$enabled" = masked-runtime ]; then
    # The same, masked until the next boot (systemctl mask --runtime).
    say "  bluetooth.service is masked until the next boot: left as it is, neither enabled nor started"
    say "  (to use Bluetooth: sudo systemctl unmask --runtime bluetooth.service, or reboot,"
    say "  then run this again)"
  else
    if [ "$DRY_RUN" -eq 0 ] && systemctl is-enabled --quiet bluetooth.service 2>/dev/null; then
      say "  bluetooth.service: enabled"
    else
      run systemctl enable bluetooth.service
    fi
    if [ -z "$adapters" ]; then
      # bluetooth.service starts only while /sys/class/bluetooth exists (its ConditionPathIsDirectory).
      say "  no adapter: bluetooth.service starts once one is there (a USB adapter plugged in)"
    elif [ "$DRY_RUN" -eq 0 ] && [ "$changed" -eq 0 ] &&
      systemctl is-active --quiet bluetooth.service 2>/dev/null; then
      say "  bluetooth.service: running"
    else
      # Started, or started again so that a changed drop-in counts.
      run systemctl restart bluetooth.service
    fi
  fi
  sh "$HOST_DIR/cave-bluetooth.sh" | sed 's/^/  /'
  say "  Home Assistant reads the sensors once its container is given Bluetooth"
  say "  (docs/bluetooth-sensors.md, \"Bluetooth for Home Assistant\")"
}

# ensure_directory PATH OWNER GROUP MODE
ensure_directory() {
  if [ -d "$1" ] && [ "$(stat -c '%U:%G %a' "$1" 2>/dev/null)" = "$2:$3 ${4#0}" ]; then
    say "  $1: ready"
  else
    run install -d -o "$2" -g "$3" -m "$4" "$1"
  fi
}

# The backup outside the home (--offsite): the two tools, the user rclone runs as, which can read
# the encrypted file in outbox/ and its own settings in config/ and nothing else of this system,
# and root's directory of keys. Before the units, whose timer needs them.
offsite_step() {
  local pkg wanted=""
  for pkg in age rclone; do
    if dpkg -s "$pkg" >/dev/null 2>&1; then
      say "  $pkg: installed"
    else
      wanted="$wanted $pkg"
    fi
  done
  if [ -n "$wanted" ]; then
    run apt-get update
    # shellcheck disable=SC2086  # word splitting of the package list is intended
    run apt-get install -y $wanted
  fi
  if id -u "$OFFSITE_USER" >/dev/null 2>&1; then
    say "  user $OFFSITE_USER: exists"
    if grep -qvxF "$OFFSITE_USER" <<<"$(id -nG "$OFFSITE_USER" | tr ' ' '\n')"; then
      die "the user $OFFSITE_USER is in another group than its own; it must be in none"
    fi
  else
    run useradd --system --user-group --home-dir "$OFFSITE_DIR" --no-create-home \
      --shell /usr/sbin/nologin "$OFFSITE_USER"
  fi
  ensure_directory "$OFFSITE_DIR" root "$OFFSITE_USER" 0750
  ensure_directory "$OFFSITE_DIR/config" "$OFFSITE_USER" "$OFFSITE_USER" 0700
  ensure_directory "$OFFSITE_DIR/outbox" root "$OFFSITE_USER" 0750
  # Root's own: the record, the lock and a download while it is checked.
  ensure_directory "$OFFSITE_DIR/private" root root 0700
  ensure_directory /etc/cave root root 0700
  ensure_directory "$OFFSITE_KEYS" root root 0700
  say "  next: docs/offsite.md (the provider in rclone's settings, the key, CAVE_OFFSITE_TO)"
}

say "[7/9] The backup outside the home"
if [ "$OFFSITE" -eq 0 ]; then
  say "  not set up (--offsite, docs/offsite.md)"
elif [ ! -d "$UNITS_DIR" ]; then
  say "  skipped: the script was copied on its own; give --offsite again to the run from the checkout,"
  say "  $APP_DIR/scripts/provision-host.sh --offsite"
else
  offsite_step
fi

# The timers of ENABLED_UNITS that are installed and disabled, one a line: a timer the owner switched
# off (docs/operations.md, "Turning automatic updates off"), which a run must not switch on again. Looked at
# before the units are installed: a unit that is not there yet is a new one, and is enabled.
# Only a state that systemd calls `disabled` counts; masked, linked or failed ones are not it.
disabled_timers() {
  local unit state
  for unit in $ENABLED_UNITS; do
    case "$unit" in
      *.timer) ;;
      *) continue ;;
    esac
    [ -e "$SYSTEM_UNITS/$unit" ] || continue
    state=$(systemctl is-enabled "$unit" 2>/dev/null || true)
    if [ "$state" = disabled ]; then
      printf '%s\n' "$unit"
    fi
  done
}

# enable_units KEPT_OFF: enable what ENABLED_UNITS lists; a timer named in KEPT_OFF (the output of
# disabled_timers) stays disabled, and the run says so.
enable_units() {
  local unit kept_off=$1
  for unit in $ENABLED_UNITS; do
    if grep -qxF "$unit" <<<"$kept_off"; then
      say "  $unit: disabled, as it was left; not enabled again"
      say "  (to switch it on: sudo systemctl enable --now $unit)"
    elif [ "$DRY_RUN" -eq 0 ] && systemctl is-enabled --quiet "$unit" 2>/dev/null; then
      say "  $unit: enabled"
    else
      # Timers and the path unit are started as well; the recovery runs at every boot and after
      # every update.
      case "$unit" in
        *.timer | *.path) run systemctl enable --now "$unit" ;;
        *) run systemctl enable "$unit" ;;
      esac
    fi
  done
}

say "[8/9] systemd units for the nightly update and backup, the watch, the Install button, Docker's wait for a nameserver and the battery guard"
UNITS_INSTALLED=0
if [ ! -d "$UNITS_DIR" ]; then
  say "  skipped: $UNITS_DIR does not exist (the script was copied on its own)."
  say "  Run $APP_DIR/scripts/provision-host.sh again once the repository is cloned there."
elif ! command -v systemctl >/dev/null 2>&1; then
  say "  skipped: this system has no systemd"
else
  kept_off=$(disabled_timers)
  changed=0
  for name in $HOST_SCRIPTS; do
    install_file "$HOST_DIR/$name.sh" "$SBIN_DIR/$name" 0755
  done
  install_file "$UNITS_DIR/$DOCKER_DROP_IN" "/etc/systemd/system/$DOCKER_DROP_IN" 0644
  if [ -e "$HAND_DROP_IN" ]; then
    say "  Note: $HAND_DROP_IN, made by hand for the same wait, is still"
    say "  there, so Docker waits twice. Remove it: sudo rm $HAND_DROP_IN, then"
    say "  sudo systemctl daemon-reload"
  fi
  # What the battery guard sees on this machine, so that a battery the firmware lists but the
  # machine does not have shows now and not at a shutdown (docs/operations.md).
  guard_says=$(env -u JOURNAL_STREAM sh "$HOST_DIR/cave-power-guard.sh" --dry-run 2>&1) ||
    guard_says="its dry run failed: $guard_says"
  say "  battery guard: $guard_says"
  for unit in $UNIT_FILES; do
    if unit_text "$unit" | cmp -s - "/etc/systemd/system/$unit"; then
      say "  $unit: up to date"
    elif unit_text "$unit" | cmp -s - "$UNITS_DIR/$unit"; then
      run install -m 0644 "$UNITS_DIR/$unit" "/etc/systemd/system/$unit"
      changed=1
    elif [ "$DRY_RUN" -eq 1 ]; then
      say "  would run: install -m 0644 $UNITS_DIR/$unit (with User=$SERVICE_USER) /etc/systemd/system/$unit"
      changed=1
    else
      unit_tmp=$(mktemp)
      unit_text "$unit" >"$unit_tmp"
      install -m 0644 "$unit_tmp" "/etc/systemd/system/$unit"
      rm -f "$unit_tmp"
      changed=1
    fi
  done
  if [ "$changed" -eq 1 ]; then
    run systemctl daemon-reload
  fi
  enable_units "$kept_off"
  # A path unit that systemd stopped (too many starts) or that watches an old path: afresh.
  if [ "$DRY_RUN" -eq 1 ]; then
    say "  would run: systemctl reset-failed cave-update-request.path cave-update-request.service"
    say "  would run: systemctl restart cave-update-request.path"
  elif [ "$changed" -eq 1 ] || ! systemctl is-active --quiet cave-update-request.path; then
    systemctl reset-failed cave-update-request.path cave-update-request.service 2>/dev/null || true
    run systemctl restart cave-update-request.path
  else
    say "  cave-update-request.path: watching $STATE_DIR/.cave/update/request"
  fi
  update_dirs
  # One release check now, so that Home Assistant shows the button at once, not at the next check.
  if [ "$DRY_RUN" -eq 1 ]; then
    say "  would run: systemctl start cave-release-check.service"
  elif [ ! -f "$APP_DIR/.env" ]; then
    say "  the release check runs once ./cave init has run (cave-release-check.timer)"
  elif ! systemctl start cave-release-check.service; then
    say "  the release check failed; journalctl -u cave-release-check.service says why"
  fi
  UNITS_INSTALLED=1
fi

say "[9/9] Bluetooth, only for Bluetooth room sensors"
if [ ! -d "$UNITS_DIR" ] || [ ! -d "$HOST_DIR" ]; then
  say "  skipped: the script was copied on its own; the run from the checkout looks at Bluetooth"
  if [ "$BLUETOOTH" -eq 1 ]; then
    say "  --bluetooth was given: give it again to the run from the checkout,"
    say "  $APP_DIR/scripts/provision-host.sh --bluetooth"
  fi
elif ! command -v systemctl >/dev/null 2>&1; then
  say "  skipped: this system has no systemd"
else
  bluetooth_step
fi

if [ "$DRY_RUN" -eq 1 ]; then
  say "Dry run finished: nothing was changed."
  exit 0
fi
[ "$UPDATE_DIRS_RIGHT" -eq 1 ] ||
  die "a directory of the Install button is a symbolic link or not a directory (above)"

# --- verify what the rest of the system relies on
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' ||
  die "python3 is older than 3.11; the cave command needs 3.11 or newer"
docker compose version >/dev/null || die "docker compose does not work"

if [ "$UNITS_INSTALLED" -eq 0 ]; then
  cat <<EOF

Done. Next, in this order (docs/install.md, "Get the code, and install the timers" and after):

  1. clone the repository into the empty $APP_DIR as $SERVICE_USER
  2. run $APP_DIR/scripts/provision-host.sh again: it installs the nightly update and backup
  3. then, as $SERVICE_USER in $APP_DIR: ./cave init, edit .env, ./cave check, ./cave up,
     ./cave bootstrap
     (to restore a backup onto this server instead, stop before ./cave init:
     docs/operations.md, "Onto a new server")
EOF
else
  cat <<EOF

Done. Next, as $SERVICE_USER in $APP_DIR (docs/install.md, "Create the configuration" and after):

  ./cave init, edit .env, ./cave check, ./cave up, ./cave bootstrap

To restore a backup onto this server instead, stop before ./cave init, which the restore replaces:
docs/operations.md, "Onto a new server".
EOF
fi
