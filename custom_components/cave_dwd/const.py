"""Constants of the cave_dwd integration (concept section 22)."""

from typing import Final

DOMAIN: Final = "cave_dwd"

# The applied copy of dwd.yaml, relative to Home Assistant's configuration directory.
APPLIED_FILE_PARTS: Final = ("cave", ".applied", "dwd.yaml")

# What outlasts a restart: the events a message was sent for, and nothing of the region.
STORAGE_KEY: Final = DOMAIN
STORAGE_VERSION: Final = 1
# The pollen forecast's own store: every region's values, and the last morning message.
POLLEN_STORAGE_KEY: Final = f"{DOMAIN}.pollen"

SENSOR_ENTITY: Final = "sensor.cave_weather_warnings"
SERVICE_RELOAD: Final = "reload"
SERVICE_TEST: Final = "test"
POLLEN_ENTITY: Final = "sensor.cave_pollen"
POLLEN_UNIQUE_ID: Final = "pollen"
# The ``kind`` of ``test`` that sends the pollen message.
POLLEN_KIND: Final = "pollen"

# Home Assistant's own integration of the German weather service and the names the guide gives its
# two sensors.
DWD_DOMAIN: Final = "dwd_weather_warnings"
CURRENT_KEY: Final = "current_warning_level"
ADVANCE_KEY: Final = "advance_warning_level"
CURRENT_NAME: Final = "sensor.dwd_current"
ADVANCE_NAME: Final = "sensor.dwd_advance"

OPEN_WINDOWS: Final = "sensor.cave_open_windows"
NOTIFY_SCRIPT: Final = "cave_notify"
CLEAR_SCRIPT: Final = "cave_notify_clear"
