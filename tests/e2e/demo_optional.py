"""What the running demo shows for each optional block of ``heating.yaml`` and each optional file.

A scenario of ``test_scenarios.py`` reads these entities on the running demo;
``tests/demo/test_demo_optional.py``, without Docker, fails when a block or a file of the demo is
neither here nor in ``COVERED_ELSEWHERE``. Standard library only, so that both can import it.
"""

from __future__ import annotations

from typing import Final

# The state an entity must have: one of these, or with None any state but "unavailable" (a value
# that depends on the time the demo has run, such as "unknown" before the first measurement).
Expected = tuple[str, ...] | None
ON_OR_OFF: Final = ("on", "off")

SHOWN: Final[dict[str, dict[str, Expected]]] = {
    "outdoor_humidity": {
        "sensor.balkon_humidity": ("80.0",),
        "binary_sensor.cave_winter_garden_airing_damp": ON_OR_OFF,
    },
    "window_reminder": {"switch.cave_window_reminder": ON_OR_OFF},
    "airing_reminder": {"switch.cave_airing_reminder": ON_OR_OFF},
    "dry_air": {"switch.cave_dry_air": ON_OR_OFF},
    "radiator_check": {"sensor.cave_living_room_radiator": None},
    "holiday": {"switch.cave_holiday": ("off",)},
    "mould": {
        "switch.cave_mould_protection": ("off",),
        "sensor.cave_living_room_mould_risk": ("low", "elevated", "high"),
    },
    "leaving_note": {"switch.cave_leaving_note": ON_OR_OFF},
    "guest_mode": {"input_boolean.demo_guest_mode": ("off",)},
    "days_off": {
        "switch.cave_day_off_today": ("off",),
        "switch.cave_day_off_tomorrow": ("off",),
    },
    "summer_hints": {"switch.cave_summer_hints": ON_OR_OFF},
    "watched_rooms": {
        "sensor.cave_watched_rooms": ("1",),
        "sensor.wintergarten_temperature": None,
        "sensor.wintergarten_humidity": None,
    },
    "batteries.yaml": {
        "sensor.cave_batteries": ("0",),
        "sensor.wohnzimmer_battery": None,
        "sensor.wohnzimmer_fenster_battery": None,
    },
    "bins.yaml": {"sensor.cave_bins": None},
    "household.yaml": {"todo.demo_shopping": ("0",), "calendar.demo_home": ("off",)},
    "cameras.yaml": {
        "event.demo_camera_motion": None,
        # Off from its making, and the camera's own rule keeps it so while somebody is home.
        "switch.demo_camera_motion_detection": ("off",),
    },
    "tv.yaml": {"media_player.demo_tv": ("off",)},
}

# Blocks and files that other scenarios or the dashboard check already look at.
COVERED_ELSEWHERE: Final[dict[str, str]] = {
    "outdoor_temperature": "the scenarios of the summer mode",
    "summer": "the scenarios of the summer mode",
    "insights": "the scenario of the minutes a window is open",
    "preheat": "the scenario of the pre-heat switch",
    "costs.yaml": "the scenarios of the costs",
    "garage.yaml": "the scenarios of the garage door",
    "cooling.yaml": "the scenarios of the air conditioner",
    "lamps.yaml": "the scenario that leaves and comes home",
    "laundry.yaml": "the scenario of the two machines",
    "plan.yaml": "the dashboard check in the browser",
}

# The ids of the automations that the new files bring, by their beginning.
AUTOMATION_IDS: Final = ("cave_camera_", "cave_household_", "cave_tv_")
