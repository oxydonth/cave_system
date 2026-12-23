"""Constants of the cave_laundry integration (concept section 17).

The thresholds and durations that steer the rules are not here: they come from
``cave/laundry.yaml`` (``schema.py``), with the defaults set there.
"""

from typing import Final

from .texts import say

DOMAIN: Final = "cave_laundry"

# The applied copy of the laundry's configuration, relative to Home Assistant's configuration
# directory (concept sections 4.2 and 4.5). The edited file next to it is never read here.
APPLIED_FILE_PARTS: Final = ("cave", ".applied", "laundry.yaml")

# What outlasts a restart (concept section 17.3, L7): each machine's state, the start of its run,
# the energy reading at that start, and what the run has seen so far.
STORAGE_KEY: Final = DOMAIN
STORAGE_VERSION: Final = 1
# Every run that ended, kept for good in a store of its own (work package 84, rule Y6).
RUNS_KEY: Final = f"{DOMAIN}.runs"
RUNS_VERSION: Final = 1

# The entity IDs of concept section 17.4, by the machine's id.
SENSOR_ENTITY: Final = "sensor.cave_laundry_{}"
EMPTIED_ENTITY: Final = "button.cave_laundry_{}_emptied"
PROBLEM_ENTITY: Final = "binary_sensor.cave_laundry_{}_problem"

# The service of concept section 17.4.
SERVICE_RELOAD: Final = "reload"
SERVICE_MONTH: Final = "month"

# Where notifications go (concept sections 4.5 and 6), and the button on the phone (L4): the
# action sent back by the Home Assistant phone app is ``CAVE_LAUNDRY_EMPTIED:<id>|<ended>``,
# ``<ended>`` being the moment the run ended, in whole seconds since the Unix epoch.
NOTIFY_SCRIPT: Final = "cave_notify"
CLEAR_SCRIPT: Final = "cave_notify_clear"
NOTIFICATION_TITLE: Final = say("title")
EMPTIED_ACTION: Final = "CAVE_LAUNDRY_EMPTIED"
PHONE_ACTION_EVENT: Final = "mobile_app_notification_action"
