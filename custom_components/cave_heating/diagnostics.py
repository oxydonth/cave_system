"""Diagnostics download: the controller's state per room and thermostat.

The file names entities only, and no credentials pass through the integration. It leaves out
who is at home, and when the home is or was empty:

* presence: the trackers' readings, since when nobody has been home, whether the home counts as
  occupied, whether the window reminder's leaving message was sent for the present time away,
  and whether an override at a thermostat waits for someone to come home;
* the home's mode (``auto``, ``away`` or ``off``) with who set it and whether it holds against the
  summer mode (concept section 5.7, S6), and each room's preset and reason, which name
  ``away``, ``holiday`` and the holiday's ``warmup``; and what holds a room's sensor correction,
  which follows from them;
* the targets that follow from them, since an away or a holiday temperature as a room's target
  says which of the two it is: each room's decided target, the target wanted from each
  thermostat, the ones queued for it and last confirmed, and the target the sensor correction
  saw last; and since when a room is sent the full target of a warm-up (concept section 5.13).
  The rooms' comfort and eco temperatures, an override's or a boost's temperature and the away
  and holiday temperatures as settings stay;
* the holiday's moments (concept section 5.11): whether one is set, its dates, those read from
  the calendar, which of these have begun, and when a warm-up for a return began; and which
  calendar is read, with the words it looks for in a title;
* whether somebody on the way home has the rooms warmed, and until when (concept section 5.21):
  ``TO_REDACT`` has its key, so that it reads the same whether it runs or not;
* since when and until when a boost or an override lasts.

In a home with ``days_off`` (concept section 5.20, DO8) the dates themselves, chosen or read, and
the calendar's name, which may tell the region, never reach this module; ``days_off`` holds only
which schedules' weeks were read.

A feature that says itself what is seen of it is not named here (``Feature.shows`` and
``download``, work package 118): what it does not name is left out.

The insights' figures and the book of days (work package 84, Y7) are not part of the download at
all: the openings of windows tell when somebody was home.

Each of these is replaced by ``**REDACTED**`` whatever it holds, ``None``, an empty value and
``False`` included, so that these parts read the same in every home mode. What diagnostics
are for stays: the thermostats, the settings, the problems, the limits and the versions.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant

from .features import without, without_anywhere

if TYPE_CHECKING:
    from .runtime import CaveHeatingConfigEntry

# Left out wherever they appear. What the sensor correction remembers from before a setback says
# that the home is away or on holiday now (it is also in the room's stored state), and the target
# it saw last is the away or the holiday temperature then; a turn at the dial keeps the target of
# before it. What the full target keeps says since when the room is warmed for people, or that it
# was set back.
TO_REDACT = frozenset(
    {
        "presence",
        "nobody_home_since",
        "occupied",
        "away_noted",
        "waiting_for_home",
        "before_setback",
        "lowered",
        "full_report",
        "paused_until",
        "last_target",
        "turn",
        "on_our_way",
    }
)
# Left out of the home's stored state, of each room's decision and of its sensor correction.
HOME_REDACT = frozenset({"mode", "set_by", "held", "held_season"})
DECISION_REDACT = frozenset({"target", "preset", "reason"})
# Left out of each thermostat, and of what is wanted from it: the targets sent to it.
THERMOSTAT_REDACT = frozenset({"queue", "last_confirmed"})
WANT_REDACT = frozenset({"target"})
# What the correction adds now is the whole ``sensor_correction_max`` in a warm-up at full power
# only, and depends on the room's target where the thermostats' range cuts it.
CORRECTION_REDACT = frozenset({"holding", "applied"})
HOLIDAY_REDACT = frozenset(
    {
        "armed",
        "start",
        "end",
        "spans",
        "done",
        "told",
        "entered",
        "begun",
        # Which calendar is read, and the words that a holiday's title has there.
        "calendar",
        "title",
    }
)
# Left out of a boost and of an override: the moments, which follow from when a person set it.
HAND_REDACT = frozenset({"since", "until"})


def _thermostat(data: Any) -> Any:
    """A thermostat without the targets sent to it (``THERMOSTAT_REDACT``, ``WANT_REDACT``)."""
    shown = without(data, THERMOSTAT_REDACT)
    if isinstance(shown, dict) and "want" in shown:
        shown["want"] = without(shown["want"], WANT_REDACT)
    return shown


def redacted(
    data: Mapping[str, Any], own: Mapping[str, Callable[[Any], Any]] | None = None
) -> dict[str, Any]:
    """The controller's state (``HeatingRuntime.diagnostics``) as the download shows it.
    ``TO_REDACT`` goes over all of it first. ``own`` are the entries of the features that say
    themselves what is seen of them, each with the function that does; the lists above are for
    the others."""
    result: dict[str, Any] = without_anywhere(data, TO_REDACT)
    for name, shown in (own or {}).items():
        result[name] = shown(result[name])
    if "home" in result:
        result["home"] = without(result["home"], HOME_REDACT)
    if isinstance(result.get("holiday"), Mapping):
        result["holiday"] = without_anywhere(result["holiday"], HOLIDAY_REDACT)
    rooms = result.get("rooms")
    if isinstance(rooms, Mapping):
        for room in rooms.values():
            if not isinstance(room, dict):
                continue
            for key, keys in (
                ("decision", DECISION_REDACT),
                ("sensor_correction", CORRECTION_REDACT),
            ):
                if key in room:
                    room[key] = without(room[key], keys)
            if isinstance(room.get("state"), Mapping) and "hand" in room["state"]:
                hand = without(room["state"]["hand"], HAND_REDACT)
                room["state"] = {**room["state"], "hand": hand}
            if isinstance(room.get("thermostats"), Mapping):
                room["thermostats"] = {
                    entity_id: _thermostat(thermostat)
                    for entity_id, thermostat in room["thermostats"].items()
                }
    return result


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: CaveHeatingConfigEntry
) -> dict[str, Any]:
    """Return the controller's state, without who is at home."""
    return redacted(*entry.runtime_data.download())
