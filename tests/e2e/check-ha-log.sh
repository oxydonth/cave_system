#!/usr/bin/env bash
# Fails when Home Assistant logged an ERROR or CRITICAL line that is not on the allow-list below.
# The e2e job runs it for each stack it starts. Usage, from the repository root:
#
#   tests/e2e/check-ha-log.sh [docker compose options...]
#
# for example `tests/e2e/check-ha-log.sh -p cave-demo -f compose.yaml -f compose.sim.yaml
# --env-file data/demo/demo.env` for the demo.
set -euo pipefail

work=$(mktemp -d)
trap 'rm -rf "${work}"' EXIT

# Home Assistant colours its log lines; remove the escape sequences before matching.
docker compose "$@" logs --no-color --no-log-prefix homeassistant 2>&1 |
  sed 's/\x1b\[[0-9;]*m//g' > "${work}/ha.log"

# Log lines look like: 2026-11-15 12:00:00.000+01:00 ERROR (MainThread) [logger] message (the
# offset from UTC since Home Assistant 2026.11). If Home Assistant changed that format the filter
# below would find nothing and pass without looking.
line_format='^[0-9-]+ [0-9:.+-]+ (DEBUG|INFO|WARNING|ERROR|CRITICAL) '
lines=$(grep -cE "${line_format}" "${work}/ha.log" || true)
if [ "${lines}" -lt 10 ]; then
  echo "::error::only ${lines} log lines match the expected format; has Home Assistant's log format changed?"
  exit 1
fi

# Two known errors are taken out first, each with its whole traceback and nothing else.
#
# 1. One of aiohttp, the web server of Home Assistant: a large message to a browser that has just
# closed its connection fails in a task of aiohttp's own whose exception nobody retrieves, and
# asyncio reports it as "Task exception was never retrieved" (aio-libs/aiohttp issue 14060, open,
# in aiohttp 3.14.5 of Home Assistant 2026.11.3). The browser is gone, so nothing is lost. The
# dashboard check closes its pages while Home Assistant still sends; it showed on the ARM64
# runner, in one run of two (work package 20). Removed only if it is exactly that: the message
# line, then one traceback, not chained to another, whose every frame is in aiohttp and one of
# them in its WebSocket writer, and whose last line is that exception. The traceback ends at the
# next log line of Home Assistant, or at a line of the container's init, which is what follows
# when the container restarts right after (23 December 2026).
#
# 2. One of Home Assistant's Bluetooth integration (habluetooth 7.1.2), which the Shelly
# integration depends on and so sets up wherever a Shelly is (the demo's garage door; work
# package 21): in a container without the capabilities NET_ADMIN and NET_RAW it cannot reach
# BlueZ's management interface and says so as an error, with a PermissionError. Bluetooth still
# sets up; only its automatic recovery of a failed adapter is off. The system uses no Bluetooth
# (rule G7 of concept section 13.3 has the Shelly's own Bluetooth switched off). The owner decided
# on 2 December 2026 to accept this error on the server too: the Home Assistant container gets no
# extra rights (no NET_ADMIN, no NET_RAW), unless the server reads Bluetooth room sensors
# (compose.bluetooth.yaml, docs/bluetooth-sensors.md; the stacks here never do). That also
# settles the conflict with
# homeassistant/configuration.yaml, which leaves bluetooth, usb and stream out of default_config
# on purpose: the Shelly integration loads them all the same (bluetooth as its dependency, which
# needs usb; stream through its camera platform), and that is accepted with the error. No check
# on the server reads the log for errors; this one runs in the pipeline. Removed only if it is
# exactly that: the message line, then one traceback, not chained, whose every frame is in
# habluetooth and one of them in its BlueZ channel, and whose last line is that PermissionError.
#
# Anything else is still an error. tests/e2e/test_check_ha_log.py tries both. Plain POSIX awk
# only (index, substr, no regular expression across lines, no /dev/stderr): the runner's awk is
# mawk, a Mac's is BSD awk.
awk '
  function flush() {
    if (!inblock) return
    if (last == exception[kind] && tracebacks == 1 && chained == 0 && foreign == 0 && marked > 0) {
      known[kind]++
    } else {
      printf "%s", block
    }
    inblock = 0
    block = ""
  }
  function ends_with(text, tail) {
    return length(text) >= length(tail) && substr(text, length(text) - length(tail) + 1) == tail
  }
  function start(which) {
    inblock = 1
    kind = which
    block = $0 "\n"
    last = ""
    tracebacks = 0
    chained = 0
    foreign = 0
    marked = 0
  }
  BEGIN {
    message[1] = "[homeassistant] Error doing job: Task exception was never retrieved (task: None)"
    exception[1] = "aiohttp.client_exceptions.ClientConnectionResetError: Cannot write to closing transport"
    message[2] = "[habluetooth.manager] Missing required permissions for Bluetooth management. Automatic adapter recovery is unavailable. Add NET_ADMIN and NET_RAW capabilities to the container to enable it"
    exception[2] = "PermissionError: Missing NET_ADMIN/NET_RAW capabilities for Bluetooth management"
    known[1] = 0
    known[2] = 0
    inblock = 0
  }
  /^[0-9-]+ [0-9:.+-]+ (DEBUG|INFO|WARNING|ERROR|CRITICAL) / {
    flush()
    if (index($0, " ERROR (") > 0 && ends_with($0, message[1])) { start(1); next }
    if (index($0, " ERROR (") > 0 && ends_with($0, message[2])) { start(2); next }
  }
  # What the init of the container prints (s6-overlay) ends the block as a log line does: after
  # an error right before a restart, the first line of Home Assistant comes much later.
  /^s6-rc[-:]/ || /^\[[0-9][0-9]:[0-9][0-9]:[0-9][0-9]\] [A-Z]+: / { flush() }
  inblock {
    block = block $0 "\n"
    if ($0 != "") last = $0
    if ($0 == "Traceback (most recent call last):") tracebacks++
    # Not covered by counting tracebacks: a cause that was never raised (`raise X from Y()`) has
    # no traceback of its own, only its last line.
    if (index($0, "During handling of the above exception") > 0) chained++
    if (index($0, "The above exception was the direct cause") > 0) chained++
    if (substr($0, 1, 8) == "  File \"") {
      if (kind == 1) {
        if (index($0, "/site-packages/aiohttp/") == 0) foreign++
        if (index($0, "/site-packages/aiohttp/_websocket/writer.py\"") > 0) marked++
      } else {
        # habluetooth is compiled: its frames name its sources as src/habluetooth/...
        if (index($0, "\"src/habluetooth/") == 0 && index($0, "/site-packages/habluetooth/") == 0) foreign++
        if (index($0, "habluetooth/channels/bluez.py\"") > 0) marked++
      }
    }
    next
  }
  { print }
  END {
    flush()
    if (known[1] > 0) print "known aiohttp error (aio-libs/aiohttp issue 14060), not counted: " known[1] | "cat 1>&2"
    if (known[2] > 0) print "known Bluetooth error without NET_ADMIN/NET_RAW, not counted: " known[2] | "cat 1>&2"
  }
' "${work}/ha.log" > "${work}/ha.filtered"
mv "${work}/ha.filtered" "${work}/ha.log"

# Errors that are expected. Every entry is an extended regular expression matched against the
# whole log line, and says why it is harmless. Do not add one without a reason. There is none now.
allowed=(
  '^$'
)

# Errors and criticals of Home Assistant's logging, and every traceback: one printed to standard
# error outside logging, and also one that Home Assistant attaches to a line of any level,
# a WARNING logged with its exception included. That is stricter than ERROR alone, on purpose;
# allow-list a traceback below, with its reason, if one is ever harmless.
grep -E '^[0-9-]+ [0-9:.+-]+ (ERROR|CRITICAL) |^Traceback \(most recent call last\)' \
  "${work}/ha.log" > "${work}/errors.log" || true
for pattern in "${allowed[@]}"; do
  grep -vE "${pattern}" "${work}/errors.log" > "${work}/errors.next" || true
  mv "${work}/errors.next" "${work}/errors.log"
done
if [ -s "${work}/errors.log" ]; then
  echo "::error::Home Assistant logged errors that are not on the allow-list:"
  cat "${work}/errors.log"
  exit 1
fi
echo "no unexpected errors in ${lines} log lines"
