"""The holiday's start and end, ``datetime.cave_holiday_start`` and ``datetime.cave_holiday_end``
(concept section 5.11), only while ``heating.yaml`` configures ``holiday``."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from homeassistant.components.datetime import DateTimeEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import HomeEntity
from .runtime import HOLIDAY

if TYPE_CHECKING:
    from .runtime import CaveHeatingConfigEntry, HeatingRuntime

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CaveHeatingConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the holiday's dates while the file asks for them, also after a reload."""
    runtime = entry.runtime_data

    def add_home(keys: set[str]) -> None:
        if HOLIDAY in keys:
            async_add_entities([HolidayDate(runtime, "start"), HolidayDate(runtime, "end")])

    add_home(runtime.wanted_home_extras())
    runtime.register_home_adder(add_home)


class HolidayDate(HomeEntity, DateTimeEntity):
    """The start or the end of the holiday set on the dashboard (H1). Kept in the controller's
    state file; unknown until it is first set."""

    def __init__(self, runtime: HeatingRuntime, which: str) -> None:
        """Set the entity ID ``datetime.cave_holiday_<which>``."""
        key = f"holiday_{which}"
        super().__init__(runtime, "datetime", key)
        self._attr_translation_key = key
        self._which = which

    @property
    def available(self) -> bool:
        """Gone from the file: unavailable until the registry entry is removed."""
        return self.runtime.holiday is not None

    @property
    def native_value(self) -> datetime | None:
        """The date and time, or None while it was never set."""
        holiday = self.runtime.holiday
        if holiday is None:
            return None
        return holiday.start if self._which == "start" else holiday.end

    async def async_set_value(self, value: datetime) -> None:
        """Set on the dashboard: refused while the holiday is on and the end would not be after
        the start (H9)."""
        if self._which == "start":
            self.runtime.set_holiday_start(value)
        else:
            self.runtime.set_holiday_end(value)
