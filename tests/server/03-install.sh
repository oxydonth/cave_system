#!/usr/bin/env bash
# shellcheck disable=SC1091,SC2016 # lib.sh is found at run time; commands for the machine are in single quotes, to expand there
# Part "install": docs/install.md, steps 5 to 8, as the service user in /opt/cave: init, .env,
# pull, check, up, bootstrap, then apply with a room. The machine has no coordinator and no
# FRITZ!Box, which is a home before its devices: COMPOSE_PROFILES and the FRITZ! variables stay
# empty, exactly as install.md says for that case. CAVE_ALERT_URL points at the alert receiver
# in the machine from here on, so every later part also shows which alerts went out.

. "$(dirname "$0")/lib.sh"
part install

# The machine's Docker, for root (the nightly update) and the service user, logs in to ghcr.io
# with the job's token when the workflow gives it (GHCR_TOKEN; not for a pull request from a
# fork): ghcr.io has failed anonymous pulls with "unauthorized" for a while (December 2026). It
# is the pipeline's, not the server's: the guide's server pulls anonymously, and the token expires
# with the job. The token goes in on standard input, never on a command line.
log_in_to_ghcr() {
  local user
  for user in root cave; do
    printf '%s\n' "${GHCR_TOKEN}" |
      vm "sudo -u ${user} -H docker login ghcr.io --username ${GITHUB_ACTOR:-github-actions} --password-stdin" ||
      return 1
  done
}

# The alert receiver, as a service of its own that comes back after a reboot or a power cut. The
# token in the URL is made here; the receiver refuses a request without it.
start_the_alert_receiver() {
  local token
  token=$(openssl rand -hex 16)
  remember alert-token "${token}"
  vm_put "${SERVER_TESTS}/alert_receiver.py" alert_receiver.py || return 1
  vm_script << EOF
set -e
sudo install -d -m 0755 /opt/alert-receiver /var/lib/alert-receiver
sudo install -m 0644 alert_receiver.py /opt/alert-receiver/alert_receiver.py
sudo tee /etc/systemd/system/alert-receiver.service > /dev/null << 'UNIT'
[Unit]
Description=The rehearsal's alert receiver (CAVE_ALERT_URL)
After=network.target

[Service]
Environment=ALERT_TOKEN=${token}
ExecStart=/usr/bin/python3 /opt/alert-receiver/alert_receiver.py /var/lib/alert-receiver/alerts.jsonl

[Install]
WantedBy=multi-user.target
UNIT
sudo systemctl daemon-reload
sudo systemctl enable --now alert-receiver.service
for _ in \$(seq 50); do
  curl -s -o /dev/null http://127.0.0.1:8090/ && exit 0
  sleep 0.2
done
exit 1
EOF
}

# docs/install.md, step 6: the owner edits .env as the service user. Here: the alert URL. It
# reaches the service user's sed on standard input, so that sudo's log of the command line, which
# goes to the journal, does not hold the token: a later check looks for it there.
set_the_alert_url() {
  vm 'sudo -u cave sh -c '\''url=$(cat); sed -i "s|^CAVE_ALERT_URL=.*|CAVE_ALERT_URL=${url}|" /opt/cave/.env'\'' &&
      sudo -u cave grep -c "^CAVE_ALERT_URL=http://:" /opt/cave/.env' \
    <<< "http://:$(recall alert-token)@127.0.0.1:8090/cave"
}

apply_a_room() {
  vm 'sudo -u cave cp /opt/cave/tests/tools/golden/one_room/heating.yaml /var/lib/cave/homeassistant/cave/heating.yaml &&
      cd /opt/cave && sudo -u cave ./cave apply'
}

memory_and_containers() {
  vm 'free -m; sudo docker stats --no-stream; sudo docker image ls; df -h /'
}

step "start the alert receiver in the machine" start_the_alert_receiver
step "cave init" cave init
check ".env is the service user's, mode 600" equals "cave 600" vm "stat -c '%U %a' /opt/cave/.env"
check "init created the state directory's entries as the service user's" \
  equals "" vm 'sudo find /var/lib/cave ! -user cave'
check "init recorded that the stack was not started yet (stopped on purpose)" \
  vm 'sudo test -f /var/lib/cave/.cave/stopped.json'
check "a second init changes nothing" contains '^Nothing to do: already initialised\.$' cave init
step "fill in .env: CAVE_ALERT_URL" set_the_alert_url
if [ -n "${GHCR_TOKEN:-}" ]; then
  # Not a step: a failed login leaves the pulls anonymous, as on a real server.
  log_in_to_ghcr || echo "::warning::the machine's Docker could not log in to ghcr.io; its pulls stay anonymous"
fi
step "pull the images (docker compose pull, as the service user; tried again when the registry fails)" \
  retried vm 'cd /opt/cave && time sudo -u cave docker compose pull --quiet'
step "cave check" cave check
step "cave up" cave up
step "cave ps" cave ps
check "cave status before the first-run setup names the release" \
  contains "^Release: +$(recall tag1)\$" cave status
check "cave status before the first-run setup says the stack is healthy" \
  contains '^Stack: +healthy$' cave status
step "cave bootstrap" cave bootstrap
check "the script token is the service user's, mode 600" \
  equals "cave 600" vm "sudo stat -c '%U %a' /var/lib/cave/homeassistant/.cave/token"
step "describe a room and apply it" apply_a_room
check "apply recorded the dashboard it made, so nothing is owed: release 1, the file's checksum" \
  equals "cave $(head_commit) same" dashboard_record
check "a home without lamps.yaml: no directory of generated automations, nothing to load (18.4)" \
  equals "absent null" lamps_state
check "a second bootstrap changes nothing and leaves the stack healthy" \
  contains '^Stack healthy\.$' cave bootstrap
check "a home without laundry.yaml: no applied copy and no entity of cave_laundry (17.4)" \
  equals "absent 0" laundry_state
# `cave check` as the service user once Home Assistant has run and keeps files in .storage that
# only root may read: it passes on its copy, names what it left out, and removes the copy.
check_after_home_assistant_ran() {
  vm 'cd /opt/cave && out=$(sudo -u cave ./cave check 2>&1); status=$?; printf "%s\n" "$out"
      echo "exit status ${status}"; sudo ls -A /var/lib/cave/.cave
      [ "${status}" -eq 0 ] && printf "%s\n" "$out" | grep -q "as this user may not read them" &&
        ! sudo test -e /var/lib/cave/.cave/check'
}
check "cave check as the service user after the first start: passes, names root's files, its copy gone" \
  check_after_home_assistant_ran
# Work package 59: what the provisioning installed is the checkout's, compared as the service user
# reads it (the units are world-readable), with the service user's name in `User=cave` and all.
check "cave status: the installed units and scripts are the checkout's" \
  contains "^Host files: +the installed units and scripts are the checkout's \\([0-9]+ compared\\)\$" cave status
check "cave status exits 0: healthy, the starter release, heating.yaml applied" exits 0 cave status
check "cave status: heating.yaml applied, no changes since" \
  contains '^heating\.yaml: +applied, no changes since$' cave status
check "nothing in /opt/cave is root's after the first up (hardware-acceptance 6.4)" \
  equals "" vm 'sudo find /opt/cave -user root'
check "the mount points packages and custom_components/cave_heating are not root's (6.4)" \
  equals "cave cave" vm "sudo stat -c '%U' /var/lib/cave/homeassistant/packages /var/lib/cave/homeassistant/custom_components/cave_heating | xargs"
check "the watch, run by its unit as the service user, finds the stack healthy" \
  contains 'The stack is healthy\.' \
  run_the_watch
check "the watch's journal has no permission problem with Docker" \
  lacks '[Pp]ermission denied' vm 'sudo journalctl -u cave-watch.service --no-pager -o cat'
# Work package 36: Home Assistant's container as Compose starts it, from compose.yaml alone and
# with compose.bluetooth.yaml (docs/bluetooth-sensors.md), in a one-off container beside the running
# stack that runs only this: whether it sees the host's D-Bus, and on it BlueZ (installed by the
# part provision), and which of NET_ADMIN, NET_RAW and MKNOD it has.
container_bluetooth() {
  vm_script << EOF
cd /opt/cave
sudo -u cave docker compose $* run --rm --no-deps --entrypoint python3 homeassistant -c '
import asyncio, os
status = open("/proc/self/status").read().splitlines()
caps = int([line for line in status if line.startswith("CapEff")][0].split()[1], 16)
bus = os.path.exists("/run/dbus/system_bus_socket")
bluez = "-"
if bus:
    from dbus_fast import BusType, Message
    from dbus_fast.aio import MessageBus
    async def ask():
        connection = await MessageBus(bus_type=BusType.SYSTEM).connect()
        reply = await connection.call(Message(destination="org.freedesktop.DBus",
            path="/org/freedesktop/DBus", interface="org.freedesktop.DBus",
            member="ListActivatableNames"))
        connection.disconnect()
        return "org.bluez" in reply.body[0]
    bluez = asyncio.run(ask())
print(f"dbus={bus} bluez={bluez} NET_ADMIN={bool(caps >> 12 & 1)} NET_RAW={bool(caps >> 13 & 1)} MKNOD={bool(caps >> 27 & 1)}")
'
EOF
}

check "from compose.yaml alone, Home Assistant's container has no D-Bus, no NET_ADMIN, no NET_RAW and no MKNOD" \
  contains '^dbus=False bluez=- NET_ADMIN=False NET_RAW=False MKNOD=False$' container_bluetooth
check "with compose.bluetooth.yaml it reaches the host's system bus, BlueZ there, with NET_ADMIN and NET_RAW, still no MKNOD" \
  contains '^dbus=True bluez=True NET_ADMIN=True NET_RAW=True MKNOD=False$' \
  container_bluetooth -f compose.yaml -f compose.bluetooth.yaml
# The containers as they run, after the first start and `cave bootstrap` (container_rights.py).
step "copy container_rights.py" vm_put "${SERVER_TESTS}/container_rights.py" container_rights.py
check "the running containers have the rights compose.yaml asks for, and were refused nothing" \
  exits 0 vm 'sudo python3 container_rights.py cave-mosquitto-1 cave-homeassistant-1'
# Work package 53: the server's configuration, read only, against lists in tests/server.
# list_of FILE: the lines of a list, without comments and blank lines.
list_of() {
  sed -e 's/#.*//' -e 's/[[:space:]]*$//' -e '/^$/d' "${SERVER_TESTS}/$1"
}

# The sockets that listen, against listening.txt: one line per difference.
listening_differences() {
  local sockets
  sockets=$(vm 'sudo ss -Hlntup') || return 1
  python3 "${SERVER_TESTS}/listening.py" "${SERVER_TESTS}/listening.txt" <<< "${sockets}"
}

modes_of_the_listed_paths() {
  vm "sudo stat -c '%n %U %a' $(list_of modes.txt | awk '{ print $1 }' | xargs)"
}

# Each unit of unit-exposure.txt whose overall exposure is above its bound, or cannot be read:
# "<unit> <level> > <bound>". Every unit's level goes to the log.
exposures_above_their_bounds() {
  local report
  report=$(vm "for unit in $(list_of unit-exposure.txt | awk '{ print $1 }' | xargs); do
      printf '%s ' \"\${unit}\"; sudo systemd-analyze security --no-pager \"\${unit}\" | tail -n 1
    done") || return 1
  printf '%s\n' "${report}" >&2
  awk 'NR == FNR { bound[$1] = $2; next }
    {
      level = ""
      for (i = 2; i <= NF; i++) if ($i ~ /^[0-9]+\.[0-9]+$/) level = $i
      if (level == "" || level + 0 > bound[$1] + 0) print $1, (level == "" ? "unknown" : level), ">", bound[$1]
    }' <(list_of unit-exposure.txt) <(printf '%s\n' "${report}")
}

# The operating system's own updates, as the provisioning set them up (docs/operations.md, "The
# server's own updates"): the two switches as apt reads them, "<lists> <upgrade>".
periodic_switches() {
  vm 'eval "$(apt-config shell L APT::Periodic::Update-Package-Lists U APT::Periodic::Unattended-Upgrade)"; echo "${L:-unset} ${U:-unset}"'
}

# origins_include PATTERN: unattended-upgrade, in a dry run (which installs nothing), names the
# pattern among the origins it allows. Its line goes to the log; tried again by the caller, since
# Debian's daily apt run may hold apt's lock for a while.
origins_include() {
  local said
  said=$(vm 'sudo unattended-upgrade --dry-run --debug 2>&1 | grep "^Allowed origins are:"') || return 1
  echo "${said}"
  grep -qF -- "$1" <<< "${said}"
}

# The reboot's three settings as apt reads them: "<reboot> <with users> <time>".
reboot_settings() {
  vm 'eval "$(apt-config shell R Unattended-Upgrade::Automatic-Reboot W Unattended-Upgrade::Automatic-Reboot-WithUsers T Unattended-Upgrade::Automatic-Reboot-Time)"; echo "${R:-unset} ${W:-unset} ${T:-unset}"'
}

check "the sockets that listen after cave up are those of tests/server/listening.txt" \
  equals "" listening_differences
check "every path the provisioning and the commands create has the owner and mode of tests/server/modes.txt" \
  equals "$(list_of modes.txt)" modes_of_the_listed_paths
check "no unit of cave is more exposed than tests/server/unit-exposure.txt allows (systemd-analyze security)" \
  equals "" exposures_above_their_bounds
check "unattended-upgrades is installed and both daily apt timers are enabled" \
  equals "enabled enabled" \
  vm 'dpkg -s unattended-upgrades > /dev/null && systemctl is-enabled apt-daily.timer apt-daily-upgrade.timer | xargs'
check "the provisioning's drop-in of unattended-upgrades is there, root's, mode 644" \
  equals "root:root 644" vm "stat -c '%U:%G %a' /etc/apt/apt.conf.d/52cave-unattended-upgrades"
check "apt reads both switches as on" equals "1 1" periodic_switches
check "unattended-upgrade allows Debian's stable updates (a dry run says so)" \
  wait_until 600 10 origins_include 'origin=Debian,codename=trixie-updates,label=Debian'
check "unattended-upgrade allows Docker's repository" \
  wait_until 600 10 origins_include 'origin=Docker,label=Docker CE'
check "it reboots when an update needs it, at 05:00, also with someone logged in" \
  equals "true true 05:00" reboot_settings
check "the watch says the operating system's updates are switched on" \
  contains '^OS updates: switched on; ' \
  run_the_watch
check "and alerted nothing about them" \
  lacks 'Alert sent: .*(reboot|OS updates)' vm 'sudo journalctl -u cave-watch.service --no-pager -o cat'
check "cave status has the line about them" contains '^OS updates: +switched on; ' cave status
step "memory, containers and images, for the size budget" memory_and_containers
