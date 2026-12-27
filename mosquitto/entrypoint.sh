#!/bin/sh
# The entry point of the mosquitto service of compose.yaml (concept sections 4.1 and 10), run by
# the image's BusyBox shell as root. Mounted read-only from the checkout with mosquitto.conf and
# the access control list, at /mosquitto/config.
#
# Mosquitto 2.0 warns about an access control list that others may read or that is not its own
# user's ("Future versions will refuse to load this file", lib/misc_mosq.c), and the checkout's
# file is both. So the list is copied to /mosquitto/acl, on a tmpfs of the container and outside
# every bind mount, at every start, the broker's user's and readable by it alone; then the image's
# own entry point runs with the image's own command. mosquitto.conf reads the copy. The tmpfs is
# empty at every start, so the copy is always the checkout's list. The mode is set before the
# owner: only the capability FOWNER, which this container does not have (compose.yaml), could
# change the mode of a file that is the broker's.
set -eu

rm -f /mosquitto/acl
cp /mosquitto/config/acl /mosquitto/acl
chmod 0600 /mosquitto/acl
chown mosquitto:mosquitto /mosquitto/acl
exec /docker-entrypoint.sh /usr/sbin/mosquitto -c /mosquitto/config/mosquitto.conf
