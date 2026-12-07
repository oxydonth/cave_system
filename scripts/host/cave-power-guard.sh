#!/bin/sh
# cave-power-guard: shut a server that runs on its battery down cleanly before the battery is
# empty (docs/operations.md, "A server with a battery"). scripts/provision-host.sh installs it as
# /usr/local/sbin/cave-power-guard; cave-power-guard.timer runs it every minute, as root.
#
# It looks at every power supply under /sys/class/power_supply and does nothing
#
#   * on a machine without a battery of its own (a Raspberry Pi, a mini PC, a desktop). The
#     battery of a wireless mouse or keyboard is not one: its kernel driver marks it with the
#     scope "Device";
#   * on a machine that lists no adapter, no supply of the type "Mains" or "USB": a battery is
#     taken for the machine's own only beside the adapter that feeds it. Firmware of cheap mini PCs
#     may list a battery that is not there (0 %, "Discharging"), and a UPS's or a peripheral's
#     battery may lack the scope; without this they would shut the machine down after every boot;
#   * while any adapter is online, or while no battery is discharging (a laptop on its adapter,
#     also one that holds its battery at 60 % and reports "Not charging");
#   * while any battery is above the threshold, or its charge cannot be read;
#   * in the first 120 seconds after the boot, so that someone who switched the machine on during
#     a power cut can log in and stop the timer.
#
# Otherwise it says so in the journal and runs `systemctl poweroff`. It cannot switch the machine
# on again: once the power is back, press its power button, unless its firmware has a setting
# that starts it when the adapter gets power (docs/operations.md says why the guard sets no wake
# alarm).
#
# Usage: cave-power-guard [--dry-run]
#
#   --dry-run  say what it sees and what it would do, and never shut down. Needs no root.
#
# Environment:
#
#   CAVE_POWER_GUARD_LOW   the threshold in percent, a whole number from 1 to 99 (default 8).
#                          On the server: sudo systemctl edit cave-power-guard.service, then
#                          [Service] and Environment=CAVE_POWER_GUARD_LOW=15.
#   CAVE_POWER_SUPPLY_DIR  for the tests: read this instead of /sys/class/power_supply
#   CAVE_UPTIME_FILE       for the tests: read this instead of /proc/uptime

set -u

DEFAULT_LOW=8
BOOT_GRACE=120
SUPPLIES=${CAVE_POWER_SUPPLY_DIR:-/sys/class/power_supply}
UPTIME_FILE=${CAVE_UPTIME_FILE:-/proc/uptime}
DRY_RUN=0

case "${1:-}" in
  "") ;;
  --dry-run) DRY_RUN=1 ;;
  --help | -h)
    sed -n '2,/^$/s/^# \{0,1\}//p' "$0"
    exit 0
    ;;
  *)
    printf 'cave-power-guard: unknown option: %s (--dry-run or --help)\n' "$1" >&2
    exit 2
    ;;
esac

# The device and inode of this run's standard output, "<device>:<inode>" in decimal, read through
# file descriptor 3, which the caller points at it: GNU stat (Linux), or BSD stat (macOS, where the
# tests also run), which reads its standard input when given no file.
stdout_id() {
  stat -L -c '%d:%i' /dev/stdin <&3 2>/dev/null || stat -f '%d:%i' <&3 2>/dev/null
}

# Whether the output goes to the journal. systemd sets JOURNAL_STREAM to the device and inode of
# the stream it connects a service's output to; the variable is inherited, for example by a shell
# started from a systemd user service, so it counts only when it names this run's own standard
# output, as systemd.exec(5) recommends.
TO_JOURNAL=0
{
  if [ -n "${JOURNAL_STREAM:-}" ] && [ "$(stdout_id)" = "$JOURNAL_STREAM" ]; then
    TO_JOURNAL=1
  fi
} 3>&1

# log LEVEL TEXT: a line with its syslog level (4 warning, 6 info). In a terminal, and in the dry
# run, the text alone or, when the output goes to the journal, with the prefix <N> that systemd
# reads the level from. Under the timer (the journal, no dry run) a line of info is not written at
# all, so that a minute in which nothing happens leaves no line. The unit's LogLevelMax=notice is
# not enough for that: journald applies it to a service's own output by a file that systemd
# removes once the unit has ended, and a line that journald reads after this run has ended, as it
# can when it is busy, would be kept (issue #93).
log() {
  level=$1
  shift
  if [ "$TO_JOURNAL" -eq 0 ]; then
    printf '%s\n' "$*"
  elif [ "$level" -le 5 ] || [ "$DRY_RUN" -eq 1 ]; then
    printf '<%s>%s\n' "$level" "$*"
  fi
}

# The first line of a file of the kernel's, or nothing when it cannot be read.
value() {
  line=""
  { IFS= read -r line <"$1"; } 2>/dev/null
  printf '%s' "$line"
}

is_number() {
  case "$1" in
    "" | *[!0-9]*) return 1 ;;
    *) return 0 ;;
  esac
}

# The charge of a battery in percent: its capacity, or else energy or charge now against full.
percent() {
  pct=$(value "$1/capacity")
  if is_number "$pct"; then
    printf '%s' "$pct"
    return 0
  fi
  for kind in energy charge; do
    now=$(value "$1/${kind}_now")
    full=$(value "$1/${kind}_full")
    if is_number "$now" && is_number "$full" && [ "$full" -gt 0 ]; then
      printf '%s' $((now * 100 / full))
      return 0
    fi
  done
  return 1
}

LOW=${CAVE_POWER_GUARD_LOW:-$DEFAULT_LOW}
if ! is_number "$LOW" || [ "${#LOW}" -gt 2 ] || [ "$LOW" -lt 1 ]; then
  log 4 "CAVE_POWER_GUARD_LOW=$LOW is not a whole number from 1 to 99; using $DEFAULT_LOW %"
  LOW=$DEFAULT_LOW
fi

mains=""
adapters=0
batteries=0
discharging=0
low=0
seen=""
for supply in "$SUPPLIES"/*; do
  [ -r "$supply/type" ] || continue
  name=${supply##*/}
  case "$(value "$supply/type")" in
    Mains | USB)
      adapters=$((adapters + 1))
      [ "$(value "$supply/online")" = 1 ] && mains="$mains $name"
      ;;
    Battery)
      # A peripheral's battery, or a bay without its battery.
      [ "$(value "$supply/scope")" = Device ] && continue
      [ "$(value "$supply/present")" = 0 ] && continue
      batteries=$((batteries + 1))
      status=$(value "$supply/status")
      [ "$status" = Discharging ] && discharging=1
      if pct=$(percent "$supply"); then
        seen="$seen; battery $name: $pct % (${status:-no status})"
        [ "$pct" -le "$LOW" ] && low=$((low + 1))
      elif [ "$(value "$supply/capacity_level")" = Critical ]; then
        seen="$seen; battery $name: critical (${status:-no status})"
        low=$((low + 1))
      else
        seen="$seen; battery $name: charge unknown (${status:-no status})"
      fi
      ;;
  esac
done

if [ "$batteries" -eq 0 ]; then
  log 6 "No battery of this machine's own: nothing to do."
  exit 0
fi
seen="mains:${mains:- none online}$seen; threshold $LOW %"
if [ "$adapters" -eq 0 ]; then
  log 6 "$seen. No adapter (Mains or USB) among the power supplies, so the battery is not taken for this machine's own: nothing to do."
  exit 0
fi
if [ -n "$mains" ] || [ "$discharging" -eq 0 ]; then
  log 6 "$seen. Not on battery: nothing to do."
  exit 0
fi
if [ "$low" -lt "$batteries" ]; then
  log 6 "$seen. On battery, not down to the threshold: nothing to do."
  exit 0
fi
uptime=""
{ read -r uptime _ <"$UPTIME_FILE"; } 2>/dev/null
uptime=${uptime%%.*}
if is_number "$uptime" && [ "$uptime" -lt "$BOOT_GRACE" ]; then
  log 6 "$seen. On battery at or below the threshold, but the machine started $uptime s ago: nothing to do in its first $BOOT_GRACE s."
  exit 0
fi
if [ "$DRY_RUN" -eq 1 ]; then
  log 6 "$seen. On battery at or below the threshold: would run systemctl poweroff."
  exit 0
fi
log 4 "$seen. On battery at or below the threshold: shutting down (systemctl poweroff). Press the power button once the power is back."
exec systemctl poweroff
