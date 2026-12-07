"""``sensor.cave_<room>_reason`` (concept section 5.2), for the home the outdoor temperature and
the season (section 5.7), and per room the insights' figures (section 5.8) and the pre-heat
(section 5.9), each only while ``heating.yaml`` configures it."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, Final

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import UnitOfTemperature, UnitOfTime
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .entity import HomeEntity, RoomEntity
from .logic import Reason
from .preheat import ROUNDING
from .preheat import State as PreheatState
from .runtime import OUTDOOR_TEMPERATURE, PREHEAT, SEASON
from .summer import Season

if TYPE_CHECKING:
    from .runtime import CaveHeatingConfigEntry, HeatingRuntime, RoomRuntime

PARALLEL_UPDATES = 0
# The insights' sensors show today's hours up to now (concept section 5.8): Home Assistant asks
# them once a minute, the others never.
SCAN_INTERVAL = timedelta(minutes=1)
# The pre-heat sensor's attribute that moves with the room's temperature at every evaluation and
# alone is no reason to write a state (concept section 5.9, P9).
_PREHEAT_MOVING: Final = "lead"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CaveHeatingConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add a reason sensor per room, and the home's sensors the file asks for."""
    runtime = entry.runtime_data

    def add(rooms: list[RoomRuntime]) -> None:
        async_add_entities(ReasonSensor(runtime, room) for room in rooms)

    def add_home(keys: set[str]) -> None:
        entities: list[SensorEntity] = []
        if OUTDOOR_TEMPERATURE in keys:
            entities.append(OutdoorTemperatureSensor(runtime))
        if SEASON in keys:
            entities.append(SeasonSensor(runtime))
        runtime.home_extras |= keys
        async_add_entities(entities)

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

    add(list(runtime.rooms.values()))
    add_home(runtime.wanted_home_extras())
    add_insights(runtime.wanted_insight_entities())
    add_preheat(runtime.wanted_preheat_sensors())
    runtime.register_room_adder(add)
    runtime.register_home_adder(add_home)
    runtime.register_insight_adder(add_insights)
    runtime.register_preheat_adder(add_preheat)


class ReasonSensor(RoomEntity, SensorEntity):
    """Why the room is at its current target: one of the reasons of section 5.3."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [reason.value for reason in Reason]
    _attr_translation_key = "reason"

    def __init__(self, runtime: HeatingRuntime, room: RoomRuntime) -> None:
        """Set the entity ID."""
        super().__init__(runtime, room, "sensor", "reason")

    @property
    def native_value(self) -> str | None:
        """The reason."""
        room = self.room
        return room.decision.reason.value if room and room.decision else None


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
