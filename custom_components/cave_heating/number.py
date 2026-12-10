"""Schedule temperatures per room and the home's away temperature (concept section 5.2), and the
holiday's temperatures and the warm-up's lead (concept section 5.11) while ``holiday`` is
configured."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.const import UnitOfTemperature, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import MAX_TEMPERATURE, MIN_TEMPERATURE, TEMPERATURE_STEP
from .entity import HomeEntity, RoomEntity
from .holiday import WARMUP_LEAD_MOST
from .logic import Preset
from .runtime import HOLIDAY

if TYPE_CHECKING:
    from .runtime import CaveHeatingConfigEntry, HeatingRuntime, RoomRuntime

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CaveHeatingConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the away temperature, and comfort and eco per room."""
    runtime = entry.runtime_data

    def add(rooms: list[RoomRuntime]) -> None:
        async_add_entities(
            RoomTemperature(runtime, room, preset)
            for room in rooms
            for preset in (Preset.COMFORT, Preset.ECO)
        )

    def add_home(keys: set[str]) -> None:
        if HOLIDAY in keys:
            async_add_entities(
                [
                    HolidayTemperature(runtime, "holiday_temperature"),
                    HolidayTemperature(runtime, "holiday_warmup_temperature"),
                    HolidayWarmupLead(runtime),
                ]
            )

    async_add_entities([AwayTemperature(runtime)])
    add(list(runtime.rooms.values()))
    add_home(runtime.wanted_home_extras())
    runtime.register_room_adder(add)
    runtime.register_home_adder(add_home)


class _Temperature(NumberEntity):
    """5 to 30 °C in 0.5 K steps."""

    _attr_device_class = NumberDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_native_min_value = MIN_TEMPERATURE
    _attr_native_max_value = MAX_TEMPERATURE
    _attr_native_step = TEMPERATURE_STEP
    _attr_mode = NumberMode.BOX


class RoomTemperature(RoomEntity, _Temperature):
    """``number.cave_<room>_comfort_temperature`` and ``..._eco_temperature``."""

    def __init__(self, runtime: HeatingRuntime, room: RoomRuntime, preset: Preset) -> None:
        """Set the entity ID from the room and the preset."""
        key = f"{preset.value}_temperature"
        super().__init__(runtime, room, "number", key)
        self._preset = preset
        self._attr_translation_key = key

    @property
    def native_value(self) -> float | None:
        """The temperature the schedule uses."""
        room = self.room
        if room is None:
            return None
        return room.state.comfort if self._preset is Preset.COMFORT else room.state.eco

    async def async_set_native_value(self, value: float) -> None:
        """Set in the UI: from now on this value wins over the file."""
        if (room := self.room) is not None:
            self.runtime.set_schedule_temperature(room, self._preset, value)


class AwayTemperature(HomeEntity, _Temperature):
    """``number.cave_away_temperature``."""

    _attr_translation_key = "away_temperature"

    def __init__(self, runtime: HeatingRuntime) -> None:
        """Set the entity ID."""
        super().__init__(runtime, "number", "away_temperature")

    @property
    def native_value(self) -> float:
        """The setback temperature for the whole home."""
        return self.runtime.away_temperature

    async def async_set_native_value(self, value: float) -> None:
        """Set in the UI: from now on this value wins over the file."""
        self.runtime.set_away_temperature(value)


class HolidayTemperature(HomeEntity, _Temperature):
    """``number.cave_holiday_temperature`` (8 °C at first) and
    ``number.cave_holiday_warmup_temperature`` (26 °C at first), concept section 5.11."""

    def __init__(self, runtime: HeatingRuntime, key: str) -> None:
        """Set the entity ID ``number.cave_<key>``."""
        super().__init__(runtime, "number", key)
        self._attr_translation_key = key
        self._warmup = key == "holiday_warmup_temperature"

    @property
    def available(self) -> bool:
        """Gone from the file: unavailable until the registry entry is removed."""
        return self.runtime.holiday is not None

    @property
    def native_value(self) -> float | None:
        """The temperature every room that is switched on heats to."""
        holiday = self.runtime.holiday
        if holiday is None:
            return None
        return holiday.warmup_temperature if self._warmup else holiday.temperature

    async def async_set_native_value(self, value: float) -> None:
        """Set on the dashboard; kept across restarts."""
        key = "warmup_temperature" if self._warmup else "temperature"
        self.runtime.set_holiday_number(key, value)


class HolidayWarmupLead(HomeEntity, NumberEntity):
    """``number.cave_holiday_warmup_lead``: how long before the holiday's end the warm-up begins,
    0 to 48 hours in half hours, 7 at first (concept section 5.11)."""

    _attr_translation_key = "holiday_warmup_lead"
    _attr_device_class = NumberDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.HOURS
    _attr_native_min_value = 0.0
    _attr_native_max_value = WARMUP_LEAD_MOST.total_seconds() / 3600
    _attr_native_step = 0.5
    _attr_mode = NumberMode.BOX

    def __init__(self, runtime: HeatingRuntime) -> None:
        """Set the entity ID."""
        super().__init__(runtime, "number", "holiday_warmup_lead")

    @property
    def available(self) -> bool:
        """Gone from the file: unavailable until the registry entry is removed."""
        return self.runtime.holiday is not None

    @property
    def native_value(self) -> float | None:
        """The lead in hours."""
        holiday = self.runtime.holiday
        return None if holiday is None else holiday.warmup_lead.total_seconds() / 3600

    async def async_set_native_value(self, value: float) -> None:
        """Set on the dashboard; kept across restarts."""
        self.runtime.set_holiday_number("warmup_lead", value)
