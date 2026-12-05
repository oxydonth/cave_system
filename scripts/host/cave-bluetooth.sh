#!/bin/sh
# cave-bluetooth: what this server has for Bluetooth room sensors (docs/bluetooth-sensors.md).
# scripts/provision-host.sh installs it as /usr/local/sbin/cave-bluetooth on every server, and
# runs it to find the adapters and to say what is left to do. It changes nothing and needs no
# root.
#
# Usage: cave-bluetooth [--adapters]
#
#   (no option)  one line each: the adapters, whether rfkill has switched them off, BlueZ,
#                bluetooth.service, whether bluetoothd offers passive scanning (--experimental),
#                whether Home Assistant's container is given Bluetooth, and the Wi-Fi's band
#   --adapters   the adapters only, one per line, as "hci0 (USB 8087:0a2a)"; nothing without one
#
# Environment, for the tests:
#
#   CAVE_BLUETOOTH_SYS_DIR  read this instead of /sys/class (its bluetooth/, rfkill/ and net/)
#   CAVE_DIR                the checkout whose compose.override.yaml is looked at (default /opt/cave)

set -u

SYS=${CAVE_BLUETOOTH_SYS_DIR:-/sys/class}
CHECKOUT=${CAVE_DIR:-/opt/cave}
PROVISION="sudo $CHECKOUT/scripts/provision-host.sh --bluetooth"

case "${1:-}" in
  "" | --adapters) ;;
  --help | -h)
    sed -n '2,/^$/s/^# \{0,1\}//p' "$0"
    exit 0
    ;;
  *)
    printf 'cave-bluetooth: unknown option: %s (--adapters or --help)\n' "$1" >&2
    exit 2
    ;;
esac

# adapters: "hci0 (USB 8087:0a2a)" per adapter. A USB adapter's interface names its vendor and
# product in PRODUCT= of its uevent (hexadecimal without leading zeros); an adapter on a UART, as
# a Raspberry Pi's, has none and is named alone.
adapters() {
  for hci in "$SYS"/bluetooth/hci*; do
    [ -e "$hci" ] || continue
    name=${hci##*/}
    # hci0:1 and the like are connections, not adapters.
    case "$name" in *:*) continue ;; esac
    product=$(sed -n 's/^PRODUCT=//p' "$hci/device/uevent" 2>/dev/null | head -n 1)
    vendor=${product%%/*}
    rest=${product#*/}
    model=${rest%%/*}
    if [ -n "$product" ] && [ "$vendor" != "$product" ]; then
      printf '%s (USB %04x:%04x)\n' "$name" "0x$vendor" "0x$model"
    else
      printf '%s\n' "$name"
    fi
  done
}

if [ "${1:-}" = --adapters ]; then
  adapters
  exit 0
fi

found=$(adapters | paste -sd ',' - | sed 's/,/, /g')
say_line() { printf '%-28s %s\n' "$1:" "$2"; }

say_line "Adapters" "${found:-none}"

# rfkill: the kernel's switch per radio. A soft block is the system's (rfkill block, a key), a hard
# block a switch or the firmware's.
blocked=""
for switch in "$SYS"/rfkill/rfkill*; do
  [ -r "$switch/type" ] || continue
  [ "$(cat "$switch/type")" = bluetooth ] || continue
  if [ "$(cat "$switch/hard" 2>/dev/null)" = 1 ]; then
    blocked="hard: a switch or the firmware has it off"
  elif [ "$(cat "$switch/soft" 2>/dev/null)" = 1 ] && [ -z "$blocked" ]; then
    blocked="soft: sudo rfkill unblock bluetooth"
  fi
done
say_line "Switched off by rfkill" "${blocked:-no}"

installed=0
version=$(dpkg-query -W -f '${Status} ${Version}' bluez 2>/dev/null)
case "$version" in
  "install ok installed "*)
    installed=1
    say_line "BlueZ" "${version#install ok installed }"
    ;;
  *) say_line "BlueZ" "not installed ($PROVISION)" ;;
esac

if [ "$installed" -eq 1 ] && command -v systemctl >/dev/null 2>&1; then
  enabled=$(systemctl is-enabled bluetooth.service 2>/dev/null)
  active=$(systemctl is-active bluetooth.service 2>/dev/null)
  say_line "bluetooth.service" "${enabled:-unknown}, ${active:-unknown}"
  # Home Assistant scans passively only through BlueZ's advertisement monitor, which bluetoothd
  # offers with its experimental interfaces (docs/bluetooth-sensors.md).
  case "$(systemctl show -p ExecStart --value bluetooth.service 2>/dev/null)" in
    *--experimental*) say_line "Passive scanning" "offered (bluetoothd --experimental)" ;;
    *) say_line "Passive scanning" "not offered ($PROVISION)" ;;
  esac
fi

# Home Assistant's container: compose.bluetooth.yaml as the local override, or its lines in one.
if grep -qs '/run/dbus:/run/dbus' "$CHECKOUT/compose.override.yaml"; then
  say_line "Home Assistant's container" "given Bluetooth ($CHECKOUT/compose.override.yaml)"
else
  say_line "Home Assistant's container" "not given Bluetooth (docs/bluetooth-sensors.md)"
fi

# The Wi-Fi's band: on 2.4 GHz it shares the air, and on many laptops the antenna, with Bluetooth.
wifi=""
for interface in "$SYS"/net/*; do
  [ -e "$interface/phy80211" ] || continue
  name=${interface##*/}
  if command -v iw >/dev/null 2>&1; then
    frequency=$(iw dev "$name" link 2>/dev/null | sed -n 's/^[[:space:]]*freq:[[:space:]]*\([0-9]*\).*/\1/p' | head -n 1)
    if [ -z "$frequency" ]; then
      band="not connected"
    elif [ "$frequency" -lt 3000 ]; then
      band="2.4 GHz ($frequency MHz), the band Bluetooth uses"
    elif [ "$frequency" -lt 5925 ]; then
      band="5 GHz ($frequency MHz)"
    else
      band="6 GHz ($frequency MHz)"
    fi
  else
    band="band unknown (sudo apt-get install iw shows it)"
  fi
  wifi="${wifi:+$wifi; }$name, $band"
done
say_line "Wi-Fi" "${wifi:-none}"
exit 0
