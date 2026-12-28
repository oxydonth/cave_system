"""``sensor.cave_<room>_reason`` (concept section 5.2) with the week of the room's schedule
helper, ``sensor.cave_<room>_temperature`` (the room's temperature as its thermostat shows it,
work package 50), for the home the outdoor temperature and the season (section 5.7) and the
holiday (section 5.11), and per room the insights' figures (section 5.8), the pre-heat (section
5.9) and the mould risk (section 5.12), each only while ``heating.yaml`` configures it, the
thermostats' link losses (work package 49), and the rooms without a thermostat
(``watched_rooms``, work package 51)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, Final

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import EntityCategory, Platform, UnitOfTemperature, UnitOfTime
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_state_report_event,
)
from homeassistant.util import dt as dt_util

from .entity import HeldEntity, HomeEntity, RoomEntity, View, WatchedEntity
from .features import DeclaredEntity, Feature
from .holiday import Phase
from .logic import Reason
from .mould import Level
from .preheat import ROUNDING
from .preheat import State as PreheatState
from .radiator_check import State as RadiatorState
from .runtime import (
    HOLIDAY,
    MOULD_RISK,
    OPEN_WINDOWS,
    OUTDOOR_TEMPERATURE,
    PREHEAT,
    SEASON,
    WATCHED_ROOMS,
)
from .summer import Season
from .week import Week, week_from_schedule

if TYPE_CHECKING:
    from .runtime import CaveHeatingConfigEntry, HeatingRuntime, RoomRuntime
    from .schema import WatchedRoomConfig

PARALLEL_UPDATES = 0
# The insights' sensors show today's hours up to now (concept section 5.8): Home Assistant asks
# them once a minute, the others never.
SCAN_INTERVAL = timedelta(minutes=1)
# The pre-heat sensor's attribute that moves with the room's temperature at every evaluation and
# alone is no reason to write a state (concept section 5.9, P9).
_PREHEAT_MOVING: Final = "lead"
# The key of the link losses' sensor (work package 49).
LINK_LOSSES: Final = "link_losses"
# The reason sensor's attribute with the week of the room's schedule helper (concept section 5.2).
ATTR_WEEK: Final = "week"
SCHEDULE_DOMAIN: Final = "schedule"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CaveHeatingConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add a reason sensor per room, and the home's sensors the file asks for."""
    runtime = entry.runtime_data

    def add(rooms: list[RoomRuntime]) -> None:
        entities: list[SensorEntity] = []
        for room in rooms:
            entities += [
                ReasonSensor(runtime, room),
                RoomTemperatureSensor(runtime, room),
                LinkLossSensor(runtime, room),
            ]
        async_add_entities(entities)

    def add_home(keys: set[str]) -> None:
        entities: list[SensorEntity] = []
        if OUTDOOR_TEMPERATURE in keys:
            entities.append(OutdoorTemperatureSensor(runtime))
        if SEASON in keys:
            entities.append(SeasonSensor(runtime))
        if HOLIDAY in keys:
            entities.append(HolidaySensor(runtime))
        runtime.home_extras |= keys
        async_add_entities(entities)

    def add_declared(found: Sequence[tuple[Feature[Any] | None, DeclaredEntity]]) -> None:
        async_add_entities(DECLARED_SENSORS[declared.key](runtime) for _, declared in found)

    def add_insights(figures: set[tuple[str, str]]) -> None:
        entities = [
            InsightSensor(runtime, runtime.rooms[room_id], measure)
            for room_id, measure in sorted(figures)
            if room_id in runtime.rooms
        ]
        runtime.insight_entities |= figures
        async_add_entities(entities)

    def add_preheat(room_ids: set[str]) -> None:
        entities = [
            PreheatSensor(runtime, runtime.rooms[room_id])
            for room_id in sorted(room_ids)
            if room_id in runtime.rooms
        ]
        runtime.preheat_sensors |= room_ids
        async_add_entities(entities)

    def add_radiator(room_ids: set[str]) -> None:
        async_add_entities(
            RadiatorSensor(runtime, runtime.rooms[room_id])
            for room_id in sorted(room_ids)
            if room_id in runtime.rooms
        )

    def add_mould(room_ids: set[str]) -> None:
        entities: list[SensorEntity] = [
            MouldRiskSensor(runtime, runtime.rooms[room_id])
            for room_id in sorted(room_ids)
            if room_id in runtime.rooms
        ]
        entities += [
            WatchedMouldRiskSensor(runtime, runtime.watched[room_id])
            for room_id in sorted(room_ids)
            if room_id in runtime.watched
        ]
        runtime.mould_sensors |= room_ids
        async_add_entities(entities)

    add(list(runtime.rooms.values()))
    add_home(runtime.wanted_home_extras())
    add_insights(runtime.wanted_insight_entities())
    add_preheat(runtime.wanted_preheat_sensors())
    add_mould(runtime.wanted_mould_sensors())
    add_radiator(runtime.wanted_radiator_rooms())
    runtime.radiator_rooms |= runtime.wanted_radiator_rooms()
    runtime.register_radiator_adder(add_radiator)
    runtime.register_room_adder(add)
    runtime.register_home_adder(add_home)
    runtime.register_declared_adder(Platform.SENSOR, add_declared)
    runtime.register_insight_adder(add_insights)
    runtime.register_preheat_adder(add_preheat)
    runtime.register_mould_adder(add_mould)


class ReasonSensor(RoomEntity, SensorEntity):
    """Why the room is at its current target: one of the reasons of section 5.3.

    For a room whose ``schedule`` is a schedule helper it also shows the helper's week, as the
    attribute ``week`` (``week.py``): read with ``schedule.get_schedule`` when the sensor is added,
    when the room's ``schedule`` changes by a reload, and whenever the helper writes its state,
    which it does when its week is edited, also when its state stays the same (Home Assistant
    then fires ``state_reported``). The recorder does not keep it: it says nothing about the
    past, and would be stored again with every new reason.
    """

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [reason.value for reason in Reason]
    _attr_translation_key = "reason"
    _unrecorded_attributes = frozenset({ATTR_WEEK})

    def __init__(self, runtime: HeatingRuntime, room: RoomRuntime) -> None:
        """Set the entity ID."""
        super().__init__(runtime, room, "sensor", "reason")
        self._week: Week | None = None
        self._week_source: str | None = None
        self._unsub_week: list[CALLBACK_TYPE] = []

    @property
    def native_value(self) -> str | None:
        """The reason."""
        room = self.room
        return room.decision.reason.value if room and room.decision else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """``week``, only for a room whose schedule is a schedule helper."""
        if self._week_source is None:
            return None
        return {ATTR_WEEK: self._week}

    async def async_added_to_hass(self) -> None:
        """Follow the controller and the room's schedule helper."""
        await super().async_added_to_hass()
        self.async_on_remove(self._stop_week)
        self._follow_schedule()

    @callback
    def _on_evaluated(self) -> None:
        """After every evaluation: a reload may have given the room another schedule."""
        self._follow_schedule()
        super()._on_evaluated()

    @callback
    def _follow_schedule(self) -> None:
        room = self.room
        schedule = room.config.schedule if room is not None else None
        source = schedule if schedule and schedule.startswith(f"{SCHEDULE_DOMAIN}.") else None
        if source == self._week_source:
            return
        self._stop_week()
        self._week_source = source
        if source is None:
            return
        self._unsub_week = [
            async_track_state_change_event(self.hass, source, self._schedule_written),
            async_track_state_report_event(self.hass, source, self._schedule_written),
        ]
        self._read_week()

    @callback
    def _stop_week(self) -> None:
        for unsub in self._unsub_week:
            unsub()
        self._unsub_week = []
        self._week_source = None
        self._week = None

    @callback
    def _schedule_written(self, _event: Event[Any]) -> None:
        self._read_week()

    @callback
    def _read_week(self) -> None:
        """Ask the helper for its week."""
        self.hass.async_create_task(
            self._async_read_week(self._week_source),
            f"{self.entity_id} reads the week of its schedule",
            eager_start=True,
        )

    async def _async_read_week(self, source: str | None) -> None:
        week: Week | None = None
        try:
            answer = await self.hass.services.async_call(
                SCHEDULE_DOMAIN,
                "get_schedule",
                {"entity_id": source},
                blocking=True,
                return_response=True,
            )
        except HomeAssistantError:
            # No such helper (yet), or the schedule integration is not loaded: not known. The
            # helper's state appearing later is a state change, which asks again.
            pass
        else:
            if isinstance(answer, dict):
                week = week_from_schedule(answer.get(source or ""))
        if source != self._week_source:
            return  # removed, or another schedule by a reload, meanwhile
        if week != self._week:
            self._week = week
            self.async_write_ha_state()


class RoomTemperatureSensor(HeldEntity, RoomEntity, SensorEntity):
    """``sensor.cave_<room>_temperature``: the number ``climate.cave_<room>`` shows as its
    ``current_temperature``, as a state, so that a history graph draws one line per room (work
    package 50).

    It is the room's ``temperature`` that the controller works with, the one the climate entity
    shows: the room sensor while it is fresh, otherwise the average of the thermostats' own
    readings. Rounded to tenths, as the climate entity rounds it in a home that uses °C (its
    precision is tenths), and shown to a tenth, Home Assistant's own display precision for a
    temperature. Unknown while the room has no temperature, unavailable while the
    climate entity is. It shows the room's snapshot, as the climate entity does (rule V1).
    """

    _attr_translation_key = "temperature"
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, runtime: HeatingRuntime, room: RoomRuntime) -> None:
        """Set ``sensor.cave_<room>_temperature``."""
        super().__init__(runtime, room, "sensor", "temperature")
        self.view = self.live_view()

    def live_view(self) -> View:
        """The room's temperature, a measured number that may wait."""
        room = self.room
        return View(
            {"available": room is not None and room.available},
            temperature=room.temperature if room is not None else None,
        )

    @property
    def available(self) -> bool:
        """As the room's climate entity: while one of the room's thermostats is available."""
        return bool(self.view.fixed["available"])

    @property
    def native_value(self) -> float | None:
        """The room's temperature in °C, to a tenth."""
        temperature = self.view.temperature
        return None if temperature is None else round(temperature, 1)


class _HomeExtra(HomeEntity, SensorEntity):
    """A home sensor that exists while the file configures it."""

    _key: str

    def __init__(self, runtime: HeatingRuntime) -> None:
        """Set the entity ID."""
        super().__init__(runtime, "sensor", self._key)

    @property
    def available(self) -> bool:
        """Gone from the file: unavailable until the registry entry is removed."""
        return self._key in self.runtime.wanted_home_extras()


class OutdoorTemperatureSensor(_HomeExtra):
    """``sensor.cave_outdoor_temperature``: the outdoor temperature as the system sees it.

    Unavailable while the source is missing, unavailable, not a number or stale (concept
    section 5.7). Device class and unit make it usable as the costs' outdoor temperature.
    """

    _key = OUTDOOR_TEMPERATURE
    _attr_translation_key = OUTDOOR_TEMPERATURE
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1

    @property
    def available(self) -> bool:
        """Only while the source gives a fresh number."""
        return super().available and self.runtime.outdoor is not None

    @property
    def native_value(self) -> float | None:
        """The temperature in °C."""
        return self.runtime.outdoor

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """``source`` and ``daily_means``: the last seven days, each with its mean and hours."""
        return self.runtime.outdoor_attributes()


class SeasonSensor(_HomeExtra):
    """``sensor.cave_season``: ``heating``, ``summer`` or ``unknown`` (rule S4)."""

    _key = SEASON
    _attr_translation_key = SEASON
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [season.value for season in Season]

    @property
    def native_value(self) -> str:
        """The season."""
        return self.runtime.summer.season.value

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """``since``, ``streak``, ``held`` and ``weather``."""
        return self.runtime.season_attributes()


class HolidaySensor(_HomeExtra):
    """``sensor.cave_holiday``: ``off``, ``planned``, ``holiday`` or ``warmup`` (concept section
    5.11, H6), for the holiday in effect or else the next one planned, with its ``source``,
    ``start``, ``end``, ``warmup_from`` and ``warmup_until``."""

    _key = HOLIDAY
    _attr_translation_key = HOLIDAY
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [phase.value for phase in Phase]

    @property
    def native_value(self) -> str:
        """The phase."""
        return self.runtime.holiday_shown()[0]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Where the holiday comes from and its moments."""
        return self.runtime.holiday_shown()[1]


class _DeclaredSensor(_HomeExtra):
    """A home sensor of a declaration (``features.py``)."""

    @property
    def available(self) -> bool:
        """Gone from the file: unavailable until the registry entry is removed."""
        return (Platform.SENSOR, self._key) in self.runtime.declared_added


class WatchedRoomsSensor(_DeclaredSensor):
    """``sensor.cave_watched_rooms``: how many rooms without a thermostat the file lists, and in
    the attribute ``rooms`` each one's ``id``, ``name``, ``temperature_sensor`` and
    ``humidity_sensor`` (or none), for the notification package's "High humidity", which reads
    their humidity sensors itself (concept section 5.2, work package 51). Not recorded."""

    _key = WATCHED_ROOMS
    _attr_translation_key = WATCHED_ROOMS
    _unrecorded_attributes = frozenset({"rooms"})

    @property
    def native_value(self) -> int:
        """The number of watched rooms."""
        return len(self.runtime.watched)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """``rooms``, in the order of the file."""
        return {
            "rooms": [
                {
                    "id": room.id,
                    "name": room.name,
                    "temperature_sensor": room.temperature_sensor,
                    "humidity_sensor": room.humidity_sensor,
                }
                for room in self.runtime.watched.values()
            ]
        }


class OpenWindowsSensor(_DeclaredSensor):
    """``sensor.cave_open_windows``: the number of rooms with an open window, in the attribute
    ``rooms`` each one's ``id``, ``name`` and ``source`` (``contact``, ``guess``, ``detection``),
    and in ``watched`` the rooms whose sources have a value now (concept section 5.2, rule B14).
    The lists are not recorded."""

    _key = OPEN_WINDOWS
    _attr_translation_key = OPEN_WINDOWS
    _unrecorded_attributes = frozenset({"rooms", "watched"})

    @property
    def native_value(self) -> int:
        """The number of rooms with an open window."""
        return len(self.runtime.open_windows()[0])

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """``rooms`` and ``watched``."""
        opened, watched = self.runtime.open_windows()
        return {"rooms": opened, "watched": watched}


#: The class of each declared sensor of the home, by its key.
DECLARED_SENSORS: Final[dict[str, type[_DeclaredSensor]]] = {
    WATCHED_ROOMS: WatchedRoomsSensor,
    OPEN_WINDOWS: OpenWindowsSensor,
}


class InsightSensor(RoomEntity, SensorEntity):
    """``sensor.cave_<room>_heat_call_time`` and ``sensor.cave_<room>_window_open_time``.

    Today's hours of calling for heat, or with windows open (concept section 5.8, I1 and I2),
    within the time known; unknown while nothing of today is known. The state class ``total``
    with ``last_reset`` at the start of the day makes Home Assistant keep long-term statistics,
    whose daily change is a day's hours.
    """

    _attr_should_poll = True
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.HOURS
    _attr_state_class = SensorStateClass.TOTAL
    # The 14 days change once a day and are in the state file; the recorder would store
    # them again with every change of today's hours.
    _unrecorded_attributes = frozenset({"days"})
    _attr_suggested_display_precision = 1

    def __init__(self, runtime: HeatingRuntime, room: RoomRuntime, measure: str) -> None:
        """Set ``sensor.cave_<room>_<measure>_time``."""
        super().__init__(runtime, room, "sensor", f"{measure}_time")
        self.measure = measure
        self._attr_translation_key = f"{measure}_time"

    @property
    def available(self) -> bool:
        """Gone from the file: unavailable until the registry entry is removed."""
        return super().available and (self.room_id, self.measure) in (
            self.runtime.wanted_insight_entities()
        )

    @property
    def native_value(self) -> float | None:
        """Today's hours, to a tenth of an hour (rule I4)."""
        hours, _unknown = self.runtime.insight_today(self.room_id, self.measure)
        return None if hours is None else round(hours, 1)

    @property
    def last_reset(self) -> datetime | None:
        """The start of today."""
        return self.runtime.insight_day_start()

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """``unknown_hours``, ``basis`` or ``sources``, and ``days``."""
        room = self.room
        if room is None:
            return {}
        return self.runtime.insight_attributes(room, self.measure)


class PreheatSensor(RoomEntity, SensorEntity):
    """``sensor.cave_<room>_preheat``: where the pre-heat stands for the room, why, and what it
    did last (concept section 5.9, P9).

    It writes a state only when what it shows changes, apart from ``lead``, which moves with the
    room's temperature; ``start`` is shown rounded to 5 minutes, and a change of it alone is
    written at most once every 5 minutes. So a ``planned`` start that moves with the room's
    temperature writes at most one state every 5 minutes, and none while it stays within the same
    5 minutes.
    """

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [state.value for state in PreheatState]
    _attr_translation_key = PREHEAT
    # They change at every evaluation or are long, and the state file keeps the warm-ups.
    _unrecorded_attributes = frozenset({"lead", "minutes_per_kelvin", "warmups"})

    def __init__(self, runtime: HeatingRuntime, room: RoomRuntime) -> None:
        """Set ``sensor.cave_<room>_preheat``."""
        super().__init__(runtime, room, "sensor", PREHEAT)
        self._shown: tuple[str, dict[str, Any]] | None = runtime.preheat_shown(self.room_id)
        self._written = self._shown
        self._written_at = dt_util.utcnow()

    @callback
    def _on_evaluated(self) -> None:
        """After every evaluation: write only what P9 asks for."""
        shown = self.runtime.preheat_shown(self.room_id)
        now = dt_util.utcnow()
        written = self._written
        if written is not None and shown is not None and self.available:
            state, attributes = shown
            last_state, last_attributes = written
            if state == last_state:
                changed = {
                    key
                    for key in attributes.keys() | last_attributes.keys()
                    if key != _PREHEAT_MOVING and attributes.get(key) != last_attributes.get(key)
                }
                if not changed:
                    return
                if (
                    changed == {"start"}
                    and self._written_at is not None
                    and now - self._written_at < timedelta(minutes=ROUNDING)
                ):
                    return
        self._shown = shown
        self._written = shown
        self._written_at = now
        self.async_write_ha_state()

    @property
    def available(self) -> bool:
        """Only while the room takes part in the pre-heat."""
        return super().available and self.room_id in self.runtime.wanted_preheat_sensors()

    @property
    def native_value(self) -> str | None:
        """``learning``, ``doubtful``, ``waiting``, ``planned``, ``preheating`` or ``off``."""
        return self._shown[0] if self._shown is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """``basis``, ``samples``, ``minutes_per_kelvin``, ``reach_level``, ``no_heat``,
        ``earliest_start``, ``next_comfort``, ``start``, ``lead``, ``because`` and ``warmups``."""
        return dict(self._shown[1]) if self._shown is not None else {}


class RadiatorSensor(RoomEntity, SensorEntity):
    """``sensor.cave_<room>_radiator``: whether the room warms up clearly slower than it used to
    (concept section 5.16)."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [state.value for state in RadiatorState]
    _attr_translation_key = "radiator"

    def __init__(self, runtime: HeatingRuntime, room: RoomRuntime) -> None:
        """Set ``sensor.cave_<room>_radiator``."""
        super().__init__(runtime, room, "sensor", "radiator")

    @property
    def available(self) -> bool:
        """Only while the file asks for the check and the room takes part in the pre-heat."""
        return super().available and self.room_id in self.runtime.wanted_radiator_rooms()

    @property
    def native_value(self) -> str | None:
        """``learning``, ``ok``, ``slow`` or ``unclear``."""
        shown = self.runtime.radiator_shown(self.room_id)
        return None if shown is None else shown.state.value

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """``factor``, ``judged``, ``compared_with``, ``since`` and ``hint``."""
        shown = self.runtime.radiator_shown(self.room_id)
        if shown is None:
            return {}
        return {
            "factor": shown.factor,
            "judged": shown.judged,
            "compared_with": shown.compared_with,
            "since": shown.since,
            "hint": None if shown.hint is None else shown.hint.value,
        }


class _MouldRisk(HeldEntity, SensorEntity):
    """``sensor.cave_<room>_mould_risk``: ``low``, ``elevated`` or ``high`` (concept section
    5.12, M5, M6), with the dew point, the surface's temperature and humidity and what they come
    from. Unavailable while the room's readings are not known. Of a heated room's device or a
    watched room's. It shows the room's snapshot (rule V1 of work package 78); the recorder
    leaves out what is measured or computed from it (V3)."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [level.value for level in Level]
    _attr_translation_key = MOULD_RISK
    _unrecorded_attributes = frozenset(
        {
            "dew_point",
            "surface_humidity",
            "surface_temperature",
            "temperature",
            "humidity",
            "outdoor",
        }
    )
    # Computed from the readings: held however far they move; the readings and the level decide.
    _DERIVED: Final = ("dew_point", "surface_humidity", "surface_temperature", "outdoor")

    def live_view(self) -> View:
        """The guard's assessment as it is now."""
        shown = self.runtime.mould_shown(self.room_id)
        fixed: dict[str, Any] = {
            "available": bool(
                super().available
                and self.room_id in self.runtime.wanted_mould_sensors()
                and shown is not None
            ),
            "level": shown[0] if shown is not None else None,
        }
        if shown is None:
            return View(fixed)
        attributes = dict(shown[1])
        temperature = attributes.pop("temperature")
        humidity = attributes.pop("humidity")
        derived = {key: attributes.pop(key) for key in self._DERIVED}
        fixed["attributes"] = attributes
        return View(fixed, temperature=temperature, humidity=humidity, derived=derived)

    @property
    def available(self) -> bool:
        """Only while the room takes part and its readings are known."""
        return bool(self.view.fixed["available"])

    @property
    def native_value(self) -> str | None:
        """The level."""
        level: str | None = self.view.fixed["level"]
        return level

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """``dew_point``, ``surface_humidity``, ``surface_temperature``, ``temperature``,
        ``humidity``, ``outdoor``, ``outdoor_assumed``, ``high_since`` and ``protection``."""
        view = self.view
        if view.fixed["level"] is None:
            return {}
        return {
            **view.derived,
            "temperature": view.temperature,
            "humidity": view.humidity,
            **view.fixed["attributes"],
        }


class MouldRiskSensor(_MouldRisk, RoomEntity):
    """A heated room's mould risk."""

    def __init__(self, runtime: HeatingRuntime, room: RoomRuntime) -> None:
        """Set ``sensor.cave_<room>_mould_risk``."""
        RoomEntity.__init__(self, runtime, room, "sensor", MOULD_RISK)
        self.view = self.live_view()


class WatchedMouldRiskSensor(_MouldRisk, WatchedEntity):
    """A watched room's mould risk (work package 51): the same sensor, of the room's device."""

    def __init__(self, runtime: HeatingRuntime, room: WatchedRoomConfig) -> None:
        """Set ``sensor.cave_<room>_mould_risk``."""
        WatchedEntity.__init__(self, runtime, room, "sensor", MOULD_RISK)
        self.view = self.live_view()


class LinkLossSensor(RoomEntity, SensorEntity):
    """``sensor.cave_<room>_link_losses``: how often the room's thermostats lost their link in
    the last 7 days (work package 49, ``links.py``). The attributes add the 30 days, the hub's
    losses, the minutes and the last loss, the room's and, with several thermostats, each one's.
    """

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_translation_key = LINK_LOSSES

    def __init__(self, runtime: HeatingRuntime, room: RoomRuntime) -> None:
        """Set ``sensor.cave_<room>_link_losses``."""
        super().__init__(runtime, room, "sensor", LINK_LOSSES)

    async def async_added_to_hass(self) -> None:
        """Follow the losses as well as the controller."""
        await super().async_added_to_hass()
        if (links := self.runtime.links) is not None:
            self.async_on_remove(links.async_add_listener(self._on_evaluated))

    @property
    def available(self) -> bool:
        """While the room exists and the losses are watched."""
        return super().available and self.runtime.links is not None

    @property
    def native_value(self) -> int | None:
        """The losses of the last 7 days."""
        room, links = self.room, self.runtime.links
        if room is None or links is None:
            return None
        return links.room_figures(room)[0].losses_7_days

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """``losses_30_days``, ``hub_losses``, ``minutes_7_days``, ``last_start``,
        ``last_minutes``, and with several thermostats ``thermostats``: each one's, with
        ``losses_7_days`` as well."""
        room, links = self.room, self.runtime.links
        if room is None or links is None:
            return {}
        total, each = links.room_figures(room)
        attributes = total.attributes()
        del attributes["losses_7_days"]
        if len(each) > 1:
            attributes["thermostats"] = {
                entity_id: figures.attributes() for entity_id, figures in each.items()
            }
        return attributes
