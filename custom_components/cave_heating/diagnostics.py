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
* the window reminder's openings, contacts' and detected ones, with their moments and texts, and of
  each room of the pre-heat when a window was last open: windows are opened by people. Whether each
  contact says open now stays;
* whether somebody on the way home has the rooms warmed, and until when (concept section 5.21);
* the airing reminder's days (concept section 5.14): the day it judged last, the day that waits
  and what it found, which says whether anybody was home on a morning, and the moment of its
  message; and the summer hints' dates, moments and ``last`` (concept section 5.15, E14);
* of the "Dry air" hint its message, to whom and when it went, whether it stands and whether the
  spell was told (concept section 5.17, DA9);
* of each warm-up the pre-heat recorded, its moments, whether it began because someone came home,
  the comfort start it served, which it has none of then, and why a discarded one was discarded
  (concept section 5.9, P5), but for the causes that lie with a device, Home Assistant or the file;
  the days and times at which one showed heat, the days of a no-heat time and of its probes (P6),
  and when a pre-heat that runs began; and of each room since when it is in comfort
  and the time it has spent in settled comfort today (P4), which counts only while someone is home,
  or in a room with ``follows_away: false`` (concept section 5.3) while it follows its schedule;
* since when and until when a boost or an override lasts;
* in a home with ``days_off`` (concept section 5.20, DO8), of each room of the pre-heat which
  comfort start a running pre-heat serves and which one an override holds: beside the household's
  usual hours they tell a day off, on which somebody is at home by day. The dates themselves,
  chosen or read, and the calendar's name, which may tell the region, never reach this module;
  ``days_off`` holds only which schedules' weeks were read.

The insights' figures and the book of days (work package 84, Y7) are not part of the download at
all: the openings of windows tell when somebody was home.

Each of these is replaced by ``**REDACTED**`` whatever it holds, ``None``, an empty value and
``False`` included, so that these parts read the same in every home mode. A warm-up's flags
name only the causes that lie with a device, Home Assistant or the file. What
diagnostics are for stays: the thermostats, the settings, the problems, the limits and the
versions.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import TYPE_CHECKING, Any

from homeassistant.components.diagnostics import REDACTED
from homeassistant.core import HomeAssistant

from .days_off import KEY as DAYS_OFF
from .preheat import Result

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
# The window reminder's openings, with their moments and texts (concept section 5.10).
REMINDER_REDACT = frozenset({"openings", "detected"})
# The airing reminder's days: a day that waited says nobody was home (concept section 5.14, A8).
AIRING_REDACT = frozenset({"judged", "waiting", "last", "sent_at"})
# The summer hints' days and moments, and what follows from them (concept section 5.15, E14): a
# message sent, or a change still to be told, says whether anybody was home.
HINTS_REDACT = frozenset(
    {
        "evening_sent",
        "morning_sent",
        "damp_sent",
        "window_sent",
        "evening_rooms",
        "evening_open",
        "morning_room",
        "damp_stands",
        "pending",
        "cooled_at",
        "units_cooled",
        "night_air",
        "last",
    }
)
# The "Dry air" hint's message and spell (concept section 5.17, DA9): when one went, and whether
# it still stands, says whether anybody was home.
DRY_AIR_REDACT = frozenset({"last", "stands", "told", "sent_at", "sent_to"})
# Left out of each warm-up the pre-heat recorded (concept section 5.9, P4): what it was for, its
# moments, and the outdoor sums, whose seconds are its length. Of ``reached`` only whether it was.
WARMUP_REDACT = frozenset(
    {
        "came_home",
        "comfort_start",
        "start",
        "ended",
        "confirmed",
        "first_rise",
        "outdoor",
    }
)
# The causes of P5 that a warm-up's ``flags`` show: those of the devices, of Home Assistant and of
# the file. The list reads as if the others had never been set.
WARMUP_FLAGS_SHOWN = frozenset(
    {Result.THERMOSTAT, Result.TEMPERATURE, Result.STOPPED, Result.HEAT_HOURS}
)
# The results a warm-up's ``result`` shows: those of a warm-up that counts (a sample, an outlier
# of the model, or not reached). Any other, the cause a warm-up was discarded for, is left out,
# so that it never tells which cause it was; ``None``, a warm-up that still runs, stays.
WARMUP_RESULTS_SHOWN = frozenset({Result.SAMPLE, Result.OUTLIER, Result.NOT_REACHED})
# Left out of each room of the pre-heat: today's seconds of settled comfort per shortfall (P4),
# which count only while the room's reason is ``comfort``; when a window was last open, since when
# the room is in comfort, and when the warm-ups that count began.
PREHEAT_ROOM_REDACT = frozenset({"day_hist", "window_at", "comfort_since", "sample_starts"})
# Left out of the pre-heat beside its rooms: on which day and when a warm-up showed heat (P6), and
# the days of the home's probes.
PREHEAT_REDACT = frozenset({"proofs", "home_next", "home_next_basis", "home_probed_on"})
# Left out of a room's no-heat times, the home's own and the other one: the days on which they
# were seen or tried. The times of day, which are the boiler's, stay.
NO_HEAT_REDACT = frozenset({"last_shown", "late_shown", "probe_due", "probed_on"})
_NO_HEAT_TIMES = ("own", "other")
# Left out of a pre-heat that runs: when it began.
RUN_REDACT = frozenset({"started"})
# Left out of a boost and of an override: the moments, which follow from when a person set it.
HAND_REDACT = frozenset({"since", "until"})
# Left out of each room of the pre-heat, and of the one that runs, where days off are configured.
DAYS_OFF_ROOM_REDACT = frozenset({"held_for"})
DAYS_OFF_RUN_REDACT = frozenset({"comfort_start"})
# Where a room's pre-heat keeps its warm-ups: lists of them, and the one that runs.
_WARMUP_LISTS = ("warmups", "samples")
_WARMUP_RUNNING = "running"


def _redact(data: Any, keys: Iterable[str]) -> Any:
    """``data`` with the value of every key of ``keys`` replaced, at any depth, whatever it is.

    Home Assistant's own ``async_redact_data`` keeps ``None`` and an empty string as they are;
    this replaces None and empty values as well, so that a left-out value reads the same whatever
    it holds.
    """
    keys = frozenset(keys)
    if isinstance(data, Mapping):
        return {
            key: REDACTED if key in keys else _redact(value, keys) for key, value in data.items()
        }
    if isinstance(data, list):
        return [_redact(item, keys) for item in data]
    return data


def _only(data: Any, keys: Iterable[str]) -> Any:
    """``data`` with the value of every key of ``keys`` at its own level replaced; a value that
    is not a mapping, ``None`` for a part not configured, stays as it is."""
    if not isinstance(data, Mapping):
        return data
    keys = frozenset(keys)
    return {key: REDACTED if key in keys else value for key, value in data.items()}


def _warmup(data: Any) -> Any:
    """A warm-up without ``WARMUP_REDACT``, with ``WARMUP_FLAGS_SHOWN`` alone among its flags,
    whether it reached its level, and with a result other than ``WARMUP_RESULTS_SHOWN`` replaced."""
    shown = _only(data, WARMUP_REDACT)
    if not isinstance(shown, dict):
        return shown
    if isinstance(shown.get("flags"), list):
        shown["flags"] = [flag for flag in shown["flags"] if flag in WARMUP_FLAGS_SHOWN]
    if "reached" in shown:
        shown["reached"] = shown["reached"] is not None
    if shown.get("result") is not None and shown["result"] not in WARMUP_RESULTS_SHOWN:
        shown["result"] = REDACTED
    return shown


def _preheat(data: Any, days_off: bool) -> Any:
    if not isinstance(data, Mapping) or not isinstance(data.get("rooms"), Mapping):
        return data
    rooms: dict[str, Any] = {}
    for room_id, room in data["rooms"].items():
        if not isinstance(room, Mapping):
            rooms[room_id] = room
            continue
        shown = _only(room, PREHEAT_ROOM_REDACT)
        for key, keys in (
            *((key, NO_HEAT_REDACT) for key in _NO_HEAT_TIMES),
            ("run", RUN_REDACT),
        ):
            if key in shown:
                shown[key] = _only(shown[key], keys)
        if days_off:
            shown = _only(shown, DAYS_OFF_ROOM_REDACT)
            if "run" in shown:
                shown["run"] = _only(shown["run"], DAYS_OFF_RUN_REDACT)
        for key in _WARMUP_LISTS:
            if isinstance(shown.get(key), list):
                shown[key] = [_warmup(warmup) for warmup in shown[key]]
        if _WARMUP_RUNNING in shown:
            shown[_WARMUP_RUNNING] = _warmup(shown[_WARMUP_RUNNING])
        rooms[room_id] = shown
    return {**_only(data, PREHEAT_REDACT), "rooms": rooms}


def _thermostat(data: Any) -> Any:
    """A thermostat without the targets sent to it (``THERMOSTAT_REDACT``, ``WANT_REDACT``)."""
    shown = _only(data, THERMOSTAT_REDACT)
    if isinstance(shown, dict) and "want" in shown:
        shown["want"] = _only(shown["want"], WANT_REDACT)
    return shown


def redacted(data: Mapping[str, Any]) -> dict[str, Any]:
    """The controller's state (``HeatingRuntime.diagnostics``) as the download shows it."""
    result: dict[str, Any] = _redact(data, TO_REDACT)
    if "home" in result:
        result["home"] = _only(result["home"], HOME_REDACT)
    if isinstance(result.get("holiday"), Mapping):
        result["holiday"] = _redact(result["holiday"], HOLIDAY_REDACT)
    if isinstance(result.get("window_reminder"), Mapping):
        result["window_reminder"] = _only(result["window_reminder"], REMINDER_REDACT)
    if isinstance(result.get("airing_reminder"), Mapping):
        result["airing_reminder"] = _only(result["airing_reminder"], AIRING_REDACT)
    if isinstance(result.get("summer_hints"), Mapping):
        result["summer_hints"] = _only(result["summer_hints"], HINTS_REDACT)
    if isinstance(result.get("dry_air"), Mapping):
        result["dry_air"] = _only(result["dry_air"], DRY_AIR_REDACT)
    if isinstance(result.get("leaving_note"), Mapping):
        # Only the switch: everything else of it says when the home was left (J12).
        result["leaving_note"] = {"switch": result["leaving_note"].get("switch")}
    if "preheat" in result:
        result["preheat"] = _preheat(result["preheat"], DAYS_OFF in result)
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
                    room[key] = _only(room[key], keys)
            if isinstance(room.get("state"), Mapping) and "hand" in room["state"]:
                hand = _only(room["state"]["hand"], HAND_REDACT)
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
    return redacted(entry.runtime_data.diagnostics())
