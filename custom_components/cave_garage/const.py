"""Constants of the cave_garage integration (concept section 13).

Durations that steer the rules are not here: they come from ``cave/garage.yaml`` (``schema.py``).
"""

from typing import Final

from .texts import say

DOMAIN: Final = "cave_garage"

# The applied copy of the garage door's configuration, relative to Home Assistant's
# configuration directory (concept sections 4.2 and 4.5). The edited file next to it is never
# read by the integration.
APPLIED_FILE_PARTS: Final = ("cave", ".applied", "garage.yaml")

# What has to outlast a restart (concept section 13.3, G2 and G8): a standing problem, when the
# door left closed and whether that was reported, and when the arrival rule last opened.
STATE_STORAGE_KEY: Final = f"{DOMAIN}.state"
# The switch for arrival opening has a file of its own (concept section 13.4), written at every
# change, so that `cave backup` can leave it out: after a restore it is off.
SWITCH_STORAGE_KEY: Final = f"{DOMAIN}.arrival_opening"
STORAGE_VERSION: Final = 1

# The entity IDs of concept section 13.5.
COVER_ENTITY: Final = "cover.cave_garage_door"
ARRIVAL_SWITCH_ENTITY: Final = "switch.cave_garage_arrival_opening"
PROBLEM_ENTITY: Final = "binary_sensor.cave_garage_problem"
CLEAR_BUTTON_ENTITY: Final = "button.cave_garage_clear_problem"
DEVICE_ID: Final = "garage_door"

# Services (concept section 13.5).
SERVICE_RELOAD: Final = "reload"
SERVICE_CLEAR_PROBLEM: Final = "clear_problem"

# Where notifications go (concept sections 4.5 and 6).
NOTIFY_SCRIPT: Final = "cave_notify"
NOTIFICATION_TITLE: Final = say("title")
