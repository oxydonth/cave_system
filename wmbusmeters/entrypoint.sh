#!/bin/sh
# The entry point of the wmbusmeters service of compose.yaml (concept sections 4.1 and 15.3), run
# by the image's BusyBox shell. Mounted read-only from the checkout at /cave/bin.
#
# 1. It refuses to start without the configuration `./cave apply` writes into
#    CAVE_DATA/wmbusmeters (mounted read-only at /cave/wmbusmeters), and without a meter file in
#    it: wmbusmeters without a meter prints the number of every device it hears
#    ("No meters configured. Printing id:s of all telegrams heard!", src/main.cc), the
#    neighbours' too, which must never happen (concept section 10).
# 2. It takes the receiver from CAVE_WMBUS_RECEIVER and CAVE_WMBUS_DEVICE (.env, concept section
#    4.2) and hands it to wmbusmeters as --overridedevice, so that the configuration is the same
#    whatever the receiver; the simulated home sets CAVE_WMBUS_RECEIVER to a command that streams
#    the simulator's telegrams (compose.sim.yaml).
# 3. It gives mosquitto_pub the broker login (CAVE_MQTT_USER and CAVE_MQTT_PASSWORD) in its options
#    file, $XDG_CONFIG_HOME/mosquitto_pub, never on a command line, where any process listing on
#    the server would show the password. XDG_CONFIG_HOME is /tmp/cave, on the container's tmpfs,
#    readable by root only; mosquitto_sub's options file there lets the owner watch the topics
#    (docs/hardware-acceptance.md, "The allocators by radio").
# 4. It passes wmbusmeters' log through and turns its warnings about a telegram of one of our
#    allocators that could not be decrypted into a retained message on
#    cave/radio/problem/<serial>, so that the costs' problem sensor names the reason (concept
#    section 15.9). wmbusmeters prints each of these warnings once per allocator and start
#    (src/wmbus.cc at tag 3.1.1); a number that is not in a meter file is never published.
#
# wmbusmeters runs as process 1 (exec), so that `docker stop` reaches it directly; the log goes
# through a named pipe to the reader in the background.
set -eu

CONFIG=/cave/wmbusmeters
TOPIC=cave/radio

fail() {
	printf 'wmbusmeters: %s\n' "$*" >&2
	exit 1
}

[ -f "$CONFIG/wmbusmeters.conf" ] ||
	fail "there is no $CONFIG/wmbusmeters.conf. Add radio: to cave/costs.yaml and run ./cave apply (docs/costs.md)."
meters=0
for meter in "$CONFIG"/wmbusmeters.d/*; do
	[ -f "$meter" ] && meters=$((meters + 1))
done
[ "$meters" -gt 0 ] ||
	fail "no allocator is configured for radio, so nothing is received. Run ./cave apply (docs/costs.md)."

receiver=${CAVE_WMBUS_RECEIVER:-}
case "$receiver" in
"")
	fail "no receiver: set CAVE_WMBUS_RECEIVER, and CAVE_WMBUS_DEVICE for a stick, in .env (docs/costs.md)."
	;;
rtlwmbus | rtlwmbus:* | rtlwmbus\(* | rtlwmbus\[*)
	device=$receiver
	;;
im871a | iu891a | amb8465 | cul)
	[ -n "${CAVE_WMBUS_DEVICE:-}" ] ||
		fail "CAVE_WMBUS_RECEIVER is $receiver, a stick: CAVE_WMBUS_DEVICE must name it, as /dev/serial/by-id/... (docs/costs.md)."
	device="$CAVE_WMBUS_DEVICE:$receiver:c1"
	;;
*)
	fail "CAVE_WMBUS_RECEIVER is \"$receiver\"; it must be im871a, iu891a, amb8465, cul or rtlwmbus (docs/costs.md)."
	;;
esac

umask 077
private=/tmp/cave
rm -rf "$private"
mkdir -m 700 "$private"
for tool in mosquitto_pub mosquitto_sub; do
	printf -- '-h mosquitto\n-p 1883\n-u %s\n-P %s\n' "${CAVE_MQTT_USER:?}" "${CAVE_MQTT_PASSWORD:?}" \
		>"$private/$tool"
done
export XDG_CONFIG_HOME="$private"

ours() {
	grep -qs "^id=$1\." "$CONFIG"/wmbusmeters.d/*
}

report() {
	while IFS= read -r line; do
		printf '%s\n' "$line"
		case "$line" in
		*"no key to decrypt payload"*) reason=key_missing ;;
		*"did you use the correct decryption key"*) reason=key_wrong ;;
		*"should have been encrypted, but was not"*) reason=not_encrypted ;;
		*) continue ;;
		esac
		rest=${line#* id: }
		serial=${rest%% *}
		case "$serial" in
		[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]) ;;
		*) continue ;;
		esac
		ours "$serial" || continue
		now=$(date -u +%Y-%m-%dT%H:%M:%SZ)
		mosquitto_pub -r -t "$TOPIC/problem/$serial" \
			-m "{\"reason\":\"$reason\",\"time\":\"$now\"}" || true
	done
}

log="$private/log"
mkfifo "$log"
report <"$log" &
exec /wmbusmeters/wmbusmeters --useconfig="$CONFIG" --overridedevice="$device" >"$log" 2>&1
