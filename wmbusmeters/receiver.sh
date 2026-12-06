# shellcheck shell=sh
# The receiver's device for wmbusmeters' --overridedevice (concept sections 4.2 and 15.3), from
# CAVE_WMBUS_RECEIVER, CAVE_WMBUS_DEVICE and CAVE_WMBUS_PPM of .env. Sourced by entrypoint.sh,
# mounted read-only from the checkout at /cave/bin; tests/ops/test_wmbus_receiver.py runs it with
# the server's /bin/sh. `./cave check` refuses the same values first (ops/cave_ops/radio.py).
#
# CAVE_WMBUS_PPM corrects an RTL-SDR stick's frequency error in parts per million: wmbusmeters
# 3.1.1 hands `rtlwmbus(ppm=<n>)` to rtl_sdr as `-p <n>` on a shell command line
# (src/wmbus_rtlwmbus.cc), so nothing but an optional minus sign and digits may reach it. This
# guard is for CAVE_WMBUS_PPM only: the forms of CAVE_WMBUS_RECEIVER passed on as they are
# (`rtlwmbus(...`, `rtlwmbus:...`) hand their extras to the same command line, which is accepted
# because .env is the owner's own file, readable by the owner only, and trusted.

# Print the device; or print why there is none and return 1.
receiver_device() {
	receiver=${CAVE_WMBUS_RECEIVER:-}
	ppm=${CAVE_WMBUS_PPM:-}
	if [ -n "$ppm" ]; then
		digits=${ppm#-}
		case "$digits" in
		"" | *[!0-9]*)
			printf 'CAVE_WMBUS_PPM is "%s"; it must be a whole number of ppm from -1000 to 1000, such as 17 or -5 (docs/costs.md).\n' "$ppm"
			return 1
			;;
		esac
		# Without leading zeros, at most four digits, at most 1000: no arithmetic on what may be
		# a number too large for the shell.
		while [ "${digits#0}" != "$digits" ] && [ "${#digits}" -gt 1 ]; do
			digits=${digits#0}
		done
		if [ "${#digits}" -gt 4 ] || [ "$digits" -gt 1000 ]; then
			printf 'CAVE_WMBUS_PPM is "%s"; it must be a whole number of ppm from -1000 to 1000, such as 17 or -5 (docs/costs.md).\n' "$ppm"
			return 1
		fi
		if [ "$receiver" != rtlwmbus ]; then
			printf 'CAVE_WMBUS_PPM is set, but it corrects only an RTL-SDR stick, CAVE_WMBUS_RECEIVER=rtlwmbus; it is "%s" (docs/costs.md).\n' "$receiver"
			return 1
		fi
	fi
	case "$receiver" in
	"")
		printf 'no receiver: set CAVE_WMBUS_RECEIVER, and CAVE_WMBUS_DEVICE for a stick, in .env (docs/costs.md).\n'
		return 1
		;;
	rtlwmbus)
		if [ -n "$ppm" ]; then
			printf 'rtlwmbus(ppm=%s)\n' "$ppm"
		else
			printf 'rtlwmbus\n'
		fi
		;;
	rtlwmbus:* | rtlwmbus\(* | rtlwmbus\[*)
		printf '%s\n' "$receiver"
		;;
	im871a | iu891a | amb8465 | cul)
		if [ -z "${CAVE_WMBUS_DEVICE:-}" ]; then
			printf 'CAVE_WMBUS_RECEIVER is %s, a stick: CAVE_WMBUS_DEVICE must name it, as /dev/serial/by-id/... (docs/costs.md).\n' "$receiver"
			return 1
		fi
		printf '%s:%s:c1\n' "$CAVE_WMBUS_DEVICE" "$receiver"
		;;
	*)
		printf 'CAVE_WMBUS_RECEIVER is "%s"; it must be im871a, iu891a, amb8465, cul or rtlwmbus (docs/costs.md).\n' "$receiver"
		return 1
		;;
	esac
}
