"""``sensor.cave_<room>_reason`` (concept section 5.2), for the home the outdoor temperature and
the season (section 5.7), and per room the insights' figures (section 5.8), each only while
``heating.yaml`` configures it."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import UnitOfTemperature, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import HomeEntity, RoomEntity
from .logic import Reason
from .runtime import OUTDOOR_TEMPERATURE, SEASON
from .summer import Season

if TYPE_CHECKING:
    from .runtime import CaveHeatingConfigEntry, HeatingRuntime, RoomRuntime

PARALLEL_UPDATES = 0
# The insights' sensors show today's hours up to now (concept section 5.8): Home Assistant asks
# them once a minute, the others never.
SCAN_INTERVAL = timedelta(minutes=1)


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

    add(list(runtime.rooms.values()))
    add_home(runtime.wanted_home_extras())
    add_insights(runtime.wanted_insight_entities())
    runtime.register_room_adder(add)
    runtime.register_home_adder(add_home)
    runtime.register_insight_adder(add_insights)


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
