"""The controller: reads Home Assistant, applies the heating logic, and drives the thermostats.

``logic.py`` decides what each room wants (concept sections 5.3 and 5.4) and ``driver.py`` holds
the state of each thermostat (section 5.5). This module is the only place that talks to Home
Assistant: it listens to the configured entities, keeps one timer for the earliest deadline of
anything, sends the commands the drivers hand back, writes the temperature feed and the device
settings, keeps the room and home state across restarts, and raises repair notices.

Everything runs in the event loop; reading the applied file happens in the executor. One room's
failure is contained: it is logged and reported on that room's problem sensor, and the other
rooms go on.
"""

from __future__ import annotations

import asyncio
import logging
import math
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, fields, replace
from datetime import date, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any, Final

from homeassistant.components.climate import DATA_COMPONENT as CLIMATE_COMPONENT
from homeassistant.components.weather import WeatherEntityFeature
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_ENTITY_ID, EVENT_HOMEASSISTANT_STOP
from homeassistant.core import (
    CALLBACK_TYPE,
    CoreState,
    Event,
    EventStateChangedData,
    EventStateReportedData,
    HomeAssistant,
    State,
    callback,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import (
    async_track_point_in_utc_time,
    async_track_state_change_event,
    async_track_state_report_event,
)
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    APPLIED_FILE_PARTS,
    DOMAIN,
    HOME_DEVICE_ID,
    ROOM_DEVICE_PREFIX,
    SLOW_PLATFORMS,
    STORAGE_KEY,
    STORAGE_SAVE_DELAY_SECONDS,
    WATCHED_DEVICE_PREFIX,
)
from .correction import CLOSED_ABOVE, Correction, CorrectionState, Hold
from .driver import (
    DEFAULT_STEP,
    PROBLEM_STATUSES,
    Availability,
    Command,
    Feed,
    Report,
    Status,
    ThermostatDriver,
    Want,
    round_target,
    same,
    setting_call,
    setting_matches,
)
from .hiding import Hider
from .holiday import BUTTONS as HOLIDAY_BUTTONS
from .holiday import Holiday, Phase, Refused, calendar_spans
from .insights import (
    HEAT_CALL,
    HOME,
    MEASURES,
    OFF,
    WINDOW_OPEN,
    Insights,
    heat_call,
    key_of,
    windows_open,
)
from .limits import (
    DEFAULT_LIMITS,
    Combined,
    Limits,
    combine,
    device_limits,
    ranges_from_dict,
    ranges_to_dict,
)
from .link_watch import LinkWatch
from .logic import (
    UNAVAILABLE_STATES,
    AwayTracker,
    Boost,
    Decision,
    HolidayTarget,
    HomeMode,
    Override,
    PresenceReadings,
    Preset,
    Reason,
    RoomMode,
    RoomState,
    ScheduleTracker,
    WindowPause,
    contact_of,
    decide,
    hand_from_dict,
    hand_to_dict,
    is_away,
    presence_of,
    restored,
    restored_start,
    room_temperature,
    schedule_on,
    sensor_fresh,
    someone_home,
)
from .mould import MouldGuard, assess
from .preheat import Basis, Observation, Preheat, RoomSetup, Situation
from .schema import (
    ConfigError,
    HeatingConfig,
    RoomConfig,
    ThermostatConfig,
    Timing,
    WatchedRoomConfig,
    load_file,
)
from .source_retry import SourceRetry
from .stored import read_part, unreadable
from .summer import (
    DayClock,
    DayMeans,
    Notification,
    Outcome,
    Season,
    SummerConfig,
    SummerMode,
    forecast_means,
)
from .window_guess import WindowGuess, guessed
from .window_reminder import Conditions, Message, WindowReminder
from .window_reminder import sources as reminder_sources

_LOGGER = logging.getLogger(__package__)

# These IDs are a contract: while one of them is open, `cave` counts the stack as not healthy
# (concept section 4.5, "Healthy"); the missing file by its own message, the other two as refusals.
ISSUE_FILE_MISSING: Final = "applied_file_missing"
ISSUE_FILE_INVALID: Final = "applied_file_invalid"
ISSUE_RELOAD_INVALID: Final = "reload_invalid"

# Home Assistant's climate defaults, for a thermostat that does not report its range.
_CLIMATE_MIN: Final = 7.0
_CLIMATE_MAX: Final = 35.0
# A thermostat's external temperature input, when it does not report its step.
_FEED_STEP: Final = 0.1
# Only a missing or unavailable entity cannot be written; one that has no value yet can.
_NOT_WRITABLE: Final = "unavailable"
# The unique ID Zigbee2MQTT gives a device's last_seen sensor.
_LAST_SEEN_UNIQUE_ID: Final = re.compile(r"(0x[0-9a-f]{16})_last_seen_(.+)")
# The home's entities that exist only while heating.yaml configures them (concept section 5.7):
# key -> the configuration that makes it exist. The key is the entity's unique ID after home_.
OUTDOOR_TEMPERATURE: Final = "outdoor_temperature"
SEASON: Final = "season"
# Concept section 5.9: ``switch.cave_preheat``, which exists while ``preheat`` is configured.
PREHEAT: Final = "preheat"
# Concept section 5.10: ``switch.cave_window_reminder``, while ``window_reminder`` is configured.
WINDOW_REMINDER: Final = "window_reminder"
# Concept section 5.11: the holiday's entities, which exist while ``holiday`` is configured, each
# as its domain and its key (the entity's unique ID after home_).
HOLIDAY: Final = "holiday"
HOLIDAY_ENTITIES: Final = (
    ("switch", "holiday"),
    ("datetime", "holiday_start"),
    ("datetime", "holiday_end"),
    ("number", "holiday_temperature"),
    ("switch", "holiday_warmup"),
    ("number", "holiday_warmup_lead"),
    ("number", "holiday_warmup_temperature"),
    ("button", "end_holiday"),
    ("sensor", "holiday"),
)
# How often the holiday calendar is read at the latest, how long an answer may take, and how far
# ahead it is read (concept section 5.11, H1).
CALENDAR_CHECK: Final = timedelta(minutes=15)
CALENDAR_TIMEOUT: Final = 10.0
CALENDAR_AHEAD: Final = timedelta(days=60)
# Concept section 5.12: the mould guard's state in the state file, its room sensor
# ``sensor.cave_<room>_mould_risk``, and the home's ``switch.cave_mould_protection`` and
# ``number.cave_mould_protection_temperature``, while ``mould`` is configured.
MOULD: Final = "mould"
MOULD_RISK: Final = "mould_risk"
MOULD_PROTECTION: Final = "mould_protection"
MOULD_PROTECTION_TEMPERATURE: Final = "mould_protection_temperature"
# Concept section 5.2: the home's ``sensor.cave_watched_rooms``, while ``watched_rooms``
# lists a room without a thermostat (work package 51).
WATCHED_ROOMS: Final = "watched_rooms"
# The platform of each of the home's entities that exist only while heating.yaml configures them.
HOME_EXTRA_DOMAINS: Final = {
    OUTDOOR_TEMPERATURE: "sensor",
    SEASON: "sensor",
    PREHEAT: "switch",
    WINDOW_REMINDER: "switch",
    MOULD_PROTECTION: "switch",
    MOULD_PROTECTION_TEMPERATURE: "number",
    WATCHED_ROOMS: "sensor",
}
# Work package 48: the state file's record of the range each thermostat reported last.
THERMOSTAT_RANGES: Final = "thermostat_ranges"
# Concept section 5.13: a room's sensor correction, in its state, the attributes and the file.
SENSOR_CORRECTION: Final = "sensor_correction"
SENSOR_CORRECTION_STATE: Final = "sensor_correction_state"
# What holds a room's correction while its decision row is one of these (section 5.13).
_CORRECTION_HOLDS: Final = {
    Reason.BOOST: Hold.BOOST,
    Reason.AWAY: Hold.AWAY,
    Reason.HOLIDAY: Hold.HOLIDAY,
    Reason.WARMUP: Hold.HOLIDAY,
    Reason.PREHEAT: Hold.PREHEAT,
}
# Where the summer mode's notifications go (concept sections 5.7, S9, and 6).
NOTIFY_SCRIPT: Final = "cave_notify"
# What removes a notification from the UI and, by its tag, from the phone app (section 6).
CLEAR_SCRIPT: Final = "cave_notify_clear"
# What the Home Assistant phone app fires when a button of a notification is pressed (section
# 5.10, W12).
PHONE_ACTION_EVENT: Final = "mobile_app_notification_action"
# How long the weather entity may take to answer for its forecast (concept section 5.7, S10).
FORECAST_TIMEOUT: Final = 10.0
# How often the insights' figures are stored at the latest (concept section 5.8, I7). Its timer
# also counts them at least this often: the insights take a longer gap than the pre-heat's
# ``GAP_MAX`` as not known (I3, issue #169).
INSIGHTS_CHECKPOINT: Final = timedelta(hours=1)
# After the insights failed, none of their moments is due again before this long.
INSIGHTS_RETRY: Final = timedelta(minutes=5)
# How often the pre-heat's running day is stored at the latest (concept section 5.9, P11); what
# it has to keep at once is stored at the next evaluation. Its timer also evaluates, and so reads,
# every room at least this often in a quiet home: ``preheat.GAP_MAX`` relies on it, and counts no
# longer gap between two readings of a room (P11).
PREHEAT_CHECKPOINT: Final = timedelta(hours=1)
# After the holiday failed, none of its moments, the calendar's read among them, is due again
# before this long (concept section 5.11).
HOLIDAY_RETRY: Final = timedelta(minutes=5)
# A part of the state file that is left out: its ``to_dict`` failed and nothing of it was
# written or read before (``_part``).
_ABSENT: Final = object()
# After a part failed to say when it is due next, it is asked again this much later; the timer is
# armed for everything else all the same (issue #166).
MOMENT_RETRY: Final = timedelta(minutes=5)
# Thermostat states in which a warm-up is no sample (concept section 5.9, P5, ``thermostat``).
_PREHEAT_SPOILING: Final = frozenset(
    {Status.UNRESPONSIVE, Status.BLOCKED, Status.HELD, Status.UNAVAILABLE, Status.MISSING}
)


def applied_file_path(hass: HomeAssistant) -> Path:
    """Where the applied copy of heating.yaml lives (concept section 4.5)."""
    return Path(hass.config.path(*APPLIED_FILE_PARTS))


@dataclass(frozen=True, slots=True)
class FileResult:
    """The outcome of reading the applied copy."""

    config: HeatingConfig | None
    missing: bool = False
    errors: tuple[str, ...] = ()


def read_applied_file(path: Path) -> FileResult:
    """Read and validate the applied copy. Blocking: run it in the executor.

    Never raises: whatever goes wrong becomes a result with errors, so that the integration
    starts without rooms and a repair notice says why.
    """
    try:
        if not path.is_file():
            return FileResult(None, missing=True, errors=(f"The file {path} does not exist.",))
        return FileResult(load_file(path))
    except ConfigError as err:
        return FileResult(None, errors=tuple(err.errors))
    except Exception as err:  # reported as a repair notice, never raised
        _LOGGER.exception("Reading %s failed", path)
        return FileResult(None, errors=(f"The file {path} cannot be read: {err!r}.",))


def _float(value: object) -> float | None:
    """A finite number, or None."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        result = float(value)  # type: ignore[arg-type]
    except TypeError, ValueError, OverflowError:
        return None
    return result if math.isfinite(result) else None


def _plausible_hand(data: object, config: RoomConfig) -> object:
    """A stored boost or override with a temperature outside -50 to 100 °C mended (issue #133):
    the boost takes the room's ``boost_temperature``, an override is dropped, as one that cannot
    be read is."""
    if not isinstance(data, Mapping):
        return data
    name = f"room {config.id}"
    if data.get("kind") == "boost" and "temperature" in data:
        temperature = restored(data["temperature"], f"{name}: the boost")
        return {
            **data,
            "temperature": config.boost_temperature if temperature is None else temperature,
        }
    target = data.get("target")
    if data.get("kind") == "override" and target is not None:
        return data if restored(target, f"{name}: the override") is not None else None
    return data


def _writable(state: State | None) -> bool:
    return state is not None and state.state != _NOT_WRITABLE


def is_last_seen(entry: er.RegistryEntry, sensor: er.RegistryEntry) -> bool:
    """Whether ``entry`` is the ``last_seen`` sensor Zigbee2MQTT discovered for ``sensor``'s device.

    Zigbee2MQTT's unique IDs are ``<IEEE address>_<object id>_<base topic>`` (homeassistant.ts,
    ``discover``), which stay when the owner renames an entity. The base topic is taken from the
    room sensor's own unique ID, so an entity whose object ID merely starts with ``last_seen_``
    does not count.
    """
    match = _LAST_SEEN_UNIQUE_ID.fullmatch(entry.unique_id)
    if entry.domain != "sensor" or entry.platform != "mqtt" or match is None:
        return False
    ieee, base_topic = match.groups()
    return (
        sensor.platform == "mqtt"
        and sensor.unique_id.startswith(f"{ieee}_")
        and sensor.unique_id.endswith(f"_{base_topic}")
    )


@dataclass(slots=True)
class Settle:
    """Hand changes being collected in a room (concept section 5.5)."""

    entity_id: str  # the thermostat that changed last
    target: float
    due: datetime


@dataclass(slots=True)
class RoomRuntime:
    """A room while the controller runs."""

    config: RoomConfig
    state: RoomState
    windows: WindowPause
    drivers: list[ThermostatDriver]
    schedule: ScheduleTracker = field(default_factory=ScheduleTracker)
    feeds: dict[str, Feed] = field(default_factory=dict)
    settings_due: dict[str, datetime] = field(default_factory=dict)
    # Settings whose entity could not be written at one of the three moments: setting entity
    # -> thermostat. Each is written once as soon as its entity can be.
    pending_settings: dict[str, str] = field(default_factory=dict)
    refused_settings: dict[str, str] = field(default_factory=dict)
    missing: dict[str, str] = field(default_factory=dict)  # entity -> field naming it
    settle: Settle | None = None
    decision: Decision | None = None
    temperature: float | None = None
    sensor_fresh: bool = False
    humidity: float | None = None
    heating_action: bool | None = None  # None: no available thermostat reports what it does
    error: str | None = None  # the controller failed on this room in its last evaluation
    # What the room's thermostats accept (``limits.py``), and whether their ranges have nothing in
    # common, so that the widest of them stands for the room. ``limits_seen``: one of them has
    # reported its range (now or before a restart); ``limits_complete``: every one of them has, so
    # that the room's stored temperatures may be fitted to it (work package 48).
    limits: Limits = DEFAULT_LIMITS
    limits_conflict: bool = False
    limits_seen: bool = False
    limits_complete: bool = False
    # Concept section 5.13: the room's sensor correction, only while its entry says
    # ``sensor_correction: true``, and what it added to the target sent at the last evaluation.
    correction: Correction | None = None
    correction_applied: float = 0.0
    correction_failed: bool = False  # the last update failed, and was logged

    @property
    def thermostats(self) -> Mapping[str, ThermostatConfig]:
        """The room's thermostats by entity ID."""
        return {trv.entity: trv for trv in self.config.trvs}

    @property
    def available(self) -> bool:
        """The room entity is unavailable when none of its thermostats is (section 5.4)."""
        return any(driver.available for driver in self.drivers)


def _datetime(value: object) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else None
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


class HeatingRuntime:
    """One per config entry: the whole heating of the home."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry[Any],
        store: Store[dict[str, Any]],
        stored: Mapping[str, Any] | None,
        hider: Hider,
    ) -> None:
        """Start without rooms, with the state kept from the last run."""
        self.hass = hass
        self.entry = entry
        self._store = store
        # Hides the rooms' thermostats in Home Assistant's own dashboards (``hiding.py``).
        self._hider = hider
        # What failed at its last try, by name, with the kind of error: logged once until it works
        # again, and shown in the diagnostics (``_guarded``, issue #166).
        self._failing: dict[str, str] = {}
        now = dt_util.utcnow()
        stored = stored if isinstance(stored, Mapping) else {}
        # The state file as read at the start: a part whose ``to_dict`` fails before anything
        # was written in this run keeps what the file held (``_part``, issue #166).
        self._loaded: Mapping[str, Any] = stored
        raw_home = stored.get("home")
        home: Mapping[str, Any] = raw_home if isinstance(raw_home, Mapping) else {}
        rooms = stored.get("rooms")
        self._stored_rooms: dict[str, Mapping[str, Any]] = (
            dict(rooms) if isinstance(rooms, Mapping) else {}
        )
        self.config = HeatingConfig()
        self.loaded = False
        try:
            self.home_mode = HomeMode(home.get("mode", HomeMode.AUTO))
        except ValueError:
            self.home_mode = HomeMode.AUTO
        stored_away = restored(home.get("away_temperature"), "the away temperature")
        self._away_temperature_stored = stored_away is not None
        self.away_temperature = stored_away if stored_away is not None else 16.0
        self.away = AwayTracker(self.config.away_delay)
        # Restored, so that a restart neither restarts the away delay nor, while the trackers
        # are still loading, counts the home as occupied (concept section 5.5, start-up).
        # One stored by a clock that was ahead starts now (issue #169).
        nobody_since = _datetime(home.get("nobody_home_since"))
        self.away.nobody_home_since = (
            None
            if nobody_since is None
            else restored_start(nobody_since, now, "since when nobody is home")
        )
        grace = Timing().presence_unavailable_grace
        self.presence = self._restored(
            "the presence",
            lambda: PresenceReadings(grace),
            lambda presence: presence.restore(home.get("presence"), now),
        )
        self.rooms: dict[str, RoomRuntime] = {}
        # The rooms without a thermostat (``watched_rooms``): never heated, only watched by
        # the mould guard; the notification package reads their humidity sensors itself.
        self.watched: dict[str, WatchedRoomConfig] = {}
        self.drivers: dict[str, ThermostatDriver] = {}
        self._roles: dict[str, list[Callable[[State | None, datetime], None]]] = {}
        # Room sensor -> the other entities of its device, as last looked up.
        self._sensor_devices: dict[str, set[str]] = {}
        # Every room sensor and every other entity of its device: what one message of a room
        # sensor's device writes.
        self._sensor_entities: set[str] = set()
        self._resubscribe = False
        self._sensor_report_due = False
        self._listeners: list[CALLBACK_TYPE] = []
        self._room_adders: list[Callable[[list[RoomRuntime]], None]] = []
        self._unsub_events: list[CALLBACK_TYPE] = []
        self._unsub_started: CALLBACK_TYPE | None = None
        self._unsub_stop: CALLBACK_TYPE | None = None
        self._unsub_phone: CALLBACK_TYPE | None = None
        self._unsub_timer: CALLBACK_TYPE | None = None
        self._timer_at: datetime | None = None
        self._issues: set[str] = set()
        self._evaluating = False
        self._again = False
        self._started = False
        self._running = False
        self._saved: dict[str, Any] | None = None
        # Concept section 5.7: the outdoor temperature, its days and the summer mode.
        self.outdoor: float | None = None
        # While the source has no temperature, it is asked to update every five minutes.
        self._outdoor_retry = SourceRetry(hass, entry, self._outdoor_to_ask)
        self.days: DayMeans | None = None
        self._stored_day = stored.get("summer_day")

        def first_summer() -> SummerMode:
            mode = SummerMode()
            mode.restore_owner(self.home_mode, {})
            return mode

        def summer(mode: SummerMode) -> None:
            mode.restore(stored.get("summer"))
            mode.restore_owner(self.home_mode, home)

        self.summer = self._restored("the summer mode", first_summer, summer)
        self._home_adders: list[Callable[[set[str]], None]] = []
        self.home_extras: set[str] = set()
        # Concept section 5.8: the heating insights. What the state file holds of them is taken
        # at the checkpoints of I7 only, so that the counting does not write the file at every
        # evaluation; it is kept as stored until a valid file says whether insights are wanted.
        self.insights: Insights | None = None
        stored_insights = stored.get("insights")
        self._insights_saved: Mapping[str, Any] | None = (
            stored_insights if isinstance(stored_insights, Mapping) else None
        )
        self._insights_restore = self._insights_saved
        self._insights_checkpoint: datetime | None = None
        # Concept section 5.10, W8: the window notifications sent with their tag since this
        # controller began, whose removal clears the phone app's copy too.
        self._tagged: set[str] = set()
        self._insights_retry: datetime | None = None  # after a failure, not before
        self._insight_adders: list[Callable[[set[tuple[str, str]]], None]] = []
        self.insight_entities: set[tuple[str, str]] = set()
        # Concept section 5.9: the learning pre-heat. As the insights, what the state file holds
        # of it is taken at checkpoints (P11), and kept as stored until a valid file says whether
        # pre-heat is wanted (P10).
        self.preheat: Preheat | None = None
        stored_preheat = stored.get("preheat")
        self._preheat_saved: Mapping[str, Any] | None = (
            stored_preheat if isinstance(stored_preheat, Mapping) else None
        )
        self._preheat_restore = self._preheat_saved
        self._preheat_checkpoint: datetime | None = None
        self._preheat_mark: tuple[Any, ...] | None = None
        self._preheat_day: date | None = None
        self._preheat_adders: list[Callable[[set[str]], None]] = []
        self.preheat_sensors: set[str] = set()  # the rooms whose pre-heat sensor was added
        # Concept section 5.10: the window-open reminder. What the state file holds of it is kept
        # as stored until a valid file says whether the reminder is wanted (W9).
        self.window_reminder: WindowReminder | None = None
        stored_reminder = stored.get(WINDOW_REMINDER)
        self._reminder_stored: Mapping[str, Any] | None = (
            stored_reminder if isinstance(stored_reminder, Mapping) else None
        )
        # Its guess from the room sensor (W13 to W20), only with ``guess: true``; nothing of it is
        # in the state file (W20).
        self.window_guess: WindowGuess | None = None
        # Concept section 5.11: holiday mode. What the state file holds of it is kept as stored
        # until a valid file says whether it is wanted (H8).
        self.holiday: Holiday | None = None
        stored_holiday = stored.get(HOLIDAY)
        self._holiday_stored: Mapping[str, Any] | None = (
            stored_holiday if isinstance(stored_holiday, Mapping) else None
        )
        self._calendar_due: datetime | None = None  # when the calendar is read next
        self._calendar_asking = False
        self._holiday_retry: datetime | None = None  # after a failure, not before
        # Concept section 5.12: the mould guard. What the state file holds of it is kept as
        # stored until a valid file says whether the guard is wanted (M12).
        self.mould: MouldGuard | None = None
        stored_mould = stored.get(MOULD)
        self._mould_stored: Mapping[str, Any] | None = (
            stored_mould if isinstance(stored_mould, Mapping) else None
        )
        self._mould_adders: list[Callable[[set[str]], None]] = []
        self.mould_sensors: set[str] = set()  # the rooms whose mould risk sensor was added
        # Work package 48: the range each thermostat reported last, kept across restarts, and
        # what the home's settings may be set to: the away and holiday temperatures over every
        # room, the mould protection's over the rooms the guard covers.
        self._ranges: dict[str, Limits] = self._read(
            "the thermostats' ranges", lambda: ranges_from_dict(stored.get(THERMOSTAT_RANGES)), dict
        )
        self.home_limits: Limits = DEFAULT_LIMITS
        self.mould_limits: Limits = DEFAULT_LIMITS
        # Whether every thermostat the away and holiday temperatures, or the mould protection
        # temperature, reach has reported its range, so that they may be fitted to it.
        self._home_limits_complete = False
        self._mould_limits_complete = False
        self._conflicts: set[str] = set()  # what an empty intersection was logged for
        # The thermostats never seen that the away and holiday fit ("home") and the mould fit
        # ("mould") wait for, for the diagnostics (issue #133).
        self.fit_waits_for: dict[str, tuple[str, ...]] = {"home": (), "mould": ()}
        # Work package 49: the thermostats' link losses, set by ``async_setup_entry``.
        self.links: LinkWatch | None = None

    # --- Stored state and the parts' errors (issue #166) ---------------------------------------

    def _read[T](self, part: str, read: Callable[[], T], first: Callable[[], T]) -> T:
        """A part of the state file as ``read()`` reads it; when it cannot be read, its
        first-start value ``first()``, logged and reported (``stored.py``)."""
        return read_part(self.hass, DOMAIN, STORAGE_KEY, part, read, first)

    def _restored[T](self, part: str, new: Callable[[], T], fill: Callable[[T], object]) -> T:
        """A feature as at the first start, ``new()``, filled by ``fill`` from its part of the
        state file; when that fails, a fresh ``new()``, logged and reported (``stored.py``)."""

        def read() -> T:
            value = new()
            fill(value)
            return value

        return self._read(part, read, new)

    def _guarded[T](self, name: str, call: Callable[[], T], fallback: Callable[[], T]) -> T:
        """``call()`` of one part of the controller's shared paths (the next timer, the state
        file); when it fails, ``fallback()``, so that one part's error leaves the others as they
        are. Logged once until it works again, and shown in the diagnostics."""
        try:
            result = call()
        except Exception as err:  # one part must not stop the timer or the state file
            if name not in self._failing:
                _LOGGER.exception("%s failed; it is tried again, the rest goes on", name)
            self._failing[name] = type(err).__name__
            return fallback()
        self._failing.pop(name, None)
        return result

    # --- Configuration -------------------------------------------------------------------------

    @callback
    def set_file_problem(self, result: FileResult, *, reload: bool = False) -> None:
        """Raise or clear the repair notices about the applied file."""
        path = str(applied_file_path(self.hass))
        errors = "\n".join(f"- {error}" for error in result.errors)
        for issue_id in (ISSUE_FILE_MISSING, ISSUE_FILE_INVALID, ISSUE_RELOAD_INVALID):
            ir.async_delete_issue(self.hass, DOMAIN, issue_id)
        if result.config is not None:
            return
        if reload:
            issue_id = ISSUE_RELOAD_INVALID
        else:
            issue_id = ISSUE_FILE_MISSING if result.missing else ISSUE_FILE_INVALID
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            issue_id,
            is_fixable=False,
            severity=ir.IssueSeverity.ERROR,
            translation_key=issue_id,
            translation_placeholders={"path": path, "errors": errors},
        )

    def _initial_room_state(self, config: RoomConfig) -> RoomState:
        """A room's state from the state file, or from the file the first time it appears."""
        stored = self._stored_rooms.get(config.id)
        state = RoomState(comfort=config.comfort_temperature, eco=config.eco_temperature)
        if not isinstance(stored, Mapping):
            return state
        name = f"room {config.id}"
        # Outside -50 to 100 °C a stored temperature is damage, and the default stands (#133).
        if (comfort := restored(stored.get("comfort_temperature"), f"{name}: comfort")) is not None:
            state.comfort = comfort
        if (eco := restored(stored.get("eco_temperature"), f"{name}: eco")) is not None:
            state.eco = eco
        if stored.get("mode") == RoomMode.OFF:
            state.mode = RoomMode.OFF
        # A boost's temperature is kept as stored; it is fitted to what the room's thermostats
        # accept once they have reported (``_fit_settings``, work package 48).
        state.hand = hand_from_dict(
            _plausible_hand(stored.get("hand"), config),
            dt_util.utcnow(),
            config.override_max,
            name,
        )
        return state

    def _log_file_differences(self) -> None:
        """Temperatures are adjusted in the UI; say so where the file says otherwise."""
        for room in self.rooms.values():
            for name, used, in_file in (
                ("comfort_temperature", room.state.comfort, room.config.comfort_temperature),
                ("eco_temperature", room.state.eco, room.config.eco_temperature),
            ):
                if not same(used, in_file):
                    _LOGGER.info(
                        "Room %s: %s is %s in heating.yaml but %s as set in the UI; the UI value "
                        "is kept (the file only sets the first value)",
                        room.config.id,
                        name,
                        in_file,
                        used,
                    )
        if not same(self.away_temperature, self.config.away_temperature):
            _LOGGER.info(
                "away_temperature is %s in heating.yaml but %s as set in the UI; the UI value is "
                "kept (the file only sets the first value)",
                self.config.away_temperature,
                self.away_temperature,
            )

    def _slow(self, trv: ThermostatConfig) -> bool:
        if trv.slow is not None:
            return trv.slow
        entry = er.async_get(self.hass).async_get(trv.entity)
        return entry is not None and entry.platform in SLOW_PLATFORMS

    def _new_room(
        self, room_config: RoomConfig, drivers: list[ThermostatDriver], previous: RoomRuntime | None
    ) -> RoomRuntime:
        timing = self.config.timing
        windows = WindowPause(
            room_config.window_open_delay,
            room_config.window_close_delay,
            timing.window_unavailable_grace,
            room_config.windows,
        )
        room = RoomRuntime(
            config=room_config,
            state=previous.state
            if previous
            else self._read(
                f"room {room_config.id}",
                lambda: self._initial_room_state(room_config),
                lambda: RoomState(
                    comfort=room_config.comfort_temperature, eco=room_config.eco_temperature
                ),
            ),
            windows=windows,
            drivers=drivers,
        )
        if previous is not None:
            # A reload keeps what the room was doing.
            windows.carry_over(previous.windows)
            room.decision = previous.decision
            room.refused_settings = dict(previous.refused_settings)
            # Owed settings are kept only while the file still lists them for that thermostat.
            room.pending_settings = {
                entity: trv
                for entity, trv in previous.pending_settings.items()
                if trv in room.thermostats and entity in room.thermostats[trv].settings
            }
            room.settings_due = {
                trv: due for trv, due in previous.settings_due.items() if trv in room.thermostats
            }
            if previous.config.schedule == room_config.schedule:
                room.schedule = previous.schedule
            if previous.settle and previous.settle.entity_id in room.thermostats:
                room.settle = previous.settle
        else:
            stored = self._stored_rooms.get(room_config.id)
            if isinstance(stored, Mapping) and stored.get("window_paused") is True:
                windows.paused = True
            if isinstance(room.state.hand, Override) and room.state.hand.schedule is not None:
                # A schedule change while Home Assistant was down still ends the override.
                room.schedule.last = room.state.hand.schedule
        if room_config.sensor_correction:
            room.correction = self._correction(room_config, previous)
            hand = room.state.hand
            if previous is None and isinstance(hand, Override):
                # An override cut at the restore keeps the correction giving way until its new
                # end (issue #188, concept section 5.13).
                stored = self._stored_rooms.get(room_config.id)
                kept = stored.get("hand") if isinstance(stored, Mapping) else None
                until = kept.get("until") if isinstance(kept, Mapping) else None
                room.correction.follow_cut(_datetime(until), hand.until)
        for trv in room_config.trvs:
            if trv.external_temperature:
                old_feed = previous.feeds.get(trv.entity) if previous else None
                keep = (
                    old_feed is not None
                    and previous is not None
                    and previous.thermostats[trv.entity].external_temperature
                    == trv.external_temperature
                )
                feed = old_feed if keep and old_feed is not None else Feed(timing)
                feed.timing = timing
                room.feeds[trv.entity] = feed
        return room

    def _correction(self, config: RoomConfig, previous: RoomRuntime | None) -> Correction:
        """A room's sensor correction (section 5.13): kept across a reload that keeps its room
        sensor, taken from the state file at the start, else from zero."""
        timing = self.config.timing
        kept = previous.correction if previous is not None else None
        if (
            kept is not None
            and previous is not None
            and previous.config.temperature_sensor == config.temperature_sensor
        ):
            kept.max_offset = config.sensor_correction_max
            kept.offset = max(-kept.max_offset, min(kept.max_offset, kept.offset))
            kept.interval = timing.sensor_correction_interval
            return kept

        def new() -> Correction:
            return Correction(config.sensor_correction_max, timing.sensor_correction_interval)

        stored = self._stored_rooms.get(config.id)
        if previous is None and isinstance(stored, Mapping):
            now, data = dt_util.utcnow(), stored.get(SENSOR_CORRECTION)
            return self._restored(
                f"room {config.id}: the sensor correction",
                new,
                lambda correction: correction.restore(data, now, timing.sensor_stale),
            )
        return new()

    @callback
    def apply_config(self, config: HeatingConfig) -> None:
        """Make ``config`` the configuration in effect: at start-up and on reload."""
        now = dt_util.utcnow()
        old_rooms = self.rooms
        old_drivers = self.drivers
        if not self.loaded and not self._away_temperature_stored:
            self.away_temperature = config.away_temperature
        self.config = config
        self.loaded = True
        self.watched = {room.id: room for room in config.watched_rooms}
        self.away.delay = config.away_delay
        self.presence.grace = config.timing.presence_unavailable_grace
        timing = config.timing
        self._configure_outdoor(config, now)
        self._configure_insights(config, now)
        self._configure_preheat(config, now)
        self._configure_reminder(config, now)
        self._configure_holiday(config, now)
        self._configure_mould(config, now)

        rooms: dict[str, RoomRuntime] = {}
        drivers: dict[str, ThermostatDriver] = {}
        for room_config in config.rooms:
            room_drivers: list[ThermostatDriver] = []
            for trv in room_config.trvs:
                driver = old_drivers.get(trv.entity)
                if driver is None:
                    driver = ThermostatDriver(trv.entity, timing, slow=self._slow(trv), now=now)
                else:
                    driver.timing = timing
                    driver.slow = self._slow(trv)
                drivers[trv.entity] = driver
                room_drivers.append(driver)
            rooms[room_config.id] = self._new_room(
                room_config, room_drivers, old_rooms.get(room_config.id)
            )
        self.rooms = rooms
        self.drivers = drivers
        self._hider.sync(drivers)
        self._stored_rooms = {
            key: value for key, value in self._stored_rooms.items() if key in rooms
        }
        # A thermostat the file no longer names is forgotten; one it still names keeps its range,
        # and one already in Home Assistant is read now, before anything is fitted to it.
        self._ranges = {
            entity: limits for entity, limits in self._ranges.items() if entity in drivers
        }
        for entity_id in drivers:
            state = self.hass.states.get(entity_id)
            if (report := self._report(entity_id, state)) is not None and state is not None:
                self._learn_range(entity_id, state, report)
        try:
            self._update_limits()
        except Exception:  # as in ``_evaluate_once``: the ranges must not stop the setup (#133)
            _LOGGER.exception("Working out what the thermostats accept failed; the last stands")
        self._log_file_differences()

        added = [room for room_id, room in rooms.items() if room_id not in old_rooms]
        if self._room_adders:
            self.update_devices()
            for adder in self._room_adders:
                adder(added)
        if self._home_adders:
            extras = self.wanted_home_extras() - self.home_extras
            for home_adder in self._home_adders:
                home_adder(extras)
        if self._insight_adders:
            figures = self.wanted_insight_entities() - self.insight_entities
            for insight_adder in self._insight_adders:
                insight_adder(figures)
        if self._preheat_adders:
            preheat_rooms = self.wanted_preheat_sensors() - self.preheat_sensors
            for preheat_adder in self._preheat_adders:
                preheat_adder(preheat_rooms)
        if self._mould_adders:
            mould_rooms = self.wanted_mould_sensors() - self.mould_sensors
            for mould_adder in self._mould_adders:
                mould_adder(mould_rooms)
        if self._running:
            self._subscribe()
            self._read_all(now)
            if self._started:
                self._read_reminder(now, at_start=False)
                self._read_guess(now)
            for room in self.rooms.values():
                self._write_all_settings(room, now)
            self._evaluate()

    def _configure_outdoor(self, config: HeatingConfig, now: datetime) -> None:
        """The outdoor temperature's days (concept section 5.7, S1), kept across a reload.

        The running day is kept while the length of a day and the time zone stay; otherwise it
        is begun anew. The first time, it is the running day stored before a restart (S8).
        """
        if config.outdoor_temperature is None:
            self.days = None
            self.outdoor = None
            return
        clock = DayClock(config.timing.summer_day, dt_util.get_default_time_zone())
        coverage = (config.summer or SummerConfig()).min_coverage
        old = self.days
        if old is None or old.clock.length != clock.length or old.clock.zone != clock.zone:
            stored = self._stored_day
            self._stored_day = None

            def new() -> DayMeans:
                return DayMeans(clock, coverage, now)

            self.days = (
                new()
                if stored is None
                else self._restored("the outdoor day", new, lambda days: days.restore(stored))
            )
        else:
            old.min_coverage = coverage

    def _configure_insights(self, config: HeatingConfig, now: datetime) -> None:
        """The insights' figures (concept section 5.8, I7), kept across a reload.

        Without ``insights`` nothing is counted and what was stored is forgotten. A changed length
        of the day or time zone begins every figure anew. The first time, the figures stored
        before a restart are continued, the time since then not known.
        """
        if config.insights is None:
            self.insights = None
            self._insights_saved = None
            self._insights_restore = None
            self._insights_checkpoint = None
            return
        keys = {key_of(HOME, OFF)}
        for room in config.rooms:
            keys.add(key_of(room.id, HEAT_CALL))
            if room.windows or room.window_detection:
                keys.add(key_of(room.id, WINDOW_OPEN))
        clock = DayClock(config.timing.insights_day, dt_util.get_default_time_zone())
        old = self.insights
        if old is None or old.clock.length != clock.length or old.clock.zone != clock.zone:
            stored = self._insights_restore
            self._insights_restore = None

            def new() -> Insights:
                insights = Insights(clock, now)
                insights.configure(keys)
                return insights

            self.insights = (
                new()
                if stored is None
                else self._restored("the insights", new, lambda insights: insights.restore(stored))
            )
        else:
            old.configure(keys)
        self._checkpoint_insights(now)

    def _configure_preheat(self, config: HeatingConfig, now: datetime) -> None:
        """The pre-heat (concept section 5.9), kept across a reload (P11).

        Without ``preheat`` nothing of it exists and what was stored is forgotten (P10). A room
        takes part unless it has ``preheat: false`` or no ``schedule`` entity; one whose
        temperature sensor or thermostats changed starts learning anew. The first time, what was
        stored before a restart is continued.
        """
        if config.preheat is None:
            self.preheat = None
            self._preheat_saved = None
            self._preheat_restore = None
            self._preheat_checkpoint = None
            self._preheat_mark = None
            return
        setups = {
            room.id: RoomSetup(
                name=room.name,
                basis=Basis.ROOM_SENSOR if room.temperature_sensor else Basis.THERMOSTATS,
                acts=bool(room.temperature_sensor) or room.preheat is True,
                identity=(room.temperature_sensor or "", *sorted(trv.entity for trv in room.trvs)),
            )
            for room in config.rooms
            if room.takes_part
        }
        zone = dt_util.get_default_time_zone()
        check = config.timing.preheat_check
        if self.preheat is None:
            wanted, stored = config.preheat, self._preheat_restore
            self._preheat_restore = None

            def new() -> Preheat:
                preheat = Preheat(wanted, zone, check)
                preheat.configure(wanted, setups)
                return preheat

            # A part that cannot be read: the heating starts, and the rooms learn again.
            self.preheat = (
                new()
                if stored is None
                else self._restored(
                    "the pre-heat", new, lambda preheat: preheat.restore(stored, now)
                )
            )
        else:
            self.preheat.zone = zone
            self.preheat.configure(config.preheat, setups, check)
        self._checkpoint_preheat(now)

    def _checkpoint_preheat(self, now: datetime) -> None:
        """Take the pre-heat's state for the state file (P11). When that fails, the state file
        keeps what it had and the next try is at the next checkpoint."""
        if self.preheat is None:
            return
        try:
            saved, mark = self.preheat.to_dict(), self.preheat.mark()
        except Exception:  # the heating goes on
            _LOGGER.exception("Taking the pre-heat's state for the state file failed")
        else:
            self._preheat_saved = saved
            self._preheat_mark = mark
        self._preheat_checkpoint = now

    def _stop_preheat(self, now: datetime) -> None:
        """Home Assistant stops: the warm-ups that run are discarded as ``stopped`` (P11)."""
        if self.preheat is None:
            return
        try:
            self.preheat.stop(now)
        except Exception:  # the rest of the stop goes on
            _LOGGER.exception("Stopping the pre-heat failed")
        self._checkpoint_preheat(now)

    def wanted_preheat_sensors(self) -> set[str]:
        """The rooms whose ``sensor.cave_<room>_preheat`` the configuration in effect asks for."""
        if self.preheat is None:
            return set()
        return {room_id for room_id in self.preheat.rooms if room_id in self.rooms}

    @callback
    def register_preheat_adder(self, adder: Callable[[set[str]], None]) -> None:
        """The sensor platform adds the pre-heat sensors that a reload asks for through this."""
        self._preheat_adders.append(adder)

    def _configure_reminder(self, config: HeatingConfig, now: datetime) -> None:
        """The window-open reminder (concept section 5.10, W9), kept across a reload.

        Without ``window_reminder`` every opening is forgotten and every notification it showed
        removed. The first time, what the state file kept before a restart is continued.
        """
        self._configure_guess(config)
        reminder = self.window_reminder
        if config.window_reminder is None:
            if reminder is not None:
                for message in reminder.close():
                    self._send_reminder(message)
            self.window_reminder = None
            self._reminder_stored = None
            return
        rooms = reminder_sources(config.window_reminder, config.rooms)
        if reminder is not None:
            reminder.configure(config.window_reminder, rooms)
            return
        wanted, zone = config.window_reminder, dt_util.get_default_time_zone()
        stored, self._reminder_stored = self._reminder_stored, None

        def new() -> WindowReminder:
            return WindowReminder(wanted, rooms, zone)

        self.window_reminder = (
            new()
            if stored is None
            else self._restored(
                "the window-open reminder", new, lambda kept: kept.restore(stored, now)
            )
        )

    def _configure_guess(self, config: HeatingConfig) -> None:
        """The guess from the room sensor (concept section 5.10, W13 and W20), kept across a reload
        for the rooms still guessed for with the same sensors. Without a room to guess for, as
        without ``guess: true`` or the block, it does not exist, and every guessed opening's
        notification is removed."""
        wanted = config.window_reminder
        rooms = guessed(wanted, config.rooms, config.watched_rooms) if wanted is not None else ()
        guess = self.window_guess
        if wanted is None or not rooms:
            if guess is not None:
                for message in guess.close():
                    self._send_reminder(message)
            self.window_guess = None
            return
        stale = config.timing.sensor_stale
        names = {room.id: room.name for room in config.rooms}
        names.update({room.id: room.name for room in config.watched_rooms})
        if guess is None:
            self.window_guess = WindowGuess(wanted, rooms, stale, names)
            return
        guess.configure(wanted, rooms, stale, names)
        for message in guess.drain():
            self._send_reminder(message)

    def _configure_holiday(self, config: HeatingConfig, now: datetime) -> None:
        """Holiday mode (concept section 5.11, H8), kept across a reload.

        Without ``holiday`` nothing of it exists and what was stored is forgotten. The first time,
        what the state file kept before a restart is continued. The calendar is read at once
        after every change of the block.
        """
        if config.holiday is None:
            self.holiday = None
            self._holiday_stored = None
            self._calendar_due = None
            return
        # Without a calendar nothing is read, and no read may be due: it would arm the timer.
        self._calendar_due = now if config.holiday.calendar is not None else None
        if self.holiday is not None:
            self.holiday.configure(config.holiday)
        else:
            wanted, zone = config.holiday, dt_util.get_default_time_zone()
            stored, self._holiday_stored = self._holiday_stored, None

            def new() -> Holiday:
                return Holiday(wanted, zone)

            self.holiday = (
                new()
                if stored is None
                else self._restored(
                    "the holiday mode", new, lambda holiday: holiday.restore(stored)
                )
            )
        # The rooms the holiday does not reach, which its warm-up's message names (H7).
        self.holiday.kept = tuple(room.name for room in config.rooms if not room.follows_away)

    def _configure_mould(self, config: HeatingConfig, now: datetime) -> None:
        """The mould guard (concept section 5.12, M12), kept across a reload.

        Without ``mould`` every room's level is forgotten and every notification it showed
        removed. The first time, what the state file kept before a restart is continued.
        """
        guard = self.mould
        if config.mould is None:
            if guard is not None:
                for message in guard.close():
                    self._send_mould(message)
            self.mould = None
            self._mould_stored = None
            return
        rooms = {room.id: room.name for room in config.rooms if room.mould_guarded}
        # The watched rooms take part as the heated ones, without the protection (M1, M9).
        unheated = {room.id for room in config.watched_rooms if room.mould_guarded}
        rooms |= {room.id: room.name for room in config.watched_rooms if room.id in unheated}
        hold = config.timing.sensor_stale
        if guard is not None:
            guard.configure(config.mould, rooms, hold, unheated)
            return
        wanted = config.mould
        stored, self._mould_stored = self._mould_stored, None

        def new() -> MouldGuard:
            return MouldGuard(wanted, rooms, hold, unheated)

        self.mould = (
            new()
            if stored is None
            else self._restored("the mould guard", new, lambda mould: mould.restore(stored, now))
        )

    def wanted_mould_sensors(self) -> set[str]:
        """The rooms whose ``sensor.cave_<room>_mould_risk`` the configuration asks for (M6)."""
        if self.mould is None:
            return set()
        return {
            room_id
            for room_id in self.mould.rooms
            if room_id in self.rooms or room_id in self.watched
        }

    @callback
    def register_mould_adder(self, adder: Callable[[set[str]], None]) -> None:
        """The sensor platform adds the mould risk sensors that a reload asks for through this."""
        self._mould_adders.append(adder)

    def _checkpoint_insights(self, now: datetime) -> None:
        """Take the insights' figures for the state file (I7). When that fails, the state file
        keeps what it had and the next try is at the next checkpoint."""
        if (insights := self.insights) is not None:
            self._insights_saved = self._guarded(
                "the insights: its part of the state file",
                insights.to_dict,
                lambda: self._insights_saved,
            )
            self._insights_checkpoint = now

    def wanted_insight_entities(self) -> set[tuple[str, str]]:
        """The rooms' insights sensors the configuration in effect asks for (section 5.8)."""
        if self.config.insights is None:
            return set()
        wanted = set()
        for room in self.rooms.values():
            wanted.add((room.config.id, HEAT_CALL))
            if room.config.windows or room.config.window_detection:
                wanted.add((room.config.id, WINDOW_OPEN))
        return wanted

    @callback
    def register_insight_adder(self, adder: Callable[[set[tuple[str, str]]], None]) -> None:
        """The sensor platform adds the insights sensors that a reload asks for through this."""
        self._insight_adders.append(adder)

    def wanted_home_extras(self) -> set[str]:
        """The home's entities the configuration in effect asks for (concept section 5.7)."""
        wanted = set()
        if self.config.outdoor_temperature is not None:
            wanted.add(OUTDOOR_TEMPERATURE)
        if self.config.summer is not None:
            wanted.add(SEASON)
        if self.config.preheat is not None:
            wanted.add(PREHEAT)
        if self.config.window_reminder is not None:
            wanted.add(WINDOW_REMINDER)
        if self.config.holiday is not None:
            wanted.add(HOLIDAY)
        if self.config.mould is not None:
            wanted |= {MOULD_PROTECTION, MOULD_PROTECTION_TEMPERATURE}
        if self.config.watched_rooms:
            wanted.add(WATCHED_ROOMS)
        return wanted

    @callback
    def register_home_adder(self, adder: Callable[[set[str]], None]) -> None:
        """The sensor platform adds the home's entities that a reload asks for through this."""
        self._home_adders.append(adder)

    @callback
    def update_devices(self) -> None:
        """Remove the devices of rooms no longer in the file; keep the others' names current.

        Only called while a valid file is in effect, so a broken file never removes a room.
        Removing a device removes its entities too. The home's entities of concept sections 5.7
        and 5.9, the insights' and the pre-heat's sensors, the home's switch of section 5.10 and
        the mould guard's entities of section 5.12 are removed when the file no longer asks for
        them.
        """
        entities = er.async_get(self.hass)
        for key, domain in HOME_EXTRA_DOMAINS.items():
            if key in self.wanted_home_extras():
                continue
            entity_id = entities.async_get_entity_id(domain, DOMAIN, f"{HOME_DEVICE_ID}_{key}")
            if entity_id is not None:
                entities.async_remove(entity_id)
            self.home_extras.discard(key)
        if HOLIDAY not in self.wanted_home_extras():
            for domain, key in HOLIDAY_ENTITIES:
                unique_id = f"{HOME_DEVICE_ID}_{key}"
                entity_id = entities.async_get_entity_id(domain, DOMAIN, unique_id)
                if entity_id is not None:
                    entities.async_remove(entity_id)
            self.home_extras.discard(HOLIDAY)
        figures = self.wanted_insight_entities()
        for room_id in self.rooms:
            for measure in MEASURES:
                if (room_id, measure) in figures:
                    continue
                unique_id = f"{room_id}_{measure}_time"
                entity_id = entities.async_get_entity_id("sensor", DOMAIN, unique_id)
                if entity_id is not None:
                    entities.async_remove(entity_id)
        self.insight_entities &= figures
        preheat_rooms = self.wanted_preheat_sensors()
        for room_id in self.rooms.keys() - preheat_rooms:
            unique_id = f"{room_id}_{PREHEAT}"
            entity_id = entities.async_get_entity_id("sensor", DOMAIN, unique_id)
            if entity_id is not None:
                entities.async_remove(entity_id)
        self.preheat_sensors &= preheat_rooms
        mould_rooms = self.wanted_mould_sensors()
        for room_id in self.rooms.keys() - mould_rooms:
            entity_id = entities.async_get_entity_id("sensor", DOMAIN, f"{room_id}_{MOULD_RISK}")
            if entity_id is not None:
                entities.async_remove(entity_id)
        self.mould_sensors &= mould_rooms
        registry = dr.async_get(self.hass)
        wanted: dict[str, RoomConfig | WatchedRoomConfig] = {
            f"{ROOM_DEVICE_PREFIX}{room_id}": room.config for room_id, room in self.rooms.items()
        }
        # A watched room's device carries its mould risk only, so it is wanted only with that.
        wanted |= {
            f"{WATCHED_DEVICE_PREFIX}{room_id}": room
            for room_id, room in self.watched.items()
            if room_id in mould_rooms
        }
        for device in dr.async_entries_for_config_entry(registry, self.entry.entry_id):
            identifiers = {value for domain, value in device.identifiers if domain == DOMAIN}
            if HOME_DEVICE_ID in identifiers:
                continue
            matching = [wanted[key] for key in identifiers if key in wanted]
            if not matching:
                registry.async_remove_device(device.id)
                # Its mould risk went with it: a room moved between ``rooms`` and
                # ``watched_rooms`` gets it again, on its new device, in the same reload.
                for key in identifiers:
                    for prefix in (ROOM_DEVICE_PREFIX, WATCHED_DEVICE_PREFIX):
                        if key.startswith(prefix):
                            self.mould_sensors.discard(key.removeprefix(prefix))
            elif device.name != matching[0].name:
                registry.async_update_device(device.id, name=matching[0].name)

    @callback
    def register_room_adder(self, adder: Callable[[list[RoomRuntime]], None]) -> None:
        """A platform adds the entities of rooms that appear on reload through this."""
        self._room_adders.append(adder)

    async def async_reload(self) -> FileResult:
        """Read the applied copy again (``cave_heating.reload``)."""
        result = await self.hass.async_add_executor_job(
            read_applied_file, applied_file_path(self.hass)
        )
        self.set_file_problem(result, reload=self.loaded)
        if result.config is not None:
            self.apply_config(result.config)
        return result

    # --- Start and stop ------------------------------------------------------------------------

    @callback
    def async_start(self) -> None:
        """Start listening and driving; called once the entities exist."""
        self._running = True
        self._started = self.hass.state is CoreState.running
        now = dt_util.utcnow()
        self._subscribe()
        self._read_all(now)
        if self._started:
            self._read_reminder(now, at_start=True)
            self._read_guess(now)
            self._start_mould(now)
        for room in self.rooms.values():
            self._write_all_settings(room, now)
        self._evaluate()
        if not self._started:
            # Kept apart from the event subscriptions, which a reload renews.
            self._unsub_started = async_at_started(self.hass, self._on_started)
        self._unsub_stop = self.hass.bus.async_listen_once(
            EVENT_HOMEASSISTANT_STOP, self._on_home_assistant_stop
        )
        self._unsub_phone = self.hass.bus.async_listen(PHONE_ACTION_EVENT, self._on_phone_action)

    @callback
    def _on_home_assistant_stop(self, _event: Event) -> None:
        """Home Assistant stops without unloading its entries: count the outdoor temperature's
        running day up to now, so that the state file it writes last has it (S1, S8). Its source
        is asked nothing more: the integrations are about to stop."""
        self._unsub_stop = None
        self._outdoor_retry.stop()
        if not self._started:
            return
        now = dt_util.utcnow()
        if self.days is not None:
            self.days.stop(now)
        if self.insights is not None:
            self.insights.stop(now)
            self._checkpoint_insights(now)
        self._stop_preheat(now)
        self._save_if_changed()

    @callback
    def _on_started(self, _hass: HomeAssistant) -> None:
        self._unsub_started = None
        self._started = True
        self._enable_last_seen()
        now = dt_util.utcnow()
        self._read_all(now)
        self._read_reminder(now, at_start=True)
        self._read_guess(now)
        self._start_mould(now)
        self._evaluate()

    async def async_stop(self) -> None:
        """Stop everything and write the state file.

        The outdoor temperature's running day is counted up to now: the time until the next
        start counts as without a value (S1).
        """
        if self._started:
            now = dt_util.utcnow()
            if self.days is not None:
                self.days.stop(now)
            if self.insights is not None:
                self.insights.stop(now)
                self._checkpoint_insights(now)
            self._stop_preheat(now)
        self._running = False
        self._outdoor_retry.stop()
        self._unsubscribe()
        if self._unsub_stop is not None:
            self._unsub_stop()
            self._unsub_stop = None
        if self._unsub_phone is not None:
            self._unsub_phone()
            self._unsub_phone = None
        if self._unsub_started is not None:
            self._unsub_started()
            self._unsub_started = None
        if self._unsub_timer is not None:
            self._unsub_timer()
            self._unsub_timer = None
        for issue_id in self._issues:
            ir.async_delete_issue(self.hass, DOMAIN, issue_id)
        self._issues = set()
        await self._store.async_save(self._serialize())

    # --- Listening -----------------------------------------------------------------------------

    def _unsubscribe(self) -> None:
        while self._unsub_events:
            self._unsub_events.pop()()

    def _device_entries(self, entity_id: str) -> list[er.RegistryEntry]:
        """The other entities of the device an entity belongs to, disabled ones included."""
        registry = er.async_get(self.hass)
        entry = registry.async_get(entity_id)
        if entry is None or entry.device_id is None:
            return []
        return [
            item
            for item in er.async_entries_for_device(
                registry, entry.device_id, include_disabled_entities=True
            )
            if item.entity_id != entity_id
        ]

    def _last_seen_entries(
        self, sensor: str, entries: list[er.RegistryEntry]
    ) -> list[er.RegistryEntry]:
        """Of a room sensor's device's ``entries``, its Zigbee2MQTT ``last_seen`` sensor."""
        own = er.async_get(self.hass).async_get(sensor)
        if own is None:
            return []
        return [entry for entry in entries if is_last_seen(entry, own)]

    @callback
    def _enable_last_seen(self) -> None:
        """Enable the ``last_seen`` sensor of each room sensor's device, if it was never enabled.

        Zigbee2MQTT's discovery enables it for a device first seen with this project's
        ``device_options`` (``compose.yaml``); one Home Assistant registered before that stays
        disabled, because ``enabled_by_default`` counts only at registration. Without it a live
        sensor whose values all repeat looks silent (concept section 5.4). Only an entity that its
        integration disabled is enabled; one the owner disabled is left alone. Home Assistant
        then reloads the MQTT integration about 30 seconds later, once for all of them, during
        which every MQTT entity is briefly unavailable.
        """
        registry = er.async_get(self.hass)
        by_integration = er.RegistryEntryDisabler.INTEGRATION
        for sensor in self._sensor_devices:
            for entry in self._last_seen_entries(sensor, self._device_entries(sensor)):
                if entry.disabled_by is by_integration:
                    _LOGGER.info(
                        "Enabling %s, so that every message of the room sensor %s counts",
                        entry.entity_id,
                        sensor,
                    )
                    registry.async_update_entity(entry.entity_id, disabled_by=None)

    @callback
    def _subscribe(self) -> None:
        self._unsubscribe()
        self._resubscribe = False
        self._roles = {}

        def add(entity_id: str, role: Callable[[State | None, datetime], None]) -> None:
            self._roles.setdefault(entity_id, []).append(role)

        for entity_id in self.config.presence:
            add(entity_id, self._presence_role(entity_id))
        if self.config.outdoor_temperature is not None:
            # Read in each evaluation (_step_outdoor); a change of it is a reason to evaluate.
            add(self.config.outdoor_temperature, lambda _state, _now: None)
        for room in self.rooms.values():
            for entity_id, field_name in room.config.entities():
                add(entity_id, self._existence_role(room, entity_id, field_name))
            for driver in room.drivers:
                add(driver.entity_id, self._thermostat_role(room, driver))
            for window in room.config.windows:
                add(window, self._window_role(room, window))
            for window in room.config.window_detection:
                # Read by the insights in each evaluation; a change is a reason to evaluate.
                add(window, lambda _state, _now: None)
            if room.config.schedule:
                add(room.config.schedule, self._schedule_role(room))
        for sensor in self._watched_sensors():
            # Read by the mould guard in each evaluation; a change is a reason to evaluate.
            add(sensor, lambda _state, _now: None)
        if self.window_reminder is not None:
            for source in self.window_reminder.rooms.values():
                for entity_id in (*source.contacts, *source.detection):
                    add(entity_id, self._reminder_role(entity_id))
        guess_sensors = self.window_guess.entities() if self.window_guess is not None else set()
        for entity_id in sorted(guess_sensors):
            add(entity_id, self._guess_role(entity_id))
        if self.config.holiday is not None and self.config.holiday.calendar is not None:
            add(self.config.holiday.calendar, self._calendar_role)
        if self._roles:
            self._unsub_events.append(
                async_track_state_change_event(self.hass, set(self._roles), self._on_state_event)
            )
        sensors = {
            room.config.temperature_sensor
            for room in self.rooms.values()
            if room.config.temperature_sensor
        }
        if self.config.outdoor_temperature is not None:
            # Judged by its device's reports, as a room sensor is (concept section 5.7).
            sensors.add(self.config.outdoor_temperature)
        if self.mould is not None:
            # The humidity sensors the mould guard reads, judged as a room sensor is (M2).
            sensors |= {
                room.config.humidity_sensor
                for room_id, room in self.rooms.items()
                if room_id in self.mould.rooms and room.config.humidity_sensor
            }
        # A watched room's sensors, judged as a room sensor is (M2).
        sensors |= self._watched_sensors()
        # The guessed rooms' sensors, judged as a room sensor is (W17).
        sensors |= guess_sensors
        self._sensor_devices = {
            sensor: {entry.entity_id for entry in self._device_entries(sensor)}
            for sensor in sensors
        }
        if self._started:
            self._enable_last_seen()
        reporters = sensors | {item for items in self._sensor_devices.values() for item in items}
        self._sensor_entities = reporters
        if reporters:
            self._unsub_events.append(
                async_track_state_report_event(self.hass, reporters, self._on_sensor_report)
            )
        siblings_only = reporters - set(self._roles)
        if siblings_only:
            self._unsub_events.append(
                async_track_state_change_event(self.hass, siblings_only, self._on_sensor_report)
            )

    @callback
    def _on_state_event(self, event: Event[EventStateChangedData]) -> None:
        now = dt_util.utcnow()
        state = event.data["new_state"]
        for role in self._roles.get(event.data["entity_id"], ()):
            role(state, now)
        if event.data["entity_id"] in self._sensor_entities:
            # An entity of a room sensor's device changed: the temperature, the humidity,
            # ``last_seen``, the battery. One message writes several of them, and ``last_seen``
            # may be written after the reading: after a restart every entity is unknown until
            # Zigbee2MQTT sends its states again, and an evaluation between the writes would
            # take the reading of a sensor that died before the restart for fresh and feed it
            # to the thermostats.
            self._evaluate_after_message()
            return
        self._evaluate()

    @callback
    def _on_sensor_report(
        self, event: Event[EventStateReportedData] | Event[EventStateChangedData]
    ) -> None:
        """A room sensor's device reported: only of interest while the sensor counts as stale.

        Evaluated once the current message is through: Zigbee2MQTT sends all of a device's
        values in one message, and Home Assistant writes its entities one after the other. Were
        the device's ``last_seen`` written before its temperature, an evaluation at once would
        take the old temperature for fresh and feed it to the thermostats.
        """
        if (
            any(
                not room.sensor_fresh and room.config.temperature_sensor
                for room in self.rooms.values()
            )
            or (self.config.outdoor_temperature is not None and self.outdoor is None)
            or (
                self.mould is not None
                and any(guarded.risk is None for guarded in self.mould.rooms.values())
            )
        ):
            self._evaluate_after_message()

    @callback
    def _evaluate_after_message(self) -> None:
        """Evaluate once every entity of the message being written has its new state.

        Home Assistant's MQTT integration writes the entities of one message one after the
        other without giving up control, so the next turn of the event loop is after all of
        them. One evaluation serves any number of writes of that message.
        """
        if self._sensor_report_due:
            return
        self._sensor_report_due = True

        def evaluate() -> None:
            self._sensor_report_due = False
            self._evaluate()

        self.hass.loop.call_soon(evaluate)

    @callback
    def _read_all(self, now: datetime) -> None:
        """Read every configured entity as it is now (start-up and reload)."""
        for room in self.rooms.values():
            for entity_id, field_name in room.config.entities():
                self._existence_role(room, entity_id, field_name)(
                    self.hass.states.get(entity_id), now
                )
            for window in room.config.windows:
                self._window_role(room, window)(self.hass.states.get(window), now)
            if room.config.schedule:
                self._schedule_role(room)(self.hass.states.get(room.config.schedule), now)
            for driver in room.drivers:
                state = self.hass.states.get(driver.entity_id)
                if state is None and not self._started:
                    continue
                report = self._report(driver.entity_id, state)
                if report is not None and state is not None:
                    self._learn_range(driver.entity_id, state, report)
                driver.on_report(report, now, exists=state is not None)
        for entity_id in self.config.presence:
            self._presence_role(entity_id)(self.hass.states.get(entity_id), now)

    def _existence_role(
        self, room: RoomRuntime, entity_id: str, field_name: str
    ) -> Callable[[State | None, datetime], None]:
        def role(state: State | None, _now: datetime) -> None:
            if state is None and self._started:
                room.missing[entity_id] = field_name
            else:
                room.missing.pop(entity_id, None)

        return role

    def _thermostat_role(
        self, room: RoomRuntime, driver: ThermostatDriver
    ) -> Callable[[State | None, datetime], None]:
        def role(state: State | None, now: datetime) -> None:
            if state is None and not self._started:
                return
            report = self._report(driver.entity_id, state)
            if report is not None and state is not None:
                self._learn_range(driver.entity_id, state, report)
            outcome = driver.on_report(
                report,
                now,
                exists=state is not None,
                adopt=room.decision is not None and room.decision.heating,
            )
            if outcome.returned:
                # A thermostat paired after the start is recognised as slow now.
                driver.slow = self._slow(room.thermostats[driver.entity_id])
                self._write_settings(room, room.thermostats[driver.entity_id], now)
            if outcome.hand_target is not None:
                room.settle = Settle(
                    driver.entity_id, outcome.hand_target, now + self.config.timing.manual_settle
                )

        return role

    def _window_role(
        self, room: RoomRuntime, entity_id: str
    ) -> Callable[[State | None, datetime], None]:
        def role(state: State | None, now: datetime) -> None:
            if state is None and not self._started:
                return  # not loaded yet: a restored pause waits for it
            room.windows.update(
                entity_id,
                contact_of(state.state if state else None),
                state.last_changed if state else now,
            )

        return role

    def _reminder_role(self, entity_id: str) -> Callable[[State | None, datetime], None]:
        """A window contact or ``window_detection`` entity the reminder reads (section 5.10).

        Nothing is told before Home Assistant has finished starting; the first reading then is
        the start's (W9).
        """

        def role(state: State | None, now: datetime) -> None:
            reminder = self.window_reminder
            if reminder is None or not self._started:
                return
            reminder.observe(entity_id, contact_of(state.state if state else None), now)

        return role

    def _read_reminder(self, now: datetime, *, at_start: bool) -> None:
        """Tell the reminder every source as it is now: at the start (W9), or after a reload,
        when a source it did not read before begins an opening at its state's last change."""
        reminder = self.window_reminder
        if reminder is None:
            return
        entities = dict.fromkeys(
            entity_id
            for source in reminder.rooms.values()
            for entity_id in (*source.contacts, *source.detection)
        )
        for entity_id in entities:
            state = self.hass.states.get(entity_id)
            changed = now if at_start or state is None else min(state.last_changed, now)
            reminder.observe(
                entity_id,
                contact_of(state.state if state else None),
                changed,
                at_start=at_start,
            )
        if at_start:
            reminder.started(now)

    def _guess_role(self, entity_id: str) -> Callable[[State | None, datetime], None]:
        """A sensor of a room the guess reads (section 5.10, W14): each state with the time Home
        Assistant stamped it. Nothing is told before Home Assistant has finished starting; the
        readings then begin at the start (W20)."""

        def role(state: State | None, now: datetime) -> None:
            guess = self.window_guess
            if guess is None or not self._started:
                return
            stamp = state.last_changed if state is not None else now
            guess.observe(entity_id, state.state if state is not None else None, stamp)

        return role

    def _read_guess(self, now: datetime) -> None:
        """Tell the guess every sensor as it is now, at the start or after a reload: a room
        guessed for anew begins its readings now (W14a); for a room kept, its readings go on."""
        guess = self.window_guess
        if guess is None:
            return
        for entity_id in sorted(guess.entities()):
            state = self.hass.states.get(entity_id)
            guess.observe(entity_id, state.state if state is not None else None, now, heard=False)

    def _schedule_role(self, room: RoomRuntime) -> Callable[[State | None, datetime], None]:
        def role(state: State | None, _now: datetime) -> None:
            if room.schedule.update(state.state if state else None):
                room.state.on_schedule_change(room.schedule.last)

        return role

    def _presence_role(self, entity_id: str) -> Callable[[State | None, datetime], None]:
        def role(state: State | None, now: datetime) -> None:
            if state is None and not self._started:
                return  # not loaded yet: a restored reading stands meanwhile
            self.presence.update(
                entity_id, presence_of(entity_id, state.state if state else None), now
            )

        return role

    def _report(self, entity_id: str, state: State | None) -> Report | None:
        """Read a thermostat's state into a report; None while it cannot be used."""
        if state is None or state.state in UNAVAILABLE_STATES:
            return None
        attributes = state.attributes
        modes = tuple(str(mode) for mode in attributes.get("hvac_modes") or ())
        step = _float(attributes.get("target_temp_step"))
        if not step or step <= 0:
            component = self.hass.data.get(CLIMATE_COMPONENT)
            entity = component.get_entity(entity_id) if component is not None else None
            step = float(entity.precision) if entity is not None else DEFAULT_STEP
        minimum = _float(attributes.get("min_temp"))
        maximum = _float(attributes.get("max_temp"))
        action = attributes.get("hvac_action")
        return Report(
            mode=state.state,
            target=_float(attributes.get("temperature")),
            current=_float(attributes.get("current_temperature")),
            modes=modes,
            min_temp=minimum if minimum is not None else _CLIMATE_MIN,
            max_temp=maximum if maximum is not None else _CLIMATE_MAX,
            step=step,
            action=str(action) if action is not None else None,
        )

    def _learn_range(self, entity_id: str, state: State, report: Report) -> None:
        """Keep what a thermostat accepts, as it reports it (work package 48)."""
        attributes = state.attributes
        limits = device_limits(
            _float(attributes.get("min_temp")),
            _float(attributes.get("max_temp")),
            _float(attributes.get("target_temp_step")),
            precision=report.step,
        )
        if limits is not None:
            self._ranges[entity_id] = limits

    # --- Work package 48: what the devices accept ------------------------------------------------

    def _combined(self, key: str, ranges: list[Limits], what: str) -> Combined:
        """Combine ``ranges``, and say once in the log when they have nothing in common."""
        combined = combine(ranges)
        if not combined.conflict:
            self._conflicts.discard(key)
        elif key not in self._conflicts:
            self._conflicts.add(key)
            limits = combined.limits
            _LOGGER.warning(
                "The ranges of %s have no temperature in common (%s); its settings use the "
                "widest, %g to %g °C, and each thermostat is sent the nearest it accepts",
                what,
                ", ".join(f"{item.minimum:g} to {item.maximum:g} °C" for item in ranges),
                limits.minimum,
                limits.maximum,
            )
        return combined

    def _update_limits(self) -> None:
        """Each room's range from its thermostats' last reports, and the home's from the rooms;
        then every stored setting brought into its range.

        A thermostat never seen is left out of its room's range, and a room none of whose
        thermostats was ever seen out of the home's; with nothing seen, 5 to 30 °C stands. A
        stored setting is fitted only once every thermostat it reaches has reported, so that the
        default range never rewrites it (concept section 5.2).
        """
        for room in self.rooms.values():
            known = [
                self._ranges[trv.entity] for trv in room.config.trvs if trv.entity in self._ranges
            ]
            combined = self._combined(
                f"room {room.config.id}", known, f"the thermostats of room {room.config.id}"
            )
            room.limits, room.limits_conflict = combined.limits, combined.conflict
            room.limits_seen = bool(known)
            room.limits_complete = bool(known) and len(known) == len(room.config.trvs)
        rooms = list(self.rooms.values())
        self.home_limits = self._combined(
            "home",
            [room.limits for room in rooms if room.limits_seen],
            "the rooms (away and holiday)",
        ).limits
        self._home_limits_complete = bool(rooms) and all(room.limits_complete for room in rooms)
        guarded = [room for room in rooms if room.config.mould_guarded]
        self.mould_limits = (
            self._combined(
                "mould",
                [room.limits for room in guarded if room.limits_seen],
                "the rooms the mould guard covers",
            ).limits
            if self.mould is not None
            else DEFAULT_LIMITS
        )
        self._mould_limits_complete = bool(guarded) and all(
            room.limits_complete for room in guarded
        )
        self._note_waiting("home", "The away and holiday temperatures", self._never_seen(rooms))
        self._note_waiting(
            "mould",
            "The mould protection temperature",
            self._never_seen(guarded) if self.mould is not None else None,
        )
        self._fit_settings()

    def _never_seen(self, rooms: Iterable[RoomRuntime]) -> tuple[str, ...]:
        """The thermostats of ``rooms`` that have never reported their range."""
        return tuple(
            sorted(
                trv.entity
                for room in rooms
                for trv in room.config.trvs
                if trv.entity not in self._ranges
            )
        )

    def _note_waiting(self, key: str, what: str, waiting: tuple[str, ...] | None) -> None:
        """Keep, for the diagnostics, which thermostats a home-wide fit waits for, and say once at
        info level when it starts waiting and when it no longer waits (issue #133). None: the
        setting does not exist, and nothing is said."""
        before = self.fit_waits_for.get(key, ())
        self.fit_waits_for[key] = waiting or ()
        if waiting is None:
            return
        if waiting and not before:
            _LOGGER.info(
                "%s: the fit to what the thermostats accept waits for %s, which have not "
                "reported their range yet",
                what,
                ", ".join(waiting),
            )
        elif before and not waiting:
            _LOGGER.info(
                "%s: the fit no longer waits; every thermostat reached has reported its range",
                what,
            )

    @staticmethod
    def _fit(what: str, value: float, limits: Limits) -> float:
        """``value``, or the nearest accepted one, which is said once in the log."""
        fitted = limits.fit(value)
        if not same(fitted, value):
            _LOGGER.info(
                "%s was %g °C, which the thermostats do not accept (%g to %g °C in %g K steps); "
                "it is now %g °C, the nearest they accept",
                what,
                value,
                limits.minimum,
                limits.maximum,
                limits.step,
                fitted,
            )
        return fitted

    def _fit_settings(self) -> None:
        """A stored or configured temperature outside what its devices accept becomes the
        nearest they accept, as the thermostats themselves already clamp it (work package 48);
        only where every thermostat it reaches has reported its range."""
        for room in self.rooms.values():
            if not room.limits_complete:
                continue
            state, limits = room.state, room.limits
            state.comfort = self._fit(f"Room {room.config.id}: comfort", state.comfort, limits)
            state.eco = self._fit(f"Room {room.config.id}: eco", state.eco, limits)
            if isinstance(state.hand, Boost):
                state.hand = replace(
                    state.hand,
                    temperature=self._fit(
                        f"Room {room.config.id}: the boost", state.hand.temperature, limits
                    ),
                )
        if self._home_limits_complete:
            self.away_temperature = self._fit(
                "The away temperature", self.away_temperature, self.home_limits
            )
            if (holiday := self.holiday) is not None:
                holiday.temperature = self._fit(
                    "The holiday temperature", holiday.temperature, self.home_limits
                )
                holiday.warmup_temperature = self._fit(
                    "The holiday's warm-up temperature",
                    holiday.warmup_temperature,
                    self.home_limits,
                )
        if (guard := self.mould) is not None and self._mould_limits_complete:
            guard.protection_temperature = self._fit(
                "The mould protection temperature", guard.protection_temperature, self.mould_limits
            )

    @staticmethod
    def accepted(limits: Limits, value: float) -> float:
        """A temperature set by hand or by a service: refused outside ``limits`` with the range
        in the message, rounded to its step otherwise (work package 48)."""
        if not math.isfinite(value) or not limits.accepts(value):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="temperature_out_of_range",
                translation_placeholders={
                    "temperature": f"{value:g}",
                    "min": f"{limits.minimum:g}",
                    "max": f"{limits.maximum:g}",
                    "step": f"{limits.step:g}",
                },
            )
        return limits.fit(value)

    # --- Evaluation ----------------------------------------------------------------------------

    @property
    def occupied(self) -> bool:
        """``binary_sensor.cave_home_occupied``."""
        return self.away.occupied(dt_util.utcnow())

    def _is_away(self, now: datetime) -> bool:
        """The home's away: row 5's condition for a room that follows it."""
        return is_away(self.home_mode, self.away.occupied(now))

    def _room_away(self, room: RoomRuntime, now: datetime) -> bool:
        """Row 5's condition for the room: never for one with ``follows_away: false``."""
        return is_away(self.home_mode, self.away.occupied(now), room.config.follows_away)

    @callback
    def _evaluate(self) -> None:
        """Bring everything up to date, send what is due, and set the next timer."""
        if not self._running:
            return
        if self._evaluating:
            self._again = True
            return
        self._evaluating = True
        now = dt_util.utcnow()
        try:
            if self._resubscribe:
                self._subscribe()
            self._again = True
            while self._again:
                self._again = False
                now = dt_util.utcnow()
                self._evaluate_once(now)
            if self._resubscribe:
                self._subscribe()
            self._save_if_changed()
            self._sync_issues(now)
            for listener in list(self._listeners):
                listener()
        finally:
            self._evaluating = False
            # Armed from the time the evaluation used, so a deadline that passed meanwhile is
            # handled at once rather than dropped.
            self._schedule_timer(now)

    def _decide(self, room: RoomRuntime, now: datetime, away: bool) -> Decision:
        schedule = self.hass.states.get(room.config.schedule) if room.config.schedule else None
        # A room with follows_away: false is kept out of the holiday and its warm-up as out of
        # away (rows 4b, 4c and 5): it follows its own schedule (section 5.3).
        holiday = self._holiday_target(now) if room.config.follows_away else None
        decision = decide(
            home_mode=self.home_mode,
            room=room.state,
            window_paused=room.windows.evaluate(now),
            away=away,
            schedule_is_on=schedule_on(schedule.state if schedule else None),
            away_temperature=self.away_temperature,
            # A holiday holds the pre-heat back as away does (section 5.11).
            preheat=self._plan_preheat(room, now, away or holiday is not None, schedule),
            holiday=holiday,
            mould_floor=self._mould_floor(room, now),
        )
        # What the room's thermostats accept: a boost or holiday temperature beyond it is shown as
        # the nearest they accept, which is what they are sent (work package 48).
        return replace(decision, target=room.limits.fit(decision.target))

    def _someone_home(self, now: datetime) -> bool:
        return someone_home(
            self.presence.effective(entity_id, now) for entity_id in self.config.presence
        )

    def _evaluate_once(self, now: datetime) -> None:
        try:
            self._update_limits()
        except Exception:  # the ranges must not stop the rooms; the last ones stand
            _LOGGER.exception("Working out what the thermostats accept failed; the last stands")
        try:
            self._step_outdoor(now)
        except Exception:  # the outdoor temperature must not stop the rooms
            _LOGGER.exception("Counting the outdoor temperature failed; it counts as missing")
            self.outdoor = None
        self.away.update(self._someone_home(now), now)
        away = self._is_away(now)
        try:
            self._step_holiday(now)
        except Exception:  # the holiday must not stop the rooms
            _LOGGER.exception("The holiday mode failed")
            # Its moments may now lie in the past; the timer must not fire again at once.
            self._holiday_retry = now + HOLIDAY_RETRY
        else:
            self._holiday_retry = None
        if self.preheat is not None:
            self.preheat.started = self._started
        for room in self.rooms.values():
            try:
                # A room with follows_away: false is never away (row 5), so neither its decision,
                # its pre-heat nor its hand actions see the home's away (section 5.3).
                self._evaluate_room(room, now, away and room.config.follows_away)
            except Exception as err:  # one room must not stop the others
                _LOGGER.exception("Evaluating room %s failed", room.config.id)
                room.error = str(err) or type(err).__name__
            else:
                room.error = None
        for watched in self.watched.values():
            self._observe_watched(watched, now)
        try:
            self._step_insights(now)
        except Exception:  # the insights must not stop the heating
            _LOGGER.exception("Counting the heating insights failed")
            # Their moments may now lie in the past; the timer must not fire again at once.
            self._insights_retry = now + INSIGHTS_RETRY
        else:
            self._insights_retry = None
        try:
            self._step_preheat(now)
        except Exception:  # the pre-heat must not stop the heating
            _LOGGER.exception("The pre-heat failed")
        try:
            self._step_reminder(now, away)
        except Exception:  # the reminder must not stop the heating
            _LOGGER.exception("The window-open reminder failed")
        try:
            self._step_guess(now)
        except Exception:  # the guess must not stop the heating or the reminder
            _LOGGER.exception("The window guess failed")
        try:
            self._step_mould(now)
        except Exception:  # the mould guard must not stop the heating
            _LOGGER.exception("The mould guard failed")

    def _evaluate_room(self, room: RoomRuntime, now: datetime, away: bool) -> None:
        room.state.on_presence(away)
        room.state.expire(now)
        # The room's temperature before the decision: the pre-heat's lead depends on it (5.9).
        sensor = self._sensor_value(room, now)
        readings = [
            driver.report.current
            for driver in room.drivers
            if driver.available and driver.report and driver.report.current is not None
        ]
        room.temperature, room.sensor_fresh = room_temperature(sensor, readings)
        # The mould guard's reading before the decision: row 4a depends on it (5.12, M9).
        self._observe_mould(room.config.id, room.config.humidity_sensor, sensor, now)
        decision = self._decide(room, now, away)
        if room.settle is not None and now >= room.settle.due:
            self._finish_settle(room, decision, now, away)
            decision = self._decide(room, now, away)
        room.decision = decision
        # The room's target stays what the entities show and the costs count; only what is sent
        # to its thermostats carries the sensor correction (section 5.13).
        room.correction_applied = self._correct(room, decision, sensor, now)
        want = Want(heat=decision.heating, target=decision.target + room.correction_applied)
        # Nothing is sent while hand changes settle, nor while Home Assistant is still starting
        # and the room's other inputs may not be known yet.
        may_send = room.settle is None and self._started
        for driver in room.drivers:
            driver.set_want(want, now)
            if (command := driver.tick(now, may_send=may_send)) is not None:
                self._send(driver, command)
        self._observe_preheat(room, now, decision)

        room.humidity = self._number_state(room.config.humidity_sensor)
        # What the available thermostats say they do. A FRITZ! thermostat says nothing (the box
        # does not report whether the valve is open). The room heats if one says it heats; it is
        # idle only if every one of them says something else; otherwise nobody knows (None),
        # because a thermostat that says nothing may be heating.
        actions = [
            driver.report.action if driver.report else None
            for driver in room.drivers
            if driver.available
        ]
        if "heating" in actions:
            room.heating_action = True
        elif actions and None not in actions:
            room.heating_action = False
        else:
            room.heating_action = None
        self._feed(room, sensor, now)
        for entity_id, due in list(room.settings_due.items()):
            if now >= due:
                del room.settings_due[entity_id]
                self._write_settings(room, room.thermostats[entity_id], now)
        self._write_pending_settings(room, now)

    # --- Concept section 5.13: the room-sensor correction ---------------------------------------

    def _correct(
        self, room: RoomRuntime, decision: Decision, sensor: float | None, now: datetime
    ) -> float:
        """What the room's sensor correction adds to the target sent to its thermostats.

        A failure is logged once, adds nothing and shows as the state ``failed`` while it lasts:
        the room's heating goes on without it."""
        correction = room.correction
        if correction is None:
            return 0.0
        try:
            hand = room.state.hand
            entity = room.config.temperature_sensor
            state = self.hass.states.get(entity) if entity else None
            applied = correction.update(
                now,
                temperature=sensor,
                target=decision.target,
                override_until=hand.until if isinstance(hand, Override) else None,
                hold=self._correction_hold(room, decision, now),
                limits=room.limits,
                closed=self._valves_closed(room),
                reported=self._sensor_last_report(entity)
                if entity and sensor is not None
                else None,
                unavailable=state is None or state.state in UNAVAILABLE_STATES,
            )
        except Exception:  # the correction must not stop the heating
            if not room.correction_failed:
                _LOGGER.exception("The sensor correction of %s failed", room.config.id)
            room.correction_failed = True
            return 0.0
        room.correction_failed = False
        return applied

    @staticmethod
    def _valves_closed(room: RoomRuntime) -> bool:
        """Whether every thermostat of the room that reports reads at least ``CLOSED_ABOVE``
        above the target it has, so that its valve is shut (section 5.13)."""
        readings = [
            (driver.report.current, driver.report.target)
            for driver in room.drivers
            if driver.available and driver.report is not None
        ]
        return bool(readings) and all(
            current is not None and target is not None and current >= target + CLOSED_ABOVE
            for current, target in readings
        )

    @staticmethod
    def _correction_hold(room: RoomRuntime, decision: Decision, now: datetime) -> Hold | None:
        """Why the room's correction must not move now, if anything (section 5.13)."""
        if not decision.heating:
            return Hold.RADIATORS_OFF
        if (hold := _CORRECTION_HOLDS.get(decision.reason)) is not None:
            return hold
        for driver in room.drivers:
            if (
                driver.status(now) is not Status.OK
                or driver.send_due is not None
                or not driver.matches()
            ):
                return Hold.THERMOSTATS
        return None

    def correction_attributes(self, room: RoomRuntime) -> dict[str, Any]:
        """``sensor_correction`` and ``sensor_correction_state`` of the room's climate entity,
        only for a room that has the correction."""
        if room.correction is None:
            return {}
        state = CorrectionState.FAILED if room.correction_failed else room.correction.state
        return {
            SENSOR_CORRECTION: room.correction_applied,
            SENSOR_CORRECTION_STATE: state.value,
        }

    # --- Concept section 5.9: the learning pre-heat ----------------------------------------------

    def _preheat_basis(self, room: RoomRuntime) -> Basis | None:
        """The basis of the temperature the room shows (P4)."""
        if room.temperature is None:
            return None
        return Basis.ROOM_SENSOR if room.sensor_fresh else Basis.THERMOSTATS

    def _plan_preheat(
        self, room: RoomRuntime, now: datetime, away: bool, schedule: State | None
    ) -> bool:
        """Whether pre-heat runs for the room now (P2, P3): the schedule's state and its
        ``next_event`` as they are now, never from the recorder. A failing pre-heat leaves the
        room on its plain schedule."""
        preheat = self.preheat
        if preheat is None or room.config.id not in preheat.rooms:
            return False
        try:
            return preheat.plan(
                room.config.id,
                now,
                Situation(
                    schedule=schedule.state if schedule else None,
                    next_comfort=_datetime(schedule.attributes.get("next_event"))
                    if schedule
                    else None,
                    temperature=room.temperature,
                    basis=self._preheat_basis(room),
                    comfort=room.state.comfort,
                    summer=self.home_mode is HomeMode.OFF,
                    away=away,
                    room_off=room.state.mode is RoomMode.OFF,
                    override=isinstance(room.state.hand, Override),
                ),
            )
        except Exception:  # the room runs its plain schedule
            _LOGGER.exception("The pre-heat of room %s failed", room.config.id)
            return False

    def _observe_preheat(self, room: RoomRuntime, now: datetime, decision: Decision) -> None:
        """Feed what the room does after its decision to its warm-ups (P4, P5). Nothing is
        recorded before Home Assistant has finished starting."""
        preheat = self.preheat
        if preheat is None or room.config.id not in preheat.rooms or not self._started:
            return
        sources = room.config.windows + room.config.window_detection
        window_open = room.windows.paused or any(
            (state := self.hass.states.get(entity_id)) is not None and state.state == "on"
            for entity_id in sources
        )
        statuses = [driver.status(now) for driver in room.drivers]
        schedule = self.hass.states.get(room.config.schedule) if room.config.schedule else None
        try:
            preheat.observe(
                room.config.id,
                now,
                Observation(
                    reason=decision.reason.value,
                    temperature=room.temperature,
                    basis=self._preheat_basis(room),
                    comfort=room.state.comfort,
                    window_open=window_open,
                    thermostats_ok=not any(status in _PREHEAT_SPOILING for status in statuses),
                    confirmed=decision.heating
                    and all(
                        status is Status.OK and driver.matches()
                        for status, driver in zip(statuses, room.drivers, strict=True)
                    ),
                    home_mode=self.home_mode.value,
                    outdoor=self.outdoor,
                    schedule_on=schedule is not None and schedule.state == "on",
                ),
            )
        except Exception:  # the heating goes on
            _LOGGER.exception("Recording the pre-heat of room %s failed", room.config.id)

    def _step_preheat(self, now: datetime) -> None:
        """Every day P8's check; what the pre-heat tells (P9); its checkpoints (P11)."""
        preheat = self.preheat
        if preheat is None or not self._started:
            return
        today = now.astimezone(preheat.zone).date()
        if today != self._preheat_day:
            self._preheat_day = today
            preheat.day_check(now)
        for note in preheat.take_notifications():
            self._notify(note)
        checkpoint = self._preheat_checkpoint
        # A checkpoint after now is a clock stepped back: taken again now, so that the next one,
        # and with it the next reading of every room, is an hour from now, not an hour after a
        # time the clock reaches again only later (P11).
        if (
            checkpoint is None
            or now < checkpoint
            or now >= checkpoint + PREHEAT_CHECKPOINT
            or preheat.mark() != self._preheat_mark
        ):
            self._checkpoint_preheat(now)

    def preheat_shown(self, room_id: str) -> tuple[str, dict[str, Any]] | None:
        """``sensor.cave_<room>_preheat``: its state and attributes (P9)."""
        preheat = self.preheat
        if preheat is None or room_id not in preheat.rooms:
            return None
        try:
            return preheat.rooms[room_id].plan.state.value, preheat.attributes(
                room_id, dt_util.utcnow()
            )
        except Exception:  # the sensor shows unknown; the heating and other entities go on
            _LOGGER.exception("Showing the pre-heat of room %s failed", room_id)
            return None

    @callback
    def set_preheat_switch(self, on: bool) -> None:
        """``switch.cave_preheat``: off ends every pre-heat that runs (P10)."""
        if self.preheat is None:
            return
        self.preheat.set_switch(on)
        self._evaluate()

    # --- Concept section 5.11: holiday mode -----------------------------------------------------

    def _holiday_target(self, now: datetime) -> HolidayTarget | None:
        """Rows 4b and 4c: the holiday's temperature, or its warm-up's, while one is in effect.
        A failing holiday leaves the rooms as without one."""
        if self.holiday is None:
            return None
        try:
            return self.holiday.target(now)
        except Exception:  # the rooms go on as without a holiday
            _LOGGER.exception("The holiday's target failed")
            return None

    def _step_holiday(self, now: datetime) -> None:
        """What the holiday does at an evaluation (H3, H5, H7), and the calendar read when it is
        due (H1). Nothing is told or ended before Home Assistant has finished starting.

        Someone is home while ``binary_sensor.cave_home_occupied`` is on; in a home without
        ``presence`` nobody is ever known to come home, and the warm-up holds until its end.
        """
        holiday = self.holiday
        if holiday is None or not self._started:
            return
        home = self.away.occupied(now) if self.config.presence else None
        for note in holiday.step(now, home):
            self._notify(note, actions=HOLIDAY_BUTTONS)
        self._ask_calendar(now)

    def _holiday_deadlines(self, now: datetime) -> list[datetime]:
        """The holiday's next phase change and the calendar's next read."""
        if self.holiday is None:
            return []
        moments: list[datetime] = []
        if (moment := self.holiday.next_deadline(now)) is not None:
            moments.append(moment)
        holiday = self.config.holiday
        if (
            self._started
            and holiday is not None
            and holiday.calendar is not None
            and self._calendar_due is not None
            and not self._calendar_asking
        ):
            moments.append(max(self._calendar_due, now + timedelta(seconds=1)))
        retry = self._holiday_retry
        return moments if retry is None else [max(moment, retry) for moment in moments]

    def _calendar_role(self, _state: State | None, now: datetime) -> None:
        """The holiday calendar changed (an event began or ended, or the next one changed): it
        is read again at once."""
        self._calendar_due = now

    def _ask_calendar(self, now: datetime) -> None:
        """Read the holiday calendar when it is due: at the start, after a reload, when the
        calendar changes and every ``CALENDAR_CHECK`` (H1)."""
        holiday = self.config.holiday
        calendar = holiday.calendar if holiday is not None else None
        due = self._calendar_due
        if calendar is None or self._calendar_asking or due is None or now < due:
            return
        self._calendar_asking = True
        self._calendar_due = now + CALENDAR_CHECK
        self.entry.async_create_task(
            self.hass,
            self._read_calendar(calendar, now),
            f"{DOMAIN} holiday calendar",
            eager_start=False,
        )

    async def _read_calendar(self, calendar: str, now: datetime) -> None:
        """Ask the calendar for its events from ``wait_after_end`` ago to ``CALENDAR_AHEAD``
        ahead through ``calendar.get_events``. An answer that fails or takes more than
        ``CALENDAR_TIMEOUT`` changes nothing: what was last read stands (H1, H10)."""
        try:
            holiday = self.config.holiday
            wait = holiday.wait_after_end if holiday is not None else timedelta(0)
            async with asyncio.timeout(CALENDAR_TIMEOUT):
                response = await self.hass.services.async_call(
                    "calendar",
                    "get_events",
                    {
                        ATTR_ENTITY_ID: calendar,
                        "start_date_time": now - wait,
                        "end_date_time": now + CALENDAR_AHEAD,
                    },
                    blocking=True,
                    return_response=True,
                )
        except Exception as err:  # what was last read stands
            _LOGGER.info("The holiday calendar %s could not be read: %r", calendar, err)
            self._calendar_asking = False
            self._evaluate()  # the timer for the next read
            return
        self._calendar_asking = False
        answer = response.get(calendar) if isinstance(response, Mapping) else None
        events = answer.get("events") if isinstance(answer, Mapping) else None
        current = self.holiday
        if (
            not isinstance(events, list)
            or current is None
            or not self._running
            or current.config.calendar != calendar
        ):
            return
        current.read(calendar_spans(events, current.config.title, current.zone), dt_util.utcnow())
        self._evaluate()

    def holiday_shown(self) -> tuple[str, dict[str, Any]]:
        """``sensor.cave_holiday``: the holiday in effect, or else the next one planned."""
        holiday = self.holiday
        shown = holiday.shown(dt_util.utcnow()) if holiday is not None else None
        if holiday is None or shown is None:
            return Phase.OFF.value, {
                "source": None,
                "start": None,
                "end": None,
                "warmup_from": None,
                "warmup_until": None,
            }
        begins = holiday.warmup_from(shown.span)
        return shown.phase.value, {
            "source": shown.source.value,
            "start": shown.span.start.isoformat(),
            "end": shown.span.end.isoformat(),
            "warmup_from": begins.isoformat() if begins is not None else None,
            "warmup_until": holiday.over_at(shown.span).isoformat() if holiday.warmup else None,
        }

    def _holiday_change(self, change: Callable[[Holiday], None]) -> None:
        """A change on the dashboard; a refused one raises with its message (H9)."""
        if self.holiday is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="holiday_not_configured"
            )
        try:
            change(self.holiday)
        except Refused as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key=err.key,
                translation_placeholders=err.placeholders,
            ) from None
        self._evaluate()

    @callback
    def set_holiday_switch(self, on: bool) -> None:
        """``switch.cave_holiday``: on arms the dashboard's holiday, off ends it."""
        self._holiday_change(lambda holiday: holiday.arm(on, dt_util.utcnow()))

    @callback
    def set_holiday_start(self, value: datetime) -> None:
        """``datetime.cave_holiday_start``."""
        self._holiday_change(lambda holiday: holiday.set_start(value))

    @callback
    def set_holiday_end(self, value: datetime) -> None:
        """``datetime.cave_holiday_end``."""
        self._holiday_change(lambda holiday: holiday.set_end(value))

    @callback
    def set_holiday_warmup(self, on: bool) -> None:
        """``switch.cave_holiday_warmup``."""

        def change(holiday: Holiday) -> None:
            holiday.warmup = on

        self._holiday_change(change)

    @callback
    def set_holiday_number(self, key: str, value: float) -> None:
        """One of the holiday's numbers: ``temperature``, ``warmup_temperature``, or
        ``warmup_lead`` in hours."""

        def change(holiday: Holiday) -> None:
            if key == "warmup_lead":
                holiday.warmup_lead = timedelta(hours=value)
            elif key == "warmup_temperature":
                holiday.warmup_temperature = self.accepted(self.home_limits, value)
            else:
                holiday.temperature = self.accepted(self.home_limits, value)

        self._holiday_change(change)

    @callback
    def end_holiday(self) -> None:
        """``button.cave_end_holiday``: end every holiday in effect now (H5)."""

        def change(holiday: Holiday) -> None:
            if not holiday.end_now(dt_util.utcnow()):
                raise Refused("holiday_none_in_effect")

        self._holiday_change(change)

    # --- Concept section 5.8: the heating insights ---------------------------------------------

    def _step_insights(self, now: datetime) -> None:
        """Count what each room did up to now and take what it does now (I1 to I3); store the
        figures at the checkpoints of I7; send the weekly summary when it is due (I6).

        Nothing is counted before Home Assistant has finished starting: that time is not known.
        The insights read and never send (I5).
        """
        insights = self.insights
        config = self.config.insights
        if insights is None or config is None or not self._started:
            return
        values: dict[str, bool | None] = {key_of(HOME, OFF): self.home_mode is HomeMode.OFF}
        for room in self.rooms.values():
            decision = room.decision
            values[key_of(room.config.id, HEAT_CALL)] = heat_call(
                heating=None if decision is None or room.error else decision.heating,
                available=room.available,
                action=room.heating_action,
                temperature=room.temperature,
                target=decision.target if decision else None,
            )
            sources = room.config.windows + room.config.window_detection
            if sources:
                states = (self.hass.states.get(entity_id) for entity_id in sources)
                values[key_of(room.config.id, WINDOW_OPEN)] = windows_open(
                    state.state if state else None for state in states
                )
        completed = insights.observe(now, values)
        summarised = insights.summarised
        note = insights.summarise(
            now, config, [(room.config.id, room.config.name) for room in self.rooms.values()]
        )
        checkpoint = self._insights_checkpoint
        if (
            completed
            or summarised != insights.summarised
            or checkpoint is None
            or now >= checkpoint + INSIGHTS_CHECKPOINT
        ):
            self._checkpoint_insights(now)
        if note is not None:
            self._notify(note)

    # --- Concept section 5.10: the window-open reminder -------------------------------------------

    def _step_reminder(self, now: datetime, away: bool) -> None:
        """Send the reminders that are due and that nothing holds back (W3 to W6).

        Nothing is sent before Home Assistant has finished starting (W9). The reminder reads and
        never sends a command (W11).
        """
        reminder = self.window_reminder
        if reminder is None or not self._started:
            return
        conditions = Conditions(
            outdoor=self.outdoor,
            summer_off=self.home_mode is HomeMode.OFF,
            rooms_off=self._rooms_off(),
            away=away,
            readings={
                room_id: self._sensor_value(room, now) for room_id, room in self.rooms.items()
            },
        )
        for message in reminder.step(now, conditions):
            self._send_reminder(message)

    def _rooms_off(self) -> frozenset[str]:
        """The rooms of ``heating.yaml`` switched ``off`` (W5)."""
        return frozenset(
            room_id for room_id, room in self.rooms.items() if room.state.mode is RoomMode.OFF
        )

    def _step_guess(self, now: datetime) -> None:
        """Evaluate the guess (W14a to W17) and send or remove its notifications (W16), with the
        checks of W5 as a reminder's; nothing before Home Assistant has finished starting. It
        never sends a command and starts no window pause (W19)."""
        guess, reminder = self.window_guess, self.window_reminder
        if guess is None or reminder is None or not self._started:
            return
        conditions = Conditions(
            outdoor=self.outdoor,
            summer_off=self.home_mode is HomeMode.OFF,
            rooms_off=self._rooms_off(),
        )
        heard = {
            sensor: moment
            for sensor in guess.entities()
            if (moment := self._sensor_last_report(sensor)) is not None
        }
        for message in guess.step(now, conditions, switch_on=reminder.switch_on, heard=heard):
            self._send_reminder(message)

    def _send_reminder(self, message: Message) -> None:
        """A reminder or a guess through ``script.cave_notify``, with its buttons for the phone
        (W12) and its id as the phone app's tag, or its removal (W8).

        A removal clears the phone app's copy only when one may be there: a notification of the
        key was sent since this controller began (also one shown again in the UI only, W7, whose
        reminder reached the phone before the restart). Otherwise it is removed from the UI alone,
        so that a window closed before its first reminder sends nothing to the phone.
        """
        if message.message is None:
            if message.key in self._tagged:
                self._tagged.discard(message.key)
                self._clear(message.key)
            else:
                self._dismiss(message.key)
        else:
            self._tagged.add(message.key)
            self._notify(
                Notification(message.key, message.title, message.message),
                copy=message.copy,
                actions=[
                    {"action": button.action, "title": button.title} for button in message.buttons
                ],
                tag=True,
            )

    # --- Concept section 5.12: the mould guard ---------------------------------------------------

    def _start_mould(self, now: datetime) -> None:
        """Home Assistant has finished starting: the notifications shown before are shown again,
        in the UI only (M8)."""
        if self.mould is not None:
            self.mould.started(now)

    def _watched_sensors(self) -> set[str]:
        """The sensors of the watched rooms the mould guard covers (work package 51)."""
        if self.mould is None:
            return set()
        return {
            sensor
            for room in self.watched.values()
            if room.id in self.mould.rooms
            for sensor in (room.temperature_sensor, room.humidity_sensor)
            if sensor is not None
        }

    def _observe_watched(self, room: WatchedRoomConfig, now: datetime) -> None:
        """A watched room's readings for the mould guard; nothing of it is heated (M2)."""
        if self.mould is None or room.id not in self.mould.rooms:
            return
        try:
            temperature = self._fresh_reading(room.temperature_sensor, now)
        except Exception:  # the guard must not stop the heating
            _LOGGER.exception("The mould guard failed for room %s", room.id)
            return
        self._observe_mould(room.id, room.humidity_sensor, temperature, now)

    def _observe_mould(
        self, room_id: str, humidity_sensor: str | None, sensor: float | None, now: datetime
    ) -> None:
        """Give the guard the room's fresh readings (M2, M3). Nothing is read before Home
        Assistant has finished starting; meanwhile the level kept holds (M9, M12)."""
        guard = self.mould
        if guard is None or not self._started or room_id not in guard.rooms:
            return
        try:
            humidity = self._fresh_reading(humidity_sensor, now) if humidity_sensor else None
            outdoor = self.outdoor if self.config.outdoor_temperature is not None else None
            risk = assess(
                sensor,
                humidity,
                outdoor,
                month=dt_util.as_local(now).month,
                factor=guard.config.surface_factor,
            )
            guard.observe(room_id, risk, now)
        except Exception:  # the guard must not stop the room
            _LOGGER.exception("The mould guard failed for room %s", room_id)

    def _mould_floor(self, room: RoomRuntime, now: datetime) -> float | None:
        """Row 4a's temperature for the room, or None (M9)."""
        if self.mould is None:
            return None
        try:
            return self.mould.floor(room.config.id, now)
        except Exception:  # without it the room does what it did before
            _LOGGER.exception("The mould protection failed for room %s", room.config.id)
            return None

    def _step_mould(self, now: datetime) -> None:
        """Send the guard's notifications; nothing before Home Assistant has started (M8)."""
        if self.mould is None or not self._started:
            return
        for message in self.mould.step(now):
            self._send_mould(message)

    def _send_mould(self, message: Message) -> None:
        """A notification of the guard through ``script.cave_notify``, with its button for the
        phone, or its removal (M7)."""
        if message.message is None:
            self._dismiss(message.key)
        else:
            self._notify(
                Notification(message.key, message.title, message.message),
                copy=message.copy,
                actions=[
                    {"action": button.action, "title": button.title}
                    | ({"uri": button.uri} if button.uri is not None else {})
                    for button in message.buttons
                ],
            )

    def mould_shown(self, room_id: str) -> tuple[str, dict[str, Any]] | None:
        """``sensor.cave_<room>_mould_risk``'s state and attributes, None while unavailable."""
        return self.mould.shown(room_id) if self.mould is not None else None

    @callback
    def set_mould_protection(self, on: bool) -> None:
        """``switch.cave_mould_protection`` (M9)."""
        if self.mould is None:
            return
        self.mould.switch_on = on
        self._evaluate()

    @callback
    def set_mould_protection_temperature(self, value: float) -> None:
        """``number.cave_mould_protection_temperature`` (M9)."""
        if self.mould is None:
            return
        self.mould.protection_temperature = self.accepted(self.mould_limits, value)
        self._evaluate()

    @callback
    def _on_phone_action(self, event: Event) -> None:
        """A button of a reminder pressed on the phone (W12). Another app's action, and one of
        an opening that has ended, change nothing; a change goes into the state file (W9)."""
        action = event.data.get("action")
        reminder = self.window_reminder
        if not isinstance(action, str) or reminder is None:
            return
        if reminder.press(action, dt_util.utcnow()):
            _LOGGER.info("Window-open reminder: %s pressed on the phone", action)
            self._evaluate()

    @callback
    def set_window_reminder(self, on: bool) -> None:
        """``switch.cave_window_reminder``: off holds every reminder back (W5)."""
        if self.window_reminder is None:
            return
        self.window_reminder.switch_on = on
        self._evaluate()

    def insight_today(self, room_id: str, measure: str) -> tuple[float | None, float]:
        """A room's figure of today up to now, and today's hours not known."""
        if self.insights is None:
            return None, 0.0
        return self.insights.today(key_of(room_id, measure), dt_util.utcnow())

    def insight_day_start(self) -> datetime | None:
        """Where today began for the insights: the sensors' ``last_reset``."""
        if self.insights is None:
            return None
        return self.insights.today_start(dt_util.utcnow())

    def insight_attributes(self, room: RoomRuntime, measure: str) -> dict[str, Any]:
        """The attributes of a room's insights sensor (concept section 5.2)."""
        if self.insights is None:
            return {}
        _hours, unknown = self.insight_today(room.config.id, measure)
        attributes: dict[str, Any] = {"unknown_hours": round(unknown, 1)}
        if measure == HEAT_CALL:
            attributes["basis"] = "thermostat" if room.heating_action is not None else "temperature"
        else:
            attributes["sources"] = [*room.config.windows, *room.config.window_detection]
        attributes["days"] = [
            day.shown() for day in self.insights.shown_days(key_of(room.config.id, measure))
        ]
        return attributes

    # --- Concept section 5.7: the outdoor temperature and the summer mode -------------------------

    def _read_outdoor(self, now: datetime) -> tuple[float | None, datetime | None]:
        """``sensor.cave_outdoor_temperature``: the source's temperature in °C, or ``None``, and
        until when it is valid: its newest report plus ``outdoor_stale``.

        ``None`` while the source is missing, unavailable or not a number, has no unit of
        temperature, or its newest report is older than ``outdoor_stale``. The newest report is
        judged as a room sensor's (section 5.4): a weather entity renews it at every poll, a
        Zigbee2MQTT device by its ``last_seen``.
        """
        source = self.config.outdoor_temperature
        if source is None:
            return None, None
        state = self.hass.states.get(source)
        celsius = _outdoor_celsius(source, state)
        if celsius is None:
            return None, None
        last = self._sensor_last_report(source)
        stale = self.config.timing.outdoor_stale
        if last is None or not sensor_fresh(last, now, stale):
            return None, None
        return celsius, last + stale

    def _outdoor_to_ask(self) -> str | None:
        """The source, when it is to be asked to update (``source_retry.py``): Home Assistant
        is running (started, not stopping) and the source has no temperature (unavailable,
        unknown, not a number or no unit of temperature). Not when it only has not reported for
        ``outdoor_stale``: asking a sensor that does not poll writes its last value again, which
        would renew its report without a new reading."""
        source = self.config.outdoor_temperature
        if (
            source is None
            or not self._running
            or not self._started
            or self.hass.state is not CoreState.running
        ):
            return None
        state = self.hass.states.get(source)
        if state is None or _outdoor_celsius(source, state) is not None:
            return None
        return source

    def _step_outdoor(self, now: datetime) -> None:
        """Count the outdoor temperature into its day; judge each day that has ended (S1, S4).

        Nothing is counted or switched before Home Assistant has finished starting (S8): the
        time until then counts as without a value, as the time it was stopped does. A value is
        counted until its newest report plus ``outdoor_stale`` at the latest, even when no
        evaluation runs at that moment. Without a ``summer:`` block in a file that was read the
        summer mode's own ``off`` returns to ``auto``; while no file could be read at all (the
        applied copy missing or invalid at a start), nothing of the summer mode is changed.
        """
        self.outdoor, valid_until = self._read_outdoor(now)
        self._outdoor_retry.follow()
        if not self._started:
            return
        summer = self.config.summer
        if summer is None and self.loaded:
            self._apply_summer(self.summer.unconfigured(self.home_mode))
        if self.days is None:
            return
        items = self.days.observe(now, self.outdoor, valid_until)
        if not items:
            return
        if summer is None:
            self.summer.record(items)
            return
        before = self.summer.season
        self._apply_summer(self.summer.judge(items, self.home_mode, summer, now))
        self._ask_forecast(summer, before)

    def _ask_forecast(self, summer: SummerConfig, before: Season) -> None:
        """S10: after a judgement that found summer and left it, ask for the hourly forecast.

        A judgement runs once a day, when a day has ended, so the forecast is asked at most once
        a day. Only while ``forecast_days`` is at least 1, the source has a value (S1) and the
        days are calendar days, and only when this judgement changed nothing of the season, so
        that the home mode changes at most once a day (S5). Whether the source has an hourly
        forecast at all is ``_forecast_hours``'s to find out. The answer is judged when it comes
        (``_judge_forecast``).
        """
        source = self.config.outdoor_temperature
        days = self.days
        if (
            summer.forecast_days < 1
            or source is None
            or days is None
            or not days.clock.calendar
            or before is not Season.SUMMER
            or self.summer.season is not Season.SUMMER
            or self.outdoor is None
        ):
            return
        self.entry.async_create_task(
            self.hass,
            self._judge_forecast(source, days.day_start),
            f"{DOMAIN} forecast",
            eager_start=False,
        )

    async def _judge_forecast(self, source: str, day_start: datetime) -> None:
        """S10: the forecast's means of the running day and the next; cold enough, it ends
        summer. Nothing is done when the answer is empty, or when the configuration, the
        running day or the season changed while it was asked for."""
        hours = await self._forecast_hours(source)
        summer = self.config.summer
        days = self.days
        if (
            not hours
            or not self._running
            or summer is None
            or days is None
            or days.day_start != day_start
            or self.config.outdoor_temperature != source
        ):
            return
        forecast = forecast_means(
            hours, days.clock, day_start, summer.forecast_days, summer.min_coverage
        )
        _LOGGER.debug(
            "The forecast for the summer mode: %s",
            ", ".join(f"{day.label} {day.mean} ({day.hours:g} h)" for day in forecast),
        )
        outcome = self.summer.forecast(forecast, self.home_mode, summer, dt_util.utcnow())
        if self.summer.season is Season.SUMMER:
            return
        _LOGGER.info("The forecast ends summer: the season is %s", self.summer.season)
        self._apply_summer(outcome)
        self._evaluate()

    async def _forecast_hours(self, source: str) -> list[tuple[datetime, float]]:
        """The weather entity's hourly forecast as times and °C, through the action
        ``weather.get_forecasts``; empty when it has none (a sensor, or a weather entity without
        an hourly forecast) or the answer fails (S10).

        Met.no's entity answers from the forecast it fetched with its last request: nothing is
        sent for it (R1).
        """
        state = self.hass.states.get(source)
        if state is None:
            return []
        features = state.attributes.get("supported_features")
        convert = _TEMPERATURE_UNITS.get(state.attributes.get("temperature_unit"))
        if (
            not isinstance(features, int)
            or not features & WeatherEntityFeature.FORECAST_HOURLY
            or convert is None
        ):
            return []
        try:
            async with asyncio.timeout(FORECAST_TIMEOUT):
                response = await self.hass.services.async_call(
                    "weather",
                    "get_forecasts",
                    {ATTR_ENTITY_ID: source, "type": "hourly"},
                    blocking=True,
                    return_response=True,
                )
        except Exception as err:  # the measured days decide alone; nothing is told
            _LOGGER.debug("The forecast of %s is not available: %r", source, err)
            return []
        answer = response.get(source) if isinstance(response, Mapping) else None
        entries = answer.get("forecast") if isinstance(answer, Mapping) else None
        hours: list[tuple[datetime, float]] = []
        for entry in entries if isinstance(entries, list) else []:
            if not isinstance(entry, Mapping):
                continue
            at = entry.get("datetime")
            when = dt_util.parse_datetime(at) if isinstance(at, str) else None
            value = _float(entry.get("temperature"))
            if when is not None and when.tzinfo is not None and value is not None:
                hours.append((when, convert(value)))
        return hours

    def _apply_summer(self, outcome: Outcome) -> None:
        """Set the home mode the summer mode asks for, and send what it tells (S5, S9)."""
        if outcome.mode is not None:
            _LOGGER.info(
                "The summer mode sets the home mode to %s (season %s)",
                outcome.mode,
                self.summer.season,
            )
            self._change_home_mode(outcome.mode)
        for note in outcome.notifications:
            self._notify(note)

    def _notify(
        self,
        note: Notification,
        *,
        copy: bool = True,
        actions: Sequence[Mapping[str, str]] = (),
        tag: bool = False,
    ) -> None:
        """Through ``script.cave_notify``, or in the UI while that script does not exist (S9).

        ``copy`` false shows it in the UI only, also through the script, which then sends nothing
        to the phone (section 6). ``actions``, the buttons of the Home Assistant phone app
        (``action`` and ``title``; section 6), go to the script only when there are any; the
        script shows them only on that app, and the UI never. ``tag`` gives the script the
        notification id as its field ``tag``, which the phone app replaces and clears by.
        """
        notification_id = f"{DOMAIN}_{note.key}"
        data: dict[str, Any] = {
            "title": note.title,
            "message": note.message,
            "notification_id": notification_id,
        }

        async def send() -> None:
            try:
                if self.hass.services.has_service("script", NOTIFY_SCRIPT):
                    script_data = data if copy else {**data, "copy": False}
                    if actions:
                        script_data = {**script_data, "actions": [dict(a) for a in actions]}
                    if tag:
                        script_data = {**script_data, "tag": notification_id}
                    await self.hass.services.async_call(
                        "script", NOTIFY_SCRIPT, script_data, blocking=True
                    )
                    return
            except Exception as err:  # a notification never stops the heating
                _LOGGER.warning(
                    "script.%s failed (%s); notifying in the UI only", NOTIFY_SCRIPT, err
                )
            try:
                await self.hass.services.async_call("persistent_notification", "create", data)
            except Exception as err:  # logged; the heating goes on
                _LOGGER.warning("The notification %s could not be shown: %s", notification_id, err)

        self.entry.async_create_task(
            self.hass, send(), f"{DOMAIN} notify {note.key}", eager_start=False
        )

    def _dismiss(self, key: str) -> None:
        """Remove a notification of this integration from the UI; nothing is pushed."""
        self._call("persistent_notification", "dismiss", {"notification_id": f"{DOMAIN}_{key}"})

    def _clear(self, key: str) -> None:
        """Remove a notification sent with its tag from the UI and from the phone app, through
        ``script.cave_notify_clear`` (section 6); from the UI alone while that script does not
        exist or fails. The script sends the app ``clear_notification``, which shows nothing, and
        any other notify action nothing at all."""
        notification_id = f"{DOMAIN}_{key}"

        async def clear() -> None:
            try:
                if self.hass.services.has_service("script", CLEAR_SCRIPT):
                    await self.hass.services.async_call(
                        "script",
                        CLEAR_SCRIPT,
                        {"notification_id": notification_id, "tag": notification_id},
                        blocking=True,
                    )
                    return
            except Exception as err:  # a notification never stops the heating
                _LOGGER.warning(
                    "script.%s failed (%s); removing it from the UI only", CLEAR_SCRIPT, err
                )
            try:
                await self.hass.services.async_call(
                    "persistent_notification", "dismiss", {"notification_id": notification_id}
                )
            except Exception as err:  # logged; the heating goes on
                _LOGGER.warning(
                    "The notification %s could not be removed: %s", notification_id, err
                )

        self.entry.async_create_task(self.hass, clear(), f"{DOMAIN} clear {key}", eager_start=False)

    def season_attributes(self) -> dict[str, Any]:
        """The attributes of ``sensor.cave_season``."""
        summer = self.summer
        last = summer.days[-1] if summer.days else None
        if last is not None and self.days is not None:
            weather = "ok" if last.valid else "missing"
        else:
            weather = "ok" if self.outdoor is not None else "missing"
        return {
            "since": summer.since.isoformat() if summer.since else None,
            "streak": summer.streak,
            "held": summer.held,
            "weather": weather,
        }

    def outdoor_attributes(self) -> dict[str, Any]:
        """The attributes of ``sensor.cave_outdoor_temperature``."""
        return {
            "source": self.config.outdoor_temperature,
            "daily_means": [day.shown() for day in self.summer.days],
        }

    def _finish_settle(
        self, room: RoomRuntime, decision: Decision, now: datetime, away: bool
    ) -> None:
        """The hand changes have settled: the last one becomes the room's override.

        Nothing is adopted while the radiators are off, from a held thermostat, or from one
        that is back at what is wanted from it.
        """
        settle, room.settle = room.settle, None
        assert settle is not None  # noqa: S101
        driver = self.drivers.get(settle.entity_id)
        if decision.heating and driver is not None and not driver.held(now):
            report = driver.report if driver.available else None
            target = settle.target
            if report is not None and report.mode == report.heat_mode and report.target is not None:
                target = report.target
            if report is None or not driver.matches():
                target = room.limits.fit(target)
                room.state.set_override(
                    now,
                    room.config.override_max,
                    away=away,
                    target=target,
                    schedule=room.schedule.last,
                )
                # The hand change wins: the correction is zero while its override lasts (5.13).
                hand = room.state.hand
                if room.correction is not None and isinstance(hand, Override):
                    room.correction.give_way(hand.until)
                    room.correction_applied = 0.0
        for item in room.drivers:
            item.reconcile(now)

    def _sensor_value(self, room: RoomRuntime, now: datetime) -> float | None:
        """The room sensor's reading, if it is available and fresh (section 5.4)."""
        if not room.config.temperature_sensor:
            return None
        return self._fresh_reading(room.config.temperature_sensor, now)

    def _fresh_reading(self, sensor: str, now: datetime) -> float | None:
        """A sensor's reading, if it is available and its device was heard from within
        ``sensor_stale`` (section 5.4): the room sensor's, and the humidity sensor's that the
        mould guard reads (section 5.12, M2)."""
        state = self.hass.states.get(sensor)
        if state is None or state.state in UNAVAILABLE_STATES:
            return None
        value = _float(state.state)
        last = self._sensor_last_report(sensor)
        if (
            value is None
            or last is None
            or not sensor_fresh(last, now, self.config.timing.sensor_stale)
        ):
            return None
        return value

    def _sensor_last_report(self, sensor: str) -> datetime | None:
        """When the sensor's device last reported (concept section 5.4).

        Where the device has Zigbee2MQTT's ``last_seen`` sensor with a value, that value: the
        time Zigbee2MQTT last heard the device, which changes with every message even when all
        its readings repeat. It is not moved by Home Assistant writing every entity again after
        a restart of either, so a dead sensor is not taken for fresh then. It is capped at the
        time Home Assistant received it. Otherwise the newest report of any entity of the
        device: Home Assistant does not record a repeated identical value as a new report, so a
        steady temperature alone would look like silence.
        """
        # Looked up each time: a device paired after the file named its sensor gains entities
        # one by one. The subscriptions follow when the set changes, and a last_seen sensor that
        # was registered disabled is enabled then.
        entries = self._device_entries(sensor)
        siblings = {entry.entity_id for entry in entries}
        if siblings != self._sensor_devices.get(sensor, set()):
            self._sensor_devices[sensor] = siblings
            self._resubscribe = True
        for entry in self._last_seen_entries(sensor, entries):
            if (seen := self._last_seen(entry.entity_id)) is not None:
                return seen
        times = []
        for entity_id in {sensor, *siblings}:
            state = self.hass.states.get(entity_id)
            if state is not None and state.state not in UNAVAILABLE_STATES:
                times.append(state.last_reported)
        return max(times) if times else None

    def _last_seen(self, entity_id: str) -> datetime | None:
        """The time a ``last_seen`` sensor shows, at most the time it was received."""
        state = self.hass.states.get(entity_id)
        if state is None or state.state in UNAVAILABLE_STATES:
            return None
        seen = dt_util.parse_datetime(state.state)
        if seen is None or seen.tzinfo is None:
            return None
        return min(seen, state.last_reported)

    def _number_state(self, entity_id: str | None) -> float | None:
        if not entity_id:
            return None
        state = self.hass.states.get(entity_id)
        if state is None or state.state in UNAVAILABLE_STATES:
            return None
        return _float(state.state)

    # --- Sending -------------------------------------------------------------------------------

    def _send(self, driver: ThermostatDriver, command: Command) -> None:
        _LOGGER.debug("%s: %s %s", driver.entity_id, command.service, dict(command.data))
        self.entry.async_create_task(
            self.hass,
            self._async_send(driver, command),
            f"{DOMAIN} command {driver.entity_id}",
            eager_start=False,
        )

    async def _async_send(self, driver: ThermostatDriver, command: Command) -> None:
        try:
            await self.hass.services.async_call(
                "climate",
                command.service,
                {ATTR_ENTITY_ID: driver.entity_id, **command.data},
                blocking=True,
            )
        except Exception as err:  # any refusal makes the thermostat blocked
            if self.drivers.get(driver.entity_id) is not driver:
                return
            if driver.on_refused(dt_util.utcnow(), str(err) or type(err).__name__, command):
                _LOGGER.warning("%s refused %s: %s", driver.entity_id, command.service, err)
            else:
                _LOGGER.info(
                    "%s: %s failed after the thermostat had confirmed: %s",
                    driver.entity_id,
                    command.service,
                    err,
                )
            self._evaluate()

    def _call(
        self,
        domain: str,
        service: str,
        data: dict[str, Any],
        on_result: Callable[[str | None], None] | None = None,
    ) -> None:
        async def call() -> None:
            try:
                await self.hass.services.async_call(domain, service, data, blocking=True)
            except Exception as err:  # reported, never raised into the loop
                _LOGGER.warning("%s.%s %s failed: %s", domain, service, data, err)
                if on_result is not None:
                    on_result(str(err) or type(err).__name__)
            else:
                if on_result is not None:
                    on_result(None)

        self.entry.async_create_task(
            self.hass, call(), f"{DOMAIN} {domain}.{service}", eager_start=False
        )

    def _feed(self, room: RoomRuntime, reading: float | None, now: datetime) -> None:
        """Room temperature to the thermostats that take it (section 5.5)."""
        allowed = (
            self.home_mode is not HomeMode.OFF
            and room.state.mode is not RoomMode.OFF
            and reading is not None
        )
        for trv in room.config.trvs:
            if not trv.external_temperature:
                continue
            feed = room.feeds[trv.entity]
            driver = self.drivers[trv.entity]
            target = self.hass.states.get(trv.external_temperature)
            paused = driver.held(now) or not _writable(target)
            step = feed.step(now, reading, allowed=allowed, paused=paused)
            if step is None or target is None:
                continue
            if step.restarted:
                room.settings_due[trv.entity] = now + self.config.timing.confirm_timeout
            if step.value is None:
                continue
            attributes = target.attributes
            minimum = _float(attributes.get("min"))
            maximum = _float(attributes.get("max"))
            value = round_target(
                step.value,
                _float(attributes.get("step")) or _FEED_STEP,
                minimum if minimum is not None else step.value,
                maximum if maximum is not None else step.value,
            )
            feed.wrote(value, now)
            domain = trv.external_temperature.split(".", 1)[0]
            self._call(domain, "set_value", {ATTR_ENTITY_ID: target.entity_id, "value": value})

    def _write_all_settings(self, room: RoomRuntime, now: datetime) -> None:
        for trv in room.config.trvs:
            self._write_settings(room, trv, now)

    def _write_settings(self, room: RoomRuntime, trv: ThermostatConfig, now: datetime) -> None:
        """One of the three moments: write each device setting that differs, once (5.5).

        A setting whose entity is missing or unavailable now, or whose thermostat is held, is
        remembered and written once as soon as it can be.
        """
        driver = self.drivers.get(trv.entity)
        if driver is None:
            return
        for entity_id in trv.settings:
            room.pending_settings[entity_id] = trv.entity
        self._write_pending_settings(room, now)

    def _write_pending_settings(self, room: RoomRuntime, now: datetime) -> None:
        for entity_id, trv_entity in list(room.pending_settings.items()):
            driver = self.drivers.get(trv_entity)
            state = self.hass.states.get(entity_id)
            if driver is None or driver.held(now) or not _writable(state):
                continue
            assert state is not None  # noqa: S101  (checked by _writable)
            del room.pending_settings[entity_id]
            trv = room.thermostats.get(trv_entity)
            if trv is None or entity_id not in trv.settings:
                continue
            wanted = trv.settings[entity_id]
            if setting_matches(entity_id, wanted, state.state):
                room.refused_settings.pop(entity_id, None)
                continue
            domain, service, data = setting_call(entity_id, wanted)

            def result(error: str | None, entity_id: str = entity_id) -> None:
                if error is None:
                    room.refused_settings.pop(entity_id, None)
                else:
                    room.refused_settings[entity_id] = error
                self._evaluate()

            self._call(domain, service, {ATTR_ENTITY_ID: entity_id, **data}, result)

    # --- Timer, storage, issues, entities --------------------------------------------------------

    def _deadlines(self, now: datetime) -> list[datetime]:
        """Every part's next moments after ``now``. Each part is asked on its own: one that fails
        is asked again ``MOMENT_RETRY`` later, and the timer is armed for everything else
        (``_guarded``, issue #166)."""

        def upcoming(moments: Callable[[], Iterable[datetime | None]]) -> list[datetime]:
            return [moment for moment in moments() if moment is not None and moment > now]

        def retry() -> list[datetime]:
            return [now + MOMENT_RETRY]

        parts: list[tuple[str, Callable[[], Iterable[datetime | None]]]] = [
            ("the presence", partial(self._presence_deadlines, now)),
            ("the insights", partial(self._insights_deadlines, now)),
            ("the pre-heat", partial(self._preheat_deadlines, now)),
            ("the window-open reminder", partial(self._reminder_deadlines, now)),
            ("the window guess", partial(self._guess_deadlines, now)),
            ("the holiday mode", partial(self._holiday_deadlines, now)),
            ("the mould guard", partial(self._mould_deadlines, now)),
            ("the outdoor temperature", self._outdoor_deadlines),
        ]
        parts.extend(
            (f"room {room_id}", partial(self._room_deadlines, room, now))
            for room_id, room in self.rooms.items()
        )
        deadlines: list[datetime] = []
        for name, moments in parts:
            deadlines.extend(
                self._guarded(f"{name}: the next moment", partial(upcoming, moments), retry)
            )
        return deadlines

    def _presence_deadlines(self, now: datetime) -> list[datetime | None]:
        return [self.away.next_deadline(now), self.presence.next_deadline(now)]

    def _insights_deadlines(self, now: datetime) -> list[datetime]:
        if self.insights is None or self.config.insights is None or not self._started:
            return []
        moments = [self.insights.next_boundary()]
        if self._insights_checkpoint is not None:
            moments.append(self._insights_checkpoint + INSIGHTS_CHECKPOINT)
        due = self.insights.summary_due(now, self.config.insights.summary_time)
        if due is not None:
            moments.append(due)
        retry = self._insights_retry
        return moments if retry is None else [max(m, retry) for m in moments]

    def _preheat_deadlines(self, now: datetime) -> list[datetime | None]:
        if self.preheat is None or not self._started:
            return []
        moments = [self.preheat.next_deadline(now)]
        if self._preheat_checkpoint is not None:
            moments.append(self._preheat_checkpoint + PREHEAT_CHECKPOINT)
        return moments

    def _reminder_deadlines(self, now: datetime) -> list[datetime | None]:
        reminder = self.window_reminder if self._started else None
        return [] if reminder is None else [reminder.next_deadline(now)]

    def _guess_deadlines(self, now: datetime) -> list[datetime | None]:
        guess = self.window_guess if self._started else None
        return [] if guess is None else [guess.next_deadline(now)]

    def _outdoor_deadlines(self) -> list[datetime]:
        if self.days is None or not self._started:
            return []
        moments = [self.days.next_boundary()]
        if self.outdoor is not None and self.config.outdoor_temperature is not None:
            last = self._sensor_last_report(self.config.outdoor_temperature)
            if last is not None:
                moments.append(last + self.config.timing.outdoor_stale)
        return moments

    def _room_deadlines(self, room: RoomRuntime, now: datetime) -> list[datetime | None]:
        moments: list[datetime | None] = []
        if room.state.hand is not None:
            moments.append(room.state.hand.until)
        if room.settle is not None:
            moments.append(room.settle.due)
        if room.correction is not None:
            moments.append(room.correction.next_deadline())
        moments.append(room.windows.next_deadline(now))
        moments.extend(room.settings_due.values())
        moments.extend(driver.next_deadline(now) for driver in room.drivers)
        sensor = self._sensor_value(room, now)
        moments.extend(feed.next_deadline(now, sensor) for feed in room.feeds.values())
        if sensor is not None and room.config.temperature_sensor:
            last = self._sensor_last_report(room.config.temperature_sensor)
            if last is not None:
                moments.append(last + self.config.timing.sensor_stale)
        return moments

    def _mould_deadlines(self, now: datetime) -> list[datetime]:
        """When a notification of the guard falls due, a level held lapses, and a humidity
        sensor it reads turns stale (M2, M7, M9); for a watched room also its temperature sensor,
        which no room's deadlines cover."""
        guard = self.mould
        if guard is None or not self._started:
            return []
        deadlines: list[datetime] = []
        if (due := guard.next_deadline(now)) is not None:
            deadlines.append(due)
        stale = self.config.timing.sensor_stale
        for room_id in guard.rooms:
            sensors: tuple[str | None, ...] = ()
            if (room := self.rooms.get(room_id)) is not None:
                sensors = (room.config.humidity_sensor,)
            elif (watched := self.watched.get(room_id)) is not None:
                sensors = (watched.temperature_sensor, watched.humidity_sensor)
            for sensor in sensors:
                if sensor and self._fresh_reading(sensor, now) is not None:
                    last = self._sensor_last_report(sensor)
                    if last is not None:
                        deadlines.append(last + stale)
        return deadlines

    @callback
    def _schedule_timer(self, now: datetime) -> None:
        if not self._running:
            return
        deadlines = self._deadlines(now)
        next_at = min(deadlines) if deadlines else None
        if next_at == self._timer_at and self._unsub_timer is not None:
            return
        if self._unsub_timer is not None:
            self._unsub_timer()
            self._unsub_timer = None
        self._timer_at = next_at
        if next_at is not None:
            self._unsub_timer = async_track_point_in_utc_time(self.hass, self._on_timer, next_at)

    @callback
    def _on_timer(self, _now: datetime) -> None:
        self._unsub_timer = None
        self._timer_at = None
        self._evaluate()

    def _part(self, name: str, to_dict: Callable[[], Any], *where: str) -> Any:
        """A feature's part of the state file, as ``to_dict()`` gives it. When that fails, the
        part as written last in this run, else as the file held it at the start (at ``where``),
        so that the state file keeps it and the others are written as usual (``_guarded``, issue
        #166). Without either, ``_ABSENT``: the part is left out, never written as null, and the
        next start reads its first-start value, as for a file without it."""

        def last() -> Any:
            for source in (self._saved, self._loaded):
                value: Any = source
                for key in where:
                    value = value.get(key) if isinstance(value, Mapping) else None
                if value is not None:
                    return value
            return _ABSENT

        return self._guarded(f"{name}: its part of the state file", to_dict, last)

    def _serialize(self) -> dict[str, Any]:
        rooms = dict(self._stored_rooms)
        for room_id, room in self.rooms.items():
            entry: dict[str, Any] = {
                "mode": room.state.mode.value,
                "comfort_temperature": room.state.comfort,
                "eco_temperature": room.state.eco,
                "hand": hand_to_dict(room.state.hand),
                "window_paused": room.windows.paused,
            }
            if (correction := room.correction) is not None:
                entry[SENSOR_CORRECTION] = self._part(
                    f"room {room_id}: the sensor correction",
                    correction.to_dict,
                    "rooms",
                    room_id,
                    SENSOR_CORRECTION,
                )
            rooms[room_id] = entry
        since = self.away.nobody_home_since
        data: dict[str, Any] = {
            "home": {
                "mode": self.home_mode.value,
                "away_temperature": self.away_temperature,
                "nobody_home_since": since.isoformat() if since else None,
                "presence": self._part("the presence", self.presence.to_dict, "home", "presence"),
                **self.summer.owner_to_dict(),
            },
            "rooms": rooms,
            "summer": self._part("the summer mode", self.summer.to_dict, "summer"),
            THERMOSTAT_RANGES: self._part(
                "the thermostats' ranges",
                lambda: ranges_to_dict(self._ranges),
                THERMOSTAT_RANGES,
            ),
        }
        if (days := self.days) is not None:
            data["summer_day"] = self._part("the outdoor day", days.to_dict, "summer_day")
        elif self._stored_day is not None:
            data["summer_day"] = self._stored_day
        if self._insights_saved is not None:
            data["insights"] = self._insights_saved
        if self._preheat_saved is not None:
            data["preheat"] = self._preheat_saved
        if (reminder := self.window_reminder) is not None:
            data[WINDOW_REMINDER] = self._part(
                "the window-open reminder", reminder.to_dict, WINDOW_REMINDER
            )
        elif self._reminder_stored is not None:
            data[WINDOW_REMINDER] = self._reminder_stored
        if (holiday := self.holiday) is not None:
            data[HOLIDAY] = self._part("the holiday mode", holiday.to_dict, HOLIDAY)
        elif self._holiday_stored is not None:
            data[HOLIDAY] = self._holiday_stored
        if (mould := self.mould) is not None:
            data[MOULD] = self._part("the mould guard", mould.to_dict, MOULD)
        elif self._mould_stored is not None:
            data[MOULD] = self._mould_stored
        for part in (data, data["home"], *(rooms[room_id] for room_id in self.rooms)):
            for key in [key for key, value in part.items() if value is _ABSENT]:
                del part[key]
        return data

    def _save_if_changed(self) -> None:
        data = self._serialize()
        if data != self._saved:
            self._saved = data
            self._store.async_delay_save(lambda: data, STORAGE_SAVE_DELAY_SECONDS)

    def _sync_issues(self, now: datetime) -> None:
        wanted: dict[str, tuple[str, dict[str, str]]] = {}
        for room in self.rooms.values():
            for entity_id, field_name in room.missing.items():
                wanted[f"missing_{room.config.id}_{entity_id}"] = (
                    "missing_entity",
                    {"room": room.config.name, "entity": entity_id, "field": field_name},
                )
            for driver in room.drivers:
                if driver.status(now) is Status.UNRESPONSIVE:
                    wanted[f"unresponsive_{driver.entity_id}"] = (
                        "disagreeing" if driver.disagreeing else "unresponsive",
                        {
                            "room": room.config.name,
                            "entity": driver.entity_id,
                            "hours": str(self.config.timing.budget_exhausted_hours),
                        },
                    )
        # A contact of an entry of the window reminder's other_rooms that Home Assistant does not
        # have: the same notice as a room's entity (sections 5.4 and 5.10), since such a room has
        # no problem sensor and would otherwise never be reminded, silently.
        reminder = self.window_reminder if self._started else None
        for source in reminder.rooms.values() if reminder is not None else ():
            if source.heating:
                continue
            for entity_id in source.contacts:
                if self.hass.states.get(entity_id) is None:
                    wanted[f"missing_{source.id}_{entity_id}"] = (
                        "missing_entity",
                        {
                            "room": source.name,
                            "entity": entity_id,
                            "field": "windows (window_reminder.other_rooms)",
                        },
                    )
        calendar = self.config.holiday.calendar if self.config.holiday else None
        if self._started and calendar is not None and self.hass.states.get(calendar) is None:
            wanted[f"missing_calendar_{calendar}"] = ("missing_calendar", {"entity": calendar})
        for issue_id in self._issues - wanted.keys():
            ir.async_delete_issue(self.hass, DOMAIN, issue_id)
        for issue_id in wanted.keys() - self._issues:
            translation_key, placeholders = wanted[issue_id]
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                issue_id,
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key=translation_key,
                translation_placeholders=placeholders,
            )
        self._issues = set(wanted)

    @callback
    def async_add_listener(self, listener: CALLBACK_TYPE) -> CALLBACK_TYPE:
        """Call ``listener`` after every evaluation; returns the function that removes it."""
        self._listeners.append(listener)

        def remove() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)

        return remove

    # --- What the entities show ----------------------------------------------------------------

    def thermostat_statuses(self, room: RoomRuntime) -> dict[str, str]:
        """The problem sensor's ``thermostats`` attribute."""
        now = dt_util.utcnow()
        return {driver.entity_id: driver.status(now).value for driver in room.drivers}

    def problems(self, room: RoomRuntime) -> list[str]:
        """What needs attention in a room, in words (the problem sensor)."""
        now = dt_util.utcnow()
        messages: list[str] = []
        if room.error is not None:
            messages.append(f"the controller failed on this room: {room.error}")
        for driver in room.drivers:
            status = driver.status(now)
            if driver.availability is Availability.UNSEEN:
                continue
            if status in PROBLEM_STATUSES:
                if driver.disagreeing:
                    message = (
                        f"{driver.entity_id} kept differing from what is wanted for "
                        f"{self.config.timing.budget_exhausted_hours} hours; it is only tried "
                        "again from time to time"
                    )
                else:
                    message = _STATUS_MESSAGES[status].format(entity=driver.entity_id)
                if status is Status.BLOCKED and driver.error:
                    message += f" ({driver.error})"
                messages.append(message)
            if driver.budget_exhausted and not driver.held(now):
                messages.append(
                    f"{driver.entity_id} reached the limit of "
                    f"{self.config.timing.command_budget_per_hour} commands per hour; further "
                    "commands wait until the hour has passed"
                )
        thermostats = set(room.thermostats)
        for entity_id, field_name in sorted(room.missing.items()):
            if entity_id not in thermostats:
                messages.append(f"{entity_id} ({field_name}) does not exist")
        for entity_id in room.windows.silent_open(now):
            messages.append(
                f"window contact {entity_id} stopped reporting while open; the window pause "
                "has ended"
            )
        for entity_id, error in sorted(room.refused_settings.items()):
            messages.append(f"setting {entity_id} was refused: {error}")
        return messages

    def room_for_climate(self, entity_id: str) -> RoomRuntime | None:
        """The room whose thermostat entity ``climate.cave_<room>`` this is, if any."""
        entry = er.async_get(self.hass).async_get(entity_id)
        if entry is None or entry.platform != DOMAIN or entry.domain != "climate":
            return None
        return self.rooms.get(entry.unique_id.removesuffix("_climate"))

    # --- Actions from entities and services ------------------------------------------------------

    def _discard_settle(self, room: RoomRuntime) -> None:
        """Drop hand changes still settling, and bring the room's thermostats back in line."""
        if room.settle is None:
            return
        room.settle = None
        now = dt_util.utcnow()
        for driver in room.drivers:
            driver.reconcile(now)

    def refuse_if_off(self, room: RoomRuntime) -> None:
        """Hand actions are refused while the radiators are off by mode (section 5.3)."""
        if self.home_mode is HomeMode.OFF:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="refused_summer",
                translation_placeholders={"room": room.config.name},
            )
        if room.state.mode is RoomMode.OFF:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="refused_room_off",
                translation_placeholders={"room": room.config.name},
            )

    @callback
    def set_temperature(self, room: RoomRuntime, temperature: float) -> None:
        """A temperature set by hand in the UI: an override."""
        self.refuse_if_off(room)
        now = dt_util.utcnow()
        target = self.accepted(room.limits, temperature)
        room.state.set_override(
            now,
            room.config.override_max,
            away=self._room_away(room, now),
            target=target,
            schedule=room.schedule.last,
        )
        self._discard_settle(room)
        self._evaluate()

    @callback
    def set_preset(self, room: RoomRuntime, preset: Preset) -> None:
        """A preset chosen by hand: boost, an override, or ``none`` to resume the schedule."""
        self.refuse_if_off(room)
        now = dt_util.utcnow()
        if preset is Preset.NONE:
            room.state.resume()
        elif preset is Preset.BOOST:
            room.state.start_boost(now, room.config.boost_duration, room.config.boost_temperature)
        else:
            room.state.set_override(
                now,
                room.config.override_max,
                away=self._room_away(room, now),
                preset=preset,
                schedule=room.schedule.last,
            )
        self._discard_settle(room)
        self._evaluate()

    @callback
    def boost(
        self, room: RoomRuntime, duration: timedelta | None, temperature: float | None
    ) -> None:
        """``cave_heating.boost``; a temperature outside what the room's thermostats accept is
        refused, and one within is rounded to their step (5.2)."""
        self.refuse_if_off(room)
        if temperature is not None:
            temperature = self.accepted(room.limits, temperature)
        room.state.start_boost(
            dt_util.utcnow(),
            duration or room.config.boost_duration,
            temperature if temperature is not None else room.config.boost_temperature,
        )
        self._discard_settle(room)
        self._evaluate()

    @callback
    def resume_schedule(self, room: RoomRuntime) -> None:
        """The button or ``cave_heating.resume_schedule``: end a boost or override."""
        room.state.resume()
        self._discard_settle(room)
        self._evaluate()

    @callback
    def set_room_mode(self, room: RoomRuntime, mode: RoomMode) -> None:
        """Switch a room on (``heat``) or off; off discards hand changes still settling."""
        room.state.set_mode(mode)
        if mode is RoomMode.OFF:
            self._discard_settle(room)
        self._evaluate()

    @callback
    def set_schedule_temperature(self, room: RoomRuntime, preset: Preset, value: float) -> None:
        """The comfort or eco number entity."""
        value = self.accepted(room.limits, value)
        if preset is Preset.COMFORT:
            room.state.comfort = value
        else:
            room.state.eco = value
        self._evaluate()

    @callback
    def set_home_mode(self, mode: HomeMode) -> None:
        """``select.cave_home_mode`` changed by hand.

        Away and off end every boost and override, and discard hand changes still settling;
        away not in a room with ``follows_away: false``. A change by hand holds against the
        summer mode until the season changes (S6).
        """
        self.summer.on_hand(mode)
        self._change_home_mode(mode)
        self._evaluate()

    def _change_home_mode(self, mode: HomeMode) -> None:
        """A change of the home mode, by hand or by the summer mode, which has the same effects
        (section 5.3; S5)."""
        if mode is not self.home_mode:
            for room in self.rooms.values():
                if mode is HomeMode.AWAY and not room.config.follows_away:
                    continue  # away does not reach the room, nor end what was set in it (5.3)
                room.state.on_home_mode_by_hand(mode)
                if mode in (HomeMode.AWAY, HomeMode.OFF):
                    self._discard_settle(room)
        self.home_mode = mode

    @callback
    def set_away_temperature(self, value: float) -> None:
        """``number.cave_away_temperature``."""
        self.away_temperature = self.accepted(self.home_limits, value)
        self._evaluate()

    def driver_for_service(self, entity_id: str) -> ThermostatDriver:
        """The driver of a configured thermostat, for hold and release."""
        driver = self.drivers.get(entity_id)
        if driver is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="unknown_thermostat",
                translation_placeholders={"entity": entity_id},
            )
        return driver

    @callback
    def hold(self, entity_id: str, duration: timedelta) -> None:
        """``cave_heating.hold``: also discards a dial change of that thermostat still settling."""
        self.driver_for_service(entity_id).hold(dt_util.utcnow(), duration)
        for room in self.rooms.values():
            if room.settle is not None and room.settle.entity_id == entity_id:
                self._discard_settle(room)
        self._evaluate()

    @callback
    def release(self, entity_id: str) -> None:
        """``cave_heating.release``."""
        self.driver_for_service(entity_id).release(dt_util.utcnow())
        self._evaluate()

    def diagnostics(self) -> dict[str, Any]:
        """The controller's state, for the diagnostics download."""
        now = dt_util.utcnow()
        stored = self._serialize()
        timing = self.config.timing
        return {
            "loaded": self.loaded,
            "started": self._started,
            "version": self.config.version,
            # The stored parts that could not be read since Home Assistant started, and what fails
            # now on the shared paths, each with the kind of error only (issue #166).
            "stored_state_unreadable": unreadable(self.hass, DOMAIN),
            "failing": dict(self._failing),
            "home": stored["home"],
            "occupied": self.away.occupied(now),
            "outdoor_temperature": self.outdoor,
            "summer": stored["summer"],
            "summer_day": stored.get("summer_day"),
            "preheat": None if self.preheat is None else self.preheat.to_dict(),
            "window_reminder": stored.get(WINDOW_REMINDER),
            "holiday": stored.get(HOLIDAY),
            "mould": stored.get(MOULD),
            "limits": {
                "home": self.home_limits.to_dict(),
                "mould": self.mould_limits.to_dict(),
                "thermostats": stored[THERMOSTAT_RANGES],
                # The thermostats never seen that a home-wide fit waits for (issue #133).
                "home_fit_waits_for": list(self.fit_waits_for["home"]),
                "mould_fit_waits_for": list(self.fit_waits_for["mould"]),
            },
            "timing": {item.name: str(getattr(timing, item.name)) for item in fields(timing)},
            "rooms": {
                room_id: {
                    "decision": None
                    if room.decision is None
                    else {
                        "target": room.decision.target,
                        "preset": room.decision.preset.value,
                        "reason": room.decision.reason.value,
                        "heating": room.decision.heating,
                    },
                    "state": stored["rooms"][room_id],
                    "limits": room.limits.to_dict(),
                    # The thermostats' ranges have nothing in common (work package 48).
                    "limits_conflict": room.limits_conflict,
                    "temperature": room.temperature,
                    "temperature_from_sensor": room.sensor_fresh,
                    "sensor_correction": None
                    if room.correction is None
                    else {
                        **room.correction.diagnostics(),
                        "applied": room.correction_applied,
                        "failed": room.correction_failed,
                    },
                    "settling": room.settle is not None,
                    "missing": dict(room.missing),
                    "pending_settings": dict(room.pending_settings),
                    "problems": self.problems(room),
                    "thermostats": {
                        driver.entity_id: driver.diagnostics(now) for driver in room.drivers
                    },
                    "feeds": {
                        entity_id: {
                            "active": feed.active,
                            "last_value": feed.last_value,
                            "last_at": feed.last_at.isoformat() if feed.last_at else None,
                        }
                        for entity_id, feed in room.feeds.items()
                    },
                }
                for room_id, room in self.rooms.items()
            },
        }


type CaveHeatingConfigEntry = ConfigEntry[HeatingRuntime]

# The units an outdoor temperature may come in, and how each becomes °C.
_TEMPERATURE_UNITS: Final[dict[object, Callable[[float], float]]] = {
    "°C": lambda value: value,
    "°F": lambda value: (value - 32) * 5 / 9,
}


def _outdoor_celsius(source: str, state: State | None) -> float | None:
    """The outdoor temperature's source's temperature in °C, however old: a weather entity's
    attribute ``temperature``, a sensor's state; ``None`` while it is missing, unavailable, not
    a number or has no unit of temperature."""
    if state is None or state.state in UNAVAILABLE_STATES:
        return None
    if source.startswith("weather."):
        value = _float(state.attributes.get("temperature"))
        unit = state.attributes.get("temperature_unit")
    else:
        value = _float(state.state)
        unit = state.attributes.get("unit_of_measurement")
    if value is None or unit not in _TEMPERATURE_UNITS:
        return None
    return round(_TEMPERATURE_UNITS[unit](value), 2)


_STATUS_MESSAGES: Final = {
    Status.UNRESPONSIVE: "{entity} does not confirm commands",
    Status.BLOCKED: "{entity} refuses commands",
    Status.UNAVAILABLE: "{entity} is unavailable",
    Status.MISSING: "{entity} does not exist",
}
