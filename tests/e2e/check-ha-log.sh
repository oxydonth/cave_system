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

# One known error of aiohttp, the web server of Home Assistant, is taken out first, with its whole
# traceback and nothing else: a large message to a browser that has just closed its connection
# fails in a task of aiohttp's own whose exception nobody retrieves, and asyncio reports it as
# "Task exception was never retrieved" (aio-libs/aiohttp issue 14060, open, in aiohttp 3.14.5 of
# Home Assistant 2026.11.3). The browser is gone, so nothing is lost. The dashboard check closes
# its pages while Home Assistant still sends; it showed on the ARM64 runner, in one run of two
# (work package 20). A block is removed only if it is exactly that: the message line, then one
# traceback, not chained to another, whose every frame is in aiohttp and one of them in its
# WebSocket writer, and whose last line is that exception. Anything else is still an error.
# tests/e2e/test_check_ha_log.py tries it. Plain POSIX awk only (index, substr, no regular
# expression across lines, no /dev/stderr): the runner's awk is mawk, a Mac's is BSD awk.
awk '
  function flush() {
    if (!inblock) return
    if (last == exception && tracebacks == 1 && chained == 0 && foreign == 0 && writer > 0) {
      known++
    } else {
      printf "%s", block
    }
    inblock = 0
    block = ""
  }
  function ends_with(text, tail) {
    return length(text) >= length(tail) && substr(text, length(text) - length(tail) + 1) == tail
  }
  BEGIN {
    message = "[homeassistant] Error doing job: Task exception was never retrieved (task: None)"
    exception = "aiohttp.client_exceptions.ClientConnectionResetError: Cannot write to closing transport"
    known = 0
    inblock = 0
  }
  /^[0-9-]+ [0-9:.+-]+ (DEBUG|INFO|WARNING|ERROR|CRITICAL) / {
    flush()
    if (index($0, " ERROR (") > 0 && ends_with($0, message)) {
      inblock = 1
      block = $0 "\n"
      last = ""
      tracebacks = 0
      chained = 0
      foreign = 0
      writer = 0
      next
    }
  }
  inblock {
    block = block $0 "\n"
    if ($0 != "") last = $0
    if ($0 == "Traceback (most recent call last):") tracebacks++
    if (index($0, "During handling of the above exception") > 0) chained++
    if (index($0, "The above exception was the direct cause") > 0) chained++
    if (substr($0, 1, 8) == "  File \"") {
      if (index($0, "/site-packages/aiohttp/") == 0) foreign++
      if (index($0, "/site-packages/aiohttp/_websocket/writer.py\"") > 0) writer++
    }
    next
  }
  { print }
  END {
    flush()
    if (known > 0) print "known aiohttp error (aio-libs/aiohttp issue 14060), not counted: " known | "cat 1>&2"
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
