"""The device-by-capability matrix: which capability applies to which device, and why not.

This module is the single source for the matrix. Each capability is tested by one test function
named ``test_<capability>``, parametrised with :func:`devices` so that the test IDs read as
``test_<capability>[<device>]``, or ``[<device>-<variant>]`` where the capability has variants
(the unconfirmed hardware behaviours of concept section 12, for example). The variants are
declared here too, so the matrix notices one that did not run. A device the capability does not
apply to is still a parameter, skipped with the reason given here, so nothing is silently absent.
``tests/devices/matrix.py`` turns the test results into the table for the pipeline's job summary
and shows a capability, or a variant, that has no test for a device it applies to as a gap.

It imports nothing from Home Assistant, so the matrix script can use it on its own.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Final

# Column order of the matrix, with the names shown in its header.
HEATING_DEVICES: Final[dict[str, str]] = {
    "TRV-ZBT": "Sonoff TRV Gen2 (TRV-ZBT)",
    "TRVZB": "Sonoff TRVZB",
    "BTH-RA": "Bosch Thermostat II (BTH-RA)",
    "FRITZ-302": "FRITZ!Smart Thermo 302",
    "SNZB-02P": "Sonoff SNZB-02P",
    "SNZB-04P": "Sonoff SNZB-04P",
    "FRITZ-440": "FRITZ!Smart Control 440",
    "FRITZ-350": "FRITZ!Smart Control 350",
}
SHELLY: Final = "SHELLY-1G4"
PLUG: Final = "SHELLY-PLUG-M-G3"
REMOTE: Final = "SBBT-104CUS"
PORTASPLIT: Final = "PORTASPLIT"
PORTASPLIT_COOL: Final = "PORTASPLIT-COOL"
COOLING_DEVICES: Final[dict[str, str]] = {
    PORTASPLIT: "Midea PortaSplit",
    PORTASPLIT_COOL: "Midea PortaSplit Cool",
}
ALLOCATOR: Final = "QCALORIC-5.5"
DEVICES: Final[dict[str, str]] = {
    **HEATING_DEVICES,
    SHELLY: "Shelly 1 Gen4 (garage door)",
    PLUG: "Shelly Plug M Gen3 (lamp)",
    REMOTE: "Shelly BLU RC Button 4 ZB (remote)",
    **COOLING_DEVICES,
    ALLOCATOR: "QUNDIS Q caloric 5.5 (allocator by radio)",
}
NOT_HEATING: Final = "the garage door's relay and contact, not a heating device"
NOT_THE_GARAGE: Final = "a heating device; the garage door's Shelly has rows of its own"
NOT_COOLED: Final = "the air conditioner, not a heating device; it has rows of its own"
NOT_GARAGE_COOLER: Final = "the air conditioner; the garage door's Shelly is not one"
NOT_AN_AIR_CONDITIONER: Final = "not an air conditioner; the PortaSplit has rows of its own"
NOT_AN_ALLOCATOR: Final = "not an allocator; the allocator by radio has rows of its own"
NOT_THE_ALLOCATOR: Final = (
    "a heat cost allocator received by radio for the costs, not part of the control of the "
    "heating, the garage door or the air conditioner"
)
THERMOSTATS: Final = ("TRV-ZBT", "TRVZB", "BTH-RA", "FRITZ-302")
ZIGBEE_THERMOSTATS: Final = ("TRV-ZBT", "TRVZB", "BTH-RA")
SONOFF: Final = ("TRV-ZBT", "TRVZB")
SENSORS: Final = ("SNZB-02P", "SNZB-04P", "FRITZ-440", "FRITZ-350")
FRITZ_SENSORS: Final = ("FRITZ-440", "FRITZ-350")

NOT_A_THERMOSTAT: Final = "a sensor, not a thermostat"
NOT_A_SENSOR: Final = "a thermostat; the room sensors have rows of their own"
ROOM_ROW: Final = (
    "the room's sensor and contact take part in every room scenario; the rows are per thermostat"
)
FRITZ_ROOM_ROW: Final = (
    "the room scenarios run with the Zigbee sensor and contact; a FRITZ! home with a 440 and "
    "350s runs them in tests/fritz_home/test_sensors.py"
)
NO_LAST_SEEN: Final = (
    "not judged by age: every poll of the box is a report, so it counts as fresh while the box "
    "reports it present (see sensor_stays_fresh_while_it_reports and sensor_not_present_and_back)"
)
FRITZ_OWN_SENSOR: Final = (
    "regulates on its own sensor; it has no external temperature input (concept 3.1)"
)
REFUSALS: Final = (
    "summer-mode",
    "holiday-mode",
    "key-lock",
    "lock-not-yet-polled-refused",
    "lock-not-yet-polled-ignored",
)

# Open findings: a case in which the integration or a simulator does not do what the concept
# requires, by name (F1, F2, ...) with its description and the fix that closes it. A capability
# names the cases it marks in its ``findings``; :func:`devices` makes each a strict expected
# failure. F1, F2 and F3 were fixed by pull request #15, F4 (a live room sensor in a perfectly
# steady room taken for stale, issue #21) by work package 10. None is open.
FINDINGS: Final[dict[str, str]] = {}


@dataclass(frozen=True)
class Capability:
    """One row of the matrix."""

    title: str
    section: str
    applies: tuple[str, ...]
    # Reasons for the devices the capability does not apply to; every other device needs one.
    not_applicable: Mapping[str, str] = field(default_factory=dict)
    # The cases each applicable device runs, if more than one; every one must run.
    variants: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    # Test IDs (``<device>`` or ``<device>-<variant>``) that are an open finding: name of FINDINGS.
    findings: Mapping[str, str] = field(default_factory=dict)

    def reason(self, device: str) -> str:
        """Why the capability does not apply to ``device``."""
        return self.not_applicable[device]

    def test_ids(self, device: str) -> tuple[str, ...]:
        """The test IDs that must run for ``device`` (none where it does not apply)."""
        if device not in self.applies:
            return ()
        if self.variants:
            return tuple(f"{device}-{variant}" for variant in self.variants[device])
        return (device,)


def _thermostats(title: str, section: str = "Every thermostat", **extra: Any) -> Capability:
    return Capability(
        title, section, THERMOSTATS, dict.fromkeys(SENSORS, NOT_A_THERMOSTAT), **extra
    )


def _only(
    title: str,
    section: str,
    applies: Sequence[str],
    reasons: Mapping[str, str],
    **extra: Any,
) -> Capability:
    return Capability(title, section, tuple(applies), dict(reasons), **extra)


_SILENT_ZIGBEE = {
    "FRITZ-302": "DECT: the simulator assumes the box learns a dial turn at once (sim/README.md; "
    "not confirmed on hardware), and a thermostat out of range is reported as not present "
    "(covered by offline_and_back)",
    **dict.fromkeys(SENSORS, NOT_A_THERMOSTAT),
}
_SONOFF_ONLY = {
    "BTH-RA": "has no sensor selection: it uses the remote value while it is fresher than "
    "30 minutes (sim/README.md)",
    "FRITZ-302": FRITZ_OWN_SENSOR,
    **dict.fromkeys(SENSORS, NOT_A_THERMOSTAT),
}
_FEED = {"FRITZ-302": FRITZ_OWN_SENSOR, **dict.fromkeys(SENSORS, NOT_A_THERMOSTAT)}
_FRITZ_ONLY = {
    **dict.fromkeys(
        ZIGBEE_THERMOSTATS, "a behaviour of the FRITZ!Box; Zigbee2MQTT reports a write at once"
    ),
    **dict.fromkeys(SENSORS, NOT_A_THERMOSTAT),
}
_FRITZ_REFUSALS = {
    **dict.fromkeys(
        ZIGBEE_THERMOSTATS,
        "Zigbee2MQTT never refuses a command towards Home Assistant: a failed write is only "
        "logged, so it shows as an unanswered command "
        "(covered by unanswered_command_resent_then_flagged)",
    ),
    **dict.fromkeys(SENSORS, NOT_A_THERMOSTAT),
}
_LATE_REPORT = {
    **dict.fromkeys(
        ZIGBEE_THERMOSTATS,
        "Zigbee2MQTT reports a write at once or, from a silent device, never: no report of a "
        "command can arrive late",
    ),
    **dict.fromkeys(SENSORS, NOT_A_THERMOSTAT),
}
_CLAMP = {
    "TRV-ZBT": "its range, 5 to 30 °C, is the default: the check needs a range narrower than it",
    "TRVZB": "its range, 4 to 35 °C, is wider than the default: the check needs a narrower one",
    "BTH-RA": "its range, 5 to 30 °C, is the default: the check needs a range narrower than it",
    **dict.fromkeys(SENSORS, NOT_A_THERMOSTAT),
}
_ROOMS = {
    **dict.fromkeys(("SNZB-02P", "SNZB-04P"), ROOM_ROW),
    **dict.fromkeys(FRITZ_SENSORS, FRITZ_ROOM_ROW),
}
_CONTACT_ONLY = {
    **dict.fromkeys(THERMOSTATS, NOT_A_SENSOR),
    "SNZB-02P": "a climate sensor, no contact",
    "FRITZ-440": "a climate sensor, no contact",
}
_SENSOR_ONLY = {
    **dict.fromkeys(THERMOSTATS, NOT_A_SENSOR),
    "SNZB-04P": "a contact, no temperature",
    "FRITZ-350": "a contact, no temperature",
}
_FRITZ_SENSORS_ONLY = {
    **dict.fromkeys(THERMOSTATS, NOT_A_SENSOR),
    **dict.fromkeys(("SNZB-02P", "SNZB-04P"), "Zigbee2MQTT discovery, covered by the rows above"),
}
_440_ONLY = {
    **dict.fromkeys(THERMOSTATS, NOT_A_SENSOR),
    "SNZB-02P": "the box's own correction from a FRITZ! sensor; a Zigbee sensor feeds the "
    "external input (feed_reaches_external_input)",
    "SNZB-04P": "a contact, no temperature",
    "FRITZ-350": "a contact, no temperature",
}

CAPABILITIES: Final[dict[str, Capability]] = {
    # --- every thermostat model -------------------------------------------------------------
    "discovery": _thermostats("Discovery: entities, entity IDs, range and step"),
    "rounding_to_the_step": _thermostats(
        "Rounded half up to the step: room targets arrive on it, the Bosch input on 0.2 K",
        variants={
            "TRV-ZBT": ("room-step", "boost-off-grid"),
            "TRVZB": ("room-step", "boost-off-grid"),
            "BTH-RA": ("room-step", "boost-off-grid", "input-0.2-step"),
            "FRITZ-302": ("room-step", "boost-off-grid"),
        },
    ),
    "clamping_to_the_range": _only(
        "The room offers the device's range: a target beyond it is refused, its ends are sent",
        "Every thermostat",
        ("FRITZ-302",),
        _CLAMP,
    ),
    "heat_off_and_back_to_heat": _thermostats("Heat, off, back to heat: the command forms"),
    "command_confirmed_by_report": _thermostats("A command is confirmed by the device's report"),
    "unanswered_command_resent_then_flagged": _thermostats(
        "An unanswered command is resent, then flagged unresponsive"
    ),
    "dial_becomes_room_override": _thermostats("A dial turned on the device is the room override"),
    "mode_changed_on_device_is_put_back": _thermostats(
        "A mode changed on the device is put back",
        variants={
            "TRV-ZBT": ("off", "auto"),
            "TRVZB": ("off", "auto"),
            "BTH-RA": ("pause", "schedule"),
            "FRITZ-302": ("off", "on"),
        },
    ),
    "mode_never_set_to_heat_alone": _thermostats("The mode is never set to heat on its own"),
    "offline_and_back": _thermostats("Offline, and back: nothing adopted, brought in line"),
    "dial_turned_while_silent": _only(
        "A dial turned while the device is silent is adopted when it answers",
        "Every thermostat",
        ZIGBEE_THERMOSTATS,
        _SILENT_ZIGBEE,
    ),
    "hold_for_device_check": _thermostats(
        "Held for device-check: nothing sent, nothing adopted, restored on release"
    ),
    "hold_ends_by_itself": _thermostats(
        "A hold ends by itself after its duration; the thermostat is brought back, not adopted"
    ),
    "late_report_after_release_not_adopted": _only(
        "A late report of the check's own target, after the release, is not adopted",
        "Every thermostat",
        ("FRITZ-302",),
        _LATE_REPORT,
    ),
    # --- every device -----------------------------------------------------------------------
    "battery_level": Capability(
        "The battery level is available",
        "Every device",
        tuple(HEATING_DEVICES),
        {SHELLY: "mains powered (from the opener's 24 V), it has no battery"},
    ),
    # --- model-specific ---------------------------------------------------------------------
    "feed_reaches_external_input": _only(
        "The room temperature reaches the external input",
        "Model-specific",
        ZIGBEE_THERMOSTATS,
        _FEED,
    ),
    "feed_at_least_every_30_minutes": _only(
        "In a steady room the input is written every 25 minutes, no more; the device never "
        "falls back",
        "Model-specific",
        ZIGBEE_THERMOSTATS,
        _FEED,
    ),
    "feed_stops_while_the_room_is_off": _only(
        "The feed stops while the room is switched off and writes at once when it is back on",
        "Model-specific",
        ZIGBEE_THERMOSTATS,
        _FEED,
    ),
    "sensor_selection_set_once_and_left_alone": _only(
        "Sensor selection set once, left alone when the device switches it by itself",
        "Model-specific",
        SONOFF,
        _SONOFF_ONLY,
    ),
    "sensor_selection_written_again_after_feed_resumes": _only(
        "Sensor selection written again after the feed resumes, if the device did not return",
        "Model-specific",
        SONOFF,
        _SONOFF_ONLY,
    ),
    "window_detection_switched_off": _only(
        "On-device window detection is switched off",
        "Model-specific",
        ZIGBEE_THERMOSTATS,
        {
            "FRITZ-302": "its own window detection may stay on and has no setting entity "
            "(concept 5.6); see fritz_window_detection",
            **dict.fromkeys(SENSORS, NOT_A_THERMOSTAT),
        },
    ),
    "fritz_reporting_behaviours": _only(
        "A new setpoint reported at once, or only after a delay",
        "Model-specific",
        ("FRITZ-302",),
        _FRITZ_ONLY,
        variants={"FRITZ-302": ("at-once", "after-3-min", "after-15-min")},
    ),
    "late_report_while_a_later_command_waits": _only(
        "A late report of an earlier command is not a hand change",
        "Model-specific",
        ("FRITZ-302",),
        _FRITZ_ONLY,
    ),
    "refused_command_makes_blocked": _only(
        "A command refused in summer mode, holiday mode or key lock makes it blocked",
        "Model-specific",
        ("FRITZ-302",),
        _FRITZ_REFUSALS,
        variants={"FRITZ-302": REFUSALS},
    ),
    "blocked_not_retried_before_retry_interval": _only(
        "A blocked thermostat is tried again only after retry_interval",
        "Model-specific",
        ("FRITZ-302",),
        _FRITZ_REFUSALS,
        variants={"FRITZ-302": REFUSALS},
    ),
    "fritz_window_detection": _only(
        "The FRITZ!Box's own window detection, with both things it may report",
        "Model-specific",
        ("FRITZ-302",),
        {
            **dict.fromkeys(
                ZIGBEE_THERMOSTATS,
                "the FRITZ!Box's own detection; the Zigbee thermostats' on-device window "
                "detection is switched off, see window_detection_switched_off",
            ),
            **dict.fromkeys(SENSORS, NOT_A_THERMOSTAT),
        },
        variants={"FRITZ-302": ("target-unchanged", "target-off")},
    ),
    # --- sensors ----------------------------------------------------------------------------
    "fritz_sensor_entities": _only(
        "Entities and entity IDs as Home Assistant creates them; one device per 350",
        "Sensors",
        FRITZ_SENSORS,
        _FRITZ_SENSORS_ONLY,
    ),
    "room_temperature_and_humidity": _only(
        "Supplies the room's temperature and humidity",
        "Sensors",
        ("SNZB-02P", "FRITZ-440"),
        _SENSOR_ONLY,
    ),
    "sensor_going_stale": _only(
        "Going stale: the room falls back to the thermostats and the feed stops, then resumes",
        "Sensors",
        ("SNZB-02P",),
        {**_SENSOR_ONLY, "FRITZ-440": NO_LAST_SEEN},
    ),
    "sensor_not_present_and_back": _only(
        "Reported not present by the box: the room falls back to the thermostats, then returns",
        "Sensors",
        ("FRITZ-440",),
        {
            **_SENSOR_ONLY,
            "SNZB-02P": "Zigbee2MQTT keeps a silent sensor available for 25 hours; covered by "
            "sensor_going_stale",
        },
    ),
    "sensor_stays_fresh_while_it_reports": _only(
        "A sensor that keeps reporting in a steady room stays fresh: the feed goes on",
        "Sensors",
        ("SNZB-02P", "FRITZ-440"),
        _SENSOR_ONLY,
        variants={
            "SNZB-02P": ("humidity-changing", "everything-steady"),
            "FRITZ-440": ("everything-steady",),
        },
    ),
    "sensor_last_seen_enabled_after_an_upgrade": _only(
        "A last_seen sensor registered disabled before the upgrade is enabled; the MQTT reload "
        "that follows costs nothing",
        "Sensors",
        ("SNZB-02P",),
        {**_SENSOR_ONLY, "FRITZ-440": "a FRITZ! device has no last_seen sensor"},
    ),
    "box_regulates_on_the_440": _only(
        "The box's automatic offset from the 440: the room comes within the thermostat's "
        "proportional band of its target as the 440 measures it, without a command or an "
        "override from the offset",
        "Sensors",
        ("FRITZ-440",),
        _440_ONLY,
    ),
    "contact_starts_and_ends_window_pause": _only(
        "Starts and ends the window pause",
        "Sensors",
        ("SNZB-04P", "FRITZ-350"),
        _CONTACT_ONLY,
    ),
    "contact_silent_while_open": _only(
        "Going silent while open: the pause ends after the grace, the problem sensor turns on",
        "Sensors",
        ("SNZB-04P", "FRITZ-350"),
        _CONTACT_ONLY,
    ),
    "contact_returns_closed_after_grace": _only(
        "Answering again closed after the grace: nothing changes, nothing is sent",
        "Sensors",
        ("SNZB-04P", "FRITZ-350"),
        _CONTACT_ONLY,
    ),
    # --- rooms built from each thermostat model ---------------------------------------------
    "room_comfort_and_eco_by_schedule": Capability(
        "Room: comfort and eco by schedule", "Rooms", THERMOSTATS, _ROOMS
    ),
    "room_window_pause": Capability(
        "Room: window pause, a dial turned meanwhile not adopted", "Rooms", THERMOSTATS, _ROOMS
    ),
    "room_away": Capability("Room: away", "Rooms", THERMOSTATS, _ROOMS),
    "room_boost": Capability("Room: boost", "Rooms", THERMOSTATS, _ROOMS),
    "room_override_expires": Capability(
        "Room: an override that expires", "Rooms", THERMOSTATS, _ROOMS
    ),
    "mixed_room_stays_in_step": Capability(
        "Mixed room (all four thermostats): a dial turned on this one, the others follow",
        "Rooms",
        THERMOSTATS,
        _ROOMS,
    ),
}
# Every row above is about heating; the Shelly is explained away in each.
CAPABILITIES.update(
    {
        name: replace(entry, not_applicable={**entry.not_applicable, SHELLY: NOT_HEATING})
        for name, entry in CAPABILITIES.items()
        if SHELLY not in entry.applies and SHELLY not in entry.not_applicable
    }
)


def _garage(title: str, **extra: Any) -> Capability:
    return Capability(
        title, "Garage door", (SHELLY,), dict.fromkeys(HEATING_DEVICES, NOT_THE_GARAGE), **extra
    )


# The Shelly 1 Gen4 through Home Assistant's real Shelly integration (work package 21).
CAPABILITIES.update(
    {
        "shelly_entities": _garage(
            "Entities for the relay and the input, with the entity IDs work package 22 relies on"
        ),
        "shelly_no_sensor_for_a_button_input": _garage(
            "No binary sensor for an input of type button, also when the setting changes"
        ),
        "shelly_impulse_on_then_off": _garage(
            "An impulse through Home Assistant is seen on, then off; the door gets one impulse"
        ),
        "shelly_contact_reaches_home_assistant": _garage(
            "A change of the contact reaches Home Assistant when it happens (pushed, not polled)"
        ),
        "shelly_unavailable_and_back": _garage(
            "Unavailable while the device cannot be reached, and back",
            variants={SHELLY: ("wifi", "power")},
        ),
        "shelly_command_as_connection_drops": _garage(
            "A command as the connection drops fails in Home Assistant, carried out or not",
            variants={SHELLY: ("executed", "not-executed")},
        ),
        "shelly_device_password": _garage(
            "Set up with the device password; a password set later makes Home Assistant ask again"
        ),
    }
)

# cave_garage on top of the Shelly (work package 22, concept section 13.3).
CAPABILITIES.update(
    {
        "garage_command_opens_the_door": _garage(
            "cave_garage: a command opens the door with one impulse and the relay's off (G1, G7)"
        ),
        "garage_wrong_setting": _garage(
            "cave_garage: each wrong setting of the Shelly is noticed or harmless (G5, G7)",
            variants={
                SHELLY: (
                    "button-input",
                    "inverted",
                    "follow",
                    "flip",
                    "activate",
                    "initial-on",
                    "initial-on-held",
                    "match-input",
                    "restore-last",
                    "no-auto-off",
                )
            },
        ),
        "garage_inverted_input_with_a_light_barrier": _garage(
            "cave_garage, a limit: an inverted input with a light barrier lets one close command"
            " open the door unseen by G2"
        ),
        "garage_unreachable_and_back": _garage(
            "cave_garage: nothing while unreachable, a notification, one travel time's wait after"
            " (G5, G6, G8)",
            variants={SHELLY: ("wifi", "power")},
        ),
        "garage_command_as_connection_drops": _garage(
            "cave_garage: a command as the connection drops counts as sent; the check finds out"
            " (G1, G2)",
            variants={SHELLY: ("executed", "not-executed")},
        ),
        "garage_power_lost_and_back": _garage(
            "cave_garage: the opener's and the Shelly's power lost and back sends no impulse (G6)",
            variants={SHELLY: ("door-closed", "door-open")},
        ),
        "garage_remote_behind_the_systems_back": _garage(
            "cave_garage: the remote moves the door; the system follows the contact and notifies"
            " (G2, G8)"
        ),
        "garage_locked_door": _garage(
            "cave_garage: a locked door raises the problem, and nothing is carried out until it is"
            " cleared (G2)"
        ),
        "garage_wrong_contact": _garage(
            "cave_garage: a wrong contact turns one command into its opposite, then everything"
            " stops (G2)",
            variants={SHELLY: ("wire-broken", "stuck-closed", "magnet-shifted")},
        ),
        "garage_without_light_barrier": _garage(
            "cave_garage without a light barrier: no closing, a phone at home from the router,"
            " the arrival opens once (G9)"
        ),
        "garage_restart_sends_nothing": _garage(
            "cave_garage: a restart sends no impulse, with the door closed and open (G6)",
            variants={SHELLY: ("door-closed", "door-open")},
        ),
    }
)


# Every row above is about heating or the garage door; the air conditioners are explained away.
CAPABILITIES.update(
    {
        name: replace(
            entry,
            not_applicable={
                **entry.not_applicable,
                **dict.fromkeys(
                    COOLING_DEVICES, NOT_GARAGE_COOLER if SHELLY in entry.applies else NOT_COOLED
                ),
            },
        )
        for name, entry in CAPABILITIES.items()
    }
)


def _cooling(title: str, **extra: Any) -> Capability:
    variants = extra.pop("variants", None)
    return Capability(
        title,
        "Air conditioner",
        tuple(COOLING_DEVICES),
        dict.fromkeys((*HEATING_DEVICES, SHELLY, ALLOCATOR), NOT_AN_AIR_CONDITIONER),
        variants=dict.fromkeys(COOLING_DEVICES, variants) if variants else {},
        **extra,
    )


# The PortaSplit through Home Assistant's real Midea integration (work package 24, concept
# section 14), in both variants: with heat, and Cool without.
CAPABILITIES.update(
    {
        "portasplit_entities": _cooling(
            "Entities, with the entity IDs the cooling work packages rely on"
        ),
        "portasplit_climate_modes": _cooling("Modes, range and step from the unit's capabilities"),
        "portasplit_command_and_report": _cooling(
            "A command through Home Assistant sets the unit, its reply reports it, the room cools"
        ),
        "portasplit_outdoor_silent_mode": _cooling(
            "The outdoor silent mode through Home Assistant and from the remote"
        ),
        "portasplit_remote_change": _cooling(
            "A change at the remote reaches Home Assistant: pushed at once, or at the next query",
            variants=("pushed", "not-pushed"),
        ),
        "portasplit_unavailable_and_back": _cooling(
            "Unavailable while the unit cannot be reached, and back: how long either takes",
            variants=("wifi-short", "wifi-long", "power-long"),
        ),
        "portasplit_restart_while_cooling": _cooling(
            "A restart of Home Assistant while the unit cools sends nothing and shows it cooling"
        ),
        "portasplit_target_handling": _cooling(
            "A target kept or rounded up (core issue 194444), and what Home Assistant shows",
            variants=("keep", "round-up"),
        ),
        "portasplit_target_range": _cooling(
            "The target range from the capabilities bounds what Home Assistant sends"
        ),
        "portasplit_quick_commands": _cooling(
            "A command right after another is lost (core issue 195799); the next query shows it"
        ),
        "portasplit_tank_full": _cooling(
            "A full water tank stops the unit; it reports off or as before",
            variants=("off", "unchanged"),
        ),
        "portasplit_capabilities_omit_modes": _cooling(
            "Capabilities that leave out modes (Midea AC LAN issue 1008) hide them"
        ),
        "portasplit_connection_refused": _cooling(
            "The unit closes the connection and refuses new ones for a while, and back"
        ),
        "portasplit_contacts_only_the_unit": _cooling(
            "The config flow and a setup with the unit unreachable send discovery only to it"
        ),
    }
)


def _cooled(title: str, **extra: Any) -> Capability:
    variants = extra.pop("variants", None)
    return Capability(
        title,
        "Cooling",
        tuple(COOLING_DEVICES),
        dict.fromkeys((*HEATING_DEVICES, SHELLY, ALLOCATOR), NOT_AN_AIR_CONDITIONER),
        variants=dict.fromkeys(COOLING_DEVICES, variants) if variants else {},
        **extra,
    )


# cave_cooling on the PortaSplit through Home Assistant's Midea integration, beside cave_heating
# on a FRITZ! thermostat (work package 25, concept section 14.3), in both variants.
CAPABILITIES.update(
    {
        "cooling_unit_entities": _cooled(
            "The Midea integration's entities that cave_cooling uses, and cave_cooling's own"
        ),
        "cooling_c1_heating_entities": _cooled(
            "cave_cooling: cools only when the heating's thermostat reports off; ends at once"
            " when that stops (C1)",
            variants=("home-mode-off-and-back", "summer-mode", "room-off", "room-in-auto"),
        ),
        "cooling_c1_off_not_yet_confirmed": _cooled(
            "cave_cooling: an off command pending, in the heating's debounce or held by its"
            " budget keeps the room from cooling (C1)",
            variants=("pending", "debounce", "budget"),
        ),
        "cooling_c1_thermostat_attention": _cooled(
            "cave_cooling: a blocked or unavailable thermostat in summer, notified by name"
            " (C1, C12)",
            variants=("blocked", "unavailable"),
        ),
        "cooling_remote_change": _cooled(
            "cave_cooling: a target or power change at the remote is an override, a fan change"
            " is not (C9)",
            variants=("target", "power", "fan"),
        ),
        "cooling_tank_full": _cooled(
            "cave_cooling: the unit stops with a full tank, reporting off or unchanged (C9, C12)",
            variants=("off", "unchanged"),
        ),
        "cooling_power_lost_and_back": _cooled(
            "cave_cooling: the unit's power lost and back, off or restored (C5, C8, C11)",
            variants=("off", "restore"),
        ),
        "cooling_wifi_lost": _cooled(
            "cave_cooling: the unit's Wi-Fi lost for a minute and for an hour (C8, C12)",
            variants=("minute", "hour"),
        ),
        "cooling_quick_commands_kept_apart": _cooled(
            "cave_cooling: commands in quick succession, which the unit loses, are not sent (C10)"
        ),
        "cooling_protection_after_a_stop": _cooled(
            "cave_cooling: started again after min_off; the unit's own protection holds (C5)"
        ),
        "cooling_quiet_hours": _cooled(
            "cave_cooling: quiet hours with and without the outdoor unit's silent switch (C6)",
            variants=("with-switch", "without-switch"),
        ),
        "cooling_target_adjusted_by_the_unit": _cooled(
            "cave_cooling: a target rounded up or clamped by the unit counts as confirmed (C10)",
            variants=("round-up", "clamp"),
        ),
        "cooling_preset_at_the_remote": _cooled(
            "cave_cooling: ECO or sleep at the remote; no override and no target sent (C4, C9)",
            variants=("eco", "sleep"),
        ),
        "cooling_unit_without_cool": _cooled(
            "cave_cooling: a unit whose entity stops offering cool raises the problem (14.5)"
        ),
        "cooling_room_sensor_stale": _cooled(
            "cave_cooling: a stale room sensor hands over to the unit's reading (C3, C12)"
        ),
        "cooling_reload_sends_nothing": _cooled(
            "cave_cooling: reloaded while cooling under an override, nothing is sent (C11)"
        ),
    }
)


# The QUNDIS Q caloric 5.5 received by radio (work package 30, concept section 15.3): the
# simulator's telegrams through the pinned wmbusmeters into cave_costs.
CAPABILITIES.update(
    {
        name: replace(entry, not_applicable={**entry.not_applicable, ALLOCATOR: NOT_THE_ALLOCATOR})
        for name, entry in CAPABILITIES.items()
        if ALLOCATOR not in entry.applies and ALLOCATOR not in entry.not_applicable
    }
)


def _allocator(title: str, **extra: Any) -> Capability:
    return Capability(
        title,
        "Allocator by radio",
        (ALLOCATOR,),
        dict.fromkeys((*HEATING_DEVICES, SHELLY, *COOLING_DEVICES), NOT_AN_ALLOCATOR),
        **extra,
    )


CAPABILITIES.update(
    {
        "allocator_values_decoded": _allocator(
            "The pinned wmbusmeters decodes its telegrams into the values on the display: current,"
            " reference-date and last month's value with their dates",
            variants={ALLOCATOR: ("plain", "encrypted")},
        ),
        "allocator_daily_reading": _allocator(
            "cave_costs: a telegram becomes the day's reading of the source radio, with the"
            " reference-date value after the reference date (K3)"
        ),
        "allocator_cannot_decrypt": _allocator(
            "A telegram that cannot be decrypted publishes no value; the costs' problem sensor"
            " names the reason (K11)",
            variants={ALLOCATOR: ("key-missing", "key-wrong", "not-encrypted")},
        ),
        "allocator_neighbours_ignored": _allocator(
            "Telegrams of other devices in range leave no trace in the log, on the broker or in"
            " the costs (concept section 10)"
        ),
    }
)


def devices(capability: str) -> list[Any]:
    """The parameters of ``test_<capability>``: every device, the inapplicable ones skipped.

    A capability with variants gives several cases per device; its test takes two arguments, the
    device and the variant, with IDs ``<device>-<variant>``. A case named in the capability's
    ``findings`` is a strict expected failure (``xfail``) whose reason starts with ``finding:``:
    the pipeline stays green while the finding is open, the matrix shows it, and the mark has to
    go as soon as the finding is fixed. Keep such a case as narrow as the finding itself.
    """
    import pytest  # here, so that the matrix script needs no pytest

    entry = CAPABILITIES[capability]

    def marks(test_id: str) -> tuple[Any, ...]:
        finding = entry.findings.get(test_id)
        if finding is None:
            return ()
        return (pytest.mark.xfail(reason=f"finding: {FINDINGS[finding]}", strict=True),)

    params: list[Any] = []
    for device in DEVICES:
        if device not in entry.applies:
            skip = pytest.mark.skip(reason=f"n/a: {entry.reason(device)}")
            values = (device, None) if entry.variants else (device,)
            params.append(pytest.param(*values, id=device, marks=skip))
        elif entry.variants:
            for variant in entry.variants[device]:
                test_id = f"{device}-{variant}"
                params.append(pytest.param(device, variant, id=test_id, marks=marks(test_id)))
        else:
            params.append(pytest.param(device, id=device, marks=marks(device)))
    return params


def check_registry() -> list[str]:
    """Problems with the registry itself."""
    problems = []
    for name, entry in CAPABILITIES.items():
        for device in DEVICES:
            if device not in entry.applies and device not in entry.not_applicable:
                problems.append(f"{name}: {device} is neither applicable nor explained")
            if device in entry.applies and device in entry.not_applicable:
                problems.append(f"{name}: {device} is both applicable and explained away")
            if entry.variants and device in entry.applies and device not in entry.variants:
                problems.append(f"{name}: {device} applies but has no variants")
        known = {test_id for device in DEVICES for test_id in entry.test_ids(device)}
        for test_id, finding in entry.findings.items():
            if test_id not in known:
                problems.append(f"{name}: finding for unknown test ID {test_id}")
            if finding not in FINDINGS:
                problems.append(f"{name}: unknown finding {finding}")
    return problems


def _costed(title: str, **extra: Any) -> Capability:
    variants = extra.pop("variants", None)
    return Capability(
        title,
        "Cooling costs",
        tuple(COOLING_DEVICES),
        dict.fromkeys((*HEATING_DEVICES, SHELLY, ALLOCATOR), NOT_AN_AIR_CONDITIONER),
        variants=dict.fromkeys(COOLING_DEVICES, variants) if variants else {},
        **extra,
    )


# cave_costs on the PortaSplit's energy counter through Home Assistant's Midea integration and
# recorder (work package 29, rule K8), in both variants.
CAPABILITIES.update(
    {
        "cooling_costs_outage_priced_on_return": _costed(
            "Three hours without Wi-Fi: the consumption counted and priced in the hour the"
            " counter returns (K8)"
        ),
        "cooling_costs_dip_and_recovery": _costed(
            "A dip of the counter and its recovery cost nothing extra (K8)"
        ),
        "cooling_costs_misdecoded_drop_held": _costed(
            "A misdecoded drop that the recorder turns into a spike is held, the problem on (K8)"
        ),
        "cooling_costs_counter_reset": _costed("A reset of the counter to zero counts on (K8)"),
        "cooling_costs_restart": _costed(
            "The Midea integration and cave_costs restarted: nothing counted twice (K8, K10)"
        ),
        "cooling_costs_price_change_within_a_day": _costed(
            "The price entity changing within an hour prices it by the time of each (K4, K8)"
        ),
        "cooling_costs_power_formats": _costed(
            "What the sensors report for each format of the power reply, read as format 12 (model"
            " 00000Q16) or format 1 (any other), at midea-local 15.2.1 (15.5)",
            variants=(
                "binary-q16",
                "binary-other",
                "bcd-q16",
                "bcd-other",
                "bcd-energy-binary-power-q16",
                "bcd-energy-binary-power-other",
            ),
        ),
        "cooling_costs_statistics_rebuilt": _costed(
            "The statistics emptied: the figures and cave_costs' own statistic rebuilt from the"
            " storage (K10)"
        ),
    }
)


# The Shelly Plug M Gen3 of a lamp through Home Assistant's real Shelly integration (work package
# 64, concept section 18). Every row above is explained away for it, and it for every other
# device in its own rows.
NOT_THE_LAMP: Final = "the lamp's plug; the Shelly Plug M Gen3 has rows of its own"
NOT_A_LAMP: Final = "not a lamp's plug; the Shelly Plug M Gen3's rows are its own"
CAPABILITIES.update(
    {
        name: replace(entry, not_applicable={**entry.not_applicable, PLUG: NOT_THE_LAMP})
        for name, entry in CAPABILITIES.items()
        if PLUG not in entry.applies and PLUG not in entry.not_applicable
    }
)


def _lamp(title: str, **extra: Any) -> Capability:
    return Capability(
        title,
        "Lamp",
        (PLUG,),
        {device: NOT_A_LAMP for device in DEVICES if device != PLUG},
        **extra,
    )


CAPABILITIES.update(
    {
        "plug_entities": _lamp(
            "Entities for the switch and its power, energy, voltage, current and temperature,"
            " with the entity IDs work package 64 relies on"
        ),
        "plug_switched_from_home_assistant": _lamp(
            "Switched on and off through Home Assistant: the plug's relay follows, and the state"
        ),
        "plug_switched_at_the_device": _lamp(
            "Switched at the plug's own button: Home Assistant's state follows when it happens"
        ),
        "plug_power_and_energy": _lamp(
            "The lamp's power while on and nothing while off; the energy grows only while on"
        ),
        "plug_wifi_lost_and_back": _lamp(
            "Unavailable while the Wi-Fi is lost, nothing sent meanwhile, and back with the state"
            " the plug has then"
        ),
        "plug_restore_last_after_power_cut": _lamp(
            "After a power cut with restore last: on before, on after; off before, off after (B2)",
            variants={PLUG: ("on-before", "off-before")},
        ),
    }
)


# Rule B3 of concept section 18.3 through Home Assistant: the lamps' automations as the generator
# writes them, loaded through the include of configuration.yaml, with the real cave_heating, on
# the simulated plugs (tests/devices/test_lamp_rules.py, work package 64).
CAPABILITIES.update(
    {
        "lamps_off_when_the_home_becomes_away": _lamp(
            "B3: each lamp that is on is switched off once when the home becomes away: by"
            " presence after the away delay, by the home mode away, by a holiday in effect",
            variants={PLUG: ("presence", "home-mode", "holiday")},
        ),
        "lamps_kept_on_when_away": _lamp(
            "B3: a lamp with off_when_away false, or in a room with follows_away false, is never"
            " switched",
            variants={PLUG: ("off-when-away-false", "follows-away-false")},
        ),
        "lamps_switched_on_while_away": _lamp(
            "B3: a lamp switched on by hand while away stays on until its plug drops and comes"
            " back: after a Wi-Fi loss, and after a restart that loads the plug late",
            variants={PLUG: ("stays-on", "wifi-loss", "restart")},
        ),
        "lamps_back_on_while_away": _lamp(
            "B3: a lamp unavailable at the change, or whose power returns with restore last while"
            " away, is switched off when it is available",
            variants={PLUG: ("unavailable-at-the-change", "power-returns")},
        ),
        "lamps_back_while_home": _lamp(
            "B3: the warm-up is not away, and an occupancy sensor that is unavailable is home: a"
            " plug coming back on then is not switched",
            variants={PLUG: ("warm-up", "occupancy-unavailable")},
        ),
        "lamps_nothing_on_when_coming_home": _lamp(
            "B3: coming home, by presence or Back home, switches nothing on"
        ),
        "lamps_no_change_to_away": _lamp(
            "B3: nothing for a change from unavailable (a reload of cave_heating), for the home's"
            " states at a start, or for a presence entity held as home (section 5.4)",
            variants={PLUG: ("reload", "start", "presence-held")},
        ),
        "lamps_without_presence_or_holiday": _lamp(
            "B3: a home without presence acts on the home mode and the holiday only; a home"
            " without holiday has no holiday trigger",
            variants={PLUG: ("no-presence", "no-holiday")},
        ),
    }
)


# Rule B9 of concept section 18.3 through Home Assistant: a lamp with dusk, on at sunset plus its
# offset while someone is home and off at its time, by the automation the generator writes, with
# Home Assistant's own sun and the real cave_heating, on the simulated plugs
# (tests/devices/test_lamp_dusk.py).
CAPABILITIES.update(
    {
        "lamps_on_at_dusk": _lamp(
            "B9: on once at dusk while someone is home; not while away by presence or sent away,"
            " not while its plug is unavailable, nor when it is back; a home without presence"
            " counts as occupied and has no arrival",
            variants={PLUG: ("home", "away", "sent-away", "unavailable", "no-presence")},
        ),
        "lamps_on_when_coming_home": _lamp(
            "B9: an arrival between dusk and the off time switches it on, also after midnight"
            " before an off time after midnight; one before dusk or after the off time does not",
            variants={PLUG: ("after-dusk", "after-midnight", "before-dusk", "after-the-off-time")},
        ),
        "lamps_off_at_the_off_time": _lamp(
            "B9: off once at the off time, the same evening or after midnight, and on until then",
            variants={PLUG: ("same-evening", "past-midnight")},
        ),
        "lamps_dusk_respects_hand_changes": _lamp(
            "B9: switched off by hand after dusk it stays off; switched on after the off time it"
            " stays on",
            variants={PLUG: ("off-after-dusk", "on-after-the-off-time")},
        ),
        "lamps_dusk_never_acts_later": _lamp(
            "B9: nothing acts for a reload of the automations, a start of Home Assistant or an"
            " occupancy sensor back from unavailable between the edges; the next edge does",
            variants={PLUG: ("automation-reload", "restart", "from-unavailable")},
        ),
    }
)


# The Shelly BLU RC Button 4 ZB, the remote of the lamps, through Home Assistant's real Bluetooth
# and BTHome integrations, with the simulated remote of cave_sim.bthome handed to them in-process
# (work package 65, concept section 18). Every row above is explained away for it, and it for
# every other device in its own rows. The rows of the remote's rules run with the lamps' plugs
# (tests/devices/test_remote_rules.py); they are the remote's, as the rows of B3 are the plug's.
NOT_THE_REMOTE: Final = "the lamps' remote; the Shelly BLU RC Button 4 ZB has rows of its own"
NOT_A_REMOTE: Final = "not the lamps' remote; the Shelly BLU RC Button 4 ZB's rows are its own"
CAPABILITIES.update(
    {
        name: replace(entry, not_applicable={**entry.not_applicable, REMOTE: NOT_THE_REMOTE})
        for name, entry in CAPABILITIES.items()
        if REMOTE not in entry.applies and REMOTE not in entry.not_applicable
    }
)


def _remote(title: str, **extra: Any) -> Capability:
    return Capability(
        title,
        "Remote",
        (REMOTE,),
        {device: NOT_A_REMOTE for device in DEVICES if device != REMOTE},
        **extra,
    )


CAPABILITIES.update(
    {
        "remote_entities": _remote(
            "An event entity per button, made at its first press with that press, and the battery;"
            " the entity IDs work package 65 relies on"
        ),
        "remote_kinds_of_press": _remote(
            "Each button and each kind of press it sends reaches its own event entity, and only"
            " that one"
        ),
        "remote_battery_and_firmware": _remote(
            "The beacon's battery as a sensor; its firmware is not kept: the device shows the"
            " BTHome version"
        ),
        "remote_repeated_packet": _remote(
            "One advertisement heard again, within 4 s and later, is one event",
            variants={REMOTE: ("within-4-s", "later")},
        ),
        "remote_encryption": _remote(
            "Encrypted with its key: a plain advertisement from it is refused with BTHome's repair,"
            " one with another key is not decoded, and an older counter is refused",
            variants={REMOTE: ("plain", "another-key", "older-counter")},
        ),
        "remote_sleepy_flag": _remote(
            "With and without the sleepy flag: Home Assistant records which, and the presses"
            " arrive",
            variants={REMOTE: ("sleepy", "not-sleepy")},
        ),
    }
)


# Rules B4 and B5 of concept section 18.3 through Home Assistant: the remote's automations as the
# generator writes them, on the lamps' simulated plugs (tests/devices/test_remote_rules.py).
CAPABILITIES.update(
    {
        "remote_toggles_its_lamp": _remote(
            "B4: each mapped button and kind toggles its lamp once; an unmapped button, or another"
            " kind of a mapped one, does nothing"
        ),
        "remote_never_acts_later": _remote(
            "B5: nothing acts for a restart (a restored entity, a packet replayed at the start), a"
            " reload of the remote or of the automations, the first press of a button, or a plain"
            " advertisement",
            variants={
                REMOTE: ("restart", "entry-reload", "automation-reload", "first-press", "plain")
            },
        ),
        "remote_clock_set_back": _remote(
            "B5: a press after the server's clock was set back acts: only the second write of the"
            " press that made the entity is stopped"
        ),
        "remote_lamp_unavailable": _remote(
            "B1: a lamp whose plug is unavailable is not switched, and the press after it is back"
            " is"
        ),
        "remote_presses_in_quick_succession": _remote(
            "B5: two presses in quick succession both act, the second from the state of the first,"
            " also when the plug reports it after answering the command",
            variants={REMOTE: ("reported-before-answer", "reported-after-answer")},
        ),
    }
)
