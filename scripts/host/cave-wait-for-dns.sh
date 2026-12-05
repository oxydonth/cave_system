#!/bin/sh
# cave-wait-for-dns: at boot, hold Docker's start until /etc/resolv.conf names a nameserver, for
# at most five minutes (docs/operations.md, "Name resolution at boot"). scripts/provision-host.sh
# installs it as /usr/local/sbin/cave-wait-for-dns, and the drop-in
# /etc/systemd/system/docker.service.d/cave-wait-for-dns.conf runs it before dockerd.
#
# Why: a container on the host's network, as Home Assistant's, gets a copy of /etc/resolv.conf
# when it starts and keeps it until it is started again. A server on Wi-Fi may reach
# network-online.target before its DHCP client has written the file; Docker then started Home
# Assistant with an empty copy, and every name failed to resolve until the container was
# restarted. After a power cut the FRITZ!Box starts again too, and can take minutes to hand out
# addresses: hence five minutes and not one or two.
#
# Any nameserver line counts, a loopback one included: the stub of systemd-resolved
# (127.0.0.53) or a local dnsmasq is on the host's own network, which Home Assistant shares, and
# follows the network as it changes; Docker passes the host's real servers to the containers on
# its own networks. A file that is missing, a link that leads nowhere yet, and a file with only
# comments or other options do not count.
#
# It always ends with status 0, so that Docker starts in any case: the heating must not wait
# for the internet. When no nameserver came, it says so, and Home Assistant needs a restart once
# the network is there (sudo -u cave ./cave restart homeassistant, in /opt/cave).
#
# Environment, for the tests: CAVE_RESOLV_CONF, read instead of /etc/resolv.conf.

set -u

RESOLV_CONF=${CAVE_RESOLV_CONF:-/etc/resolv.conf}
WAIT=300

has_nameserver() {
  grep -Eq '^nameserver[[:space:]]+[^[:space:]#;]' "$RESOLV_CONF" 2>/dev/null
}

waited=0
while ! has_nameserver; do
  if [ "$waited" -ge "$WAIT" ]; then
    printf 'cave-wait-for-dns: no nameserver in %s after %s s; Docker starts without one. Once the network is there, restart Home Assistant: sudo -u cave ./cave restart homeassistant (in /opt/cave)\n' \
      "$RESOLV_CONF" "$WAIT"
    exit 0
  fi
  sleep 1
  waited=$((waited + 1))
done
printf 'cave-wait-for-dns: %s names a nameserver (waited %s s)\n' "$RESOLV_CONF" "$waited"
exit 0
