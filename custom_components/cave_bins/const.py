"""Constants of the cave_bins integration (concept section 21)."""

from typing import Final

DOMAIN: Final = "cave_bins"

# The applied copy of bins.yaml and the dates that `cave apply` took from the calendar, relative
# to Home Assistant's configuration directory (concept section 21.3). Neither the edited file nor
# the calendar, which holds the home's address, is ever read here (T7).
APPLIED_FILE_PARTS: Final = ("cave", ".applied", "bins.yaml")
DATES_FILE_PARTS: Final = ("cave", ".applied", "bins-dates.json")

# What outlasts a restart: what was sent, and nothing else.
STORAGE_KEY: Final = DOMAIN
STORAGE_VERSION: Final = 1

# The entity of concept section 21.3.
SENSOR_ENTITY: Final = "sensor.cave_bins"
SERVICE_RELOAD: Final = "reload"

# The holiday's state (concept section 5.11), during which nothing is sent (T4).
HOLIDAY_ENTITY: Final = "sensor.cave_holiday"
HOLIDAY_STATE: Final = "holiday"

NOTIFY_SCRIPT: Final = "cave_notify"
