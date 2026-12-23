"""Constants of the cave_cooling integration (concept section 14).

Durations and thresholds that steer the rules are not here: they come from the ``timing:`` block
of ``cave/cooling.yaml`` (``schema.py``).
"""

from typing import Final

from .texts import say

DOMAIN: Final = "cave_cooling"

# The applied copies, relative to Home Assistant's configuration directory (concept sections 4.2
# and 4.5). The edited files next to them are never read by the integration. The heating's is
# read for its rooms and their thermostats only (concept section 14.4).
APPLIED_FILE_PARTS: Final = ("cave", ".applied", "cooling.yaml")
HEATING_APPLIED_PARTS: Final = ("cave", ".applied", "heating.yaml")

# What has to outlast a restart (C11), written a moment after every change and when Home
# Assistant stops.
STORAGE_KEY: Final = f"{DOMAIN}.state"
STORAGE_VERSION: Final = 1
# The counts of care by use (work package 93, L14), a store of its own, written at least this
# often while a counted unit is on (L10).
CARE_KEY: Final = f"{DOMAIN}.care"
CARE_VERSION: Final = 1
CARE_LOOK_SECONDS: Final = 15 * 60.0
STORAGE_SAVE_DELAY_SECONDS: Final = 2

# The heating's entities cooling reads (concept sections 5.2 and 14.4).
HOME_MODE_ENTITY: Final = "select.cave_home_mode"
OCCUPIED_ENTITY: Final = "binary_sensor.cave_home_occupied"


def heating_reason_entity(room: str) -> str:
    """The heating room's reason sensor."""
    return f"sensor.cave_{room}_reason"


def heating_problem_entity(room: str) -> str:
    """The heating room's problem sensor, whose attribute ``thermostats`` C1 reads."""
    return f"binary_sensor.cave_{room}_problem"


# The entity IDs of concept section 14.5, per cooled room.
def climate_entity(room: str) -> str:
    """The cooled room: its cooling target, the deciding temperature and its off switch."""
    return f"climate.cave_cooling_{room}"


def reason_entity(room: str) -> str:
    """Why the room cools or does not."""
    return f"sensor.cave_cooling_{room}_reason"


def problem_entity(room: str) -> str:
    """On when something needs attention."""
    return f"binary_sensor.cave_cooling_{room}_problem"


def resume_entity(room: str) -> str:
    """Ends a change made at the unit (an override)."""
    return f"button.cave_cooling_{room}_resume"


# Care by use, by the room's and the entry's id.
def care_entity(room: str, entry: str) -> str:
    """On while the care is due."""
    return f"binary_sensor.cave_cooling_{room}_care_{entry}"


def care_done_entity(room: str, entry: str) -> str:
    """The care was done."""
    return f"button.cave_cooling_{room}_care_{entry}_done"


ROOM_DEVICE_PREFIX: Final = "cooled_room_"

# Services (concept section 14.5).
SERVICE_RELOAD: Final = "reload"
SERVICE_RESUME: Final = "resume"

# Attributes.
ATTR_REASON: Final = "reason"
ATTR_SOURCE: Final = "source"
ATTR_COOLING: Final = "cooling"
ATTR_UNIT_TARGET: Final = "unit_target"
ATTR_UNIT_REPORTED_TARGET: Final = "unit_reported_target"
ATTR_OVERRIDE_UNTIL: Final = "override_until"
ATTR_PROTECTION_UNTIL: Final = "protection_until"
ATTR_MESSAGES: Final = "messages"
ATTR_UNIT: Final = "unit"
ATTR_RADIATORS: Final = "radiators"

# Where notifications go (concept sections 4.5 and 6).
NOTIFY_SCRIPT: Final = "cave_notify"
# "Done" of a care (L13): ``CAVE_COOLING_CARE:<room>|<id>|<since>``.
CARE_ACTION: Final = "CAVE_COOLING_CARE"
PHONE_ACTION_EVENT: Final = "mobile_app_notification_action"
NOTIFICATION_TITLE: Final = say("title")
