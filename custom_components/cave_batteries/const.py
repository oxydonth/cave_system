"""Constants of cave_batteries."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "cave_batteries"
SENSOR_ENTITY: Final = "sensor.cave_batteries"
APPLIED_FILE_PARTS: Final = ("cave", ".applied", "batteries.yaml")
STORAGE_KEY: Final = "cave_batteries"
STORAGE_VERSION: Final = 1
SERVICE_RELOAD: Final = "reload"
NOTIFY_SCRIPT: Final = "cave_notify"
# The notification package's helper with the level of "Low battery", and the level without it.
LOW_HELPER: Final = "input_text.cave_notify_battery_below"
LOW_DEFAULT: Final = 20.0
# The device labels of concept section 6, as the notification package finds them.
IGNORE_LABEL: Final = "cave_ignore"
WATCH_LABEL: Final = "cave_watch"
