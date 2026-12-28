"""The controller: reads Home Assistant, applies the heating logic, and drives the thermostats.

``logic.py`` decides what each room wants (concept sections 5.3 and 5.4) and ``driver.py`` holds
the state of each thermostat (section 5.5). This module and the features it lists
(``features.py``) are the only places that talk to Home Assistant. This module listens to the
configured entities, keeps one timer for the earliest deadline of anything, sends the commands the
drivers hand back, writes the temperature feed and the device settings, keeps the room and home
state across restarts, and raises repair notices.

Everything runs in the event loop; reading the applied file happens in the executor. One room's
failure is contained: it is logged and reported on that room's problem sensor, and the other
rooms go on.
"""

from __future__ import annotations

import logging
import math
import re
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, fields, replace
from datetime import datetime, timedelta
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final

import requests
from aiohttp import ClientConnectionError
from homeassistant.components.climate import DATA_COMPONENT as CLIMATE_COMPONENT
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_ENTITY_ID, EVENT_HOMEASSISTANT_STOP, Platform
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

from .airing import Airing
from .book import Book
from .builtin_features import CALENDAR_TIMEOUT as CALENDAR_TIMEOUT
from .builtin_features import (
    AiringFeature,
    BookFeature,
    DryAirFeature,
    GuessFeature,
    GuestFeature,
    HolidayFeature,
    InsightsFeature,
    LeavingFeature,
    MouldFeature,
    NewDeviceFeature,
    OnOurWayFeature,
    RadiatorFeature,
    ReminderFeature,
    SummerHintsFeature,
    offers_on_our_way,
)
from .clock_step import ClockStep
from .const import (
    AIRING_DAMP,
    AIRING_REMINDER,
    APPLIED_FILE_PARTS,
    DOMAIN,
    DRY_AIR,
    HOME_DEVICE_ID,
    INSIGHTS,
    ISSUE_CALENDAR_UNREAD,
    ISSUE_FEATURE_FAILING,
    LEAVING_NOTE,
    MOULD,
    ON_OUR_WAY,
    RADIATOR_CHECK,
    ROOM_DEVICE_PREFIX,
    SLOW_PLATFORMS,
    STORAGE_KEY,
    STORAGE_SAVE_DELAY_SECONDS,
    WATCHED_DEVICE_PREFIX,
)
from .const import HOLIDAY as HOLIDAY
from .const import SENSOR_CORRECTION as SENSOR_CORRECTION
from .const import SUMMER_HINTS as SUMMER_HINTS
from .const import WINDOW_REMINDER as WINDOW_REMINDER
from .correction import Correction, CorrectionState
from .days_off import AHEAD, DAY_OFF_TODAY, DAY_OFF_TOMORROW, DaysOff
from .days_off import KEY as DAYS_OFF
from .days_off_feature import DaysOffFeature
from .driver import (
    DEFAULT_STEP,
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
from .dry_air import KEY as DRY_KEY
from .dry_air import DryAir
from .failing import (
    AFTER_FAILURE,
    AFTER_SUCCESS,
    HEARS,
    LISTENS,
    RANGES,
    SENSORS,
    SET_UP,
    WANTED,
    Failing,
    told,
)
from .features import DeclaredEntity, DialTurn, Feature, OptionalFeature
from .guest_devices import KEY as QUESTION_KEY
from .guest_mode import KEY as GUEST_KEY
from .guest_mode import GuestMode
from .hiding import Hider
from .holiday import EARLIEST, Holiday, Phase, Refused
from .holiday import KEY as HOLIDAY_KEY
from .home_features import OutdoorFeature, PresenceFeature, SummerFeature
from .insights import (
    HEAT_CALL,
    MEASURES,
    WINDOW_OPEN,
    Insights,
    key_of,
)
from .language import SETTING, Stamp, current, written
from .leaving import KEY as LEAVING_KEY
from .leaving import Leaving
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
    Contact,
    Decision,
    HolidayTarget,
    HomeMode,
    Override,
    PresenceReadings,
    Preset,
    RoomMode,
    RoomState,
    ScheduleTracker,
    WindowPause,
    contact_of,
    decide,
    hand_from_dict,
    hand_to_dict,
    is_away,
    restored,
    room_temperature,
    schedule_on,
    sensor_fresh,
)
from .mould import MouldGuard, assess
from .on_our_way import OnOurWay
from .open_windows import report
from .open_windows import sources as window_sources
from .preheat import Preheat
from .radiator_check import NOHEAT_KEY
from .radiator_check import View as RadiatorView
from .room_features import PREHEAT_CHECKPOINT as PREHEAT_CHECKPOINT
from .room_features import CorrectionFeature, PreheatFeature, correction_hold
from .schema import (
    ConfigError,
    HeatingConfig,
    RoomConfig,
    ThermostatConfig,
    WatchedRoomConfig,
    load_file,
)
from .stored import read_part, unreadable
from .summer import (
    DayMeans,
    Notification,
    SummerMode,
)
from .summer_hints import SummerHints
from .texts import say, text
from .values import number as _float
from .window_guess import WindowGuess
from .window_reminder import ROOM_KEY_PREFIX, Message, WindowReminder

if TYPE_CHECKING:
    from .entity import RoomDisplay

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
# Concept section 5.11: the holiday's entities, which exist while ``holiday`` is configured, each
# as its domain and its key (the entity's unique ID after home_).
HOLIDAY_ENTITIES: Final = (
    ("switch", "holiday"),
    ("datetime", "holiday_start"),
    ("datetime", "holiday_end"),
    ("number", "holiday_temperature"),
    ("switch", "holiday_warmup"),
    ("number", "holiday_warmup_lead"),
    ("button", "end_holiday"),
    ("sensor", "holiday"),
)
# Entities of the home that an earlier release had and this one does not: removed from the
# registry at the start. Work package 107: the warm-up takes each room to its own comfort.
RETIRED_ENTITIES: Final = (("number", "holiday_warmup_temperature"),)
# Concept section 5.12: the mould guard's state in the state file, its room sensor
# ``sensor.cave_<room>_mould_risk``, and the home's ``switch.cave_mould_protection`` and
# ``number.cave_mould_protection_temperature``, while ``mould`` is configured.
MOULD_RISK: Final = "mould_risk"
MOULD_PROTECTION: Final = "mould_protection"
MOULD_PROTECTION_TEMPERATURE: Final = "mould_protection_temperature"
# Concept section 5.2: the home's ``sensor.cave_watched_rooms``, while ``watched_rooms``
# lists a room without a thermostat (work package 51).
WATCHED_ROOMS: Final = "watched_rooms"
# Concept section 5.2: ``sensor.cave_open_windows``, while a room can tell of its windows.
OPEN_WINDOWS: Final = "open_windows"
# The home's entities that belong to no feature, declared as a feature declares its own.
HOME_ENTITIES: Final = (
    DeclaredEntity(
        platform=Platform.SENSOR,
        key=WATCHED_ROOMS,
        wanted=lambda config: bool(config.watched_rooms),
    ),
    DeclaredEntity(
        platform=Platform.SENSOR,
        key=OPEN_WINDOWS,
        wanted=lambda config: bool(window_sources(config)),
    ),
)
# The platform of each of the home's entities that exist only while heating.yaml configures them
# and that no feature declares yet (work package 118).
HOME_EXTRA_DOMAINS: Final = {
    OUTDOOR_TEMPERATURE: "sensor",
    SEASON: "sensor",
    PREHEAT: "switch",
    WINDOW_REMINDER: "switch",
    AIRING_REMINDER: "switch",
    SUMMER_HINTS: "switch",
    DRY_AIR: "switch",
    LEAVING_NOTE: "switch",
    ON_OUR_WAY: "switch",
    DAY_OFF_TODAY: "switch",
    DAY_OFF_TOMORROW: "switch",
    MOULD_PROTECTION: "switch",
    MOULD_PROTECTION_TEMPERATURE: "number",
}
# Work package 48: the state file's record of the range each thermostat reported last.
THERMOSTAT_RANGES: Final = "thermostat_ranges"
# Concept section 5.13: the second attribute of a room's sensor correction.
SENSOR_CORRECTION_STATE: Final = "sensor_correction_state"
# Where the summer mode's notifications go (concept sections 5.7, S9, and 6).
NOTIFY_SCRIPT: Final = "cave_notify"
# What removes a notification from the UI and, by its tag, from the phone app (section 6).
CLEAR_SCRIPT: Final = "cave_notify_clear"
# What the Home Assistant phone app fires when a button of a notification is pressed (section
# 5.10, W12).
PHONE_ACTION_EVENT: Final = "mobile_app_notification_action"
# How long the weather entity may take to answer for its forecast (concept section 5.7, S10).
FORECAST_TIMEOUT: Final = 10.0
# A part of the state file that is left out: its ``to_dict`` failed and nothing of it was
# written or read before (``_part``).
_ABSENT: Final = object()


def _logged(key: str) -> str:
    """A notification as a warning names it. The ids of the note of work package 90, of the
    holiday and of guest mode say something of who is at home, so they are not
    written."""
    hidden = (LEAVING_KEY, HOLIDAY_KEY, GUEST_KEY, QUESTION_KEY)
    return "of this integration" if key in hidden else f"{DOMAIN}_{key}"


def _refused(key: str) -> ServiceValidationError:
    """A refusal on the dashboard, in the words of ``key``."""
    return ServiceValidationError(translation_domain=DOMAIN, translation_key=key)


def _none() -> None:
    """The first-start value of a hook that returns nothing."""


# What a command's call raises when there was no connection or no answer in time (section 5.5). An
# answer that is an error, such as an HTTP status, is not among them: that is a refusal.
_NO_ANSWER: Final = (
    TimeoutError,
    ConnectionError,
    ClientConnectionError,
    requests.exceptions.ConnectionError,
    requests.exceptions.Timeout,
    requests.exceptions.ChunkedEncodingError,  # the connection went in the middle of the answer
)


def _no_answer(err: Exception) -> bool:
    """Whether a command failed on the way: raised as such, or by an integration ``from`` it."""
    return isinstance(err, _NO_ANSWER) or isinstance(err.__cause__, _NO_ANSWER)


# After a part failed to say when it is due next, it is asked again this much later; the timer is
# armed for everything else all the same (issue #166).
MOMENT_RETRY: Final = timedelta(minutes=5)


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
    # How much of what it showed before the first change, or since a command arrived meanwhile,
    # was the sensor correction (5.13).
    carried: float = 0.0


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
    correction_failed: bool = False  # the last update failed

    @property
    def thermostats(self) -> Mapping[str, ThermostatConfig]:
        """The room's thermostats by entity ID."""
        return {trv.entity: trv for trv in self.config.trvs}

    @property
    def available(self) -> bool:
        """The room entity is unavailable when none of its thermostats is (section 5.4)."""
        return any(driver.available for driver in self.drivers)


class HeatingRuntime:
    """One per config entry: the whole heating of the home."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry[Any],
        store: Store[dict[str, Any]],
        stored: Mapping[str, Any] | None,
        hider: Hider,
        book: object = None,
    ) -> None:
        """Start without rooms, with the state kept from the last run; ``book`` is what the
        store of the book of days held."""
        self.hass = hass
        self.entry = entry
        self._store = store
        # Hides the rooms' thermostats in Home Assistant's own dashboards (``hiding.py``).
        self._hider = hider
        # What failed at its last try: logged once until it works again, shown in the diagnostics
        # (``_guarded``, issue #166), and told once it lasts (work package 113).
        self._failing = Failing()
        self._failing_told: str | None = None  # what the notice names, while it stands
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
        # What a clock set back left of a sensor's last report: when it was as Home Assistant has
        # it, and when by the clock as it is now (``_restamp``).
        self._reports: dict[str, tuple[datetime, datetime]] = {}
        self._resubscribe = False
        self._sensor_report_due = False
        self._listeners: list[tuple[str, CALLBACK_TYPE]] = []
        # Rule V1 (work package 78): each room's snapshot that its entities show, ``entity.py``'s.
        self.displays: dict[str, RoomDisplay] = {}
        self._room_adders: list[Callable[[list[RoomRuntime]], None]] = []
        self._unsub_events: list[CALLBACK_TYPE] = []
        self._unsub_started: CALLBACK_TYPE | None = None
        self._unsub_stop: CALLBACK_TYPE | None = None
        self._unsub_phone: CALLBACK_TYPE | None = None
        self._unsub_language: CALLBACK_TYPE | None = None
        self._unsub_timer: CALLBACK_TYPE | None = None
        self._timer_at: datetime | None = None
        # The notices shown, each with the text and the names it was created with.
        self._issues: dict[str, tuple[str, dict[str, str]]] = {}
        self._evaluating = False
        self._again = False
        self._started = False
        self._running = False
        self._saved: dict[str, Any] | None = None
        self._home_adders: list[Callable[[set[str]], None]] = []
        self.home_extras: set[str] = set()
        # Work package 118: what adds the declared entities of a platform, and the ones added.
        self._declared_adders: dict[Platform, DeclaredAdder] = {}
        self.declared_added: set[tuple[Platform, str]] = set()
        # Concept section 5.10, W8: the window notifications sent with their tag since this
        # controller began, whose removal clears the phone app's copy too.
        self._tagged: set[str] = set()
        self._insight_adders: list[Callable[[set[tuple[str, str]]], None]] = []
        self.insight_entities: set[tuple[str, str]] = set()
        self._preheat_adders: list[Callable[[set[str]], None]] = []
        self.preheat_sensors: set[str] = set()  # the rooms whose pre-heat sensor was added
        self._radiator_adders: list[Callable[[set[str]], None]] = []
        self.radiator_rooms: set[str] = set()  # the rooms whose radiator entities were added
        # Work package 57: the features that implement the interface of ``features.py``. A
        # feature is added by its class and its line in the list below; each hook is called
        # through ``hook``. Made here are those that another part asks by name, and those that
        # take something else than their part of the state file.
        self._presence = PresenceFeature(self, home)
        self._summer = SummerFeature(self, stored.get("summer"), home)
        self._outdoor = OutdoorFeature(self, stored.get("summer_day"))
        self._preheat = PreheatFeature(self, stored.get(PREHEAT))
        self._insights = InsightsFeature(self, stored.get(INSIGHTS))
        self._leaving = LeavingFeature(self, stored.get(LEAVING_NOTE))
        self._reminder = ReminderFeature(self, stored.get(WINDOW_REMINDER))
        self._guess = GuessFeature(self)
        self._holiday = HolidayFeature(self, stored.get(HOLIDAY))
        self._on_our_way = OnOurWayFeature(self, stored.get(ON_OUR_WAY))
        self._guest_mode = GuestFeature(self, stored.get(GUEST_KEY))
        self._new_devices = NewDeviceFeature(self, stored.get(NewDeviceFeature.key))
        self._days_off = DaysOffFeature(self, stored.get(DAYS_OFF))
        self._mould = MouldFeature(self, stored.get(MOULD))
        self._airing = AiringFeature(self, stored.get(AIRING_REMINDER))
        self._hints = SummerHintsFeature(self, stored.get(SUMMER_HINTS))
        self._dry_air = DryAirFeature(self, stored.get(DRY_AIR))
        self._book = BookFeature(self, self._insights, book)
        self._radiator = RadiatorFeature(self, self._book, stored.get(RADIATOR_CHECK))
        self._correction = CorrectionFeature(self)
        self._failed_steps: set[Feature[Any]] = set()
        # Their order is the order of every hook. A feature that needs another one's word first
        # says so (``Feature.after``), and a test holds the list to it. A class is made with its
        # part of the state file.
        listed: tuple[Feature[Any] | type[Feature[Any]], ...] = (
            self._outdoor,
            self._summer,
            self._guest_mode,
            self._presence,
            self._on_our_way,
            self._days_off,
            self._radiator,
            self._preheat,
            self._insights,
            self._leaving,
            self._reminder,
            self._guess,
            self._holiday,
            self._mould,
            self._new_devices,
            self._hints,
            self._airing,
            self._dry_air,
            self._book,
            self._correction,
        )
        self._features: list[Feature[Any]] = [
            item
            if isinstance(item, Feature)
            else item(self, None if item.key is None else stored.get(item.key))
            for item in listed
        ]
        self._mould_adders: list[Callable[[set[str]], None]] = []
        self.mould_sensors: set[str] = set()  # the rooms whose mould risk sensor was added
        self._damp_adders: list[Callable[[set[str]], None]] = []
        self.damp_sensors: set[str] = set()  # the rooms whose airing sensor was added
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

    def stored_room(self, room_id: str) -> Mapping[str, Any] | None:
        """The room's entry of the state file as read at the start."""
        stored = self._stored_rooms.get(room_id)
        return stored if isinstance(stored, Mapping) else None

    @property
    def started(self) -> bool:
        """Whether Home Assistant has finished starting."""
        return self._started

    @property
    def running(self) -> bool:
        """Whether the controller listens and drives (between ``async_start`` and the stop)."""
        return self._running

    def evaluate(self) -> None:
        """Bring everything up to date now (a feature that has read something asks for it)."""
        self._evaluate()

    @property
    def away(self) -> AwayTracker:
        """Since when nobody is home (concept section 5.5)."""
        return self._presence.away

    @property
    def presence(self) -> PresenceReadings:
        """The presence entities' readings."""
        return self._presence.readings

    @property
    def summer_feature(self) -> SummerFeature:
        """The summer mode's feature, which the outdoor temperature's days are given to."""
        return self._summer

    @property
    def summer(self) -> SummerMode:
        """The summer mode (concept section 5.7)."""
        return self._summer.mode

    @property
    def outdoor(self) -> float | None:
        """``sensor.cave_outdoor_temperature``, as the last evaluation read it."""
        return self._outdoor.value

    @property
    def days(self) -> DayMeans | None:
        """The outdoor temperature's days, while the file names its source."""
        return self._outdoor.days

    @property
    def forecast_timeout(self) -> float:
        """How long the weather entity may take to answer (``FORECAST_TIMEOUT``)."""
        return FORECAST_TIMEOUT

    @property
    def preheat(self) -> Preheat | None:
        """The learning pre-heat while the applied file asks for it (concept section 5.9)."""
        return self._preheat.instance

    @property
    def book(self) -> Book | None:
        """The book of days (work package 84)."""
        return self._book.instance

    @property
    def insights(self) -> Insights | None:
        """The insights while the applied file asks for them (concept section 5.8)."""
        return self._insights.instance

    @property
    def _insights_checkpoint(self) -> datetime | None:
        return self._insights.checkpoint

    @_insights_checkpoint.setter
    def _insights_checkpoint(self, value: datetime | None) -> None:
        self._insights.checkpoint = value

    @property
    def leaving(self) -> Leaving | None:
        """The note of what is open or on while the applied file asks for it (section 5.18)."""
        return self._leaving.instance

    @property
    def window_reminder(self) -> WindowReminder | None:
        """The window-open reminder while the applied file asks for it (section 5.10)."""
        return self._reminder.instance

    @property
    def window_guess(self) -> WindowGuess | None:
        """The guess from the room sensor while there is a room to guess for (section 5.10)."""
        return self._guess.instance

    @property
    def holiday(self) -> Holiday | None:
        """Holiday mode while the applied file asks for it (concept section 5.11)."""
        return self._holiday.instance

    @property
    def on_our_way(self) -> OnOurWay | None:
        """The press of somebody coming home, while the home offers it (section 5.21)."""
        return self._on_our_way.instance

    @property
    def guest(self) -> GuestMode | None:
        """Guest mode while the applied file asks for it (concept section 5.19)."""
        return self._guest_mode.instance

    @property
    def guest_on(self) -> bool:
        """Whether guest mode is on, by the helper's last reading (G4)."""
        return self.guest is not None and self.guest.on

    @property
    def days_off(self) -> DaysOff | None:
        """Public holidays and days off while the applied file asks for them (section 5.20)."""
        return self._days_off.instance

    def presence_home(self, now: datetime) -> bool:
        """Whether the entities of ``presence`` count as somebody at home, guest mode aside."""
        return self._presence.residents(now)

    @property
    def mould(self) -> MouldGuard | None:
        """The mould guard while the applied file asks for it (concept section 5.12)."""
        return self._mould.instance

    @property
    def airing(self) -> Airing | None:
        """The airing reminder while the applied file asks for it (concept section 5.14)."""
        return self._airing.instance

    @property
    def summer_hints(self) -> SummerHints | None:
        """The summer hints while the applied file asks for them (concept section 5.15)."""
        return self._hints.instance

    @property
    def dry_air(self) -> DryAir | None:
        """The "Dry air" hint while the applied file asks for it (concept section 5.17)."""
        return self._dry_air.instance

    def yesterdays_outdoor_mean(self, now: datetime) -> float | None:
        """Yesterday's mean outdoor temperature, None while it is not known or not valid."""
        days = self.days
        if days is None or not self.summer.days:
            return None
        last = self.summer.days[-1]
        yesterday = days.clock.start_of(days.clock.start_of(now) - timedelta(seconds=1))
        return last.mean if last.start == yesterday else None

    def airing_brings_damp(self, room_id: str) -> str | None:
        """E16 of concept section 5.15: whether "Mould risk" says not to air the room now; a
        failure leaves the guard's message as it was."""
        call = partial(self._hints.airing_brings_damp, room_id, dt_util.utcnow())
        return self.hook(self._hints, f"the damp air of room {room_id}", call, _none)

    # --- Stored state and the parts' errors (issue #166) ---------------------------------------

    def _read[T](self, part: str, read: Callable[[], T], first: Callable[[], T]) -> T:
        """A part of the state file as ``read()`` reads it; when it cannot be read, its
        first-start value ``first()``, logged and reported (``stored.py``)."""
        return read_part(self.hass, DOMAIN, STORAGE_KEY, part, read, first)

    def restored_part[T](self, part: str, new: Callable[[], T], fill: Callable[[T], object]) -> T:
        """A feature as at the first start, ``new()``, filled by ``fill`` from its part of the
        state file; when that fails, a fresh ``new()``, logged and reported (``stored.py``)."""

        def read() -> T:
            value = new()
            fill(value)
            return value

        return self._read(part, read, new)

    def _guarded[T](
        self,
        name: str,
        call: Callable[[], T],
        fallback: Callable[[], T],
        failure: str = Feature.failure,
    ) -> T:
        """``call()`` of one part of the controller's shared paths (the next timer, the state
        file); when it fails, ``fallback()``, so that one part's error leaves the others as they
        are. Logged once until it works again, shown in the diagnostics, and told by a repair
        notice once it has failed for ``FAILING_TOLD`` (``failing.py``)."""
        try:
            result = call()
        except Exception as err:  # one part must not stop the timer or the state file
            if self._failing.failed(name, err, dt_util.utcnow()):
                _LOGGER.exception(failure, name)
            return fallback()
        self._failing.works(name)
        return result

    def hook[T](
        self, feature: Feature[Any], hook: str, call: Callable[[], T], fallback: Callable[[], T]
    ) -> T:
        """The one place a feature's hook is called from (work package 57): ``call()``, or when
        it fails ``fallback()``, so that one feature's error stops neither the timer, the state
        file, the other features nor the start. Logged once until the hook works again, and shown
        in the diagnostics under ``failing`` as ``<feature>: <hook>``."""
        return self._guarded(f"{feature.name}: {hook}", call, fallback, feature.failure)

    def _configure_features(self, config: HeatingConfig, now: datetime) -> None:
        for feature in self._features:
            self.hook(feature, SET_UP, partial(feature.configure, config, now), _none)

    def _start_features(self, now: datetime) -> None:
        """Home Assistant has finished starting."""
        for feature in self._features:
            self.hook(feature, "its start", partial(feature.started, now), _none)

    def _stop_features(self, now: datetime) -> None:
        """The controller or Home Assistant stops."""
        for feature in self._features:
            self.hook(feature, "its stop", partial(feature.stopping, now), _none)

    def _read_home(self, now: datetime) -> None:
        """The features read what the home's mode and away are worked out from."""
        for feature in self._features:
            self.hook(feature, "its readings", partial(feature.read_home, now), _none)

    def room_hook[T](
        self,
        feature: Feature[Any],
        room: RoomRuntime,
        hook: str,
        call: Callable[[], T],
        fallback: Callable[[], T],
    ) -> T:
        """A hook of one room, guarded as ``hook`` and for that room alone: its error stops
        neither the feature in the other rooms nor the other features in this one."""
        return self._guarded(f"{feature.name}: {hook} of room {room.config.id}", call, fallback)

    def _room_preheat(
        self, room: RoomRuntime, now: datetime, held_back: bool, schedule: State | None
    ) -> bool:
        """Whether a feature has the room heated to comfort early; without an answer it runs its
        plain schedule."""
        answers = [
            self.room_hook(
                feature,
                room,
                "the early heating",
                partial(feature.room_preheat, room, now, held_back, schedule),
                lambda: False,
            )
            for feature in self._features
        ]
        return any(answers)

    def _room_decided(self, room: RoomRuntime, now: datetime, decision: Decision) -> None:
        for feature in self._features:
            call = partial(feature.room_decided, room, now, decision)
            self.room_hook(feature, room, "what it takes from the decision", call, _none)

    def _room_target_offset(
        self, room: RoomRuntime, decision: Decision, sensor: float | None, now: datetime
    ) -> float:
        """What the features add to the target sent to the room's thermostats."""
        return sum(
            self.room_hook(
                feature,
                room,
                "what it adds to the target",
                partial(feature.room_target_offset, room, decision, sensor, now),
                lambda: 0.0,
            )
            for feature in self._features
        )

    def _room_hand_settled(self, room: RoomRuntime, until: datetime, turned: DialTurn) -> None:
        for feature in self._features:
            call = partial(feature.room_hand_settled, room, until, turned)
            self.room_hook(feature, room, "the change at a thermostat", call, _none)

    def _step_features(self, now: datetime, away: bool, *, rooms_decided: bool) -> None:
        """The features' hooks of an evaluation, before or after the rooms'. A feature whose
        hook fails is told so once (``step_failed``, a hook like the others); at the end of the
        evaluation the others are told it went well (``step_ok``)."""
        if not rooms_decided:
            self._failed_steps = set()
        for feature in self._features:
            step = feature.after_rooms if rooms_decided else feature.before_rooms
            name = "its evaluation after the rooms" if rooms_decided else "its evaluation"

            def failed(feature: Feature[Any] = feature) -> None:
                self._failed_steps.add(feature)
                self.hook(feature, AFTER_FAILURE, partial(feature.step_failed, now), _none)

            self.hook(feature, name, partial(step, now, away), failed)
        if rooms_decided:
            for feature in self._features:
                if feature not in self._failed_steps:
                    self._failing.works(f"{feature.name}: {AFTER_FAILURE}")
                    self.hook(feature, AFTER_SUCCESS, partial(feature.step_ok, now), _none)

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
        now = dt_util.utcnow()
        for feature in self._features:
            call = partial(feature.room_configured, room, previous, now)
            self.room_hook(feature, room, SET_UP, call, _none)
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
        timing = config.timing
        self._configure_features(config, now)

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
        self._follow_limits()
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
        for platform in self._declared_adders:
            self._add_declared(platform)
        if self._insight_adders:
            figures = self.wanted_insight_entities() - self.insight_entities
            for insight_adder in self._insight_adders:
                insight_adder(figures)
        if self._preheat_adders:
            preheat_rooms = self.wanted_preheat_sensors() - self.preheat_sensors
            for preheat_adder in self._preheat_adders:
                preheat_adder(preheat_rooms)
        if self._radiator_adders:
            radiators = self.wanted_radiator_rooms() - self.radiator_rooms
            self.radiator_rooms |= radiators
            for radiator_adder in self._radiator_adders:
                radiator_adder(radiators)
        if self._mould_adders:
            mould_rooms = self.wanted_mould_sensors() - self.mould_sensors
            for mould_adder in self._mould_adders:
                mould_adder(mould_rooms)
        if self._damp_adders:
            damp_rooms = self.wanted_damp_sensors() - self.damp_sensors
            for damp_adder in self._damp_adders:
                damp_adder(damp_rooms)
        if self._running:
            self._subscribe()
            self._read_all(now, at_start=False)
            self._forget_gone()
            for room in self.rooms.values():
                self._write_all_settings(room, now)
            self._evaluate()

    def wanted_preheat_sensors(self) -> set[str]:
        """The rooms whose ``sensor.cave_<room>_preheat`` the configuration in effect asks for."""
        if self.preheat is None:
            return set()
        return {room_id for room_id in self.preheat.rooms if room_id in self.rooms}

    @callback
    def register_preheat_adder(self, adder: Callable[[set[str]], None]) -> None:
        """The sensor platform adds the pre-heat sensors that a reload asks for through this."""
        self._preheat_adders.append(adder)

    def wanted_radiator_rooms(self) -> set[str]:
        """The rooms with ``sensor.cave_<room>_radiator`` and its button (section 5.16)."""
        if self.config.radiator_check is None:
            return set()
        return self.wanted_preheat_sensors()

    @callback
    def register_radiator_adder(self, adder: Callable[[set[str]], None]) -> None:
        """The sensor and button platforms add what a reload asks for through this."""
        self._radiator_adders.append(adder)

    def radiator_quiet(self, room_id: str) -> bool:
        """Whether the room's radiator is slow; never raises, so the pre-heat goes on."""
        call = partial(self._radiator.quiet, room_id)
        name = f"the pre-heat's doubts of room {room_id}"
        return self.hook(self._radiator, name, call, lambda: False)

    def radiator_shown(self, room_id: str) -> RadiatorView | None:
        """``sensor.cave_<room>_radiator``; None while it cannot be worked out."""
        call = partial(self._radiator.shown, room_id)
        return self.hook(self._radiator, f"its sensor of room {room_id}", call, _none)

    @callback
    def reset_radiator(self, room_id: str) -> None:
        """``button.cave_<room>_radiator_reset``."""
        self._radiator.reset(room_id)
        self._evaluate()

    def send_radiator(self, message: Message, recipients: Sequence[str]) -> None:
        """A message of the radiator check, to each of ``recipients`` or as every other goes."""
        # Found over weeks, it can wait; that the home gets cold, or warm again, not. There is no
        # day of it in the state file to write first.
        self.send(message, recipients, stored=False, later=message.key != NOHEAT_KEY)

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

    def wanted_damp_sensors(self) -> set[str]:
        """The rooms whose ``binary_sensor.cave_<room>_airing_damp`` the file asks for (E8)."""
        if self.summer_hints is None:
            return set()
        return {
            room.id
            for room in self.config.all_rooms
            if room.damp_in_summer and (room.id in self.rooms or room.id in self.watched)
        }

    @callback
    def register_damp_adder(self, adder: Callable[[set[str]], None]) -> None:
        """The binary sensor platform adds the airing sensors a reload asks for through this."""
        self._damp_adders.append(adder)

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
        if self.config.airing_reminder is not None:
            wanted.add(AIRING_REMINDER)
        if self.config.summer_hints is not None:
            wanted.add(SUMMER_HINTS)
        if self.config.dry_air is not None:
            wanted.add(DRY_AIR)
        if self.config.leaving_note is not None:
            wanted.add(LEAVING_NOTE)
        if offers_on_our_way(self.config):
            wanted.add(ON_OUR_WAY)
        if self.config.days_off is not None:
            wanted |= {DAY_OFF_TODAY, DAY_OFF_TOMORROW}
        if self.config.holiday is not None:
            wanted.add(HOLIDAY)
        if self.config.mould is not None:
            wanted |= {MOULD_PROTECTION, MOULD_PROTECTION_TEMPERATURE}
        return wanted

    @callback
    def register_home_adder(self, adder: Callable[[set[str]], None]) -> None:
        """The sensor platform adds the home's entities that a reload asks for through this."""
        self._home_adders.append(adder)

    def _declared(self) -> Iterator[tuple[Feature[Any] | None, DeclaredEntity]]:
        """The home's entities that a feature declares, with it, and those of no feature."""
        for entity in HOME_ENTITIES:
            yield None, entity
        for feature in self._features:
            for entity in feature.entities:
                yield feature, entity

    def _in_file(self, feature: Feature[Any]) -> bool | None:
        """Whether the applied file has the feature's block; None while it cannot be said."""

        def asked() -> bool:
            if not isinstance(feature, OptionalFeature):
                raise TypeError("a feature without a block says itself when its entity is wanted")
            return feature.block(self.config) is not None

        return self.hook(feature, f"{WANTED}it", asked, _none)

    def _wanted(self, feature: Feature[Any] | None, entity: DeclaredEntity) -> bool | None:
        """Whether the applied file asks for a declared entity, and not the feature: one that
        could not be set up keeps its entity. None while it cannot be said: then nothing is added
        and nothing removed, since a removed entity is missing from every page and automation."""
        if (wanted := entity.wanted) is not None:
            part = "the home's entities" if feature is None else feature.name
            call = partial(wanted, self.config)
            return self._guarded(f"{part}: {WANTED}{entity.key}", call, _none)
        return None if feature is None else self._in_file(feature)

    @callback
    def register_declared_adder(self, platform: Platform, adder: DeclaredAdder) -> None:
        """A platform adds the home's declared entities through ``adder``: those the file asks
        for now, and those a reload asks for later."""
        self._declared_adders[platform] = adder
        self._add_declared(platform)

    def _add_declared(self, platform: Platform) -> None:
        found = [
            (feature, entity)
            for feature, entity in self._declared()
            if entity.platform is platform
            and (platform, entity.key) not in self.declared_added
            and self._wanted(feature, entity)
        ]
        self.declared_added |= {(platform, entity.key) for _, entity in found}
        self._declared_adders[platform](found)

    @callback
    def turn(self, feature: Feature[Any], key: str, on: bool) -> None:
        """A person turned the switch ``key`` that ``feature`` declares. Not guarded: a refusal
        has to reach the person. After one nothing is evaluated, nor for a feature that does not
        exist."""
        feature.turn(key, on, dt_util.utcnow())
        if feature.instance is not None:
            self._evaluate()

    @callback
    def update_devices(self) -> None:
        """Remove the devices of rooms no longer in the file; keep the others' names current.

        Only called while a valid file is in effect, so a broken file never removes a room.
        Removing a device removes its entities too. The home's entities of concept sections 5.7
        and 5.9, the insights' and the pre-heat's sensors, the home's switch of section 5.10 and
        the mould guard's entities of section 5.12 are removed when the file no longer asks for
        them, and those of an earlier release (``RETIRED_ENTITIES``) always.
        """
        entities = er.async_get(self.hass)
        for feature, entity in self._declared():
            if self._wanted(feature, entity) is not False:
                continue
            unique_id = f"{HOME_DEVICE_ID}_{entity.key}"
            entity_id = entities.async_get_entity_id(entity.platform, DOMAIN, unique_id)
            if entity_id is not None:
                entities.async_remove(entity_id)
            self.declared_added.discard((entity.platform, entity.key))
        for key, domain in HOME_EXTRA_DOMAINS.items():
            if key in self.wanted_home_extras():
                continue
            entity_id = entities.async_get_entity_id(domain, DOMAIN, f"{HOME_DEVICE_ID}_{key}")
            if entity_id is not None:
                entities.async_remove(entity_id)
            self.home_extras.discard(key)
        for domain, key in RETIRED_ENTITIES:
            entity_id = entities.async_get_entity_id(domain, DOMAIN, f"{HOME_DEVICE_ID}_{key}")
            if entity_id is not None:
                entities.async_remove(entity_id)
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
        radiators = self.wanted_radiator_rooms()
        for room_id in self.rooms.keys() - radiators:
            for domain, key in (("sensor", "radiator"), ("button", "radiator_reset")):
                entity_id = entities.async_get_entity_id(domain, DOMAIN, f"{room_id}_{key}")
                if entity_id is not None:
                    entities.async_remove(entity_id)
        self.radiator_rooms &= radiators
        mould_rooms = self.wanted_mould_sensors()
        for room_id in {*self.rooms, *self.watched} - mould_rooms:
            entity_id = entities.async_get_entity_id("sensor", DOMAIN, f"{room_id}_{MOULD_RISK}")
            if entity_id is not None:
                entities.async_remove(entity_id)
        self.mould_sensors &= mould_rooms
        damp_rooms = self.wanted_damp_sensors()
        for room_id in {*self.rooms, *self.watched} - damp_rooms:
            unique_id = f"{room_id}_{AIRING_DAMP}"
            entity_id = entities.async_get_entity_id("binary_sensor", DOMAIN, unique_id)
            if entity_id is not None:
                entities.async_remove(entity_id)
        self.damp_sensors &= damp_rooms
        registry = dr.async_get(self.hass)
        wanted: dict[str, RoomConfig | WatchedRoomConfig] = {
            f"{ROOM_DEVICE_PREFIX}{room_id}": room.config for room_id, room in self.rooms.items()
        }
        # A watched room's device carries its mould risk only, so it is wanted only with that.
        wanted |= {
            f"{WATCHED_DEVICE_PREFIX}{room_id}": room
            for room_id, room in self.watched.items()
            if room_id in mould_rooms or room_id in damp_rooms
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
                            self.damp_sensors.discard(key.removeprefix(prefix))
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
        self._read_all(now, at_start=True)
        if self._started:
            self._start_features(now)
        for room in self.rooms.values():
            self._write_all_settings(room, now)
        self._evaluate()
        if not self._started:
            # Kept apart from the event subscriptions, which a reload renews.
            self._unsub_started = async_at_started(self.hass, self._on_started)
        self._unsub_stop = self.hass.bus.async_listen(
            EVENT_HOMEASSISTANT_STOP, self._on_home_assistant_stop
        )
        self._unsub_phone = self.hass.bus.async_listen(PHONE_ACTION_EVENT, self._on_phone_action)
        # The problem sensors' messages are written in the setting's language.
        self._unsub_language = async_track_state_change_event(
            self.hass, [SETTING], self._on_language
        )

    @callback
    def _on_language(self, _event: Event[EventStateChangedData]) -> None:
        self._tell_listeners()
        now = dt_util.utcnow()
        self._guarded("the repair notices", partial(self._sync_issues, now), _none)
        self._tell_failing(now)

    @callback
    def _tell_listeners(self) -> None:
        """Every entity shows what is decided now. One whose display fails keeps what it showed;
        the others, the set-up and the heating go on (work package 113)."""
        for name, listener in list(self._listeners):
            self._guarded(name, listener, _none)

    @callback
    def _on_home_assistant_stop(self, _event: Event) -> None:
        """Home Assistant stops without unloading its entries: count the outdoor temperature's
        running day up to now, so that the state file it writes last has it (S1, S8). Its source
        is asked nothing more: the integrations are about to stop. An event alone stops nothing:
        the core's state says whether Home Assistant is stopping."""
        if not self.hass.is_stopping:
            return
        self._outdoor.retry.stop()
        if not self._started:
            return
        now = dt_util.utcnow()
        self._stop_features(now)
        self._save_if_changed()

    @callback
    def _on_started(self, hass: HomeAssistant) -> None:
        if hass.state is not CoreState.running:  # the event alone is no start: wait for it
            self._unsub_started = async_at_started(hass, self._on_started)
            return
        self._unsub_started = None
        self._started = True
        self._enable_last_seen()
        now = dt_util.utcnow()
        self._read_all(now, at_start=True)
        self._start_features(now)
        self._evaluate()

    async def async_stop(self) -> None:
        """Stop everything and write the state file.

        The outdoor temperature's running day is counted up to now: the time until the next
        start counts as without a value (S1).
        """
        if self._started:
            now = dt_util.utcnow()
            self._stop_features(now)
        # Also without a finished start: nothing may go on listening to the registry.
        now = dt_util.utcnow()
        self.hook(self._new_devices, "its stop", partial(self._new_devices.stopping, now), _none)
        self._running = False
        self._outdoor.retry.stop()
        self._unsubscribe()
        if self._unsub_stop is not None:
            self._unsub_stop()
            self._unsub_stop = None
        if self._unsub_phone is not None:
            self._unsub_phone()
            self._unsub_phone = None
        if self._unsub_language is not None:
            self._unsub_language()
            self._unsub_language = None
        if self._unsub_started is not None:
            self._unsub_started()
            self._unsub_started = None
        if self._unsub_timer is not None:
            self._unsub_timer()
            self._unsub_timer = None
        for issue_id in self._issues:
            ir.async_delete_issue(self.hass, DOMAIN, issue_id)
        self._issues = {}
        if self._failing_told is not None:
            ir.async_delete_issue(self.hass, DOMAIN, ISSUE_FEATURE_FAILING)
            self._failing_told = None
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
        feature_sensors = self._feature_sensors()
        for sensor in feature_sensors:
            # Read by a feature in each evaluation; a change is a reason to evaluate.
            add(sensor, lambda _state, _now: None)
        for feature in self._features:
            for entity_id in self._heard_by(feature):
                add(entity_id, self._feature_role(feature, entity_id))
        if self._roles:
            self._unsub_events.append(
                async_track_state_change_event(self.hass, set(self._roles), self._on_state_event)
            )
        sensors = {
            room.config.temperature_sensor
            for room in self.rooms.values()
            if room.config.temperature_sensor
        }
        if self.mould is not None:
            # The humidity sensors the mould guard reads, judged as a room sensor is (M2).
            sensors |= {
                room.config.humidity_sensor
                for room_id, room in self.rooms.items()
                if room_id in self.mould.rooms and room.config.humidity_sensor
            }
        # A watched room's sensors, judged as a room sensor is (M2).
        sensors |= self._watched_sensors()
        # What a feature reads, judged as a room sensor is (section 5.4).
        sensors |= feature_sensors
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

    def _feature_sensors(self) -> set[str]:
        """The sensors the features read in each evaluation (``Feature.sensors``)."""
        found: set[str] = set()
        for feature in self._features:
            found.update(self.hook(feature, SENSORS, partial(_sensors_of, feature), tuple))
        return found

    def _heard_by(self, feature: Feature[Any]) -> tuple[str, ...]:
        """The entities whose states the feature is told (``Feature.hears``), each once."""
        return self.hook(feature, LISTENS, partial(_heard_of, feature), tuple)

    def _feature_role(
        self, feature: Feature[Any], entity_id: str
    ) -> Callable[[State | None, datetime], None]:
        """Tell a feature each new state of an entity."""

        def role(state: State | None, now: datetime) -> None:
            self._tell(feature, entity_id, partial(feature.heard, entity_id, state, now))

        return role

    def _tell(self, feature: Feature[Any], entity_id: str, call: Callable[[], None]) -> None:
        """What a feature hears, guarded for each entity on its own: one it can be told says
        nothing of one it cannot."""
        self.hook(feature, HEARS + entity_id, call, _none)

    def _feature_awaits_report(self) -> bool:
        """Whether a feature waits for a sensor to report again (``Feature.awaits_report``)."""
        return any(
            self.hook(feature, "its wait for a report", feature.awaits_report, lambda: False)
            for feature in self._features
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
            or self._feature_awaits_report()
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
    def _read_all(self, now: datetime, *, at_start: bool) -> None:
        """Read every configured entity as it is now (start-up and reload)."""
        for room in self.rooms.values():
            for entity_id, field_name in room.config.entities():
                self._existence_role(room, entity_id, field_name)(
                    self.hass.states.get(entity_id), now
                )
            for window in room.config.windows:
                self._window_role(room, window)(self.hass.states.get(window), now)
            self.follow_schedule(room, now)
            for driver in room.drivers:
                state = self.hass.states.get(driver.entity_id)
                if state is None and not self._started:
                    continue
                report = self._report(driver.entity_id, state)
                if report is not None and state is not None:
                    self._learn_range(driver.entity_id, state, report)
                driver.on_report(report, now, exists=state is not None)
        for feature in self._features:
            for entity_id in self._heard_by(feature):
                state = self.hass.states.get(entity_id)
                call = partial(feature.read, entity_id, state, now, at_start)
                self._tell(feature, entity_id, call)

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
            settle, carried = room.settle, outcome.carried or 0.0
            again = settle is not None and settle.entity_id == driver.entity_id
            if outcome.hand_target is not None:
                room.settle = Settle(
                    driver.entity_id,
                    outcome.hand_target,
                    now + self.config.timing.manual_settle,
                    settle.carried if settle is not None and again else carried,
                )
            elif settle is not None and again and outcome.carried is not None:
                # A command of ours arrived after the turn and replaced what it had set.
                settle.carried = carried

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
                # Not ahead of a clock that was set back.
                min(state.last_changed, now) if state else now,
            )

        return role

    def _schedule_role(self, room: RoomRuntime) -> Callable[[State | None, datetime], None]:
        def role(state: State | None, now: datetime) -> None:
            state = self._days_off.schedule(room, state, now)
            if room.schedule.update(state.state if state else None):
                room.state.on_schedule_change(room.schedule.last)

        return role

    def schedule_state(self, room: RoomRuntime, now: datetime) -> State | None:
        """What the room's schedule says now, for every reader of it: its entity's state, and on a
        day that follows the Sunday (section 5.20) that day's in its place, ``next_event``
        included. None without a schedule, or while its entity does not exist."""
        entity = room.config.schedule
        return self._days_off.schedule(room, self.hass.states.get(entity), now) if entity else None

    def follow_schedule(self, room: RoomRuntime, now: datetime) -> None:
        """Tell the room its schedule as it is now, for a change that its entity did not tell."""
        if room.config.schedule:
            self._schedule_role(room)(self.hass.states.get(room.config.schedule), now)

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

    def _follow_limits(self) -> None:
        """The ranges stop neither the set-up (issue #133) nor the rooms; the last ones stand."""
        self._guarded(RANGES, self._update_limits, _none, "Working out %s failed; the last stands")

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
        return is_away(
            self.home_mode, self.away.occupied(now), room.config.follows_away
        ) or self._residents_set_back(room, now)

    def _residents_set_back(self, room: RoomRuntime, now: datetime) -> bool:
        """G12 of concept section 5.19: a room with ``guest_mode: false`` follows the residents,
        whatever guest mode keeps of the home: set back once they have been gone for the away
        delay. After guest mode goes off it stays so, while the home waits out its own delay."""
        guest = self.guest
        return (
            guest is not None and not room.config.guest_mode and not guest.residents.occupied(now)
        )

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
            self._guarded("the repair notices", partial(self._sync_issues, now), _none)
            self._tell_listeners()
        finally:
            self._evaluating = False
            # Armed from the time the evaluation used, so a deadline that passed meanwhile is
            # handled at once rather than dropped.
            self._schedule_timer(now)
            self._guarded("the notice of what fails", partial(self._tell_failing, now), _none)

    def _decide(self, room: RoomRuntime, now: datetime, away: bool) -> Decision:
        schedule = self.schedule_state(room, now)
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
            preheat=self._room_preheat(room, now, away or holiday is not None, schedule),
            holiday=holiday,
            mould_floor=self._mould_floor(room, now),
        )
        # What the room's thermostats accept: a boost or holiday temperature beyond it is shown as
        # the nearest they accept, which is what they are sent (work package 48).
        return replace(decision, target=room.limits.fit(decision.target))

    def _evaluate_once(self, now: datetime) -> None:
        self._follow_limits()
        self._read_home(now)
        away = self._is_away(now)
        self._step_features(now, away, rooms_decided=False)
        for room_id, room in self.rooms.items():  # one room must not stop the others
            follow = partial(self._follow_room, room, now, away)
            self._guarded(f"room {room_id}", follow, _none, "Evaluating %s failed")
        self._step_features(now, away, rooms_decided=True)

    def _follow_room(self, room: RoomRuntime, now: datetime, away: bool) -> None:
        """One room's evaluation; what it fails with is shown by the room's problem sensor."""
        try:
            # A room with follows_away: false is never away (row 5), so neither its decision,
            # its pre-heat nor its hand actions see the home's away (section 5.3). One with
            # guest_mode: false is away with its residents too (G12).
            room_away = (away and room.config.follows_away) or self._residents_set_back(room, now)
            self._evaluate_room(room, now, room_away)
        except Exception as err:
            room.error = str(err) or type(err).__name__
            raise
        room.error = None

    def _evaluate_room(self, room: RoomRuntime, now: datetime, away: bool) -> None:
        room.state.on_presence(away)
        room.state.expire(now)
        # The room's temperature before the decision: the pre-heat's lead depends on it (5.9).
        sensor = self.sensor_value(room, now)
        readings = [
            driver.report.current
            for driver in room.drivers
            if driver.available and driver.report and driver.report.current is not None
        ]
        room.temperature, room.sensor_fresh = room_temperature(sensor, readings)
        # The mould guard's reading before the decision: row 4a depends on it (5.12, M9).
        self.observe_mould(room.config.id, room.config.humidity_sensor, sensor, now)
        decision = self._decide(room, now, away)
        if room.settle is not None and now >= room.settle.due:
            self._finish_settle(room, decision, now, away)
            decision = self._decide(room, now, away)
        room.decision = decision
        # The room's target stays what the entities show and the costs count; only what is sent
        # to its thermostats carries the sensor correction (section 5.13).
        room.correction_applied = self._room_target_offset(room, decision, sensor, now)
        want = Want(
            heat=decision.heating,
            target=decision.target + room.correction_applied,
            plain=decision.target - (room.correction.hidden if room.correction else 0.0),
        )
        # Nothing is sent while hand changes settle, nor while Home Assistant is still starting
        # and the room's other inputs may not be known yet.
        may_send = room.settle is None and self._started
        for driver in room.drivers:
            driver.set_want(want, now)
            if (command := driver.tick(now, may_send=may_send)) is not None:
                self._send(driver, command)
        self._room_decided(room, now, decision)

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

    # Kept under its old name, which the tests of the correction call.
    _correction_hold = staticmethod(correction_hold)

    def correction_attributes(self, room: RoomRuntime) -> dict[str, Any]:
        """``sensor_correction`` and ``sensor_correction_state`` of the room's climate entity,
        only for a room that has the correction."""
        correction = room.correction
        if correction is None:
            return {}
        state = self.room_hook(
            self._correction,
            room,
            "its state",
            lambda: CorrectionState.FAILED if room.correction_failed else correction.shown,
            lambda: CorrectionState.FAILED,
        )
        return {
            SENSOR_CORRECTION: room.correction_applied,
            SENSOR_CORRECTION_STATE: state.value,
        }

    # --- Concept section 5.9: the learning pre-heat ----------------------------------------------

    def preheat_shown(self, room_id: str) -> tuple[str, dict[str, Any]] | None:
        """``sensor.cave_<room>_preheat``: its state and attributes (P9)."""
        preheat = self.preheat
        if preheat is None or room_id not in preheat.rooms:
            return None

        def shown() -> tuple[str, dict[str, Any]] | None:
            state = preheat.rooms[room_id].plan.state.value
            return state, preheat.attributes(room_id, dt_util.utcnow())

        # Without it the sensor shows unknown; the heating and the other entities go on.
        return self.hook(self._preheat, f"its sensor of room {room_id}", shown, _none)

    @callback
    def set_preheat_switch(self, on: bool) -> None:
        """``switch.cave_preheat``: off ends every pre-heat that runs (P10)."""
        if self.preheat is None:
            return
        self.preheat.set_switch(on)
        self._evaluate()

    # --- Concept section 5.11: holiday mode -----------------------------------------------------

    def _holiday_target(self, now: datetime) -> HolidayTarget | None:
        """Rows 4b and 4c: the holiday's temperature, or its warm-up, while one is in effect; the
        warm-up also while somebody is on the way (section 5.21, Z3), whether there is a holiday
        or not. A failing holiday leaves the rooms as without one."""
        way = self.on_our_way
        if way is not None and self.hook(
            self._on_our_way, "whether it runs", partial(way.running, now), lambda: False
        ):
            return HolidayTarget(None)
        if self.holiday is None:
            return None
        return self.hook(self._holiday, "its target", partial(self.holiday.target, now), _none)

    def warmup_needed(self, end: datetime, now: datetime) -> datetime | None:
        """H3: when the first room needs the warm-up for a return at ``end`` to begin, by what the
        pre-heat has learnt; None while no room asks. A room with ``follows_away: false`` has no
        warm-up and asks for none, and a room whose reckoning fails asks for nothing."""
        feature = self._preheat
        # The hook's name goes into the log and the diagnostics, so it names no holiday.
        asked = [
            self.room_hook(
                feature,
                room,
                "the reckoned warm-up time",
                partial(feature.begins_for, room, now, end, EARLIEST),
                _none,
            )
            for room in self.rooms.values()
            if room.config.follows_away
        ]
        return min((moment for moment in asked if moment is not None), default=None)

    # --- Concept section 5.20: public holidays and days off ---------------------------------------

    def day_off_shown(self, key: str) -> tuple[bool, dict[str, Any]]:
        """``switch.cave_day_off_today`` and ``switch.cave_day_off_tomorrow``: whether the day was
        chosen by hand (DO5), whether it is a public holiday and what the rooms follow (DO2)."""
        days, now = self.days_off, dt_util.utcnow()
        if days is None:
            return False, {}
        day = days.today(now) + timedelta(days=AHEAD[key])
        return days.is_chosen(AHEAD[key], now), {
            "public_holiday": days.is_public(day),
            "follows_sunday": days.follows_sunday(day),
        }

    @callback
    def set_day_off(self, key: str, on: bool) -> None:
        """The two switches: the date is kept, not ``on`` (DO5)."""
        if (days := self.days_off) is None:
            return
        days.choose(AHEAD[key], on, dt_util.utcnow())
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
        """One of the holiday's numbers: ``temperature``, or ``warmup_lead`` in hours."""

        def change(holiday: Holiday) -> None:
            if key == "warmup_lead":
                holiday.warmup_lead = timedelta(hours=value)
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

    # --- Concept section 5.21: on our way -------------------------------------------------------

    @callback
    def set_on_our_way(self, on: bool) -> None:
        """``switch.cave_on_our_way``: on warms the rooms for whoever is coming home, off takes
        it back (Z1, Z7). Refused where it would do nothing (Z2)."""
        way = self.on_our_way
        if way is None:
            return
        now = dt_util.utcnow()
        if not on:
            way.cancel()
        elif not way.running(now):
            if self.home_mode is HomeMode.OFF:
                raise _refused("on_our_way_heating_off")
            if self.guest_on:
                raise _refused("refused_guest_mode")
            holidays = self._on_our_way.holidays(now)
            if not holidays and self.home_mode is not HomeMode.AWAY and self.presence_home(now):
                raise _refused("on_our_way_not_set_back")
            way.press(now, self._on_our_way.last(), holidays)
        self._evaluate()

    def arrived(self, now: datetime, holidays: frozenset[datetime]) -> None:
        """Somebody who was on the way is home (Z5): the home mode ``away`` ends as by "Back
        home", and every holiday in effect that ends at one of ``holidays`` as by its end button
        (H5)."""
        if self.home_mode is HomeMode.AWAY:
            self.summer.on_hand(HomeMode.AUTO)
            self.change_home_mode(HomeMode.AUTO)
        if self.holiday is not None:
            self.holiday.end_now(now, holidays)

    # --- Concept section 5.8: the heating insights ---------------------------------------------

    # --- Concept section 5.10: the window-open reminder -------------------------------------------

    def rooms_off(self) -> frozenset[str]:
        """The rooms of ``heating.yaml`` switched ``off`` (W5)."""
        return frozenset(
            room_id for room_id, room in self.rooms.items() if room.state.mode is RoomMode.OFF
        )

    def sent_before(self, key: str) -> None:
        """A message of ``key`` went to the phone before this controller began (W8)."""
        self._tagged.add(key)

    def send_reminder(self, message: Message) -> None:
        """A reminder or a guess through ``script.cave_notify``, with its buttons for the phone
        (W12) and its id as the phone app's tag, or its removal (W8).

        A removal clears the phone app's copy only when one may be there: a notification of the
        key was sent since this controller began (also one shown again in the UI only, W7, whose
        reminder reached the phone before the restart), or ``sent_before`` named the key (an
        opening kept with a reminder sent, whose window may have closed while stopped).
        Otherwise it is removed from the UI alone, so that a window closed before its first
        reminder sends nothing to the phone.
        """
        if message.message is None:
            if message.key in self._tagged:
                self._tagged.discard(message.key)
                self._clear(message.key)
            else:
                self.dismiss(message.key)
        else:
            self._tagged.add(message.key)
            if message.copy and (leaving := self.leaving) is not None:
                leaving.reminder_sent(message.key.removeprefix(ROOM_KEY_PREFIX), dt_util.utcnow())
            self.notify(
                Notification(message.key, message.title, message.message),
                copy=message.copy,
                actions=[
                    {"action": button.action, "title": button.title} for button in message.buttons
                ],
                tag=True,
                tv=message.tv,
            )

    # --- Concept section 5.12: the mould guard ---------------------------------------------------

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

    def observe_mould(
        self, room_id: str, humidity_sensor: str | None, sensor: float | None, now: datetime
    ) -> None:
        """Give the guard the room's fresh readings (M2, M3). Nothing is read before Home
        Assistant has finished starting; meanwhile the level kept holds (M9, M12)."""
        guard = self.mould
        if guard is None or not self._started or room_id not in guard.rooms:
            return

        def observe() -> None:
            humidity = self.fresh_reading(humidity_sensor, now) if humidity_sensor else None
            outdoor = self.outdoor if self.config.outdoor_temperature is not None else None
            risk = assess(
                sensor,
                humidity,
                outdoor,
                month=dt_util.as_local(now).month,
                factor=guard.config.surface_factor,
            )
            guard.observe(room_id, risk, now)

        # The guard must not stop the room.
        self.hook(self._mould, f"its reading of room {room_id}", observe, _none)

    def _mould_floor(self, room: RoomRuntime, now: datetime) -> float | None:
        """Row 4a's temperature for the room, or None (M9)."""
        if self.mould is None:
            return None
        # Without it the room does what it did before.
        floor = partial(self.mould.floor, room.config.id, now)
        return self.room_hook(self._mould, room, "the protection", floor, _none)

    def send_mould(self, message: Message) -> None:
        """A notification of the guard through ``script.cave_notify``, with its button for the
        phone, or its removal (M7)."""
        if message.message is None:
            self.dismiss(message.key)
        else:
            self.notify(
                Notification(message.key, message.title, message.message),
                copy=message.copy,
                actions=[
                    {"action": button.action, "title": button.title}
                    | ({"uri": button.uri} if button.uri is not None else {})
                    for button in message.buttons
                ],
            )

    def mould_shown(self, room_id: str) -> tuple[str, dict[str, Any]] | None:
        """``sensor.cave_<room>_mould_risk``'s state and attributes, None while unavailable, also
        while it cannot be worked out: the room's other entities share its snapshot (V1)."""
        guard = self.mould
        if guard is None:
            return None
        call = partial(guard.shown, room_id)
        return self.hook(self._mould, f"its sensor of room {room_id}", call, _none)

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

    # --- Concept section 5.14: the airing reminder ------------------------------------------------

    def send_airing(self, message: Message, recipients: Sequence[str]) -> None:
        """The morning's message through ``script.cave_notify``, once for each of ``recipients``
        with its ``notify_service``, or once as every other notification goes when there are
        none (A7). Its id is the phone app's tag, so that the next day's replaces it there."""
        self.send(message, recipients)

    # --- Concept section 5.15: the summer hints ---------------------------------------------------

    def send_hint(self, message: Message, recipients: Sequence[str]) -> None:
        """A summer hint or a damp message, sent as the airing reminder's (E14, E15)."""
        self.send(message, recipients)

    @callback
    def set_summer_hints(self, on: bool) -> None:
        """``switch.cave_summer_hints``: it governs messages only."""
        if self.summer_hints is None:
            return
        self.summer_hints.turn(on)
        self._evaluate()

    # --- Work package 90: the note of what is open or on -----------------------------------------

    def send_leaving(
        self, message: Message, recipients: Sequence[str], still: Callable[[], bool]
    ) -> None:
        """The note, sent as the airing reminder's: the state file says that the departure was
        judged before anything goes (J15)."""
        self.send(message, recipients, still=still)

    def clear_leaving(self, recipients: Sequence[str]) -> None:
        """Remove the note from the UI and from each phone it went to (J14)."""
        self.clear(LEAVING_KEY, recipients)

    @callback
    def set_leaving_note(self, on: bool) -> None:
        """``switch.cave_leaving_note``: off sends no note; it governs messages only."""
        if self.leaving is None:
            return
        self.leaving.turn(on)
        self._evaluate()

    # --- Concept section 5.19: guest mode ---------------------------------------------------------

    def send_guest(
        self, message: Message, recipients: Sequence[str], still: Callable[[], bool]
    ) -> None:
        """Guest mode's message, sent as the leaving note."""
        self.send(message, recipients, still=still)

    # --- Concept section 5.17: the "Dry air" hint -------------------------------------------------

    def send_dry_air(
        self, message: Message, recipients: Sequence[str], still: Callable[[], bool]
    ) -> None:
        """The message, sent as the airing reminder's; not if it was removed meanwhile (DA9)."""
        self.send(message, recipients, still=still, later=True)

    @callback
    def set_dry_air(self, on: bool) -> None:
        """``switch.cave_dry_air``: it governs messages only; off removes one that stands."""
        if self.dry_air is None:
            return
        sent_to = self.dry_air.turn(on)
        if sent_to is not None:
            self.clear(DRY_KEY, sent_to)
        self._evaluate()

    # --- What a feature tells (work package 118) -------------------------------------------------

    def send(
        self,
        message: Message,
        recipients: Sequence[str] = (),
        *,
        stored: bool = True,
        still: Callable[[], bool] | None = None,
        later: bool = False,
    ) -> None:
        """A feature's message, once for each of ``recipients`` with its ``notify_service``, or
        once as every other notification goes when there are none. Its id is the phone app's tag,
        so that the next one of the same key replaces it there, and ``clear`` takes it back.

        ``stored``: the state file, which says that it went, is written first. ``still``, asked
        after that, says whether it is still to go. ``later``: it can wait for the daily summary.
        A message without a text sends nothing."""
        text = message.message
        if text is None:
            return
        actions = [
            {"action": button.action, "title": button.title}
            | ({"uri": button.uri} if button.uri is not None else {})
            for button in message.buttons
        ]

        def go() -> None:
            for service in recipients or (None,):
                self.notify(
                    Notification(message.key, message.title, text),
                    actions=actions,
                    tag=True,
                    notify_service=service,
                    later=later,
                    ui_message=message.markdown,
                )

        if not stored:
            go()
            return

        async def send() -> None:
            # The day is written before anything is sent (A8, E14): a stop between the two
            # loses this message and never sends a second one.
            try:
                data = self._serialize()
                await self._store.async_save(data)
                self._saved = data
            except Exception:  # the message still goes; a stop now could repeat it
                _LOGGER.exception("The state file could not be written before a message")
            if still is None or still():
                go()

        self.entry.async_create_task(self.hass, send(), f"{DOMAIN} message", eager_start=False)

    def clear(self, key: str, recipients: Sequence[str] = ()) -> None:
        """Take a message sent to ``recipients`` back from the UI and each one's phone, or the
        helper's when there are none."""
        for service in recipients or (None,):
            self._clear(key, notify_service=service)

    @callback
    def set_airing_reminder(self, on: bool) -> None:
        """``switch.cave_airing_reminder``: off sends nothing and counts no day (A6)."""
        if self.airing is None:
            return
        self.airing.turn(on, dt_util.utcnow())
        self._evaluate()

    @callback
    def open_windows(self) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
        """The rooms with an open window and the watched rooms, read now (section 5.2)."""

        def contact(entity_id: str) -> Contact:
            state = self.hass.states.get(entity_id)
            return contact_of(state.state if state else None)

        return report(window_sources(self.config), contact, self.window_guess)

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
        days = self.insights.shown_days(key_of(room.config.id, measure), dt_util.utcnow())
        attributes["days"] = [day.shown() for day in days]
        return attributes

    def notify(
        self,
        note: Notification,
        *,
        copy: bool = True,
        actions: Sequence[Mapping[str, str]] = (),
        tag: bool = False,
        notify_service: str | None = None,
        tv: bool = False,
        later: bool = False,
        ui_message: str | None = None,
    ) -> None:
        """Through ``script.cave_notify``, or in the UI while that script does not exist (S9).

        ``copy`` false shows it in the UI only, also through the script, which then sends nothing
        to the phone (section 6). ``actions``, the buttons of the Home Assistant phone app
        (``action`` and ``title``; section 6), go to the script only when there are any; the
        script shows them only on that app, and the UI never. ``tag`` gives the script the
        notification id as its field ``tag``, which the phone app replaces and clears by.
        ``notify_service`` names the notify action that gets the copy instead of the one in
        ``input_text.cave_notify_service`` (the script's field of that name, section 6).
        ``tv`` asks the script to show the copy on the TV too (section 23.2, F14). ``later`` says
        that the copy can wait for the daily summary (the script's field, section 6).
        ``ui_message`` is what the notification in the UI, which is read as Markdown, says instead
        of the message: it holds text from outside, escaped, which therefore stays out of the log.
        """
        notification_id = f"{DOMAIN}_{note.key}"
        logged = _logged(note.key)
        # In the setting's language, read as the message is made. A plain text (a kept one) goes
        # as it is.
        language = current(self.hass)
        data: dict[str, Any] = {
            "title": written(note.title, language),
            "message": written(note.message, language),
            "notification_id": notification_id,
        }
        actions = [
            {name: written(value, language) for name, value in action.items()} for action in actions
        ]
        in_ui = None if ui_message is None else written(ui_message, language)
        shown = data if in_ui is None else {**data, "message": in_ui}

        async def send() -> None:
            try:
                if self.hass.services.has_service("script", NOTIFY_SCRIPT):
                    script_data = data if copy else {**data, "copy": False}
                    if in_ui is not None:
                        script_data = {**script_data, "ui_message": in_ui}
                    if actions:
                        script_data = {**script_data, "actions": [dict(a) for a in actions]}
                    if tag:
                        script_data = {**script_data, "tag": notification_id}
                    if notify_service:
                        script_data = {**script_data, "notify_service": notify_service}
                    if tv and copy:
                        script_data = {**script_data, "tv": True}
                    if later:
                        script_data = {**script_data, "later": True}
                    await self.hass.services.async_call(
                        "script", NOTIFY_SCRIPT, script_data, blocking=True
                    )
                    return
            except Exception as err:  # a notification never stops the heating
                _LOGGER.warning(
                    "script.%s failed (%s); notifying in the UI only",
                    NOTIFY_SCRIPT,
                    err if in_ui is None else type(err).__name__,
                )
            try:
                await self.hass.services.async_call("persistent_notification", "create", shown)
            except Exception as err:  # logged; the heating goes on
                _LOGGER.warning("The notification %s could not be shown: %s", logged, err)

        self.entry.async_create_task(
            self.hass, send(), f"{DOMAIN} notify {note.key}", eager_start=False
        )

    def dismiss(self, key: str) -> None:
        """Remove a notification of this integration from the UI; nothing is pushed."""
        self._call("persistent_notification", "dismiss", {"notification_id": f"{DOMAIN}_{key}"})

    def _clear(self, key: str, *, notify_service: str | None = None) -> None:
        """Remove a notification sent with its tag from the UI and from the phone app, through
        ``script.cave_notify_clear`` (section 6); from the UI alone while that script does not
        exist or fails. The script sends the app ``clear_notification``, which shows nothing, and
        any other notify action nothing at all."""
        notification_id = f"{DOMAIN}_{key}"
        logged = _logged(key)

        async def clear() -> None:
            try:
                if self.hass.services.has_service("script", CLEAR_SCRIPT):
                    await self.hass.services.async_call(
                        "script",
                        CLEAR_SCRIPT,
                        {"notification_id": notification_id, "tag": notification_id}
                        | ({"notify_service": notify_service} if notify_service else {}),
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
                _LOGGER.warning("The notification %s could not be removed: %s", logged, err)

        self.entry.async_create_task(self.hass, clear(), f"{DOMAIN} clear {key}", eager_start=False)

    # --- Concept section 5.7: what the outdoor temperature's and the season's entities show ------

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

        The thermostat shows the room's target and its sensor correction in one figure (5.13), so
        the correction is taken off again: turned from 26 to 24 °C, where 21 °C and 5 K were
        sent, the room is wanted at 19 °C.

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
            wanted = round(target - settle.carried, 3)
            if room.correction is not None:
                wanted = room.correction.meant(target, settle.carried, decision.target)
            if (
                report is None
                or not driver.matches()
                # The correction moved meanwhile, and what is wanted now happens to be shown.
                or not same(wanted, driver.plain_target())
            ):
                turned = DialTurn(target, wanted, decision.target, settle.carried)
                room.state.set_override(
                    now,
                    room.config.override_max,
                    away=away,
                    target=room.limits.fit(wanted),
                    schedule=room.schedule.last,
                )
                hand = room.state.hand
                if isinstance(hand, Override):
                    self._room_hand_settled(room, hand.until, turned)
        for item in room.drivers:
            item.reconcile(now)

    def sensor_value(self, room: RoomRuntime, now: datetime) -> float | None:
        """The room sensor's reading, if it is available and fresh (section 5.4)."""
        if not room.config.temperature_sensor:
            return None
        return self.fresh_reading(room.config.temperature_sensor, now)

    def fresh_reading(self, sensor: str, now: datetime) -> float | None:
        """A sensor's reading, if it is available and its device was heard from within
        ``sensor_stale`` (section 5.4): the room sensor's, and the humidity sensor's that the
        mould guard reads (section 5.12, M2)."""
        state = self.hass.states.get(sensor)
        if state is None or state.state in UNAVAILABLE_STATES:
            return None
        value = _float(state.state)
        last = self.sensor_last_report(sensor)
        if (
            value is None
            or last is None
            or not sensor_fresh(last, now, self.config.timing.sensor_stale)
        ):
            return None
        return value

    def sensor_last_report(self, sensor: str) -> datetime | None:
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
                times.append(self._reported(state))
        return max(times) if times else None

    def _last_seen(self, entity_id: str) -> datetime | None:
        """The time a ``last_seen`` sensor shows, at most the time it was received."""
        state = self.hass.states.get(entity_id)
        if state is None or state.state in UNAVAILABLE_STATES:
            return None
        seen = dt_util.parse_datetime(state.state)
        if seen is None or seen.tzinfo is None:
            return None
        reported = self._reported(state)
        # What it shows is of the same clock as its arrival.
        return min(seen - (state.last_reported - reported), reported)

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
        except Exception as err:  # without an answer it is sent again, else it is a refusal
            if self.drivers.get(driver.entity_id) is not driver:
                return
            reason = str(err) or type(err).__name__
            if _no_answer(err):
                driver.on_no_answer(dt_util.utcnow(), command)
                _LOGGER.warning(
                    "%s: no answer to %s: %s", driver.entity_id, command.service, reason
                )
            elif driver.on_refused(dt_util.utcnow(), reason, command):
                _LOGGER.warning("%s refused %s: %s", driver.entity_id, command.service, err)
            else:
                _LOGGER.info(
                    "%s: %s failed after the thermostat had confirmed: %s",
                    driver.entity_id,
                    command.service,
                    err,
                )
            self._evaluate()
        else:
            driver.on_answered()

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
            (f"room {room_id}", partial(self._room_deadlines, room, now))
            for room_id, room in self.rooms.items()
        ]
        deadlines: list[datetime] = []
        for feature in self._features:
            deadlines.extend(
                self.hook(
                    feature,
                    "the next moment",
                    partial(upcoming, partial(feature.next_moments, now)),
                    retry,
                )
            )
        for feature in self._features:
            for room in self.rooms.values():
                call = partial(upcoming, partial(feature.room_moments, room, now))
                deadlines.extend(self.room_hook(feature, room, "the next moment", call, retry))
        for name, moments in parts:
            deadlines.extend(
                self._guarded(f"{name}: the next moment", partial(upcoming, moments), retry)
            )
        # When what fails has lasted long enough to be told, in a quiet home too.
        deadlines.extend(upcoming(self._failing.next_told))
        return deadlines

    def _room_deadlines(self, room: RoomRuntime, now: datetime) -> list[datetime | None]:
        moments: list[datetime | None] = []
        if room.state.hand is not None:
            moments.append(room.state.hand.until)
        if room.settle is not None:
            moments.append(room.settle.due)
        moments.append(room.windows.next_deadline(now))
        moments.extend(room.settings_due.values())
        moments.extend(driver.next_deadline(now) for driver in room.drivers)
        sensor = self.sensor_value(room, now)
        moments.extend(feed.next_deadline(now, sensor) for feed in room.feeds.values())
        if sensor is not None and room.config.temperature_sensor:
            last = self.sensor_last_report(room.config.temperature_sensor)
            if last is not None:
                moments.append(last + self.config.timing.sensor_stale)
        return moments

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

    @callback
    def clock_stepped(self, step: ClockStep) -> None:
        """The server's clock was changed (``clock_watch.py``, concept section 5.4): every part
        that keeps moments in memory moves them with a clock that was set back, each on its own,
        and the rooms are evaluated and the timer armed by the clock as it is now. After a step
        forward nothing waits longer than before; only a warm-up on request, whose absences were
        measured by the clock that was changed, is evaluated at once (section 5.21, Z8)."""
        for room_id, room in self.rooms.items():
            moved = partial(self._room_clock_stepped, room, step)
            self._guarded(f"room {room_id}: the changed clock", moved, _none)
        for feature in self._features:
            moved = partial(feature.clock_stepped, step)
            self.hook(feature, "the changed clock", moved, _none)
        self._failing.clock_stepped(step)
        if step.back:
            self._restamp(step)
        elif self.on_our_way is None or self.on_our_way.run is None:
            return
        self._evaluate()

    @staticmethod
    def _room_clock_stepped(room: RoomRuntime, step: ClockStep) -> None:
        for driver in room.drivers:
            driver.clock_stepped(step)
        room.state.clock_stepped(step)
        room.windows.clock_stepped(step)
        if room.settle is not None:
            step.ends(room.settle, "due")
        room.settings_due = {trv: step.end(due) for trv, due in room.settings_due.items()}
        for feed in room.feeds.values():
            step.starts(feed, "last_at")

    def _restamp(self, step: ClockStep) -> None:
        """Home Assistant keeps the time of each state by the old clock: a sensor that falls
        silent would count as fresh for as long as the clock was ahead. So the report of each that
        was heard from before the step counts from when it really came."""
        for entity_id in self._sensor_entities:
            if (state := self.hass.states.get(entity_id)) is not None:
                reported = self._reported(state)
                self._reports[entity_id] = (state.last_reported, step.start(reported))

    def _reported(self, state: State) -> datetime:
        """When a state was last reported, by the clock as it is now."""
        kept = self._reports.get(state.entity_id)
        if kept is None:
            return state.last_reported
        if kept[0] != state.last_reported:  # it has reported since
            del self._reports[state.entity_id]
            return state.last_reported
        return kept[1]

    def part(self, name: str, to_dict: Callable[[], Any], *where: str) -> Any:
        """A feature's part of the state file, as ``to_dict()`` gives it. When that fails, the
        part as written last in this run, else as the file held it at the start (at ``where``),
        so that the state file keeps it and the others are written as usual (``_guarded``, issue
        #166). Without either, ``_ABSENT``: the part is left out, never written as null, and the
        next start reads its first-start value, as for a file without it."""

        return self._guarded(
            f"{name}: its part of the state file", to_dict, partial(self._last_part, *where)
        )

    def _last_part(self, *where: str) -> Any:
        """A part of the state file as written last in this run, else as the file held it at the
        start, else ``_ABSENT``."""
        for source in (self._saved, self._loaded):
            value: Any = source
            for key in where:
                value = value.get(key) if isinstance(value, Mapping) else None
            if value is not None:
                return value
        return _ABSENT

    def last_part(self, *where: str) -> Any:
        """``_last_part``, for a feature that cannot say its part and must not lose it."""
        return self._last_part(*where)

    def _last_parts(self, keys: Sequence[str], *where: str) -> dict[str, Any]:
        """``_last_part`` of each of ``keys`` under ``where``."""
        return {key: self._last_part(*where, key) for key in keys}

    def _serialize(self) -> dict[str, Any]:
        rooms = dict(self._stored_rooms)
        entries: list[dict[str, Any]] = []
        for room_id, room in self.rooms.items():
            entry: dict[str, Any] = {
                "mode": room.state.mode.value,
                "comfort_temperature": room.state.comfort,
                "eco_temperature": room.state.eco,
                "hand": hand_to_dict(room.state.hand),
                "window_paused": room.windows.paused,
            }
            for feature in self._features:
                entry.update(
                    self.room_hook(
                        feature,
                        room,
                        "its part of the state file",
                        partial(feature.room_store, room),
                        partial(self._last_parts, feature.room_keys, "rooms", room_id),
                    )
                )
            rooms[room_id] = entry
            entries.append(entry)
        home: dict[str, Any] = {
            "mode": self.home_mode.value,
            "away_temperature": self.away_temperature,
        }
        for feature in self._features:
            home.update(
                self.hook(
                    feature,
                    "its part of the home's state",
                    feature.store_home,
                    partial(self._last_parts, feature.home_keys, "home"),
                )
            )
        data: dict[str, Any] = {
            "home": home,
            "rooms": rooms,
            THERMOSTAT_RANGES: self.part(
                "the thermostats' ranges",
                lambda: ranges_to_dict(self._ranges),
                THERMOSTAT_RANGES,
            ),
        }
        for feature in self._features:
            if feature.key is None:
                continue
            part = self.hook(
                feature,
                "its part of the state file",
                feature.store,
                partial(self._last_part, feature.key),
            )
            if part is not None:
                data[feature.key] = part
        for saved in (data, home, *entries):
            for key in [key for key, value in saved.items() if value is _ABSENT]:
                del saved[key]
        return data

    def _save_if_changed(self) -> None:
        data = self._serialize()
        if data != self._saved:
            self._saved = data
            self._store.async_delay_save(lambda: data, STORAGE_SAVE_DELAY_SECONDS)

    def _forget_gone(self) -> None:
        """After a reload: what nothing is asked any more cannot work again, so it is not told
        either: an entity a feature no longer hears, a room and a block the file no longer has."""
        heard = {feature.name: self._heard_by(feature) for feature in self._features}
        unwanted = {
            feature.name
            for feature in self._features
            if isinstance(feature, OptionalFeature) and self._in_file(feature) is False
        }

        def gone(name: str) -> bool:
            part, _, hook = name.partition(": ")
            room_id = (
                part.removeprefix("room ")
                if part.startswith("room ")
                else name.rpartition(" of room ")[2]
                if " of room " in name
                else None
            )
            if room_id is not None and room_id not in self.rooms and room_id not in self.watched:
                return True
            if part in unwanted:
                return True
            entity_id = hook.removeprefix(HEARS)
            return entity_id != hook and entity_id not in heard.get(part, ())

        self._failing.forget(gone)

    def _tell_failing(self, now: datetime) -> None:
        """One repair notice names what has failed for ``FAILING_TOLD``; it goes when all of it
        works again (concept section 11). At the end of an evaluation, when everything was asked."""
        lasting = self._failing.lasting(now)
        if not lasting and self._failing_told is None:
            return

        def room_name(room_id: str) -> str:
            room = self.rooms.get(room_id)
            return room.config.name if room is not None else room_id

        own = {feature.name: feature.words for feature in self._features if feature.words}
        parts = told(lasting, current(self.hass), room_name, own) if lasting else None
        if parts == self._failing_told:
            return
        self._failing_told = parts
        if parts is None:
            ir.async_delete_issue(self.hass, DOMAIN, ISSUE_FEATURE_FAILING)
            return
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            ISSUE_FEATURE_FAILING,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key=ISSUE_FEATURE_FAILING,
            translation_placeholders={"parts": parts},
        )

    def _unread_calendars(self) -> str:
        """The calendars that could not be read for ``UNREAD_TOLD``, one line for each, in the
        setting's language (section 5.4). One that does not exist has a notice of its own."""
        found: list[tuple[str | None, datetime | None]] = []
        if (holiday := self.holiday) is not None:
            found.append((holiday.config.calendar, holiday.unread.told()))
        if (days := self.days_off) is not None:
            found.append((days.config.public_holidays, days.unread.told()))
        lines: list[str] = []
        for calendar, since in found:
            if calendar and since and self.hass.states.get(calendar) is not None:
                said = Stamp(dt_util.as_local(since))
                line = text("calendar_unread", current(self.hass), entity=calendar, since=said)
                lines.append(f"- {line}")
        return "\n".join(lines)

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
        public = self._days_off.calendar
        if self._started and public is not None:
            # DO8: Home Assistant adds the IDs of the notices to a diagnostics download, and the
            # calendar's name usually holds the region. So it stands in the placeholders only.
            if self.hass.states.get(public) is None:
                wanted["missing_public_holidays"] = (
                    "missing_public_holidays",
                    {"entity": public},
                )
            elif self._days_off.lists_workdays():
                wanted["calendar_of_workdays"] = (
                    "calendar_of_workdays",
                    {"entity": public},
                )
        guest = self.guest
        if (
            self._started
            and guest is not None
            and self.hass.states.get(guest.config.entity) is None
        ):
            # G4: the last reading stands; the notice says so when it is "on".
            key = "missing_guest_helper_on" if guest.on else "missing_guest_helper"
            wanted[f"{key}_{guest.config.entity}"] = (key, {"entity": guest.config.entity})
        if calendars := self._unread_calendars():
            wanted[ISSUE_CALENDAR_UNREAD] = (ISSUE_CALENDAR_UNREAD, {"calendars": calendars})
        for issue_id in self._issues.keys() - wanted.keys():
            ir.async_delete_issue(self.hass, DOMAIN, issue_id)
        for issue_id, notice in wanted.items():
            if self._issues.get(issue_id) == notice:
                continue
            translation_key, placeholders = notice
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                issue_id,
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key=translation_key,
                translation_placeholders=placeholders,
            )
        self._issues = wanted

    @callback
    def async_add_listener(
        self, listener: CALLBACK_TYPE, name: str = "a listener"
    ) -> CALLBACK_TYPE:
        """Call ``listener`` after every evaluation; returns the function that removes it. ``name``
        is what the log and the diagnostics call it when it fails."""
        entry = (name, listener)
        self._listeners.append(entry)

        def remove() -> None:
            if entry in self._listeners:
                self._listeners.remove(entry)
                self._failing.works(name)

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
            messages.append(say("room_failed", error=room.error))
        for driver in room.drivers:
            status = driver.problem(now)
            if driver.availability is Availability.UNSEEN:
                continue
            if status is not None:
                if driver.disagreeing:
                    message = say(
                        "disagreeing",
                        entity=driver.entity_id,
                        hours=self.config.timing.budget_exhausted_hours,
                    )
                else:
                    message = say(f"status_{status.value}", entity=driver.entity_id)
                if status is Status.BLOCKED and driver.error:
                    message = say("with_error", message=message, error=driver.error)
                messages.append(message)
            if driver.budget_exhausted and not driver.held(now):
                messages.append(
                    say(
                        "budget",
                        entity=driver.entity_id,
                        limit=self.config.timing.command_budget_per_hour,
                    )
                )
        thermostats = set(room.thermostats)
        for entity_id, field_name in sorted(room.missing.items()):
            if entity_id not in thermostats:
                messages.append(say("field_missing", entity=entity_id, field=field_name))
        for entity_id in room.windows.silent_open(now):
            messages.append(say("silent_window", entity=entity_id))
        for entity_id, error in sorted(room.refused_settings.items()):
            messages.append(say("setting_refused", entity=entity_id, error=error))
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
        if mode is HomeMode.AWAY and self.guest_on:  # G5
            raise _refused("refused_guest_mode")
        if mode is not HomeMode.AUTO and (way := self.on_our_way) is not None:
            way.cancel()  # Z7: nobody is on the way any more
        self.summer.on_hand(mode)
        self.change_home_mode(mode)
        self._evaluate()

    def change_home_mode(self, mode: HomeMode) -> None:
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

    def _feature_reports(
        self, stored: Mapping[str, Any]
    ) -> tuple[dict[str, Any], dict[str, Callable[[Any], Any]]]:
        """What the features that say what the download has of them report, and of each entry what
        shows it. A feature that fails at either has the kind of error there."""
        entries: dict[str, Any] = {}
        shown: dict[str, Callable[[Any], Any]] = {}

        def show(feature: Feature[Any], name: str, entry: Any) -> Any:
            return _downloaded(name, lambda: feature.download(name, entry, self.config))

        for feature in self._features:
            if getattr(feature, "shows", None) is None:
                continue
            try:
                found = dict(feature.reports(stored))
            except Exception as err:
                name = feature.key or feature.name
                entries[name] = _download_failed(name, err)
                continue
            entries |= found
            shown |= {name: partial(show, feature, name) for name in found}
        return entries, shown

    def diagnostics(self) -> dict[str, Any]:
        """The controller's state, with every value."""
        return self.download()[0]

    def download(self) -> tuple[dict[str, Any], dict[str, Callable[[Any], Any]]]:
        """The controller's state for the diagnostics download, and what shows the entries of the
        features that say themselves what is seen of them (``diagnostics.redacted``)."""
        now = dt_util.utcnow()
        stored = self._serialize()
        reported, shown = self._feature_reports(stored)
        timing = self.config.timing
        state = {
            "loaded": self.loaded,
            "started": self._started,
            "version": self.config.version,
            # The stored parts that could not be read since Home Assistant started, and what fails
            # now on the shared paths, each with the kind of error only (issue #166).
            "stored_state_unreadable": unreadable(self.hass, DOMAIN),
            "failing": {_unnamed(name): kind for name, kind in self._failing.kinds.items()},
            "home": stored["home"],
            "occupied": self.away.occupied(now),
            "outdoor_temperature": self.outdoor,
            "summer": stored.get("summer"),
            "summer_day": stored.get("summer_day"),
            "preheat": None
            if (preheat := self.preheat) is None
            else _downloaded(PREHEAT, lambda: preheat.to_dict()),
            "window_reminder": stored.get(WINDOW_REMINDER),
            "holiday": stored.get(HOLIDAY),
            "on_our_way": stored.get(ON_OUR_WAY),
            "mould": stored.get(MOULD),
            "airing_reminder": stored.get(AIRING_REMINDER),
            "summer_hints": stored.get(SUMMER_HINTS),
            "leaving_note": stored.get(LEAVING_NOTE),
            "dry_air": stored.get(DRY_AIR),
            **reported,
            # Neither the dates nor the calendar: only whose schedules' weeks are known, and only
            # in a home with the block; None where it is in the file and could not be set up.
            **(
                {}
                if self.config.days_off is None
                else {
                    DAYS_OFF: None
                    if (days_off := self.days_off) is None
                    else _downloaded(DAYS_OFF, lambda: {"weeks": sorted(days_off.weeks)})
                }
            ),
            "limits": {
                "home": self.home_limits.to_dict(),
                "mould": self.mould_limits.to_dict(),
                "thermostats": stored.get(THERMOSTAT_RANGES),
                # The thermostats never seen that a home-wide fit waits for (issue #133).
                "home_fit_waits_for": list(self.fit_waits_for["home"]),
                "mould_fit_waits_for": list(self.fit_waits_for["mould"]),
            },
            "timing": {item.name: str(getattr(timing, item.name)) for item in fields(timing)},
            "rooms": {
                room_id: _downloaded(
                    f"room {room_id}",
                    partial(self._room_diagnostics, room, stored["rooms"][room_id], now),
                )
                for room_id, room in self.rooms.items()
            },
        }
        return state, shown

    def _room_diagnostics(
        self, room: RoomRuntime, stored: Mapping[str, Any], now: datetime
    ) -> dict[str, Any]:
        """A room in the download; ``stored`` is its part of the state file."""
        return {
            "decision": None
            if room.decision is None
            else {
                "target": room.decision.target,
                "preset": room.decision.preset.value,
                "reason": room.decision.reason.value,
                "heating": room.decision.heating,
            },
            "state": stored,
            "limits": room.limits.to_dict(),
            # The thermostats' ranges have nothing in common (work package 48).
            "limits_conflict": room.limits_conflict,
            "temperature": room.temperature,
            "temperature_from_sensor": room.sensor_fresh,
            "sensor_correction": None
            if (correction := room.correction) is None
            else {
                "applied": room.correction_applied,
                "failed": room.correction_failed,
                **_downloaded("sensor_correction", correction.diagnostics),
            },
            "settling": room.settle is not None,
            "missing": dict(room.missing),
            "pending_settings": dict(room.pending_settings),
            "problems": self.problems(room),
            "thermostats": {driver.entity_id: driver.diagnostics(now) for driver in room.drivers},
            "feeds": {
                entity_id: {
                    "active": feed.active,
                    "last_value": feed.last_value,
                    "last_at": feed.last_at.isoformat() if feed.last_at else None,
                }
                for entity_id, feed in room.feeds.items()
            },
        }


type CaveHeatingConfigEntry = ConfigEntry[HeatingRuntime]
#: What a platform adds the declared entities with: each with its feature, None for the home's own.
type DeclaredAdder = Callable[[Sequence[tuple[Feature[Any] | None, DeclaredEntity]]], None]


def _sensors_of(feature: Feature[Any]) -> tuple[str, ...]:
    return tuple(feature.sensors())


def _heard_of(feature: Feature[Any]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(feature.hears()))


def _downloaded(name: str, part: Callable[[], Any]) -> Any:
    """A part of the download that is made for it. One that fails leaves the others: it is logged
    and has the kind of error in its place, because the download is wanted when something fails."""
    try:
        return part()
    except Exception as err:
        return _download_failed(name, err)


def _download_failed(name: str, err: Exception) -> dict[str, Any]:
    """Of a part of the download that failed: only the kind of error, which is logged."""
    _LOGGER.error("The part %s of the diagnostics download failed", name, exc_info=err)
    return {"failed": type(err).__name__}


def _unnamed(name: str) -> str:
    """The name of what fails without the entity it was told of, which the log has: a calendar's
    name may tell the region (concept section 5.20, DO8)."""
    before, hears, _entity = name.partition(HEARS)
    return before + hears.removesuffix(" of ")
