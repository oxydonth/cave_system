"""Constants of the cave_update integration (concept section 4.6)."""

from datetime import timedelta
from pathlib import Path
from typing import Final

DOMAIN: Final = "cave_update"

# The two directories the server shares with the Home Assistant container (compose.yaml): the
# release file and the last request, read-only, and the request directory, writable.
STATUS_DIR: Final = Path("/cave/update/status")
REQUEST_DIR: Final = Path("/cave/update/request")

DEVICE_ID: Final = "cave_system"
DEVICE_NAME: Final = "cave_system"
UPDATE_ENTITY: Final = "update.cave_system"
CHECK_BUTTON_ENTITY: Final = "button.cave_system_check_for_updates"

# The systemd unit on the server that takes a request (concept section 4.6).
PATH_UNIT: Final = "cave-update-request.path"

# How often the files are read: every 30 seconds, every 5 while a run or a request is under way.
READ_INTERVAL: Final = timedelta(seconds=30)
BUSY_READ_INTERVAL: Final = timedelta(seconds=5)
# How long Install waits for the server to take its request, and how often it looks, in seconds.
TAKE_TIMEOUT: Final = 60.0
TAKE_POLL: Final = 1.0
# How much longer Install waits while the server runs a check, in seconds: the request service
# takes the next request only once the check has ended, and the check's unit ends it after two
# minutes at most (the server waits 150 seconds for it).
CHECK_TAKE_WAIT: Final = 150.0

ISSUE_NOT_SET_UP: Final = "button_not_set_up"
