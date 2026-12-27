"""Constants for the cave_costs integration (concept section 15.9)."""

from datetime import timedelta
from typing import Final

DOMAIN: Final = "cave_costs"

# The applied copy of the cost configuration, and of the home description whose rooms it names,
# relative to Home Assistant's configuration directory (concept sections 4.2 and 4.5). The
# integration never reads the edited files next to them.
APPLIED_FILE_PARTS: Final = ("cave", ".applied", "costs.yaml")
HEATING_APPLIED_PARTS: Final = ("cave", ".applied", "heating.yaml")
# The applied cooling configuration, whose cooled rooms the cooling's costs name (work package 29).
COOLING_APPLIED_PARTS: Final = ("cave", ".applied", "cooling.yaml")

# Readings, corrections and what the reminders have asked (K10): the integration's own storage,
# which every backup contains.
STORAGE_KEY: Final = f"{DOMAIN}.readings"
STORAGE_VERSION: Final = 1
STORAGE_SAVE_DELAY_SECONDS: Final = 1
# The two counters of concept section 15.7, hour by hour (work package 28): their own storage,
# saved at least once an hour and when Home Assistant stops.
WEIGHTS_STORAGE_KEY: Final = f"{DOMAIN}.weights"
WEIGHTS_STORAGE_VERSION: Final = 1
WEIGHTS_SAVE_DELAY_SECONDS: Final = 10

# The scope of the figures for the whole flat; no room may take this id.
HOME: Final = "home"
# The flat's base share where it is split with the rooms; no room may take this id either.
BASE: Final = "base"

# How often the reminders are looked at, and how long "later" on a phone notification waits.
REMINDER_CHECK_INTERVAL: Final = timedelta(minutes=5)
POSTPONE: Final = timedelta(hours=3)
# How long a stop waits, in seconds, for a request that is on its way to the phone: less than the
# ten seconds `cave apply` gives a reload to answer.
STOP_WAIT: Final = 8
# A request that certainly did not leave (the phone app's action is not there) is tried again
# after these waits, only between these hours of the day (those the daily summary's time may
# name); then it is listed in Home Assistant instead.
RETRY_AFTER: Final = (timedelta(minutes=30), timedelta(hours=2), timedelta(hours=6))
RETRY_FROM_HOUR: Final = 6
RETRY_BEFORE_HOUR: Final = 22

# The path of the costs view on the heating dashboard (concept sections 4.5 and 15.8), which the
# reminders link to.
VIEW_PATH: Final = "/cave-heating/costs"

# Services (concept section 15.9).
SERVICE_RECORD_READING: Final = "record_reading"
SERVICE_CORRECT_READING: Final = "correct_reading"
SERVICE_CONFIRM_READING: Final = "confirm_reading"
SERVICE_RECORD_MONTHLY_INFORMATION: Final = "record_monthly_information"
SERVICE_RELOAD: Final = "reload"
SERVICE_CALCULATE: Final = "calculate"
SERVICE_MONTH: Final = "month"

# The companion app's notification actions: <prefix><radiator>|<month asked for>.
ACTION_READING: Final = "CAVE_COSTS_READING:"
ACTION_LATER: Final = "CAVE_COSTS_LATER:"
ACTION_REFERENCE: Final = "CAVE_COSTS_REFERENCE:"
