#!/usr/bin/env bash
# The server's internet unplugged, for the part "unplugged" (08-unplugged.sh). Runs as root in the
# rehearsal's machine, never on the runner:
#
#   unplug.sh on      install and start a unit that blocks now and at every boot, before Docker
#   unplug.sh off     let traffic out again and remove the unit (harmless when there is none)
#   unplug.sh block   the rules themselves, what the unit runs
#
# Refused, in IPv4 and IPv6: everything the machine's own processes send (OUTPUT: Home Assistant
# is on the host network) and everything its containers send over a bridge (FORWARD and Docker's
# DOCKER-USER) to an address outside the private, link-local and multicast ranges, and every DNS
# question that leaves the machine or a container, also to a private address: the machine's
# resolver is QEMU's, which asks the runner's.
#
# Not refused: loopback (the broker, the release server and the alert receiver of the rehearsal),
# private addresses other than for DNS (the runner's SSH into the machine arrives from 10.0.2.2
# and its answers go back there, DHCP, the Docker networks) and whatever comes in. The runner
# itself, its job's agent and its contact with GitHub are not touched: no rule is set there.

set -euo pipefail

CHAIN=REHEARSAL-UNPLUGGED
SCRIPT=/usr/local/sbin/rehearsal-unplug
UNIT=rehearsal-unplug.service

block() {
  local ipt from net nets
  for ipt in iptables ip6tables; do
    if [ "${ipt}" = iptables ]; then
      nets="127.0.0.0/8 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 169.254.0.0/16 224.0.0.0/4 255.255.255.255/32"
    else
      nets="::1/128 fc00::/7 fe80::/10 fec0::/10 ff00::/8"
    fi
    "${ipt}" -w -N "${CHAIN}" 2> /dev/null || "${ipt}" -w -F "${CHAIN}"
    "${ipt}" -w -A "${CHAIN}" -o lo -j RETURN
    "${ipt}" -w -A "${CHAIN}" -p udp --dport 53 -j REJECT
    "${ipt}" -w -A "${CHAIN}" -p tcp --dport 53 -j REJECT
    for net in ${nets}; do
      "${ipt}" -w -A "${CHAIN}" -d "${net}" -j RETURN
    done
    # A reset refuses a connection at once, without the kernel's rate limit on ICMP errors.
    "${ipt}" -w -A "${CHAIN}" -p tcp -j REJECT --reject-with tcp-reset
    "${ipt}" -w -A "${CHAIN}" -j REJECT
    # Docker makes DOCKER-USER only if it is not there, and never empties it.
    "${ipt}" -w -N DOCKER-USER 2> /dev/null || true
    for from in OUTPUT FORWARD DOCKER-USER; do
      "${ipt}" -w -C "${from}" -j "${CHAIN}" 2> /dev/null || "${ipt}" -w -I "${from}" 1 -j "${CHAIN}"
    done
  done
}

allow() {
  local ipt from
  for ipt in iptables ip6tables; do
    for from in OUTPUT FORWARD DOCKER-USER; do
      while "${ipt}" -w -D "${from}" -j "${CHAIN}" 2> /dev/null; do :; done
    done
    if "${ipt}" -w -S "${CHAIN}" > /dev/null 2>&1; then
      "${ipt}" -w -F "${CHAIN}"
      "${ipt}" -w -X "${CHAIN}"
    fi
  done
}

case ${1:-} in
  on)
    install -m 0755 "$0" "${SCRIPT}"
    cat > "/etc/systemd/system/${UNIT}" << UNIT_FILE
[Unit]
Description=The rehearsal's unplugged internet
Before=docker.service

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=${SCRIPT} block

[Install]
WantedBy=multi-user.target
UNIT_FILE
    systemctl daemon-reload
    systemctl enable --now "${UNIT}"
    ;;
  off)
    # The way out first: whatever goes wrong with the unit, the later parts have their internet.
    allow
    if [ -e "/etc/systemd/system/${UNIT}" ]; then
      systemctl disable --now "${UNIT}"
      rm -f "/etc/systemd/system/${UNIT}" "${SCRIPT}"
      systemctl daemon-reload
    fi
    ;;
  block) block ;;
  *)
    echo "usage: unplug.sh on|off|block" >&2
    exit 64
    ;;
esac
